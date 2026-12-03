import asyncio
import re
import sqlite3
from pathlib import Path
from uuid import UUID

import httpx

from astrbot.api import logger
from astrbot.api.web import error_response, json_response, request

from .command.helpers import send_command


class WhitelistViewApi:
    def __init__(self, context, database_path: Path, config):
        self.context = context
        self.database_path = database_path
        self.config = config

    def register(self):
        self.context.register_web_api(
            "/astrbot_plugin_mc_admin/whitelist",
            self.whitelist,
            ["GET", "POST"],
            "Manage server whitelist",
        )

    async def servers(self):
        configured = [
            str(server["name"])
            for server in self.config.get_server_list()
            if server.get("name")
        ]
        cca_config = self.config.get_cca_client_config()
        if not cca_config:
            return list(dict.fromkeys(configured)), None
        parts = cca_config.split(",", 1)
        if len(parts) != 2 or not parts[0].strip().startswith(("http://", "https://")):
            return list(dict.fromkeys(configured)), "CCA 配置格式无效"
        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                response = await client.get(
                    f"{parts[0].strip().rstrip('/')}/api/servers",
                    headers={"Authorization": f"Bearer {parts[1].strip()}"},
                )
                response.raise_for_status()
                payload = response.json()
            if (
                not isinstance(payload, dict)
                or payload.get("code") != 200
                or not isinstance(payload.get("data"), list)
                or not all(isinstance(item, str) for item in payload["data"])
            ):
                return list(dict.fromkeys(configured)), "CCA 服务器列表返回无效"
            return list(dict.fromkeys(configured + payload["data"])), None
        except (httpx.HTTPError, ValueError):
            logger.warning("Failed to discover CCA servers")
            return list(dict.fromkeys(configured)), "CCA 服务器列表查询失败"

    async def whitelist(self):
        dashboard = self.context.get_config().get("dashboard", {})
        if not request.username or request.username != dashboard.get("username"):
            return error_response("需要 Dashboard 管理员权限", status_code=403)
        servers, discovery_error = await self.servers()
        if request.method == "GET":
            semaphore = asyncio.Semaphore(10)

            async def query(server):
                try:
                    async with semaphore:
                        result = await send_command(
                            self.config, server, "whitelist list"
                        )
                    lowered = result.lower()
                    if "there are no whitelisted players" in lowered:
                        return {"server": server, "players": [], "error": None}
                    if "whitelisted player" not in lowered or ":" not in result:
                        return {
                            "server": server,
                            "players": [],
                            "error": "无法解析服务器回复",
                        }
                    players = [
                        name.strip()
                        for name in result.rsplit(":", 1)[1].split(",")
                        if name.strip()
                    ]
                    return {"server": server, "players": players, "error": None}
                except Exception:
                    logger.warning("Failed to query whitelist for server %s", server)
                    return {"server": server, "players": [], "error": "查询失败"}

            results = await asyncio.gather(*(query(server) for server in servers))
            successes = [
                set(item["players"]) for item in results if item["error"] is None
            ]
            merged = set.union(*successes) if successes else set()
            common = set.intersection(*successes) if successes else set()
            uuid_error = None
            uuids = {}
            try:
                def query_uuids():
                    with sqlite3.connect(self.database_path) as conn:
                        return conn.execute(
                            "SELECT username, uuid FROM user_profile "
                            "WHERE uuid IS NOT NULL AND uuid != ''"
                        ).fetchall()

                cached = await asyncio.to_thread(query_uuids)
                matched = {name.casefold() for name in merged}
                candidates = {}
                for name, value in cached:
                    if not isinstance(name, str) or name.casefold() not in matched:
                        continue
                    try:
                        parsed = str(UUID(value))
                    except (ValueError, TypeError, AttributeError):
                        logger.warning("Invalid cached UUID for player %s", name)
                        continue
                    candidates.setdefault(name.casefold(), set()).add(parsed)
                uuids = {
                    name: next(iter(candidates[name.casefold()]))
                    for name in merged
                    if len(candidates.get(name.casefold(), ())) == 1
                }
            except sqlite3.Error:
                logger.exception("Failed to query cached player UUIDs")
                uuid_error = "玩家 UUID 缓存查询失败"
            return json_response(
                {
                    "servers": results,
                    "merged": sorted(merged, key=str.casefold),
                    "uuids": uuids,
                    "uuid_error": uuid_error,
                    "common": sorted(common, key=str.casefold),
                    "complete": bool(servers)
                    and not discovery_error
                    and len(successes) == len(servers),
                    "discovery_error": discovery_error,
                }
            )

        payload = await request.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str) or payload["action"] not in {
            "add",
            "remove",
        }:
            return error_response("操作无效")
        username = payload.get("username")
        if not isinstance(username, str) or not re.fullmatch(
            r"[A-Za-z0-9_]{1,16}", username
        ):
            return error_response("玩家名称无效")
        if not servers:
            return error_response(discovery_error or "没有可用服务器", status_code=400)
        action = payload["action"]
        semaphore = asyncio.Semaphore(10)

        async def change(server):
            try:
                async with semaphore:
                    reply = await send_command(
                        self.config, server, f"whitelist {action} {username}"
                    )
                lowered = reply.lower()
                if action == "add":
                    confirmed = (
                        "added " in lowered and "whitelist" in lowered
                    ) or "already whitelisted" in lowered
                else:
                    confirmed = (
                        "removed " in lowered and "whitelist" in lowered
                    ) or "not whitelisted" in lowered
                return {
                    "server": server,
                    "status": "confirmed" if confirmed else "unknown",
                    "reply": reply,
                }
            except Exception:
                logger.warning("Failed to modify whitelist for server %s", server)
                return {"server": server, "status": "failed", "reply": "执行失败"}

        results = await asyncio.gather(*(change(server) for server in servers))
        confirmed = [item for item in results if item["status"] == "confirmed"]
        all_confirmed = len(confirmed) == len(servers) and not discovery_error
        cache_status = "未修改"
        if (action == "add" and confirmed) or (action == "remove" and all_confirmed):
            try:

                def update_cache():
                    with sqlite3.connect(self.database_path) as conn:
                        if action == "add":
                            existing = conn.execute(
                                "SELECT 1 FROM user_profile WHERE username=?",
                                (username,),
                            ).fetchone()
                            if not existing:
                                conn.execute(
                                    "INSERT INTO user_profile(username) VALUES (?)",
                                    (username,),
                                )
                        else:
                            conn.execute(
                                "DELETE FROM user_profile WHERE username=?", (username,)
                            )

                await asyncio.to_thread(update_cache)
                cache_status = "已同步"
            except sqlite3.Error:
                logger.exception("Failed to synchronize whitelist cache")
                cache_status = "同步失败"
        return json_response(
            {
                "servers": results,
                "complete": all_confirmed,
                "discovery_error": discovery_error,
                "cache_status": cache_status,
            }
        )

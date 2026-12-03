import asyncio
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from astrbot.api import logger
from astrbot.api.web import error_response, json_response, request


class ViewApi:
    def __init__(self, context, database_path: Path):
        self.context = context
        self.database_path = database_path

    def register(self) -> None:
        self.context.register_web_api(
            "/astrbot_plugin_mc_admin/locations",
            self.locations,
            ["GET", "POST"],
            "Manage Minecraft locations",
        )
        self.context.register_web_api(
            "/astrbot_plugin_mc_admin/command-logs",
            self.command_logs,
            ["GET"],
            "List command usage",
        )
        self.context.register_web_api(
            "/astrbot_plugin_mc_admin/command-logs/<entry_id>",
            self.command_log_detail,
            ["GET"],
            "View command usage",
        )

    async def command_logs(self):
        dashboard = self.context.get_config().get("dashboard", {})
        if not request.username or request.username != dashboard.get("username"):
            return error_response("需要 Dashboard 管理员权限", status_code=403)
        try:
            page = int(request.query.get("page", "1"))
            limit = int(request.query.get("limit", "50"))
        except ValueError:
            return error_response("分页参数无效")
        command_type = request.query.get("type", "")
        server = request.query.get("server", "").strip()
        sender = request.query.get("sender", "").strip()
        start = request.query.get("from", "")
        end = request.query.get("to", "")
        if page < 1 or page > 1000000 or limit < 1 or limit > 100:
            return error_response("分页参数无效")
        if command_type not in {"", "mc_command", "mcdr"}:
            return error_response("命令类型无效")
        try:
            start_date = date.fromisoformat(start) if start else None
            end_date = date.fromisoformat(end) if end else None
            if start_date and end_date and start_date > end_date:
                return error_response("日期范围无效")
            end_exclusive = (
                (end_date + timedelta(days=1)).isoformat() if end_date else None
            )
        except (ValueError, OverflowError):
            return error_response("日期格式无效")
        conditions = ["1=1"]
        params = []
        if command_type:
            conditions.append("command_type=?")
            params.append(command_type)
        if server:
            conditions.append("server_name LIKE ?")
            params.append(f"%{server}%")
        if sender:
            conditions.append("(sender_name LIKE ? OR sender_id LIKE ?)")
            params.extend((f"%{sender}%", f"%{sender}%"))
        if start_date:
            conditions.append("created_at>=?")
            params.append(start_date.isoformat())
        if end_exclusive:
            conditions.append("created_at<?")
            params.append(end_exclusive)
        where = " AND ".join(conditions)
        try:

            def query():
                with sqlite3.connect(self.database_path) as conn:
                    conn.row_factory = sqlite3.Row
                    total = conn.execute(
                        f"SELECT COUNT(*) FROM command_log WHERE {where}", params
                    ).fetchone()[0]
                    rows = conn.execute(
                        "SELECT id,created_at,platform,group_id,sender_id,sender_name,"
                        "command_type,server_name,status,substr(command,1,160) AS command_preview "
                        f"FROM command_log WHERE {where} ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
                        (*params, limit, (page - 1) * limit),
                    ).fetchall()
                    return {"items": [dict(row) for row in rows], "total": total}

            return json_response(await asyncio.to_thread(query))
        except sqlite3.Error:
            logger.exception("Failed to query command log")
            return error_response("命令日志查询失败", status_code=500)

    async def command_log_detail(self, entry_id: str):
        dashboard = self.context.get_config().get("dashboard", {})
        if not request.username or request.username != dashboard.get("username"):
            return error_response("需要 Dashboard 管理员权限", status_code=403)
        if not entry_id.isdecimal() or len(entry_id) > 18 or int(entry_id) < 1:
            return error_response("日志 ID 无效")
        try:

            def query():
                with sqlite3.connect(self.database_path) as conn:
                    conn.row_factory = sqlite3.Row
                    row = conn.execute(
                        "SELECT * FROM command_log WHERE id=?", (int(entry_id),)
                    ).fetchone()
                    return dict(row) if row else None

            result = await asyncio.to_thread(query)
            return (
                json_response(result)
                if result
                else error_response("日志不存在", status_code=404)
            )
        except sqlite3.Error:
            logger.exception("Failed to query command log entry")
            return error_response("命令日志查询失败", status_code=500)

    async def locations(self):
        username = request.username
        dashboard = self.context.get_config().get("dashboard", {})
        if not username or username != dashboard.get("username"):
            return error_response("需要 Dashboard 管理员权限", status_code=403)

        if request.method == "GET":
            try:
                page = int(request.query.get("page", "1"))
                limit = int(request.query.get("limit", "50"))
            except ValueError:
                return error_response("分页参数无效")
            if page < 1 or page > 1000000 or limit < 1 or limit > 100:
                return error_response("分页参数无效")
            search = request.query.get("search", "").strip()
            try:

                def query():
                    with sqlite3.connect(self.database_path) as conn:
                        conn.row_factory = sqlite3.Row
                        where = "WHERE name LIKE ?"
                        params = (f"%{search}%",)
                        total = conn.execute(
                            f"SELECT COUNT(*) FROM location {where}", params
                        ).fetchone()[0]
                        rows = conn.execute(
                            f"SELECT id, name, overworld, nether, end FROM location {where} "
                            "ORDER BY name, id LIMIT ? OFFSET ?",
                            (*params, limit, (page - 1) * limit),
                        ).fetchall()
                        return {"items": [dict(row) for row in rows], "total": total}

                return json_response(await asyncio.to_thread(query))
            except sqlite3.Error:
                logger.exception("Failed to query locations")
                return error_response("坐标查询失败", status_code=500)

        payload = await request.json()
        if not isinstance(payload, dict):
            return error_response("请求格式无效")
        action = payload.get("action")
        if not isinstance(action, str) or action not in {"create", "update", "delete"}:
            return error_response("操作无效")
        location_id = payload.get("id")
        if action != "create" and (
            not isinstance(location_id, int)
            or isinstance(location_id, bool)
            or location_id < 1
        ):
            return error_response("坐标 ID 无效")
        raw_name = payload.get("name")
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        coordinates: list[str] = []
        if action != "delete":
            if not name:
                return error_response("请输入位置名称")
            for key in ("overworld", "nether", "end"):
                value = payload.get(key)
                if not isinstance(value, str):
                    return error_response("坐标格式无效")
                coordinates.append(value)
                if value.strip():
                    parts = value.split()
                    if len(parts) != 3:
                        return error_response("坐标必须包含三个整数")
                    try:
                        tuple(int(part) for part in parts)
                    except ValueError:
                        return error_response("坐标必须包含三个整数")
            if not any(value.strip() for value in coordinates):
                return error_response("至少填写一个维度的坐标")

        try:

            def mutate():
                with sqlite3.connect(self.database_path) as conn:
                    if action == "create":
                        cursor = conn.execute(
                            "INSERT INTO location (name, overworld, nether, end) VALUES (?, ?, ?, ?)",
                            (
                                name,
                                *[value.strip() or None for value in coordinates],
                            ),
                        )
                    elif action == "update":
                        cursor = conn.execute(
                            "UPDATE location SET name = ?, overworld = ?, nether = ?, end = ? WHERE id = ?",
                            (
                                name,
                                *[value.strip() or None for value in coordinates],
                                location_id,
                            ),
                        )
                    else:
                        cursor = conn.execute(
                            "DELETE FROM location WHERE id = ?", (location_id,)
                        )
                    return cursor.rowcount

            changed = await asyncio.to_thread(mutate)
            if not changed:
                return error_response("位置不存在", status_code=404)
            return json_response({"saved": True})
        except sqlite3.IntegrityError:
            return error_response("位置名称已存在", status_code=409)
        except sqlite3.Error:
            logger.exception("Failed to modify location")
            return error_response("坐标保存失败", status_code=500)

import asyncio
import json
import secrets
import sqlite3
import tempfile
from pathlib import Path

from cachetools import TTLCache
from openpyxl import Workbook
from starlette.background import BackgroundTask

from astrbot.api import logger
from astrbot.api.web import (
    PluginUploadFile,
    error_response,
    file_response,
    json_response,
    request,
)
from astrbot.core.utils.astrbot_path import get_astrbot_temp_path
from astrbot.core.utils.upload import UploadTooLargeError


class ProjectViewApi:
    def __init__(self, context, database_path: Path, task_utils):
        self.context = context
        self.database_path = database_path
        self.task_utils = task_utils
        self.pending = TTLCache[str, dict[str, str]](maxsize=256, ttl=600)

    def register(self):
        prefix = "/astrbot_plugin_mc_admin"
        self.context.register_web_api(
            f"{prefix}/projects", self.projects, ["GET", "POST"], "Manage projects"
        )
        self.context.register_web_api(
            f"{prefix}/projects/import/<token>",
            self.import_project,
            ["POST"],
            "Import project materials",
        )
        self.context.register_web_api(
            f"{prefix}/projects/<project_id>/materials",
            self.materials,
            ["GET", "POST"],
            "Manage project materials",
        )
        self.context.register_web_api(
            f"{prefix}/projects/<project_id>/export",
            self.export,
            ["GET"],
            "Export project materials",
        )
        with sqlite3.connect(self.database_path) as conn:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_material_task_number "
                "ON material(task_id, number, id)"
            )

    def authorized(self):
        dashboard = self.context.get_config().get("dashboard", {})
        return bool(request.username and request.username == dashboard.get("username"))

    async def projects(self):
        if not self.authorized():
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
                        pattern = f"%{search}%"
                        total = conn.execute(
                            "SELECT COUNT(*) FROM task WHERE name LIKE ?", (pattern,)
                        ).fetchone()[0]
                        rows = conn.execute(
                            """
                            SELECT t.id, t.name, t.dimension, t.location, t.create_user,
                              (SELECT COUNT(*) FROM material m WHERE m.task_id=t.id) AS material_count,
                              (SELECT COUNT(*) FROM material m WHERE m.task_id=t.id
                               AND m.commit_count>=m.total) AS completed_count
                            FROM task t WHERE t.name LIKE ?
                            ORDER BY t.id DESC LIMIT ? OFFSET ?
                            """,
                            (pattern, limit, (page - 1) * limit),
                        ).fetchall()
                        return {"items": [dict(row) for row in rows], "total": total}

                return json_response(await asyncio.to_thread(query))
            except sqlite3.Error:
                logger.exception("Failed to query projects")
                return error_response("工程查询失败", status_code=500)

        payload = await request.json()
        if not isinstance(payload, dict):
            return error_response("请求格式无效")
        action = payload.get("action")
        if not isinstance(action, str) or action not in {"prepare", "update", "delete"}:
            return error_response("操作无效")
        project_id = payload.get("id")
        if action != "prepare" and (
            not isinstance(project_id, int)
            or isinstance(project_id, bool)
            or project_id <= 0
        ):
            return error_response("工程 ID 无效")
        raw_name = payload.get("name")
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        dimension = payload.get("dimension")
        location = payload.get("location")
        if action != "delete":
            if not name or len(name) > 128:
                return error_response("工程名称无效")
            if dimension not in ("0", "1", "2") or not isinstance(location, str):
                return error_response("维度或坐标无效")
            valid, message = self.task_utils.validate_coordinates(location)
            if not valid:
                return error_response(message)
        if action == "prepare":
            username = request.username
            if (
                not username
                or not isinstance(dimension, str)
                or not isinstance(location, str)
            ):
                return error_response("请求格式无效")
            token = secrets.token_urlsafe(24)
            self.pending[token] = {
                "username": username,
                "name": name,
                "dimension": dimension,
                "location": location,
            }
            return json_response({"token": token})

        try:

            def mutate():
                with sqlite3.connect(self.database_path) as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if action == "delete":
                        changed = conn.execute(
                            "DELETE FROM task WHERE id=?", (project_id,)
                        ).rowcount
                        if changed:
                            conn.execute(
                                "DELETE FROM material WHERE task_id=?", (project_id,)
                            )
                    else:
                        duplicate = conn.execute(
                            "SELECT 1 FROM task WHERE name=? AND id<>?",
                            (name, project_id),
                        ).fetchone()
                        if duplicate:
                            return "duplicate"
                        changed = conn.execute(
                            "UPDATE task SET name=?, dimension=?, location=? WHERE id=?",
                            (name, dimension, location, project_id),
                        ).rowcount
                    return "ok" if changed else "missing"

            outcome = await asyncio.to_thread(mutate)
            if outcome == "duplicate":
                return error_response("工程名称已存在", status_code=409)
            if outcome == "missing":
                return error_response("工程不存在", status_code=404)
            return json_response({"saved": True})
        except sqlite3.Error:
            logger.exception("Failed to modify project")
            return error_response("工程保存失败", status_code=500)

    async def import_project(self, token: str):
        if not self.authorized():
            return error_response("需要 Dashboard 管理员权限", status_code=403)
        pending = self.pending.get(token)
        if not pending or pending["username"] != request.username:
            return error_response("上传已过期，请重新创建", status_code=404)
        upload = (await request.files()).get("file")
        if not isinstance(upload, PluginUploadFile):
            return error_response("请选择材料文件")
        suffix = Path(upload.filename or "").suffix.lower()
        if suffix not in {".txt", ".csv", ".litematic"}:
            return error_response("仅支持 txt、csv、litematic 文件")
        self.pending.pop(token, None)
        temp_dir = Path(get_astrbot_temp_path())
        temp_dir.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=temp_dir) as directory:
                path = Path(directory) / f"materials{suffix}"
                await upload.save(path, max_bytes=50 * 1024 * 1024)
                ok, rows = await asyncio.to_thread(
                    self.task_utils.file_parser.parse, str(path), 0
                )
                if not ok:
                    return error_response("材料文件解析失败")

                def save():
                    with sqlite3.connect(self.database_path) as conn:
                        conn.execute("BEGIN IMMEDIATE")
                        if conn.execute(
                            "SELECT 1 FROM task WHERE name=?", (pending["name"],)
                        ).fetchone():
                            return None
                        cursor = conn.execute(
                            "INSERT INTO task(name, location, dimension, create_user, create_user_id) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (
                                pending["name"],
                                pending["location"],
                                pending["dimension"],
                                pending["username"],
                                f"dashboard:{pending['username']}",
                            ),
                        )
                        project_id = cursor.lastrowid
                        conn.executemany(
                            "INSERT INTO material(name,name_id,total,recipient,commit_count,number,task_id) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?)",
                            ((*row[:-1], project_id) for row in rows),
                        )
                        return project_id

                project_id = await asyncio.to_thread(save)
                if project_id is None:
                    return error_response("工程名称已存在", status_code=409)
                return json_response({"id": project_id})
        except UploadTooLargeError:
            return error_response("文件超过 50 MB", status_code=413)
        except (sqlite3.Error, OSError):
            logger.exception("Failed to import project")
            return error_response("工程导入失败", status_code=500)

    async def materials(self, project_id: str):
        if not self.authorized():
            return error_response("需要 Dashboard 管理员权限", status_code=403)
        if not project_id.isdecimal() or len(project_id) > 18 or int(project_id) < 1:
            return error_response("工程 ID 无效")
        project_number = int(project_id)
        if request.method == "GET":
            try:
                page = int(request.query.get("page", "1"))
                limit = int(request.query.get("limit", "50"))
            except ValueError:
                return error_response("筛选或分页参数无效")
            state = request.query.get("state", "all")
            search = request.query.get("search", "").strip()
            if (
                page < 1
                or page > 1000000
                or limit < 1
                or limit > 100
                or state not in {"all", "complete", "incomplete"}
            ):
                return error_response("筛选或分页参数无效")
            try:

                def query():
                    with sqlite3.connect(self.database_path) as conn:
                        conn.row_factory = sqlite3.Row
                        project = conn.execute(
                            "SELECT id,name,dimension,location,create_user FROM task WHERE id=?",
                            (project_number,),
                        ).fetchone()
                        if project is None:
                            return None
                        where = "task_id=? AND (name LIKE ? OR name_id LIKE ?)"
                        if state == "complete":
                            where += " AND commit_count>=total"
                        elif state == "incomplete":
                            where += " AND commit_count<total"
                        params = (project_number, f"%{search}%", f"%{search}%")
                        total = conn.execute(
                            f"SELECT COUNT(*) FROM material WHERE {where}", params
                        ).fetchone()[0]
                        rows = conn.execute(
                            f"SELECT id,name,name_id,total,recipient,commit_count,number,location "
                            f"FROM material WHERE {where} ORDER BY number,id LIMIT ? OFFSET ?",
                            (*params, limit, (page - 1) * limit),
                        ).fetchall()
                        return {
                            "project": dict(project),
                            "items": [dict(row) for row in rows],
                            "total": total,
                        }

                result = await asyncio.to_thread(query)
                if result:
                    for material in result["items"]:
                        material["image_url"] = (
                            self.task_utils.image_utils._get_material_image_url(
                                material["name_id"] or ""
                            )
                        )
                return (
                    json_response(result)
                    if result
                    else error_response("工程不存在", status_code=404)
                )
            except sqlite3.Error:
                logger.exception("Failed to query project materials")
                return error_response("材料查询失败", status_code=500)

        payload = await request.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str) or payload["action"] not in {
            "claim",
            "commit",
        }:
            return error_response("请求格式无效")
        material_id = payload.get("id")
        if (
            not isinstance(material_id, int)
            or isinstance(material_id, bool)
            or material_id < 1
        ):
            return error_response("材料 ID 无效")
        action = payload["action"]
        recipient = payload.get("recipient")
        count = payload.get("count")
        unit = payload.get("unit")
        location = payload.get("location")
        recipient_name = ""
        amount = 0
        location_name = ""
        if action == "claim" and (
            not isinstance(recipient, str) or not recipient.strip()
        ):
            return error_response("请输入认领人")
        if action == "claim" and isinstance(recipient, str):
            recipient_name = recipient.strip()
        if action == "commit" and (
            not isinstance(count, int)
            or isinstance(count, bool)
            or count <= 0
            or count > (2**63 - 1) // 1728
            or not isinstance(unit, str)
            or unit not in {"个", "组", "盒"}
            or not isinstance(location, str)
            or not location.strip()
        ):
            return error_response("材料数量或存放位置无效")
        if (
            action == "commit"
            and isinstance(count, int)
            and isinstance(unit, str)
            and isinstance(location, str)
        ):
            amount = count * {"个": 1, "组": 64, "盒": 1728}[unit]
            location_name = location.strip()
        try:

            def mutate():
                with sqlite3.connect(self.database_path) as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute(
                        "SELECT commit_count,total,location FROM material WHERE id=? AND task_id=?",
                        (material_id, project_number),
                    ).fetchone()
                    if row is None:
                        return "missing"
                    if action == "claim":
                        conn.execute(
                            "UPDATE material SET recipient=? WHERE id=?",
                            (recipient_name, material_id),
                        )
                    else:
                        if int(row[0]) >= int(row[1]):
                            return "complete"
                        if int(row[0]) + amount > 2**63 - 1:
                            return "overflow"
                        locations = json.loads(row[2]) if row[2] else []
                        if not isinstance(locations, list):
                            raise ValueError("Invalid material locations")
                        locations.append(location_name)
                        conn.execute(
                            "UPDATE material SET commit_count=?,location=? WHERE id=?",
                            (
                                int(row[0]) + amount,
                                json.dumps(locations, ensure_ascii=False),
                                material_id,
                            ),
                        )
                    return "ok"

            outcome = await asyncio.to_thread(mutate)
            if outcome == "missing":
                return error_response("材料不存在", status_code=404)
            if outcome == "complete":
                return error_response("材料已经完成", status_code=409)
            if outcome == "overflow":
                return error_response("提交数量过大")
            return json_response({"saved": True})
        except (sqlite3.Error, ValueError, TypeError):
            logger.exception("Failed to modify project material")
            return error_response("材料保存失败", status_code=500)

    async def export(self, project_id: str):
        if not self.authorized():
            return error_response("需要 Dashboard 管理员权限", status_code=403)
        if not project_id.isdecimal() or len(project_id) > 18 or int(project_id) < 1:
            return error_response("工程 ID 无效")
        temp_dir = Path(get_astrbot_temp_path())
        temp_dir.mkdir(parents=True, exist_ok=True)
        try:

            def create():
                with sqlite3.connect(self.database_path) as conn:
                    project = conn.execute(
                        "SELECT name FROM task WHERE id=?", (int(project_id),)
                    ).fetchone()
                    if project is None:
                        return None
                    workbook = Workbook(write_only=True)
                    sheet = workbook.create_sheet("材料")
                    sheet.append(
                        ["编号", "材料", "ID", "总数", "已提交", "认领人", "位置"]
                    )
                    for row in conn.execute(
                        "SELECT number,name,name_id,total,commit_count,recipient,location "
                        "FROM material WHERE task_id=? ORDER BY number,id",
                        (int(project_id),),
                    ):
                        sheet.append(
                            [
                                "'" + value
                                if isinstance(value, str)
                                and value.startswith(("=", "+", "-", "@"))
                                else value
                                for value in row
                            ]
                        )
                    with tempfile.NamedTemporaryFile(
                        dir=temp_dir, suffix=".xlsx", delete=False
                    ) as file:
                        path = Path(file.name)
                    try:
                        workbook.save(path)
                    except Exception:
                        path.unlink(missing_ok=True)
                        raise
                    return path

            path = await asyncio.to_thread(create)
            if path is None:
                return error_response("工程不存在", status_code=404)
            response = file_response(path, filename=f"project-{project_id}.xlsx")
            response.background = BackgroundTask(path.unlink, missing_ok=True)
            return response
        except (sqlite3.Error, OSError, ValueError):
            logger.exception("Failed to export project")
            return error_response("工程导出失败", status_code=500)

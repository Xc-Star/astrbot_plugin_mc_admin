import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from wireup import injectable

from astrbot.api import logger
from astrbot.api.star import StarTools
from astrbot.core.utils.astrbot_path import get_astrbot_data_path


@injectable
class DbUtils:
    def __init__(self):
        database_path = (
            StarTools.get_data_dir("astrbot_plugin_mc_admin") / "mc_admin.db"
        )
        legacy_path = Path.cwd() / "data" / "mc_admin.db"
        if not legacy_path.exists():
            legacy_path = Path(get_astrbot_data_path()) / "mc_admin.db"
        if not database_path.exists() and legacy_path.exists():
            with tempfile.TemporaryDirectory(dir=database_path.parent) as directory:
                temporary_path = Path(directory) / "mc_admin.db"
                with closing(
                    sqlite3.connect(f"{legacy_path.as_uri()}?mode=ro", uri=True)
                ) as source:
                    with closing(sqlite3.connect(temporary_path)) as destination:
                        source.backup(destination)
                temporary_path.replace(database_path)
            logger.info("Copied the legacy MC Admin database to %s", database_path)
        self.db_conn = sqlite3.connect(database_path, check_same_thread=False)
        # 初始化数据表
        cur = self.db_conn.cursor()
        try:
            create_tableL_task_sql = """
            CREATE TABLE IF NOT EXISTS "task" (
                "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                "name" TEXT NOT NULL,
                "location" TEXT NOT NULL,
                "dimension" TEXT NOT NULL,
                "create_user" TEXT NOT NULL,
                "create_user_id" TEXT NOT NULL
            );
            """
            create_tableL_material_sql = """
            CREATE TABLE IF NOT EXISTS "material" (
              "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
              "name" TEXT,
              "name_id" text,
              "total" integer,
              "recipient" TEXT,
              "commit_count" integer,
              "number" INTEGER,
              "task_id" INTEGER,
              "location" TEXT
            );
            """
            create_table_location_sql = """
            CREATE TABLE IF NOT EXISTS "location" (
              "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
              "name" TEXT NOT NULL UNIQUE,
              "overworld" TEXT,
              "nether" TEXT,
              "end" TEXT
            );
            """
            create_table_user_profile = """
            CREATE TABLE IF NOT EXISTS "user_profile" (
              "username" TEXT,
              "uuid" TEXT
            );
            """
            cur.execute(create_tableL_task_sql)
            cur.execute(create_tableL_material_sql)
            cur.execute(create_table_location_sql)
            cur.execute(create_table_user_profile)
        except Exception:
            logger.error("数据库创建失败")

    def get_conn(self):
        return self.db_conn

    def close(self):
        self.db_conn.close()

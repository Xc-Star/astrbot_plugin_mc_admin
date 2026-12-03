import sqlite3
from pathlib import Path


class CommandLog:
    def __init__(self, database_path: str):
        self.database_path = Path(database_path)

    def initialize(self) -> None:
        with sqlite3.connect(self.database_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS command_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                    platform TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    sender_id TEXT NOT NULL,
                    sender_name TEXT NOT NULL,
                    command_type TEXT NOT NULL,
                    server_name TEXT NOT NULL,
                    command TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reply TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_command_log_created "
                "ON command_log(created_at DESC, id DESC)"
            )

    def start(
        self,
        platform: str,
        group_id: str,
        sender_id: str,
        sender_name: str,
        command_type: str,
        server_name: str,
        command: str,
    ) -> int:
        with sqlite3.connect(self.database_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO command_log
                    (platform, group_id, sender_id, sender_name, command_type,
                     server_name, command, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    platform,
                    group_id,
                    sender_id,
                    sender_name,
                    command_type,
                    server_name,
                    command,
                ),
            )
            if cursor.lastrowid is None:
                raise sqlite3.DatabaseError("Command log entry was not created")
            return cursor.lastrowid

    def finish(self, entry_id: int, status: str, reply: str) -> None:
        with sqlite3.connect(self.database_path) as conn:
            cursor = conn.execute(
                "UPDATE command_log SET status = ?, reply = ? WHERE id = ?",
                (status, reply, entry_id),
            )
            if cursor.rowcount != 1:
                raise sqlite3.DatabaseError("Command log entry was not found")

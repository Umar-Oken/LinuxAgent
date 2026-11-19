"""Private local SQLite history for the desktop conversation interface."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from core.config import get_data_dir

_MAX_MESSAGE_CHARS = 20_000
_MAX_ACTIVITY_CHARS = 2_000


class DesktopHistory:
    """Persist bounded chat text and tool names, never tool arguments/results."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = (
            Path(path)
            if path is not None
            else get_data_dir() / "desktop-history.sqlite3"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        if self.path.is_symlink():
            raise ValueError("desktop history database must not be a symbolic link")
        connection = self._connect()
        try:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    message_id INTEGER PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id)
                        ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL CHECK (length(content) <= 20000),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity (
                    activity_id INTEGER PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id)
                        ON DELETE CASCADE,
                    label TEXT NOT NULL CHECK (length(label) <= 2000),
                    status TEXT NOT NULL CHECK (length(status) <= 32),
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS messages_conversation_idx
                    ON messages(conversation_id, message_id);
                CREATE INDEX IF NOT EXISTS activity_conversation_idx
                    ON activity(conversation_id, activity_id);
                """
            )
        finally:
            connection.close()
        os.chmod(self.path, 0o600)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = DELETE")
        return connection

    def create_conversation(self) -> str:
        identifier = str(uuid4())
        now = _now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO conversations VALUES (?, ?, ?)",
                (identifier, now, now),
            )
        return identifier

    def add_message(self, conversation_id: str, role: str, content: str) -> None:
        if role not in {"user", "assistant"}:
            raise ValueError("invalid message role")
        if (
            not isinstance(content, str)
            or not content.strip()
            or len(content) > _MAX_MESSAGE_CHARS
        ):
            raise ValueError("message must contain 1 to 20000 characters")
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) "
                "VALUES (?, ?, ?, ?)",
                (conversation_id, role, content, _now()),
            )
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (_now(), conversation_id),
            )

    def add_activity(self, conversation_id: str, label: str, status: str) -> None:
        if (
            not label
            or len(label) > _MAX_ACTIVITY_CHARS
            or not status
            or len(status) > 32
        ):
            raise ValueError("activity fields exceed their limits")
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO activity (conversation_id, label, status, created_at) "
                "VALUES (?, ?, ?, ?)",
                (conversation_id, label, status, _now()),
            )
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (_now(), conversation_id),
            )

    def finish_pending_activity(self, conversation_id: str, status: str) -> None:
        if not status or len(status) > 32:
            raise ValueError("status must contain 1 to 32 characters")
        with self._connect() as connection:
            connection.execute(
                "UPDATE activity SET status = ? "
                "WHERE conversation_id = ? AND status = 'running'",
                (status, conversation_id),
            )
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (_now(), conversation_id),
            )

    def update_activity(self, conversation_id: str, label: str, status: str) -> None:
        if (
            not label
            or len(label) > _MAX_ACTIVITY_CHARS
            or not status
            or len(status) > 32
        ):
            raise ValueError("activity fields exceed their limits")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE activity SET status = ?
                WHERE activity_id = (
                    SELECT activity_id FROM activity
                    WHERE conversation_id = ? AND label = ?
                    ORDER BY activity_id DESC LIMIT 1
                )
                """,
                (status, conversation_id, label),
            )
            if cursor.rowcount == 0:
                connection.execute(
                    "INSERT INTO activity (conversation_id, label, status, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (conversation_id, label, status, _now()),
                )
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (_now(), conversation_id),
            )

    def recent_conversations(self, limit: int = 50) -> list[dict[str, object]]:
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT c.conversation_id, c.created_at, c.updated_at,
                       (SELECT content FROM messages m
                        WHERE m.conversation_id = c.conversation_id AND m.role = 'user'
                        ORDER BY m.message_id LIMIT 1) AS request,
                       (SELECT status FROM activity a
                        WHERE a.conversation_id = c.conversation_id
                        ORDER BY a.activity_id DESC LIMIT 1) AS status
                FROM conversations c
                ORDER BY c.updated_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def load_conversation(self, conversation_id: str) -> dict[str, object] | None:
        with self._connect() as connection:
            conversation = connection.execute(
                "SELECT conversation_id, created_at, updated_at FROM conversations "
                "WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if conversation is None:
                return None
            messages = connection.execute(
                "SELECT role, content, created_at FROM messages "
                "WHERE conversation_id = ? ORDER BY message_id",
                (conversation_id,),
            ).fetchall()
            activity = connection.execute(
                "SELECT label, status, created_at FROM activity "
                "WHERE conversation_id = ? ORDER BY activity_id",
                (conversation_id,),
            ).fetchall()
        return {
            **dict(conversation),
            "messages": [dict(row) for row in messages],
            "activity": [dict(row) for row in activity],
        }

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            )
            return cursor.rowcount == 1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

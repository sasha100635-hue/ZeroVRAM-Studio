from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import DATA_DIR


CHAT_DB = DATA_DIR / "chats" / "yumiko_chats.db"
CHAT_ATTACHMENTS_DIR = DATA_DIR / "chats" / "attachments"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class ConversationSummary:
    id: int
    title: str
    created_at: str
    updated_at: str
    message_count: int


class ChatStore:
    def __init__(
        self,
        path: Path = CHAT_DB,
        attachments_root: Path = CHAT_ATTACHMENTS_DIR,
    ) -> None:
        self.path = path
        self.attachments_root = attachments_root
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.attachments_root.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS message_attachments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id INTEGER NOT NULL,
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(message_id) REFERENCES messages(id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conversation
                    ON messages(conversation_id, id);
                CREATE INDEX IF NOT EXISTS idx_conversations_updated
                    ON conversations(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_attachments_message
                    ON message_attachments(message_id, id);
                """
            )

    def create_conversation(self, title: str = "Новый чат") -> int:
        clean_title = title.strip() or "Новый чат"
        now = utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO conversations(title, created_at, updated_at)
                VALUES (?, ?, ?)
                """,
                (clean_title, now, now),
            )
            return int(cursor.lastrowid)

    def update_title(self, conversation_id: int, title: str) -> None:
        clean_title = title.strip() or "Новый чат"
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE conversations
                SET title = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_title, utc_now(), conversation_id),
            )

    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
    ) -> int:
        if role not in {"user", "assistant"}:
            raise ValueError(f"Unsupported chat role: {role}")

        clean_content = content.strip()
        if not clean_content:
            clean_content = "[Изображение]"

        now = utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO messages(
                    conversation_id,
                    role,
                    content,
                    created_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(conversation_id),
                    role,
                    clean_content,
                    now,
                ),
            )
            connection.execute(
                """
                UPDATE conversations
                SET updated_at = ?
                WHERE id = ?
                """,
                (now, int(conversation_id)),
            )
            return int(cursor.lastrowid)

    def add_attachment(
        self,
        message_id: int,
        original_name: str,
        stored_path: str,
        mime_type: str,
        size_bytes: int,
    ) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO message_attachments(
                    message_id,
                    original_name,
                    stored_path,
                    mime_type,
                    size_bytes,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    int(message_id),
                    original_name,
                    stored_path,
                    mime_type,
                    int(size_bytes),
                    utc_now(),
                ),
            )
            return int(cursor.lastrowid)

    def list_conversations(
        self,
        limit: int = 200,
    ) -> list[ConversationSummary]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    c.id,
                    c.title,
                    c.created_at,
                    c.updated_at,
                    COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC, c.id DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()

        return [
            ConversationSummary(
                id=int(row["id"]),
                title=str(row["title"]),
                created_at=str(row["created_at"]),
                updated_at=str(row["updated_at"]),
                message_count=int(row["message_count"]),
            )
            for row in rows
        ]

    def load_messages(
        self,
        conversation_id: int,
    ) -> list[dict[str, object]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, role, content, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                """,
                (int(conversation_id),),
            ).fetchall()

            messages: list[dict[str, object]] = []
            for row in rows:
                attachments = connection.execute(
                    """
                    SELECT
                        original_name,
                        stored_path,
                        mime_type,
                        size_bytes
                    FROM message_attachments
                    WHERE message_id = ?
                    ORDER BY id ASC
                    """,
                    (int(row["id"]),),
                ).fetchall()

                messages.append(
                    {
                        "id": int(row["id"]),
                        "role": str(row["role"]),
                        "content": str(row["content"]),
                        "created_at": str(row["created_at"]),
                        "attachments": [
                            {
                                "original_name": str(item["original_name"]),
                                "stored_path": str(item["stored_path"]),
                                "mime_type": str(item["mime_type"]),
                                "size_bytes": int(item["size_bytes"]),
                            }
                            for item in attachments
                        ],
                    }
                )

        return messages

    def delete_conversation(self, conversation_id: int) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM conversations WHERE id = ?",
                (int(conversation_id),),
            )

        folder = self.attachments_root / str(int(conversation_id))
        shutil.rmtree(folder, ignore_errors=True)

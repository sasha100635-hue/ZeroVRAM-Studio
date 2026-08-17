from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from services.workspace_database import WORKSPACE_DB, connect, initialize, utc_now


@dataclass(frozen=True)
class ActionLog:
    id: int
    command: str
    action_type: str
    summary: str
    payload: dict
    result: str
    status: str
    conversation_id: int | None
    created_at: str


class ActionStore:
    def __init__(self, path: Path = WORKSPACE_DB) -> None:
        self.path = path
        initialize(self.path)

    def add(
        self,
        command: str,
        action_type: str,
        summary: str,
        payload: dict,
        result: str,
        status: str = "completed",
        conversation_id: int | None = None,
    ) -> int:
        if status not in {"proposed", "completed", "failed", "cancelled"}:
            raise ValueError(f"Неизвестный статус действия: {status}")
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO action_log(
                    command, action_type, summary, payload_json,
                    result, status, conversation_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    command.strip(),
                    action_type,
                    summary.strip(),
                    json.dumps(payload, ensure_ascii=False),
                    result.strip(),
                    status,
                    int(conversation_id) if conversation_id is not None else None,
                    utc_now(),
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def list(self, limit: int = 300) -> list[ActionLog]:
        with connect(self.path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM action_log
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        result = []
        for row in rows:
            try:
                payload = json.loads(str(row["payload_json"]))
            except json.JSONDecodeError:
                payload = {}
            result.append(
                ActionLog(
                    id=int(row["id"]),
                    command=str(row["command"]),
                    action_type=str(row["action_type"]),
                    summary=str(row["summary"]),
                    payload=payload if isinstance(payload, dict) else {},
                    result=str(row["result"]),
                    status=str(row["status"]),
                    conversation_id=(
                        int(row["conversation_id"])
                        if row["conversation_id"] is not None
                        else None
                    ),
                    created_at=str(row["created_at"]),
                )
            )
        return result

    def clear(self) -> None:
        with connect(self.path) as connection:
            connection.execute("DELETE FROM action_log")
            connection.commit()

    def stats(self) -> dict[str, int]:
        with connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(status = 'completed') AS completed,
                    SUM(status = 'failed') AS failed
                FROM action_log
                """
            ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "completed": int(row["completed"] or 0),
            "failed": int(row["failed"] or 0),
        }

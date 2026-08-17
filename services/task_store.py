from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from services.workspace_database import (
    PRIORITIES,
    TASK_STATUSES,
    WORKSPACE_DB,
    connect,
    initialize,
    utc_now,
)


@dataclass(frozen=True)
class Task:
    id: int
    project_id: int | None
    project_name: str
    title: str
    details: str
    status: str
    priority: str
    due_date: str | None
    created_at: str
    updated_at: str
    completed_at: str | None


class TaskStore:
    def __init__(self, path: Path = WORKSPACE_DB) -> None:
        self.path = path
        initialize(self.path)

    def create(
        self,
        title: str,
        project_id: int | None = None,
        details: str = "",
        status: str = "todo",
        priority: str = "normal",
        due_date: str | None = None,
    ) -> int:
        clean_title = self._clean_title(title)
        self._validate_status(status)
        self._validate_priority(priority)
        clean_due = self._clean_due_date(due_date)
        now = utc_now()
        completed_at = now if status == "done" else None

        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO tasks(
                    project_id,
                    title,
                    details,
                    status,
                    priority,
                    due_date,
                    created_at,
                    updated_at,
                    completed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(project_id) if project_id is not None else None,
                    clean_title,
                    details.strip(),
                    status,
                    priority,
                    clean_due,
                    now,
                    now,
                    completed_at,
                ),
            )
            self._touch_project(connection, project_id)
            return int(cursor.lastrowid)

    def update(
        self,
        task_id: int,
        title: str,
        project_id: int | None = None,
        details: str = "",
        status: str = "todo",
        priority: str = "normal",
        due_date: str | None = None,
    ) -> None:
        clean_title = self._clean_title(title)
        self._validate_status(status)
        self._validate_priority(priority)
        clean_due = self._clean_due_date(due_date)
        now = utc_now()

        with connect(self.path) as connection:
            old = connection.execute(
                "SELECT project_id, completed_at FROM tasks WHERE id = ?",
                (int(task_id),),
            ).fetchone()
            if old is None:
                raise KeyError(f"Задача не найдена: {task_id}")

            completed_at = old["completed_at"]
            if status == "done" and not completed_at:
                completed_at = now
            elif status != "done":
                completed_at = None

            connection.execute(
                """
                UPDATE tasks
                SET
                    project_id = ?,
                    title = ?,
                    details = ?,
                    status = ?,
                    priority = ?,
                    due_date = ?,
                    updated_at = ?,
                    completed_at = ?
                WHERE id = ?
                """,
                (
                    int(project_id) if project_id is not None else None,
                    clean_title,
                    details.strip(),
                    status,
                    priority,
                    clean_due,
                    now,
                    completed_at,
                    int(task_id),
                ),
            )
            self._touch_project(connection, old["project_id"])
            self._touch_project(connection, project_id)

    def delete(self, task_id: int) -> None:
        with connect(self.path) as connection:
            row = connection.execute(
                "SELECT project_id FROM tasks WHERE id = ?",
                (int(task_id),),
            ).fetchone()
            connection.execute(
                "DELETE FROM tasks WHERE id = ?",
                (int(task_id),),
            )
            if row:
                self._touch_project(connection, row["project_id"])

    def get(self, task_id: int) -> Task | None:
        with connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT
                    t.*,
                    COALESCE(p.name, '') AS project_name
                FROM tasks t
                LEFT JOIN projects p ON p.id = t.project_id
                WHERE t.id = ?
                """,
                (int(task_id),),
            ).fetchone()
        return self._row_to_task(row) if row else None

    def list(
        self,
        query: str = "",
        project_id: int | None = None,
        status: str = "all",
    ) -> list[Task]:
        where: list[str] = []
        values: list[object] = []

        clean_query = query.strip()
        if clean_query:
            where.append(
                "(t.title LIKE ? OR t.details LIKE ? OR p.name LIKE ?)"
            )
            pattern = f"%{clean_query}%"
            values.extend([pattern, pattern, pattern])

        if project_id is not None:
            where.append("t.project_id = ?")
            values.append(int(project_id))

        if status != "all":
            self._validate_status(status)
            where.append("t.status = ?")
            values.append(status)

        clause = " WHERE " + " AND ".join(where) if where else ""

        with connect(self.path) as connection:
            rows = connection.execute(
                f"""
                SELECT
                    t.*,
                    COALESCE(p.name, '') AS project_name
                FROM tasks t
                LEFT JOIN projects p ON p.id = t.project_id
                {clause}
                ORDER BY
                    CASE t.status
                        WHEN 'in_progress' THEN 0
                        WHEN 'todo' THEN 1
                        WHEN 'done' THEN 2
                        ELSE 3
                    END,
                    CASE t.priority
                        WHEN 'critical' THEN 0
                        WHEN 'high' THEN 1
                        WHEN 'normal' THEN 2
                        ELSE 3
                    END,
                    CASE WHEN t.due_date IS NULL THEN 1 ELSE 0 END,
                    t.due_date ASC,
                    t.updated_at DESC
                """,
                values,
            ).fetchall()

        return [self._row_to_task(row) for row in rows]

    def mark_done(self, task_id: int) -> None:
        task = self.get(task_id)
        if task is None:
            raise KeyError(f"Задача не найдена: {task_id}")
        self.update(
            task_id=task.id,
            title=task.title,
            project_id=task.project_id,
            details=task.details,
            status="done",
            priority=task.priority,
            due_date=task.due_date,
        )

    def stats(self) -> dict[str, int]:
        with connect(self.path) as connection:
            rows = connection.execute(
                """
                SELECT status, COUNT(*) AS count
                FROM tasks
                GROUP BY status
                """
            ).fetchall()

        result = {
            "total": 0,
            "todo": 0,
            "in_progress": 0,
            "done": 0,
            "cancelled": 0,
        }
        for row in rows:
            result[str(row["status"])] = int(row["count"])
            result["total"] += int(row["count"])
        return result

    @staticmethod
    def _clean_title(value: str) -> str:
        clean = " ".join(value.split())
        if not clean:
            raise ValueError("Название задачи не может быть пустым.")
        if len(clean) > 240:
            raise ValueError("Название задачи слишком длинное.")
        return clean

    @staticmethod
    def _clean_due_date(value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        try:
            date.fromisoformat(clean)
        except ValueError as exc:
            raise ValueError(
                "Срок должен быть в формате ГГГГ-ММ-ДД."
            ) from exc
        return clean

    @staticmethod
    def _validate_status(value: str) -> None:
        if value not in TASK_STATUSES:
            raise ValueError(f"Неизвестный статус задачи: {value}")

    @staticmethod
    def _validate_priority(value: str) -> None:
        if value not in PRIORITIES:
            raise ValueError(f"Неизвестный приоритет: {value}")

    @staticmethod
    def _touch_project(connection, project_id) -> None:
        if project_id is None:
            return
        connection.execute(
            """
            UPDATE projects
            SET updated_at = ?
            WHERE id = ?
            """,
            (utc_now(), int(project_id)),
        )

    @staticmethod
    def _row_to_task(row) -> Task:
        return Task(
            id=int(row["id"]),
            project_id=(
                int(row["project_id"])
                if row["project_id"] is not None
                else None
            ),
            project_name=str(row["project_name"]),
            title=str(row["title"]),
            details=str(row["details"]),
            status=str(row["status"]),
            priority=str(row["priority"]),
            due_date=(
                str(row["due_date"])
                if row["due_date"]
                else None
            ),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            completed_at=(
                str(row["completed_at"])
                if row["completed_at"]
                else None
            ),
        )

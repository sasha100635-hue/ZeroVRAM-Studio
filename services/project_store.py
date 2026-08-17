from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from services.workspace_database import (
    PRIORITIES,
    PROJECT_STATUSES,
    WORKSPACE_DB,
    connect,
    initialize,
    utc_now,
)


@dataclass(frozen=True)
class Project:
    id: int
    name: str
    description: str
    notes: str
    status: str
    priority: str
    created_at: str
    updated_at: str
    task_total: int = 0
    task_done: int = 0


class ProjectStore:
    def __init__(self, path: Path = WORKSPACE_DB) -> None:
        self.path = path
        initialize(self.path)

    def create(
        self,
        name: str,
        description: str = "",
        notes: str = "",
        status: str = "active",
        priority: str = "normal",
    ) -> int:
        clean_name = self._clean_name(name)
        self._validate_status(status)
        self._validate_priority(priority)
        now = utc_now()

        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO projects(
                    name,
                    description,
                    notes,
                    status,
                    priority,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    description.strip(),
                    notes.strip(),
                    status,
                    priority,
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def update(
        self,
        project_id: int,
        name: str,
        description: str = "",
        notes: str = "",
        status: str = "active",
        priority: str = "normal",
    ) -> None:
        clean_name = self._clean_name(name)
        self._validate_status(status)
        self._validate_priority(priority)

        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                UPDATE projects
                SET
                    name = ?,
                    description = ?,
                    notes = ?,
                    status = ?,
                    priority = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_name,
                    description.strip(),
                    notes.strip(),
                    status,
                    priority,
                    utc_now(),
                    int(project_id),
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Проект не найден: {project_id}")

    def delete(self, project_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute(
                "DELETE FROM projects WHERE id = ?",
                (int(project_id),),
            )

    def get(self, project_id: int) -> Project | None:
        with connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT
                    p.*,
                    COUNT(t.id) AS task_total,
                    SUM(CASE WHEN t.status = 'done' THEN 1 ELSE 0 END)
                        AS task_done
                FROM projects p
                LEFT JOIN tasks t ON t.project_id = p.id
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (int(project_id),),
            ).fetchone()
        return self._row_to_project(row) if row else None

    def list(
        self,
        query: str = "",
        status: str = "all",
    ) -> list[Project]:
        where: list[str] = []
        values: list[object] = []

        clean_query = query.strip()
        if clean_query:
            where.append(
                "(p.name LIKE ? OR p.description LIKE ? OR p.notes LIKE ?)"
            )
            pattern = f"%{clean_query}%"
            values.extend([pattern, pattern, pattern])

        if status != "all":
            self._validate_status(status)
            where.append("p.status = ?")
            values.append(status)

        clause = " WHERE " + " AND ".join(where) if where else ""

        with connect(self.path) as connection:
            rows = connection.execute(
                f"""
                SELECT
                    p.*,
                    COUNT(t.id) AS task_total,
                    SUM(CASE WHEN t.status = 'done' THEN 1 ELSE 0 END)
                        AS task_done
                FROM projects p
                LEFT JOIN tasks t ON t.project_id = p.id
                {clause}
                GROUP BY p.id
                ORDER BY
                    CASE p.status
                        WHEN 'active' THEN 0
                        WHEN 'planned' THEN 1
                        WHEN 'paused' THEN 2
                        ELSE 3
                    END,
                    p.updated_at DESC,
                    p.id DESC
                """,
                values,
            ).fetchall()

        return [self._row_to_project(row) for row in rows]

    def stats(self) -> dict[str, int]:
        with connect(self.path) as connection:
            project_rows = connection.execute(
                """
                SELECT status, COUNT(*) AS count
                FROM projects
                GROUP BY status
                """
            ).fetchall()
            task_row = connection.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END)
                        AS done
                FROM tasks
                """
            ).fetchone()

        result = {
            "projects_total": 0,
            "active": 0,
            "planned": 0,
            "paused": 0,
            "done": 0,
            "tasks_total": int(task_row["total"] or 0),
            "tasks_done": int(task_row["done"] or 0),
        }
        for row in project_rows:
            result[str(row["status"])] = int(row["count"])
            result["projects_total"] += int(row["count"])
        return result

    def link_conversation(
        self,
        conversation_id: int,
        project_id: int,
    ) -> None:
        if self.get(project_id) is None:
            raise KeyError(f"Проект не найден: {project_id}")

        with connect(self.path) as connection:
            connection.execute(
                """
                INSERT INTO conversation_projects(
                    conversation_id,
                    project_id,
                    linked_at
                )
                VALUES (?, ?, ?)
                ON CONFLICT(conversation_id)
                DO UPDATE SET
                    project_id = excluded.project_id,
                    linked_at = excluded.linked_at
                """,
                (
                    int(conversation_id),
                    int(project_id),
                    utc_now(),
                ),
            )

    def unlink_conversation(self, conversation_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute(
                """
                DELETE FROM conversation_projects
                WHERE conversation_id = ?
                """,
                (int(conversation_id),),
            )

    def project_for_conversation(
        self,
        conversation_id: int,
    ) -> Project | None:
        with connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT p.*
                FROM conversation_projects cp
                JOIN projects p ON p.id = cp.project_id
                WHERE cp.conversation_id = ?
                """,
                (int(conversation_id),),
            ).fetchone()
        if row is None:
            return None
        return Project(
            id=int(row["id"]),
            name=str(row["name"]),
            description=str(row["description"]),
            notes=str(row["notes"]),
            status=str(row["status"]),
            priority=str(row["priority"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def as_context(
        self,
        project_id: int,
        task_limit: int = 20,
    ) -> str:
        project = self.get(project_id)
        if project is None:
            return ""

        with connect(self.path) as connection:
            tasks = connection.execute(
                """
                SELECT title, details, status, priority, due_date
                FROM tasks
                WHERE project_id = ?
                  AND status NOT IN ('done', 'cancelled')
                ORDER BY
                    CASE priority
                        WHEN 'critical' THEN 0
                        WHEN 'high' THEN 1
                        WHEN 'normal' THEN 2
                        ELSE 3
                    END,
                    CASE WHEN due_date IS NULL THEN 1 ELSE 0 END,
                    due_date ASC,
                    updated_at DESC
                LIMIT ?
                """,
                (int(project_id), max(1, int(task_limit))),
            ).fetchall()

        lines = [
            "Контекст активного проекта пользователя.",
            f"Проект: {project.name}",
            f"Статус: {project.status}",
            f"Приоритет: {project.priority}",
        ]
        if project.description:
            lines.append(f"Описание: {project.description}")
        if project.notes:
            lines.append(f"Рабочие заметки: {project.notes}")

        if tasks:
            lines.append("Открытые задачи:")
            for index, task in enumerate(tasks, start=1):
                due = (
                    f"; срок {task['due_date']}"
                    if task["due_date"]
                    else ""
                )
                details = (
                    f" — {task['details']}"
                    if task["details"]
                    else ""
                )
                lines.append(
                    f"{index}. [{task['priority']}/{task['status']}] "
                    f"{task['title']}{due}{details}"
                )
        else:
            lines.append("Открытых задач сейчас нет.")

        lines.append(
            "Учитывай этот проектный контекст только там, где он относится "
            "к запросу. Не выдумывай отсутствующие сведения."
        )
        return "\n".join(lines)

    @staticmethod
    def _clean_name(value: str) -> str:
        clean = " ".join(value.split())
        if not clean:
            raise ValueError("Название проекта не может быть пустым.")
        if len(clean) > 160:
            raise ValueError("Название проекта слишком длинное.")
        return clean

    @staticmethod
    def _validate_status(value: str) -> None:
        if value not in PROJECT_STATUSES:
            raise ValueError(f"Неизвестный статус проекта: {value}")

    @staticmethod
    def _validate_priority(value: str) -> None:
        if value not in PRIORITIES:
            raise ValueError(f"Неизвестный приоритет: {value}")

    @staticmethod
    def _row_to_project(row) -> Project:
        return Project(
            id=int(row["id"]),
            name=str(row["name"]),
            description=str(row["description"]),
            notes=str(row["notes"]),
            status=str(row["status"]),
            priority=str(row["priority"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            task_total=int(row["task_total"] or 0),
            task_done=int(row["task_done"] or 0),
        )

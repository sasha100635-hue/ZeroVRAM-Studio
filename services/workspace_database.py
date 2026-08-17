from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.paths import DATA_DIR


WORKSPACE_DB = DATA_DIR / "projects" / "yumiko_workspace.db"

PROJECT_STATUSES = ("planned", "active", "paused", "done")
TASK_STATUSES = ("todo", "in_progress", "done", "cancelled")
PRIORITIES = ("low", "normal", "high", "critical")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path = WORKSPACE_DB) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize(path: Path = WORKSPACE_DB) -> None:
    with connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK(status IN ('planned', 'active', 'paused', 'done')),
                priority TEXT NOT NULL DEFAULT 'normal'
                    CHECK(priority IN ('low', 'normal', 'high', 'critical')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER,
                title TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo'
                    CHECK(status IN ('todo', 'in_progress', 'done', 'cancelled')),
                priority TEXT NOT NULL DEFAULT 'normal'
                    CHECK(priority IN ('low', 'normal', 'high', 'critical')),
                due_date TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY(project_id) REFERENCES projects(id)
                    ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS conversation_projects (
                conversation_id INTEGER PRIMARY KEY,
                project_id INTEGER NOT NULL,
                linked_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_projects_status
                ON projects(status, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_tasks_project
                ON tasks(project_id, status, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_tasks_due
                ON tasks(due_date, status);
            CREATE INDEX IF NOT EXISTS idx_conversation_projects_project
                ON conversation_projects(project_id);

            CREATE TABLE IF NOT EXISTS action_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                command TEXT NOT NULL,
                action_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                payload_json TEXT NOT NULL DEFAULT '{}',
                result TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'completed'
                    CHECK(status IN ('proposed', 'completed', 'failed', 'cancelled')),
                conversation_id INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_action_log_created
                ON action_log(created_at DESC, id DESC);
            """
        )

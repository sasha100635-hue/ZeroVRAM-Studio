from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.paths import DATA_DIR


LEARNING_DB = DATA_DIR / "learning" / "yumiko_learning.db"
DATASET_VERDICTS = ("pending", "approved", "rejected")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(path: Path = LEARNING_DB):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize(path: Path = LEARNING_DB) -> None:
    with connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS dataset_examples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prompt TEXT NOT NULL,
                response TEXT NOT NULL,
                verdict TEXT NOT NULL DEFAULT 'pending'
                    CHECK(verdict IN ('pending', 'approved', 'rejected')),
                source TEXT NOT NULL DEFAULT 'manual',
                source_conversation_id INTEGER,
                source_message_id INTEGER,
                tags TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_dataset_source_message
                ON dataset_examples(source_message_id)
                WHERE source_message_id IS NOT NULL;
            CREATE INDEX IF NOT EXISTS idx_dataset_verdict
                ON dataset_examples(verdict, updated_at DESC);

            CREATE TABLE IF NOT EXISTS brain_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                enabled INTEGER NOT NULL DEFAULT 1,
                weight INTEGER NOT NULL DEFAULT 5
                    CHECK(weight BETWEEN 1 AND 10),
                source TEXT NOT NULL DEFAULT 'manual',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_brain_enabled
                ON brain_entries(enabled, weight DESC, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_brain_category
                ON brain_entries(category, enabled);

            CREATE TABLE IF NOT EXISTS prompt_experiments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                project_id INTEGER,
                system_prompt TEXT NOT NULL DEFAULT '',
                variables_json TEXT NOT NULL DEFAULT '{}',
                prompt_a TEXT NOT NULL DEFAULT '',
                prompt_b TEXT NOT NULL DEFAULT '',
                result_a TEXT NOT NULL DEFAULT '',
                result_b TEXT NOT NULL DEFAULT '',
                temperature_a REAL NOT NULL DEFAULT 0.7,
                temperature_b REAL NOT NULL DEFAULT 0.7,
                score_a INTEGER NOT NULL DEFAULT 0,
                score_b INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_prompt_experiments_updated
                ON prompt_experiments(updated_at DESC);

            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                focus TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'running'
                    CHECK(status IN ('running', 'completed', 'failed', 'cancelled')),
                provider TEXT NOT NULL DEFAULT 'duckduckgo',
                auto_activate INTEGER NOT NULL DEFAULT 0,
                source_count INTEGER NOT NULL DEFAULT 0,
                entry_count INTEGER NOT NULL DEFAULT 0,
                summary TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_study_sessions_updated
                ON study_sessions(updated_at DESC);

            CREATE TABLE IF NOT EXISTS study_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                source_index INTEGER NOT NULL,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                snippet TEXT NOT NULL DEFAULT '',
                excerpt TEXT NOT NULL DEFAULT '',
                fetched INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES study_sessions(id)
                    ON DELETE CASCADE,
                UNIQUE(session_id, source_index)
            );

            CREATE INDEX IF NOT EXISTS idx_study_sources_session
                ON study_sources(session_id, source_index);

            CREATE TABLE IF NOT EXISTS study_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'study',
                weight INTEGER NOT NULL DEFAULT 5
                    CHECK(weight BETWEEN 1 AND 10),
                sources_json TEXT NOT NULL DEFAULT '[]',
                state TEXT NOT NULL DEFAULT 'pending'
                    CHECK(state IN ('pending', 'approved', 'rejected')),
                brain_entry_id INTEGER,
                fingerprint TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES study_sessions(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(brain_entry_id) REFERENCES brain_entries(id)
                    ON DELETE SET NULL,
                UNIQUE(fingerprint)
            );

            CREATE INDEX IF NOT EXISTS idx_study_candidates_session
                ON study_candidates(session_id, state, updated_at DESC);

            CREATE TABLE IF NOT EXISTS study_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                focus TEXT NOT NULL DEFAULT '',
                source_count INTEGER NOT NULL DEFAULT 5,
                entry_count INTEGER NOT NULL DEFAULT 5,
                auto_activate INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'queued'
                    CHECK(status IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
                last_session_id INTEGER,
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(last_session_id) REFERENCES study_sessions(id)
                    ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_study_queue_status
                ON study_queue(status, created_at ASC);
            """
        )

        _ensure_column(connection, "study_sessions", "refresh_of", "INTEGER")
        _ensure_column(connection, "study_sessions", "average_reliability", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(connection, "study_sessions", "average_confidence", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(connection, "study_sources", "domain", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(connection, "study_sources", "reliability", "INTEGER NOT NULL DEFAULT 50")
        _ensure_column(connection, "study_sources", "published_date", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(connection, "study_candidates", "confidence", "INTEGER NOT NULL DEFAULT 50")
        _ensure_column(connection, "study_candidates", "contradiction", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(connection, "study_candidates", "stale_after_days", "INTEGER NOT NULL DEFAULT 180")
        _ensure_column(connection, "study_candidates", "reviewed_at", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(connection, "study_candidates", "canonical_key", "TEXT NOT NULL DEFAULT ''")


def _ensure_column(connection, table: str, column: str, declaration: str) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
    }
    if column not in columns:
        connection.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} {declaration}"
        )

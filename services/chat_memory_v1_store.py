from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from typing import Iterable

from app.paths import DATA_DIR


CHAT_MEMORY_V1_DB = DATA_DIR / "memory" / "yumiko_chat_memory_v1.db"
ATTRIBUTIONS = {"USER_STATED", "VERIFIED_EVENT", "ASSISTANT_DERIVED"}
EPISTEMIC_STATUSES = {"FACT", "PREFERENCE", "OPINION", "PLAN", "UNCERTAIN"}
_TOKEN_RE = re.compile(r"[a-zа-яё0-9]{2,}", re.IGNORECASE)


def normalize_text(value: object) -> str:
    return " ".join(str(value or "").casefold().split())


def tokenize(value: object) -> set[str]:
    return set(_TOKEN_RE.findall(normalize_text(value)))


def fingerprint(value: object) -> str:
    return sha256(normalize_text(value).encode("utf-8")).hexdigest()


def _json_list(values: Iterable[object], limit: int = 24) -> str:
    clean: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = " ".join(str(value or "").split()).strip()[:160]
        key = text.casefold()
        if text and key not in seen:
            clean.append(text)
            seen.add(key)
        if len(clean) >= limit:
            break
    return json.dumps(clean, ensure_ascii=False)


@dataclass(frozen=True)
class StoredRecord:
    id: int
    kind: str
    content: str
    importance: int
    confidence: float
    created_at: str
    source_chat_id: int
    source_message_ids: tuple[int, int]
    topics: tuple[str, ...]
    entities: tuple[str, ...]
    attribution: str = ""
    epistemic_status: str = ""
    canonical_key: str = ""
    status: str = "active"


class ChatMemoryV1Store:
    def __init__(self, path: Path = CHAT_MEMORY_V1_DB) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=20)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS long_term_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    canonical_key TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    importance INTEGER NOT NULL CHECK(importance BETWEEN 1 AND 5),
                    confidence REAL NOT NULL CHECK(confidence BETWEEN 0.0 AND 1.0),
                    attribution TEXT NOT NULL CHECK(attribution IN (
                        'USER_STATED', 'VERIFIED_EVENT', 'ASSISTANT_DERIVED'
                    )),
                    epistemic_status TEXT NOT NULL CHECK(epistemic_status IN (
                        'FACT', 'PREFERENCE', 'OPINION', 'PLAN', 'UNCERTAIN'
                    )),
                    source_chat_id INTEGER NOT NULL,
                    source_message_ids_json TEXT NOT NULL,
                    source_evidence TEXT NOT NULL,
                    last_accessed_at TEXT NOT NULL DEFAULT '',
                    access_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN (
                        'active', 'superseded', 'uncertain'
                    )),
                    supersedes_id INTEGER,
                    topics_json TEXT NOT NULL DEFAULT '[]',
                    entities_json TEXT NOT NULL DEFAULT '[]',
                    fingerprint TEXT NOT NULL,
                    FOREIGN KEY(supersedes_id) REFERENCES long_term_facts(id)
                        ON DELETE SET NULL
                );
                CREATE INDEX IF NOT EXISTS idx_v1_facts_key
                    ON long_term_facts(canonical_key, status);
                CREATE INDEX IF NOT EXISTS idx_v1_facts_fingerprint
                    ON long_term_facts(fingerprint);
                CREATE INDEX IF NOT EXISTS idx_v1_facts_importance
                    ON long_term_facts(importance DESC, updated_at DESC);

                CREATE TABLE IF NOT EXISTS diary_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_time TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    importance INTEGER NOT NULL CHECK(importance BETWEEN 1 AND 5),
                    confidence REAL NOT NULL CHECK(confidence BETWEEN 0.0 AND 1.0),
                    source_chat_id INTEGER NOT NULL,
                    source_message_ids_json TEXT NOT NULL,
                    temporal_claim TEXT NOT NULL DEFAULT '',
                    topics_json TEXT NOT NULL DEFAULT '[]',
                    entities_json TEXT NOT NULL DEFAULT '[]',
                    last_accessed_at TEXT NOT NULL DEFAULT '',
                    access_count INTEGER NOT NULL DEFAULT 0,
                    fingerprint TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_v1_diary_source_fingerprint
                    ON diary_entries(fingerprint, source_chat_id, source_message_ids_json);
                CREATE INDEX IF NOT EXISTS idx_v1_diary_event_time
                    ON diary_entries(event_time DESC);
                CREATE INDEX IF NOT EXISTS idx_v1_diary_importance
                    ON diary_entries(importance DESC, event_time DESC);
                """
            )

    @staticmethod
    def _source_json(source_message_ids: tuple[int, int]) -> str:
        user_id, assistant_id = (int(value) for value in source_message_ids)
        if user_id <= 0 or assistant_id <= 0 or user_id == assistant_id:
            raise ValueError("Both distinct source message IDs are required.")
        return json.dumps([user_id, assistant_id])

    @staticmethod
    def _compatible(left: str, right: str) -> bool:
        left_norm = normalize_text(left)
        right_norm = normalize_text(right)
        if left_norm == right_norm or left_norm in right_norm or right_norm in left_norm:
            return True
        left_tokens = tokenize(left)
        right_tokens = tokenize(right)
        return bool(left_tokens and right_tokens) and (
            len(left_tokens & right_tokens) / max(1, len(left_tokens | right_tokens))
        ) >= 0.45

    def save_fact(
        self,
        *,
        action: str,
        content: str,
        canonical_key: str,
        importance: int,
        confidence: float,
        attribution: str,
        epistemic_status: str,
        source_chat_id: int,
        source_message_ids: tuple[int, int],
        source_evidence: str,
        recorded_at: str,
        topics: Iterable[object] = (),
        entities: Iterable[object] = (),
    ) -> int:
        clean_content = " ".join(str(content or "").split()).strip()[:2000]
        clean_key = normalize_text(canonical_key)[:240]
        clean_evidence = " ".join(str(source_evidence or "").split()).strip()[:1000]
        clean_time = str(recorded_at or "").strip()
        clean_attribution = str(attribution or "").strip().upper()
        clean_epistemic = str(epistemic_status or "").strip().upper()
        if not clean_content or not clean_key or not clean_evidence or not clean_time:
            raise ValueError("Fact content, key, evidence and runtime timestamp are required.")
        if clean_attribution not in ATTRIBUTIONS or clean_epistemic not in EPISTEMIC_STATUSES:
            raise ValueError("Unsupported attribution or epistemic status.")
        source_json = self._source_json(source_message_ids)
        safe_importance = max(1, min(5, int(importance)))
        safe_confidence = max(0.0, min(1.0, float(confidence)))
        item_fingerprint = fingerprint(clean_content)
        topics_json = _json_list(topics)
        entities_json = _json_list(entities)

        with self._connection() as connection:
            exact = connection.execute(
                """
                SELECT id FROM long_term_facts
                WHERE fingerprint = ? AND status != 'superseded'
                ORDER BY id LIMIT 1
                """,
                (item_fingerprint,),
            ).fetchone()
            if exact is not None:
                item_id = int(exact["id"])
                connection.execute(
                    """
                    UPDATE long_term_facts SET
                        importance = MAX(importance, ?),
                        confidence = MAX(confidence, ?),
                        updated_at = ?, source_chat_id = ?,
                        source_message_ids_json = ?, source_evidence = ?,
                        topics_json = ?, entities_json = ?
                    WHERE id = ?
                    """,
                    (
                        safe_importance, safe_confidence, clean_time,
                        int(source_chat_id), source_json, clean_evidence,
                        topics_json, entities_json, item_id,
                    ),
                )
                return item_id

            existing = connection.execute(
                """
                SELECT id, content, confidence FROM long_term_facts
                WHERE canonical_key = ? AND status = 'active'
                ORDER BY updated_at DESC, id DESC LIMIT 1
                """,
                (clean_key,),
            ).fetchone()

            status = "active"
            supersedes_id: int | None = None
            if existing is not None and self._compatible(str(existing["content"]), clean_content):
                item_id = int(existing["id"])
                connection.execute(
                    """
                    UPDATE long_term_facts SET
                        content = ?, updated_at = ?, recorded_at = ?,
                        importance = MAX(importance, ?), confidence = MAX(confidence, ?),
                        attribution = ?, epistemic_status = ?, source_chat_id = ?,
                        source_message_ids_json = ?, source_evidence = ?,
                        topics_json = ?, entities_json = ?, fingerprint = ?
                    WHERE id = ?
                    """,
                    (
                        clean_content, clean_time, clean_time, safe_importance,
                        safe_confidence, clean_attribution, clean_epistemic,
                        int(source_chat_id), source_json, clean_evidence,
                        topics_json, entities_json, item_fingerprint, item_id,
                    ),
                )
                return item_id

            if existing is not None:
                if str(action).strip().upper() == "UPDATE_FACT" and safe_confidence >= 0.7:
                    supersedes_id = int(existing["id"])
                else:
                    status = "uncertain"
                    clean_epistemic = "UNCERTAIN"

            cursor = connection.execute(
                """
                INSERT INTO long_term_facts (
                    content, canonical_key, created_at, recorded_at, updated_at,
                    importance, confidence, attribution, epistemic_status,
                    source_chat_id, source_message_ids_json, source_evidence,
                    status, supersedes_id, topics_json, entities_json, fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_content, clean_key, clean_time, clean_time, clean_time,
                    safe_importance, safe_confidence, clean_attribution,
                    clean_epistemic, int(source_chat_id), source_json,
                    clean_evidence, status, supersedes_id, topics_json,
                    entities_json, item_fingerprint,
                ),
            )
            item_id = int(cursor.lastrowid)
            if supersedes_id is not None:
                connection.execute(
                    """
                    UPDATE long_term_facts
                    SET status = 'superseded', updated_at = ?
                    WHERE id = ?
                    """,
                    (clean_time, supersedes_id),
                )
            return item_id

    def write_diary(
        self,
        *,
        summary: str,
        importance: int,
        confidence: float,
        source_chat_id: int,
        source_message_ids: tuple[int, int],
        recorded_at: str,
        temporal_claim: str = "",
        topics: Iterable[object] = (),
        entities: Iterable[object] = (),
    ) -> int:
        clean_summary = " ".join(str(summary or "").split()).strip()[:2400]
        clean_time = str(recorded_at or "").strip()
        if not clean_summary or not clean_time:
            raise ValueError("Diary summary and runtime timestamp are required.")
        source_json = self._source_json(source_message_ids)
        item_fingerprint = fingerprint(clean_summary)
        with self._connection() as connection:
            existing = connection.execute(
                """
                SELECT id FROM diary_entries
                WHERE fingerprint = ? AND source_chat_id = ?
                  AND source_message_ids_json = ?
                """,
                (item_fingerprint, int(source_chat_id), source_json),
            ).fetchone()
            if existing is not None:
                return int(existing["id"])
            cursor = connection.execute(
                """
                INSERT INTO diary_entries (
                    event_time, created_at, recorded_at, summary,
                    importance, confidence, source_chat_id,
                    source_message_ids_json, temporal_claim,
                    topics_json, entities_json, fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_time, clean_time, clean_time, clean_summary,
                    max(1, min(5, int(importance))),
                    max(0.0, min(1.0, float(confidence))),
                    int(source_chat_id), source_json,
                    " ".join(str(temporal_claim or "").split()).strip()[:240],
                    _json_list(topics), _json_list(entities), item_fingerprint,
                ),
            )
            return int(cursor.lastrowid)

    def fact_candidates(self, limit: int = 60) -> list[StoredRecord]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM long_term_facts
                WHERE status IN ('active', 'uncertain')
                ORDER BY importance DESC, updated_at DESC LIMIT ?
                """,
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [self._fact_record(row) for row in rows]

    def diary_candidates(self, limit: int = 60) -> list[StoredRecord]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM diary_entries
                ORDER BY event_time DESC, importance DESC LIMIT ?
                """,
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [self._diary_record(row) for row in rows]

    def mark_accessed(self, fact_ids: Iterable[int], diary_ids: Iterable[int], at: str) -> None:
        with self._connection() as connection:
            for table, ids in (("long_term_facts", fact_ids), ("diary_entries", diary_ids)):
                safe_ids = sorted({int(value) for value in ids if int(value) > 0})
                if not safe_ids:
                    continue
                placeholders = ",".join("?" for _ in safe_ids)
                connection.execute(
                    f"UPDATE {table} SET last_accessed_at = ?, access_count = access_count + 1 "
                    f"WHERE id IN ({placeholders})",
                    [str(at), *safe_ids],
                )

    @staticmethod
    def _ids(value: str) -> tuple[int, int]:
        raw = json.loads(value)
        return int(raw[0]), int(raw[1])

    @staticmethod
    def _tuple_json(value: str) -> tuple[str, ...]:
        raw = json.loads(value or "[]")
        return tuple(str(item) for item in raw if str(item).strip())

    @classmethod
    def _fact_record(cls, row: sqlite3.Row) -> StoredRecord:
        return StoredRecord(
            id=int(row["id"]), kind="fact", content=str(row["content"]),
            importance=int(row["importance"]), confidence=float(row["confidence"]),
            created_at=str(row["created_at"]), source_chat_id=int(row["source_chat_id"]),
            source_message_ids=cls._ids(str(row["source_message_ids_json"])),
            topics=cls._tuple_json(str(row["topics_json"])),
            entities=cls._tuple_json(str(row["entities_json"])),
            attribution=str(row["attribution"]), epistemic_status=str(row["epistemic_status"]),
            canonical_key=str(row["canonical_key"]), status=str(row["status"]),
        )

    @classmethod
    def _diary_record(cls, row: sqlite3.Row) -> StoredRecord:
        return StoredRecord(
            id=int(row["id"]), kind="diary", content=str(row["summary"]),
            importance=int(row["importance"]), confidence=float(row["confidence"]),
            created_at=str(row["event_time"]), source_chat_id=int(row["source_chat_id"]),
            source_message_ids=cls._ids(str(row["source_message_ids_json"])),
            topics=cls._tuple_json(str(row["topics_json"])),
            entities=cls._tuple_json(str(row["entities_json"])),
        )


__all__ = [
    "ATTRIBUTIONS", "CHAT_MEMORY_V1_DB", "ChatMemoryV1Store",
    "EPISTEMIC_STATUSES", "StoredRecord", "fingerprint", "normalize_text", "tokenize",
]

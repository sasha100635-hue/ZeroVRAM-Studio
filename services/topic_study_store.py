from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from services.brain_store import BrainStore
from services.learning_database import LEARNING_DB, connect, initialize, utc_now
from services.prompt_knowledge_autosort_service import PromptKnowledgeAutosortService


STUDY_STATUSES = ("running", "completed", "failed", "cancelled")
QUEUE_STATUSES = ("queued", "running", "completed", "failed", "cancelled")
CANDIDATE_STATES = ("pending", "approved", "rejected")
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class StudySession:
    id: int
    topic: str
    focus: str
    status: str
    provider: str
    auto_activate: bool
    source_count: int
    entry_count: int
    summary: str
    error: str
    created_at: str
    updated_at: str
    refresh_of: int | None = None
    average_reliability: int = 0
    average_confidence: int = 0


@dataclass(frozen=True)
class StudySource:
    id: int
    session_id: int
    source_index: int
    title: str
    url: str
    snippet: str
    excerpt: str
    fetched: bool
    created_at: str
    domain: str = ""
    reliability: int = 50
    published_date: str = ""


@dataclass(frozen=True)
class StudyCandidate:
    id: int
    session_id: int
    title: str
    content: str
    category: str
    weight: int
    source_indexes: tuple[int, ...]
    state: str
    brain_entry_id: int | None
    fingerprint: str
    created_at: str
    updated_at: str
    confidence: int = 50
    contradiction: str = ""
    stale_after_days: int = 180
    reviewed_at: str = ""
    canonical_key: str = ""


@dataclass(frozen=True)
class StudyQueueItem:
    id: int
    topic: str
    focus: str
    source_count: int
    entry_count: int
    auto_activate: bool
    status: str
    last_session_id: int | None
    error: str
    created_at: str
    updated_at: str


class TopicStudyStore:
    def __init__(self, path: Path = LEARNING_DB) -> None:
        self.path = path
        initialize(self.path)

    def create_session(
        self,
        topic: str,
        focus: str,
        provider: str,
        auto_activate: bool,
        refresh_of: int | None = None,
    ) -> int:
        clean_topic = " ".join(topic.split())
        if not clean_topic:
            raise ValueError("Тема изучения не может быть пустой.")
        now = utc_now()
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO study_sessions(
                    topic, focus, status, provider, auto_activate,
                    created_at, updated_at, refresh_of
                )
                VALUES (?, ?, 'running', ?, ?, ?, ?, ?)
                """,
                (
                    clean_topic,
                    focus.strip(),
                    provider.strip() or "duckduckgo",
                    int(auto_activate),
                    now,
                    now,
                    int(refresh_of) if refresh_of is not None else None,
                ),
            )
            return int(cursor.lastrowid)

    def finish_session(
        self,
        session_id: int,
        status: str,
        summary: str = "",
        error: str = "",
    ) -> None:
        if status not in STUDY_STATUSES:
            raise ValueError(f"Неизвестный статус изучения: {status}")
        with connect(self.path) as connection:
            counts = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM study_sources WHERE session_id = ?) AS sources,
                    (SELECT COUNT(*) FROM study_candidates WHERE session_id = ?) AS entries,
                    (SELECT AVG(reliability) FROM study_sources WHERE session_id = ?) AS reliability,
                    (SELECT AVG(confidence) FROM study_candidates WHERE session_id = ?) AS confidence
                """,
                (session_id, session_id, session_id, session_id),
            ).fetchone()
            connection.execute(
                """
                UPDATE study_sessions
                SET status = ?, source_count = ?, entry_count = ?,
                    summary = ?, error = ?, average_reliability = ?,
                    average_confidence = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    int(counts["sources"] or 0),
                    int(counts["entries"] or 0),
                    summary.strip(),
                    error.strip(),
                    int(round(counts["reliability"] or 0)),
                    int(round(counts["confidence"] or 0)),
                    utc_now(),
                    int(session_id),
                ),
            )

    def add_source(
        self,
        session_id: int,
        source_index: int,
        title: str,
        url: str,
        snippet: str,
        excerpt: str,
        fetched: bool,
        reliability: int = 50,
        published_date: str = "",
    ) -> int:
        domain = (urlparse(url).hostname or "").removeprefix("www.")
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO study_sources(
                    session_id, source_index, title, url, snippet, excerpt,
                    fetched, created_at, domain, reliability, published_date
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, source_index)
                DO UPDATE SET
                    title = excluded.title,
                    url = excluded.url,
                    snippet = excluded.snippet,
                    excerpt = excluded.excerpt,
                    fetched = excluded.fetched,
                    domain = excluded.domain,
                    reliability = excluded.reliability,
                    published_date = excluded.published_date
                """,
                (
                    int(session_id),
                    int(source_index),
                    " ".join(title.split()) or url,
                    url.strip(),
                    snippet.strip(),
                    excerpt.strip(),
                    int(fetched),
                    utc_now(),
                    domain,
                    max(0, min(100, int(reliability))),
                    published_date.strip(),
                ),
            )
            return int(cursor.lastrowid or 0)

    def add_candidate(
        self,
        session_id: int,
        title: str,
        content: str,
        category: str,
        weight: int,
        source_indexes,
        confidence: int = 50,
        contradiction: str = "",
        stale_after_days: int = 180,
    ) -> int | None:
        clean_title = " ".join(title.split())
        clean_content = content.strip()
        sources = tuple(sorted({int(v) for v in source_indexes if int(v) > 0}))
        if not clean_title or not clean_content or not sources:
            return None
        fingerprint = self.make_fingerprint(clean_title, clean_content)
        canonical_key = self.canonical_key(clean_title)
        now = utc_now()
        with connect(self.path) as connection:
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO study_candidates(
                        session_id, title, content, category, weight,
                        sources_json, state, fingerprint, created_at, updated_at,
                        confidence, contradiction, stale_after_days,
                        reviewed_at, canonical_key
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(session_id),
                        clean_title,
                        clean_content,
                        " ".join(category.split()).casefold() or "study",
                        max(1, min(10, int(weight))),
                        json.dumps(sources),
                        fingerprint,
                        now,
                        now,
                        max(0, min(100, int(confidence))),
                        contradiction.strip(),
                        max(1, min(3650, int(stale_after_days))),
                        now,
                        canonical_key,
                    ),
                )
            except Exception as exc:
                if "UNIQUE constraint failed" in str(exc):
                    return None
                raise
            return int(cursor.lastrowid)

    def list_sessions(self, limit: int = 250) -> list[StudySession]:
        with connect(self.path) as connection:
            rows = connection.execute(
                "SELECT * FROM study_sessions ORDER BY updated_at DESC, id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [self._session(row) for row in rows]

    def get_session(self, session_id: int) -> StudySession | None:
        with connect(self.path) as connection:
            row = connection.execute(
                "SELECT * FROM study_sessions WHERE id = ?",
                (int(session_id),),
            ).fetchone()
        return self._session(row) if row else None

    def latest_for_topic(self, topic: str) -> StudySession | None:
        with connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT * FROM study_sessions
                WHERE lower(topic) = lower(?)
                ORDER BY updated_at DESC, id DESC LIMIT 1
                """,
                (" ".join(topic.split()),),
            ).fetchone()
        return self._session(row) if row else None

    def list_sources(self, session_id: int) -> list[StudySource]:
        with connect(self.path) as connection:
            rows = connection.execute(
                "SELECT * FROM study_sources WHERE session_id = ? ORDER BY source_index",
                (int(session_id),),
            ).fetchall()
        return [self._source(row) for row in rows]

    def list_candidates(self, session_id: int, state: str = "all") -> list[StudyCandidate]:
        values: list[object] = [int(session_id)]
        clause = ""
        if state != "all":
            if state not in CANDIDATE_STATES:
                raise ValueError(f"Неизвестное состояние: {state}")
            clause = " AND state = ?"
            values.append(state)
        with connect(self.path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM study_candidates
                WHERE session_id = ? {clause}
                ORDER BY
                    CASE state WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                    confidence DESC, weight DESC, id ASC
                """,
                values,
            ).fetchall()
        return [self._candidate(row) for row in rows]

    def get_candidate(self, candidate_id: int) -> StudyCandidate | None:
        with connect(self.path) as connection:
            row = connection.execute(
                "SELECT * FROM study_candidates WHERE id = ?",
                (int(candidate_id),),
            ).fetchone()
        return self._candidate(row) if row else None

    def approve_candidate(self, candidate_id: int, brain_store: BrainStore) -> int:
        candidate = self.get_candidate(candidate_id)
        if candidate is None:
            raise KeyError(f"Знание не найдено: {candidate_id}")
        if candidate.brain_entry_id is not None:
            self._sync_approved_knowledge(candidate)
            return candidate.brain_entry_id
        source_map = {s.source_index: s for s in self.list_sources(candidate.session_id)}
        urls = [source_map[i].url for i in candidate.source_indexes if i in source_map]
        source_text = f"web-study:{candidate.session_id}"
        if urls:
            source_text += " | " + " | ".join(urls[:4])

        existing_id = self._brain_by_canonical(candidate.canonical_key)
        if existing_id is None:
            brain_id = brain_store.create(
                title=candidate.title,
                content=candidate.content,
                category=candidate.category,
                enabled=True,
                weight=candidate.weight,
                source=source_text,
            )
        else:
            existing = brain_store.get(existing_id)
            if existing and candidate.confidence >= 70:
                brain_store.update(
                    existing.id,
                    candidate.title,
                    candidate.content,
                    candidate.category,
                    True,
                    max(existing.weight, candidate.weight),
                    source_text,
                )
            brain_id = existing_id

        with connect(self.path) as connection:
            connection.execute(
                """
                UPDATE study_candidates
                SET state = 'approved', brain_entry_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (brain_id, utc_now(), candidate_id),
            )
        self._sync_approved_knowledge(candidate)
        return int(brain_id)

    @staticmethod
    def _sync_approved_knowledge(candidate: StudyCandidate) -> None:
        try:
            PromptKnowledgeAutosortService().save_approved_knowledge(
                title=candidate.title,
                content=candidate.content,
                category=candidate.category,
                weight=candidate.weight,
                confidence=candidate.confidence,
                source="topic_study",
                source_id=str(candidate.id),
            )
        except Exception:
            # Brain approval must remain successful even if optional
            # prompt-memory synchronization fails.
            return

    def approve_all(self, session_id: int, brain_store: BrainStore) -> list[int]:
        ids = []
        for candidate in self.list_candidates(session_id, "pending"):
            if candidate.confidence >= 55:
                ids.append(self.approve_candidate(candidate.id, brain_store))
        return ids

    def reject_candidate(self, candidate_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute(
                """
                UPDATE study_candidates SET state = 'rejected', updated_at = ?
                WHERE id = ? AND brain_entry_id IS NULL
                """,
                (utc_now(), int(candidate_id)),
            )

    def restore_candidate(self, candidate_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute(
                """
                UPDATE study_candidates SET state = 'pending', updated_at = ?
                WHERE id = ? AND brain_entry_id IS NULL
                """,
                (utc_now(), int(candidate_id)),
            )

    def stale_candidates(self, now: datetime | None = None) -> list[StudyCandidate]:
        current = now or datetime.now(timezone.utc)
        stale: list[StudyCandidate] = []
        with connect(self.path) as connection:
            rows = connection.execute(
                "SELECT * FROM study_candidates WHERE state = 'approved'"
            ).fetchall()
        for row in rows:
            item = self._candidate(row)
            stamp = item.reviewed_at or item.updated_at
            try:
                checked = datetime.fromisoformat(stamp)
            except ValueError:
                stale.append(item)
                continue
            if checked.tzinfo is None:
                checked = checked.replace(tzinfo=timezone.utc)
            if (current - checked).days >= item.stale_after_days:
                stale.append(item)
        return stale

    def delete_session(self, session_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute("DELETE FROM study_sessions WHERE id = ?", (session_id,))

    # Queue ---------------------------------------------------------------
    def enqueue(
        self,
        topic: str,
        focus: str = "",
        source_count: int = 5,
        entry_count: int = 5,
        auto_activate: bool = False,
    ) -> int:
        clean = " ".join(topic.split())
        if not clean:
            raise ValueError("Тема очереди не может быть пустой.")
        now = utc_now()
        with connect(self.path) as connection:
            duplicate = connection.execute(
                """
                SELECT id FROM study_queue
                WHERE lower(topic) = lower(?) AND status IN ('queued', 'running')
                LIMIT 1
                """,
                (clean,),
            ).fetchone()
            if duplicate:
                return int(duplicate["id"])
            cursor = connection.execute(
                """
                INSERT INTO study_queue(
                    topic, focus, source_count, entry_count, auto_activate,
                    status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)
                """,
                (
                    clean,
                    focus.strip(),
                    max(2, min(10, int(source_count))),
                    max(1, min(10, int(entry_count))),
                    int(auto_activate),
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def list_queue(self, include_finished: bool = True) -> list[StudyQueueItem]:
        clause = "" if include_finished else "WHERE status IN ('queued', 'running')"
        with connect(self.path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM study_queue {clause}
                ORDER BY
                    CASE status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,
                    created_at ASC
                """
            ).fetchall()
        return [self._queue(row) for row in rows]

    def next_queue_item(self) -> StudyQueueItem | None:
        with connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT * FROM study_queue
                WHERE status = 'queued'
                ORDER BY created_at ASC, id ASC LIMIT 1
                """
            ).fetchone()
        return self._queue(row) if row else None

    def update_queue(
        self,
        queue_id: int,
        status: str,
        session_id: int | None = None,
        error: str = "",
    ) -> None:
        if status not in QUEUE_STATUSES:
            raise ValueError(f"Неизвестный статус очереди: {status}")
        with connect(self.path) as connection:
            connection.execute(
                """
                UPDATE study_queue
                SET status = ?, last_session_id = COALESCE(?, last_session_id),
                    error = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, session_id, error.strip(), utc_now(), int(queue_id)),
            )

    def delete_queue(self, queue_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute("DELETE FROM study_queue WHERE id = ?", (queue_id,))

    def stats(self) -> dict[str, int]:
        with connect(self.path) as connection:
            sessions = connection.execute(
                "SELECT COUNT(*) total FROM study_sessions"
            ).fetchone()
            candidates = connection.execute(
                """
                SELECT
                    SUM(state = 'pending') pending,
                    SUM(state = 'approved') approved
                FROM study_candidates
                """
            ).fetchone()
            queue = connection.execute(
                "SELECT SUM(status = 'queued') queued FROM study_queue"
            ).fetchone()
        return {
            "sessions": int(sessions["total"] or 0),
            "pending": int(candidates["pending"] or 0),
            "approved": int(candidates["approved"] or 0),
            "queued": int(queue["queued"] or 0),
            "stale": len(self.stale_candidates()),
        }

    def _brain_by_canonical(self, canonical_key: str) -> int | None:
        if not canonical_key:
            return None
        with connect(self.path) as connection:
            rows = connection.execute("SELECT id, title FROM brain_entries").fetchall()
        for row in rows:
            if self.canonical_key(str(row["title"])) == canonical_key:
                return int(row["id"])
        return None

    @staticmethod
    def reliability_for_url(url: str, fetched: bool, excerpt_length: int) -> int:
        domain = (urlparse(url).hostname or "").casefold()
        score = 45
        if fetched:
            score += 12
        if excerpt_length >= 1200:
            score += 8
        if any(domain.endswith(suffix) for suffix in (".gov", ".edu", ".ac.uk")):
            score += 22
        if any(token in domain for token in ("docs.", "developer.", "github.com", "arxiv.org")):
            score += 15
        if any(token in domain for token in ("reddit.com", "quora.com", "pinterest.")):
            score -= 12
        return max(10, min(98, score))

    @staticmethod
    def make_fingerprint(title: str, content: str) -> str:
        normalized = _SPACE.sub(" ", f"{title}\n{content}").strip().casefold()
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @staticmethod
    def canonical_key(title: str) -> str:
        tokens = re.findall(r"[a-zа-яё0-9]{2,}", title.casefold())
        return " ".join(sorted(set(tokens)))[:240]

    @staticmethod
    def _session(row) -> StudySession:
        return StudySession(
            id=int(row["id"]), topic=str(row["topic"]), focus=str(row["focus"]),
            status=str(row["status"]), provider=str(row["provider"]),
            auto_activate=bool(row["auto_activate"]),
            source_count=int(row["source_count"]), entry_count=int(row["entry_count"]),
            summary=str(row["summary"]), error=str(row["error"]),
            created_at=str(row["created_at"]), updated_at=str(row["updated_at"]),
            refresh_of=int(row["refresh_of"]) if row["refresh_of"] is not None else None,
            average_reliability=int(row["average_reliability"] or 0),
            average_confidence=int(row["average_confidence"] or 0),
        )

    @staticmethod
    def _source(row) -> StudySource:
        return StudySource(
            id=int(row["id"]), session_id=int(row["session_id"]),
            source_index=int(row["source_index"]), title=str(row["title"]),
            url=str(row["url"]), snippet=str(row["snippet"]),
            excerpt=str(row["excerpt"]), fetched=bool(row["fetched"]),
            created_at=str(row["created_at"]), domain=str(row["domain"] or ""),
            reliability=int(row["reliability"] or 0),
            published_date=str(row["published_date"] or ""),
        )

    @staticmethod
    def _candidate(row) -> StudyCandidate:
        return StudyCandidate(
            id=int(row["id"]), session_id=int(row["session_id"]),
            title=str(row["title"]), content=str(row["content"]),
            category=str(row["category"]), weight=int(row["weight"]),
            source_indexes=tuple(int(v) for v in json.loads(str(row["sources_json"]) or "[]")),
            state=str(row["state"]),
            brain_entry_id=int(row["brain_entry_id"]) if row["brain_entry_id"] is not None else None,
            fingerprint=str(row["fingerprint"]), created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            confidence=int(row["confidence"] or 0),
            contradiction=str(row["contradiction"] or ""),
            stale_after_days=int(row["stale_after_days"] or 180),
            reviewed_at=str(row["reviewed_at"] or ""),
            canonical_key=str(row["canonical_key"] or ""),
        )

    @staticmethod
    def _queue(row) -> StudyQueueItem:
        return StudyQueueItem(
            id=int(row["id"]), topic=str(row["topic"]), focus=str(row["focus"]),
            source_count=int(row["source_count"]), entry_count=int(row["entry_count"]),
            auto_activate=bool(row["auto_activate"]), status=str(row["status"]),
            last_session_id=int(row["last_session_id"]) if row["last_session_id"] is not None else None,
            error=str(row["error"]), created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

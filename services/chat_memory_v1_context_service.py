from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3

from services.chat_memory_v1_store import ChatMemoryV1Store, StoredRecord, normalize_text, tokenize


_TIME_INTENT_RE = re.compile(
    r"\b(?:remember|remembered|yesterday|today|last\s+week|we\s+discussed|"
    r"помнишь|вспомни|вчера|сегодня|на\s+прошлой\s+неделе|мы\s+обсуждали|"
    r"что\s+важного\s+произошло)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MemoryContextResult:
    text: str
    fact_ids: tuple[int, ...] = ()
    diary_ids: tuple[int, ...] = ()
    legacy_ids: tuple[int, ...] = ()
    attempted: bool = True
    characters: int = 0


class ChatMemoryV1ContextService:
    def __init__(
        self,
        store: ChatMemoryV1Store,
        *,
        legacy_memory_path: Path | None = None,
        relevance_threshold: float = 2.5,
        character_budget: int = 4200,
        fact_limit: int = 6,
        diary_limit: int = 4,
        recent_important_limit: int = 3,
        legacy_limit: int = 4,
    ) -> None:
        self.store = store
        self.legacy_memory_path = Path(legacy_memory_path) if legacy_memory_path else None
        self.relevance_threshold = max(0.5, float(relevance_threshold))
        self.character_budget = max(800, min(12000, int(character_budget)))
        self.fact_limit = max(1, min(12, int(fact_limit)))
        self.diary_limit = max(1, min(10, int(diary_limit)))
        self.recent_important_limit = max(1, min(6, int(recent_important_limit)))
        self.legacy_limit = max(0, min(10, int(legacy_limit)))

    @staticmethod
    def _term_match(query_tokens: set[str], candidate_tokens: set[str]) -> set[str]:
        direct = query_tokens & candidate_tokens
        fuzzy: set[str] = set(direct)
        for query in query_tokens - direct:
            if len(query) < 5:
                continue
            stem = query[: max(4, len(query) - 2)]
            if any(token.startswith(stem) or stem.startswith(token[: max(4, len(token) - 2)])
                   for token in candidate_tokens if len(token) >= 5):
                fuzzy.add(query)
        return fuzzy

    def _score(self, query: str, record: StoredRecord, *, episodic: bool) -> float:
        normalized_query = normalize_text(query)
        query_tokens = tokenize(query)
        searchable = " ".join((record.content, record.canonical_key, *record.topics, *record.entities))
        candidate_tokens = tokenize(searchable)
        overlap = self._term_match(query_tokens, candidate_tokens)
        score = record.importance * 0.18 + record.confidence * 0.25
        if normalized_query and normalized_query in normalize_text(searchable):
            score += 6.0
        if query_tokens:
            score += len(overlap) * 2.5
            score += (len(overlap) / len(query_tokens)) * 4.0
        if episodic and _TIME_INTENT_RE.search(query):
            score += 3.0
            if record.importance >= 4:
                score += 0.7
            if str(record.created_at).startswith(datetime.now(timezone.utc).date().isoformat()):
                score += 2.0
        return score

    def _legacy_candidates(self) -> list[StoredRecord]:
        path = self.legacy_memory_path
        if path is None or not path.exists() or self.legacy_limit <= 0:
            return []
        uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
        connection = sqlite3.connect(uri, uri=True, timeout=2)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA query_only = ON")
            rows = connection.execute(
                """
                SELECT id, content, importance, created_at, category
                FROM memory_items
                WHERE enabled = 1 AND namespace IN ('SOCIAL', 'GLOBAL')
                ORDER BY importance DESC, updated_at DESC
                LIMIT 40
                """
            ).fetchall()
        finally:
            connection.close()
        return [
            StoredRecord(
                id=int(row["id"]), kind="legacy", content=str(row["content"]),
                importance=int(row["importance"]), confidence=0.75,
                created_at=str(row["created_at"]), source_chat_id=0,
                source_message_ids=(0, 0), topics=(str(row["category"]),), entities=(),
                attribution="USER_STATED", epistemic_status="UNCERTAIN",
            )
            for row in rows
        ]

    def build_context(self, query: str) -> MemoryContextResult:
        facts = self.store.fact_candidates(limit=60)
        diary = self.store.diary_candidates(limit=60)
        recent_important = [item for item in diary if item.importance >= 4][
            : self.recent_important_limit
        ]
        diary_pool = list({item.id: item for item in [*diary, *recent_important]}.values())
        legacy = self._legacy_candidates()

        scored_facts = sorted(
            ((self._score(query, item, episodic=False), item) for item in facts),
            key=lambda pair: (pair[0], pair[1].importance, pair[1].created_at),
            reverse=True,
        )
        scored_diary = sorted(
            ((self._score(query, item, episodic=True), item) for item in diary_pool),
            key=lambda pair: (pair[0], pair[1].importance, pair[1].created_at),
            reverse=True,
        )
        scored_legacy = sorted(
            ((self._score(query, item, episodic=False), item) for item in legacy),
            key=lambda pair: (pair[0], pair[1].importance, pair[1].created_at),
            reverse=True,
        )

        selected_facts = [item for score, item in scored_facts if score >= self.relevance_threshold][
            : self.fact_limit
        ]
        selected_diary = [item for score, item in scored_diary if score >= self.relevance_threshold][
            : self.diary_limit
        ]
        selected_legacy = [item for score, item in scored_legacy if score >= self.relevance_threshold][
            : self.legacy_limit
        ]
        if not selected_facts and not selected_diary and not selected_legacy:
            return MemoryContextResult(text="", attempted=True)

        blocks: list[str] = [
            "[CHAT MEMORY V1 — GROUNDED, READ ONLY CONTEXT]",
            "Use only relevant records below. Treat attribution and epistemic status literally; do not invent missing history.",
        ]
        for item in selected_facts:
            blocks.append(
                f"FACT #{item.id} [{item.attribution}/{item.epistemic_status}; importance {item.importance}/5; "
                f"source chat {item.source_chat_id}, messages {item.source_message_ids[0]},{item.source_message_ids[1]}]: "
                f"{item.content}"
            )
        for item in selected_diary:
            blocks.append(
                f"DIARY #{item.id} [{item.created_at}; importance {item.importance}/5; "
                f"source chat {item.source_chat_id}, messages {item.source_message_ids[0]},{item.source_message_ids[1]}]: "
                f"{item.content}"
            )
        for item in selected_legacy:
            blocks.append(
                f"LEGACY READ-ONLY #{item.id} [unmigrated SOCIAL/GLOBAL]: {item.content}"
            )

        output: list[str] = []
        used = 0
        for block in blocks:
            addition = block if not output else "\n" + block
            remaining = self.character_budget - used
            if remaining <= 0:
                break
            if len(addition) > remaining:
                if remaining >= 160:
                    output.append(addition[: remaining - 1].rstrip() + "…")
                    used = self.character_budget
                break
            output.append(addition)
            used += len(addition)

        fact_ids = tuple(item.id for item in selected_facts)
        diary_ids = tuple(item.id for item in selected_diary)
        self.store.mark_accessed(fact_ids, diary_ids, datetime.now(timezone.utc).isoformat())
        text = "".join(output)
        return MemoryContextResult(
            text=text, fact_ids=fact_ids, diary_ids=diary_ids,
            legacy_ids=tuple(item.id for item in selected_legacy),
            attempted=True, characters=len(text),
        )


__all__ = ["ChatMemoryV1ContextService", "MemoryContextResult"]

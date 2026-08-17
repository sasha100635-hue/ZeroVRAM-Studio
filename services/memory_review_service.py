from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Iterable

from services.memory_store import (
    MEMORY_NAMESPACES,
    NAMESPACE_PROJECTS,
    MemoryStore,
    contains_recursive_memory,
    content_fingerprint,
    namespace_for_category,
)


@dataclass(frozen=True)
class MemoryReviewCandidate:
    namespace: str
    category: str
    content: str
    importance: int
    project_id: int | None
    selected: bool = True
    status: str = "Новая"


@dataclass(frozen=True)
class MemoryReviewAnalysis:
    candidates: tuple[MemoryReviewCandidate, ...]
    rejected: int


@dataclass(frozen=True)
class MemorySaveReport:
    new: int
    updated: int
    duplicates: int
    rejected: int


class MemoryReviewService:
    def analyze(
        self,
        store: MemoryStore,
        messages: Iterable[dict[str, object]],
        project_id: int | None = None,
    ) -> MemoryReviewAnalysis:
        candidates: list[MemoryReviewCandidate] = []
        seen: set[tuple[str, int | None, str]] = set()
        rejected = 0

        for message in messages:
            role = str(
                message.get("role", "")
            ).strip().casefold()

            if role != "user":
                continue

            content = str(
                message.get("content", "")
            ).strip()

            if not content:
                continue

            if contains_recursive_memory(content):
                rejected += 1
                continue

            extracted = store._extract_candidates(
                content
            )

            for (
                category,
                item_content,
                importance,
            ) in extracted:
                clean_content = " ".join(
                    str(item_content).split()
                ).strip()

                if (
                    not clean_content
                    or contains_recursive_memory(
                        clean_content
                    )
                ):
                    rejected += 1
                    continue

                namespace = namespace_for_category(
                    category
                )

                candidate_project_id = (
                    int(project_id)
                    if (
                        project_id is not None
                        and namespace
                        == NAMESPACE_PROJECTS
                    )
                    else None
                )

                fingerprint = content_fingerprint(
                    clean_content
                )

                key = (
                    namespace,
                    candidate_project_id,
                    fingerprint,
                )

                if key in seen:
                    rejected += 1
                    continue

                seen.add(key)

                existing_id = self._existing_id(
                    store,
                    namespace,
                    candidate_project_id,
                    fingerprint,
                )

                candidates.append(
                    MemoryReviewCandidate(
                        namespace=namespace,
                        category=str(category),
                        content=clean_content,
                        importance=max(
                            1,
                            min(
                                5,
                                int(importance),
                            ),
                        ),
                        project_id=(
                            candidate_project_id
                        ),
                        selected=(
                            existing_id is None
                        ),
                        status=(
                            "Новая"
                            if existing_id is None
                            else f"Дубль #{existing_id}"
                        ),
                    )
                )

        return MemoryReviewAnalysis(
            candidates=tuple(candidates),
            rejected=rejected,
        )

    def save(
        self,
        store: MemoryStore,
        candidates: Iterable[
            MemoryReviewCandidate
        ],
        rejected: int = 0,
    ) -> MemorySaveReport:
        new_count = 0
        duplicate_count = 0

        for candidate in candidates:
            content = " ".join(
                str(candidate.content or "")
                .split()
            ).strip()

            if (
                not content
                or contains_recursive_memory(
                    content
                )
            ):
                rejected += 1
                continue

            namespace = str(
                candidate.namespace or ""
            ).strip().upper()

            if namespace not in MEMORY_NAMESPACES:
                rejected += 1
                continue

            project_id = (
                int(candidate.project_id)
                if (
                    candidate.project_id
                    is not None
                    and namespace
                    == NAMESPACE_PROJECTS
                )
                else None
            )

            fingerprint = content_fingerprint(
                content
            )

            existing_id = self._existing_id(
                store,
                namespace,
                project_id,
                fingerprint,
            )

            if existing_id is not None:
                duplicate_count += 1
                continue

            store.add(
                category=candidate.category,
                content=content,
                importance=candidate.importance,
                source="manual",
                namespace=namespace,
                project_id=project_id,
            )

            new_count += 1

        return MemorySaveReport(
            new=new_count,
            updated=0,
            duplicates=duplicate_count,
            rejected=rejected,
        )

    @staticmethod
    def _existing_id(
        store: MemoryStore,
        namespace: str,
        project_id: int | None,
        fingerprint: str,
    ) -> int | None:
        with sqlite3.connect(
            str(store.path),
            timeout=30,
        ) as connection:
            row = connection.execute(
                """
                SELECT id
                FROM memory_items
                WHERE fingerprint = ?
                  AND namespace = ?
                  AND COALESCE(
                        project_id,
                        -1
                      ) = COALESCE(
                        ?,
                        -1
                      )
                ORDER BY id
                LIMIT 1
                """,
                (
                    fingerprint,
                    namespace,
                    project_id,
                ),
            ).fetchone()

        return (
            int(row[0])
            if row is not None
            else None
        )
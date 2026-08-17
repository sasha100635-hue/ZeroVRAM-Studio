from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from app.paths import LOGS_DIR


@dataclass(frozen=True)
class ContextBlock:
    source: str
    text: str
    priority: int = 50
    max_chars: int = 6000


class ContextIntelligenceService:
    """Compacts context without changing the user's request."""

    def __init__(self, total_budget: int = 18000) -> None:
        self.total_budget = max(
            4000,
            min(60000, int(total_budget)),
        )
        self.log_path = (
            LOGS_DIR / "context_intelligence.log"
        )
        self.log_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

    @staticmethod
    def _normalize(value: str) -> str:
        return " ".join(
            str(value or "").casefold().split()
        )

    @classmethod
    def _signature(cls, value: str) -> str:
        clean = re.sub(
            r"[^a-zа-яё0-9]+",
            " ",
            cls._normalize(value),
        )
        return " ".join(clean.split())[:400]

    def assemble(
        self,
        query: str,
        blocks: Iterable[ContextBlock],
    ) -> list[str]:
        ordered = sorted(
            [
                item
                for item in blocks
                if str(item.text).strip()
            ],
            key=lambda item: int(item.priority),
        )

        result: list[str] = []
        signatures: set[str] = set()
        used = 0
        removed = 0

        for block in ordered:
            text = str(block.text).strip()
            signature = self._signature(text)

            if signature and signature in signatures:
                removed += 1
                continue

            if signature:
                signatures.add(signature)

            limit = max(
                300,
                int(block.max_chars),
            )
            text = text[:limit].rstrip()

            remaining = self.total_budget - used
            if remaining <= 0:
                break

            if len(text) > remaining:
                text = text[:remaining].rstrip()

            if text:
                result.append(text)
                used += len(text)

        try:
            self.log_path.write_text(
                (
                    f"query_chars={len(str(query or ''))} "
                    f"blocks={len(result)} "
                    f"used={used} "
                    f"duplicates={removed}\n"
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

        return result

    def compact_parts(
        self,
        query: str,
        parts: Iterable[str],
    ) -> list[str]:
        blocks = [
            ContextBlock(
                source=f"part_{index}",
                text=text,
                priority=index,
            )
            for index, text in enumerate(parts)
            if str(text).strip()
        ]
        return self.assemble(query, blocks)

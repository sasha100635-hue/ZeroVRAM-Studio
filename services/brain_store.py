from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from services.learning_database import LEARNING_DB, connect, initialize, utc_now


_TOKEN = re.compile(r'[A-Za-zА-Яа-яЁё0-9_]{2,}')


@dataclass(frozen=True)
class BrainEntry:
    id: int
    title: str
    content: str
    category: str
    enabled: bool
    weight: int
    source: str
    created_at: str
    updated_at: str


class BrainStore:
    def __init__(self, path: Path = LEARNING_DB) -> None:
        self.path = path
        initialize(self.path)

    def create(
        self,
        title: str,
        content: str,
        category: str = 'general',
        enabled: bool = True,
        weight: int = 5,
        source: str = 'manual',
    ) -> int:
        title, content, category, weight = self._clean(title, content, category, weight)
        now = utc_now()
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO brain_entries(
                    title, content, category, enabled, weight, source,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (title, content, category, int(enabled), weight, source.strip() or 'manual', now, now),
            )
            return int(cursor.lastrowid)

    def update(
        self,
        entry_id: int,
        title: str,
        content: str,
        category: str,
        enabled: bool,
        weight: int,
        source: str = 'manual',
    ) -> None:
        title, content, category, weight = self._clean(title, content, category, weight)
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                UPDATE brain_entries
                SET title = ?, content = ?, category = ?, enabled = ?,
                    weight = ?, source = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    title, content, category, int(enabled), weight,
                    source.strip() or 'manual', utc_now(), int(entry_id),
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f'Запись Brain не найдена: {entry_id}')

    def delete(self, entry_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute('DELETE FROM brain_entries WHERE id = ?', (int(entry_id),))

    def get(self, entry_id: int) -> BrainEntry | None:
        with connect(self.path) as connection:
            row = connection.execute('SELECT * FROM brain_entries WHERE id = ?', (int(entry_id),)).fetchone()
        return self._row(row) if row else None

    def list(
        self,
        query: str = '',
        category: str = 'all',
        enabled: str = 'all',
    ) -> list[BrainEntry]:
        where: list[str] = []
        values: list[object] = []
        if query.strip():
            pattern = f'%{query.strip()}%'
            where.append('(title LIKE ? OR content LIKE ? OR category LIKE ? OR source LIKE ?)')
            values.extend([pattern, pattern, pattern, pattern])
        if category != 'all':
            where.append('category = ?')
            values.append(category)
        if enabled in {'enabled', 'disabled'}:
            where.append('enabled = ?')
            values.append(1 if enabled == 'enabled' else 0)
        clause = ' WHERE ' + ' AND '.join(where) if where else ''
        with connect(self.path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM brain_entries
                {clause}
                ORDER BY enabled DESC, weight DESC, updated_at DESC, id DESC
                """,
                values,
            ).fetchall()
        return [self._row(row) for row in rows]

    def categories(self) -> list[str]:
        with connect(self.path) as connection:
            rows = connection.execute(
                "SELECT DISTINCT category FROM brain_entries WHERE category <> '' ORDER BY category"
            ).fetchall()
        return [str(row['category']) for row in rows]

    def stats(self) -> dict[str, int]:
        with connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) AS total,
                    SUM(CASE WHEN enabled = 1 THEN 1 ELSE 0 END) AS enabled,
                    COUNT(DISTINCT category) AS categories
                FROM brain_entries
                """
            ).fetchone()
        return {
            'total': int(row['total'] or 0),
            'enabled': int(row['enabled'] or 0),
            'categories': int(row['categories'] or 0),
        }

    def relevant(self, query: str, limit: int = 6) -> list[BrainEntry]:
        entries = self.list(enabled='enabled')
        query_tokens = self._tokens(query)
        ranked: list[tuple[float, BrainEntry]] = []
        for entry in entries:
            title_tokens = self._tokens(entry.title)
            content_tokens = self._tokens(entry.content)
            category_tokens = self._tokens(entry.category)
            overlap = len(query_tokens & content_tokens)
            title_overlap = len(query_tokens & title_tokens)
            category_overlap = len(query_tokens & category_tokens)
            always_bonus = 25 if entry.category.casefold() in {'always', 'global', 'core'} else 0
            score = (
                overlap * 4
                + title_overlap * 8
                + category_overlap * 5
                + entry.weight
                + always_bonus
            )
            if query_tokens and score <= entry.weight and not always_bonus:
                continue
            ranked.append((float(score), entry))
        ranked.sort(key=lambda item: (item[0], item[1].weight, item[1].updated_at), reverse=True)
        return [entry for _score, entry in ranked[: max(1, int(limit))]]

    def as_context(self, query: str, limit: int = 6, max_chars: int = 5000) -> str:
        entries = self.relevant(query, limit=limit)
        if not entries:
            return ''
        parts = [
            'Релевантные рабочие правила из Brain Юмико.',
            'Используй их только по смыслу запроса. Более весомые записи важнее.',
        ]
        used = len('\n'.join(parts))
        for entry in entries:
            block = f"\n[{entry.category}; вес {entry.weight}] {entry.title}\n{entry.content}"
            remaining = max_chars - used
            if remaining <= 120:
                break
            if len(block) > remaining:
                block = block[:remaining].rstrip() + '…'
            parts.append(block)
            used += len(block)
        return '\n'.join(parts)

    @staticmethod
    def _tokens(value: str) -> set[str]:
        return {token.casefold() for token in _TOKEN.findall(value or '')}

    @staticmethod
    def _clean(title: str, content: str, category: str, weight: int) -> tuple[str, str, str, int]:
        clean_title = ' '.join(title.split())
        clean_content = content.strip()
        clean_category = ' '.join(category.split()).casefold() or 'general'
        clean_weight = int(weight)
        if not clean_title:
            raise ValueError('Название записи Brain не может быть пустым.')
        if not clean_content:
            raise ValueError('Содержимое записи Brain не может быть пустым.')
        if not 1 <= clean_weight <= 10:
            raise ValueError('Вес Brain должен быть от 1 до 10.')
        return clean_title, clean_content, clean_category, clean_weight

    @staticmethod
    def _row(row) -> BrainEntry:
        return BrainEntry(
            id=int(row['id']),
            title=str(row['title']),
            content=str(row['content']),
            category=str(row['category']),
            enabled=bool(row['enabled']),
            weight=int(row['weight']),
            source=str(row['source']),
            created_at=str(row['created_at']),
            updated_at=str(row['updated_at']),
        )

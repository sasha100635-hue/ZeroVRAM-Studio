from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from services.learning_database import (
    DATASET_VERDICTS,
    LEARNING_DB,
    connect,
    initialize,
    utc_now,
)


@dataclass(frozen=True)
class DatasetExample:
    id: int
    prompt: str
    response: str
    verdict: str
    source: str
    source_conversation_id: int | None
    source_message_id: int | None
    tags: str
    notes: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ImportResult:
    imported: int
    skipped: int
    errors: tuple[str, ...]


class DatasetStore:
    def __init__(self, path: Path = LEARNING_DB) -> None:
        self.path = path
        initialize(self.path)

    def create(
        self,
        prompt: str,
        response: str,
        verdict: str = 'pending',
        source: str = 'manual',
        source_conversation_id: int | None = None,
        source_message_id: int | None = None,
        tags: str = '',
        notes: str = '',
    ) -> int:
        clean_prompt, clean_response = self._clean_pair(prompt, response)
        self._validate_verdict(verdict)
        now = utc_now()
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO dataset_examples(
                    prompt, response, verdict, source,
                    source_conversation_id, source_message_id,
                    tags, notes, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_prompt,
                    clean_response,
                    verdict,
                    source.strip() or 'manual',
                    source_conversation_id,
                    source_message_id,
                    tags.strip(),
                    notes.strip(),
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def upsert_feedback(
        self,
        prompt: str,
        response: str,
        verdict: str,
        source_conversation_id: int | None,
        source_message_id: int | None,
    ) -> int:
        clean_prompt, clean_response = self._clean_pair(prompt, response)
        self._validate_verdict(verdict)
        now = utc_now()
        with connect(self.path) as connection:
            if source_message_id is not None:
                existing = connection.execute(
                    "SELECT id FROM dataset_examples WHERE source_message_id = ?",
                    (int(source_message_id),),
                ).fetchone()
                if existing:
                    connection.execute(
                        """
                        UPDATE dataset_examples
                        SET prompt = ?, response = ?, verdict = ?, source = 'chat_feedback',
                            source_conversation_id = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            clean_prompt,
                            clean_response,
                            verdict,
                            source_conversation_id,
                            now,
                            int(existing['id']),
                        ),
                    )
                    return int(existing['id'])

            cursor = connection.execute(
                """
                INSERT INTO dataset_examples(
                    prompt, response, verdict, source,
                    source_conversation_id, source_message_id,
                    tags, notes, created_at, updated_at
                )
                VALUES (?, ?, ?, 'chat_feedback', ?, ?, '', '', ?, ?)
                """,
                (
                    clean_prompt,
                    clean_response,
                    verdict,
                    source_conversation_id,
                    source_message_id,
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def update(
        self,
        example_id: int,
        prompt: str,
        response: str,
        verdict: str,
        tags: str = '',
        notes: str = '',
    ) -> None:
        clean_prompt, clean_response = self._clean_pair(prompt, response)
        self._validate_verdict(verdict)
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                UPDATE dataset_examples
                SET prompt = ?, response = ?, verdict = ?, tags = ?, notes = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_prompt,
                    clean_response,
                    verdict,
                    tags.strip(),
                    notes.strip(),
                    utc_now(),
                    int(example_id),
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f'Пример не найден: {example_id}')

    def delete(self, example_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute(
                'DELETE FROM dataset_examples WHERE id = ?',
                (int(example_id),),
            )

    def get(self, example_id: int) -> DatasetExample | None:
        with connect(self.path) as connection:
            row = connection.execute(
                'SELECT * FROM dataset_examples WHERE id = ?',
                (int(example_id),),
            ).fetchone()
        return self._row(row) if row else None

    def verdict_for_message(self, source_message_id: int | None) -> str:
        if source_message_id is None:
            return ''
        with connect(self.path) as connection:
            row = connection.execute(
                'SELECT verdict FROM dataset_examples WHERE source_message_id = ?',
                (int(source_message_id),),
            ).fetchone()
        return str(row['verdict']) if row else ''

    def list(self, query: str = '', verdict: str = 'all') -> list[DatasetExample]:
        where: list[str] = []
        values: list[object] = []
        clean_query = query.strip()
        if clean_query:
            where.append(
                '(prompt LIKE ? OR response LIKE ? OR tags LIKE ? OR notes LIKE ? OR source LIKE ?)'
            )
            pattern = f'%{clean_query}%'
            values.extend([pattern, pattern, pattern, pattern, pattern])
        if verdict != 'all':
            self._validate_verdict(verdict)
            where.append('verdict = ?')
            values.append(verdict)
        clause = ' WHERE ' + ' AND '.join(where) if where else ''
        with connect(self.path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM dataset_examples
                {clause}
                ORDER BY updated_at DESC, id DESC
                """,
                values,
            ).fetchall()
        return [self._row(row) for row in rows]

    def stats(self) -> dict[str, int]:
        result = {'total': 0, 'pending': 0, 'approved': 0, 'rejected': 0}
        with connect(self.path) as connection:
            rows = connection.execute(
                'SELECT verdict, COUNT(*) AS count FROM dataset_examples GROUP BY verdict'
            ).fetchall()
        for row in rows:
            result[str(row['verdict'])] = int(row['count'])
            result['total'] += int(row['count'])
        return result

    def export_jsonl(self, destination: Path, verdict: str = 'approved') -> int:
        examples = self.list(verdict=verdict)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('w', encoding='utf-8', newline='\n') as handle:
            for item in examples:
                payload = {
                    'messages': [
                        {'role': 'user', 'content': item.prompt},
                        {'role': 'assistant', 'content': item.response},
                    ],
                    'metadata': {
                        'id': item.id,
                        'verdict': item.verdict,
                        'source': item.source,
                        'tags': item.tags,
                        'notes': item.notes,
                    },
                }
                handle.write(json.dumps(payload, ensure_ascii=False) + '\n')
        return len(examples)

    def import_jsonl(self, source: Path) -> ImportResult:
        imported = 0
        skipped = 0
        errors: list[str] = []
        with source.open('r', encoding='utf-8-sig') as handle:
            for line_number, line in enumerate(handle, start=1):
                clean = line.strip()
                if not clean:
                    continue
                try:
                    payload = json.loads(clean)
                    prompt, response, verdict, tags, notes = self._parse_import(payload)
                    if self._pair_exists(prompt, response):
                        skipped += 1
                        continue
                    self.create(
                        prompt=prompt,
                        response=response,
                        verdict=verdict,
                        source='jsonl_import',
                        tags=tags,
                        notes=notes,
                    )
                    imported += 1
                except Exception as exc:
                    errors.append(f'Строка {line_number}: {exc}')
        return ImportResult(imported, skipped, tuple(errors))

    def _pair_exists(self, prompt: str, response: str) -> bool:
        with connect(self.path) as connection:
            row = connection.execute(
                'SELECT 1 FROM dataset_examples WHERE prompt = ? AND response = ? LIMIT 1',
                (prompt.strip(), response.strip()),
            ).fetchone()
        return row is not None

    @staticmethod
    def _parse_import(payload: object) -> tuple[str, str, str, str, str]:
        if not isinstance(payload, dict):
            raise ValueError('ожидался JSON-объект')
        metadata = payload.get('metadata') if isinstance(payload.get('metadata'), dict) else {}
        if isinstance(payload.get('messages'), list):
            prompt = ''
            response = ''
            for message in payload['messages']:
                if not isinstance(message, dict):
                    continue
                role = str(message.get('role', ''))
                content = str(message.get('content', '')).strip()
                if role == 'user' and not prompt:
                    prompt = content
                elif role == 'assistant' and not response:
                    response = content
            verdict = str(metadata.get('verdict', 'approved'))
            tags = str(metadata.get('tags', ''))
            notes = str(metadata.get('notes', ''))
            return prompt, response, verdict, tags, notes
        return (
            str(payload.get('prompt', '')),
            str(payload.get('response', payload.get('completion', ''))),
            str(payload.get('verdict', 'approved')),
            str(payload.get('tags', '')),
            str(payload.get('notes', '')),
        )

    @staticmethod
    def _clean_pair(prompt: str, response: str) -> tuple[str, str]:
        clean_prompt = prompt.strip()
        clean_response = response.strip()
        if not clean_prompt:
            raise ValueError('Prompt не может быть пустым.')
        if not clean_response:
            raise ValueError('Ответ не может быть пустым.')
        return clean_prompt, clean_response

    @staticmethod
    def _validate_verdict(value: str) -> None:
        if value not in DATASET_VERDICTS:
            raise ValueError(f'Неизвестный статус датасета: {value}')

    @staticmethod
    def _row(row) -> DatasetExample:
        return DatasetExample(
            id=int(row['id']),
            prompt=str(row['prompt']),
            response=str(row['response']),
            verdict=str(row['verdict']),
            source=str(row['source']),
            source_conversation_id=(
                int(row['source_conversation_id'])
                if row['source_conversation_id'] is not None else None
            ),
            source_message_id=(
                int(row['source_message_id'])
                if row['source_message_id'] is not None else None
            ),
            tags=str(row['tags']),
            notes=str(row['notes']),
            created_at=str(row['created_at']),
            updated_at=str(row['updated_at']),
        )

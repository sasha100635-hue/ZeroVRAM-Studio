from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from services.learning_database import LEARNING_DB, connect, initialize, utc_now


@dataclass(frozen=True)
class PromptExperiment:
    id: int
    title: str
    project_id: int | None
    system_prompt: str
    variables_json: str
    prompt_a: str
    prompt_b: str
    result_a: str
    result_b: str
    temperature_a: float
    temperature_b: float
    score_a: int
    score_b: int
    notes: str
    created_at: str
    updated_at: str


class PromptLabStore:
    def __init__(self, path: Path = LEARNING_DB) -> None:
        self.path = path
        initialize(self.path)

    def create(self, **values) -> int:
        clean = self._clean(values)
        now = utc_now()
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO prompt_experiments(
                    title, project_id, system_prompt, variables_json,
                    prompt_a, prompt_b, result_a, result_b,
                    temperature_a, temperature_b, score_a, score_b,
                    notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean['title'], clean['project_id'], clean['system_prompt'],
                    clean['variables_json'], clean['prompt_a'], clean['prompt_b'],
                    clean['result_a'], clean['result_b'], clean['temperature_a'],
                    clean['temperature_b'], clean['score_a'], clean['score_b'],
                    clean['notes'], now, now,
                ),
            )
            return int(cursor.lastrowid)

    def update(self, experiment_id: int, **values) -> None:
        clean = self._clean(values)
        with connect(self.path) as connection:
            cursor = connection.execute(
                """
                UPDATE prompt_experiments
                SET title = ?, project_id = ?, system_prompt = ?, variables_json = ?,
                    prompt_a = ?, prompt_b = ?, result_a = ?, result_b = ?,
                    temperature_a = ?, temperature_b = ?, score_a = ?, score_b = ?,
                    notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    clean['title'], clean['project_id'], clean['system_prompt'],
                    clean['variables_json'], clean['prompt_a'], clean['prompt_b'],
                    clean['result_a'], clean['result_b'], clean['temperature_a'],
                    clean['temperature_b'], clean['score_a'], clean['score_b'],
                    clean['notes'], utc_now(), int(experiment_id),
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f'Эксперимент не найден: {experiment_id}')

    def delete(self, experiment_id: int) -> None:
        with connect(self.path) as connection:
            connection.execute('DELETE FROM prompt_experiments WHERE id = ?', (int(experiment_id),))

    def get(self, experiment_id: int) -> PromptExperiment | None:
        with connect(self.path) as connection:
            row = connection.execute(
                'SELECT * FROM prompt_experiments WHERE id = ?', (int(experiment_id),)
            ).fetchone()
        return self._row(row) if row else None

    def list(self, query: str = '') -> list[PromptExperiment]:
        values: list[object] = []
        clause = ''
        if query.strip():
            pattern = f'%{query.strip()}%'
            clause = 'WHERE title LIKE ? OR prompt_a LIKE ? OR prompt_b LIKE ? OR notes LIKE ?'
            values = [pattern, pattern, pattern, pattern]
        with connect(self.path) as connection:
            rows = connection.execute(
                f"SELECT * FROM prompt_experiments {clause} ORDER BY updated_at DESC, id DESC",
                values,
            ).fetchall()
        return [self._row(row) for row in rows]

    @staticmethod
    def _clean(values: dict) -> dict:
        title = ' '.join(str(values.get('title', '')).split()) or 'Без названия'
        score_a = max(0, min(10, int(values.get('score_a', 0))))
        score_b = max(0, min(10, int(values.get('score_b', 0))))
        return {
            'title': title,
            'project_id': (
                int(values['project_id']) if values.get('project_id') is not None else None
            ),
            'system_prompt': str(values.get('system_prompt', '')).strip(),
            'variables_json': str(values.get('variables_json', '{}')).strip() or '{}',
            'prompt_a': str(values.get('prompt_a', '')).strip(),
            'prompt_b': str(values.get('prompt_b', '')).strip(),
            'result_a': str(values.get('result_a', '')).strip(),
            'result_b': str(values.get('result_b', '')).strip(),
            'temperature_a': float(values.get('temperature_a', 0.7)),
            'temperature_b': float(values.get('temperature_b', 0.7)),
            'score_a': score_a,
            'score_b': score_b,
            'notes': str(values.get('notes', '')).strip(),
        }

    @staticmethod
    def _row(row) -> PromptExperiment:
        return PromptExperiment(
            id=int(row['id']),
            title=str(row['title']),
            project_id=int(row['project_id']) if row['project_id'] is not None else None,
            system_prompt=str(row['system_prompt']),
            variables_json=str(row['variables_json']),
            prompt_a=str(row['prompt_a']),
            prompt_b=str(row['prompt_b']),
            result_a=str(row['result_a']),
            result_b=str(row['result_b']),
            temperature_a=float(row['temperature_a']),
            temperature_b=float(row['temperature_b']),
            score_a=int(row['score_a']),
            score_b=int(row['score_b']),
            notes=str(row['notes']),
            created_at=str(row['created_at']),
            updated_at=str(row['updated_at']),
        )

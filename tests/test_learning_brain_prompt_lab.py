from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from services.brain_store import BrainStore
from services.dataset_store import DatasetStore
from services.prompt_lab_store import PromptLabStore


class LearningStoresTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / 'learning.db'
        self.dataset = DatasetStore(self.db)
        self.brain = BrainStore(self.db)
        self.lab = PromptLabStore(self.db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_feedback_upsert_and_jsonl_export(self) -> None:
        example_id = self.dataset.upsert_feedback(
            'Как исправить OOM?',
            'Уменьши разрешение.',
            'approved',
            10,
            20,
        )
        second_id = self.dataset.upsert_feedback(
            'Как исправить OOM?',
            'Сначала проверь разрешение и batch.',
            'rejected',
            10,
            20,
        )
        self.assertEqual(example_id, second_id)
        self.assertEqual(self.dataset.verdict_for_message(20), 'rejected')
        target = Path(self.temp.name) / 'dataset.jsonl'
        count = self.dataset.export_jsonl(target, verdict='all')
        self.assertEqual(count, 1)
        payload = json.loads(target.read_text(encoding='utf-8').splitlines()[0])
        self.assertEqual(payload['messages'][0]['role'], 'user')

    def test_jsonl_import_deduplicates(self) -> None:
        source = Path(self.temp.name) / 'import.jsonl'
        line = json.dumps(
            {
                'messages': [
                    {'role': 'user', 'content': 'Привет'},
                    {'role': 'assistant', 'content': 'Привет, мяф'},
                ],
                'metadata': {'verdict': 'approved'},
            },
            ensure_ascii=False,
        )
        source.write_text(line + '\n' + line + '\n', encoding='utf-8')
        result = self.dataset.import_jsonl(source)
        self.assertEqual(result.imported, 1)
        self.assertEqual(result.skipped, 1)

    def test_brain_relevance_and_disabled_entries(self) -> None:
        self.brain.create(
            'ComfyUI OOM',
            'При нехватке VRAM сначала снижай разрешение и batch size.',
            category='comfyui',
            weight=9,
        )
        self.brain.create(
            'Unrelated disabled',
            'Никогда не должно попасть в контекст.',
            category='always',
            enabled=False,
            weight=10,
        )
        context = self.brain.as_context('Как исправить OOM в ComfyUI?')
        self.assertIn('снижай разрешение', context)
        self.assertNotIn('Никогда не должно', context)

    def test_prompt_lab_crud(self) -> None:
        experiment_id = self.lab.create(
            title='A/B test',
            variables_json='{"topic":"AI"}',
            prompt_a='Расскажи про {{topic}}',
            prompt_b='Объясни {{topic}}',
            result_a='A result',
            result_b='B result',
            score_a=7,
            score_b=9,
        )
        item = self.lab.get(experiment_id)
        self.assertIsNotNone(item)
        self.assertEqual(item.score_b, 9)
        self.lab.update(
            experiment_id,
            title='Updated',
            prompt_a='A',
            prompt_b='B',
            result_a='RA',
            result_b='RB',
            variables_json='{}',
        )
        self.assertEqual(self.lab.get(experiment_id).title, 'Updated')
        self.lab.delete(experiment_id)
        self.assertIsNone(self.lab.get(experiment_id))


if __name__ == '__main__':
    unittest.main()

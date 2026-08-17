from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services.memory_store import MemoryStore


class MemoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = MemoryStore(
            Path(self.temp_dir.name) / "memory.db"
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_auto_capture_and_categories(self) -> None:
        ids = self.store.auto_capture(
            "Меня зовут Саша. "
            "Мне нравится тёмный интерфейс. "
            "Мой проект называется Юмико."
        )
        self.assertGreaterEqual(len(ids), 3)

        categories = {item.category for item in self.store.list()}
        self.assertIn("Личное", categories)
        self.assertIn("Предпочтения", categories)
        self.assertIn("Проекты", categories)

    def test_deduplicate_exact_memory(self) -> None:
        first = self.store.add(
            "Предпочтения",
            "Мне нравится тёмный интерфейс.",
            3,
            source="auto",
        )
        second = self.store.add(
            "Предпочтения",
            "Мне нравится тёмный интерфейс!",
            5,
            source="auto",
        )
        self.assertEqual(first, second)
        self.assertEqual(len(self.store.list()), 1)
        self.assertEqual(self.store.list()[0].importance, 5)

    def test_relevant_context(self) -> None:
        self.store.add(
            "Предпочтения",
            "Мне нравится тёмный интерфейс.",
            4,
        )
        self.store.add(
            "Проекты",
            "Проект Юмико находится на диске F.",
            4,
        )

        context = self.store.as_context(
            query="Какой интерфейс мне нравится?",
            limit=3,
        )
        self.assertIn("тёмный интерфейс", context)
        self.assertNotIn("диске F", context)

    def test_update_and_delete_auto(self) -> None:
        item_id = self.store.add(
            "Общее",
            "Черновая запись.",
            2,
            source="auto",
        )
        self.store.update(
            item_id,
            "Работа",
            "Рабочая запись.",
            4,
        )
        item = self.store.get(item_id)
        self.assertIsNotNone(item)
        self.assertEqual(item.category, "Работа")
        self.assertEqual(item.importance, 4)

        deleted = self.store.delete_auto()
        self.assertEqual(deleted, 1)
        self.assertEqual(self.store.list(), [])


if __name__ == "__main__":
    unittest.main()

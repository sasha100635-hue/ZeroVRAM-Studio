from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services.document_store import DocumentStore
from services.persona_store import PersonaStore


class DocumentStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.store = DocumentStore(
            db_path=root / "documents.db",
            files_dir=root / "files",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_import_search_context_and_delete(self) -> None:
        source = Path(self.temp_dir.name) / "project_notes.txt"
        source.write_text(
            "Проект Юмико использует отдельный Ollama сервер на порту 11438.\n\n"
            "Интерфейс выполнен в розово-лавандовом стиле.",
            encoding="utf-8",
        )

        document_id = self.store.import_file(source)
        item = self.store.get(document_id)
        self.assertIsNotNone(item)
        self.assertGreaterEqual(item.chunk_count, 1)

        hits = self.store.search("На каком порту Ollama?", limit=3)
        self.assertTrue(hits)
        self.assertIn("11438", hits[0].content)

        context = self.store.as_context(
            "порт сервера Ollama",
            limit=3,
            max_chars=3000,
        )
        self.assertIn("project_notes.txt", context)
        self.assertIn("11438", context)

        self.store.delete(document_id)
        self.assertEqual(self.store.list(), [])

    def test_duplicate_file_returns_existing_id(self) -> None:
        source = Path(self.temp_dir.name) / "same.md"
        source.write_text("Одинаковый документ.", encoding="utf-8")

        first = self.store.import_file(source)
        second = self.store.import_file(source)
        self.assertEqual(first, second)
        self.assertEqual(len(self.store.list()), 1)


class PersonaCoreTests(unittest.TestCase):
    def test_catgirl_identity_is_always_in_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = PersonaStore(Path(temp_dir) / "persona.json")
            prompt = store.build_system_prompt()
        self.assertIn("девушка-кошка", prompt)
        self.assertIn("мяф", prompt)
        self.assertNotIn("возраст", prompt.casefold())


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from hashlib import sha256
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from services.chat_memory_v1_context_service import ChatMemoryV1ContextService
from services.chat_memory_v1_store import ChatMemoryV1Store


class ChatMemoryV1ContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = ChatMemoryV1Store(self.root / "v1.db")
        self.time = "2026-08-10T15:07:00+00:00"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def fact(self, content: str, key: str, topics=()):
        return self.store.save_fact(
            action="SAVE_FACT", content=content, canonical_key=key,
            importance=4, confidence=0.9, attribution="USER_STATED",
            epistemic_status="FACT", source_chat_id=1,
            source_message_ids=(1, 2), source_evidence=content,
            recorded_at=self.time, topics=topics,
        )

    def test_irrelevant_below_threshold_is_not_injected_and_budget_is_hard(self) -> None:
        self.fact("Пользователь чинит трактор", "work.tractor", ["mechanics"])
        service = ChatMemoryV1ContextService(self.store, relevance_threshold=2.5, character_budget=800)
        result = service.build_context("Расскажи о морских звёздах")
        self.assertTrue(result.attempted)
        self.assertEqual(result.text, "")
        self.assertLessEqual(result.characters, 800)

    def test_retrieves_fact_and_time_weighted_diary(self) -> None:
        self.fact("Пользователь предпочитает зелёный чай", "drink.preference", ["чай", "напиток"])
        self.store.write_diary(
            summary="Пользователь и Юмико завершили важный модуль памяти",
            importance=5, confidence=0.9, source_chat_id=1,
            source_message_ids=(3, 4), recorded_at=self.time, topics=["память"],
        )
        service = ChatMemoryV1ContextService(self.store)
        self.assertIn("зелёный чай", service.build_context("Какой чай предпочитает пользователь?").text)
        self.assertIn("DIARY", service.build_context("Что важного произошло сегодня?").text)

    def test_legacy_social_global_are_read_only_and_prompts_excluded(self) -> None:
        legacy = self.root / "legacy.db"
        with closing(sqlite3.connect(legacy)) as connection, connection:
            connection.execute("CREATE TABLE memory_items (id INTEGER PRIMARY KEY, content TEXT, importance INTEGER, created_at TEXT, updated_at TEXT, category TEXT, namespace TEXT, enabled INTEGER)")
            connection.executemany(
                "INSERT INTO memory_items VALUES (?, ?, 5, ?, ?, ?, ?, 1)",
                [
                    (1, "Любимый напиток пользователя зелёный чай", self.time, self.time, "Предпочтения", "SOCIAL"),
                    (2, "Секретное правило FLUX prompt", self.time, self.time, "Промпты", "PROMPTS"),
                ],
            )
        before = sha256(legacy.read_bytes()).hexdigest()
        service = ChatMemoryV1ContextService(self.store, legacy_memory_path=legacy, legacy_limit=4)
        result = service.build_context("Какой любимый напиток пользователя?")
        after = sha256(legacy.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertIn("зелёный чай", result.text)
        self.assertNotIn("FLUX", result.text)


if __name__ == "__main__":
    unittest.main()

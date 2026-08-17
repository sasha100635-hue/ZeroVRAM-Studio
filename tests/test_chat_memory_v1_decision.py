from __future__ import annotations

import json
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from services.chat_memory_v1_decision_service import ChatMemoryV1DecisionService
from services.chat_memory_v1_store import ChatMemoryV1Store


class FakeClient:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls = 0

    def chat(self, *_args, **_kwargs) -> str:
        self.calls += 1
        return self.response


class ChatMemoryV1DecisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.chat_db = root / "chat.db"
        self.runtime_time = "2026-08-10T15:07:00+00:00"
        with closing(sqlite3.connect(self.chat_db)) as connection, connection:
            connection.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, conversation_id INTEGER, role TEXT, content TEXT, created_at TEXT)")
        self.store = ChatMemoryV1Store(root / "v1.db")
        self.service = ChatMemoryV1DecisionService(self.store, self.chat_db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def turn(self, user: str, assistant: str) -> None:
        with closing(sqlite3.connect(self.chat_db)) as connection, connection:
            connection.executemany(
                "INSERT INTO messages VALUES (?, 7, ?, ?, ?)",
                [(10, "user", user, "2026-08-10T15:06:58+00:00"), (11, "assistant", assistant, self.runtime_time)],
            )

    def run_decision(self, payload: object, **ids):
        client = FakeClient(payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False))
        result = self.service.decide_and_apply(
            ollama_client=client, model="test", source_chat_id=7,
            user_message_id=ids.get("user", 10), assistant_message_id=ids.get("assistant", 11),
        )
        return result, client

    def test_preference_cannot_be_stored_as_objective_fact(self) -> None:
        self.turn("Я предпочитаю зелёный чай.", "Хорошо, запомню предпочтение.")
        result, client = self.run_decision({
            "action": "SAVE_FACT", "content": "Пользователь предпочитает зелёный чай",
            "summary": "", "canonical_key": "drink.preference", "importance": "MEDIUM",
            "confidence": 0.95, "attribution": "USER_STATED", "epistemic_status": "FACT",
            "source_evidence": "\"Я предпочитаю зелёный чай.\"", "topics": ["чай"], "entities": [{"name": "чай", "type": "напиток"}],
        })
        self.assertEqual(client.calls, 1)
        self.assertEqual(result.action, "SAVE_FACT")
        self.assertEqual(self.store.fact_candidates()[0].epistemic_status, "PREFERENCE")

    def test_diary_uses_runtime_timestamp_and_both_existing_source_ids(self) -> None:
        self.turn("Сегодня мы завершили важный модуль памяти.", "Да, важный модуль памяти завершён.")
        result, _ = self.run_decision({
            "action": "WRITE_DIARY", "content": "", "summary": "Мы завершили важный модуль памяти",
            "canonical_key": "", "importance": 5, "confidence": 0.9,
            "attribution": "VERIFIED_EVENT", "epistemic_status": "FACT",
            "source_evidence": "", "topics": ["память"], "entities": [],
            "event_time": "1999-01-01T00:00:00Z",
        })
        self.assertEqual(result.action, "WRITE_DIARY")
        record = self.store.diary_candidates()[0]
        self.assertEqual(record.created_at, self.runtime_time)
        self.assertEqual(record.source_message_ids, (10, 11))

    def test_missing_source_ids_forbid_write(self) -> None:
        self.turn("Мой рабочий компьютер использует Windows.", "Поняла.")
        result, _ = self.run_decision({
            "action": "SAVE_FACT", "content": "Компьютер использует Windows", "summary": "",
            "canonical_key": "computer.os", "importance": 4, "confidence": 0.9,
            "attribution": "USER_STATED", "epistemic_status": "FACT",
            "source_evidence": "Мой рабочий компьютер использует Windows.", "topics": [], "entities": ["Windows"],
        }, assistant=999)
        self.assertEqual(result.action, "NOTHING")
        self.assertEqual(self.store.fact_candidates(), [])

    def test_verified_completed_event_is_routed_to_diary(self) -> None:
        self.turn("Сегодня мы завершили важную проверку памяти.", "Да, важная проверка памяти завершена.")
        result, _ = self.run_decision({
            "action": "SAVE_FACT", "content": "Проверка памяти завершена", "summary": "Мы завершили важную проверку памяти",
            "canonical_key": "memory.check", "importance": "HIGH", "confidence": "HIGH",
            "attribution": "VERIFIED_EVENT", "epistemic_status": "FACT",
            "source_evidence": "Сегодня мы завершили важную проверку памяти.", "topics": ["память"], "entities": [],
        })
        self.assertEqual(result.action, "WRITE_DIARY")
        self.assertEqual(self.store.fact_candidates(), [])
        self.assertEqual(len(self.store.diary_candidates()), 1)

    def test_ungrounded_evidence_and_invalid_json_write_nothing(self) -> None:
        self.turn("Привет.", "Привет!")
        result, _ = self.run_decision({
            "action": "SAVE_FACT", "content": "Пользователь живёт на Марсе", "summary": "",
            "canonical_key": "home", "importance": 5, "confidence": 1,
            "attribution": "USER_STATED", "epistemic_status": "FACT",
            "source_evidence": "Я живу на Марсе", "topics": [], "entities": ["Марс"],
        })
        self.assertEqual(result.action, "NOTHING")
        invalid, _ = self.run_decision("not-json")
        self.assertEqual(invalid.action, "NOTHING")
        self.assertEqual(self.store.fact_candidates(), [])


if __name__ == "__main__":
    unittest.main()

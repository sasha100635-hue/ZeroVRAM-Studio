from __future__ import annotations

import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from services.chat_memory_v1_store import ChatMemoryV1Store


class ChatMemoryV1StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = ChatMemoryV1Store(Path(self.temp.name) / "v1.db")
        self.time = "2026-08-10T15:07:00+00:00"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def save(self, content="Пользователь использует Windows", key="user.os", action="SAVE_FACT", confidence=0.9):
        return self.store.save_fact(
            action=action, content=content, canonical_key=key,
            importance=4, confidence=confidence, attribution="USER_STATED",
            epistemic_status="FACT", source_chat_id=1,
            source_message_ids=(10, 11), source_evidence=content,
            recorded_at=self.time, topics=["computer"], entities=["Windows"],
        )

    def test_schema_and_exact_duplicate_reinforcement(self) -> None:
        first = self.save()
        second = self.save()
        self.assertEqual(first, second)
        with closing(sqlite3.connect(self.store.path)) as connection, connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM long_term_facts").fetchone()[0], 1)
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("long_term_facts", tables)
        self.assertIn("diary_entries", tables)

    def test_update_supersedes_confirmed_change_without_silent_overwrite(self) -> None:
        first = self.save("Пользователь использует Windows", "user.os")
        second = self.save("Пользователь теперь использует Linux", "user.os", "UPDATE_FACT", 0.95)
        self.assertNotEqual(first, second)
        with closing(sqlite3.connect(self.store.path)) as connection, connection:
            statuses = dict(connection.execute("SELECT id, status FROM long_term_facts"))
        self.assertEqual(statuses[first], "superseded")
        self.assertEqual(statuses[second], "active")

    def test_separate_database_instances_never_share_records(self) -> None:
        other = ChatMemoryV1Store(Path(self.temp.name) / "other" / "v1.db")
        self.save()
        self.assertEqual(len(self.store.fact_candidates()), 1)
        self.assertEqual(len(other.fact_candidates()), 0)


if __name__ == "__main__":
    unittest.main()

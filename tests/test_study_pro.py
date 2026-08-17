from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.brain_store import BrainStore
from services.topic_study_store import TopicStudyStore


class StudyProTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "learning.db"
        self.store = TopicStudyStore(self.db)
        self.brain = BrainStore(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_reliability_heuristic(self):
        official = self.store.reliability_for_url(
            "https://docs.python.org/3/library/sqlite3.html",
            True,
            3000,
        )
        social = self.store.reliability_for_url(
            "https://reddit.com/r/test",
            False,
            100,
        )
        self.assertGreater(official, social)

    def test_quality_fields_and_approval(self):
        session = self.store.create_session(
            "Prompting", "", "duckduckgo", False
        )
        self.store.add_source(
            session, 1, "Docs", "https://docs.example.com",
            "snippet", "content", True, reliability=88
        )
        candidate = self.store.add_candidate(
            session, "Output format", "Specify JSON output.",
            "prompts", 8, [1], confidence=91,
            stale_after_days=365
        )
        self.store.finish_session(session, "completed", "summary")
        loaded = self.store.get_candidate(candidate)
        self.assertEqual(loaded.confidence, 91)
        self.assertEqual(loaded.stale_after_days, 365)
        brain_id = self.store.approve_candidate(candidate, self.brain)
        self.assertIsNotNone(self.brain.get(brain_id))
        finished = self.store.get_session(session)
        self.assertEqual(finished.average_reliability, 88)
        self.assertEqual(finished.average_confidence, 91)

    def test_queue_and_duplicate_guard(self):
        one = self.store.enqueue("Flux prompts")
        two = self.store.enqueue("flux prompts")
        self.assertEqual(one, two)
        item = self.store.next_queue_item()
        self.assertEqual(item.id, one)
        self.store.update_queue(one, "running")
        self.store.update_queue(one, "completed", session_id=None)
        self.assertEqual(self.store.list_queue()[0].status, "completed")

    def test_stale_candidates(self):
        session = self.store.create_session("Old", "", "duckduckgo", False)
        self.store.add_source(
            session, 1, "Source", "https://example.com",
            "", "", True
        )
        candidate_id = self.store.add_candidate(
            session, "Old rule", "Old content", "study", 5, [1],
            confidence=70, stale_after_days=30
        )
        self.store.approve_candidate(candidate_id, self.brain)
        old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        from services.learning_database import connect
        with connect(self.db) as connection:
            connection.execute(
                "UPDATE study_candidates SET reviewed_at = ? WHERE id = ?",
                (old, candidate_id),
            )
        self.assertEqual(len(self.store.stale_candidates()), 1)


if __name__ == "__main__":
    unittest.main()

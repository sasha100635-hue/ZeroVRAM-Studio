from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from threading import Event

from app.config import AppConfig
from services.brain_store import BrainStore
from services.topic_study_service import TopicStudyService
from services.topic_study_store import TopicStudyStore
from services.web_search_service import SearchResult


class FakeWebSearch:
    def search(
        self,
        query,
        provider="duckduckgo",
        brave_api_key="",
        count=5,
        timeout=15,
    ):
        return [
            SearchResult(
                "Official guide",
                "https://example.com/guide",
                "Guide snippet",
            ),
            SearchResult(
                "Research notes",
                "https://example.org/notes",
                "Notes snippet",
            ),
        ][:count]

    def fetch_page(self, url, timeout=15, max_chars=6500):
        return (
            url,
            (
                "Prompt quality improves when the objective, constraints, "
                "input format and expected output are specified clearly."
            ),
        )


class FakeOllama:
    def __init__(self, response: str):
        self.response = response
        self.calls = []

    def chat(
        self,
        model,
        messages,
        temperature=0.75,
        cancel_event=None,
    ):
        self.calls.append(
            {
                "model": model,
                "messages": messages,
                "temperature": temperature,
            }
        )
        return self.response


class TopicStudyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.db = root / "learning.db"
        self.settings = root / "settings.json"
        self.config = AppConfig(self.settings)
        self.store = TopicStudyStore(self.db)
        self.brain = BrainStore(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_store_approval_and_provenance(self):
        session_id = self.store.create_session(
            "Prompt engineering",
            "",
            "duckduckgo",
            False,
        )
        self.store.add_source(
            session_id,
            1,
            "Guide",
            "https://example.com/guide",
            "snippet",
            "page",
            True,
        )
        candidate_id = self.store.add_candidate(
            session_id,
            "Clear objective",
            "State the objective and output format clearly.",
            "prompts",
            7,
            [1],
        )
        self.assertIsNotNone(candidate_id)

        brain_id = self.store.approve_candidate(
            candidate_id,
            self.brain,
        )
        entry = self.brain.get(brain_id)
        self.assertIsNotNone(entry)
        self.assertTrue(entry.enabled)
        self.assertIn("web-study:", entry.source)
        self.assertIn("example.com", entry.source)

    def test_duplicate_candidate_is_skipped(self):
        first_session = self.store.create_session(
            "One",
            "",
            "duckduckgo",
            False,
        )
        second_session = self.store.create_session(
            "Two",
            "",
            "duckduckgo",
            False,
        )
        first = self.store.add_candidate(
            first_session,
            "Same title",
            "Same reusable content.",
            "study",
            5,
            [1],
        )
        second = self.store.add_candidate(
            second_session,
            "Same title",
            "Same reusable content.",
            "study",
            5,
            [1],
        )
        self.assertIsNotNone(first)
        self.assertIsNone(second)

    def test_service_studies_and_auto_activates(self):
        response = """
        ```json
        {
          "summary": "Useful prompt structure was identified.",
          "entries": [
            {
              "title": "Specify the output",
              "content": "State the desired output format and constraints explicitly.",
              "category": "prompts",
              "weight": 7,
              "source_indexes": [1, 2]
            }
          ]
        }
        ```
        """
        fake_ollama = FakeOllama(response)
        service = TopicStudyService(
            self.config,
            self.store,
            self.brain,
            web_search=FakeWebSearch(),
            ollama_client=fake_ollama,
        )
        result = service.study(
            "Prompt engineering",
            source_count=2,
            max_entries=3,
            auto_activate=True,
        )
        self.assertEqual(result.source_count, 2)
        self.assertEqual(result.candidate_count, 1)
        self.assertEqual(result.approved_count, 1)
        self.assertEqual(len(self.brain.list()), 1)

        system_text = fake_ollama.calls[0]["messages"][0]["content"]
        self.assertIn("недоверенным материалом", system_text)

    def test_cancelled_session(self):
        service = TopicStudyService(
            self.config,
            self.store,
            self.brain,
            web_search=FakeWebSearch(),
            ollama_client=FakeOllama("{}"),
        )
        cancel = Event()
        cancel.set()
        with self.assertRaises(RuntimeError):
            service.study(
                "Cancelled topic",
                cancel_event=cancel,
            )
        sessions = self.store.list_sessions()
        self.assertEqual(sessions[0].status, "cancelled")

    def test_json_parser(self):
        value = TopicStudyService.parse_json_payload(
            'text before {"summary":"ok","entries":[]} text after'
        )
        self.assertEqual(value["summary"], "ok")


if __name__ == "__main__":
    unittest.main()

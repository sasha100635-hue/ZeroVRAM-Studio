from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from app.config import AppConfig
from services.brain_store import BrainStore
from services.media_generation_service import MediaGenerationService
from services.media_profile_store import MediaProfileStore


class FakeOllama:
    def __init__(self, response: str = "anime girl with cat ears") -> None:
        self.response = response
        self.calls: list[dict] = []

    def chat(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.0,
        cancel_event: threading.Event | None = None,
    ) -> str:
        self.calls.append(
            {
                "model": model,
                "messages": messages,
                "temperature": temperature,
            }
        )
        return self.response


class MediaBrainBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.db = root / "learning.db"
        self.config = AppConfig(root / "settings.json")
        self.profiles = MediaProfileStore(
            root / "profiles.json",
            root / "workflows",
        )
        self.brain = BrainStore(self.db)
        self.ollama = FakeOllama()
        self.service = MediaGenerationService(
            self.config,
            self.profiles,
            self.brain,
            ollama_client=self.ollama,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_prepare_prompt_includes_brain_context(self) -> None:
        self.brain.create(
            "Anime prompt structure",
            "Use anime style, composition, anatomy, character consistency and negative prompt best practices.",
            category="prompting",
            weight=10,
            source="study",
        )
        prepared = self.service.prepare_prompt(
            "Сгенерируй Юмико в аниме стиле",
            "image",
            style_hint="аниме, мягкий свет",
            context_bundle={"use_brain": True},
        )
        self.assertTrue(prepared.brain_context)
        self.assertIn("Anime prompt structure", prepared.brain_titles)
        sent = self.ollama.calls[-1]["messages"][-1]["content"]
        self.assertIn("Контекст Brain:", sent)
        self.assertIn("character consistency", sent)

    def test_prepare_prompt_without_brain_returns_empty_brain_meta(self) -> None:
        prepared = self.service.prepare_prompt(
            "Сгенерируй рыцаря",
            "image",
            context_bundle={"use_brain": False},
        )
        self.assertEqual(prepared.brain_context, "")
        self.assertEqual(prepared.brain_titles, ())

    def test_build_brain_query_uses_context_bundle(self) -> None:
        query = self.service._build_brain_query(
            "Юмико",
            "image",
            "аниме",
            {
                "subject": "Юмико",
                "required_details": ["cat ears", "cat tail"],
                "correction_labels": ["ушки", "хвост"],
            },
        )
        self.assertIn("Юмико", query)
        self.assertIn("cat tail", query)
        self.assertIn("ушки", query)


if __name__ == "__main__":
    unittest.main()

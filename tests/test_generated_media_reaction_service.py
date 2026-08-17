from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from app.config import AppConfig
from services.generated_media_reaction_service import (
    GeneratedMediaReactionService,
)
from services.persona_store import PersonaStore


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
    "AAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class FakeOllama:
    def __init__(self):
        self.calls = []

    def chat(self, model, messages, temperature=0.75, cancel_event=None):
        self.calls.append((model, messages, temperature))
        return "О, теперь ушки на месте — этот вариант получился заметно лучше."


class FakeComfy:
    def __init__(self):
        self.release_calls = []

    def release_memory(self, *, unload_models=True, free_memory=True):
        self.release_calls.append((unload_models, free_memory))
        return True


class GeneratedMediaReactionServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.image = self.root / "result.png"
        self.image.write_bytes(PNG_1X1)
        self.config = AppConfig(self.root / "settings.json")
        self.config.set("media_auto_vision_wait_seconds", 0.0)
        self.config.set("vision_model", "vision-test:latest")
        self.persona = PersonaStore(self.root / "persona.json")
        self.ollama = FakeOllama()
        self.comfy = FakeComfy()
        self.service = GeneratedMediaReactionService(
            self.config,
            self.persona,
            ollama_client=self.ollama,
            comfy_client=self.comfy,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_analyzes_image_with_prompt_and_context(self):
        answer = self.service.analyze(
            "Yumiko, anime catgirl",
            [str(self.image)],
            {
                "summary": "Правка: добавить ушки",
                "required_details": ["clearly visible cat ears"],
                "raw_corrections": ["где ушки"],
            },
        )
        self.assertIn("ушки", answer)
        self.assertEqual(self.comfy.release_calls, [(True, True)])
        self.assertEqual(len(self.ollama.calls), 1)
        _model, messages, _temperature = self.ollama.calls[0]
        self.assertEqual(len(messages[1]["images"]), 1)
        self.assertIn("clearly visible cat ears", messages[1]["content"])
        self.assertEqual(messages[0]["content"], "")

    def test_rejects_missing_images(self):
        with self.assertRaises(ValueError):
            self.service.analyze("test", [str(self.root / "missing.png")])


if __name__ == "__main__":
    unittest.main()

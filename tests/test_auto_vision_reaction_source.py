from __future__ import annotations

import unittest
from pathlib import Path


class AutoVisionReactionSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.chat = (root / "ui" / "pages" / "chat_page.py").read_text(encoding="utf-8")
        cls.media = (root / "ui" / "pages" / "media_studio_page.py").read_text(encoding="utf-8")
        cls.main = (root / "ui" / "main_window.py").read_text(encoding="utf-8")
        cls.config = (root / "app" / "config.py").read_text(encoding="utf-8")
        cls.comfy = (root / "services" / "comfyui_client.py").read_text(encoding="utf-8")

    def test_media_completion_carries_context(self):
        self.assertIn("generation_completed = Signal(str, str, object, object)", self.media)
        self.assertIn("dict(self.media_context_bundle)", self.media)
        self.assertIn("context_bundle: object", self.main)

    def test_chat_queues_automatic_reaction(self):
        self.assertIn("self._generated_reaction_queue.append(", self.chat)
        self.assertIn("def _process_generated_reaction_queue", self.chat)
        self.assertIn("def _on_generated_media_reaction", self.chat)
        self.assertIn("media_auto_analyze_generated_images", self.chat)
        self.assertIn('context_payload["conversation_id"] = conversation_id', self.chat)
        self.assertIn("if self.conversation_id == conversation_id:", self.chat)

    def test_media_page_has_switch(self):
        self.assertIn("self.auto_analyze_generated = QCheckBox(", self.media)
        self.assertIn("анализировать изображение и реагировать в чате", self.media)

    def test_defaults_and_comfy_release(self):
        self.assertIn('"media_auto_analyze_generated_images": True', self.config)
        self.assertIn('def release_memory(', self.comfy)
        self.assertIn('"/free"', self.comfy)


if __name__ == "__main__":
    unittest.main()

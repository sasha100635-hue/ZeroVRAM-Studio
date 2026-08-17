from __future__ import annotations

import unittest
from pathlib import Path


class ContextMediaIntegrationSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.chat = (root / "ui" / "pages" / "chat_page.py").read_text(encoding="utf-8")
        cls.media = (root / "ui" / "pages" / "media_studio_page.py").read_text(encoding="utf-8")
        cls.main = (root / "ui" / "main_window.py").read_text(encoding="utf-8")
        cls.generation = (root / "services" / "media_generation_service.py").read_text(encoding="utf-8")

    def test_chat_signal_carries_context_bundle(self):
        self.assertIn("media_requested = Signal(str, str, object)", self.chat)
        self.assertIn("self.media_context_service.resolve(", self.chat)
        self.assertIn("context.to_dict()", self.chat)

    def test_main_window_passes_context_to_media(self):
        self.assertIn("context_bundle: object", self.main)
        self.assertIn("context_bundle=", self.main)

    def test_media_page_displays_context_summary(self):
        self.assertIn("self.context_label = QLabel()", self.media)
        self.assertIn("Использую контекст последних сообщений", self.media)
        self.assertIn("context_bundle: dict | None = None", self.media)

    def test_prompt_service_enforces_mandatory_details(self):
        self.assertIn("ОБЯЗАТЕЛЬНЫЕ ДЕТАЛИ", self.generation)
        self.assertIn("Последняя правка пользователя имеет высший приоритет", self.generation)
        self.assertIn("context_bundle: dict[str, Any] | None = None", self.generation)


if __name__ == "__main__":
    unittest.main()

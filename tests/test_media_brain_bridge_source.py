from __future__ import annotations

import unittest
from pathlib import Path


class MediaBrainBridgeSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.media_service = (
            root / "services" / "media_generation_service.py"
        ).read_text(encoding="utf-8")
        cls.media_page = (
            root / "ui" / "pages" / "media_studio_page.py"
        ).read_text(encoding="utf-8")
        cls.main = (
            root / "ui" / "main_window.py"
        ).read_text(encoding="utf-8")

    def test_media_service_knows_brain_store(self):
        self.assertIn("from services.brain_store import BrainStore", self.media_service)
        self.assertIn("self.brain_store = brain_store or BrainStore()", self.media_service)
        self.assertIn("Контекст Brain", self.media_service)
        self.assertIn("brain_titles", self.media_service)

    def test_media_page_has_brain_checkbox_and_status(self):
        self.assertIn("Подключать Brain Юмико при улучшении промпта", self.media_page)
        self.assertIn("self.brain_label = QLabel()", self.media_page)
        self.assertIn("Brain подключён. Использованы записи:", self.media_page)

    def test_main_window_injects_brain_store(self):
        self.assertIn("self.media_service = MediaGenerationService(", self.main)
        self.assertIn("self.brain_store,", self.main)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest
from pathlib import Path


class ChatMediaAutostartSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.chat_text = (
            root / "ui" / "pages" / "chat_page.py"
        ).read_text(encoding="utf-8")
        cls.media_text = (
            root / "ui" / "pages" / "media_studio_page.py"
        ).read_text(encoding="utf-8")

    def test_try_media_command_no_longer_asks_confirmation(self):
        start = self.chat_text.index("def try_media_command")
        end = self.chat_text.index("def add_generated_media")
        section = self.chat_text[start:end]
        self.assertNotIn("QMessageBox.question(", section)
        self.assertIn(
            'Запускаю генерацию через ComfyUI автоматически.',
            section,
        )

    def test_external_request_sets_autostart(self):
        self.assertIn(
            "self._auto_start_after_prepare = True",
            self.media_text,
        )
        self.assertIn(
            "Контекст последних сообщений найден. ",
            self.media_text,
        )

    def test_prepare_continues_to_generate(self):
        self.assertIn(
            "Промпт подготовлен. Автоматически запускаю генерацию…",
            self.media_text,
        )
        self.assertIn(
            "QTimer.singleShot(150, self.generate)",
            self.media_text,
        )

    def test_autostart_resets_after_result_and_error(self):
        self.assertIn(
            "def _generated(self, value: object) -> None:\n        self._auto_start_after_prepare = False",
            self.media_text,
        )
        self.assertIn(
            "def _error(self, error: str) -> None:\n        self._auto_start_after_prepare = False",
            self.media_text,
        )


if __name__ == "__main__":
    unittest.main()

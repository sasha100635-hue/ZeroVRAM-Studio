from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.config import AppConfig


class NormalChatVoiceConfigTests(unittest.TestCase):
    def test_defaults_are_safe(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = AppConfig(
                Path(directory) / "settings.json"
            )
            self.assertFalse(
                config.get(
                    "chat_tts_auto_enabled"
                )
            )
            self.assertEqual(
                config.get("chat_tts_max_chars"),
                6000,
            )


class NormalChatVoiceSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.chat = (
            root
            / "ui"
            / "pages"
            / "chat_page.py"
        ).read_text(encoding="utf-8")
        cls.settings = (
            root
            / "ui"
            / "pages"
            / "settings_page.py"
        ).read_text(encoding="utf-8")
        cls.main = (
            root / "ui" / "main_window.py"
        ).read_text(encoding="utf-8")

    def test_chat_has_auto_voice_toggle(self) -> None:
        self.assertIn(
            "self.chat_voice_check = QCheckBox(",
            self.chat,
        )
        self.assertIn(
            '"🔊 Озвучивать ответы"',
            self.chat,
        )
        self.assertIn(
            "chat_tts_auto_enabled",
            self.chat,
        )

    def test_assistant_bubble_has_manual_speak(
        self,
    ) -> None:
        self.assertIn(
            "speak_requested = Signal(str)",
            self.chat,
        )
        self.assertIn(
            "'🔊 Озвучить'",
            self.chat,
        )
        self.assertIn(
            "bubble.speak_requested.connect(",
            self.chat,
        )

    def test_new_reply_auto_speaks_only_when_enabled(
        self,
    ) -> None:
        self.assertIn(
            "if self.chat_voice_check.isChecked():",
            self.chat,
        )
        self.assertIn(
            "automatic=True",
            self.chat,
        )

    def test_voice_is_non_blocking_and_stoppable(
        self,
    ) -> None:
        self.assertIn(
            "FunctionWorker(",
            self.chat,
        )
        self.assertIn(
            "def stop_chat_voice(",
            self.chat,
        )
        self.assertIn(
            "stop_all_audio()",
            self.chat,
        )
        self.assertIn(
            "self._chat_tts_token",
            self.chat,
        )

    def test_screen_text_is_cleaned_for_speech(
        self,
    ) -> None:
        self.assertIn(
            "def _clean_chat_tts_text(",
            self.chat,
        )
        self.assertIn(
            "Источники:",
            self.chat,
        )
        self.assertIn(
            "Кодовый блок пропущен",
            self.chat,
        )

    def test_settings_refresh_chat_voice(self) -> None:
        self.assertIn(
            "self.chat_tts_auto_enabled",
            self.settings,
        )
        self.assertIn(
            "self.chat_tts_max_chars",
            self.settings,
        )
        self.assertIn(
            "refresh_chat_voice_settings()",
            self.main,
        )


if __name__ == "__main__":
    unittest.main()

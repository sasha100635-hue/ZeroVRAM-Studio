from __future__ import annotations

import unittest
from pathlib import Path


class VoiceRoomSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.page = (
            root
            / "ui"
            / "pages"
            / "voice_room_page.py"
        ).read_text(encoding="utf-8")
        cls.main = (
            root / "ui" / "main_window.py"
        ).read_text(encoding="utf-8")
        cls.chat = (
            root
            / "ui"
            / "pages"
            / "chat_page.py"
        ).read_text(encoding="utf-8")
        cls.sidebar = (
            root / "ui" / "sidebar.py"
        ).read_text(encoding="utf-8")
        cls.settings = (
            root
            / "ui"
            / "pages"
            / "settings_page.py"
        ).read_text(encoding="utf-8")

    def test_voice_room_is_separate_page(self) -> None:
        self.assertIn(
            '"voice": voice',
            self.main,
        )
        self.assertIn(
            '("voice", "🎙  Голосовая комната")',
            self.sidebar,
        )

    def test_voice_room_does_not_use_chat_store(self) -> None:
        self.assertNotIn(
            "ChatStore",
            self.page,
        )
        self.assertNotIn(
            "chat_store",
            self.page,
        )
        self.assertIn(
            "VoiceRoomSession",
            self.page,
        )

    def test_text_proactive_stops_in_voice_mode(self) -> None:
        start = self.chat.index(
            "def refresh_proactive_settings("
        )
        end = self.chat.index(
            "def _uses_proactive_interval(",
            start,
        )
        method = self.chat[start:end]
        self.assertIn(
            '"proactive_output_mode"',
            method,
        )
        self.assertIn(
            '!= "text"',
            method,
        )

    def test_push_to_talk_and_background_voice_exist(
        self,
    ) -> None:
        self.assertIn(
            "self.mic_button.pressed.connect(",
            self.page,
        )
        self.assertIn(
            "self.mic_button.released.connect(",
            self.page,
        )
        self.assertIn(
            "def _start_spontaneous_voice(",
            self.page,
        )

    def test_background_waits_for_prepared_models(
        self,
    ) -> None:
        self.assertIn(
            '"voice_models_prepared"',
            self.page,
        )
        self.assertIn(
            "def _on_models_prepared(",
            self.page,
        )

    def test_settings_can_route_to_voice(self) -> None:
        self.assertIn(
            "self.proactive_output_mode = QComboBox()",
            self.settings,
        )
        self.assertIn(
            '"Голосовая комната — без записи в чат"',
            self.settings,
        )


if __name__ == "__main__":
    unittest.main()

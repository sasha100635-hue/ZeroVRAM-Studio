from __future__ import annotations

import unittest
from pathlib import Path


class VoiceRoomTypedInputTests(
    unittest.TestCase
):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.page = (
            root
            / "ui"
            / "pages"
            / "voice_room_page.py"
        ).read_text(encoding="utf-8")
        cls.theme = (
            root / "app" / "theme.py"
        ).read_text(encoding="utf-8")

    def test_typed_composer_exists(self) -> None:
        self.assertIn(
            "class VoiceTextComposer(QPlainTextEdit)",
            self.page,
        )
        self.assertIn(
            "self.typed_input = VoiceTextComposer()",
            self.page,
        )
        self.assertIn(
            '"Отправить и услышать ответ"',
            self.page,
        )

    def test_enter_sends_and_shift_enter_is_preserved(
        self,
    ) -> None:
        self.assertIn(
            "event.key() in (",
            self.page,
        )
        self.assertIn(
            "Qt.ShiftModifier",
            self.page,
        )
        self.assertIn(
            "self.send_requested.emit()",
            self.page,
        )

    def test_typed_and_voice_share_submission_path(
        self,
    ) -> None:
        self.assertIn(
            "def _submit_user_text(",
            self.page,
        )
        self.assertIn(
            'source="voice"',
            self.page,
        )
        self.assertIn(
            'source="typed"',
            self.page,
        )
        self.assertIn(
            'self.session.add("user", clean)',
            self.page,
        )

    def test_typed_input_does_not_use_chat_store(
        self,
    ) -> None:
        start = self.page.index(
            "def send_typed_message("
        )
        end = self.page.index(
            "def _voice_system_prompt(",
            start,
        )
        typed_block = self.page[start:end]
        self.assertNotIn(
            "chat_store",
            typed_block.casefold(),
        )
        self.assertNotIn(
            "ChatStore",
            typed_block,
        )

    def test_reply_is_spoken(self) -> None:
        self.assertIn(
            "self._speak(",
            self.page,
        )
        self.assertIn(
            "finish_turn=True",
            self.page,
        )

    def test_typed_controls_follow_busy_state(
        self,
    ) -> None:
        self.assertIn(
            "self.typed_input.setEnabled(True)",
            self.page,
        )
        self.assertIn(
            "self.send_typed_button.setEnabled(True)",
            self.page,
        )

    def test_typed_theme_exists(self) -> None:
        self.assertIn(
            "QPlainTextEdit#VoiceTypedInput",
            self.theme,
        )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest
from pathlib import Path


class VoiceBusyUnlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.page = (
            root
            / "ui"
            / "pages"
            / "voice_room_page.py"
        ).read_text(encoding="utf-8")

    def test_model_prepare_does_not_use_global_busy(
        self,
    ) -> None:
        start = self.page.index(
            "def prepare_models("
        )
        end = self.page.index(
            "def test_voice(",
            start,
        )
        block = self.page[start:end]
        self.assertIn(
            "self._models_preparing = True",
            block,
        )
        self.assertNotIn(
            "self._busy = True",
            block,
        )
        self.assertNotIn(
            "self._set_controls_enabled(False)",
            block,
        )

    def test_typed_input_is_never_disabled(self) -> None:
        start = self.page.index(
            "def _set_controls_enabled("
        )
        end = self.page.index(
            "def _finish_turn(",
            start,
        )
        block = self.page[start:end]
        self.assertIn(
            "self.typed_input.setEnabled(True)",
            block,
        )
        self.assertIn(
            "self.send_typed_button.setEnabled(True)",
            block,
        )
        self.assertIn(
            "self.mic_button.setEnabled(True)",
            block,
        )

    def test_busy_typed_messages_are_queued(self) -> None:
        self.assertIn(
            "self._pending_typed_messages.append(text)",
            self.page,
        )
        self.assertIn(
            "def _drain_pending_typed_message(",
            self.page,
        )
        self.assertIn(
            "Сообщение поставлено в очередь",
            self.page,
        )

    def test_microphone_busy_is_not_silent(self) -> None:
        start = self.page.index(
            "def start_recording("
        )
        end = self.page.index(
            "def stop_recording(",
            start,
        )
        block = self.page[start:end]
        self.assertIn(
            "Микрофон пока занят",
            block,
        )
        self.assertIn(
            "self._busy_reason",
            block,
        )

    def test_error_path_unlocks_and_drains_queue(
        self,
    ) -> None:
        start = self.page.index(
            "def _on_voice_error("
        )
        block = self.page[start:]
        self.assertIn(
            "self._busy_reason = """,
            block,
        )
        self.assertIn(
            "self._set_controls_enabled(True)",
            block,
        )
        self.assertIn(
            "self._drain_pending_typed_message()",
            block,
        )


if __name__ == "__main__":
    unittest.main()

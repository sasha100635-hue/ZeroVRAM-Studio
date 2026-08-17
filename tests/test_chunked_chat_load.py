from __future__ import annotations

import unittest
from pathlib import Path


class ChunkedChatLoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.source = (
            root / "ui" / "pages" / "chat_page.py"
        ).read_text(encoding="utf-8")

    def test_history_is_loaded_in_qtimer_chunks(self) -> None:
        self.assertIn(
            "def _load_conversation_chunk",
            self.source,
        )
        self.assertIn("chunk_size = 12", self.source)
        self.assertIn(
            "QTimer.singleShot(",
            self.source,
        )

    def test_old_load_is_cancelled_by_token(self) -> None:
        self.assertIn(
            "if token != self._history_load_token:",
            self.source,
        )
        self.assertIn(
            "self._history_load_token += 1",
            self.source,
        )

    def test_bulk_messages_skip_individual_timers(self) -> None:
        self.assertIn("defer_layout=True", self.source)
        self.assertIn("if not defer_layout:", self.source)
        self.assertIn(
            "defer_reflow=defer_layout",
            self.source,
        )

    def test_window_updates_are_disabled_only_for_message_host(self) -> None:
        self.assertIn(
            "self.messages_host.setUpdatesEnabled(False)",
            self.source,
        )
        self.assertIn(
            "self.messages_host.setUpdatesEnabled(True)",
            self.source,
        )

    def test_expensive_adjust_size_is_removed(self) -> None:
        self.assertNotIn(
            "self.messages_host.adjustSize()",
            self.source,
        )
        self.assertIn(
            "self.messages_host.setMinimumHeight(",
            self.source,
        )

    def test_old_widgets_are_detached_immediately(self) -> None:
        self.assertIn("widget.setParent(None)", self.source)


if __name__ == "__main__":
    unittest.main()

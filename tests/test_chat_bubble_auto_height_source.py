from __future__ import annotations

import unittest
from pathlib import Path


class ChatBubbleAutoHeightSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.source = (
            root / "ui" / "pages" / "chat_page.py"
        ).read_text(encoding="utf-8")

    def test_uses_height_for_width(self) -> None:
        self.assertIn("label.heightForWidth(width)", self.source)
        self.assertIn("label.setFixedHeight(required)", self.source)

    def test_updates_again_after_widget_is_shown(self) -> None:
        self.assertIn("def showEvent", self.source)
        self.assertIn("if not self._defer_reflow:", self.source)

    def test_relayouts_message_host(self) -> None:
        self.assertIn("def _relayout_messages", self.source)
        self.assertIn("self.messages_host.setMinimumHeight(", self.source)


if __name__ == "__main__":
    unittest.main()

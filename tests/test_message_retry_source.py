from __future__ import annotations

import unittest
from pathlib import Path


class MessageRetrySourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.source = (
            root / "ui" / "pages" / "chat_page.py"
        ).read_text(encoding="utf-8")

    def test_user_bubble_has_retry_signal_and_button(self) -> None:
        self.assertIn(
            "retry_requested = Signal(str, object)",
            self.source,
        )
        self.assertIn(
            "retry_button = QPushButton('Повторить')",
            self.source,
        )
        self.assertIn(
            "Повторно отправить это сообщение",
            self.source,
        )

    def test_retry_signal_is_connected(self) -> None:
        self.assertIn(
            "bubble.retry_requested.connect(",
            self.source,
        )
        self.assertIn(
            "self._retry_user_message",
            self.source,
        )

    def test_retry_restores_text_and_images(self) -> None:
        self.assertIn(
            "self.input.setPlainText(clean_text)",
            self.source,
        )
        self.assertIn(
            "self.add_pending_images(image_paths)",
            self.source,
        )
        self.assertIn(
            "QTimer.singleShot(0, self.send_message)",
            self.source,
        )

    def test_retry_does_not_overlap_active_request(self) -> None:
        method_start = self.source.index(
            "def _retry_user_message("
        )
        method_end = self.source.index(
            "def _save_feedback(",
            method_start,
        )
        method = self.source[method_start:method_end]
        self.assertIn("if self._busy:", method)
        self.assertIn("return", method)


if __name__ == "__main__":
    unittest.main()

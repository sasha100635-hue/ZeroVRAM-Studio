from __future__ import annotations

import unittest
from pathlib import Path


class ChatMediaProgressSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.chat = (root / "ui" / "pages" / "chat_page.py").read_text(encoding="utf-8")
        cls.main = (root / "ui" / "main_window.py").read_text(encoding="utf-8")
        cls.media = (root / "ui" / "pages" / "media_studio_page.py").read_text(encoding="utf-8")

    def test_chat_has_media_progress_strip(self) -> None:
        self.assertIn('self.media_progress_frame = QFrame()', self.chat)
        self.assertIn('self.media_progress_bar = QProgressBar()', self.chat)
        self.assertIn('def update_chat_media_progress(', self.chat)
        self.assertIn('def complete_chat_media_progress(', self.chat)

    def test_main_window_does_not_force_switch_to_media_page(self) -> None:
        method_start = self.main.index('def _media_requested(')
        method_end = self.main.index('def _media_completed(')
        method_body = self.main[method_start:method_end]
        self.assertIn('self.pages["media"].start_external_request(', method_body)
        self.assertNotIn('self.show_page("media")', method_body)

    def test_media_page_emits_progress_signals(self) -> None:
        self.assertIn('generation_progressed = Signal(str, object)', self.media)
        self.assertIn('generation_failed = Signal(str, object)', self.media)
        self.assertIn('worker.signals.progress.connect(self._on_generation_progress)', self.media)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest
from pathlib import Path


class WidgetLifetimeCrashGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.chat = (
            root / "ui" / "pages" / "chat_page.py"
        ).read_text(encoding="utf-8")
        cls.media = (
            root / "ui" / "pages" / "media_studio_page.py"
        ).read_text(encoding="utf-8")

    def test_deleted_qt_label_is_treated_as_stale_timer(self) -> None:
        self.assertIn(
            'if "already deleted" in str(exc).casefold():',
            self.chat,
        )
        self.assertIn(
            "self._text_label = None",
            self.chat,
        )
        self.assertIn(
            "except RuntimeError as exc:",
            self.chat,
        )

    def test_auto_height_feature_is_not_removed(self) -> None:
        self.assertIn(
            "label.heightForWidth(width)",
            self.chat,
        )
        self.assertIn(
            "label.setFixedHeight(required)",
            self.chat,
        )

    def test_comfy_interrupt_connection_reset_is_safe(self) -> None:
        self.assertIn(
            "except (ConnectionError, OSError, RuntimeError):",
            self.media,
        )
        self.assertIn(
            "ComfyUI уже закрыл соединение",
            self.media,
        )

    def test_cancel_flag_is_set_before_interrupt(self) -> None:
        stop_start = self.media.index("    def stop(self) -> None:")
        stop_end = self.media.index(
            "    def _start_operation_worker",
            stop_start,
        )
        stop_body = self.media[stop_start:stop_end]
        self.assertLess(
            stop_body.index("self.cancel_event.set()"),
            stop_body.index("self.service.comfy.interrupt()"),
        )


if __name__ == "__main__":
    unittest.main()

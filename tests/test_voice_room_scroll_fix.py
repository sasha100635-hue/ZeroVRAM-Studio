from __future__ import annotations

import unittest
from pathlib import Path


class VoiceRoomScrollFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.page = (
            root
            / "ui"
            / "pages"
            / "voice_room_page.py"
        ).read_text(encoding="utf-8")

    def test_voice_room_uses_scroll_area(self) -> None:
        self.assertIn(
            "QScrollArea",
            self.page,
        )
        self.assertIn(
            "self.voice_scroll = QScrollArea()",
            self.page,
        )
        self.assertIn(
            "self.voice_scroll.setWidgetResizable(True)",
            self.page,
        )

    def test_output_controls_are_inside_scroll_host(
        self,
    ) -> None:
        self.assertIn(
            "self.voice_scroll_layout.addWidget(controls)",
            self.page,
        )
        self.assertIn(
            'output_row.addWidget(QLabel("Вывод звука"))',
            self.page,
        )

    def test_transcript_is_inside_scroll_host(self) -> None:
        self.assertIn(
            "self.voice_scroll_layout.addWidget(",
            self.page,
        )
        self.assertIn(
            "self.transcript.setMinimumHeight(220)",
            self.page,
        )


if __name__ == "__main__":
    unittest.main()

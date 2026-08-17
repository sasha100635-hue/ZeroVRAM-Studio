from __future__ import annotations

import ast
import unittest
from pathlib import Path


class MediaLayoutSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = (
            Path(__file__).resolve().parents[1]
            / "ui"
            / "pages"
            / "media_studio_page.py"
        )
        cls.text = cls.path.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.text)

    def test_parameter_grid_and_scroll_are_present(self):
        self.assertIn("QGridLayout(parameters)", self.text)
        self.assertIn("QScrollArea()", self.text)
        self.assertIn(
            'spin.setMinimumHeight(40)',
            self.text,
        )
        self.assertIn(
            'splitter.setChildrenCollapsible(False)',
            self.text,
        )

    def test_video_labels_are_hidden_with_fields(self):
        self.assertIn(
            "self.video_parameter_widgets = (",
            self.text,
        )
        self.assertIn(
            "for widget in self.video_parameter_widgets:",
            self.text,
        )
        self.assertIn(
            "widget.setVisible(is_video)",
            self.text,
        )

    def test_old_form_layout_is_removed(self):
        self.assertNotIn("QFormLayout", self.text)
        self.assertNotIn(
            "self.frames.setVisible(is_video)",
            self.text,
        )


if __name__ == "__main__":
    unittest.main()

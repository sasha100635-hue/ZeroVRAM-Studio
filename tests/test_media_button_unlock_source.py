from __future__ import annotations

import unittest
from pathlib import Path


class MediaButtonUnlockSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = (
            Path(__file__).resolve().parents[1]
            / "ui"
            / "pages"
            / "media_studio_page.py"
        )
        cls.text = cls.path.read_text(encoding="utf-8")

    def test_result_handlers_unlock_controls(self):
        prepared = self.text.index(
            "def _prepared(self, value: object)"
        )
        generated = self.text.index(
            "def _generated(self, value: object)"
        )
        error = self.text.index(
            "def _error(self, error: str)"
        )

        self.assertIn(
            "self._set_busy(False)",
            self.text[prepared:prepared + 260],
        )
        self.assertIn(
            "self._set_busy(False)",
            self.text[generated:generated + 220],
        )
        self.assertIn(
            "self._set_busy(False)",
            self.text[error:error + 180],
        )

    def test_workers_are_retained_until_finished(self):
        self.assertIn(
            "self._active_workers: set[object] = set()",
            self.text,
        )
        self.assertIn(
            "def _start_operation_worker",
            self.text,
        )
        self.assertIn(
            "self._active_workers.add(worker)",
            self.text,
        )
        self.assertIn(
            "self._active_workers.discard(worker)",
            self.text,
        )

    def test_fragile_finished_lambda_is_removed(self):
        self.assertNotIn(
            "lambda: self._set_busy(False)",
            self.text,
        )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ui.file_drop import normalize_dropped_paths


class DragDropPathTests(unittest.TestCase):
    def test_supported_and_rejected_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            good = root / "notes.txt"
            bad = root / "image.exe"
            good.write_text("hello", encoding="utf-8")
            bad.write_bytes(b"MZ")

            supported, rejected = normalize_dropped_paths(
                [good, bad, good]
            )

            self.assertEqual(supported, [good.resolve()])
            self.assertEqual(rejected, [bad.resolve()])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.config import AppConfig


class TrueRandomConfigTests(unittest.TestCase):
    def test_true_random_is_default_mode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = AppConfig(
                Path(directory) / "settings.json"
            )
            self.assertFalse(
                config.get("proactive_use_interval")
            )
            self.assertEqual(
                config.get(
                    "proactive_random_chance_percent"
                ),
                4,
            )
            self.assertEqual(
                config.get(
                    "proactive_random_check_seconds"
                ),
                60,
            )


class TrueRandomSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.chat = (
            root / "ui" / "pages" / "chat_page.py"
        ).read_text(encoding="utf-8")
        cls.settings = (
            root
            / "ui"
            / "pages"
            / "settings_page.py"
        ).read_text(encoding="utf-8")

    def test_os_random_and_probability_roll(self) -> None:
        self.assertIn("import secrets", self.chat)
        self.assertIn(
            "secrets.randbelow(100)",
            self.chat,
        )
        self.assertNotIn(
            "random.randint(",
            self.chat,
        )

    def test_user_activity_does_not_reset_true_random(
        self,
    ) -> None:
        start = self.chat.index(
            "def _note_user_activity_for_proactive("
        )
        end = self.chat.index(
            "def _in_proactive_quiet_hours(",
            start,
        )
        method = self.chat[start:end]
        self.assertIn(
            "if self._uses_proactive_interval()",
            method,
        )
        self.assertIn(
            "if not self.proactive_timer.isActive()",
            method,
        )

    def test_settings_switch_between_modes(self) -> None:
        self.assertIn(
            "self.proactive_use_interval = QCheckBox(",
            self.settings,
        )
        self.assertIn(
            "self.proactive_random_chance = QSpinBox()",
            self.settings,
        )
        self.assertIn(
            "_update_proactive_mode_controls",
            self.settings,
        )


if __name__ == "__main__":
    unittest.main()

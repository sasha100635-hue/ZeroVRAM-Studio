from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.config import AppConfig


class LongContextConfigTests(unittest.TestCase):
    def test_new_defaults_use_longer_context(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            config = AppConfig(path)

            self.assertEqual(
                config.get("ollama_num_ctx"),
                16384,
            )
            self.assertEqual(
                config.get("ollama_num_predict"),
                2048,
            )
            self.assertEqual(
                config.get("chat_history_messages"),
                30,
            )

    def test_old_defaults_are_migrated_once(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(
                json.dumps(
                    {
                        "ollama_num_ctx": 8192,
                        "ollama_num_predict": 1024,
                        "chat_history_messages": 18,
                        "long_context_autonomy_migration_v1": False,
                    }
                ),
                encoding="utf-8",
            )
            config = AppConfig(path)

            self.assertEqual(
                config.get("ollama_num_ctx"),
                16384,
            )
            self.assertEqual(
                config.get("ollama_num_predict"),
                2048,
            )
            self.assertTrue(
                config.get(
                    "long_context_autonomy_migration_v1"
                )
            )


class ProactiveChatSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.chat = (
            root / "ui" / "pages" / "chat_page.py"
        ).read_text(encoding="utf-8")
        cls.settings = (
            root / "ui" / "pages" / "settings_page.py"
        ).read_text(encoding="utf-8")
        cls.main = (
            root / "ui" / "main_window.py"
        ).read_text(encoding="utf-8")

    def test_random_single_shot_timer_exists(self) -> None:
        self.assertIn(
            "self.proactive_timer.setSingleShot(True)",
            self.chat,
        )
        self.assertIn(
            "secrets.randbelow(100)",
            self.chat,
        )

    def test_proactive_chat_respects_busy_guards(self) -> None:
        method_start = self.chat.index(
            "def _can_start_proactive_message("
        )
        method_end = self.chat.index(
            "def _start_proactive_message(",
            method_start,
        )
        method = self.chat[method_start:method_end]
        self.assertIn("self._busy", method)
        self.assertIn(
            "self._chat_media_active_conversation_id",
            method,
        )
        self.assertIn(
            "self._history_load_items",
            method,
        )

    def test_proactive_prompt_uses_current_persona(self) -> None:
        self.assertIn(
            "self.persona_store.build_system_prompt()",
            self.chat,
        )
        self.assertIn(
            "сама начни разговор",
            self.chat,
        )

    def test_settings_have_context_and_autonomy_controls(self) -> None:
        self.assertIn(
            "self.ollama_num_ctx = QSpinBox()",
            self.settings,
        )
        self.assertIn(
            "self.autonomy_tab = QWidget()",
            self.settings,
        )
        self.assertIn(
            '"proactive_enabled"',
            self.settings,
        )

    def test_background_notification_is_connected(self) -> None:
        self.assertIn(
            "new_chat.proactive_message_created.connect(",
            self.main,
        )
        self.assertIn(
            "self.tray_icon.showMessage(",
            self.main,
        )


if __name__ == "__main__":
    unittest.main()

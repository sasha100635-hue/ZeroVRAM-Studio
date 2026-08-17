from __future__ import annotations

import unittest
from pathlib import Path


class OmegaConfVoiceFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = Path(__file__).resolve().parents[1]
        cls.requirements = (
            cls.root / "requirements_voice.txt"
        ).read_text(encoding="ascii")
        cls.voice_page = (
            cls.root
            / "ui"
            / "pages"
            / "voice_room_page.py"
        ).read_text(encoding="utf-8")
        cls.chat_page = (
            cls.root
            / "ui"
            / "pages"
            / "chat_page.py"
        ).read_text(encoding="utf-8")
        cls.main = (
            cls.root / "ui" / "main_window.py"
        ).read_text(encoding="utf-8")

    def test_omegaconf_is_a_voice_dependency(self) -> None:
        self.assertIn(
            "omegaconf>=2.3,<3",
            self.requirements,
        )

    def test_omegaconf_error_is_honest_about_demo_scope(self) -> None:
        expected = (
            "Дополнительная поддержка Silero недоступна: "
            "OmegaConf не установлен."
        )
        self.assertIn(expected, self.voice_page)
        self.assertIn(expected, self.chat_page)
        self.assertNotIn(
            "FIX_" + "YUMIKO_VOICE_OMEGACONF.bat",
            self.voice_page + self.chat_page,
        )

    def test_voice_errors_do_not_set_ollama_offline(
        self,
    ) -> None:
        self.assertNotIn(
            "connection_changed = Signal(bool)",
            self.voice_page,
        )
        self.assertNotIn(
            "self.connection_changed.emit(False)",
            self.voice_page,
        )
        self.assertNotIn(
            "voice.connection_changed.connect(",
            self.main,
        )

if __name__ == "__main__":
    unittest.main()

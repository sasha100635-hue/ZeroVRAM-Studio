from __future__ import annotations

import unittest
from pathlib import Path


class SafeVoiceEnvironmentTests(
    unittest.TestCase
):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = Path(__file__).resolve().parents[1]
        cls.requirements = (
            cls.root
            / "requirements_voice.txt"
        ).read_text(encoding="ascii")
        cls.runtime_text = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (
                cls.root / "services" / "speech_to_text_service.py",
                cls.root / "services" / "text_to_speech_service.py",
                cls.root / "services" / "voice_audio_service.py",
                cls.root / "ui" / "pages" / "chat_page.py",
                cls.root / "ui" / "pages" / "voice_room_page.py",
            )
        )

    def test_internal_voice_installers_are_not_public_contracts(self) -> None:
        self.assertNotIn("INSTALL_" + "YUMIKO_VOICE", self.runtime_text)
        self.assertNotIn("FIX_" + "YUMIKO_VOICE", self.runtime_text)
        self.assertIn("requirements_voice.txt", self.runtime_text)

    def test_numpy_is_pinned_below_two(self) -> None:
        self.assertIn(
            "numpy==1.26.4",
            self.requirements,
        )

if __name__ == "__main__":
    unittest.main()

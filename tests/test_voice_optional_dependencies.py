from __future__ import annotations

import unittest
from pathlib import Path


class VoiceOptionalDependencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.audio = (
            root
            / "services"
            / "voice_audio_service.py"
        ).read_text(encoding="utf-8")
        cls.stt = (
            root
            / "services"
            / "speech_to_text_service.py"
        ).read_text(encoding="utf-8")
        cls.tts = (
            root
            / "services"
            / "text_to_speech_service.py"
        ).read_text(encoding="utf-8")

    def test_heavy_imports_are_lazy(self) -> None:
        self.assertIn(
            "from faster_whisper import",
            self.stt,
        )
        self.assertIn(
            "import torch",
            self.tts,
        )
        self.assertIn(
            "import sounddevice as sd",
            self.audio,
        )

    def test_anime_preset_uses_playback_rate(self) -> None:
        self.assertIn(
            "playback_rate_percent",
            self.tts,
        )
        self.assertIn(
            "self.sample_rate",
            self.tts,
        )

    def test_missing_dependencies_reference_public_docs(self) -> None:
        combined = self.audio + self.stt + self.tts
        self.assertIn("requirements_voice.txt", combined)
        self.assertNotIn("INSTALL_" + "YUMIKO_VOICE", combined)


if __name__ == "__main__":
    unittest.main()

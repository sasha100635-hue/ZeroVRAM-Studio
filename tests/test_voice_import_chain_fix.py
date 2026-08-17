from __future__ import annotations

import importlib
import unittest


class VoiceImportChainFixTests(unittest.TestCase):
    def test_audio_service_exports_required_symbols(self) -> None:
        module = importlib.import_module(
            "services.voice_audio_service"
        )
        for name in (
            "list_output_devices",
            "play_test_tone",
            "play_audio_to_device",
            "stop_all_audio",
        ):
            self.assertTrue(
                hasattr(module, name),
                name,
            )

    def test_tts_service_imports(self) -> None:
        module = importlib.import_module(
            "services.text_to_speech_service"
        )
        self.assertTrue(
            hasattr(module, "TextToSpeechService")
        )


if __name__ == "__main__":
    unittest.main()

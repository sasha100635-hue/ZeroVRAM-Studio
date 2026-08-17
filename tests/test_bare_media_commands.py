from __future__ import annotations

import unittest

from services.media_command_parser import parse_media_command


class BareMediaCommandTests(unittest.TestCase):
    def test_one_word_commands_generate_yumiko(self):
        commands = (
            "генерируй",
            "ГЕНЕРИРУЙ!",
            "сгенерируй",
            "сгенери",
            "рисуй",
            "нарисуй",
            "изобрази",
            "покажи себя",
            "генерируй себя",
        )
        for text in commands:
            with self.subTest(text=text):
                command = parse_media_command(text)
                self.assertIsNotNone(command)
                self.assertEqual(command.kind, "image")
                self.assertEqual(command.prompt, "Юмико")

    def test_text_generation_request_is_not_hijacked(self):
        self.assertIsNone(
            parse_media_command("Генерируй идеи для названия")
        )
        self.assertIsNone(
            parse_media_command("Генерируй текст для README")
        )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest

from services.media_context_service import MediaContextService


class MediaContextServiceTests(unittest.TestCase):
    def setUp(self):
        self.service = MediaContextService(4, 3)

    def test_direct_yumiko_command_is_recognized(self):
        context = self.service.resolve("Сгенерируй Юмико", [], None)
        self.assertIsNotNone(context)
        self.assertEqual(context.subject, "Юмико")

    def test_new_yumiko_request_has_catgirl_identity(self):
        context = self.service.resolve(
            "Сгенерируй изображение Юмико", [], None
        )
        self.assertIsNotNone(context)
        joined = " ".join(context.required_details)
        self.assertIn("cat ears", joined)
        self.assertIn("catgirl", joined)

    def test_ear_followup_merges_previous_context(self):
        first = self.service.resolve("Сгенерируй Юмико", [], None)
        self.service.remember(10, first)
        followup = self.service.resolve(
            "Где ушки, забыла сгенерить",
            [{"role": "user", "content": "Сгенерируй Юмико"}],
            10,
        )
        self.assertIsNotNone(followup)
        self.assertEqual(followup.mode, "followup")
        self.assertIn("clearly visible cat ears", followup.merged_prompt)
        self.assertIn("Где ушки", followup.merged_prompt)

    def test_reconstructs_from_last_messages(self):
        messages = [
            {"role": "user", "content": "Сгенерируй Юмико"},
            {"role": "assistant", "content": "Запускаю"},
            {"role": "user", "content": "В розовой комнате"},
        ]
        context = self.service.resolve("Сделай полный рост", messages, 99)
        self.assertIsNotNone(context)
        self.assertEqual(context.mode, "followup")
        self.assertIn("full body", context.merged_prompt)
        self.assertIn("pink-lavender room", context.merged_prompt)

    def test_video_followup_keeps_video_kind(self):
        first = self.service.resolve("Сделай видео поезд ночью", [], None)
        self.service.remember(7, first)
        followup = self.service.resolve("Добавь дождь", [], 7)
        self.assertIsNotNone(followup)
        self.assertEqual(followup.kind, "video")
        self.assertIn("rain", followup.merged_prompt)

    def test_unrelated_text_is_not_hijacked(self):
        first = self.service.resolve("Сгенерируй Юмико", [], None)
        self.service.remember(2, first)
        self.assertIsNone(self.service.resolve("Как дела сегодня?", [], 2))

    def test_context_expires_after_three_normal_messages(self):
        first = self.service.resolve("Сгенерируй Юмико", [], None)
        self.service.remember(3, first)
        self.service.note_non_media(3)
        self.service.note_non_media(3)
        self.assertIsNotNone(self.service.get(3))
        self.service.note_non_media(3)
        self.assertIsNone(self.service.get(3))

    def test_bare_generate_reuses_active_context(self):
        first = self.service.resolve(
            "Сгенерируй изображение рыцаря под дождём", [], None
        )
        self.service.remember(4, first)
        repeated = self.service.resolve("генерируй", [], 4)
        self.assertIsNotNone(repeated)
        self.assertEqual(repeated.mode, "regenerate")
        self.assertIn("рыцаря", repeated.base_request)


if __name__ == "__main__":
    unittest.main()

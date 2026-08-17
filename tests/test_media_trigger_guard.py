from __future__ import annotations

import unittest

from services.media_context_service import MediaContextService


class MediaTriggerGuardTests(unittest.TestCase):
    def setUp(self):
        self.service = MediaContextService()

    def test_hochet_question_is_not_media_followup(self):
        self.assertFalse(
            self.service.detect_media_followup(
                "хочешь научится еще лучше писать?"
            )
        )

    def test_ordinary_conversation_is_not_hijacked(self):
        phrases = (
            "как дела?",
            "хочешь поговорить?",
            "мне нравится этот город",
            "расскажи про цвет волос",
            "сегодня ночью плохо спал",
            "ты умеешь писать лучше?",
        )
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertFalse(
                    self.service.detect_media_followup(phrase)
                )

    def test_clear_visual_corrections_still_work(self):
        phrases = (
            "добавь ушки",
            "сделай полный рост",
            "убери фон",
            "измени цвет волос",
            "ушки сделай заметнее",
            "где ушки забыла сгенерить",
            "почему без хвоста?",
            "в розовой комнате",
            "с длинными волосами",
            "сделай картинку светлее",
        )
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertTrue(
                    self.service.detect_media_followup(phrase)
                )

    def test_active_context_does_not_capture_normal_question(self):
        first = self.service.resolve(
            "Сгенерируй Юмико",
            [],
            None,
        )
        self.assertIsNotNone(first)
        self.service.remember(1, first)

        result = self.service.resolve(
            "хочешь научится еще лучше писать?",
            [],
            1,
        )
        self.assertIsNone(result)

    def test_active_context_accepts_real_correction(self):
        first = self.service.resolve(
            "Сгенерируй Юмико",
            [],
            None,
        )
        self.service.remember(2, first)

        result = self.service.resolve(
            "добавь ушки",
            [],
            2,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.mode, "followup")
        self.assertIn(
            "clearly visible cat ears",
            result.merged_prompt,
        )


if __name__ == "__main__":
    unittest.main()

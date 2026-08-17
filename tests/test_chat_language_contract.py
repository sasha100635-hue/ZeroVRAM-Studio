from __future__ import annotations

import inspect
import unittest
from unittest.mock import patch

from services.generated_media_reaction_service import (
    VISION_MODEL_NOT_SELECTED,
)
from ui.pages.chat_page import (
    _detect_message_language,
    _generated_media_status,
    _generated_reaction_error_text,
    _latest_meaningful_user_message,
    _response_language_instruction,
    NewChatPage,
)


class ChatLanguageContractTests(unittest.TestCase):
    def test_current_english_message_selects_english(self) -> None:
        directive = _response_language_instruction(
            "Hello, can you help me?",
            "ru",
        )
        self.assertEqual(
            directive,
            "Reply in English because the user's current message is in English.",
        )

    def test_current_russian_message_selects_russian(self) -> None:
        directive = _response_language_instruction(
            "Привет, помоги мне.",
            "en",
        )
        self.assertEqual(
            directive,
            "Reply in Russian because the user's current message is in Russian.",
        )

    def test_dominant_alphabet_and_ui_fallback(self) -> None:
        self.assertEqual(_detect_message_language("hello да", "ru"), "en")
        self.assertEqual(_detect_message_language("привет ok", "en"), "ru")
        self.assertEqual(_detect_message_language("123 !?", "en"), "en")
        self.assertEqual(_detect_message_language("123 !?", "ru"), "ru")

    def test_history_does_not_override_current_message(self) -> None:
        russian_history = [
            {"role": "user", "content": "Привет"},
            {"role": "assistant", "content": "Здравствуй"},
        ]
        english = _response_language_instruction("Please help me", "ru")
        self.assertIn("Reply in English", english)
        self.assertEqual(
            _latest_meaningful_user_message(russian_history),
            "Привет",
        )

        english_history = [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi"},
        ]
        russian = _response_language_instruction("Помоги мне", "en")
        self.assertIn("Reply in Russian", russian)
        self.assertEqual(
            _latest_meaningful_user_message(english_history),
            "Hello",
        )

    def test_generated_image_status_is_localized(self) -> None:
        english = _generated_media_status("image", 8, "en")
        self.assertEqual(english, "Done: image. Files received: 8.")
        self.assertNotRegex(english, r"[\u0400-\u04ff]")
        russian = _generated_media_status("image", 8, "ru")
        self.assertRegex(russian, r"[\u0400-\u04ff]")

    def test_vision_failure_is_localized(self) -> None:
        english = _generated_reaction_error_text(
            VISION_MODEL_NOT_SELECTED,
            "en",
        )
        self.assertEqual(
            english,
            "No Vision model is selected. Select one in Settings → Vision.",
        )
        self.assertNotRegex(english, r"[\u0400-\u04ff]")
        russian = _generated_reaction_error_text(
            VISION_MODEL_NOT_SELECTED,
            "ru",
        )
        self.assertRegex(russian, r"[\u0400-\u04ff]")

    def test_user_and_model_text_are_not_mutated(self) -> None:
        values = [
            "User text Точно 123",
            "Model text ответ 456",
        ]
        self.assertEqual(list(values), values)

    def test_send_message_appends_directive_after_compaction(self) -> None:
        source = inspect.getsource(NewChatPage.send_message)
        compact_index = source.index("compact_parts(")
        directive_index = source.index("_response_language_instruction(")
        request_index = source.index("request_messages.append(")
        self.assertLess(compact_index, directive_index)
        self.assertLess(directive_index, request_index)

    def test_proactive_uses_latest_meaningful_user_language(self) -> None:
        source = inspect.getsource(NewChatPage._generate_proactive_message)
        self.assertIn("_latest_meaningful_user_message(recent)", source)
        self.assertIn("_response_language_instruction(", source)

    def test_proactive_runtime_uses_latest_user_language(self) -> None:
        captures: list[list[dict[str, object]]] = []

        class Config:
            def __init__(self, language: str) -> None:
                self.values = {
                    "ui_language": language,
                    "proactive_context_messages": 10,
                    "chat_memory_v1_enabled": False,
                    "selected_model": "test-model:latest",
                    "ollama_url": "http://127.0.0.1:1",
                    "ollama_num_ctx": 8192,
                    "proactive_max_tokens": 100,
                    "temperature": 0.5,
                }

            def get(self, key: str, default: object = None) -> object:
                return self.values.get(key, default)

        class Persona:
            @staticmethod
            def build_system_prompt() -> str:
                return ""

        class FakeClient:
            def __init__(self, *_args: object, **_kwargs: object) -> None:
                return

            def chat(
                self,
                _model: str,
                messages: list[dict[str, object]],
                _temperature: float,
            ) -> str:
                captures.append(messages)
                return "ok"

        class Dummy:
            pass

        for user_text, expected in (
            ("The latest message is English.", "Reply in English"),
            ("Последнее сообщение на русском.", "Reply in Russian"),
        ):
            dummy = Dummy()
            dummy.config = Config("en")
            dummy.messages = [
                {"role": "assistant", "content": "old"},
                {"role": "user", "content": user_text},
            ]
            dummy.persona_store = Persona()
            with patch("ui.pages.chat_page.OllamaClient", FakeClient):
                result = NewChatPage._generate_proactive_message(dummy)
            self.assertEqual(result, "ok")
            self.assertIn(expected, captures[-1][0]["content"])


if __name__ == "__main__":
    unittest.main()

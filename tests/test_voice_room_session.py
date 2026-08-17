from __future__ import annotations

import unittest

from services.voice_room_session import (
    VoiceRoomSession,
)


class VoiceRoomSessionTests(unittest.TestCase):
    def test_session_is_ephemeral_plain_memory(self) -> None:
        session = VoiceRoomSession(max_messages=4)
        session.add("user", "Привет")
        session.add("assistant", "Мяф")

        self.assertEqual(
            len(session.messages()),
            2,
        )
        session.clear()
        self.assertEqual(
            session.messages(),
            [],
        )

    def test_history_is_limited(self) -> None:
        session = VoiceRoomSession(max_messages=4)
        for index in range(8):
            session.add(
                "user",
                f"message {index}",
            )

        messages = session.messages()
        self.assertEqual(len(messages), 4)
        self.assertEqual(
            messages[0]["content"],
            "message 4",
        )

    def test_system_prompt_is_first(self) -> None:
        session = VoiceRoomSession()
        session.add("user", "Тест")
        messages = session.as_ollama_messages(
            "Система",
            "Начни сама",
        )

        self.assertEqual(
            messages[0]["role"],
            "system",
        )
        self.assertEqual(
            messages[-1]["content"],
            "Начни сама",
        )


if __name__ == "__main__":
    unittest.main()

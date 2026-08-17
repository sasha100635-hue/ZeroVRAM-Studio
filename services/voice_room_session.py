from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class VoiceRoomSession:
    max_messages: int = 12
    _messages: list[dict[str, str]] = field(
        default_factory=list
    )

    def add(
        self,
        role: str,
        content: str,
    ) -> None:
        clean_role = (
            "user"
            if str(role).strip().casefold() == "user"
            else "assistant"
        )
        clean_content = " ".join(
            str(content).strip().split()
        )
        if not clean_content:
            return

        self._messages.append(
            {
                "role": clean_role,
                "content": clean_content,
            }
        )
        limit = max(4, int(self.max_messages))
        self._messages = self._messages[-limit:]

    def clear(self) -> None:
        self._messages.clear()

    def messages(self) -> list[dict[str, str]]:
        return [
            dict(message)
            for message in self._messages
        ]

    def recent_text(
        self,
        limit: int = 4,
    ) -> str:
        selected = self._messages[
            -max(1, int(limit)):
        ]
        return " ".join(
            message["content"]
            for message in selected
        )[-2400:]

    def as_ollama_messages(
        self,
        system_prompt: str,
        final_instruction: str = "",
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": str(system_prompt).strip(),
            }
        ]
        result.extend(self.messages())
        if str(final_instruction).strip():
            result.append(
                {
                    "role": "user",
                    "content": str(
                        final_instruction
                    ).strip(),
                }
            )
        return result

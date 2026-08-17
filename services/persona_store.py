from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from app.paths import CONFIG_DIR
from services.yumiko_profile_service import (
    build_appearance_text,
    load_appearance_fields,
)


PERSONA_FILE = CONFIG_DIR / "yumiko_persona.json"

DEFAULT_PERSONA: dict[str, Any] = {'name': '',
 'age': '',
 'identity': '',
 'character': '',
 'speech_style': '',
 'relationship': '',
 'additional_instructions': ''}


class PersonaStore:
    def __init__(self, path: Path = PERSONA_FILE) -> None:
        self.path = path
        self.data = deepcopy(DEFAULT_PERSONA)
        self.load()

    def load(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.save()
            return

        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for key in DEFAULT_PERSONA:
                    if key in loaded:
                        self.data[key] = loaded[key]
        except (OSError, json.JSONDecodeError):
            self.data = deepcopy(DEFAULT_PERSONA)
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    payload.update(loaded)
            except (OSError, json.JSONDecodeError):
                pass
        payload.update(self.data)
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def update(self, **values: str) -> None:
        for key in DEFAULT_PERSONA:
            if key in values:
                self.data[key] = str(values[key])
        self.save()

    def reset_to_default(self) -> None:
        self.data = deepcopy(DEFAULT_PERSONA)
        self.save()

    def get(self, key: str) -> str:
        return str(self.data.get(key, ""))

    def build_system_prompt(self) -> str:
        parts: list[str] = []
        name = self.get("name").strip()
        identity = self.get("identity").strip()

        if name:
            parts.append(f"Тебя зовут {name}.")

        age = self.get("age").strip()
        if age:
            parts.append(f"Тебе {age} лет.")

        if identity:
            parts.append(f"Твоя роль: {identity}.")

        appearance_text = build_appearance_text(
            load_appearance_fields(self.path)
        )
        if appearance_text:
            parts.append(f"Твоя внешность: {appearance_text}")

        field_labels = (
            ("character", "Характер"),
            ("speech_style", "Стиль общения"),
            ("relationship", "Отношение к пользователю"),
            ("additional_instructions", "Рабочее поведение"),
        )
        for key, label in field_labels:
            value = self.get(key).strip()
            if value:
                parts.append(f"{label}: {value}")

        return "\n".join(parts)

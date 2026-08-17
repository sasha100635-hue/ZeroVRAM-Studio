from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.paths import CONFIG_DIR


PERSONA_FILE = CONFIG_DIR / "yumiko_persona.json"

APPEARANCE_FIELD_LABELS: tuple[tuple[str, str], ...] = (
    ("general_description", "Общее описание"),
    ("height", "Рост"),
    ("body_build", "Телосложение"),
    ("proportions", "Пропорции"),
    ("distinctive_features", "Отличительные особенности"),
    ("face_shape", "Форма лица"),
    ("facial_features", "Черты лица"),
    ("forehead", "Лоб"),
    ("cheekbones", "Скулы"),
    ("cheeks", "Щёки"),
    ("jawline", "Линия челюсти"),
    ("chin", "Подбородок"),
    ("eye_color", "Цвет глаз"),
    ("eye_shape", "Форма глаз"),
    ("eye_size", "Размер глаз"),
    ("eye_set", "Посадка глаз"),
    ("eye_details", "Особенности глаз"),
    ("eyebrow_shape", "Форма бровей"),
    ("eyebrow_color", "Цвет бровей"),
    ("eyebrow_thickness", "Толщина бровей"),
    ("nose_shape", "Форма носа"),
    ("nose_size", "Размер носа"),
    ("nose_details", "Особенности носа"),
    ("lip_shape", "Форма губ"),
    ("lip_fullness", "Полнота губ"),
    ("lip_color", "Цвет губ"),
    ("hair_color", "Цвет волос"),
    ("hair_length", "Длина волос"),
    ("hair_texture", "Текстура волос"),
    ("hairstyle", "Причёска"),
    ("hair_parting", "Пробор"),
    ("bangs", "Чёлка"),
    ("hair_volume", "Объём волос"),
    ("hair_details", "Особенности волос"),
    ("skin_tone", "Тон кожи"),
    ("skin_undertone", "Подтон кожи"),
    ("skin_details", "Особенности кожи"),
    ("skin_marks", "Веснушки, родинки или отметины"),
    ("other_features", "Другие постоянные особенности"),
    ("additional_notes", "Дополнительные заметки"),
)

APPEARANCE_FIELD_KEYS = tuple(key for key, _label in APPEARANCE_FIELD_LABELS)


def _read_raw(path: Path = PERSONA_FILE) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, TypeError):
        return {}
    return dict(value) if isinstance(value, dict) else {}


def _atomic_write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=str(path.parent),
        delete=False,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temp_name = handle.name
    try:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        os.replace(temp_name, path)
    finally:
        try:
            handle.close()
        except Exception:
            pass
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").replace("\x00", " ").split()).strip()


def empty_appearance_fields() -> dict[str, str]:
    return {key: "" for key in APPEARANCE_FIELD_KEYS}


def load_appearance_fields(path: Path = PERSONA_FILE) -> dict[str, str]:
    raw = _read_raw(path)
    fields = empty_appearance_fields()
    raw_fields = raw.get("appearance_fields")
    if isinstance(raw_fields, dict):
        for key in APPEARANCE_FIELD_KEYS:
            fields[key] = _clean_text(raw_fields.get(key))
    elif _clean_text(raw.get("appearance")):
        fields["general_description"] = _clean_text(raw.get("appearance"))
    return fields


def build_appearance_text(
    appearance_fields: dict[str, object] | None,
) -> str:
    if not isinstance(appearance_fields, dict):
        return ""
    parts: list[str] = []
    for key, label in APPEARANCE_FIELD_LABELS:
        value = _clean_text(appearance_fields.get(key))
        if value:
            parts.append(f"{label}: {value}.")
    return " ".join(parts).strip()


def save_appearance_fields(
    appearance_fields: dict[str, object],
    path: Path = PERSONA_FILE,
) -> dict[str, str]:
    raw = _read_raw(path)
    clean_fields = empty_appearance_fields()
    for key in APPEARANCE_FIELD_KEYS:
        clean_fields[key] = _clean_text(appearance_fields.get(key))
    raw["appearance_fields"] = clean_fields
    raw["appearance"] = build_appearance_text(clean_fields)
    _atomic_write_json(path, raw)
    return clean_fields

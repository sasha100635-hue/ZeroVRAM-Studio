from __future__ import annotations

from services.yumiko_profile_service import (
    build_appearance_text,
    load_appearance_fields,
    save_appearance_fields,
)


def test_appearance_roundtrip(tmp_path):
    path = tmp_path / "yumiko_persona.json"
    path.write_text("{}", encoding="utf-8")
    save_appearance_fields(
        {
            "general_description": "тестовый образ",
            "eye_color": "голубой",
            "hair_color": "чёрный",
        },
        path,
    )
    fields = load_appearance_fields(path)
    assert fields["general_description"] == "тестовый образ"
    assert fields["eye_color"] == "голубой"
    assert fields["hair_color"] == "чёрный"
    text = build_appearance_text(fields)
    assert "Общее описание: тестовый образ." in text
    assert "Цвет глаз: голубой." in text

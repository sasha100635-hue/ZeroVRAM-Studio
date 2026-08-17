from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class MediaCommand:
    kind: str
    prompt: str


IMAGE_PATTERNS = (
    r"^/(?:image|img)\s+(.+)$",
    r"^(?:сгенерируй|генерируй|сгенери|создай)\s+"
    r"(?:изображение|картинку|картинку|фото|фотку)\s+(.+)$",
    r"^(?:нарисуй|изобрази)\s+(.+)$",
    r"^(?:покажи|нарисуй|сгенерируй|генерируй|сгенери|создай|сделай)\s+"
    r"(?:мне\s+)?себя(?:\s+как\s+(.+)|\s+(.+))?$",
    r"^(?:сделай|создай)\s+(?:мне\s+)?"
    r"(?:фото|фотку|картинку|изображение)\s+(.+)$",
)

VIDEO_PATTERNS = (
    r"^/video\s+(.+)$",
    r"^(?:сгенерируй|генерируй|сгенери|создай|сделай)\s+"
    r"(?:видео|ролик|видеоролик|анимацию)\s+(.+)$",
)


def parse_media_command(text: str) -> MediaCommand | None:
    clean = " ".join(text.strip().split())
    if not clean:
        return None

    folded = clean.casefold().strip(" !?.…")

    # YUMIKO_BLUEPRINT_B2_PARSER
    blueprint_preview = (
        (
            "blueprint" in folded
            or "блюпринт" in folded
        )
        and (
            "не генерируй" in folded
            or "изображение не генерируй" in folded
            or "do not generate" in folded
            or "preview only" in folded
        )
    )

    if blueprint_preview:
        return MediaCommand(
            "image",
            clean,
        )

    if folded in {
        "генерируй",
        "сгенерируй",
        "сгенери",
        "рисуй",
        "нарисуй",
        "изобрази",
    }:
        return MediaCommand("image", clean)

    for pattern in IMAGE_PATTERNS:
        match = re.match(pattern, clean, flags=re.IGNORECASE)
        if match:
            prompt = _first_group(match)
            if not prompt and "себя" in folded:
                prompt = "себя"
            return MediaCommand("image", (prompt or clean).strip(" :"))

    for pattern in VIDEO_PATTERNS:
        match = re.match(pattern, clean, flags=re.IGNORECASE)
        if match:
            prompt = _first_group(match)
            if prompt:
                return MediaCommand("video", prompt.strip(" :"))

    return None


def _first_group(match: re.Match[str]) -> str:
    for value in match.groups():
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""

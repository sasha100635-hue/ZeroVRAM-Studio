from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping


_COMMAND_RE = re.compile(
    r"""
    ^\s*
    (?P<verb>покажи|напиши)
    \s+
    промпт
    (?:
        \s*(?::|—|-)\s*
        |
        \s+
    )?
    (?P<topic>.*?)
    \s*$
    """,
    flags=(
        re.IGNORECASE
        | re.DOTALL
        | re.VERBOSE
    ),
)

_BLUEPRINT_REQUEST_RE = re.compile(
    r"(?iu)("
    r"\bblueprint\b|"
    r"\bблюпринт\b|"
    r"\b(?:26|29)\s+пункт(?:ов|а)?\b|"
    r"\b(?:26|29)\s+points?\b|"
    r"structured\s+prompt|"
    r"full\s+structure|"
    r"show\s+fields|"
    r"show\s+blueprint|"
    r"detailed\s+breakdown|"
    r"структур[ауые]|"
    r"покажи\s+поля|"
    r"подробн(?:ая|ую|ый)\s+структур|"
    r"полный\s+разбор"
    r")"
)

_EMPTY_MARKERS = {
    "",
    "[изображение]",
}

_PROMPT_CONTROL_WORDS = {
    "давай",
    "покажи",
    "напиши",
    "сделай",
    "составь",
    "подготовь",
    "выдай",
    "мне",
    "готовый",
    "готовые",
    "blueprint",
    "блюпринт",
    "промпт",
    "промты",
    "и",
    "плюс",
    "позитивный",
    "положительный",
    "негативный",
    "негатив",
    "positive",
    "negative",
}

_CANONICAL_PREFIX = (
    "Покажи готовый Blueprint и промпт, "
    "но изображение не генерируй:"
)


@dataclass(frozen=True)
class PromptPreviewCommand:
    matched: bool
    topic: str = ""
    canonical_request: str = ""
    used_history: bool = False


def resolve_prompt_preview_command(
    command_text: str,
    messages: Iterable[
        Mapping[str, object]
    ],
) -> PromptPreviewCommand:
    exact_command = str(
        command_text or ""
    ).strip()

    if not wants_blueprint_output(exact_command):
        return PromptPreviewCommand(
            matched=False
        )

    match = _COMMAND_RE.fullmatch(
        exact_command
    )

    if match is None:
        explicit_blueprint_topic = _clean_topic(
            _strip_blueprint_command(
                exact_command
            )
        )
        if explicit_blueprint_topic:
            return PromptPreviewCommand(
                matched=True,
                topic=explicit_blueprint_topic,
                canonical_request=(
                    _canonical_request(
                        explicit_blueprint_topic
                    )
                ),
                used_history=False,
            )
        history_topic = _last_user_topic(
            messages
        )
        return PromptPreviewCommand(
            matched=True,
            topic=history_topic,
            canonical_request=(
                _canonical_request(
                    history_topic
                )
                if history_topic else ""
            ),
            used_history=bool(history_topic),
        )

    explicit_topic = _clean_topic(
        match.group("topic")
    )

    if explicit_topic:
        return PromptPreviewCommand(
            matched=True,
            topic=explicit_topic,
            canonical_request=(
                _canonical_request(
                    explicit_topic
                )
            ),
            used_history=False,
        )

    history_topic = _last_user_topic(
        messages
    )

    if not history_topic:
        return PromptPreviewCommand(
            matched=True
        )

    return PromptPreviewCommand(
        matched=True,
        topic=history_topic,
        canonical_request=(
            _canonical_request(
                history_topic
            )
        ),
        used_history=True,
    )


def wants_blueprint_output(user_text: str) -> bool:
    folded = " ".join(
        str(user_text or "").casefold().split()
    )
    if not folded:
        return False
    if re.search(
        r"(?iu)(?:без\s+структур|просто\s+готов(?:ый|ый)?\s+промпт|ready[_\s-]?prompt)",
        folded,
    ):
        return False
    return bool(
        _BLUEPRINT_REQUEST_RE.search(folded)
    )


def _strip_blueprint_command(value: str) -> str:
    clean = str(value or "").strip()
    clean = re.sub(
        r"(?iu)^\s*(?:покажи|напиши|show|write)\s+",
        "",
        clean,
    )
    clean = re.sub(
        r"(?iu)(?:\bblueprint\b|\bблюпринт\b|\b(?:26|29)\s+пункт(?:ов|а)?\b|\b(?:26|29)\s+points?\b)",
        "",
        clean,
    )
    clean = re.sub(
        r"(?iu)\b(?:для\s+этого\s+промпта|for\s+this\s+prompt|структур[ауые]|поля|full\s+structure|show\s+fields)\b",
        "",
        clean,
    )
    return clean.strip(" \t\r\n:;-—")


def _last_user_topic(
    messages: Iterable[
        Mapping[str, object]
    ],
) -> str:
    materialized = list(messages)

    for message in reversed(materialized):
        role = str(
            message.get(
                "role",
                "",
            )
        ).strip().casefold()

        if role != "user":
            continue

        content = _clean_topic(
            str(
                message.get(
                    "content",
                    "",
                )
            )
        )

        if (
            content.casefold()
            in _EMPTY_MARKERS
        ):
            continue

        if _COMMAND_RE.fullmatch(
            content
        ):
            continue

        if _looks_like_prompt_control(
            content
        ):
            continue

        return content

    return ""


def _looks_like_prompt_control(
    value: str,
) -> bool:
    normalized = re.sub(
        r"[^0-9a-zа-яё]+",
        " ",
        str(value or "").casefold(),
        flags=re.IGNORECASE,
    )

    tokens = {
        token
        for token in normalized.split()
        if token
    }

    if not tokens:
        return True

    has_prompt_word = bool(
        tokens
        & {
            "промпт",
            "промты",
            "blueprint",
            "блюпринт",
        }
    )

    return (
        has_prompt_word
        and tokens.issubset(
            _PROMPT_CONTROL_WORDS
        )
    )


def _canonical_request(
    topic: str,
) -> str:
    return (
        _CANONICAL_PREFIX
        + "\n\n"
        + topic
    )


def _clean_topic(
    value: str,
) -> str:
    clean = " ".join(
        str(value or "").split()
    ).strip()

    clean = clean.strip(
        " \t\r\n:;-—"
    )

    if clean in {
        ".",
        "..",
        "...",
        "…",
        "!",
        "?",
    }:
        return ""

    return clean[:4000]

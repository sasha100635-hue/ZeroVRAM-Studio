from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import Any, Iterable

from services.media_command_parser import MediaCommand, parse_media_command


_SPACE = re.compile(r"\s+")
_CORRECTION_COMMAND_RE = re.compile(
    r"\b(?:"
    r"добавь|добавьте|убери|уберите|сделай|сделайте|"
    r"измени|измените|исправь|исправьте|верни|верните|"
    r"оставь|оставьте|увеличь|увеличьте|уменьши|уменьшите|"
    r"перегенерируй|перегенерь|перерисуй|покажи|покажите|"
    r"не забудь|не забывай"
    r")\b",
    flags=re.IGNORECASE,
)

_CORRECTION_QUESTION_RE = re.compile(
    r"^(?:"
    r"где\s+(?:же\s+)?|"
    r"почему\s+без\s+|"
    r"забыл(?:а|и)?\s+(?:добавить|нарисовать|сгенерировать)"
    r")",
    flags=re.IGNORECASE,
)

_VISUAL_FRAGMENT_RE = re.compile(
    r"^(?:"
    r"с|со|в|во|на|без|"
    r"больше|меньше|длиннее|короче|"
    r"светлее|темнее|ярче"
    r")\b",
    flags=re.IGNORECASE,
)

_VISUAL_KEYWORDS = (
    "ушк", "ухо", "хвост", "волос", "глаз", "одеж", "плать",
    "юбк", "брюк", "куртк", "комнат", "фон", "улиц", "город",
    "лес", "море", "дожд", "снег", "ноч", "день", "рост",
    "портрет", "пояс", "аниме", "реалист", "фотореал", "кино",
    "свет", "цвет", "поз", "камера", "ракурс", "кадр", "движ",
    "анимац",
)

_STYLE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("аниме",), "anime style"),
    (("фотореал",), "photorealistic"),
    (("реалист",), "realistic"),
    (("кино", "кинематограф"), "cinematic"),
    (("киберпанк",), "cyberpunk"),
    (("кавай", "милый", "милая"), "cute aesthetic"),
)

_SCENE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("комнат",), "room interior"),
    (("улиц",), "street scene"),
    (("город",), "city environment"),
    (("лес",), "forest environment"),
    (("море", "пляж"), "seaside environment"),
    (("ноч",), "night environment"),
    (("дожд",), "rainy environment"),
    (("снег",), "snowy environment"),
)


@dataclass(frozen=True)
class MediaContext:
    kind: str
    mode: str
    subject: str
    base_request: str
    style_hints: tuple[str, ...] = ()
    scene_hints: tuple[str, ...] = ()
    required_details: tuple[str, ...] = ()
    correction_labels: tuple[str, ...] = ()
    raw_corrections: tuple[str, ...] = ()
    source_messages: tuple[str, ...] = ()
    merged_prompt: str = ""
    direct_prompt: str = ""
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        for key in (
            "style_hints", "scene_hints", "required_details",
            "correction_labels", "raw_corrections", "source_messages",
        ):
            value[key] = list(value[key])
        return value


class MediaContextService:
    """Temporary per-conversation context for image/video follow-ups."""

    def __init__(
        self,
        user_message_window: int = 4,
        reset_after_non_media: int = 3,
    ) -> None:
        self.user_message_window = max(2, min(8, int(user_message_window)))
        self.reset_after_non_media = max(1, int(reset_after_non_media))
        self._contexts: dict[int, MediaContext] = {}
        self._non_media_counts: dict[int, int] = {}

    def resolve(
        self,
        text: str,
        messages: Iterable[dict[str, Any]],
        conversation_id: int | None = None,
    ) -> MediaContext | None:
        clean = self._clean(text)
        if not clean:
            return None

        recent_users = self._recent_user_messages(messages)
        active = (
            self._contexts.get(int(conversation_id))
            if conversation_id is not None else None
        )
        if active is None:
            active = self._reconstruct(recent_users)

        command = parse_media_command(clean)
        if command is not None:
            if self._is_bare_command(clean):
                if active is None:
                    return None
                return self._finalize(
                    replace(
                        active,
                        mode="regenerate",
                        source_messages=self._limited(
                            (*active.source_messages, clean)
                        ),
                    )
                )
            return self._finalize(
                self._new_context(command, clean, recent_users)
            )

        if active is None or not self.detect_media_followup(clean):
            return None
        return self._finalize(
            self.merge_media_context(active, clean)
        )

    def remember(self, conversation_id: int, context: MediaContext) -> None:
        key = int(conversation_id)
        self._contexts[key] = context
        self._non_media_counts[key] = 0

    def get(self, conversation_id: int | None) -> MediaContext | None:
        if conversation_id is None:
            return None
        return self._contexts.get(int(conversation_id))

    def note_non_media(self, conversation_id: int | None) -> None:
        if conversation_id is None:
            return
        key = int(conversation_id)
        if key not in self._contexts:
            return
        count = self._non_media_counts.get(key, 0) + 1
        self._non_media_counts[key] = count
        if count >= self.reset_after_non_media:
            self.clear(key)

    def clear(self, conversation_id: int | None) -> None:
        if conversation_id is None:
            return
        key = int(conversation_id)
        self._contexts.pop(key, None)
        self._non_media_counts.pop(key, None)

    def detect_media_followup(self, text: str) -> bool:
        clean = self._clean(text)
        folded = clean.casefold()

        if not clean or len(clean) > 220:
            return False

        visual_detail = any(
            keyword in folded for keyword in _VISUAL_KEYWORDS
        )
        if not visual_detail:
            return False

        explicit_command = bool(
            _CORRECTION_COMMAND_RE.search(folded)
        )
        explicit_question = bool(
            _CORRECTION_QUESTION_RE.search(folded)
        )
        short_visual_fragment = (
            len(clean) <= 100
            and bool(_VISUAL_FRAGMENT_RE.search(folded))
        )

        # Обычный разговор не должен перехватываться. Для продолжения
        # генерации требуется явная команда/вопрос или короткое визуальное
        # уточнение вроде «в розовой комнате» / «с длинными волосами».
        return (
            explicit_command
            or explicit_question
            or short_visual_fragment
        )

    def merge_media_context(
        self,
        old_context: MediaContext,
        new_instruction: str,
    ) -> MediaContext:
        clean = self._clean(new_instruction)
        required, labels = self._extract_required_details(clean)
        styles = self._extract_rules(clean, _STYLE_RULES)
        scenes = self._extract_rules(clean, _SCENE_RULES)
        return MediaContext(
            kind=old_context.kind,
            mode="followup",
            subject=old_context.subject,
            base_request=old_context.base_request,
            style_hints=self._unique((*old_context.style_hints, *styles)),
            scene_hints=self._unique((*old_context.scene_hints, *scenes)),
            required_details=self._unique(
                (*old_context.required_details, *required)
            ),
            correction_labels=self._unique(
                (*old_context.correction_labels, *labels)
            ),
            raw_corrections=self._unique(
                (*old_context.raw_corrections, clean)
            ),
            source_messages=self._limited(
                (*old_context.source_messages, clean)
            ),
        )

    def _new_context(
        self,
        command: MediaCommand,
        raw_message: str,
        recent_users: tuple[str, ...],
    ) -> MediaContext:
        prompt = self._clean(command.prompt)
        subject = self._subject_from_prompt(prompt)
        required, labels = self._extract_required_details(
            f"{prompt} {raw_message}"
        )
        styles = self._extract_rules(prompt, _STYLE_RULES)
        scenes = self._extract_rules(prompt, _SCENE_RULES)
        return MediaContext(
            kind=command.kind,
            mode="new",
            subject=subject,
            base_request=prompt,
            style_hints=styles,
            scene_hints=scenes,
            required_details=required,
            correction_labels=labels,
            source_messages=self._limited((*recent_users, raw_message)),
        )

    def _reconstruct(
        self,
        recent_users: tuple[str, ...],
    ) -> MediaContext | None:
        command_index = -1
        command: MediaCommand | None = None
        for index in range(len(recent_users) - 1, -1, -1):
            parsed = parse_media_command(recent_users[index])
            if parsed is not None:
                command_index = index
                command = parsed
                break
        if command is None:
            return None
        context = self._new_context(
            command,
            recent_users[command_index],
            recent_users[:command_index],
        )
        for followup in recent_users[command_index + 1:]:
            if self.detect_media_followup(followup):
                context = self.merge_media_context(context, followup)
        return self._finalize(context)

    def _finalize(self, context: MediaContext) -> MediaContext:
        mandatory = list(context.required_details)
        corrections = list(context.raw_corrections)
        styles = list(context.style_hints)
        scenes = list(context.scene_hints)

        merged = [
            f"Основной запрос: {context.base_request}",
            f"Объект: {context.subject}",
        ]
        if styles:
            merged.append("Стиль: " + ", ".join(styles))
        if scenes:
            merged.append("Сцена: " + ", ".join(scenes))
        if mandatory:
            merged.append(
                "ОБЯЗАТЕЛЬНЫЕ ДЕТАЛИ, НЕ ПРОПУСКАТЬ: "
                + "; ".join(mandatory)
            )
        if corrections:
            merged.append(
                "Последние исправления пользователя, высший приоритет: "
                + " | ".join(corrections)
            )
        if context.source_messages:
            merged.append(
                "Контекст последних сообщений: "
                + " | ".join(context.source_messages[-self.user_message_window:])
            )

        direct = [context.base_request, *styles, *scenes, *mandatory]
        if corrections:
            direct.append("latest correction: " + " | ".join(corrections))

        mode_label = {
            "new": "новая генерация",
            "followup": "правка предыдущей генерации",
            "regenerate": "повтор предыдущей генерации",
        }.get(context.mode, context.mode)
        summary = [
            f"Контекст: {mode_label}",
            f"Тип: {'изображение' if context.kind == 'image' else 'видео'}",
            f"Объект: {context.subject}",
        ]
        if context.correction_labels:
            summary.append(
                "Правки: " + ", ".join(context.correction_labels[-5:])
            )
        elif corrections:
            summary.append("Правка: " + corrections[-1])

        return replace(
            context,
            merged_prompt="\n".join(merged),
            direct_prompt=", ".join(self._unique(direct)),
            summary="\n".join(summary),
        )

    def _recent_user_messages(
        self,
        messages: Iterable[dict[str, Any]],
    ) -> tuple[str, ...]:
        values: list[str] = []
        for item in messages:
            if str(item.get("role", "")).casefold() != "user":
                continue
            content = self._clean(str(item.get("content", "")))
            if content:
                values.append(content)
        return tuple(values[-self.user_message_window:])

    def _extract_required_details(
        self,
        text: str,
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        folded = text.casefold()
        details: list[str] = []
        labels: list[str] = []

        def add(condition: bool, english: str, label: str) -> None:
            if condition:
                details.append(english)
                labels.append(label)

        add("ушк" in folded or ("кошач" in folded and "ух" in folded),
            "clearly visible cat ears, prominent cat ears", "ушки")
        add("хвост" in folded, "clearly visible cat tail", "хвост")
        add(any(x in folded for x in ("полный рост", "во весь рост", "целиком")),
            "full body, head-to-toe framing", "полный рост")
        add("по пояс" in folded, "waist-up framing", "по пояс")
        add(any(x in folded for x in ("портрет", "крупный план")),
            "portrait close-up framing", "портрет")
        add("длинн" in folded and "волос" in folded,
            "long hair", "длинные волосы")
        add("коротк" in folded and "волос" in folded,
            "short hair", "короткие волосы")
        add("розов" in folded and "волос" in folded,
            "pink hair", "розовые волосы")
        add("голуб" in folded and "глаз" in folded,
            "bright blue eyes", "голубые глаза")
        add("зел" in folded and "глаз" in folded,
            "green eyes", "зелёные глаза")
        add("дожд" in folded,
            "visible rain, wet surfaces, atmospheric rainfall", "дождь")
        add("снег" in folded,
            "falling snow, snowy atmosphere", "снег")
        add("ноч" in folded, "night scene", "ночная сцена")
        add("светлее" in folded or "посветлее" in folded,
            "brighter lighting, well-lit scene", "сделать светлее")
        add("темнее" in folded,
            "darker dramatic lighting", "сделать темнее")
        add("ярче" in folded,
            "brighter colors, stronger visual contrast", "сделать ярче")
        add("розов" in folded and "комнат" in folded,
            "cozy pink-lavender room interior", "розовая комната")
        return self._unique(details), self._unique(labels)

    @staticmethod
    def _extract_rules(
        text: str,
        rules: tuple[tuple[tuple[str, ...], str], ...],
    ) -> tuple[str, ...]:
        folded = text.casefold()
        result: list[str] = []
        for needles, value in rules:
            if any(needle in folded for needle in needles):
                result.append(value)
        return MediaContextService._unique(result)

    @staticmethod
    def _subject_from_prompt(prompt: str) -> str:
        clean = _SPACE.sub(" ", prompt).strip(" .,:;")
        return clean[:140] or "сцена из запроса"

    @staticmethod
    def _is_bare_command(text: str) -> bool:
        return text.casefold().strip(" !?.…") in {
            "генерируй", "сгенерируй", "сгенери", "рисуй", "нарисуй",
            "изобрази",
        }

    def _limited(self, values: Iterable[str]) -> tuple[str, ...]:
        cleaned = [self._clean(value) for value in values]
        return tuple(value for value in cleaned if value)[-self.user_message_window:]

    @staticmethod
    def _unique(values: Iterable[str]) -> tuple[str, ...]:
        result: list[str] = []
        seen: set[str] = set()
        for value in values:
            clean = _SPACE.sub(" ", str(value)).strip()
            key = clean.casefold()
            if clean and key not in seen:
                seen.add(key)
                result.append(clean)
        return tuple(result)

    @staticmethod
    def _clean(value: str) -> str:
        return _SPACE.sub(" ", str(value)).strip()

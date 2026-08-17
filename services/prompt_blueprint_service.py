from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping


UNFILLED = "не заполнено"

PROMPT_POSITION_ORDER = (
    "task",
    "subject_count",
    "subject",
    "age",
    "appearance",
    "expression",
    "action",
    "pose",
    "clothing",
    "objects",
    "location",
    "foreground",
    "middle_ground",
    "background",
    "composition",
    "framing",
    "camera_position",
    "camera_angle",
    "lens",
    "focal_length",
    "distance_and_zoom",
    "focus",
    "depth_of_field",
    "lighting",
    "color_palette",
    "style",
    "rendering",
    "quality",
    "image_format",
)

TECHNICAL_CATEGORY_FIELDS = {
    "camera": (
        "camera_position",
        "camera_angle",
        "lens",
        "focal_length",
        "distance_and_zoom",
    ),
    "framing": (
        "framing",
    ),
    "composition": (
        "foreground",
        "middle_ground",
        "background",
        "composition",
    ),
    "perspective": (
        "camera_position",
        "camera_angle",
        "distance_and_zoom",
        "composition",
    ),
    "lighting": (
        "lighting",
    ),
    "focus": (
        "focus",
    ),
    "depth_of_field": (
        "depth_of_field",
    ),
    "quality": (
        "quality",
    ),
    "technical_negative": (
        "negative_prompt",
    ),
}

TECHNICAL_CATEGORIES = tuple(
    TECHNICAL_CATEGORY_FIELDS
)

FIELD_ALIASES = {
    "task": (
        "task",
        "задача",
    ),
    "subject_count": (
        "subject_count",
        "subject count",
        "количество субъектов",
        "количество персонажей",
    ),
    "subject": (
        "subject",
        "субъект",
        "персонаж",
    ),
    "age": (
        "age",
        "возраст",
    ),
    "appearance": (
        "appearance",
        "внешность",
    ),
    "expression": (
        "expression",
        "выражение",
        "эмоция",
    ),
    "action": (
        "action",
        "действие",
    ),
    "pose": (
        "pose",
        "поза",
    ),
    "clothing": (
        "clothing",
        "одежда",
        "наряд",
    ),
    "objects": (
        "objects",
        "объекты",
        "предметы",
    ),
    "location": (
        "location",
        "локация",
        "место",
    ),
    "foreground": (
        "foreground",
        "передний план",
    ),
    "middle_ground": (
        "middle_ground",
        "middle ground",
        "средний план сцены",
    ),
    "background": (
        "background",
        "фон",
        "задний план",
    ),
    "composition": (
        "composition",
        "композиция",
    ),
    "framing": (
        "framing",
        "кадрирование",
        "план",
    ),
    "camera_position": (
        "camera_position",
        "camera position",
        "позиция камеры",
    ),
    "camera_angle": (
        "camera_angle",
        "camera angle",
        "угол камеры",
        "ракурс",
    ),
    "lens": (
        "lens",
        "объектив",
    ),
    "focal_length": (
        "focal_length",
        "focal length",
        "фокусное расстояние",
    ),
    "distance_and_zoom": (
        "distance_and_zoom",
        "distance and zoom",
        "дистанция и масштаб",
        "дистанция и зум",
    ),
    "focus": (
        "focus",
        "фокус",
    ),
    "depth_of_field": (
        "depth_of_field",
        "depth of field",
        "глубина резкости",
    ),
    "lighting": (
        "lighting",
        "освещение",
        "свет",
    ),
    "color_palette": (
        "color_palette",
        "color palette",
        "цветовая палитра",
    ),
    "style": (
        "style",
        "стиль",
    ),
    "rendering": (
        "rendering",
        "рендеринг",
    ),
    "quality": (
        "quality",
        "качество",
    ),
    "image_format": (
        "image_format",
        "image format",
        "формат изображения",
    ),
}

ALIAS_TO_FIELD = {
    alias.casefold(): field
    for field, aliases in FIELD_ALIASES.items()
    for alias in aliases
}

PARTIAL_FRAMING_MARKERS = (
    "medium shot",
    "medium close-up",
    "waist-up",
    "waist up",
    "close-up",
    "close up",
    "bust shot",
    "headshot",
    "средний план",
    "по пояс",
    "крупный план",
)

MEDIUM_FRAMING_MARKERS = (
    "medium shot",
    "medium close-up",
    "средний план",
)

SHALLOW_DOF_MARKERS = (
    "shallow depth of field",
    "background bokeh",
    "малая глубина резкости",
    "размытый фон",
    "боке",
)

LOWER_BODY_PATTERNS = (
    r"\bfull[- ]?body\b",
    r"\bhead[- ]?to[- ]?toe\b",
    r"\bwhole body\b",
    r"\blegs?\b",
    r"\bknees?\b",
    r"\bfeet\b",
    r"\bfoot\b",
    r"\bshoes?\b",
    r"\bground support\b",
    r"\bstanding on the ground\b",
    r"\bполный рост\b",
    r"\bво весь рост\b",
    r"\bцеликом\b",
    r"\bног[аиуы]\b",
    r"\bноги\b",
    r"\bколен[ои]\b",
    r"\bстоп[аы]\b",
    r"\bобув[ьи]\b",
    r"\bопор[аы] на землю\b",
)

CROP_NEGATIVE_PATTERNS = (
    r"\bcropped body\b",
    r"\bcropped legs?\b",
    r"\bcropped feet\b",
)

BLUR_NEGATIVE_PATTERNS = (
    r"\bblurry background\b",
    r"\bblurred background\b",
)

ZOOMED_OUT_PATTERNS = (
    r"\bzoomed[- ]out\b",
    r"\bwide shot\b",
    r"\blong shot\b",
    r"\bдальний план\b",
    r"\bсильное отдаление\b",
)

TRANSLATIONS = (
    (
        "аниме-персонаж",
        "anime character",
    ),
    (
        "аниме персонаж",
        "anime character",
    ),
    (
        "ночью под дождём",
        "at night in the rain",
    ),
    (
        "ночью под дождем",
        "at night in the rain",
    ),
    (
        "средний план",
        "medium shot",
    ),
    (
        "по пояс",
        "waist-up framing",
    ),
    (
        "крупный план",
        "close-up",
    ),
    (
        "низкий ракурс",
        "low-angle shot",
    ),
    (
        "высокий ракурс",
        "high-angle shot",
    ),
    (
        "уровень глаз",
        "eye-level camera",
    ),
    (
        "мягкий контровой свет",
        "soft rim lighting",
    ),
    (
        "контровой свет",
        "rim lighting",
    ),
    (
        "малая глубина резкости",
        "shallow depth of field",
    ),
    (
        "большая глубина резкости",
        "deep depth of field",
    ),
    (
        "размытый фон",
        "background bokeh",
    ),
    (
        "аниме",
        "anime style",
    ),
    (
        "кинематографическое освещение",
        "cinematic lighting",
    ),
    (
        "динамичная композиция",
        "dynamic composition",
    ),
)


@dataclass(frozen=True)
class BlueprintResult:
    values: Mapping[str, str]
    positive_prompt: str
    negative_prompt: str
    preview_only: bool
    selected_technical_rule_ids: tuple[str, ...]

    @property
    def blueprint_positions(self) -> int:
        return len(self.values)

    def blueprint_ru(self) -> str:
        return "\n".join(
            (
                f"{index}. {field}: "
                f"{self.values.get(field, UNFILLED)}"
            )
            for index, field in enumerate(
                PROMPT_POSITION_ORDER,
                start=1,
            )
        )

    def preview_text(self) -> str:
        return (
            "BLUEPRINT (29 ПОЗИЦИЙ)\n"
            + self.blueprint_ru()
            + "\n\nPOSITIVE PROMPT\n"
            + self.positive_prompt
            + "\n\nNEGATIVE PROMPT\n"
            + (
                self.negative_prompt
                or UNFILLED
            )
        )


class PromptBlueprintService:
    def build(
        self,
        request: str,
        *,
        task: str | None = None,
        selected_profile: Mapping[
            str,
            Any,
        ]
        | None = None,
        profile_explicit: bool = False,
        technical_rules: Iterable[
            Mapping[str, Any] | Any
        ] = (),
        negative_prompt: str = "",
    ) -> BlueprintResult:
        request_text = " ".join(
            str(request or "").split()
        ).strip()

        values = {
            field: UNFILLED
            for field in PROMPT_POSITION_ORDER
        }

        profile_snapshot = copy.deepcopy(
            dict(selected_profile or {})
        )

        technical_snapshot = copy.deepcopy(
            tuple(technical_rules)
        )

        if profile_explicit:
            self._apply_profile(
                values,
                profile_snapshot,
            )

        natural = self._extract_natural_fields(
            request_text
        )

        explicit = self._extract_explicit_fields(
            request
        )

        for field, value in natural.items():
            values[field] = value

        for field, value in explicit.items():
            values[field] = value

        if task and str(task).strip():
            values["task"] = str(task).strip()

        elif self.is_preview_request(
            request_text
        ):
            values["task"] = (
                "предпросмотр без генерации"
            )

        elif re.search(
            (
                r"(?i)\b(?:сгенерируй|"
                r"генерируй|создай|нарисуй|"
                r"изобрази|generate|create|draw)\b"
            ),
            request_text,
        ):
            values["task"] = (
                "генерация изображения"
            )

        selected_ids, technical_negative = (
            self._apply_technical_rules(
                values,
                technical_snapshot,
            )
        )

        values = self._consistency_pass(
            values
        )

        positive = self._build_positive_prompt(
            values
        )

        negative = self._join_parts(
            (
                negative_prompt,
                technical_negative,
            )
        )

        positive, negative = (
            self.sanitize_generated_prompts(
                positive,
                negative,
                values,
            )
        )

        return BlueprintResult(
            values=dict(values),
            positive_prompt=positive,
            negative_prompt=negative,
            preview_only=self.is_preview_request(
                request_text
            ),
            selected_technical_rule_ids=(
                selected_ids
            ),
        )

    @staticmethod
    def is_preview_request(
        request: str,
    ) -> bool:
        normalized = " ".join(
            str(request or "")
            .casefold()
            .split()
        )

        return any(
            phrase in normalized
            for phrase in (
                "не генерируй",
                "изображение не генерируй",
                "только blueprint",
                "только блюпринт",
                "покажи готовый blueprint",
                "покажи готовый блюпринт",
                "покажи blueprint и промпт",
                "покажи блюпринт и промпт",
                "preview only",
                "do not generate",
            )
        )

    @staticmethod
    def build_llm_instruction(
        result: BlueprintResult,
    ) -> str:
        return (
            "Use the exact 29-position Blueprint "
            "below. Do not invent values for fields "
            "marked 'не заполнено'. Translate only "
            "filled values into concise English. "
            "Return exactly two sections: "
            "POSITIVE PROMPT and NEGATIVE PROMPT. "
            "Do not add identity, age, gender, body, "
            "appearance, name or canon unless the "
            "corresponding Blueprint field is filled."
            "\n\n"
            + result.blueprint_ru()
        )

    def sanitize_generated_prompts(
        self,
        positive_prompt: str,
        negative_prompt: str,
        values: Mapping[str, str],
    ) -> tuple[str, str]:
        positive = self._clean_list_text(
            positive_prompt
        )

        negative = self._clean_list_text(
            negative_prompt
        )

        framing = str(
            values.get(
                "framing",
                UNFILLED,
            )
        ).casefold()

        dof = str(
            values.get(
                "depth_of_field",
                UNFILLED,
            )
        ).casefold()

        partial = any(
            marker in framing
            for marker
            in PARTIAL_FRAMING_MARKERS
        )

        medium = any(
            marker in framing
            for marker
            in MEDIUM_FRAMING_MARKERS
        )

        shallow = any(
            marker in dof
            for marker
            in SHALLOW_DOF_MARKERS
        )

        positive = re.sub(
            (
                r"(?i)\b(?:all\s+)?"
                r"ten fingers\b"
            ),
            (
                "up to five visible fingers, "
                "only if the hand is in frame"
            ),
            positive,
        )

        if partial:
            positive = self._remove_patterns(
                positive,
                LOWER_BODY_PATTERNS,
            )

            negative = self._remove_patterns(
                negative,
                CROP_NEGATIVE_PATTERNS,
            )

            clause = (
                "frame only the body parts "
                "appropriate for the selected framing"
            )

            positive = self._join_parts(
                (
                    positive,
                    clause,
                )
            )

        if medium:
            positive = self._remove_patterns(
                positive,
                ZOOMED_OUT_PATTERNS,
            )

        if (
            shallow
            or "background bokeh"
            in positive.casefold()
        ):
            negative = self._remove_patterns(
                negative,
                BLUR_NEGATIVE_PATTERNS,
            )

        lighting = str(
            values.get(
                "lighting",
                UNFILLED,
            )
        )

        if (
            lighting
            and lighting != UNFILLED
        ):
            positive = self._join_parts(
                (
                    positive,
                    (
                        "shadows and reflections "
                        "consistent with the "
                        "light direction"
                    ),
                )
            )

        return (
            self._clean_list_text(positive),
            self._clean_list_text(negative),
        )

    @staticmethod
    def _apply_profile(
        values: dict[str, str],
        profile: Mapping[str, Any],
    ) -> None:
        for field in PROMPT_POSITION_ORDER:
            raw = profile.get(field)

            if raw is None:
                continue

            clean = " ".join(
                str(raw).split()
            ).strip()

            if clean:
                values[field] = clean

    @staticmethod
    def _extract_explicit_fields(
        request: str,
    ) -> dict[str, str]:
        result: dict[str, str] = {}

        for chunk in re.split(
            r"[\n;]+",
            str(request or ""),
        ):
            match = re.match(
                (
                    r"^\s*([^:=]{1,80})"
                    r"\s*[:=]\s*(.+?)\s*$"
                ),
                chunk,
            )

            if not match:
                continue

            alias = " ".join(
                match.group(1)
                .casefold()
                .split()
            )

            field = ALIAS_TO_FIELD.get(
                alias
            )

            if field is None:
                continue

            value = " ".join(
                match.group(2).split()
            ).strip()

            if value:
                result[field] = value

        return result

    @staticmethod
    def _extract_natural_fields(
        request: str,
    ) -> dict[str, str]:
        result: dict[str, str] = {}

        folded = (
            request.casefold()
            .replace("ё", "е")
        )

        def assign(
            field: str,
            value: str,
        ) -> None:
            clean = " ".join(
                str(value).split()
            ).strip(" ,.;:-")

            if clean:
                result[field] = clean

        phrase_maps = {
            "framing": (
                "medium close-up",
                "medium shot",
                "waist-up",
                "close-up",
                "full body",
                "средний план",
                "по пояс",
                "крупный план",
                "полный рост",
                "во весь рост",
            ),
            "camera_angle": (
                "low angle",
                "high angle",
                "eye level",
                "низкий ракурс",
                "высокий ракурс",
                "уровень глаз",
                "вид сверху",
                "вид снизу",
            ),
            "depth_of_field": (
                "shallow depth of field",
                "deep depth of field",
                "background bokeh",
                "малая глубина резкости",
                "большая глубина резкости",
                "размытый фон",
                "боке",
            ),
            "lighting": (
                "soft rim lighting",
                "rim lighting",
                "soft lighting",
                "hard lighting",
                "мягкий контровой свет",
                "контровой свет",
                "мягкий свет",
                "жесткий свет",
                "жёсткий свет",
            ),
            "style": (
                "anime style",
                "photorealistic",
                "cinematic",
                "аниме",
                "фотореализм",
                "кинематографический",
            ),
        }

        for field, phrases in (
            phrase_maps.items()
        ):
            for phrase in phrases:
                normalized_phrase = (
                    phrase.replace("ё", "е")
                )

                if normalized_phrase in folded:
                    assign(
                        field,
                        phrase,
                    )
                    break

        age_match = re.search(
            (
                r"(?i)\b(?:возраст\s*"
                r"[:=-]?\s*)?"
                r"(\d{1,3}\s*"
                r"(?:лет|года|год|"
                r"years? old))\b"
            ),
            request,
        )

        if age_match:
            assign(
                "age",
                age_match.group(1),
            )

        count_match = re.search(
            (
                r"(?i)\b"
                r"(один|одна|два|две|"
                r"три|1|2|3)\s+"
                r"(?:персонаж(?:а|ей)?|"
                r"человек(?:а)?)\b"
            ),
            request,
        )

        if count_match:
            assign(
                "subject_count",
                count_match.group(1),
            )

        weather_match = re.search(
            (
                r"(?i)\b("
                r"ночью\s+под\s+дожд[её]м|"
                r"под\s+дожд[её]м|"
                r"ночью)\b"
            ),
            request,
        )

        if weather_match:
            assign(
                "background",
                weather_match.group(1),
            )

        subject_source = re.sub(
            (
                r"(?i)^покажи\s+готовый\s+"
                r"(?:blueprint|блюпринт)"
                r"\s+и\s+промпт[^:]*:\s*"
            ),
            "",
            request,
        )

        subject_source = re.sub(
            (
                r"(?i)^(?:сгенерируй|"
                r"генерируй|создай|нарисуй|"
                r"изобрази)\s+"
            ),
            "",
            subject_source,
        )

        first_segment = (
            subject_source
            .split(",", 1)[0]
            .strip()
        )

        first_segment = re.sub(
            (
                r"(?i)\b(?:"
                r"ночью\s+под\s+дожд[её]м|"
                r"под\s+дожд[её]м|"
                r"ночью)\b"
            ),
            "",
            first_segment,
        ).strip(" ,.;:-")

        first_segment = re.sub(
            (
                r"(?i)\b(?:средний план|"
                r"по пояс|крупный план|"
                r"полный рост|"
                r"низкий ракурс|"
                r"высокий ракурс)\b"
            ),
            "",
            first_segment,
        ).strip(" ,.;:-")

        if (
            first_segment
            and len(first_segment) <= 160
        ):
            assign(
                "subject",
                first_segment,
            )

        return result

    def _apply_technical_rules(
        self,
        values: dict[str, str],
        rules: Iterable[
            Mapping[str, Any] | Any
        ],
    ) -> tuple[
        tuple[str, ...],
        str,
    ]:
        selected_ids: list[str] = []
        negative_parts: list[str] = []
        per_category: dict[str, int] = {}

        for raw_rule in rules:
            if len(selected_ids) >= 18:
                break

            rule = self._rule_mapping(
                raw_rule
            )

            category = str(
                rule.get(
                    "category",
                    "",
                )
            ).strip().casefold()

            if (
                category
                not in TECHNICAL_CATEGORY_FIELDS
            ):
                continue

            if (
                per_category.get(
                    category,
                    0,
                )
                >= 2
            ):
                continue

            value = self._rule_value(
                rule,
                category,
            )

            if not value:
                continue

            # YUMIKO_BLUEPRINT_B3_1_LEGACY_FILTER
            if self._is_legacy_memory_wrapper(value):
                continue

            if category == "technical_negative":
                negative_parts.append(
                    value
                )

            else:
                field = (
                    self._resolve_technical_field(
                        rule,
                        category,
                        value,
                    )
                )

                if field is None:
                    continue

                if (
                    values.get(
                        field,
                        UNFILLED,
                    )
                    != UNFILLED
                ):
                    continue

                values[field] = (
                    self._strip_field_prefix(
                        value,
                        field,
                    )
                )

            per_category[category] = (
                per_category.get(
                    category,
                    0,
                )
                + 1
            )

            selected_ids.append(
                str(
                    rule.get(
                        "id",
                        len(selected_ids) + 1,
                    )
                )
            )

        return (
            tuple(selected_ids),
            self._join_parts(
                negative_parts
            ),
        )

    @staticmethod
    def _is_legacy_memory_wrapper(
        value: str,
    ) -> bool:
        clean = str(value or "").strip()

        return bool(
            re.match(
                (
                    r"(?i)^\s*(?:memory|память)"
                    r"\s+\d+\s*:"
                ),
                clean,
            )
        )

    @staticmethod
    def _rule_mapping(
        rule: Mapping[str, Any] | Any,
    ) -> dict[str, Any]:
        if isinstance(
            rule,
            Mapping,
        ):
            return dict(rule)

        result: dict[str, Any] = {}

        for name in (
            "id",
            "category",
            "field",
            "value",
            "positive",
            "negative",
            "notes",
        ):
            if hasattr(
                rule,
                name,
            ):
                result[name] = getattr(
                    rule,
                    name,
                )

        return result

    @staticmethod
    def _rule_value(
        rule: Mapping[str, Any],
        category: str,
    ) -> str:
        keys = (
            (
                "negative",
                "value",
                "notes",
                "positive",
            )
            if category
            == "technical_negative"
            else (
                "value",
                "positive",
                "notes",
            )
        )

        for key in keys:
            raw = rule.get(key)

            if raw is None:
                continue

            clean = " ".join(
                str(raw).split()
            ).strip()

            if clean:
                return clean

        return ""

    @staticmethod
    def _resolve_technical_field(
        rule: Mapping[str, Any],
        category: str,
        value: str,
    ) -> str | None:
        allowed = (
            TECHNICAL_CATEGORY_FIELDS[
                category
            ]
        )

        raw_field = " ".join(
            str(
                rule.get(
                    "field",
                    "",
                )
            ).split()
        ).strip()

        if raw_field in allowed:
            return raw_field

        if len(allowed) == 1:
            return allowed[0]

        prefix = re.match(
            (
                r"^([a-z_]+)"
                r"\s*[:=]\s*"
            ),
            value,
            flags=re.IGNORECASE,
        )

        if (
            prefix
            and prefix.group(1) in allowed
        ):
            return prefix.group(1)

        return None

    @staticmethod
    def _strip_field_prefix(
        value: str,
        field: str,
    ) -> str:
        return re.sub(
            (
                rf"(?i)^\s*"
                rf"{re.escape(field)}"
                rf"\s*[:=]\s*"
            ),
            "",
            value,
        ).strip()

    def _consistency_pass(
        self,
        values: Mapping[str, str],
    ) -> dict[str, str]:
        result = dict(values)

        framing = str(
            result.get(
                "framing",
                UNFILLED,
            )
        ).casefold()

        partial = any(
            marker in framing
            for marker
            in PARTIAL_FRAMING_MARKERS
        )

        medium = any(
            marker in framing
            for marker
            in MEDIUM_FRAMING_MARKERS
        )

        if partial:
            for field in (
                "appearance",
                "pose",
                "clothing",
                "objects",
                "image_format",
            ):
                current = str(
                    result.get(
                        field,
                        UNFILLED,
                    )
                )

                if current == UNFILLED:
                    continue

                cleaned = self._remove_patterns(
                    current,
                    LOWER_BODY_PATTERNS,
                )

                result[field] = (
                    cleaned or UNFILLED
                )

        if medium:
            current = str(
                result.get(
                    "distance_and_zoom",
                    UNFILLED,
                )
            )

            if current != UNFILLED:
                cleaned = self._remove_patterns(
                    current,
                    ZOOMED_OUT_PATTERNS,
                )

                result[
                    "distance_and_zoom"
                ] = (
                    cleaned or UNFILLED
                )

        return result

    def _build_positive_prompt(
        self,
        values: Mapping[str, str],
    ) -> str:
        parts: list[str] = []

        for field in PROMPT_POSITION_ORDER:
            if field == "task":
                continue

            value = str(
                values.get(
                    field,
                    UNFILLED,
                )
            ).strip()

            if (
                not value
                or value == UNFILLED
            ):
                continue

            translated = (
                self._translate_known(
                    value
                )
            )

            if translated:
                parts.append(
                    translated
                )

        return self._join_parts(parts)

    @staticmethod
    def _translate_known(
        value: str,
    ) -> str:
        translated = str(value)

        for source, target in sorted(
            TRANSLATIONS,
            key=lambda item: len(
                item[0]
            ),
            reverse=True,
        ):
            translated = re.sub(
                re.escape(source),
                target,
                translated,
                flags=re.IGNORECASE,
            )

        return " ".join(
            translated.split()
        ).strip(" ,")

    @staticmethod
    def _remove_patterns(
        value: str,
        patterns: Iterable[str],
    ) -> str:
        result = str(value)

        for pattern in patterns:
            result = re.sub(
                pattern,
                "",
                result,
                flags=re.IGNORECASE,
            )

        result = re.sub(
            r"\s*,\s*,+",
            ", ",
            result,
        )

        result = re.sub(
            r"\s{2,}",
            " ",
            result,
        )

        return result.strip(" ,;:-")

    @staticmethod
    def _join_parts(
        parts: Iterable[str],
    ) -> str:
        result: list[str] = []
        seen: set[str] = set()

        for part in parts:
            clean = " ".join(
                str(part or "").split()
            ).strip(" ,")

            key = clean.casefold()

            if (
                clean
                and key not in seen
            ):
                seen.add(key)
                result.append(clean)

        return ", ".join(result)

    @staticmethod
    def _clean_list_text(
        value: str,
    ) -> str:
        parts = (
            " ".join(part.split())
            .strip(" ,;:-")
            for part in re.split(
                r"[,;\n]+",
                str(value or ""),
            )
        )

        return PromptBlueprintService._join_parts(
            part
            for part in parts
            if part
        )

from __future__ import annotations

import copy
import json
import mimetypes
import random
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from threading import Event
from typing import Any, Callable

from app.config import AppConfig
from app.paths import DATA_DIR, MEDIA_OUTPUT_DIR
from services.brain_store import BrainStore
from services.comfy_progress_monitor import ComfyProgressMonitor
from services.comfyui_client import ComfyUIClient
from services.media_profile_store import MediaProfile, MediaProfileStore
from services.ollama_client import OllamaClient
from services.prompt_integrity_guard_service import PromptIntegrityGuardService
from services.prompt_knowledge_service import PromptKnowledgeService
from services.visual_prompt_knowledge_service import VisualPromptKnowledgeService
from services.prompt_blueprint_service import PromptBlueprintService
from services.strict_prompt_brain_service import StrictPromptBrainService
from services.yumiko_prompt_writer_service import YumikoPromptWriterService
from services.prompt_blueprint_service import (
    BlueprintResult,
    PROMPT_POSITION_ORDER,
    UNFILLED,
)
from services.vram_release_service import VramReleaseService
from services.video_audio_payload_service import (
    DEFAULT_AUDIO_PROMPT,
    apply_audio_prompt_to_workflow_payload,
)
from services.comfy_payload_guard import sanitize_comfy_prompt_payload


Progress = Callable[[object], None]


@dataclass(frozen=True)
class PreparedPrompt:
    original: str
    positive: str
    negative: str
    kind: str
    brain_context: str = ""
    brain_titles: tuple[str, ...] = ()
    knowledge_context: str = ""
    knowledge_ids: tuple[str, ...] = ()
    blueprint_ru: str = ""
    blueprint_values: dict[str, str] = field(default_factory=dict)
    blueprint_preview: str = ""
    preview_only: bool = False
    blueprint_rule_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class GeneratedMedia:
    path: str
    kind: str
    variant: int
    seed: int
    prompt_id: str
    mime_type: str


def _apply_sampler_steps_to_workflow_payload(
    workflow: dict[str, Any],
    steps: int,
) -> int:
    applied = 0
    clean_steps = max(1, int(steps))
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict) or "steps" not in inputs:
            continue
        class_type = str(node.get("class_type") or "")
        if class_type in {"KSampler", "KSamplerAdvanced"}:
            if inputs.get("steps") != clean_steps:
                inputs["steps"] = clean_steps
            applied += 1
    return applied


class MediaGenerationService:
    def __init__(
        self,
        config: AppConfig,
        profile_store: MediaProfileStore,
        brain_store: BrainStore | None = None,
        comfy_client: ComfyUIClient | None = None,
        ollama_client: OllamaClient | None = None,
    ) -> None:
        self.config = config
        self.profile_store = profile_store
        self.brain_store = brain_store or BrainStore()
        self.prompt_knowledge = PromptKnowledgeService()
        self.visual_prompt_knowledge = VisualPromptKnowledgeService()
        self.prompt_writer = YumikoPromptWriterService()
        self.prompt_integrity_guard = PromptIntegrityGuardService()
        self.strict_prompt_brain = StrictPromptBrainService(self.brain_store)
        self.comfy = comfy_client or ComfyUIClient(
            str(config.get("comfyui_url", "http://127.0.0.1:8188")),
            timeout=int(config.get("comfyui_timeout_seconds", 180)),
        )
        self.ollama = ollama_client or OllamaClient(
            str(config.get("ollama_url")),
            timeout=240,
        )
        self.vram_release = VramReleaseService(
            self._ollama_urls(),
            timeout=2.5,
        )
        self._active_prompt_id = ""

    def refresh_clients(self) -> None:
        self.comfy = ComfyUIClient(
            str(self.config.get("comfyui_url", "http://127.0.0.1:8188")),
            timeout=int(self.config.get("comfyui_timeout_seconds", 180)),
        )
        self.ollama = OllamaClient(
            str(self.config.get("ollama_url")),
            timeout=240,
        )
        self.vram_release = VramReleaseService(
            self._ollama_urls(),
            timeout=2.5,
        )

    def _selected_model(self) -> str:
        model = str(
            self.config.get("selected_model", "")
        ).strip()
        if not model:
            raise RuntimeError(
                "Модель для подготовки промптов не выбрана. "
                "Выбери её в New Chat или Settings."
            )
        return model

    def cancel_queued(self) -> None:
        prompt_id = str(
            self._active_prompt_id or ""
        ).strip()

        if prompt_id:
            self.comfy.delete_queued(
                prompt_id
            )

    def cancel_active(self) -> None:
        self.comfy.interrupt()
        self.cancel_queued()

    def _compile_preview_with_existing_writer(
        self,
        *,
        exact_prompt: str,
        context_bundle: dict[str, Any],
        base_blueprint: BlueprintResult,
        cancel_event: Event | None,
    ) -> BlueprintResult:
        # YUMIKO_BLUEPRINT_B3_4_EXISTING_WRITER
        topic = " ".join(
            str(
                context_bundle.get(
                    "blueprint_preview_topic",
                    "",
                )
                or exact_prompt
            ).split()
        ).strip()

        dialogue = str(
            context_bundle.get(
                "blueprint_preview_dialogue",
                "",
            )
        ).strip()

        writer_request = (
            "Напиши промпт для изображения "
            "по следующей сцене:\n\n"
            + topic
        )

        if dialogue:
            writer_request += (
                "\n\nПоследняя пара "
                "текущего диалога:\n"
                + dialogue
            )

        writer_context = (
            self.prompt_writer.build_context(
                writer_request,
                brain_store=self.brain_store,
            ).strip()
        )

        if not writer_context:
            raise RuntimeError(
                "Существующий YumikoPromptWriterService "
                "не собрал контекст промпта."
            )

        base_values = {
            field: str(
                base_blueprint.values.get(
                    field,
                    UNFILLED,
                )
            )
            for field in PROMPT_POSITION_ORDER
        }

        format_request = (
            "Собери Blueprint и промпты "
            "по переданной сцене.\n\n"
            "Верни только один JSON-объект "
            "без Markdown и пояснений.\n"
            "Верхние ключи JSON:\n"
            "blueprint\n"
            "positive_prompt\n"
            "negative_prompt\n\n"
            "blueprint должен содержать "
            "29 строковых полей:\n"
            + "\n".join(
                f"{index}. {field}"
                for index, field in enumerate(
                    PROMPT_POSITION_ORDER,
                    start=1,
                )
            )
            + "\n\n"
            "Значения Blueprint пиши "
            "по-русски. "
            "Positive и negative пиши "
            "по-английски. "
            "Используй последнюю тему и "
            "ответ из текущего диалога. "
            "Не меняй содержание сцены. "
            "Если конкретная позиция не "
            "определена, напиши ровно: "
            "не заполнено.\n\n"
            "TOPIC:\n"
            + topic
            + "\n\nDIALOGUE:\n"
            + (
                dialogue
                if dialogue
                else "не заполнено"
            )
            + "\n\nBASE BLUEPRINT:\n"
            + json.dumps(
                base_values,
                ensure_ascii=False,
                indent=2,
            )
        )

        raw_response = self.ollama.chat(
            self._selected_model(),
            [
                {
                    "role": "system",
                    "content": writer_context,
                },
                {
                    "role": "user",
                    "content": format_request,
                },
            ],
            temperature=0.2,
            cancel_event=cancel_event,
        )

        log_path = (
            DATA_DIR
            / "logs"
            / "last_blueprint_b3_4_writer.json"
        )

        log_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        log_path.write_text(
            json.dumps(
                {
                    "topic": topic,
                    "dialogue": dialogue,
                    "raw_response": raw_response,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        clean = str(
            raw_response or ""
        ).strip()

        if clean.startswith("```"):
            first_newline = clean.find("\n")

            if first_newline >= 0:
                clean = clean[
                    first_newline + 1:
                ]

            if clean.rstrip().endswith("```"):
                clean = clean.rstrip()[:-3]

            clean = clean.strip()

        json_start = clean.find("{")
        json_end = clean.rfind("}")

        if (
            json_start < 0
            or json_end < json_start
        ):
            raise RuntimeError(
                "Юмико не вернула JSON Blueprint. "
                "Сырой ответ сохранён:\n"
                + str(log_path)
            )

        try:
            payload = json.loads(
                clean[
                    json_start:
                    json_end + 1
                ]
            )

        except json.JSONDecodeError as error:
            raise RuntimeError(
                "Не удалось разобрать JSON Blueprint. "
                "Сырой ответ сохранён:\n"
                + str(log_path)
            ) from error

        raw_values = payload.get(
            "blueprint",
            {},
        )

        if not isinstance(
            raw_values,
            dict,
        ):
            raw_values = {}

        values: dict[str, str] = {}

        for field in PROMPT_POSITION_ORDER:
            value = " ".join(
                str(
                    raw_values.get(
                        field,
                        UNFILLED,
                    )
                ).split()
            ).strip()

            values[field] = (
                value
                if value
                else UNFILLED
            )

        if (
            values["task"]
            == UNFILLED
        ):
            values["task"] = str(
                base_blueprint.values.get(
                    "task",
                    UNFILLED,
                )
            )

        values = (
            PromptBlueprintService()
            ._consistency_pass(values)
        )

        positive = str(
            payload.get(
                "positive_prompt",
                "",
            )
        ).strip()

        negative = str(
            payload.get(
                "negative_prompt",
                "",
            )
        ).strip()

        if not positive:
            raise RuntimeError(
                "Юмико вернула пустой positive prompt. "
                "Сырой ответ сохранён:\n"
                + str(log_path)
            )

        return BlueprintResult(
            values={
                field: values.get(
                    field,
                    UNFILLED,
                )
                for field
                in PROMPT_POSITION_ORDER
            },
            positive_prompt=positive,
            negative_prompt=negative,
            preview_only=(
                base_blueprint.preview_only
            ),
            selected_technical_rule_ids=(
                base_blueprint
                .selected_technical_rule_ids
            ),
        )

    def _apply_visual_prompt_memory(
        self,
        *,
        request: str,
        blueprint_service: PromptBlueprintService,
        blueprint: BlueprintResult,
    ) -> BlueprintResult:
        # YUMIKO_VISUAL_MEMORY_BLUEPRINT_V1
        selected = (
            self.visual_prompt_knowledge
            .select_for_request(
                request,
                max_total=8,
                max_per_field=2,
            )
        )

        if not selected:
            return blueprint

        values = {
            field: str(
                blueprint.values.get(
                    field,
                    UNFILLED,
                )
            ).strip()
            or UNFILLED
            for field in PROMPT_POSITION_ORDER
        }

        originally_filled = {
            field
            for field, value in values.items()
            if value not in {
                "",
                UNFILLED,
            }
        }

        field_counts: dict[str, int] = {}

        positive_additions: list[str] = []
        negative_additions: list[str] = []

        selected_ids = list(
            blueprint.selected_technical_rule_ids
        )

        negative_is_explicit = bool(
            str(
                blueprint.negative_prompt
                or ""
            ).strip()
        )

        def append_unique(
            target: list[str],
            value: str,
        ) -> None:
            clean = " ".join(
                str(value or "").split()
            ).strip()

            if not clean:
                return

            folded = clean.casefold()

            if any(
                existing.casefold() == folded
                for existing in target
            ):
                return

            target.append(clean)

        def join_unique(
            *parts: str,
        ) -> str:
            result: list[str] = []

            for part in parts:
                clean = " ".join(
                    str(part or "").split()
                ).strip()

                if not clean:
                    continue

                folded = clean.casefold()

                if any(
                    existing.casefold() == folded
                    for existing in result
                ):
                    continue

                result.append(clean)

            return ", ".join(result)

        for rule in selected:
            rule_text = " ".join(
                str(
                    getattr(
                        rule,
                        "rule_text",
                        "",
                    )
                ).split()
            ).strip()

            if not rule_text:
                continue

            applied_positive = False
            applied_negative = False

            rule_fields = tuple(
                str(field)
                for field in getattr(
                    rule,
                    "blueprint_fields",
                    (),
                )
            )

            for field in rule_fields:
                if field == "negative_prompt":
                    if negative_is_explicit:
                        continue

                    normalized_rule = (
                        rule_text
                        .casefold()
                        .replace("ё", "е")
                    )

                    negative_markers = (
                        " без ",
                        "не ",
                        "избег",
                        "исключ",
                        "артефакт",
                        "пластик",
                        "plastic",
                        "avoid",
                        "without",
                        " no ",
                    )

                    padded = (
                        " "
                        + normalized_rule
                        + " "
                    )

                    if any(
                        marker in padded
                        for marker
                        in negative_markers
                    ):
                        append_unique(
                            negative_additions,
                            rule_text,
                        )

                        applied_negative = True

                    continue

                if field not in PROMPT_POSITION_ORDER:
                    continue

                if field in originally_filled:
                    continue

                count = field_counts.get(
                    field,
                    0,
                )

                if count >= 2:
                    continue

                current = values.get(
                    field,
                    UNFILLED,
                )

                if current in {
                    "",
                    UNFILLED,
                }:
                    values[field] = rule_text

                elif (
                    rule_text.casefold()
                    not in current.casefold()
                ):
                    values[field] = (
                        current
                        + "; "
                        + rule_text
                    )

                else:
                    continue

                field_counts[field] = (
                    count + 1
                )

                applied_positive = True

            if applied_positive:
                append_unique(
                    positive_additions,
                    rule_text,
                )

            if (
                applied_positive
                or applied_negative
            ):
                visual_id = (
                    "visual:"
                    + str(
                        getattr(
                            rule,
                            "id",
                            "",
                        )
                    )
                )

                if (
                    visual_id != "visual:"
                    and visual_id
                    not in selected_ids
                ):
                    selected_ids.append(
                        visual_id
                    )

        if (
            not positive_additions
            and not negative_additions
        ):
            return blueprint

        values = (
            blueprint_service
            ._consistency_pass(values)
        )

        positive = join_unique(
            blueprint.positive_prompt,
            *positive_additions,
        )

        negative = join_unique(
            blueprint.negative_prompt,
            *negative_additions,
        )

        return BlueprintResult(
            values={
                field: values.get(
                    field,
                    UNFILLED,
                )
                for field
                in PROMPT_POSITION_ORDER
            },
            positive_prompt=positive,
            negative_prompt=negative,
            preview_only=blueprint.preview_only,
            selected_technical_rule_ids=tuple(
                selected_ids
            ),
        )

    def prepare_prompt(
        self,
        prompt: str,
        kind: str,
        negative: str = "",
        style_hint: str = "",
        cancel_event: Event | None = None,
        context_bundle: dict[str, Any] | None = None,
    ) -> PreparedPrompt:
        # YUMIKO_BLUEPRINT_B2_FIXED
        exact_prompt = str(
            prompt or ""
        ).strip()

        if not exact_prompt:
            raise ValueError(
                "Промпт не может быть пустым."
            )

        if kind not in {
            "image",
            "video",
        }:
            raise ValueError(
                "Неизвестный тип генерации."
            )

        if (
            cancel_event is not None
            and cancel_event.is_set()
        ):
            raise RuntimeError(
                "Остановлено пользователем."
            )

        if kind == "video":
            return PreparedPrompt(
                original=exact_prompt,
                positive=exact_prompt,
                negative=str(
                    negative or ""
                ).strip(),
                kind=kind,
                brain_context="",
                brain_titles=(),
                knowledge_context="",
                knowledge_ids=(),
            )

        bundle = (
            dict(context_bundle)
            if isinstance(
                context_bundle,
                dict,
            )
            else {}
        )

        brain_context = ""
        brain_titles: tuple[str, ...] = ()
        if bundle.get("use_brain") is not False:
            brain_query = self._build_brain_query(
                exact_prompt,
                kind,
                style_hint,
                bundle,
            )
            brain_entries = self.brain_store.relevant(
                brain_query,
                limit=int(self.config.get("brain_context_limit", 6)),
            )
            brain_titles = tuple(entry.title for entry in brain_entries)
            brain_context = self.brain_store.as_context(
                brain_query,
                limit=int(self.config.get("brain_context_limit", 6)),
                max_chars=int(self.config.get("brain_context_chars", 5000)),
            )

        mandatory_details: list[str] = []
        raw_required = bundle.get("required_details")
        if isinstance(raw_required, (list, tuple)):
            for item in raw_required:
                clean = " ".join(str(item or "").split()).strip()
                if clean and clean not in mandatory_details:
                    mandatory_details.append(clean)

        prompt_for_blueprint = exact_prompt
        if mandatory_details:
            prompt_for_blueprint += (
                "\n\nОБЯЗАТЕЛЬНЫЕ ДЕТАЛИ, НЕ ПРОПУСКАТЬ: "
                + "; ".join(mandatory_details)
                + "\nПоследняя правка пользователя имеет высший приоритет."
            )
        if brain_context:
            prompt_for_blueprint += (
                "\n\nКонтекст Brain:\n"
                + brain_context
            )
            try:
                refined_prompt = self.ollama.chat(
                    self._selected_model(),
                    [
                        {
                            "role": "system",
                            "content": (
                                "Ты помогаешь Юмико собрать точный visual prompt. "
                                "Учитывай контекст Brain, но не добавляй лишние "
                                "сцены, правила или ограничения."
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                "Исходный запрос:\n"
                                + exact_prompt
                                + "\n\nКонтекст Brain:\n"
                                + brain_context
                            ),
                        },
                    ],
                    temperature=0.2,
                    cancel_event=cancel_event,
                ).strip()
            except Exception:
                refined_prompt = ""

            if refined_prompt:
                prompt_for_blueprint += (
                    "\n\nУточнение Юмико по Brain:\n"
                    + refined_prompt
                )

        selected_profile = bundle.get(
            "selected_profile"
        )

        profile_explicit = (
            bundle.get("profile_explicit")
            is True
            and isinstance(
                selected_profile,
                dict,
            )
        )

        selection = (
            self.prompt_knowledge
            .select_for_request(
                prompt_for_blueprint,
                max_per_category=2,
                max_total=18,
            )
        )

        blueprint_service = (
            PromptBlueprintService()
        )

        blueprint = blueprint_service.build(
            prompt_for_blueprint,
            selected_profile=(
                selected_profile
                if profile_explicit
                else None
            ),
            profile_explicit=(
                profile_explicit
            ),
            technical_rules=(
                selection.entries
            ),
            negative_prompt=str(
                negative or ""
            ).strip(),
        )

        blueprint = self._apply_visual_prompt_memory(
            request=prompt_for_blueprint,
            blueprint_service=blueprint_service,
            blueprint=blueprint,
        )


        if (
            bundle.get(
                "blueprint_preview_command"
            )
            is True
        ):
            blueprint = (
                self
                ._compile_preview_with_existing_writer(
                    exact_prompt=exact_prompt,
                    context_bundle=bundle,
                    base_blueprint=blueprint,
                    cancel_event=cancel_event,
                )
            )


        # YUMIKO_BLUEPRINT_B3_1_NEGATIVE_DISPLAY
        display_negative = (
            blueprint.negative_prompt
            or "не заполнено"
        )

        preview_text = (
            "BLUEPRINT (29 ПОЗИЦИЙ)\n"
            + blueprint.blueprint_ru()
            + "\n\nPOSITIVE PROMPT\n"
            + blueprint.positive_prompt
            + "\n\nNEGATIVE PROMPT\n"
            + display_negative
        )

        return PreparedPrompt(
            original=exact_prompt,
            positive=(
                blueprint.positive_prompt
            ),
            negative=(
                blueprint.negative_prompt
            ),
            kind=kind,
            brain_context=brain_context,
            brain_titles=brain_titles,
            knowledge_context="",
            knowledge_ids=(
                blueprint
                .selected_technical_rule_ids
            ),
            blueprint_ru=(
                blueprint.blueprint_ru()
            ),
            blueprint_values=dict(
                blueprint.values
            ),
            blueprint_preview=preview_text,
            preview_only=(
                blueprint.preview_only
            ),
            blueprint_rule_ids=(
                blueprint
                .selected_technical_rule_ids
            ),
        )


    @staticmethod
    def _build_brain_query(
        prompt: str,
        kind: str,
        style_hint: str,
        context_bundle: dict[str, Any] | None,
    ) -> str:
        parts = [
            prompt.strip(),
            style_hint.strip(),
            kind,
        ]
        if isinstance(context_bundle, dict):
            for key in (
                "subject",
                "base_request",
                "merged_prompt",
                "summary",
            ):
                value = str(context_bundle.get(key, "")).strip()
                if value:
                    parts.append(value)
            for key in (
                "required_details",
                "correction_labels",
                "style_hints",
                "scene_hints",
                "raw_corrections",
            ):
                value = context_bundle.get(key)
                if isinstance(value, (list, tuple)):
                    parts.extend(str(item).strip() for item in value if str(item).strip())
        parts.append(f"{kind} prompt")
        return " | ".join(part for part in parts if part)

    @staticmethod
    def _build_guard_source(
        prompt: str,
        kind: str,
        style_hint: str,
        context_bundle: dict[str, Any] | None,
    ) -> str:
        parts = [prompt.strip(), style_hint.strip(), kind]
        if isinstance(context_bundle, dict):
            for key in (
                "subject",
                "base_request",
                "direct_prompt",
                "merged_prompt",
            ):
                value = str(context_bundle.get(key, "")).strip()
                if value:
                    parts.append(value)
            for key in (
                "required_details",
                "correction_labels",
                "style_hints",
                "scene_hints",
                "raw_corrections",
            ):
                value = context_bundle.get(key)
                if isinstance(value, (list, tuple)):
                    parts.extend(
                        str(item).strip()
                        for item in value
                        if str(item).strip()
                    )
        return " | ".join(part for part in parts if part)


    # --- YUMIKO_PROMPT_CLEAN_AR_V4 START ---
    @staticmethod
    def _yumiko_snap_dimension_v4(
        value: float,
    ) -> int:
        snapped = int(
            round(
                float(value) / 64.0,
            ) * 64
        )
        return max(
            64,
            min(
                4096,
                snapped,
            ),
        )

    @staticmethod
    def _yumiko_dedupe_prompt_blocks_v4(
        value: object,
    ) -> str:
        text_value = str(value or "").replace(
            "\r\n",
            "\n",
        ).replace(
            "\r",
            "\n",
        ).strip()

        if not text_value:
            return ""

        blocks: list[str] = []

        for block in text_value.split("\n"):
            compact = " ".join(
                block.split()
            ).strip()

            if compact:
                blocks.append(compact)

        output: list[str] = []
        seen: set[str] = set()

        for block in blocks:
            key = block.casefold()

            if key in seen:
                continue

            seen.add(key)
            output.append(block)

        return "\n".join(output).strip()

    def _yumiko_clean_prompt_and_size_v4(
        self,
        positive: object,
        negative: object,
        width: int,
        height: int,
    ) -> tuple[str, str, int, int]:
        clean_positive = self._yumiko_dedupe_prompt_blocks_v4(
            positive,
        )
        clean_negative = self._yumiko_dedupe_prompt_blocks_v4(
            negative,
        )

        ar_match = re.search(
            r"(?:^|\s)--ar\s+([0-9]+(?:\.[0-9]+)?)\s*:\s*([0-9]+(?:\.[0-9]+)?)",
            clean_positive,
        )

        clean_positive = re.sub(
            r"(?:^|\s)--ar\s+[0-9]+(?:\.[0-9]+)?\s*:\s*[0-9]+(?:\.[0-9]+)?",
            "",
            clean_positive,
        ).strip()

        final_width = max(
            64,
            int(width),
        )
        final_height = max(
            64,
            int(height),
        )

        if ar_match:
            ratio_width = float(
                ar_match.group(1),
            )
            ratio_height = float(
                ar_match.group(2),
            )

            if ratio_width > 0 and ratio_height > 0:
                area = max(
                    64 * 64,
                    int(width) * int(height),
                )

                target_width = (
                    area * ratio_width / ratio_height
                ) ** 0.5
                target_height = (
                    target_width * ratio_height / ratio_width
                )

                final_width = self._yumiko_snap_dimension_v4(
                    target_width,
                )
                final_height = self._yumiko_snap_dimension_v4(
                    target_height,
                )

        return (
            clean_positive,
            clean_negative,
            final_width,
            final_height,
        )
    # --- YUMIKO_PROMPT_CLEAN_AR_V4 END ---

    def generate(
        self,
        profile_id: str,
        prepared: PreparedPrompt,
        variants: int,
        width: int,
        height: int,
        steps: int,
        seed: int,
        frames: int,
        fps: int,
        reference_path: str = "",
        cancel_event: Event | None = None,
        progress: Progress | None = None,
        sound_mode: str = "silent",
        audio_prompt: str = DEFAULT_AUDIO_PROMPT,
        audio_steps: int = 25,
        audio_cfg: float = 4.0,
        audio_seed: int | None = None,
    ) -> list[GeneratedMedia]:
        # YUMIKO_BLUEPRINT_B2_COMFY_GUARD
        if prepared.preview_only:
            raise RuntimeError(
                "Режим предпросмотра: "
                "ComfyUI не запускается."
            )

        profile = self.profile_store.get(
            profile_id
        )

        if profile is None:
            raise KeyError(
                "Профиль workflow не найден."
            )

        if profile.kind != prepared.kind:
            raise ValueError(
                "Тип профиля не совпадает "
                "с генерацией."
            )

        active_cancel = (
            cancel_event
            or Event()
        )
        requested_variants = max(
            1,
            min(
                20,
                int(variants),
            ),
        )
        use_single_batch = (
            prepared.kind == "image"
            and bool(
                profile.bindings.get(
                    "batch_size",
                    [],
                )
            )
        )
        safe_variants = (
            1
            if use_single_batch
            else requested_variants
        )
        batch_size = (
            requested_variants
            if use_single_batch
            else 1
        )

        def emit(
            message: str,
            percent: int | None = None,
            variant: int | None = None,
        ) -> None:
            if progress is None:
                return

            payload: dict[str, Any] = {
                "message": str(message)
            }

            if percent is not None:
                payload["percent"] = int(
                    percent
                )

            if variant is not None:
                payload["variant"] = int(
                    variant
                )
                payload["variants"] = (
                    safe_variants
                )

            progress(payload)

        if bool(
            self.config.get(
                "media_unload_ollama_"
                "before_generation",
                True,
            )
        ):
            emit(
                "Освобождаю VRAM: "
                "выгружаю активные "
                "Ollama-модели…",
                1,
            )

            release = (
                self.vram_release
                .release_all(
                    wait_seconds=float(
                        self.config.get(
                            "media_vram_release_"
                            "wait_seconds",
                            2.0,
                        )
                    )
                )
            )

            if release.models_unloaded > 0:
                emit(
                    "VRAM освобождена: "
                    f"выгружено моделей "
                    f"{release.models_unloaded}. "
                    "Подготавливаю ComfyUI…",
                    3,
                )
            else:
                emit(
                    "Активных Ollama-моделей "
                    "в VRAM не найдено. "
                    "Подготавливаю ComfyUI…",
                    3,
                )

        base_workflow = (
            self.profile_store
            .load_workflow(profile_id)
        )

        clean_positive, clean_negative, final_width, final_height = self._yumiko_clean_prompt_and_size_v4(
            prepared.positive,
            prepared.negative,
            int(width),
            int(height),
        )

        # --- YUMIKO_KEEP_UI_SIZE_CLEAN_TEXT_V5 START ---
        # Keep the size chosen in the UI.
        # The helper above still removes prompt duplicates and strips --ar from CLIP text,
        # but width/height must not be changed from prompt text.
        final_width = max(
            64,
            int(width),
        )
        final_height = max(
            64,
            int(height),
        )
        # --- YUMIKO_KEEP_UI_SIZE_CLEAN_TEXT_V5 END ---

        remote_reference = ""
        clean_reference = str(
            reference_path or ""
        ).strip()

        if clean_reference:
            if not profile.bindings.get(
                "reference_image",
                [],
            ):
                raise ValueError(
                    "Выбран референс, но "
                    "workflow не содержит "
                    "привязку reference_image. "
                    "Открой «Привязки» и "
                    "проверь LoadImage."
                )

            reference_file = Path(
                clean_reference
            )

            if not reference_file.is_file():
                raise FileNotFoundError(
                    "Файл референса не найден: "
                    f"{reference_file}"
                )

            emit(
                "Загружаю референс "
                "в ComfyUI…",
                4,
            )

            remote_reference = (
                self.comfy.upload_image(
                    reference_file
                )
            )

            emit(
                "Референс загружен: "
                f"{remote_reference}",
                6,
            )

        job_dir = (
            MEDIA_OUTPUT_DIR
            / datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )
        )
        job_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        generated: list[
            GeneratedMedia
        ] = []

        try:
            for index in range(
                1,
                safe_variants + 1,
            ):
                if active_cancel.is_set():
                    self.cancel_active()

                    raise RuntimeError(
                        "Генерация остановлена "
                        "пользователем."
                    )

                variant_seed = (
                    int(seed) + index - 1
                    if int(seed) >= 0
                    else (
                        random.SystemRandom()
                        .randint(
                            0,
                            2**63 - 1,
                        )
                    )
                )

                workflow = copy.deepcopy(
                    base_workflow
                )

                values: dict[
                    str,
                    Any,
                ] = {
                    "positive": clean_positive,
                    "negative": clean_negative,
                    "seed": variant_seed,
                    "width": final_width,
                    "height": final_height,
                    "steps": max(
                        1,
                        int(steps),
                    ),
                    "frames": max(
                        1,
                        int(frames),
                    ),
                    "fps": max(
                        1,
                        int(fps),
                    ),
                    "batch_size": max(
                        1,
                        int(batch_size),
                    ),
                }

                # Референс не трогаем,
                # если пользователь его
                # не выбрал.
                if remote_reference:
                    values[
                        "reference_image"
                    ] = remote_reference

                apply_bindings(
                    workflow,
                    profile,
                    **values,
                )
                if prepared.kind == "video":
                    audio_duration = (
                        values["frames"]
                        / float(values["fps"])
                        if values["fps"]
                        else None
                    )
                    workflow, audio_meta = apply_audio_prompt_to_workflow_payload(
                        workflow,
                        sound_mode,
                        audio_prompt,
                        audio_steps,
                        audio_cfg,
                        (
                            audio_seed
                            if audio_seed is not None
                            else variant_seed
                        ),
                        duration=audio_duration,
                    )
                    values["audio"] = audio_meta
                    if audio_meta.get("message"):
                        emit(
                            str(audio_meta["message"]),
                            7,
                            index,
                        )
                sampler_steps_applied = _apply_sampler_steps_to_workflow_payload(
                    workflow,
                    values["steps"],
                )
                if sampler_steps_applied <= 0:
                    emit(
                        "Sampler steps were not applied: "
                        "no compatible sampler node found.",
                        7,
                        index,
                    )

                if (
                    prepared.kind == "image"
                    and self.config.get("media_raw_prompt_mode", False)
                    and self.config.get("media_animagine_literal_tags", True)
                ):
                    self._force_animagine_literal_clip_texts(
                        workflow=workflow,
                        positive_text=clean_positive,
                        negative_text=clean_negative,
                    )

                self._write_final_workflow_debug(
                    profile=profile,
                    prepared=prepared,
                    workflow=workflow,
                    values=values,
                    variant_index=index,
                    safe_variants=safe_variants,
                    seed=variant_seed,
                )

                emit(
                    f"Вариант {index}/"
                    f"{safe_variants}: "
                    "отправляю в ComfyUI…",
                    7,
                    index,
                )

                prompt_id = (
                    self.comfy
                    .queue_prompt(sanitize_comfy_prompt_payload(workflow))
                )
                self._active_prompt_id = (
                    prompt_id
                )

                def real_progress(
                    percent: int,
                    message: str,
                    current_variant: int = index,
                ) -> None:
                    if percent < 0:
                        overall = None
                    else:
                        fraction = (
                            max(
                                0,
                                min(
                                    100,
                                    percent,
                                ),
                            )
                            / 100
                        )

                        overall = int(
                            round(
                                (
                                    (
                                        current_variant
                                        - 1
                                    )
                                    + fraction
                                )
                                / safe_variants
                                * 100
                            )
                        )

                    emit(
                        f"Вариант "
                        f"{current_variant}/"
                        f"{safe_variants} · "
                        f"{message}",
                        overall,
                        current_variant,
                    )

                monitor = (
                    ComfyProgressMonitor(
                        self.comfy.base_url,
                        self.comfy.client_id,
                        prompt_id,
                        real_progress,
                        active_cancel,
                    )
                )
                monitor.start()

                try:
                    outputs = (
                        self.comfy
                        .wait_for_outputs(
                            prompt_id,
                            cancel_event=(
                                active_cancel
                            ),
                            timeout_seconds=(
                                7200
                                if (
                                    prepared.kind
                                    == "video"
                                )
                                else 3600
                            ),
                        )
                    )
                finally:
                    monitor.stop()
                    self._active_prompt_id = ""

                emit(
                    f"Вариант {index}/"
                    f"{safe_variants}: "
                    "скачиваю результат…",
                    97,
                    index,
                )

                for (
                    output_index,
                    output,
                ) in enumerate(
                    outputs,
                    start=1,
                ):
                    destination = (
                        job_dir
                        / (
                            f"{prepared.kind}_"
                            f"{index}_"
                            f"{output_index}_"
                            f"{variant_seed}"
                        )
                    )

                    path = (
                        self.comfy
                        .download_output(
                            output,
                            destination,
                        )
                    )

                    mime = (
                        mimetypes
                        .guess_type(
                            path.name
                        )[0]
                        or (
                            "video/mp4"
                            if (
                                output.media_type
                                == "video"
                            )
                            else "image/png"
                        )
                    )

                    generated.append(
                        GeneratedMedia(
                            path=str(path),
                            kind=prepared.kind,
                            variant=(
                                len(generated) + 1
                                if use_single_batch
                                else index
                            ),
                            seed=variant_seed,
                            prompt_id=prompt_id,
                            mime_type=mime,
                        )
                    )
        finally:
            self._active_prompt_id = ""

        if not generated:
            raise RuntimeError(
                "ComfyUI не вернул "
                "ни одного файла."
            )

        emit(
            "Готово. Получено файлов: "
            f"{len(generated)}",
            100,
        )

        return generated


    # --- YUMIKO_FORCE_ANIMAGINE_LITERAL_V2 START ---
    def _workflow_uses_animagine(
        self,
        workflow: dict[str, Any],
    ) -> bool:
        for node in workflow.values():
            if not isinstance(node, dict):
                continue

            if str(node.get("class_type", "")) != "CheckpointLoaderSimple":
                continue

            inputs = node.get("inputs", {})

            if not isinstance(inputs, dict):
                continue

            ckpt_name = str(inputs.get("ckpt_name", "")).casefold()

            if "animagine" in ckpt_name:
                return True

        return False

    def _force_animagine_literal_clip_texts(
        self,
        workflow: dict[str, Any],
        positive_text: str,
        negative_text: str,
    ) -> None:
        if not self._workflow_uses_animagine(workflow):
            return

        positive = str(positive_text or "").strip()
        negative = str(negative_text or "").strip()

        if not positive and not negative:
            return

        clip_nodes: list[tuple[str, dict[str, Any]]] = []

        for node_id, node in workflow.items():
            if not isinstance(node, dict):
                continue

            if str(node.get("class_type", "")) != "CLIPTextEncode":
                continue

            inputs = node.get("inputs")

            if not isinstance(inputs, dict):
                continue

            if "text" not in inputs:
                continue

            clip_nodes.append((str(node_id), node))

        if not clip_nodes:
            return

        positive_done = False
        negative_done = False

        for node_id, node in clip_nodes:
            inputs = node["inputs"]
            meta = node.get("_meta", {})
            title = (
                str(meta.get("title", "")).casefold()
                if isinstance(meta, dict)
                else ""
            )

            if "negative" in title:
                if negative:
                    inputs["text"] = negative
                    negative_done = True
                continue

            if "positive" in title:
                if positive:
                    inputs["text"] = positive
                    positive_done = True
                continue

        if positive and not positive_done:
            clip_nodes[0][1]["inputs"]["text"] = positive
            positive_done = True

        if negative and not negative_done and len(clip_nodes) >= 2:
            clip_nodes[-1][1]["inputs"]["text"] = negative
            negative_done = True
    # --- YUMIKO_FORCE_ANIMAGINE_LITERAL_V2 END ---

    # --- YUMIKO_DEBUG_WORKFLOW_SOURCE_V4 START ---
    @staticmethod
    def _debug_workflow_checkpoint_names(
        workflow: dict[str, Any],
    ) -> list[str]:
        names: list[str] = []

        for node in workflow.values():
            if not isinstance(node, dict):
                continue

            if str(node.get("class_type", "")) != "CheckpointLoaderSimple":
                continue

            inputs = node.get("inputs", {})

            if not isinstance(inputs, dict):
                continue

            ckpt_name = str(inputs.get("ckpt_name", "")).strip()

            if ckpt_name:
                names.append(ckpt_name)

        return names
    # --- YUMIKO_DEBUG_WORKFLOW_SOURCE_V4 END ---

    def _write_final_workflow_debug(
        self,
        *,
        profile: MediaProfile,
        prepared: PreparedPrompt,
        workflow: dict[str, dict[str, Any]],
        values: dict[str, Any],
        variant_index: int,
        safe_variants: int,
        seed: int,
    ) -> None:
        logs_dir = DATA_DIR / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)

        clip_text_nodes: list[dict[str, Any]] = []

        for node_id, node in workflow.items():
            if not isinstance(node, dict):
                continue

            class_type = str(
                node.get("class_type", "")
            )

            inputs = node.get("inputs")

            if not isinstance(inputs, dict):
                continue

            if class_type == "CLIPTextEncode":
                clip_text_nodes.append(
                    {
                        "node_id": str(node_id),
                        "title": (
                            node.get("_meta", {})
                            if isinstance(
                                node.get("_meta", {}),
                                dict,
                            )
                            else {}
                        ).get("title", ""),
                        "text": str(
                            inputs.get("text", "")
                        ),
                    }
                )

        payload = {
            "profile_id": profile.id,
            "profile_name": profile.name,
            "profile_kind": profile.kind,
            "profile_workflow_path": profile.workflow_path,
            "workflow_checkpoints": self._debug_workflow_checkpoint_names(workflow),
            "variant_index": int(variant_index),
            "safe_variants": int(safe_variants),
            "seed": int(seed),
            "prepared_original": prepared.original,
            "prepared_positive": prepared.positive,
            "prepared_negative": prepared.negative,
            "values": values,
            "clip_text_nodes": clip_text_nodes,
            "workflow": workflow,
        }

        (
            logs_dir
            / "last_comfy_generation_debug.json"
        ).write_text(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        (
            logs_dir
            / "last_comfy_generation_workflow.json"
        ).write_text(
            json.dumps(
                workflow,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _ollama_urls(self) -> list[str]:
        configured = self.config.get("media_ollama_urls", [])
        values = (
            list(configured)
            if isinstance(configured, (list, tuple))
            else []
        )
        current = str(self.config.get("ollama_url", "")).strip()
        if current:
            values.append(current)
        result: list[str] = []
        for value in values:
            clean = str(value).strip().rstrip("/")
            if clean and clean not in result:
                result.append(clean)
        return result


def apply_bindings(
    workflow: dict[str, dict[str, Any]],
    profile: MediaProfile,
    **values: Any,
) -> None:
    aliases = {
        "positive": "positive_prompt",
        "negative": "negative_prompt",
    }
    for category, value in values.items():
        binding_category = aliases.get(category, category)
        bindings = profile.bindings.get(binding_category, [])
        for binding in bindings:
            node = workflow.get(str(binding.get("node_id", "")))
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                continue
            input_name = str(binding.get("input", ""))
            if input_name not in inputs:
                continue
            inputs[input_name] = value

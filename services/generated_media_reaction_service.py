from __future__ import annotations

import json
import time
from pathlib import Path
from threading import Event
from typing import Any

from app.config import AppConfig
from services.comfyui_client import ComfyUIClient
from services.image_attachment_store import (
    ImageAttachmentStore,
    is_supported_image,
)
from services.ollama_client import OllamaClient
from services.persona_store import PersonaStore


VISION_MODEL_NOT_SELECTED = "generated_media.vision_model_not_selected"
AUTO_ANALYSIS_CANCELLED = "generated_media.auto_analysis_cancelled"
NO_IMAGES_FOR_ANALYSIS = "generated_media.no_images_for_analysis"
EMPTY_VISION_RESPONSE = "generated_media.empty_vision_response"


class GeneratedMediaReactionService:
    """Analyzes fresh ComfyUI images and writes a natural Yumiko reaction."""

    def __init__(
        self,
        config: AppConfig,
        persona_store: PersonaStore,
        *,
        ollama_client: OllamaClient | None = None,
        comfy_client: ComfyUIClient | None = None,
        image_store: ImageAttachmentStore | None = None,
    ) -> None:
        self.config = config
        self.persona_store = persona_store
        self.ollama = ollama_client or OllamaClient(
            str(config.get('ollama_url')),
            timeout=360,
        )
        self.comfy = comfy_client or ComfyUIClient(
            str(config.get('comfyui_url', 'http://127.0.0.1:8188')),
            timeout=12,
        )
        self.image_store = image_store or ImageAttachmentStore()

    def _vision_model(self) -> str:
        primary = str(
            self.config.get("vision_model", "")
        ).strip()
        fallback = str(
            self.config.get("vision_fallback_model", "")
        ).strip()
        model = primary or fallback
        if not model:
            raise RuntimeError(VISION_MODEL_NOT_SELECTED)
        return model

    def analyze(
        self,
        prompt: str,
        image_paths: list[str],
        context_bundle: dict[str, Any] | None = None,
        cancel_event: Event | None = None,
    ) -> str:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError(AUTO_ANALYSIS_CANCELLED)

        max_images = max(
            1,
            min(
                4,
                int(
                    self.config.get(
                        'media_auto_reaction_max_images',
                        3,
                    )
                ),
            ),
        )
        valid_paths = [
            Path(value)
            for value in image_paths
            if is_supported_image(value)
        ][:max_images]
        if not valid_paths:
            raise ValueError(NO_IMAGES_FOR_ANALYSIS)

        if bool(
            self.config.get(
                'media_auto_release_comfy_before_vision',
                True,
            )
        ):
            self.comfy.release_memory(
                unload_models=True,
                free_memory=True,
            )

        wait_seconds = max(
            0.0,
            min(
                8.0,
                float(
                    self.config.get(
                        'media_auto_vision_wait_seconds',
                        1.5,
                    )
                ),
            ),
        )
        if wait_seconds:
            deadline = time.monotonic() + wait_seconds
            while time.monotonic() < deadline:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError(AUTO_ANALYSIS_CANCELLED)
                time.sleep(min(0.1, deadline - time.monotonic()))

        bundle = context_bundle if isinstance(context_bundle, dict) else {}
        required = bundle.get('required_details', [])
        corrections = bundle.get('raw_corrections', [])
        summary = str(bundle.get('summary', '')).strip()

        system_prompt = self.persona_store.build_system_prompt().strip()
        reaction_rules = (
            ""
        )
        messages: list[dict[str, Any]] = [
            {
                'role': 'system',
                'content': '\n\n'.join(
                    value
                    for value in (system_prompt, reaction_rules)
                    if value
                ),
            },
            {
                'role': 'user',
                'content': (
                    'Проанализируй свежий результат генерации и отреагируй на него.\n'
                    f'Промпт генерации: {prompt.strip()}\n'
                    f'Контекст: {summary or "не указан"}\n'
                    f'Обязательные детали: '
                    f'{json.dumps(required, ensure_ascii=False)}\n'
                    f'Последние правки: '
                    f'{json.dumps(corrections, ensure_ascii=False)}'
                ),
                'images': [
                    self.image_store.encode_base64(path)
                    for path in valid_paths
                ],
            },
        ]

        answer = self.ollama.chat(
            self._vision_model(),
            messages,
            temperature=float(
                self.config.get(
                    'media_auto_reaction_temperature',
                    0.65,
                )
            ),
            cancel_event=cancel_event,
        ).strip()
        if not answer:
            raise RuntimeError(EMPTY_VISION_RESPONSE)
        return answer

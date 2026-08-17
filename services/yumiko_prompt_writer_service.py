from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from app.paths import DATA_DIR
from services.brain_store import BrainStore
from services.prompt_knowledge_service import PromptKnowledgeService
from services.strict_prompt_brain_service import StrictPromptBrainService


class YumikoPromptWriterService:
    _PROMPT_REQUEST = re.compile(
        r"(?:"
        r"\b(?:напиши|составь|собери|создай|сделай|дай|подготовь|перепиши|улучши|"
        r"доработай|расширь|оптимизируй)\b.{0,60}\b(?:промп?т|prompt)\b"
        r"|\b(?:промп?т|prompt)\b.{0,32}\b(?:для|под|about|for)\b"
        r"|\b(?:write|create|make|improve|rewrite|expand)\b.{0,48}\bprompt\b"
        r")",
        flags=re.IGNORECASE | re.DOTALL,
    )
    _VIDEO_WORDS = re.compile(
        r"\b(?:video|motion|wan|ltx|hunyuan|видео|ролик|анимац)\w*\b",
        flags=re.IGNORECASE,
    )

    def __init__(self, *, project_root: str | Path | None = None) -> None:
        self.project_root = Path(project_root) if project_root else DATA_DIR.parent
        self.prompt_knowledge = PromptKnowledgeService(project_root=self.project_root)

    def is_prompt_request(self, text: str) -> bool:
        clean = " ".join(str(text or "").split()).strip()
        return bool(clean and self._PROMPT_REQUEST.search(clean))

    def build_context(
        self,
        text: str,
        *,
        brain_store: BrainStore,
    ) -> str:
        clean = " ".join(str(text or "").split()).strip()
        if not self.is_prompt_request(clean):
            return ""

        started = time.perf_counter()
        target = "video/motion" if self._VIDEO_WORDS.search(clean) else "image"

        structured_started = time.perf_counter()
        structured = self.prompt_knowledge.select_for_request(
            clean,
            max_per_category=1,
            max_total=6,
        )
        structured_ms = (time.perf_counter() - structured_started) * 1000.0

        brain_started = time.perf_counter()
        strict_brain = StrictPromptBrainService(brain_store).build_context(
            clean,
            limit=4,
            max_chars=2600,
        )
        brain_ms = (time.perf_counter() - brain_started) * 1000.0

        blocks = [
            "[YUMIKO PROMPT WRITER MODE — STRICT]",
            (
                "The user explicitly asked for a generation prompt. Return a finished, "
                "production-ready prompt instead of casual discussion."
            ),
            (
                "Preserve the user's subject and all explicitly requested details. "
                "Never replace or invent identity, age, gender, body, face, hair, eyes, "
                "clothing, pose, or biography. If a value was not stated, leave it unspecified."
            ),
            (
                "Character canon may be used only when the exact name Yumiko/Юмико is "
                "present in the user's request. Never inject Kira or another character."
            ),
            (
                "Never add water, wet skin, moist skin, sweat, droplets, rain, a pool, "
                "or an underwater scene unless the user explicitly requested that exact idea."
            ),
            (
                "Structured Prompt Knowledge is the primary technical source. Strict Prompt "
                "Brain rules are secondary. Use only relevant technique; do not copy examples."
            ),
            (
                "If a memory context block is supplied by the chat route, use it only as "
                "internal guidance for the user's prompt style and saved preferences. Do not "
                "dump memory, mention retrieval, or turn the answer into a report."
            ),
            (
                "Prefer English for the actual generation prompt unless the user explicitly "
                "asks for Russian. Default output mode is ready_prompt: return a usable Prompt "
                "block and, only when useful, a Negative prompt block. Do not output a 26-point "
                "or 29-point Blueprint, numbered field report, long analysis, or internal fields "
                "unless the user explicitly asks for Blueprint/structure/fields. Do not add "
                "explanations unless requested."
            ),
        ]

        if target == "video/motion":
            blocks.append(
                "For video, include subject motion, camera motion, temporal continuity, "
                "environmental motion, lighting consistency, and anti-flicker constraints "
                "only when they fit the request."
            )
        else:
            blocks.append(
                "For images, use concrete composition, camera/lens, lighting, depth, materials, "
                "environment, and quality details only when they fit the request."
            )

        structured_block = structured.to_prompt_block()
        if structured_block:
            blocks.extend([
                "[STRUCTURED PROMPT KNOWLEDGE]",
                structured_block,
                "[END STRUCTURED PROMPT KNOWLEDGE]",
            ])
        if structured.negative_fragments():
            blocks.extend([
                "[STRUCTURED NEGATIVE HINTS]",
                "\n".join(f"- {item}" for item in structured.negative_fragments()),
                "[END STRUCTURED NEGATIVE HINTS]",
            ])
        if strict_brain.context:
            blocks.extend([
                "[STRICT PROMPT BRAIN]",
                strict_brain.context,
                "[END STRICT PROMPT BRAIN]",
            ])

        total_ms = (time.perf_counter() - started) * 1000.0
        self._write_debug(
            request=clean,
            target=target,
            structured=structured.to_debug_dict(),
            brain=strict_brain.to_debug_dict(),
            timings={
                "structured_ms": round(structured_ms, 2),
                "prompt_brain_ms": round(brain_ms, 2),
                "total_context_build_ms": round(total_ms, 2),
            },
        )
        return "\n\n".join(blocks).strip()

    def _write_debug(
        self,
        *,
        request: str,
        target: str,
        structured: dict[str, Any],
        brain: dict[str, Any],
        timings: dict[str, float],
    ) -> None:
        try:
            logs_dir = self.project_root / "data" / "logs"
            logs_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "request": request,
                "target": target,
                "structured": structured,
                "strict_prompt_brain": brain,
                "timings_ms": timings,
            }
            (logs_dir / "last_yumiko_prompt_writer_context.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass

from __future__ import annotations

import copy
import math
import random
import re
from typing import Any


def _as_float(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        parsed = float(value)
        if not math.isfinite(parsed):
            return None
        return parsed
    except Exception:
        return None


def _as_int(value: Any) -> int | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, int):
            return int(value)
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            # Preserve large integer seeds exactly.
            if re.fullmatch(r"[+-]?\d+", text):
                return int(text)
            parsed = float(text)
            if not math.isfinite(parsed):
                return None
            return int(parsed)
        if isinstance(value, float):
            if not math.isfinite(value):
                return None
            return int(value)
        parsed = float(value)
        if not math.isfinite(parsed):
            return None
        return int(parsed)
    except Exception:
        return None


def _clamp_float(value: Any, default: float, min_value: float, max_value: float) -> float:
    parsed = _as_float(value)
    if parsed is None:
        return default
    if parsed < min_value or parsed > max_value:
        return default
    return float(parsed)


def _clamp_int(value: Any, default: int, min_value: int, max_value: int) -> int:
    parsed = _as_int(value)
    if parsed is None:
        return default
    if parsed < min_value or parsed > max_value:
        return default
    return int(parsed)


def _normalize_seed(value: Any) -> int:
    parsed = _as_int(value)
    if parsed is None:
        return random.randint(0, 2_147_483_647)
    if parsed < 0:
        parsed = abs(parsed)
    if parsed > 9_223_372_036_854_775_807:
        parsed = parsed % 9_223_372_036_854_775_807
    return int(parsed)


def _sanitize_sampler_inputs(
    inputs: dict[str, Any],
    *,
    default_steps: int,
    default_cfg: float,
    default_denoise: float,
) -> None:
    # Numeric guard only. No prompt filtering, no censorship, no safety policy.
    if "steps" in inputs:
        inputs["steps"] = _clamp_int(inputs.get("steps"), default_steps, 1, 200)

    if "cfg" in inputs:
        inputs["cfg"] = _clamp_float(inputs.get("cfg"), default_cfg, 0.0, 100.0)

    if "denoise" in inputs:
        inputs["denoise"] = _clamp_float(inputs.get("denoise"), default_denoise, 0.0, 1.0)

    if "seed" in inputs:
        inputs["seed"] = _normalize_seed(inputs.get("seed"))


def _sanitize_duration_inputs(inputs: dict[str, Any]) -> None:
    if "duration" in inputs:
        duration = _as_float(inputs.get("duration"))
        if duration is None or duration <= 0 or duration > 600:
            inputs["duration"] = 5.0


def sanitize_comfy_workflow(workflow: Any) -> Any:
    if not isinstance(workflow, dict):
        return workflow

    for node in workflow.values():
        if not isinstance(node, dict):
            continue

        class_type = str(node.get("class_type", ""))
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue

        if class_type in {"KSampler", "KSamplerAdvanced"}:
            _sanitize_sampler_inputs(
                inputs,
                default_steps=12,
                default_cfg=5.0,
                default_denoise=1.0,
            )
            continue

        if class_type == "MMAudioSampler":
            _sanitize_sampler_inputs(
                inputs,
                default_steps=25,
                default_cfg=4.5,
                default_denoise=1.0,
            )
            _sanitize_duration_inputs(inputs)
            continue

    return workflow


def sanitize_comfy_prompt_payload(payload: Any) -> Any:
    # Last-line numeric validation before sending payload to ComfyUI.
    # Handles raw workflow dict and API payload {"prompt": workflow, ...}.
    # Does not inspect prompt text and does not filter content.
    if not isinstance(payload, dict):
        return payload

    data = copy.deepcopy(payload)

    if isinstance(data.get("prompt"), dict):
        data["prompt"] = sanitize_comfy_workflow(data["prompt"])
        return data

    return sanitize_comfy_workflow(data)

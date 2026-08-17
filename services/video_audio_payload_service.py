from __future__ import annotations

import copy
import random
from typing import Any


DEFAULT_AUDIO_PROMPT = (
    "clean natural ambient sound, soft environmental atmosphere, "
    "subtle realistic movement sounds, smooth clean audio, no music, no speech"
)


def _clean_sound_mode(value: Any) -> str:
    text = str(value or "").strip().casefold()
    if text in {"mmaudio", "workflow_audio", "audio", "generate_audio"}:
        return "mmaudio"
    return "silent"


def _clean_prompt(value: Any) -> str:
    text = " ".join(str(value or "").split()).strip()
    return text or DEFAULT_AUDIO_PROMPT


def _clean_steps(value: Any) -> int:
    try:
        steps = int(value)
    except Exception:
        steps = 25
    return max(1, min(100, steps))


def _clean_cfg(value: Any) -> float:
    try:
        cfg = float(value)
    except Exception:
        cfg = 4.0
    return max(0.0, min(20.0, cfg))


def _clean_seed(value: Any) -> int:
    try:
        seed = int(value)
    except Exception:
        seed = random.SystemRandom().randint(0, 2**63 - 1)
    if seed < 0:
        seed = random.SystemRandom().randint(0, 2**63 - 1)
    return seed


def _node_inputs(node: Any) -> dict[str, Any] | None:
    if not isinstance(node, dict):
        return None
    inputs = node.get("inputs")
    return inputs if isinstance(inputs, dict) else None


def _disconnect_video_audio(workflow: dict[str, Any]) -> list[str]:
    patched: list[str] = []
    for node_id, node in workflow.items():
        if not isinstance(node, dict):
            continue
        class_type = str(node.get("class_type") or "")
        inputs = _node_inputs(node)
        if inputs is None or "audio" not in inputs:
            continue
        if class_type in {"CreateVideo", "SaveVideo", "VideoCombine", "VHS_VideoCombine"}:
            inputs.pop("audio", None)
            patched.append(str(node_id))
    return patched


def apply_audio_prompt_to_workflow_payload(
    workflow: dict[str, Any],
    sound_mode: str,
    audio_prompt: str,
    audio_steps: int,
    audio_cfg: float,
    audio_seed: int | None,
    duration: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    data = copy.deepcopy(workflow)
    mode = _clean_sound_mode(sound_mode)
    prompt = _clean_prompt(audio_prompt)
    steps = _clean_steps(audio_steps)
    cfg = _clean_cfg(audio_cfg)
    seed = _clean_seed(audio_seed)
    patched_nodes: list[str] = []
    disconnected_nodes: list[str] = []

    if mode == "silent":
        disconnected_nodes = _disconnect_video_audio(data)
        return data, {
            "sound_mode": "silent",
            "audio_prompt_applied": "",
            "audio_steps": steps,
            "audio_cfg": cfg,
            "audio_seed": seed,
            "audio_duration": duration,
            "patched_nodes": patched_nodes,
            "disconnected_audio_nodes": disconnected_nodes,
            "message": "" if disconnected_nodes else "No compatible video audio input found.",
        }

    for node_id, node in data.items():
        if not isinstance(node, dict):
            continue
        if str(node.get("class_type") or "") != "MMAudioSampler":
            continue
        inputs = _node_inputs(node)
        if inputs is None:
            continue
        if "prompt" in inputs:
            inputs["prompt"] = prompt
        if "steps" in inputs:
            inputs["steps"] = steps
        if "cfg" in inputs:
            inputs["cfg"] = cfg
        if "seed" in inputs:
            inputs["seed"] = seed
        if duration is not None and "duration" in inputs:
            inputs["duration"] = float(duration)
        if "force_offload" in inputs:
            inputs["force_offload"] = True
        patched_nodes.append(str(node_id))

    return data, {
        "sound_mode": "mmaudio",
        "audio_prompt_applied": prompt if patched_nodes else "",
        "audio_steps": steps,
        "audio_cfg": cfg,
        "audio_seed": seed,
        "audio_duration": duration,
        "patched_nodes": patched_nodes,
        "disconnected_audio_nodes": disconnected_nodes,
        "message": "" if patched_nodes else "Audio prompt was not applied: no compatible MMAudioSampler node found.",
    }

from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any

from app.paths import MEDIA_PROFILES_FILE, MEDIA_WORKFLOWS_DIR
from services.comfy_payload_guard import sanitize_comfy_prompt_payload


BINDING_KEYS = (
    "positive_prompt",
    "negative_prompt",
    "reference_image",
    "batch_size",
    "seed",
    "width",
    "height",
    "steps",
    "frames",
    "fps",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class MediaProfile:
    id: str
    name: str
    kind: str
    workflow_path: str
    bindings: dict[str, list[dict[str, str]]]
    created_at: str
    updated_at: str


class MediaProfileStore:
    def __init__(
        self,
        profiles_file: Path = MEDIA_PROFILES_FILE,
        workflows_dir: Path = MEDIA_WORKFLOWS_DIR,
    ) -> None:
        self.profiles_file = Path(profiles_file)
        self.workflows_dir = Path(workflows_dir)
        self.profiles_file.parent.mkdir(parents=True, exist_ok=True)
        self.workflows_dir.mkdir(parents=True, exist_ok=True)
        if not self.profiles_file.exists():
            self._save([])
        else:
            self._migrate_reference_bindings()

    def _migrate_reference_bindings(self) -> None:
        profiles = self._load()
        updated: list[MediaProfile] = []
        changed = False
        for profile in profiles:
            if profile.bindings.get(
                "reference_image",
                [],
            ):
                updated.append(profile)
                continue
            try:
                workflow_path = Path(
                    profile.workflow_path
                )
                if not workflow_path.is_file():
                    workflow_path = (
                        self.workflows_dir
                        / PureWindowsPath(
                            profile.workflow_path
                        ).name
                    )
                workflow = normalize_api_workflow(
                    json.loads(
                        workflow_path.read_text(
                            encoding="utf-8"
                        )
                    )
                )
                detected = detect_bindings(workflow).get(
                    "reference_image",
                    [],
                )
            except (
                OSError,
                ValueError,
                json.JSONDecodeError,
            ):
                detected = []
            if not detected:
                updated.append(profile)
                continue
            bindings = {
                key: list(values)
                for key, values in profile.bindings.items()
            }
            bindings["reference_image"] = detected
            updated.append(
                MediaProfile(
                    id=profile.id,
                    name=profile.name,
                    kind=profile.kind,
                    workflow_path=profile.workflow_path,
                    bindings=bindings,
                    created_at=profile.created_at,
                    updated_at=utc_now(),
                )
            )
            changed = True
        if changed:
            self._save(updated)

    def import_workflow(
        self,
        source: Path,
        name: str,
        kind: str,
    ) -> MediaProfile:
        if kind not in {"image", "video"}:
            raise ValueError("Тип workflow должен быть image или video.")

        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError(f"Workflow не найден: {source}")

        raw = json.loads(source.read_text(encoding="utf-8"))
        workflow = normalize_api_workflow(raw)
        bindings = detect_bindings(workflow)

        clean_name = " ".join(name.split()) or source.stem
        profile_id = uuid.uuid4().hex
        destination = self.workflows_dir / f"{profile_id}_{safe_name(source.name)}"
        destination.write_text(
            json.dumps(workflow, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        now = utc_now()
        profile = MediaProfile(
            id=profile_id,
            name=clean_name,
            kind=kind,
            workflow_path=str(destination),
            bindings=bindings,
            created_at=now,
            updated_at=now,
        )
        profiles = self.list()
        profiles.append(profile)
        self._save(profiles)
        return profile

    def list(self, kind: str | None = None) -> list[MediaProfile]:
        profiles = self._load()
        if kind is not None:
            profiles = [item for item in profiles if item.kind == kind]
        return sorted(
            profiles,
            key=lambda item: (item.kind, item.name.casefold()),
        )

    def get(self, profile_id: str) -> MediaProfile | None:
        for profile in self._load():
            if profile.id == profile_id:
                return profile
        return None

    def delete(self, profile_id: str) -> None:
        profiles = self._load()
        target = next(
            (item for item in profiles if item.id == profile_id),
            None,
        )
        if target is None:
            return
        try:
            Path(target.workflow_path).unlink(missing_ok=True)
        except OSError:
            pass
        self._save([item for item in profiles if item.id != profile_id])

    def update_bindings(
        self,
        profile_id: str,
        bindings: dict[str, Any],
    ) -> MediaProfile:
        normalized = normalize_bindings(bindings)
        profiles = self._load()
        updated: list[MediaProfile] = []
        result: MediaProfile | None = None
        for profile in profiles:
            if profile.id != profile_id:
                updated.append(profile)
                continue
            result = MediaProfile(
                id=profile.id,
                name=profile.name,
                kind=profile.kind,
                workflow_path=profile.workflow_path,
                bindings=normalized,
                created_at=profile.created_at,
                updated_at=utc_now(),
            )
            updated.append(result)
        if result is None:
            raise KeyError(f"Профиль не найден: {profile_id}")
        self._save(updated)
        return result

    def load_workflow(self, profile_id: str) -> dict[str, dict[str, Any]]:
        profile = self.get(profile_id)
        if profile is None:
            raise KeyError(f"Профиль не найден: {profile_id}")
        path = Path(profile.workflow_path)
        if not path.is_file():
            raise FileNotFoundError(
                f"Файл workflow профиля не найден: {path}"
            )
        return normalize_api_workflow(
            json.loads(path.read_text(encoding="utf-8"))
        )

    def _load(self) -> list[MediaProfile]:
        try:
            raw = json.loads(
                self.profiles_file.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []

        profiles = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                profiles.append(
                    MediaProfile(
                        id=str(item["id"]),
                        name=str(item["name"]),
                        kind=str(item["kind"]),
                        workflow_path=str(item["workflow_path"]),
                        bindings=normalize_bindings(
                            item.get("bindings", {})
                        ),
                        created_at=str(item.get("created_at", "")),
                        updated_at=str(item.get("updated_at", "")),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        return profiles

    def _save(self, profiles: list[MediaProfile]) -> None:
        self.profiles_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.profiles_file.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(
                [asdict(item) for item in profiles],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        temporary.replace(self.profiles_file)


def normalize_api_workflow(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        raise ValueError("Workflow JSON должен быть объектом.")

    if isinstance(raw.get("prompt"), dict):
        raw = raw["prompt"]

    if isinstance(raw.get("nodes"), list):
        raise ValueError(
            "Это обычный GUI workflow. В ComfyUI выбери "
            "«Save (API Format)» и импортируй API JSON."
        )

    workflow: dict[str, dict[str, Any]] = {}
    for node_id, node in raw.items():
        if not isinstance(node, dict):
            continue
        if "class_type" not in node or not isinstance(
            node.get("inputs"), dict
        ):
            continue
        workflow[str(node_id)] = node

    if not workflow:
        raise ValueError(
            "В JSON не найден API workflow ComfyUI с class_type и inputs."
        )
    return sanitize_comfy_prompt_payload(workflow)


def detect_bindings(
    workflow: dict[str, dict[str, Any]],
) -> dict[str, list[dict[str, str]]]:
    result = {key: [] for key in BINDING_KEYS}
    prompt_groups: list[
        tuple[str, str, list[dict[str, str]], bool, bool]
    ] = []

    for node_id, node in workflow.items():
        inputs = node.get("inputs", {})
        class_type = str(node.get("class_type", ""))
        title = str(
            node.get("_meta", {}).get("title", "")
            if isinstance(node.get("_meta"), dict)
            else ""
        )
        descriptor = f"{class_type} {title}".casefold()

        reference_loader_tokens = (
            "loadimage", "load image", "image loader",
            "input image", "reference image",
            "source image", "start image", "first frame",
        )
        if (
            isinstance(inputs.get("image"), str)
            and any(
                token in descriptor
                for token in reference_loader_tokens
            )
        ):
            result["reference_image"].append(
                {"node_id": node_id, "input": "image"}
            )

        text_bindings: list[dict[str, str]] = []
        for key, value in inputs.items():
            lower = str(key).casefold()
            if isinstance(value, str) and lower in {
                "text",
                "prompt",
                "positive",
                "negative",
                "text_g",
                "text_l",
                "string",
            }:
                text_bindings.append(
                    {"node_id": node_id, "input": str(key)}
                )

            category = numeric_category(lower, descriptor)
            if category is not None and isinstance(value, (int, float)):
                result[category].append(
                    {"node_id": node_id, "input": str(key)}
                )

        if text_bindings:
            is_negative = "negative" in descriptor or "негатив" in descriptor
            is_positive = "positive" in descriptor or "позитив" in descriptor
            prompt_groups.append(
                (
                    node_id,
                    descriptor,
                    text_bindings,
                    is_negative,
                    is_positive,
                )
            )

        # Primitive/constant nodes often expose a generic "value" input.
        if "value" in inputs and isinstance(inputs["value"], (int, float)):
            category = numeric_category("value", descriptor)
            if category is not None:
                binding = {"node_id": node_id, "input": "value"}
                if binding not in result[category]:
                    result[category].append(binding)

    explicit_positive = [
        group for group in prompt_groups if group[4] and not group[3]
    ]
    explicit_negative = [group for group in prompt_groups if group[3]]

    if explicit_positive:
        result["positive_prompt"] = explicit_positive[0][2]
    elif prompt_groups:
        non_negative = [group for group in prompt_groups if not group[3]]
        chosen = non_negative[0] if non_negative else prompt_groups[0]
        result["positive_prompt"] = chosen[2]

    if explicit_negative:
        result["negative_prompt"] = explicit_negative[0][2]
    elif len(prompt_groups) >= 2:
        positive_node = (
            result["positive_prompt"][0]["node_id"]
            if result["positive_prompt"]
            else ""
        )
        second = next(
            (
                group
                for group in prompt_groups
                if group[0] != positive_node
            ),
            None,
        )
        if second is not None:
            result["negative_prompt"] = second[2]

    return normalize_bindings(result)


def numeric_category(
    input_name: str,
    descriptor: str,
) -> str | None:
    # YUMIKO_BATCH_SIZE_BINDING_V1
    batch_input_name = str(input_name or "").strip().lower()
    batch_descriptor = str(descriptor or "").strip().lower()
    if (
        batch_input_name in {"batch_size", "batch"}
        or "batch size" in batch_descriptor
        or "batch_size" in batch_descriptor
    ):
        return "batch_size"

    name = input_name.casefold()
    words = f"{name} {descriptor}"
    if name in {"seed", "noise_seed", "random_seed"} or " seed" in words:
        return "seed"
    if name in {"width", "w"} or " width" in words or "ширин" in words:
        return "width"
    if name in {"height", "h"} or " height" in words or "высот" in words:
        return "height"
    if name in {"steps", "step"} or " steps" in words or "шаг" in words:
        return "steps"
    if name in {
        "frames",
        "num_frames",
        "frame_count",
        "length",
        "video_frames",
    } or " frame" in words or "кадр" in words:
        return "frames"
    if name in {"fps", "frame_rate"} or " fps" in words:
        return "fps"
    return None


def normalize_bindings(
    raw: dict[str, Any],
) -> dict[str, list[dict[str, str]]]:
    result = {key: [] for key in BINDING_KEYS}
    if not isinstance(raw, dict):
        return result
    for category in BINDING_KEYS:
        values = raw.get(category, [])
        if not isinstance(values, list):
            continue
        for value in values:
            if not isinstance(value, dict):
                continue
            node_id = str(value.get("node_id", "")).strip()
            input_name = str(value.get("input", "")).strip()
            if node_id and input_name:
                binding = {
                    "node_id": node_id,
                    "input": input_name,
                }
                if binding not in result[category]:
                    result[category].append(binding)
    return result


def safe_name(value: str) -> str:
    allowed = "".join(
        char if char.isalnum() or char in "._-" else "_"
        for char in value
    )
    return allowed[:140] or "workflow.json"

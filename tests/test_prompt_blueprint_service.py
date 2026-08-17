from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path


root = Path(sys.argv[1]).resolve()

sys.path.insert(
    0,
    str(root),
)

from services.prompt_blueprint_service import (
    PROMPT_POSITION_ORDER,
    PromptBlueprintService,
    UNFILLED,
)


EXPECTED_ORDER = (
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


def digest_path(path: Path) -> str:
    if not path.exists():
        return "<MISSING>"

    if path.is_file():
        return hashlib.sha256(
            path.read_bytes()
        ).hexdigest()

    digest = hashlib.sha256()

    for item in sorted(
        value
        for value in path.rglob("*")
        if value.is_file()
    ):
        digest.update(
            str(
                item.relative_to(path)
            ).encode("utf-8")
        )

        digest.update(
            hashlib.sha256(
                item.read_bytes()
            ).digest()
        )

    return digest.hexdigest()


protected = (
    root
    / "data"
    / "prompt_knowledge",
    root
    / "data"
    / "learning"
    / "yumiko_learning.db",
    root
    / "data"
    / "media_profiles",
    root
    / "data"
    / "workflows",
    root
    / "services"
    / "media_generation_service.py",
    root
    / "services"
    / "comfyui_client.py",
)

before = {
    path: digest_path(path)
    for path in protected
}

service = PromptBlueprintService()

assert len(
    PROMPT_POSITION_ORDER
) == 29

assert (
    PROMPT_POSITION_ORDER
    == EXPECTED_ORDER
)

request = (
    "Покажи готовый Blueprint и промпт, "
    "но изображение не генерируй: "
    "аниме-персонаж ночью под дождём, "
    "средний план, низкий ракурс, "
    "мягкий контровой свет, "
    "малая глубина резкости"
)

result = service.build(request)

assert result.blueprint_positions == 29
assert result.preview_only is True
assert (
    result.values["framing"]
    == "средний план"
)

positive_folded = (
    result.positive_prompt.casefold()
)

assert "medium shot" in positive_folded
assert "full body" not in positive_folded
assert "legs" not in positive_folded
assert "feet" not in positive_folded
assert "low-angle shot" in positive_folded
assert (
    "shallow depth of field"
    in positive_folded
)

partial = service.build(
    (
        "subject: anime character; "
        "framing: waist-up; "
        "pose: one leg forward, "
        "feet on ground; "
        "objects: one hand, "
        "all ten fingers"
    ),
    negative_prompt=(
        "cropped body, cropped legs, "
        "cropped feet, blurry background"
    ),
)

partial_positive = (
    partial.positive_prompt.casefold()
)

partial_negative = (
    partial.negative_prompt.casefold()
)

assert "leg" not in partial_positive
assert "feet" not in partial_positive
assert "all ten fingers" not in partial_positive

assert (
    "up to five visible fingers, "
    "only if the hand is in frame"
    in partial_positive
)

assert "cropped body" not in partial_negative
assert "cropped legs" not in partial_negative
assert "cropped feet" not in partial_negative

shallow = service.build(
    (
        "subject: anime character; "
        "depth_of_field: "
        "shallow depth of field"
    ),
    negative_prompt=(
        "blurry background, low quality"
    ),
)

assert (
    "blurry background"
    not in shallow.negative_prompt.casefold()
)

assert (
    "low quality"
    in shallow.negative_prompt.casefold()
)

profile = {
    "style": "oil painting",
    "age": "33 years old",
    "appearance": "silver hair",
}

profile_before = copy.deepcopy(
    profile
)

priority = service.build(
    (
        "subject: original character; "
        "style: anime"
    ),
    selected_profile=profile,
    profile_explicit=True,
)

assert (
    priority.values["style"]
    == "anime"
)

assert (
    priority.values["age"]
    == "33 years old"
)

assert profile == profile_before

ignored = service.build(
    "subject: original character",
    selected_profile=profile,
    profile_explicit=False,
)

assert (
    ignored.values["age"]
    == UNFILLED
)

assert (
    ignored.values["appearance"]
    == UNFILLED
)

rules = []

field_by_category = {
    "camera": "lens",
    "framing": "framing",
    "composition": "composition",
    "perspective": "camera_position",
    "lighting": "lighting",
    "focus": "focus",
    "depth_of_field": "depth_of_field",
    "quality": "quality",
    "technical_negative": "negative_prompt",
}

for category, field in (
    field_by_category.items()
):
    for index in range(3):
        rules.append(
            {
                "id": f"{category}-{index}",
                "category": category,
                "field": field,
                "value": (
                    f"{field}: rule {index}"
                ),
                "negative": (
                    f"negative {index}"
                ),
            }
        )

technical = service.build(
    "subject: test",
    technical_rules=rules,
)

assert (
    len(
        technical
        .selected_technical_rule_ids
    )
    <= 18
)

for category in field_by_category:
    category_count = sum(
        item.startswith(
            category + "-"
        )
        for item
        in technical
        .selected_technical_rule_ids
    )

    assert category_count <= 2

try:
    from services.prompt_knowledge_service import (
        PromptKnowledgeService,
    )

    knowledge_before = digest_path(
        root
        / "data"
        / "prompt_knowledge"
    )

    knowledge = PromptKnowledgeService(
        project_root=root
    )

    knowledge.select_for_request(
        (
            "medium shot, low angle, "
            "soft rim lighting"
        ),
        max_per_category=2,
        max_total=18,
    )

    knowledge_after = digest_path(
        root
        / "data"
        / "prompt_knowledge"
    )

    assert (
        knowledge_before
        == knowledge_after
    )

except ImportError as error:
    raise AssertionError(
        "PromptKnowledgeService import failed"
    ) from error

after = {
    path: digest_path(path)
    for path in protected
}

assert before == after

print(
    "YUMIKO 29-BLUEPRINT B1 SMOKE: OK"
)

print(
    "blueprint_positions = 29"
)

print(
    "position_order = OK"
)

print(
    "medium_shot_full_body_conflict = BLOCKED"
)

print(
    "partial_frame_lower_body = BLOCKED"
)

print(
    "finger_count = OK"
)

print(
    "shallow_dof_negative_conflict = BLOCKED"
)

print(
    "request_priority = OK"
)

print(
    "explicit_profile_priority = OK"
)

print(
    "implicit_profile_injection = BLOCKED"
)

print(
    "technical_rules_limit = OK"
)

print(
    "technical_store_read_only = OK"
)

print(
    "profiles_unchanged = OK"
)

print(
    "comfyui_workflow_unchanged = OK"
)
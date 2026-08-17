from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from app.paths import DATA_DIR
from services.memory_store import MemoryStore


CATEGORY_RULES: dict[str, tuple[str, ...]] = {
    "camera": ("camera", "lens", "shot", "angle", "framing", "камера", "объектив", "ракурс", "кадр", "план"),
    "composition": ("composition", "symmetry", "rule of thirds", "foreground", "background", "композиция", "симметрия", "передний план", "задний план"),
    "lighting": ("lighting", "light", "shadow", "backlight", "rim light", "свет", "освещение", "тень", "контров"),
    "environment": ("environment", "background", "interior", "exterior", "room", "street", "weather", "окружение", "фон", "интерьер", "комната", "улица", "погода"),
    "style": ("style", "anime", "cinematic", "realistic", "illustration", "render", "стиль", "аниме", "кинематограф", "реализм", "иллюстрация", "рендер"),
    "negatives": ("negative prompt", "avoid", "artifact", "deformed", "негатив", "избег", "артефакт", "деформ"),
    "poses": ("pose", "sitting", "standing", "walking", "gesture", "hands", "поза", "сидит", "стоит", "идет", "жест", "руки"),
    "clothing": ("clothing", "outfit", "dress", "shirt", "jacket", "одежда", "наряд", "платье", "рубашка", "куртка"),
    "appearance": ("appearance", "hair", "eyes", "face", "skin", "ears", "tail", "внешность", "волос", "глаз", "лицо", "кожа", "уши", "хвост"),
    "body": ("body", "build", "height", "proportions", "anatomy", "figure", "тело", "телосложение", "рост", "пропорции", "анатомия", "фигура"),
}

PROMPT_WORDS = tuple(sorted({word for values in CATEGORY_RULES.values() for word in values} | {"prompt", "промпт", "comfyui", "image generation", "генерация изображения"}))
SENSITIVE = (
    "wet skin", "moist skin", "damp skin", "wet body", "wet hair",
    "sweaty skin", "glistening skin", "water droplets on skin",
    "water droplets on body", "soaked body", "drenched body",
    "мокрая кожа", "влажная кожа", "мокрое тело", "мокрые волосы",
    "капли воды на коже", "капли воды на теле", "потная кожа",

    "adult woman", "young woman", "girl", "woman", "female", "man", "boy", "male",
    "blonde", "black hair", "brown hair", "red hair", "blue eyes", "green eyes",
    "large breasts", "small breasts", "curvy", "petite",
    "девушка", "девочка", "женщина", "мужчина", "мальчик", "блондин", "брюнет",
    "голубые глаза", "зеленые глаза", "карие глаза", "большая грудь", "маленькая грудь",
)


class PromptKnowledgeAutosortService:
    def __init__(
        self,
        project_root: str | Path | None = None,
        memory_store: MemoryStore | None = None,
    ) -> None:
        self.project_root = Path(project_root) if project_root else DATA_DIR.parent
        self.knowledge_dir = self.project_root / "data" / "prompt_knowledge"
        self.logs_dir = self.project_root / "data" / "logs"
        self.memory_store = memory_store or MemoryStore()

    def save_approved_knowledge(
        self,
        *,
        title: str,
        content: str,
        category: str,
        weight: int = 5,
        confidence: int = 50,
        source: str = "study",
        source_id: str = "",
    ) -> dict[str, Any]:
        clean_title = " ".join(str(title or "").split()).strip()
        clean_content = " ".join(str(content or "").split()).strip()
        clean_category = " ".join(str(category or "").split()).strip()
        result: dict[str, Any] = {
            "source": source,
            "source_id": source_id,
            "memory_saved": False,
            "prompt_entries": [],
            "review_entries": [],
        }
        if not clean_content:
            return result

        is_prompt_related = self._is_prompt_related(
            f"{clean_title} {clean_category} {clean_content}"
        )
        memory_category = "Промпты" if is_prompt_related else "Общее"
        memory_text = f"{clean_title}: {clean_content}" if clean_title else clean_content
        try:
            memory_id = self.memory_store.add(
                memory_category,
                memory_text[:420],
                importance=max(2, min(5, round(max(1, min(10, int(weight))) / 2))),
                source="auto",
            )
            result["memory_saved"] = True
            result["memory_id"] = memory_id
        except Exception as exc:
            result["memory_error"] = f"{type(exc).__name__}: {exc}"

        if not is_prompt_related:
            self._write_last(result)
            return result

        clauses = [
            " ".join(part.split()).strip(" .-•")
            for part in re.split(r"[\r\n;]+|(?<=[.!?])\s+", clean_content)
            if " ".join(part.split()).strip(" .-•")
        ]
        if not clauses:
            clauses = [clean_content]

        for index, clause in enumerate(clauses[:20], start=1):
            matched = self._classify(clause, clean_title, clean_category)
            if not matched:
                continue
            category_name, score = matched
            sensitive = self._contains_sensitive(clause)
            enabled = not sensitive
            entry_id = hashlib.sha1(
                f"{source}|{source_id}|{index}|{category_name}|{clause}".encode("utf-8")
            ).hexdigest()[:16]
            triggers = self._extract_triggers(clause, category_name)
            negative = clause if category_name == "negatives" else ""
            positive = "" if category_name == "negatives" else clause
            entry = {
                "id": f"yumiko_{source}_{entry_id}",
                "category": category_name,
                "triggers": triggers,
                "positive": positive,
                "negative": negative,
                "notes": f"Imported from {source}; confidence={int(confidence)}; score={score}",
                "priority": max(30, min(95, int(weight) * 9)),
                "enabled": enabled,
                "source": source,
                "source_id": source_id,
            }
            target = self.knowledge_dir / (
                f"{category_name}.jsonl" if enabled else "review_required.jsonl"
            )
            if self._append_unique(target, entry):
                key = "prompt_entries" if enabled else "review_entries"
                result[key].append(entry["id"])

        self._write_last(result)
        return result

    def _append_unique(self, path: Path, entry: dict[str, Any]) -> bool:
        path.parent.mkdir(parents=True, exist_ok=True)
        existing_ids: set[str] = set()
        if path.exists():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                try:
                    payload = json.loads(line)
                    if isinstance(payload, dict):
                        existing_ids.add(str(payload.get("id", "")))
                except json.JSONDecodeError:
                    continue
        if entry["id"] in existing_ids:
            return False
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return True

    def _classify(self, clause: str, title: str, category: str) -> tuple[str, int] | None:
        text = f"{clause} {title} {category}".casefold().replace("ё", "е")
        best: tuple[str, int] | None = None
        for name, cues in CATEGORY_RULES.items():
            score = sum(1 for cue in cues if cue.casefold().replace("ё", "е") in text)
            if score and (best is None or score > best[1]):
                best = (name, score)
        return best

    @staticmethod
    def _is_prompt_related(text: str) -> bool:
        folded = text.casefold().replace("ё", "е")
        return any(word.casefold().replace("ё", "е") in folded for word in PROMPT_WORDS)

    @staticmethod
    def _contains_sensitive(text: str) -> bool:
        folded = text.casefold().replace("ё", "е")
        if any(value.casefold().replace("ё", "е") in folded for value in SENSITIVE):
            return True
        return bool(re.search(r"\b\d{1,3}\s*(?:years? old|лет|года|год)\b", folded))

    @staticmethod
    def _extract_triggers(text: str, category: str) -> list[str]:
        folded = text.casefold().replace("ё", "е")
        result = [cue for cue in CATEGORY_RULES.get(category, ()) if cue.casefold().replace("ё", "е") in folded]
        return result[:8]

    def _write_last(self, result: dict[str, Any]) -> None:
        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            (self.logs_dir / "last_prompt_knowledge_autosort.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass

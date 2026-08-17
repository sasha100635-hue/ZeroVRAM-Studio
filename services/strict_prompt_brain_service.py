from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from services.brain_store import BrainEntry, BrainStore


_TECHNICAL_CATEGORY_WORDS = {
    "prompt", "prompting", "camera", "lens", "lighting", "light",
    "composition", "style", "quality", "environment", "background",
    "negative", "video", "motion", "render", "image", "visual",
    "промпт", "камера", "объектив", "свет", "освещение",
    "композиция", "стиль", "качество", "окружение", "фон",
    "негатив", "видео", "движение", "рендер", "изображение",
}

_TECHNICAL_CONTENT_WORDS = {
    "camera", "lens", "lighting", "light", "shadow", "composition",
    "framing", "depth", "perspective", "focus", "exposure", "contrast",
    "color grading", "render", "texture", "materials", "background",
    "environment", "negative prompt", "artifact", "quality", "motion",
    "temporal", "flicker", "morphing", "prompt", "workflow",
    "камера", "объектив", "свет", "освещение", "тень", "композиция",
    "кадр", "глубина", "перспектива", "фокус", "экспозиция", "контраст",
    "цветокоррекция", "рендер", "текстура", "материал", "фон",
    "окружение", "негативный промпт", "артефакт", "качество", "движение",
    "мерцание", "морфинг", "промпт", "воркфлоу",
}

_CATEGORY_CUES: dict[str, tuple[str, ...]] = {
    "camera": ("camera", "lens", "shot", "angle", "framing", "камера", "объектив", "ракурс", "кадр", "план"),
    "lighting": ("lighting", "light", "shadow", "backlight", "rim light", "свет", "освещение", "тень", "контров"),
    "composition": ("composition", "symmetry", "foreground", "background", "depth", "композиция", "симметрия", "передний план", "задний план", "глубина"),
    "style": ("style", "anime", "cinematic", "realistic", "illustration", "render", "стиль", "аниме", "кинематограф", "реализм", "иллюстрация", "рендер"),
    "environment": ("environment", "background", "interior", "exterior", "room", "street", "weather", "окружение", "фон", "интерьер", "комната", "улица", "погода"),
    "quality": ("quality", "artifact", "negative", "texture", "materials", "качество", "артефакт", "негатив", "текстура", "материал"),
    "motion": ("motion", "temporal", "flicker", "morphing", "movement", "движение", "мерцание", "морфинг"),
}

_SENSITIVE_PHRASES = (
    "wet skin", "moist skin", "damp skin", "wet body", "wet hair",
    "sweaty skin", "glistening skin", "water droplets on skin",
    "water droplets on body", "soaked body", "drenched body",
    "мокрая кожа", "влажная кожа", "мокрое тело", "мокрые волосы",
    "капли воды на коже", "капли воды на теле", "потная кожа",

    "yumiko", "юмико", "kira", "кира",
    "adult woman", "young woman", "adult girl", "young girl", "teen girl",
    "teenage girl", "little girl", "woman", "girl", "female", "man", "boy",
    "male", "blonde", "blond hair", "black hair", "brown hair", "red hair",
    "blue eyes", "green eyes", "brown eyes", "large breasts", "small breasts",
    "curvy", "petite", "slim body", "tall woman", "short woman",
    "взрослая женщина", "молодая женщина", "девушка", "девочка", "женщина",
    "мужчина", "мальчик", "блондин", "блондинка", "брюнет", "брюнетка",
    "рыжие волосы", "черные волосы", "светлые волосы", "голубые глаза",
    "зеленые глаза", "карие глаза", "большая грудь", "маленькая грудь",
    "пышная", "миниатюрная", "стройное тело",
)

_DROP_LINE_PREFIXES = (
    "good example", "bad example", "example", "avoid", "do not use",
    "пример", "хороший пример", "плохой пример", "избегай", "не используй",
)


@dataclass(frozen=True)
class StrictBrainResult:
    context: str
    titles: tuple[str, ...]
    accepted: tuple[dict[str, Any], ...]
    rejected: tuple[dict[str, Any], ...]

    def to_debug_dict(self) -> dict[str, Any]:
        return {
            "titles": list(self.titles),
            "accepted": list(self.accepted),
            "rejected": list(self.rejected),
        }


class StrictPromptBrainService:
    """Reads only technical prompt rules and blocks identity substitution."""

    def __init__(self, brain_store: BrainStore) -> None:
        self.brain_store = brain_store

    def build_context(
        self,
        query: str,
        *,
        limit: int = 4,
        max_chars: int = 2600,
    ) -> StrictBrainResult:
        clean_query = " ".join(str(query or "").split()).strip()
        query_norm = self._normalize(clean_query)
        relevant = self.brain_store.relevant(
            clean_query,
            limit=max(12, int(limit) * 4),
        )
        candidates = list(relevant)
        seen_ids = {entry.id for entry in candidates}
        for entry in self.brain_store.list(enabled="enabled"):
            if entry.id in seen_ids:
                continue
            if self._entry_matches_query(entry, query_norm):
                candidates.append(entry)
                seen_ids.add(entry.id)
        candidates.sort(
            key=lambda entry: (
                self._match_score(entry, query_norm),
                entry.weight,
                entry.updated_at,
            ),
            reverse=True,
        )
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        blocks: list[str] = []
        titles: list[str] = []
        used = 0

        for entry in candidates:
            reason = self._reject_reason(entry, query_norm)
            if reason:
                rejected.append({"id": entry.id, "title": entry.title, "reason": reason})
                continue
            content = self._sanitize_content(entry.content)
            if not content:
                rejected.append({"id": entry.id, "title": entry.title, "reason": "empty_after_sanitizing"})
                continue
            block = f"[{entry.category}; weight {entry.weight}] {entry.title}\nRule: {content}"
            remaining = max_chars - used
            if remaining <= 100:
                break
            if len(block) > remaining:
                block = block[:remaining].rstrip() + "…"
            blocks.append(block)
            titles.append(entry.title)
            accepted.append({
                "id": entry.id,
                "title": entry.title,
                "category": entry.category,
                "weight": entry.weight,
            })
            used += len(block) + 2
            if len(blocks) >= max(1, int(limit)):
                break

        context = ""
        if blocks:
            context = (
                "Strict technical Prompt Brain rules. Use them only as technique; "
                "never copy a subject, identity, age, gender, appearance, clothing, or pose.\n\n"
                + "\n\n".join(blocks)
            )
        return StrictBrainResult(
            context=context,
            titles=tuple(titles),
            accepted=tuple(accepted),
            rejected=tuple(rejected[:80]),
        )

    @classmethod
    def _entry_matches_query(cls, entry: BrainEntry, query_norm: str) -> bool:
        if cls._match_score(entry, query_norm) > 0:
            return True
        return False

    @classmethod
    def _match_score(cls, entry: BrainEntry, query_norm: str) -> int:
        entry_norm = cls._normalize(f"{entry.category} {entry.title} {entry.content}")
        score = 0
        for cues in _CATEGORY_CUES.values():
            query_hit = any(cls._normalize(cue) in query_norm for cue in cues)
            entry_hit = any(cls._normalize(cue) in entry_norm for cue in cues)
            if query_hit and entry_hit:
                score += 30
        query_tokens = {
            token for token in re.findall(r"[a-zа-я0-9_]{3,}", query_norm)
            if token not in {"prompt", "промпт", "image", "video", "изображение", "видео", "напиши", "составь", "сделай"}
        }
        entry_tokens = set(re.findall(r"[a-zа-я0-9_]{3,}", entry_norm))
        score += len(query_tokens & entry_tokens) * 5
        return score

    def _reject_reason(self, entry: BrainEntry, query_norm: str) -> str:
        category_norm = self._normalize(entry.category)
        combined_norm = self._normalize(f"{entry.title} {entry.content}")
        category_words = set(re.findall(r"[a-zа-я0-9_]+", category_norm))
        category_ok = bool(category_words & _TECHNICAL_CATEGORY_WORDS)
        content_ok = any(word in combined_norm for word in _TECHNICAL_CONTENT_WORDS)
        if not category_ok and not content_ok:
            return "not_technical_prompt_rule"

        for phrase in _SENSITIVE_PHRASES:
            phrase_norm = self._normalize(phrase)
            if phrase_norm in combined_norm and phrase_norm not in query_norm:
                return f"unrequested_sensitive:{phrase}"

        age_pattern = re.compile(
            r"\b(?:age\s*)?\d{1,3}\s*(?:years? old|лет|года|год)\b",
            flags=re.IGNORECASE,
        )
        for match in age_pattern.findall(combined_norm):
            if self._normalize(match) not in query_norm:
                return "unrequested_age"
        return ""

    @staticmethod
    def _sanitize_content(content: str) -> str:
        clean_lines: list[str] = []
        for raw in re.split(r"[\r\n]+", str(content or "")):
            line = " ".join(raw.split()).strip(" -*•\t")
            if not line:
                continue
            folded = line.casefold().replace("ё", "е")
            if folded.startswith(_DROP_LINE_PREFIXES):
                continue
            # Remove explicit labelled example tails even when embedded.
            line = re.split(
                r"(?i)\b(?:good example|bad example|example|пример|avoid|избегай)\s*[:—-]",
                line,
                maxsplit=1,
            )[0].strip()
            if line:
                clean_lines.append(line)
        result = " ".join(clean_lines)
        return result[:900].strip()

    @staticmethod
    def _normalize(value: str) -> str:
        return " ".join(str(value or "").casefold().replace("ё", "е").split())

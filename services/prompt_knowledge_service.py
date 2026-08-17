from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from app.paths import DATA_DIR


_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9_+-]{2,}")
_SPACE_RE = re.compile(r"\s+")

CATEGORY_ORDER = (
    "camera",
    "composition",
    "lighting",
    "environment",
    "style",
    "negatives",
    "poses",
    "clothing",
    "appearance",
    "body",
)

CATEGORY_CUES: dict[str, tuple[str, ...]] = {
    "camera": (
        "camera", "lens", "shot", "angle", "framing", "close-up",
        "portrait", "medium shot", "full body", "камера", "объектив",
        "ракурс", "кадр", "план", "портрет", "крупный", "средний",
        "полный рост",
    ),
    "composition": (
        "composition", "centering", "symmetry", "rule of thirds",
        "foreground", "background", "depth", "композиция", "симметрия",
        "центр", "передний план", "задний план", "глубина",
    ),
    "lighting": (
        "light", "lighting", "shadow", "rim light", "backlight",
        "soft light", "window light", "neon", "свет", "освещение",
        "тень", "контров", "мягкий свет", "свет из окна", "неон",
    ),
    "environment": (
        "room", "street", "forest", "city", "interior", "exterior",
        "background", "weather", "rain", "snow", "комната", "улица",
        "лес", "город", "интерьер", "фон", "погода", "дождь", "снег",
    ),
    "style": (
        "style", "anime", "cinematic", "realistic", "illustration",
        "watercolor", "3d", "render", "стиль", "аниме", "кинематограф",
        "реализм", "иллюстрация", "акварель", "рендер",
    ),
    "negatives": (
        "negative", "avoid", "without", "no ", "exclude", "негатив",
        "избег", "без ", "не добав", "исключ",
    ),
    "poses": (
        "pose", "sitting", "standing", "walking", "running", "looking",
        "hands", "gesture", "поза", "сидит", "стоит", "идет", "бежит",
        "смотрит", "руки", "жест",
    ),
    "clothing": (
        "clothes", "clothing", "outfit", "dress", "shirt", "jacket",
        "skirt", "pants", "shoes", "одежда", "наряд", "платье",
        "рубашка", "куртка", "юбка", "брюки", "обувь",
    ),
    "appearance": (
        "appearance", "hair", "eyes", "face", "skin", "ears", "tail",
        "внешность", "волос", "глаз", "лицо", "кожа", "уши", "хвост",
    ),
    "body": (
        "body", "build", "height", "proportions", "anatomy", "figure",
        "тело", "телосложение", "рост", "пропорции", "анатомия", "фигура",
    ),
}

SENSITIVE_PHRASES = (
    "wet skin", "moist skin", "damp skin", "wet body", "wet hair",
    "sweaty skin", "glistening skin", "water droplets on skin",
    "water droplets on body", "soaked body", "drenched body",
    "мокрая кожа", "влажная кожа", "мокрое тело", "мокрые волосы",
    "капли воды на коже", "капли воды на теле", "потная кожа",

    "adult woman", "young woman", "adult girl", "young girl", "teen girl",
    "teenage girl", "little girl", "woman", "girl", "female", "man", "boy",
    "male", "blonde", "blond hair", "black hair", "brown hair", "red hair",
    "blue eyes", "green eyes", "brown eyes", "large breasts", "small breasts",
    "curvy", "slim body", "petite body", "tall woman", "short woman",
    "взрослая женщина", "молодая женщина", "девушка", "девочка", "женщина",
    "мужчина", "мальчик", "блондин", "брюнет", "рыжие волосы",
    "голубые глаза", "зеленые глаза", "карие глаза", "большая грудь",
    "маленькая грудь", "пышная", "стройное тело", "миниатюрная",
)

IDENTITY_ALIASES: dict[str, tuple[str, ...]] = {
    "yumiko": ("юмико", "yumiko"),
}


@dataclass(frozen=True)
class PromptKnowledgeEntry:
    id: str
    category: str
    triggers: tuple[str, ...]
    positive: str
    negative: str
    notes: str
    priority: int
    enabled: bool
    source_file: str
    identity: str = ""


@dataclass(frozen=True)
class PromptKnowledgeSelection:
    request: str
    entries: tuple[PromptKnowledgeEntry, ...]
    rejected: tuple[dict[str, str], ...]
    identities: tuple[str, ...]

    @property
    def total_selected(self) -> int:
        return len(self.entries)

    def to_prompt_block(self) -> str:
        if not self.entries:
            return ""
        lines = [
            "Use only the relevant structured rules below.",
            "They are technical guidance, not permission to replace the requested subject.",
        ]
        for entry in self.entries:
            pieces = []
            if entry.positive:
                pieces.append(entry.positive)
            if entry.notes:
                pieces.append(entry.notes)
            text = " | ".join(piece for piece in pieces if piece).strip()
            if text:
                lines.append(f"- [{entry.category}] {text}")
        return "\n".join(lines)

    def negative_fragments(self, max_items: int = 12) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for entry in self.entries:
            for part in re.split(r"[,;\n]+", entry.negative):
                clean = " ".join(part.split()).strip(" .")
                key = clean.casefold()
                if clean and key not in seen:
                    seen.add(key)
                    result.append(clean)
                    if len(result) >= max(1, int(max_items)):
                        return result
        return result

    def to_debug_dict(self) -> dict[str, Any]:
        return {
            "request": self.request,
            "identities": list(self.identities),
            "total_selected": len(self.entries),
            "selected_ids": [entry.id for entry in self.entries],
            "selected": [
                {
                    "id": entry.id,
                    "category": entry.category,
                    "source_file": entry.source_file,
                    "identity": entry.identity,
                    "priority": entry.priority,
                }
                for entry in self.entries
            ],
            "rejected": list(self.rejected),
        }


class PromptKnowledgeService:
    """Fast, cached, strict prompt-knowledge router for Yumiko.

    Rules are selected only by an actual trigger/category match. Priority never
    makes an unrelated entry eligible. Character files are loaded only after an
    explicit name is present in the request.
    """

    def __init__(
        self,
        project_root: str | Path | None = None,
        knowledge_dir: str | Path | None = None,
    ) -> None:
        root = Path(project_root) if project_root else DATA_DIR.parent
        self.project_root = root
        self.knowledge_dir = (
            Path(knowledge_dir)
            if knowledge_dir
            else root / "data" / "prompt_knowledge"
        )
        self.characters_dir = self.knowledge_dir / "characters"
        self._cache_signature: tuple[tuple[str, int, int], ...] = ()
        self._cached_entries: tuple[PromptKnowledgeEntry, ...] = ()

    def select_for_request(
        self,
        request: str,
        *,
        max_per_category: int = 1,
        max_total: int = 6,
    ) -> PromptKnowledgeSelection:
        clean_request = " ".join(str(request or "").split()).strip()
        request_norm = self._normalize(clean_request)
        request_tokens = self._tokens(clean_request)
        identities = self._detect_identities(request_norm)
        entries = self._entries()
        ranked: list[tuple[int, int, int, PromptKnowledgeEntry]] = []
        rejected: list[dict[str, str]] = []

        for entry in entries:
            if not entry.enabled:
                continue
            if entry.identity and entry.identity not in identities:
                rejected.append({"id": entry.id, "reason": "identity_not_explicit"})
                continue

            score, matched = self._score_entry(
                entry,
                request_norm=request_norm,
                request_tokens=request_tokens,
                identities=identities,
            )
            if not matched:
                continue

            if self._has_unrequested_sensitive_content(
                entry,
                request_norm=request_norm,
                explicit_identity=bool(entry.identity and entry.identity in identities),
            ):
                rejected.append({"id": entry.id, "reason": "unrequested_sensitive_content"})
                continue

            category_index = (
                CATEGORY_ORDER.index(entry.category)
                if entry.category in CATEGORY_ORDER
                else len(CATEGORY_ORDER)
            )
            ranked.append((score, entry.priority, -category_index, entry))

        ranked.sort(key=lambda item: (item[0], item[1], item[2], item[3].id), reverse=True)
        selected: list[PromptKnowledgeEntry] = []
        per_category: dict[str, int] = {}
        safe_per_category = max(1, int(max_per_category))
        safe_total = max(1, int(max_total))
        for _score, _priority, _order, entry in ranked:
            if per_category.get(entry.category, 0) >= safe_per_category:
                continue
            selected.append(entry)
            per_category[entry.category] = per_category.get(entry.category, 0) + 1
            if len(selected) >= safe_total:
                break

        return PromptKnowledgeSelection(
            request=clean_request,
            entries=tuple(selected),
            rejected=tuple(rejected[:80]),
            identities=tuple(sorted(identities)),
        )

    def _entries(self) -> tuple[PromptKnowledgeEntry, ...]:
        files = self._knowledge_files()
        signature = tuple(
            (str(path), path.stat().st_mtime_ns, path.stat().st_size)
            for path in files
            if path.exists()
        )
        if signature == self._cache_signature:
            return self._cached_entries

        loaded: list[PromptKnowledgeEntry] = []
        for path in files:
            try:
                if path.suffix.casefold() == ".jsonl":
                    loaded.extend(self._load_jsonl(path))
                elif path.suffix.casefold() == ".json":
                    loaded.extend(self._load_character_json(path))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
        self._cache_signature = signature
        self._cached_entries = tuple(loaded)
        return self._cached_entries

    def _knowledge_files(self) -> list[Path]:
        files: list[Path] = []
        if self.knowledge_dir.exists():
            files.extend(sorted(self.knowledge_dir.glob("*.jsonl")))
        if self.characters_dir.exists():
            files.extend(sorted(self.characters_dir.glob("*.json")))
        return files

    def _load_jsonl(self, path: Path) -> list[PromptKnowledgeEntry]:
        result: list[PromptKnowledgeEntry] = []
        for index, raw_line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            payload = json.loads(line)
            if isinstance(payload, dict):
                result.append(self._entry_from_payload(payload, path, index))
        return result

    def _load_character_json(self, path: Path) -> list[PromptKnowledgeEntry]:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        identity = path.stem.casefold()
        raw_entries: Iterable[Any]
        if isinstance(payload, dict) and isinstance(payload.get("entries"), list):
            raw_entries = payload["entries"]
        elif isinstance(payload, list):
            raw_entries = payload
        elif isinstance(payload, dict):
            raw_entries = [payload]
        else:
            return []
        result: list[PromptKnowledgeEntry] = []
        for index, raw in enumerate(raw_entries, start=1):
            if not isinstance(raw, dict):
                continue
            item = dict(raw)
            item.setdefault("identity", identity)
            result.append(self._entry_from_payload(item, path, index))
        return result

    def _entry_from_payload(
        self,
        payload: dict[str, Any],
        path: Path,
        index: int,
    ) -> PromptKnowledgeEntry:
        category = self._canonical_category(
            str(payload.get("category") or path.stem)
        )
        triggers_value = payload.get("triggers", [])
        if isinstance(triggers_value, str):
            triggers = (triggers_value.strip(),) if triggers_value.strip() else ()
        elif isinstance(triggers_value, (list, tuple)):
            triggers = tuple(
                " ".join(str(value).split()).strip()
                for value in triggers_value
                if " ".join(str(value).split()).strip()
            )
        else:
            triggers = ()
        positive = str(payload.get("positive", payload.get("content", ""))).strip()
        negative = str(payload.get("negative", "")).strip()
        notes = str(payload.get("notes", "")).strip()
        raw_id = str(payload.get("id", "")).strip()
        if not raw_id:
            digest = hashlib.sha1(
                f"{path}|{index}|{category}|{positive}|{negative}".encode("utf-8")
            ).hexdigest()[:12]
            raw_id = f"{path.stem}_{digest}"
        identity = str(payload.get("identity", "")).strip().casefold()
        return PromptKnowledgeEntry(
            id=raw_id,
            category=category,
            triggers=triggers,
            positive=positive,
            negative=negative,
            notes=notes,
            priority=max(0, min(100, int(payload.get("priority", 50) or 50))),
            enabled=bool(payload.get("enabled", True)),
            source_file=str(path),
            identity=identity,
        )

    def _score_entry(
        self,
        entry: PromptKnowledgeEntry,
        *,
        request_norm: str,
        request_tokens: set[str],
        identities: set[str],
    ) -> tuple[int, bool]:
        score = 0
        matched = False

        if entry.identity and entry.identity in identities:
            score += 120
            matched = True

        for trigger in entry.triggers:
            trigger_norm = self._normalize(trigger)
            if not trigger_norm:
                continue
            if trigger_norm in request_norm:
                score += 80 + min(30, len(trigger_norm))
                matched = True
            else:
                overlap = len(self._tokens(trigger) & request_tokens)
                if overlap:
                    score += overlap * 18
                    matched = True

        cues = CATEGORY_CUES.get(entry.category, ())
        cue_hits = sum(1 for cue in cues if self._normalize(cue) in request_norm)
        if cue_hits:
            score += cue_hits * 14
            matched = True

        entry_tokens = self._tokens(" ".join((entry.positive, entry.notes)))
        overlap = len(entry_tokens & request_tokens)
        if overlap:
            score += overlap * 7
            matched = True

        # Sensitive categories require a concrete match, never a category-only
        # priority bonus. This blocks generic appearance/body replacement.
        if entry.category in {"appearance", "body", "clothing", "poses"}:
            concrete = bool(entry.identity and entry.identity in identities)
            concrete = concrete or any(
                self._normalize(trigger) in request_norm
                for trigger in entry.triggers
                if self._normalize(trigger)
            )
            concrete = concrete or overlap >= 2
            if not concrete:
                return 0, False

        if not matched:
            return 0, False
        score += min(20, max(0, entry.priority // 5))
        return score, True

    def _has_unrequested_sensitive_content(
        self,
        entry: PromptKnowledgeEntry,
        *,
        request_norm: str,
        explicit_identity: bool,
    ) -> bool:
        if explicit_identity:
            return False
        text_norm = self._normalize(" ".join((entry.positive, entry.negative, entry.notes)))
        for phrase in SENSITIVE_PHRASES:
            phrase_norm = self._normalize(phrase)
            if phrase_norm and phrase_norm in text_norm and phrase_norm not in request_norm:
                return True
        age_match = re.search(r"\b(?:age\s*)?(\d{1,3})(?:\s*(?:years? old|лет|года|год))\b", text_norm)
        if age_match and age_match.group(0) not in request_norm:
            return True
        return False

    @staticmethod
    def _canonical_category(value: str) -> str:
        clean = value.strip().casefold().replace(" ", "_")
        aliases = {
            "pose": "poses",
            "posing": "poses",
            "light": "lighting",
            "negative": "negatives",
            "negative_prompt": "negatives",
            "outfit": "clothing",
            "character": "appearance",
        }
        return aliases.get(clean, clean or "style")

    @staticmethod
    def _normalize(value: str) -> str:
        return _SPACE_RE.sub(" ", str(value or "").casefold().replace("ё", "е")).strip()

    @staticmethod
    def _tokens(value: str) -> set[str]:
        return {
            token.casefold().replace("ё", "е")
            for token in _TOKEN_RE.findall(str(value or ""))
        }

    @staticmethod
    def _detect_identities(request_norm: str) -> set[str]:
        result: set[str] = set()
        for identity, aliases in IDENTITY_ALIASES.items():
            for alias in aliases:
                pattern = rf"(?<![\w]){re.escape(alias.casefold())}(?![\w])"
                if re.search(pattern, request_norm, flags=re.IGNORECASE):
                    result.add(identity)
                    break
        return result

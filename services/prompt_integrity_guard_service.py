from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.paths import DATA_DIR

_SPACE = re.compile(r"\s+")

# These patterns are never invented when the source request does not contain
# the same idea. Yumiko/Юмико is not treated as an age or a generic woman.
_DEMOGRAPHIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?i)\b(?:a|an|the)?\s*(?:very\s+)?(?:young|adult|mature|older|elderly|middle[- ]aged|teen(?:age)?|little)\s+"
        r"(?:woman|female|girl|lady|man|male|boy)\b"
    ),
    re.compile(r"(?i)\b(?:woman|female|girl|lady|man|male|boy)\b"),
    re.compile(
        r"(?i)\b(?:юная|молодая|взрослая|зрелая|пожилая|маленькая)\s+"
        r"(?:женщина|девушка|девочка|мужчина|мальчик)\b"
    ),
    re.compile(r"(?i)\b(?:женщина|девушка|девочка|мужчина|мальчик)\b"),
)

_AGE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:age\s*[:=]?\s*)?\d{1,3}\s*(?:years? old|yo|y/o)\b"),
    re.compile(r"(?i)\b\d{1,3}\s*(?:лет|года|год)\b"),
    re.compile(r"(?i)\b(?:teenager|teenage|minor|child|kid)\b"),
)

_APPEARANCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:with\s+)?(?:bright\s+|deep\s+|large\s+|small\s+)?(?:blue|green|brown|hazel|gray|grey|red|golden|violet)\s+eyes\b"),
    re.compile(r"(?i)\b(?:with\s+)?(?:long|short|wavy|curly|straight)?\s*(?:blonde|blond|black|brown|red|pink|white|silver|blue|green)\s+hair\b"),
    re.compile(r"(?i)\b(?:blonde|blond|brunette|red[- ]haired)\b"),
    re.compile(r"(?i)\b(?:large|small|huge|full)\s+breasts?\b"),
    re.compile(r"(?i)\b(?:curvy|petite|slim|athletic|voluptuous)\s+(?:body|figure|build)\b"),
    re.compile(r"(?i)\b(?:голубые|зел[её]ные|карие|серые|золотые)\s+глаза\b"),
    re.compile(r"(?i)\b(?:светлые|ч[её]рные|каштановые|рыжие|розовые|белые|серебряные)\s+волосы\b"),
    re.compile(r"(?i)\b(?:блондинка|брюнетка|рыжеволосая)\b"),
    re.compile(r"(?i)\b(?:большая|маленькая|пышная)\s+грудь\b"),
    re.compile(r"(?i)\b(?:стройное|пышное|миниатюрное|атлетичное)\s+(?:тело|телосложение)\b"),
)

_WET_BODY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:with\s+)?(?:wet|moist|damp|soaked|drenched|sweaty|slick|glistening)\s+(?:skin|body|face|hair|clothes|clothing|fabric)\b"),
    re.compile(r"(?i)\b(?:water|sweat)\s+(?:droplets?|beads?)\s+(?:on\s+)?(?:her|his|the)?\s*(?:skin|body|face|hair)\b"),
    re.compile(r"(?i)\b(?:skin|body|face|hair)\s+(?:covered|coated)\s+in\s+(?:water|sweat|moisture)\b"),
    re.compile(r"(?i)\b(?:с\s+)?(?:мокр(?:ой|ая|ое|ыми?)|влажн(?:ой|ая|ое|ыми?)|промокш(?:ей|ая|ее|ими?)|потн(?:ой|ая|ое|ыми?)|блестящ(?:ей|ая|ее|ими?))\s+(?:кож(?:ей|а|у)|тел(?:ом|о)|лиц(?:ом|о)|волос(?:ами|ы)|одежд(?:ой|а|у))\b"),
    re.compile(r"(?i)\b(?:капли|бусины)\s+(?:воды|пота)\s+на\s+(?:коже|теле|лице|волосах)\b"),
)

_WATER_ENV_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bunderwater\b"),
    re.compile(r"(?i)\b(?:in|under|beneath)\s+(?:the\s+)?water\b"),
    re.compile(r"(?i)\b(?:(?:in|at|by|near)\s+(?:a|the)\s+)?(?:swimming\s+pool|pool|poolside|ocean|sea|lake|river|rain[- ]soaked|wet surfaces?)\b"),
    re.compile(r"(?i)\b(?:под\s+водой|в\s+воде|бассейн|океан|море|озеро|река|мокрые\s+поверхности)\b"),
)

_SOURCE_DEMOGRAPHIC_CUES = (
    "woman", "female", "girl", "lady", "man", "male", "boy",
    "женщина", "девушка", "девочка", "мужчина", "мальчик",
)
_SOURCE_AGE_CUES = (
    "years old", "year old", "лет", "года", "год", "adult", "young",
    "mature", "older", "elderly", "teen", "child", "взросл", "молод",
    "юная", "зрел", "пожил", "ребен", "подрост",
)
_SOURCE_APPEARANCE_CUES = (
    "hair", "eyes", "skin", "face", "breast", "body", "figure", "build", "blonde",
    "brunette", "волос", "глаз", "кож", "лиц", "груд", "тело", "фигура", "телослож",
    "блондин", "брюнет",
)
_SOURCE_WET_BODY_CUES = (
    "wet skin", "moist skin", "damp skin", "wet body", "wet hair",
    "sweaty skin", "water droplets", "мокр", "влажн", "промок",
    "потн", "капли воды", "капли пота",
)
_SOURCE_WATER_ENV_CUES = (
    "underwater", "in water", "pool", "ocean", "sea", "lake", "river",
    "rain", "water", "под водой", "в воде", "бассейн", "океан", "море",
    "озеро", "река", "дожд", "вод",
)


@dataclass(frozen=True)
class PromptIntegrityResult:
    text: str
    changed: bool
    violations: tuple[str, ...]
    replacements: tuple[dict[str, str], ...]
    fallback_used: bool

    def to_debug_dict(self) -> dict[str, Any]:
        return {
            "changed": self.changed,
            "violations": list(self.violations),
            "replacements": list(self.replacements),
            "fallback_used": self.fallback_used,
            "final_text": self.text,
        }


class PromptIntegrityGuardService:
    """Deterministic guard against hidden prompt substitution.

    It never invents an age, generic woman/girl, appearance, wet body, or water
    scene. When the source explicitly asks for a protected detail, that detail
    remains allowed. The stored Yumiko persona is not edited.
    """

    def __init__(self, *, project_root: str | Path | None = None) -> None:
        self.project_root = Path(project_root) if project_root else DATA_DIR.parent

    def protect(
        self,
        candidate: str,
        *,
        source: str,
        fallback: str = "",
        log_name: str = "last_prompt_integrity_guard.json",
    ) -> PromptIntegrityResult:
        import re as _re

        original = str(candidate or "").strip()
        source_text = str(source or "").strip()
        fallback_text = str(fallback or "").strip()
        value = original or fallback_text or source_text

        water_pattern = (
            r"(?i)(?:"
            r"\b(?:wet(?:ness)?|soaked|drenched|dripping|moist|sweaty|sweat|"
            r"water|underwater|rain(?:y|ing)?|raindrops?|droplets?|shower|"
            r"bathtub|bath|pool|ocean|sea|river|lake|waterfall|"
            r"splash(?:ing)?|liquid|slime)\b"
            r"|мокр\w*|влажн\w*|капл\w*|вод(?:а|ы|е|у|ой|ою)\b|"
            r"под\s+водой|дожд\w*|бассейн\w*|душ\w*|ванн\w*|"
            r"мор(?:е|я|ем|ю|ской|ская|ское|ские)\b|океан\w*|"
            r"рек(?:а|и|е|у|ой)\b|озер\w*|водопад\w*|"
            r"брызг\w*|потн\w*|пот\b|слиз\w*"
            r")"
        )

        aunt_pattern = (
            r"(?i)(?:"
            r"\b(?:aunt(?:ie|y)?|older\s+woman|elderly\s+woman|"
            r"old\s+woman|middle[- ]aged\s+woman|aged\s+woman|"
            r"mature\s+woman|grandmother|granny|matron)\b"
            r"|т[её]тк\w*|т[её]т[яи]\w*|пожил\w*(?:\s+женщин\w*)?|"
            r"старух\w*|бабушк\w*|"
            r"женщин\w*\s+средн\w*\s+лет|зрел\w*\s+женщин\w*"
            r")"
        )

        negation_pattern = (
            r"(?i)(?:"
            r"\bno\b|\bnot\b|\bwithout\b|\bavoid\b|\bexclude\b|"
            r"\bdry\b|\bбез\b|\bне\b|\bникак\w*\b|\bсух\w*\b"
            r")"
        )

        def explicitly_requested(text: str, pattern: str) -> bool:
            for match in _re.finditer(pattern, text):
                prefix = text[max(0, match.start() - 48):match.start()]
                tail = prefix.splitlines()[-1]
                tail = _re.split(r"[.;!?]", tail)[-1]
                if _re.search(negation_pattern, tail):
                    continue
                return True
            return False

        def remove_category(
            text: str,
            pattern: str,
        ) -> tuple[str, int]:
            wrapped = rf"(?i)(?:\s*,\s*)?(?:{pattern})(?:\s*,\s*)?"
            cleaned, count = _re.subn(wrapped, ", ", text)
            cleaned = _re.sub(r"\s*,\s*,+", ", ", cleaned)
            cleaned = _re.sub(r"(^\s*,\s*|\s*,\s*$)", "", cleaned)
            cleaned = _re.sub(r"[ \t]{2,}", " ", cleaned)
            cleaned = _re.sub(r"\s+([.;:])", r"\1", cleaned)
            return cleaned.strip(), count

        violations: list[str] = []
        replacements: list[str] = []

        if value and not explicitly_requested(source_text, water_pattern):
            value, removed = remove_category(value, water_pattern)
            if removed:
                violations.append("unrequested_water_or_wetness")
                replacements.append(
                    f"removed {removed} unrequested water/wetness fragment(s)"
                )

        if value and not explicitly_requested(source_text, aunt_pattern):
            value, removed = remove_category(value, aunt_pattern)
            if removed:
                violations.append("unrequested_aunt_or_older_woman")
                replacements.append(
                    f"removed {removed} unrequested aunt/older-woman fragment(s)"
                )

        if not value:
            value = source_text or fallback_text or original

        result = PromptIntegrityResult(
            text=value,
            changed=value != original,
            violations=tuple(violations),
            replacements=tuple(replacements),
            fallback_used=not bool(original),
        )

        try:
            self._write_debug(
                log_name,
                source_text,
                original,
                result,
            )
        except Exception:
            pass

        return result

    @staticmethod
    def contains_known_contamination(text: str) -> tuple[str, ...]:
        clean = str(text or "")
        reasons: list[str] = []
        groups = (
            ("age", _AGE_PATTERNS),
            ("demographic", _DEMOGRAPHIC_PATTERNS),
            ("appearance", _APPEARANCE_PATTERNS),
            ("wet_body", _WET_BODY_PATTERNS),
        )
        for reason, patterns in groups:
            if any(pattern.search(clean) for pattern in patterns):
                reasons.append(reason)
        return tuple(reasons)

    @staticmethod
    def _apply_patterns(
        text: str,
        patterns: tuple[re.Pattern[str], ...],
        *,
        replacement: str,
        reason: str,
        violations: list[str],
        replacements: list[dict[str, str]],
    ) -> str:
        result = text
        for pattern in patterns:
            while True:
                match = pattern.search(result)
                if match is None:
                    break
                old = match.group(0)
                result = result[:match.start()] + replacement + result[match.end():]
                violations.append(reason)
                replacements.append({"reason": reason, "removed": old, "replacement": replacement})
        return result

    @staticmethod
    def _clean(text: str) -> str:
        value = str(text or "")
        value = re.sub(r"(?i)\b(?:a|an)\s+Yumiko\b", "Yumiko", value)
        value = re.sub(r"(?i)\bthe\s+the requested subject\b", "the requested subject", value)
        value = re.sub(r"\s+([,.;:])", r"\1", value)
        value = re.sub(r"([,;])\s*([,;])", r"\1", value)
        value = re.sub(r"(?:,\s*){2,}", ", ", value)
        value = re.sub(r"\s{2,}", " ", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
        return value.strip(" ,;\n\t")

    @staticmethod
    def _normalize(value: str) -> str:
        return _SPACE.sub(" ", str(value or "").casefold().replace("ё", "е")).strip()

    @staticmethod
    def _contains_any(text: str, cues: tuple[str, ...]) -> bool:
        return any(cue.casefold().replace("ё", "е") in text for cue in cues)

    def _write_debug(
        self,
        log_name: str,
        source: str,
        candidate: str,
        result: PromptIntegrityResult,
    ) -> None:
        try:
            logs_dir = self.project_root / "data" / "logs"
            logs_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "source": source,
                "candidate": candidate,
                **result.to_debug_dict(),
            }
            (logs_dir / log_name).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass

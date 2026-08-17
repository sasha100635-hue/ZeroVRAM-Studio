from __future__ import annotations

# YUMIKO_VISUAL_PROMPT_MEMORY_V1

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import DATA_DIR
from services.prompt_blueprint_service import (
    PROMPT_POSITION_ORDER,
)


VISUAL_MEMORY_DB = (
    DATA_DIR
    / "visual_prompt_knowledge"
    / "visual_rules.sqlite3"
)

LEARNING_DB = (
    DATA_DIR
    / "learning"
    / "yumiko_learning.db"
)

ALLOWED_FIELDS = tuple(
    PROMPT_POSITION_ORDER
) + (
    "negative_prompt",
)


@dataclass(frozen=True)
class VisualRule:
    id: int
    rule_text: str
    category: str
    blueprint_fields: tuple[str, ...]
    keywords: tuple[str, ...]
    source_topic: str
    strength: int


class VisualPromptKnowledgeService:
    FIELD_RULES = (
        (
            (
                "пор",
                "микротекстур",
                "текстур кожи",
                "skin pore",
                "skin texture",
                "natural skin",
            ),
            (
                "appearance",
                "rendering",
                "quality",
                "negative_prompt",
            ),
            "appearance",
        ),
        (
            (
                "волос",
                "пряд",
                "hair strand",
                "hair texture",
                "flyaway hair",
            ),
            (
                "appearance",
                "rendering",
                "quality",
                "negative_prompt",
            ),
            "appearance",
        ),
        (
            (
                "пот",
                "влажност",
                "капл",
                "sweat",
                "wet skin",
                "droplet",
            ),
            (
                "appearance",
                "objects",
                "foreground",
                "lighting",
                "rendering",
            ),
            "moisture",
        ),
        (
            (
                "дерев",
                "растени",
                "листв",
                "ветв",
                "tree",
                "plant",
                "foliage",
                "leaf",
            ),
            (
                "objects",
                "location",
                "foreground",
                "middle_ground",
                "background",
                "rendering",
            ),
            "environment",
        ),
        (
            (
                "вод",
                "дожд",
                "луж",
                "река",
                "море",
                "water",
                "rain",
                "river",
                "puddle",
            ),
            (
                "objects",
                "location",
                "foreground",
                "middle_ground",
                "background",
                "lighting",
                "rendering",
            ),
            "water",
        ),
        (
            (
                "туман",
                "дымк",
                "дым",
                "fog",
                "mist",
                "haze",
                "smoke",
            ),
            (
                "foreground",
                "middle_ground",
                "background",
                "lighting",
                "depth_of_field",
                "rendering",
            ),
            "atmosphere",
        ),
        (
            (
                "ткан",
                "текстил",
                "материал",
                "складк",
                "шёлк",
                "шелк",
                "fabric",
                "textile",
                "cloth",
                "fold",
                "silk",
            ),
            (
                "clothing",
                "objects",
                "rendering",
                "quality",
            ),
            "materials",
        ),
        (
            (
                "металл",
                "сталь",
                "хром",
                "metal",
                "steel",
                "chrome",
            ),
            (
                "objects",
                "lighting",
                "rendering",
                "quality",
            ),
            "materials",
        ),
        (
            (
                "стекл",
                "прозрач",
                "отражен",
                "преломлен",
                "glass",
                "transparent",
                "reflection",
                "refraction",
            ),
            (
                "objects",
                "foreground",
                "background",
                "lighting",
                "rendering",
                "quality",
            ),
            "materials",
        ),
        (
            (
                "освещ",
                "свет",
                "тень",
                "блик",
                "lighting",
                "light",
                "shadow",
                "highlight",
            ),
            (
                "lighting",
                "color_palette",
                "rendering",
            ),
            "lighting",
        ),
        (
            (
                "композиц",
                "кадр",
                "ракурс",
                "перспектив",
                "composition",
                "framing",
                "camera angle",
                "perspective",
            ),
            (
                "composition",
                "framing",
                "camera_position",
                "camera_angle",
                "distance_and_zoom",
            ),
            "composition",
        ),
        (
            (
                "фокус",
                "резкост",
                "боке",
                "focus",
                "depth of field",
                "bokeh",
            ),
            (
                "focus",
                "depth_of_field",
                "quality",
            ),
            "focus",
        ),
        (
            (
                "рендер",
                "детализац",
                "качество",
                "артефакт",
                "render",
                "detail",
                "quality",
                "artifact",
            ),
            (
                "rendering",
                "quality",
                "negative_prompt",
            ),
            "rendering",
        ),
    )

    STOP_WORDS = {
        "как",
        "для",
        "или",
        "при",
        "это",
        "этот",
        "эта",
        "также",
        "через",
        "нужно",
        "можно",
        "должен",
        "должна",
        "должны",
        "изображение",
        "изображения",
        "промпт",
        "промпта",
        "prompt",
        "image",
        "with",
        "from",
        "this",
        "that",
        "using",
        "should",
    }

    def __init__(
        self,
        db_path: Path = VISUAL_MEMORY_DB,
        learning_db_path: Path = LEARNING_DB,
    ) -> None:
        self.db_path = Path(db_path)
        self.learning_db_path = Path(
            learning_db_path
        )

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._initialize()

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.db_path
        )

        connection.row_factory = sqlite3.Row

        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS visual_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT NOT NULL UNIQUE,
                    rule_text TEXT NOT NULL,
                    normalized_text TEXT NOT NULL,
                    category TEXT NOT NULL,
                    blueprint_fields_json TEXT NOT NULL,
                    keywords_json TEXT NOT NULL,
                    source_topic TEXT NOT NULL DEFAULT '',
                    source_session_id INTEGER,
                    strength INTEGER NOT NULL DEFAULT 1,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS
                    idx_visual_rules_active
                    ON visual_rules(
                        active,
                        category,
                        strength DESC
                    );
                """
            )

    @staticmethod
    def _normalize(text: str) -> str:
        clean = " ".join(
            str(text or "").split()
        ).casefold()

        clean = clean.replace("ё", "е")

        clean = re.sub(
            r"[^a-zа-я0-9_ -]+",
            " ",
            clean,
        )

        return " ".join(clean.split())

    @classmethod
    def _tokens(
        cls,
        text: str,
    ) -> tuple[str, ...]:
        normalized = cls._normalize(text)

        values = {
            token
            for token in re.findall(
                r"[a-zа-я0-9_]{3,}",
                normalized,
            )
            if token not in cls.STOP_WORDS
        }

        return tuple(sorted(values))

    @classmethod
    def _reject_reason(
        cls,
        rule_text: str,
        source_topic: str,
    ) -> str:
        combined = cls._normalize(
            rule_text
            + " "
            + source_topic
        )

        identity_markers = (
            "юмико",
            "yumiko",
            "лика",
            "lika",
            "кира",
            "kira",
            "сакура",
            "sakura",
            "identity",
            "идентичност",
            "канон",
            "canon",
            "имя персонажа",
            "character identity",
            "character profile",
            "конкретного персонажа",
            "конкретный персонаж",
        )

        if any(
            marker in combined
            for marker in identity_markers
        ):
            return "identity_or_canon"

        if re.search(
            (
                r"\b\d{1,3}\s*"
                r"(?:лет|год(?:а|ов)?|years?|yo)\b"
            ),
            combined,
        ):
            return "age"

        gender_markers = (
            "мужской пол",
            "женский пол",
            "gender",
            "male character",
            "female character",
            "boy character",
            "girl character",
        )

        if any(
            marker in combined
            for marker in gender_markers
        ):
            return "gender"

        return ""

    @classmethod
    def classify(
        cls,
        rule_text: str,
        source_topic: str = "",
    ) -> tuple[str, tuple[str, ...]]:
        content = cls._normalize(rule_text)
        topic = cls._normalize(source_topic)

        fields: list[str] = []
        categories: list[str] = []

        for markers, mapped_fields, category in cls.FIELD_RULES:
            if any(
                marker in content
                for marker in markers
            ):
                categories.append(category)

                for field in mapped_fields:
                    if (
                        field in ALLOWED_FIELDS
                        and field not in fields
                    ):
                        fields.append(field)

        if not fields:
            for markers, mapped_fields, category in cls.FIELD_RULES:
                if any(
                    marker in topic
                    for marker in markers
                ):
                    categories.append(category)

                    for field in mapped_fields:
                        if (
                            field in ALLOWED_FIELDS
                            and field not in fields
                        ):
                            fields.append(field)

        if not fields:
            fields.extend(
                (
                    "rendering",
                    "quality",
                )
            )

        category = (
            categories[0]
            if categories
            else "visual"
        )

        return category, tuple(fields)

    def save_rule(
        self,
        rule_text: str,
        *,
        source_topic: str = "",
        source_session_id: int | None = None,
    ) -> str:
        clean = " ".join(
            str(rule_text or "").split()
        ).strip()

        if len(clean) < 18:
            return "rejected"

        if self._reject_reason(
            clean,
            source_topic,
        ):
            return "rejected"

        category, fields = self.classify(
            clean,
            source_topic,
        )

        normalized = self._normalize(clean)

        fingerprint = hashlib.sha256(
            (
                normalized
                + "|"
                + "|".join(fields)
            ).encode("utf-8")
        ).hexdigest()

        keywords = self._tokens(
            clean
            + " "
            + source_topic
        )

        now = self._utc_now()

        with self._connect() as connection:
            existing = connection.execute(
                """
                SELECT id
                FROM visual_rules
                WHERE fingerprint = ?
                """,
                (fingerprint,),
            ).fetchone()

            if existing is not None:
                connection.execute(
                    """
                    UPDATE visual_rules
                    SET
                        strength = strength + 1,
                        active = 1,
                        source_topic = ?,
                        source_session_id = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        str(source_topic),
                        source_session_id,
                        now,
                        int(existing["id"]),
                    ),
                )

                return "reinforced"

            connection.execute(
                """
                INSERT INTO visual_rules(
                    fingerprint,
                    rule_text,
                    normalized_text,
                    category,
                    blueprint_fields_json,
                    keywords_json,
                    source_topic,
                    source_session_id,
                    strength,
                    active,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?)
                """,
                (
                    fingerprint,
                    clean,
                    normalized,
                    category,
                    json.dumps(
                        fields,
                        ensure_ascii=False,
                    ),
                    json.dumps(
                        keywords,
                        ensure_ascii=False,
                    ),
                    str(source_topic),
                    source_session_id,
                    now,
                    now,
                ),
            )

        return "new"

    def import_study_session(
        self,
        session_id: int,
        topic: str,
    ) -> dict[str, int]:
        report = {
            "new": 0,
            "reinforced": 0,
            "rejected": 0,
        }

        if not self.learning_db_path.exists():
            raise FileNotFoundError(
                "База Topic Study не найдена: "
                + str(self.learning_db_path)
            )

        connection = sqlite3.connect(
            self.learning_db_path
        )

        connection.row_factory = sqlite3.Row

        try:
            columns = {
                str(row["name"])
                for row in connection.execute(
                    "PRAGMA table_info(study_candidates)"
                ).fetchall()
            }

            selected_columns = [
                name
                for name in (
                    "title",
                    "content",
                )
                if name in columns
            ]

            if not selected_columns:
                raise RuntimeError(
                    "В study_candidates нет title/content."
                )

            rows = connection.execute(
                (
                    "SELECT "
                    + ", ".join(selected_columns)
                    + " FROM study_candidates "
                    + "WHERE session_id = ? "
                    + "ORDER BY id"
                ),
                (int(session_id),),
            ).fetchall()

        finally:
            connection.close()

        for row in rows:
            keys = set(row.keys())

            title = (
                str(row["title"]).strip()
                if "title" in keys
                else ""
            )

            content = (
                str(row["content"]).strip()
                if "content" in keys
                else ""
            )

            rule_text = content or title

            state = self.save_rule(
                rule_text,
                source_topic=topic,
                source_session_id=int(
                    session_id
                ),
            )

            report[state] += 1

        return report

    def total_count(self) -> int:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) AS amount
                FROM visual_rules
                WHERE active = 1
                """
            ).fetchone()

        return int(
            row["amount"]
            if row is not None
            else 0
        )

    def select_for_request(
        self,
        request: str,
        *,
        max_total: int = 18,
        max_per_field: int = 2,
    ) -> tuple[VisualRule, ...]:
        request_tokens = set(
            self._tokens(request)
        )

        if not request_tokens:
            return ()

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM visual_rules
                WHERE active = 1
                ORDER BY strength DESC, id DESC
                """
            ).fetchall()

        ranked: list[
            tuple[int, VisualRule]
        ] = []

        for row in rows:
            try:
                fields = tuple(
                    str(value)
                    for value in json.loads(
                        row[
                            "blueprint_fields_json"
                        ]
                    )
                    if str(value)
                    in ALLOWED_FIELDS
                )

                keywords = tuple(
                    str(value)
                    for value in json.loads(
                        row["keywords_json"]
                    )
                )

            except (
                TypeError,
                ValueError,
                json.JSONDecodeError,
            ):
                continue

            overlap = len(
                request_tokens.intersection(
                    keywords
                )
            )

            if overlap <= 0:
                continue

            rule = VisualRule(
                id=int(row["id"]),
                rule_text=str(
                    row["rule_text"]
                ),
                category=str(
                    row["category"]
                ),
                blueprint_fields=fields,
                keywords=keywords,
                source_topic=str(
                    row["source_topic"]
                ),
                strength=int(
                    row["strength"]
                ),
            )

            ranked.append(
                (
                    overlap + rule.strength,
                    rule,
                )
            )

        ranked.sort(
            key=lambda item: (
                -item[0],
                -item[1].strength,
                item[1].id,
            )
        )

        selected: list[VisualRule] = []
        field_counts: dict[str, int] = {}

        for _score, rule in ranked:
            if len(selected) >= max(
                1,
                int(max_total),
            ):
                break

            usable = any(
                field_counts.get(field, 0)
                < max(
                    1,
                    int(max_per_field),
                )
                for field
                in rule.blueprint_fields
            )

            if not usable:
                continue

            selected.append(rule)

            for field in rule.blueprint_fields:
                field_counts[field] = (
                    field_counts.get(
                        field,
                        0,
                    )
                    + 1
                )

        return tuple(selected)

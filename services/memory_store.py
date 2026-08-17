from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from app.paths import DATA_DIR


MEMORY_DB = DATA_DIR / "memory" / "yumiko_memory.db"

NAMESPACE_GLOBAL = "GLOBAL"
NAMESPACE_SOCIAL = "SOCIAL"
NAMESPACE_PROJECTS = "PROJECTS"
NAMESPACE_PROMPTS = "PROMPTS"

MEMORY_NAMESPACES = (
    NAMESPACE_GLOBAL,
    NAMESPACE_SOCIAL,
    NAMESPACE_PROJECTS,
    NAMESPACE_PROMPTS,
)

STOP_WORDS = {
    "а", "без", "был", "была", "были", "быть", "в", "вам", "вас",
    "вот", "все", "всё", "вы", "где", "да", "для", "до", "его",
    "ее", "её", "если", "есть", "ещё", "же", "за", "и", "из",
    "или", "как", "к", "ко", "когда", "кто", "ли", "мне", "мой",
    "моя", "мы", "на", "над", "не", "нет", "но", "о", "об", "он",
    "она", "они", "от", "по", "под", "при", "про", "с", "со",
    "так", "там", "то", "у", "уже", "что", "это", "я",
}

CATEGORY_ALIASES = {
    "личное": "Личное",
    "предпочтения": "Предпочтения",
    "работа": "Работа",
    "проекты": "Проекты",
    "проект": "Проекты",
    "пути": "Проекты",
    "планы": "Проекты",
    "промпты": "Промпты",
    "промпт": "Промпты",
    "workflow": "Промпты",
    "общее": "Общее",
}


def utc_now() -> str:
    return datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")


def normalize_text(value: str) -> str:
    value = str(value or "").casefold().replace(
        "ё",
        "е",
    )

    value = re.sub(
        r"[^\w\s:\\/-]+",
        " ",
        value,
        flags=re.UNICODE,
    )

    return " ".join(value.split())


def tokenize(value: str) -> set[str]:
    words = re.findall(
        r"[a-zа-яё0-9_]{2,}",
        str(value or "").casefold(),
    )

    return {
        word.replace("ё", "е")
        for word in words
        if word.replace("ё", "е")
        not in STOP_WORDS
    }


def content_fingerprint(
    value: str,
) -> str:
    return hashlib.sha256(
        normalize_text(value).encode("utf-8")
    ).hexdigest()


def namespace_for_category(
    category: str,
) -> str:
    value = normalize_text(category)

    if value in {
        "предпочтения",
        "оборудование",
        "hardware",
        "preference",
        "preferences",
    }:
        return NAMESPACE_GLOBAL

    if value in {
        "проекты",
        "проект",
        "работа",
        "пути",
        "путь",
        "планы",
        "план",
        "project",
        "projects",
        "work",
        "path",
        "plan",
    }:
        return NAMESPACE_PROJECTS

    if value in {
        "промпты",
        "промпт",
        "prompt",
        "prompts",
        "workflow",
        "workflows",
        "prompt lesson",
        "prompt_lesson",
    }:
        return NAMESPACE_PROMPTS

    return NAMESPACE_SOCIAL


def contains_recursive_memory(
    value: str,
) -> bool:
    text = str(value or "")

    markers = re.findall(
        r"(?i)\b(?:memory|память)\s+\d+\s*:",
        text,
    )

    if len(markers) >= 2:
        return True

    lowered = text.casefold()

    return (
        "релевантная память пользователя" in lowered
        and "важность" in lowered
        and "- [" in text
    )


@dataclass(frozen=True)
class MemoryItem:
    id: int
    category: str
    content: str
    importance: int
    source: str
    created_at: str
    updated_at: str
    last_used_at: str
    use_count: int
    namespace: str = NAMESPACE_SOCIAL
    project_id: int | None = None
    enabled: bool = True
    fingerprint: str = ""


class MemoryStore:
    def __init__(
        self,
        path: Path = MEMORY_DB,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        self._initialize()

    def _connect(
        self,
    ) -> sqlite3.Connection:
        connection = sqlite3.connect(
            str(self.path),
            timeout=30,
        )
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(
        self,
    ) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS memory_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    importance INTEGER NOT NULL DEFAULT 3
                        CHECK(importance BETWEEN 1 AND 5),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'manual',
                    last_used_at TEXT NOT NULL DEFAULT '',
                    use_count INTEGER NOT NULL DEFAULT 0,
                    namespace TEXT NOT NULL DEFAULT 'SOCIAL',
                    project_id INTEGER,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    fingerprint TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_memory_updated
                    ON memory_items(updated_at DESC);

                CREATE INDEX IF NOT EXISTS idx_memory_category
                    ON memory_items(category);

                CREATE INDEX IF NOT EXISTS idx_memory_namespace
                    ON memory_items(namespace);

                CREATE INDEX IF NOT EXISTS idx_memory_project_id
                    ON memory_items(project_id);

                CREATE INDEX IF NOT EXISTS idx_memory_enabled
                    ON memory_items(enabled);

                CREATE INDEX IF NOT EXISTS idx_memory_fingerprint
                    ON memory_items(fingerprint);
                """
            )

            self._ensure_column(
                connection,
                "source",
                "TEXT NOT NULL DEFAULT 'manual'",
            )
            self._ensure_column(
                connection,
                "last_used_at",
                "TEXT NOT NULL DEFAULT ''",
            )
            self._ensure_column(
                connection,
                "use_count",
                "INTEGER NOT NULL DEFAULT 0",
            )
            self._ensure_column(
                connection,
                "namespace",
                "TEXT NOT NULL DEFAULT 'SOCIAL'",
            )
            self._ensure_column(
                connection,
                "project_id",
                "INTEGER",
            )
            self._ensure_column(
                connection,
                "enabled",
                "INTEGER NOT NULL DEFAULT 1",
            )
            self._ensure_column(
                connection,
                "fingerprint",
                "TEXT NOT NULL DEFAULT ''",
            )

            rows = connection.execute(
                """
                SELECT
                    id,
                    category,
                    content,
                    namespace,
                    enabled,
                    fingerprint
                FROM memory_items
                """
            ).fetchall()

            for row in rows:
                namespace = str(
                    row["namespace"] or ""
                ).strip().upper()

                if namespace not in MEMORY_NAMESPACES:
                    namespace = namespace_for_category(
                        str(row["category"])
                    )

                enabled = (
                    1
                    if row["enabled"] is None
                    else int(bool(row["enabled"]))
                )

                fingerprint = str(
                    row["fingerprint"] or ""
                ).strip()

                if not fingerprint:
                    fingerprint = content_fingerprint(
                        str(row["content"])
                    )

                connection.execute(
                    """
                    UPDATE memory_items
                    SET
                        namespace = ?,
                        enabled = ?,
                        fingerprint = ?
                    WHERE id = ?
                    """,
                    (
                        namespace,
                        enabled,
                        fingerprint,
                        int(row["id"]),
                    ),
                )

    @staticmethod
    def _ensure_column(
        connection: sqlite3.Connection,
        column: str,
        declaration: str,
    ) -> None:
        columns = {
            str(row["name"])
            for row in connection.execute(
                "PRAGMA table_info(memory_items)"
            ).fetchall()
        }

        if column not in columns:
            connection.execute(
                f"""
                ALTER TABLE memory_items
                ADD COLUMN {column} {declaration}
                """
            )

    def add(
        self,
        category: str,
        content: str,
        importance: int = 3,
        source: str = "manual",
        namespace: str | None = None,
        project_id: int | None = None,
        enabled: bool = True,
    ) -> int:
        clean_category = self._normalize_category(
            category
        )
        clean_content = self._clean_content(
            content
        )

        if not clean_content:
            raise ValueError(
                "Текст памяти не может быть пустым."
            )

        safe_source = (
            "auto"
            if str(source) == "auto"
            else "manual"
        )

        if (
            safe_source == "auto"
            and contains_recursive_memory(
                clean_content
            )
        ):
            raise ValueError(
                "Рекурсивная запись памяти отклонена."
            )

        safe_importance = max(
            1,
            min(
                5,
                int(importance),
            ),
        )

        safe_namespace = str(
            namespace
            or namespace_for_category(
                clean_category
            )
        ).strip().upper()

        if safe_namespace not in MEMORY_NAMESPACES:
            safe_namespace = namespace_for_category(
                clean_category
            )

        safe_project_id = (
            int(project_id)
            if (
                project_id is not None
                and safe_namespace
                == NAMESPACE_PROJECTS
            )
            else None
        )

        fingerprint = content_fingerprint(
            clean_content
        )

        duplicate = self._find_duplicate(
            clean_content,
            namespace=safe_namespace,
            project_id=safe_project_id,
        )

        now = utc_now()

        if duplicate is not None:
            with self._connect() as connection:
                connection.execute(
                    """
                    UPDATE memory_items
                    SET
                        category = ?,
                        importance = MAX(importance, ?),
                        source = CASE
                            WHEN source = 'manual'
                            THEN 'manual'
                            ELSE ?
                        END,
                        namespace = ?,
                        project_id = ?,
                        enabled = ?,
                        fingerprint = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_category,
                        safe_importance,
                        safe_source,
                        safe_namespace,
                        safe_project_id,
                        int(bool(enabled)),
                        fingerprint,
                        now,
                        duplicate.id,
                    ),
                )

            return duplicate.id

        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO memory_items(
                    category,
                    content,
                    importance,
                    source,
                    created_at,
                    updated_at,
                    last_used_at,
                    use_count,
                    namespace,
                    project_id,
                    enabled,
                    fingerprint
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, '', 0,
                    ?, ?, ?, ?
                )
                """,
                (
                    clean_category,
                    clean_content,
                    safe_importance,
                    safe_source,
                    now,
                    now,
                    safe_namespace,
                    safe_project_id,
                    int(bool(enabled)),
                    fingerprint,
                ),
            )

            return int(cursor.lastrowid)

    def update(
        self,
        item_id: int,
        category: str,
        content: str,
        importance: int,
    ) -> None:
        clean_category = self._normalize_category(
            category
        )
        clean_content = self._clean_content(
            content
        )

        if not clean_content:
            raise ValueError(
                "Текст памяти не может быть пустым."
            )

        safe_importance = max(
            1,
            min(
                5,
                int(importance),
            ),
        )

        with self._connect() as connection:
            current = connection.execute(
                """
                SELECT namespace
                FROM memory_items
                WHERE id = ?
                """,
                (int(item_id),),
            ).fetchone()

            if current is None:
                return

            old_namespace = str(
                current["namespace"] or ""
            ).strip().upper()

            inferred_namespace = (
                namespace_for_category(
                    clean_category
                )
            )

            namespace = (
                inferred_namespace
                if old_namespace
                not in MEMORY_NAMESPACES
                else old_namespace
            )

            connection.execute(
                """
                UPDATE memory_items
                SET
                    category = ?,
                    content = ?,
                    importance = ?,
                    namespace = ?,
                    fingerprint = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_category,
                    clean_content,
                    safe_importance,
                    namespace,
                    content_fingerprint(
                        clean_content
                    ),
                    utc_now(),
                    int(item_id),
                ),
            )

    def get(
        self,
        item_id: int,
    ) -> MemoryItem | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    id,
                    category,
                    content,
                    importance,
                    source,
                    created_at,
                    updated_at,
                    last_used_at,
                    use_count,
                    namespace,
                    project_id,
                    enabled,
                    fingerprint
                FROM memory_items
                WHERE id = ?
                """,
                (int(item_id),),
            ).fetchone()

        return (
            self._row_to_item(row)
            if row is not None
            else None
        )

    def list(
        self,
        search: str = "",
    ) -> list[MemoryItem]:
        clean_search = str(
            search or ""
        ).strip()

        query = """
            SELECT
                id,
                category,
                content,
                importance,
                source,
                created_at,
                updated_at,
                last_used_at,
                use_count,
                namespace,
                project_id,
                enabled,
                fingerprint
            FROM memory_items
        """

        values: list[object] = []

        if clean_search:
            query += """
                WHERE
                    category LIKE ?
                    OR content LIKE ?
                    OR source LIKE ?
                    OR namespace LIKE ?
            """

            pattern = f"%{clean_search}%"

            values.extend(
                (
                    pattern,
                    pattern,
                    pattern,
                    pattern,
                )
            )

        query += """
            ORDER BY
                importance DESC,
                updated_at DESC,
                id DESC
        """

        with self._connect() as connection:
            rows = connection.execute(
                query,
                values,
            ).fetchall()

        return [
            self._row_to_item(row)
            for row in rows
        ]

    def delete(
        self,
        item_id: int,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                DELETE FROM memory_items
                WHERE id = ?
                """,
                (int(item_id),),
            )

    def delete_auto(
        self,
    ) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM memory_items
                WHERE source = 'auto'
                """
            )

            return max(
                0,
                int(cursor.rowcount),
            )

    def auto_capture(
        self,
        user_text: str,
        project_id: int | None = None,
    ) -> list[int]:
        if contains_recursive_memory(
            user_text
        ):
            return []

        candidates = self._extract_candidates(
            user_text
        )

        saved_ids: list[int] = []
        seen_ids: set[int] = set()

        for (
            category,
            content,
            importance,
        ) in candidates:
            if contains_recursive_memory(
                content
            ):
                continue

            namespace = namespace_for_category(
                category
            )

            try:
                item_id = self.add(
                    category=category,
                    content=content,
                    importance=importance,
                    source="auto",
                    namespace=namespace,
                    project_id=(
                        project_id
                        if namespace
                        == NAMESPACE_PROJECTS
                        else None
                    ),
                )
            except ValueError:
                continue

            if item_id not in seen_ids:
                saved_ids.append(item_id)
                seen_ids.add(item_id)

        return saved_ids

    def search_relevant(
        self,
        query: str,
        limit: int = 8,
        namespaces: Iterable[str] | None = None,
        project_id: int | None = None,
    ) -> list[MemoryItem]:
        safe_limit = max(
            1,
            min(
                30,
                int(limit),
            ),
        )

        if namespaces is None:
            allowed = {
                NAMESPACE_GLOBAL,
                NAMESPACE_SOCIAL,
            }

            if project_id is not None:
                allowed.add(
                    NAMESPACE_PROJECTS
                )
        else:
            allowed = {
                str(value).strip().upper()
                for value in namespaces
                if str(value).strip().upper()
                in MEMORY_NAMESPACES
            }

        if not allowed:
            return []

        placeholders = ",".join(
            "?"
            for _ in allowed
        )

        sql = f"""
            SELECT
                id,
                category,
                content,
                importance,
                source,
                created_at,
                updated_at,
                last_used_at,
                use_count,
                namespace,
                project_id,
                enabled,
                fingerprint
            FROM memory_items
            WHERE enabled = 1
              AND namespace IN ({placeholders})
        """

        values: list[object] = list(
            sorted(allowed)
        )

        if NAMESPACE_PROJECTS in allowed:
            if project_id is None:
                sql += """
                    AND namespace != 'PROJECTS'
                """
            else:
                sql += """
                    AND (
                        namespace != 'PROJECTS'
                        OR project_id = ?
                    )
                """
                values.append(
                    int(project_id)
                )

        with self._connect() as connection:
            rows = connection.execute(
                sql,
                values,
            ).fetchall()

        items = [
            self._row_to_item(row)
            for row in rows
        ]

        query_tokens = tokenize(query)
        normalized_query = normalize_text(
            query
        )

        scored: list[
            tuple[float, MemoryItem]
        ] = []

        for item in items:
            item_tokens = tokenize(
                item.content
            )
            overlap = (
                query_tokens
                & item_tokens
            )

            score = 0.0

            if (
                normalized_query
                and normalized_query
                in normalize_text(
                    item.content
                )
            ):
                score += 8.0

            if query_tokens:
                score += (
                    len(overlap) * 3.0
                )
                score += (
                    len(overlap)
                    / max(
                        1,
                        len(query_tokens),
                    )
                ) * 4.0
                score += (
                    len(overlap)
                    / max(
                        1,
                        len(
                            query_tokens
                            | item_tokens
                        ),
                    )
                ) * 3.0

            score += (
                item.importance * 0.35
            )

            if item.use_count:
                score += (
                    min(
                        item.use_count,
                        10,
                    )
                    * 0.05
                )

            if (
                not overlap
                and item.importance < 5
            ):
                continue

            if (
                not query_tokens
                and item.importance < 4
            ):
                continue

            scored.append(
                (
                    score,
                    item,
                )
            )

        scored.sort(
            key=lambda pair: (
                pair[0],
                pair[1].importance,
                pair[1].updated_at,
            ),
            reverse=True,
        )

        result = [
            item
            for _score, item
            in scored[:safe_limit]
        ]

        self._mark_used(
            [
                item.id
                for item in result
            ]
        )

        return result

    def as_context(
        self,
        query: str = "",
        limit: int = 8,
        namespaces: Iterable[str] | None = None,
        project_id: int | None = None,
    ) -> str:
        items = self.search_relevant(
            query=query,
            limit=limit,
            namespaces=namespaces,
            project_id=project_id,
        )

        if not items:
            return ""

        lines = [
            "Релевантная память пользователя.",
            (
                "Используй только записи, "
                "которые помогают текущему ответу."
            ),
        ]

        for item in items:
            lines.append(
                f"- [{item.category}; "
                f"важность {item.importance}/5] "
                f"{item.content}"
            )

        return "\n".join(lines)

    def _find_duplicate(
        self,
        content: str,
        namespace: str | None = None,
        project_id: int | None = None,
    ) -> MemoryItem | None:
        fingerprint = content_fingerprint(
            content
        )

        query = """
            SELECT
                id,
                category,
                content,
                importance,
                source,
                created_at,
                updated_at,
                last_used_at,
                use_count,
                namespace,
                project_id,
                enabled,
                fingerprint
            FROM memory_items
            WHERE fingerprint = ?
        """

        values: list[object] = [
            fingerprint
        ]

        if namespace:
            query += """
                AND namespace = ?
            """
            values.append(namespace)

        if project_id is None:
            query += """
                AND project_id IS NULL
            """
        else:
            query += """
                AND project_id = ?
            """
            values.append(
                int(project_id)
            )

        query += """
            ORDER BY id
            LIMIT 1
        """

        with self._connect() as connection:
            row = connection.execute(
                query,
                values,
            ).fetchone()

        return (
            self._row_to_item(row)
            if row is not None
            else None
        )

    def _mark_used(
        self,
        item_ids: list[int],
    ) -> None:
        if not item_ids:
            return

        placeholders = ",".join(
            "?"
            for _ in item_ids
        )

        with self._connect() as connection:
            connection.execute(
                f"""
                UPDATE memory_items
                SET
                    last_used_at = ?,
                    use_count = use_count + 1
                WHERE id IN ({placeholders})
                """,
                (
                    utc_now(),
                    *item_ids,
                ),
            )

    @staticmethod
    def _row_to_item(
        row: sqlite3.Row,
    ) -> MemoryItem:
        keys = set(row.keys())

        return MemoryItem(
            id=int(row["id"]),
            category=str(row["category"]),
            content=str(row["content"]),
            importance=int(
                row["importance"]
            ),
            source=str(row["source"]),
            created_at=str(
                row["created_at"]
            ),
            updated_at=str(
                row["updated_at"]
            ),
            last_used_at=str(
                row["last_used_at"]
            ),
            use_count=int(
                row["use_count"]
            ),
            namespace=(
                str(row["namespace"])
                if "namespace" in keys
                else NAMESPACE_SOCIAL
            ),
            project_id=(
                int(row["project_id"])
                if (
                    "project_id" in keys
                    and row["project_id"]
                    is not None
                )
                else None
            ),
            enabled=(
                bool(row["enabled"])
                if "enabled" in keys
                else True
            ),
            fingerprint=(
                str(row["fingerprint"])
                if "fingerprint" in keys
                else ""
            ),
        )

    @staticmethod
    def _normalize_category(
        category: str,
    ) -> str:
        clean = str(
            category or ""
        ).strip()

        if not clean:
            return "Общее"

        return CATEGORY_ALIASES.get(
            clean.casefold(),
            clean,
        )

    @staticmethod
    def _clean_content(
        content: str,
    ) -> str:
        return " ".join(
            str(content or "")
            .strip()
            .split()
        )[:420]

    def _extract_candidates(
        self,
        user_text: str,
    ) -> list[
        tuple[str, str, int]
    ]:
        text = str(
            user_text or ""
        ).strip()

        if (
            not text
            or contains_recursive_memory(
                text
            )
        ):
            return []

        candidates: list[
            tuple[str, str, int]
        ] = []
        seen: set[str] = set()

        def add_candidate(
            category: str,
            content: str,
            importance: int,
        ) -> None:
            clean = self._clean_content(
                content
            )

            clean = re.sub(
                (
                    r"^(?:запомни|помни|учти|"
                    r"важно(?: знать)?)"
                    r"\s*[:,—-]?\s*"
                ),
                "",
                clean,
                flags=re.IGNORECASE,
            ).strip(" .,!?:;—-")

            normalized = normalize_text(
                clean
            )

            if (
                len(clean) < 4
                or not normalized
                or normalized in seen
                or contains_recursive_memory(
                    clean
                )
            ):
                return

            seen.add(normalized)

            candidates.append(
                (
                    category,
                    clean,
                    importance,
                )
            )

        for match in re.finditer(
            (
                r"(?is)\b(?:запомни|помни|учти|"
                r"важно(?: знать)?)"
                r"\s*[:,—-]?\s*"
                r"(.{4,320}?)"
                r"(?=(?:[.!?]\s|$))"
            ),
            text,
        ):
            content = match.group(1).strip()

            add_candidate(
                self._guess_category(
                    content
                ),
                content,
                5,
            )

        name_patterns = (
            (
                r"(?i)\bменя\s+зовут\s+"
                r"([а-яёa-z]"
                r"[а-яёa-z0-9_-]{1,40})"
            ),
            (
                r"(?i)\bзови\s+меня\s+"
                r"([а-яёa-z]"
                r"[а-яёa-z0-9_-]{1,40})"
            ),
            (
                r"(?i)\bмо[её]\s+имя"
                r"\s*[-—:]?\s*"
                r"([а-яёa-z]"
                r"[а-яёa-z0-9_-]{1,40})"
            ),
        )

        for pattern in name_patterns:
            match = re.search(
                pattern,
                text,
            )

            if match:
                add_candidate(
                    "Личное",
                    (
                        "Пользователя зовут "
                        f"{match.group(1)}."
                    ),
                    5,
                )

        sentences = [
            " ".join(
                part.split()
            ).strip()
            for part in re.split(
                r"(?<=[.!?])\s+|\n+",
                text,
            )
            if part.strip()
        ]

        for sentence in sentences:
            lowered = sentence.casefold()

            if (
                len(sentence) > 320
                or sentence.endswith("?")
            ):
                continue

            if re.search(
                (
                    r"\b(?:мне нравится|"
                    r"я люблю|я предпочитаю|"
                    r"мне не нравится|"
                    r"я не люблю|"
                    r"я ненавижу)\b"
                ),
                lowered,
            ):
                add_candidate(
                    "Предпочтения",
                    sentence,
                    4,
                )
                continue

            if (
                re.search(
                    (
                        r"\b(?:мой проект|"
                        r"наш проект|"
                        r"проект называется|"
                        r"мы делаем|"
                        r"мы разрабатываем|"
                        r"рабочий проект)\b"
                    ),
                    lowered,
                )
                or re.search(
                    r"\b[a-zа-яё]:\\",
                    sentence,
                    re.IGNORECASE,
                )
            ):
                add_candidate(
                    "Проекты",
                    sentence,
                    4,
                )
                continue

            if re.search(
                (
                    r"\b(?:я работаю|"
                    r"моя работа|"
                    r"мой заказ|"
                    r"клиент попросил|"
                    r"срок заказа)\b"
                ),
                lowered,
            ):
                add_candidate(
                    "Работа",
                    sentence,
                    4,
                )
                continue

            if re.search(
                (
                    r"\b(?:я живу|я из|"
                    r"у меня есть|"
                    r"моего брата|"
                    r"мою сестру|"
                    r"моя семья)\b"
                ),
                lowered,
            ):
                add_candidate(
                    "Личное",
                    sentence,
                    3,
                )

        return candidates

    @staticmethod
    def _guess_category(
        content: str,
    ) -> str:
        lowered = str(
            content or ""
        ).casefold()

        if re.search(
            (
                r"\b(?:промпт|prompt|"
                r"workflow|comfyui|"
                r"sampler|checkpoint)\b"
            ),
            lowered,
        ):
            return "Промпты"

        if re.search(
            (
                r"\b(?:нравится|люблю|"
                r"предпочитаю|"
                r"не люблю|ненавижу)\b"
            ),
            lowered,
        ):
            return "Предпочтения"

        if (
            re.search(
                (
                    r"\b(?:проект|"
                    r"разрабатываем|"
                    r"репозиторий|"
                    r"папка|путь)\b"
                ),
                lowered,
            )
            or re.search(
                r"\b[a-zа-яё]:\\",
                content,
                re.IGNORECASE,
            )
        ):
            return "Проекты"

        if re.search(
            (
                r"\b(?:работа|заказ|"
                r"клиент|дедлайн|срок)\b"
            ),
            lowered,
        ):
            return "Работа"

        if re.search(
            (
                r"\b(?:зовут|имя|живу|"
                r"семья|брат|сестра)\b"
            ),
            lowered,
        ):
            return "Личное"

        return "Общее"
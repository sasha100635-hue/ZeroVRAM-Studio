from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from app.paths import DATA_DIR


BINDINGS_FILE = (
    DATA_DIR
    / "project_brain"
    / "bindings.json"
)

INDEX_DIR = (
    DATA_DIR
    / "project_brain"
    / "indexes"
)


@dataclass(frozen=True)
class ProjectBrainResult:
    relative_path: str
    score: int
    excerpt: str


class ProjectBrainService:
    """Read-only lexical project index."""

    ALLOWED_EXTENSIONS = {
        ".py",
        ".pyw",
        ".gd",
        ".tscn",
        ".tres",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".md",
        ".txt",
        ".qss",
        ".ui",
        ".sql",
        ".html",
        ".css",
        ".js",
        ".ts",
        ".ps1",
    }

    IGNORED_DIRS = {
        ".git",
        ".idea",
        ".vscode",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        "node_modules",
        "build",
        "dist",
        "models",
        "outputs",
        "output",
        "backups",
        "backup",
        "logs",
    }

    def __init__(self) -> None:
        BINDINGS_FILE.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        INDEX_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )

    @staticmethod
    def _read_json(
        path: Path,
        default,
    ):
        try:
            value = json.loads(
                path.read_text(
                    encoding="utf-8-sig"
                )
            )
        except (
            OSError,
            json.JSONDecodeError,
            TypeError,
        ):
            return default

        return value

    @staticmethod
    def _write_json(
        path: Path,
        value,
    ) -> None:
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        path.write_text(
            (
                json.dumps(
                    value,
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            ),
            encoding="utf-8",
        )

    def bindings(self) -> dict[str, str]:
        value = self._read_json(
            BINDINGS_FILE,
            {},
        )
        return (
            dict(value)
            if isinstance(value, dict)
            else {}
        )

    def get_root(
        self,
        project_id: int,
    ) -> str:
        return str(
            self.bindings().get(
                str(int(project_id)),
                "",
            )
        )

    def set_root(
        self,
        project_id: int,
        root_path: str,
    ) -> str:
        root = (
            Path(root_path)
            .expanduser()
            .resolve()
        )

        if not root.is_dir():
            raise ValueError(
                f"Папка проекта не найдена: {root}"
            )

        data = self.bindings()
        data[str(int(project_id))] = str(root)
        self._write_json(
            BINDINGS_FILE,
            data,
        )
        return str(root)

    def clear_root(
        self,
        project_id: int,
    ) -> None:
        data = self.bindings()
        data.pop(
            str(int(project_id)),
            None,
        )
        self._write_json(
            BINDINGS_FILE,
            data,
        )

        path = self._index_path(project_id)
        if path.exists():
            path.unlink()

    def _index_path(
        self,
        project_id: int,
    ) -> Path:
        return (
            INDEX_DIR
            / f"project_{int(project_id)}.json"
        )

    def _iter_files(
        self,
        root: Path,
    ) -> Iterable[Path]:
        for path in sorted(root.rglob("*")):
            if (
                not path.is_file()
                or path.is_symlink()
            ):
                continue

            relative = path.relative_to(root)

            if any(
                part.casefold()
                in self.IGNORED_DIRS
                for part in relative.parts[:-1]
            ):
                continue

            if (
                path.suffix.casefold()
                not in self.ALLOWED_EXTENSIONS
            ):
                continue

            try:
                if path.stat().st_size > 1_500_000:
                    continue
            except OSError:
                continue

            yield path

    @staticmethod
    def _decode(path: Path) -> str:
        raw = path.read_bytes()

        for encoding in (
            "utf-8-sig",
            "utf-8",
            "cp1251",
        ):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue

        return raw.decode(
            "utf-8",
            errors="replace",
        )

    def index_project(
        self,
        project_id: int,
    ) -> dict[str, int]:
        root_value = self.get_root(
            project_id
        )

        if not root_value:
            raise ValueError(
                "Сначала выбери папку проекта."
            )

        root = Path(root_value)

        if not root.is_dir():
            raise ValueError(
                (
                    "Папка проекта недоступна: "
                    f"{root}"
                )
            )

        files: list[dict[str, object]] = []
        total_chars = 0

        for path in self._iter_files(root):
            try:
                text = self._decode(path)
                stat = path.stat()
            except OSError:
                continue

            clipped = text[:120000]

            files.append(
                {
                    "path": (
                        path.relative_to(root)
                        .as_posix()
                    ),
                    "modified_ns": int(
                        stat.st_mtime_ns
                    ),
                    "size": int(stat.st_size),
                    "text": clipped,
                }
            )

            total_chars += len(clipped)

            if (
                len(files) >= 1500
                or total_chars >= 20_000_000
            ):
                break

        payload = {
            "project_id": int(project_id),
            "root": str(root),
            "indexed_at": (
                datetime.now(timezone.utc)
                .isoformat(timespec="seconds")
            ),
            "files": files,
        }

        self._write_json(
            self._index_path(project_id),
            payload,
        )

        return {
            "files": len(files),
            "chars": total_chars,
        }

    @staticmethod
    def _tokens(value: str) -> set[str]:
        return {
            item
            for item in re.findall(
                r"[a-zа-яё0-9_]{2,}",
                str(value).casefold(),
            )
            if len(item) >= 2
        }

    def search(
        self,
        project_id: int,
        query: str,
        limit: int = 6,
    ) -> list[ProjectBrainResult]:
        payload = self._read_json(
            self._index_path(project_id),
            {},
        )

        files = (
            payload.get("files", [])
            if isinstance(payload, dict)
            else []
        )

        if not isinstance(files, list):
            return []

        query_tokens = self._tokens(query)
        if not query_tokens:
            return []

        matches: list[
            ProjectBrainResult
        ] = []

        for item in files:
            if not isinstance(item, dict):
                continue

            relative = str(
                item.get("path", "")
            )
            text = str(
                item.get("text", "")
            )

            haystack = (
                f"{relative}\n{text}"
                .casefold()
            )

            score = sum(
                (
                    3
                    if token
                    in relative.casefold()
                    else 1
                )
                for token in query_tokens
                if token in haystack
            )

            if score <= 0:
                continue

            positions = [
                haystack.find(token)
                for token in query_tokens
                if haystack.find(token) >= 0
            ]

            position = min(
                positions or [0]
            )
            start = max(
                0,
                position - 500,
            )

            excerpt = text[
                start:start + 2200
            ].strip()

            matches.append(
                ProjectBrainResult(
                    relative_path=relative,
                    score=score,
                    excerpt=excerpt,
                )
            )

        matches.sort(
            key=lambda item: (
                -item.score,
                item.relative_path.casefold(),
            )
        )

        return matches[
            :max(
                1,
                min(12, int(limit)),
            )
        ]

    def as_context(
        self,
        project_id: int,
        query: str,
        limit: int = 6,
        max_chars: int = 9000,
    ) -> str:
        results = self.search(
            project_id,
            query,
            limit=limit,
        )

        if not results:
            return ""

        parts = [
            (
                "PROJECT BRAIN — "
                "только чтение. Источники:"
            )
        ]

        used = len(parts[0])

        for item in results:
            section = (
                f"\n\n===== "
                f"{item.relative_path} "
                f"=====\n"
                f"{item.excerpt}"
            )

            if used + len(section) > max_chars:
                break

            parts.append(section)
            used += len(section)

        return "".join(parts)

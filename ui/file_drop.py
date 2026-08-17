from __future__ import annotations

from pathlib import Path
from typing import Iterable


SUPPORTED_EXTENSIONS = {
    ".pdf", ".txt", ".md", ".markdown", ".json", ".jsonl", ".csv",
    ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".htm",
    ".css", ".scss", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".log", ".xml", ".sql", ".gd", ".bat", ".ps1", ".sh",
}


def normalize_dropped_paths(paths: Iterable[str | Path]) -> tuple[list[Path], list[Path]]:
    supported: list[Path] = []
    rejected: list[Path] = []
    seen: set[str] = set()

    for raw in paths:
        path = Path(raw).expanduser()
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path.absolute()

        key = str(resolved).casefold()
        if key in seen:
            continue
        seen.add(key)

        if resolved.is_file() and resolved.suffix.casefold() in SUPPORTED_EXTENSIONS:
            supported.append(resolved)
        else:
            rejected.append(resolved)

    return supported, rejected

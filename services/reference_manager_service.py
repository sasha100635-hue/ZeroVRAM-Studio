from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import MEDIA_REFERENCES_DIR, MEDIA_REFERENCES_FILE


ALLOWED_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class ReferenceItem:
    id: str
    name: str
    path: str
    original_name: str
    created_at: str


class ReferenceManagerService:
    def __init__(
        self,
        index_file: Path = MEDIA_REFERENCES_FILE,
        references_dir: Path = MEDIA_REFERENCES_DIR,
    ) -> None:
        self.index_file = Path(index_file)
        self.references_dir = Path(references_dir)

        self.index_file.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        self.references_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        if not self.index_file.exists():
            self._save([])

    def list(self) -> list[ReferenceItem]:
        items = [
            item
            for item in self._load()
            if Path(item.path).is_file()
        ]

        return sorted(
            items,
            key=lambda item: item.created_at,
            reverse=True,
        )

    def get(
        self,
        reference_id: str,
    ) -> ReferenceItem | None:
        clean = str(
            reference_id or ""
        ).strip()

        for item in self._load():
            if (
                item.id == clean
                and Path(item.path).is_file()
            ):
                return item

        return None

    def import_file(
        self,
        source: Path,
    ) -> ReferenceItem:
        source = (
            Path(source)
            .expanduser()
            .resolve()
        )

        if not source.is_file():
            raise FileNotFoundError(
                f"Референс не найден: {source}"
            )

        suffix = source.suffix.casefold()

        if suffix not in ALLOWED_SUFFIXES:
            raise ValueError(
                "Поддерживаются PNG, JPG, "
                "JPEG, WEBP и BMP."
            )

        if source.stat().st_size > 100 * 1024 * 1024:
            raise ValueError(
                "Файл референса больше 100 МБ."
            )

        reference_id = uuid.uuid4().hex
        destination = (
            self.references_dir
            / f"{reference_id}{suffix}"
        )
        temporary = destination.with_suffix(
            destination.suffix + ".tmp"
        )

        shutil.copy2(
            source,
            temporary,
        )
        temporary.replace(destination)

        item = ReferenceItem(
            id=reference_id,
            name=source.stem,
            path=str(destination),
            original_name=source.name,
            created_at=utc_now(),
        )

        items = self._load()
        items.append(item)
        self._save(items)

        return item

    def delete(
        self,
        reference_id: str,
    ) -> None:
        items = self._load()

        target = next(
            (
                item
                for item in items
                if item.id == reference_id
            ),
            None,
        )

        if target is not None:
            try:
                Path(target.path).unlink(
                    missing_ok=True
                )
            except OSError:
                pass

        self._save(
            [
                item
                for item in items
                if item.id != reference_id
            ]
        )

    def _load(self) -> list[ReferenceItem]:
        try:
            raw = json.loads(
                self.index_file.read_text(
                    encoding="utf-8-sig"
                )
            )
        except (
            OSError,
            json.JSONDecodeError,
            TypeError,
        ):
            return []

        if not isinstance(raw, list):
            return []

        result: list[ReferenceItem] = []

        for value in raw:
            if not isinstance(value, dict):
                continue

            try:
                result.append(
                    ReferenceItem(
                        id=str(value["id"]),
                        name=str(value["name"]),
                        path=str(value["path"]),
                        original_name=str(
                            value.get(
                                "original_name",
                                "",
                            )
                        ),
                        created_at=str(
                            value.get(
                                "created_at",
                                "",
                            )
                        ),
                    )
                )
            except (
                KeyError,
                TypeError,
                ValueError,
            ):
                continue

        return result

    def _save(
        self,
        items: list[ReferenceItem],
    ) -> None:
        temporary = self.index_file.with_suffix(
            ".tmp"
        )

        temporary.write_text(
            json.dumps(
                [
                    asdict(item)
                    for item in items
                ],
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        temporary.replace(
            self.index_file
        )

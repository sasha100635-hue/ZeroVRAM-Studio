from __future__ import annotations

import base64
import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from app.paths import DATA_DIR


CHAT_ATTACHMENTS_DIR = DATA_DIR / "chats" / "attachments"

SUPPORTED_IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
}

MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


@dataclass(frozen=True)
class ImageAttachment:
    original_name: str
    stored_path: str
    mime_type: str
    size_bytes: int


def is_supported_image(path: str | Path) -> bool:
    candidate = Path(path)
    return (
        candidate.is_file()
        and candidate.suffix.casefold() in SUPPORTED_IMAGE_EXTENSIONS
    )


def normalize_image_paths(
    paths: Iterable[str | Path],
) -> tuple[list[Path], list[Path]]:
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

        if is_supported_image(resolved):
            supported.append(resolved)
        else:
            rejected.append(resolved)

    return supported, rejected


class ImageAttachmentStore:
    def __init__(
        self,
        root: Path = CHAT_ATTACHMENTS_DIR,
    ) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def validate(
        self,
        source_path: str | Path,
        max_mb: int = 20,
    ) -> Path:
        source = Path(source_path)
        if not source.is_file():
            raise FileNotFoundError(f"Картинка не найдена: {source}")

        extension = source.suffix.casefold()
        if extension not in SUPPORTED_IMAGE_EXTENSIONS:
            raise ValueError(
                "Поддерживаются PNG, JPG/JPEG, WebP и BMP."
            )

        max_bytes = max(1, int(max_mb)) * 1024 * 1024
        size = source.stat().st_size
        if size <= 0:
            raise ValueError("Файл изображения пустой.")
        if size > max_bytes:
            raise ValueError(
                f"Картинка больше допустимого размера {max_mb} МБ."
            )

        self._validate_signature(source, extension)
        return source

    def save_for_conversation(
        self,
        source_path: str | Path,
        conversation_id: int,
        max_mb: int = 20,
    ) -> ImageAttachment:
        source = self.validate(source_path, max_mb=max_mb)
        digest = self._sha256(source)
        extension = source.suffix.casefold()
        folder = self.root / str(int(conversation_id))
        folder.mkdir(parents=True, exist_ok=True)

        safe_name = self._safe_name(source.stem)
        target = folder / f"{digest[:16]}_{safe_name}{extension}"
        if not target.exists():
            shutil.copy2(source, target)

        return ImageAttachment(
            original_name=source.name,
            stored_path=str(target),
            mime_type=MIME_TYPES[extension],
            size_bytes=int(target.stat().st_size),
        )

    def encode_base64(self, path: str | Path) -> str:
        source = Path(path)
        if not source.is_file():
            raise FileNotFoundError(f"Вложение не найдено: {source}")
        return base64.b64encode(source.read_bytes()).decode("ascii")

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while True:
                block = handle.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _safe_name(value: str) -> str:
        clean = "".join(
            character
            if character.isalnum() or character in {"_", "-"}
            else "_"
            for character in value
        ).strip("_")
        return clean[:80] or "image"

    @staticmethod
    def _validate_signature(
        path: Path,
        extension: str,
    ) -> None:
        header = path.read_bytes()[:16]

        valid = False
        if extension == ".png":
            valid = header.startswith(b"\x89PNG\r\n\x1a\n")
        elif extension in {".jpg", ".jpeg"}:
            valid = header.startswith(b"\xff\xd8\xff")
        elif extension == ".webp":
            valid = (
                len(header) >= 12
                and header[:4] == b"RIFF"
                and header[8:12] == b"WEBP"
            )
        elif extension == ".bmp":
            valid = header.startswith(b"BM")

        if not valid:
            raise ValueError(
                "Расширение изображения не совпадает с содержимым файла."
            )

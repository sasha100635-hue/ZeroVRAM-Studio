from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import DATA_DIR


DOCUMENTS_DIR = DATA_DIR / "documents"
FILES_DIR = DOCUMENTS_DIR / "files"
DOCUMENTS_DB = DOCUMENTS_DIR / "yumiko_documents.db"

TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".json", ".jsonl", ".csv",
    ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".htm",
    ".css", ".scss", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".log", ".xml", ".sql", ".gd", ".bat", ".ps1", ".sh",
}

STOP_WORDS = {
    "а", "без", "был", "была", "были", "быть", "в", "вам", "вас", "вот",
    "все", "всё", "вы", "где", "да", "для", "до", "его", "ее", "её", "если",
    "есть", "ещё", "же", "за", "и", "из", "или", "как", "к", "ко", "когда",
    "кто", "ли", "мне", "мой", "моя", "мы", "на", "над", "не", "нет", "но",
    "о", "об", "он", "она", "они", "от", "по", "под", "при", "про", "с",
    "со", "так", "там", "то", "у", "уже", "что", "это", "я",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def tokenize(value: str) -> set[str]:
    words = re.findall(r"[a-zа-яё0-9_]{2,}", value.casefold())
    return {
        word.replace("ё", "е")
        for word in words
        if word.replace("ё", "е") not in STOP_WORDS
    }


def normalize_search(value: str) -> str:
    value = value.casefold().replace("ё", "е")
    value = re.sub(r"[^\w\s]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


@dataclass(frozen=True)
class DocumentItem:
    id: int
    name: str
    stored_path: str
    extension: str
    size_bytes: int
    sha256: str
    text_length: int
    chunk_count: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DocumentHit:
    document_id: int
    document_name: str
    chunk_index: int
    content: str
    score: float


class DocumentStore:
    def __init__(
        self,
        db_path: Path = DOCUMENTS_DB,
        files_dir: Path = FILES_DIR,
    ) -> None:
        self.db_path = db_path
        self.files_dir = files_dir
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    extension TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL UNIQUE,
                    text_content TEXT NOT NULL,
                    text_length INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    normalized_content TEXT NOT NULL,
                    FOREIGN KEY(document_id) REFERENCES documents(id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_documents_updated
                    ON documents(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_document_chunks_document
                    ON document_chunks(document_id, chunk_index);
                """
            )

    def import_file(self, source_path: str | Path) -> int:
        source = Path(source_path)
        if not source.is_file():
            raise FileNotFoundError(f"Файл не найден: {source}")

        extension = source.suffix.casefold()
        if extension not in TEXT_EXTENSIONS and extension != ".pdf":
            raise ValueError(
                f"Формат {extension or '(без расширения)'} пока не поддерживается."
            )

        digest = self._sha256(source)
        existing = self._find_by_hash(digest)
        if existing is not None:
            return existing.id

        text = self._extract_text(source)
        text = self._clean_text(text)
        if not text:
            raise ValueError("В документе не найден читаемый текст.")

        stored_name = f"{digest[:16]}_{self._safe_name(source.name)}"
        stored_path = self.files_dir / stored_name
        shutil.copy2(source, stored_path)

        now = utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO documents(
                    name,
                    stored_path,
                    extension,
                    size_bytes,
                    sha256,
                    text_content,
                    text_length,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source.name,
                    str(stored_path),
                    extension,
                    int(source.stat().st_size),
                    digest,
                    text,
                    len(text),
                    now,
                    now,
                ),
            )
            document_id = int(cursor.lastrowid)
            self._replace_chunks(connection, document_id, text)

        return document_id

    def reindex(self, document_id: int) -> None:
        item = self.get(document_id)
        if item is None:
            raise ValueError("Документ не найден.")

        path = Path(item.stored_path)
        if not path.is_file():
            raise FileNotFoundError(f"Копия документа потеряна: {path}")

        text = self._clean_text(self._extract_text(path))
        if not text:
            raise ValueError("В документе не найден читаемый текст.")

        with self._connect() as connection:
            connection.execute(
                """
                UPDATE documents
                SET text_content = ?, text_length = ?, updated_at = ?
                WHERE id = ?
                """,
                (text, len(text), utc_now(), int(document_id)),
            )
            self._replace_chunks(connection, int(document_id), text)

    def list(self, search: str = "") -> list[DocumentItem]:
        pattern = search.strip()
        query = """
            SELECT
                d.id,
                d.name,
                d.stored_path,
                d.extension,
                d.size_bytes,
                d.sha256,
                d.text_length,
                COUNT(c.id) AS chunk_count,
                d.created_at,
                d.updated_at
            FROM documents AS d
            LEFT JOIN document_chunks AS c ON c.document_id = d.id
        """
        params: tuple[object, ...] = ()
        if pattern:
            query += " WHERE d.name LIKE ? OR d.text_content LIKE ?"
            wildcard = f"%{pattern}%"
            params = (wildcard, wildcard)

        query += """
            GROUP BY d.id
            ORDER BY d.updated_at DESC, d.id DESC
        """

        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._row_to_document(row) for row in rows]

    def get(self, document_id: int) -> DocumentItem | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    d.id,
                    d.name,
                    d.stored_path,
                    d.extension,
                    d.size_bytes,
                    d.sha256,
                    d.text_length,
                    COUNT(c.id) AS chunk_count,
                    d.created_at,
                    d.updated_at
                FROM documents AS d
                LEFT JOIN document_chunks AS c ON c.document_id = d.id
                WHERE d.id = ?
                GROUP BY d.id
                """,
                (int(document_id),),
            ).fetchone()

        return self._row_to_document(row) if row is not None else None

    def get_text(self, document_id: int) -> str:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT text_content FROM documents WHERE id = ?",
                (int(document_id),),
            ).fetchone()
        return str(row["text_content"]) if row is not None else ""

    def delete(self, document_id: int) -> None:
        item = self.get(document_id)
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM document_chunks WHERE document_id = ?",
                (int(document_id),),
            )
            connection.execute(
                "DELETE FROM documents WHERE id = ?",
                (int(document_id),),
            )

        if item is not None:
            try:
                Path(item.stored_path).unlink(missing_ok=True)
            except OSError:
                pass

    def search(
        self,
        query: str,
        limit: int = 4,
    ) -> list[DocumentHit]:
        safe_limit = max(1, min(20, int(limit)))
        normalized_query = normalize_search(query)
        query_tokens = tokenize(query)
        if not normalized_query and not query_tokens:
            return []

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    c.document_id,
                    d.name AS document_name,
                    c.chunk_index,
                    c.content,
                    c.normalized_content
                FROM document_chunks AS c
                JOIN documents AS d ON d.id = c.document_id
                """
            ).fetchall()

        scored: list[DocumentHit] = []
        for row in rows:
            content = str(row["content"])
            normalized_content = str(row["normalized_content"])
            content_tokens = tokenize(content)
            overlap = query_tokens & content_tokens

            score = 0.0
            if normalized_query and normalized_query in normalized_content:
                score += 12.0
            score += len(overlap) * 3.0
            if query_tokens:
                score += (
                    len(overlap) / max(1, len(query_tokens))
                ) * 5.0
                score += (
                    len(overlap) / max(1, len(query_tokens | content_tokens))
                ) * 3.0

            if score <= 0:
                continue

            scored.append(
                DocumentHit(
                    document_id=int(row["document_id"]),
                    document_name=str(row["document_name"]),
                    chunk_index=int(row["chunk_index"]),
                    content=content,
                    score=score,
                )
            )

        scored.sort(
            key=lambda item: (
                item.score,
                -item.chunk_index,
                item.document_name.casefold(),
            ),
            reverse=True,
        )

        # Avoid flooding the context with many nearly identical chunks.
        result: list[DocumentHit] = []
        seen: set[tuple[int, str]] = set()
        for item in scored:
            key = (
                item.document_id,
                normalize_search(item.content[:160]),
            )
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
            if len(result) >= safe_limit:
                break
        return result

    def as_context(
        self,
        query: str,
        limit: int = 4,
        max_chars: int = 6000,
    ) -> str:
        hits = self.search(query, limit)
        if not hits:
            return ""

        safe_max_chars = max(1000, min(30000, int(max_chars)))
        parts = [
            "Фрагменты локальных документов, найденные по текущему запросу.",
            (
                "Используй их только если они действительно отвечают на вопрос. "
                "Когда опираешься на документ, укажи его имя в квадратных скобках."
            ),
        ]

        used = len("\n".join(parts))
        for hit in hits:
            block = (
                f"\n[Источник: {hit.document_name}; фрагмент {hit.chunk_index + 1}]\n"
                f"{hit.content.strip()}"
            )
            if used + len(block) > safe_max_chars:
                remaining = safe_max_chars - used
                if remaining > 180:
                    parts.append(block[:remaining].rstrip() + "…")
                break
            parts.append(block)
            used += len(block)

        return "\n".join(parts)

    def _replace_chunks(
        self,
        connection: sqlite3.Connection,
        document_id: int,
        text: str,
    ) -> None:
        connection.execute(
            "DELETE FROM document_chunks WHERE document_id = ?",
            (int(document_id),),
        )
        chunks = self._chunk_text(text)
        connection.executemany(
            """
            INSERT INTO document_chunks(
                document_id,
                chunk_index,
                content,
                normalized_content
            )
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    int(document_id),
                    index,
                    chunk,
                    normalize_search(chunk),
                )
                for index, chunk in enumerate(chunks)
            ],
        )

    @staticmethod
    def _chunk_text(
        text: str,
        target_chars: int = 1200,
        overlap_chars: int = 180,
    ) -> list[str]:
        paragraphs = [
            " ".join(part.split())
            for part in re.split(r"\n\s*\n+", text)
            if part.strip()
        ]

        chunks: list[str] = []
        current = ""
        for paragraph in paragraphs:
            if not current:
                current = paragraph
                continue

            candidate = f"{current}\n\n{paragraph}"
            if len(candidate) <= target_chars:
                current = candidate
                continue

            chunks.append(current.strip())
            overlap = current[-overlap_chars:].strip()
            current = f"{overlap}\n\n{paragraph}".strip()

            while len(current) > target_chars * 2:
                chunks.append(current[:target_chars].strip())
                current = current[target_chars - overlap_chars:].strip()

        if current.strip():
            chunks.append(current.strip())

        return chunks or [text[:target_chars].strip()]

    def _extract_text(self, path: Path) -> str:
        extension = path.suffix.casefold()
        if extension == ".pdf":
            return self._extract_pdf(path)
        if extension == ".csv":
            return self._extract_csv(path)
        return self._read_text_file(path)

    @staticmethod
    def _extract_pdf(path: Path) -> str:
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError(
                "Для PDF установи зависимость: "
                "INSTALL_V060_DEPENDENCIES.bat"
            ) from exc

        reader = PdfReader(str(path))
        pages: list[str] = []
        for page_number, page in enumerate(reader.pages, start=1):
            extracted = page.extract_text() or ""
            if extracted.strip():
                pages.append(f"--- Страница {page_number} ---\n{extracted}")
        return "\n\n".join(pages)

    @staticmethod
    def _extract_csv(path: Path) -> str:
        for encoding in ("utf-8-sig", "utf-8", "cp1251"):
            try:
                with path.open(
                    "r",
                    encoding=encoding,
                    errors="strict",
                    newline="",
                ) as handle:
                    rows = list(csv.reader(handle))
                return "\n".join(
                    " | ".join(cell.strip() for cell in row)
                    for row in rows
                )
            except UnicodeDecodeError:
                continue
        return path.read_text(encoding="utf-8", errors="replace")

    @staticmethod
    def _read_text_file(path: Path) -> str:
        for encoding in ("utf-8-sig", "utf-8", "cp1251"):
            try:
                return path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
        return path.read_text(encoding="utf-8", errors="replace")

    @staticmethod
    def _clean_text(text: str) -> str:
        text = text.replace("\x00", " ")
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{4,}", "\n\n\n", text)
        return text.strip()

    def _find_by_hash(self, digest: str) -> DocumentItem | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    d.id,
                    d.name,
                    d.stored_path,
                    d.extension,
                    d.size_bytes,
                    d.sha256,
                    d.text_length,
                    COUNT(c.id) AS chunk_count,
                    d.created_at,
                    d.updated_at
                FROM documents AS d
                LEFT JOIN document_chunks AS c ON c.document_id = d.id
                WHERE d.sha256 = ?
                GROUP BY d.id
                """,
                (digest,),
            ).fetchone()
        return self._row_to_document(row) if row is not None else None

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
    def _safe_name(name: str) -> str:
        clean = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9._-]+", "_", name)
        return clean[:180] or "document"

    @staticmethod
    def _row_to_document(row: sqlite3.Row) -> DocumentItem:
        return DocumentItem(
            id=int(row["id"]),
            name=str(row["name"]),
            stored_path=str(row["stored_path"]),
            extension=str(row["extension"]),
            size_bytes=int(row["size_bytes"]),
            sha256=str(row["sha256"]),
            text_length=int(row["text_length"]),
            chunk_count=int(row["chunk_count"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

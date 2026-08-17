from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from services.document_store import DocumentItem, DocumentStore
from ui.file_drop import normalize_dropped_paths
from ui.pages.base_page import BasePage


def format_size(size_bytes: int) -> str:
    value = float(size_bytes)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} ГБ"


class DropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(82)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)

        self.title = QLabel("Перетащи файлы сюда")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setStyleSheet("font-size: 17px; font-weight: 700;")

        subtitle = QLabel(
            "PDF, TXT, Markdown, JSON, CSV и исходный код — можно сразу несколько"
        )
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setObjectName("Muted")

        layout.addWidget(self.title)
        layout.addWidget(subtitle)

    def _set_active(self, active: bool) -> None:
        self.setProperty("dropActive", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
        self.title.setText(
            "Отпускай — добавлю файлы"
            if active
            else "Перетащи файлы сюда"
        )

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            local_paths = [
                url.toLocalFile()
                for url in event.mimeData().urls()
                if url.isLocalFile()
            ]
            supported, _rejected = normalize_dropped_paths(local_paths)
            if supported:
                self._set_active(True)
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self._set_active(False)
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._set_active(False)
        local_paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        supported, _rejected = normalize_dropped_paths(local_paths)
        if not supported:
            event.ignore()
            return
        self.files_dropped.emit([str(path) for path in supported])
        event.acceptProposedAction()


class DocumentsPage(BasePage):
    documents_changed = Signal()

    def __init__(self, store: DocumentStore) -> None:
        super().__init__(
            "Documents",
            "Локальные документы и контекст для ответов Юмико.",
        )
        self.store = store
        self.setAcceptDrops(True)

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по документам…")

        self.upload_button = QPushButton("Загрузить")
        self.upload_button.setObjectName("PrimaryButton")
        self.reindex_button = QPushButton("Переиндексировать")
        self.delete_button = QPushButton("Удалить")

        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.upload_button)
        toolbar.addWidget(self.reindex_button)
        toolbar.addWidget(self.delete_button)
        self.content_layout.addLayout(toolbar)

        self.drop_zone = DropZone()
        self.drop_zone.files_dropped.connect(self.import_paths)
        self.content_layout.addWidget(self.drop_zone)

        splitter = QSplitter(Qt.Horizontal)

        table_host = QWidget()
        table_layout = QVBoxLayout(table_host)
        table_layout.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Имя", "Тип", "Размер", "Фрагменты", "Добавлен"]
        )
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.table.verticalHeader().setVisible(False)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)

        table_layout.addWidget(self.table)

        preview_host = QWidget()
        preview_layout = QVBoxLayout(preview_host)
        preview_layout.setContentsMargins(0, 0, 0, 0)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText(
            "Выбери документ, чтобы увидеть извлечённый текст."
        )
        preview_layout.addWidget(self.preview)

        splitter.addWidget(table_host)
        splitter.addWidget(preview_host)
        splitter.setSizes([720, 520])
        self.content_layout.addWidget(splitter, 1)

        self.upload_button.clicked.connect(self.upload_documents)
        self.reindex_button.clicked.connect(self.reindex_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.search.textChanged.connect(lambda _text: self.refresh())
        self.table.itemSelectionChanged.connect(self.show_preview)

        self.refresh()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        local_paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        supported, rejected = normalize_dropped_paths(local_paths)
        if supported:
            self.import_paths([str(path) for path in supported], rejected)
            event.acceptProposedAction()
        else:
            event.ignore()

    def refresh(self) -> None:
        items = self.store.list(self.search.text())
        self.table.setRowCount(len(items))

        for row, item in enumerate(items):
            name = QTableWidgetItem(item.name)
            name.setData(Qt.UserRole, item.id)
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, QTableWidgetItem(item.extension or "—"))
            self.table.setItem(row, 2, QTableWidgetItem(format_size(item.size_bytes)))
            self.table.setItem(row, 3, QTableWidgetItem(str(item.chunk_count)))
            self.table.setItem(row, 4, QTableWidgetItem(item.created_at))

        if not items:
            self.preview.clear()

    def upload_documents(self) -> None:
        files, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            "Добавить документы",
            "",
            (
                "Документы (*.pdf *.txt *.md *.markdown *.json *.jsonl "
                "*.csv *.py *.js *.ts *.tsx *.jsx *.html *.htm *.css "
                "*.scss *.yaml *.yml *.toml *.ini *.cfg *.log *.xml "
                "*.sql *.gd *.bat *.ps1 *.sh);;Все файлы (*)"
            ),
        )
        if files:
            self.import_paths(files)

    def import_paths(
        self,
        paths: list[str],
        pre_rejected: list[Path] | None = None,
    ) -> None:
        supported, rejected = normalize_dropped_paths(paths)
        rejected.extend(pre_rejected or [])

        before_count = len(self.store.list())
        processed = 0
        errors: list[str] = []

        for path in supported:
            try:
                self.store.import_file(path)
                processed += 1
            except Exception as exc:
                errors.append(f"{path.name}: {exc}")

        after_count = len(self.store.list())
        added = max(0, after_count - before_count)
        existing = max(0, processed - added)

        for path in rejected:
            errors.append(f"{path.name or path}: формат не поддерживается")

        self.refresh()
        self.documents_changed.emit()

        lines = [f"Новых документов: {added}"]
        if existing:
            lines.append(f"Уже были в базе: {existing}")
        if errors:
            lines.append("\nНе добавлены:\n" + "\n".join(errors))

        if errors:
            QMessageBox.warning(self, "Documents", "\n".join(lines))
        else:
            QMessageBox.information(self, "Documents", "\n".join(lines))

    def show_preview(self) -> None:
        item = self._selected_item()
        if item is None:
            self.preview.clear()
            return

        text = self.store.get_text(item.id)
        preview_limit = 50000
        if len(text) > preview_limit:
            text = text[:preview_limit] + "\n\n…предпросмотр сокращён…"
        self.preview.setPlainText(text)

    def reindex_selected(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        try:
            self.store.reindex(item.id)
        except Exception as exc:
            QMessageBox.warning(self, "Documents", str(exc))
            return

        self.refresh()
        self.documents_changed.emit()
        QMessageBox.information(self, "Documents", "Документ переиндексирован.")

    def delete_selected(self) -> None:
        item = self._selected_item()
        if item is None:
            return

        answer = QMessageBox.question(
            self,
            "Documents",
            f"Удалить документ «{item.name}» и его индекс?",
        )
        if answer != QMessageBox.Yes:
            return

        self.store.delete(item.id)
        self.refresh()
        self.documents_changed.emit()

    def _selected_item(self) -> DocumentItem | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        cell = self.table.item(row, 0)
        if cell is None:
            return None
        document_id = cell.data(Qt.UserRole)
        if document_id is None:
            return None
        return self.store.get(int(document_id))

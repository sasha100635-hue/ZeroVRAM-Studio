from __future__ import annotations

from PySide6.QtCore import QThreadPool, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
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

from app.config import AppConfig
from services.web_search_service import SearchResult, WebSearchService
from ui.pages.base_page import BasePage
from ui.workers import FunctionWorker


class WebSearchPage(BasePage):
    def __init__(self, config: AppConfig) -> None:
        super().__init__(
            "Search",
            "Поиск в интернете и просмотр найденных страниц.",
        )
        self.config = config
        self.service = WebSearchService()
        self.pool = QThreadPool.globalInstance()
        self.results: list[SearchResult] = []

        toolbar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Что найти в интернете?")
        self.search_button = QPushButton("Найти")
        self.search_button.setObjectName("PrimaryButton")
        self.open_button = QPushButton("Открыть в браузере")

        toolbar.addWidget(self.query, 1)
        toolbar.addWidget(self.search_button)
        toolbar.addWidget(self.open_button)
        self.content_layout.addLayout(toolbar)

        self.status = QLabel(
            "Без ключа используется DuckDuckGo. Для стабильного API можно выбрать Brave в Settings."
        )
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        self.content_layout.addWidget(self.status)

        splitter = QSplitter(Qt.Horizontal)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Заголовок", "Адрес", "Описание"])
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
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        left_layout.addWidget(self.table)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText(
            "Выбери результат — Юмико загрузит текст страницы."
        )
        right_layout.addWidget(self.preview)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([760, 520])
        self.content_layout.addWidget(splitter, 1)

        self.search_button.clicked.connect(self.run_search)
        self.query.returnPressed.connect(self.run_search)
        self.open_button.clicked.connect(self.open_selected)
        self.table.itemSelectionChanged.connect(self.load_preview)

    def run_search(self) -> None:
        query = self.query.text().strip()
        if not query:
            return

        self.search_button.setEnabled(False)
        self.search_button.setText("Ищу…")
        self.status.setText("Выполняется интернет-поиск…")
        self.preview.clear()

        worker = FunctionWorker(
            self.service.search,
            query,
            str(self.config.get("web_search_provider", "duckduckgo")),
            str(self.config.get("brave_api_key", "")),
            int(self.config.get("web_search_results", 5)),
            int(self.config.get("web_timeout", 15)),
        )
        worker.signals.result.connect(self._show_results)
        worker.signals.error.connect(self._show_error)
        worker.signals.finished.connect(self._finish_search)
        self.pool.start(worker)

    def _show_results(self, value: object) -> None:
        self.results = [
            item for item in value
            if isinstance(item, SearchResult)
        ] if isinstance(value, list) else []

        self.table.setRowCount(len(self.results))
        for row, result in enumerate(self.results):
            title = QTableWidgetItem(result.title)
            title.setData(Qt.UserRole, row)
            self.table.setItem(row, 0, title)
            self.table.setItem(row, 1, QTableWidgetItem(result.url))
            self.table.setItem(row, 2, QTableWidgetItem(result.snippet))

        self.status.setText(f"Найдено результатов: {len(self.results)}")
        if self.results:
            self.table.selectRow(0)

    def _show_error(self, error: str) -> None:
        self.status.setText(f"Ошибка: {error}")
        QMessageBox.warning(self, "Web Search", error)

    def _finish_search(self) -> None:
        self.search_button.setEnabled(True)
        self.search_button.setText("Найти")

    def selected_result(self) -> SearchResult | None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.results):
            return None
        return self.results[row]

    def load_preview(self) -> None:
        result = self.selected_result()
        if result is None:
            self.preview.clear()
            return

        self.preview.setPlainText("Загружаю страницу…")
        worker = FunctionWorker(
            self.service.fetch_page,
            result.url,
            int(self.config.get("web_timeout", 15)),
            20000,
        )
        worker.signals.result.connect(self._show_preview)
        worker.signals.error.connect(
            lambda error: self.preview.setPlainText(
                f"{result.title}\n{result.url}\n\n"
                f"{result.snippet}\n\nСтраница не загружена: {error}"
            )
        )
        self.pool.start(worker)

    def _show_preview(self, value: object) -> None:
        if not isinstance(value, tuple) or len(value) != 2:
            return
        title, text = value
        result = self.selected_result()
        url = result.url if result else ""
        self.preview.setPlainText(f"{title}\n{url}\n\n{text}")

    def open_selected(self) -> None:
        result = self.selected_result()
        if result is not None:
            QDesktopServices.openUrl(QUrl(result.url))

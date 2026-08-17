from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from app.config import AppConfig
from app.paths import BACKUPS_DIR, LOGS_DIR
from app.version import APP_AUTHOR, APP_NAME
from services.release_service import ReleaseCheck, ReleaseService, SmokeResult
from ui.pages.base_page import BasePage
from ui.workers import FunctionWorker


class ReleasePage(BasePage):
    setup_requested = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__(
            "Release",
            (
                f"{APP_NAME}\n"
                f"Created by {APP_AUTHOR}\n\n"
                "Финальная проверка, экспорт, backup, crash logs и support bundle."
            ),
        )
        self.config = config
        self.service = ReleaseService()
        self.thread_pool = QThreadPool.globalInstance()

        buttons = QHBoxLayout()
        self.check_button = QPushButton("Проверить сборку")
        self.check_button.setObjectName("PrimaryButton")
        self.model_button = QPushButton("Проверить Ollama")
        self.smoke_button = QPushButton("Полный smoke-test")
        self.export_button = QPushButton("Экспорт всех данных")
        self.support_button = QPushButton("Support bundle")
        self.setup_button = QPushButton("Мастер настройки")
        for button in (
            self.check_button,
            self.model_button,
            self.smoke_button,
            self.export_button,
            self.support_button,
            self.setup_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.content_layout.addLayout(buttons)

        folders = QHBoxLayout()
        self.backups_button = QPushButton("Открыть backups")
        self.logs_button = QPushButton("Открыть logs")
        folders.addWidget(self.backups_button)
        folders.addWidget(self.logs_button)
        folders.addStretch(1)
        self.content_layout.addLayout(folders)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            ["Проверка", "Статус", "Подробности"]
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.content_layout.addWidget(self.table, 1)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(230)
        self.output.setPlaceholderText(
            "Здесь появится вывод smoke-test или путь к архиву."
        )
        self.content_layout.addWidget(self.output)

        self.check_button.clicked.connect(self.run_checks)
        self.model_button.clicked.connect(self.run_model_check)
        self.smoke_button.clicked.connect(self.run_smoke)
        self.export_button.clicked.connect(self.export_data)
        self.support_button.clicked.connect(self.support_bundle)
        self.setup_button.clicked.connect(self.setup_requested.emit)
        self.backups_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(BACKUPS_DIR))
            )
        )
        self.logs_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(LOGS_DIR))
            )
        )

    def run_checks(self) -> None:
        checks = self.service.local_checks()
        checks.append(self.service.compile_check())
        self.show_checks(checks)

    def run_model_check(self) -> None:
        check = self.service.ollama_check(
            str(self.config.get("ollama_url")),
            str(self.config.get("selected_model", "")),
        )
        self.show_checks([check])

    def run_smoke(self) -> None:
        self.smoke_button.setEnabled(False)
        self.output.setPlainText("Запущен полный набор тестов…")
        worker = FunctionWorker(self.service.run_smoke_tests)
        worker.signals.result.connect(self._smoke_result)
        worker.signals.error.connect(
            lambda error: self.output.setPlainText(error)
        )
        worker.signals.finished.connect(
            lambda: self.smoke_button.setEnabled(True)
        )
        self.thread_pool.start(worker)

    def _smoke_result(self, value: object) -> None:
        if not isinstance(value, SmokeResult):
            return
        self.output.setPlainText(value.output)
        QMessageBox.information(
            self,
            "Release",
            (
                "Smoke-test пройден."
                if value.ok
                else f"Smoke-test завершился с кодом {value.exit_code}."
            ),
        )

    def export_data(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Экспорт данных Юмико",
            str(BACKUPS_DIR / "Yumiko_export.zip"),
            "ZIP (*.zip)",
        )
        if not path:
            return
        try:
            result = self.service.export_all_data(Path(path))
        except Exception as exc:
            QMessageBox.warning(self, "Release", str(exc))
            return
        self.output.setPlainText(str(result))

    def support_bundle(self) -> None:
        try:
            result = self.service.create_support_bundle(
                ollama_url=str(self.config.get("ollama_url")),
                model_name=str(
                    self.config.get("selected_model", "")
                ),
            )
        except Exception as exc:
            QMessageBox.warning(self, "Release", str(exc))
            return
        self.output.setPlainText(str(result))

    def show_checks(self, checks: list[ReleaseCheck]) -> None:
        self.table.setRowCount(len(checks))
        for row, check in enumerate(checks):
            self.table.setItem(row, 0, QTableWidgetItem(check.name))
            self.table.setItem(row, 1, QTableWidgetItem(check.status))
            self.table.setItem(row, 2, QTableWidgetItem(check.details))

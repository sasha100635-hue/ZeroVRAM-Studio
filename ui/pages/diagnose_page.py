from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from app.config import AppConfig
from app.paths import BACKUPS_DIR, LOGS_DIR
from services.backup_service import BackupResult, BackupService, RestoreResult
from services.diagnostics_service import DiagnosticCheck, DiagnosticsService
from ui.pages.base_page import BasePage, make_card
from ui.workers import FunctionWorker


class DiagnosePage(BasePage):
    connection_changed = Signal(bool)
    data_restored = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__(
            'Diagnose & Backup',
            'Проверка Ollama, модели, локальных баз, логов и резервных копий.',
        )
        self.config = config
        self.pool = QThreadPool.globalInstance()
        self.backups = BackupService()

        actions = QHBoxLayout()
        self.quick_button = QPushButton('Быстрая проверка')
        self.quick_button.setObjectName('PrimaryButton')
        self.model_button = QPushButton('Тест текста + картинки')
        self.logs_button = QPushButton('Открыть логи')
        actions.addWidget(self.quick_button)
        actions.addWidget(self.model_button)
        actions.addWidget(self.logs_button)
        actions.addStretch(1)
        self.content_layout.addLayout(actions)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(['Компонент', 'Статус', 'Подробности'])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        self.content_layout.addWidget(self.table, 1)

        self.backup_card = make_card(
            'Резервные копии',
            'Сохраняются чаты, картинки, память, документы, настройки и личность. '
            'Код приложения и модели Ollama в backup не входят.',
        )
        backup_layout = self.backup_card.layout()
        backup_actions = QHBoxLayout()
        self.create_backup_button = QPushButton('Создать backup')
        self.create_backup_button.setObjectName('PrimaryButton')
        self.restore_button = QPushButton('Восстановить из backup')
        self.open_backups_button = QPushButton('Открыть папку backups')
        backup_actions.addWidget(self.create_backup_button)
        backup_actions.addWidget(self.restore_button)
        backup_actions.addWidget(self.open_backups_button)
        backup_actions.addStretch(1)
        backup_layout.addLayout(backup_actions)
        self.backup_status = QLabel('Backup ещё не создавался в этой сессии.')
        self.backup_status.setObjectName('Muted')
        self.backup_status.setWordWrap(True)
        backup_layout.addWidget(self.backup_status)
        self.content_layout.addWidget(self.backup_card)

        self.quick_button.clicked.connect(self.run_quick_check)
        self.model_button.clicked.connect(self.run_model_tests)
        self.logs_button.clicked.connect(self.open_logs)
        self.create_backup_button.clicked.connect(self.create_backup)
        self.restore_button.clicked.connect(self.restore_backup)
        self.open_backups_button.clicked.connect(self.open_backups)

    def run_quick_check(self) -> None:
        self._set_diagnostic_busy(True, 'Проверяю систему…')
        service = DiagnosticsService(
            str(self.config.get("ollama_url")),
            str(self.config.get("selected_model", "")),
            str(self.config.get("vision_model", "")),
            str(self.config.get("vision_fallback_model", "")),
        )
        worker = FunctionWorker(service.run_quick)
        worker.signals.result.connect(self._show_checks)
        worker.signals.error.connect(self._diagnostic_error)
        worker.signals.finished.connect(lambda: self._set_diagnostic_busy(False))
        self.pool.start(worker)

    def run_model_tests(self) -> None:
        self._set_diagnostic_busy(True, 'Модель отвечает; это может занять время…')
        service = DiagnosticsService(
            str(self.config.get("ollama_url")),
            str(self.config.get("selected_model", "")),
            str(self.config.get("vision_model", "")),
            str(self.config.get("vision_fallback_model", "")),
        )
        worker = FunctionWorker(service.run_model_tests)
        worker.signals.result.connect(self._show_checks)
        worker.signals.error.connect(self._diagnostic_error)
        worker.signals.finished.connect(lambda: self._set_diagnostic_busy(False))
        self.pool.start(worker)

    def _show_checks(self, value: object) -> None:
        checks = [item for item in value if isinstance(item, DiagnosticCheck)] if isinstance(value, list) else []
        self.table.setRowCount(len(checks))
        overall_online = False
        for row, check in enumerate(checks):
            self.table.setItem(row, 0, QTableWidgetItem(check.component))
            status_item = QTableWidgetItem(check.status)
            if check.status == 'OK':
                status_item.setText('✓ OK')
            elif check.status == 'WARN':
                status_item.setText('! WARN')
            else:
                status_item.setText('✕ ERROR')
            self.table.setItem(row, 1, status_item)
            self.table.setItem(row, 2, QTableWidgetItem(check.details))
            if check.component == 'Ollama':
                overall_online = check.status == 'OK'
        if any(check.component == 'Ollama' for check in checks):
            self.connection_changed.emit(overall_online)

    def _diagnostic_error(self, error: str) -> None:
        QMessageBox.warning(self, 'Diagnose', error)

    def _set_diagnostic_busy(self, busy: bool, text: str = '') -> None:
        self.quick_button.setEnabled(not busy)
        self.model_button.setEnabled(not busy)
        if busy:
            self.table.setRowCount(1)
            self.table.setItem(0, 0, QTableWidgetItem('Выполнение'))
            self.table.setItem(0, 1, QTableWidgetItem('…'))
            self.table.setItem(0, 2, QTableWidgetItem(text))

    def create_backup(self) -> None:
        self.create_backup_button.setEnabled(False)
        self.backup_status.setText('Создаю согласованный backup…')
        worker = FunctionWorker(self.backups.create_backup)
        worker.signals.result.connect(self._backup_created)
        worker.signals.error.connect(self._backup_error)
        worker.signals.finished.connect(lambda: self.create_backup_button.setEnabled(True))
        self.pool.start(worker)

    def _backup_created(self, value: object) -> None:
        if not isinstance(value, BackupResult):
            return
        megabytes = value.size_bytes / 1024 / 1024
        self.backup_status.setText(
            f'Backup готов: {value.backup_path}\nФайлов: {value.file_count}; размер: {megabytes:.2f} МБ.'
        )
        QMessageBox.information(self, 'Backup готов', str(value.backup_path))

    def _backup_error(self, error: str) -> None:
        self.backup_status.setText(f'Ошибка backup: {error}')
        QMessageBox.warning(self, 'Backup', error)

    def restore_backup(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(
            self,
            'Выбрать backup Юмико',
            str(BACKUPS_DIR),
            'Yumiko backup (*.zip);;ZIP (*.zip)',
        )
        if not file_name:
            return
        answer = QMessageBox.warning(
            self,
            'Восстановление backup',
            'Текущие config и data будут заменены содержимым backup.\n'
            'Перед восстановлением Юмико автоматически создаст страховочную копию.\n\n'
            'Продолжить?',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self.restore_button.setEnabled(False)
        self.backup_status.setText('Проверяю и восстанавливаю backup…')
        worker = FunctionWorker(self.backups.restore_backup, Path(file_name))
        worker.signals.result.connect(self._backup_restored)
        worker.signals.error.connect(self._backup_error)
        worker.signals.finished.connect(lambda: self.restore_button.setEnabled(True))
        self.pool.start(worker)

    def _backup_restored(self, value: object) -> None:
        if not isinstance(value, RestoreResult):
            return
        self.backup_status.setText(
            f'Восстановлено: {", ".join(value.restored_items)}.\n'
            f'Страховочная копия: {value.safety_backup}'
        )
        self.data_restored.emit()
        QMessageBox.information(
            self,
            'Backup восстановлен',
            'Данные восстановлены. Полностью перезапусти Юмико, чтобы все страницы '
            'перечитали настройки и базы.\n\n'
            f'Страховочная копия:\n{value.safety_backup}',
        )

    @staticmethod
    def open_logs() -> None:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOGS_DIR)))

    @staticmethod
    def open_backups() -> None:
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(BACKUPS_DIR)))

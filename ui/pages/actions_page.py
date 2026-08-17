from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from services.action_service import ActionProposal, ActionService
from services.action_store import ActionStore
from ui.pages.base_page import BasePage


class ActionsPage(BasePage):
    data_changed = Signal(tuple)

    def __init__(
        self,
        service: ActionService,
        store: ActionStore,
    ) -> None:
        super().__init__(
            "Actions",
            "Команды Юмико, безопасное подтверждение и журнал выполненных действий.",
        )
        self.service = service
        self.store = store
        self.current_proposal: ActionProposal | None = None

        self.command = QPlainTextEdit()
        self.command.setMaximumHeight(105)
        self.command.setPlaceholderText(
            'Например: Создай проект «Продвижение»\n'
            'Добавь задачу «Оформить GitHub»\n'
            'Изучи тему «Промпты Kling»'
        )
        self.content_layout.addWidget(self.command)

        actions = QHBoxLayout()
        self.preview_button = QPushButton("Распознать")
        self.preview_button.setObjectName("PrimaryButton")
        self.execute_button = QPushButton("Выполнить")
        self.execute_button.setEnabled(False)
        self.refresh_button = QPushButton("Обновить журнал")
        actions.addWidget(self.preview_button)
        actions.addWidget(self.execute_button)
        actions.addWidget(self.refresh_button)
        actions.addStretch(1)
        self.content_layout.addLayout(actions)

        self.preview = QLabel("Команда ещё не распознана.")
        self.preview.setWordWrap(True)
        self.preview.setObjectName("WorkspaceStat")
        self.content_layout.addWidget(self.preview)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Дата", "Команда", "Действие", "Статус", "Результат"]
        )
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.content_layout.addWidget(self.table, 1)

        self.preview_button.clicked.connect(self.preview_command)
        self.execute_button.clicked.connect(self.execute_command)
        self.refresh_button.clicked.connect(self.refresh)
        self.refresh()

    def preview_command(self) -> None:
        proposal = self.service.propose(self.command.toPlainText())
        self.current_proposal = proposal
        if proposal is None:
            self.preview.setText(
                "Не удалось распознать действие. Используй одну из команд из подсказки."
            )
            self.execute_button.setEnabled(False)
            return
        safety = (
            "потребуется подтверждение"
            if proposal.requires_confirmation
            else "только чтение"
        )
        self.preview.setText(f"{proposal.summary}\nРежим: {safety}")
        self.execute_button.setEnabled(True)

    def execute_command(self) -> None:
        proposal = self.current_proposal
        command = self.command.toPlainText().strip()
        if proposal is None:
            return
        if proposal.requires_confirmation:
            answer = QMessageBox.question(
                self,
                "Actions",
                f"{proposal.summary}?\n\nКоманда:\n{command}",
            )
            if answer != QMessageBox.Yes:
                self.service.cancel(command, proposal)
                self.refresh()
                return
        try:
            result = self.service.execute(command, proposal)
        except Exception as exc:
            QMessageBox.warning(self, "Actions", str(exc))
            self.refresh()
            return
        self.preview.setText(result.text)
        self.data_changed.emit(result.changed)
        self.refresh()

    def refresh(self) -> None:
        logs = self.store.list()
        self.table.setRowCount(len(logs))
        for row, item in enumerate(logs):
            self.table.setItem(row, 0, QTableWidgetItem(item.created_at[:19]))
            self.table.setItem(row, 1, QTableWidgetItem(item.command))
            self.table.setItem(row, 2, QTableWidgetItem(item.action_type))
            self.table.setItem(row, 3, QTableWidgetItem(item.status))
            self.table.setItem(row, 4, QTableWidgetItem(item.result))

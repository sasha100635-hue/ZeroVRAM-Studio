from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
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

from services.project_store import ProjectStore
from services.task_store import Task, TaskStore
from ui.pages.base_page import BasePage
from ui.workspace_ui import (
    PRIORITY_LABELS,
    TASK_STATUS_LABELS,
    add_mapping_items,
    select_data,
)


class TasksPage(BasePage):
    tasks_changed = Signal()

    def __init__(
        self,
        task_store: TaskStore,
        project_store: ProjectStore,
    ) -> None:
        super().__init__(
            "Tasks",
            "Локальные задачи, сроки, приоритеты и связь с проектами.",
        )
        self.task_store = task_store
        self.project_store = project_store
        self.current_task_id: int | None = None

        stats = QHBoxLayout()
        self.total_label = QLabel()
        self.progress_label = QLabel()
        self.done_label = QLabel()
        for label in (
            self.total_label,
            self.progress_label,
            self.done_label,
        ):
            label.setObjectName("WorkspaceStat")
            stats.addWidget(label)
        stats.addStretch(1)
        self.content_layout.addLayout(stats)

        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по задачам…")

        self.project_filter = QComboBox()
        self.status_filter = QComboBox()
        self.status_filter.addItem("Все статусы", "all")
        add_mapping_items(
            self.status_filter,
            TASK_STATUS_LABELS,
        )

        self.new_button = QPushButton("Новая задача")
        self.new_button.setObjectName("PrimaryButton")

        filters.addWidget(self.search, 1)
        filters.addWidget(self.project_filter)
        filters.addWidget(self.status_filter)
        filters.addWidget(self.new_button)
        self.content_layout.addLayout(filters)

        splitter = QSplitter(Qt.Horizontal)

        table_host = QWidget()
        table_layout = QVBoxLayout(table_host)
        table_layout.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Задача", "Проект", "Статус", "Приоритет", "Срок"]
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
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for column in (2, 3, 4):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeToContents,
            )
        table_layout.addWidget(self.table)

        editor = QFrame()
        editor.setObjectName("WorkspaceEditor")
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(16, 16, 16, 16)

        form = QFormLayout()
        form.setSpacing(10)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Что нужно сделать?")

        self.project_edit = QComboBox()

        self.status_edit = QComboBox()
        add_mapping_items(
            self.status_edit,
            TASK_STATUS_LABELS,
        )

        self.priority_edit = QComboBox()
        add_mapping_items(
            self.priority_edit,
            PRIORITY_LABELS,
        )

        self.due_edit = QLineEdit()
        self.due_edit.setPlaceholderText("ГГГГ-ММ-ДД или пусто")

        self.details_edit = QPlainTextEdit()
        self.details_edit.setPlaceholderText(
            "Подробности, критерии готовности и важные заметки…"
        )
        self.details_edit.setMaximumHeight(220)

        form.addRow("Задача", self.title_edit)
        form.addRow("Проект", self.project_edit)
        form.addRow("Статус", self.status_edit)
        form.addRow("Приоритет", self.priority_edit)
        form.addRow("Срок", self.due_edit)
        form.addRow("Подробности", self.details_edit)
        editor_layout.addLayout(form)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Сохранить")
        self.save_button.setObjectName("PrimaryButton")
        self.done_button = QPushButton("Отметить готовой")
        self.delete_button = QPushButton("Удалить")

        actions.addWidget(self.save_button)
        actions.addWidget(self.done_button)
        actions.addWidget(self.delete_button)
        editor_layout.addLayout(actions)
        editor_layout.addStretch(1)

        splitter.addWidget(table_host)
        splitter.addWidget(editor)
        splitter.setSizes([780, 500])
        self.content_layout.addWidget(splitter, 1)

        self.search.textChanged.connect(lambda _text: self.refresh())
        self.project_filter.currentIndexChanged.connect(
            lambda _index: self.refresh()
        )
        self.status_filter.currentIndexChanged.connect(
            lambda _index: self.refresh()
        )
        self.new_button.clicked.connect(self.start_new_task)
        self.save_button.clicked.connect(self.save_task)
        self.done_button.clicked.connect(self.mark_done)
        self.delete_button.clicked.connect(self.delete_task)
        self.table.itemSelectionChanged.connect(
            self.load_selected_task
        )

        self.refresh_projects()
        self.start_new_task()
        self.refresh()

    def refresh_projects(self) -> None:
        filter_value = self.project_filter.currentData()
        editor_value = self.project_edit.currentData()

        projects = self.project_store.list()

        self.project_filter.blockSignals(True)
        self.project_filter.clear()
        self.project_filter.addItem("Все проекты", None)
        for project in projects:
            self.project_filter.addItem(project.name, project.id)
        self.project_filter.blockSignals(False)

        self.project_edit.clear()
        self.project_edit.addItem("Без проекта", None)
        for project in projects:
            self.project_edit.addItem(project.name, project.id)

        select_data(self.project_filter, filter_value)
        select_data(self.project_edit, editor_value)

    def refresh(self) -> None:
        project_id = self.project_filter.currentData()
        tasks = self.task_store.list(
            query=self.search.text(),
            project_id=(
                int(project_id)
                if project_id is not None
                else None
            ),
            status=str(self.status_filter.currentData()),
        )
        self.table.setRowCount(len(tasks))

        for row, task in enumerate(tasks):
            title = QTableWidgetItem(task.title)
            title.setData(Qt.UserRole, task.id)
            self.table.setItem(row, 0, title)
            self.table.setItem(
                row,
                1,
                QTableWidgetItem(task.project_name or "—"),
            )
            self.table.setItem(
                row,
                2,
                QTableWidgetItem(
                    TASK_STATUS_LABELS.get(
                        task.status,
                        task.status,
                    )
                ),
            )
            self.table.setItem(
                row,
                3,
                QTableWidgetItem(
                    PRIORITY_LABELS.get(
                        task.priority,
                        task.priority,
                    )
                ),
            )
            self.table.setItem(
                row,
                4,
                QTableWidgetItem(task.due_date or "—"),
            )

        stats = self.task_store.stats()
        self.total_label.setText(f"Всего: {stats['total']}")
        self.progress_label.setText(
            f"В работе: {stats['in_progress']}"
        )
        self.done_label.setText(f"Готово: {stats['done']}")

    def start_new_task(
        self,
        project_id: int | None = None,
    ) -> None:
        self.current_task_id = None
        self.table.clearSelection()
        self.title_edit.clear()
        self.details_edit.clear()
        self.due_edit.clear()
        select_data(self.status_edit, "todo")
        select_data(self.priority_edit, "normal")
        select_data(self.project_edit, project_id)
        self.title_edit.setFocus()

    def selected_task(self) -> Task | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        task_id = item.data(Qt.UserRole)
        if task_id is None:
            return None
        return self.task_store.get(int(task_id))

    def load_selected_task(self) -> None:
        task = self.selected_task()
        if task is None:
            return
        self.current_task_id = task.id
        self.title_edit.setText(task.title)
        self.details_edit.setPlainText(task.details)
        self.due_edit.setText(task.due_date or "")
        select_data(self.project_edit, task.project_id)
        select_data(self.status_edit, task.status)
        select_data(self.priority_edit, task.priority)

    def save_task(self) -> None:
        project_id = self.project_edit.currentData()
        try:
            if self.current_task_id is None:
                task_id = self.task_store.create(
                    title=self.title_edit.text(),
                    project_id=(
                        int(project_id)
                        if project_id is not None
                        else None
                    ),
                    details=self.details_edit.toPlainText(),
                    status=str(self.status_edit.currentData()),
                    priority=str(self.priority_edit.currentData()),
                    due_date=self.due_edit.text(),
                )
                self.current_task_id = task_id
                message = "Задача создана."
            else:
                self.task_store.update(
                    task_id=self.current_task_id,
                    title=self.title_edit.text(),
                    project_id=(
                        int(project_id)
                        if project_id is not None
                        else None
                    ),
                    details=self.details_edit.toPlainText(),
                    status=str(self.status_edit.currentData()),
                    priority=str(self.priority_edit.currentData()),
                    due_date=self.due_edit.text(),
                )
                message = "Задача сохранена."
        except Exception as exc:
            QMessageBox.warning(self, "Tasks", str(exc))
            return

        self.refresh()
        self._select_task(self.current_task_id)
        self.tasks_changed.emit()
        QMessageBox.information(self, "Tasks", message)

    def mark_done(self) -> None:
        task = self.selected_task()
        if task is None and self.current_task_id is not None:
            task = self.task_store.get(self.current_task_id)
        if task is None:
            return

        try:
            self.task_store.mark_done(task.id)
        except Exception as exc:
            QMessageBox.warning(self, "Tasks", str(exc))
            return

        self.refresh()
        self._select_task(task.id)
        self.load_selected_task()
        self.tasks_changed.emit()

    def delete_task(self) -> None:
        task = self.selected_task()
        if task is None:
            return

        answer = QMessageBox.question(
            self,
            "Tasks",
            f"Удалить задачу «{task.title}»?",
        )
        if answer != QMessageBox.Yes:
            return

        self.task_store.delete(task.id)
        self.start_new_task()
        self.refresh()
        self.tasks_changed.emit()

    def _select_task(self, task_id: int | None) -> None:
        if task_id is None:
            return
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and int(item.data(Qt.UserRole)) == int(task_id):
                self.table.selectRow(row)
                return

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QFrame,
    QFileDialog,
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

from services.project_store import Project, ProjectStore
from services.project_brain_service import ProjectBrainService
from ui.pages.base_page import BasePage
from ui.workspace_ui import (
    PRIORITY_LABELS,
    PROJECT_STATUS_LABELS,
    add_mapping_items,
    select_data,
)


class ProjectsPage(BasePage):
    open_project_chat = Signal(int)
    create_task = Signal(int)
    projects_changed = Signal()

    def __init__(self, store: ProjectStore) -> None:
        super().__init__(
            "Projects",
            "Рабочие области, заметки, прогресс и чат с контекстом проекта.",
        )
        self.store = store
        self.project_brain = ProjectBrainService()
        self.current_project_id: int | None = None

        stats_row = QHBoxLayout()
        self.total_label = QLabel()
        self.active_label = QLabel()
        self.tasks_label = QLabel()
        for label in (
            self.total_label,
            self.active_label,
            self.tasks_label,
        ):
            label.setObjectName("WorkspaceStat")
            stats_row.addWidget(label)
        stats_row.addStretch(1)
        self.content_layout.addLayout(stats_row)

        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по проектам…")
        self.status_filter = QComboBox()
        self.status_filter.addItem("Все статусы", "all")
        add_mapping_items(
            self.status_filter,
            PROJECT_STATUS_LABELS,
        )
        self.new_button = QPushButton("Новый проект")
        self.new_button.setObjectName("PrimaryButton")

        filters.addWidget(self.search, 1)
        filters.addWidget(self.status_filter)
        filters.addWidget(self.new_button)
        self.content_layout.addLayout(filters)

        splitter = QSplitter(Qt.Horizontal)

        table_host = QWidget()
        table_layout = QVBoxLayout(table_host)
        table_layout.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Проект", "Статус", "Приоритет", "Задачи", "Обновлён"]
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
        for column in range(1, 5):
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

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Название проекта")

        self.status_edit = QComboBox()
        add_mapping_items(
            self.status_edit,
            PROJECT_STATUS_LABELS,
        )

        self.priority_edit = QComboBox()
        add_mapping_items(
            self.priority_edit,
            PRIORITY_LABELS,
        )

        self.description_edit = QPlainTextEdit()
        self.description_edit.setPlaceholderText(
            "Цель проекта, результат и важный контекст…"
        )
        self.description_edit.setMaximumHeight(150)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText(
            "Рабочие заметки, решения и ограничения…"
        )
        self.notes_edit.setMaximumHeight(180)

        self.root_edit = QLineEdit()
        self.root_edit.setPlaceholderText(
            "Папка исходников для Project Brain"
        )
        self.browse_root_button = QPushButton("Выбрать папку")
        root_row = QHBoxLayout()
        root_row.addWidget(self.root_edit, 1)
        root_row.addWidget(self.browse_root_button)
        root_host = QWidget()
        root_host.setLayout(root_row)

        form.addRow("Название", self.name_edit)
        form.addRow("Статус", self.status_edit)
        form.addRow("Приоритет", self.priority_edit)
        form.addRow("Описание", self.description_edit)
        form.addRow("Заметки", self.notes_edit)
        form.addRow("Project Brain", root_host)
        editor_layout.addLayout(form)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Сохранить")
        self.save_button.setObjectName("PrimaryButton")
        self.delete_button = QPushButton("Удалить")
        self.chat_button = QPushButton("Чат по проекту")
        self.task_button = QPushButton("Добавить задачу")
        self.index_button = QPushButton(
            "Индексировать Project Brain"
        )

        actions.addWidget(self.save_button)
        actions.addWidget(self.chat_button)
        actions.addWidget(self.task_button)
        actions.addWidget(self.index_button)
        actions.addWidget(self.delete_button)
        editor_layout.addLayout(actions)
        editor_layout.addStretch(1)

        splitter.addWidget(table_host)
        splitter.addWidget(editor)
        splitter.setSizes([760, 520])
        self.content_layout.addWidget(splitter, 1)

        self.search.textChanged.connect(lambda _text: self.refresh())
        self.status_filter.currentIndexChanged.connect(
            lambda _index: self.refresh()
        )
        self.new_button.clicked.connect(self.clear_editor)
        self.save_button.clicked.connect(self.save_project)
        self.delete_button.clicked.connect(self.delete_project)
        self.chat_button.clicked.connect(self.open_chat)
        self.task_button.clicked.connect(self.add_task)
        self.browse_root_button.clicked.connect(self.choose_root)
        self.index_button.clicked.connect(
            self.index_project_brain
        )
        self.table.itemSelectionChanged.connect(
            self.load_selected_project
        )

        self.clear_editor()
        self.refresh()

    def refresh(self) -> None:
        projects = self.store.list(
            self.search.text(),
            str(self.status_filter.currentData()),
        )
        self.table.setRowCount(len(projects))

        for row, project in enumerate(projects):
            name = QTableWidgetItem(project.name)
            name.setData(Qt.UserRole, project.id)
            self.table.setItem(row, 0, name)
            self.table.setItem(
                row,
                1,
                QTableWidgetItem(
                    PROJECT_STATUS_LABELS.get(
                        project.status,
                        project.status,
                    )
                ),
            )
            self.table.setItem(
                row,
                2,
                QTableWidgetItem(
                    PRIORITY_LABELS.get(
                        project.priority,
                        project.priority,
                    )
                ),
            )
            self.table.setItem(
                row,
                3,
                QTableWidgetItem(
                    f"{project.task_done}/{project.task_total}"
                ),
            )
            self.table.setItem(
                row,
                4,
                QTableWidgetItem(project.updated_at[:16]),
            )

        self._refresh_stats()

    def _refresh_stats(self) -> None:
        stats = self.store.stats()
        self.total_label.setText(
            f"Проектов: {stats['projects_total']}"
        )
        self.active_label.setText(
            f"Активных: {stats['active']}"
        )
        self.tasks_label.setText(
            f"Задачи: {stats['tasks_done']}/{stats['tasks_total']}"
        )

    def clear_editor(self) -> None:
        self.current_project_id = None
        self.table.clearSelection()
        self.name_edit.clear()
        self.description_edit.clear()
        self.notes_edit.clear()
        self.root_edit.clear()
        select_data(self.status_edit, "active")
        select_data(self.priority_edit, "normal")
        self.name_edit.setFocus()

    def load_selected_project(self) -> None:
        project = self.selected_project()
        if project is None:
            return
        self.current_project_id = project.id
        self.name_edit.setText(project.name)
        self.description_edit.setPlainText(project.description)
        self.notes_edit.setPlainText(project.notes)
        self.root_edit.setText(
            self.project_brain.get_root(project.id)
        )
        select_data(self.status_edit, project.status)
        select_data(self.priority_edit, project.priority)

    def choose_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Выбери папку исходников проекта",
            self.root_edit.text().strip(),
        )

        if selected:
            self.root_edit.setText(selected)

    def index_project_brain(self) -> None:
        project = self.selected_project()

        if (
            project is None
            and self.current_project_id is not None
        ):
            project = self.store.get(
                self.current_project_id
            )

        if project is None:
            QMessageBox.information(
                self,
                "Project Brain",
                "Сначала сохрани проект.",
            )
            return

        try:
            root = self.root_edit.text().strip()

            if root:
                self.project_brain.set_root(
                    project.id,
                    root,
                )

            result = (
                self.project_brain
                .index_project(project.id)
            )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Project Brain",
                str(exc),
            )
            return

        QMessageBox.information(
            self,
            "Project Brain",
            (
                "Индекс готов. "
                f"Файлов: {result['files']}; "
                f"символов: {result['chars']}"
            ),
        )

    def selected_project(self) -> Project | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        project_id = item.data(Qt.UserRole)
        if project_id is None:
            return None
        return self.store.get(int(project_id))

    def save_project(self) -> None:
        try:
            if self.current_project_id is None:
                project_id = self.store.create(
                    name=self.name_edit.text(),
                    description=self.description_edit.toPlainText(),
                    notes=self.notes_edit.toPlainText(),
                    status=str(self.status_edit.currentData()),
                    priority=str(self.priority_edit.currentData()),
                )
                self.current_project_id = project_id
                message = "Проект создан."
            else:
                self.store.update(
                    project_id=self.current_project_id,
                    name=self.name_edit.text(),
                    description=self.description_edit.toPlainText(),
                    notes=self.notes_edit.toPlainText(),
                    status=str(self.status_edit.currentData()),
                    priority=str(self.priority_edit.currentData()),
                )
                message = "Проект сохранён."
        except Exception as exc:
            QMessageBox.warning(self, "Projects", str(exc))
            return

        if (
            self.current_project_id is not None
            and self.root_edit.text().strip()
        ):
            self.project_brain.set_root(
                self.current_project_id,
                self.root_edit.text().strip(),
            )

        self.refresh()
        self._select_project(self.current_project_id)
        self.projects_changed.emit()
        QMessageBox.information(self, "Projects", message)

    def delete_project(self) -> None:
        project = self.selected_project()
        if project is None:
            return

        answer = QMessageBox.question(
            self,
            "Projects",
            (
                f"Удалить проект «{project.name}»?\n\n"
                "Его задачи останутся, но станут без проекта."
            ),
        )
        if answer != QMessageBox.Yes:
            return

        self.store.delete(project.id)
        self.clear_editor()
        self.refresh()
        self.projects_changed.emit()

    def open_chat(self) -> None:
        project = self.selected_project()
        if project is None and self.current_project_id is not None:
            project = self.store.get(self.current_project_id)
        if project is None:
            QMessageBox.information(
                self,
                "Projects",
                "Сначала выбери или сохрани проект.",
            )
            return
        self.open_project_chat.emit(project.id)

    def add_task(self) -> None:
        project = self.selected_project()
        if project is None and self.current_project_id is not None:
            project = self.store.get(self.current_project_id)
        if project is None:
            QMessageBox.information(
                self,
                "Projects",
                "Сначала выбери или сохрани проект.",
            )
            return
        self.create_task.emit(project.id)

    def _select_project(self, project_id: int | None) -> None:
        if project_id is None:
            return
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and int(item.data(Qt.UserRole)) == int(project_id):
                self.table.selectRow(row)
                return

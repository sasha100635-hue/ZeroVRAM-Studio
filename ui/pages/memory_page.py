from __future__ import annotations

import sqlite3
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from services.chat_store import ChatStore
from services.memory_review_service import MemoryReviewService
from services.memory_store import MemoryItem, MemoryStore
from services.project_store import ProjectStore
from ui.memory_review_dialog import MemoryReviewDialog
from ui.pages.base_page import BasePage


CATEGORIES = [
    "Общее",
    "Предпочтения",
    "Личное",
    "Работа",
    "Проекты",
]


class MemoryDialog(QDialog):
    def __init__(
        self,
        parent=None,
        item: MemoryItem | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(
            "Изменить память" if item is not None else "Добавить память"
        )
        self.resize(620, 310)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(CATEGORIES)

        self.content = QPlainTextEdit()
        self.content.setPlaceholderText("Что Юмико должна помнить?")
        self.content.setMinimumHeight(120)

        self.importance = QSpinBox()
        self.importance.setRange(1, 5)
        self.importance.setValue(3)

        if item is not None:
            self.category.setCurrentText(item.category)
            self.content.setPlainText(item.content)
            self.importance.setValue(item.importance)

        form.addRow("Категория", self.category)
        form.addRow("Запись", self.content)
        form.addRow("Важность", self.importance)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class MemoryPage(BasePage):
    def __init__(
        self,
        store: MemoryStore,
        chat_store: ChatStore | None = None,
        conversation_provider: Callable[
            [],
            tuple[
                int | None,
                int | None,
            ],
        ] | None = None,
        project_store: ProjectStore | None = None,
    ) -> None:
        super().__init__(
            "Memory",
            "Ручная и автоматически выделенная память Юмико.",
        )
        self.store = store
        self.chat_store = chat_store
        self.conversation_provider = conversation_provider
        self.review_service = MemoryReviewService()
        self.project_store = project_store or ProjectStore()
        self.project_names: dict[int, str] = {}

        self.stats_label = QLabel()
        self.stats_label.setWordWrap(True)
        self.stats_label.setObjectName(
            "WorkspaceStat"
        )
        self.content_layout.addWidget(
            self.stats_label
        )

        filters = QHBoxLayout()

        self.namespace_filter = QComboBox()
        self.namespace_filter.addItem(
            "Все пространства",
            "",
        )
        self.namespace_filter.addItem(
            "Общее постоянное",
            "GLOBAL",
        )
        self.namespace_filter.addItem(
            "Общение",
            "SOCIAL",
        )
        self.namespace_filter.addItem(
            "Проекты",
            "PROJECTS",
        )
        self.namespace_filter.addItem(
            "Промпты",
            "PROMPTS",
        )

        self.project_filter = QComboBox()

        self.state_filter = QComboBox()
        self.state_filter.addItem(
            "Только активные",
            1,
        )
        self.state_filter.addItem(
            "Только отключённые",
            0,
        )
        self.state_filter.addItem(
            "Все состояния",
            -1,
        )

        filters.addWidget(
            self.namespace_filter,
            1,
        )
        filters.addWidget(
            self.project_filter,
            1,
        )
        filters.addWidget(
            self.state_filter,
            1,
        )

        self.content_layout.addLayout(
            filters
        )

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по памяти…")

        self.add_button = QPushButton("Добавить")
        self.add_button.setObjectName("PrimaryButton")
        self.edit_button = QPushButton("Изменить")
        self.toggle_button = QPushButton("Вкл/выкл")
        self.delete_button = QPushButton("Удалить")
        self.clear_auto_button = QPushButton("Удалить авто-память")
        self.review_chat_button = QPushButton(
            "Разобрать чат"
        )
        self.review_chat_button.setObjectName(
            "PrimaryButton"
        )

        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.add_button)
        toolbar.addWidget(self.edit_button)
        toolbar.addWidget(self.toggle_button)
        toolbar.addWidget(self.delete_button)
        toolbar.addWidget(self.clear_auto_button)
        toolbar.addWidget(
            self.review_chat_button
        )
        self.content_layout.addLayout(toolbar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [
                "Вкл",
                "Пространство",
                "Категория",
                "Проект",
                "Память",
                "Важность",
                "Источник",
                "Обновлено",
            ]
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
        for column in (0, 1, 2, 3, 5, 6, 7):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeToContents,
            )

        header.setSectionResizeMode(
            4,
            QHeaderView.Stretch,
        )

        self.content_layout.addWidget(self.table, 1)

        self.add_button.clicked.connect(self.add_memory)
        self.edit_button.clicked.connect(self.edit_selected)
        self.toggle_button.clicked.connect(self.toggle_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.clear_auto_button.clicked.connect(self.clear_auto_memory)
        self.review_chat_button.clicked.connect(
            self.review_current_chat
        )
        self.search.textChanged.connect(
            lambda _text: self.refresh()
        )

        self.namespace_filter.currentIndexChanged.connect(
            lambda _index: self.refresh()
        )

        self.project_filter.currentIndexChanged.connect(
            lambda _index: self.refresh()
        )

        self.state_filter.currentIndexChanged.connect(
            lambda _index: self.refresh()
        )

        self.table.doubleClicked.connect(
            lambda _index: self.edit_selected()
        )

        self._reload_projects()
        self.refresh()

    def _connect_memory(
        self,
    ) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.store.path,
            timeout=30,
        )
        connection.row_factory = sqlite3.Row
        return connection

    def _reload_projects(self) -> None:
        self.project_filter.blockSignals(True)
        self.project_filter.clear()

        self.project_filter.addItem(
            "Все проекты",
            ("all", None),
        )
        self.project_filter.addItem(
            "Без проекта",
            ("none", None),
        )

        self.project_names = {}

        for project in self.project_store.list():
            self.project_names[
                project.id
            ] = project.name

            self.project_filter.addItem(
                project.name,
                ("exact", project.id),
            )

        self.project_filter.blockSignals(
            False
        )

    def refresh(self) -> None:
        where: list[str] = []
        values: list[object] = []

        search = self.search.text().strip()

        if search:
            pattern = f"%{search}%"

            where.append(
                "(category LIKE ? "
                "OR content LIKE ? "
                "OR source LIKE ?)"
            )

            values.extend(
                (
                    pattern,
                    pattern,
                    pattern,
                )
            )

        namespace = str(
            self.namespace_filter.currentData()
            or ""
        )

        if namespace:
            where.append(
                "namespace = ?"
            )
            values.append(namespace)

        mode, project_id = (
            self.project_filter.currentData()
            or ("all", None)
        )

        if mode == "none":
            where.append(
                "project_id IS NULL"
            )

        elif (
            mode == "exact"
            and project_id is not None
        ):
            where.append(
                "project_id = ?"
            )
            values.append(
                int(project_id)
            )

        state = int(
            self.state_filter.currentData()
        )

        if state in (0, 1):
            where.append(
                "enabled = ?"
            )
            values.append(state)

        query = """
            SELECT
                id,
                category,
                content,
                importance,
                source,
                updated_at,
                namespace,
                project_id,
                enabled
            FROM memory_items
        """

        if where:
            query += (
                " WHERE "
                + " AND ".join(where)
            )

        query += (
            " ORDER BY "
            "importance DESC, "
            "updated_at DESC, "
            "id DESC"
        )

        with self._connect_memory() as connection:
            rows = connection.execute(
                query,
                values,
            ).fetchall()

            total = int(
                connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM memory_items
                    """
                ).fetchone()[0]
            )

            active = int(
                connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM memory_items
                    WHERE enabled = 1
                    """
                ).fetchone()[0]
            )

            counts = dict(
                connection.execute(
                    """
                    SELECT
                        namespace,
                        COUNT(*)
                    FROM memory_items
                    GROUP BY namespace
                    """
                ).fetchall()
            )

            integrity = str(
                connection.execute(
                    "PRAGMA integrity_check"
                ).fetchone()[0]
            )

        labels = {
            "GLOBAL": "Общее постоянное",
            "SOCIAL": "Общение",
            "PROJECTS": "Проекты",
            "PROMPTS": "Промпты",
        }

        self.table.setRowCount(
            len(rows)
        )

        for row_index, row in enumerate(
            rows
        ):
            state_item = QTableWidgetItem(
                "✓"
                if bool(row["enabled"])
                else "—"
            )

            state_item.setData(
                Qt.UserRole,
                int(row["id"]),
            )

            self.table.setItem(
                row_index,
                0,
                state_item,
            )

            self.table.setItem(
                row_index,
                1,
                QTableWidgetItem(
                    labels.get(
                        str(row["namespace"]),
                        str(row["namespace"]),
                    )
                ),
            )

            self.table.setItem(
                row_index,
                2,
                QTableWidgetItem(
                    str(row["category"])
                ),
            )

            project_name = "Без проекта"

            if row["project_id"] is not None:
                project_number = int(
                    row["project_id"]
                )

                project_name = (
                    self.project_names.get(
                        project_number,
                        f"Проект #{project_number}",
                    )
                )

            self.table.setItem(
                row_index,
                3,
                QTableWidgetItem(
                    project_name
                ),
            )

            self.table.setItem(
                row_index,
                4,
                QTableWidgetItem(
                    str(row["content"])
                ),
            )

            self.table.setItem(
                row_index,
                5,
                QTableWidgetItem(
                    "★"
                    * int(
                        row["importance"]
                    )
                ),
            )

            source_value = str(
                row["source"]
            )

            if source_value == "auto":
                source = "Авто"
            elif source_value == "quarantine_recursive":
                source = "Карантин"
            else:
                source = "Вручную"

            self.table.setItem(
                row_index,
                6,
                QTableWidgetItem(source),
            )

            self.table.setItem(
                row_index,
                7,
                QTableWidgetItem(
                    str(row["updated_at"])
                ),
            )

        self.stats_label.setText(
            f"Всего: {total} · "
            f"активных: {active} · "
            f"отключено: {total - active} · "
            f"GLOBAL: {counts.get('GLOBAL', 0)} · "
            f"SOCIAL: {counts.get('SOCIAL', 0)} · "
            f"PROJECTS: {counts.get('PROJECTS', 0)} · "
            f"PROMPTS: {counts.get('PROMPTS', 0)} · "
            f"SQLite: {integrity}"
        )

    def review_current_chat(self) -> None:
        if (
            self.chat_store is None
            or self.conversation_provider
            is None
        ):
            QMessageBox.information(
                self,
                "Разбор чата",
                "Текущий чат недоступен.",
            )
            return

        conversation_id, project_id = (
            self.conversation_provider()
        )

        if conversation_id is None:
            QMessageBox.information(
                self,
                "Разбор чата",
                (
                    "В текущем чате ещё нет "
                    "сохранённых сообщений."
                ),
            )
            return

        messages = (
            self.chat_store.load_messages(
                int(conversation_id)
            )
        )

        analysis = (
            self.review_service.analyze(
                self.store,
                messages,
                project_id=project_id,
            )
        )

        if not analysis.candidates:
            QMessageBox.information(
                self,
                "Разбор чата",
                (
                    "Новых кандидатов памяти "
                    "не найдено.\n"
                    f"Отклонено: "
                    f"{analysis.rejected}"
                ),
            )
            return

        dialog = MemoryReviewDialog(
            analysis.candidates,
            analysis.rejected,
            self,
        )

        if (
            dialog.exec()
            != QDialog.DialogCode.Accepted
        ):
            return

        report = self.review_service.save(
            self.store,
            dialog.selected_candidates(),
            rejected=analysis.rejected,
        )

        self.refresh()

        QMessageBox.information(
            self,
            "Разбор чата завершён",
            (
                f"Новых: {report.new}\n"
                f"Обновлено: "
                f"{report.updated}\n"
                f"Дублей: "
                f"{report.duplicates}\n"
                f"Отклонено: "
                f"{report.rejected}"
            ),
        )

    def add_memory(self) -> None:
        dialog = MemoryDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self.store.add(
                dialog.category.currentText(),
                dialog.content.toPlainText(),
                dialog.importance.value(),
                source="manual",
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Память", str(exc))
            return
        self.refresh()

    def edit_selected(self) -> None:
        item = self._selected_item()
        if item is None:
            return

        dialog = MemoryDialog(self, item)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self.store.update(
                item.id,
                dialog.category.currentText(),
                dialog.content.toPlainText(),
                dialog.importance.value(),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Память", str(exc))
            return
        self.refresh()

    def toggle_selected(self) -> None:
        row = self.table.currentRow()

        if row < 0:
            return

        cell = self.table.item(
            row,
            0,
        )

        if cell is None:
            return

        item_id = cell.data(
            Qt.UserRole
        )

        if item_id is None:
            return

        with self._connect_memory() as connection:
            current = connection.execute(
                """
                SELECT enabled
                FROM memory_items
                WHERE id = ?
                """,
                (int(item_id),),
            ).fetchone()

            if current is None:
                return

            connection.execute(
                """
                UPDATE memory_items
                SET enabled = ?
                WHERE id = ?
                """,
                (
                    0
                    if bool(current[0])
                    else 1,
                    int(item_id),
                ),
            )

        self.refresh()

    def delete_selected(self) -> None:
        item = self._selected_item()
        if item is None:
            return

        answer = QMessageBox.question(
            self,
            "Память",
            "Удалить выбранную запись?",
        )
        if answer != QMessageBox.Yes:
            return

        self.store.delete(item.id)
        self.refresh()

    def clear_auto_memory(self) -> None:
        answer = QMessageBox.question(
            self,
            "Автоматическая память",
            "Удалить все записи, которые Юмико сохранила автоматически?",
        )
        if answer != QMessageBox.Yes:
            return

        deleted = self.store.delete_auto()
        self.refresh()
        QMessageBox.information(
            self,
            "Автоматическая память",
            f"Удалено записей: {deleted}",
        )

    def _selected_item(self) -> MemoryItem | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        cell = self.table.item(row, 0)
        if cell is None:
            return None
        item_id = cell.data(Qt.UserRole)
        if item_id is None:
            return None
        return self.store.get(int(item_id))

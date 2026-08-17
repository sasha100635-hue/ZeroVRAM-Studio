from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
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
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from services.brain_store import BrainEntry, BrainStore
from ui.pages.base_page import BasePage


class BrainPage(BasePage):
    brain_changed = Signal()

    def __init__(self, store: BrainStore) -> None:
        super().__init__(
            'Brain',
            'Управляемые рабочие правила, стратегии и знания, подключаемые к чату.',
        )
        self.store = store
        self.current_id: int | None = None

        stats = QHBoxLayout()
        self.total_label = QLabel()
        self.enabled_label = QLabel()
        self.categories_label = QLabel()
        for label in (self.total_label, self.enabled_label, self.categories_label):
            label.setObjectName('WorkspaceStat')
            stats.addWidget(label)
        stats.addStretch(1)
        self.content_layout.addLayout(stats)

        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Поиск по Brain…')
        self.category_filter = QComboBox()
        self.enabled_filter = QComboBox()
        self.enabled_filter.addItem('Все записи', 'all')
        self.enabled_filter.addItem('Только включённые', 'enabled')
        self.enabled_filter.addItem('Только отключённые', 'disabled')
        self.new_button = QPushButton('Новая запись')
        self.new_button.setObjectName('PrimaryButton')
        filters.addWidget(self.search, 1)
        filters.addWidget(self.category_filter)
        filters.addWidget(self.enabled_filter)
        filters.addWidget(self.new_button)
        self.content_layout.addLayout(filters)

        splitter = QSplitter(Qt.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['Вкл', 'Название', 'Категория', 'Вес', 'Источник'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        left_layout.addWidget(self.table)

        editor = QFrame()
        editor.setObjectName('WorkspaceEditor')
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(16, 16, 16, 16)
        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.category_edit = QLineEdit('general')
        self.category_edit.setPlaceholderText('general, coding, image, always…')
        self.weight_edit = QSpinBox()
        self.weight_edit.setRange(1, 10)
        self.weight_edit.setValue(5)
        self.enabled_edit = QCheckBox('Подключать запись к ответам')
        self.enabled_edit.setChecked(True)
        self.source_edit = QLineEdit('manual')
        self.content_edit = QPlainTextEdit()
        self.content_edit.setPlaceholderText('Правило, стратегия, полезная инструкция или проверенное знание…')
        self.content_edit.setMinimumHeight(250)
        form.addRow('Название', self.title_edit)
        form.addRow('Категория', self.category_edit)
        form.addRow('Вес', self.weight_edit)
        form.addRow('Состояние', self.enabled_edit)
        form.addRow('Источник', self.source_edit)
        form.addRow('Содержимое', self.content_edit)
        editor_layout.addLayout(form)
        actions = QHBoxLayout()
        self.save_button = QPushButton('Сохранить')
        self.save_button.setObjectName('PrimaryButton')
        self.toggle_button = QPushButton('Вкл/выкл')
        self.delete_button = QPushButton('Удалить')
        actions.addWidget(self.save_button)
        actions.addWidget(self.toggle_button)
        actions.addWidget(self.delete_button)
        editor_layout.addLayout(actions)

        preview_label = QLabel('Проверка релевантного контекста')
        preview_label.setStyleSheet('font-weight: 700;')
        self.preview_query = QLineEdit()
        self.preview_query.setPlaceholderText('Введи тестовый запрос…')
        self.preview_button = QPushButton('Собрать контекст')
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(190)
        editor_layout.addWidget(preview_label)
        editor_layout.addWidget(self.preview_query)
        editor_layout.addWidget(self.preview_button)
        editor_layout.addWidget(self.preview)

        splitter.addWidget(left)
        splitter.addWidget(editor)
        splitter.setSizes([720, 600])
        self.content_layout.addWidget(splitter, 1)

        self.search.textChanged.connect(lambda _value: self.refresh())
        self.category_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        self.enabled_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        self.new_button.clicked.connect(self.clear_editor)
        self.save_button.clicked.connect(self.save_entry)
        self.toggle_button.clicked.connect(self.toggle_entry)
        self.delete_button.clicked.connect(self.delete_entry)
        self.preview_button.clicked.connect(self.preview_context)
        self.preview_query.returnPressed.connect(self.preview_context)
        self.table.itemSelectionChanged.connect(self.load_selected)

        self.clear_editor()
        self.refresh()

    def refresh(self) -> None:
        selected_category = self.category_filter.currentData()
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem('Все категории', 'all')
        for category in self.store.categories():
            self.category_filter.addItem(category, category)
        index = self.category_filter.findData(selected_category)
        self.category_filter.setCurrentIndex(index if index >= 0 else 0)
        self.category_filter.blockSignals(False)

        entries = self.store.list(
            query=self.search.text(),
            category=str(self.category_filter.currentData()),
            enabled=str(self.enabled_filter.currentData()),
        )
        self.table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            enabled = QTableWidgetItem('●' if entry.enabled else '○')
            enabled.setData(Qt.UserRole, entry.id)
            self.table.setItem(row, 0, enabled)
            self.table.setItem(row, 1, QTableWidgetItem(entry.title))
            self.table.setItem(row, 2, QTableWidgetItem(entry.category))
            self.table.setItem(row, 3, QTableWidgetItem(str(entry.weight)))
            self.table.setItem(row, 4, QTableWidgetItem(entry.source))
        stats = self.store.stats()
        self.total_label.setText(f"Записей: {stats['total']}")
        self.enabled_label.setText(f"Включено: {stats['enabled']}")
        self.categories_label.setText(f"Категорий: {stats['categories']}")

    def clear_editor(self) -> None:
        self.current_id = None
        self.table.clearSelection()
        self.title_edit.clear()
        self.category_edit.setText('general')
        self.weight_edit.setValue(5)
        self.enabled_edit.setChecked(True)
        self.source_edit.setText('manual')
        self.content_edit.clear()
        self.title_edit.setFocus()

    def selected(self) -> BrainEntry | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return self.store.get(int(item.data(Qt.UserRole))) if item else None

    def load_selected(self) -> None:
        entry = self.selected()
        if entry is None:
            return
        self.current_id = entry.id
        self.title_edit.setText(entry.title)
        self.category_edit.setText(entry.category)
        self.weight_edit.setValue(entry.weight)
        self.enabled_edit.setChecked(entry.enabled)
        self.source_edit.setText(entry.source)
        self.content_edit.setPlainText(entry.content)

    def save_entry(self) -> None:
        try:
            if self.current_id is None:
                self.current_id = self.store.create(
                    self.title_edit.text(),
                    self.content_edit.toPlainText(),
                    self.category_edit.text(),
                    self.enabled_edit.isChecked(),
                    self.weight_edit.value(),
                    self.source_edit.text(),
                )
            else:
                self.store.update(
                    self.current_id,
                    self.title_edit.text(),
                    self.content_edit.toPlainText(),
                    self.category_edit.text(),
                    self.enabled_edit.isChecked(),
                    self.weight_edit.value(),
                    self.source_edit.text(),
                )
        except Exception as exc:
            QMessageBox.warning(self, 'Brain', str(exc))
            return
        self.refresh()
        self._select_id(self.current_id)
        self.brain_changed.emit()

    def toggle_entry(self) -> None:
        entry = self.selected()
        if entry is None:
            return
        self.enabled_edit.setChecked(not entry.enabled)
        self.save_entry()

    def delete_entry(self) -> None:
        entry = self.selected()
        if entry is None:
            return
        if QMessageBox.question(self, 'Brain', 'Удалить выбранную запись?') != QMessageBox.Yes:
            return
        self.store.delete(entry.id)
        self.clear_editor()
        self.refresh()
        self.brain_changed.emit()

    def preview_context(self) -> None:
        self.preview.setPlainText(self.store.as_context(self.preview_query.text()))

    def _select_id(self, entry_id: int | None) -> None:
        if entry_id is None:
            return
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and int(item.data(Qt.UserRole)) == int(entry_id):
                self.table.selectRow(row)
                return

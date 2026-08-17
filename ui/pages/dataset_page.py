from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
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

from services.dataset_store import DatasetExample, DatasetStore
from ui.pages.base_page import BasePage


VERDICT_LABELS = {
    'pending': 'На проверке',
    'approved': 'Одобрено',
    'rejected': 'Отклонено',
}


class DatasetPage(BasePage):
    dataset_changed = Signal()

    def __init__(self, store: DatasetStore) -> None:
        super().__init__(
            'Dataset',
            'Пары запрос–ответ для оценки, экспорта и будущего LoRA/QLoRA.',
        )
        self.store = store
        self.current_id: int | None = None

        stats = QHBoxLayout()
        self.total_label = QLabel()
        self.approved_label = QLabel()
        self.rejected_label = QLabel()
        for label in (self.total_label, self.approved_label, self.rejected_label):
            label.setObjectName('WorkspaceStat')
            stats.addWidget(label)
        stats.addStretch(1)
        self.content_layout.addLayout(stats)

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Поиск по prompt, ответу, тегам…')
        self.filter = QComboBox()
        self.filter.addItem('Все статусы', 'all')
        for value, label in VERDICT_LABELS.items():
            self.filter.addItem(label, value)
        self.new_button = QPushButton('Новый пример')
        self.new_button.setObjectName('PrimaryButton')
        self.import_button = QPushButton('Импорт JSONL')
        self.export_button = QPushButton('Экспорт approved JSONL')
        self.export_all_button = QPushButton('Экспорт всех JSONL')
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.filter)
        toolbar.addWidget(self.new_button)
        toolbar.addWidget(self.import_button)
        toolbar.addWidget(self.export_button)
        toolbar.addWidget(self.export_all_button)
        self.content_layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Horizontal)

        table_host = QWidget()
        table_layout = QVBoxLayout(table_host)
        table_layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ['Статус', 'Prompt', 'Ответ', 'Теги', 'Источник']
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        table_layout.addWidget(self.table)

        editor = QFrame()
        editor.setObjectName('WorkspaceEditor')
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(16, 16, 16, 16)
        form = QFormLayout()
        self.verdict_edit = QComboBox()
        for value, label in VERDICT_LABELS.items():
            self.verdict_edit.addItem(label, value)
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText('например: coding, comfyui, approved')
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText('Запрос пользователя')
        self.prompt_edit.setMinimumHeight(140)
        self.response_edit = QPlainTextEdit()
        self.response_edit.setPlaceholderText('Хороший или плохой ответ модели')
        self.response_edit.setMinimumHeight(220)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText('Почему пример полезен или что исправить')
        self.notes_edit.setMaximumHeight(120)
        self.source_label = QLabel('manual')
        self.source_label.setObjectName('Muted')
        form.addRow('Статус', self.verdict_edit)
        form.addRow('Теги', self.tags_edit)
        form.addRow('Prompt', self.prompt_edit)
        form.addRow('Ответ', self.response_edit)
        form.addRow('Заметки', self.notes_edit)
        form.addRow('Источник', self.source_label)
        editor_layout.addLayout(form)
        buttons = QHBoxLayout()
        self.save_button = QPushButton('Сохранить')
        self.save_button.setObjectName('PrimaryButton')
        self.approve_button = QPushButton('Одобрить')
        self.reject_button = QPushButton('Отклонить')
        self.delete_button = QPushButton('Удалить')
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.approve_button)
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.delete_button)
        editor_layout.addLayout(buttons)

        splitter.addWidget(table_host)
        splitter.addWidget(editor)
        splitter.setSizes([760, 560])
        self.content_layout.addWidget(splitter, 1)

        self.search.textChanged.connect(lambda _value: self.refresh())
        self.filter.currentIndexChanged.connect(lambda _index: self.refresh())
        self.new_button.clicked.connect(self.clear_editor)
        self.save_button.clicked.connect(self.save_example)
        self.approve_button.clicked.connect(lambda: self.set_verdict('approved'))
        self.reject_button.clicked.connect(lambda: self.set_verdict('rejected'))
        self.delete_button.clicked.connect(self.delete_example)
        self.import_button.clicked.connect(self.import_jsonl)
        self.export_button.clicked.connect(lambda: self.export_jsonl('approved'))
        self.export_all_button.clicked.connect(lambda: self.export_jsonl('all'))
        self.table.itemSelectionChanged.connect(self.load_selected)

        self.clear_editor()
        self.refresh()

    def refresh(self) -> None:
        examples = self.store.list(
            self.search.text(), str(self.filter.currentData())
        )
        self.table.setRowCount(len(examples))
        for row, item in enumerate(examples):
            verdict = QTableWidgetItem(VERDICT_LABELS.get(item.verdict, item.verdict))
            verdict.setData(Qt.UserRole, item.id)
            self.table.setItem(row, 0, verdict)
            self.table.setItem(row, 1, QTableWidgetItem(self._short(item.prompt)))
            self.table.setItem(row, 2, QTableWidgetItem(self._short(item.response)))
            self.table.setItem(row, 3, QTableWidgetItem(item.tags or '—'))
            self.table.setItem(row, 4, QTableWidgetItem(item.source))
        stats = self.store.stats()
        self.total_label.setText(f"Всего: {stats['total']}")
        self.approved_label.setText(f"Одобрено: {stats['approved']}")
        self.rejected_label.setText(f"Отклонено: {stats['rejected']}")

    def clear_editor(self) -> None:
        self.current_id = None
        self.table.clearSelection()
        self.prompt_edit.clear()
        self.response_edit.clear()
        self.tags_edit.clear()
        self.notes_edit.clear()
        self.verdict_edit.setCurrentIndex(self.verdict_edit.findData('pending'))
        self.source_label.setText('manual')
        self.prompt_edit.setFocus()

    def selected(self) -> DatasetExample | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return self.store.get(int(item.data(Qt.UserRole))) if item else None

    def load_selected(self) -> None:
        item = self.selected()
        if item is None:
            return
        self.current_id = item.id
        self.prompt_edit.setPlainText(item.prompt)
        self.response_edit.setPlainText(item.response)
        self.tags_edit.setText(item.tags)
        self.notes_edit.setPlainText(item.notes)
        self.verdict_edit.setCurrentIndex(self.verdict_edit.findData(item.verdict))
        self.source_label.setText(item.source)

    def save_example(self) -> None:
        try:
            if self.current_id is None:
                self.current_id = self.store.create(
                    prompt=self.prompt_edit.toPlainText(),
                    response=self.response_edit.toPlainText(),
                    verdict=str(self.verdict_edit.currentData()),
                    tags=self.tags_edit.text(),
                    notes=self.notes_edit.toPlainText(),
                )
            else:
                self.store.update(
                    self.current_id,
                    self.prompt_edit.toPlainText(),
                    self.response_edit.toPlainText(),
                    str(self.verdict_edit.currentData()),
                    self.tags_edit.text(),
                    self.notes_edit.toPlainText(),
                )
        except Exception as exc:
            QMessageBox.warning(self, 'Dataset', str(exc))
            return
        self.refresh()
        self._select_id(self.current_id)
        self.dataset_changed.emit()

    def set_verdict(self, verdict: str) -> None:
        self.verdict_edit.setCurrentIndex(self.verdict_edit.findData(verdict))
        self.save_example()

    def delete_example(self) -> None:
        item = self.selected()
        if item is None:
            return
        if QMessageBox.question(self, 'Dataset', 'Удалить выбранный пример?') != QMessageBox.Yes:
            return
        self.store.delete(item.id)
        self.clear_editor()
        self.refresh()
        self.dataset_changed.emit()

    def export_jsonl(self, verdict: str) -> None:
        default_name = 'yumiko_dataset_approved.jsonl' if verdict == 'approved' else 'yumiko_dataset_all.jsonl'
        filename, _ = QFileDialog.getSaveFileName(
            self, 'Экспорт Dataset', default_name, 'JSONL (*.jsonl)'
        )
        if not filename:
            return
        try:
            count = self.store.export_jsonl(Path(filename), verdict=verdict)
        except Exception as exc:
            QMessageBox.warning(self, 'Dataset', str(exc))
            return
        QMessageBox.information(self, 'Dataset', f'Экспортировано примеров: {count}')

    def import_jsonl(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, 'Импорт Dataset', '', 'JSONL (*.jsonl);;Все файлы (*)'
        )
        if not filename:
            return
        try:
            result = self.store.import_jsonl(Path(filename))
        except Exception as exc:
            QMessageBox.warning(self, 'Dataset', str(exc))
            return
        self.refresh()
        self.dataset_changed.emit()
        message = f'Импортировано: {result.imported}\nПропущено дублей: {result.skipped}'
        if result.errors:
            message += '\n\nОшибки:\n' + '\n'.join(result.errors[:20])
        QMessageBox.information(self, 'Dataset', message)

    def _select_id(self, example_id: int | None) -> None:
        if example_id is None:
            return
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and int(item.data(Qt.UserRole)) == int(example_id):
                self.table.selectRow(row)
                return

    @staticmethod
    def _short(value: str, limit: int = 150) -> str:
        clean = ' '.join(value.split())
        return clean if len(clean) <= limit else clean[:limit].rstrip() + '…'

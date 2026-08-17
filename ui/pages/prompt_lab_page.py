from __future__ import annotations

import json
import re

from PySide6.QtCore import QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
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

from app.config import AppConfig
from services.brain_store import BrainStore
from services.dataset_store import DatasetStore
from services.ollama_client import OllamaClient
from services.project_store import ProjectStore
from services.prompt_lab_store import PromptExperiment, PromptLabStore
from ui.pages.base_page import BasePage
from ui.workers import FunctionWorker


_VARIABLE = re.compile(r'\{\{\s*([A-Za-zА-Яа-яЁё0-9_.-]+)\s*\}\}')


class PromptLabPage(BasePage):
    dataset_changed = Signal()

    def __init__(
        self,
        config: AppConfig,
        store: PromptLabStore,
        dataset_store: DatasetStore,
        brain_store: BrainStore,
        project_store: ProjectStore,
    ) -> None:
        super().__init__(
            'Prompt Lab',
            'Сравнение двух вариантов промпта на одной модели с сохранением результатов.',
        )
        self.config = config
        self.store = store
        self.dataset_store = dataset_store
        self.brain_store = brain_store
        self.project_store = project_store
        self.pool = QThreadPool.globalInstance()
        self.current_id: int | None = None
        self._busy = False

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Поиск сохранённых экспериментов…')
        self.new_button = QPushButton('Новый эксперимент')
        self.new_button.setObjectName('PrimaryButton')
        self.save_button = QPushButton('Сохранить')
        self.delete_button = QPushButton('Удалить')
        top.addWidget(self.search, 1)
        top.addWidget(self.new_button)
        top.addWidget(self.save_button)
        top.addWidget(self.delete_button)
        self.content_layout.addLayout(top)

        splitter = QSplitter(Qt.Horizontal)
        history = QWidget()
        history_layout = QVBoxLayout(history)
        history_layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Название', 'A', 'B', 'Обновлён'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        history_layout.addWidget(self.table)

        workspace = QFrame()
        workspace.setObjectName('WorkspaceEditor')
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(14, 14, 14, 14)

        common_form = QFormLayout()
        self.title_edit = QLineEdit()
        self.project_edit = QComboBox()
        self.system_edit = QPlainTextEdit()
        self.system_edit.setPlaceholderText('Необязательный system prompt для эксперимента')
        self.system_edit.setMaximumHeight(100)
        self.variables_edit = QPlainTextEdit('{}')
        self.variables_edit.setPlaceholderText('{"topic": "ComfyUI", "style": "кратко"}')
        self.variables_edit.setMaximumHeight(80)
        common_form.addRow('Название', self.title_edit)
        common_form.addRow('Проект', self.project_edit)
        common_form.addRow('System', self.system_edit)
        common_form.addRow('Переменные JSON', self.variables_edit)
        workspace_layout.addLayout(common_form)

        variants = QSplitter(Qt.Horizontal)
        self.prompt_a, self.result_a, self.temp_a, self.score_a, panel_a = self._variant_panel('A')
        self.prompt_b, self.result_b, self.temp_b, self.score_b, panel_b = self._variant_panel('B')
        variants.addWidget(panel_a)
        variants.addWidget(panel_b)
        variants.setSizes([600, 600])
        workspace_layout.addWidget(variants, 1)

        actions = QHBoxLayout()
        self.run_a_button = QPushButton('Запустить A')
        self.run_b_button = QPushButton('Запустить B')
        self.run_both_button = QPushButton('Запустить A + B')
        self.run_both_button.setObjectName('PrimaryButton')
        self.dataset_a_button = QPushButton('A → Dataset approved')
        self.dataset_b_button = QPushButton('B → Dataset approved')
        self.status_label = QLabel('')
        self.status_label.setObjectName('ActivityLabel')
        actions.addWidget(self.run_a_button)
        actions.addWidget(self.run_b_button)
        actions.addWidget(self.run_both_button)
        actions.addWidget(self.dataset_a_button)
        actions.addWidget(self.dataset_b_button)
        actions.addStretch(1)
        actions.addWidget(self.status_label)
        workspace_layout.addLayout(actions)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText('Выводы по сравнению вариантов…')
        self.notes_edit.setMaximumHeight(90)
        workspace_layout.addWidget(self.notes_edit)

        splitter.addWidget(history)
        splitter.addWidget(workspace)
        splitter.setSizes([360, 1040])
        self.content_layout.addWidget(splitter, 1)

        self.search.textChanged.connect(lambda _value: self.refresh())
        self.new_button.clicked.connect(self.clear_editor)
        self.save_button.clicked.connect(self.save_experiment)
        self.delete_button.clicked.connect(self.delete_experiment)
        self.table.itemSelectionChanged.connect(self.load_selected)
        self.run_a_button.clicked.connect(lambda: self.run_variants(('a',)))
        self.run_b_button.clicked.connect(lambda: self.run_variants(('b',)))
        self.run_both_button.clicked.connect(lambda: self.run_variants(('a', 'b')))
        self.dataset_a_button.clicked.connect(lambda: self.send_to_dataset('a'))
        self.dataset_b_button.clicked.connect(lambda: self.send_to_dataset('b'))

        self.refresh_projects()
        self.clear_editor()
        self.refresh()

    def _variant_panel(self, name: str):
        panel = QFrame()
        panel.setObjectName('PromptVariant')
        layout = QVBoxLayout(panel)
        title = QLabel(f'Вариант {name}')
        title.setStyleSheet('font-size: 17px; font-weight: 700;')
        prompt = QPlainTextEdit()
        prompt.setPlaceholderText(f'Prompt {name}. Поддерживаются переменные вида {{{{topic}}}}')
        prompt.setMinimumHeight(150)
        temperature = QDoubleSpinBox()
        temperature.setRange(0.0, 2.0)
        temperature.setSingleStep(0.05)
        temperature.setValue(float(self.config.get('temperature', 0.75)))
        score = QSpinBox()
        score.setRange(0, 10)
        result = QPlainTextEdit()
        result.setReadOnly(True)
        result.setPlaceholderText('Ответ модели появится здесь')
        result.setMinimumHeight(250)
        form = QFormLayout()
        form.addRow('Температура', temperature)
        form.addRow('Оценка 0–10', score)
        layout.addWidget(title)
        layout.addWidget(prompt)
        layout.addLayout(form)
        layout.addWidget(result, 1)
        return prompt, result, temperature, score, panel

    def client(self) -> OllamaClient:
        return OllamaClient(str(self.config.get('ollama_url')))

    def _selected_model(self) -> str:
        model = str(
            self.config.get("selected_model", "")
        ).strip()
        if not model:
            raise RuntimeError(
                "Модель для Prompt Lab не выбрана."
            )
        return model

    def refresh_projects(self) -> None:
        current = self.project_edit.currentData()
        self.project_edit.clear()
        self.project_edit.addItem('Без проекта', None)
        for project in self.project_store.list():
            self.project_edit.addItem(project.name, project.id)
        index = self.project_edit.findData(current)
        if index >= 0:
            self.project_edit.setCurrentIndex(index)

    def refresh(self) -> None:
        experiments = self.store.list(self.search.text())
        self.table.setRowCount(len(experiments))
        for row, item in enumerate(experiments):
            title = QTableWidgetItem(item.title)
            title.setData(Qt.UserRole, item.id)
            self.table.setItem(row, 0, title)
            self.table.setItem(row, 1, QTableWidgetItem(str(item.score_a)))
            self.table.setItem(row, 2, QTableWidgetItem(str(item.score_b)))
            self.table.setItem(row, 3, QTableWidgetItem(item.updated_at[:16]))

    def clear_editor(self) -> None:
        self.current_id = None
        self.table.clearSelection()
        self.title_edit.clear()
        self.project_edit.setCurrentIndex(0)
        self.system_edit.clear()
        self.variables_edit.setPlainText('{}')
        self.prompt_a.clear()
        self.prompt_b.clear()
        self.result_a.clear()
        self.result_b.clear()
        self.temp_a.setValue(float(self.config.get('temperature', 0.75)))
        self.temp_b.setValue(float(self.config.get('temperature', 0.75)))
        self.score_a.setValue(0)
        self.score_b.setValue(0)
        self.notes_edit.clear()
        self.title_edit.setFocus()

    def selected(self) -> PromptExperiment | None:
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
        self.title_edit.setText(item.title)
        index = self.project_edit.findData(item.project_id)
        self.project_edit.setCurrentIndex(index if index >= 0 else 0)
        self.system_edit.setPlainText(item.system_prompt)
        self.variables_edit.setPlainText(item.variables_json)
        self.prompt_a.setPlainText(item.prompt_a)
        self.prompt_b.setPlainText(item.prompt_b)
        self.result_a.setPlainText(item.result_a)
        self.result_b.setPlainText(item.result_b)
        self.temp_a.setValue(item.temperature_a)
        self.temp_b.setValue(item.temperature_b)
        self.score_a.setValue(item.score_a)
        self.score_b.setValue(item.score_b)
        self.notes_edit.setPlainText(item.notes)

    def values(self) -> dict:
        return {
            'title': self.title_edit.text(),
            'project_id': self.project_edit.currentData(),
            'system_prompt': self.system_edit.toPlainText(),
            'variables_json': self.variables_edit.toPlainText(),
            'prompt_a': self.prompt_a.toPlainText(),
            'prompt_b': self.prompt_b.toPlainText(),
            'result_a': self.result_a.toPlainText(),
            'result_b': self.result_b.toPlainText(),
            'temperature_a': self.temp_a.value(),
            'temperature_b': self.temp_b.value(),
            'score_a': self.score_a.value(),
            'score_b': self.score_b.value(),
            'notes': self.notes_edit.toPlainText(),
        }

    def save_experiment(self) -> None:
        try:
            if self.current_id is None:
                self.current_id = self.store.create(**self.values())
            else:
                self.store.update(self.current_id, **self.values())
        except Exception as exc:
            QMessageBox.warning(self, 'Prompt Lab', str(exc))
            return
        self.refresh()
        self._select_id(self.current_id)
        self.status_label.setText('Сохранено')

    def delete_experiment(self) -> None:
        item = self.selected()
        if item is None:
            return
        if QMessageBox.question(self, 'Prompt Lab', 'Удалить эксперимент?') != QMessageBox.Yes:
            return
        self.store.delete(item.id)
        self.clear_editor()
        self.refresh()

    def run_variants(self, variants: tuple[str, ...]) -> None:
        if self._busy:
            return
        try:
            variables = self._variables()
            jobs = []
            for variant in variants:
                prompt = self.prompt_a.toPlainText() if variant == 'a' else self.prompt_b.toPlainText()
                temperature = self.temp_a.value() if variant == 'a' else self.temp_b.value()
                rendered = self._render(prompt, variables)
                if not rendered.strip():
                    raise ValueError(f'Prompt {variant.upper()} пустой.')
                jobs.append((variant, rendered, temperature))
        except Exception as exc:
            QMessageBox.warning(self, 'Prompt Lab', str(exc))
            return

        manual_system = self.system_edit.toPlainText().strip()
        project_id = self.project_edit.currentData()
        project_id = int(project_id) if project_id is not None else None

        self._set_busy(True)
        worker = FunctionWorker(
            self._execute_jobs,
            jobs,
            manual_system,
            project_id,
        )
        worker.signals.result.connect(self._show_results)
        worker.signals.error.connect(lambda error: QMessageBox.warning(self, 'Prompt Lab', error))
        worker.signals.finished.connect(lambda: self._set_busy(False))
        self.pool.start(worker)

    def _execute_jobs(
        self,
        jobs: list[tuple[str, str, float]],
        manual_system: str,
        project_id: int | None,
    ) -> dict[str, str]:
        results: dict[str, str] = {}
        system_parts: list[str] = []
        if manual_system:
            system_parts.append(manual_system)
        for variant, prompt, temperature in jobs:
            local_system = list(system_parts)
            if project_id is not None:
                context = self.project_store.as_context(project_id)
                if context:
                    local_system.append(context)
            brain_context = self.brain_store.as_context(prompt)
            if brain_context:
                local_system.append(brain_context)
            messages = []
            if local_system:
                messages.append({'role': 'system', 'content': '\n\n'.join(local_system)})
            messages.append({'role': 'user', 'content': prompt})
            results[variant] = self.client().chat(
                self._selected_model(),
                messages,
                temperature,
            )
        return results

    def _show_results(self, value: object) -> None:
        if not isinstance(value, dict):
            return
        if 'a' in value:
            self.result_a.setPlainText(str(value['a']))
        if 'b' in value:
            self.result_b.setPlainText(str(value['b']))
        self.status_label.setText('Готово')

    def send_to_dataset(self, variant: str) -> None:
        try:
            variables = self._variables()
            prompt = self.prompt_a.toPlainText() if variant == 'a' else self.prompt_b.toPlainText()
            response = self.result_a.toPlainText() if variant == 'a' else self.result_b.toPlainText()
            prompt = self._render(prompt, variables)
            self.dataset_store.create(
                prompt=prompt,
                response=response,
                verdict='approved',
                source='prompt_lab',
                tags=f'prompt_lab,variant_{variant}',
                notes=self.notes_edit.toPlainText(),
            )
        except Exception as exc:
            QMessageBox.warning(self, 'Prompt Lab', str(exc))
            return
        self.dataset_changed.emit()
        self.status_label.setText(f'Вариант {variant.upper()} добавлен в Dataset')

    def _variables(self) -> dict[str, object]:
        raw = self.variables_edit.toPlainText().strip() or '{}'
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError('Переменные должны быть JSON-объектом.')
        return value

    @staticmethod
    def _render(prompt: str, variables: dict[str, object]) -> str:
        def replace(match):
            key = match.group(1)
            return str(variables.get(key, match.group(0)))
        return _VARIABLE.sub(replace, prompt)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for button in (self.run_a_button, self.run_b_button, self.run_both_button):
            button.setEnabled(not busy)
        self.status_label.setText('Юмико тестирует варианты…' if busy else self.status_label.text())

    def _select_id(self, experiment_id: int | None) -> None:
        if experiment_id is None:
            return
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and int(item.data(Qt.UserRole)) == int(experiment_id):
                self.table.selectRow(row)
                return

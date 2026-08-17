from __future__ import annotations

from threading import Event

from PySide6.QtCore import Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from services.brain_store import BrainStore
from services.topic_study_service import TopicStudyResult, TopicStudyService
from services.topic_study_store import (
    StudyCandidate,
    StudySession,
    StudySource,
    TopicStudyStore,
)
from ui.pages.base_page import BasePage
from ui.study_worker import TopicStudyWorker


STATUS_LABELS = {
    "running": "Изучение",
    "completed": "Готово",
    "failed": "Ошибка",
    "cancelled": "Остановлено",
}

CANDIDATE_LABELS = {
    "pending": "На проверке",
    "approved": "В Brain",
    "rejected": "Отклонено",
}


class TopicStudyPage(BasePage):
    brain_changed = Signal()

    def __init__(
        self,
        config: AppConfig,
        store: TopicStudyStore,
        brain_store: BrainStore,
    ) -> None:
        super().__init__(
            "Study",
            (
                "Юмико исследует тему в интернете, сохраняет источники "
                "и превращает материал в управляемые знания Brain."
            ),
        )
        self.config = config
        self.store = store
        self.brain_store = brain_store
        self.service = TopicStudyService(
            config,
            store,
            brain_store,
        )
        self.thread_pool = QThreadPool.globalInstance()
        self.cancel_event = Event()
        self.busy = False
        self._active_queue_id: int | None = None

        stats = QHBoxLayout()
        self.sessions_label = QLabel()
        self.pending_label = QLabel()
        self.approved_label = QLabel()
        self.queue_label = QLabel()
        self.stale_label = QLabel()
        for label in (
            self.sessions_label,
            self.pending_label,
            self.approved_label,
            self.queue_label,
            self.stale_label,
        ):
            label.setObjectName("WorkspaceStat")
            stats.addWidget(label)
        stats.addStretch(1)
        self.content_layout.addLayout(stats)

        study_card = QFrame()
        study_card.setObjectName("WorkspaceEditor")
        study_layout = QVBoxLayout(study_card)
        study_layout.setContentsMargins(16, 14, 16, 14)

        row = QHBoxLayout()
        self.topic_edit = QLineEdit()
        self.topic_edit.setPlaceholderText(
            "Тема: промпты для Flux, Python RAG, кинематографическое видео…"
        )
        self.start_button = QPushButton("Изучить тему")
        self.start_button.setObjectName("PrimaryButton")
        self.queue_button = QPushButton("Добавить в очередь")
        self.refresh_button = QPushButton("Переизучить выбранное")
        self.stop_button = QPushButton("Остановить")
        self.stop_button.setEnabled(False)

        row.addWidget(self.topic_edit, 1)
        row.addWidget(self.start_button)
        row.addWidget(self.queue_button)
        row.addWidget(self.refresh_button)
        row.addWidget(self.stop_button)
        study_layout.addLayout(row)

        self.focus_edit = QPlainTextEdit()
        self.focus_edit.setPlaceholderText(
            "Необязательный фокус: что именно искать, для каких моделей, "
            "какой результат нужен…"
        )
        self.focus_edit.setMaximumHeight(85)
        study_layout.addWidget(self.focus_edit)

        options = QHBoxLayout()
        source_text = QLabel("Источников")
        self.source_count = QSpinBox()
        self.source_count.setRange(2, 10)
        self.source_count.setValue(
            int(config.get("study_source_count", 5))
        )

        entry_text = QLabel("Знаний")
        self.entry_count = QSpinBox()
        self.entry_count.setRange(1, 10)
        self.entry_count.setValue(
            int(config.get("study_entry_count", 5))
        )

        self.auto_activate = QCheckBox(
            "Сразу включать новые знания в Brain"
        )
        self.auto_activate.setChecked(
            bool(config.get("study_auto_activate", True))
        )

        options.addWidget(source_text)
        options.addWidget(self.source_count)
        options.addSpacing(12)
        options.addWidget(entry_text)
        options.addWidget(self.entry_count)
        options.addSpacing(12)
        options.addWidget(self.auto_activate)
        options.addStretch(1)
        study_layout.addLayout(options)

        self.status_label = QLabel(
            "Задай тему. Поиск запускается только по твоей команде."
        )
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        study_layout.addWidget(self.status_label)

        self.content_layout.addWidget(study_card)

        splitter = QSplitter(Qt.Horizontal)

        sessions_host = QWidget()
        sessions_layout = QVBoxLayout(sessions_host)
        sessions_layout.setContentsMargins(0, 0, 0, 0)

        sessions_title = QLabel("История изучения")
        sessions_title.setStyleSheet("font-weight: 700;")
        sessions_layout.addWidget(sessions_title)

        self.sessions_table = QTableWidget(0, 7)
        self.sessions_table.setHorizontalHeaderLabels(
            ["Тема", "Статус", "Источники", "Знания", "Надёжность", "Уверенность", "Дата"]
        )
        self.sessions_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.sessions_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.sessions_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.sessions_table.verticalHeader().setVisible(False)
        sessions_header = self.sessions_table.horizontalHeader()
        sessions_header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 7):
            sessions_header.setSectionResizeMode(
                column,
                QHeaderView.ResizeToContents,
            )
        sessions_layout.addWidget(self.sessions_table)

        details_host = QWidget()
        details_layout = QVBoxLayout(details_host)
        details_layout.setContentsMargins(0, 0, 0, 0)

        self.details_tabs = QTabWidget()

        knowledge_tab = QWidget()
        knowledge_layout = QVBoxLayout(knowledge_tab)
        knowledge_layout.setContentsMargins(8, 8, 8, 8)

        self.candidates_table = QTableWidget(0, 7)
        self.candidates_table.setHorizontalHeaderLabels(
            ["Состояние", "Знание", "Категория", "Вес", "Уверенность", "Срок", "Источники"]
        )
        self.candidates_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.candidates_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.candidates_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.candidates_table.verticalHeader().setVisible(False)
        candidate_header = self.candidates_table.horizontalHeader()
        candidate_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        candidate_header.setSectionResizeMode(1, QHeaderView.Stretch)
        candidate_header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        candidate_header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        candidate_header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        candidate_header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        candidate_header.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        knowledge_layout.addWidget(self.candidates_table, 1)

        self.candidate_preview = QPlainTextEdit()
        self.candidate_preview.setReadOnly(True)
        self.candidate_preview.setMaximumHeight(180)
        self.candidate_preview.setPlaceholderText(
            "Выбери знание для просмотра."
        )
        knowledge_layout.addWidget(self.candidate_preview)

        candidate_actions = QHBoxLayout()
        self.approve_button = QPushButton("Принять выбранное")
        self.approve_button.setObjectName("PrimaryButton")
        self.approve_all_button = QPushButton("Принять все")
        self.reject_button = QPushButton("Отклонить")
        self.restore_button = QPushButton("Вернуть на проверку")

        candidate_actions.addWidget(self.approve_button)
        candidate_actions.addWidget(self.approve_all_button)
        candidate_actions.addWidget(self.reject_button)
        candidate_actions.addWidget(self.restore_button)
        candidate_actions.addStretch(1)
        knowledge_layout.addLayout(candidate_actions)

        sources_tab = QWidget()
        sources_layout = QVBoxLayout(sources_tab)
        sources_layout.setContentsMargins(8, 8, 8, 8)

        self.sources_table = QTableWidget(0, 5)
        self.sources_table.setHorizontalHeaderLabels(
            ["№", "Источник", "Страница", "Надёжность", "Загружена"]
        )
        self.sources_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.sources_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.sources_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.sources_table.verticalHeader().setVisible(False)
        source_header = self.sources_table.horizontalHeader()
        source_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        source_header.setSectionResizeMode(1, QHeaderView.Stretch)
        source_header.setSectionResizeMode(2, QHeaderView.Stretch)
        source_header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        source_header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        sources_layout.addWidget(self.sources_table, 1)

        self.source_preview = QPlainTextEdit()
        self.source_preview.setReadOnly(True)
        self.source_preview.setMaximumHeight(200)
        sources_layout.addWidget(self.source_preview)

        source_actions = QHBoxLayout()
        self.open_source_button = QPushButton("Открыть источник")
        source_actions.addWidget(self.open_source_button)
        source_actions.addStretch(1)
        sources_layout.addLayout(source_actions)

        summary_tab = QWidget()
        summary_layout = QVBoxLayout(summary_tab)
        summary_layout.setContentsMargins(8, 8, 8, 8)
        self.summary_view = QPlainTextEdit()
        self.summary_view.setReadOnly(True)
        self.summary_view.setPlaceholderText(
            "Здесь появится сводка изученной темы."
        )
        summary_layout.addWidget(self.summary_view)

        queue_tab = QWidget()
        queue_layout = QVBoxLayout(queue_tab)
        queue_layout.setContentsMargins(8, 8, 8, 8)
        self.queue_table = QTableWidget(0, 4)
        self.queue_table.setHorizontalHeaderLabels(
            ["Тема", "Статус", "Источники", "Знания"]
        )
        self.queue_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.queue_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.queue_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.queue_table.verticalHeader().setVisible(False)
        queue_header = self.queue_table.horizontalHeader()
        queue_header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 4):
            queue_header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        queue_layout.addWidget(self.queue_table)
        queue_actions = QHBoxLayout()
        self.run_queue_button = QPushButton("Запустить следующий")
        self.delete_queue_button = QPushButton("Удалить из очереди")
        queue_actions.addWidget(self.run_queue_button)
        queue_actions.addWidget(self.delete_queue_button)
        queue_actions.addStretch(1)
        queue_layout.addLayout(queue_actions)

        self.details_tabs.addTab(knowledge_tab, "Знания")
        self.details_tabs.addTab(sources_tab, "Источники")
        self.details_tabs.addTab(summary_tab, "Сводка")
        self.details_tabs.addTab(queue_tab, "Очередь")
        details_layout.addWidget(self.details_tabs, 1)

        bottom_actions = QHBoxLayout()
        self.delete_session_button = QPushButton("Удалить сессию")
        bottom_actions.addStretch(1)
        bottom_actions.addWidget(self.delete_session_button)
        details_layout.addLayout(bottom_actions)

        splitter.addWidget(sessions_host)
        splitter.addWidget(details_host)
        splitter.setSizes([560, 850])
        self.content_layout.addWidget(splitter, 1)

        self.start_button.clicked.connect(self.start_study)
        self.queue_button.clicked.connect(self.enqueue_topic)
        self.refresh_button.clicked.connect(self.refresh_selected_topic)
        self.stop_button.clicked.connect(self.stop_study)
        self.sessions_table.itemSelectionChanged.connect(
            self.load_selected_session
        )
        self.candidates_table.itemSelectionChanged.connect(
            self.show_candidate
        )
        self.sources_table.itemSelectionChanged.connect(
            self.show_source
        )
        self.approve_button.clicked.connect(self.approve_selected)
        self.approve_all_button.clicked.connect(self.approve_all)
        self.reject_button.clicked.connect(self.reject_selected)
        self.restore_button.clicked.connect(self.restore_selected)
        self.open_source_button.clicked.connect(self.open_source)
        self.delete_session_button.clicked.connect(self.delete_session)
        self.run_queue_button.clicked.connect(self.run_next_queue)
        self.delete_queue_button.clicked.connect(self.delete_selected_queue)
        self.topic_edit.returnPressed.connect(self.start_study)

        self.refresh()

    def refresh(self) -> None:
        sessions = self.store.list_sessions()
        self.sessions_table.setRowCount(len(sessions))

        for row, session in enumerate(sessions):
            topic = QTableWidgetItem(session.topic)
            topic.setData(Qt.UserRole, session.id)
            self.sessions_table.setItem(row, 0, topic)
            self.sessions_table.setItem(
                row,
                1,
                QTableWidgetItem(
                    STATUS_LABELS.get(session.status, session.status)
                ),
            )
            self.sessions_table.setItem(
                row,
                2,
                QTableWidgetItem(str(session.source_count)),
            )
            self.sessions_table.setItem(
                row,
                3,
                QTableWidgetItem(str(session.entry_count)),
            )
            self.sessions_table.setItem(
                row,
                4,
                QTableWidgetItem(f"{session.average_reliability}%"),
            )
            self.sessions_table.setItem(
                row,
                5,
                QTableWidgetItem(f"{session.average_confidence}%"),
            )
            self.sessions_table.setItem(
                row,
                6,
                QTableWidgetItem(session.updated_at[:16]),
            )

        stats = self.store.stats()
        self.sessions_label.setText(
            f"Исследований: {stats['sessions']}"
        )
        self.pending_label.setText(
            f"На проверке: {stats['pending']}"
        )
        self.approved_label.setText(
            f"В Brain: {stats['approved']}"
        )
        self.queue_label.setText(
            f"В очереди: {stats['queued']}"
        )
        self.stale_label.setText(
            f"Устарели: {stats['stale']}"
        )
        self.refresh_queue()

    def start_study(self, refresh_of: int | None = None) -> None:
        if self.busy:
            return

        topic = self.topic_edit.text().strip()
        if not topic:
            QMessageBox.information(
                self,
                "Study",
                "Напиши тему, которую Юмико должна изучить.",
            )
            return

        self.config.set(
            "study_source_count",
            int(self.source_count.value()),
        )
        self.config.set(
            "study_entry_count",
            int(self.entry_count.value()),
        )
        self.config.set(
            "study_auto_activate",
            bool(self.auto_activate.isChecked()),
        )
        self.config.save()

        self.cancel_event = Event()
        self._set_busy(True)
        self.status_label.setText("Начинаю изучение темы…")

        worker = TopicStudyWorker(
            service=self.service,
            topic=topic,
            focus=self.focus_edit.toPlainText(),
            source_count=self.source_count.value(),
            max_entries=self.entry_count.value(),
            auto_activate=self.auto_activate.isChecked(),
            cancel_event=self.cancel_event,
        )
        if refresh_of is not None:
            worker.service_refresh_of = refresh_of
        worker.signals.progress.connect(self.status_label.setText)
        worker.signals.result.connect(self._study_finished)
        worker.signals.error.connect(self._study_error)
        worker.signals.finished.connect(
            lambda: self._set_busy(False)
        )
        self.thread_pool.start(worker)

    def stop_study(self) -> None:
        if not self.busy:
            return
        self.cancel_event.set()
        self.status_label.setText(
            "Останавливаю изучение после текущего сетевого шага…"
        )
        self.stop_button.setEnabled(False)

    def _study_finished(self, value: object) -> None:
        if not isinstance(value, TopicStudyResult):
            return

        self.status_label.setText(
            (
                f"Готово: источников {value.source_count}, "
                f"новых знаний {value.candidate_count}, "
                f"включено в Brain {value.approved_count}."
            )
        )
        self.refresh()
        self._select_session(value.session_id)
        if self._active_queue_id is not None:
            self.store.update_queue(
                self._active_queue_id,
                "completed",
                session_id=value.session_id,
            )
            self._active_queue_id = None
        self.brain_changed.emit()

    def _study_error(self, error: str) -> None:
        if self._active_queue_id is not None:
            self.store.update_queue(
                self._active_queue_id,
                "cancelled" if "остановлено" in error.casefold() else "failed",
                error=error,
            )
            self._active_queue_id = None
        self.status_label.setText(error)
        self.refresh()
        if "остановлено пользователем" not in error.casefold():
            QMessageBox.warning(self, "Study", error)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.start_button.setEnabled(not busy)
        self.topic_edit.setEnabled(not busy)
        self.focus_edit.setEnabled(not busy)
        self.source_count.setEnabled(not busy)
        self.entry_count.setEnabled(not busy)
        self.auto_activate.setEnabled(not busy)
        self.stop_button.setEnabled(busy)

    def selected_session(self) -> StudySession | None:
        row = self.sessions_table.currentRow()
        if row < 0:
            return None
        item = self.sessions_table.item(row, 0)
        if item is None:
            return None
        session_id = item.data(Qt.UserRole)
        if session_id is None:
            return None
        return self.store.get_session(int(session_id))

    def load_selected_session(self) -> None:
        session = self.selected_session()
        if session is None:
            self._clear_details()
            return

        candidates = self.store.list_candidates(session.id)
        self.candidates_table.setRowCount(len(candidates))
        for row, candidate in enumerate(candidates):
            state = QTableWidgetItem(
                CANDIDATE_LABELS.get(
                    candidate.state,
                    candidate.state,
                )
            )
            state.setData(Qt.UserRole, candidate.id)
            self.candidates_table.setItem(row, 0, state)
            self.candidates_table.setItem(
                row,
                1,
                QTableWidgetItem(candidate.title),
            )
            self.candidates_table.setItem(
                row,
                2,
                QTableWidgetItem(candidate.category),
            )
            self.candidates_table.setItem(
                row,
                3,
                QTableWidgetItem(str(candidate.weight)),
            )
            self.candidates_table.setItem(
                row,
                4,
                QTableWidgetItem(f"{candidate.confidence}%"),
            )
            self.candidates_table.setItem(
                row,
                5,
                QTableWidgetItem(f"{candidate.stale_after_days} дн."),
            )
            self.candidates_table.setItem(
                row,
                6,
                QTableWidgetItem(
                    ", ".join(
                        str(value)
                        for value in candidate.source_indexes
                    )
                ),
            )

        sources = self.store.list_sources(session.id)
        self.sources_table.setRowCount(len(sources))
        for row, source in enumerate(sources):
            index = QTableWidgetItem(str(source.source_index))
            index.setData(Qt.UserRole, source.id)
            self.sources_table.setItem(row, 0, index)
            self.sources_table.setItem(
                row,
                1,
                QTableWidgetItem(source.title),
            )
            self.sources_table.setItem(
                row,
                2,
                QTableWidgetItem(source.url),
            )
            self.sources_table.setItem(
                row,
                3,
                QTableWidgetItem(f"{source.reliability}%"),
            )
            self.sources_table.setItem(
                row,
                4,
                QTableWidgetItem("Да" if source.fetched else "Нет"),
            )

        summary = session.summary
        if session.error:
            summary = (
                f"Ошибка:\n{session.error}\n\n{summary}"
            ).strip()
        self.summary_view.setPlainText(summary)
        self.candidate_preview.clear()
        self.source_preview.clear()

    def selected_candidate(self) -> StudyCandidate | None:
        row = self.candidates_table.currentRow()
        if row < 0:
            return None
        item = self.candidates_table.item(row, 0)
        if item is None:
            return None
        candidate_id = item.data(Qt.UserRole)
        if candidate_id is None:
            return None
        return self.store.get_candidate(int(candidate_id))

    def show_candidate(self) -> None:
        candidate = self.selected_candidate()
        if candidate is None:
            self.candidate_preview.clear()
            return

        session = self.store.get_session(candidate.session_id)
        sources = {
            source.source_index: source
            for source in self.store.list_sources(
                candidate.session_id
            )
        }
        source_lines = [
            f"[{index}] {sources[index].url}"
            for index in candidate.source_indexes
            if index in sources
        ]
        text = (
            f"{candidate.title}\n"
            f"Категория: {candidate.category}\n"
            f"Вес: {candidate.weight}\n"
            f"Уверенность: {candidate.confidence}%\n"
            f"Проверять каждые: {candidate.stale_after_days} дн.\n"
            f"Состояние: {CANDIDATE_LABELS.get(candidate.state, candidate.state)}\n"
            f"Разногласия: {candidate.contradiction or 'не обнаружены'}\n\n"
            f"{candidate.content}\n\n"
            "Источники:\n"
            + "\n".join(source_lines)
        )
        if session is not None:
            text = f"Тема: {session.topic}\n\n{text}"
        self.candidate_preview.setPlainText(text)

    def selected_source(self) -> StudySource | None:
        session = self.selected_session()
        row = self.sources_table.currentRow()
        if session is None or row < 0:
            return None
        index_item = self.sources_table.item(row, 0)
        if index_item is None:
            return None
        source_index = int(index_item.text())
        for source in self.store.list_sources(session.id):
            if source.source_index == source_index:
                return source
        return None

    def show_source(self) -> None:
        source = self.selected_source()
        if source is None:
            self.source_preview.clear()
            return
        text = (
            f"{source.title}\n{source.url}\n\n"
            f"{source.snippet}\n\n"
            f"{source.excerpt or 'Полный текст страницы не был извлечён.'}"
        )
        self.source_preview.setPlainText(text)

    def approve_selected(self) -> None:
        candidate = self.selected_candidate()
        if candidate is None:
            return
        try:
            self.store.approve_candidate(
                candidate.id,
                self.brain_store,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Study", str(exc))
            return
        self.load_selected_session()
        self.refresh()
        self.brain_changed.emit()

    def approve_all(self) -> None:
        session = self.selected_session()
        if session is None:
            return
        try:
            approved = self.store.approve_all(
                session.id,
                self.brain_store,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Study", str(exc))
            return
        self.load_selected_session()
        self.refresh()
        if approved:
            self.brain_changed.emit()
        QMessageBox.information(
            self,
            "Study",
            f"Добавлено в Brain: {len(approved)}",
        )

    def reject_selected(self) -> None:
        candidate = self.selected_candidate()
        if candidate is None:
            return
        self.store.reject_candidate(candidate.id)
        self.load_selected_session()
        self.refresh()

    def restore_selected(self) -> None:
        candidate = self.selected_candidate()
        if candidate is None:
            return
        self.store.restore_candidate(candidate.id)
        self.load_selected_session()
        self.refresh()

    def open_source(self) -> None:
        source = self.selected_source()
        if source is not None:
            QDesktopServices.openUrl(QUrl(source.url))

    def delete_session(self) -> None:
        session = self.selected_session()
        if session is None:
            return
        answer = QMessageBox.question(
            self,
            "Study",
            (
                f"Удалить исследование «{session.topic}»?\n\n"
                "Уже принятые записи Brain останутся."
            ),
        )
        if answer != QMessageBox.Yes:
            return
        self.store.delete_session(session.id)
        self.refresh()
        self._clear_details()

    def enqueue_topic(self) -> None:
        topic = self.topic_edit.text().strip()
        if not topic:
            QMessageBox.information(self, "Study", "Напиши тему для очереди.")
            return
        try:
            self.store.enqueue(
                topic,
                self.focus_edit.toPlainText(),
                self.source_count.value(),
                self.entry_count.value(),
                self.auto_activate.isChecked(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "Study", str(exc))
            return
        self.status_label.setText(f"Тема «{topic}» добавлена в очередь.")
        self.refresh()

    def refresh_selected_topic(self) -> None:
        session = self.selected_session()
        if session is None:
            QMessageBox.information(self, "Study", "Выбери исследование.")
            return
        self.topic_edit.setText(session.topic)
        self.focus_edit.setPlainText(session.focus)
        self.start_study(refresh_of=session.id)

    def refresh_queue(self) -> None:
        items = self.store.list_queue()
        self.queue_table.setRowCount(len(items))
        for row, item in enumerate(items):
            topic = QTableWidgetItem(item.topic)
            topic.setData(Qt.UserRole, item.id)
            self.queue_table.setItem(row, 0, topic)
            self.queue_table.setItem(row, 1, QTableWidgetItem(item.status))
            self.queue_table.setItem(row, 2, QTableWidgetItem(str(item.source_count)))
            self.queue_table.setItem(row, 3, QTableWidgetItem(str(item.entry_count)))

    def run_next_queue(self) -> None:
        if self.busy:
            return
        item = self.store.next_queue_item()
        if item is None:
            QMessageBox.information(self, "Study", "Очередь пуста.")
            return
        self.store.update_queue(item.id, "running")
        self.topic_edit.setText(item.topic)
        self.focus_edit.setPlainText(item.focus)
        self.source_count.setValue(item.source_count)
        self.entry_count.setValue(item.entry_count)
        self.auto_activate.setChecked(item.auto_activate)
        self._active_queue_id = item.id
        self.start_study()

    def delete_selected_queue(self) -> None:
        row = self.queue_table.currentRow()
        if row < 0:
            return
        item = self.queue_table.item(row, 0)
        if item is None:
            return
        self.store.delete_queue(int(item.data(Qt.UserRole)))
        self.refresh()

    def _clear_details(self) -> None:
        self.candidates_table.setRowCount(0)
        self.sources_table.setRowCount(0)
        self.candidate_preview.clear()
        self.source_preview.clear()
        self.summary_view.clear()

    def _select_session(self, session_id: int) -> None:
        for row in range(self.sessions_table.rowCount()):
            item = self.sessions_table.item(row, 0)
            if item and int(item.data(Qt.UserRole)) == int(session_id):
                self.sessions_table.selectRow(row)
                return

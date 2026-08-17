from __future__ import annotations

# YUMIKO_STUDY_ROOM_V1

import json
import math
import re
from threading import Event

from PySide6.QtCore import (
    QSettings,
    QThreadPool,
)
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from app.paths import DATA_DIR
from services.brain_store import BrainStore
from services.topic_study_service import (
    TopicStudyResult,
    TopicStudyService,
)
from services.topic_study_store import (
    TopicStudyStore,
)
from services.visual_prompt_knowledge_service import (
    VisualPromptKnowledgeService,
)
from ui.pages.base_page import BasePage
from ui.study_worker import TopicStudyWorker


# YUMIKO_STUDY_ROOM_SEARCH_FIX_V1
class StudyRoomTopicStudyService(
    TopicStudyService
):
    """Тот же исследовательский движок, но web-поиск получает только тему."""

    def _search_query(
        self,
        topic: str,
        focus: str,
    ) -> str:
        del focus

        clean_topic = " ".join(
            str(topic or "").split()
        ).strip()

        if not clean_topic:
            raise ValueError(
                "Тема исследования пуста."
            )

        return clean_topic

    # YUMIKO_STUDY_BROAD_TOPIC_RETRY_V1
    def study(
        self,
        topic: str,
        focus: str = "",
        *args,
        **kwargs,
    ):
        try:
            return super().study(
                topic,
                focus,
                *args,
                **kwargs,
            )
        except Exception as exc:
            error_text = str(exc)

            empty_knowledge_error = (
                "не смогла выделить новые проверяемые знания"
                in error_text.casefold()
                or (
                    "проверяемые знания"
                    in error_text.casefold()
                )
            )

            if not empty_knowledge_error:
                raise

            progress_callback = kwargs.get(
                "progress"
            )

            if callable(progress_callback):
                progress_callback(
                    "Разбиваю широкую тему "
                    "на конкретные визуальные правила..."
                )

            retry_focus = "\n".join(
                part
                for part in (
                    str(focus or "").strip(),
                    (
                        "Тема может быть широкой. "
                        "Не отклоняй её только из-за широты."
                    ),
                    (
                        "Разбей материал на 3–5 конкретных, "
                        "самостоятельных и применимых правил "
                        "для написания визуальных промптов."
                    ),
                    (
                        "Ищи правила по line art, outlines, "
                        "cel shading, цветовой палитре, свету, "
                        "композиции, перспективе, пропорциям, "
                        "фонам, детализации и рендерингу — "
                        "только если они подтверждаются источниками."
                    ),
                    (
                        "Каждое правило должно объяснять, "
                        "что именно писать в промпте, "
                        "какой визуальный результат это даёт "
                        "и к каким полям Blueprint оно относится."
                    ),
                    (
                        "Верни конкретные кандидаты знаний, "
                        "а не общий обзор темы."
                    ),
                )
                if part
            )

            return super().study(
                topic,
                retry_focus,
                *args,
                **kwargs,
            )



class StudyRoomPage(BasePage):
    def __init__(
        self,
        config: AppConfig,
        study_store: TopicStudyStore,
        brain_store: BrainStore,
    ) -> None:
        super().__init__(
            "Study Room",
            (
                "Последовательное изучение "
                "визуальных деталей и сохранение "
                "правил в отдельную Visual Prompt Memory."
            ),
        )

        self.config = config
        self.study_store = study_store
        self.brain_store = brain_store

        self.study_service = StudyRoomTopicStudyService(
            config,
            study_store,
            brain_store,
        )

        self.visual_memory = (
            VisualPromptKnowledgeService()
        )

        self.settings = QSettings(
            "LocalNex",
            "Yumiko",
        )

        self.thread_pool = (
            QThreadPool.globalInstance()
        )

        self.topic_edits: list[QLineEdit] = []
        self.status_labels: list[QLabel] = []

        self.busy = False
        self.pause_requested = False
        self.paused = False
        self.stop_requested = False

        self.queue: list[
            tuple[int, str]
        ] = []

        self.queue_position = 0
        self.current_row: int | None = None
        self.current_topic = ""

        self.current_round = 0
        self.total_rounds = 0
        self.current_round_sources = 0
        self.completed_source_steps = 0

        self.worker: TopicStudyWorker | None = None
        self.cancel_event: Event | None = None
        self.round_result: TopicStudyResult | None = None
        self.round_error = ""

        self.run_new = 0
        self.run_reinforced = 0
        self.run_rejected = 0

        self._build_ui()
        self._load_state()
        self._set_controls(False)
        self._update_visual_line()

        # YUMIKO_STUDY_ROOM_CLEAN_UI_V1
        # Непрозрачная тема только для Study Room.
        self.setObjectName("studyRoomPage")
        self.setStyleSheet(
            """
            QWidget#studyRoomPage {
                background-color: #151620;
                background-image: none;
                color: #f2f2f5;
            }

            QWidget#studyRoomPage QScrollArea {
                background-color: #151620;
                background-image: none;
                border: none;
            }

            QWidget#studyRoomPage QWidget#qt_scrollarea_viewport {
                background-color: #151620;
                background-image: none;
            }

            QWidget#studyRoomPage QLabel {
                background: transparent;
                color: #eeeeF3;
            }

            QWidget#studyRoomPage QLineEdit,
            QWidget#studyRoomPage QTextEdit,
            QWidget#studyRoomPage QPlainTextEdit,
            QWidget#studyRoomPage QComboBox,
            QWidget#studyRoomPage QSpinBox {
                background-color: #252735;
                background-image: none;
                color: #ffffff;
                border: 1px solid #55596e;
                border-radius: 7px;
                padding: 6px 9px;
                selection-background-color: #b93cac;
                selection-color: #ffffff;
            }

            QWidget#studyRoomPage QLineEdit:focus,
            QWidget#studyRoomPage QTextEdit:focus,
            QWidget#studyRoomPage QPlainTextEdit:focus {
                border: 1px solid #d64bc7;
                background-color: #2b2d3d;
            }

            QWidget#studyRoomPage QPushButton {
                background-color: #303346;
                background-image: none;
                color: #f7f7fa;
                border: 1px solid #585c73;
                border-radius: 8px;
                padding: 7px 12px;
                font-weight: 600;
            }

            QWidget#studyRoomPage QPushButton:hover {
                background-color: #3b3e54;
                border-color: #d04bc1;
            }

            QWidget#studyRoomPage QPushButton:pressed {
                background-color: #242635;
            }

            QWidget#studyRoomPage QPushButton:disabled {
                background-color: #20222d;
                color: #747789;
                border-color: #353746;
            }

            QWidget#studyRoomPage QProgressBar {
                background-color: #252735;
                color: #ffffff;
                border: 1px solid #4f5266;
                border-radius: 6px;
                text-align: center;
                min-height: 16px;
            }

            QWidget#studyRoomPage QProgressBar::chunk {
                background-color: #bc3fb0;
                border-radius: 5px;
            }

            QWidget#studyRoomPage QGroupBox {
                background-color: #1b1d28;
                background-image: none;
                border: 1px solid #393c4d;
                border-radius: 9px;
                margin-top: 10px;
                padding-top: 10px;
            }

            QWidget#studyRoomPage QGroupBox::title {
                color: #f3f3f6;
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
            """
        )

    def _build_ui(self) -> None:
        controls = QHBoxLayout()

        controls.addWidget(
            QLabel("Глубина")
        )

        self.depth_box = QComboBox()

        for value in (
            5,
            10,
            20,
            30,
            40,
        ):
            self.depth_box.addItem(
                str(value),
                value,
            )

        controls.addWidget(
            self.depth_box
        )

        self.start_button = QPushButton(
            "▶ Изучить все"
        )

        self.start_button.setObjectName(
            "PrimaryButton"
        )

        self.pause_button = QPushButton(
            "⏸ Пауза после текущей"
        )

        self.stop_button = QPushButton(
            "■ Остановить"
        )

        self.clear_button = QPushButton(
            "Очистить"
        )

        controls.addWidget(
            self.start_button
        )

        controls.addWidget(
            self.pause_button
        )

        controls.addWidget(
            self.stop_button
        )

        controls.addWidget(
            self.clear_button
        )

        controls.addStretch(1)

        self.content_layout.addLayout(
            controls
        )

        topics_widget = QWidget()
        topics_layout = QVBoxLayout(
            topics_widget
        )

        topics_layout.setContentsMargins(
            0,
            6,
            0,
            6,
        )

        for index in range(10):
            row = QHBoxLayout()

            number = QLabel(
                f"{index + 1}."
            )

            number.setFixedWidth(28)

            edit = QLineEdit()
            edit.setPlaceholderText(
                "Свободная тема"
            )

            status = QLabel("Пусто")
            status.setObjectName("Muted")
            status.setMinimumWidth(130)

            row.addWidget(number)
            row.addWidget(edit, 1)
            row.addWidget(status)

            topics_layout.addLayout(row)

            self.topic_edits.append(edit)
            self.status_labels.append(status)

            edit.textChanged.connect(
                self._save_state
            )

        self.content_layout.addWidget(
            topics_widget
        )

        self.overall_label = QLabel(
            "Темы: 0/0"
        )

        self.overall_progress = QProgressBar()
        self.overall_progress.setRange(0, 1)
        self.overall_progress.setValue(0)

        self.content_layout.addWidget(
            self.overall_label
        )

        self.content_layout.addWidget(
            self.overall_progress
        )

        self.current_topic_label = QLabel(
            "Текущая тема: —"
        )

        self.current_topic_label.setWordWrap(
            True
        )

        self.topic_progress = QProgressBar()
        self.topic_progress.setRange(0, 1)
        self.topic_progress.setValue(0)

        self.stage_label = QLabel(
            (
                "Этап: ожидание · "
                "выполнено: 0 · осталось: 0"
            )
        )

        self.stage_label.setObjectName(
            "Muted"
        )

        self.stage_label.setWordWrap(True)

        self.visual_line = QLabel()
        self.visual_line.setWordWrap(True)

        self.content_layout.addWidget(
            self.current_topic_label
        )

        self.content_layout.addWidget(
            self.topic_progress
        )

        self.content_layout.addWidget(
            self.stage_label
        )

        self.content_layout.addWidget(
            self.visual_line
        )

        self.content_layout.addStretch(1)

        self.start_button.clicked.connect(
            self.start_all
        )

        self.pause_button.clicked.connect(
            self.toggle_pause
        )

        self.stop_button.clicked.connect(
            self.stop_all
        )

        self.clear_button.clicked.connect(
            self.clear_all
        )

        self.depth_box.currentIndexChanged.connect(
            self._save_state
        )

    def depth(self) -> int:
        return int(
            self.depth_box.currentData()
            or 5
        )

    def refresh(self) -> None:
        self._update_visual_line()

    def _load_state(self) -> None:
        raw_topics = str(
            self.settings.value(
                "study_room/topics",
                "[]",
            )
            or "[]"
        )

        raw_statuses = str(
            self.settings.value(
                "study_room/statuses",
                "[]",
            )
            or "[]"
        )

        try:
            topics = json.loads(raw_topics)
        except (
            TypeError,
            json.JSONDecodeError,
        ):
            topics = []

        try:
            statuses = json.loads(
                raw_statuses
            )
        except (
            TypeError,
            json.JSONDecodeError,
        ):
            statuses = []

        for index, edit in enumerate(
            self.topic_edits
        ):
            if index < len(topics):
                edit.setText(
                    str(topics[index])
                )

            status = (
                str(statuses[index])
                if index < len(statuses)
                else ""
            )

            if status == "Изучается":
                status = "Не завершено"

            if not status:
                status = (
                    "Ожидает"
                    if edit.text().strip()
                    else "Пусто"
                )

            self.status_labels[
                index
            ].setText(status)

        saved_depth = int(
            self.settings.value(
                "study_room/depth",
                5,
            )
            or 5
        )

        depth_index = self.depth_box.findData(
            saved_depth
        )

        if depth_index >= 0:
            self.depth_box.setCurrentIndex(
                depth_index
            )

    def _save_state(self, *_args) -> None:
        topics = [
            edit.text()
            for edit in self.topic_edits
        ]

        statuses = [
            label.text()
            for label in self.status_labels
        ]

        self.settings.setValue(
            "study_room/topics",
            json.dumps(
                topics,
                ensure_ascii=False,
            ),
        )

        self.settings.setValue(
            "study_room/statuses",
            json.dumps(
                statuses,
                ensure_ascii=False,
            ),
        )

        self.settings.setValue(
            "study_room/depth",
            self.depth(),
        )

        self.settings.sync()

    def _set_controls(
        self,
        active: bool,
    ) -> None:
        self.start_button.setEnabled(
            not active
        )

        self.clear_button.setEnabled(
            not active
        )

        self.depth_box.setEnabled(
            not active
        )

        self.pause_button.setEnabled(
            active
        )

        self.stop_button.setEnabled(
            active
        )

        for edit in self.topic_edits:
            edit.setEnabled(not active)

    def start_all(self) -> None:
        if self.busy:
            return

        self.queue = [
            (
                index,
                edit.text().strip(),
            )
            for index, edit in enumerate(
                self.topic_edits
            )
            if edit.text().strip()
        ]

        if not self.queue:
            self.stage_label.setText(
                "Этап: нет заполненных тем"
            )

            return

        for index, edit in enumerate(
            self.topic_edits
        ):
            self.status_labels[
                index
            ].setText(
                "Ожидает"
                if edit.text().strip()
                else "Пусто"
            )

        self.busy = True
        self.pause_requested = False
        self.paused = False
        self.stop_requested = False

        self.queue_position = 0

        self.run_new = 0
        self.run_reinforced = 0
        self.run_rejected = 0

        self.overall_progress.setRange(
            0,
            len(self.queue),
        )

        self.overall_progress.setValue(0)

        self.overall_label.setText(
            f"Темы: 0/{len(self.queue)}"
        )

        self._set_controls(True)
        self._save_state()
        self._start_next_topic()

    def _start_next_topic(self) -> None:
        if self.stop_requested:
            self._finish_run(
                "Изучение остановлено."
            )

            return

        if self.queue_position >= len(
            self.queue
        ):
            self._finish_run(
                "Все темы завершены."
            )

            return

        row, topic = self.queue[
            self.queue_position
        ]

        self.current_row = row
        self.current_topic = topic

        self.current_round = 0
        self.completed_source_steps = 0

        self.total_rounds = max(
            1,
            math.ceil(
                self.depth() / 10
            ),
        )

        self.status_labels[row].setText(
            "Изучается"
        )

        self.current_topic_label.setText(
            "Текущая тема: " + topic
        )

        self.topic_progress.setRange(
            0,
            self.depth(),
        )

        self.topic_progress.setValue(0)

        self._set_stage(
            "подготовка",
            0,
        )

        self._save_state()
        self._start_round()

    def _start_round(self) -> None:
        if self.stop_requested:
            self._finish_run(
                "Изучение остановлено."
            )

            return

        self.current_round += 1

        remaining = max(
            1,
            self.depth()
            - self.completed_source_steps,
        )

        self.current_round_sources = min(
            10,
            remaining,
        )

        focus = (
            "Изучи практические визуальные "
            "правила для построения промптов. "
            "Выделяй правила о материале, "
            "текстуре, окружении, свете, "
            "камере, рендеринге и качестве. "
            "Не создавай описание конкретного "
            "персонажа, имя, возраст, пол, "
            "канон или identity. "
            f"Раунд {self.current_round}/"
            f"{self.total_rounds}. "
            "Не повторяй одинаковые выводы."
        )

        self.cancel_event = Event()
        self.round_result = None
        self.round_error = ""

        worker = TopicStudyWorker(
            self.study_service,
            self.current_topic,
            focus,
            self.current_round_sources,
            min(
                10,
                max(
                    5,
                    self.current_round_sources,
                ),
            ),
            False,
            self.cancel_event,
        )

        worker.signals.progress.connect(
            self._on_progress
        )

        worker.signals.result.connect(
            self._on_result
        )

        worker.signals.error.connect(
            self._on_error
        )

        worker.signals.finished.connect(
            self._on_finished
        )

        self.worker = worker

        self._set_stage(
            (
                f"раунд {self.current_round}/"
                f"{self.total_rounds}"
            ),
            self.completed_source_steps,
        )

        self.thread_pool.start(worker)

    def _on_progress(
        self,
        message: str,
    ) -> None:
        clean = " ".join(
            str(message).split()
        )

        done = self.completed_source_steps

        source_match = re.search(
            (
                r"Читаю источник\s+"
                r"(\d+)/(\d+)"
            ),
            clean,
            flags=re.IGNORECASE,
        )

        if source_match:
            current = int(
                source_match.group(1)
            )

            done = min(
                self.depth(),
                self.completed_source_steps
                + current,
            )

            stage = "чтение источников"

        elif "ищ" in clean.casefold():
            stage = "поиск источников"

        elif "сравнив" in clean.casefold():
            stage = "сравнение источников"

        elif "формир" in clean.casefold():
            stage = "формирование правил"

        elif "добавля" in clean.casefold():
            stage = "сохранение результата"

        elif "заверш" in clean.casefold():
            stage = "завершение"

        else:
            stage = clean or "исследование"

        self.topic_progress.setValue(done)
        self._set_stage(stage, done)

    def _set_stage(
        self,
        stage: str,
        done: int,
    ) -> None:
        safe_done = max(
            0,
            min(
                self.depth(),
                int(done),
            ),
        )

        left = max(
            0,
            self.depth() - safe_done,
        )

        self.stage_label.setText(
            (
                f"Этап: {stage} · "
                f"выполнено: {safe_done} · "
                f"осталось: {left}"
            )
        )

    def _on_result(
        self,
        result: object,
    ) -> None:
        if not isinstance(
            result,
            TopicStudyResult,
        ):
            self.round_error = (
                "Исследователь вернул "
                "неизвестный результат."
            )

            return

        self.round_result = result

        try:
            report = (
                self.visual_memory
                .import_study_session(
                    result.session_id,
                    self.current_topic,
                )
            )

        except Exception as exc:
            self.round_error = (
                "Visual Prompt Memory: "
                + str(exc)
            )

            return

        self.run_new += int(
            report.get("new", 0)
        )

        self.run_reinforced += int(
            report.get(
                "reinforced",
                0,
            )
        )

        self.run_rejected += int(
            report.get(
                "rejected",
                0,
            )
        )

        self._update_visual_line()

    def _on_error(
        self,
        message: str,
    ) -> None:
        clean = str(
            message or ""
        ).strip()

        if not clean:
            clean = (
                "Исследователь вернул "
                "неизвестную ошибку."
            )

        self.round_error = clean

        error_log = (
            DATA_DIR
            / "logs"
            / "last_study_room_error.txt"
        )

        error_log.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        error_log.write_text(
            (
                "TOPIC:\n"
                + self.current_topic
                + "\n\nERROR:\n"
                + clean
                + "\n"
            ),
            encoding="utf-8",
        )

        self.stage_label.setText(
            "Ошибка: " + clean
        )

        if self.current_row is not None:
            row_text = (
                "Ошибка: "
                + clean[:90]
            )

            self.status_labels[
                self.current_row
            ].setText(row_text)

    def _on_finished(self) -> None:
        self.worker = None
        self.cancel_event = None

        if self.stop_requested:
            if self.current_row is not None:
                self.status_labels[
                    self.current_row
                ].setText(
                    "Остановлено"
                )

            self._finish_run(
                "Изучение остановлено."
            )

            return

        if self.round_error:
            if self.current_row is not None:
                self.status_labels[
                    self.current_row
                ].setText(
                    (
                        "Ошибка: "
                        + self.round_error[:90]
                    )
                )

            self._finish_run(
                "Ошибка: "
                + self.round_error
            )

            return

        if self.round_result is None:
            if self.current_row is not None:
                self.status_labels[
                    self.current_row
                ].setText(
                    "Ошибка"
                )

            self._finish_run(
                "Результат исследования не получен."
            )

            return

        self.completed_source_steps = min(
            self.depth(),
            self.completed_source_steps
            + self.current_round_sources,
        )

        self.topic_progress.setValue(
            self.completed_source_steps
        )

        if self.current_round < self.total_rounds:
            self._start_round()
            return

        self.topic_progress.setValue(
            self.depth()
        )

        self._set_stage(
            "тема завершена",
            self.depth(),
        )

        if self.current_row is not None:
            self.status_labels[
                self.current_row
            ].setText(
                "Готово"
            )

        self.queue_position += 1

        self.overall_progress.setValue(
            self.queue_position
        )

        self.overall_label.setText(
            (
                f"Темы: {self.queue_position}/"
                f"{len(self.queue)}"
            )
        )

        self._save_state()
        self._update_visual_line()

        if self.pause_requested:
            self.paused = True
            self.pause_requested = False

            self.pause_button.setText(
                "▶ Продолжить"
            )

            self.stage_label.setText(
                (
                    "Пауза после текущей темы. "
                    "Нажми «Продолжить»."
                )
            )

            return

        self._start_next_topic()

    def toggle_pause(self) -> None:
        if not self.busy:
            return

        if self.paused:
            self.paused = False
            self.pause_requested = False

            self.pause_button.setText(
                "⏸ Пауза после текущей"
            )

            self._start_next_topic()
            return

        self.pause_requested = (
            not self.pause_requested
        )

        self.pause_button.setText(
            (
                "Отменить паузу"
                if self.pause_requested
                else "⏸ Пауза после текущей"
            )
        )

        if self.pause_requested:
            self.stage_label.setText(
                (
                    "Пауза запрошена — "
                    "текущая тема будет завершена."
                )
            )

    def stop_all(self) -> None:
        if not self.busy:
            return

        self.stop_requested = True
        self.pause_requested = False
        self.paused = False

        if self.cancel_event is not None:
            self.cancel_event.set()
        else:
            self._finish_run(
                "Изучение остановлено."
            )

    def clear_all(self) -> None:
        if self.busy:
            return

        for edit, status in zip(
            self.topic_edits,
            self.status_labels,
        ):
            edit.clear()
            status.setText("Пусто")

        self.queue.clear()
        self.queue_position = 0

        self.overall_progress.setRange(
            0,
            1,
        )

        self.overall_progress.setValue(0)

        self.topic_progress.setRange(
            0,
            1,
        )

        self.topic_progress.setValue(0)

        self.overall_label.setText(
            "Темы: 0/0"
        )

        self.current_topic_label.setText(
            "Текущая тема: —"
        )

        self.stage_label.setText(
            (
                "Этап: ожидание · "
                "выполнено: 0 · осталось: 0"
            )
        )

        self._save_state()

    def _finish_run(
        self,
        message: str,
    ) -> None:
        self.busy = False
        self.paused = False
        self.pause_requested = False
        self.stop_requested = False

        self.pause_button.setText(
            "⏸ Пауза после текущей"
        )

        self._set_controls(False)

        self.stage_label.setText(
            str(message)
        )

        self._save_state()
        self._update_visual_line()

    def _update_visual_line(self) -> None:
        total = self.visual_memory.total_count()

        self.visual_line.setText(
            (
                "Визуальная память · "
                f"новых: {self.run_new} · "
                f"усилено: {self.run_reinforced} · "
                f"отклонено: {self.run_rejected} · "
                f"всего: {total}"
            )
        )

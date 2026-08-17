from __future__ import annotations

import math
from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QDoubleSpinBox,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from app.paths import MEDIA_OUTPUT_DIR
from services.media_generation_service import (
    GeneratedMedia,
    MediaGenerationService,
    PreparedPrompt,
)
from services.video_audio_payload_service import DEFAULT_AUDIO_PROMPT
from services.media_profile_store import MediaProfileStore
from ui.media_worker import MediaWorker, SimpleWorker
from ui.pages.base_page import BasePage
from ui.pages.media_studio_page import BindingsDialog


class VideoStudioPage(BasePage):
    generation_completed = Signal(str, str, object, object)
    generation_progressed = Signal(str, object)
    generation_failed = Signal(str, object)

    RESOLUTION_PRESETS = (
        ("320p", 320),
        ("480p", 480),
        ("720p", 720),
        ("1080p", 1080),
    )

    ASPECT_RATIOS = (
        ("1:1", 1, 1),
        ("9:16", 9, 16),
        ("16:9", 16, 9),
        ("4:5", 4, 5),
        ("5:4", 5, 4),
        ("3:4", 3, 4),
        ("4:3", 4, 3),
        ("2:3", 2, 3),
        ("3:2", 3, 2),
        ("21:9", 21, 9),
    )

    def __init__(
        self,
        config: AppConfig,
        profile_store: MediaProfileStore,
        service: MediaGenerationService,
    ) -> None:
        super().__init__(
            "\u0412\u0438\u0434\u0435\u043e",
            "\u041e\u0442\u0434\u0435\u043b\u044c\u043d\u0430\u044f \u0433\u0435\u043d\u0435\u0440\u0430\u0446\u0438\u044f \u0432\u0438\u0434\u0435\u043e \u0447\u0435\u0440\u0435\u0437 ComfyUI video workflow.",
        )
        self.config = config
        self.profile_store = profile_store
        self.service = service
        self.thread_pool = QThreadPool.globalInstance()
        self.cancel_event = Event()
        self.busy = False
        self.last_results: list[GeneratedMedia] = []
        self._active_workers: set[object] = set()
        self.media_context_bundle: dict = {}
        self._resolution_updating = False

        top = QHBoxLayout()
        self.profile_combo = QComboBox()
        self.import_button = QPushButton("\u0418\u043c\u043f\u043e\u0440\u0442 API workflow")
        self.bindings_button = QPushButton("\u041f\u0440\u0438\u0432\u044f\u0437\u043a\u0438")
        self.delete_profile_button = QPushButton("\u0423\u0434\u0430\u043b\u0438\u0442\u044c \u043f\u0440\u043e\u0444\u0438\u043b\u044c")
        self.comfy_url = QLineEdit(
            str(config.get("comfyui_url", "http://127.0.0.1:8188"))
        )
        self.comfy_url.setMinimumWidth(230)
        self.check_button = QPushButton("\u041f\u0440\u043e\u0432\u0435\u0440\u0438\u0442\u044c ComfyUI")

        top.addWidget(QLabel("Workflow"))
        top.addWidget(self.profile_combo, 1)
        top.addWidget(self.import_button)
        top.addWidget(self.bindings_button)
        top.addWidget(self.delete_profile_button)
        top.addWidget(self.comfy_url)
        top.addWidget(self.check_button)
        self.content_layout.addLayout(top)

        splitter = QSplitter(Qt.Horizontal)

        editor_scroll = QScrollArea()
        editor_scroll.setObjectName("MediaEditorScroll")
        editor_scroll.setWidgetResizable(True)
        editor_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        editor_scroll.setFrameShape(QFrame.NoFrame)

        editor = QFrame()
        editor.setObjectName("WorkspaceEditor")
        editor.setMinimumWidth(560)
        editor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(16, 16, 16, 16)
        editor_layout.setSpacing(10)
        editor_scroll.setWidget(editor)

        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText("\u041f\u0440\u043e\u043c\u043f\u0442 \u0434\u043b\u044f \u0432\u0438\u0434\u0435\u043e...")
        self.prompt_edit.setMinimumHeight(150)

        self.negative_edit = QPlainTextEdit()
        self.negative_edit.setPlaceholderText("\u041d\u0435\u0433\u0430\u0442\u0438\u0432\u043d\u044b\u0439 \u043f\u0440\u043e\u043c\u043f\u0442...")
        self.negative_edit.setMinimumHeight(90)
        self.negative_edit.setMaximumHeight(120)

        self.start_image = QLineEdit()
        self.start_image.setPlaceholderText("PNG/JPG/WebP")
        self.start_image.setText(str(config.get("media_video_start_image", "")))
        self.start_image_button = QPushButton("\u0412\u044b\u0431\u0440\u0430\u0442\u044c")

        start_row = QHBoxLayout()
        start_row.addWidget(self.start_image, 1)
        start_row.addWidget(self.start_image_button)

        params = QFrame()
        params.setObjectName("MediaParameters")
        params_layout = QGridLayout(params)
        params_layout.setContentsMargins(12, 12, 12, 12)
        params_layout.setHorizontalSpacing(12)
        params_layout.setVerticalSpacing(7)

        self.resolution_preset = QComboBox()
        self.resolution_preset.setObjectName("MediaParameterCombo")
        for label, value in self.RESOLUTION_PRESETS:
            self.resolution_preset.addItem(label, value)

        self.aspect_ratio = QComboBox()
        self.aspect_ratio.setObjectName("MediaParameterCombo")
        for label, rw, rh in self.ASPECT_RATIOS:
            self.aspect_ratio.addItem(label, (rw, rh))

        self.audio_mode = QComboBox()
        self.audio_mode.setObjectName("MediaParameterCombo")
        self.audio_mode.addItem("\u0411\u0435\u0437 \u0437\u0432\u0443\u043a\u0430", "silent")
        self.audio_mode.addItem("MMAudio / Generate audio", "mmaudio")

        saved_preset = str(config.get("media_video_resolution_preset", "480p"))
        preset_index = self.resolution_preset.findText(saved_preset)
        self.resolution_preset.setCurrentIndex(preset_index if preset_index >= 0 else 1)

        saved_ratio = str(config.get("media_video_aspect_ratio", "9:16"))
        ratio_index = self.aspect_ratio.findText(saved_ratio)
        self.aspect_ratio.setCurrentIndex(ratio_index if ratio_index >= 0 else 1)

        saved_audio = str(config.get("media_video_audio_mode", "silent"))
        if saved_audio == "workflow_audio":
            saved_audio = "mmaudio"
        audio_index = self.audio_mode.findData(saved_audio)
        self.audio_mode.setCurrentIndex(audio_index if audio_index >= 0 else 0)

        self.width = QSpinBox()
        self.width.setRange(64, 4096)
        self.width.setSingleStep(32)
        self.width.setValue(int(config.get("media_video_default_width", 384)))

        self.height = QSpinBox()
        self.height.setRange(64, 4096)
        self.height.setSingleStep(32)
        self.height.setValue(int(config.get("media_video_default_height", 672)))

        self.steps = QSpinBox()
        self.steps.setRange(1, 200)
        self.steps.setValue(int(config.get("media_video_default_steps", 30)))

        self.seconds = QSpinBox()
        self.seconds.setRange(1, 300)
        self.seconds.setValue(int(config.get("media_video_default_seconds", 3)))

        self.fps = QSpinBox()
        self.fps.setRange(1, 120)
        self.fps.setValue(int(config.get("media_video_default_fps", 24)))

        self.seed = QSpinBox()
        self.seed.setRange(-1, 2147483647)
        self.seed.setValue(-1)
        self.seed.setSpecialValueText("\u0421\u043b\u0443\u0447\u0430\u0439\u043d\u044b\u0439")

        self.audio_prompt = QPlainTextEdit()
        self.audio_prompt.setPlaceholderText("Audio prompt...")
        self.audio_prompt.setPlainText(
            str(config.get("media_video_audio_prompt", DEFAULT_AUDIO_PROMPT))
        )
        self.audio_prompt.setMinimumHeight(72)
        self.audio_prompt.setMaximumHeight(110)

        self.audio_steps = QSpinBox()
        self.audio_steps.setRange(1, 100)
        self.audio_steps.setValue(int(config.get("media_video_audio_steps", 25)))

        self.audio_cfg = QDoubleSpinBox()
        self.audio_cfg.setRange(0.0, 20.0)
        self.audio_cfg.setDecimals(1)
        self.audio_cfg.setValue(float(config.get("media_video_audio_cfg", 4.0)))

        self.audio_seed = QSpinBox()
        self.audio_seed.setRange(-1, 2147483647)
        self.audio_seed.setValue(int(config.get("media_video_audio_seed", -1)))
        self.audio_seed.setSpecialValueText("video seed")

        combo_items = (
            ("\u0420\u0430\u0437\u0440\u0435\u0448\u0435\u043d\u0438\u0435", self.resolution_preset, 0, 0),
            ("\u0421\u043e\u043e\u0442\u043d\u043e\u0448\u0435\u043d\u0438\u0435", self.aspect_ratio, 0, 1),
            ("\u0417\u0432\u0443\u043a", self.audio_mode, 0, 2),
        )
        for label_text, widget, row, column in combo_items:
            label = QLabel(label_text)
            label.setObjectName("MediaParameterLabel")
            params_layout.addWidget(label, row, column)
            params_layout.addWidget(widget, row + 1, column)

        spin_items = (
            ("\u0428\u0438\u0440\u0438\u043d\u0430", self.width, 2, 0),
            ("\u0412\u044b\u0441\u043e\u0442\u0430", self.height, 2, 1),
            ("\u0428\u0430\u0433\u0438", self.steps, 2, 2),
            ("\u0421\u0435\u043a\u0443\u043d\u0434\u044b", self.seconds, 4, 0),
            ("FPS", self.fps, 4, 1),
            ("Seed", self.seed, 4, 2),
        )
        for label_text, widget, row, column in spin_items:
            label = QLabel(label_text)
            label.setObjectName("MediaParameterLabel")
            params_layout.addWidget(label, row, column)
            params_layout.addWidget(widget, row + 1, column)

        for spin in (self.width, self.height, self.steps, self.seconds, self.fps, self.seed):
            spin.setObjectName("MediaParameterSpin")
            spin.setMinimumHeight(40)
            spin.setMinimumWidth(112)
            spin.setAlignment(Qt.AlignCenter)
        for spin in (self.audio_steps, self.audio_cfg, self.audio_seed):
            spin.setObjectName("MediaParameterSpin")
            spin.setMinimumHeight(40)
            spin.setMinimumWidth(112)
            spin.setAlignment(Qt.AlignCenter)

        for combo in (self.resolution_preset, self.aspect_ratio, self.audio_mode):
            combo.setMinimumHeight(40)
            combo.setMinimumWidth(140)
            combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        editor_layout.addWidget(QLabel("\u041f\u0440\u043e\u043c\u043f\u0442"))
        editor_layout.addWidget(self.prompt_edit)
        editor_layout.addWidget(QLabel("\u041d\u0435\u0433\u0430\u0442\u0438\u0432\u043d\u044b\u0439 \u043f\u0440\u043e\u043c\u043f\u0442"))
        editor_layout.addWidget(self.negative_edit)
        editor_layout.addWidget(QLabel("\u0421\u0442\u0430\u0440\u0442\u043e\u0432\u0430\u044f \u043a\u0430\u0440\u0442\u0438\u043d\u043a\u0430"))
        editor_layout.addLayout(start_row)
        editor_layout.addWidget(QLabel("\u041d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 \u0432\u0438\u0434\u0435\u043e"))
        editor_layout.addWidget(params)
        editor_layout.addWidget(QLabel("Audio prompt"))
        editor_layout.addWidget(self.audio_prompt)

        audio_params = QFrame()
        audio_params.setObjectName("MediaParameters")
        audio_params_layout = QGridLayout(audio_params)
        audio_params_layout.setContentsMargins(12, 12, 12, 12)
        audio_params_layout.setHorizontalSpacing(12)
        audio_params_layout.setVerticalSpacing(7)
        audio_spin_items = (
            ("\u0428\u0430\u0433\u0438 \u0430\u0443\u0434\u0438\u043e", self.audio_steps, 0),
            ("CFG \u0430\u0443\u0434\u0438\u043e", self.audio_cfg, 1),
            ("Seed \u0430\u0443\u0434\u0438\u043e", self.audio_seed, 2),
        )
        for label_text, widget, column in audio_spin_items:
            label = QLabel(label_text)
            label.setObjectName("MediaParameterLabel")
            audio_params_layout.addWidget(label, 0, column)
            audio_params_layout.addWidget(widget, 1, column)
        editor_layout.addWidget(audio_params)

        buttons = QHBoxLayout()
        self.generate_button = QPushButton("\u0421\u0433\u0435\u043d\u0435\u0440\u0438\u0440\u043e\u0432\u0430\u0442\u044c \u0432\u0438\u0434\u0435\u043e")
        self.generate_button.setObjectName("PrimaryButton")
        self.stop_button = QPushButton("\u041e\u0441\u0442\u0430\u043d\u043e\u0432\u0438\u0442\u044c")
        self.stop_button.setEnabled(False)
        buttons.addWidget(self.generate_button)
        buttons.addWidget(self.stop_button)
        editor_layout.addLayout(buttons)

        self.status = QLabel("\u0413\u043e\u0442\u043e\u0432\u043e \u043a \u0432\u0438\u0434\u0435\u043e.")
        self.status.setWordWrap(True)
        self.status.setObjectName("WorkspaceStat")
        editor_layout.addWidget(self.status)

        results = QWidget()
        results_layout = QVBoxLayout(results)
        results_layout.setContentsMargins(0, 0, 0, 0)

        self.preview = QLabel("\u0412\u0438\u0434\u0435\u043e \u043f\u043e\u044f\u0432\u0438\u0442\u0441\u044f \u0437\u0434\u0435\u0441\u044c")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(300)
        self.preview.setObjectName("Card")
        results_layout.addWidget(self.preview, 1)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([
            "\u0412\u0430\u0440\u0438\u0430\u043d\u0442",
            "\u0422\u0438\u043f",
            "Seed",
            "\u0424\u0430\u0439\u043b",
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        results_layout.addWidget(self.table)

        result_buttons = QHBoxLayout()
        self.open_button = QPushButton("\u041e\u0442\u043a\u0440\u044b\u0442\u044c \u0444\u0430\u0439\u043b")
        self.folder_button = QPushButton("\u041e\u0442\u043a\u0440\u044b\u0442\u044c \u043f\u0430\u043f\u043a\u0443 \u0440\u0435\u0437\u0443\u043b\u044c\u0442\u0430\u0442\u043e\u0432")
        result_buttons.addWidget(self.open_button)
        result_buttons.addWidget(self.folder_button)
        result_buttons.addStretch(1)
        results_layout.addLayout(result_buttons)

        splitter.addWidget(editor_scroll)
        splitter.addWidget(results)
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([690, 710])
        self.content_layout.addWidget(splitter, 1)

        self.profile_combo.currentIndexChanged.connect(self._profile_changed)
        self.import_button.clicked.connect(self.import_workflow)
        self.bindings_button.clicked.connect(self.edit_bindings)
        self.delete_profile_button.clicked.connect(self.delete_profile)
        self.check_button.clicked.connect(self.check_comfy)
        self.start_image_button.clicked.connect(self.pick_start_image)
        self.generate_button.clicked.connect(self.generate)
        self.stop_button.clicked.connect(self.stop)
        self.table.itemSelectionChanged.connect(self.show_selected)
        self.open_button.clicked.connect(self.open_selected)
        self.folder_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(MEDIA_OUTPUT_DIR))
            )
        )

        self.resolution_preset.currentIndexChanged.connect(self._resolution_preset_changed)
        self.aspect_ratio.currentIndexChanged.connect(self._resolution_preset_changed)
        self.width.valueChanged.connect(self._manual_resolution_changed)
        self.height.valueChanged.connect(self._manual_resolution_changed)

        self._apply_resolution_preset()
        self.refresh_profiles()

    @staticmethod
    def _snap_dimension(value: float) -> int:
        return max(64, min(4096, int(math.ceil(float(value) / 32.0) * 32)))

    def _resolution_preset_changed(self) -> None:
        if self._resolution_updating:
            return
        self._apply_resolution_preset()

    def _manual_resolution_changed(self) -> None:
        if self._resolution_updating:
            return
        self.config.set("media_video_default_width", self.width.value())
        self.config.set("media_video_default_height", self.height.value())
        self.config.save()

    def _apply_resolution_preset(self) -> None:
        base = int(self.resolution_preset.currentData() or 480)
        ratio = self.aspect_ratio.currentData() or (9, 16)
        ratio_width, ratio_height = int(ratio[0]), int(ratio[1])

        if ratio_width >= ratio_height:
            width = base
            height = base * ratio_height / ratio_width
        else:
            height = base
            width = base * ratio_width / ratio_height

        self._resolution_updating = True
        try:
            self.width.setValue(self._snap_dimension(width))
            self.height.setValue(self._snap_dimension(height))
        finally:
            self._resolution_updating = False

        self.save_settings()

    def refresh_profiles(self) -> None:
        selected_id = str(self.config.get("media_video_profile_id", ""))
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem("\u0412\u044b\u0431\u0435\u0440\u0438 video workflow...", "")
        for profile in self.profile_store.list("video"):
            self.profile_combo.addItem(profile.name, profile.id)
        index = self.profile_combo.findData(selected_id)
        self.profile_combo.setCurrentIndex(index if index >= 0 else 0)
        self.profile_combo.blockSignals(False)

    def current_profile(self):
        profile_id = str(self.profile_combo.currentData() or "")
        return self.profile_store.get(profile_id) if profile_id else None

    def _profile_changed(self) -> None:
        self.config.set(
            "media_video_profile_id",
            str(self.profile_combo.currentData() or ""),
        )
        self.config.save()

    def import_workflow(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "\u0418\u043c\u043f\u043e\u0440\u0442 video API workflow",
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            profile = self.profile_store.import_workflow(
                Path(path),
                Path(path).stem,
                "video",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Workflow", str(exc))
            return
        self.refresh_profiles()
        index = self.profile_combo.findData(profile.id)
        if index >= 0:
            self.profile_combo.setCurrentIndex(index)

    def edit_bindings(self) -> None:
        profile = self.current_profile()
        if profile is None:
            QMessageBox.information(
                self,
                "\u041f\u0440\u0438\u0432\u044f\u0437\u043a\u0438",
                "\u0421\u043d\u0430\u0447\u0430\u043b\u0430 \u0432\u044b\u0431\u0435\u0440\u0438 workflow.",
            )
            return
        dialog = BindingsDialog(profile.name, profile.bindings, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self.profile_store.update_bindings(profile.id, dialog.bindings())
        except Exception as exc:
            QMessageBox.warning(self, "\u041f\u0440\u0438\u0432\u044f\u0437\u043a\u0438", str(exc))
            return
        self.refresh_profiles()

    def delete_profile(self) -> None:
        profile = self.current_profile()
        if profile is None:
            return
        answer = QMessageBox.question(
            self,
            "\u0423\u0434\u0430\u043b\u0438\u0442\u044c workflow",
            f"\u0423\u0434\u0430\u043b\u0438\u0442\u044c \u043f\u0440\u043e\u0444\u0438\u043b\u044c ?{profile.name}??",
        )
        if answer != QMessageBox.Yes:
            return
        self.profile_store.delete(profile.id)
        self.refresh_profiles()

    def pick_start_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "\u0412\u044b\u0431\u0435\u0440\u0438 \u0441\u0442\u0430\u0440\u0442\u043e\u0432\u0443\u044e \u043a\u0430\u0440\u0442\u0438\u043d\u043a\u0443",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not path:
            return
        self.start_image.setText(path)

    def save_settings(self) -> None:
        self.config.set("comfyui_url", self.comfy_url.text().strip())
        self.config.set("media_video_resolution_preset", self.resolution_preset.currentText())
        self.config.set("media_video_aspect_ratio", self.aspect_ratio.currentText())
        self.config.set("media_video_audio_mode", str(self.audio_mode.currentData() or "silent"))
        self.config.set("media_video_default_width", self.width.value())
        self.config.set("media_video_default_height", self.height.value())
        self.config.set("media_video_default_steps", self.steps.value())
        self.config.set("media_video_default_seconds", self.seconds.value())
        self.config.set("media_video_default_fps", self.fps.value())
        self.config.set("media_video_audio_prompt", self.audio_prompt.toPlainText().strip())
        self.config.set("media_video_audio_steps", self.audio_steps.value())
        self.config.set("media_video_audio_cfg", self.audio_cfg.value())
        self.config.set("media_video_audio_seed", self.audio_seed.value())
        self.config.set("media_video_start_image", self.start_image.text().strip())
        self.config.save()
        self.service.refresh_clients()

    def check_comfy(self) -> None:
        self.save_settings()
        self.status.setText("\u041f\u0440\u043e\u0432\u0435\u0440\u044f\u044e ComfyUI...")
        worker = SimpleWorker(self.service.comfy.health)
        worker.signals.result.connect(
            lambda _value: self.status.setText("ComfyUI \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0451\u043d.")
        )
        worker.signals.error.connect(lambda error: self.status.setText(error))
        self._start_operation_worker(worker)

    def _frame_count(self) -> int:
        return max(2, int(self.seconds.value()) * int(self.fps.value()) + 1)

    def generate(self) -> None:
        if self.busy:
            return
        profile = self.current_profile()
        if profile is None:
            QMessageBox.information(
                self,
                "Workflow",
                "\u0412\u044b\u0431\u0435\u0440\u0438 video workflow.",
            )
            return
        prompt = self.prompt_edit.toPlainText().strip()
        if not prompt:
            return
        start_image_path = self.start_image.text().strip()
        if not start_image_path:
            QMessageBox.information(
                self,
                "\u0412\u0438\u0434\u0435\u043e",
                "\u0414\u043b\u044f I2V \u043d\u0443\u0436\u043d\u0430 \u0441\u0442\u0430\u0440\u0442\u043e\u0432\u0430\u044f \u043a\u0430\u0440\u0442\u0438\u043d\u043a\u0430.",
            )
            return

        prepared = PreparedPrompt(
            original=prompt,
            positive=prompt,
            negative=self.negative_edit.toPlainText().strip(),
            kind="video",
            brain_context="",
            brain_titles=(),
        )

        self.save_settings()
        self.cancel_event = Event()
        self._set_busy(True)
        self.table.setRowCount(0)

        audio_mode = str(self.audio_mode.currentData() or "silent")
        audio_note = ""
        if audio_mode == "workflow_audio":
            audio_note = " Audio mode selected; workflow must support audio nodes."

        self.preview.setText("\u0413\u0435\u043d\u0435\u0440\u0430\u0446\u0438\u044f \u0432\u0438\u0434\u0435\u043e...")
        self._on_generation_progress(
            "\u041e\u0442\u043f\u0440\u0430\u0432\u043b\u044f\u044e video workflow \u0432 ComfyUI..."
            + audio_note
        )

        worker = MediaWorker(
            self.service.generate,
            profile.id,
            prepared,
            1,
            self.width.value(),
            self.height.value(),
            self.steps.value(),
            self.seed.value(),
            self._frame_count(),
            self.fps.value(),
            reference_path=start_image_path,
            cancel_event=self.cancel_event,
            sound_mode=audio_mode,
            audio_prompt=self.audio_prompt.toPlainText(),
            audio_steps=self.audio_steps.value(),
            audio_cfg=self.audio_cfg.value(),
            audio_seed=(
                None
                if self.audio_seed.value() < 0
                else self.audio_seed.value()
            ),
        )
        worker.signals.progress.connect(self._on_generation_progress)
        worker.signals.result.connect(self._generated)
        worker.signals.error.connect(self._error)
        self._start_operation_worker(worker)

    def _on_generation_progress(self, payload: object) -> None:
        if isinstance(payload, dict):
            clean = str(payload.get("message", "")).strip()
        else:
            clean = str(payload).strip()
        if not clean:
            clean = "ComfyUI video workflow..."
        self.status.setText(clean)
        self.generation_progressed.emit(clean, dict(self.media_context_bundle))

    def _generated(self, value: object) -> None:
        self._set_busy(False)
        results = [
            item
            for item in (value if isinstance(value, list) else [])
            if isinstance(item, GeneratedMedia)
        ]
        self.last_results = results
        self.table.setRowCount(len(results))
        for row, item in enumerate(results):
            variant = QTableWidgetItem(str(item.variant))
            variant.setData(Qt.UserRole, item.path)
            self.table.setItem(row, 0, variant)
            self.table.setItem(row, 1, QTableWidgetItem("\u0412\u0438\u0434\u0435\u043e"))
            self.table.setItem(row, 2, QTableWidgetItem(str(item.seed)))
            self.table.setItem(row, 3, QTableWidgetItem(item.path))
        if results:
            self.table.selectRow(0)
            self.generation_completed.emit(
                "video",
                self.prompt_edit.toPlainText().strip(),
                [item.path for item in results],
                dict(self.media_context_bundle),
            )
        final_message = f"\u0413\u043e\u0442\u043e\u0432\u043e. \u0424\u0430\u0439\u043b\u043e\u0432: {len(results)}"
        self.status.setText(final_message)
        self.generation_progressed.emit(final_message, dict(self.media_context_bundle))

    def _error(self, error: str) -> None:
        self._set_busy(False)
        self.status.setText(error)
        self.preview.setText("\u041e\u0448\u0438\u0431\u043a\u0430 video generation")
        self.generation_failed.emit(error, dict(self.media_context_bundle))
        QMessageBox.warning(self, "\u0412\u0438\u0434\u0435\u043e", error)

    def stop(self) -> None:
        if not self.busy:
            return
        self.cancel_event.set()
        self.stop_button.setEnabled(False)
        self.status.setText("\u041e\u0441\u0442\u0430\u043d\u0430\u0432\u043b\u0438\u0432\u0430\u044e ComfyUI...")
        try:
            self.service.cancel_active()
        except (ConnectionError, OSError, RuntimeError):
            self.status.setText("\u041e\u0441\u0442\u0430\u043d\u043e\u0432\u043a\u0430 \u0437\u0430\u043f\u0440\u043e\u0448\u0435\u043d\u0430.")

    def _start_operation_worker(self, worker: object) -> None:
        self._active_workers.add(worker)
        worker.signals.finished.connect(
            lambda active_worker=worker: self._operation_finished(active_worker)
        )
        self.thread_pool.start(worker)

    def _operation_finished(self, worker: object) -> None:
        self._active_workers.discard(worker)
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.generate_button.setEnabled(not busy)
        self.import_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)

    def selected_path(self) -> Path | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        value = str(item.data(Qt.UserRole) or "")
        return Path(value) if value else None

    def show_selected(self) -> None:
        path = self.selected_path()
        if path is None or not path.is_file():
            return
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self.preview.setText(f"Video: {path.name}\\n\\nOpen file to view.")
            return
        self.preview.setPixmap(
            pixmap.scaled(
                700,
                500,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def open_selected(self) -> None:
        path = self.selected_path()
        if path is not None and path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def start_external_request(
        self,
        kind: str,
        prompt: str,
        context_bundle: dict | None = None,
    ) -> None:
        self.media_context_bundle = (
            dict(context_bundle)
            if isinstance(context_bundle, dict)
            else {}
        )
        self.prompt_edit.setPlainText(prompt)
        self.status.setText(
            "Video request received. Select start image and generate."
        )

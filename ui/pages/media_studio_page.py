from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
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
from services.memory_store import (
    NAMESPACE_GLOBAL,
    NAMESPACE_PROMPTS,
    NAMESPACE_PROJECTS,
    MemoryStore,
)
from services.media_profile_store import MediaProfileStore
from ui.image_viewer import ClickableImageLabel, ImageViewerDialog
from ui.media_worker import MediaWorker, SimpleWorker
from ui.pages.base_page import BasePage
from ui.reference_manager_widget import ReferenceManagerWidget


# YUMIKO_BLUEPRINT_B2_DIALOG
class BlueprintPreviewDialog(QDialog):
    def __init__(
        self,
        text: str,
        parent=None,
    ) -> None:
        super().__init__(parent)

        self.setWindowTitle(
            "Blueprint и промпты"
        )

        self.resize(
            920,
            760,
        )

        layout = QVBoxLayout(self)

        editor = QPlainTextEdit(self)
        editor.setReadOnly(True)
        editor.setPlainText(
            str(text or "")
        )

        layout.addWidget(
            editor,
            1,
        )

        close_button = QPushButton(
            "Закрыть",
            self,
        )

        close_button.clicked.connect(
            self.accept
        )

        layout.addWidget(
            close_button,
        )


class BindingsDialog(QDialog):
    def __init__(
        self,
        profile_name: str,
        bindings: dict,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Привязки workflow — {profile_name}")
        self.resize(720, 620)

        layout = QVBoxLayout(self)
        note = QLabel(
            "Обычно ничего менять не нужно. Здесь указано, в какие "
            "node/input Юмико подставляет промпт и параметры."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        self.editor = QPlainTextEdit()
        self.editor.setPlainText(
            json.dumps(bindings, ensure_ascii=False, indent=2)
        )
        layout.addWidget(self.editor, 1)

        buttons = QHBoxLayout()
        cancel = QPushButton("Отмена")
        save = QPushButton("Сохранить")
        save.setObjectName("PrimaryButton")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def bindings(self) -> dict:
        value = json.loads(self.editor.toPlainText())
        if not isinstance(value, dict):
            raise ValueError("Корень привязок должен быть JSON-объектом.")
        return value


class MediaStudioPage(BasePage):
    generation_completed = Signal(str, str, object, object)
    generation_progressed = Signal(str, object)
    generation_failed = Signal(str, object)
    preview_completed = Signal(str, object)

    def __init__(
        self,
        config: AppConfig,
        profile_store: MediaProfileStore,
        service: MediaGenerationService,
    ) -> None:
        super().__init__(
            "Фото",
            (
                "Генерация через существующий ComfyUI. Импортируй API workflow, "
                "напиши запрос и Юмико подставит параметры."
            ),
        )
        self.config = config
        self.profile_store = profile_store
        self.service = service
        self.memory_store = MemoryStore()
        self.project_id_provider: Callable[[], int | None] | None = None
        self.thread_pool = QThreadPool.globalInstance()
        self.cancel_event = Event()
        self.prepared: PreparedPrompt | None = None
        self.busy = False
        self.last_results: list[GeneratedMedia] = []
        self.external_prompt = ""
        self._active_workers: set[object] = set()
        self._auto_start_after_prepare = False
        self.media_context_bundle: dict = {}
        self._resolution_controls_updating = False
        self._preview_path = ""

        top = QHBoxLayout()
        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Изображение", "image")

        self.profile_combo = QComboBox()
        self.import_button = QPushButton("Импорт API workflow")
        self.bindings_button = QPushButton("Привязки")
        self.delete_profile_button = QPushButton("Удалить профиль")
        self.comfy_url = QLineEdit(
            str(config.get("comfyui_url", "http://127.0.0.1:8188"))
        )
        self.comfy_url.setMinimumWidth(230)
        self.check_button = QPushButton("Проверить ComfyUI")

        top.addWidget(QLabel("Режим"))
        top.addWidget(self.kind_combo)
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
        editor_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )
        editor_scroll.setFrameShape(QFrame.NoFrame)

        editor = QFrame()
        editor.setObjectName("WorkspaceEditor")
        editor.setMinimumWidth(560)
        editor.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Preferred,
        )
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(16, 16, 16, 16)
        editor_layout.setSpacing(10)
        editor_scroll.setWidget(editor)

        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText(
            "Напиши по-русски, что нужно создать…"
        )
        self.prompt_edit.setMinimumHeight(120)
        self.prompt_edit.setMaximumHeight(180)
        self.prompt_edit.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Preferred,
        )

        self.negative_edit = QPlainTextEdit()
        self.negative_edit.setPlaceholderText(
            "Негативный промпт — необязательно"
        )
        self.negative_edit.setMinimumHeight(64)
        self.negative_edit.setMaximumHeight(84)
        self.negative_edit.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Fixed,
        )

        self.style_edit = QLineEdit()
        self.style_edit.setPlaceholderText(
            "Стиль/фокус: фотореализм, кино, аниме, рекламная съёмка…"
        )
        self.style_edit.setMinimumHeight(40)

        editor_layout.addWidget(QLabel("Промпт"))
        editor_layout.addWidget(self.prompt_edit)
        editor_layout.addWidget(QLabel("Негативный промпт"))
        editor_layout.addWidget(self.negative_edit)
        editor_layout.addWidget(QLabel("Стиль или фокус"))
        editor_layout.addWidget(self.style_edit)

        self.reference_manager = ReferenceManagerWidget(
            config,
            self.current_profile,
            self,
        )
        editor_layout.addWidget(
            self.reference_manager
        )

        # YUMIKO_REFERENCE_USAGE_V1 START
        # YUMIKO_REFERENCE_USAGE_V1 START
        self.reference_usage_combo = QComboBox()
        self.reference_usage_combo.setMinimumHeight(40)
        self.reference_usage_combo.addItem(
            "Auto: no ref = T2I / ref = I2I",
            "auto",
        )
        self.reference_usage_combo.addItem(
            "Do not use reference",
            "off",
        )
        self.reference_usage_combo.addItem(
            "Image-to-image source",
            "i2i",
        )
        self.reference_usage_combo.addItem(
            "Style reference if supported",
            "style",
        )
        self.reference_usage_combo.addItem(
            "Style + image-to-image",
            "both",
        )
        saved_reference_usage = str(
            config.get("media_reference_usage", "auto") or "auto"
        )
        reference_usage_index = self.reference_usage_combo.findData(
            saved_reference_usage
        )
        self.reference_usage_combo.setCurrentIndex(
            reference_usage_index
            if reference_usage_index >= 0
            else 0
        )
        editor_layout.addWidget(
            QLabel("Reference usage")
        )
        editor_layout.addWidget(
            self.reference_usage_combo
        )
        # YUMIKO_REFERENCE_USAGE_V1 END

        parameters = QFrame()
        parameters.setObjectName("MediaParameters")
        parameters_layout = QGridLayout(parameters)
        parameters_layout.setContentsMargins(12, 12, 12, 12)
        parameters_layout.setHorizontalSpacing(12)
        parameters_layout.setVerticalSpacing(7)
        for column in range(4):
            parameters_layout.setColumnStretch(column, 1)

        self.variants = QSpinBox()
        self.variants.setRange(1, 20)
        self.variants.setValue(
            int(config.get("media_default_variants", 1))
        )

        self.width = QSpinBox()
        self.width.setRange(64, 4096)
        self.width.setSingleStep(64)
        self.width.setValue(
            int(config.get("media_default_width", 1024))
        )

        self.height = QSpinBox()
        self.height.setRange(64, 4096)
        self.height.setSingleStep(64)
        self.height.setValue(
            int(config.get("media_default_height", 1024))
        )

        self.steps = QSpinBox()
        self.steps.setRange(1, 200)
        self.steps.setValue(
            int(config.get("media_default_steps", 25))
        )

        self.seed = QSpinBox()
        self.seed.setRange(-1, 2147483647)
        self.seed.setValue(-1)
        self.seed.setSpecialValueText("Случайный")

        self.frames = QSpinBox()
        self.frames.setRange(1, 2000)
        self.frames.setValue(
            int(config.get("media_default_frames", 81))
        )

        self.fps = QSpinBox()
        self.fps.setRange(1, 120)
        self.fps.setValue(
            int(config.get("media_default_fps", 16))
        )

        self.aspect_ratio_combo = QComboBox()
        self.size_preset_combo = QComboBox()

        for combo in (
            self.aspect_ratio_combo,
            self.size_preset_combo,
        ):
            combo.setObjectName("MediaParameterCombo")
            combo.setMinimumHeight(40)
            combo.setMinimumWidth(160)
            combo.setSizePolicy(
                QSizePolicy.Expanding,
                QSizePolicy.Fixed,
            )

        self.aspect_ratio_combo.addItem("Свободно", "")
        for label, value in (
            ("1:1", "1:1"),
            ("9:16", "9:16"),
            ("16:9", "16:9"),
            ("4:5", "4:5"),
            ("5:4", "5:4"),
            ("3:4", "3:4"),
            ("4:3", "4:3"),
            ("2:3", "2:3"),
            ("3:2", "3:2"),
            ("21:9", "21:9"),
        ):
            self.aspect_ratio_combo.addItem(label, value)

        self.size_preset_combo.addItem("Пользовательский", "")
        for label, value in (
            ("512 × 512", "512x512"),
            ("768 × 768", "768x768"),
            ("1024 × 1024 (1K)", "1024x1024"),
            ("1280 × 720 (720p)", "1280x720"),
            ("1920 × 1080 (1080p)", "1920x1080"),
            ("2048 × 2048 (2K square)", "2048x2048"),
            ("2560 × 1440 (2K)", "2560x1440"),
            ("720 × 1280 (vertical)", "720x1280"),
            ("1080 × 1920 (vertical)", "1080x1920"),
        ):
            self.size_preset_combo.addItem(label, value)

        saved_ratio = str(
            config.get("media_default_aspect_ratio", "")
        )
        saved_size = str(
            config.get("media_default_size_preset", "")
        )

        ratio_index = self.aspect_ratio_combo.findData(saved_ratio)
        if ratio_index >= 0:
            self.aspect_ratio_combo.setCurrentIndex(ratio_index)

        size_index = self.size_preset_combo.findData(saved_size)
        if size_index >= 0:
            self.size_preset_combo.setCurrentIndex(size_index)

        self.parameter_widgets = (
            self.variants,
            self.width,
            self.height,
            self.steps,
            self.seed,
            self.frames,
            self.fps,
        )
        for spin in self.parameter_widgets:
            spin.setObjectName("MediaParameterSpin")
            spin.setMinimumHeight(40)
            spin.setMinimumWidth(112)
            spin.setSizePolicy(
                QSizePolicy.Expanding,
                QSizePolicy.Fixed,
            )
            spin.setAlignment(Qt.AlignCenter)

        self.variants_label = QLabel("Вариантов")
        self.width_label = QLabel("Ширина")
        self.height_label = QLabel("Высота")
        self.steps_label = QLabel("Шаги")
        self.seed_label = QLabel("Seed")
        self.frames_label = QLabel("Кадры")
        self.fps_label = QLabel("FPS")
        self.aspect_ratio_label = QLabel("Соотношение")
        self.size_preset_label = QLabel("Готовый размер")

        self.parameter_labels = (
            self.variants_label,
            self.width_label,
            self.height_label,
            self.steps_label,
            self.seed_label,
            self.frames_label,
            self.fps_label,
            self.aspect_ratio_label,
            self.size_preset_label,
        )
        for label in self.parameter_labels:
            label.setObjectName("MediaParameterLabel")
            label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        parameters_layout.addWidget(self.variants_label, 0, 0)
        parameters_layout.addWidget(self.aspect_ratio_label, 0, 1)
        parameters_layout.addWidget(self.size_preset_label, 0, 2)
        parameters_layout.addWidget(self.steps_label, 0, 3)
        parameters_layout.addWidget(self.variants, 1, 0)
        parameters_layout.addWidget(self.aspect_ratio_combo, 1, 1)
        parameters_layout.addWidget(self.size_preset_combo, 1, 2)
        parameters_layout.addWidget(self.steps, 1, 3)

        parameters_layout.addWidget(self.seed_label, 2, 0)
        parameters_layout.addWidget(self.seed, 3, 0)

        self.width_label.hide()
        self.width.hide()
        self.height_label.hide()
        self.height.hide()
        self.frames_label.hide()
        self.frames.hide()
        self.fps_label.hide()
        self.fps.hide()

        self.video_parameter_widgets = (
            self.frames_label,
            self.frames,
            self.fps_label,
            self.fps,
        )

        editor_layout.addWidget(parameters)

        self.enhance = QCheckBox(
            "Юмико улучшает и переводит промпт для модели"
        )
        self.enhance.setChecked(
            bool(config.get("media_enhance_prompt", True))
        )
        self.show_first = QCheckBox(
            "Сначала показать улучшенный промпт"
        )
        self.show_first.setChecked(
            bool(config.get("media_show_prompt_first", True))
        )
        self.unload_vram = QCheckBox(
            "Перед генерацией выгружать Ollama-модели из VRAM"
        )
        self.unload_vram.setChecked(
            bool(
                config.get(
                    "media_unload_ollama_before_generation",
                    True,
                )
            )
        )
        self.unload_vram.setToolTip(
            "Проверяет локальные Ollama на портах 11434–11438, "
            "выгружает только активные модели и не останавливает серверы."
        )
        self.auto_analyze_generated = QCheckBox(
            "После генерации анализировать изображение и реагировать в чате"
        )
        self.auto_analyze_generated.setChecked(
            bool(
                config.get(
                    "media_auto_analyze_generated_images",
                    True,
                )
            )
        )
        self.auto_analyze_generated.setToolTip(
            "После появления картинки в чате Юмико освободит VRAM ComfyUI, "
            "посмотрит результат своей vision-моделью и напишет реакцию."
        )
        self.use_brain = QCheckBox(
            "Подключать Brain Юмико при улучшении промпта"
        )
        self.use_brain.setChecked(
            bool(config.get("media_use_brain_context", True))
        )
        self.use_brain.setToolTip(
            "Подтягивает релевантные знания из Brain: аниме-промпты, "
            "композицию, анатомию, consistency, negative prompt и т.д."
        )
        editor_layout.addWidget(self.enhance)
        editor_layout.addWidget(self.show_first)
        editor_layout.addWidget(self.unload_vram)
        editor_layout.addWidget(self.auto_analyze_generated)
        editor_layout.addWidget(self.use_brain)
        self.use_prompt_memory = QCheckBox(
            "Подключать Memory 2.0 при улучшении промпта"
        )
        self.use_prompt_memory.setChecked(
            bool(
                config.get(
                    "media_use_prompt_memory",
                    True,
                )
            )
        )
        self.use_prompt_memory.setToolTip(
            "Использует только активные записи "
            "GLOBAL и PROMPTS. SOCIAL и PROJECTS "
            "сюда не передаются."
        )
        editor_layout.addWidget(
            self.use_prompt_memory
        )

        self.context_label = QLabel()
        self.context_label.setObjectName("WorkspaceStat")
        self.context_label.setWordWrap(True)
        self.context_label.hide()
        editor_layout.addWidget(self.context_label)

        self.brain_label = QLabel()
        self.brain_label.setObjectName("WorkspaceStat")
        self.brain_label.setWordWrap(True)
        self.brain_label.hide()
        editor_layout.addWidget(self.brain_label)

        buttons = QHBoxLayout()
        self.prepare_button = QPushButton("Подготовить промпт")
        self.generate_button = QPushButton("Сгенерировать")
        self.generate_button.setObjectName("PrimaryButton")
        self.stop_button = QPushButton("Остановить")
        self.stop_button.setEnabled(False)

        buttons.addWidget(self.prepare_button)
        buttons.addWidget(self.generate_button)
        buttons.addWidget(self.stop_button)
        editor_layout.addLayout(buttons)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Готово")
        editor_layout.addWidget(
            self.progress_bar
        )

        self.status = QLabel("Готово к работе.")
        self.status.setWordWrap(True)
        self.status.setObjectName("WorkspaceStat")
        editor_layout.addWidget(self.status)

        results = QWidget()
        results_layout = QVBoxLayout(results)
        results_layout.setContentsMargins(0, 0, 0, 0)

        self.preview = ClickableImageLabel("Результат появится здесь")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(300)
        self.preview.setObjectName("Card")
        self.preview.setWordWrap(True)
        self.preview.setToolTip("Кликни для увеличенного просмотра")
        results_layout.addWidget(self.preview, 1)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Вариант", "Тип", "Seed", "Файл"]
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
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        results_layout.addWidget(self.table)

        result_buttons = QHBoxLayout()
        self.open_button = QPushButton("Открыть файл")
        self.folder_button = QPushButton("Открыть папку результатов")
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

        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        self.profile_combo.currentIndexChanged.connect(
            self._profile_changed
        )
        self.reference_usage_combo.currentIndexChanged.connect(
            lambda _index: self._prompt_changed()
        )
        self.reference_manager.reference_changed.connect(
            lambda _path: self._prompt_changed()
        )
        self.prompt_edit.textChanged.connect(self._prompt_changed)
        # YUMIKO_RAW_DIRECT_GENERATE_V4: every text/control edit invalidates prepared prompt.
        self.negative_edit.textChanged.connect(self._prompt_changed)
        self.style_edit.textChanged.connect(lambda _text: self._prompt_changed())
        self.enhance.stateChanged.connect(lambda _state: self._prompt_changed())
        self.show_first.stateChanged.connect(lambda _state: self._prompt_changed())
        self.use_brain.stateChanged.connect(lambda _state: self._prompt_changed())
        self.use_prompt_memory.stateChanged.connect(lambda _state: self._prompt_changed())
        self.width.valueChanged.connect(self._resolution_inputs_changed)
        self.height.valueChanged.connect(self._resolution_inputs_changed)
        self.aspect_ratio_combo.currentIndexChanged.connect(
            self._aspect_ratio_changed
        )
        self.size_preset_combo.currentIndexChanged.connect(
            self._size_preset_changed
        )
        self.import_button.clicked.connect(self.import_workflow)
        self.bindings_button.clicked.connect(self.edit_bindings)
        self.delete_profile_button.clicked.connect(self.delete_profile)
        self.check_button.clicked.connect(self.check_comfy)
        self.prepare_button.clicked.connect(self.prepare_prompt)
        self.generate_button.clicked.connect(self.generate)
        self.stop_button.clicked.connect(self.stop)
        self.table.itemSelectionChanged.connect(self.show_selected)
        self.preview.clicked.connect(self.open_preview_dialog)
        self.open_button.clicked.connect(self.open_selected)
        self.folder_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(MEDIA_OUTPUT_DIR))
            )
        )

        self._kind_changed()
        self.refresh_profiles()
        self._sync_resolution_controls()

    @staticmethod
    def _round_media_dimension(value: float) -> int:
        rounded = int(round(float(value) / 64.0) * 64.0)
        return max(64, min(4096, rounded))

    @staticmethod
    def _parse_ratio_token(value: object) -> tuple[int, int] | None:
        text = str(value or "").strip()
        if not text or ":" not in text:
            return None
        left, right = text.split(":", 1)
        try:
            width = int(left)
            height = int(right)
        except ValueError:
            return None
        if width <= 0 or height <= 0:
            return None
        return width, height

    @staticmethod
    def _parse_size_token(value: object) -> tuple[int, int] | None:
        text = str(value or "").strip().lower().replace(" ", "")
        if not text or "x" not in text:
            return None
        left, right = text.split("x", 1)
        try:
            width = int(left)
            height = int(right)
        except ValueError:
            return None
        if width <= 0 or height <= 0:
            return None
        return width, height

    def _set_resolution_values(self, width: int, height: int) -> None:
        self._resolution_controls_updating = True
        try:
            self.width.setValue(self._round_media_dimension(width))
            self.height.setValue(self._round_media_dimension(height))
        finally:
            self._resolution_controls_updating = False

    def _resolution_inputs_changed(self) -> None:
        if self._resolution_controls_updating:
            return
        self._sync_resolution_controls()

    def _size_preset_changed(self) -> None:
        if self._resolution_controls_updating:
            return
        size = self._parse_size_token(
            self.size_preset_combo.currentData()
        )
        if size is None:
            return
        width, height = size
        self._set_resolution_values(width, height)
        self._sync_resolution_controls()

    def _aspect_ratio_changed(self) -> None:
        if self._resolution_controls_updating:
            return
        ratio = self._parse_ratio_token(
            self.aspect_ratio_combo.currentData()
        )
        if ratio is None:
            return

        ratio_width, ratio_height = ratio
        current_width = max(64, self.width.value())
        current_height = max(64, self.height.value())
        long_side = max(current_width, current_height)

        if ratio_width >= ratio_height:
            new_width = self._round_media_dimension(long_side)
            new_height = self._round_media_dimension(
                long_side * ratio_height / ratio_width
            )
        else:
            new_height = self._round_media_dimension(long_side)
            new_width = self._round_media_dimension(
                long_side * ratio_width / ratio_height
            )

        self._set_resolution_values(new_width, new_height)
        self._sync_resolution_controls()

    def _sync_resolution_controls(self) -> None:
        width = max(64, self.width.value())
        height = max(64, self.height.value())
        current_ratio = width / max(1, height)
        size_token = f"{width}x{height}"

        self._resolution_controls_updating = True
        try:
            size_index = self.size_preset_combo.findData(size_token)
            self.size_preset_combo.setCurrentIndex(
                size_index if size_index >= 0 else 0
            )

            matched_ratio_index = 0
            for index in range(1, self.aspect_ratio_combo.count()):
                ratio = self._parse_ratio_token(
                    self.aspect_ratio_combo.itemData(index)
                )
                if ratio is None:
                    continue
                ratio_width, ratio_height = ratio
                preset_ratio = ratio_width / ratio_height
                if abs(current_ratio - preset_ratio) <= 0.03:
                    matched_ratio_index = index
                    break

            self.aspect_ratio_combo.setCurrentIndex(matched_ratio_index)
        finally:
            self._resolution_controls_updating = False

    def refresh_profiles(self) -> None:
        kind = str(self.kind_combo.currentData())
        saved_key = (
            "media_image_profile_id"
            if kind == "image"
            else "media_video_profile_id"
        )
        selected_id = str(self.config.get(saved_key, ""))
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem("Выбери workflow…", "")
        for profile in self.profile_store.list(kind):
            self.profile_combo.addItem(profile.name, profile.id)
        index = self.profile_combo.findData(selected_id)
        self.profile_combo.setCurrentIndex(index if index >= 0 else 0)
        self.profile_combo.blockSignals(False)

    def _kind_changed(self) -> None:
        is_video = self.kind_combo.currentData() == "video"
        for widget in self.video_parameter_widgets:
            widget.setVisible(is_video)
            widget.setEnabled(is_video)

        if is_video and self.width.value() == 1024:
            self.width.setValue(576)
            self.height.setValue(1024)

        self._sync_resolution_controls()
        self.prepared = None
        self.refresh_profiles()

    def _profile_changed(self) -> None:
        kind = str(self.kind_combo.currentData())
        key = (
            "media_image_profile_id"
            if kind == "image"
            else "media_video_profile_id"
        )
        self.config.set(key, str(self.profile_combo.currentData() or ""))
        self.config.save()
        # YUMIKO_RAW_DIRECT_GENERATE_V4: profile change can change workflow prompt routing.
        self.prepared = None
        self.reference_manager.refresh_binding_status()

    def _prompt_changed(self) -> None:
        self.prepared = None

    def import_workflow(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Импорт API workflow ComfyUI",
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        kind = str(self.kind_combo.currentData())
        try:
            profile = self.profile_store.import_workflow(
                Path(path),
                Path(path).stem,
                kind,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Workflow", str(exc))
            return
        self.refresh_profiles()
        index = self.profile_combo.findData(profile.id)
        if index >= 0:
            self.profile_combo.setCurrentIndex(index)
        detected = sum(
            len(values) for values in profile.bindings.values()
        )
        QMessageBox.information(
            self,
            "Workflow импортирован",
            (
                f"Профиль: {profile.name}\n"
                f"Автоматически найдено привязок: {detected}\n\n"
                "Проверь кнопку «Привязки», особенно positive/negative prompt."
            ),
        )

    def current_profile(self):
        profile_id = str(self.profile_combo.currentData() or "")
        return self.profile_store.get(profile_id) if profile_id else None

    def edit_bindings(self) -> None:
        profile = self.current_profile()
        if profile is None:
            QMessageBox.information(
                self,
                "Привязки",
                "Сначала выбери workflow.",
            )
            return
        dialog = BindingsDialog(
            profile.name,
            profile.bindings,
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self.profile_store.update_bindings(
                profile.id,
                dialog.bindings(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "Привязки", str(exc))
            return
        QMessageBox.information(
            self,
            "Привязки",
            "Привязки сохранены.",
        )

    def delete_profile(self) -> None:
        profile = self.current_profile()
        if profile is None:
            return
        answer = QMessageBox.question(
            self,
            "Удалить workflow",
            f"Удалить профиль «{profile.name}»?",
        )
        if answer != QMessageBox.Yes:
            return
        self.profile_store.delete(profile.id)
        self.refresh_profiles()

    def save_settings(self) -> None:
        self.config.set("comfyui_url", self.comfy_url.text().strip())
        self.config.set(
            "media_enhance_prompt",
            self.enhance.isChecked(),
        )
        self.config.set(
            "media_show_prompt_first",
            self.show_first.isChecked(),
        )
        self.config.set(
            "media_unload_ollama_before_generation",
            self.unload_vram.isChecked(),
        )
        self.config.set(
            "media_auto_analyze_generated_images",
            self.auto_analyze_generated.isChecked(),
        )
        self.config.set(
            "media_use_brain_context",
            self.use_brain.isChecked(),
        )
        self.config.set(
            "media_use_prompt_memory",
            self.use_prompt_memory.isChecked(),
        )
        self.config.set(
            "media_default_variants",
            self.variants.value(),
        )
        self.config.set("media_default_width", self.width.value())
        self.config.set("media_default_height", self.height.value())
        self.config.set(
            "media_default_aspect_ratio",
            str(self.aspect_ratio_combo.currentData() or ""),
        )
        self.config.set(
            "media_default_size_preset",
            str(self.size_preset_combo.currentData() or ""),
        )
        self.config.set("media_default_steps", self.steps.value())
        self.config.set("media_default_frames", self.frames.value())
        self.config.set("media_default_fps", self.fps.value())
        self.config.set(
            "media_reference_usage",
            str(self.reference_usage_combo.currentData() or "auto"),
        )
        self.config.save()
        self.service.refresh_clients()

    def check_comfy(self) -> None:
        self.save_settings()
        self.status.setText("Проверяю ComfyUI…")
        worker = SimpleWorker(self.service.comfy.health)
        worker.signals.result.connect(
            lambda _value: self.status.setText(
                "ComfyUI подключён и отвечает."
            )
        )
        worker.signals.error.connect(
            lambda error: self.status.setText(error)
        )
        self.thread_pool.start(worker)

    def prepare_prompt(self) -> None:
        if self.busy:
            return

        prompt = self.prompt_edit.toPlainText().strip()

        if not prompt:
            QMessageBox.information(
                self,
                "Prompt",
                "Write prompt first.",
            )
            return

        self.save_settings()

        # YUMIKO_RAW_DIRECT_GENERATE_V4 START
        raw_direct_mode = (
            not self.enhance.isChecked()
            or bool(self.config.get("media_raw_prompt_mode", False))
        )

        if raw_direct_mode:
            self.prepared = PreparedPrompt(
                original=prompt,
                positive=prompt,
                negative=self.negative_edit.toPlainText().strip(),
                kind=str(self.kind_combo.currentData()),
                brain_context="",
                brain_titles=(),
            )
            self.status.setText(
                "Raw prompt ready. It will be sent to ComfyUI without enhancement."
            )
            return
        # YUMIKO_RAW_DIRECT_GENERATE_V4 END

        self.cancel_event = Event()
        self._set_busy(True)
        self.status.setText("Yumiko is preparing prompt...")
        worker = SimpleWorker(
            self._prepare_operation,
            prompt,
        )
        worker.signals.result.connect(self._prepared)
        worker.signals.error.connect(self._error)
        self._start_operation_worker(worker)

    def set_project_id_provider(
        self,
        provider: Callable[
            [],
            int | None,
        ],
    ) -> None:
        self.project_id_provider = provider

    def _prepare_operation(
        self,
        prompt: str,
    ) -> PreparedPrompt:
        exact_prompt = str(
            prompt or ""
        ).strip()

        if not exact_prompt:
            raise ValueError(
                "Промпт не может быть пустым."
            )

        project_id: int | None = None

        if self.project_id_provider is not None:
            resolved_project_id = (
                self.project_id_provider()
            )

            if resolved_project_id is not None:
                project_id = int(
                    resolved_project_id
                )

        memory_namespaces = [
            NAMESPACE_GLOBAL,
            NAMESPACE_PROMPTS,
        ]

        if project_id is not None:
            memory_namespaces.append(
                NAMESPACE_PROJECTS
            )

        prompt_memory_context = ""

        if self.use_prompt_memory.isChecked():
            prompt_memory_context = (
                self.memory_store.as_context(
                    query=exact_prompt,
                    limit=8,
                    namespaces=tuple(
                        memory_namespaces
                    ),
                    project_id=project_id,
                ).strip()
            )

        context_bundle = dict(
            self.media_context_bundle
        )

        if prompt_memory_context:
            context_bundle[
                "prompt_memory_context"
            ] = prompt_memory_context

            context_bundle[
                "memory_namespaces"
            ] = list(
                memory_namespaces
            )

            context_bundle[
                "memory_project_id"
            ] = project_id

        return self.service.prepare_prompt(
            exact_prompt,
            str(
                self.kind_combo.currentData()
            ),
            negative=(
                self.negative_edit
                .toPlainText()
                .strip()
            ),
            style_hint=prompt_memory_context,
            cancel_event=self.cancel_event,
            context_bundle=context_bundle,
        )


    def _prepared(self, value: object) -> None:
        self._set_busy(False)
        if not isinstance(value, PreparedPrompt):
            return
        self.prepared = value
        self.prompt_edit.blockSignals(True)
        self.prompt_edit.setPlainText(value.positive)
        self.prompt_edit.blockSignals(False)

        self.negative_edit.blockSignals(True)
        self.negative_edit.setPlainText(
            value.negative
        )
        self.negative_edit.blockSignals(False)

        # YUMIKO_BLUEPRINT_B2_PREVIEW
        if value.preview_only:
            self._auto_start_after_prepare = False
            self._update_brain_status(value)
            self.status.setText(
                "Blueprint и промпты готовы. "
                "ComfyUI не запускался."
            )

            self.preview_completed.emit(
                "Blueprint и промпты готовы.",
                dict(
                    self.media_context_bundle
                ),
            )

            # YUMIKO_MANUAL_GENERATE_AFTER_PREVIEW_V1
            # Preview-команда одноразовая. После показа
            # готовые positive/negative остаются в полях,
            # а ручная кнопка запускает обычную генерацию.
            for preview_key in (
                "blueprint_preview_command",
                "blueprint_preview_topic",
                "blueprint_preview_request",
                "blueprint_preview_dialogue",
            ):
                self.media_context_bundle.pop(
                    preview_key,
                    None,
                )

            self.external_prompt = ""
            self._auto_start_after_prepare = False

            BlueprintPreviewDialog(
                value.blueprint_preview,
                self,
            ).exec()

            return

        if self._auto_start_after_prepare:
            self.status.setText(
                "Промпт подготовлен. Автоматически запускаю генерацию…"
            )
            self._auto_start_after_prepare = False
            QTimer.singleShot(150, self.generate)
            return

        self._update_brain_status(value)
        self.status.setText(
            "Промпт подготовлен. Проверь его и нажми «Сгенерировать»."
        )

    def _update_brain_status(
        self,
        prepared: PreparedPrompt,
    ) -> None:
        if not self.use_brain.isChecked():
            self.brain_label.clear()
            self.brain_label.hide()
            return

        if prepared.brain_titles:
            joined = ", ".join(prepared.brain_titles[:4])
            extra = ""
            if len(prepared.brain_titles) > 4:
                extra = f" + ещё {len(prepared.brain_titles) - 4}"
            self.brain_label.setText(
                "Brain подключён. Использованы записи: "
                + joined
                + extra
            )
            self.brain_label.show()
            return

        self.brain_label.setText(
            "Brain включён, но релевантные записи для этого запроса не найдены."
        )
        self.brain_label.show()

    # YUMIKO_REFERENCE_USAGE_V1 START
    def _resolve_reference_generation_profile(
        self,
        profile,
        reference_path: str,
    ):
        usage = str(
            self.reference_usage_combo.currentData()
            if hasattr(self, "reference_usage_combo")
            else self.config.get("media_reference_usage", "auto")
        ).strip() or "auto"

        if usage not in {"auto", "off", "i2i", "style", "both"}:
            usage = "auto"

        clean_reference = str(reference_path or "").strip()

        if usage == "off":
            return profile, ""

        if not clean_reference:
            if usage in {"i2i", "both"}:
                QMessageBox.information(
                    self,
                    "Reference",
                    "??? Image-to-image ?????? ???????? ? Reference Manager.",
                )
                return None, ""
            return profile, ""

        if str(self.kind_combo.currentData()) != "image":
            return profile, clean_reference

        if usage in {"auto", "i2i", "both"}:
            i2i_profile_id = str(
                self.config.get("media_image_i2i_profile_id", "")
                or ""
            ).strip()
            i2i_profile = (
                self.profile_store.get(i2i_profile_id)
                if i2i_profile_id
                else None
            )

            if i2i_profile is None:
                QMessageBox.warning(
                    self,
                    "Image-to-image",
                    "I2I workflow profile ?? ??????. "
                    "???? ?????? ??????? Yumiko Animagine XL Image-to-Image API.",
                )
                return None, ""

            self.status.setText(
                "Reference Manager: ?????? I2I workflow, "
                "???????? ???? ??? source image."
            )
            return i2i_profile, clean_reference

        if usage == "style":
            if profile is not None and profile.bindings.get("reference_image", []):
                self.status.setText(
                    "Reference Manager: style/reference ????????? "
                    "? ??????? workflow."
                )
                return profile, clean_reference

            self.status.setText(
                "Style ref ??????, ?? ??????? workflow ?? ????? "
                "reference_image. ????????? ???? ??? ????."
            )
            return profile, ""

        return profile, clean_reference
    # YUMIKO_REFERENCE_USAGE_V1 END

    def generate(self) -> None:
        # YUMIKO_RAW_DIRECT_GENERATE_V4 START
        raw_direct_mode = (
            not self.enhance.isChecked()
            or bool(self.config.get("media_raw_prompt_mode", False))
        )
        # YUMIKO_RAW_DIRECT_GENERATE_V4 END

        # YUMIKO_BLUEPRINT_B2_UI_GUARD
        if (
            not raw_direct_mode
            and self.prepared is not None
            and self.prepared.preview_only
        ):
            self._auto_start_after_prepare = False
            self.status.setText(
                "Preview mode: ComfyUI was not started."
            )

            BlueprintPreviewDialog(
                self.prepared.blueprint_preview,
                self,
            ).exec()

            return

        if self.busy:
            return

        profile = self.current_profile()

        if profile is None:
            QMessageBox.information(
                self,
                "Workflow",
                (
                    "Import a ComfyUI API workflow and select it. "
                    "Use JSON saved with Save (API Format)."
                ),
            )
            return

        profile, effective_reference_path = (
            self._resolve_reference_generation_profile(
                profile,
                self.reference_manager.selected_path(),
            )
        )

        if profile is None:
            return

        prompt = self.prompt_edit.toPlainText().strip()

        if not prompt:
            return

        if (
            not raw_direct_mode
            and self.show_first.isChecked()
            and self.enhance.isChecked()
            and self.prepared is None
        ):
            self.prepare_prompt()
            return

        if raw_direct_mode:
            self.prepared = PreparedPrompt(
                original=prompt,
                positive=prompt,
                negative=self.negative_edit.toPlainText().strip(),
                kind=str(self.kind_combo.currentData()),
                brain_context="",
                brain_titles=(),
            )
        elif self.prepared is None:
            self.prepared = PreparedPrompt(
                original=prompt,
                positive=prompt,
                negative=self.negative_edit.toPlainText().strip(),
                kind=str(self.kind_combo.currentData()),
                brain_context="",
                brain_titles=(),
            )

        self.save_settings()
        self.cancel_event = Event()
        self._set_busy(True)
        self.table.setRowCount(0)
        self._preview_path = ""
        self.preview.setPixmap(QPixmap())
        self.preview.setText("Generating...")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Starting...")
        self._on_generation_progress(
            {
                "message": "Starting generation through ComfyUI...",
                "percent": 0,
            }
        )
        worker = MediaWorker(
            self.service.generate,
            profile.id,
            self.prepared,
            self.variants.value(),
            self.width.value(),
            self.height.value(),
            self.steps.value(),
            self.seed.value(),
            self.frames.value(),
            self.fps.value(),
            reference_path=effective_reference_path,
            cancel_event=self.cancel_event,
        )
        worker.signals.progress.connect(self._on_generation_progress)
        worker.signals.result.connect(self._generated)
        worker.signals.error.connect(self._error)
        self._start_operation_worker(worker)

    def _on_generation_progress(
        self,
        payload: object,
    ) -> None:
        percent: int | None = None

        if isinstance(payload, dict):
            clean = str(
                payload.get(
                    "message",
                    "",
                )
            ).strip()

            try:
                if "percent" in payload:
                    percent = int(
                        payload["percent"]
                    )
            except (
                TypeError,
                ValueError,
            ):
                percent = None
        else:
            clean = str(
                payload
            ).strip()

        if not clean:
            clean = (
                "ComfyUI is rendering..."
            )

        self.status.setText(clean)

        if (
            percent is None
            or percent < 0
        ):
            self.progress_bar.setRange(
                0,
                0,
            )
            self.progress_bar.setFormat(
                "ComfyUI is rendering..."
            )
        else:
            safe_percent = max(
                0,
                min(
                    100,
                    percent,
                ),
            )

            self.progress_bar.setRange(
                0,
                100,
            )
            self.progress_bar.setValue(
                safe_percent
            )
            self.progress_bar.setFormat(
                f"{safe_percent}%"
            )

        self.generation_progressed.emit(
            clean,
            dict(
                self.media_context_bundle
            ),
        )

    def _generated(self, value: object) -> None:
        self._auto_start_after_prepare = False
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
            self.table.setItem(
                row,
                1,
                QTableWidgetItem(
                    "Видео"
                    if item.mime_type.startswith("video/")
                    else "Изображение"
                ),
            )
            self.table.setItem(row, 2, QTableWidgetItem(str(item.seed)))
            self.table.setItem(row, 3, QTableWidgetItem(item.path))
        if results:
            self.table.selectRow(0)
            self.generation_completed.emit(
                str(self.kind_combo.currentData()),
                self.prepared.positive if self.prepared else "",
                [item.path for item in results],
                dict(self.media_context_bundle),
            )
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.progress_bar.setFormat("Готово · 100%")
        final_message = f"Готово. Файлов: {len(results)}"
        self.status.setText(final_message)
        self.generation_progressed.emit(
            final_message,
            dict(self.media_context_bundle),
        )

    def _error(self, error: str) -> None:
        self._auto_start_after_prepare = False
        self._set_busy(False)
        self.status.setText(error)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Ошибка")
        self.preview.setText("Ошибка генерации")
        self.generation_failed.emit(error, dict(self.media_context_bundle))
        QMessageBox.warning(self, "Генерация", error)

    def stop(self) -> None:
        if not self.busy:
            return

        self.cancel_event.set()
        self.stop_button.setEnabled(False)
        self.status.setText("Останавливаю ComfyUI…")

        try:
            self.service.comfy.interrupt()
            self.service.cancel_queued()
        except (ConnectionError, OSError, RuntimeError):
            # ComfyUI can terminate/reset the HTTP connection while handling
            # /interrupt. The cancellation flag is already set, so this is
            # an expected stop condition and must not crash the whole app.
            self.status.setText(
                "Остановка запрошена. ComfyUI уже закрыл соединение."
            )

    def _start_operation_worker(self, worker: object) -> None:
        self._active_workers.add(worker)
        worker.signals.finished.connect(
            lambda active_worker=worker: self._operation_finished(
                active_worker
            )
        )
        self.thread_pool.start(worker)

    def _operation_finished(self, worker: object) -> None:
        self._active_workers.discard(worker)
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.prepare_button.setEnabled(not busy)
        self.generate_button.setEnabled(not busy)
        self.import_button.setEnabled(not busy)
        self.reference_manager.setEnabled(not busy)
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
            self._preview_path = ""
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Результат появится здесь")
            return
        self._preview_path = str(path)
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self.preview.setPixmap(QPixmap())
            self.preview.setText(
                f"🎬 {path.name}\n\nКликни превью или нажми «Открыть файл»."
            )
            return
        self.preview.setText("")
        self.preview.setPixmap(
            pixmap.scaled(
                700,
                500,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def open_preview_dialog(self) -> None:
        path = self.selected_path()
        if path is None and self._preview_path:
            path = Path(self._preview_path)
        if path is None or not path.is_file():
            return
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            return
        dialog = ImageViewerDialog(str(path), self)
        dialog.exec()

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
        index = self.kind_combo.findData(kind)
        if index >= 0:
            self.kind_combo.setCurrentIndex(index)

        self.media_context_bundle = (
            dict(context_bundle)
            if isinstance(context_bundle, dict)
            else {}
        )
        self.prompt_edit.setPlainText(prompt)
        self.prepared = None
        self.external_prompt = prompt

        # YUMIKO_PREVIEW_ROUTE_B3_3
        preview_requested = (
            self.media_context_bundle.get(
                "blueprint_preview_command"
            )
            is True
        )

        self._auto_start_after_prepare = True
        self._auto_start_after_prepare = (
            not preview_requested
        )

        summary = str(
            self.media_context_bundle.get("summary", "")
        ).strip()
        if summary:
            self.context_label.setText(
                "Использую контекст последних сообщений:\n" + summary
            )
            self.context_label.show()
        else:
            self.context_label.clear()
            self.context_label.hide()

        self.brain_label.clear()
        self.brain_label.hide()

        if preview_requested:
            initial_message = (
                "Собираю Blueprint "
                "и промпты для предпросмотра…"
            )

            self.status.setText(
                initial_message
            )

            self.generation_progressed.emit(
                initial_message,
                dict(
                    self.media_context_bundle
                ),
            )

            QTimer.singleShot(
                0,
                self.prepare_prompt,
            )

            return

        if self.current_profile() is None:
            self._auto_start_after_prepare = False
            missing_message = (
                "Контекст собран, но сначала импортируй и выбери workflow."
            )
            self.status.setText(missing_message)
            self.generation_failed.emit(
                missing_message,
                dict(self.media_context_bundle),
            )
            return

        initial_message = (
            "Контекст последних сообщений найден. "
            "Собираю обновлённый промпт и запускаю генерацию…"
        )
        self.status.setText(initial_message)
        self.generation_progressed.emit(
            initial_message,
            dict(self.media_context_bundle),
        )
        QTimer.singleShot(250, self.prepare_prompt)

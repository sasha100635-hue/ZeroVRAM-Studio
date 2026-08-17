from __future__ import annotations

from pathlib import Path
from datetime import datetime
import secrets
import re
from threading import Event
from typing import Any

from PySide6.QtCore import QRect, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from app.i18n import translate_text
from services.brain_store import BrainStore
from services.action_service import ActionService
from services.chat_store import ChatStore
from services.chat_memory_v1_context_service import ChatMemoryV1ContextService
from services.chat_memory_v1_decision_service import ChatMemoryV1DecisionService
from services.context_intelligence_service import ContextIntelligenceService
from services.dataset_store import DatasetStore
from services.document_store import DocumentStore
from services.generated_media_reaction_service import (
    AUTO_ANALYSIS_CANCELLED,
    EMPTY_VISION_RESPONSE,
    GeneratedMediaReactionService,
    NO_IMAGES_FOR_ANALYSIS,
    VISION_MODEL_NOT_SELECTED,
)
from services.image_attachment_store import (
    ImageAttachment,
    ImageAttachmentStore,
    normalize_image_paths,
)
from services.memory_store import MemoryStore
from services.media_command_parser import parse_media_command
from services.media_context_service import MediaContextService
from services.prompt_preview_command_service import resolve_prompt_preview_command
from services.ollama_client import CANCELLED_MESSAGE, OllamaClient
from services.persona_store import PersonaStore
from services.prompt_integrity_guard_service import PromptIntegrityGuardService
from services.project_store import ProjectStore
from services.project_brain_service import ProjectBrainService
from services.text_to_speech_service import (
    TextToSpeechService,
)
from services.voice_audio_service import (
    play_audio_to_device,
    resolve_output_device,
    stop_all_audio,
)
from services.yumiko_prompt_writer_service import YumikoPromptWriterService
from services.web_search_service import (
    SearchResult,
    WebSearchBundle,
    WebSearchService,
)
from ui.file_drop import normalize_dropped_paths
from ui.pages.base_page import BasePage
from ui.workers import FunctionWorker


_CYRILLIC_LETTER_RE = re.compile(r"[\u0400-\u04ff]")
_LATIN_LETTER_RE = re.compile(r"[A-Za-z]")


def _normalize_language_code(value: object) -> str:
    return "en" if str(value).strip().casefold().startswith("en") else "ru"


def _detect_message_language(text: object, fallback: object = "en") -> str:
    value = str(text or "")
    cyrillic_count = len(_CYRILLIC_LETTER_RE.findall(value))
    latin_count = len(_LATIN_LETTER_RE.findall(value))
    if latin_count > cyrillic_count:
        return "en"
    if cyrillic_count > latin_count:
        return "ru"
    return _normalize_language_code(fallback)


def _response_language_instruction(text: object, fallback: object = "en") -> str:
    language = _detect_message_language(text, fallback)
    if language == "en":
        return "Reply in English because the user's current message is in English."
    return "Reply in Russian because the user's current message is in Russian."


def _latest_meaningful_user_message(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if str(message.get("role", "")).strip().casefold() != "user":
            continue
        content = str(message.get("content", "")).strip()
        if content:
            return content
    return ""


def _generated_reaction_error_text(error: object, language: str) -> str:
    code = str(error or "").strip()
    messages = {
        VISION_MODEL_NOT_SELECTED: (
            "No Vision model is selected. Select one in Settings → Vision.",
            "Vision-модель не выбрана. Укажи её в Settings → Vision.",
        ),
        AUTO_ANALYSIS_CANCELLED: (
            "Automatic analysis was stopped.",
            "Автоанализ остановлен.",
        ),
        NO_IMAGES_FOR_ANALYSIS: (
            "No images were found for automatic analysis.",
            "Для автоанализа не найдено изображений.",
        ),
        EMPTY_VISION_RESPONSE: (
            "The Vision model returned an empty response.",
            "Vision-модель вернула пустую реакцию.",
        ),
    }
    pair = messages.get(code)
    if pair is None:
        return code
    return pair[0] if _normalize_language_code(language) == "en" else pair[1]


def _generated_media_status(kind: str, count: int, language: str) -> str:
    if _normalize_language_code(language) == "en":
        label = "image" if kind == "image" else "video"
        return f"Done: {label}. Files received: {count}."
    label = "изображение" if kind == "image" else "видео"
    return f"Готово: {label}. Получено файлов: {count}."



class ProjectSelectorLabel(QLabel):
    clicked = Signal()

    def __init__(
        self,
        text: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
        )

    def mouseReleaseEvent(
        self,
        event: QMouseEvent,
    ) -> None:  # noqa: N802
        if (
            event.button()
            == Qt.MouseButton.LeftButton
        ):
            self.clicked.emit()

        super().mouseReleaseEvent(event)


class ComposerInput(QPlainTextEdit):
    send_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ControlModifier:
            self.send_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ClickableImageLabel(QLabel):
    image_clicked = Signal(str)

    def __init__(self, image_path: str) -> None:
        super().__init__()
        self.image_path = image_path
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.image_path:
            self.image_clicked.emit(self.image_path)
        super().mousePressEvent(event)


class ImageViewerDialog(QDialog):
    def __init__(self, image_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(Path(image_path).name)
        self.resize(1100, 760)

        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(False)
        label = QLabel()
        label.setAlignment(Qt.AlignCenter)
        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            label.setText(f'Не удалось открыть изображение:\n{image_path}')
        else:
            label.setPixmap(pixmap)
            label.resize(pixmap.size())
        scroll.setWidget(label)
        layout.addWidget(scroll)

        close_button = QPushButton('Закрыть')
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button, 0, Qt.AlignRight)


class ChatBubble(QFrame):
    feedback_requested = Signal(str)
    retry_requested = Signal(str, object)
    speak_requested = Signal(str)

    MAX_TEXT_WIDTH = 720
    IMAGE_WIDTH = 520
    IMAGE_HEIGHT = 360

    def __init__(
        self,
        role: str,
        text: str,
        attachments: list[dict[str, object]] | None = None,
        feedback_enabled: bool = False,
        feedback_value: str = "",
        defer_reflow: bool = False,
        assistant_name: str = "Assistant",
    ) -> None:
        super().__init__()
        self._role = str(role)
        self.setObjectName('UserBubble' if role == 'user' else 'AssistantBubble')
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self._text_label: QLabel | None = None
        self._text_width = 0
        self._defer_reflow = bool(defer_reflow)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 13, 17, 14)
        layout.setSpacing(9)
        layout.setSizeConstraint(QLayout.SetMinimumSize)

        header = QHBoxLayout()
        self._role_label = QLabel(
            "Ты"
            if role == "user"
            else (str(assistant_name).strip() or "Assistant")
        )
        self._role_label.setStyleSheet(
            'font-weight: 700; color: #8fd8ff;'
            if role == 'user'
            else 'font-weight: 700; color: #ff70c8;'
        )
        header.addWidget(self._role_label)
        header.addStretch(1)

        retry_attachments = [
            dict(item)
            for item in (attachments or [])
            if isinstance(item, dict)
        ]
        if role == 'user' and (text.strip() or retry_attachments):
            retry_button = QPushButton('Повторить')
            retry_button.setObjectName('BubbleAction')
            retry_button.setToolTip(
                'Повторно отправить это сообщение'
            )
            retry_button.clicked.connect(
                lambda _checked=False,
                value=text,
                files=retry_attachments: self.retry_requested.emit(
                    value,
                    [dict(item) for item in files],
                )
            )
            header.addWidget(retry_button)

        if text.strip():
            copy_button = QPushButton('Копировать')
            copy_button.setObjectName('BubbleAction')
            copy_button.setToolTip('Скопировать текст сообщения')
            copy_button.clicked.connect(
                lambda _checked=False, value=text: QApplication.clipboard().setText(value)
            )
            header.addWidget(copy_button)

            if role == 'assistant':
                speak_button = QPushButton('🔊 Озвучить')
                speak_button.setObjectName('BubbleAction')
                speak_button.setToolTip(
                    'Озвучить этот ответ выбранным голосом'
                )
                speak_button.clicked.connect(
                    lambda _checked=False, value=text: (
                        self.speak_requested.emit(value)
                    )
                )
                header.addWidget(speak_button)

        self.like_button = None
        self.dislike_button = None
        if role == 'assistant' and feedback_enabled and text.strip():
            self.like_button = QPushButton('👍')
            self.dislike_button = QPushButton('👎')
            for button in (self.like_button, self.dislike_button):
                button.setObjectName('FeedbackButton')
                button.setFixedWidth(38)
            self.like_button.setToolTip('Одобрить и добавить в Dataset')
            self.dislike_button.setToolTip('Отклонить и добавить в Dataset')
            self.like_button.clicked.connect(
                lambda _checked=False: self.feedback_requested.emit('approved')
            )
            self.dislike_button.clicked.connect(
                lambda _checked=False: self.feedback_requested.emit('rejected')
            )
            header.addWidget(self.like_button)
            header.addWidget(self.dislike_button)
        layout.addLayout(header)
        self.set_feedback(feedback_value)

        valid_attachments = attachments or []
        for attachment in valid_attachments:
            path = str(attachment.get('stored_path', ''))
            original_name = str(attachment.get('original_name', Path(path).name))
            mime_type = str(attachment.get('mime_type', ''))
            pixmap = QPixmap(path)

            if mime_type.startswith('video/') or (
                pixmap.isNull()
                and Path(path).suffix.casefold() in {
                    '.mp4', '.webm', '.mov', '.avi', '.mkv', '.gif'
                }
            ):
                open_button = QPushButton(f'🎬  {original_name} — открыть')
                open_button.setObjectName('BubbleAction')
                open_button.clicked.connect(
                    lambda _checked=False, target=path: QDesktopServices.openUrl(
                        QUrl.fromLocalFile(target)
                    )
                )
                layout.addWidget(open_button)
                continue

            image_label = ClickableImageLabel(path)
            image_label.setObjectName('ChatImage')
            image_label.setAlignment(Qt.AlignCenter)
            image_label.setToolTip(f'{original_name}\nНажми для полного размера')
            image_label.image_clicked.connect(self._open_image)

            if pixmap.isNull():
                image_label.setText(f'📎 {original_name}')
                image_label.setMinimumSize(220, 50)
            else:
                image_label.setPixmap(
                    pixmap.scaled(
                        self.IMAGE_WIDTH,
                        self.IMAGE_HEIGHT,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )
            layout.addWidget(image_label)

        clean_text = text.strip()
        target_width = 400 if role == 'user' else 220
        if clean_text:
            text_label = QLabel()
            text_label.setObjectName('MessageText')
            text_label.setTextFormat(Qt.PlainText)
            text_label.setText(clean_text)
            text_label.setWordWrap(True)
            text_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            text_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            text_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            text_label.ensurePolished()

            metrics = QFontMetrics(text_label.font())
            lines = clean_text.splitlines() or ['']
            natural_width = max(
                metrics.horizontalAdvance(line or ' ')
                for line in lines
            )
            minimum_width = 400 if role == 'user' else 220
            target_width = min(
                self.MAX_TEXT_WIDTH,
                max(minimum_width, natural_width + 12),
            )
            text_label.setFixedWidth(target_width)
            self._text_label = text_label
            self._text_width = target_width
            layout.addWidget(text_label)
            self._update_text_height(update_parent=False)

        if valid_attachments:
            target_width = max(target_width, min(self.IMAGE_WIDTH, self.MAX_TEXT_WIDTH))
        self.setMaximumWidth(target_width + 34)

    def _update_text_height(
        self,
        update_parent: bool = True,
    ) -> None:
        label = self._text_label
        if label is None:
            return

        try:
            label.ensurePolished()
            width = max(1, self._text_width or label.width())
            required = label.heightForWidth(width)

            if required <= 0:
                metrics = QFontMetrics(label.font())
                bounds = metrics.boundingRect(
                    QRect(0, 0, width, 1_000_000),
                    Qt.TextWordWrap
                    | Qt.TextExpandTabs
                    | Qt.AlignLeft
                    | Qt.AlignTop,
                    label.text(),
                )
                required = bounds.height()

            metrics = QFontMetrics(label.font())
            required = max(metrics.lineSpacing(), required) + 10
            label.setFixedHeight(required)

            bubble_layout = self.layout()
            if bubble_layout is not None:
                bubble_layout.invalidate()
                bubble_layout.activate()
                self.setMinimumHeight(
                    bubble_layout.sizeHint().height()
                )

            self.updateGeometry()
            if update_parent:
                parent = self.parentWidget()
                if parent is not None:
                    parent.updateGeometry()
        except RuntimeError as exc:
            # QTimer.singleShot may fire after Qt has already destroyed
            # the QLabel/bubble during chat refresh or page switching.
            # The Python wrapper can still exist briefly, so this must be
            # treated as a harmless stale callback rather than an app crash.
            if "already deleted" in str(exc).casefold():
                self._text_label = None
                return
            raise

    def set_assistant_name(self, display_name: str) -> None:
        if self._role != "assistant":
            return
        self._role_label.setText(
            str(display_name).strip() or "Assistant"
        )

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._defer_reflow:
            self._update_text_height(update_parent=False)

    def set_feedback(self, verdict: str) -> None:
        if self.like_button is None or self.dislike_button is None:
            return
        self.like_button.setText('👍 ✓' if verdict == 'approved' else '👍')
        self.dislike_button.setText('👎 ✓' if verdict == 'rejected' else '👎')
        self.like_button.setProperty('selected', verdict == 'approved')
        self.dislike_button.setProperty('selected', verdict == 'rejected')
        for button in (self.like_button, self.dislike_button):
            button.style().unpolish(button)
            button.style().polish(button)

    def _open_image(self, image_path: str) -> None:
        ImageViewerDialog(image_path, self).exec()


class NewChatPage(BasePage):
    connection_changed = Signal(bool)
    conversations_changed = Signal()
    memory_changed = Signal(int)
    dataset_changed = Signal()
    action_data_changed = Signal(tuple)
    media_requested = Signal(str, str, object)
    proactive_message_created = Signal(str)

    def _assistant_display_name(self) -> str:
        return self.persona_store.get("name").strip() or "Assistant"

    def _ui_is_english(self) -> bool:
        return str(
            self.config.get("ui_language", "en")
        ).strip().casefold().startswith("en")

    def _localized(self, english: str, russian: str) -> str:
        return english if self._ui_is_english() else russian

    def refresh_assistant_name(self) -> None:
        display_name = self._assistant_display_name()
        for bubble in self.findChildren(ChatBubble):
            bubble.set_assistant_name(display_name)

    def __init__(
        self,
        config: AppConfig,
        chat_store: ChatStore,
        memory_store: MemoryStore,
        persona_store: PersonaStore,
        document_store: DocumentStore,
        project_store: ProjectStore,
        dataset_store: DatasetStore,
        brain_store: BrainStore,
        action_service: ActionService,
        chat_memory_v1_context: ChatMemoryV1ContextService,
        chat_memory_v1_decision: ChatMemoryV1DecisionService,
    ) -> None:
        super().__init__(
            "New Chat",
            "Диалог, документы, интернет и анализ изображений через Ollama.",
        )
        self.config = config
        self.chat_store = chat_store
        self.memory_store = memory_store
        self.persona_store = persona_store
        self.document_store = document_store
        self.project_store = project_store
        self.project_brain = ProjectBrainService()
        self.context_intelligence = ContextIntelligenceService()
        self.dataset_store = dataset_store
        self.brain_store = brain_store
        self.prompt_writer = YumikoPromptWriterService()
        self.prompt_integrity_guard = PromptIntegrityGuardService()
        self.action_service = action_service
        self.chat_memory_v1_context = chat_memory_v1_context
        self.chat_memory_v1_decision = chat_memory_v1_decision
        self.media_context_service = MediaContextService(
            user_message_window=4,
            reset_after_non_media=3,
        )
        self.image_store = ImageAttachmentStore()
        self.generated_media_reaction_service = (
            GeneratedMediaReactionService(
                config,
                persona_store,
                image_store=self.image_store,
            )
        )
        self.web_search = WebSearchService()

        self.setAcceptDrops(True)
        self.thread_pool = QThreadPool.globalInstance()
        self.messages: list[dict[str, str]] = []
        self.conversation_id: int | None = None
        self.available_models: set[str] = set()
        self.pending_images: list[Path] = []
        self.active_project_id: int | None = None
        self.cancel_event = Event()
        self._busy = False
        self._activity_base = ""
        self._activity_step = 0
        self._generated_reaction_queue: list[dict[str, object]] = []
        self._generated_reaction_active = False
        self._generated_reaction_workers: set[object] = set()
        self._history_load_token = 0
        self._history_load_items: list[dict[str, object]] = []
        self._history_load_index = 0
        self._history_load_bubbles: list[ChatBubble] = []
        self._history_previous_user = ""
        self._history_conversation_id: int | None = None
        self._chat_media_active_conversation_id: int | None = None
        self._chat_media_last_message = ""
        self._proactive_active = False
        self._proactive_token = 0
        self._active_prompt_writer_request = ""
        self._chat_memory_pending_turn: tuple[int, int, str] | None = None
        self._chat_memory_decision_workers: set[object] = set()

        self._chat_tts_token = 0
        self._chat_tts_active = False
        self._chat_tts_manual_request = False
        self.chat_tts = self._make_chat_tts()

        self.proactive_timer = QTimer(self)
        self.proactive_timer.setSingleShot(True)
        self.proactive_timer.timeout.connect(
            self._on_proactive_timer
        )
        self.activity_timer = QTimer(self)
        self.activity_timer.setInterval(420)
        self.activity_timer.timeout.connect(self._animate_activity)

        toolbar = QHBoxLayout()
        model_label = QLabel("Модель:")
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(520)
        self.model_combo.setEnabled(False)
        self.refresh_button = QPushButton("Обновить модели")
        self.new_button = QPushButton("Новый чат")
        self.new_button.setObjectName("PrimaryButton")

        self.chat_voice_check = QCheckBox(
            "🔊 Озвучивать ответы"
        )
        self.chat_voice_check.setChecked(
            bool(
                config.get(
                    "chat_tts_auto_enabled",
                    False,
                )
            )
        )
        self.chat_voice_check.setToolTip(
            "Автоматически озвучивать только новые ответы ассистента"
        )

        self.stop_chat_voice_button = QPushButton(
            "■ Стоп голос"
        )
        self.stop_chat_voice_button.setObjectName(
            "StopButton"
        )
        self.stop_chat_voice_button.setEnabled(False)

        self.chat_voice_status = QLabel("")
        self.chat_voice_status.setObjectName(
            "ChatVoiceStatus"
        )

        self.project_label = ProjectSelectorLabel(
            "Проект: не выбран ▾"
        )
        self.project_label.setObjectName("ProjectBanner")
        self.project_label.setToolTip(
            "Нажми, чтобы выбрать проект для текущего чата"
        )
        self.clear_project_button = QPushButton("Отключить проект")
        self.clear_project_button.setVisible(False)
        self.project_label.clicked.connect(
            self.choose_project_context
        )

        toolbar.addWidget(model_label)
        toolbar.addWidget(self.model_combo)
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.new_button)
        toolbar.addWidget(self.chat_voice_check)
        toolbar.addWidget(self.stop_chat_voice_button)
        toolbar.addWidget(self.chat_voice_status)
        toolbar.addWidget(self.project_label)
        toolbar.addWidget(self.clear_project_button)
        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.messages_host = QWidget()
        self.messages_host.setObjectName("MessagesHost")
        self.messages_layout = QVBoxLayout(self.messages_host)
        self.messages_layout.setContentsMargins(6, 6, 6, 6)
        self.messages_layout.setSpacing(10)
        self.messages_layout.addStretch(1)
        self.scroll.setWidget(self.messages_host)
        self.scroll.viewport().setStyleSheet("background: transparent;")
        self.content_layout.addWidget(self.scroll, 1)

        composer = QFrame()
        composer.setObjectName("Composer")
        composer_outer = QVBoxLayout(composer)
        composer_outer.setContentsMargins(12, 10, 12, 12)
        composer_outer.setSpacing(8)

        self.attachment_tray = QFrame()
        self.attachment_tray.setObjectName("AttachmentTray")
        self.attachment_layout = QHBoxLayout(self.attachment_tray)
        self.attachment_layout.setContentsMargins(8, 6, 8, 6)
        self.attachment_layout.setSpacing(8)
        self.attachment_tray.hide()
        composer_outer.addWidget(self.attachment_tray)

        composer_row = QHBoxLayout()
        composer_row.setSpacing(9)

        self.attach_button = QPushButton("📎")
        self.attach_button.setObjectName("AttachmentButton")
        self.attach_button.setFixedWidth(48)
        self.attach_button.setToolTip("Прикрепить изображения")

        self.input = ComposerInput()
        self.input.setPlaceholderText(
            "Напиши сообщение или перетащи сюда картинку…"
        )
        self.input.setMaximumHeight(110)

        self.command_button = QPushButton("Команда")
        self.command_button.setToolTip(
            "Распознать текст как действие: проект, задача, Brain или Study"
        )
        self.send_button = QPushButton("Отправить")
        self.send_button.setObjectName("PrimaryButton")
        self.send_button.setMinimumWidth(120)

        composer_row.addWidget(self.attach_button)
        composer_row.addWidget(self.input, 1)
        composer_row.addWidget(self.command_button)
        composer_row.addWidget(self.send_button)
        composer_outer.addLayout(composer_row)

        self.media_progress_frame = QFrame()
        self.media_progress_frame.setObjectName("MediaProgressFrame")
        media_progress_layout = QHBoxLayout(self.media_progress_frame)
        media_progress_layout.setContentsMargins(10, 8, 10, 8)
        media_progress_layout.setSpacing(10)

        self.media_progress_label = QLabel("")
        self.media_progress_label.setObjectName("MediaProgressLabel")
        self.media_progress_bar = QProgressBar()
        self.media_progress_bar.setObjectName("MediaProgressBar")
        self.media_progress_bar.setTextVisible(True)
        self.media_progress_bar.setRange(0, 100)
        self.media_progress_bar.setValue(0)
        self.media_progress_bar.setMinimumWidth(220)

        media_progress_layout.addWidget(self.media_progress_label, 1)
        media_progress_layout.addWidget(self.media_progress_bar)
        self.media_progress_frame.hide()
        composer_outer.addWidget(self.media_progress_frame)

        activity_row = QHBoxLayout()
        self.activity_label = QLabel("")
        self.activity_label.setObjectName("ActivityLabel")
        self.stop_button = QPushButton("Остановить")
        self.stop_button.setObjectName("StopButton")
        self.stop_button.hide()
        activity_row.addWidget(self.activity_label)
        activity_row.addStretch(1)
        activity_row.addWidget(self.stop_button)
        composer_outer.addLayout(activity_row)

        self.content_layout.addWidget(composer)

        self.refresh_button.clicked.connect(self.refresh_models)
        self.model_combo.currentIndexChanged.connect(
            self._on_model_selected
        )
        self.new_button.clicked.connect(self.start_new_conversation)
        self.clear_project_button.clicked.connect(self.clear_project_context)
        self.attach_button.clicked.connect(self.choose_images)
        self.command_button.clicked.connect(
            lambda: self.try_action_command(force=True)
        )
        self.send_button.clicked.connect(self.send_message)
        self.input.send_requested.connect(self.send_message)
        self.stop_button.clicked.connect(self.stop_generation)
        self.chat_voice_check.toggled.connect(
            self._toggle_chat_tts_auto
        )
        self.stop_chat_voice_button.clicked.connect(
            self.stop_chat_voice
        )

        self.start_new_conversation()
        self.refresh_models()
        self.refresh_proactive_settings()

    def _make_chat_tts(self) -> TextToSpeechService:
        return TextToSpeechService(
            model_id=str(
                self.config.get(
                    "voice_tts_model",
                    "v5_5_ru",
                )
            ),
            speaker=str(
                self.config.get(
                    "voice_tts_speaker",
                    "baya",
                )
            ),
            sample_rate=int(
                self.config.get(
                    "voice_tts_sample_rate",
                    48000,
                )
            ),
            playback_rate_percent=int(
                self.config.get(
                    "voice_playback_rate_percent",
                    110,
                )
            ),
            output_device_key=str(
                self.config.get(
                    "voice_output_device_key",
                    "",
                )
            ),
        )

    def refresh_chat_voice_settings(self) -> None:
        self.stop_chat_voice()
        self.chat_tts = self._make_chat_tts()
        checked = bool(
            self.config.get(
                "chat_tts_auto_enabled",
                False,
            )
        )
        self.chat_voice_check.blockSignals(True)
        self.chat_voice_check.setChecked(checked)
        self.chat_voice_check.blockSignals(False)

    def _toggle_chat_tts_auto(
        self,
        enabled: bool,
    ) -> None:
        self.config.set(
            "chat_tts_auto_enabled",
            bool(enabled),
        )
        self.config.save()
        self.chat_voice_status.setText(
            "Автоозвучка включена"
            if enabled
            else "Автоозвучка выключена"
        )
        QTimer.singleShot(
            1800,
            lambda: self.chat_voice_status.clear()
            if not self._chat_tts_active
            else None,
        )

    @staticmethod
    def _clean_chat_tts_text(text: str) -> str:
        clean = str(text).strip()
        if not clean:
            return ""

        # Search URLs and source lists are useful on screen but terrible
        # when spoken aloud.
        clean = re.split(
            r"\n\s*Источники:\s*\n",
            clean,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        clean = re.sub(
            r"```.*?```",
            " Кодовый блок пропущен. ",
            clean,
            flags=re.DOTALL,
        )
        clean = re.sub(
            r"https?://\S+",
            " ссылка ",
            clean,
            flags=re.IGNORECASE,
        )
        clean = re.sub(
            r"`([^`]*)`",
            r"\1",
            clean,
        )
        clean = re.sub(
            r"(?m)^\s{0,3}#{1,6}\s*",
            "",
            clean,
        )
        clean = re.sub(
            r"(?m)^\s*[-*+]\s+",
            "",
            clean,
        )
        clean = re.sub(
            r"(?m)^\s*\d+[.)]\s+",
            "",
            clean,
        )
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean

    def _render_chat_tts(
        self,
        text: str,
        token: int,
    ) -> dict[str, object]:
        clean = self._clean_chat_tts_text(text)
        max_chars = max(
            300,
            int(
                self.config.get(
                    "chat_tts_max_chars",
                    6000,
                )
            ),
        )
        if len(clean) > max_chars:
            clean = clean[:max_chars].rsplit(
                " ",
                1,
            )[0].strip()
            clean += (
                ". Остальная часть ответа оставлена в чате."
            )

        if not clean:
            raise ValueError(
                "В ответе нет текста для озвучивания."
            )

        audio = self.chat_tts.synthesize(clean)
        effective_rate = max(
            8000,
            int(
                self.chat_tts.sample_rate
                * self.chat_tts.playback_rate_percent
                / 100
            ),
        )
        (
            _output_index,
            output_rate_value,
            output_label,
        ) = resolve_output_device(
            self.chat_tts.output_device_key
        )
        output_rate = max(
            8000,
            int(round(output_rate_value)),
        )
        playback_audio = (
            self.chat_tts._resample_for_output(
                audio,
                self.chat_tts.sample_rate,
                effective_rate,
                output_rate,
            )
        )
        return {
            "token": token,
            "audio": playback_audio,
            "output_rate": output_rate,
            "device_key": self.chat_tts.output_device_key,
            "output_label": output_label,
        }

    def speak_chat_message(
        self,
        text: str,
        automatic: bool = False,
    ) -> None:
        clean = self._clean_chat_tts_text(text)
        if not clean:
            return

        self.stop_chat_voice(
            clear_status=False,
        )
        self._chat_tts_token += 1
        token = self._chat_tts_token
        self._chat_tts_active = True
        self._chat_tts_manual_request = not automatic
        self.stop_chat_voice_button.setEnabled(True)
        self.chat_voice_status.setText(
            "Готовлю голос…"
        )

        worker = FunctionWorker(
            self._render_chat_tts,
            clean,
            token,
        )
        worker.signals.result.connect(
            self._on_chat_tts_rendered
        )
        worker.signals.error.connect(
            lambda error,
            active_token=token: (
                self._on_chat_tts_error(
                    error,
                    active_token,
                )
            )
        )
        self.thread_pool.start(worker)

    def _on_chat_tts_rendered(
        self,
        result: object,
    ) -> None:
        if not isinstance(result, dict):
            return

        token = int(result.get("token", -1))
        if (
            token != self._chat_tts_token
            or not self._chat_tts_active
        ):
            return

        display_name = self._assistant_display_name()
        self.chat_voice_status.setText(
            self._localized(
                f"{display_name} is speaking…",
                f"{display_name} говорит…",
            )
        )
        worker = FunctionWorker(
            play_audio_to_device,
            result.get("audio"),
            int(result.get("output_rate", 48000)),
            str(result.get("device_key", "")),
        )
        worker.signals.result.connect(
            lambda _label,
            active_token=token: (
                self._on_chat_tts_finished(
                    active_token
                )
            )
        )
        worker.signals.error.connect(
            lambda error,
            active_token=token: (
                self._on_chat_tts_error(
                    error,
                    active_token,
                )
            )
        )
        self.thread_pool.start(worker)

    def _on_chat_tts_finished(
        self,
        token: int,
    ) -> None:
        if token != self._chat_tts_token:
            return
        self._chat_tts_active = False
        self._chat_tts_manual_request = False
        self.stop_chat_voice_button.setEnabled(False)
        self.chat_voice_status.setText(
            "Озвучивание завершено"
        )
        QTimer.singleShot(
            1500,
            lambda: self.chat_voice_status.clear()
            if not self._chat_tts_active
            else None,
        )

    def _on_chat_tts_error(
        self,
        error: str,
        token: int,
    ) -> None:
        if token != self._chat_tts_token:
            return

        manual = self._chat_tts_manual_request
        self._chat_tts_active = False
        self._chat_tts_manual_request = False
        self.stop_chat_voice_button.setEnabled(False)

        error_text = str(error).strip()
        if "omegaconf" in error_text.casefold():
            error_text = (
                "Дополнительная поддержка Silero недоступна: OmegaConf не установлен. "
                "Голосовой стек не входит в демо."
            )

        self.chat_voice_status.setText(
            f"Ошибка голоса: {error_text}"
        )
        if manual:
            QMessageBox.warning(
                self,
                "Голос в обычном чате",
                error_text,
            )

    def stop_chat_voice(
        self,
        clear_status: bool = True,
    ) -> None:
        self._chat_tts_token += 1
        self._chat_tts_active = False
        self._chat_tts_manual_request = False
        stop_all_audio()
        try:
            self.chat_tts.stop()
        except Exception:
            pass
        self.stop_chat_voice_button.setEnabled(False)
        if clear_status:
            self.chat_voice_status.setText(
                "Голос остановлен"
            )
            QTimer.singleShot(
                1200,
                lambda: self.chat_voice_status.clear()
                if not self._chat_tts_active
                else None,
            )

    def dragEnterEvent(
        self,
        event: QDragEnterEvent,
    ) -> None:  # noqa: N802
        if not event.mimeData().hasUrls():
            event.ignore()
            return

        local_paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        images, _ = normalize_image_paths(local_paths)
        documents, _ = normalize_dropped_paths(local_paths)

        if images or documents:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(
        self,
        event: QDropEvent,
    ) -> None:  # noqa: N802
        local_paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]

        images, _image_rejected = normalize_image_paths(local_paths)
        image_keys = {str(path).casefold() for path in images}
        document_candidates = [
            path
            for path in local_paths
            if str(Path(path).resolve()).casefold() not in image_keys
        ]
        documents, rejected = normalize_dropped_paths(document_candidates)

        if images:
            self.add_pending_images(images)

        if documents:
            self._import_documents(documents, rejected)

        if images or documents:
            event.acceptProposedAction()
        else:
            event.ignore()

    def choose_images(self) -> None:
        files, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            "Прикрепить изображения",
            "",
            (
                "Изображения (*.png *.jpg *.jpeg *.webp *.bmp);;"
                "Все файлы (*)"
            ),
        )
        if files:
            images, rejected = normalize_image_paths(files)
            self.add_pending_images(images)
            if rejected:
                QMessageBox.warning(
                    self,
                    "Изображения",
                    "Часть файлов не является поддерживаемыми изображениями.",
                )

    def add_pending_images(
        self,
        paths: list[Path],
    ) -> None:
        max_images = max(
            1,
            int(self.config.get("vision_max_images", 4)),
        )
        max_mb = max(
            1,
            int(self.config.get("vision_max_image_mb", 20)),
        )

        errors: list[str] = []
        existing = {str(path).casefold() for path in self.pending_images}

        for path in paths:
            if len(self.pending_images) >= max_images:
                errors.append(
                    f"Можно прикрепить максимум {max_images} изображений."
                )
                break

            key = str(path).casefold()
            if key in existing:
                continue

            try:
                validated = self.image_store.validate(path, max_mb=max_mb)
            except Exception as exc:
                errors.append(f"{path.name}: {exc}")
                continue

            self.pending_images.append(validated)
            existing.add(key)

        self.refresh_attachment_tray()

        if errors:
            QMessageBox.warning(
                self,
                "Изображения",
                "\n".join(errors),
            )

    def refresh_attachment_tray(self) -> None:
        while self.attachment_layout.count():
            item = self.attachment_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not self.pending_images:
            self.attachment_tray.hide()
            return

        for index, path in enumerate(self.pending_images):
            preview = QLabel()
            preview.setObjectName("PendingImage")
            preview.setToolTip(path.name)

            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                preview.setText(path.name)
            else:
                preview.setPixmap(
                    pixmap.scaled(
                        100,
                        72,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )
            self.attachment_layout.addWidget(preview)

            remove_button = QPushButton("×")
            remove_button.setObjectName("RemoveAttachmentButton")
            remove_button.setFixedSize(30, 30)
            remove_button.setToolTip(f"Убрать {path.name}")
            remove_button.clicked.connect(
                lambda _checked=False, item_index=index: (
                    self.remove_pending_image(item_index)
                )
            )
            self.attachment_layout.addWidget(remove_button)

        self.attachment_layout.addStretch(1)

        clear_button = QPushButton("Убрать все")
        clear_button.clicked.connect(self.clear_pending_images)
        self.attachment_layout.addWidget(clear_button)
        self.attachment_tray.show()

    def remove_pending_image(self, index: int) -> None:
        if 0 <= index < len(self.pending_images):
            self.pending_images.pop(index)
        self.refresh_attachment_tray()

    def clear_pending_images(self) -> None:
        self.pending_images.clear()
        self.refresh_attachment_tray()

    def _import_documents(
        self,
        documents: list[Path],
        rejected: list[Path],
    ) -> None:
        before_count = len(self.document_store.list())
        processed = 0
        errors: list[str] = []

        for path in documents:
            try:
                self.document_store.import_file(path)
                processed += 1
            except Exception as exc:
                errors.append(f"{path.name}: {exc}")

        after_count = len(self.document_store.list())
        added = max(0, after_count - before_count)
        existing = max(0, processed - added)

        for path in rejected:
            errors.append(f"{path.name or path}: формат не поддерживается")

        summary = f"Файлы добавлены в Documents: {added}"
        if existing:
            summary += f"; уже были: {existing}"
        if errors:
            summary += "\nНе добавлены:\n" + "\n".join(errors)

        self.add_message("assistant", summary)

    def client(self) -> OllamaClient:
        return OllamaClient(
            str(self.config.get("ollama_url")),
            num_ctx=int(self.config.get("ollama_num_ctx", 8192)),
            num_predict=int(
                self.config.get("ollama_num_predict", 1024)
            ),
            max_history_messages=int(
                self.config.get("chat_history_messages", 18)
            ),
        )

    def refresh_models(self) -> None:
        self.refresh_button.setEnabled(False)
        worker = FunctionWorker(self.client().list_models)
        worker.signals.result.connect(self._on_models)
        worker.signals.error.connect(self._on_connection_error)
        worker.signals.finished.connect(
            lambda: self.refresh_button.setEnabled(True)
        )
        self.thread_pool.start(worker)

    def _on_models(self, models: object) -> None:
        names = sorted({
            str(item).strip()
            for item in models
            if str(item).strip()
        }) if isinstance(models, list) else []
        self.available_models = set(names)
        configured = str(
            self.config.get("selected_model", "")
        ).strip()

        self.model_combo.blockSignals(True)
        try:
            self.model_combo.clear()
            self.model_combo.addItem("Выберите модель…", "")
            for name in names:
                self.model_combo.addItem(name, name)

            if configured in self.available_models:
                index = self.model_combo.findData(configured)
                self.model_combo.setCurrentIndex(index)
            else:
                self.model_combo.setCurrentIndex(0)

            self.model_combo.setEnabled(bool(names))
        finally:
            self.model_combo.blockSignals(False)

        if not names:
            self.connection_changed.emit(False)
            self.add_message(
                "assistant",
                self._localized(
                    "Ollama is available, but no installed models were found. "
                    "Install a model and select Refresh Models.",
                    "Ollama доступна, но установленные модели не найдены. "
                    "Установи модель и нажми «Обновить модели».",
                ),
            )
            return

        self.connection_changed.emit(True)
        if configured and configured not in self.available_models:
            self.add_message(
                "assistant",
                self._localized(
                    "The saved model was not found on the current Ollama server. "
                    "Select another model from the list above.",
                    "Сохранённая модель не найдена на текущем сервере "
                    "Ollama. Выбери другую модель в списке сверху.",
                ),
            )
        elif not configured:
            bubble = self.add_message(
                "assistant",
                self._localized(
                    "Select an installed model from the list above.",
                    "Выбери установленную модель в списке сверху.",
                ),
            )
            static_label = bubble.findChild(QLabel, "MessageText")
            if static_label is not None:
                static_label.setProperty("_yumiko_i18n_static", True)

    def _on_model_selected(self, index: int) -> None:
        if index < 0:
            return
        model = str(
            self.model_combo.itemData(index) or ""
        ).strip()
        if not model:
            return
        self.config.set("selected_model", model)
        self.config.save()

    def _on_connection_error(self, error: str) -> None:
        self.connection_changed.emit(False)
        self.add_message(
            "assistant",
            self._localized(
                f"Could not connect to Ollama: {error}",
                f"Не удалось подключиться к Ollama: {error}",
            ),
        )

    def start_new_conversation(self) -> None:
        if self._busy:
            self.stop_generation()
            return
        self.active_project_id = None
        self._refresh_project_banner()
        self._reset_conversation(
            self._localized(
                (
                    "A new clean chat is ready. You can type a message, "
                    "drag in a document, or attach an image with the paperclip."
                ),
                (
                    "Новый чистый диалог готов. Можно писать, перетащить "
                    "документ или прикрепить изображение через скрепку."
                ),
            )
        )

    def start_project_conversation(self, project_id: int) -> None:
        if self._busy:
            self.stop_generation()
            return

        project = self.project_store.get(project_id)
        if project is None:
            QMessageBox.warning(
                self,
                "Projects",
                "Выбранный проект больше не существует.",
            )
            return

        self.active_project_id = project.id
        self._refresh_project_banner()
        display_name = self._assistant_display_name()
        self._reset_conversation(
            self._localized(
                (
                    f'A new chat for project "{project.name}" is open. '
                    f"{display_name} will use its description, notes, "
                    "and open tasks."
                ),
                (
                    f"Открыт новый чат по проекту «{project.name}». "
                    f"{display_name} будет учитывать описание, заметки "
                    "и открытые задачи этого проекта."
                ),
            )
        )

    def choose_project_context(self) -> None:
        projects = self.project_store.list()

        if not projects:
            QMessageBox.information(
                self,
                "Проекты",
                (
                    "Сначала создай проект "
                    "во вкладке «Проекты»."
                ),
            )
            return

        labels = ["Без проекта"] + [
            f"{project.name}  [#{project.id}]"
            for project in projects
        ]

        current_index = 0

        if self.active_project_id is not None:
            for index, project in enumerate(
                projects,
                start=1,
            ):
                if (
                    project.id
                    == self.active_project_id
                ):
                    current_index = index
                    break

        selected, accepted = (
            QInputDialog.getItem(
                self,
                "Выбор проекта",
                "Проект для текущего чата:",
                labels,
                current_index,
                False,
            )
        )

        if not accepted:
            return

        selected_index = labels.index(
            selected
        )

        if selected_index == 0:
            self.set_project_context(None)
            return

        self.set_project_context(
            projects[
                selected_index - 1
            ].id
        )

    def set_project_context(
        self,
        project_id: int | None,
    ) -> None:
        if project_id is None:
            self.active_project_id = None

            if self.conversation_id is not None:
                self.project_store.unlink_conversation(
                    self.conversation_id
                )

            self._refresh_project_banner()
            return

        project = self.project_store.get(
            project_id
        )

        if project is None:
            QMessageBox.warning(
                self,
                "Проекты",
                (
                    "Выбранный проект "
                    "больше не существует."
                ),
            )
            return

        self.active_project_id = project.id

        if self.conversation_id is not None:
            self.project_store.link_conversation(
                self.conversation_id,
                project.id,
            )

        self._refresh_project_banner()

    def clear_project_context(self) -> None:
        self.set_project_context(None)

    def _reset_conversation(self, greeting: str) -> None:
        self._hide_chat_media_progress(force=True)
        self.conversation_id = None
        self.messages.clear()
        self.clear_pending_images()
        self._clear_bubbles()
        self.add_message("assistant", greeting)

    def _refresh_project_banner(self) -> None:
        project = (
            self.project_store.get(self.active_project_id)
            if self.active_project_id is not None
            else None
        )
        if project is None:
            self.active_project_id = None
            self.project_label.setText("Проект: не выбран ▾")
            self.clear_project_button.setVisible(False)
            return

        self.project_label.setText(
            f"Проект: {project.name} ▾"
        )
        self.clear_project_button.setVisible(True)

    def load_conversation(self, conversation_id: int) -> None:
        loaded = self.chat_store.load_messages(conversation_id)
        self.conversation_id = conversation_id
        self._restore_chat_media_progress_for_current_conversation()
        linked_project = self.project_store.project_for_conversation(
            conversation_id
        )
        self.active_project_id = (
            linked_project.id
            if linked_project is not None
            else None
        )
        self._refresh_project_banner()
        self.messages = [
            {
                "role": str(item["role"]),
                "content": str(item["content"]),
            }
            for item in loaded
        ]
        self.clear_pending_images()
        self._clear_bubbles()

        if not loaded:
            self.add_message(
                "assistant",
                self._localized(
                    "This chat is empty.",
                    "Этот диалог пока пустой.",
                ),
            )
            return

        self._history_load_token += 1
        token = self._history_load_token
        self._history_load_items = [
            dict(item) for item in loaded
        ]
        self._history_load_index = 0
        self._history_load_bubbles = []
        self._history_previous_user = ""
        self._history_conversation_id = conversation_id

        self.messages_host.setUpdatesEnabled(False)
        self.activity_label.setText(
            f"Загружаю чат: 0/{len(self._history_load_items)}"
        )
        QTimer.singleShot(
            0,
            lambda active_token=token: (
                self._load_conversation_chunk(active_token)
            ),
        )

    def _load_conversation_chunk(self, token: int) -> None:
        if token != self._history_load_token:
            return

        total = len(self._history_load_items)
        chunk_size = 12
        chunk_end = min(
            total,
            self._history_load_index + chunk_size,
        )

        while self._history_load_index < chunk_end:
            message = self._history_load_items[
                self._history_load_index
            ]
            self._history_load_index += 1

            attachments = message.get("attachments", [])
            role = str(message.get("role", "assistant"))
            content = str(message.get("content", ""))
            feedback_context = None

            if role == "assistant" and self._history_previous_user:
                message_id = int(message.get("id", 0) or 0)
                feedback_context = {
                    "prompt": self._history_previous_user,
                    "response": content,
                    "conversation_id": (
                        self._history_conversation_id
                    ),
                    "message_id": message_id,
                    "verdict": (
                        self.dataset_store.verdict_for_message(
                            message_id
                        )
                    ),
                }

            bubble = self.add_message(
                role,
                content,
                attachments=(
                    attachments
                    if isinstance(attachments, list)
                    else []
                ),
                feedback_context=feedback_context,
                defer_layout=True,
            )
            self._history_load_bubbles.append(bubble)

            if role == "user":
                self._history_previous_user = content

        self.activity_label.setText(
            "Загружаю чат: "
            f"{self._history_load_index}/{total}"
        )

        if self._history_load_index < total:
            QTimer.singleShot(
                0,
                lambda active_token=token: (
                    self._load_conversation_chunk(active_token)
                ),
            )
            return

        self._finish_chunked_conversation_load(token)

    def _finish_chunked_conversation_load(
        self,
        token: int,
    ) -> None:
        if token != self._history_load_token:
            return

        try:
            for bubble in self._history_load_bubbles:
                bubble._update_text_height(update_parent=False)

            self.messages_layout.invalidate()
            self.messages_layout.activate()
            required_height = (
                self.messages_layout.sizeHint().height()
            )
            self.messages_host.setMinimumHeight(
                max(0, required_height)
            )
            self.messages_host.updateGeometry()
        finally:
            self.messages_host.setUpdatesEnabled(True)
            self.messages_host.update()

        self.activity_label.clear()
        self._history_load_items = []
        self._history_load_bubbles = []
        self._history_load_index = 0
        self._history_previous_user = ""
        self._history_conversation_id = None

        QTimer.singleShot(0, self._scroll_to_bottom)

    def _clear_bubbles(self) -> None:
        self._history_load_token += 1
        self._history_load_items = []
        self._history_load_bubbles = []
        self._history_load_index = 0
        self._history_previous_user = ""
        self._history_conversation_id = None

        self.messages_host.setUpdatesEnabled(False)
        try:
            while self.messages_layout.count() > 1:
                item = self.messages_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.setParent(None)
                    widget.deleteLater()
            self.messages_host.setMinimumHeight(0)
        finally:
            self.messages_host.setUpdatesEnabled(True)
            self.messages_host.update()

    def _ensure_conversation(self, first_message: str) -> int:
        if self.conversation_id is not None:
            return self.conversation_id

        title = " ".join(first_message.split())[:64] or "Изображение"
        self.conversation_id = self.chat_store.create_conversation(title)
        if self.active_project_id is not None:
            self.project_store.link_conversation(
                self.conversation_id,
                self.active_project_id,
            )
        self.conversations_changed.emit()
        return self.conversation_id

    def _resolve_vision_model(self) -> str:
        for key in (
            "vision_model",
            "vision_fallback_model",
        ):
            model = str(
                self.config.get(key, "")
            ).strip()
            if model and model in self.available_models:
                return model
        return ""

    def try_media_command(self) -> bool:
        # YUMIKO_SHORT_PROMPT_COMMANDS_B3
        original_command_text = (
            self.input
            .toPlainText()
            .strip()
        )

        prompt_preview = (
            resolve_prompt_preview_command(
                original_command_text,
                self.messages,
            )
        )

        if (
            prompt_preview.matched
            and not prompt_preview.topic
        ):
            conversation_id = (
                self._ensure_conversation(
                    original_command_text
                )
            )

            self.input.clear()

            self._append_local_action_exchange(
                conversation_id,
                original_command_text,
                (
                    "Не нашла предыдущую тему "
                    "в текущем чате. Напиши, "
                    "например:\n\n"
                    "покажи промпт: девушка "
                    "ночью под дождём"
                ),
            )

            return True

        command_text = (
            prompt_preview.canonical_request
            if prompt_preview.matched
            else original_command_text
        )

        context = (
            self.media_context_service.resolve(
                command_text,
                self.messages,
                self.conversation_id,
            )
        )

        if context is None:
            return False

        conversation_id = (
            self._ensure_conversation(
                original_command_text
            )
        )

        self.media_context_service.remember(
            conversation_id,
            context,
        )

        self.input.clear()

        if prompt_preview.matched:
            source_note = (
                " Взяла последнюю тему "
                "из текущего чата."
                if prompt_preview.used_history
                else ""
            )

            action_text = (
                "Готовлю строгий "
                "29-позиционный Blueprint "
                "и промпты без запуска "
                "ComfyUI."
                + source_note
            )

            final_note = (
                "Покажу Blueprint, "
                "позитивный и негативный "
                "промпты. Изображение "
                "не генерирую."
            )

        else:
            action_text = (
                "Нашла контекст предыдущей "
                "генерации и применяю правку."
                if context.mode == "followup"
                else (
                    "Повторяю последнюю "
                    "генерацию с сохранённым "
                    "контекстом."
                    if context.mode
                    == "regenerate"
                    else (
                        "Запускаю генерацию через ComfyUI автоматически."
                    )
                )
            )

            final_note = (
                "Соберу итоговый промпт "
                "и запущу генерацию прямо "
                "в фоне. Ты останешься "
                "в чате, а полоска ниже "
                "покажет прогресс."
            )

        self._append_local_action_exchange(
            conversation_id,
            original_command_text,
            (
                f"{action_text}\n\n"
                f"{context.summary}\n\n"
                f"{final_note}"
            ),
        )

        context_payload = (
            context.to_dict()
        )

        context_payload["conversation_id"] = conversation_id

        if prompt_preview.matched:
            context_payload[
                "blueprint_preview_command"
            ] = True

            context_payload[
                "blueprint_preview_used_history"
            ] = (
                prompt_preview.used_history
            )

            context_payload[
                "blueprint_preview_topic"
            ] = prompt_preview.topic

            context_payload[
                "blueprint_preview_request"
            ] = (
                prompt_preview
                .canonical_request
            )

            # YUMIKO_BLUEPRINT_B3_4_DIALOGUE
            preview_dialogue = ""
            topic_text = " ".join(
                str(
                    prompt_preview.topic
                    or ""
                ).split()
            ).strip()

            normalized_topic = (
                topic_text
                .casefold()
                .replace("ё", "е")
            )

            topic_index = None

            if normalized_topic:
                for message_index in range(
                    len(self.messages) - 1,
                    -1,
                    -1,
                ):
                    message = self.messages[
                        message_index
                    ]

                    if (
                        str(
                            message.get(
                                "role",
                                "",
                            )
                        )
                        .strip()
                        .casefold()
                        != "user"
                    ):
                        continue

                    message_content = " ".join(
                        str(
                            message.get(
                                "content",
                                "",
                            )
                        ).split()
                    ).strip()

                    normalized_content = (
                        message_content
                        .casefold()
                        .replace("ё", "е")
                    )

                    if (
                        normalized_content
                        == normalized_topic
                    ):
                        topic_index = (
                            message_index
                        )
                        break

            assistant_reply = ""

            if topic_index is not None:
                for message in self.messages[
                    topic_index + 1:
                ]:
                    role = str(
                        message.get(
                            "role",
                            "",
                        )
                    ).strip().casefold()

                    content = " ".join(
                        str(
                            message.get(
                                "content",
                                "",
                            )
                        ).split()
                    ).strip()

                    if role == "user":
                        break

                    if (
                        role == "assistant"
                        and content
                    ):
                        assistant_reply = content
                        break

            dialogue_parts = []

            if topic_text:
                dialogue_parts.append(
                    "USER TOPIC:\n"
                    + topic_text
                )

            if assistant_reply:
                dialogue_parts.append(
                    "ASSISTANT ANSWER:\n"
                    + assistant_reply
                )

            preview_dialogue = (
                "\n\n".join(
                    dialogue_parts
                )
            )

            context_payload[
                "blueprint_preview_dialogue"
            ] = preview_dialogue

        self.show_chat_media_progress(
            conversation_id,
            (
                "Подготавливаю Blueprint "
                "и промпты…"
                if prompt_preview.matched
                else (
                    "Подготавливаю "
                    "генерацию…"
                )
            ),
            6,
        )

        # YUMIKO_PROMPT_PREVIEW_LAST_TOPIC_B3_2
        emitted_kind = (
            "image"
            if prompt_preview.matched
            else context.kind
        )

        emitted_prompt = (
            prompt_preview.canonical_request
            if prompt_preview.matched
            else context.base_request
        )

        self.media_requested.emit(
            emitted_kind,
            emitted_prompt,
            context_payload,
        )

        return True


    @staticmethod
    def _extract_media_conversation_id(
        context_bundle: dict[str, object] | None,
    ) -> int | None:
        if not isinstance(context_bundle, dict):
            return None
        raw_value = context_bundle.get("conversation_id")
        try:
            return int(raw_value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _estimate_media_progress(message: str) -> int:
        clean = message.strip().lower()
        if not clean:
            return 0
        if "подготавливаю генерацию" in clean:
            return 6
        if "собираю обновлённый промпт" in clean or "собираю итоговый промпт" in clean:
            return 12
        if "освобождаю vram" in clean:
            return 18
        if "vram освобождена" in clean or "подготавливаю comfyui" in clean:
            return 26
        match = re.search(r"вариант\s+(\d+)\s*/\s*(\d+)", clean)
        if match:
            current = max(1, int(match.group(1)))
            total = max(current, int(match.group(2)))
            base = 35 + int(((current - 1) / total) * 40)
            if "отправляю" in clean:
                return min(78, base)
            if "генерирует" in clean:
                return min(94, base + 18)
        if "получено файлов" in clean or clean.startswith("готово"):
            return 100
        return 0

    def show_chat_media_progress(
        self,
        conversation_id: int | None,
        message: str,
        percent: int | None = None,
    ) -> None:
        if conversation_id is None:
            conversation_id = self.conversation_id
        self._chat_media_active_conversation_id = conversation_id
        raw_message = str(message).strip()
        self._chat_media_last_message = (
            translate_text(raw_message)
            if self._ui_is_english()
            else raw_message
        )
        if self.conversation_id != conversation_id:
            return
        self.media_progress_label.setText(self._chat_media_last_message)
        if percent is None:
            percent = self._estimate_media_progress(self._chat_media_last_message)
        self.media_progress_bar.setRange(0, 100)
        self.media_progress_bar.setValue(max(0, min(100, int(percent))))
        self.media_progress_frame.show()

    def _hide_chat_media_progress(
        self,
        force: bool = False,
        conversation_id: int | None = None,
    ) -> None:
        if not force and conversation_id is not None:
            if self._chat_media_active_conversation_id != conversation_id:
                return
        if (
            force
            or self.conversation_id == self._chat_media_active_conversation_id
            or conversation_id is None
        ):
            self.media_progress_frame.hide()
        self.media_progress_label.clear()
        self.media_progress_bar.setRange(0, 100)
        self.media_progress_bar.setValue(0)
        self._chat_media_last_message = ""
        self._chat_media_active_conversation_id = None

    def _restore_chat_media_progress_for_current_conversation(self) -> None:
        if (
            self._chat_media_active_conversation_id is not None
            and self.conversation_id == self._chat_media_active_conversation_id
            and self._chat_media_last_message
        ):
            self.media_progress_label.setText(self._chat_media_last_message)
            self.media_progress_bar.setValue(
                self._estimate_media_progress(self._chat_media_last_message)
            )
            self.media_progress_frame.show()
            return
        self.media_progress_frame.hide()

    def update_chat_media_progress(
        self,
        message: str,
        context_bundle: dict[str, object] | None = None,
    ) -> None:
        conversation_id = self._extract_media_conversation_id(context_bundle)
        self.show_chat_media_progress(
            conversation_id,
            message,
            self._estimate_media_progress(message),
        )

    def complete_chat_media_progress(
        self,
        context_bundle: dict[str, object] | None = None,
        message: str | None = None,
    ) -> None:
        conversation_id = self._extract_media_conversation_id(context_bundle)
        if conversation_id is None:
            conversation_id = self._chat_media_active_conversation_id
        resolved_message = message or self._localized("Done.", "Готово.")
        self.show_chat_media_progress(conversation_id, resolved_message, 100)
        QTimer.singleShot(
            1800,
            lambda cid=conversation_id: self._hide_chat_media_progress(
                conversation_id=cid
            ),
        )

    def fail_chat_media_progress(
        self,
        error: str,
        context_bundle: dict[str, object] | None = None,
    ) -> None:
        conversation_id = self._extract_media_conversation_id(context_bundle)
        self.show_chat_media_progress(
            conversation_id,
            self._localized(
                f"Generation error: {error}",
                f"Ошибка генерации: {error}",
            ),
            0,
        )

    def add_generated_media(
        self,
        kind: str,
        prompt: str,
        paths: list[str],
        context_bundle: dict[str, object] | None = None,
    ) -> None:
        if not paths:
            return
        requested_conversation_id = None
        if isinstance(context_bundle, dict):
            raw_conversation_id = context_bundle.get("conversation_id")
            try:
                requested_conversation_id = int(raw_conversation_id)
            except (TypeError, ValueError):
                requested_conversation_id = None
        conversation_id = (
            requested_conversation_id
            if requested_conversation_id is not None
            else self._ensure_conversation(prompt)
        )
        show_in_current_chat = self.conversation_id == conversation_id
        self.complete_chat_media_progress(
            context_bundle if isinstance(context_bundle, dict) else {"conversation_id": conversation_id},
            self._localized(
                f"Done. Files received: {len(paths)}",
                f"Готово. Получено файлов: {len(paths)}",
            ),
        )
        text = _generated_media_status(
            kind,
            len(paths),
            str(self.config.get("ui_language", "en")),
        )
        attachments = []
        import mimetypes
        for value in paths:
            path = Path(value)
            mime = mimetypes.guess_type(path.name)[0] or (
                "video/mp4" if kind == "video" else "image/png"
            )
            attachments.append(
                {
                    "original_name": path.name,
                    "stored_path": str(path),
                    "mime_type": mime,
                    "size_bytes": path.stat().st_size if path.is_file() else 0,
                }
            )

        if show_in_current_chat:
            self.messages.append({"role": "assistant", "content": text})
        message_id = self.chat_store.add_message(
            conversation_id,
            "assistant",
            text,
        )
        for attachment in attachments:
            self.chat_store.add_attachment(
                message_id=message_id,
                original_name=str(attachment["original_name"]),
                stored_path=str(attachment["stored_path"]),
                mime_type=str(attachment["mime_type"]),
                size_bytes=int(attachment["size_bytes"]),
            )
        if show_in_current_chat:
            self.add_message(
                "assistant",
                text,
                attachments=attachments,
            )
        self.conversations_changed.emit()

        if (
            kind == "image"
            and bool(
                self.config.get(
                    "media_auto_analyze_generated_images",
                    True,
                )
            )
            and bool(self.config.get("vision_enabled", True))
        ):
            self._generated_reaction_queue.append(
                {
                    "conversation_id": conversation_id,
                    "prompt": prompt,
                    "paths": list(paths),
                    "context_bundle": (
                        dict(context_bundle)
                        if isinstance(context_bundle, dict)
                        else {}
                    ),
                }
            )
            QTimer.singleShot(350, self._process_generated_reaction_queue)

    def _process_generated_reaction_queue(self) -> None:
        if self._generated_reaction_active:
            return
        if not self._generated_reaction_queue:
            return
        if self._busy:
            QTimer.singleShot(500, self._process_generated_reaction_queue)
            return

        job = self._generated_reaction_queue.pop(0)
        self._generated_reaction_active = True
        display_name = self._assistant_display_name()
        self.activity_label.setText(
            self._localized(
                f"{display_name} is reviewing the result…",
                f"{display_name} рассматривает результат…",
            )
        )

        worker = FunctionWorker(
            self.generated_media_reaction_service.analyze,
            str(job.get("prompt", "")),
            [str(value) for value in job.get("paths", [])],
            (
                dict(job.get("context_bundle", {}))
                if isinstance(job.get("context_bundle"), dict)
                else {}
            ),
            None,
        )
        worker._yumiko_conversation_id = int(
            job.get("conversation_id", 0) or 0
        )
        self._generated_reaction_workers.add(worker)
        worker.signals.result.connect(
            lambda result, active_worker=worker: (
                self._on_generated_media_reaction(
                    result,
                    active_worker._yumiko_conversation_id,
                )
            )
        )
        worker.signals.error.connect(
            lambda error, active_worker=worker: (
                self._on_generated_media_reaction_error(
                    error,
                    active_worker._yumiko_conversation_id,
                )
            )
        )
        worker.signals.finished.connect(
            lambda active_worker=worker: (
                self._finish_generated_media_reaction(active_worker)
            )
        )
        self.thread_pool.start(worker)

    def _on_generated_media_reaction(
        self,
        result: object,
        conversation_id: int,
    ) -> None:
        text = str(result).strip()
        if not text:
            return
        self.chat_store.add_message(
            conversation_id,
            "assistant",
            text,
        )
        if self.conversation_id == conversation_id:
            self.messages.append({"role": "assistant", "content": text})
            self.add_message("assistant", text)
        self.conversations_changed.emit()
        self.connection_changed.emit(True)

    def _on_generated_media_reaction_error(
        self,
        error: str,
        conversation_id: int,
    ) -> None:
        localized_error = _generated_reaction_error_text(
            error,
            str(self.config.get("ui_language", "en")),
        )
        text = self._localized(
            "The image is ready, but I couldn't review it automatically: "
            + localized_error,
            "Картинка готова, но я не смогла автоматически её рассмотреть: "
            + localized_error,
        )
        self.chat_store.add_message(
            conversation_id,
            "assistant",
            text,
        )
        if self.conversation_id == conversation_id:
            self.messages.append({"role": "assistant", "content": text})
            self.add_message("assistant", text)
        self.conversations_changed.emit()
        self.connection_changed.emit(False)

    def _finish_generated_media_reaction(self, worker: object) -> None:
        self._generated_reaction_workers.discard(worker)
        self._generated_reaction_active = False
        if not self._busy:
            self.activity_label.clear()
        QTimer.singleShot(100, self._process_generated_reaction_queue)

    def try_action_command(self, force: bool = False) -> bool:
        command = self.input.toPlainText().strip()
        if not command:
            return False
        if not force and not self.action_service.looks_like_action(command):
            return False

        proposal = self.action_service.propose(
            command,
            active_project_id=self.active_project_id,
        )
        if proposal is None:
            if force:
                QMessageBox.information(
                    self,
                    "Команда",
                    (
                        "Команда не распознана. Примеры:\n"
                        "Создай проект «Название»\n"
                        "Добавь задачу «Задача»\n"
                        "Запомни как правило: текст\n"
                        "Изучи тему «Тема»"
                    ),
                )
            return force

        conversation_id = self._ensure_conversation(command)
        if proposal.requires_confirmation:
            answer = QMessageBox.question(
                self,
                "Подтверди действие",
                f"{proposal.summary}?\n\nКоманда:\n{command}",
            )
            if answer != QMessageBox.Yes:
                self.action_service.cancel(
                    command,
                    proposal,
                    conversation_id,
                )
                self.input.clear()
                self._append_local_action_exchange(
                    conversation_id,
                    command,
                    "Действие отменено.",
                )
                return True

        try:
            result = self.action_service.execute(
                command,
                proposal,
                conversation_id,
            )
        except Exception as exc:
            result_text = f"Не удалось выполнить действие: {exc}"
        else:
            result_text = result.text
            self.action_data_changed.emit(result.changed)

        self.input.clear()
        self._append_local_action_exchange(
            conversation_id,
            command,
            result_text,
        )
        return True

    def _append_local_action_exchange(
        self,
        conversation_id: int,
        command: str,
        result: str,
    ) -> None:
        self.add_message("user", command)
        self.messages.append({"role": "user", "content": command})
        self.chat_store.add_message(conversation_id, "user", command)

        localized_result = (
            translate_text(result)
            if self._ui_is_english()
            else result
        )
        self.add_message("assistant", localized_result)
        self.messages.append(
            {"role": "assistant", "content": localized_result}
        )
        self.chat_store.add_message(
            conversation_id,
            "assistant",
            localized_result,
        )
        self.conversations_changed.emit()

    def refresh_proactive_settings(self) -> None:
        self._proactive_token += 1
        self._proactive_active = False
        if str(
            self.config.get(
                "proactive_output_mode",
                "voice",
            )
        ) != "text":
            self.proactive_timer.stop()
            return
        if not bool(
            self.config.get("proactive_enabled", True)
        ):
            self.proactive_timer.stop()
            return
        self._schedule_next_proactive_message()

    def _uses_proactive_interval(self) -> bool:
        return bool(
            self.config.get("proactive_use_interval", False)
        )

    def _schedule_next_proactive_message(self) -> None:
        self.proactive_timer.stop()
        if not bool(
            self.config.get("proactive_enabled", True)
        ):
            return

        if self._uses_proactive_interval():
            minimum = max(
                1,
                int(
                    self.config.get(
                        "proactive_min_minutes",
                        8,
                    )
                ),
            )
            maximum = max(
                minimum,
                int(
                    self.config.get(
                        "proactive_max_minutes",
                        25,
                    )
                ),
            )
            spread = maximum - minimum + 1
            delay_minutes = minimum + secrets.randbelow(spread)
            self.proactive_timer.start(
                delay_minutes * 60 * 1000
            )
            return

        check_seconds = max(
            10,
            int(
                self.config.get(
                    "proactive_random_check_seconds",
                    60,
                )
            ),
        )
        self.proactive_timer.start(check_seconds * 1000)

    def _on_proactive_timer(self) -> None:
        if not bool(
            self.config.get("proactive_enabled", True)
        ):
            return

        if self._uses_proactive_interval():
            self._start_proactive_message()
            return

        chance = max(
            1,
            min(
                100,
                int(
                    self.config.get(
                        "proactive_random_chance_percent",
                        4,
                    )
                ),
            ),
        )
        if secrets.randbelow(100) >= chance:
            self._schedule_next_proactive_message()
            return

        self._start_proactive_message()

    def _note_user_activity_for_proactive(self) -> None:
        if self._uses_proactive_interval():
            self._schedule_next_proactive_message()
            return

        # User messages do not reset the independent random heartbeat.
        if not self.proactive_timer.isActive():
            self._schedule_next_proactive_message()

    def _in_proactive_quiet_hours(self) -> bool:
        if not bool(
            self.config.get(
                "proactive_quiet_hours_enabled",
                False,
            )
        ):
            return False

        hour = datetime.now().hour
        start = int(
            self.config.get("proactive_quiet_start", 1)
        ) % 24
        end = int(
            self.config.get("proactive_quiet_end", 9)
        ) % 24

        if start == end:
            return True
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _can_start_proactive_message(self) -> bool:
        if not bool(
            self.config.get("proactive_enabled", True)
        ):
            return False
        if self._busy or self._proactive_active:
            return False
        if self._generated_reaction_active:
            return False
        if self._chat_media_active_conversation_id is not None:
            return False
        if self._history_load_items:
            return False
        selected_model = str(
            self.config.get("selected_model", "")
        ).strip()
        if selected_model not in self.available_models:
            return False
        if self._in_proactive_quiet_hours():
            return False
        if self.conversation_id is None:
            return False
        return bool(self.messages)

    def _start_proactive_message(self) -> None:
        if not self._can_start_proactive_message():
            self._schedule_next_proactive_message()
            return

        conversation_id = self.conversation_id
        if conversation_id is None:
            self._schedule_next_proactive_message()
            return

        self._proactive_active = True
        self._proactive_token += 1
        token = self._proactive_token

        worker = FunctionWorker(
            self._generate_proactive_message,
        )
        worker.signals.result.connect(
            lambda result,
            cid=conversation_id,
            active_token=token: self._on_proactive_result(
                result,
                cid,
                active_token,
            )
        )
        worker.signals.error.connect(
            lambda _error,
            active_token=token: self._on_proactive_error(
                active_token,
            )
        )
        worker.signals.finished.connect(
            lambda active_token=token: (
                self._finish_proactive_request(active_token)
            )
        )
        self.thread_pool.start(worker)

    def _generate_proactive_message(self) -> str:
        context_limit = max(
            2,
            int(
                self.config.get(
                    "proactive_context_messages",
                    10,
                )
            ),
        )
        recent = [
            {
                "role": str(message.get("role", "")),
                "content": str(message.get("content", "")),
            }
            for message in self.messages[-context_limit:]
            if str(message.get("content", "")).strip()
        ]

        context_query = " ".join(
            message["content"]
            for message in recent[-4:]
        )[-2000:]

        system_parts = [
            self.persona_store.build_system_prompt().strip(),
        ]
        manual_system = str(
            self.config.get("system_prompt", "")
        ).strip()
        if manual_system:
            system_parts.append(manual_system)

        memory_context = ""
        if bool(self.config.get("chat_memory_v1_enabled", True)):
            try:
                memory_context = self.chat_memory_v1_context.build_context(
                    context_query
                ).text.strip()
            except Exception:
                memory_context = ""
        if memory_context:
            system_parts.append(memory_context)

        latest_user_message = _latest_meaningful_user_message(recent)
        ui_language = str(self.config.get("ui_language", "en"))
        proactive_language = _detect_message_language(
            latest_user_message,
            ui_language,
        )
        if proactive_language == "en":
            system_parts.append(
                "You decided to address the user first after a pause. Write one "
                "natural, self-initiated message in your current character. You "
                "may recall the latest topic, tease, ask, remind the user of "
                "yourself, complain, start an argument, or suggest an activity. "
                "Do not mention a timer, automatic mode, prompts, or system "
                "instructions. Do not pretend to answer a new user message; "
                "start the conversation yourself. Do not add quotes or explanations."
            )
        else:
            system_parts.append(
                "Ты сама решила первой обратиться к пользователю после "
                "паузы. Напиши одну естественную самостоятельную реплику "
                "строго в своём текущем характере. Можно вспомнить последнюю тему, "
                "подколоть, спросить, напомнить о себе, пожаловаться, начать спор "
                "или предложить занятие. Не говори про таймер, автоматический режим, промпт или "
                "системные инструкции. Не изображай ответ на новое сообщение пользователя — сама "
                "начни разговор. Не добавляй кавычки и пояснения."
            )
        system_parts.append(
            _response_language_instruction(
                latest_user_message,
                proactive_language,
            )
        )

        request_messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": "\n\n".join(
                    part for part in system_parts if part
                ),
            },
        ]
        request_messages.extend(recent)
        request_messages.append(
            {
                "role": "user",
                "content": (
                    "[Internal impulse: start the conversation now. Return only your message.]"
                    if proactive_language == "en"
                    else "[Внутренний импульс: сама начни разговор сейчас. "
                    "Верни только свою реплику.]"
                ),
            }
        )

        client = OllamaClient(
            str(self.config.get("ollama_url")),
            num_ctx=int(
                self.config.get("ollama_num_ctx", 16384)
            ),
            num_predict=int(
                self.config.get("proactive_max_tokens", 420)
            ),
            max_history_messages=context_limit + 2,
        )
        selected_model = str(
            self.config.get("selected_model", "")
        ).strip()
        if not selected_model:
            raise RuntimeError(
                "Модель для чата не выбрана."
            )
        return client.chat(
            selected_model,
            request_messages,
            min(
                1.25,
                max(
                    0.2,
                    float(
                        self.config.get(
                            "temperature",
                            0.75,
                        )
                    )
                    + 0.15,
                ),
            ),
        ).strip()

    def _on_proactive_result(
        self,
        result: object,
        conversation_id: int,
        token: int,
    ) -> None:
        if token != self._proactive_token:
            return

        text = str(result).strip()
        if not text:
            return

        self.chat_store.add_message(
            conversation_id,
            "assistant",
            text,
        )
        if self.conversation_id == conversation_id:
            self.messages.append(
                {
                    "role": "assistant",
                    "content": text,
                }
            )
            self.add_message("assistant", text)
        self.conversations_changed.emit()
        self.proactive_message_created.emit(text)

    def _on_proactive_error(self, token: int) -> None:
        if token != self._proactive_token:
            return
        return

    def _finish_proactive_request(self, token: int) -> None:
        if token != self._proactive_token:
            return
        self._proactive_active = False
        self._schedule_next_proactive_message()

    def send_message(self) -> None:
        typed_text = self.input.toPlainText().strip()
        has_images = bool(self.pending_images)
        text_model = str(
            self.config.get("selected_model", "")
        ).strip()

        if not typed_text and not has_images:
            return

        self._note_user_activity_for_proactive()

        if (
            typed_text
            and not has_images
            and self.try_media_command()
        ):
            return

        if typed_text and not has_images:
            self.media_context_service.note_non_media(
                self.conversation_id
            )

        if (
            typed_text
            and not has_images
            and self.try_action_command(
                force=typed_text.casefold().startswith("/do ")
            )
        ):
            return

        if not text_model:
            QMessageBox.warning(
                self,
                "Модель не выбрана",
                "Выбери установленную модель в списке сверху.",
            )
            return

        if text_model not in self.available_models:
            QMessageBox.warning(
                self,
                "Модель не найдена",
                (
                    "На текущем сервере Ollama нет выбранной модели:\n"
                    f"{text_model}\n\n"
                    "Выбери другую модель или обнови список."
                ),
            )
            return

        if has_images and not bool(
            self.config.get("vision_enabled", True)
        ):
            QMessageBox.warning(
                self,
                "Vision",
                "Анализ изображений отключён в Settings → Vision.",
            )
            return

        request_model = text_model
        if has_images:
            request_model = self._resolve_vision_model()
            if not request_model:
                QMessageBox.warning(
                    self,
                    "Vision-модель не установлена",
                    (
                        "Ни основная, ни явно заданная резервная "
                        "Vision-модель не найдена на текущем сервере.\n\n"
                        "Укажи модели в Settings → Vision и обнови список."
                    ),
                )
                return

        message_text = typed_text
        if not message_text and has_images:
            message_text = "Опиши изображение и обрати внимание на важные детали."

        first_title = typed_text
        if not first_title and self.pending_images:
            first_title = f"Изображение: {self.pending_images[0].name}"

        conversation_id = self._ensure_conversation(first_title)
        max_mb = int(self.config.get("vision_max_image_mb", 20))

        saved_attachments: list[ImageAttachment] = []
        try:
            for path in self.pending_images:
                saved_attachments.append(
                    self.image_store.save_for_conversation(
                        path,
                        conversation_id,
                        max_mb=max_mb,
                    )
                )
        except Exception as exc:
            QMessageBox.warning(self, "Изображения", str(exc))
            return

        attachment_payloads = [
            {
                "original_name": attachment.original_name,
                "stored_path": attachment.stored_path,
                "mime_type": attachment.mime_type,
                "size_bytes": attachment.size_bytes,
            }
            for attachment in saved_attachments
        ]

        self.input.clear()
        self.clear_pending_images()
        self.add_message(
            "user",
            message_text,
            attachments=attachment_payloads,
        )

        self.messages.append(
            {"role": "user", "content": message_text}
        )
        message_id = self.chat_store.add_message(
            conversation_id,
            "user",
            message_text,
        )
        for attachment in saved_attachments:
            self.chat_store.add_attachment(
                message_id=message_id,
                original_name=attachment.original_name,
                stored_path=attachment.stored_path,
                mime_type=attachment.mime_type,
                size_bytes=attachment.size_bytes,
            )
        self.conversations_changed.emit()

        # Chat Memory V1 is the sole automatic personal-memory writer.
        # Legacy MemoryStore.auto_capture is intentionally not called here.

        request_messages: list[dict[str, Any]] = []

        prompt_writer_context = self.prompt_writer.build_context(
            message_text,
            brain_store=self.brain_store,
        ).strip()
        prompt_writer_mode = bool(prompt_writer_context)
        self._active_prompt_writer_request = (
            message_text if prompt_writer_mode else ""
        )

        memory_context = ""
        if bool(self.config.get("chat_memory_v1_enabled", True)):
            try:
                memory_context = self.chat_memory_v1_context.build_context(
                    message_text
                ).text.strip()
            except Exception:
                memory_context = ""

        # Prompt-writing mode keeps persona/raw Brain/project/documents out of
        # the prompt builder, but it may use relevant saved user memory as
        # internal style/context guidance.
        if prompt_writer_mode:
            system_parts = [prompt_writer_context]
            if memory_context:
                system_parts.append(
                    "[RELEVANT USER MEMORY — READ ONLY]\n"
                    + memory_context
                    + "\nUse this only as internal guidance. Do not mention or dump memory."
                )
        else:
            system_parts = [
                self.persona_store.build_system_prompt().strip()
            ]

            manual_system = str(
                self.config.get("system_prompt", "")
            ).strip()
            if manual_system:
                system_parts.append(manual_system)

            if memory_context:
                system_parts.append(memory_context)

            if bool(self.config.get("brain_enabled", True)):
                brain_context = self.brain_store.as_context(
                    message_text,
                    limit=int(self.config.get("brain_context_limit", 6)),
                    max_chars=int(self.config.get("brain_context_chars", 5000)),
                ).strip()
                if brain_context:
                    system_parts.append(brain_context)

            if self.active_project_id is not None:
                project_context = self.project_store.as_context(
                    self.active_project_id
                ).strip()
                if project_context:
                    system_parts.append(project_context)

                project_brain_context = self.project_brain.as_context(
                    self.active_project_id,
                    message_text,
                ).strip()
                if project_brain_context:
                    system_parts.append(
                        project_brain_context
                    )

            if bool(
                self.config.get("documents_rag_enabled", True)
            ):
                document_context = self.document_store.as_context(
                    query=message_text,
                    limit=int(
                        self.config.get("documents_context_limit", 4)
                    ),
                    max_chars=int(
                        self.config.get("documents_context_chars", 6000)
                    ),
                ).strip()
                if document_context:
                    system_parts.append(document_context)

        if has_images:
            system_parts.append(
                (
                    ""
                )
            )

        system_parts = self.context_intelligence.compact_parts(
            message_text,
            system_parts,
        )
        system_parts.append(
            _response_language_instruction(
                message_text,
                self.config.get("ui_language", "en"),
            )
        )
        combined_system = "\n\n".join(
            part for part in system_parts if part
        )
        if combined_system:
            request_messages.append(
                {"role": "system", "content": combined_system}
            )

        request_messages.extend(
            {
                "role": message["role"],
                "content": message["content"],
            }
            for message in self.messages[:-1]
        )

        current_message: dict[str, Any] = {
            "role": "user",
            "content": message_text,
        }
        if saved_attachments:
            current_message["images"] = [
                self.image_store.encode_base64(
                    attachment.stored_path
                )
                for attachment in saved_attachments
            ]
        request_messages.append(current_message)

        web_query = ""
        if (
            not has_images
            and bool(self.config.get("web_search_enabled", True))
        ):
            web_query = self.web_search.extract_query(message_text)

        self.cancel_event.clear()
        if has_images:
            self._set_busy("Смотрю изображение")
        elif web_query:
            self._set_busy("Ищу в интернете")
        else:
            display_name = self._assistant_display_name()
            self._set_busy(
                self._localized(
                    f"{display_name} is thinking",
                    f"{display_name} думает",
                )
            )

        worker = FunctionWorker(
            self._chat_request,
            request_model,
            request_messages,
            float(self.config.get("temperature", 0.75)),
            web_query,
            self.cancel_event,
        )
        worker.signals.result.connect(self._on_reply)
        worker.signals.error.connect(self._on_reply_error)
        worker.signals.finished.connect(self._finish_request)
        self._chat_memory_pending_turn = (
            conversation_id,
            message_id,
            request_model,
        )
        self.thread_pool.start(worker)

    def _chat_request(
        self,
        model: str,
        request_messages: list[dict[str, Any]],
        temperature: float,
        web_query: str,
        cancel_event: Event,
    ) -> dict[str, object]:
        enriched = [dict(message) for message in request_messages]
        bundle: WebSearchBundle | None = None
        if cancel_event.is_set():
            raise RuntimeError(CANCELLED_MESSAGE)

        if web_query:
            bundle = self.web_search.build_context(
                query=web_query,
                provider=str(
                    self.config.get(
                        "web_search_provider",
                        "duckduckgo",
                    )
                ),
                brave_api_key=str(
                    self.config.get("brave_api_key", "")
                ),
                count=int(
                    self.config.get("web_search_results", 5)
                ),
                fetch_pages=int(
                    self.config.get("web_fetch_pages", 3)
                ),
                timeout=int(
                    self.config.get("web_timeout", 15)
                ),
                max_chars=int(
                    self.config.get("web_context_chars", 12000)
                ),
            )

            if cancel_event.is_set():
                raise RuntimeError(CANCELLED_MESSAGE)

            if (
                enriched
                and enriched[0].get("role") == "system"
            ):
                enriched[0]["content"] = (
                    str(enriched[0].get("content", ""))
                    + "\n\n"
                    + bundle.context
                ).strip()
            else:
                enriched.insert(
                    0,
                    {
                        "role": "system",
                        "content": bundle.context,
                    },
                )

        answer = self.client().chat(
            model,
            enriched,
            temperature,
            cancel_event=cancel_event,
        )
        return {
            "text": answer,
            "sources": list(bundle.sources) if bundle else [],
        }

    def _on_reply(self, result: object) -> None:
        sources: list[SearchResult] = []
        if isinstance(result, dict):
            text = str(result.get("text", "")).strip()
            raw_sources = result.get("sources", [])
            if isinstance(raw_sources, list):
                sources = [
                    source for source in raw_sources
                    if isinstance(source, SearchResult)
                ]
        else:
            text = str(result).strip()

        if not text:
            text = "Модель вернула пустой ответ."

        active_prompt_request = self._active_prompt_writer_request.strip()
        if active_prompt_request:
            integrity = self.prompt_integrity_guard.protect(
                text,
                source=active_prompt_request,
                fallback=active_prompt_request,
                log_name="last_yumiko_chat_prompt_integrity.json",
            )
            text = integrity.text

        if sources:
            source_lines = ["", "Источники:"]
            for index, source in enumerate(sources, start=1):
                source_lines.append(
                    f"[{index}] {source.title} — {source.url}"
                )
            text += "\n" + "\n".join(source_lines)

        prompt = ""
        for message in reversed(self.messages):
            if message.get("role") == "user":
                prompt = str(message.get("content", ""))
                break

        self.messages.append({"role": "assistant", "content": text})
        assistant_message_id = None
        if self.conversation_id is not None:
            assistant_message_id = self.chat_store.add_message(
                self.conversation_id,
                "assistant",
                text,
            )
            self.conversations_changed.emit()

        feedback_context = None
        if prompt and assistant_message_id is not None:
            feedback_context = {
                "prompt": prompt,
                "response": text,
                "conversation_id": self.conversation_id,
                "message_id": assistant_message_id,
                "verdict": self.dataset_store.verdict_for_message(assistant_message_id),
            }
        self.add_message("assistant", text, feedback_context=feedback_context)
        self.connection_changed.emit(True)
        self._start_chat_memory_v1_decision(assistant_message_id)

        if self.chat_voice_check.isChecked():
            self.speak_chat_message(
                text,
                automatic=True,
            )

    def _on_reply_error(self, error: str) -> None:
        self._chat_memory_pending_turn = None
        self._active_prompt_writer_request = ""
        if error == CANCELLED_MESSAGE:
            self.add_message(
                "assistant",
                self._localized(
                    "Generation stopped.",
                    "Генерация остановлена.",
                ),
            )
            return
        self.connection_changed.emit(False)
        self.add_message(
            "assistant",
            self._localized(
                f"Ollama error: {error}",
                f"Ошибка Ollama: {error}",
            ),
        )

    def _start_chat_memory_v1_decision(
        self,
        assistant_message_id: int | None,
    ) -> None:
        pending = self._chat_memory_pending_turn
        self._chat_memory_pending_turn = None
        if (
            not bool(self.config.get("chat_memory_v1_enabled", True))
            or pending is None
            or assistant_message_id is None
        ):
            return
        conversation_id, user_message_id, model = pending
        worker = FunctionWorker(
            self.chat_memory_v1_decision.decide_and_apply,
            ollama_client=self.client(),
            model=model,
            source_chat_id=conversation_id,
            user_message_id=user_message_id,
            assistant_message_id=int(assistant_message_id),
        )
        self._chat_memory_decision_workers.add(worker)
        worker.signals.finished.connect(
            lambda active=worker: self._chat_memory_decision_workers.discard(active)
        )
        self.thread_pool.start(worker)

    def stop_generation(self) -> None:
        if not self._busy:
            return
        self.cancel_event.set()
        self.stop_button.setEnabled(False)
        self.activity_label.setText(
            self._localized(
                "Stopping request…",
                "Останавливаю запрос…",
            )
        )

    def _set_busy(self, activity: str) -> None:
        self._busy = True
        self._activity_base = activity
        self._activity_step = 0
        self.send_button.setEnabled(False)
        self.attach_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.new_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.stop_button.show()
        self.activity_timer.start()
        self._animate_activity()

    def _animate_activity(self) -> None:
        if not self._busy:
            return
        dots = "." * (self._activity_step % 4)
        self._activity_step += 1
        self.activity_label.setText(self._activity_base + dots)

    def _finish_request(self) -> None:
        self._active_prompt_writer_request = ""
        self._busy = False
        self.activity_timer.stop()
        self.cancel_event.clear()
        self.activity_label.clear()
        self.stop_button.hide()
        self.stop_button.setEnabled(True)
        self.send_button.setEnabled(True)
        self.attach_button.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self.new_button.setEnabled(True)
        self.send_button.setText("Отправить")

    def add_message(
        self,
        role: str,
        text: str,
        attachments: list[dict[str, object]] | None = None,
        feedback_context: dict[str, object] | None = None,
        defer_layout: bool = False,
    ) -> ChatBubble:
        bubble = ChatBubble(
            role,
            text,
            attachments=attachments,
            feedback_enabled=feedback_context is not None,
            feedback_value=(
                str(feedback_context.get("verdict", ""))
                if feedback_context else ""
            ),
            defer_reflow=defer_layout,
            assistant_name=self._assistant_display_name(),
        )
        if feedback_context is not None:
            bubble.feedback_requested.connect(
                lambda verdict, context=dict(feedback_context), target=bubble: (
                    self._save_feedback(verdict, context, target)
                )
            )
        if role == "user":
            bubble.retry_requested.connect(
                self._retry_user_message
            )
        elif role == "assistant":
            bubble.speak_requested.connect(
                lambda value: self.speak_chat_message(
                    value,
                    automatic=False,
                )
            )
        alignment = Qt.AlignRight if role == "user" else Qt.AlignLeft
        self.messages_layout.insertWidget(
            self.messages_layout.count() - 1,
            bubble,
            0,
            alignment,
        )
        if not defer_layout:
            QTimer.singleShot(0, bubble._update_text_height)
            QTimer.singleShot(0, self._relayout_messages)
            QTimer.singleShot(20, self._scroll_to_bottom)
        return bubble

    def _retry_user_message(
        self,
        text: str,
        attachments: object,
    ) -> None:
        if self._busy:
            self.activity_label.setText(
                self._localized(
                    "Wait for the current response or stop it first.",
                    "Сначала дождись текущего ответа или останови его.",
                )
            )
            return

        clean_text = str(text).strip()
        image_paths: list[Path] = []
        missing_names: list[str] = []

        raw_attachments = (
            attachments
            if isinstance(attachments, list)
            else []
        )
        for item in raw_attachments:
            if not isinstance(item, dict):
                continue

            mime_type = str(
                item.get("mime_type", "")
            ).casefold()
            stored_path = Path(
                str(item.get("stored_path", ""))
            )
            original_name = str(
                item.get("original_name", stored_path.name)
            )

            if not mime_type.startswith("image/"):
                continue
            if stored_path.is_file():
                image_paths.append(stored_path)
            else:
                missing_names.append(original_name)

        self.input.setPlainText(clean_text)
        self.clear_pending_images()
        if image_paths:
            self.add_pending_images(image_paths)

        if missing_names:
            self.activity_label.setText(
                self._localized(
                    "Previous attachments were not found: ",
                    "Не найдены старые вложения: ",
                )
                + ", ".join(missing_names[:3])
            )

        if not clean_text and not self.pending_images:
            self.activity_label.setText(
                self._localized(
                    "There is nothing left to send in this message.",
                    "В этом сообщении больше нечего отправлять.",
                )
            )
            return

        self.input.setFocus()
        QTimer.singleShot(0, self.send_message)

    def _save_feedback(
        self,
        verdict: str,
        context: dict[str, object],
        bubble: ChatBubble,
    ) -> None:
        try:
            self.dataset_store.upsert_feedback(
                prompt=str(context.get("prompt", "")),
                response=str(context.get("response", "")),
                verdict=verdict,
                source_conversation_id=(
                    int(context["conversation_id"])
                    if context.get("conversation_id") is not None else None
                ),
                source_message_id=(
                    int(context["message_id"])
                    if context.get("message_id") is not None else None
                ),
            )
        except Exception as exc:
            QMessageBox.warning(self, "Dataset", str(exc))
            return
        context["verdict"] = verdict
        bubble.set_feedback(verdict)
        self.dataset_changed.emit()

    def _relayout_messages(self) -> None:
        self.messages_layout.invalidate()
        self.messages_layout.activate()
        required_height = self.messages_layout.sizeHint().height()
        self.messages_host.setMinimumHeight(
            max(0, required_height)
        )
        self.messages_host.updateGeometry()
        widget = self.scroll.widget()
        if widget is not None:
            widget.updateGeometry()

    def _scroll_to_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

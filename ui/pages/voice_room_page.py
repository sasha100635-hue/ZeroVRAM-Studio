from __future__ import annotations

from datetime import datetime
from pathlib import Path
import secrets
import time

from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from app.paths import VOICE_TMP_DIR
from services.memory_store import MemoryStore
from services.ollama_client import OllamaClient
from services.persona_store import PersonaStore
from services.speech_to_text_service import (
    SpeechToTextService,
)
from services.text_to_speech_service import (
    TextToSpeechService,
)
from services.voice_audio_service import (
    MicrophoneRecorder,
    list_output_devices,
    play_test_tone,
    stop_all_audio,
)
from services.voice_room_session import (
    VoiceRoomSession,
)
from ui.pages.base_page import BasePage
from ui.workers import FunctionWorker


class VoiceTextComposer(QPlainTextEdit):
    send_requested = Signal()

    def keyPressEvent(
        self,
        event: QKeyEvent,
    ) -> None:
        is_enter = event.key() in (
            Qt.Key_Return,
            Qt.Key_Enter,
        )
        shift_pressed = bool(
            event.modifiers() & Qt.ShiftModifier
        )

        if is_enter and not shift_pressed:
            event.accept()
            self.send_requested.emit()
            return

        super().keyPressEvent(event)


class VoiceRoomPage(BasePage):
    status_message = Signal(str)

    def __init__(
        self,
        config: AppConfig,
        persona_store: PersonaStore,
        memory_store: MemoryStore,
    ) -> None:
        super().__init__(
            "Голосовая комната",
            (
                "Отдельный разговор голосом. "
                "Ничего не записывается в обычные чаты."
            ),
        )
        self.config = config
        self.persona_store = persona_store
        self.memory_store = memory_store
        self.thread_pool = QThreadPool.globalInstance()

        self.session = VoiceRoomSession(
            max_messages=int(
                config.get(
                    "voice_history_messages",
                    12,
                )
            )
        )
        self.recorder = MicrophoneRecorder(
            int(
                config.get(
                    "voice_record_sample_rate",
                    16000,
                )
            )
        )
        self.stt = self._make_stt()
        self.tts = self._make_tts()
        self._busy = False
        self._busy_reason = ""
        self._models_preparing = False
        self._pending_typed_messages: list[str] = []
        self._recording = False
        self._speaking = False
        self._proactive_active = False

        self.proactive_timer = QTimer(self)
        self.proactive_timer.setSingleShot(True)
        self.proactive_timer.timeout.connect(
            self._on_proactive_timer
        )

        self._build_ui()
        self.refresh_settings()

    def _build_ui(self) -> None:
        self.voice_scroll = QScrollArea()
        self.voice_scroll.setWidgetResizable(True)
        self.voice_scroll.setFrameShape(QFrame.NoFrame)
        self.voice_scroll.setObjectName("VoiceRoomScroll")
        self.voice_scroll.viewport().setStyleSheet(
            "background: transparent;"
        )

        self.voice_scroll_host = QWidget()
        self.voice_scroll_host.setObjectName(
            "VoiceRoomScrollHost"
        )
        self.voice_scroll_layout = QVBoxLayout(
            self.voice_scroll_host
        )
        self.voice_scroll_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        self.voice_scroll_layout.setSpacing(12)

        self.voice_scroll.setWidget(
            self.voice_scroll_host
        )
        self.content_layout.addWidget(
            self.voice_scroll,
            1,
        )

        info = QFrame()
        info.setObjectName("VoiceRoomCard")
        info_layout = QVBoxLayout(info)

        self.room_status = QLabel(
            "Голосовая комната готова."
        )
        self.room_status.setObjectName(
            "VoiceRoomStatus"
        )
        self.room_status.setWordWrap(True)

        privacy = QLabel(
            "Временная история хранится только в "
            "оперативной памяти: без базы чатов, Dataset "
            "и автозаписи в память."
        )
        privacy.setObjectName("Muted")
        privacy.setWordWrap(True)

        info_layout.addWidget(self.room_status)
        info_layout.addWidget(privacy)
        self.voice_scroll_layout.addWidget(info)

        controls = QFrame()
        controls.setObjectName("VoiceRoomCard")
        controls_layout = QVBoxLayout(controls)

        self.mic_button = QPushButton(
            "🎙  Удерживай и говори"
        )
        self.mic_button.setObjectName(
            "VoiceMicButton"
        )
        self.mic_button.setMinimumHeight(92)
        self.mic_button.pressed.connect(
            self.start_recording
        )
        self.mic_button.released.connect(
            self.stop_recording
        )
        controls_layout.addWidget(
            self.mic_button
        )

        typed_card = QFrame()
        typed_card.setObjectName("VoiceTypedCard")
        typed_layout = QVBoxLayout(typed_card)
        typed_layout.setContentsMargins(
            12,
            12,
            12,
            12,
        )
        typed_layout.setSpacing(8)

        typed_title = QLabel(
            "Не можешь говорить — напиши"
        )
        typed_title.setObjectName(
            "VoiceTypedTitle"
        )

        typed_hint = QLabel(
            "Enter — отправить и услышать ответ. "
            "Shift+Enter — новая строка. "
            "Текст остаётся только в этой временной комнате."
        )
        typed_hint.setObjectName("Muted")
        typed_hint.setWordWrap(True)

        self.typed_input = VoiceTextComposer()
        self.typed_input.setObjectName(
            "VoiceTypedInput"
        )
        self.typed_input.setPlaceholderText(
            "Напиши Юмико сообщение…"
        )
        self.typed_input.setMinimumHeight(92)
        self.typed_input.setMaximumHeight(180)
        self.typed_input.send_requested.connect(
            self.send_typed_message
        )

        typed_actions = QHBoxLayout()
        typed_actions.addStretch(1)

        self.clear_typed_button = QPushButton(
            "Очистить поле"
        )
        self.send_typed_button = QPushButton(
            "Отправить и услышать ответ"
        )
        self.send_typed_button.setObjectName(
            "PrimaryButton"
        )

        self.clear_typed_button.clicked.connect(
            self.typed_input.clear
        )
        self.send_typed_button.clicked.connect(
            self.send_typed_message
        )

        typed_actions.addWidget(
            self.clear_typed_button
        )
        typed_actions.addWidget(
            self.send_typed_button
        )

        typed_layout.addWidget(typed_title)
        typed_layout.addWidget(typed_hint)
        typed_layout.addWidget(self.typed_input)
        typed_layout.addLayout(typed_actions)
        controls_layout.addWidget(typed_card)

        row = QHBoxLayout()

        self.voice_preset = QComboBox()
        self.voice_preset.addItem(
            "Аниме-lite — Baya, выше тон",
            "anime",
        )
        self.voice_preset.addItem(
            "Мягкий — Baya",
            "soft",
        )
        self.voice_preset.addItem(
            "Спокойный — Xenia",
            "calm",
        )
        preset = str(
            self.config.get(
                "voice_preset",
                "anime",
            )
        )
        index = self.voice_preset.findData(
            preset
        )
        self.voice_preset.setCurrentIndex(
            max(0, index)
        )
        self.voice_preset.currentIndexChanged.connect(
            self._apply_preset
        )

        self.rate_spin = QSpinBox()
        self.rate_spin.setRange(80, 130)
        self.rate_spin.setValue(
            int(
                self.config.get(
                    "voice_playback_rate_percent",
                    110,
                )
            )
        )
        self.rate_spin.setSuffix("% тон/скорость")

        row.addWidget(QLabel("Голос"))
        row.addWidget(self.voice_preset, 1)
        row.addWidget(self.rate_spin)
        controls_layout.addLayout(row)

        output_row = QHBoxLayout()
        self.output_device_combo = QComboBox()
        self.output_device_combo.setMinimumWidth(420)
        self.output_device_combo.setToolTip(
            "Куда Юмико будет выводить голос. "
            "Звук Windows и игры не переключается."
        )
        self.refresh_output_devices_button = QPushButton(
            "Обновить устройства"
        )
        self.test_output_button = QPushButton(
            "Тест выхода"
        )
        self.test_output_button.setToolTip(
            "Проиграть короткий сигнал без Silero и Ollama"
        )
        self.test_output_button.clicked.connect(
            self.test_selected_output
        )
        self.refresh_output_devices_button.clicked.connect(
            lambda: self.reload_output_devices(
                show_status=True
            )
        )
        self.output_device_combo.currentIndexChanged.connect(
            self._on_output_device_changed
        )
        output_row.addWidget(QLabel("Вывод звука"))
        output_row.addWidget(
            self.output_device_combo,
            1,
        )
        output_row.addWidget(
            self.refresh_output_devices_button
        )
        output_row.addWidget(
            self.test_output_button
        )
        controls_layout.addLayout(output_row)
        self.reload_output_devices()

        options = QHBoxLayout()

        self.background_check = QCheckBox(
            "Фоновая случайная болтовня"
        )
        self.background_check.setChecked(
            bool(
                self.config.get(
                    "voice_background_enabled",
                    True,
                )
            )
        )

        self.transcript_check = QCheckBox(
            "Показывать временный текст"
        )
        self.transcript_check.setChecked(
            bool(
                self.config.get(
                    "voice_show_transcript",
                    False,
                )
            )
        )
        self.transcript_check.toggled.connect(
            self._toggle_transcript
        )

        options.addWidget(
            self.background_check
        )
        options.addWidget(
            self.transcript_check
        )
        options.addStretch(1)
        controls_layout.addLayout(options)

        action_row = QHBoxLayout()
        self.prepare_button = QPushButton(
            "Подготовить модели"
        )
        self.test_button = QPushButton(
            "Проверить голос"
        )
        self.stop_button = QPushButton(
            "Остановить звук"
        )
        self.clear_button = QPushButton(
            "Очистить комнату"
        )
        self.save_button = QPushButton(
            "Сохранить голос"
        )
        self.save_button.setObjectName(
            "PrimaryButton"
        )

        self.prepare_button.clicked.connect(
            self.prepare_models
        )
        self.test_button.clicked.connect(
            self.test_voice
        )
        self.stop_button.clicked.connect(
            self.stop_audio
        )
        self.clear_button.clicked.connect(
            self.clear_room
        )
        self.save_button.clicked.connect(
            self.save_voice_settings
        )

        for button in (
            self.prepare_button,
            self.test_button,
            self.stop_button,
            self.clear_button,
            self.save_button,
        ):
            action_row.addWidget(button)
        controls_layout.addLayout(action_row)

        self.voice_scroll_layout.addWidget(controls)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setObjectName(
            "VoiceTranscript"
        )
        self.transcript.setPlaceholderText(
            "Текст голосовой комнаты временный "
            "и не сохраняется."
        )
        self.transcript.setVisible(
            self.transcript_check.isChecked()
        )
        self.transcript.setMinimumHeight(220)
        self.voice_scroll_layout.addWidget(
            self.transcript,
        )
        self.voice_scroll_layout.addStretch(1)

    def _make_stt(self) -> SpeechToTextService:
        return SpeechToTextService(
            model_name=str(
                self.config.get(
                    "voice_stt_model",
                    "base",
                )
            ),
            device=str(
                self.config.get(
                    "voice_stt_device",
                    "cpu",
                )
            ),
            compute_type=str(
                self.config.get(
                    "voice_stt_compute_type",
                    "int8",
                )
            ),
        )

    def _make_tts(self) -> TextToSpeechService:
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

    def _set_status(self, text: str) -> None:
        self.room_status.setText(text)
        self.status_message.emit(text)

    def _toggle_transcript(
        self,
        visible: bool,
    ) -> None:
        self.transcript.setVisible(visible)

    def reload_output_devices(
        self,
        show_status: bool = False,
    ) -> None:
        selected_key = str(
            self.config.get(
                "voice_output_device_key",
                "",
            )
        ).strip()

        self.output_device_combo.blockSignals(True)
        self.output_device_combo.clear()
        try:
            devices = list_output_devices()
        except Exception as exc:
            self.output_device_combo.addItem(
                "Устройства недоступны",
                selected_key,
            )
            self.output_device_combo.setEnabled(False)
            self.refresh_output_devices_button.setEnabled(
                True
            )
            self.output_device_combo.blockSignals(False)
            if show_status:
                self._set_status(
                    f"Не удалось получить устройства: {exc}"
                )
            return

        self.output_device_combo.setEnabled(True)
        for device in devices:
            self.output_device_combo.addItem(
                str(device.get("label", "")),
                str(device.get("key", "")),
            )

        selected_index = (
            self.output_device_combo.findData(
                selected_key
            )
        )
        if selected_index < 0 and selected_key:
            missing_name = (
                selected_key.split("||", 1)[-1]
            )
            self.output_device_combo.addItem(
                f"Недоступно: {missing_name}",
                selected_key,
            )
            selected_index = (
                self.output_device_combo.count() - 1
            )

        self.output_device_combo.setCurrentIndex(
            max(0, selected_index)
        )
        self.output_device_combo.blockSignals(False)

        if show_status:
            self._set_status(
                "Список устройств вывода обновлён."
            )

    def _on_output_device_changed(
        self,
        _index: int,
    ) -> None:
        device_key = str(
            self.output_device_combo.currentData()
            or ""
        )
        self.tts.stop()
        self.tts.output_device_key = device_key
        self.config.set(
            "voice_output_device_key",
            device_key,
        )
        self.config.save()

        label = self.output_device_combo.currentText()
        if label:
            self._set_status(
                f"Голос Юмико переключён: {label}"
            )

    def test_selected_output(self) -> None:
        if self._busy or self._speaking:
            return

        device_key = str(
            self.output_device_combo.currentData()
            or ""
        )
        self._busy = True
        self._busy_reason = "проверяется аудиовыход"
        self._set_controls_enabled(False)
        self.stop_button.setEnabled(True)
        self._set_status(
            "Проверяю выбранный выход…"
        )

        worker = FunctionWorker(
            play_test_tone,
            device_key,
        )
        worker.signals.result.connect(
            self._on_output_test_ready
        )
        worker.signals.error.connect(
            self._on_voice_error
        )
        self.thread_pool.start(worker)

    def _on_output_test_ready(
        self,
        result: object,
    ) -> None:
        self._busy = False
        self._busy_reason = ""
        self._speaking = False
        self._set_controls_enabled(True)
        self._set_status(
            "Тестовый сигнал воспроизведён через: "
            f"{str(result).strip()}"
        )
        self._drain_pending_typed_message()

    def _apply_preset(self) -> None:
        preset = str(
            self.voice_preset.currentData()
        )
        if preset == "anime":
            self.rate_spin.setValue(110)
        elif preset == "soft":
            self.rate_spin.setValue(100)
        else:
            self.rate_spin.setValue(96)

    def save_voice_settings(self) -> None:
        preset = str(
            self.voice_preset.currentData()
        )
        speaker = (
            "xenia"
            if preset == "calm"
            else "baya"
        )
        self.config.set(
            "voice_enabled",
            True,
        )
        self.config.set(
            "voice_background_enabled",
            bool(
                self.background_check.isChecked()
            ),
        )
        self.config.set(
            "voice_show_transcript",
            bool(
                self.transcript_check.isChecked()
            ),
        )
        self.config.set(
            "voice_preset",
            preset,
        )
        self.config.set(
            "voice_tts_speaker",
            speaker,
        )
        self.config.set(
            "voice_playback_rate_percent",
            int(self.rate_spin.value()),
        )
        self.config.set(
            "voice_output_device_key",
            str(
                self.output_device_combo.currentData()
                or ""
            ),
        )
        self.config.set(
            "proactive_output_mode",
            "voice",
        )
        self.config.save()

        self.session.max_messages = int(
            self.config.get(
                "voice_history_messages",
                12,
            )
        )
        self.stt = self._make_stt()
        self.tts = self._make_tts()
        self.refresh_settings()
        self._set_status(
            "Настройки голоса сохранены."
        )

    def refresh_settings(self) -> None:
        self.proactive_timer.stop()
        if not bool(
            self.config.get(
                "voice_enabled",
                True,
            )
        ):
            return
        if str(
            self.config.get(
                "proactive_output_mode",
                "voice",
            )
        ) != "voice":
            return
        if not bool(
            self.config.get(
                "proactive_enabled",
                True,
            )
        ):
            return
        if not bool(
            self.config.get(
                "voice_background_enabled",
                True,
            )
        ):
            return
        if not bool(
            self.config.get(
                "voice_models_prepared",
                False,
            )
        ):
            return
        self._schedule_proactive()

    def _schedule_proactive(self) -> None:
        self.proactive_timer.stop()
        if self._uses_interval():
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
            delay = minimum + secrets.randbelow(
                maximum - minimum + 1
            )
            self.proactive_timer.start(
                delay * 60 * 1000
            )
            return

        seconds = max(
            10,
            int(
                self.config.get(
                    "proactive_random_check_seconds",
                    60,
                )
            ),
        )
        self.proactive_timer.start(
            seconds * 1000
        )

    def _uses_interval(self) -> bool:
        return bool(
            self.config.get(
                "proactive_use_interval",
                False,
            )
        )

    def _on_proactive_timer(self) -> None:
        if not self._voice_proactive_allowed():
            self._schedule_proactive()
            return

        if not self._uses_interval():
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
                self._schedule_proactive()
                return

        self._start_spontaneous_voice()

    def _voice_proactive_allowed(self) -> bool:
        if self._busy or self._recording:
            return False
        if self._speaking or self._proactive_active:
            return False
        if self._in_quiet_hours():
            return False
        return (
            bool(
                self.config.get(
                    "proactive_enabled",
                    True,
                )
            )
            and bool(
                self.config.get(
                    "voice_background_enabled",
                    True,
                )
            )
            and str(
                self.config.get(
                    "proactive_output_mode",
                    "voice",
                )
            )
            == "voice"
        )

    def _in_quiet_hours(self) -> bool:
        if not bool(
            self.config.get(
                "proactive_quiet_hours_enabled",
                False,
            )
        ):
            return False

        hour = datetime.now().hour
        start = int(
            self.config.get(
                "proactive_quiet_start",
                1,
            )
        ) % 24
        end = int(
            self.config.get(
                "proactive_quiet_end",
                9,
            )
        ) % 24

        if start == end:
            return True
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def start_recording(self) -> None:
        if self._busy or self._speaking:
            reason = (
                self._busy_reason
                or "Юмико завершает предыдущую операцию"
            )
            self._set_status(
                f"Микрофон пока занят: {reason}. "
                "Написать сообщение можно прямо сейчас."
            )
            return
        try:
            self.recorder.start()
        except Exception as exc:
            self._show_error(str(exc))
            return

        self._recording = True
        self.mic_button.setText(
            "🔴  Говори… отпусти для отправки"
        )
        self._set_status(
            "Слушаю тебя…"
        )

    def stop_recording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self.mic_button.setText(
            "🎙  Удерживай и говори"
        )

        VOICE_TMP_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )
        target = (
            VOICE_TMP_DIR
            / (
                "voice_"
                f"{time.time_ns()}.wav"
            )
        )
        try:
            audio_path = self.recorder.stop(
                target
            )
        except Exception as exc:
            self._show_error(str(exc))
            return

        self._busy = True
        self._busy_reason = "распознаётся запись микрофона"
        self._set_controls_enabled(False)
        self._set_status(
            "Распознаю речь…"
        )
        worker = FunctionWorker(
            self.stt.transcribe,
            audio_path,
        )
        worker.signals.result.connect(
            self._on_transcribed
        )
        worker.signals.error.connect(
            self._on_voice_error
        )
        worker.signals.finished.connect(
            lambda path=audio_path: (
                path.unlink(missing_ok=True)
            )
        )
        self.thread_pool.start(worker)

    def _on_transcribed(
        self,
        result: object,
    ) -> None:
        self._submit_user_text(
            str(result),
            source="voice",
        )

    def send_typed_message(self) -> None:
        text = self.typed_input.toPlainText().strip()
        if not text:
            self._set_status(
                "Поле сообщения пустое."
            )
            self.typed_input.setFocus()
            return

        if self._recording:
            self._set_status(
                "Сначала отпусти кнопку микрофона."
            )
            return

        self.typed_input.clear()

        if self._busy or self._speaking:
            self._pending_typed_messages.append(text)
            position = len(self._pending_typed_messages)
            reason = (
                self._busy_reason
                or "идёт предыдущая операция"
            )
            self._set_status(
                "Сообщение поставлено в очередь "
                f"№{position}: {reason}."
            )
            self.typed_input.setFocus()
            return

        self._start_typed_request(text)

    def _start_typed_request(
        self,
        text: str,
    ) -> None:
        clean = str(text).strip()
        if not clean:
            return

        self.proactive_timer.stop()
        self._busy = True
        self._busy_reason = "Юмико формирует голосовой ответ"
        self._set_controls_enabled(False)
        self.stop_button.setEnabled(True)

        self._submit_user_text(
            clean,
            source="typed",
        )

    def _drain_pending_typed_message(self) -> None:
        if (
            self._busy
            or self._speaking
            or self._recording
            or not self._pending_typed_messages
        ):
            return

        next_text = self._pending_typed_messages.pop(0)
        QTimer.singleShot(
            0,
            lambda text=next_text: (
                self._start_typed_request(text)
            ),
        )

    def _submit_user_text(
        self,
        text: str,
        *,
        source: str,
    ) -> None:
        clean = str(text).strip()
        if not clean:
            self._finish_turn()
            return

        self.session.add("user", clean)
        self._append_transcript(
            "Ты",
            clean,
        )

        if source == "typed":
            self._set_status(
                "Сообщение принято. Юмико думает…"
            )
        else:
            self._set_status(
                "Речь распознана. Юмико думает…"
            )

        worker = FunctionWorker(
            self._generate_reply,
        )
        worker.signals.result.connect(
            self._on_reply_ready
        )
        worker.signals.error.connect(
            self._on_voice_error
        )
        self.thread_pool.start(worker)

    def _voice_system_prompt(self) -> str:
        parts = [
            self.persona_store
            .build_system_prompt()
            .strip(),
        ]
        manual = str(
            self.config.get(
                "system_prompt",
                "",
            )
        ).strip()
        if manual:
            parts.append(manual)

        memory = self.memory_store.as_context(
            query=self.session.recent_text(),
            limit=min(
                5,
                int(
                    self.config.get(
                        "memory_context_limit",
                        8,
                    )
                ),
            ),
        ).strip()
        if memory:
            parts.append(memory)

        parts.append(
            "Сейчас идёт отдельный голосовой разговор. "
            "Эта сессия временная и не является текстовым "
            "чатом. Отвечай естественной устной речью, "
            "без Markdown, таблиц, заголовков и служебных "
            "пояснений. Обычно отвечай от одной до четырёх "
            "фраз, но подробно объясняй, когда пользователь "
            "прямо просит. Не проговаривай эмодзи и символы."
        )
        return "\n\n".join(
            part
            for part in parts
            if part
        )

    def _selected_model(self) -> str:
        model = str(
            self.config.get("selected_model", "")
        ).strip()
        if not model:
            raise RuntimeError(
                "Модель для голосовой комнаты не выбрана."
            )
        return model

    def _generate_reply(self) -> str:
        client = OllamaClient(
            str(
                self.config.get(
                    "ollama_url"
                )
            ),
            num_ctx=int(
                self.config.get(
                    "ollama_num_ctx",
                    16384,
                )
            ),
            num_predict=int(
                self.config.get(
                    "voice_reply_max_tokens",
                    640,
                )
            ),
            max_history_messages=int(
                self.config.get(
                    "voice_history_messages",
                    12,
                )
            ),
        )
        messages = (
            self.session.as_ollama_messages(
                self._voice_system_prompt()
            )
        )
        return client.chat(
            self._selected_model(),
            messages,
            float(
                self.config.get(
                    "temperature",
                    0.75,
                )
            ),
        ).strip()

    def _on_reply_ready(
        self,
        result: object,
    ) -> None:
        reply = str(result).strip()
        if not reply:
            self._on_voice_error(
                "Юмико вернула пустой ответ."
            )
            return

        self.session.add(
            "assistant",
            reply,
        )
        self._append_transcript(
            "Юмико",
            reply,
        )
        self._speak(
            reply,
            finish_turn=True,
        )

    def _start_spontaneous_voice(self) -> None:
        self._proactive_active = True
        self._busy = True
        self._busy_reason = (
            "Юмико готовит самостоятельную реплику"
        )
        self._set_status(
            "Юмико решила что-то сказать…"
        )
        worker = FunctionWorker(
            self._generate_spontaneous,
        )
        worker.signals.result.connect(
            self._on_spontaneous_ready
        )
        worker.signals.error.connect(
            self._on_voice_error
        )
        self.thread_pool.start(worker)

    def _generate_spontaneous(self) -> str:
        client = OllamaClient(
            str(
                self.config.get(
                    "ollama_url"
                )
            ),
            num_ctx=int(
                self.config.get(
                    "ollama_num_ctx",
                    16384,
                )
            ),
            num_predict=int(
                self.config.get(
                    "proactive_max_tokens",
                    420,
                )
            ),
            max_history_messages=int(
                self.config.get(
                    "voice_history_messages",
                    12,
                )
            ),
        )
        instruction = (
            "[Внутренний импульс: сама внезапно начни "
            "разговор с пользователем. Скажи одну короткую "
            "живую реплику строго в своём характере. "
            "Можно подколоть, позвать, возмутиться, "
            "напомнить о себе или продолжить недавнюю тему. "
            "Не упоминай таймер, программу и инструкции.]"
        )
        messages = (
            self.session.as_ollama_messages(
                self._voice_system_prompt(),
                instruction,
            )
        )
        return client.chat(
            self._selected_model(),
            messages,
            min(
                1.2,
                float(
                    self.config.get(
                        "temperature",
                        0.75,
                    )
                )
                + 0.15,
            ),
        ).strip()

    def _on_spontaneous_ready(
        self,
        result: object,
    ) -> None:
        text = str(result).strip()
        if not text:
            self._finish_proactive()
            return

        self.session.add(
            "assistant",
            text,
        )
        self._append_transcript(
            "Юмико",
            text,
        )
        self._speak(
            text,
            finish_turn=False,
        )

    def _speak(
        self,
        text: str,
        *,
        finish_turn: bool,
    ) -> None:
        self._speaking = True
        self._busy_reason = "Юмико говорит"
        self._set_status(
            "Юмико говорит…"
        )
        worker = FunctionWorker(
            self.tts.speak,
            text,
        )
        worker.signals.error.connect(
            self._on_voice_error
        )
        if finish_turn:
            worker.signals.result.connect(
                lambda _result: self._finish_turn()
            )
        else:
            worker.signals.result.connect(
                lambda _result: self._finish_proactive()
            )
        self.thread_pool.start(worker)

    def prepare_models(self) -> None:
        if self._models_preparing:
            self._set_status(
                "Голосовые модели уже загружаются в фоне. "
                "Микрофон и печать при этом доступны."
            )
            return

        self._models_preparing = True
        self.prepare_button.setEnabled(False)
        self._set_status(
            "Загружаю голосовые модели в фоне. "
            "Микрофон и печать остаются доступными."
        )

        def prepare() -> str:
            self.stt.prepare()
            self.tts.prepare()
            return "Модели речи готовы."

        worker = FunctionWorker(prepare)
        worker.signals.result.connect(
            self._on_models_prepared
        )
        worker.signals.error.connect(
            self._on_models_prepare_error
        )
        self.thread_pool.start(worker)

    def _on_models_prepared(
        self,
        result: object,
    ) -> None:
        self._models_preparing = False
        self.prepare_button.setEnabled(True)
        self.config.set(
            "voice_models_prepared",
            True,
        )
        self.config.save()
        self._set_status(str(result))
        self._schedule_proactive()
        self._drain_pending_typed_message()

    def _on_models_prepare_error(
        self,
        error: str,
    ) -> None:
        self._models_preparing = False
        self.prepare_button.setEnabled(True)
        self._show_error(str(error))
        self._set_status(
            "Подготовка моделей завершилась ошибкой. "
            "Микрофон и печать разблокированы."
        )
        self._drain_pending_typed_message()

    def test_voice(self) -> None:
        if self._busy or self._speaking:
            return
        text = (
            "Проверка голоса выполнена. "
            "Если ты слышишь эту фразу, синтез речи работает."
        )
        self._busy = True
        self._busy_reason = "проверяется голос Silero"
        self._set_controls_enabled(False)
        self._speak(
            text,
            finish_turn=True,
        )

    def stop_audio(self) -> None:
        stop_all_audio()
        self.tts.stop()
        if self._recording:
            self.recorder.cancel()
            self._recording = False
        self._speaking = False
        self._busy = False
        self._busy_reason = ""
        self._proactive_active = False
        self.mic_button.setText(
            "🎙  Удерживай и говори"
        )
        self._set_controls_enabled(True)
        self._set_status(
            "Звук остановлен. Управление разблокировано."
        )
        self._schedule_proactive()
        self._drain_pending_typed_message()

    def clear_room(self) -> None:
        self.session.clear()
        self.transcript.clear()
        self.typed_input.clear()
        self._set_status(
            "Временная история голосовой комнаты очищена."
        )

    def _append_transcript(
        self,
        speaker: str,
        text: str,
    ) -> None:
        if not self.transcript_check.isChecked():
            return
        self.transcript.append(
            f"<b>{speaker}:</b> "
            f"{str(text).strip()}"
        )

    def _set_controls_enabled(
        self,
        enabled: bool,
    ) -> None:
        # Input must never become a dead grey area. During a
        # background operation typed messages are queued, while
        # microphone clicks show the current busy reason.
        self.mic_button.setEnabled(True)
        self.typed_input.setEnabled(True)
        self.send_typed_button.setEnabled(True)
        self.clear_typed_button.setEnabled(True)

        self.prepare_button.setEnabled(
            enabled and not self._models_preparing
        )
        self.test_button.setEnabled(enabled)
        self.clear_button.setEnabled(enabled)
        self.save_button.setEnabled(enabled)
        self.output_device_combo.setEnabled(enabled)
        self.refresh_output_devices_button.setEnabled(
            enabled
        )
        self.test_output_button.setEnabled(enabled)

    def _finish_turn(self) -> None:
        self._busy = False
        self._busy_reason = ""
        self._speaking = False
        self._set_controls_enabled(True)
        self._set_status(
            "Голосовая комната готова."
        )
        self.typed_input.setFocus()
        self._schedule_proactive()
        self._drain_pending_typed_message()

    def _finish_proactive(self) -> None:
        self._busy = False
        self._busy_reason = ""
        self._speaking = False
        self._proactive_active = False
        self._set_controls_enabled(True)
        self._set_status(
            "Юмико снова ждёт."
        )
        self._schedule_proactive()
        self._drain_pending_typed_message()

    def _on_voice_error(
        self,
        error: str,
    ) -> None:
        error_text = str(error).strip()
        if "omegaconf" in error_text.casefold():
            error_text = (
                "Дополнительная поддержка Silero недоступна: OmegaConf не установлен. "
                "Голосовой стек не входит в демо."
            )
        if (
            "Windows не смог воспроизвести" in error_text
            or "не принимает выбранный формат" in error_text
            or "устройство вывода недоступно" in error_text.casefold()
        ):
            error_text += (
                "\n\nПодробности записаны в "
                "data\\voice\\voice_audio.log"
            )
        self._show_error(error_text)
        self._busy = False
        self._busy_reason = ""
        self._speaking = False
        self._proactive_active = False
        self._set_controls_enabled(True)
        self._schedule_proactive()
        self._drain_pending_typed_message()

    def _show_error(self, text: str) -> None:
        self._set_status(
            f"Ошибка голоса: {text}"
        )
        QMessageBox.warning(
            self,
            "Голосовая комната",
            str(text),
        )

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from app.i18n import retranslate_all, set_language
from services.persona_store import PersonaStore
from ui.pages.base_page import BasePage


class SettingsPage(BasePage):
    settings_saved = Signal()
    opacity_changed = Signal(int)

    def __init__(self, config: AppConfig, persona_store: PersonaStore) -> None:
        super().__init__(
            "Settings",
            "Подключение Ollama, интерфейс и ядро личности Юмико.",
        )
        self.config = config
        self.persona_store = persona_store

        self.tabs = QTabWidget()
        self.content_layout.addWidget(self.tabs, 1)

        self.connection_tab = QWidget()
        connection_layout = QVBoxLayout(self.connection_tab)
        connection_form = QFormLayout()
        connection_form.setSpacing(12)

        self.url_edit = QLineEdit(str(config.get("ollama_url")))
        self.model_edit = QLineEdit(
            str(config.get("selected_model", ""))
        )
        self.model_edit.setReadOnly(True)
        self.model_edit.setPlaceholderText(
            "Модель выбирается в New Chat или мастере настройки"
        )

        self.language_combo = QComboBox()
        self.language_combo.addItem("English", "en")
        self.language_combo.addItem("Русский", "ru")
        current_language = str(
            config.get("ui_language", "en")
        ).strip().casefold()
        language_index = self.language_combo.findData(
            "ru" if current_language.startswith("ru") else "en"
        )
        if language_index >= 0:
            self.language_combo.setCurrentIndex(language_index)

        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.05)
        self.temperature.setValue(float(config.get("temperature", 0.75)))

        self.ollama_num_ctx = QSpinBox()
        self.ollama_num_ctx.setRange(4096, 65536)
        self.ollama_num_ctx.setSingleStep(4096)
        self.ollama_num_ctx.setValue(
            int(config.get("ollama_num_ctx", 16384))
        )
        self.ollama_num_ctx.setSuffix(" токенов")

        self.ollama_num_predict = QSpinBox()
        self.ollama_num_predict.setRange(256, 8192)
        self.ollama_num_predict.setSingleStep(256)
        self.ollama_num_predict.setValue(
            int(config.get("ollama_num_predict", 2048))
        )
        self.ollama_num_predict.setSuffix(" токенов")

        self.chat_history_messages = QSpinBox()
        self.chat_history_messages.setRange(4, 100)
        self.chat_history_messages.setValue(
            int(config.get("chat_history_messages", 30))
        )

        self.system_prompt = QPlainTextEdit()
        self.system_prompt.setPlaceholderText(
            "Дополнительный системный промпт. Можно оставить пустым."
        )
        self.system_prompt.setPlainText(str(config.get("system_prompt", "")))
        self.system_prompt.setMinimumHeight(150)

        self.opacity_value = QLabel(
            f"{int(config.get('background_opacity', 96))}%"
        )
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(35, 100)
        self.opacity_slider.setValue(
            int(config.get("background_opacity", 96))
        )
        self.opacity_slider.valueChanged.connect(self._on_opacity)

        connection_form.addRow(
            "Язык интерфейса",
            self.language_combo,
        )
        connection_form.addRow("Ollama URL", self.url_edit)
        connection_form.addRow("Модель по умолчанию", self.model_edit)
        connection_form.addRow("Температура", self.temperature)
        connection_form.addRow(
            "Размер контекста",
            self.ollama_num_ctx,
        )
        connection_form.addRow(
            "Максимальная длина ответа",
            self.ollama_num_predict,
        )
        connection_form.addRow(
            "Сообщений истории",
            self.chat_history_messages,
        )
        connection_form.addRow(
            "Дополнительный system prompt",
            self.system_prompt,
        )
        connection_form.addRow("Яркость фона", self.opacity_slider)
        connection_form.addRow("", self.opacity_value)
        connection_layout.addLayout(connection_form)
        connection_layout.addStretch(1)

        self.persona_tab = QWidget()
        persona_layout = QVBoxLayout(self.persona_tab)
        persona_form = QFormLayout()
        persona_form.setSpacing(12)

        self.persona_name = QLineEdit(persona_store.get("name"))
        self.persona_identity = QLineEdit(persona_store.get("identity"))
        self.persona_character = QPlainTextEdit(
            persona_store.get("character")
        )
        self.persona_style = QPlainTextEdit(
            persona_store.get("speech_style")
        )
        self.persona_relationship = QPlainTextEdit(
            persona_store.get("relationship")
        )
        self.persona_extra = QPlainTextEdit(
            persona_store.get("additional_instructions")
        )

        for editor in (
            self.persona_character,
            self.persona_style,
            self.persona_relationship,
            self.persona_extra,
        ):
            editor.setMaximumHeight(120)

        persona_form.addRow("Имя", self.persona_name)
        persona_form.addRow("Роль", self.persona_identity)
        persona_form.addRow("Характер", self.persona_character)
        persona_form.addRow("Стиль общения", self.persona_style)
        persona_form.addRow(
            "Отношение к пользователю",
            self.persona_relationship,
        )
        persona_form.addRow(
            "Рабочее поведение",
            self.persona_extra,
        )
        persona_layout.addLayout(persona_form)

        self.reset_persona_button = QPushButton(
            "Вернуть базовый характер Юмико"
        )
        self.reset_persona_button.clicked.connect(self.reset_persona)
        persona_layout.addWidget(self.reset_persona_button)
        persona_layout.addStretch(1)

        self.memory_tab = QWidget()
        memory_layout = QVBoxLayout(self.memory_tab)
        memory_form = QFormLayout()
        memory_form.setSpacing(12)

        self.memory_auto_capture = QCheckBox(
            "Автоматически сохранять явные факты, предпочтения и проекты"
        )
        self.memory_auto_capture.setChecked(
            bool(config.get("memory_auto_capture", True))
        )

        self.memory_context_limit = QSpinBox()
        self.memory_context_limit.setRange(1, 30)
        self.memory_context_limit.setValue(
            int(config.get("memory_context_limit", 8))
        )

        memory_note = QLabel(
            "Автопамять работает консервативно: обычная болтовня не сохраняется. "
            "Все записи видны во вкладке Memory и удаляются вручную."
        )
        memory_note.setWordWrap(True)
        memory_note.setObjectName("Muted")

        memory_form.addRow("Автосохранение", self.memory_auto_capture)
        memory_form.addRow(
            "Максимум записей в контексте",
            self.memory_context_limit,
        )
        memory_layout.addLayout(memory_form)
        memory_layout.addWidget(memory_note)
        memory_layout.addStretch(1)

        self.tabs.addTab(
            self.connection_tab,
            "Ollama и интерфейс",
        )
        self.tabs.addTab(
            self.persona_tab,
            "Личность Юмико",
        )
        self.documents_tab = QWidget()
        documents_layout = QVBoxLayout(self.documents_tab)
        documents_form = QFormLayout()
        documents_form.setSpacing(12)

        self.documents_rag_enabled = QCheckBox(
            "Подключать релевантные фрагменты документов к ответам"
        )
        self.documents_rag_enabled.setChecked(
            bool(config.get("documents_rag_enabled", True))
        )

        self.documents_context_limit = QSpinBox()
        self.documents_context_limit.setRange(1, 20)
        self.documents_context_limit.setValue(
            int(config.get("documents_context_limit", 4))
        )

        self.documents_context_chars = QSpinBox()
        self.documents_context_chars.setRange(1000, 30000)
        self.documents_context_chars.setSingleStep(500)
        self.documents_context_chars.setValue(
            int(config.get("documents_context_chars", 6000))
        )

        documents_note = QLabel(
            "Юмико ищет фрагменты только в локально загруженных документах. "
            "При использовании документа она получает его имя как источник."
        )
        documents_note.setWordWrap(True)
        documents_note.setObjectName("Muted")

        documents_form.addRow("Локальный RAG", self.documents_rag_enabled)
        documents_form.addRow(
            "Максимум фрагментов",
            self.documents_context_limit,
        )
        documents_form.addRow(
            "Лимит символов контекста",
            self.documents_context_chars,
        )
        documents_layout.addLayout(documents_form)
        documents_layout.addWidget(documents_note)
        documents_layout.addStretch(1)

        self.tabs.addTab(
            self.memory_tab,
            "Память",
        )
        self.web_tab = QWidget()
        web_layout = QVBoxLayout(self.web_tab)
        web_form = QFormLayout()
        web_form.setSpacing(12)

        self.web_search_enabled = QCheckBox(
            "Разрешить интернет-поиск по явной команде"
        )
        self.web_search_enabled.setChecked(
            bool(config.get("web_search_enabled", True))
        )

        self.web_provider = QComboBox()
        self.web_provider.addItem("DuckDuckGo — без ключа", "duckduckgo")
        self.web_provider.addItem("Bing RSS — без ключа", "bing")
        self.web_provider.addItem("Brave Search API", "brave")
        provider = str(config.get("web_search_provider", "duckduckgo"))
        provider_index = self.web_provider.findData(provider)
        self.web_provider.setCurrentIndex(max(0, provider_index))

        self.brave_api_key = QLineEdit(str(config.get("brave_api_key", "")))
        self.brave_api_key.setEchoMode(QLineEdit.Password)
        self.brave_api_key.setPlaceholderText(
            "Нужен только для Brave Search API"
        )

        self.web_results = QSpinBox()
        self.web_results.setRange(1, 10)
        self.web_results.setValue(
            int(config.get("web_search_results", 5))
        )

        self.web_fetch_pages = QSpinBox()
        self.web_fetch_pages.setRange(0, 5)
        self.web_fetch_pages.setValue(
            int(config.get("web_fetch_pages", 3))
        )

        self.web_timeout = QSpinBox()
        self.web_timeout.setRange(5, 45)
        self.web_timeout.setValue(
            int(config.get("web_timeout", 15))
        )
        self.web_timeout.setSuffix(" сек")

        web_note = QLabel(
            "В чате поиск запускается только явно: /web запрос, "
            "«поищи в интернете …», «найди в сети …». "
            "DuckDuckGo работает без ключа, но может временно блокировать запросы. "
            "Brave требует API-ключ."
        )
        web_note.setWordWrap(True)
        web_note.setObjectName("Muted")

        web_form.addRow("Интернет", self.web_search_enabled)
        web_form.addRow("Провайдер", self.web_provider)
        web_form.addRow("Brave API key", self.brave_api_key)
        web_form.addRow("Результатов", self.web_results)
        web_form.addRow("Загружать страниц", self.web_fetch_pages)
        web_form.addRow("Таймаут", self.web_timeout)
        web_layout.addLayout(web_form)
        web_layout.addWidget(web_note)
        web_layout.addStretch(1)

        self.tabs.addTab(
            self.documents_tab,
            "Документы / RAG",
        )
        self.vision_tab = QWidget()
        vision_layout = QVBoxLayout(self.vision_tab)
        vision_form = QFormLayout()
        vision_form.setSpacing(12)

        self.vision_enabled = QCheckBox(
            "Разрешить анализ прикреплённых изображений"
        )
        self.vision_enabled.setChecked(
            bool(config.get("vision_enabled", True))
        )

        self.vision_model = QLineEdit(
            str(config.get("vision_model", ""))
        )
        self.vision_model.setPlaceholderText(
            "Точное имя модели с поддержкой изображений"
        )
        self.vision_fallback_model = QLineEdit(
            str(config.get("vision_fallback_model", ""))
        )
        self.vision_fallback_model.setPlaceholderText(
            "Необязательная явно заданная резервная модель"
        )

        self.vision_max_images = QSpinBox()
        self.vision_max_images.setRange(1, 8)
        self.vision_max_images.setValue(
            int(config.get("vision_max_images", 4))
        )

        self.vision_max_image_mb = QSpinBox()
        self.vision_max_image_mb.setRange(1, 100)
        self.vision_max_image_mb.setValue(
            int(config.get("vision_max_image_mb", 20))
        )
        self.vision_max_image_mb.setSuffix(" МБ")

        vision_note = QLabel(
            "Модели выбирает пользователь. Vision-модель применяется "
            "только к сообщениям с изображениями. Резервная модель "
            "используется только когда она явно указана здесь."
        )
        vision_note.setWordWrap(True)
        vision_note.setObjectName("Muted")

        vision_form.addRow("Vision", self.vision_enabled)
        vision_form.addRow("Vision-модель", self.vision_model)
        vision_form.addRow(
            "Резервная модель",
            self.vision_fallback_model,
        )
        vision_form.addRow(
            "Изображений за сообщение",
            self.vision_max_images,
        )
        vision_form.addRow(
            "Максимальный размер файла",
            self.vision_max_image_mb,
        )
        vision_layout.addLayout(vision_form)
        vision_layout.addWidget(vision_note)
        vision_layout.addStretch(1)

        self.tabs.addTab(
            self.web_tab,
            "Интернет",
        )
        self.tabs.addTab(
            self.vision_tab,
            "Vision",
        )

        self.brain_tab = QWidget()
        brain_layout = QVBoxLayout(self.brain_tab)
        brain_form = QFormLayout()
        brain_form.setSpacing(12)

        self.brain_enabled = QCheckBox(
            "Подключать релевантные включённые записи Brain к ответам"
        )
        self.brain_enabled.setChecked(
            bool(config.get("brain_enabled", True))
        )

        self.brain_context_limit = QSpinBox()
        self.brain_context_limit.setRange(1, 20)
        self.brain_context_limit.setValue(
            int(config.get("brain_context_limit", 6))
        )

        self.brain_context_chars = QSpinBox()
        self.brain_context_chars.setRange(1000, 20000)
        self.brain_context_chars.setSingleStep(500)
        self.brain_context_chars.setValue(
            int(config.get("brain_context_chars", 5000))
        )

        brain_note = QLabel(
            "Brain не обучает модель автоматически. Он безопасно добавляет "
            "только релевантные включённые правила в контекст текущего запроса."
        )
        brain_note.setWordWrap(True)
        brain_note.setObjectName("Muted")

        brain_form.addRow("Brain context", self.brain_enabled)
        brain_form.addRow("Максимум записей", self.brain_context_limit)
        brain_form.addRow("Лимит символов", self.brain_context_chars)
        brain_layout.addLayout(brain_form)
        brain_layout.addWidget(brain_note)
        brain_layout.addStretch(1)
        self.tabs.addTab(self.brain_tab, "Brain")

        self.voice_tab = QWidget()
        voice_layout = QVBoxLayout(self.voice_tab)
        voice_form = QFormLayout()
        voice_form.setSpacing(12)

        self.voice_enabled = QCheckBox(
            "Включить голосовую комнату"
        )
        self.voice_enabled.setChecked(
            bool(config.get("voice_enabled", True))
        )

        self.voice_background_enabled = QCheckBox(
            "Разрешить фоновые голосовые реплики"
        )
        self.voice_background_enabled.setChecked(
            bool(
                config.get(
                    "voice_background_enabled",
                    True,
                )
            )
        )

        self.chat_tts_auto_enabled = QCheckBox(
            "Автоматически озвучивать новые ответы в обычном чате"
        )
        self.chat_tts_auto_enabled.setChecked(
            bool(
                config.get(
                    "chat_tts_auto_enabled",
                    False,
                )
            )
        )

        self.chat_tts_max_chars = QSpinBox()
        self.chat_tts_max_chars.setRange(
            300,
            20000,
        )
        self.chat_tts_max_chars.setSingleStep(500)
        self.chat_tts_max_chars.setValue(
            int(
                config.get(
                    "chat_tts_max_chars",
                    6000,
                )
            )
        )
        self.chat_tts_max_chars.setSuffix(
            " символов"
        )

        self.voice_show_transcript = QCheckBox(
            "Показывать временную расшифровку"
        )
        self.voice_show_transcript.setChecked(
            bool(
                config.get(
                    "voice_show_transcript",
                    False,
                )
            )
        )

        self.voice_stt_model = QComboBox()
        self.voice_stt_model.addItem(
            "Tiny — быстрее, хуже русский",
            "tiny",
        )
        self.voice_stt_model.addItem(
            "Base — рекомендуемый",
            "base",
        )
        self.voice_stt_model.addItem(
            "Small — точнее, тяжелее",
            "small",
        )
        voice_stt_value = str(
            config.get("voice_stt_model", "base")
        )
        self.voice_stt_model.setCurrentIndex(
            max(
                0,
                self.voice_stt_model.findData(
                    voice_stt_value
                ),
            )
        )

        self.voice_stt_device = QComboBox()
        self.voice_stt_device.addItem(
            "CPU int8 — не мешает Ollama и игре",
            "cpu",
        )
        self.voice_stt_device.addItem(
            "CUDA — быстрее, расходует VRAM",
            "cuda",
        )
        voice_device_value = str(
            config.get("voice_stt_device", "cpu")
        )
        self.voice_stt_device.setCurrentIndex(
            max(
                0,
                self.voice_stt_device.findData(
                    voice_device_value
                ),
            )
        )

        self.voice_reply_max_tokens = QSpinBox()
        self.voice_reply_max_tokens.setRange(
            128,
            2048,
        )
        self.voice_reply_max_tokens.setSingleStep(64)
        self.voice_reply_max_tokens.setValue(
            int(
                config.get(
                    "voice_reply_max_tokens",
                    640,
                )
            )
        )

        self.voice_history_messages = QSpinBox()
        self.voice_history_messages.setRange(
            4,
            40,
        )
        self.voice_history_messages.setValue(
            int(
                config.get(
                    "voice_history_messages",
                    12,
                )
            )
        )

        voice_note = QLabel(
            "Голосовая история временная: она не записывается "
            "в ChatStore, Dataset или автопамять. "
            "Дополнительные голосовые зависимости не входят в демо. "
            "Список компонентов указан в requirements_voice.txt."
        )
        voice_note.setWordWrap(True)
        voice_note.setObjectName("Muted")

        voice_form.addRow(
            "Голосовая комната",
            self.voice_enabled,
        )
        voice_form.addRow(
            "Фоновый голос",
            self.voice_background_enabled,
        )
        voice_form.addRow(
            "Обычный чат",
            self.chat_tts_auto_enabled,
        )
        voice_form.addRow(
            "Лимит озвучивания",
            self.chat_tts_max_chars,
        )
        voice_form.addRow(
            "Временный текст",
            self.voice_show_transcript,
        )
        voice_form.addRow(
            "Распознавание речи",
            self.voice_stt_model,
        )
        voice_form.addRow(
            "Устройство STT",
            self.voice_stt_device,
        )
        voice_form.addRow(
            "Максимум токенов ответа",
            self.voice_reply_max_tokens,
        )
        voice_form.addRow(
            "Реплик в временном контексте",
            self.voice_history_messages,
        )
        voice_layout.addLayout(voice_form)
        voice_layout.addWidget(voice_note)
        voice_layout.addStretch(1)
        self.tabs.addTab(
            self.voice_tab,
            "Голос",
        )

        self.autonomy_tab = QWidget()
        autonomy_layout = QVBoxLayout(self.autonomy_tab)
        autonomy_form = QFormLayout()
        autonomy_form.setSpacing(12)

        self.proactive_output_mode = QComboBox()
        self.proactive_output_mode.addItem(
            "Голосовая комната — без записи в чат",
            "voice",
        )
        self.proactive_output_mode.addItem(
            "Обычный текстовый чат",
            "text",
        )
        proactive_output = str(
            config.get(
                "proactive_output_mode",
                "voice",
            )
        )
        proactive_output_index = (
            self.proactive_output_mode.findData(
                proactive_output
            )
        )
        self.proactive_output_mode.setCurrentIndex(
            max(0, proactive_output_index)
        )

        self.proactive_enabled = QCheckBox(
            "Юмико может сама первой начать разговор"
        )
        self.proactive_enabled.setChecked(
            bool(config.get("proactive_enabled", True))
        )

        self.proactive_use_interval = QCheckBox(
            "Использовать заданный диапазон минут"
        )
        self.proactive_use_interval.setChecked(
            bool(config.get("proactive_use_interval", False))
        )

        self.proactive_random_chance = QSpinBox()
        self.proactive_random_chance.setRange(1, 100)
        self.proactive_random_chance.setValue(
            int(
                config.get(
                    "proactive_random_chance_percent",
                    4,
                )
            )
        )
        self.proactive_random_chance.setSuffix("% в минуту")

        self.proactive_min_minutes = QSpinBox()
        self.proactive_min_minutes.setRange(1, 360)
        self.proactive_min_minutes.setValue(
            int(config.get("proactive_min_minutes", 8))
        )
        self.proactive_min_minutes.setSuffix(" мин")

        self.proactive_max_minutes = QSpinBox()
        self.proactive_max_minutes.setRange(1, 720)
        self.proactive_max_minutes.setValue(
            int(config.get("proactive_max_minutes", 25))
        )
        self.proactive_max_minutes.setSuffix(" мин")

        self.proactive_context_messages = QSpinBox()
        self.proactive_context_messages.setRange(2, 30)
        self.proactive_context_messages.setValue(
            int(config.get("proactive_context_messages", 10))
        )

        self.proactive_max_tokens = QSpinBox()
        self.proactive_max_tokens.setRange(64, 2048)
        self.proactive_max_tokens.setSingleStep(64)
        self.proactive_max_tokens.setValue(
            int(config.get("proactive_max_tokens", 420))
        )
        self.proactive_max_tokens.setSuffix(" токенов")

        self.proactive_notifications = QCheckBox(
            "Показывать уведомление Windows, когда окно не активно"
        )
        self.proactive_notifications.setChecked(
            bool(config.get("proactive_notifications", True))
        )

        self.proactive_quiet_hours_enabled = QCheckBox(
            "Не писать в тихие часы"
        )
        self.proactive_quiet_hours_enabled.setChecked(
            bool(
                config.get(
                    "proactive_quiet_hours_enabled",
                    False,
                )
            )
        )

        self.proactive_quiet_start = QSpinBox()
        self.proactive_quiet_start.setRange(0, 23)
        self.proactive_quiet_start.setValue(
            int(config.get("proactive_quiet_start", 1))
        )
        self.proactive_quiet_start.setSuffix(":00")

        self.proactive_quiet_end = QSpinBox()
        self.proactive_quiet_end.setRange(0, 23)
        self.proactive_quiet_end.setValue(
            int(config.get("proactive_quiet_end", 9))
        )
        self.proactive_quiet_end.setSuffix(":00")

        autonomy_note = QLabel(
            "Когда диапазон минут выключен, заранее назначенного момента "
            "нет: раз в минуту выполняется независимый случайный бросок. "
            "Например, 4% означает в среднем около одной попытки за "
            "25 минут, но Юмико может написать через минуту или молчать "
            "несколько часов. Твои сообщения этот режим не сбрасывают. "
            "Юмико не начинает запрос, пока занята или работает ComfyUI."
        )
        autonomy_note.setWordWrap(True)
        autonomy_note.setObjectName("Muted")

        autonomy_form.addRow(
            "Куда отправлять реплики",
            self.proactive_output_mode,
        )
        autonomy_form.addRow(
            "Самостоятельные реплики",
            self.proactive_enabled,
        )
        autonomy_form.addRow(
            "Режим интервала",
            self.proactive_use_interval,
        )
        autonomy_form.addRow(
            "Шанс в реальном рандоме",
            self.proactive_random_chance,
        )
        autonomy_form.addRow(
            "Минимальная пауза",
            self.proactive_min_minutes,
        )
        autonomy_form.addRow(
            "Максимальная пауза",
            self.proactive_max_minutes,
        )
        autonomy_form.addRow(
            "Сообщений для контекста",
            self.proactive_context_messages,
        )
        autonomy_form.addRow(
            "Максимальная длина реплики",
            self.proactive_max_tokens,
        )
        autonomy_form.addRow(
            "Уведомления",
            self.proactive_notifications,
        )
        autonomy_form.addRow(
            "Тихие часы",
            self.proactive_quiet_hours_enabled,
        )
        autonomy_form.addRow(
            "Начало тихих часов",
            self.proactive_quiet_start,
        )
        autonomy_form.addRow(
            "Конец тихих часов",
            self.proactive_quiet_end,
        )
        autonomy_layout.addLayout(autonomy_form)
        autonomy_layout.addWidget(autonomy_note)
        autonomy_layout.addStretch(1)
        self.tabs.addTab(
            self.autonomy_tab,
            "Самостоятельность",
        )
        self.proactive_use_interval.toggled.connect(
            self._update_proactive_mode_controls
        )
        self._update_proactive_mode_controls(
            self.proactive_use_interval.isChecked()
        )

        self.save_button = QPushButton("Сохранить настройки")
        self.save_button.setObjectName("PrimaryButton")
        self.save_button.clicked.connect(self.save)
        self.content_layout.addWidget(self.save_button)

    def _update_proactive_mode_controls(
        self,
        use_interval: bool,
    ) -> None:
        self.proactive_min_minutes.setEnabled(use_interval)
        self.proactive_max_minutes.setEnabled(use_interval)
        self.proactive_random_chance.setEnabled(
            not use_interval
        )

    def _on_opacity(self, value: int) -> None:
        self.opacity_value.setText(f"{value}%")
        self.opacity_changed.emit(value)

    def reset_persona(self) -> None:
        answer = QMessageBox.question(
            self,
            "Личность Юмико",
            "Вернуть исходное ядро личности Юмико?",
        )
        if answer != QMessageBox.Yes:
            return

        self.persona_store.reset_to_default()
        self.persona_name.setText(self.persona_store.get("name"))
        self.persona_identity.setText(
            self.persona_store.get("identity")
        )
        self.persona_character.setPlainText(
            self.persona_store.get("character")
        )
        self.persona_style.setPlainText(
            self.persona_store.get("speech_style")
        )
        self.persona_relationship.setPlainText(
            self.persona_store.get("relationship")
        )
        self.persona_extra.setPlainText(
            self.persona_store.get("additional_instructions")
        )

    def refresh_model_settings(self) -> None:
        self.model_edit.setText(
            str(self.config.get("selected_model", ""))
        )
        self.vision_model.setText(
            str(self.config.get("vision_model", ""))
        )
        self.vision_fallback_model.setText(
            str(self.config.get("vision_fallback_model", ""))
        )

    def save(self) -> None:
        previous_language = str(
            self.config.get("ui_language", "en")
        ).strip().casefold()
        selected_language = str(
            self.language_combo.currentData() or "en"
        ).strip().casefold()
        selected_language = (
            "ru"
            if selected_language.startswith("ru")
            else "en"
        )
        self.config.set(
            "ui_language",
            selected_language,
        )

        self.config.set(
            "ollama_url",
            self.url_edit.text().strip(),
        )
        self.config.set(
            "selected_model",
            str(self.config.get("selected_model", "")).strip(),
        )
        self.config.set(
            "temperature",
            float(self.temperature.value()),
        )
        self.config.set(
            "ollama_num_ctx",
            int(self.ollama_num_ctx.value()),
        )
        self.config.set(
            "ollama_num_predict",
            int(self.ollama_num_predict.value()),
        )
        self.config.set(
            "chat_history_messages",
            int(self.chat_history_messages.value()),
        )
        self.config.set(
            "system_prompt",
            self.system_prompt.toPlainText(),
        )
        self.config.set(
            "background_opacity",
            int(self.opacity_slider.value()),
        )
        self.config.set(
            "memory_auto_capture",
            bool(self.memory_auto_capture.isChecked()),
        )
        self.config.set(
            "memory_context_limit",
            int(self.memory_context_limit.value()),
        )
        self.config.set(
            "documents_rag_enabled",
            bool(self.documents_rag_enabled.isChecked()),
        )
        self.config.set(
            "documents_context_limit",
            int(self.documents_context_limit.value()),
        )
        self.config.set(
            "documents_context_chars",
            int(self.documents_context_chars.value()),
        )
        self.config.set(
            "web_search_enabled",
            bool(self.web_search_enabled.isChecked()),
        )
        self.config.set(
            "web_search_provider",
            str(self.web_provider.currentData()),
        )
        self.config.set(
            "brave_api_key",
            self.brave_api_key.text().strip(),
        )
        self.config.set(
            "web_search_results",
            int(self.web_results.value()),
        )
        self.config.set(
            "web_fetch_pages",
            int(self.web_fetch_pages.value()),
        )
        self.config.set(
            "web_timeout",
            int(self.web_timeout.value()),
        )
        self.config.set(
            "vision_enabled",
            bool(self.vision_enabled.isChecked()),
        )
        self.config.set(
            "vision_model",
            self.vision_model.text().strip(),
        )
        self.config.set(
            "vision_fallback_model",
            self.vision_fallback_model.text().strip(),
        )
        self.config.set(
            "vision_max_images",
            int(self.vision_max_images.value()),
        )
        self.config.set(
            "vision_max_image_mb",
            int(self.vision_max_image_mb.value()),
        )
        self.config.set(
            "brain_enabled",
            bool(self.brain_enabled.isChecked()),
        )
        self.config.set(
            "brain_context_limit",
            int(self.brain_context_limit.value()),
        )
        self.config.set(
            "brain_context_chars",
            int(self.brain_context_chars.value()),
        )
        self.config.set(
            "voice_enabled",
            bool(self.voice_enabled.isChecked()),
        )
        self.config.set(
            "voice_background_enabled",
            bool(
                self.voice_background_enabled.isChecked()
            ),
        )
        self.config.set(
            "chat_tts_auto_enabled",
            bool(
                self.chat_tts_auto_enabled.isChecked()
            ),
        )
        self.config.set(
            "chat_tts_max_chars",
            int(self.chat_tts_max_chars.value()),
        )
        self.config.set(
            "voice_show_transcript",
            bool(
                self.voice_show_transcript.isChecked()
            ),
        )
        self.config.set(
            "voice_stt_model",
            str(self.voice_stt_model.currentData()),
        )
        self.config.set(
            "voice_stt_device",
            str(self.voice_stt_device.currentData()),
        )
        self.config.set(
            "voice_stt_compute_type",
            (
                "float16"
                if str(
                    self.voice_stt_device.currentData()
                )
                == "cuda"
                else "int8"
            ),
        )
        self.config.set(
            "voice_reply_max_tokens",
            int(self.voice_reply_max_tokens.value()),
        )
        self.config.set(
            "voice_history_messages",
            int(self.voice_history_messages.value()),
        )

        proactive_min = int(
            self.proactive_min_minutes.value()
        )
        proactive_max = int(
            self.proactive_max_minutes.value()
        )
        if proactive_max < proactive_min:
            proactive_min, proactive_max = (
                proactive_max,
                proactive_min,
            )
            self.proactive_min_minutes.setValue(proactive_min)
            self.proactive_max_minutes.setValue(proactive_max)

        self.config.set(
            "proactive_output_mode",
            str(
                self.proactive_output_mode.currentData()
            ),
        )
        self.config.set(
            "proactive_enabled",
            bool(self.proactive_enabled.isChecked()),
        )
        self.config.set(
            "proactive_use_interval",
            bool(self.proactive_use_interval.isChecked()),
        )
        self.config.set(
            "proactive_random_chance_percent",
            int(self.proactive_random_chance.value()),
        )
        self.config.set(
            "proactive_min_minutes",
            proactive_min,
        )
        self.config.set(
            "proactive_max_minutes",
            proactive_max,
        )
        self.config.set(
            "proactive_context_messages",
            int(self.proactive_context_messages.value()),
        )
        self.config.set(
            "proactive_max_tokens",
            int(self.proactive_max_tokens.value()),
        )
        self.config.set(
            "proactive_notifications",
            bool(self.proactive_notifications.isChecked()),
        )
        self.config.set(
            "proactive_quiet_hours_enabled",
            bool(
                self.proactive_quiet_hours_enabled.isChecked()
            ),
        )
        self.config.set(
            "proactive_quiet_start",
            int(self.proactive_quiet_start.value()),
        )
        self.config.set(
            "proactive_quiet_end",
            int(self.proactive_quiet_end.value()),
        )
        self.config.save()

        if selected_language != previous_language:
            set_language(selected_language)
            retranslate_all(QApplication.instance())

        self.persona_store.update(
            name=self.persona_name.text(),
            identity=self.persona_identity.text(),
            character=self.persona_character.toPlainText(),
            speech_style=self.persona_style.toPlainText(),
            relationship=self.persona_relationship.toPlainText(),
            additional_instructions=self.persona_extra.toPlainText(),
        )

        self.save_button.setText("Сохранено")
        self.settings_saved.emit()

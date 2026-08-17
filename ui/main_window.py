from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
)

from app.config import AppConfig
from app.i18n import install_status_bar, translate_text
from services.brain_store import BrainStore
from services.action_service import ActionService
from services.action_store import ActionStore
from services.chat_store import ChatStore
from services.chat_memory_v1_context_service import ChatMemoryV1ContextService
from services.chat_memory_v1_decision_service import ChatMemoryV1DecisionService
from services.chat_memory_v1_store import ChatMemoryV1Store
from services.dataset_store import DatasetStore
from services.document_store import DocumentStore
from services.memory_store import MemoryStore
from services.media_profile_store import MediaProfileStore
from services.media_generation_service import MediaGenerationService
from services.persona_store import PersonaStore
from services.project_store import ProjectStore
from services.prompt_lab_store import PromptLabStore
from services.task_store import TaskStore
from services.topic_study_store import TopicStudyStore
from ui.pages.chat_page import NewChatPage
from ui.pages.voice_room_page import VoiceRoomPage
from ui.pages.chats_page import ChatsPage
from ui.pages.brain_page import BrainPage
from ui.pages.actions_page import ActionsPage
from ui.pages.dataset_page import DatasetPage
from ui.pages.diagnose_page import DiagnosePage
from ui.pages.documents_page import DocumentsPage
from ui.pages.memory_page import MemoryPage
from ui.pages.media_studio_page import MediaStudioPage
from ui.pages.video_studio_page import VideoStudioPage
from ui.pages.projects_page import ProjectsPage
from ui.pages.prompt_lab_page import PromptLabPage
from ui.pages.release_page import ReleasePage
from ui.pages.tasks_page import TasksPage
from ui.pages.topic_study_page import TopicStudyPage
from ui.pages.study_room_page import StudyRoomPage
from ui.pages.settings_page import SettingsPage
from ui.pages.appearance_page import AppearancePage
from ui.pages.web_search_page import WebSearchPage
from ui.sidebar import Sidebar
from ui.wallpaper import WallpaperWidget
from ui.setup_wizard import SetupWizard
from app.version import APP_AUTHOR, APP_NAME, APP_VERSION


class MainWindow(QMainWindow):
    def _assistant_display_name(self) -> str:
        return self.persona_store.get("name").strip() or "Assistant"

    def _ui_is_english(self) -> bool:
        return str(
            self.config.get("ui_language", "en")
        ).strip().casefold().startswith("en")

    def _localized(self, english: str, russian: str) -> str:
        return english if self._ui_is_english() else russian

    def _refresh_assistant_identity(self) -> None:
        display_name = self._assistant_display_name()
        self.tray_icon.setToolTip(display_name)
        self.sidebar.set_profile_name(display_name)
        page = getattr(self, "pages", {}).get("new_chat")
        if page is not None:
            page.refresh_assistant_name()

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        install_status_bar(self)
        self.config = config
        self.chat_store = ChatStore()
        self.memory_store = MemoryStore()
        self.chat_memory_v1_store = ChatMemoryV1Store()
        self.chat_memory_v1_context = ChatMemoryV1ContextService(
            self.chat_memory_v1_store,
            legacy_memory_path=(
                self.memory_store.path
                if bool(config.get("chat_memory_v1_legacy_social_readonly", False))
                else None
            ),
            relevance_threshold=float(config.get("chat_memory_v1_relevance_threshold", 2.5)),
            character_budget=int(config.get("chat_memory_v1_character_budget", 4200)),
            fact_limit=int(config.get("chat_memory_v1_fact_limit", 6)),
            diary_limit=int(config.get("chat_memory_v1_diary_limit", 4)),
            recent_important_limit=int(
                config.get("chat_memory_v1_recent_important_limit", 3)
            ),
            legacy_limit=int(config.get("chat_memory_v1_legacy_limit", 0)),
        )
        self.chat_memory_v1_decision = ChatMemoryV1DecisionService(
            self.chat_memory_v1_store,
            self.chat_store.path,
        )
        self.document_store = DocumentStore()
        self.persona_store = PersonaStore()
        self.project_store = ProjectStore()
        self.task_store = TaskStore()
        self.dataset_store = DatasetStore()
        self.brain_store = BrainStore()
        self.prompt_lab_store = PromptLabStore()
        self.topic_study_store = TopicStudyStore()
        self.action_store = ActionStore()
        self.action_service = ActionService(
            self.project_store,
            self.task_store,
            self.brain_store,
            self.topic_study_store,
            self.action_store,
        )
        self.media_profile_store = MediaProfileStore()
        self.media_service = MediaGenerationService(
            config,
            self.media_profile_store,
            self.brain_store,
        )

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(QSize(1180, 720))
        self.resize(1500, 900)

        self.tray_icon = QSystemTrayIcon(self)
        tray_image = self.windowIcon()
        if tray_image.isNull():
            tray_image = self.style().standardIcon(
                QStyle.SP_ComputerIcon
            )
        self.tray_icon.setIcon(tray_image)
        self.tray_icon.setToolTip(self._assistant_display_name())
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()

        root = WallpaperWidget(int(config.get("background_opacity", 78)))
        layout = QHBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)

        self.sidebar = Sidebar(
            display_name=self._assistant_display_name()
        )
        self.stack = QStackedWidget()

        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        new_chat = NewChatPage(
            config,
            self.chat_store,
            self.memory_store,
            self.persona_store,
            self.document_store,
            self.project_store,
            self.dataset_store,
            self.brain_store,
            self.action_service,
            self.chat_memory_v1_context,
            self.chat_memory_v1_decision,
        )
        voice = VoiceRoomPage(
            config,
            self.persona_store,
            self.memory_store,
        )
        chats = ChatsPage(self.chat_store)
        memory = MemoryPage(
            self.memory_store,
            self.chat_store,
            lambda: (
                new_chat.conversation_id,
                new_chat.active_project_id,
            ),
            self.project_store,
        )
        documents = DocumentsPage(self.document_store)
        settings = SettingsPage(config, self.persona_store)
        web_search = WebSearchPage(config)
        projects = ProjectsPage(self.project_store)
        tasks = TasksPage(
            self.task_store,
            self.project_store,
        )
        dataset = DatasetPage(self.dataset_store)
        brain = BrainPage(self.brain_store)
        prompt_lab = PromptLabPage(
            config,
            self.prompt_lab_store,
            self.dataset_store,
            self.brain_store,
            self.project_store,
        )
        study = TopicStudyPage(
            config,
            self.topic_study_store,
            self.brain_store,
        )
        # YUMIKO_STUDY_ROOM_V1
        study_room = StudyRoomPage(
            config,
            self.topic_study_store,
            self.brain_store,
        )
        actions = ActionsPage(
            self.action_service,
            self.action_store,
        )
        release = ReleasePage(config)
        media = MediaStudioPage(
            config,
            self.media_profile_store,
            self.media_service,
        )
        media.set_project_id_provider(
            lambda: new_chat.active_project_id
        )
        video = VideoStudioPage(
            config,
            self.media_profile_store,
            self.media_service,
        )
        appearance = AppearancePage()

        self.pages = {
            "new_chat": new_chat,
            "voice": voice,
            "chats": chats,
            "search": web_search,
            "projects": projects,
            "memories": memory,
            "documents": documents,
            "dataset": dataset,
            "tasks": tasks,
            "actions": actions,
            "brain": brain,
            "study_room": study_room,
            "study": study,
            "prompt_lab": prompt_lab,
            "media": media,
            "video": video,
            "appearance": appearance,
            "diagnose": DiagnosePage(config),
            "release": release,
            "settings": settings,
        }

        for page in self.pages.values():
            self.stack.addWidget(page)

        self.sidebar.page_selected.connect(self.show_page)
        new_chat.connection_changed.connect(self.sidebar.set_ollama_status)
        voice.status_message.connect(
            lambda message: self.statusBar().showMessage(
                message,
                5000,
            )
        )
        new_chat.conversations_changed.connect(chats.refresh)
        new_chat.memory_changed.connect(memory.refresh)
        new_chat.memory_changed.connect(self._memory_captured)
        new_chat.dataset_changed.connect(dataset.refresh)
        new_chat.dataset_changed.connect(self._dataset_updated)
        dataset.dataset_changed.connect(self._dataset_updated)
        prompt_lab.dataset_changed.connect(dataset.refresh)
        prompt_lab.dataset_changed.connect(self._dataset_updated)
        study.brain_changed.connect(brain.refresh)
        study.brain_changed.connect(self._brain_studied)
        actions.data_changed.connect(self._action_data_changed)
        new_chat.action_data_changed.connect(self._action_data_changed)
        new_chat.media_requested.connect(self._media_requested)
        new_chat.proactive_message_created.connect(
            self._notify_proactive_message
        )
        media.generation_progressed.connect(
            self.pages["new_chat"].update_chat_media_progress
        )
        media.generation_failed.connect(
            self.pages["new_chat"].fail_chat_media_progress
        )
        media.generation_completed.connect(self._media_completed)
        video.generation_progressed.connect(
            self.pages["new_chat"].update_chat_media_progress
        )
        video.generation_failed.connect(
            self.pages["new_chat"].fail_chat_media_progress
        )
        video.generation_completed.connect(self._media_completed)

        # YUMIKO_PREVIEW_ROUTE_B3_3_COMPLETE
        media.preview_completed.connect(
            lambda message, bundle: (
                self.pages["new_chat"]
                .complete_chat_media_progress(
                    bundle,
                    message,
                )
            )
        )
        self.pages["diagnose"].connection_changed.connect(self.sidebar.set_ollama_status)
        self.pages["diagnose"].data_restored.connect(self._data_restored)
        settings.opacity_changed.connect(root.set_background_opacity)
        settings.settings_saved.connect(self._settings_saved)
        release.setup_requested.connect(self.show_setup_wizard)

        chats.open_conversation.connect(self._open_conversation)
        chats.new_conversation.connect(self._new_conversation)

        projects.open_project_chat.connect(self._open_project_chat)
        projects.create_task.connect(self._create_task_for_project)
        projects.projects_changed.connect(tasks.refresh_projects)
        projects.projects_changed.connect(tasks.refresh)
        tasks.tasks_changed.connect(projects.refresh)

        self.show_page("new_chat")
        self.statusBar().showMessage(
            f"{APP_NAME} {APP_VERSION} • by {APP_AUTHOR}"
        )

    def show_page(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        if key == "chats":
            self.pages["chats"].refresh()
        if key == "memories":
            self.pages["memories"].refresh()
        if key == "documents":
            self.pages["documents"].refresh()
        if key == "projects":
            self.pages["projects"].refresh()
        if key == "tasks":
            self.pages["tasks"].refresh_projects()
            self.pages["tasks"].refresh()
        if key == "actions":
            self.pages["actions"].refresh()
        if key == "dataset":
            self.pages["dataset"].refresh()
        if key == "brain":
            self.pages["brain"].refresh()
        if key == "study":
            self.pages["study"].refresh()
        if key == "study_room":
            self.pages["study_room"].refresh()
        if key == "prompt_lab":
            self.pages["prompt_lab"].refresh_projects()
            self.pages["prompt_lab"].refresh()
        if key == "media":
            self.pages["media"].refresh_profiles()
        if key == "video":
            self.pages["video"].refresh_profiles()
        if key == "release":
            self.pages["release"].run_checks()
        if key == "settings":
            self.pages["settings"].refresh_model_settings()
        self.stack.setCurrentWidget(page)
        self.sidebar.select_page(key)

    def show_setup_wizard(self) -> None:
        wizard = SetupWizard(self.config, self)
        if wizard.exec():
            self.pages["new_chat"].refresh_models()
            self.pages["voice"].refresh_settings()
            self.pages["settings"].refresh_model_settings()

    def _open_conversation(self, conversation_id: int) -> None:
        self.pages["new_chat"].load_conversation(conversation_id)
        self.show_page("new_chat")

    def _new_conversation(self) -> None:
        self.pages["new_chat"].start_new_conversation()
        self.show_page("new_chat")

    def _open_project_chat(self, project_id: int) -> None:
        self.pages["new_chat"].start_project_conversation(project_id)
        self.show_page("new_chat")
        project = self.project_store.get(project_id)
        if project is not None:
            self.statusBar().showMessage(
                f"Открыт чат по проекту: {project.name}",
                5000,
            )

    def _create_task_for_project(self, project_id: int) -> None:
        self.show_page("tasks")
        self.pages["tasks"].start_new_task(project_id)

    def _memory_captured(self, count: int) -> None:
        self.statusBar().showMessage(
            self._localized(
                f"Memory updated: {count} item(s)",
                f"Память обновлена: {count} запись(и)",
            ),
            4000,
        )

    def _dataset_updated(self) -> None:
        self.statusBar().showMessage(
            "Dataset обновлён",
            3000,
        )

    def _brain_studied(self) -> None:
        self.statusBar().showMessage(
            "Новые знания добавлены в Brain",
            5000,
        )

    def _action_data_changed(self, sections: tuple) -> None:
        if "projects" in sections:
            self.pages["projects"].refresh()
            self.pages["tasks"].refresh_projects()
        if "tasks" in sections:
            self.pages["tasks"].refresh()
            self.pages["projects"].refresh()
        if "brain" in sections:
            self.pages["brain"].refresh()
        if "study" in sections:
            self.pages["study"].refresh()
        self.pages["actions"].refresh()
        self.statusBar().showMessage(
            self._localized(
                "Assistant command completed",
                "Команда ассистента выполнена",
            ),
            4000,
        )

    def _media_requested(
        self,
        kind: str,
        prompt: str,
        context_bundle: object,
    ) -> None:
        target_key = "video" if str(kind) == "video" else "media"
        self.pages[target_key].refresh_profiles()
        if target_key == "media":
            self.pages["media"].start_external_request(
                kind,
                prompt,
                context_bundle=(
                    context_bundle
                    if isinstance(context_bundle, dict)
                    else {}
                ),
            )
        else:
            self.pages[target_key].start_external_request(
                kind,
                prompt,
                context_bundle=(
                    context_bundle
                    if isinstance(context_bundle, dict)
                    else {}
                ),
            )
        self.statusBar().showMessage(
            "Контекст генерации собран и передан в ComfyUI",
            6000,
        )

    def _media_completed(
        self,
        kind: str,
        prompt: str,
        paths: object,
        context_bundle: object,
    ) -> None:
        clean_paths = [
            str(value)
            for value in (paths if isinstance(paths, list) else [])
        ]
        self.pages["new_chat"].add_generated_media(
            kind,
            prompt,
            clean_paths,
            context_bundle=(
                context_bundle
                if isinstance(context_bundle, dict)
                else {}
            ),
        )
        self.statusBar().showMessage(
            f"ComfyUI завершил генерацию: {len(clean_paths)} файл(а)",
            7000,
        )

    def _settings_saved(self) -> None:
        self._refresh_assistant_identity()
        self.statusBar().showMessage("Настройки и личность сохранены", 3000)
        self.pages["new_chat"].refresh_models()
        self.pages["new_chat"].refresh_proactive_settings()
        self.pages["new_chat"].refresh_chat_voice_settings()
        self.pages["voice"].refresh_settings()

    def _notify_proactive_message(self, text: str) -> None:
        if not bool(
            self.config.get("proactive_notifications", True)
        ):
            return
        if self.isActiveWindow() and not self.isMinimized():
            return
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        clean = " ".join(str(text).split())
        display_name = self._assistant_display_name()
        self.tray_icon.showMessage(
            self._localized(
                f"New message from {display_name}",
                f"Новое сообщение от {display_name}",
            ),
            clean[:240],
            QSystemTrayIcon.Information,
            9000,
        )

    def _data_restored(self) -> None:
        self.statusBar().showMessage(
            self._localized(
                "Backup restored — restart the application",
                "Backup восстановлен — перезапусти приложение",
            ),
            10000,
        )

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.paths import AVATAR_FILE


NAV_ITEMS = [
    ("new_chat", "💬  Новый чат"),
    ("voice", "🎙  Голосовая комната"),
    ("chats", "▣  Чаты"),
    ("search", "⌕  Поиск"),
    ("projects", "▤  Проекты"),
    ("memories", "◈  Память"),
    ("documents", "▱  Документы"),
    ("dataset", "◫  Датасет"),
    ("tasks", "◷  Задачи"),
    ("actions", "⚡  Действия"),
    ("brain", "✦  Мозг / Brain"),
    ("study_room", "📚  Study Room"),  # YUMIKO_STUDY_ROOM_V1
    ("study", "◎  Обучение"),
    ("prompt_lab", "⌘  Промпты"),
    ("media", "◉  Фото"),
    ("video", "▣  Видео"),
    ("appearance", "👤  Внешность"),
    ("diagnose", "◉  Диагностика"),
    ("release", "✓  Релиз"),
    ("settings", "⚙  Настройки"),
]


class Sidebar(QFrame):
    page_selected = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        display_name: str = "",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(220)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(7)

        profile = QFrame()
        profile.setObjectName("SidebarProfile")
        profile.setFixedHeight(64)
        profile_layout = QHBoxLayout(profile)
        profile_layout.setContentsMargins(9, 7, 9, 7)
        profile_layout.setSpacing(10)

        avatar = QLabel()
        avatar.setObjectName("SidebarAvatar")
        pixmap = QPixmap(str(AVATAR_FILE))
        if not pixmap.isNull():
            avatar.setPixmap(
                pixmap.scaled(
                    48,
                    48,
                    Qt.KeepAspectRatioByExpanding,
                    Qt.SmoothTransformation,
                )
            )
        avatar.setFixedSize(48, 48)
        avatar.setAlignment(Qt.AlignCenter)

        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 1, 0, 1)
        text_box.setSpacing(2)

        self.profile_name_label = QLabel(
            str(display_name).strip() or "Assistant"
        )
        self.profile_name_label.setObjectName("SidebarProfileName")
        status = QLabel("●  Ollama")
        status.setObjectName("Muted")
        self.status_label = status

        text_box.addWidget(self.profile_name_label)
        text_box.addWidget(status)

        profile_layout.addWidget(avatar)
        profile_layout.addLayout(text_box, 1)
        layout.addWidget(profile)
        layout.addSpacing(5)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}

        for index, (key, title) in enumerate(NAV_ITEMS):
            button = QPushButton(title)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, page=key: self.page_selected.emit(page)
            )
            self.group.addButton(button)
            self.buttons[key] = button
            layout.addWidget(button)
            if index in (5, 12):
                layout.addSpacing(4)

        layout.addStretch(1)
        self.buttons["new_chat"].setChecked(True)

    def set_profile_name(self, display_name: str) -> None:
        self.profile_name_label.setText(
            str(display_name).strip() or "Assistant"
        )

    def select_page(self, key: str) -> None:
        button = self.buttons.get(key)
        if button is not None:
            button.setChecked(True)

    def set_ollama_status(self, connected: bool) -> None:
        if connected:
            self.status_label.setText("●  Ollama подключён")
            self.status_label.setStyleSheet("color: #62d8a8;")
        else:
            self.status_label.setText("●  Ollama отключён")
            self.status_label.setStyleSheet("color: #ef7777;")

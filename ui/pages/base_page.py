from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class BasePage(QWidget):
    def __init__(self, title: str, subtitle: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(14)

        top = QFrame()
        top.setObjectName("TopBar")
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(20, 15, 20, 15)

        title_label = QLabel(title)
        title_label.setObjectName("PageTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("PageSubtitle")

        top_layout.addWidget(title_label)
        top_layout.addWidget(subtitle_label)
        outer.addWidget(top)

        self.content = QFrame()
        self.content.setObjectName("GlassPanel")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(18, 18, 18, 18)
        self.content_layout.setSpacing(12)
        outer.addWidget(self.content, 1)


def make_card(title: str, body: str) -> QFrame:
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(7)

    heading = QLabel(title)
    heading.setStyleSheet("font-size: 16px; font-weight: 700;")
    text = QLabel(body)
    text.setObjectName("Muted")
    text.setWordWrap(True)

    layout.addWidget(heading)
    layout.addWidget(text)
    return card

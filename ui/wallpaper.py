from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from app.paths import BACKGROUND_FILE


class WallpaperWidget(QWidget):
    def __init__(self, opacity: int = 100, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("WallpaperRoot")
        self._opacity = max(0, min(100, opacity))
        self._pixmap = QPixmap(str(BACKGROUND_FILE))

    def set_background_opacity(self, opacity: int) -> None:
        self._opacity = max(0, min(100, opacity))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        if not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                self.size(),
                Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            painter.setOpacity(self._opacity / 100.0)
            painter.drawPixmap(x, y, scaled)

        painter.setOpacity(1.0)
        painter.fillRect(self.rect(), QColor(5, 7, 14, 10))
        super().paintEvent(event)

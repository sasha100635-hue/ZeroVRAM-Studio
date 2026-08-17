from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class ClickableImageLabel(QLabel):
    clicked = Signal()

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class ImageViewerDialog(QDialog):
    def __init__(self, image_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = Path(image_path)
        self._pixmap = QPixmap(str(self._path))
        self._scale = 1.0

        self.setWindowTitle(f"Просмотр: {self._path.name}")
        self.resize(1080, 760)
        self.setMinimumSize(640, 420)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        bar = QHBoxLayout()
        self.info = QLabel(str(self._path))
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bar.addWidget(self.info, 1)

        zoom_out = QPushButton("−")
        zoom_out.clicked.connect(self.zoom_out)
        bar.addWidget(zoom_out)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(64)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar.addWidget(self.zoom_label)

        zoom_in = QPushButton("+")
        zoom_in.clicked.connect(self.zoom_in)
        bar.addWidget(zoom_in)

        actual = QPushButton("100%")
        actual.clicked.connect(self.reset_zoom)
        bar.addWidget(actual)

        fit = QPushButton("Вписать")
        fit.clicked.connect(self.fit_to_window)
        bar.addWidget(fit)

        open_external = QPushButton("Открыть файл")
        open_external.clicked.connect(self.open_external)
        bar.addWidget(open_external)

        close = QPushButton("Закрыть")
        close.clicked.connect(self.close)
        bar.addWidget(close)
        root.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.image_label)
        root.addWidget(self.scroll, 1)
        self._render()

    def _render(self) -> None:
        if self._pixmap.isNull():
            self.image_label.setPixmap(QPixmap())
            self.image_label.setText(f"Не удалось загрузить:\n{self._path.name}")
            self.zoom_label.setText("—")
            return
        width = max(1, int(self._pixmap.width() * self._scale))
        height = max(1, int(self._pixmap.height() * self._scale))
        scaled = self._pixmap.scaled(
            width,
            height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.image_label.setText("")
        self.image_label.setPixmap(scaled)
        self.zoom_label.setText(f"{int(round(self._scale * 100))}%")

    def zoom_in(self) -> None:
        self._scale = min(8.0, self._scale * 1.15)
        self._render()

    def zoom_out(self) -> None:
        self._scale = max(0.05, self._scale / 1.15)
        self._render()

    def reset_zoom(self) -> None:
        self._scale = 1.0
        self._render()

    def fit_to_window(self) -> None:
        if self._pixmap.isNull():
            return
        viewport = self.scroll.viewport().size()
        x_scale = viewport.width() / max(1, self._pixmap.width())
        y_scale = viewport.height() / max(1, self._pixmap.height())
        self._scale = max(0.05, min(8.0, min(x_scale, y_scale)))
        self._render()

    def open_external(self) -> None:
        if self._path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path)))

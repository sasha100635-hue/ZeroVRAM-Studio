from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from services.reference_manager_service import (
    ReferenceManagerService,
)
from ui.image_viewer import (
    ClickableImageLabel,
    ImageViewerDialog,
)


class ReferenceDropLabel(
    ClickableImageLabel
):
    file_dropped = Signal(str)

    def __init__(
        self,
        text: str = "",
        parent=None,
    ) -> None:
        super().__init__(
            text,
            parent,
        )
        self.setAcceptDrops(True)

    def dragEnterEvent(
        self,
        event,
    ) -> None:
        urls = event.mimeData().urls()

        if (
            urls
            and urls[0].isLocalFile()
        ):
            suffix = Path(
                urls[0].toLocalFile()
            ).suffix.casefold()

            if suffix in {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".bmp",
            }:
                event.acceptProposedAction()
                return

        event.ignore()

    def dropEvent(
        self,
        event,
    ) -> None:
        urls = event.mimeData().urls()

        if (
            urls
            and urls[0].isLocalFile()
        ):
            self.file_dropped.emit(
                urls[0].toLocalFile()
            )
            event.acceptProposedAction()
            return

        event.ignore()


class ReferenceManagerWidget(
    QGroupBox
):
    reference_changed = Signal(str)

    def __init__(
        self,
        config: AppConfig,
        profile_provider: Callable[
            [],
            object | None,
        ],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "Reference Manager",
            parent,
        )

        self.config = config
        self.profile_provider = (
            profile_provider
        )
        self.store = (
            ReferenceManagerService()
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            10,
            10,
            10,
            10,
        )
        layout.setSpacing(10)

        self.preview = ReferenceDropLabel(
            "Перетащи референс сюда\n"
            "или нажми «Добавить»"
        )
        self.preview.setAlignment(
            Qt.AlignCenter
        )
        self.preview.setFixedSize(
            150,
            150,
        )
        self.preview.setObjectName(
            "Card"
        )
        self.preview.setWordWrap(True)
        self.preview.setToolTip(
            "PNG, JPG, JPEG, WEBP или BMP"
        )

        layout.addWidget(
            self.preview
        )

        controls = QVBoxLayout()

        self.combo = QComboBox()
        self.combo.setMinimumWidth(260)

        self.add_button = QPushButton(
            "Добавить референс"
        )
        self.delete_button = QPushButton(
            "Удалить из библиотеки"
        )
        self.folder_button = QPushButton(
            "Открыть библиотеку"
        )

        self.binding_label = QLabel()
        self.binding_label.setWordWrap(True)
        self.binding_label.setObjectName(
            "WorkspaceStat"
        )

        buttons = QHBoxLayout()
        buttons.addWidget(
            self.add_button
        )
        buttons.addWidget(
            self.delete_button
        )
        buttons.addWidget(
            self.folder_button
        )

        controls.addWidget(
            QLabel("Активный референс")
        )
        controls.addWidget(
            self.combo
        )
        controls.addLayout(
            buttons
        )
        controls.addWidget(
            self.binding_label
        )
        controls.addStretch(1)

        layout.addLayout(
            controls,
            1,
        )

        self.combo.currentIndexChanged.connect(
            self._changed
        )
        self.add_button.clicked.connect(
            self.add_reference
        )
        self.delete_button.clicked.connect(
            self.delete_reference
        )
        self.folder_button.clicked.connect(
            self.open_folder
        )
        self.preview.file_dropped.connect(
            self.import_path
        )
        self.preview.clicked.connect(
            self.open_preview
        )

        self.refresh()

    def refresh(
        self,
        selected_id: str = "",
    ) -> None:
        requested = (
            selected_id
            or str(
                self.config.get(
                    "media_reference_id",
                    "",
                )
            )
        )

        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem(
            "Без референса",
            "",
        )

        for item in self.store.list():
            self.combo.addItem(
                item.name,
                item.id,
            )

        index = self.combo.findData(
            requested
        )

        self.combo.setCurrentIndex(
            index
            if index >= 0
            else 0
        )
        self.combo.blockSignals(False)

        self._changed()

    def current_item(self):
        reference_id = str(
            self.combo.currentData()
            or ""
        )

        return (
            self.store.get(reference_id)
            if reference_id
            else None
        )

    def selected_path(self) -> str:
        item = self.current_item()

        return (
            item.path
            if item is not None
            else ""
        )

    def add_reference(self) -> None:
        path, _ = (
            QFileDialog.getOpenFileName(
                self,
                "Добавить референс",
                "",
                (
                    "Images "
                    "(*.png *.jpg *.jpeg "
                    "*.webp *.bmp)"
                ),
            )
        )

        if path:
            self.import_path(path)

    def import_path(
        self,
        path: str,
    ) -> None:
        try:
            item = self.store.import_file(
                Path(path)
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Референс",
                str(exc),
            )
            return

        self.refresh(item.id)

    def delete_reference(self) -> None:
        item = self.current_item()

        if item is None:
            return

        answer = QMessageBox.question(
            self,
            "Удалить референс",
            (
                f"Удалить «{item.name}» "
                "из библиотеки?"
            ),
        )

        if answer != QMessageBox.Yes:
            return

        self.store.delete(item.id)

        self.config.set(
            "media_reference_id",
            "",
        )
        self.config.save()

        self.refresh()

    def open_folder(self) -> None:
        self.store.references_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        QDesktopServices.openUrl(
            QUrl.fromLocalFile(
                str(
                    self.store.references_dir
                )
            )
        )

    def open_preview(self) -> None:
        item = self.current_item()

        if (
            item is None
            or not Path(item.path).is_file()
        ):
            return

        ImageViewerDialog(
            item.path,
            self,
        ).exec()

    def refresh_binding_status(
        self,
    ) -> None:
        item = self.current_item()
        profile = self.profile_provider()

        if item is None:
            self.binding_label.setText(
                "Референс не выбран. "
                "Workflow работает как раньше."
            )
            return

        if profile is None:
            self.binding_label.setText(
                "Референс выбран. "
                "Выбери workflow для проверки "
                "LoadImage."
            )
            return

        bindings = getattr(
            profile,
            "bindings",
            {},
        ).get(
            "reference_image",
            [],
        )

        if bindings:
            self.binding_label.setText(
                "✓ Workflow принимает референс "
                "через reference_image."
            )
        else:
            self.binding_label.setText(
                "! В workflow не найдена "
                "reference_image. Проверь узел "
                "LoadImage через «Привязки»."
            )

    def _changed(self) -> None:
        item = self.current_item()

        reference_id = (
            item.id
            if item is not None
            else ""
        )

        self.config.set(
            "media_reference_id",
            reference_id,
        )
        self.config.save()

        if item is None:
            self.preview.setPixmap(
                QPixmap()
            )
            self.preview.setText(
                "Перетащи референс сюда\n"
                "или нажми «Добавить»"
            )
        else:
            pixmap = QPixmap(
                item.path
            )

            if pixmap.isNull():
                self.preview.setPixmap(
                    QPixmap()
                )
                self.preview.setText(
                    item.name
                )
            else:
                self.preview.setText("")
                self.preview.setPixmap(
                    pixmap.scaled(
                        142,
                        142,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )

        self.refresh_binding_status()

        self.reference_changed.emit(
            self.selected_path()
        )

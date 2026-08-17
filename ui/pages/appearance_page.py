from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from services.yumiko_profile_service import (
    APPEARANCE_FIELD_LABELS,
    build_appearance_text,
    load_appearance_fields,
    save_appearance_fields,
)
from ui.pages.base_page import BasePage


FIELD_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Общее",
        (
            "general_description",
            "height",
            "body_build",
            "proportions",
            "distinctive_features",
        ),
    ),
    (
        "Лицо",
        (
            "face_shape",
            "facial_features",
            "forehead",
            "cheekbones",
            "cheeks",
            "jawline",
            "chin",
        ),
    ),
    (
        "Глаза и брови",
        (
            "eye_color",
            "eye_shape",
            "eye_size",
            "eye_set",
            "eye_details",
            "eyebrow_shape",
            "eyebrow_color",
            "eyebrow_thickness",
        ),
    ),
    (
        "Нос и губы",
        (
            "nose_shape",
            "nose_size",
            "nose_details",
            "lip_shape",
            "lip_fullness",
            "lip_color",
        ),
    ),
    (
        "Волосы",
        (
            "hair_color",
            "hair_length",
            "hair_texture",
            "hairstyle",
            "hair_parting",
            "bangs",
            "hair_volume",
            "hair_details",
        ),
    ),
    (
        "Кожа",
        (
            "skin_tone",
            "skin_undertone",
            "skin_details",
            "skin_marks",
        ),
    ),
    (
        "Дополнительно",
        (
            "other_features",
            "additional_notes",
        ),
    ),
)

FIELD_LABELS = dict(APPEARANCE_FIELD_LABELS)
LONG_FIELDS = {
    "general_description",
    "distinctive_features",
    "facial_features",
    "eye_details",
    "hair_details",
    "skin_details",
    "other_features",
    "additional_notes",
}


class AppearancePage(BasePage):
    def __init__(self) -> None:
        super().__init__(
            "Внешность",
            "Структурированная внешность Юмико. Сохраняется только то, что введено вручную.",
        )
        self.editors: dict[str, QWidget] = {}

        tools = QHBoxLayout()
        self.reload_button = QPushButton("Перезагрузить")
        self.save_button = QPushButton("Сохранить")
        self.save_button.setObjectName("PrimaryButton")
        self.state_label = QLabel("")
        tools.addWidget(self.reload_button)
        tools.addWidget(self.save_button)
        tools.addWidget(self.state_label, 1)
        self.content_layout.addLayout(tools)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(12)

        for title, keys in FIELD_GROUPS:
            box = QGroupBox(title)
            form = QFormLayout(box)
            form.setSpacing(8)
            for key in keys:
                editor = self._create_editor(key)
                self.editors[key] = editor
                form.addRow(FIELD_LABELS[key], editor)
            root.addWidget(box)

        preview_box = QGroupBox("Итоговая сводка")
        preview_layout = QVBoxLayout(preview_box)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMinimumHeight(160)
        preview_layout.addWidget(self.preview)
        root.addWidget(preview_box)
        root.addStretch(1)

        scroll.setWidget(container)
        self.content_layout.addWidget(scroll, 1)

        self.reload_button.clicked.connect(self.load_fields)
        self.save_button.clicked.connect(self.save_fields)
        self.load_fields()

    def _create_editor(self, key: str) -> QWidget:
        if key in LONG_FIELDS:
            editor = QPlainTextEdit()
            editor.setMinimumHeight(58)
            editor.setMaximumHeight(82)
            editor.textChanged.connect(self._refresh_preview)
            return editor
        editor = QLineEdit()
        editor.textChanged.connect(self._refresh_preview)
        return editor

    @staticmethod
    def _value(editor: QWidget) -> str:
        if isinstance(editor, QPlainTextEdit):
            return editor.toPlainText().strip()
        if isinstance(editor, QLineEdit):
            return editor.text().strip()
        return ""

    def _collect(self) -> dict[str, str]:
        return {key: self._value(editor) for key, editor in self.editors.items()}

    def load_fields(self) -> None:
        fields = load_appearance_fields()
        for key, editor in self.editors.items():
            value = fields.get(key, "")
            if isinstance(editor, QPlainTextEdit):
                editor.setPlainText(value)
            elif isinstance(editor, QLineEdit):
                editor.setText(value)
        self._refresh_preview()
        self.state_label.setText("Загружено")

    def _refresh_preview(self) -> None:
        text = build_appearance_text(self._collect())
        self.preview.setPlainText(
            text or "Поля пока пустые. Заполни нужное и нажми «Сохранить»."
        )

    def save_fields(self) -> None:
        save_appearance_fields(self._collect())
        self._refresh_preview()
        self.state_label.setText("Сохранено")
        QMessageBox.information(self, "Готово", "Внешность Юмико сохранена.")

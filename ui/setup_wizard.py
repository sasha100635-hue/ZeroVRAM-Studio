from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig
from app.version import APP_NAME, APP_VERSION
from services.ollama_client import OllamaClient
from services.release_service import ReleaseService


class SetupWizard(QDialog):
    def __init__(
        self,
        config: AppConfig,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.release = ReleaseService()
        self.index = 0

        self.setWindowTitle(f"{APP_NAME} - Initial Setup")
        self.setObjectName("SetupWizard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.resize(760, 520)
        self.setMinimumSize(680, 460)
        self.setModal(True)
        self.setStyleSheet(
            """
            QDialog#SetupWizard {
                background-color: #121426;
                color: #f7f2fa;
            }

            QDialog#SetupWizard QWidget {
                background-color: transparent;
                color: #f7f2fa;
            }

            QDialog#SetupWizard QLabel {
                background-color: transparent;
                color: #f7f2fa;
                font-size: 14px;
            }

            QDialog#SetupWizard QLabel#SetupTitle {
                color: #ffffff;
                font-size: 26px;
                font-weight: 800;
                padding: 2px 0 10px 2px;
            }

            QDialog#SetupWizard QLabel#SetupLead {
                color: #f7f2fa;
                font-size: 16px;
                line-height: 1.35;
            }

            QDialog#SetupWizard QLabel#SetupMuted {
                color: #c9c1d4;
                font-size: 13px;
            }

            QDialog#SetupWizard QStackedWidget {
                background-color: rgba(29, 28, 52, 245);
                border: 1px solid rgba(232, 119, 205, 135);
                border-radius: 16px;
            }

            QDialog#SetupWizard QCheckBox {
                color: #f7f2fa;
                spacing: 8px;
            }

            QDialog#SetupWizard QPushButton {
                min-height: 38px;
                padding: 0 20px;
                border-radius: 11px;
                border: 1px solid rgba(220, 134, 207, 150);
                background-color: #343750;
                color: #ffffff;
                font-size: 14px;
                font-weight: 650;
            }

            QDialog#SetupWizard QPushButton:hover {
                background-color: #454966;
                border-color: rgba(245, 158, 225, 210);
            }

            QDialog#SetupWizard QPushButton:pressed {
                background-color: #292c43;
            }

            QDialog#SetupWizard QPushButton:disabled {
                background-color: #24273b;
                border-color: rgba(120, 120, 145, 90);
                color: #777b91;
            }

            QDialog#SetupWizard QPushButton#PrimaryButton {
                background-color: #a13f88;
                border-color: #d968b9;
                color: #ffffff;
            }

            QDialog#SetupWizard QPushButton#PrimaryButton:hover {
                background-color: #b94d9d;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel(f"{APP_NAME} {APP_VERSION}")
        title.setObjectName("SetupTitle")
        root.addWidget(title)

        self.stack = QStackedWidget()
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self._welcome_page())
        self.stack.addWidget(self._model_page())
        self.stack.addWidget(self._finish_page())
        root.addWidget(self.stack, 1)

        navigation = QHBoxLayout()
        self.back_button = QPushButton("Назад")
        self.next_button = QPushButton("Дальше")
        self.finish_button = QPushButton("Завершить")
        self.finish_button.setObjectName("PrimaryButton")
        self.finish_button.hide()
        navigation.addWidget(self.back_button)
        navigation.addStretch(1)
        navigation.addWidget(self.next_button)
        navigation.addWidget(self.finish_button)
        root.addLayout(navigation)

        self.back_button.clicked.connect(self.back)
        self.next_button.clicked.connect(self.next)
        self.finish_button.clicked.connect(self.finish)
        self._sync_navigation()

    def _welcome_page(self) -> QWidget:
        page = QWidget()
        page.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(16)
        text = QLabel(
            "Мастер проверит локальное хранилище и Ollama, затем позволит "
            "явно выбрать установленную модель. Никакие пользовательские "
            "данные не удаляются и не отправляются наружу."
        )
        text.setObjectName("SetupLead")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignTop)
        layout.addWidget(text)
        layout.addStretch(1)
        return page

    def _model_page(self) -> QWidget:
        page = QWidget()
        page.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(14)
        model_label = QLabel(
            "Основная модель для чата и внутренних инструментов:"
        )
        model_label.setObjectName("SetupLead")
        model_label.setWordWrap(True)
        layout.addWidget(model_label)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setMinimumHeight(38)
        self.model_combo.setInsertPolicy(
            QComboBox.InsertPolicy.NoInsert
        )
        configured_model = str(
            self.config.get("selected_model", "")
        ).strip()
        if configured_model:
            self.model_combo.addItem(
                configured_model,
                configured_model,
            )
            self.model_combo.setCurrentText(configured_model)
        else:
            self.model_combo.setCurrentText("")
        self.model_combo.lineEdit().setPlaceholderText(
            "Нажми проверку и выбери модель Ollama"
        )
        layout.addWidget(self.model_combo)

        self.use_for_vision = QCheckBox(
            "Использовать эту же модель для анализа изображений"
        )
        current_vision = str(
            self.config.get("vision_model", "")
        ).strip()
        self.use_for_vision.setChecked(
            not current_vision or current_vision == configured_model
        )
        layout.addWidget(self.use_for_vision)

        self.check_result = QLabel("Проверка ещё не запускалась.")
        self.check_result.setObjectName("SetupMuted")
        self.check_result.setWordWrap(True)
        self.check_result.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        layout.addWidget(self.check_result)

        check_button = QPushButton("Проверить Ollama и хранилище")
        check_button.setObjectName("PrimaryButton")
        check_button.clicked.connect(self.run_checks)
        layout.addWidget(check_button)
        layout.addStretch(1)
        return page

    def _finish_page(self) -> QWidget:
        page = QWidget()
        page.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(14)
        text = QLabel(
            "Юмико готова. После завершения можно открыть Diagnose или "
            "Release для полного smoke-test, backup и support bundle."
        )
        text.setObjectName("SetupLead")
        text.setWordWrap(True)
        layout.addWidget(text)
        self.show_again = QCheckBox(
            "Показывать мастер при следующем запуске"
        )
        layout.addWidget(self.show_again)
        layout.addStretch(1)
        return page

    def run_checks(self) -> None:
        ollama_url = str(
            self.config.get("ollama_url")
        )
        checks = self.release.local_checks()

        try:
            models = OllamaClient(
                ollama_url,
                timeout=15,
            ).list_models()
            current = self.model_combo.currentText().strip()
            self.model_combo.blockSignals(True)
            try:
                self.model_combo.clear()
                for model in models:
                    clean = str(model).strip()
                    if clean:
                        self.model_combo.addItem(clean, clean)
                if current:
                    index = self.model_combo.findText(current)
                    if index < 0:
                        self.model_combo.addItem(current, current)
                    self.model_combo.setCurrentText(current)
                elif models:
                    self.model_combo.setCurrentIndex(-1)
                    self.model_combo.setCurrentText("")
            finally:
                self.model_combo.blockSignals(False)
        except Exception:
            models = []

        selected_model = self.model_combo.currentText().strip()
        checks.append(
            self.release.ollama_check(
                ollama_url,
                selected_model,
            )
        )
        lines = [
            f"[{item.status}] {item.name}: {item.details}"
            for item in checks
        ]
        if models:
            lines.append(
                f"[OK] Доступные модели: {len(models)}"
            )
        self.check_result.setText("\n".join(lines))

    def next(self) -> None:
        self.index = min(self.stack.count() - 1, self.index + 1)
        self.stack.setCurrentIndex(self.index)
        self._sync_navigation()

    def back(self) -> None:
        self.index = max(0, self.index - 1)
        self.stack.setCurrentIndex(self.index)
        self._sync_navigation()

    def finish(self) -> None:
        selected_model = self.model_combo.currentText().strip()
        if not selected_model:
            QMessageBox.warning(
                self,
                "Модель не выбрана",
                "Выбери установленную модель Ollama или введи её точное имя.",
            )
            self.index = 1
            self.stack.setCurrentIndex(self.index)
            self._sync_navigation()
            return

        self.config.set("selected_model", selected_model)
        if self.use_for_vision.isChecked():
            self.config.set("vision_model", selected_model)
            self.config.set("vision_fallback_model", "")
        else:
            self.config.set("vision_model", "")
            self.config.set("vision_fallback_model", "")
        self.config.set(
            "setup_completed",
            not self.show_again.isChecked(),
        )
        self.config.set("last_release_version", APP_VERSION)
        self.config.save()
        self.accept()

    def _sync_navigation(self) -> None:
        self.back_button.setEnabled(self.index > 0)
        final = self.index == self.stack.count() - 1
        self.next_button.setVisible(not final)
        self.finish_button.setVisible(final)

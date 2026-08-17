from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import AppConfig
from app.i18n import install_runtime_i18n
from app.theme import APP_STYLESHEET
from app.version import APP_AUTHOR, APP_NAME
from services.runtime_guard import RuntimeGuard
from ui.main_window import MainWindow
from ui.pink_popup_style import install_pink_popup_style


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_AUTHOR)
    app.setStyleSheet(APP_STYLESHEET)

    config = AppConfig()
    install_runtime_i18n(app, config)
    guard = RuntimeGuard()
    start = guard.start()

    original_hook = sys.excepthook

    def exception_hook(exc_type, exc_value, exc_traceback):
        path = guard.record_exception(
            exc_type,
            exc_value,
            exc_traceback,
        )
        try:
            QMessageBox.critical(
                None,
                f"{APP_NAME} - Error",
                (
                    "Юмико столкнулась с необработанной ошибкой.\n\n"
                    f"Лог сохранён:\n{path}"
                ),
            )
        finally:
            original_hook(exc_type, exc_value, exc_traceback)

    sys.excepthook = exception_hook
    app.aboutToQuit.connect(guard.mark_clean_exit)

    window = MainWindow(config)
    install_pink_popup_style()
    window.show()

    if start.previous_unclean_exit and bool(
        config.get("crash_recovery_enabled", True)
    ):
        def show_recovery() -> None:
            QMessageBox.warning(
                window,
                "Восстановление после сбоя",
                (
                    "Предыдущий сеанс завершился некорректно. "
                    "Данные SQLite проверяются транзакционно.\n\n"
                    "Открой Release или Diagnose, чтобы запустить проверку "
                    "и создать backup."
                ),
            )
            guard.clear_previous_crash()

        QTimer.singleShot(350, show_recovery)

    if not bool(config.get("setup_completed", False)):
        QTimer.singleShot(600, window.show_setup_wizard)

    return app.exec()

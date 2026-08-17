from __future__ import annotations

from PySide6.QtWidgets import QApplication


def install_pink_popup_style() -> None:
    app = QApplication.instance()

    if app is None:
        return

    marker = "YUMIKO_PINK_POPUPS_V1"
    current = app.styleSheet() or ""

    if marker in current:
        return

    qss = """
/* YUMIKO_PINK_POPUPS_V1 */

/* Combo dropdowns */
QComboBox QAbstractItemView {
    background-color: #2b1638;
    color: #ffeaff;
    border: 1px solid #f06bdc;
    outline: 0;
    selection-background-color: #b84edc;
    selection-color: #ffffff;
}

QComboBox QAbstractItemView::item {
    min-height: 28px;
    padding: 6px 10px;
    color: #ffeaff;
    background: transparent;
}

QComboBox QAbstractItemView::item:hover {
    background-color: rgba(255, 104, 210, 0.35);
    color: #ffffff;
}

QComboBox QAbstractItemView::item:selected {
    background-color: #b84edc;
    color: #ffffff;
}

/* Menus */
QMenu {
    background-color: #2b1638;
    color: #ffeaff;
    border: 1px solid #f06bdc;
    padding: 4px;
}

QMenu::item {
    padding: 7px 22px;
    background: transparent;
    color: #ffeaff;
}

QMenu::item:selected {
    background-color: #b84edc;
    color: #ffffff;
}

/* Generic popup/list views */
QAbstractItemView,
QListView,
QTreeView,
QTableView {
    background-color: #21122e;
    alternate-background-color: #2b1638;
    color: #ffeaff;
    border: 1px solid #bd5cff;
    selection-background-color: #b84edc;
    selection-color: #ffffff;
    outline: 0;
}

QAbstractItemView::item {
    color: #ffeaff;
    background: transparent;
}

QAbstractItemView::item:hover {
    background-color: rgba(255, 104, 210, 0.35);
    color: #ffffff;
}

QAbstractItemView::item:selected {
    background-color: #b84edc;
    color: #ffffff;
}

/* Dialogs and small utility windows */
QDialog {
    background-color: #1e1029;
    color: #ffeaff;
}

QDialog QLabel,
QDialog QCheckBox,
QDialog QRadioButton,
QDialog QGroupBox {
    color: #ffeaff;
}

QDialog QLineEdit,
QDialog QTextEdit,
QDialog QPlainTextEdit,
QDialog QSpinBox,
QDialog QDoubleSpinBox,
QDialog QComboBox {
    background-color: #2b1638;
    color: #ffeaff;
    border: 1px solid #9f55d8;
    border-radius: 8px;
    padding: 6px;
    selection-background-color: #b84edc;
    selection-color: #ffffff;
}

QToolTip {
    background-color: #2b1638;
    color: #ffeaff;
    border: 1px solid #f06bdc;
    padding: 6px;
}
"""

    app.setStyleSheet(
        current.rstrip() + "\n\n" + qss.strip() + "\n"
    )

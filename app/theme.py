APP_STYLESHEET = """
QWidget {
    color: #eef1f8;
    font-family: "Segoe UI";
    font-size: 13px;
}

QMainWindow, QWidget#WallpaperRoot {
    background: transparent;
}

QFrame#Sidebar,
QFrame#GlassPanel,
QFrame#TopBar,
QFrame#Composer,
QFrame#Card {
    border: 1px solid rgba(181, 105, 177, 105);
    border-radius: 16px;
}

QFrame#GlassPanel {
    background-color: rgba(11, 15, 28, 92);
}

QFrame#TopBar {
    background-color: rgba(13, 17, 31, 145);
}

QFrame#Composer {
    background-color: rgba(14, 17, 30, 188);
}

QFrame#Card {
    background-color: rgba(18, 20, 36, 198);
}

QFrame#Sidebar {
    background-color: rgba(8, 12, 23, 205);
}

QLabel#Brand {
    font-size: 23px;
    font-weight: 700;
    color: #ffffff;
}

QLabel#PageTitle {
    font-size: 26px;
    font-weight: 700;
    color: #ffffff;
}

QLabel#PageSubtitle,
QLabel#Muted {
    color: #98a1b5;
}

QPushButton {
    min-height: 36px;
    padding: 0 14px;
    border-radius: 10px;
    border: 1px solid rgba(124, 93, 170, 90);
    background-color: rgba(31, 39, 60, 220);
    color: #edf0f8;
}

QPushButton:hover {
    background-color: rgba(50, 45, 75, 235);
    border-color: rgba(219, 91, 180, 150);
}

QPushButton:pressed {
    background-color: rgba(86, 50, 95, 235);
}

QPushButton#PrimaryButton {
    background-color: #ad3f92;
    border: 1px solid #cf62b2;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover {
    background-color: #c451a7;
}

QPushButton#NavButton {
    text-align: left;
    padding-left: 16px;
    border: 0;
    background: transparent;
    color: #aeb7c8;
}

QPushButton#NavButton:hover {
    background-color: rgba(145, 62, 133, 90);
    color: #ffffff;
}

QPushButton#NavButton:checked {
    background-color: rgba(167, 56, 143, 155);
    color: #ffffff;
    font-weight: 600;
}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: rgba(8, 12, 24, 190);
    border: 1px solid rgba(123, 99, 165, 110);
    border-radius: 10px;
    padding: 8px;
    selection-background-color: #a33f8c;
}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {
    border: 1px solid #ca58ac;
}

QComboBox::drop-down {
    border: 0;
    width: 28px;
}

QScrollArea {
    border: 0;
    background: transparent;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}

QScrollBar:vertical {
    background: rgba(8, 12, 22, 160);
    width: 10px;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background: rgba(174, 71, 148, 170);
    border-radius: 5px;
    min-height: 32px;
}

QSlider::groove:horizontal {
    height: 6px;
    background: rgba(72, 78, 97, 180);
    border-radius: 3px;
}

QSlider::handle:horizontal {
    width: 16px;
    margin: -5px 0;
    border-radius: 8px;
    background: #cf5bb0;
}

QStatusBar {
    background-color: rgba(6, 10, 18, 230);
    color: #9ea7b9;
}
"""

# Extra widgets introduced in v0.2.0.
APP_STYLESHEET += """
QListWidget, QTableWidget, QTabWidget::pane {
    background-color: rgba(8, 12, 24, 172);
    border: 1px solid rgba(123, 99, 165, 100);
    border-radius: 10px;
}

QListWidget::item {
    padding: 12px;
    border-bottom: 1px solid rgba(110, 90, 145, 50);
}

QListWidget::item:selected, QTableWidget::item:selected {
    background-color: rgba(167, 56, 143, 150);
    color: white;
}

QHeaderView::section {
    background-color: rgba(25, 31, 48, 235);
    color: #dfe4ef;
    padding: 8px;
    border: 0;
    border-right: 1px solid rgba(110, 90, 145, 50);
}

QTabBar::tab {
    background-color: rgba(26, 33, 51, 220);
    color: #aeb7c8;
    padding: 10px 18px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
}

QTabBar::tab:selected {
    background-color: rgba(167, 56, 143, 155);
    color: white;
}
"""


APP_STYLESHEET += """
QFrame#AssistantBubble {
    background-color: rgba(20, 17, 34, 218);
    border: 1px solid rgba(205, 85, 174, 150);
    border-radius: 17px;
}

QFrame#UserBubble {
    background-color: rgba(112, 43, 96, 220);
    border: 1px solid rgba(236, 111, 198, 170);
    border-radius: 17px;
}

QWidget#MessagesHost {
    background: transparent;
}

QLabel#MessageText {
    background: transparent;
    color: #ffffff;
    font-size: 14px;
}
"""


APP_STYLESHEET += """
QFrame#DropZone {
    background-color: rgba(45, 24, 54, 150);
    border: 2px dashed rgba(235, 108, 198, 165);
    border-radius: 14px;
}

QFrame#DropZone[dropActive="true"] {
    background-color: rgba(157, 59, 135, 190);
    border: 2px solid rgba(255, 154, 224, 230);
}
"""


APP_STYLESHEET += """
QFrame#AttachmentTray {
    background-color: rgba(30, 19, 42, 205);
    border: 1px solid rgba(233, 102, 198, 155);
    border-radius: 12px;
}

QLabel#PendingImage,
QLabel#ChatImage {
    background-color: rgba(8, 10, 20, 185);
    border: 1px solid rgba(245, 130, 215, 150);
    border-radius: 10px;
    padding: 4px;
}

QPushButton#AttachmentButton {
    font-size: 20px;
    padding: 0;
}

QPushButton#RemoveAttachmentButton {
    font-size: 20px;
    font-weight: 700;
    padding: 0;
    background-color: rgba(122, 45, 98, 210);
}
"""


APP_STYLESHEET += """
QPushButton#BubbleAction {
    min-height: 24px;
    padding: 0 9px;
    font-size: 11px;
    background-color: rgba(45, 35, 62, 170);
}

QPushButton#StopButton {
    min-height: 30px;
    background-color: rgba(145, 45, 68, 220);
    border-color: rgba(235, 100, 120, 180);
}

QLabel#ActivityLabel {
    color: #f0a8d8;
    font-weight: 600;
    padding-left: 4px;
}
"""


APP_STYLESHEET += """
QFrame#WorkspaceEditor {
    background-color: rgba(16, 18, 34, 215);
    border: 1px solid rgba(214, 92, 178, 125);
    border-radius: 14px;
}

QLabel#WorkspaceStat {
    background-color: rgba(27, 24, 46, 205);
    border: 1px solid rgba(201, 90, 174, 120);
    border-radius: 10px;
    padding: 9px 14px;
    font-weight: 700;
}

QLabel#ProjectBanner {
    background-color: rgba(91, 42, 91, 185);
    border: 1px solid rgba(235, 115, 203, 150);
    border-radius: 10px;
    padding: 8px 12px;
    font-weight: 700;
}
"""


APP_STYLESHEET += """
QPushButton#FeedbackButton {
    min-height: 26px;
    padding: 2px 6px;
    background-color: rgba(50, 33, 60, 180);
    border: 1px solid rgba(230, 115, 201, 90);
}

QPushButton#FeedbackButton[selected="true"] {
    background-color: rgba(170, 64, 142, 220);
    border: 1px solid rgba(255, 155, 224, 220);
}

QFrame#PromptVariant {
    background-color: rgba(18, 18, 34, 205);
    border: 1px solid rgba(196, 87, 170, 115);
    border-radius: 12px;
    padding: 6px;
}
"""


APP_STYLESHEET += """
QTableWidget#StudyTable {
    background-color: rgba(12, 14, 28, 205);
}

QLabel#StudyStatus {
    background-color: rgba(49, 34, 66, 190);
    border: 1px solid rgba(230, 104, 195, 125);
    border-radius: 10px;
    padding: 8px 12px;
}
"""


APP_STYLESHEET += """
/* Global readable dialogs: QMessageBox, QFileDialog helpers and plain QDialog */
QMessageBox,
QMessageBox QWidget,
QDialog {
    background-color: #17192b;
    color: #f8f3fb;
}

QMessageBox QLabel {
    background-color: transparent;
    color: #f8f3fb;
    font-size: 14px;
    min-width: 320px;
    padding: 8px 6px;
}

QMessageBox QPushButton,
QDialogButtonBox QPushButton {
    min-width: 86px;
    min-height: 36px;
    padding: 0 16px;
    border-radius: 10px;
    border: 1px solid rgba(225, 131, 207, 165);
    background-color: #343750;
    color: #ffffff;
    font-size: 14px;
    font-weight: 650;
}

QMessageBox QPushButton:hover,
QDialogButtonBox QPushButton:hover {
    background-color: #484c69;
    border-color: rgba(245, 165, 226, 220);
}

QMessageBox QPushButton:pressed,
QDialogButtonBox QPushButton:pressed {
    background-color: #282b41;
}

QMessageBox QPushButton:default,
QDialogButtonBox QPushButton:default {
    background-color: #a13f88;
    border-color: #dc69bb;
    color: #ffffff;
}

QMessageBox QPushButton:default:hover,
QDialogButtonBox QPushButton:default:hover {
    background-color: #b94d9d;
}

QMessageBox QCheckBox,
QDialog QCheckBox {
    color: #f8f3fb;
    background-color: transparent;
}

QMessageBox QTextEdit,
QMessageBox QPlainTextEdit,
QDialog QTextEdit,
QDialog QPlainTextEdit {
    background-color: #20233a;
    color: #f8f3fb;
    border: 1px solid rgba(224, 128, 204, 140);
    border-radius: 9px;
}

QMessageBox QAbstractButton:disabled,
QDialogButtonBox QPushButton:disabled {
    color: #777b91;
    background-color: #24273a;
    border-color: rgba(125, 125, 150, 90);
}
"""


APP_STYLESHEET += """
QScrollArea#MediaEditorScroll {
    background: transparent;
    border: 0;
}

QScrollArea#MediaEditorScroll > QWidget > QWidget {
    background: transparent;
}

QFrame#MediaParameters {
    background-color: rgba(13, 16, 30, 205);
    border: 1px solid rgba(206, 91, 177, 135);
    border-radius: 12px;
}

QLabel#MediaParameterLabel {
    color: #d7dbea;
    font-size: 12px;
    font-weight: 600;
    padding-left: 3px;
}

QSpinBox#MediaParameterSpin {
    min-height: 40px;
    padding: 0 32px 0 10px;
    background-color: rgba(7, 11, 23, 225);
    color: #ffffff;
    border: 1px solid rgba(136, 105, 177, 145);
    border-radius: 9px;
    font-size: 14px;
    font-weight: 650;
}

QSpinBox#MediaParameterSpin:focus {
    border: 1px solid #d45eb5;
}

QSpinBox#MediaParameterSpin::up-button,
QSpinBox#MediaParameterSpin::down-button {
    width: 24px;
    background-color: rgba(54, 48, 77, 225);
    border-left: 1px solid rgba(160, 120, 190, 120);
}

QSpinBox#MediaParameterSpin::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    border-top-right-radius: 8px;
}

QSpinBox#MediaParameterSpin::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    border-bottom-right-radius: 8px;
}
"""


APP_STYLESHEET += """
QFrame#SidebarProfile {
    background-color: rgba(24, 21, 40, 210);
    border: 1px solid rgba(219, 91, 180, 125);
    border-radius: 13px;
}

QLabel#SidebarAvatar {
    background-color: rgba(12, 14, 26, 190);
    border: 1px solid rgba(236, 112, 203, 125);
    border-radius: 10px;
}

QLabel#SidebarProfileName {
    color: #ffffff;
    font-size: 15px;
    font-weight: 700;
}
"""


APP_STYLESHEET += """
QFrame#VoiceRoomCard {
    background-color: rgba(18, 18, 35, 215);
    border: 1px solid rgba(226, 100, 194, 145);
    border-radius: 16px;
}

QLabel#VoiceRoomStatus {
    color: #ffd2ee;
    font-size: 17px;
    font-weight: 700;
    padding: 8px;
}

QPushButton#VoiceMicButton {
    border-radius: 24px;
    border: 2px solid rgba(248, 123, 211, 210);
    background-color: rgba(157, 54, 132, 225);
    color: #ffffff;
    font-size: 20px;
    font-weight: 750;
}

QPushButton#VoiceMicButton:hover {
    background-color: rgba(190, 65, 158, 240);
}

QPushButton#VoiceMicButton:pressed {
    background-color: rgba(190, 50, 82, 245);
    border-color: rgba(255, 156, 176, 240);
}

QTextEdit#VoiceTranscript {
    background-color: rgba(8, 11, 23, 205);
    border: 1px solid rgba(212, 100, 187, 120);
    border-radius: 14px;
    padding: 12px;
    font-size: 14px;
}
"""


APP_STYLESHEET += """
QFrame#VoiceTypedCard {
    background-color: rgba(10, 13, 27, 175);
    border: 1px solid rgba(224, 102, 193, 105);
    border-radius: 13px;
}

QLabel#VoiceTypedTitle {
    color: #ffd2ee;
    font-size: 15px;
    font-weight: 700;
}

QPlainTextEdit#VoiceTypedInput {
    background-color: rgba(7, 10, 22, 225);
    border: 1px solid rgba(211, 103, 189, 145);
    border-radius: 11px;
    padding: 10px;
    color: #f6edf7;
    selection-background-color: rgba(187, 68, 158, 210);
    font-size: 14px;
}

QPlainTextEdit#VoiceTypedInput:focus {
    border: 1px solid rgba(247, 134, 216, 230);
}
"""


APP_STYLESHEET += """
QLabel#ChatVoiceStatus {
    color: #ffd0ee;
    font-weight: 650;
    padding: 0 6px;
}
"""

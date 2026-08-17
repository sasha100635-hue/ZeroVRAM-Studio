from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_LANGUAGE = "en"
_CATALOG_LOADED = False
_EXACT: dict[str, dict[str, str]] = {}
_PATTERNS: list[tuple[re.Pattern[str], dict[str, str], tuple[str, ...]]] = []
_PREFIXES: list[tuple[str, dict[str, str]]] = []
_SUFFIXES: list[tuple[str, dict[str, str]]] = []
_RUNTIME: Any = None

_CATALOG_PATH = (
    Path(__file__).resolve().parent.parent
    / "config"
    / "ui_translations_en.json"
)
_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")
_TOKEN_RE = re.compile(r"\[\[P(\d+)\]\]")


def normalize_language(value: object) -> str:
    code = str(value or "en").strip().casefold()
    return "ru" if code.startswith("ru") else "en"


def get_language() -> str:
    return _LANGUAGE


def set_language(value: object) -> str:
    global _LANGUAGE
    _LANGUAGE = normalize_language(value)
    return _LANGUAGE


def _load_catalog() -> None:
    global _CATALOG_LOADED
    if _CATALOG_LOADED:
        return

    _CATALOG_LOADED = True
    if not _CATALOG_PATH.is_file():
        return

    try:
        payload = json.loads(
            _CATALOG_PATH.read_text(encoding="utf-8-sig")
        )
    except (OSError, json.JSONDecodeError):
        return

    exact = payload.get("exact", {})
    if isinstance(exact, dict):
        for source, translated in exact.items():
            if not isinstance(source, str) or not isinstance(translated, dict):
                continue
            en = translated.get("en")
            ru = translated.get("ru")
            if isinstance(en, str) and isinstance(ru, str):
                _EXACT[source] = {"en": en, "ru": ru}

    patterns = payload.get("patterns", [])
    if isinstance(patterns, list):
        for item in patterns:
            if not isinstance(item, dict):
                continue
            regex_text = item.get("regex")
            translated = item.get("translations")
            tokens = item.get("tokens", [])
            if (
                not isinstance(regex_text, str)
                or not isinstance(translated, dict)
                or not isinstance(translated.get("en"), str)
                or not isinstance(translated.get("ru"), str)
                or not isinstance(tokens, list)
            ):
                continue
            try:
                compiled = re.compile(regex_text, re.DOTALL)
            except re.error:
                continue
            _PATTERNS.append(
                (
                    compiled,
                    translated,
                    tuple(str(token) for token in tokens),
                )
            )

    prefixes = payload.get("prefixes", [])
    if isinstance(prefixes, list):
        for item in prefixes:
            if (
                isinstance(item, list)
                and len(item) == 2
                and isinstance(item[0], str)
                and isinstance(item[1], dict)
                and isinstance(item[1].get("en"), str)
                and isinstance(item[1].get("ru"), str)
            ):
                _PREFIXES.append((item[0], item[1]))

    suffixes = payload.get("suffixes", [])
    if isinstance(suffixes, list):
        for item in suffixes:
            if (
                isinstance(item, list)
                and len(item) == 2
                and isinstance(item[0], str)
                and isinstance(item[1], dict)
                and isinstance(item[1].get("en"), str)
                and isinstance(item[1].get("ru"), str)
            ):
                _SUFFIXES.append((item[0], item[1]))

    _PREFIXES.sort(key=lambda pair: len(pair[0]), reverse=True)
    _SUFFIXES.sort(key=lambda pair: len(pair[0]), reverse=True)


def _fill_tokens(template: str, values: tuple[str, ...]) -> str:
    result = template
    for index, value in enumerate(values):
        result = result.replace(f"[[P{index}]]", value)
    return result


def translate_text(text: object) -> str:
    value = "" if text is None else str(text)
    if not value:
        return value

    _load_catalog()

    language = get_language()

    direct = _EXACT.get(value)
    if direct is not None:
        return direct.get(language, value)

    for regex, translated, _tokens in _PATTERNS:
        match = regex.fullmatch(value)
        if match is not None:
            template = translated.get(language, value)
            return _fill_tokens(
                template,
                tuple(group or "" for group in match.groups()),
            )

    for source, translated in _PREFIXES:
        if value.startswith(source) and len(value) > len(source):
            return (
                translated.get(language, source)
                + value[len(source):]
            )

    for source, translated in _SUFFIXES:
        if value.endswith(source) and len(value) > len(source):
            return (
                value[:-len(source)]
                + translated.get(language, source)
            )

    return value


def _safe_property(obj: object, name: str) -> object:
    try:
        return obj.property(name)
    except (AttributeError, RuntimeError):
        return None


def _safe_set_property(obj: object, name: str, value: object) -> None:
    try:
        obj.setProperty(name, value)
    except (AttributeError, RuntimeError):
        return


class _RuntimeTranslator:
    _BATCH_SIZE = 48
    _EVENT_DELAY_MS = 75
    _BATCH_DELAY_MS = 4
    _PERIODIC_INTERVAL_MS = 5000

    def __init__(self, app: object) -> None:
        from PySide6.QtCore import QEvent, QObject, QTimer

        class Filter(QObject):
            def __init__(self, owner: "_RuntimeTranslator") -> None:
                super().__init__()
                self.owner = owner

            def eventFilter(self, watched, event):  # noqa: N802
                del watched
                try:
                    if self.owner._suspend_events:
                        return False

                    event_type = event.type()
                    if event_type in {
                        QEvent.Type.Show,
                        QEvent.Type.ChildAdded,
                        QEvent.Type.Polish,
                        QEvent.Type.WindowTitleChange,
                        QEvent.Type.ToolTipChange,
                    }:
                        self.owner.schedule_retranslate()
                except RuntimeError:
                    pass
                return False

        self.app = app
        self.filter = Filter(self)

        self.scan_timer = QTimer(self.filter)
        self.scan_timer.setSingleShot(True)
        self.scan_timer.timeout.connect(self._begin_retranslate)

        self.batch_timer = QTimer(self.filter)
        self.batch_timer.setSingleShot(True)
        self.batch_timer.timeout.connect(self._process_batch)

        self.periodic_timer = QTimer(self.filter)
        self.periodic_timer.setInterval(
            self._PERIODIC_INTERVAL_MS
        )
        self.periodic_timer.timeout.connect(
            self.schedule_retranslate
        )

        self._queue: list[object] = []
        self._queue_index = 0
        self._processing = False
        self._rescan_requested = False
        self._suspend_events = False

    def start(self) -> None:
        self.app.installEventFilter(self.filter)
        self.periodic_timer.start()
        self.schedule_retranslate(0)

    def schedule_retranslate(
        self,
        delay_ms: int | None = None,
    ) -> None:
        if self._processing:
            self._rescan_requested = True
            return

        delay = (
            self._EVENT_DELAY_MS
            if delay_ms is None
            else max(0, int(delay_ms))
        )

        if not self.scan_timer.isActive():
            self.scan_timer.start(delay)

    @staticmethod
    def _skip_text_widget(widget: object) -> bool:
        try:
            object_name = str(widget.objectName() or "")
        except (AttributeError, RuntimeError):
            return True

        if object_name in {
            "MessageText",
            "ChatImage",
            "DocumentContent",
            "SourceContent",
            "PreviewContent",
        } and not bool(
            _safe_property(widget, "_yumiko_i18n_static")
        ):
            return True

        return False

    def _translate_scalar(
        self,
        obj: object,
        key: str,
        getter,
        setter,
    ) -> None:
        try:
            current = str(getter() or "")
        except (AttributeError, RuntimeError, TypeError):
            return

        original_key = f"_yumiko_i18n_original_{key}"
        last_key = f"_yumiko_i18n_last_{key}"

        original = _safe_property(obj, original_key)
        last = _safe_property(obj, last_key)

        if (
            not isinstance(original, str)
            or (
                isinstance(last, str)
                and current != last
            )
        ):
            original = current
            _safe_set_property(obj, original_key, original)

        target = translate_text(original)

        if current != target:
            try:
                setter(target)
            except (AttributeError, RuntimeError, TypeError):
                return

        _safe_set_property(obj, last_key, target)

    def _translate_combo(self, combo: object) -> None:
        try:
            count = int(combo.count())
            current = [
                str(combo.itemText(index) or "")
                for index in range(count)
            ]
        except (AttributeError, RuntimeError, TypeError):
            return

        originals = _safe_property(
            combo,
            "_yumiko_i18n_combo_originals",
        )
        last = _safe_property(
            combo,
            "_yumiko_i18n_combo_last",
        )

        if not isinstance(originals, list) or len(originals) != count:
            originals = list(current)
        else:
            previous = last if isinstance(last, list) else []
            for index in range(count):
                if index >= len(previous) or current[index] != previous[index]:
                    originals[index] = current[index]

        target = [
            translate_text(source)
            for source in originals
        ]

        for index, value in enumerate(target):
            if current[index] != value:
                try:
                    combo.setItemText(index, value)
                except RuntimeError:
                    return

        _safe_set_property(
            combo,
            "_yumiko_i18n_combo_originals",
            originals,
        )
        _safe_set_property(
            combo,
            "_yumiko_i18n_combo_last",
            target,
        )

    def _translate_tabs(self, tabs: object) -> None:
        try:
            count = int(tabs.count())
            current = [
                str(tabs.tabText(index) or "")
                for index in range(count)
            ]
        except (AttributeError, RuntimeError, TypeError):
            return

        originals = _safe_property(
            tabs,
            "_yumiko_i18n_tab_originals",
        )
        last = _safe_property(
            tabs,
            "_yumiko_i18n_tab_last",
        )

        if not isinstance(originals, list) or len(originals) != count:
            originals = list(current)
        else:
            previous = last if isinstance(last, list) else []
            for index in range(count):
                if index >= len(previous) or current[index] != previous[index]:
                    originals[index] = current[index]

        target = [
            translate_text(source)
            for source in originals
        ]

        for index, value in enumerate(target):
            if current[index] != value:
                try:
                    tabs.setTabText(index, value)
                except RuntimeError:
                    return

        _safe_set_property(
            tabs,
            "_yumiko_i18n_tab_originals",
            originals,
        )
        _safe_set_property(
            tabs,
            "_yumiko_i18n_tab_last",
            target,
        )

    def _translate_table(self, table: object) -> None:
        originals = _safe_property(
            table,
            "_yumiko_i18n_table_originals",
        )
        last = _safe_property(
            table,
            "_yumiko_i18n_table_last",
        )
        if not isinstance(originals, dict):
            originals = {}
        if not isinstance(last, dict):
            last = {}

        current_keys: set[str] = set()

        def translate_item(key: str, item: object | None) -> None:
            if item is None:
                return
            try:
                current = str(item.text() or "")
            except (AttributeError, RuntimeError, TypeError):
                return

            current_keys.add(key)
            if key not in originals or current != last.get(key):
                originals[key] = current
            target = translate_text(originals[key])
            if current != target:
                try:
                    item.setText(target)
                except (AttributeError, RuntimeError, TypeError):
                    return
            last[key] = target

        try:
            rows = int(table.rowCount())
            columns = int(table.columnCount())
            for column in range(columns):
                translate_item(
                    f"h:{column}",
                    table.horizontalHeaderItem(column),
                )
            for row in range(rows):
                translate_item(
                    f"v:{row}",
                    table.verticalHeaderItem(row),
                )
                for column in range(columns):
                    translate_item(
                        f"c:{row}:{column}",
                        table.item(row, column),
                    )
        except (AttributeError, RuntimeError, TypeError):
            return

        originals = {
            key: value
            for key, value in originals.items()
            if key in current_keys
        }
        last = {
            key: value
            for key, value in last.items()
            if key in current_keys
        }
        _safe_set_property(
            table,
            "_yumiko_i18n_table_originals",
            originals,
        )
        _safe_set_property(
            table,
            "_yumiko_i18n_table_last",
            last,
        )

    def _translate_action(self, action: object) -> None:
        self._translate_scalar(
            action,
            "action_text",
            action.text,
            action.setText,
        )
        self._translate_scalar(
            action,
            "action_tooltip",
            action.toolTip,
            action.setToolTip,
        )
        self._translate_scalar(
            action,
            "action_status_tip",
            action.statusTip,
            action.setStatusTip,
        )

    def _translate_widget(self, widget: object) -> None:
        from PySide6.QtWidgets import (
            QAbstractButton,
            QAbstractSpinBox,
            QComboBox,
            QGroupBox,
            QLabel,
            QLineEdit,
            QMenu,
            QPlainTextEdit,
            QTabWidget,
            QTableWidget,
            QTextEdit,
            QWidget,
        )

        if self._skip_text_widget(widget):
            return

        if isinstance(widget, QWidget):
            self._translate_scalar(
                widget,
                "window_title",
                widget.windowTitle,
                widget.setWindowTitle,
            )
            self._translate_scalar(
                widget,
                "tooltip",
                widget.toolTip,
                widget.setToolTip,
            )
            self._translate_scalar(
                widget,
                "status_tip",
                widget.statusTip,
                widget.setStatusTip,
            )

        if isinstance(widget, QLabel):
            self._translate_scalar(
                widget,
                "label_text",
                widget.text,
                widget.setText,
            )
        elif isinstance(widget, QAbstractButton):
            self._translate_scalar(
                widget,
                "button_text",
                widget.text,
                widget.setText,
            )
        elif isinstance(widget, QGroupBox):
            self._translate_scalar(
                widget,
                "group_title",
                widget.title,
                widget.setTitle,
            )
        elif isinstance(widget, QLineEdit):
            self._translate_scalar(
                widget,
                "line_placeholder",
                widget.placeholderText,
                widget.setPlaceholderText,
            )
        elif isinstance(widget, (QPlainTextEdit, QTextEdit)):
            self._translate_scalar(
                widget,
                "editor_placeholder",
                widget.placeholderText,
                widget.setPlaceholderText,
            )
        elif isinstance(widget, QComboBox):
            self._translate_combo(widget)
        elif isinstance(widget, QTabWidget):
            self._translate_tabs(widget)
        elif isinstance(widget, QAbstractSpinBox):
            self._translate_scalar(
                widget,
                "spin_prefix",
                widget.prefix,
                widget.setPrefix,
            )
            self._translate_scalar(
                widget,
                "spin_suffix",
                widget.suffix,
                widget.setSuffix,
            )
        elif isinstance(widget, QTableWidget):
            self._translate_table(widget)
        elif isinstance(widget, QMenu):
            self._translate_scalar(
                widget,
                "menu_title",
                widget.title,
                widget.setTitle,
            )

    def _collect_objects(self) -> list[object]:
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QSystemTrayIcon, QWidget

        try:
            top_levels = list(self.app.topLevelWidgets())
        except RuntimeError:
            return []

        queue: list[object] = []
        seen: set[int] = set()

        for top_level in top_levels:
            objects: list[object] = [top_level]
            try:
                objects.extend(top_level.findChildren(QWidget))
                objects.extend(top_level.findChildren(QAction))
                objects.extend(
                    top_level.findChildren(QSystemTrayIcon)
                )
            except RuntimeError:
                continue

            for obj in objects:
                marker = id(obj)
                if marker in seen:
                    continue
                seen.add(marker)
                queue.append(obj)

        return queue

    def _begin_retranslate(self) -> None:
        if self._processing:
            self._rescan_requested = True
            return

        self._queue = self._collect_objects()
        self._queue_index = 0
        self._processing = bool(self._queue)

        if self._processing:
            self.batch_timer.start(0)

    def _process_batch(self) -> None:
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QSystemTrayIcon

        if not self._processing:
            return

        end = min(
            self._queue_index + self._BATCH_SIZE,
            len(self._queue),
        )

        self._suspend_events = True
        try:
            while self._queue_index < end:
                obj = self._queue[self._queue_index]
                self._queue_index += 1

                try:
                    if isinstance(obj, QAction):
                        self._translate_action(obj)
                    elif isinstance(obj, QSystemTrayIcon):
                        self._translate_scalar(
                            obj,
                            "tray_tooltip",
                            obj.toolTip,
                            obj.setToolTip,
                        )
                    else:
                        self._translate_widget(obj)
                except RuntimeError:
                    continue
        finally:
            self._suspend_events = False

        if self._queue_index < len(self._queue):
            self.batch_timer.start(self._BATCH_DELAY_MS)
            return

        self._queue.clear()
        self._queue_index = 0
        self._processing = False

        if self._rescan_requested:
            self._rescan_requested = False
            self.schedule_retranslate()

    def retranslate_all(self) -> None:
        self.schedule_retranslate(0)


def _install_dialog_wrappers() -> None:
    try:
        from PySide6.QtWidgets import (
            QFileDialog,
            QInputDialog,
            QMessageBox,
            QStatusBar,
            QSystemTrayIcon,
        )
    except ImportError:
        return

    def wrap_static(
        cls: object,
        method_name: str,
        positions: tuple[int, ...],
        keyword_names: tuple[str, ...] = (),
    ) -> None:
        marker = f"_yumiko_i18n_wrapped_{method_name}"
        if getattr(cls, marker, False):
            return

        original = getattr(cls, method_name, None)
        if original is None:
            return

        def wrapped(*args, **kwargs):
            mutable = list(args)
            for position in positions:
                if (
                    position < len(mutable)
                    and isinstance(mutable[position], str)
                ):
                    mutable[position] = translate_text(
                        mutable[position]
                    )

            for key in keyword_names:
                if isinstance(kwargs.get(key), str):
                    kwargs[key] = translate_text(kwargs[key])

            return original(*mutable, **kwargs)

        try:
            setattr(cls, method_name, staticmethod(wrapped))
            setattr(cls, marker, True)
        except (AttributeError, TypeError):
            return

    def wrap_instance_text_method(
        cls: object,
        method_name: str,
        text_position: int,
    ) -> None:
        marker = f"_yumiko_i18n_wrapped_instance_{method_name}"
        if getattr(cls, marker, False):
            return

        original = getattr(cls, method_name, None)
        if original is None:
            return

        def wrapped(instance, *args, **kwargs):
            mutable = list(args)
            if (
                text_position < len(mutable)
                and isinstance(mutable[text_position], str)
            ):
                mutable[text_position] = translate_text(
                    mutable[text_position]
                )
            return original(instance, *mutable, **kwargs)

        try:
            setattr(cls, method_name, wrapped)
            setattr(cls, marker, True)
        except (AttributeError, TypeError):
            return

    wrap_instance_text_method(
        QStatusBar,
        "showMessage",
        0,
    )

    # QSystemTrayIcon.showMessage(title, message, ...)
    original_tray_show = getattr(
        QSystemTrayIcon,
        "showMessage",
        None,
    )
    if (
        original_tray_show is not None
        and not getattr(
            QSystemTrayIcon,
            "_yumiko_i18n_wrapped_showMessage",
            False,
        )
    ):
        def tray_show(instance, *args, **kwargs):
            mutable = list(args)
            for position in (0, 1):
                if (
                    position < len(mutable)
                    and isinstance(mutable[position], str)
                ):
                    mutable[position] = translate_text(
                        mutable[position]
                    )
            return original_tray_show(
                instance,
                *mutable,
                **kwargs,
            )

        try:
            setattr(
                QSystemTrayIcon,
                "showMessage",
                tray_show,
            )
            setattr(
                QSystemTrayIcon,
                "_yumiko_i18n_wrapped_showMessage",
                True,
            )
        except (AttributeError, TypeError):
            pass

    for method in (
        "information",
        "warning",
        "critical",
        "question",
        "about",
    ):
        wrap_static(
            QMessageBox,
            method,
            (1, 2),
            ("title", "text"),
        )

    for method in (
        "getOpenFileName",
        "getOpenFileNames",
        "getSaveFileName",
    ):
        wrap_static(
            QFileDialog,
            method,
            (1, 3),
            ("caption", "filter"),
        )

    wrap_static(
        QFileDialog,
        "getExistingDirectory",
        (1,),
        ("caption",),
    )

    for method in (
        "getText",
        "getMultiLineText",
        "getItem",
        "getInt",
        "getDouble",
    ):
        wrap_static(
            QInputDialog,
            method,
            (1, 2),
            ("title", "label"),
        )


def install_status_bar(window: object) -> object:
    from PySide6.QtWidgets import QStatusBar

    class TranslatedStatusBar(QStatusBar):
        def showMessage(  # noqa: N802
            self,
            message: str,
            timeout: int = 0,
        ) -> None:
            super().showMessage(
                translate_text(message),
                timeout,
            )

    status_bar = TranslatedStatusBar(window)
    window.setStatusBar(status_bar)
    return status_bar


def install_runtime_i18n(app: object, config: object) -> None:
    global _RUNTIME

    set_language(
        getattr(config, "get")(
            "ui_language",
            "en",
        )
    )
    _load_catalog()
    _install_dialog_wrappers()

    if _RUNTIME is None:
        _RUNTIME = _RuntimeTranslator(app)
        try:
            setattr(app, "_yumiko_i18n_runtime", _RUNTIME)
        except (AttributeError, RuntimeError):
            pass
        _RUNTIME.start()
    else:
        _RUNTIME.retranslate_all()


def retranslate_all(app: object | None = None) -> None:
    del app
    if _RUNTIME is not None:
        _RUNTIME.retranslate_all()

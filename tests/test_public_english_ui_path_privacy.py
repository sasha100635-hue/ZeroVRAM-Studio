from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
)

from app import i18n
from services.release_service import ReleaseService


class PublicEnglishUiPathPrivacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        i18n.set_language("en")
        i18n._load_catalog()
        self.runtime = i18n._RuntimeTranslator(self.app)

    def test_spinbox_prefix_and_suffix_are_translated(self) -> None:
        spin = QSpinBox()
        spin.setPrefix("Рост: ")
        spin.setSuffix(" токенов")
        double_spin = QDoubleSpinBox()
        double_spin.setSuffix(" сек")

        self.runtime._translate_widget(spin)
        self.runtime._translate_widget(double_spin)

        self.assertEqual(spin.prefix(), "Height: ")
        self.assertEqual(spin.suffix(), " tokens")
        self.assertEqual(double_spin.suffix(), " sec")

    def test_table_translates_known_static_text_only(self) -> None:
        table = QTableWidget(1, 3)
        table.setHorizontalHeaderLabels(
            ["Проверка", "Статус", "Подробности"]
        )
        table.setItem(0, 0, QTableWidgetItem("Версия"))
        table.setItem(0, 1, QTableWidgetItem("Пользовательский текст"))
        table.setItem(0, 2, QTableWidgetItem("Доступ на запись: config"))

        self.runtime._translate_widget(table)

        self.assertEqual(table.horizontalHeaderItem(0).text(), "Check")
        self.assertEqual(table.horizontalHeaderItem(1).text(), "Status")
        self.assertEqual(table.horizontalHeaderItem(2).text(), "Details")
        self.assertEqual(table.item(0, 0).text(), "Version")
        self.assertEqual(table.item(0, 1).text(), "Пользовательский текст")
        self.assertEqual(table.item(0, 2).text(), "Write access: config")

    def test_language_switch_restores_catalog_ru_text(self) -> None:
        table = QTableWidget(1, 1)
        table.setHorizontalHeaderLabels(["Проверка"])
        table.setItem(0, 0, QTableWidgetItem("Версия"))

        self.runtime._translate_widget(table)
        self.assertEqual(table.horizontalHeaderItem(0).text(), "Check")
        self.assertEqual(table.item(0, 0).text(), "Version")

        i18n.set_language("ru")
        self.runtime._translate_widget(table)
        self.assertEqual(table.horizontalHeaderItem(0).text(), "Проверка")
        self.assertEqual(table.item(0, 0).text(), "Версия")

    def test_release_checks_do_not_expose_absolute_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            checks = ReleaseService(root=root).local_checks()
        display = "\n".join(
            f"{item.name}\n{item.status}\n{item.details}"
            for item in checks
        )
        self.assertIsNone(re.search(r"[A-Za-z]:\\", display))
        self.assertNotIn("\\Users\\", display)
        self.assertNotIn("_patch_backups", display)
        translated = "\n".join(
            i18n.translate_text(value)
            for item in checks
            for value in (item.name, item.status, item.details)
        )
        self.assertIsNone(re.search(r"[А-Яа-яЁё]", translated))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import importlib.util
import os
import unittest

HAS_QT = importlib.util.find_spec("PySide6") is not None

if HAS_QT:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from ui.pages.chat_page import ChatBubble


@unittest.skipUnless(HAS_QT, "PySide6 unavailable in test environment")
class ChatBubbleAutoHeightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_long_assistant_text_is_not_clipped(self) -> None:
        content = (
            "Ого, это просто огонь, мяф! Получилась красивая Юмико "
            "с её фирменными ушками и уверенной походкой.\n\n"
            "Но я заметила одну деталь: она стоит на двух ногах, "
            "а не на задних лапах как кошка. Это длинная проверка "
            "автоматической высоты карточки и отсутствия обрезания."
        )
        bubble = ChatBubble("assistant", content)
        bubble.show()
        self.app.processEvents()
        bubble._update_text_height()
        self.app.processEvents()

        label = bubble._text_label
        self.assertIsNotNone(label)
        self.assertGreater(label.height(), 100)
        self.assertGreaterEqual(
            label.height(),
            label.heightForWidth(label.width()),
        )

    def test_short_message_stays_compact(self) -> None:
        bubble = ChatBubble("assistant", "Готово, мяф.")
        bubble.show()
        self.app.processEvents()
        bubble._update_text_height()
        self.assertLess(bubble._text_label.height(), 80)


if __name__ == "__main__":
    unittest.main()

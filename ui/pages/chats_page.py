from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
)

from services.chat_store import ChatStore
from ui.pages.base_page import BasePage


class ChatsPage(BasePage):
    open_conversation = Signal(int)
    new_conversation = Signal()

    def __init__(self, store: ChatStore) -> None:
        super().__init__('Chats', 'Сохранённая локальная история диалогов Юмико.')
        self.store = store

        toolbar = QHBoxLayout()
        self.new_button = QPushButton('Новый чат')
        self.new_button.setObjectName('PrimaryButton')
        self.delete_button = QPushButton('Удалить выбранный')
        self.export_md_button = QPushButton('Экспорт .md')
        self.export_json_button = QPushButton('Экспорт .json')
        self.refresh_button = QPushButton('Обновить')
        for button in (
            self.new_button,
            self.delete_button,
            self.export_md_button,
            self.export_json_button,
            self.refresh_button,
        ):
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(True)
        self.content_layout.addWidget(self.list_widget, 1)

        self.hint = QLabel('Двойной клик открывает диалог. Экспорт не изменяет локальную историю.')
        self.hint.setObjectName('Muted')
        self.content_layout.addWidget(self.hint)

        self.new_button.clicked.connect(lambda: self.new_conversation.emit())
        self.refresh_button.clicked.connect(self.refresh)
        self.delete_button.clicked.connect(self.delete_selected)
        self.export_md_button.clicked.connect(self.export_markdown)
        self.export_json_button.clicked.connect(self.export_json)
        self.list_widget.itemDoubleClicked.connect(self._open_item)
        self.refresh()

    def refresh(self) -> None:
        self.list_widget.clear()
        for conversation in self.store.list_conversations():
            subtitle = f'{conversation.message_count} сообщений  •  {conversation.updated_at}'
            item = QListWidgetItem(f'{conversation.title}\n{subtitle}')
            item.setData(Qt.UserRole, conversation.id)
            item.setData(Qt.UserRole + 1, conversation.title)
            self.list_widget.addItem(item)
        if self.list_widget.count() == 0:
            item = QListWidgetItem('История пока пустая.')
            item.setFlags(Qt.NoItemFlags)
            self.list_widget.addItem(item)

    def _selected(self) -> tuple[int, str] | None:
        item = self.list_widget.currentItem()
        if item is None or item.data(Qt.UserRole) is None:
            return None
        return int(item.data(Qt.UserRole)), str(item.data(Qt.UserRole + 1) or 'chat')

    def _open_item(self, item: QListWidgetItem) -> None:
        conversation_id = item.data(Qt.UserRole)
        if conversation_id is not None:
            self.open_conversation.emit(int(conversation_id))

    def delete_selected(self) -> None:
        selected = self._selected()
        if selected is None:
            return
        conversation_id, _title = selected
        answer = QMessageBox.question(
            self,
            'Удаление чата',
            'Удалить выбранный диалог без возможности восстановления?',
        )
        if answer != QMessageBox.Yes:
            return
        self.store.delete_conversation(conversation_id)
        self.refresh()

    def export_markdown(self) -> None:
        selected = self._selected()
        if selected is None:
            return
        conversation_id, title = selected
        file_name, _ = QFileDialog.getSaveFileName(
            self,
            'Экспорт чата в Markdown',
            f'{self._safe_name(title)}.md',
            'Markdown (*.md)',
        )
        if not file_name:
            return
        messages = self.store.load_messages(conversation_id)
        lines = [f'# {title}', '']
        for message in messages:
            role = 'Ты' if message['role'] == 'user' else 'Юмико'
            lines.extend([f'## {role}', '', str(message['content']), ''])
            for attachment in message.get('attachments', []):
                lines.append(f'- Вложение: {attachment["original_name"]}')
            if message.get('attachments'):
                lines.append('')
        Path(file_name).write_text('\n'.join(lines), encoding='utf-8')
        QMessageBox.information(self, 'Экспорт', f'Сохранено:\n{file_name}')

    def export_json(self) -> None:
        selected = self._selected()
        if selected is None:
            return
        conversation_id, title = selected
        file_name, _ = QFileDialog.getSaveFileName(
            self,
            'Экспорт чата в JSON',
            f'{self._safe_name(title)}.json',
            'JSON (*.json)',
        )
        if not file_name:
            return
        payload = {
            'conversation_id': conversation_id,
            'title': title,
            'messages': self.store.load_messages(conversation_id),
        }
        Path(file_name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        QMessageBox.information(self, 'Экспорт', f'Сохранено:\n{file_name}')

    @staticmethod
    def _safe_name(value: str) -> str:
        clean = ''.join(character if character.isalnum() or character in {' ', '_', '-'} else '_' for character in value)
        return clean.strip()[:80] or 'yumiko_chat'

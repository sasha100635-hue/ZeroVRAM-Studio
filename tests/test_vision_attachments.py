from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from services.chat_store import ChatStore
from services.image_attachment_store import (
    ImageAttachmentStore,
    normalize_image_paths,
)


# Valid 1x1 transparent PNG.
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
    "AAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class ImageAttachmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "cat.png"
        self.source.write_bytes(PNG_1X1)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_validate_copy_and_base64(self) -> None:
        store = ImageAttachmentStore(
            self.root / "attachments"
        )
        attachment = store.save_for_conversation(
            self.source,
            conversation_id=7,
            max_mb=2,
        )
        self.assertTrue(Path(attachment.stored_path).is_file())
        self.assertEqual(attachment.mime_type, "image/png")
        encoded = store.encode_base64(attachment.stored_path)
        self.assertEqual(base64.b64decode(encoded), PNG_1X1)

    def test_normalize_images(self) -> None:
        bad = self.root / "bad.txt"
        bad.write_text("hello", encoding="utf-8")
        supported, rejected = normalize_image_paths(
            [self.source, bad, self.source]
        )
        self.assertEqual(supported, [self.source.resolve()])
        self.assertEqual(rejected, [bad.resolve()])


class ChatAttachmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.chat_store = ChatStore(
            path=root / "chat.db",
            attachments_root=root / "attachments",
        )
        self.root = root

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_attachment_round_trip(self) -> None:
        conversation_id = self.chat_store.create_conversation(
            "Картинка"
        )
        message_id = self.chat_store.add_message(
            conversation_id,
            "user",
            "Что на изображении?",
        )

        image_path = (
            self.root
            / "attachments"
            / str(conversation_id)
            / "test.png"
        )
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(PNG_1X1)

        self.chat_store.add_attachment(
            message_id,
            "test.png",
            str(image_path),
            "image/png",
            len(PNG_1X1),
        )

        messages = self.chat_store.load_messages(conversation_id)
        self.assertEqual(len(messages), 1)
        attachments = messages[0]["attachments"]
        self.assertEqual(len(attachments), 1)
        self.assertEqual(
            attachments[0]["original_name"],
            "test.png",
        )

        self.chat_store.delete_conversation(conversation_id)
        self.assertFalse(image_path.parent.exists())


if __name__ == "__main__":
    unittest.main()

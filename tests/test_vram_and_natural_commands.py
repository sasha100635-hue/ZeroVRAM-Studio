from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from services.media_command_parser import parse_media_command
from services.vram_release_service import VramReleaseService


class OllamaHandler(BaseHTTPRequestHandler):
    unloaded: list[str] = []

    def do_GET(self):
        if self.path == "/api/ps":
            self._json(
                {
                    "models": [
                        {"name": "model-one:latest"},
                        {"model": "model-two:latest"},
                    ]
                }
            )
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b"{}"
        if self.path == "/api/generate":
            value = json.loads(body.decode("utf-8"))
            self.__class__.unloaded.append(value["model"])
            self.assert_payload(value)
            self._json({"done": True})
            return
        self.send_error(404)

    @staticmethod
    def assert_payload(value):
        assert value["prompt"] == ""
        assert value["stream"] is False
        assert value["keep_alive"] == 0

    def _json(self, value):
        data = json.dumps(value).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        return


class NaturalCommandTests(unittest.TestCase):
    def test_natural_image_phrases(self):
        phrases = (
            "Генерируй изображение себя Юмико",
            "Сгенери картинку рыцаря",
            "Нарисуй себя",
            "Покажи себя",
            "Сделай фотку себя в комнате",
            "Изобрази неоновый город",
        )
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                command = parse_media_command(phrase)
                self.assertIsNotNone(command)
                self.assertEqual(command.kind, "image")
                self.assertTrue(command.prompt)

    def test_natural_video_phrases(self):
        phrases = (
            "Генерируй видео поезд в снегу",
            "Сгенери ролик полёт камеры",
            "Сделай анимацию неоновый город",
        )
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                command = parse_media_command(phrase)
                self.assertIsNotNone(command)
                self.assertEqual(command.kind, "video")

    def test_normal_conversation_is_not_hijacked(self):
        self.assertIsNone(
            parse_media_command("Как лучше генерировать изображения?")
        )
        self.assertIsNone(
            parse_media_command("Привет Юмико")
        )


class VramReleaseTests(unittest.TestCase):
    def test_all_running_models_are_unloaded(self):
        OllamaHandler.unloaded = []
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            OllamaHandler,
        )
        thread = threading.Thread(
            target=server.serve_forever,
            daemon=True,
        )
        thread.start()
        try:
            service = VramReleaseService(
                [
                    f"http://127.0.0.1:{server.server_port}",
                    "http://127.0.0.1:1",
                ],
                timeout=0.5,
            )
            result = service.release_all(wait_seconds=0)
            self.assertEqual(result.servers_checked, 2)
            self.assertEqual(result.servers_reached, 1)
            self.assertEqual(result.models_found, 2)
            self.assertEqual(result.models_unloaded, 2)
            self.assertEqual(
                sorted(OllamaHandler.unloaded),
                ["model-one:latest", "model-two:latest"],
            )
            self.assertTrue(result.errors)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()

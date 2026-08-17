from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from app.model_constants import YUMIKO_MODEL
from services.ollama_client import OllamaClient


class _State:
    payloads = []
    mode = "normal"
    call_count = 0


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/api/tags":
            body = json.dumps(
                {
                    "models": [
                        {"name": YUMIKO_MODEL},
                        {"name": "qwen3:8b"},
                    ]
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.path != "/api/chat":
            self.send_response(404)
            self.end_headers()
            return

        size = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(
            self.rfile.read(size).decode("utf-8")
        )
        _State.payloads.append(payload)
        _State.call_count += 1

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/x-ndjson",
        )
        self.end_headers()

        if _State.mode == "normal":
            chunks = [
                {
                    "message": {"thinking": "внутреннее"},
                    "done": False,
                },
                {
                    "message": {
                        "content": "На картинке кошка."
                    },
                    "done": False,
                },
                {
                    "message": {"content": ""},
                    "done": True,
                    "done_reason": "stop",
                },
            ]
        elif _State.mode == "retry":
            if _State.call_count == 1:
                chunks = [
                    {
                        "message": {
                            "thinking": "только мысли"
                        },
                        "done": True,
                        "done_reason": "stop",
                    }
                ]
            else:
                chunks = [
                    {
                        "message": {
                            "content": (
                                "Финальный ответ после повтора."
                            )
                        },
                        "done": True,
                        "done_reason": "stop",
                    }
                ]
        else:
            chunks = []

        for chunk in chunks:
            self.wfile.write(
                json.dumps(
                    chunk,
                    ensure_ascii=False,
                ).encode("utf-8")
                + b"\n"
            )
            self.wfile.flush()


class OllamaHotfixTests(unittest.TestCase):
    def setUp(self):
        _State.payloads = []
        _State.mode = "normal"
        _State.call_count = 0
        self.server = HTTPServer(
            ("127.0.0.1", 0),
            _Handler,
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
        self.thread.start()
        host, port = self.server.server_address
        self.client = OllamaClient(
            f"http://{host}:{port}",
            timeout=5,
        )

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_single_model_is_listed(self):
        self.assertIn(
            YUMIKO_MODEL,
            self.client.list_models(),
        )

    def test_think_false_stream_and_images(self):
        result = self.client.chat(
            YUMIKO_MODEL,
            [
                {
                    "role": "user",
                    "content": "Что на картинке?",
                    "images": ["AAAA"],
                }
            ],
        )
        self.assertEqual(
            result,
            "На картинке кошка.",
        )
        payload = _State.payloads[0]
        self.assertIs(payload["think"], False)
        self.assertIs(payload["stream"], True)
        self.assertEqual(
            payload["model"],
            YUMIKO_MODEL,
        )
        self.assertEqual(
            payload["messages"][0]["images"],
            ["AAAA"],
        )

    def test_empty_content_retries_once(self):
        _State.mode = "retry"
        result = self.client.chat(
            YUMIKO_MODEL,
            [{"role": "user", "content": "Ответь"}],
        )
        self.assertEqual(
            result,
            "Финальный ответ после повтора.",
        )
        self.assertEqual(len(_State.payloads), 2)
        self.assertIn(
            "финальным ответом",
            _State.payloads[1]["messages"][-1]["content"],
        )


if __name__ == "__main__":
    unittest.main()

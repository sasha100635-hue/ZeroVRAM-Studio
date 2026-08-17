from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from services.ollama_client import OllamaClient


TEST_MODEL = "test-model:latest"

class _State:
    payloads = []
    mode = "normal"
    calls = 0


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/api/tags":
            body = json.dumps({"models": [{"name": TEST_MODEL}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(size).decode("utf-8"))
        _State.payloads.append(payload)
        _State.calls += 1

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()

        if _State.mode == "length_then_stop" and _State.calls == 1:
            chunks = [
                {"message": {"content": "Ты"}, "done": False},
                {"message": {"content": "..."}, "done": True, "done_reason": "length"},
            ]
        elif _State.mode == "incomplete_then_stop" and _State.calls == 1:
            chunks = [{"message": {"content": "Обрывок"}, "done": False}]
        else:
            chunks = [
                {"message": {"content": "Полный нормальный ответ."}, "done": False},
                {"message": {"content": ""}, "done": True, "done_reason": "stop"},
            ]

        for chunk in chunks:
            self.wfile.write(json.dumps(chunk, ensure_ascii=False).encode("utf-8") + b"\n")
            self.wfile.flush()


class ContextWindowGuardTests(unittest.TestCase):
    def setUp(self):
        _State.payloads = []
        _State.mode = "normal"
        _State.calls = 0
        self.server = HTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.client = OllamaClient(
            f"http://{host}:{port}",
            timeout=5,
            num_ctx=8192,
            num_predict=1024,
            max_history_messages=18,
        )

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_options_reserve_real_context_and_output(self):
        answer = self.client.chat(
            TEST_MODEL,
            [{"role": "user", "content": "Привет"}],
        )
        self.assertEqual(answer, "Полный нормальный ответ.")
        options = _State.payloads[0]["options"]
        self.assertEqual(options["num_ctx"], 8192)
        self.assertEqual(options["num_predict"], 1024)

    def test_long_history_is_compacted_and_latest_kept(self):
        messages = [{"role": "system", "content": "persona " * 3000}]
        for index in range(80):
            messages.append({
                "role": "user" if index % 2 == 0 else "assistant",
                "content": f"message-{index} " + ("x" * 200),
            })
        messages.append({"role": "user", "content": "САМОЕ ПОСЛЕДНЕЕ"})
        self.client.chat(TEST_MODEL, messages)
        sent = _State.payloads[0]["messages"]
        self.assertLessEqual(len(sent), 20)
        self.assertEqual(sent[-1]["content"], "САМОЕ ПОСЛЕДНЕЕ")
        self.assertIn("автоматически сокращена", sent[0]["content"])

    def test_length_fragment_is_retried(self):
        _State.mode = "length_then_stop"
        answer = self.client.chat(
            TEST_MODEL,
            [{"role": "user", "content": "Ответь нормально"}],
        )
        self.assertEqual(answer, "Полный нормальный ответ.")
        self.assertEqual(_State.calls, 2)
        retry_text = _State.payloads[1]["messages"][-1]["content"]
        self.assertIn("Keep the same response language", retry_text)
        self.assertNotRegex(retry_text, r"[\u0400-\u04ff]")

    def test_stream_without_done_is_retried(self):
        _State.mode = "incomplete_then_stop"
        answer = self.client.chat(
            TEST_MODEL,
            [{"role": "user", "content": "Ответь нормально"}],
        )
        self.assertEqual(answer, "Полный нормальный ответ.")
        self.assertEqual(_State.calls, 2)


if __name__ == "__main__":
    unittest.main()

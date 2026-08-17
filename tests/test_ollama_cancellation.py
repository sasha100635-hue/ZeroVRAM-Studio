from __future__ import annotations

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event

from services.ollama_client import CANCELLED_MESSAGE, OllamaClient


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_POST(self):
        size = int(self.headers.get('Content-Length', '0'))
        self.rfile.read(size)
        self.send_response(200)
        self.send_header('Content-Type', 'application/x-ndjson')
        self.end_headers()
        for index in range(20):
            try:
                self.wfile.write(
                    json.dumps({'message': {'content': str(index)}, 'done': False}).encode() + b'\n'
                )
                self.wfile.flush()
            except BrokenPipeError:
                break
            time.sleep(0.03)


class CancellationTests(unittest.TestCase):
    def test_stream_can_be_cancelled(self) -> None:
        server = HTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        event = Event()
        caught = []

        def run():
            try:
                OllamaClient(f'http://{host}:{port}', timeout=5).chat(
                    'model',
                    [{'role': 'user', 'content': 'test'}],
                    cancel_event=event,
                )
            except Exception as exc:
                caught.append(str(exc))

        worker = threading.Thread(target=run)
        worker.start()
        time.sleep(0.1)
        event.set()
        worker.join(timeout=3)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        self.assertIn(CANCELLED_MESSAGE, caught)


if __name__ == '__main__':
    unittest.main()

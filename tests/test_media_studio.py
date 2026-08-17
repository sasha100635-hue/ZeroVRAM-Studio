from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from services.comfyui_client import ComfyUIClient
from services.media_command_parser import parse_media_command
from services.media_generation_service import apply_bindings
from services.media_profile_store import (
    MediaProfileStore,
    detect_bindings,
    normalize_api_workflow,
)


WORKFLOW = {
    "1": {
        "class_type": "CLIPTextEncode",
        "_meta": {"title": "Positive Prompt"},
        "inputs": {"text": "old positive"},
    },
    "2": {
        "class_type": "CLIPTextEncode",
        "_meta": {"title": "Negative Prompt"},
        "inputs": {"text": "old negative"},
    },
    "3": {
        "class_type": "KSampler",
        "inputs": {
            "seed": 1,
            "steps": 20,
        },
    },
    "4": {
        "class_type": "EmptyLatentImage",
        "inputs": {
            "width": 512,
            "height": 512,
        },
    },
    "5": {
        "class_type": "VHS_VideoCombine",
        "inputs": {
            "frame_rate": 8,
        },
    },
}


class Handler(BaseHTTPRequestHandler):
    prompt_id = "test-prompt"

    def do_GET(self):
        if self.path == "/system_stats":
            self._json({"system": {"os": "test"}})
            return
        if self.path == f"/history/{self.prompt_id}":
            self._json(
                {
                    self.prompt_id: {
                        "status": {"completed": True},
                        "outputs": {
                            "10": {
                                "images": [
                                    {
                                        "filename": "result.png",
                                        "subfolder": "",
                                        "type": "output",
                                    }
                                ]
                            }
                        },
                    }
                }
            )
            return
        if self.path.startswith("/view?"):
            data = b"\x89PNG\r\n\x1a\nTEST"
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        if self.path == "/prompt":
            value = json.loads(body.decode("utf-8"))
            if "prompt" not in value:
                self.send_error(400)
                return
            self._json({"prompt_id": self.prompt_id})
            return
        if self.path == "/interrupt":
            self._json({})
            return
        self.send_error(404)

    def _json(self, value):
        data = json.dumps(value).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        return


class MediaStudioTests(unittest.TestCase):
    def test_workflow_detection_and_apply(self):
        bindings = detect_bindings(WORKFLOW)
        self.assertEqual(
            bindings["positive_prompt"][0]["node_id"],
            "1",
        )
        self.assertEqual(
            bindings["negative_prompt"][0]["node_id"],
            "2",
        )
        self.assertTrue(bindings["seed"])
        self.assertTrue(bindings["width"])
        self.assertTrue(bindings["fps"])

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workflow_file = root / "workflow.json"
            workflow_file.write_text(
                json.dumps(WORKFLOW),
                encoding="utf-8",
            )
            store = MediaProfileStore(
                root / "profiles.json",
                root / "workflows",
            )
            profile = store.import_workflow(
                workflow_file,
                "Test",
                "image",
            )
            patched = store.load_workflow(profile.id)
            apply_bindings(
                patched,
                profile,
                positive="new positive",
                negative="new negative",
                seed=42,
                width=1024,
                height=768,
                steps=30,
                frames=81,
                fps=16,
            )
            self.assertEqual(patched["1"]["inputs"]["text"], "new positive")
            self.assertEqual(patched["2"]["inputs"]["text"], "new negative")
            self.assertEqual(patched["3"]["inputs"]["seed"], 42)
            self.assertEqual(patched["4"]["inputs"]["width"], 1024)
            self.assertEqual(patched["5"]["inputs"]["frame_rate"], 16)

    def test_gui_workflow_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize_api_workflow({"nodes": []})

    def test_media_commands(self):
        image = parse_media_command(
            "Сгенерируй изображение рыцаря под дождём"
        )
        video = parse_media_command(
            "Сделай видео неоновый город ночью"
        )
        normal = parse_media_command(
            "Как сгенерировать видео?"
        )
        self.assertEqual(image.kind, "image")
        self.assertIn("рыцаря", image.prompt)
        self.assertEqual(video.kind, "video")
        self.assertIsNone(normal)

    def test_comfy_client_roundtrip(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(
            target=server.serve_forever,
            daemon=True,
        )
        thread.start()
        try:
            client = ComfyUIClient(
                f"http://127.0.0.1:{server.server_port}",
                timeout=5,
            )
            self.assertTrue(client.health())
            prompt_id = client.queue_prompt(WORKFLOW)
            outputs = client.wait_for_outputs(
                prompt_id,
                timeout_seconds=5,
                poll_seconds=0.05,
            )
            self.assertEqual(len(outputs), 1)
            with tempfile.TemporaryDirectory() as temp:
                path = client.download_output(
                    outputs[0],
                    Path(temp) / "download",
                )
                self.assertTrue(path.is_file())
                self.assertEqual(path.suffix, ".png")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()

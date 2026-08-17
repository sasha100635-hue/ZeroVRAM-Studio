from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ChatMemoryV1IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.path = ROOT / "ui" / "pages" / "chat_page.py"
        cls.tree = ast.parse(cls.path.read_text(encoding="utf-8"))
        cls.methods = {
            node.name: node
            for node in ast.walk(cls.tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    @staticmethod
    def call_attributes(node: ast.AST) -> list[tuple[str, int]]:
        return [
            (child.func.attr, child.lineno)
            for child in ast.walk(node)
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
        ]

    def test_every_normal_send_retrieves_before_generation(self) -> None:
        method = self.methods["send_message"]
        build_lines = [
            child.lineno
            for child in ast.walk(method)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr == "build_context"
            and ast.unparse(child.func.value) == "self.chat_memory_v1_context"
        ]
        worker_lines = [
            child.lineno
            for child in ast.walk(method)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "FunctionWorker"
        ]
        self.assertEqual(len(build_lines), 1)
        self.assertTrue(worker_lines)
        self.assertLess(build_lines[0], max(worker_lines))

    def test_legacy_auto_capture_is_not_in_normal_send_and_decision_starts_once(self) -> None:
        send_calls = self.call_attributes(self.methods["send_message"])
        self.assertNotIn("auto_capture", [name for name, _line in send_calls])
        reply_calls = self.call_attributes(self.methods["_on_reply"])
        self.assertEqual([name for name, _line in reply_calls].count("_start_chat_memory_v1_decision"), 1)

    def test_v1_enabled_and_prompt_autosort_not_rewired(self) -> None:
        settings = json.loads((ROOT / "config" / "app_settings.json").read_text(encoding="utf-8"))
        self.assertTrue(settings["chat_memory_v1_enabled"])
        self.assertFalse(settings["memory_auto_capture"])
        prompt_source = (ROOT / "services" / "prompt_knowledge_autosort_service.py").read_text(encoding="utf-8")
        self.assertNotIn("chat_memory_v1", prompt_source)


if __name__ == "__main__":
    unittest.main()

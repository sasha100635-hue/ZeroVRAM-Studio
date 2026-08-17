from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services.project_store import ProjectStore
from services.task_store import TaskStore


class WorkspaceStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "workspace.db"
        self.projects = ProjectStore(self.db)
        self.tasks = TaskStore(self.db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_project_and_task_crud(self) -> None:
        project_id = self.projects.create(
            "Yumiko",
            description="Desktop assistant",
            notes="Ship stable build",
            priority="high",
        )
        task_id = self.tasks.create(
            "Finish Projects page",
            project_id=project_id,
            details="CRUD and chat context",
            priority="critical",
            due_date="2026-07-01",
        )

        project = self.projects.get(project_id)
        self.assertIsNotNone(project)
        self.assertEqual(project.task_total, 1)
        self.assertEqual(project.task_done, 0)

        task = self.tasks.get(task_id)
        self.assertIsNotNone(task)
        self.assertEqual(task.project_name, "Yumiko")
        self.assertEqual(task.due_date, "2026-07-01")

        self.tasks.mark_done(task_id)
        project = self.projects.get(project_id)
        self.assertEqual(project.task_done, 1)

    def test_project_context_and_conversation_link(self) -> None:
        project_id = self.projects.create(
            "Local AI",
            description="Build assistant",
            notes="Use one multimodal model",
        )
        self.tasks.create(
            "Add project context",
            project_id=project_id,
            status="in_progress",
            priority="high",
        )
        self.tasks.create(
            "Old completed task",
            project_id=project_id,
            status="done",
        )

        self.projects.link_conversation(42, project_id)
        linked = self.projects.project_for_conversation(42)
        self.assertIsNotNone(linked)
        self.assertEqual(linked.name, "Local AI")

        context = self.projects.as_context(project_id)
        self.assertIn("Local AI", context)
        self.assertIn("Add project context", context)
        self.assertNotIn("Old completed task", context)

    def test_delete_project_keeps_tasks_unassigned(self) -> None:
        project_id = self.projects.create("Temporary")
        task_id = self.tasks.create(
            "Keep me",
            project_id=project_id,
        )
        self.projects.link_conversation(100, project_id)

        self.projects.delete(project_id)

        task = self.tasks.get(task_id)
        self.assertIsNotNone(task)
        self.assertIsNone(task.project_id)
        self.assertIsNone(
            self.projects.project_for_conversation(100)
        )

    def test_due_date_validation(self) -> None:
        with self.assertRaises(ValueError):
            self.tasks.create(
                "Broken date",
                due_date="tomorrow",
            )


if __name__ == "__main__":
    unittest.main()

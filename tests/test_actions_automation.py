from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services.action_service import ActionService
from services.action_store import ActionStore
from services.brain_store import BrainStore
from services.project_store import ProjectStore
from services.task_store import TaskStore
from services.topic_study_store import TopicStudyStore


class ActionsAutomationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        workspace = root / "workspace.db"
        learning = root / "learning.db"
        self.projects = ProjectStore(workspace)
        self.tasks = TaskStore(workspace)
        self.brain = BrainStore(learning)
        self.study = TopicStudyStore(learning)
        self.log = ActionStore(workspace)
        self.service = ActionService(
            self.projects,
            self.tasks,
            self.brain,
            self.study,
            self.log,
        )

    def tearDown(self):
        self.temp.cleanup()

    def run_command(self, text, active_project_id=None):
        proposal = self.service.propose(text, active_project_id)
        self.assertIsNotNone(proposal)
        return self.service.execute(text, proposal)

    def test_create_project_and_task(self):
        self.run_command('Создай проект «Продвижение»')
        project = self.projects.list()[0]
        result = self.run_command(
            'Добавь задачу «Оформить GitHub»',
            active_project_id=project.id,
        )
        self.assertIn("Создана задача", result.text)
        self.assertEqual(self.tasks.list()[0].project_id, project.id)

    def test_brain_and_study_commands(self):
        self.run_command(
            "Запомни как правило: Всегда указывай формат результата."
        )
        self.run_command('Изучи тему «Промпты для Flux»')
        self.assertEqual(len(self.brain.list()), 1)
        self.assertEqual(len(self.study.list_queue()), 1)

    def test_complete_task(self):
        task_id = self.tasks.create("Проверить сборку")
        self.run_command('Заверши задачу «Проверить сборку»')
        self.assertEqual(self.tasks.get(task_id).status, "done")

    def test_mass_tasks(self):
        project_id = self.projects.create("Release")
        result = self.run_command(
            "Создай задачи:\n- Smoke test\n- Backup\n- README",
            active_project_id=project_id,
        )
        self.assertIn("3", result.text)
        self.assertEqual(len(self.tasks.list()), 3)

    def test_journal_and_read_only(self):
        proposal = self.service.propose("Покажи просроченные задачи")
        self.assertFalse(proposal.requires_confirmation)
        self.service.execute("Покажи просроченные задачи", proposal)
        self.assertEqual(self.log.stats()["completed"], 1)


if __name__ == "__main__":
    unittest.main()

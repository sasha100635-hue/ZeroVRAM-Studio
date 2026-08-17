from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from services.action_store import ActionStore
from services.brain_store import BrainStore
from services.project_store import ProjectStore
from services.task_store import TaskStore
from services.topic_study_store import TopicStudyStore


_QUOTED = r'["«](.+?)["»]'


@dataclass(frozen=True)
class ActionProposal:
    action_type: str
    summary: str
    payload: dict
    requires_confirmation: bool = True


@dataclass(frozen=True)
class ActionResult:
    action_type: str
    text: str
    changed: tuple[str, ...] = ()


class ActionService:
    def __init__(
        self,
        project_store: ProjectStore,
        task_store: TaskStore,
        brain_store: BrainStore,
        study_store: TopicStudyStore,
        action_store: ActionStore,
    ) -> None:
        self.projects = project_store
        self.tasks = task_store
        self.brain = brain_store
        self.study = study_store
        self.log = action_store

    @staticmethod
    def looks_like_action(text: str) -> bool:
        clean = text.strip().casefold()
        prefixes = (
            "/do ",
            "создай проект",
            "добавь задачу",
            "создай задачу",
            "создай задачи",
            "заверши задачу",
            "отметь задачу",
            "запомни как правило",
            "добавь в brain",
            "изучи тему",
            "поставь на изучение",
            "покажи просроченные",
        )
        return clean.startswith(prefixes)

    def propose(
        self,
        command: str,
        active_project_id: int | None = None,
    ) -> ActionProposal | None:
        original = command.strip()
        clean = re.sub(r"^/do\s+", "", original, flags=re.IGNORECASE).strip()
        low = clean.casefold()

        if low.startswith("создай проект"):
            name = self._value_after(clean, "создай проект")
            if not name:
                return None
            return ActionProposal(
                "create_project",
                f"Создать проект «{name}»",
                {"name": name},
            )

        if low.startswith(("добавь задачу", "создай задачу")):
            prefix = "добавь задачу" if low.startswith("добавь задачу") else "создай задачу"
            body = clean[len(prefix):].strip(" :")
            project_name = ""
            match = re.search(
                r"\s+(?:в|для)\s+проект(?:е|а)?\s+[«\"](.+?)[»\"]\s*$",
                body,
                flags=re.IGNORECASE,
            )
            if match:
                project_name = match.group(1).strip()
                body = body[: match.start()].strip()
            title = self._strip_quotes(body)
            if not title:
                return None
            return ActionProposal(
                "create_task",
                (
                    f"Создать задачу «{title}»"
                    + (f" в проекте «{project_name}»" if project_name else "")
                ),
                {
                    "title": title,
                    "project_name": project_name,
                    "project_id": active_project_id,
                },
            )

        if low.startswith("создай задачи"):
            body = clean[len("создай задачи"):].strip(" :\n")
            titles = []
            for line in body.splitlines():
                title = re.sub(r"^\s*[-*•\d.)]+\s*", "", line).strip()
                title = self._strip_quotes(title)
                if title and title not in titles:
                    titles.append(title)
            if not titles:
                return None
            return ActionProposal(
                "create_tasks",
                f"Создать задач: {len(titles)}",
                {"titles": titles, "project_id": active_project_id},
            )

        if low.startswith(("заверши задачу", "отметь задачу")):
            if low.startswith("заверши задачу"):
                title = self._value_after(clean, "заверши задачу")
            else:
                title = re.sub(
                    r"^отметь задачу\s+",
                    "",
                    clean,
                    flags=re.IGNORECASE,
                )
                title = re.sub(
                    r"\s+(?:готовой|выполненной)\s*$",
                    "",
                    title,
                    flags=re.IGNORECASE,
                )
                title = self._strip_quotes(title)
            if not title:
                return None
            return ActionProposal(
                "complete_task",
                f"Отметить задачу «{title}» выполненной",
                {"title": title},
            )

        if low.startswith(("запомни как правило", "добавь в brain")):
            prefix = (
                "запомни как правило"
                if low.startswith("запомни как правило")
                else "добавь в brain"
            )
            content = clean[len(prefix):].strip(" :")
            if not content:
                return None
            title = content.split(".", 1)[0][:90].strip()
            return ActionProposal(
                "create_brain",
                f"Добавить правило в Brain: «{title}»",
                {
                    "title": title or "Правило из чата",
                    "content": content,
                    "category": "chat-rule",
                    "weight": 7,
                },
            )

        if low.startswith(("изучи тему", "поставь на изучение")):
            prefix = "изучи тему" if low.startswith("изучи тему") else "поставь на изучение"
            topic = self._value_after(clean, prefix)
            if not topic:
                return None
            return ActionProposal(
                "enqueue_study",
                f"Добавить тему «{topic}» в очередь Study",
                {"topic": topic},
            )

        if low.startswith("покажи просроченные"):
            return ActionProposal(
                "list_overdue",
                "Показать просроченные задачи",
                {},
                requires_confirmation=False,
            )

        return None

    def execute(
        self,
        command: str,
        proposal: ActionProposal,
        conversation_id: int | None = None,
    ) -> ActionResult:
        try:
            result = self._execute(proposal)
        except Exception as exc:
            self.log.add(
                command,
                proposal.action_type,
                proposal.summary,
                proposal.payload,
                str(exc),
                "failed",
                conversation_id,
            )
            raise

        self.log.add(
            command,
            proposal.action_type,
            proposal.summary,
            proposal.payload,
            result.text,
            "completed",
            conversation_id,
        )
        return result

    def _execute(self, proposal: ActionProposal) -> ActionResult:
        payload = proposal.payload
        kind = proposal.action_type

        if kind == "create_project":
            project_id = self.projects.create(payload["name"])
            return ActionResult(
                kind,
                f"Создан проект «{payload['name']}» (ID {project_id}).",
                ("projects",),
            )

        if kind == "create_task":
            project_id = self._resolve_project(
                payload.get("project_name", ""),
                payload.get("project_id"),
            )
            task_id = self.tasks.create(
                payload["title"],
                project_id=project_id,
            )
            project = self.projects.get(project_id) if project_id else None
            suffix = f" в проекте «{project.name}»" if project else ""
            return ActionResult(
                kind,
                f"Создана задача «{payload['title']}»{suffix} (ID {task_id}).",
                ("tasks", "projects"),
            )

        if kind == "create_tasks":
            ids = [
                self.tasks.create(title, project_id=payload.get("project_id"))
                for title in payload["titles"]
            ]
            return ActionResult(
                kind,
                f"Создано задач: {len(ids)}.",
                ("tasks", "projects"),
            )

        if kind == "complete_task":
            task = self._find_task(payload["title"])
            if task is None:
                raise ValueError(f"Задача не найдена: {payload['title']}")
            self.tasks.mark_done(task.id)
            return ActionResult(
                kind,
                f"Задача «{task.title}» отмечена выполненной.",
                ("tasks", "projects"),
            )

        if kind == "create_brain":
            entry_id = self.brain.create(
                payload["title"],
                payload["content"],
                payload.get("category", "chat-rule"),
                True,
                int(payload.get("weight", 7)),
                "chat-action",
            )
            return ActionResult(
                kind,
                f"Правило добавлено в Brain (ID {entry_id}).",
                ("brain",),
            )

        if kind == "enqueue_study":
            queue_id = self.study.enqueue(payload["topic"])
            return ActionResult(
                kind,
                f"Тема «{payload['topic']}» добавлена в очередь Study (ID {queue_id}).",
                ("study",),
            )

        if kind == "list_overdue":
            today = date.today().isoformat()
            overdue = [
                task
                for task in self.tasks.list()
                if task.due_date
                and task.due_date < today
                and task.status not in {"done", "cancelled"}
            ]
            if not overdue:
                return ActionResult(kind, "Просроченных задач нет.")
            lines = ["Просроченные задачи:"]
            for task in overdue:
                project = f" — {task.project_name}" if task.project_name else ""
                lines.append(f"• {task.title} ({task.due_date}){project}")
            return ActionResult(kind, "\n".join(lines))

        raise ValueError(f"Неизвестное действие: {kind}")

    def cancel(
        self,
        command: str,
        proposal: ActionProposal,
        conversation_id: int | None = None,
    ) -> None:
        self.log.add(
            command,
            proposal.action_type,
            proposal.summary,
            proposal.payload,
            "Отменено пользователем.",
            "cancelled",
            conversation_id,
        )

    def _resolve_project(
        self,
        project_name: str,
        project_id: int | None,
    ) -> int | None:
        if project_name:
            target = project_name.casefold()
            exact = [
                project
                for project in self.projects.list()
                if project.name.casefold() == target
            ]
            if not exact:
                raise ValueError(f"Проект не найден: {project_name}")
            return exact[0].id
        if project_id is not None and self.projects.get(int(project_id)):
            return int(project_id)
        return None

    def _find_task(self, title: str):
        target = title.casefold()
        tasks = self.tasks.list()
        exact = [task for task in tasks if task.title.casefold() == target]
        if exact:
            return exact[0]
        partial = [task for task in tasks if target in task.title.casefold()]
        return partial[0] if len(partial) == 1 else None

    @staticmethod
    def _value_after(text: str, prefix: str) -> str:
        return ActionService._strip_quotes(text[len(prefix):].strip(" :"))

    @staticmethod
    def _strip_quotes(value: str) -> str:
        clean = value.strip()
        if len(clean) >= 2 and (
            (clean[0] == clean[-1] and clean[0] in {'"', "'"})
            or (clean[0] == "«" and clean[-1] == "»")
        ):
            clean = clean[1:-1].strip()
        return clean

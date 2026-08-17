from __future__ import annotations

import base64
import json
import os
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.paths import (
    AVATAR_FILE,
    BACKUPS_DIR,
    CONFIG_DIR,
    DATA_DIR,
    LOGS_DIR,
    MEDIA_REFERENCES_DIR,
    SETTINGS_FILE,
)
from services.ollama_client import OllamaClient
from services.comfy_progress_monitor import ComfyProgressMonitor
from services.context_intelligence_service import ContextIntelligenceService
from services.project_brain_service import ProjectBrainService
from services.reference_manager_service import ReferenceManagerService


@dataclass(frozen=True)
class DiagnosticCheck:
    component: str
    status: str
    details: str


class DiagnosticsService:
    def __init__(
        self,
        ollama_url: str,
        model_name: str = "",
        vision_model: str = "",
        vision_fallback_model: str = "",
    ) -> None:
        self.ollama_url = ollama_url
        self.model_name = str(model_name or "").strip()
        self.vision_model = str(vision_model or "").strip()
        self.vision_fallback_model = str(
            vision_fallback_model or ""
        ).strip()

    def run_quick(self) -> list[DiagnosticCheck]:
        checks: list[DiagnosticCheck] = []
        checks.append(self._check_ollama())
        checks.append(self._check_json_config())
        checks.extend(self._check_databases())
        checks.append(self._check_storage())
        checks.append(self._check_logs())
        checks.append(self._check_runtime_state())
        checks.append(
            self._check_context_project_brain()
        )
        checks.append(self._check_reference_media_tools())
        return checks

    @staticmethod
    def _check_context_project_brain() -> DiagnosticCheck:
        try:
            ContextIntelligenceService()
            ProjectBrainService()

        except Exception as exc:
            return DiagnosticCheck(
                "Context + Project Brain",
                "ERROR",
                str(exc),
            )

        return DiagnosticCheck(
            "Context + Project Brain",
            "OK",
            (
                "Сервисы загружаются; "
                "Project Brain работает "
                "только на чтение."
            ),
        )

    @staticmethod
    def _check_reference_media_tools() -> DiagnosticCheck:
        try:
            store = ReferenceManagerService()

            MEDIA_REFERENCES_DIR.mkdir(
                parents=True,
                exist_ok=True,
            )

            _monitor_class = (
                ComfyProgressMonitor
            )

            count = len(
                store.list()
            )

        except Exception as exc:
            return DiagnosticCheck(
                "Reference + Comfy Progress",
                "ERROR",
                str(exc),
            )

        return DiagnosticCheck(
            "Reference + Comfy Progress",
            "OK",
            (
                "Библиотека доступна; "
                f"референсов: {count}; "
                "monitor загружается."
            ),
        )

    def run_model_tests(self) -> list[DiagnosticCheck]:
        client = OllamaClient(self.ollama_url, timeout=300)
        checks: list[DiagnosticCheck] = []

        if not self.model_name:
            checks.append(
                DiagnosticCheck(
                    "Текстовая модель",
                    "WARN",
                    "Модель не выбрана в настройках.",
                )
            )
        else:
            try:
                text = client.chat(
                    self.model_name,
                    [
                        {
                            "role": "user",
                            "content": "Ответь одним коротким словом: ГОТОВО",
                        }
                    ],
                    temperature=0.1,
                )
                checks.append(
                    DiagnosticCheck(
                        "Текстовая модель",
                        "OK" if text.strip() else "ERROR",
                        f"Получен ответ: {text[:160]}",
                    )
                )
            except Exception as exc:
                checks.append(
                    DiagnosticCheck(
                        "Текстовая модель",
                        "ERROR",
                        str(exc),
                    )
                )

        vision_model = (
            self.vision_model
            or self.vision_fallback_model
        )
        if not vision_model:
            checks.append(
                DiagnosticCheck(
                    "Vision",
                    "WARN",
                    "Vision-модель не выбрана в настройках.",
                )
            )
            return checks

        if not AVATAR_FILE.is_file():
            checks.append(
                DiagnosticCheck(
                    "Vision",
                    "WARN",
                    "Тестовый avatar-файл отсутствует; vision-тест пропущен.",
                )
            )
            return checks

        try:
            encoded = base64.b64encode(
                AVATAR_FILE.read_bytes()
            ).decode("ascii")
            text = client.chat(
                vision_model,
                [
                    {
                        "role": "user",
                        "content": "Коротко опиши, что видно на изображении.",
                        "images": [encoded],
                    }
                ],
                temperature=0.2,
            )
            checks.append(
                DiagnosticCheck(
                    "Vision",
                    "OK" if text.strip() else "ERROR",
                    f"Получен ответ: {text[:200]}",
                )
            )
        except Exception as exc:
            checks.append(
                DiagnosticCheck(
                    "Vision",
                    "ERROR",
                    str(exc),
                )
            )

        return checks

    def _check_ollama(self) -> DiagnosticCheck:
        try:
            models = OllamaClient(
                self.ollama_url,
                timeout=20,
            ).list_models()
        except Exception as exc:
            return DiagnosticCheck("Ollama", "ERROR", str(exc))

        if not self.model_name:
            return DiagnosticCheck(
                "Ollama",
                "WARN",
                (
                    "Сервер доступен, но модель ещё не выбрана. "
                    f"Установленных моделей: {len(models)}"
                ),
            )
        if self.model_name not in models:
            return DiagnosticCheck(
                "Ollama",
                "ERROR",
                (
                    "Сервер доступен, но выбранная модель не найдена: "
                    f"{self.model_name}"
                ),
            )
        return DiagnosticCheck(
            "Ollama",
            "OK",
            (
                f"Сервер доступен. Выбранная модель найдена: "
                f"{self.model_name}. Всего моделей: {len(models)}."
            ),
        )

    @staticmethod
    def _check_runtime_state() -> DiagnosticCheck:
        path = DATA_DIR / "runtime" / "session_state.json"
        if not path.is_file():
            return DiagnosticCheck(
                "Runtime",
                "WARN",
                "Маркер сеанса ещё не создан.",
            )
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            return DiagnosticCheck("Runtime", "ERROR", str(exc))
        return DiagnosticCheck(
            "Runtime",
            "OK",
            (
                "Маркер сеанса читается; clean_exit="
                f"{value.get('clean_exit', False)}"
            ),
        )

    @staticmethod
    def _check_json_config() -> DiagnosticCheck:
        problems: list[str] = []
        for path in (
            SETTINGS_FILE,
            CONFIG_DIR / 'yumiko_persona.json',
        ):
            if not path.is_file():
                problems.append(f'{path.name}: отсутствует')
                continue
            try:
                value = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(value, dict):
                    problems.append(f'{path.name}: корень не является объектом')
            except Exception as exc:
                problems.append(f'{path.name}: {exc}')

        if problems:
            return DiagnosticCheck('Настройки', 'ERROR', '; '.join(problems))
        return DiagnosticCheck('Настройки', 'OK', 'JSON настроек и личности читается.')

    @staticmethod
    def _check_databases() -> list[DiagnosticCheck]:
        definitions = (
            ('Чаты', DATA_DIR / 'chats' / 'yumiko_chats.db', 'messages'),
            ('Память', DATA_DIR / 'memory' / 'yumiko_memory.db', 'memory_items'),
            ('Документы', DATA_DIR / 'documents' / 'yumiko_documents.db', 'documents'),
            ('Проекты', DATA_DIR / 'projects' / 'yumiko_workspace.db', 'projects'),
            ('Задачи', DATA_DIR / 'projects' / 'yumiko_workspace.db', 'tasks'),
            ('Actions', DATA_DIR / 'projects' / 'yumiko_workspace.db', 'action_log'),
            ('Dataset', DATA_DIR / 'learning' / 'yumiko_learning.db', 'dataset_examples'),
            ('Brain', DATA_DIR / 'learning' / 'yumiko_learning.db', 'brain_entries'),
            ('Prompt Lab', DATA_DIR / 'learning' / 'yumiko_learning.db', 'prompt_experiments'),
            ('Study', DATA_DIR / 'learning' / 'yumiko_learning.db', 'study_sessions'),
        )
        checks: list[DiagnosticCheck] = []
        for title, path, table in definitions:
            if not path.is_file():
                checks.append(DiagnosticCheck(title, 'WARN', 'База пока не создана.'))
                continue
            try:
                with sqlite3.connect(path) as connection:
                    integrity = connection.execute('PRAGMA integrity_check').fetchone()[0]
                    count = connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                status = 'OK' if str(integrity).casefold() == 'ok' else 'ERROR'
                checks.append(
                    DiagnosticCheck(
                        title,
                        status,
                        f'Целостность: {integrity}; записей: {count}.',
                    )
                )
            except Exception as exc:
                checks.append(DiagnosticCheck(title, 'ERROR', str(exc)))
        return checks

    @staticmethod
    def _check_storage() -> DiagnosticCheck:
        try:
            for directory in (CONFIG_DIR, DATA_DIR, BACKUPS_DIR):
                directory.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=directory, delete=False) as handle:
                    probe = Path(handle.name)
                probe.unlink(missing_ok=True)
        except Exception as exc:
            return DiagnosticCheck('Хранилище', 'ERROR', str(exc))
        return DiagnosticCheck(
            'Хранилище',
            'OK',
            'Config, data и backups доступны для записи.',
        )

    @staticmethod
    def _check_logs() -> DiagnosticCheck:
        try:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            log_path = LOGS_DIR / 'ollama_debug.log'
            log_path.touch(exist_ok=True)
            size = log_path.stat().st_size
            return DiagnosticCheck(
                'Логи',
                'OK',
                f'ollama_debug.log доступен, размер {size} байт.',
            )
        except Exception as exc:
            return DiagnosticCheck('Логи', 'ERROR', str(exc))

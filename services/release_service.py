from __future__ import annotations

import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import (
    BACKUPS_DIR,
    CONFIG_DIR,
    DATA_DIR,
    LOGS_DIR,
    ROOT_DIR,
    SETTINGS_FILE,
)
from app.version import APP_NAME, APP_VERSION
from services.backup_service import BackupService
from services.ollama_client import OllamaClient


@dataclass(frozen=True)
class ReleaseCheck:
    name: str
    status: str
    details: str


@dataclass(frozen=True)
class SmokeResult:
    ok: bool
    exit_code: int
    output: str


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


class ReleaseService:
    def __init__(self, root: Path = ROOT_DIR) -> None:
        self.root = Path(root)
        self.backup = BackupService(root_dir=self.root)

    def local_checks(self) -> list[ReleaseCheck]:
        checks = [
            ReleaseCheck(
                "Версия",
                "OK",
                f"{APP_NAME} {APP_VERSION}; Python {platform.python_version()}",
            ),
            self._writable_check("Config", CONFIG_DIR, self.root),
            self._writable_check("Data", DATA_DIR, self.root),
            self._writable_check("Logs", LOGS_DIR, self.root),
            self._json_check(SETTINGS_FILE),
        ]
        checks.extend(self._database_checks())
        return checks

    def ollama_check(
        self,
        ollama_url: str,
        model_name: str = "",
    ) -> ReleaseCheck:
        try:
            models = OllamaClient(ollama_url, timeout=15).list_models()
        except Exception as exc:
            return ReleaseCheck("Ollama", "ERROR", str(exc))

        selected = str(model_name or "").strip()
        if not selected:
            return ReleaseCheck(
                "Ollama",
                "WARN",
                (
                    "Сервер доступен, но модель ещё не выбрана. "
                    f"Установленных моделей: {len(models)}"
                ),
            )
        if selected not in models:
            return ReleaseCheck(
                "Ollama",
                "ERROR",
                f"Выбранная модель не найдена: {selected}",
            )
        return ReleaseCheck(
            "Ollama",
            "OK",
            (
                f"Сервер доступен, выбранная модель найдена: {selected}. "
                f"Всего моделей: {len(models)}"
            ),
        )

    def export_all_data(self, destination: Path | None = None) -> Path:
        if destination is None:
            destination = (
                BACKUPS_DIR
                / f"Yumiko_export_{APP_VERSION}_{stamp()}.zip"
            )
        return self.backup.create_backup(
            destination=destination,
            label="release_export",
        ).backup_path

    def create_support_bundle(
        self,
        destination: Path | None = None,
        ollama_url: str = "",
        model_name: str = "",
    ) -> Path:
        if destination is None:
            destination = (
                BACKUPS_DIR
                / f"Yumiko_support_{APP_VERSION}_{stamp()}.zip"
            )
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)

        report = {
            "app_version": APP_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "platform": platform.platform(),
            "python": sys.version,
            "checks": [
                check.__dict__
                for check in self.local_checks()
            ],
        }
        if ollama_url:
            report["ollama"] = self.ollama_check(
                ollama_url,
                model_name,
            ).__dict__

        settings = {}
        if SETTINGS_FILE.is_file():
            try:
                settings = json.loads(
                    SETTINGS_FILE.read_text(encoding="utf-8")
                )
            except Exception:
                settings = {"error": "settings unreadable"}
        if isinstance(settings, dict) and "brave_api_key" in settings:
            settings["brave_api_key"] = "***REDACTED***"

        temp = destination.with_suffix(destination.suffix + ".tmp")
        temp.unlink(missing_ok=True)
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "support_report.json",
                json.dumps(report, ensure_ascii=False, indent=2),
            )
            archive.writestr(
                "settings_redacted.json",
                json.dumps(settings, ensure_ascii=False, indent=2),
            )
            manifest = self.root / "BUILD_MANIFEST.json"
            if manifest.is_file():
                archive.write(manifest, "BUILD_MANIFEST.json")
            for log in sorted(LOGS_DIR.glob("*.log")):
                try:
                    data = log.read_bytes()
                except OSError:
                    continue
                archive.writestr(
                    f"logs/{log.name}",
                    data[-1_000_000:],
                )

        with zipfile.ZipFile(temp) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError(
                    f"Support bundle повреждён: {bad}"
                )
        temp.replace(destination)
        return destination

    def run_smoke_tests(self, timeout: int = 300) -> SmokeResult:
        command = [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-v",
        ]
        process = subprocess.run(
            command,
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=timeout,
            env={**os.environ, "PYTHONPATH": str(self.root)},
        )
        output = (
            process.stdout
            + ("\n" if process.stdout and process.stderr else "")
            + process.stderr
        )
        return SmokeResult(
            process.returncode == 0,
            process.returncode,
            output[-50000:],
        )

    def compile_check(self) -> ReleaseCheck:
        failures = []
        for path in sorted(self.root.rglob("*.py")):
            if ".venv" in path.parts:
                continue
            process = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "py_compile",
                    str(path),
                ],
                cwd=self.root,
                text=True,
                capture_output=True,
            )
            if process.returncode:
                failures.append(
                    f"{path.relative_to(self.root)}: "
                    f"{process.stderr.strip()}"
                )
        if failures:
            return ReleaseCheck(
                "Компиляция",
                "ERROR",
                "\n".join(failures[:10]),
            )
        return ReleaseCheck(
            "Компиляция",
            "OK",
            "Все Python-файлы компилируются.",
        )

    @staticmethod
    def _writable_check(
        name: str,
        directory: Path,
        display_root: Path = ROOT_DIR,
    ) -> ReleaseCheck:
        try:
            display_path = directory.resolve().relative_to(
                Path(display_root).resolve()
            )
            display_value = str(display_path) or "."
        except (OSError, ValueError):
            display_value = name.casefold()

        directory.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.NamedTemporaryFile(
                dir=directory,
                prefix="yumiko_check_",
                delete=True,
            ):
                pass
        except Exception:
            return ReleaseCheck(
                name,
                "ERROR",
                f"Нет доступа на запись: {display_value}",
            )
        return ReleaseCheck(
            name,
            "OK",
            f"Доступ на запись: {display_value}",
        )

    @staticmethod
    def _json_check(path: Path) -> ReleaseCheck:
        if not path.is_file():
            return ReleaseCheck(
                path.name,
                "WARN",
                "Файл будет создан при первом запуске.",
            )
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            return ReleaseCheck(path.name, "ERROR", str(exc))
        if not isinstance(value, dict):
            return ReleaseCheck(
                path.name,
                "ERROR",
                "Корень JSON не является объектом.",
            )
        return ReleaseCheck(path.name, "OK", "JSON читается.")

    @staticmethod
    def _database_checks() -> list[ReleaseCheck]:
        definitions = [
            DATA_DIR / "chats" / "yumiko_chats.db",
            DATA_DIR / "memory" / "yumiko_memory.db",
            DATA_DIR / "documents" / "yumiko_documents.db",
            DATA_DIR / "projects" / "yumiko_workspace.db",
            DATA_DIR / "learning" / "yumiko_learning.db",
        ]
        checks = []
        for path in definitions:
            if not path.is_file():
                checks.append(
                    ReleaseCheck(
                        path.name,
                        "WARN",
                        "База ещё не создана.",
                    )
                )
                continue
            try:
                connection = sqlite3.connect(path)
                result = connection.execute(
                    "PRAGMA quick_check"
                ).fetchone()[0]
                connection.close()
            except Exception as exc:
                checks.append(
                    ReleaseCheck(path.name, "ERROR", str(exc))
                )
                continue
            checks.append(
                ReleaseCheck(
                    path.name,
                    "OK" if result == "ok" else "ERROR",
                    str(result),
                )
            )
        return checks

from __future__ import annotations

import json
import os
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import DATA_DIR, LOGS_DIR


RUNTIME_DIR = DATA_DIR / "runtime"
STATE_FILE = RUNTIME_DIR / "session_state.json"
CRASH_LOG = LOGS_DIR / "crash.log"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class RuntimeStart:
    previous_unclean_exit: bool
    previous_state: dict


class RuntimeGuard:
    def __init__(
        self,
        state_file: Path = STATE_FILE,
        crash_log: Path = CRASH_LOG,
    ) -> None:
        self.state_file = Path(state_file)
        self.crash_log = Path(crash_log)
        self.session_id = f"{os.getpid()}-{utc_now()}"

    def start(self) -> RuntimeStart:
        previous = self._read_state()
        unclean = bool(previous) and not bool(previous.get("clean_exit", False))
        self._write_state(
            {
                "session_id": self.session_id,
                "pid": os.getpid(),
                "started_at": utc_now(),
                "clean_exit": False,
                "last_error": "",
            }
        )
        return RuntimeStart(unclean, previous)

    def mark_clean_exit(self) -> None:
        state = self._read_state()
        if state.get("session_id") != self.session_id:
            return
        state["clean_exit"] = True
        state["finished_at"] = utc_now()
        self._write_state(state)

    def record_exception(
        self,
        exc_type,
        exc_value,
        exc_traceback,
    ) -> Path:
        self.crash_log.parent.mkdir(parents=True, exist_ok=True)
        formatted = "".join(
            traceback.format_exception(
                exc_type,
                exc_value,
                exc_traceback,
            )
        )
        block = (
            "\n"
            + "=" * 78
            + f"\n{utc_now()} | session {self.session_id}\n"
            + formatted
        )
        with self.crash_log.open("a", encoding="utf-8") as handle:
            handle.write(block)

        state = self._read_state()
        state["clean_exit"] = False
        state["last_error"] = str(exc_value)
        state["crashed_at"] = utc_now()
        self._write_state(state)
        return self.crash_log

    def clear_previous_crash(self) -> None:
        state = self._read_state()
        state["acknowledged_at"] = utc_now()
        self._write_state(state)

    def _read_state(self) -> dict:
        if not self.state_file.is_file():
            return {}
        try:
            value = json.loads(
                self.state_file.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def _write_state(self, value: dict) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.state_file.with_suffix(".tmp")
        temp.write_text(
            json.dumps(value, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp.replace(self.state_file)

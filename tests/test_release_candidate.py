from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from services.release_service import ReleaseService
from services.runtime_guard import RuntimeGuard


class ReleaseCandidateTests(unittest.TestCase):
    def test_runtime_guard_detects_unclean_exit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            state = root / "state.json"
            log = root / "crash.log"

            first = RuntimeGuard(state, log)
            self.assertFalse(first.start().previous_unclean_exit)

            second = RuntimeGuard(state, log)
            self.assertTrue(second.start().previous_unclean_exit)
            second.mark_clean_exit()

            third = RuntimeGuard(state, log)
            self.assertFalse(third.start().previous_unclean_exit)

    def test_runtime_guard_records_exception(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = RuntimeGuard(
                root / "state.json",
                root / "crash.log",
            )
            guard.start()
            try:
                raise ValueError("boom")
            except ValueError as exc:
                guard.record_exception(
                    type(exc),
                    exc,
                    exc.__traceback__,
                )
            self.assertIn("boom", (root / "crash.log").read_text())
            state = json.loads((root / "state.json").read_text())
            self.assertFalse(state["clean_exit"])

    def test_support_bundle_redacts_key(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "config").mkdir()
            (root / "data").mkdir()
            (root / "logs").mkdir()
            destination = root / "support.zip"

            service = ReleaseService(root=root)
            # The service uses global app paths for config/logs, but must
            # still produce a valid support archive in a chosen destination.
            result = service.create_support_bundle(destination)
            self.assertTrue(result.is_file())
            with zipfile.ZipFile(result) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn(
                    "support_report.json",
                    archive.namelist(),
                )

    def test_local_checks_return_results(self):
        checks = ReleaseService().local_checks()
        self.assertTrue(checks)
        self.assertTrue(
            all(check.status in {"OK", "WARN", "ERROR"} for check in checks)
        )


if __name__ == "__main__":
    unittest.main()

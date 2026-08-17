from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from app.paths import DATA_DIR
from services.prompt_knowledge_autosort_service import PromptKnowledgeAutosortService


class PromptKnowledgeImportService:
    """One-time safe importer. Source databases are read-only and never edited."""

    def __init__(self, project_root: str | Path | None = None) -> None:
        self.project_root = Path(project_root) if project_root else DATA_DIR.parent
        self.learning_db = self.project_root / "data" / "learning" / "yumiko_learning.db"
        self.memory_db = self.project_root / "data" / "memory" / "yumiko_memory.db"
        self.autosort = PromptKnowledgeAutosortService(project_root=self.project_root)

    def run(self) -> dict[str, Any]:
        report: dict[str, Any] = {
            "brain_entries": 0,
            "approved_study_candidates": 0,
            "approved_dataset_examples": 0,
            "prompt_experiments": 0,
            "memory_prompt_items": 0,
            "active_entries_added": 0,
            "review_entries_added": 0,
            "errors": [],
        }
        if self.learning_db.exists():
            self._import_learning(report)
        if self.memory_db.exists():
            self._import_memory(report)
        logs = self.project_root / "data" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "yumiko_prompt_knowledge_import_v1.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return report

    def _import_learning(self, report: dict[str, Any]) -> None:
        try:
            con = sqlite3.connect(f"file:{self.learning_db.as_posix()}?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
        except Exception as exc:
            report["errors"].append(f"learning_db: {type(exc).__name__}: {exc}")
            return
        try:
            tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "brain_entries" in tables:
                rows = con.execute("SELECT * FROM brain_entries WHERE enabled = 1").fetchall()
                for row in rows:
                    self._save(report, title=row["title"], content=row["content"], category=row["category"], weight=row["weight"], confidence=70, source="brain", source_id=str(row["id"]))
                report["brain_entries"] = len(rows)
            if "study_candidates" in tables:
                rows = con.execute("SELECT * FROM study_candidates WHERE state = 'approved'").fetchall()
                for row in rows:
                    self._save(report, title=row["title"], content=row["content"], category=row["category"], weight=row["weight"], confidence=int(row["confidence"] if "confidence" in row.keys() else 60), source="study", source_id=str(row["id"]))
                report["approved_study_candidates"] = len(rows)
            if "dataset_examples" in tables:
                rows = con.execute("SELECT * FROM dataset_examples WHERE verdict = 'approved'").fetchall()
                for row in rows:
                    self._save(report, title=str(row["prompt"])[:140], content=row["response"], category=str(row["tags"] or "dataset"), weight=6, confidence=60, source="dataset", source_id=str(row["id"]))
                report["approved_dataset_examples"] = len(rows)
            if "prompt_experiments" in tables:
                rows = con.execute("SELECT * FROM prompt_experiments").fetchall()
                for row in rows:
                    score_a = int(row["score_a"] or 0)
                    score_b = int(row["score_b"] or 0)
                    content = row["result_a"] if score_a >= score_b else row["result_b"]
                    if not str(content).strip():
                        content = row["prompt_a"] if score_a >= score_b else row["prompt_b"]
                    self._save(report, title=row["title"], content=content, category="prompt_lab", weight=max(5, min(10, max(score_a, score_b) or 5)), confidence=65, source="prompt_lab", source_id=str(row["id"]))
                report["prompt_experiments"] = len(rows)
        except Exception as exc:
            report["errors"].append(f"learning_scan: {type(exc).__name__}: {exc}")
        finally:
            con.close()

    def _import_memory(self, report: dict[str, Any]) -> None:
        try:
            con = sqlite3.connect(f"file:{self.memory_db.as_posix()}?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            rows = con.execute("SELECT * FROM memory_items WHERE lower(category) LIKE '%промпт%' OR lower(content) LIKE '%промпт%' OR lower(content) LIKE '%prompt%'").fetchall()
            for row in rows:
                self._save(report, title=f"Memory {row['id']}", content=row["content"], category=row["category"], weight=max(4, min(10, int(row["importance"] or 3) * 2)), confidence=55, source="memory", source_id=str(row["id"]))
            report["memory_prompt_items"] = len(rows)
            con.close()
        except Exception as exc:
            report["errors"].append(f"memory_scan: {type(exc).__name__}: {exc}")

    def _save(self, report: dict[str, Any], **kwargs: Any) -> None:
        try:
            result = self.autosort.save_approved_knowledge(**kwargs)
            report["active_entries_added"] += len(result.get("prompt_entries", []))
            report["review_entries_added"] += len(result.get("review_entries", []))
        except Exception as exc:
            report["errors"].append(f"autosort: {type(exc).__name__}: {exc}")

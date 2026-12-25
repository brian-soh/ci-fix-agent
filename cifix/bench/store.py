"""SQLite store (data/cifix.db): mining candidates with the stage they reached, frozen tasks, and results."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ..models import TaskResult, TaskSpec
from .mine import Candidate

STAGES = ("mined", "diff", "log", "repro")  # a candidate passed every stage up to its own


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BenchStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS candidates (
                    key TEXT PRIMARY KEY, repo TEXT, stage TEXT, status TEXT, reason TEXT, data TEXT, updated TEXT);
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY, repo TEXT, split TEXT, data TEXT, created TEXT);
                CREATE TABLE IF NOT EXISTS results (
                    run_name TEXT, task_id TEXT, config TEXT, model TEXT, data TEXT, created TEXT,
                    PRIMARY KEY (run_name, task_id));
                """
            )

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    # ---------------------------------------------------------- candidates
    def add_candidate(self, c: Candidate) -> bool:
        with self._db() as db:
            cur = db.execute(
                "INSERT OR IGNORE INTO candidates VALUES (?,?,?,?,?,?,?)",
                (c.key, c.repo, "mined", "pending", "", c.model_dump_json(), _now()),
            )
            return cur.rowcount == 1

    def update_candidate(self, c: Candidate, stage: str, status: str, reason: str = "") -> None:
        with self._db() as db:
            db.execute(
                "UPDATE candidates SET stage=?, status=?, reason=?, data=?, updated=? WHERE key=?",
                (stage, status, reason[:2000], c.model_dump_json(), _now(), c.key),
            )

    def candidates(self, stage: str | None = None, status: str | None = None,
                   repo: str | None = None) -> list[Candidate]:
        sql, args = "SELECT data FROM candidates WHERE 1=1", []
        for col, val in (("stage", stage), ("status", status), ("repo", repo)):
            if val is not None:
                sql += f" AND {col}=?"
                args.append(val)
        with self._db() as db:
            rows = db.execute(sql + " ORDER BY key", args).fetchall()
        return [Candidate.model_validate_json(r[0]) for r in rows]

    def funnel(self) -> list[tuple[str, str, str, int]]:
        """(repo, stage, status, count) rows."""
        with self._db() as db:
            return db.execute(
                "SELECT repo, stage, status, COUNT(*) FROM candidates GROUP BY repo, stage, status ORDER BY repo"
            ).fetchall()

    def reasons(self, repo: str | None = None) -> list[tuple[str, str, int]]:
        sql = "SELECT stage, reason, COUNT(*) FROM candidates WHERE status='rejected'"
        args: list = []
        if repo:
            sql += " AND repo=?"
            args.append(repo)
        with self._db() as db:
            return db.execute(sql + " GROUP BY stage, reason ORDER BY 3 DESC", args).fetchall()

    # --------------------------------------------------------------- tasks
    def save_task(self, task: TaskSpec) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?)",
                       (task.task_id, task.repo, task.split, task.model_dump_json(), _now()))

    def tasks(self, split: str | None = None) -> list[TaskSpec]:
        sql, args = "SELECT data FROM tasks", []
        if split:
            sql += " WHERE split=?"
            args.append(split)
        with self._db() as db:
            rows = db.execute(sql + " ORDER BY task_id", args).fetchall()
        return [TaskSpec.model_validate_json(r[0]) for r in rows]

    # ------------------------------------------------------------- results
    def save_result(self, run_name: str, result: TaskResult) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?)",
                       (run_name, result.task_id, result.config, result.model, result.model_dump_json(), _now()))

    def results(self, run_name: str) -> list[TaskResult]:
        with self._db() as db:
            rows = db.execute("SELECT data FROM results WHERE run_name=? ORDER BY task_id", (run_name,)).fetchall()
        return [TaskResult.model_validate_json(r[0]) for r in rows]

    def run_names(self) -> list[tuple[str, int]]:
        with self._db() as db:
            return db.execute("SELECT run_name, COUNT(*) FROM results GROUP BY run_name ORDER BY run_name").fetchall()

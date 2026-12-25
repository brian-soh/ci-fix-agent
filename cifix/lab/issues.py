"""The issue-to-PR flow on real, recent issues: the agent sees only the issue. The project's own tests for the fix stay hidden and grade it."""

from __future__ import annotations

import json
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .. import gitutil
from ..agent.issue import FEATURES, BugReport, run_issue
from ..agent.loop import Agent
from ..agent.verify import still_failing
from ..config import get_secret, load_config
from ..cost import Ledger
from .gate import Gate
from .run import EXPLORE_CAP_USD, LOG, MST, TASKS, CountingSandbox, TimedModel, append

OUT = Path("experiments/issues")


def hidden_tests(task, sandbox, fix_diff: str) -> tuple[bool, str]:
    """Do the project's own tests for this bug pass with the agent's fix?"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        tree = Path(d) / "ws"
        tree.mkdir()
        with tarfile.open(f"data/bench/trees/{task.task_id}.tar.gz") as tf:
            tf.extractall(tree, filter="data")
        gitutil.snapshot(tree, "tests")
        if error := gitutil.apply_patch(tree, fix_diff, exact=True):
            return False, f"doesn't apply: {error[:200]}"
        run = sandbox.run_tests(task.repo, task.env, tree, task.test_cmd, task.failing_tests)
        left = still_failing(task.failing_tests, run)
        return not left, f"{len(task.failing_tests) - len(left)} of {len(task.failing_tests)} hidden tests pass; {left[:3]}"


def one(job: dict, task_id: str, rep: int, key: str) -> None:
    task, issue = TASKS[task_id], TASKS[task_id].meta["issue"]
    cfg = load_config(model=job["model"], effort=job.get("effort", "medium"), features=FEATURES, spend_cap_usd=EXPLORE_CAP_USD)
    cfg = cfg.model_copy(update={"work_dir": Path(f".cifix/lab-issues/{job['arm']}-r{rep}")})  # its own workspaces
    sandbox = CountingSandbox(cfg.sandbox, Gate(Path(".cifix/lab-gate")), Path(".cifix/lab-tests"))
    model = TimedModel(cfg, key)
    reviewer = TimedModel(cfg.model_copy(update={"model": job["reviewer"]}), key)
    ledger, t0 = Ledger(cfg.spend_db, cfg.spend_cap_usd), time.monotonic()
    row = {"exp": job["exp"], "arm": job["arm"], "rep": rep, "run": f"lab-{job['exp']}-{job['arm']}-r{rep}", "time": f"{datetime.now(MST):%F %T}",
           "task": task_id, "split": "harder", "model": job["model"], "effort": cfg.effort, "settings": {"arch": "issue", **job}}
    try:
        result = run_issue(cfg, Agent(cfg, model, ledger, sandbox, reviewer),
                           BugReport(repo=task.repo, number=issue["number"], title=issue["title"], body=issue["body"]),
                           Path(".cifix/repos") / task.repo.replace("/", "__"), task.commit_a, task.env, task.test_cmd, log=lambda *_: None)
        passed, why = hidden_tests(task, sandbox, result.change.fix_diff) if result.change else (False, result.reproduction.reason[:400])
    except Exception as exc:  # noqa: BLE001 - logged
        append(row | {"ended": "aborted", "error": f"{type(exc).__name__}: {str(exc)[:600]}"})
        print(f"{row['run']} {task_id}: ABORTED {type(exc).__name__}: {str(exc)[:300]}")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{row['run']}--{task_id}.json"
    path.write_text(result.model_dump_json(indent=1), encoding="utf-8")
    change = result.change
    append(row | {"ended": result.status, "reproduced": result.reproduction.status == "reproduced", "repro_attempts": result.reproduction.attempts,
                  "passed": passed, "correct": None, "hidden": why, "cost_usd": round(result.cost_usd, 5), "test_seconds": round(sandbox.seconds, 1),
                  "model_seconds": round(model.seconds + reviewer.seconds, 1), "wall_seconds": round(time.monotonic() - t0, 1),
                  "problems": change.problems if change else [], "title": change.title if change else None, "transcript": path.as_posix(),
                  "review": change.review.model_dump() if change and change.review else None})
    print(f"{row['run']} {task_id}: {result.status}, hidden tests {'pass' if passed else 'FAIL'} ({why[:160]}) ${result.cost_usd:.3f}")


def main(job: dict) -> None:
    """{"exp", "arm", "model", "reviewer", "tasks": [...] or "harder", "reps": [1], "threads": 3}"""
    tasks = [t for t, s in TASKS.ids().items() if s == "harder"] if job["tasks"] == "harder" else job["tasks"]
    done = {(r["run"], r["task"]) for r in map(json.loads, LOG.read_text(encoding="utf-8").splitlines())
            if r.get("exp") == job["exp"] and r["ended"] != "aborted" and "run" in r}
    key = get_secret("ANTHROPIC_API_KEY")
    todo = [(t, rep) for rep in job.get("reps", [1]) for t in tasks if (f"lab-{job['exp']}-{job['arm']}-r{rep}", t) not in done]
    with ThreadPoolExecutor(job.get("threads", 3)) as pool:
        for f in [pool.submit(one, job, t, rep, key) for t, rep in todo]:
            f.result()


if __name__ == "__main__":
    main(json.loads(sys.argv[1]))

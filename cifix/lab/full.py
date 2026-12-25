"""The whole suite, once, on the patches that finished runs propose. Scoped runs skip it; this shows what they missed (E01, part 2)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .. import gitutil
from ..agent.context import prepare
from ..agent.verify import verify_patch
from ..bench.store import BenchStore
from ..config import load_config
from .gate import Gate, LabSandbox
from .run import LAB_DB, LOG, MST, TASKS, append, patch_key


def main(job: dict) -> None:
    """{"runs": [run names], "skip": [task name parts]}"""
    cfg = load_config()
    sandbox = LabSandbox(cfg.sandbox, Gate(Path(".cifix/lab-gate")), cfg.work_dir / "lab-tests")
    store = BenchStore(LAB_DB)
    done = {r["patch_key"] for r in map(json.loads, LOG.read_text(encoding="utf-8").splitlines()) if r["ended"] == "full_check"}
    for name in job["runs"]:
        for result in store.results(name):
            patch = result.final_patch
            if patch is None or any(s in result.task_id for s in job.get("skip", [])):
                continue
            key = patch_key(result.task_id, patch.diff)
            if key in done:
                continue
            done.add(key)
            task = TASKS[result.task_id]
            ctx = prepare(task, Path(f"data/bench/trees/{task.task_id}.tar.gz"), sandbox, cfg, run=f"full-{key.split('|')[1]}")
            att = verify_patch(ctx, sandbox, patch.diff, 1, exact=True)
            append({"exp": "E01", "arm": "full-after-scoped", "run": name, "time": f"{datetime.now(MST):%F %T}", "task": task.task_id,
                    "patch_key": key, "ended": "full_check", "passed_scoped": True, "passed_full": att.passed, "reason": att.reason[:500],
                    "new_failures": att.new_failures[:20], "test_seconds": round(att.full.duration_s if att.full else 0, 1)})
            print(f"full {key}: {'green' if att.passed else 'RED ' + att.reason[:200]}")
            gitutil.remove_tree(ctx.attempts_dir.parent)

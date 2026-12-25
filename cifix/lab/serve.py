"""One process for all lab work, to save memory: it runs the job files in experiments/queue, in name order, a few at a time.

A job is a JSON object (or a list of them): {"kind": "arm" | "probe" | "harder" | "review" | "counter" | "issue" | "respond" | "prose" | "full", ...}. A finished file moves to
queue/done. A file called PAUSE stops new jobs from starting; EXIT ends the process once running jobs are done.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from ..sandbox.docker import docker_exe
from .gate import docker_ps, free_gb
from .run import HARD, JUDGMENTS, MST, QUICK, TASKS, Arm, log_interrupted, run_arm, sync_correct

QUEUE = Path("experiments/queue")
SETS = {"quick": QUICK, "hard": HARD,  # screen: the quick tasks that didn't all pass everywhere, without the slow virtualenv one
        "screen": [t for t in QUICK if any(n in t for n in ("black", "click", "ansible"))]}


def log(text: str) -> None:
    print(f"{datetime.now(MST):%H:%M:%S} {text}", flush=True)


def run_job(job: dict) -> None:
    kind = job["kind"]
    if kind == "arm":
        tasks = []
        for item in [job["tasks"]] if isinstance(job["tasks"], str) else job["tasks"]:  # names of sets or of tasks
            # "harder" and "trap" are looked up now: more of them may exist by then
            tasks += SETS.get(item) or [t for t, split in TASKS.ids().items() if split == item] or [item]
        run_arm(Arm(**job["arm"]), tasks, job.get("reps", [1]), job.get("threads", 3), log)
    elif kind == "probe":
        from . import probe
        probe.main(job.get("only", []))
    elif kind == "harder":
        from . import harder
        harder.main()
    elif kind == "review":
        from . import reviews
        reviews.main(job["args"])
    elif kind == "counter":
        from . import counter
        counter.main(job["args"])
    elif kind == "issue":
        from . import issues
        issues.main(job)
    elif kind == "respond":
        from . import responds
        responds.main(job)
    elif kind == "prose":
        from . import prose
        prose.main(job)
    elif kind == "full":
        from . import full
        full.main(job)
    else:
        raise ValueError(f"unknown job kind {kind}")


def run_file(path: Path) -> None:
    ok = True
    TASKS.clear()  # a harder task's test command may have changed since it was read
    jobs = json.loads(path.read_text(encoding="utf-8"))
    for job in jobs if isinstance(jobs, list) else [jobs]:
        try:
            run_job(job)
        except BaseException as exc:  # noqa: BLE001 - one job's trouble must not end the others
            ok = False
            log(f"{path.name}: FAILED {type(exc).__name__}: {str(exc)[:400]}\n{traceback.format_exc()[-1200:]}")
    path.replace(QUEUE / ("done" if ok else "failed") / path.name)
    log(f"{path.name}: {'done' if ok else 'finished with failures'}")


def guard_memory(floor: float = 0.4, checks: int = 4) -> None:
    """The gate looks at free memory before a start; a suite can still grow. Below the floor for 8 s, the newest container of ours is stopped.

    Its run ends as aborted and is done again later.
    """
    low = 0
    while True:
        low = low + 1 if free_gb() < floor else 0
        if low >= checks:
            low = 0
            names = docker_ps()
            if names:
                log(f"LOW MEMORY STOP: {free_gb():.1f} GB free, stopping {names[0]}")
                subprocess.run([docker_exe(), "kill", names[0]], capture_output=True)
        time.sleep(2)


def main(most: int = 3) -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    for sub in ("done", "failed"):
        (QUEUE / sub).mkdir(parents=True, exist_ok=True)
    log_interrupted()
    synced = 0.0
    running: dict[str, threading.Thread] = {}
    threading.Thread(target=guard_memory, daemon=True).start()
    log("lab server started")
    while True:
        running = {k: t for k, t in running.items() if t.is_alive()}
        if (now := JUDGMENTS.stat().st_mtime) != synced:  # a new verdict: fill in the log's `correct` column
            try:
                sync_correct()
                synced = now
            except ValueError as exc:  # the file was being written
                log(f"sync: {exc}")
        if (QUEUE / "EXIT").exists() and not running:
            (QUEUE / "EXIT").unlink()
            log("lab server stopped")
            return
        if not (QUEUE / "PAUSE").exists() and not (QUEUE / "EXIT").exists():
            for path in sorted(QUEUE.glob("*.json")):
                if path.name not in running and len(running) < most:
                    running[path.name] = threading.Thread(target=run_file, args=(path,), daemon=True)
                    running[path.name].start()
        time.sleep(2)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3)

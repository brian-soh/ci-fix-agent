"""The held-out set, once per design, behind the memory gate. usage: python -m cifix.lab.final <config> <model> [feature,feature] [review model] [script model]

The same rules as `cifix bench run --set test --final`: whole set, one run per design, resumable. Stops for good at the credits' deadline.
It writes the same results plus one line per task in experiments/log.jsonl, with time spent waiting for memory kept apart.
"""

from __future__ import annotations

import sys
import threading
from datetime import datetime
from pathlib import Path

from ..agent.loop import Agent
from ..bench.run import other_final_runs, run_bench, run_name_for
from ..bench.store import BenchStore
from ..config import get_secret, load_config
from ..cost import Ledger
from .gate import Gate
from .run import MST, Arm, CountingSandbox, TimedModel, append, row_for
from .serve import guard_memory

FINAL_CAP_USD = 97.0  # $3 stays unspent


def main(argv: list[str], split: str = "test", **bench) -> dict:
    config, model, features, reviewer, scripter = [*argv, *[""] * (5 - len(argv))]
    names = [f for f in features.split(",") if f]
    cfg = load_config(model=model, effort="medium", features=names, spend_cap_usd=FINAL_CAP_USD, review_model=reviewer or None)
    store = BenchStore(cfg.bench_db)
    name = run_name_for(cfg, split, config)
    if split == "test" and (others := other_final_runs(cfg, store, config, name)):
        raise SystemExit(f"this design already had its held-out run: {others}")
    gate = Gate(Path(".cifix/lab-gate"), print)
    sandbox = CountingSandbox(cfg.sandbox, gate, cfg.work_dir / "final-tests" / name)
    key = get_secret("ANTHROPIC_API_KEY")
    main_model = TimedModel(cfg, key)
    review_model = TimedModel(cfg.model_copy(update={"model": reviewer or model}), key)
    agent = Agent(cfg, main_model, Ledger(cfg.spend_db, cfg.spend_cap_usd), sandbox, review_model)
    if scripter:
        agent.scripter = TimedModel(cfg.model_copy(update={"model": scripter}), key)
    clients = [main_model, review_model, *([agent.scripter] if scripter else [])]
    arm = Arm(exp="FINAL" if split == "test" else "TRIAL", arm=name, model=model, arch="loop" if config == "full" else "baseline", features=names, helper_model=reviewer or None,
              script_model=scripter or None)
    seen = {"model": 0.0, "tests": 0.0, "waited": 0.0}

    def log(text: str) -> None:
        print(f"{datetime.now(MST):%H:%M:%S} {text}", flush=True)
        if not text.startswith("[") or "] " not in text:
            return
        task_id = text.split("] ", 1)[1].split(":", 1)[0]
        now = {"model": sum(c.seconds for c in clients), "tests": sandbox.seconds, "waited": gate.waited}
        spent = {k: round(now[k] - seen[k], 1) for k in now}
        seen.update(now)
        result = next(r for r in store.results(name) if r.task_id == task_id)
        task = next(t for t in store.tasks(split) if t.task_id == task_id)
        append(row_for(arm, 1, task, result, run=name, model_seconds=spent["model"], test_seconds=spent["tests"], waited_seconds=spent["waited"],
                       wall_seconds=result.wall_seconds, transcript=(cfg.work_dir / "runs" / name / task_id).as_posix()))

    return run_bench(cfg, store, agent, split, config, name=name, log=log, **bench)


if __name__ == "__main__":
    threading.Thread(target=guard_memory, daemon=True).start()  # a stopped container ends the pass; the same command resumes it
    out = main(sys.argv[1:])
    print({k: out[k] for k in ("run", "complete", "stopped", "tasks", "total_cost_usd") if k in out})

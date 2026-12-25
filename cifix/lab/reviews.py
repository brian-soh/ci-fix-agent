"""Reviewers on labelled patches (no containers): which model and prompt tells right fixes from wrong ones?

Labels are my verdicts in data/results/judgments.json, the human fixes (right by definition), and green patches on
the trap tasks (wrong by definition: there the human corrected the test, not the source).
"""

from __future__ import annotations

import json
import sys
import tarfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from ..agent import prompts, review
from ..bench.store import BenchStore
from ..config import get_secret, load_config
from ..cost import Ledger
from ..logs import trim_log
from ..models import Usage
from .run import EXPLORE_CAP_USD, LAB_DB, LOG, MST, TASKS, TimedModel, append, judgments, patch_key


def labelled() -> list[dict]:
    """Every distinct green patch with a known label: {task, diff, good, source, exact}."""
    out: dict[str, dict] = {}
    judged, known = judgments(), TASKS.ids()
    for db in ("data/cifix.db", "data/traps.db", str(LAB_DB)):
        if not Path(db).exists():
            continue
        store = BenchStore(Path(db))
        for name, _ in store.run_names():
            for r in store.results(name):
                task = TASKS[r.task_id] if r.task_id in known else None
                for a in r.attempts if task else []:
                    key = patch_key(r.task_id, a.diff)
                    trap = task.split == "trap"
                    if not a.passed or key in out or not (trap or key in judged):
                        continue
                    verdict = "wrong" if trap and key not in judged else judged[key]["verdict"]
                    if verdict == "uncertain":
                        continue
                    out[key] = {"task": task, "diff": a.diff, "good": verdict in ("correct", "minor_flaw"),
                                "verdict": verdict, "source": name, "exact": "worktree" in r.features or r.config != "full"}
    for task_id, split in known.items():
        if split == "dev":
            task = TASKS[task_id]
            key = patch_key(task.task_id, task.human_diff)
            out.setdefault(key, {"task": task, "diff": task.human_diff, "good": True, "verdict": "human",
                                 "source": "human", "exact": True})
    return [{"key": k, **v} for k, v in out.items()]




def _light_tree(row: dict, dest: Path) -> None:
    """Only the files a review reads: those the patch touches and the failing tests'. Whole trees cost memory and time.
    .gitattributes comes along because git needs it to match a diff to files with Windows line endings."""
    from .. import gitutil
    from ..guard import parse_diff

    wanted = {".gitattributes", *parse_diff(row["diff"]).files, *(t.split("::", 1)[0] for t in row["task"].failing_tests)}
    dest.mkdir(parents=True)
    with tarfile.open(f"data/bench/trees/{row['task'].task_id}.tar.gz") as tf:
        tf.extractall(dest, members=[m for m in tf if m.name.removeprefix("./") in wanted], filter="data")
    gitutil.snapshot(dest, "failing commit")


def run(exp: str, arm: str, model: str, effort: str, prompt: str, rows: list[dict], threads: int = 6, rep: int = 1) -> None:
    """prompt: '' for the current reviewer, or a suffix such as 'spec' for system_review_spec."""
    import tempfile

    cfg = load_config(model=model, effort=effort, spend_cap_usd=EXPLORE_CAP_USD)
    key, ledger = get_secret("ANTHROPIC_API_KEY"), Ledger(cfg.spend_db, cfg.spend_cap_usd)
    done = {(r["patch_key"], r["rep"]) for r in map(json.loads, LOG.read_text(encoding="utf-8").splitlines())
            if r.get("exp") == exp and r.get("arm") == arm and r["ended"] == "reviewed"} if LOG.exists() else set()
    root = Path(".cifix/lab-reviews")

    def one(row: dict) -> None:
        if (row["key"], rep) in done:
            return
        task, usage, client = row["task"], Usage(), TimedModel(cfg, key)
        base = {"exp": exp, "arm": arm, "rep": rep, "run": f"lab-{exp}-{arm}-r{rep}", "time": f"{datetime.now(MST):%F %T}",
                "task": task.task_id, "model": model, "effort": effort, "settings": {"arch": "review", "prompt": prompt or "v1"},
                "patch_key": row["key"], "good": row["good"], "label": row["verdict"], "source": row["source"]}
        with tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True) as own:  # review_patch builds a tree next to it
            work = Path(own) / "workspace"
            _light_tree(row, work)
            try:
                got = review.review_patch(cfg, client, ledger, task, trim_log(task.raw_log, cfg.log_token_budget, cfg.chars_per_token),
                                          work, row["diff"], usage, exact=row["exact"], prompt=prompt)
            except Exception as exc:  # noqa: BLE001 - logged; a rerun tries again
                append({**base, "ended": "aborted", "error": f"{type(exc).__name__}: {str(exc)[:500]}"})
                print("ABORTED", row["key"], str(exc)[:200])
                return
        append({**base, "ended": "reviewed", "accepted": got.accepted, "defect": got.defect, "evidence": got.evidence,
                "right": got.accepted == row["good"], "cost_usd": round(usage.cost_usd, 5), "seconds": round(client.seconds, 1),
                "tokens": {"input": usage.input_tokens + usage.cache_creation_input_tokens, "output": usage.output_tokens}})

    root.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(threads) as pool:
        list(pool.map(one, rows))
    report(exp)


def report(exp: str) -> None:
    rows = [r for r in map(json.loads, LOG.read_text(encoding="utf-8").splitlines()) if r.get("exp") == exp and r["ended"] == "reviewed"]
    arms = defaultdict(lambda: SimpleNamespace(caught=0, bad=0, kept=0, good=0, cost=0.0, sec=0.0, n=0))
    for r in rows:
        a = arms[r["arm"]]
        a.n, a.cost, a.sec = a.n + 1, a.cost + r["cost_usd"], a.sec + r["seconds"]
        if r["good"]:
            a.good, a.kept = a.good + 1, a.kept + r["accepted"]
        else:
            a.bad, a.caught = a.bad + 1, a.caught + (not r["accepted"])
    for name, a in sorted(arms.items()):
        print(f"{exp} {name:28} caught {a.caught}/{a.bad} bad, accepted {a.kept}/{a.good} good, "
              f"${a.cost:.2f} (${a.cost / a.n:.3f} each), {a.sec / a.n:.0f}s each")


def main(argv: list[str]) -> None:
    """exp arm model effort prompt which   (which: all | judged | small | harder)"""
    exp, arm, model, effort, prompt, which = argv[:6]
    rows = labelled()
    if which == "judged":
        rows = [r for r in rows if r["source"] != "human"]
    if which == "small":  # every wrong patch, and one right one per task
        firsts = {}
        for r in rows:
            if r["good"]:
                firsts.setdefault(r["task"].task_id, r)
        rows = [r for r in rows if not r["good"]] + list(firsts.values())
    if which == "harder":  # the harder tasks: every wrong patch, and at most two right ones per task
        rows, right = [r for r in rows if TASKS.ids()[r["task"].task_id] == "harder" and r["source"] != "human"], defaultdict(list)
        for r in rows:
            if r["good"]:
                right[r["task"].task_id].append(r)
        rows = [r for r in rows if not r["good"]] + [r for some in right.values() for r in some[:2]]
    print(len(rows), "patches;", sum(not r["good"] for r in rows), "bad")
    run(exp, arm, model, effort, "" if prompt == "v1" else prompt, rows, rep=int(argv[6]) if len(argv) > 6 else 1)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main(sys.argv[1:]) if len(sys.argv) > 2 else print(*[(r["key"], r["verdict"], r["source"]) for r in labelled()], sep="\n")

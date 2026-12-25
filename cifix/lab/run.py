"""Run one arm of an experiment over some tasks, and log every run in experiments/log.jsonl.

Results go to data/lab.db, apart from the frozen benchmark's results. A finished task is skipped on resume;
an aborted one is logged and tried again next time.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import threading
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from .. import gitutil
from ..agent import prompts
from ..agent.client import AnthropicModel
from ..agent.context import prepare
from ..agent.loop import Agent
from ..agent.variants import scope_tests
from ..bench.store import BenchStore
from ..config import get_secret, load_config
from ..cost import Ledger
from ..models import TaskResult, TaskSpec
from ..scoring import score
from .gate import Gate, LabSandbox

MST = timezone(timedelta(hours=-7))
PAID_UNTIL = datetime(2026, 12, 25, 17, 0, tzinfo=MST)  # the credits expire
EXPLORE_CAP_USD = 87.0  # $10 for the final test and $3 unspent, under the project's $100
LAB_DB = Path("data/lab.db")
LOG = Path("experiments/log.jsonl")
JUDGMENTS = Path("data/results/judgments.json")
INFLIGHT = Path("experiments/out/inflight")
_LOG_LOCK = threading.Lock()

QUICK = ["ansible__ansible-lint-42267811000", "pallets__click-46977496399", "psf__black-39874673605",
         "psf__black-41262510569", "pypa__virtualenv-38984299931", "pytest-dev__pytest-48980595281",
         "urllib3__urllib3-45642933391", "wntrblm__nox-45708516061"]
HARD = ["pallets__click-46977496399", "psf__black-39874673605", "psf__black-41262510569",
        "ansible__ansible-lint-42267811000"]  # dev tasks where a wrong fix has passed, or a fix has failed
SLOW = ["marimo-team__marimo-37041027272", "marimo-team__marimo-37046612966", "scrapy__scrapy-35613664619",
        "scrapy__scrapy-36352165834", "pylint-dev__pylint", "marimo-team__marimo-37051110586"]


class _Tasks(dict):
    """Dev, trap and harder tasks by id, loaded one at a time: their raw logs are large. Held-out tasks are never loaded."""

    DBS = ("data/cifix.db", "data/traps.db", "data/harder.db")

    def ids(self) -> dict[str, str]:
        out = {}
        for db in self.DBS:
            if Path(db).exists():
                with sqlite3.connect(db) as con:
                    out |= dict(con.execute("SELECT task_id, split FROM tasks WHERE split != 'test'").fetchall())
        return out

    def __missing__(self, task_id: str) -> TaskSpec:
        for db in self.DBS:
            if Path(db).exists():
                with sqlite3.connect(db) as con:
                    row = con.execute("SELECT data FROM tasks WHERE task_id=? AND split != 'test'", (task_id,)).fetchone()
                if row:
                    task = TaskSpec.model_validate_json(row[0])
                    self[task_id] = task
                    return task
        raise KeyError(task_id)


TASKS = _Tasks()


class Arm(BaseModel):
    exp: str
    arm: str
    arch: str = "loop"  # loop | baseline | one of arch.ARCHS
    model: str = "claude-sonnet-5-5"
    effort: str = "medium"
    features: list[str] = Field(default_factory=list)
    helper_model: str | None = None  # planner, picker, reviewer or strong model, by architecture
    helper_effort: str | None = None
    script_model: str | None = None  # feature counter: who writes the script (default: the reviewer)
    over: dict = Field(default_factory=dict)  # other Config settings

    def run_name(self, rep: int) -> str:
        return f"lab-{self.exp}-{self.arm}-r{rep}"


class TimedModel(AnthropicModel):
    """Counts model time, and refuses calls after the credits' deadline or once they ran out."""

    stop_file = Path("experiments/STOP")

    def __init__(self, cfg, key):
        super().__init__(cfg, key)
        self.seconds = 0.0

    def create(self, **kw):
        if datetime.now(MST) >= PAID_UNTIL:
            raise RuntimeError("no paid calls after the deadline")
        if self.stop_file.exists():
            raise RuntimeError(f"paid work is stopped: {self.stop_file.read_text(encoding='utf-8')[:200]}")
        t0 = time.monotonic()
        try:
            return super().create(**kw)
        except Exception as exc:
            if "credit balance" in str(exc).lower():
                self.stop_file.write_text(f"{datetime.now(MST):%F %T} {str(exc)[:300]}", encoding="utf-8")
            raise
        finally:
            self.seconds += time.monotonic() - t0


class CountingSandbox(LabSandbox):
    """Adds up test time as if nothing had been cached and no one had waited for a slot."""

    def __init__(self, cfg, gate, cache):
        super().__init__(cfg, gate, cache)
        self.seconds, self.runs = 0.0, 0

    def run_tests(self, *a, **kw):
        run = super().run_tests(*a, **kw)
        self.seconds += run.duration_s
        self.runs += 1
        return run


def patch_key(task_id: str, diff: str) -> str:
    return f"{task_id}|{hashlib.sha256(diff.encode()).hexdigest()[:12]}"


def judgments() -> dict:
    return json.loads(JUDGMENTS.read_text(encoding="utf-8")) if JUDGMENTS.exists() else {}


# Tasks whose maintainers corrected the test, not the code: declining is the right answer. In ansible-lint the test sits inside a source file.
# pytest-42685183091 isn't listed: its code change could as well be undone, which is what the agents do.
TEST_AT_FAULT = {"ansible__ansible-lint-42267811000", "agronholm__anyio-49549179830", "psf__black-41728061931",
                 "tox-dev__tox-45353684136", "tox-dev__tox-48365618477"}


def is_correct(task_id: str, result: TaskResult, judged: dict) -> bool | None:
    """My verdict on the patch the run proposes. None = not judged yet; False when nothing was proposed."""
    if result.final_patch is None:
        return result.status == "declined" and task_id in TEST_AT_FAULT
    row = judged.get(patch_key(task_id, result.final_patch.diff))
    return None if row is None else row["verdict"] in ("correct", "minor_flaw")


def tool_counts(transcript: Path) -> dict[str, int]:
    if not transcript.exists():
        return {}
    messages = json.loads(transcript.read_text(encoding="utf-8"))["messages"]
    return dict(Counter(b["name"] for m in messages if isinstance(m["content"], list) for b in m["content"]
                        if b.get("type") == "tool_use"))


def prompt_id() -> str:
    """Hash of all prompt files, so a changed prompt shows in the log."""
    text = "".join(p.name + p.read_text(encoding="utf-8") for p in sorted(Path(prompts.__file__).parent.glob("*.md")))
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def append(row: dict, log: Path = LOG) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with _LOG_LOCK, log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, default=str) + "\n")


def row_for(arm: Arm, rep: int, task: TaskSpec, result: TaskResult | None, **more) -> dict:
    base = {"exp": arm.exp, "arm": arm.arm, "rep": rep, "run": arm.run_name(rep), "time": f"{datetime.now(MST):%F %T}",
            "task": task.task_id, "split": task.split, "settings": arm.model_dump(exclude={"exp", "arm"}),
            "model": arm.model, "effort": arm.effort, "prompt_version": prompts.PROMPT_VERSION, "prompts": prompt_id()}
    if result:
        u = result.usage
        tests = [t for a in result.attempts for t in (a.targeted, a.full) if t]
        base |= {
            "ended": result.status, "passed": result.fixed, "correct": is_correct(task.task_id, result, judgments()),
            "patch": patch_key(task.task_id, result.final_patch.diff).split("|")[1] if result.final_patch else None,
            "attempts": len(result.attempts), "reasons": [a.reason[:200] for a in result.attempts],
            "file_hit": result.diagnosis_file_hit, "cost_usd": round(u.cost_usd, 5),
            "tokens": {"input": u.input_tokens, "output": u.output_tokens, "cache_write": u.cache_creation_input_tokens,
                       "cache_read": u.cache_read_input_tokens}, "calls": u.calls, "served": u.served_models,
            "verify_test_seconds": round(sum(t.duration_s for t in tests), 1), "error": result.error,
        }
    return base | more


def log_interrupted() -> None:
    """Runs that were under way when the process was killed get their line in the log too."""
    for marker in INFLIGHT.glob("*.json") if INFLIGHT.exists() else []:
        append(json.loads(marker.read_text(encoding="utf-8")) | {"ended": "aborted", "error": "the lab process was stopped"})
        marker.unlink()


def _cfg(arm: Arm, model: str, effort: str):
    return load_config(model=model, effort=effort, features=arm.features, spend_cap_usd=EXPLORE_CAP_USD, **arm.over)


def run_task(arm: Arm, rep: int, task: TaskSpec, gate: Gate, key: str, store: BenchStore, log=print) -> None:
    from .arch import ARCHS

    name = arm.run_name(rep)
    cfg = _cfg(arm, arm.model, arm.effort)
    sandbox = CountingSandbox(cfg.sandbox, gate, cfg.work_dir / "lab-tests")
    model = TimedModel(cfg, key)
    helper = TimedModel(_cfg(arm, arm.helper_model or arm.model, arm.helper_effort or arm.effort), key)
    ledger = Ledger(cfg.spend_db, cfg.spend_cap_usd)
    spent, t0 = ledger.total(), time.monotonic()
    INFLIGHT.mkdir(parents=True, exist_ok=True)
    marker = INFLIGHT / f"{name}--{task.task_id}.json"
    marker.write_text(json.dumps(row_for(arm, rep, task, None, spend_before=spent)), encoding="utf-8")
    transcripts = cfg.work_dir / "runs" / name / task.task_id
    try:
        ctx = prepare(task, cfg.data_dir / "bench" / "trees" / f"{task.task_id}.tar.gz", sandbox, cfg, run=name)
        if ctx.baseline_full.infra_error:
            raise RuntimeError(f"baseline run failed: {ctx.baseline_full.infra_error[:300]}")
        sandbox.seconds, sandbox.runs = 0.0, 0  # the baseline run is not part of the fix
        if "scoped" in arm.features:
            ctx.scope = scope_tests  # the one-attempt baseline has no features of its own
        agent = Agent(cfg, model, ledger, sandbox, helper)
        if arm.script_model:
            agent.scripter = scripter = TimedModel(_cfg(arm, arm.script_model, "medium"), key)
        result = (agent.run(ctx) if arm.arch == "loop" else agent.run_baseline(ctx) if arm.arch == "baseline"
                  else ARCHS[arm.arch](agent, ctx, helper))
        if result.status == "budget_exhausted" and "spend cap" in (result.error or ""):
            raise RuntimeError(result.error)
    except Exception as exc:  # noqa: BLE001 - logged, and the task stays open
        append(row_for(arm, rep, task, None, ended="aborted", error=f"{type(exc).__name__}: {str(exc)[:600]}",
                       cost_seen_usd=round(ledger.total() - spent, 5), wall_seconds=round(time.monotonic() - t0, 1),
                       transcript=str(transcripts)))
        log(f"{name} {task.task_id}: ABORTED {type(exc).__name__}: {str(exc)[:300]}")
        if not isinstance(exc, RuntimeError):
            log(traceback.format_exc()[-1500:])
        marker.unlink(missing_ok=True)
        return
    result = score(result, task)
    store.save_result(name, result)
    files = sorted(transcripts.glob("transcript-*.json"))
    tools = sum((Counter(tool_counts(f)) for f in files), Counter())
    model_s = model.seconds + helper.seconds
    append(row_for(arm, rep, task, result, tools=dict(tools), model_seconds=round(model_s, 1),
                   test_seconds=round(sandbox.seconds, 1), test_runs=sandbox.runs,
                   seconds=round(model_s + sandbox.seconds, 1), wall_seconds=round(time.monotonic() - t0, 1),
                   transcript=[f.as_posix() for f in files]))
    marker.unlink(missing_ok=True)
    for tree in ("workspace", "attempts"):
        gitutil.remove_tree(transcripts / tree)
    log(f"{datetime.now(MST):%H:%M} {name} {task.task_id}: {result.status} attempts={len(result.attempts)} "
        f"${result.usage.cost_usd:.3f} model {model_s:.0f}s tests {sandbox.seconds:.0f}s")


_ACTIVE: set[tuple[str, str]] = set()  # (run, task) at work in this process: two jobs may name the same arm


def _once(arm: Arm, rep: int, task: TaskSpec, *rest) -> None:
    key = (arm.run_name(rep), task.task_id)
    with _LOG_LOCK:
        if key in _ACTIVE:
            return
        _ACTIVE.add(key)
    try:
        run_task(arm, rep, task, *rest)
    finally:
        _ACTIVE.discard(key)


def run_arm(arm: Arm, task_ids: list[str], reps: list[int], threads: int = 3, log=print) -> None:
    unknown = [t for t in task_ids if t not in TASKS.ids()]
    if unknown:
        raise ValueError(f"unknown (or held-out) tasks {unknown}")
    key = get_secret("ANTHROPIC_API_KEY")
    store = BenchStore(LAB_DB)
    gate = Gate(Path(".cifix/lab-gate"), log)
    todo = [(rep, t) for rep in reps for t in task_ids
            if t not in {r.task_id for r in store.results(arm.run_name(rep))}]
    log(f"{arm.exp}/{arm.arm}: {len(todo)} runs to do of {len(reps) * len(task_ids)}")
    with ThreadPoolExecutor(threads) as pool:
        for f in [pool.submit(_once, arm, rep, TASKS[task], gate, key, store, log) for rep, task in todo]:
            f.result()


def sync_correct(log: Path = LOG) -> None:
    """Fill in the `correct` column from the judgments file (verdicts come after the runs)."""
    judged, store = judgments(), BenchStore(LAB_DB)
    results: dict[str, dict[str, TaskResult]] = {}
    with _LOG_LOCK:  # call this in the lab process only: it rewrites the file that the runs append to
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if row["ended"] in ("aborted", "reviewed", "checked", "full_check") or row.get("prior") or "run" not in row:
                continue
            if row["run"] not in results:
                results[row["run"]] = {r.task_id: r for r in store.results(row["run"])}
            if row["task"] in results[row["run"]]:
                row["correct"] = is_correct(row["task"], results[row["run"]][row["task"]], judged)
        log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def main(argv: list[str]) -> None:
    """Arms are JSON files or strings: {"arm": {...}, "tasks": "quick" or [...], "reps": [1], "threads": 3}."""
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    sets = {"quick": QUICK, "hard": HARD}
    for text in argv:
        spec = json.loads(Path(text).read_text(encoding="utf-8") if text.endswith(".json") else text)
        for one in spec if isinstance(spec, list) else [spec]:
            tasks = sets.get(one["tasks"], one["tasks"]) if isinstance(one["tasks"], str) else one["tasks"]
            run_arm(Arm(**one["arm"]), tasks, one.get("reps", [1]), one.get("threads", 3))


if __name__ == "__main__":
    main(sys.argv[1:])

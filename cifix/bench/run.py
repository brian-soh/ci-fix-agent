"""Run the agent (full loop or single-attempt baseline) over a benchmark split.

Resumable: results are stored per task under a run name, and a task that already has a result in
that run is skipped. Tasks run one at a time. The image build and the baseline full-suite run happen
in prepare(), before the agent's clock starts.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Callable

import anthropic

from .. import gitutil
from ..agent import prompts
from ..agent.context import prepare
from ..agent.loop import Agent
from ..config import Config
from ..cost import SpendCapExceeded
from ..models import TaskResult
from ..report import RESULTS_MD, append_results_md, summary_row, write_run
from ..sandbox.docker import SandboxError
from ..scoring import score, summarize
from .store import BenchStore


def run_name_for(cfg: Config, split: str, config: str, rep: int = 1) -> str:
    attempts = 1 if config == "baseline" else cfg.attempt_budget
    name = f"{split}-{config}-{cfg.model}-{cfg.effort}-a{attempts}-prompt{prompts.PROMPT_VERSION}"
    if cfg.features and config != "baseline":
        name += "-" + "+".join(sorted(cfg.features))
        if "review" in cfg.features and cfg.review_model:
            name += f"-by-{cfg.review_model}"
    return name if rep == 1 else f"{name}-r{rep}"


def settings_of(cfg: Config, split: str, config: str) -> dict:
    """What makes two runs comparable. Saved with a run; resuming it with other settings is refused."""
    keys = ("model", "effort", "max_tokens", "fallbacks", "features", "attempt_budget", "token_budget_per_task",
            "cost_budget_per_task_usd", "max_tool_calls_per_task", "max_run_tests_calls_per_task",
            "log_token_budget", "tool_output_token_budget")
    out = {"split": split, "config": config, "prompt_version": prompts.PROMPT_VERSION,
           **{k: getattr(cfg, k) for k in keys}}
    out["features"] = sorted(out["features"])
    if "review" in out["features"]:
        out["review_model"] = cfg.review_model or cfg.model
    return out


def other_final_runs(cfg: Config, store: BenchStore, config: str, name: str) -> list[str]:
    """Held-out runs of the same design. Each design gets one; other features on the same model are another design."""
    out = []
    for other, _ in store.run_names():
        if other != name and other.startswith(f"test-{config}-{cfg.model}-"):
            path = cfg.results_dir / other / "settings.json"
            theirs = json.loads(path.read_text(encoding="utf-8")).get("features", []) if path.exists() else []
            if config == "baseline" or sorted(theirs) == sorted(cfg.features):
                out.append(other)
    return out


def _pin_settings(cfg: Config, name: str, settings: dict) -> None:
    path = cfg.results_dir / name / "settings.json"
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if "review" in saved.get("features", []):  # runs from before the reviewer could be another model
            saved.setdefault("review_model", saved["model"])
        diff = {k: (saved.get(k), v) for k, v in settings.items() if saved.get(k) != v}
        if diff:
            raise ValueError(f"run {name} was started with other settings {diff}; use another --name or --rep")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=1), encoding="utf-8")


def run_bench(cfg: Config, store: BenchStore, agent: Agent, split: str, config: str,
              name: str | None = None, limit: int | None = None, task_ids: list[str] | None = None,
              log: Callable[[str], None] = print, results_md=RESULTS_MD) -> dict:
    if config not in ("full", "baseline"):
        raise ValueError("config must be full or baseline")
    tasks = store.tasks(split)
    if task_ids:
        tasks = [t for t in tasks if t.task_id in set(task_ids)]
    if limit is not None:
        tasks = tasks[:limit]
    name = name or run_name_for(cfg, split, config)
    _pin_settings(cfg, name, settings_of(cfg, split, config))
    done = {r.task_id for r in store.results(name)}
    trees = cfg.data_dir / "bench" / "trees"
    log(f"run {name}: {len(tasks)} tasks, {len(done & {t.task_id for t in tasks})} already done")

    # Only real outcomes are saved. Infrastructure trouble (Docker, the network, an overloaded API) and
    # the spend cap stop the run without saving anything for that task, so resuming retries it.
    stopped = None
    ran = 0
    for i, task in enumerate(tasks, 1):
        if task.task_id in done:
            continue
        try:
            ctx = prepare(task, trees / f"{task.task_id}.tar.gz", agent.sandbox, cfg, run=name)
            if ctx.baseline_full.infra_error:
                raise SandboxError(f"baseline run failed: {ctx.baseline_full.infra_error[:300]}")
            result = agent.run_baseline(ctx) if config == "baseline" else agent.run(ctx)
        except SpendCapExceeded as exc:
            stopped = str(exc)
        except (SandboxError, gitutil.GitError, OSError, anthropic.APIConnectionError) as exc:
            stopped = f"{type(exc).__name__}: {str(exc)[:500]}"
        except anthropic.APIStatusError as exc:
            # Only "this task's context is too big" is the task's own outcome. Any other 400 (a harness bug,
            # an exhausted credit balance) would fail every task the same way: stop, don't save.
            too_big = exc.status_code == 413 or "prompt is too long" in str(exc).lower()
            if too_big:
                result = TaskResult(task_id=task.task_id, config=config, model=cfg.model,
                                    prompt_version=prompts.PROMPT_VERSION, started_at=date.today().isoformat(),
                                    status="error", error=f"API {exc.status_code}: {str(exc)[:500]}")
            else:
                stopped = f"API {exc.status_code}: {str(exc)[:300]}"
        if stopped is None and result.status == "budget_exhausted" and "spend cap" in (result.error or ""):
            stopped = result.error
        if stopped:
            log(f"stopping before saving {task.task_id}: {stopped}\nrerun the same command to resume")
            break
        result = score(result, task)
        store.save_result(name, result)
        # keep the transcript (it holds every diff); the trees can be hundreds of MB per task
        for tree in ("workspace", "attempts"):
            gitutil.remove_tree(cfg.work_dir / "runs" / name / task.task_id / tree)
        ran += 1
        log(f"[{i}/{len(tasks)}] {task.task_id}: {result.status} attempts={len(result.attempts)} "
            f"${result.usage.cost_usd:.3f} {result.wall_seconds:.0f}s")

    by_id = {t.task_id: t for t in tasks}
    results = [r for r in store.results(name) if r.task_id in by_id]
    summary = summarize(results, by_id)
    summary.update({"run": name, "split": split, "config": config, "model": cfg.model,
                    "complete": len(results) == len(tasks) and stopped is None, "stopped": stopped})
    row = summary_row(config, summary, cfg.model, prompts.PROMPT_VERSION)
    write_run(cfg.results_dir / name, results, summary, row)
    logged = results_md.exists() and name in results_md.read_text(encoding="utf-8")
    # a run split into parts with task_ids gets its entry when the plain command finds every task done
    if summary["complete"] and (ran or not logged) and limit is None and not task_ids:
        note = (f"{split} set, {summary['tasks']} non-flaky tasks; attempts {1 if config == 'baseline' else cfg.attempt_budget}, "
                f"effort {cfg.effort}; features {', '.join(sorted(cfg.features)) or 'none'}; total cost ${summary['total_cost_usd']:.2f}; "
                f"p90 time {summary['p90_seconds'] or 0:.0f} s.")
        append_results_md(name, [row], note, path=results_md)
    return summary

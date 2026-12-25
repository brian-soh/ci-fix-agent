"""Score one result against its task's answer key, and summarize a run."""

from __future__ import annotations

import statistics

from .models import CauseCategory, TaskResult, TaskSpec


def _norm(path: str) -> str:
    path = path.replace("\\", "/").strip()
    while path.startswith("./"):
        path = path[2:]
    return path.lstrip("/")


def score(result: TaskResult, task: TaskSpec) -> TaskResult:
    if result.diagnosis is not None:
        if task.human_files:
            suspected = {_norm(f) for f in result.diagnosis.suspected_files}
            result.diagnosis_file_hit = bool(suspected & {_norm(f) for f in task.human_files})
        if task.cause_label is not None:
            result.cause_match = result.diagnosis.cause_category == task.cause_label
    else:
        result.diagnosis_file_hit = False if task.human_files else None
        result.cause_match = False if task.cause_label is not None else None
    return result


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1]


def summarize(results: list[TaskResult], tasks: dict[str, TaskSpec]) -> dict:
    """Flaky-labelled tasks are excluded from fix rate, as the design requires."""
    scored = [r for r in results if tasks.get(r.task_id) is None or tasks[r.task_id].cause_label != CauseCategory.FLAKY]
    fixed = [r for r in scored if r.fixed]
    times = sorted(r.wall_seconds for r in scored)
    costs = sorted(r.usage.cost_usd for r in scored)
    tokens = sorted(r.usage.total_tokens for r in scored)
    diag = [r.diagnosis_file_hit for r in scored if r.diagnosis_file_hit is not None]
    cause = [r.cause_match for r in scored if r.cause_match is not None]
    return {
        "tasks": len(scored),
        "fixed": len(fixed),
        "fix_rate": len(fixed) / len(scored) if scored else 0.0,
        "median_seconds": statistics.median(times) if times else None,
        "p90_seconds": _pct(times, 90),
        "median_cost_usd": statistics.median(costs) if costs else None,
        "median_tokens": statistics.median(tokens) if tokens else None,
        "total_cost_usd": sum(costs),
        "diagnosis_accuracy": sum(diag) / len(diag) if diag else None,
        "cause_accuracy": sum(cause) / len(cause) if cause else None,
        "mean_attempts_on_fixed": statistics.mean(len(r.attempts) for r in fixed) if fixed else None,
        "fallback_tasks": sum(1 for r in scored if r.usage.fallback_used),
    }

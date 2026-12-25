"""Per-task JSON, a summary table (Markdown + CSV) per run, and the RESULTS.md log."""

from __future__ import annotations

import csv
import io
import json
from datetime import date
from pathlib import Path

from .config import PROJECT_ROOT
from .models import TaskResult

RESULTS_MD = PROJECT_ROOT / "RESULTS.md"
COLUMNS = ["config", "fix rate", "median time", "median cost", "diagnosis acc.", "cause acc.", "model", "prompt", "date"]


def _fmt_rate(fixed: int, n: int) -> str:
    return f"fixed {fixed} of {n}" if n else "-"


def _fmt_s(v) -> str:
    return "-" if v is None else (f"{v / 60:.1f} min" if v >= 120 else f"{v:.0f} s")


def _fmt_usd(v) -> str:
    return "-" if v is None else f"${v:.3f}"


def _fmt_pct(v) -> str:
    return "-" if v is None else f"{v:.0%}"


def summary_row(config: str, summary: dict, model: str, prompt_version: str, day: str | None = None) -> dict:
    return {
        "config": config,
        "fix rate": _fmt_rate(summary["fixed"], summary["tasks"]),
        "median time": _fmt_s(summary["median_seconds"]),
        "median cost": _fmt_usd(summary["median_cost_usd"]),
        "diagnosis acc.": _fmt_pct(summary["diagnosis_accuracy"]),
        "cause acc.": _fmt_pct(summary["cause_accuracy"]),
        "model": model,
        "prompt": prompt_version,
        "date": day or date.today().isoformat(),
    }


def markdown_table(rows: list[dict]) -> str:
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(str(r[c]) for c in COLUMNS) + " |" for r in rows]
    return "\n".join(lines)


def write_run(run_dir: Path, results: list[TaskResult], summary: dict, row: dict) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    tasks_dir = run_dir / "tasks"
    tasks_dir.mkdir(exist_ok=True)
    for r in results:
        (tasks_dir / f"{r.task_id}.json").write_text(r.model_dump_json(indent=1), encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (run_dir / "summary.md").write_text(markdown_table([row]) + "\n", encoding="utf-8")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["task_id", "config", "status", "fixed", "attempts", "seconds", "cost_usd", "tokens",
                     "diagnosis_file_hit", "cause_match", "fallback_used"])
    for r in results:
        writer.writerow([r.task_id, r.config, r.status, r.fixed, len(r.attempts), r.wall_seconds,
                         round(r.usage.cost_usd, 5), r.usage.total_tokens, r.diagnosis_file_hit,
                         r.cause_match, r.usage.fallback_used])
    (run_dir / "tasks.csv").write_text(buf.getvalue(), encoding="utf-8")


def append_results_md(title: str, rows: list[dict], note: str = "", path: Path = RESULTS_MD) -> None:
    head = "# Results\n\nOne entry per benchmark run. Dev-set runs are for building; test-set runs are reported.\n"
    text = path.read_text(encoding="utf-8") if path.exists() else head
    entry = f"\n## {title}\n\n{markdown_table(rows)}\n"
    if note:
        entry += f"\n{note}\n"
    path.write_text(text + entry, encoding="utf-8")

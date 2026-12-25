"""E07: who can write the commit message, and who notices an untrue claim in one? No container needed.

write: each model describes the same human fixes, first try only, no feedback. Checked by the harness's rules; I read the claims.
check: each model gets descriptions I know to be true, and the same ones with one planted untrue claim.
"""

from __future__ import annotations

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from ..agent import issue, prompts, review
from ..agent.client import account
from ..config import get_secret, load_config
from ..cost import Ledger
from ..models import Usage
from ..standards import check_message
from .reviews import _light_tree
from .run import EXPLORE_CAP_USD, LOG, MST, TASKS, TimedModel, append

CASES = Path("experiments/claims.json")  # [{"task", "text", "true": bool, "planted": what is untrue}]


def context(task_id: str) -> str:
    task = TASKS[task_id]
    root = Path(".cifix/lab-reviews")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True) as d:
        work = Path(d) / "workspace"
        row = {"task": task, "diff": task.human_diff, "exact": True}
        _light_tree(row, work)
        files, _ = review.patched_view(task, work, task.human_diff, True)
    about = task.meta.get("issue") or {}
    report = f"{about['title']}\n\n{about['body']}" if about else task.raw_log[-6000:]
    return issue.change_context(report[:12000], task.human_diff, files)


def main(job: dict) -> None:
    """{"exp", "what": "write"|"check", "models": [...], "effort", "tasks": [...]}"""
    key, exp = get_secret("ANTHROPIC_API_KEY"), job["exp"]
    cases = [{"task": t} for t in job["tasks"]] if job["what"] == "write" else json.loads(CASES.read_text(encoding="utf-8"))
    contexts = {t: context(t) for t in {c["task"] for c in cases}}
    done = {(r["arm"], r["case"], r["rep"]) for r in map(json.loads, LOG.read_text(encoding="utf-8").splitlines()) if r.get("exp") == exp and "case" in r}

    def one(model: str, n: int, case: dict, rep: int) -> None:
        arm = f"{job['what']}-{model.removeprefix('claude-')}-{job.get('effort', 'medium')}"
        name = f"{case['task']}#{n}"
        if (arm, name, rep) in done:
            return
        cfg = load_config(model=model, effort=job.get("effort", "medium"), spend_cap_usd=EXPLORE_CAP_USD)
        client, usage = TimedModel(cfg, key), Usage()
        if job["what"] == "write":
            system, schema, content = prompts.load("system_describe"), issue._DESCRIPTION, contexts[case["task"]] + "\n\nWrite the description."
        else:
            system, schema = prompts.load("system_check_claims"), issue._FACTS
            content = contexts[case["task"]] + "\n\n" + issue.untrusted("description", case["text"])
        response = client.create(system=system, output_schema=schema, messages=[{"role": "user", "content": content}])
        account(response, usage, Ledger(cfg.spend_db, cfg.spend_cap_usd), model, f"prose-{job['what']}:{case['task']}")
        text = next((b.text for b in response.content if b.type == "text"), "")
        row = {"exp": exp, "arm": arm, "rep": rep, "time": f"{datetime.now(MST):%F %T}", "task": case["task"], "case": name, "model": model,
               "effort": cfg.effort, "settings": {"arch": f"prose-{job['what']}"}, "ended": "checked", "cost_usd": round(usage.cost_usd, 5),
               "seconds": round(client.seconds, 1)}
        try:
            data = json.loads(text)
        except ValueError:
            append(row | {"ended": "aborted", "error": f"no usable answer ({response.stop_reason})"})
            return
        if job["what"] == "write":
            message = issue.commit_message(data["first_line"], [data["problem"], data["solution"], data["limitations"]])
            row |= {"message": message, "rule_problems": check_message(message)}
        else:
            row |= {"case_true": case["true"], "planted": case.get("planted"), "said_true": data["all_true"], "evidence": data["evidence"],
                    "right": data["all_true"] == case["true"]}
        append(row)

    with ThreadPoolExecutor(4) as pool:
        for f in [pool.submit(one, m, n, c, r) for r in job.get("reps", [1]) for m in job["models"] for n, c in enumerate(cases)]:
            f.result()
    print(f"prose {job['what']} done")

"""E05: turn a reviewer's objection into a script, run it before and after the patch, and let the result decide.

regression: holds on the last green commit and on the failing one, and fails on the patched code, so the patch broke it. unfixed: fails
on the failing commit and on the patched code. intent: held only between the breaking change and the patch, so the patch takes back what
that change did, which is a question for a person.
refuted: holds on the patched code. The human fix is run too, only for the analysis.
"""

from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from ..agent.counter import classify, write_script
from ..config import get_secret, load_config
from ..cost import Ledger
from ..models import Usage
from . import probe
from .gate import Gate, LabSandbox
from .reviews import _light_tree, labelled
from .run import EXPLORE_CAP_USD, LOG, MST, TimedModel, append

GREEN = "last green commit"  # instead of a diff: the files as they were at the last green commit
RUN_ALL = r'''
import json, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
out = {}
for i, code in enumerate(json.loads(%r)):
    path = os.path.join(here, f"case_{i}.py")
    open(path, "w").write(code)
    env = {**os.environ, "PYTHONPATH": os.getcwd()}
    try:
        p = subprocess.run([sys.executable, "-B", path], capture_output=True, text=True, timeout=90, env=env)
        tail = (p.stdout[-600:] + "\n" + p.stderr[-600:]).strip()
        own = "AssertionError" in p.stderr and f"case_{i}.py" in p.stderr.rsplit('File "', 1)[-1].split("\\n", 1)[0]
        out[str(i)] = ["holds" if p.returncode == 0 else "fails" if own else "broken", tail]
    except subprocess.TimeoutExpired:
        out[str(i)] = ["broken", "timed out"]
print("@@PROBE@@" + json.dumps(out))
'''


def main(argv: list[str]) -> None:
    """exp arm model effort source-exp source-arm [arm whose stored scripts to run again]"""
    exp, arm, model, effort, from_exp, from_arm, *again = argv
    cfg = load_config(model=model, effort=effort, spend_cap_usd=EXPLORE_CAP_USD)
    key, ledger = get_secret("ANTHROPIC_API_KEY"), Ledger(cfg.spend_db, cfg.spend_cap_usd)
    sandbox = LabSandbox(cfg.sandbox, Gate(Path(".cifix/lab-gate")), cfg.work_dir / "lab-tests")
    log = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines()]
    done = {r["patch_key"] for r in log if r.get("exp") == exp and r.get("arm") == arm and r["ended"] == "checked"}
    objections = {r["patch_key"]: r for r in log if r.get("exp") == from_exp and r.get("arm") == from_arm
                  and r["ended"] == "reviewed" and not r["accepted"] and r["patch_key"] not in done}
    rows = [r for r in labelled() if r["key"] in objections]
    root = Path(".cifix/lab-reviews")
    root.mkdir(parents=True, exist_ok=True)

    stored = {r["patch_key"]: r["script"] for r in log if again and r.get("exp") == exp and r.get("arm") == again[0] and r["ended"] == "checked"}

    def write(row: dict) -> tuple[dict, dict, Usage, float]:
        usage, client = Usage(), TimedModel(cfg, key)
        if row["key"] in stored:
            return row, {"testable": bool(stored[row["key"]]), "script": stored[row["key"]]}, usage, 0.0
        with tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True) as own:
            work = Path(own) / "workspace"
            _light_tree(row, work)
            objection = objections[row["key"]]
            answer = write_script(cfg, client, ledger, usage, row["task"], work, row["diff"], row["exact"], f"{objection['defect']}: {objection['evidence']}")
        return row, answer, usage, client.seconds

    with ThreadPoolExecutor(5) as pool:
        written = list(pool.map(write, rows))
    by_task: dict[str, list] = {}
    for item in written:
        by_task.setdefault(item[0]["task"].task_id, []).append(item)
    for items in by_task.values():
        scripts = [i[1]["script"] for i in items]
        task = items[0][0]["task"]
        got = probe.probe(task, {i[0]["key"]: i[0]["diff"] for i in items} | {"green": GREEN}, sandbox, RUN_ALL % json.dumps(scripts))
        for n, (row, answer, usage, seconds) in enumerate(items):
            state = {k: got[v].get(str(n), ["broken", str(got[v])[:600]]) for k, v in
                     (("green", "green"), ("before", "unpatched"), ("after", row["key"]), ("human", "human"))}
            verdict = classify(state["green"][0], state["before"][0], state["after"][0]) if answer["testable"] else "not_testable"
            append({"exp": exp, "arm": arm, "rep": 1, "time": f"{datetime.now(MST):%F %T}", "task": row["task"].task_id, "model": model,
                    "effort": effort, "settings": {"arch": "counterexample", "from": [from_exp, from_arm]}, "patch_key": row["key"],
                    "good": row["good"], "label": row["verdict"], "ended": "checked", "verdict": verdict, "script": answer["script"],
                    "runs": state, "cost_usd": round(usage.cost_usd, 5), "seconds": round(seconds, 1)})
            print(f"{exp} {arm} {row['key']} {'good' if row['good'] else 'BAD'} ({row['verdict']}): {verdict}; human fix: {state['human'][0]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main(sys.argv[1:])

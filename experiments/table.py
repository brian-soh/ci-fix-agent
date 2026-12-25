"""Arms side by side from the log. usage: table.py [exp or arm part ...]   P=passed, C=correct, ?=passed but not judged, .=not fixed, D=declined rightly, d=declined a real bug, a=aborted"""
import json
import sys
from collections import defaultdict
from pathlib import Path
rows = [json.loads(l) for l in Path("experiments/log.jsonl").read_text(encoding="utf-8").splitlines()]
rows = [r for r in rows if r["ended"] not in ("reviewed", "checked", "full_check") and "passed" in r or r["ended"] == "aborted"]
if len(sys.argv) > 1:
    rows = [r for r in rows if any(a in (r.get("exp", ""), r.get("arm", "")) or a in r.get("arm", "") for a in sys.argv[1:])]
tasks = sorted({r["task"] for r in rows})
short = {t: t.split("__")[1][:9] + t[-3:] for t in tasks}
print(f"{'':38}" + " ".join(f"{short[t]:>12}" for t in tasks))
arms = defaultdict(dict)
for r in rows:
    if r["ended"] == "aborted" and r["task"] in arms[(r["exp"], r["arm"], r["rep"])]:
        continue
    arms[(r["exp"], r["arm"], r["rep"])][r["task"]] = r
for (exp, arm, rep), got in arms.items():
    def cell(r):
        if r is None: return "-"
        if r["ended"] == "aborted": return "a"
        mark = "D" if r["ended"] == "declined" and r["correct"] else "d" if r["ended"] == "declined" else "." if not r["passed"] else "C" if r["correct"] else "P" if r["correct"] is False else "?"
        return f"{mark}{r.get('attempts', '')} {100 * r['cost_usd']:.1f}c"
    real = [r for r in got.values() if r["ended"] != "aborted"]
    print(f"{exp} {arm[:28]} r{rep}".ljust(38) + " ".join(f"{cell(got.get(t)):>12}" for t in tasks)
          + f" | {sum(bool(r['passed']) for r in real)}P {sum(r['correct'] is True for r in real)}C of {len(real)}"
          + f" ${sum(r['cost_usd'] for r in real):.3f} test {sum(r.get('test_seconds') or 0 for r in real) / 60:.0f}m model {sum(r.get('model_seconds') or 0 for r in real) / 60:.0f}m")

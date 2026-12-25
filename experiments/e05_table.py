"""E05 from the log: my verdict on each patch, and what the script showed. Reclassifies old rows, which counted the project's own AssertionError."""
import json
import sys
from collections import Counter
from pathlib import Path
from cifix.agent.counter import classify
J = json.loads(Path("data/results/judgments.json").read_text(encoding="utf-8"))
rows = [json.loads(l) for l in Path("experiments/log.jsonl").read_text(encoding="utf-8").splitlines()]
def state(run, script_name="case_"):
    if run is None: return None
    s, tail = run
    if s == "fails" and 'File "' in tail and script_name not in tail.rsplit('File "', 1)[-1].split("\n", 1)[0]: return "broken"
    return s
groups = {}
for r in rows:
    if r.get("exp") != "E05" or r["ended"] != "checked" or (sys.argv[1:] and r["arm"] not in sys.argv[1:]): continue
    runs = r.get("runs") or {}
    s = {k: state(v) for k, v in runs.items()}
    v = r["verdict"] if not runs or r["verdict"] == "not_testable" else classify(s.get("green") or s["before"], s["before"], s["after"])
    mine = J.get(r["patch_key"], {}).get("verdict") or {"human": "human fix"}.get(r.get("label"), r.get("label"))
    groups.setdefault(r["arm"], []).append((mine, v, s.get("human"), r["patch_key"]))
for arm, got in groups.items():
    print("==", arm, len(got))
    for g in sorted(got): print("  %-10s %-12s human:%-7s %s" % (g[0], g[1], g[2], g[3]))
    for label, test in (("bad", lambda m: m in ("wrong", "differs")), ("minor flaw", lambda m: m == "minor_flaw"), ("correct or human", lambda m: m in ("correct", "human fix"))):
        print("  ", label, dict(Counter(v for m, v, *_ in got if test(m))))

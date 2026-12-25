"""E12b, for free: what 'weak first, strong only if it isn't green' would have fixed and cost, from arms already run on the same tasks.
usage: cascade.py <weak exp/arm> <strong exp/arm> [...more strong]. Averages over the repeats of each arm; harness-aborted runs don't count."""
import json
import sys
from collections import defaultdict
from pathlib import Path
rows = [json.loads(l) for l in Path("experiments/log.jsonl").read_text(encoding="utf-8").splitlines()]
got = defaultdict(lambda: defaultdict(list))
for r in rows:
    if "passed" in r and r["ended"] not in ("aborted", "reviewed", "checked", "full_check"):
        got[f"{r['exp']}/{r['arm']}"][r["task"]].append(r)
names = sys.argv[1:]
tasks = sorted(set.intersection(*(set(got[n]) for n in names)))
mean = lambda xs: sum(xs) / len(xs)
def alone(n, t): return mean([bool(r["passed"]) for r in got[n][t]]), mean([r["correct"] is True for r in got[n][t]]), mean([r["cost_usd"] for r in got[n][t]])
print(len(tasks), "tasks in common; unjudged green patches count as not correct:",
      sum(r["passed"] and r["correct"] is None for n in names for t in tasks for r in got[n][t]))
for n in names:
    s = [alone(n, t) for t in tasks]; print(f"{n:34} passed {sum(x[0] for x in s):.1f}  correct {sum(x[1] for x in s):.1f}  ${sum(x[2] for x in s):.3f}")
for strong in names[1:]:
    p = c = usd = 0.0
    for t in tasks:
        sp, sc, su = alone(strong, t)
        for r in got[names[0]][t]:
            w = 1 / len(got[names[0]][t])
            p += w * (1 if r["passed"] else sp); c += w * ((r["correct"] is True) if r["passed"] else sc); usd += w * (r["cost_usd"] + (0 if r["passed"] else su))
    print(f"{names[0].split('/')[1]} then {strong.split('/')[1]:16} passed {p:.1f}  correct {c:.1f}  ${usd:.3f}")

"""E01, part 1 (no cost, no containers): on every stored attempt that had a full-suite run, would the `scoped`
selection have caught the same regressions, and what share of the suite would it have run?"""
import json, tarfile, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from cifix.agent.variants import scope_tests
from cifix.bench.store import BenchStore

root = Path(sys.argv[1])
jobs = []
for db in ("data/cifix.db", "data/traps.db"):
    st = BenchStore(Path(db))
    tasks = {t.task_id: t for t in st.tasks()}
    for name, _ in st.run_names():
        for r in st.results(name):
            t = tasks.get(r.task_id)
            if t is None or t.split == "test":
                continue
            for a in r.attempts:
                if a.full and not a.full.infra_error:
                    jobs.append((name, t, a))
def tree(task):
    d = root / task.task_id
    if not d.exists():
        d.mkdir(parents=True)
        with tarfile.open(f"data/bench/trees/{task.task_id}.tar.gz") as tf:
            tf.extractall(d, members=[m for m in tf if m.isfile() and m.name.endswith(".py")], filter="data")
    return d
uniq = {t.task_id: t for _, t, _ in jobs}
with ThreadPoolExecutor(4) as pool:
    trees = dict(zip(uniq, pool.map(tree, uniq.values())))
rows = {}
for name, t, a in jobs:
    ctx = SimpleNamespace(task=t, workspace=trees[t.task_id], baseline_full=a.full)
    scope = scope_tests(ctx, a.diff)
    n = sum(x.split("::")[0] in scope for x in a.full.outcomes)
    bad = [x for x in a.new_failures]
    missed = [x for x in bad if x.split("::")[0] not in scope]
    key = (t.task_id, tuple(scope))
    rows.setdefault(key, [len(scope), n, len(a.full.outcomes), round(a.full.duration_s), 0, [], []])
    rows[key][4] += 1
    rows[key][5] += bad
    rows[key][6] += missed
for (task, scope), v in sorted(rows.items()):
    print(f"{task:42} files {v[0]:2} tests {v[1]:6}/{v[2]:6} full {v[3]:5}s attempts {v[4]} regressions {len(v[5])} missed {v[6][:3]}")
    if v[5]: print("     scope:", list(scope), "| caught by full:", v[5][:4])

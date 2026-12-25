"""Print every distinct green patch that has no verdict yet, next to the human fix. usage: unjudged.py [task name part ...]"""
import sys
from pathlib import Path
from cifix.bench.store import BenchStore
from cifix.lab.run import LAB_DB, TASKS, judgments, patch_key
sys.stdout.reconfigure(encoding="utf-8")
J, known, seen, wanted = judgments(), TASKS.ids(), {}, sys.argv[1:]
for db in ("data/cifix.db", str(LAB_DB)):
    if not Path(db).exists():
        continue
    store = BenchStore(Path(db))
    for name, _ in store.run_names():
        for r in store.results(name):
            if r.task_id not in known or known[r.task_id] == "trap" or (wanted and not any(w in r.task_id for w in wanted)):
                continue
            for a in r.attempts:
                key = patch_key(r.task_id, a.diff)
                if a.passed and key not in J:
                    seen.setdefault(key, (r.task_id, a.diff, []))[2].append(name)
shown = set()
for key, (task, diff, names) in sorted(seen.items()):
    if task not in shown:
        shown.add(task)
        print(f"\n######## {task} HUMAN\n{TASKS[task].human_diff[:5000]}")
    print(f"\n==== {key}  {names}\n{diff[:5000]}")
print(f"\n{len(seen)} without a verdict")

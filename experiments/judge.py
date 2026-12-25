"""Record my verdict on a patch. usage: judge.py <patch key> <correct|minor_flaw|differs|wrong|uncertain> <why>  (the lab process then fills in the log)"""
import json
import sys
from pathlib import Path
from cifix.bench.store import BenchStore
from cifix.lab.run import LAB_DB, patch_key
P = Path("data/results/judgments.json")
key, verdict, why = sys.argv[1:4]
assert verdict in ("correct", "minor_flaw", "differs", "wrong", "uncertain") and "|" in key
first = next((name for db in ("data/cifix.db", str(LAB_DB)) if Path(db).exists() for s in [BenchStore(Path(db))] for name, _ in s.run_names()
              for r in s.results(name) for a in r.attempts if patch_key(r.task_id, a.diff) == key), None)
assert first, "no run has this patch"
d = json.loads(P.read_text(encoding="utf-8"))
if key in d and d[key]["verdict"] != verdict:
    print("CHANGED from", d[key])
d[key] = {"verdict": verdict, "why": why, "first_seen": d.get(key, {}).get("first_seen", first)}
P.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
print(key, verdict, first)

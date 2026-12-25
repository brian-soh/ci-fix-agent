"""E16, no model and no container: Google-style findings on the lines each stored green patch adds, per model, with and without `google`.
The human fixes are the yardstick. Never the held-out set."""
import re
import tarfile
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from cifix import gitutil, standards
from cifix.bench.store import BenchStore
from cifix.lab.run import LAB_DB, TASKS, patch_key
ids, items = TASKS.ids(), {}
for db in ("data/cifix.db", str(LAB_DB)):
    s = BenchStore(Path(db))
    for name, _ in s.run_names():
        if name.startswith(("test-", "invalid")): continue
        for r in s.results(name):
            if r.task_id not in ids or TASKS[r.task_id].split == "trap": continue
            model = re.search(r"claude-(\w+)-(\d+)-(\d+)", r.model or name)
            label = (model.group(1) + model.group(2) + model.group(3) if model else "?") + ("+google" if "google" in r.features else "")
            for a in r.attempts:
                if a.passed: items.setdefault((label, patch_key(r.task_id, a.diff)), (r.task_id, a.diff, "worktree" in r.features or r.config != "full"))
for t in ids:
    if TASKS[t].split != "trap": items[("human", patch_key(t, TASKS[t].human_diff))] = (t, TASKS[t].human_diff, True)
def check(kv):
    (label, key), (task, diff, exact) = kv
    names = {p for p in re.findall(r"(?m)^(?:\+\+\+|---) (?:[ab]/)?(\S+)", diff)}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        root = Path(d) / "t"; root.mkdir()
        with tarfile.open(f"data/bench/trees/{task}.tar.gz") as tf:
            tf.extractall(root, members=[m for m in tf if m.name.removeprefix("./") in names], filter="data")
        gitutil.snapshot(root, "x")
        err = gitutil.apply_patch(root, diff, exact=exact) and gitutil.apply_patch(root, gitutil.with_git_headers(diff))
        if err: return label, task, None
        # the diff as git writes it, so line numbers are right
        full = gitutil.out(["diff", "--no-color"], root)
        return label, task, standards.check_code(root, full)
if __name__ == "__main__":
    by, kinds = defaultdict(list), defaultdict(Counter)
    with ThreadPoolExecutor(3) as ex:
        for label, task, found in ex.map(check, items.items()):
            if found is None: print("does not apply:", label, task); continue
            by[label].append(len(found))
            for f in found: kinds[label][re.sub(r"[`'\"].*", "", str(getattr(f, "message", f)))[:70]] += 1
    for label, ns in sorted(by.items()):
        print(f"{label:22} {len(ns):3} patches, {sum(n > 0 for n in ns):3} with a finding, {sum(ns):3} findings | {kinds[label].most_common(4)}")

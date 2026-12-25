"""Replays every stored rejected diff (dev, trap, harder; never the held-out set): would it have applied without the --recount bug? No cost."""
import re
import tarfile
import tempfile
from collections import Counter
from pathlib import Path
from cifix import gitutil
from cifix.bench.store import BenchStore
from cifix.lab.run import LAB_DB, TASKS

def apply2(repo, patch):
    """No --recount first; then with it, one file at a time."""
    text = patch.replace("\r\n", "\n").rstrip("\n") + "\n"
    def go(t, *flags):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "p.diff"; p.write_bytes(t.encode())
            return gitutil.git(["apply", *flags, "--whitespace=nowarn", "--check", str(p)], repo, check=False)
    if go(text).returncode == 0: return "applies as written"
    parts = [x for x in re.split(r"(?m)^(?=--- [^\n]+\n\+\+\+ )", text) if x.startswith("--- ")]
    if parts and all(go(x, "--recount").returncode == 0 for x in parts): return "applies file by file"
    return "really broken"

ids, seen, rows = TASKS.ids(), set(), []
for db in ("data/cifix.db", "data/traps.db", str(LAB_DB)):
    store = BenchStore(Path(db))
    for name, _ in store.run_names():
        if name.startswith("test-"): continue
        for r in store.results(name):
            for a in r.attempts:
                if r.task_id in ids and a.apply_error and a.diff.lstrip().startswith(("---", "diff")) and "old_string" not in a.diff[:200]:
                    rows.append((r.task_id, name, a.attempt, a.diff, a.apply_error))
trees, out = {}, Counter()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    for task, name, n, diff, err in rows:
        if task not in trees:
            t = Path(d) / task; t.mkdir()
            with tarfile.open(f"data/bench/trees/{task}.tar.gz") as tf: tf.extractall(t, filter="data")
            gitutil.snapshot(t, "x"); trees[task] = t
        v = apply2(trees[task], diff)
        out[v] += 1
        print(f"{v:22} files={len(set(re.findall(r'(?m)^\+\+\+ (\S+)', diff)))} {task[:32]:33} {name[:70]} try {n} | {err[:70]!r}")
print(dict(out), "of", len(rows))
print("with the headers fix, each rejected diff:")
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    done = {}
    for task, name, n, diff, err in rows:
        if task not in done:
            t = Path(d) / task; t.mkdir()
            with tarfile.open(f"data/bench/trees/{task}.tar.gz") as tf: tf.extractall(t, filter="data")
            gitutil.snapshot(t, "x"); done[task] = t
        c = Path(d) / f"c{len(list(Path(d).iterdir()))}"
        gitutil.copy_tree(done[task], c)
        e = gitutil.apply_patch(c, gitutil.with_git_headers(diff))
        print(f"  {task[:30]:31} {name[:40]:41} try {n}: {'APPLIES' if e is None else e.splitlines()[0][:90]}")

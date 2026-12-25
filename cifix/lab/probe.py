"""Compare patches with the human fix on inputs the tests don't cover: experiments/probes/<task>.py prints one JSON object,
and every key whose value differs from the human-fixed tree is a behavior difference. This informs my verdict; it isn't the verdict."""

from __future__ import annotations

import base64
import json
import sys
import tarfile
import tempfile
from pathlib import Path

from .. import gitutil
from ..agent.counter import green_files
from ..bench.store import BenchStore
from ..config import load_config
from .gate import Gate, LabSandbox
from .run import LAB_DB, TASKS, judgments, patch_key

PROBES = Path("experiments/probes")
OUT = Path("experiments/probe-results.json")
DIRNAME = "cifix_probe_tmp"
DRIVER = r'''
import base64, json, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
results = {}
for name, files in json.load(open(os.path.join(here, "variants.json"))).items():
    saved = {}
    for rel, data in files.items():
        saved[rel] = open(rel, "rb").read() if os.path.exists(rel) else None
        os.makedirs(os.path.dirname(rel) or ".", exist_ok=True)
        if data is None:
            os.path.exists(rel) and os.unlink(rel)
        else:
            open(rel, "wb").write(base64.b64decode(data))
    try:
        p = subprocess.run([sys.executable, "-B", os.path.join(here, "probe.py")], capture_output=True, text=True, timeout=90)
        line = next((l for l in p.stdout.splitlines() if l.startswith("@@PROBE@@")), None)
        results[name] = json.loads(line[9:]) if line else {"crashed": (p.stdout + p.stderr)[-1500:]}
    except subprocess.TimeoutExpired:
        results[name] = {"crashed": "timed out after 90 s"}
    for rel, data in saved.items():
        if data is None:
            os.path.exists(rel) and os.unlink(rel)
        else:
            open(rel, "wb").write(data)
json.dump(results, open(os.path.join(here, "results.json"), "w"))  # copied back to the host: too long for the output
'''


def changed_files(tree: Path, diff: str, exact: bool) -> dict[str, str | None]:
    """The patched content of each file a diff touches."""
    copy = tree.parent / "patched"
    gitutil.copy_tree(tree, copy)
    error = gitutil.apply_patch(copy, diff, exact=exact) and gitutil.apply_patch(copy, diff, exact=False)
    if error:
        raise ValueError(error[:300])
    from ..guard import parse_diff

    out = {rel: base64.b64encode((copy / rel).read_bytes()).decode() if (copy / rel).is_file() else None
           for rel in parse_diff(diff).files}
    gitutil.remove_tree(copy)
    return out


def probe(task, diffs: dict[str, str], sandbox: LabSandbox, script: str | None = None) -> dict[str, dict]:
    """{patch key: {input: result}} for the human fix, the failing commit and each diff."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        tree = Path(d) / "ws"
        tree.mkdir()
        with tarfile.open(f"data/bench/trees/{task.task_id}.tar.gz") as tf:
            tf.extractall(tree, filter="data")
        gitutil.snapshot(tree, "a")
        variants = {"human": changed_files(tree, task.human_diff, True), "unpatched": {}}
        variants |= {k: green_files(task) if v == "last green commit" else changed_files(tree, v, True) for k, v in diffs.items()}
        (tree / DIRNAME).mkdir()
        (tree / DIRNAME / "driver.py").write_text(DRIVER, encoding="utf-8")
        (tree / DIRNAME / "probe.py").write_text(
            script or (PROBES / f"{task.task_id}.py").read_text(encoding="utf-8"), encoding="utf-8")
        (tree / DIRNAME / "variants.json").write_text(json.dumps(variants), encoding="utf-8")
        gitutil.git(["add", "-A", "-f"], tree)
        text, changed, _ = sandbox.script(task.repo, task.env, tree, ["python", f"{DIRNAME}/driver.py"], 900)
    got = json.loads(changed.get(f"{DIRNAME}/results.json", b"{}"))
    if "human" not in got or "crashed" in got["human"]:
        raise RuntimeError(f"probe failed: {got.get('human')} {text[-1500:]}")
    return got


def green_patches(db: Path) -> dict[str, dict[str, str]]:
    """{task: {patch key: diff}} of proposed patches."""
    out: dict[str, dict[str, str]] = {}
    store = BenchStore(db)
    for name, _ in store.run_names():
        for r in store.results(name):
            for a in r.attempts:
                if a.passed:
                    out.setdefault(r.task_id, {})[patch_key(r.task_id, a.diff)] = a.diff
    return out


def main(only: list[str]) -> None:
    cfg = load_config()
    sandbox = LabSandbox(cfg.sandbox, Gate(Path(".cifix/lab-gate")), cfg.work_dir / "lab-tests")
    saved = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    patches: dict[str, dict[str, str]] = {}
    for db in (Path("data/cifix.db"), LAB_DB):
        for task_id, more in green_patches(db).items() if db.exists() else []:
            patches.setdefault(task_id, {}).update(more)
    for task_id, diffs in patches.items():
        todo = {k: d for k, d in diffs.items() if k not in saved}
        if not todo or not (PROBES / f"{task_id}.py").exists() or (only and not any(o in task_id for o in only)):
            continue
        try:
            got = probe(TASKS[task_id], todo, sandbox)
        except Exception as exc:  # noqa: BLE001 - the next task's probe can still run
            print(f"{task_id}: probe failed: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        human = got["human"]
        for key in todo:
            mine = got[key]
            diff = {k: [human.get(k), mine.get(k), got["unpatched"].get(k)] for k in {**human, **mine} if human.get(k) != mine.get(k)}
            saved[key] = {"same": len(human) - len(diff), "of": len(human), "differs": diff}
            print(f"{key} same {len(human) - len(diff)}/{len(human)}", (judgments().get(key) or {}).get("verdict", "NOT JUDGED"), list(diff)[:6])
        OUT.write_text(json.dumps(saved, indent=0), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main(sys.argv[1:])

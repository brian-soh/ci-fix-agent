"""Get another computer ready for the experiments: rebuild the frozen projects from their public repositories and unpack the stored baselines.

usage: python experiments/setup_computer.py [part of a task id]     rebuild what is missing (no Docker, no key, no cost; downloads about 1.7 GB, needs about 3 GB of disk)
       python experiments/setup_computer.py --check                 compare the projects that are here with the fingerprints
       python experiments/setup_computer.py --freeze                write fingerprints and baselines (only on the computer that has them)
"""
import hashlib
import io
import json
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cifix import gitutil
from cifix.bench.store import BenchStore

TREES, PRINTS, BASELINES = Path("data/bench/trees"), Path("data/bench/fingerprints.json"), Path("data/bench/baselines.tar.gz")
REPOS, CACHE = Path(".cifix/repos"), Path(".cifix/tasks")


def tasks() -> list:
    return [t for db, splits in (("cifix", ("dev", "test")), ("harder", ("harder",)), ("traps", ("trap",)))
            for s in [BenchStore(Path(f"data/{db}.db"))] for split in splits for t in s.tasks(split)]


def fingerprint(path) -> str:
    """Names and contents, not times or modes, which differ between computers."""
    rows = []
    with tarfile.open(path) as tf:
        for m in tf:
            if m.isfile():
                rows.append(f"{m.name.removeprefix('./')} {hashlib.file_digest(tf.extractfile(m), 'sha256').hexdigest()}")
            elif m.issym():
                rows.append(f"{m.name.removeprefix('./')} -> {m.linkname}")
    return hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()


def clone(repo: str, *shas: str) -> Path:
    """The whole history: `git archive` on a partial clone fetches files one at a time."""
    path = REPOS / repo.replace("/", "__")
    if not (path / ".git").exists():
        print(f"downloading {repo}", flush=True)
        REPOS.mkdir(parents=True, exist_ok=True)
        gitutil.git(["clone", "-q", "--no-checkout", f"https://github.com/{repo}.git", path.name], REPOS, timeout=1800)
    for sha in shas:
        if not gitutil.has_commit(path, sha):
            gitutil.git(["fetch", "-q", "origin", sha], path, timeout=900)
    return path


def build(task, repo: Path, dest: Path) -> None:
    if task.split != "harder":
        dest.write_bytes(gitutil.archive_bytes(repo, task.commit_a))
        return
    # a harder task is the commit before the fix plus the fix's tests, as in cifix/lab/harder.py
    changed = gitutil.changed_files(repo, task.commit_a, task.commit_b)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        a = Path(d) / "a"
        gitutil.export_tree(repo, task.commit_a, a)
        for rel in (f for f in changed if f not in task.human_files):
            data = gitutil.git(["show", f"{task.commit_b}:{rel}"], repo, check=False)
            if data.returncode == 0:
                (a / rel).parent.mkdir(parents=True, exist_ok=True)
                (a / rel).write_bytes(data.stdout)
            else:
                (a / rel).unlink(missing_ok=True)
        gitutil.snapshot(a, "failing commit")
        tar = io.BytesIO()
        with tarfile.open(fileobj=tar, mode="w:gz") as tf:
            for f in sorted(p for p in a.rglob("*") if ".git" not in p.relative_to(a).parts and p.is_file()):
                tf.add(f, f.relative_to(a).as_posix())
        dest.write_bytes(tar.getvalue())


def freeze() -> None:
    with ThreadPoolExecutor(4) as pool:
        prints = dict(pool.map(lambda t: (t.task_id, fingerprint(TREES / f"{t.task_id}.tar.gz")), tasks()))
    PRINTS.write_text(json.dumps(dict(sorted(prints.items())), indent=1) + "\n", encoding="utf-8", newline="\n")
    known = set(prints)
    with tarfile.open(BASELINES, "w:gz") as tf:
        for f in sorted(CACHE.glob("*/baseline_full.json")):
            if f.parent.name in known:
                tf.add(f, f"{f.parent.name}/{f.name}")
    print(len(prints), "fingerprints,", BASELINES.stat().st_size // 1024, "KB of baselines")


def main(part: str = "") -> None:
    if part == "--freeze":
        return freeze()
    prints, bad = json.loads(PRINTS.read_text(encoding="utf-8")), []
    TREES.mkdir(parents=True, exist_ok=True)
    if part != "--check":
        with tarfile.open(BASELINES) as tf:
            for m in tf:
                name, _, file = m.name.partition("/")
                if file == "baseline_full.json" and name in prints and not (CACHE / name / file).exists():
                    (CACHE / name).mkdir(parents=True, exist_ok=True)
                    (CACHE / name / file).write_bytes(tf.extractfile(m).read())
    for task in tasks():
        dest = TREES / f"{task.task_id}.tar.gz"
        if part and part != "--check" and part not in task.task_id:
            continue
        if not dest.exists() and part != "--check":
            tmp = dest.with_suffix(".part")
            try:
                build(task, clone(task.repo, task.commit_a, task.commit_b), tmp)
                tmp.replace(dest)
            except Exception as exc:  # noqa: BLE001 - go on with the others
                print(f"{task.task_id}: NOT BUILT {type(exc).__name__}: {str(exc)[:200]}", flush=True)
                bad.append(task.task_id)
                continue
        ok = dest.exists() and fingerprint(dest) == prints[task.task_id]
        print(f"{task.task_id}: {'ok' if ok else 'missing' if not dest.exists() else 'DIFFERENT from the original'}", flush=True)
        bad += [] if ok else [task.task_id]
    print("everything is ready" if not bad else f"{len(bad)} not ready: {', '.join(bad)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:2])

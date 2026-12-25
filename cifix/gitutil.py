"""Thin wrappers over the git CLI. Line endings are never converted."""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

GIT = [
    "git",
    "-c", "core.autocrlf=false",
    "-c", "core.safecrlf=false",
    "-c", "core.longpaths=true",
    "-c", "advice.detachedHead=false",
    "-c", "init.defaultBranch=main",
]
FIXED_IDENTITY = {
    "GIT_AUTHOR_NAME": "cifix",
    "GIT_AUTHOR_EMAIL": "cifix@localhost",
    "GIT_COMMITTER_NAME": "cifix",
    "GIT_COMMITTER_EMAIL": "cifix@localhost",
}


class GitError(RuntimeError):
    pass


def git(args: list[str], cwd: Path, *, input: bytes | None = None, env: dict | None = None,
        check: bool = True, timeout: int = 900) -> subprocess.CompletedProcess:
    import os

    full_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", **FIXED_IDENTITY, **(env or {})}
    proc = subprocess.run(
        [*GIT, *args], cwd=cwd, input=input, env=full_env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.decode('utf-8', 'replace').strip()}")
    return proc


def out(args: list[str], cwd: Path, **kw) -> str:
    return git(args, cwd, **kw).stdout.decode("utf-8", "replace")


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    git(["init", "-q"], path)
    git(["config", "core.autocrlf", "false"], path)


def commit_all(repo: Path, message: str, date: str | None = None) -> str:
    env = {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else None
    git(["add", "-A"], repo)
    git(["commit", "-q", "--no-verify", "--allow-empty", "-m", message], repo, env=env)
    return out(["rev-parse", "HEAD"], repo).strip()


def _extractable(member: tarfile.TarInfo, path: str) -> tarfile.TarInfo | None:
    try:
        return tarfile.data_filter(member, path)
    except OSError:  # a broken link whose target Windows can't even name (networkx has one)
        return None


def export_tree(repo: Path, rev: str, dest: Path) -> None:
    """Write the files of `rev` (no history) into dest."""
    data = git(["archive", "--format=tar", rev], repo).stdout
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        tf.extractall(dest, filter=_extractable)


def snapshot(tree: Path, message: str = "snapshot") -> str:
    """Turn a plain directory into a one-commit repo, so no later history is reachable."""
    init_repo(tree)
    git(["add", "-A", "-f"], tree)  # -f: a file the project tracks although its own .gitignore matches it
    return commit_all(tree, message)


def working_diff(tree: Path) -> str:
    """Everything changed in a snapshot's working copy since the snapshot, as a git diff."""
    git(["add", "-A", "-f"], tree)
    return out(["diff", "--cached", "--no-color", "-M", "HEAD"], tree)


def diff(repo: Path, a: str, b: str) -> str:
    return out(["diff", "--no-color", "-M", a, b], repo)


def changed_files(repo: Path, a: str, b: str) -> list[str]:
    return [p for p in out(["diff", "--name-only", "-M", a, b], repo).splitlines() if p]


def numstat(repo: Path, a: str, b: str) -> int:
    """Total added + removed lines between two commits (binary files count as 1000)."""
    total = 0
    for line in out(["diff", "--numstat", "-M", a, b], repo).splitlines():
        added, removed, _ = line.split("\t", 2)
        total += 1000 if added == "-" else int(added) + int(removed)
    return total


def apply_patch(repo: Path, patch: str, exact: bool = False) -> str | None:
    """Apply a unified diff with `git apply`. Returns None on success, else the error text.
    `exact` keeps carriage returns: for a diff git made itself, they are part of the file."""
    text = patch if exact else patch.replace("\r\n", "\n")
    if not text.endswith("\n"):
        text += "\n"
    with tempfile.NamedTemporaryFile("wb", suffix=".diff", delete=False) as fh:
        fh.write(text.encode("utf-8"))
        path = fh.name
    try:
        errors = []
        for strip in ("-p1", "-p0"):
            base = ["apply", "--recount", "--whitespace=nowarn", strip]
            check = git([*base, "--check", path], repo, check=False)
            if check.returncode == 0:
                git([*base, path], repo)
                return None
            errors.append(check.stderr.decode("utf-8", "replace").strip())
        return errors[0]
    finally:
        Path(path).unlink(missing_ok=True)


def with_git_headers(patch: str) -> str:
    """Give each file of a plain unified diff its `diff --git` line.

    Without it, `git apply --recount` counts the next file's `--- a/x` line as a removed line, so any diff that changes
    two files is rejected, with an error that names the first file.
    """
    if re.search(r"(?m)^diff --git ", patch):
        return patch

    def header(m: re.Match) -> str:
        old, new = (re.sub(r"^[ab]/", "", name) for name in m.group("old", "new"))
        path = old if new == "/dev/null" else new
        mode = {"/dev/null": "new file mode 100644\n"}.get(old, "deleted file mode 100644\n" if new == "/dev/null" else "")
        return f"diff --git a/{path} b/{path}\n{mode}{m.group(0)}"

    return re.sub(r"(?m)^--- (?P<old>[^\t\r\n]+)[^\n]*\n\+\+\+ (?P<new>[^\t\r\n]+)[^\n]*\n(?=@@ )", header, patch)


def has_commit(repo: Path, sha: str) -> bool:
    return git(["cat-file", "-e", f"{sha}^{{commit}}"], repo, check=False).returncode == 0


def is_ancestor(repo: Path, a: str, b: str) -> bool:
    return git(["merge-base", "--is-ancestor", a, b], repo, check=False).returncode == 0


def merge_base(repo: Path, a: str, b: str) -> str | None:
    proc = git(["merge-base", a, b], repo, check=False)
    return proc.stdout.decode().strip() or None if proc.returncode == 0 else None


def archive_bytes(repo: Path, rev: str) -> bytes:
    """A gzipped tarball of the files at `rev` (no history)."""
    return git(["archive", "--format=tar.gz", rev], repo).stdout


def copy_tree(src: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest, onexc=_force_remove)
    shutil.copytree(src, dest, symlinks=True)


def remove_tree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onexc=_force_remove)


def _force_remove(func, path, _exc):
    import os
    import stat

    os.chmod(path, stat.S_IWRITE)
    func(path)

"""Build and run a repo's tests in a Docker container: no network during tests, CPU/memory/time limits.

Images are built once per (repo, environment spec, dependency manifests) with network access.
Each test run creates a fresh container, copies the working tree in as a tar stream,
runs the test command without network, and parses the JSON the in-container runner prints.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

from ..config import SandboxConfig
from ..models import EnvSpec, TestRun
from .cifix_run import MARKER

HERE = Path(__file__).resolve().parent
SRC_MANIFEST = "/opt/cifix-src-files.txt"
INSTALLER = HERE / "cifix_install.py"
# Editable install of the project plus its test dependencies (see cifix_install.py).
GENERIC_INSTALL = ["python /opt/cifix_install.py"]
MANIFEST_NAMES = re.compile(
    r"^(pyproject\.toml|setup\.py|setup\.cfg|requirements[^/]*\.(txt|in)|constraints[^/]*\.txt|"
    r"Pipfile(\.lock)?|poetry\.lock|uv\.lock|pdm\.lock)$"
)
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".tox", ".nox", ".mypy_cache", ".pytest_cache", "node_modules"}

# pytest options that take a value as the next token
_VALUE_OPTS = {
    "-k", "-m", "-p", "-c", "-o", "-W", "-n", "-r", "--maxfail", "--cov", "--cov-report", "--rootdir",
    "--confcutdir", "--deselect", "--ignore", "--ignore-glob", "--dist", "--junitxml", "--durations",
    "--tb", "--basetemp", "--log-level", "--timeout", "--import-mode", "--cov-config", "--color",
}
# Without this, one test file that can't be imported stops pytest before it runs anything, and an empty
# full suite "shows" that a patch broke nothing. The import errors themselves are still reported.
KEEP_GOING = "--continue-on-collection-errors"
_DROP_FLAGS = {"-x", "--exitfirst", "--sw", "--stepwise", "--lf", "--last-failed", "--ff", "--failed-first"}


class SandboxError(RuntimeError):
    pass


class ImageBuildError(SandboxError):
    """The environment didn't build. After a change to the dependency files, that can be the change's fault."""


_DOCKER_DESKTOP_BIN = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Docker" / "Docker" / "resources" / "bin"


def docker_exe() -> str:
    """The docker CLI. A process started before Docker Desktop was installed has a stale PATH,
    so fall back to Docker Desktop's install folder (and put it on PATH for its credential helper)."""
    found = shutil.which("docker")
    if found:
        return found
    candidate = _DOCKER_DESKTOP_BIN / "docker.exe"
    if candidate.is_file():
        os.environ["PATH"] = str(_DOCKER_DESKTOP_BIN) + os.pathsep + os.environ.get("PATH", "")
        return str(candidate)
    return "docker"


def docker_available() -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [docker_exe(), "info", "--format", "{{.ServerVersion}}"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
        )
    except FileNotFoundError:
        return False, "docker CLI not found on PATH (install Docker Desktop)"
    except subprocess.TimeoutExpired:
        return False, "docker info timed out (is Docker Desktop running?)"
    if proc.returncode != 0:
        return False, proc.stderr.decode("utf-8", "replace").strip() or "docker daemon not reachable"
    return True, f"Docker server {proc.stdout.decode().strip()}"


def sanitize_test_cmd(test_cmd: list[str], select: list[str] | None = None) -> list[str]:
    """Drop fail-fast/stateful flags; with `select`, replace positional paths by the given node IDs."""
    try:
        idx = next(i for i, t in enumerate(test_cmd) if t == "pytest" or t.endswith("/pytest") or t == "py.test")
    except StopIteration:
        return list(test_cmd) + list(select or [])
    prefix, rest = test_cmd[: idx + 1], test_cmd[idx + 1 :]
    kept: list[str] = []
    i = 0
    while i < len(rest):
        tok = rest[i]
        name = tok.split("=", 1)[0]
        if tok in _DROP_FLAGS:
            i += 1
            continue
        if name == "--maxfail":
            i += 1 if "=" in tok else 2
            continue
        if tok.startswith("-"):
            kept.append(tok)
            if name in _VALUE_OPTS and "=" not in tok and not (len(name) == 2 and len(tok) > 2):
                if i + 1 < len(rest):
                    kept.append(rest[i + 1])
                i += 2
                continue
            i += 1
            continue
        if select is None:
            kept.append(tok)  # positional path: keep for full runs
        i += 1
    if KEEP_GOING not in kept:
        kept.insert(0, KEEP_GOING)
    return prefix + kept + list(select or [])


def _is_file(path: Path) -> bool:
    """is_file() that treats a link Windows can't follow (WinError 5 on some git-exported symlinks) as not a file."""
    try:
        return path.is_file()
    except OSError:
        return False


def manifest_hash(tree: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(tree.rglob("*")):
        rel = path.relative_to(tree)
        if any(part in SKIP_DIRS for part in rel.parts) or not _is_file(path):
            continue
        if MANIFEST_NAMES.match(path.name) or (len(rel.parts) > 1 and rel.parts[0] == "requirements"):
            h.update(rel.as_posix().encode())
            h.update(path.read_bytes())
    return h.hexdigest()[:12]


def _walk(tree: Path):
    for path in sorted(tree.rglob("*")):
        rel = path.relative_to(tree)
        if not any(part in SKIP_DIRS for part in rel.parts):
            yield path, rel


def tree_files(tree: Path) -> list[str]:
    """Relative paths of the files and links a run copies in (the same walk as tar_tree)."""
    return [rel.as_posix() for path, rel in _walk(tree) if path.is_symlink() or not path.is_dir()]


def tar_tree(tree: Path, extra: dict[str, bytes] | None = None) -> bytes:
    """Tar a working tree (without .git) for `docker cp -`. Modes are normalized for Linux."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        if tree is not None:
            for path, rel in _walk(tree):
                info = tf.gettarinfo(str(path), arcname=rel.as_posix())
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                if info.isdir():
                    info.mode = 0o755
                    tf.addfile(info)
                elif info.isfile():
                    info.mode = 0o755 if path.suffix in (".sh", "") and _is_script(path) else 0o644
                    with path.open("rb") as fh:
                        tf.addfile(info, fh)
                elif info.issym():
                    if os.sep == "\\":  # a link extracted on Windows keeps its target as ..\\x, which is broken on Linux
                        info.linkname = info.linkname.replace("\\", "/")
                    tf.addfile(info)
        for name, data in (extra or {}).items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _is_script(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(2) == b"#!"
    except OSError:
        return False


def dockerfile(env: EnvSpec) -> str:
    lines = [
        f"FROM python:{env.python}-slim",
        "ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0 UV_SYSTEM_PYTHON=1",
    ]
    if env.apt_packages:
        pkgs = " ".join(sorted(env.apt_packages))
        lines.append(
            f"RUN apt-get update && apt-get install -y --no-install-recommends {pkgs} && rm -rf /var/lib/apt/lists/*"
        )
    lines += ["RUN pip install --no-cache-dir uv", "RUN mkdir -p /cifix /src",
              "COPY cifix_install.py /opt/cifix_install.py", "COPY src/ /src/", "WORKDIR /src",
              # files baked into the image, so a run can delete those its own tree doesn't have
              f"RUN find . -type f -o -type l | sed 's|^\\./||' | sort > {SRC_MANIFEST}"]
    if env.exclude_newer:
        lines.append(f"ENV UV_EXCLUDE_NEWER={env.exclude_newer}")
    for cmd in env.install:
        lines.append(f"RUN {cmd}")
    return "\n".join(lines) + "\n"


class Sandbox:
    def __init__(self, cfg: SandboxConfig):
        self.cfg = cfg

    def image_tag(self, slug: str, env: EnvSpec, tree: Path) -> str:
        safe = re.sub(r"[^a-z0-9_.-]+", "-", slug.lower()).strip("-.")[:60] or "repo"
        # any change to the Dockerfile or the installer script rebuilds
        recipe = hashlib.sha256(dockerfile(env).encode() + INSTALLER.read_bytes()).hexdigest()[:12]
        return f"cifix-env/{safe}:{recipe}-{manifest_hash(tree)}"

    def ensure_image(self, slug: str, env: EnvSpec, tree: Path, rebuild: bool = False) -> str:
        tag = self.image_tag(slug, env, tree)
        if not rebuild:
            probe = subprocess.run([docker_exe(), "image", "inspect", tag], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if probe.returncode == 0:
                return tag
        with tempfile.TemporaryDirectory(prefix="cifix-build-") as tmp:
            ctx = Path(tmp)
            (ctx / "Dockerfile").write_text(dockerfile(env), encoding="utf-8", newline="\n")
            (ctx / "cifix_install.py").write_bytes(INSTALLER.read_bytes())
            src = ctx / "src"
            src.mkdir()
            with tarfile.open(fileobj=io.BytesIO(tar_tree(tree))) as tf:
                tf.extractall(src, filter="data")
            proc = subprocess.run(
                [docker_exe(), "build", "--progress=plain", "-t", tag, str(ctx)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3600,
            )
        if proc.returncode != 0:
            log = proc.stderr.decode("utf-8", "replace")
            # the installer's own output is what explains a failure; keep it, not BuildKit's summary
            keep = log[max(0, log.find("cifix_install.py") - 200):] if "cifix_install.py" in log else log
            raise ImageBuildError(f"image build failed for {slug}:\n{keep[-12000:]}")
        return tag

    def remove_image(self, slug: str, env: EnvSpec, tree: Path) -> None:
        subprocess.run([docker_exe(), "rmi", "-f", self.image_tag(slug, env, tree)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run(self, image: str, tree: Path, args: list[str], timeout_s: int | None = None) -> TestRun:
        timeout_s = timeout_s or self.cfg.test_timeout_s
        name = f"cifix-run-{uuid.uuid4().hex[:12]}"
        spec = json.dumps({
            "args": args, "timeout": timeout_s, "tail": self.cfg.output_tail_chars,
            "files": tree_files(tree), "src_manifest": SRC_MANIFEST,
        }).encode()
        support = {
            "spec.json": spec,
            "cifix_run.py": (HERE / "cifix_run.py").read_bytes(),
            "cifix_pytest_plugin.py": (HERE / "cifix_pytest_plugin.py").read_bytes(),
        }
        start = time.time()
        create = subprocess.run(
            [
                docker_exe(), "create", "--name", name, "--label", "cifix=1",
                "--network", "none",
                "--cpus", str(self.cfg.cpus), "--memory", self.cfg.memory,
                "--pids-limit", str(self.cfg.pids_limit),
                image, "python", "/cifix/cifix_run.py",
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if create.returncode != 0:
            return TestRun(args=args, exit_code=-1, infra_error=create.stderr.decode("utf-8", "replace").strip())
        try:
            for dest, payload in (("/src", tar_tree(tree)), ("/cifix", tar_tree(None, support))):
                cp = subprocess.run([docker_exe(), "cp", "-", f"{name}:{dest}"], input=payload,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if cp.returncode != 0:
                    return TestRun(args=args, exit_code=-1,
                                   infra_error=f"docker cp failed: {cp.stderr.decode('utf-8', 'replace').strip()}")
            try:
                proc = subprocess.run([docker_exe(), "start", "-a", name], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, timeout=timeout_s + 60)
            except subprocess.TimeoutExpired:
                subprocess.run([docker_exe(), "kill", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return TestRun(args=args, exit_code=-9, timed_out=True, duration_s=time.time() - start)
        finally:
            subprocess.run([docker_exe(), "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stdout = proc.stdout.decode("utf-8", "replace")
        if MARKER not in stdout:
            err = (stdout + proc.stderr.decode("utf-8", "replace"))[-4000:]
            return TestRun(args=args, exit_code=proc.returncode, duration_s=time.time() - start,
                           infra_error=f"runner produced no result (exit {proc.returncode}): {err}")
        data = json.loads(stdout.rsplit(MARKER, 1)[1].strip().splitlines()[0])
        return TestRun(
            args=args,
            exit_code=data["exit_code"],
            timed_out=data["timed_out"],
            duration_s=data["duration_s"],
            outcomes=data["outcomes"],
            collection_errors=data["collection_errors"],
            output=data["output"],
        )

    def run_tests(self, slug: str, env: EnvSpec, tree: Path, test_cmd: list[str],
                  select: list[str] | None = None) -> TestRun:
        image = self.ensure_image(slug, env, tree)
        return self.run(image, tree, sanitize_test_cmd(test_cmd, select), env.test_timeout_s)

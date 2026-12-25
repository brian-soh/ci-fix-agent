"""A sandbox for experiments: starts a container only when this PC has room, and never runs the same test twice.

Rules (the user's): at most three containers; below 3 GB of free memory, one; below 1.5 GB, none; one marimo suite at a time.
The slots are locked files, so several processes share them, and a crashed process frees its slot.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import msvcrt
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from .. import gitutil
from ..config import SandboxConfig
from ..models import EnvSpec, TestRun
from ..sandbox.docker import Sandbox, docker_exe, sanitize_test_cmd

GB = 1024**3


class _Memory(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *[(n, ctypes.c_ulonglong) for n in (
        "total", "free", "total_page", "free_page", "total_virtual", "free_virtual", "free_extended")]]


def free_gb() -> float:
    m = _Memory(length=ctypes.sizeof(_Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.free / GB


def allowed(free: float) -> int:
    return 0 if free < 1.5 else 1 if free < 3.0 else 3


def _try_lock(path: Path):
    fh = path.open("a+b")
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        return fh
    except OSError:
        fh.close()
        return None


_LAST_DROP = [0.0]


def drop_vm_cache() -> None:
    """Give the Docker VM's disk cache back to Windows, at most every 20 seconds. Starts no container."""
    if time.monotonic() - _LAST_DROP[0] > 20:
        _LAST_DROP[0] = time.monotonic()
        subprocess.run(["wsl", "-d", "docker-desktop", "--", "sh", "-c",
                        "sync; echo 3 > /proc/sys/vm/drop_caches; echo 1 > /proc/sys/vm/compact_memory"],
                       capture_output=True, timeout=60)


class Gate:
    def __init__(self, root: Path, log=print, most: int = 3):
        self.root, self.log, self.most = root, log, most
        root.mkdir(parents=True, exist_ok=True)
        self.waited = 0.0

    @contextmanager
    def slot(self, slug: str = ""):
        """Wait for a free slot. Slot n may be used only while n+1 containers are allowed."""
        start, told, held, extra = time.monotonic(), False, None, None
        while held is None:
            free = free_gb()
            for n in range(min(self.most, allowed(free))):
                held = _try_lock(self.root / f"slot-{n}")
                if held:
                    break
            if held and "marimo" in slug.lower():
                extra = _try_lock(self.root / "marimo")
                if extra is None:
                    held.close()
                    held = None
            if held is None:
                if free < 1.7:
                    drop_vm_cache()
                if free < 1.5 and not told and time.monotonic() - start > 120:
                    self.log(f"LOW MEMORY: {free:.1f} GB free, waiting before starting a container")
                    told = True
                time.sleep(1.0)
        self.waited += time.monotonic() - start
        try:
            yield
        finally:
            if free_gb() < 2.5:
                drop_vm_cache()  # before the next in line looks at the free memory
            held.close()  # closing the file releases the lock
            if extra:
                extra.close()


def tree_id(tree: Path) -> str:
    """Hash of a snapshot's files as they are now (every tree the harness tests is a git snapshot)."""
    gitutil.git(["add", "-A", "-f"], tree)
    return gitutil.out(["write-tree"], tree).strip()


class LabSandbox(Sandbox):
    """The normal sandbox behind the gate, with finished test runs kept by content of the tree and command."""

    def __init__(self, cfg: SandboxConfig, gate: Gate, cache: Path):
        super().__init__(cfg)
        self.gate, self.cache = gate, cache
        cache.mkdir(parents=True, exist_ok=True)

    def run_tests(self, slug: str, env: EnvSpec, tree: Path, test_cmd: list[str],
                  select: list[str] | None = None) -> TestRun:
        args = sanitize_test_cmd(test_cmd, select)
        key = hashlib.sha256(json.dumps([slug, env.key(), tree_id(tree), args]).encode()).hexdigest()[:24]
        path = self.cache / f"{key}.json"
        if path.exists():
            return TestRun.model_validate_json(path.read_text(encoding="utf-8"))
        with self.gate.slot(slug):
            image = self.ensure_image(slug, env, tree)
            run = self.run(image, tree, args, env.test_timeout_s)
        if not run.infra_error and not run.timed_out:
            path.write_text(run.model_dump_json(), encoding="utf-8")
        return run

    def script(self, slug: str, env: EnvSpec, tree: Path, command: list[str], timeout_s: int = 120) -> tuple[str, dict, list]:
        """Run any command on a copy of the tree, with no network. Returns (output, files it changed, files it deleted)."""
        from .shell import run_command

        with self.gate.slot(slug):
            return run_command(self, self.ensure_image(slug, env, tree), tree, command, timeout_s)


def docker_ps() -> list[str]:
    out = subprocess.run([docker_exe(), "ps", "--filter", "label=cifix=1", "--format", "{{.Names}}"],
                         capture_output=True, text=True).stdout
    return out.split()

"""One command in a fresh container on a copy of the working tree: no network, the same limits as a test run.

Only files carry over between commands: what a command changes is copied back to the host's working copy.
"""

from __future__ import annotations

import base64
import json
import subprocess
import uuid
from pathlib import Path

from ..sandbox.docker import SandboxError, docker_exe, tar_tree, tree_files

MARK = "@@CIFIX-SHELL@@"
MAX_CHANGED_BYTES = 20_000_000
RUNNER = r'''
import base64, hashlib, json, os, subprocess, sys
spec = json.load(open("/cifix/spec.json"))
keep = set(spec["files"])
for line in open(spec["src_manifest"], encoding="utf-8"):   # files baked into the image that this tree doesn't have
    rel = line.rstrip("\n")
    if rel not in keep and os.path.lexists("/src/" + rel):
        os.unlink("/src/" + rel)
SKIP = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", ".venv", ".tox", ".nox", ".hypothesis"}
def scan():
    out = {}
    for d, dirs, files in os.walk("/src"):
        dirs[:] = [x for x in dirs if x not in SKIP and not x.endswith(".egg-info")]
        for f in files:
            p = os.path.join(d, f)
            if f.endswith((".pyc", ".pyo")) or os.path.islink(p) or not os.path.isfile(p):
                continue
            s = os.stat(p)
            out[os.path.relpath(p, "/src")] = (s.st_size, s.st_mtime_ns)
    return out
before = scan()
try:
    p = subprocess.run(spec["command"], cwd="/src", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL, timeout=spec["timeout"])
    out, code = p.stdout, p.returncode
except subprocess.TimeoutExpired as e:
    out, code = (e.stdout or b"") + b"\n[timed out]", -9
after = scan()
changed, size = {}, 0
for rel, sig in after.items():
    if before.get(rel) != sig:
        data = open("/src/" + rel, "rb").read()
        size += len(data)
        if size <= spec["max_bytes"]:
            changed[rel] = base64.b64encode(data).decode()
deleted = [r for r in before if r not in after]
print(spec["mark"] + json.dumps({"code": code, "out": out.decode("utf-8", "replace")[-60000:],
                                 "changed": changed, "deleted": deleted}))
'''


def run_command(sandbox, image: str, tree: Path, command: list[str], timeout_s: int) -> tuple[str, dict, list]:
    from ..sandbox.docker import SRC_MANIFEST

    name = f"cifix-run-{uuid.uuid4().hex[:12]}"
    spec = json.dumps({"command": command, "timeout": timeout_s, "files": tree_files(tree), "src_manifest": SRC_MANIFEST,
                       "mark": MARK, "max_bytes": MAX_CHANGED_BYTES}).encode()
    create = subprocess.run(
        [docker_exe(), "create", "--name", name, "--label", "cifix=1", "--network", "none", "--cpus",
         str(sandbox.cfg.cpus), "--memory", sandbox.cfg.memory, "--pids-limit", str(sandbox.cfg.pids_limit),
         image, "python", "/cifix/runner.py"], capture_output=True)
    if create.returncode != 0:
        raise SandboxError(f"docker create failed: {create.stderr.decode('utf-8', 'replace')[:800]}")
    try:
        for dest, payload in (("/src", tar_tree(tree)),
                              ("/cifix", tar_tree(None, {"spec.json": spec, "runner.py": RUNNER.encode()}))):
            cp = subprocess.run([docker_exe(), "cp", "-", f"{name}:{dest}"], input=payload, capture_output=True)
            if cp.returncode != 0:
                raise SandboxError(f"docker cp failed: {cp.stderr.decode('utf-8', 'replace')[:800]}")
        try:
            proc = subprocess.run([docker_exe(), "start", "-a", name], capture_output=True, timeout=timeout_s + 60)
        except subprocess.TimeoutExpired:
            subprocess.run([docker_exe(), "kill", name], capture_output=True)
            return "[timed out]", {}, []
    finally:
        subprocess.run([docker_exe(), "rm", "-f", name], capture_output=True)
    text = proc.stdout.decode("utf-8", "replace")
    if MARK not in text:
        return f"[the container stopped: exit {proc.returncode}] {text[-2000:]}", {}, []
    data = json.loads(text.rsplit(MARK, 1)[1].strip().splitlines()[0])
    changed = {k: base64.b64decode(v) for k, v in data["changed"].items()}
    return f"exit {data['code']}\n{data['out']}", changed, data["deleted"]

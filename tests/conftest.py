"""Shared helpers. LocalSandbox runs a tree's tests with this interpreter and the same
pytest plugin the Docker sandbox uses, so the loop can be tested without Docker."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from cifix.config import Config
from cifix.models import TestRun
from cifix.sandbox.docker import sanitize_test_cmd

SANDBOX_DIR = Path(__file__).resolve().parent.parent / "cifix" / "sandbox"


def run_local(tree: Path, test_cmd: list[str], select: list[str] | None = None) -> TestRun:
    args = sanitize_test_cmd(test_cmd, select)
    if args and args[0] == "python":
        args = [sys.executable, *args[1:]]
    report = tree.parent / f"report-{uuid.uuid4().hex}.json"
    env = {
        **os.environ,
        "PYTHONPATH": str(SANDBOX_DIR),
        "PYTEST_ADDOPTS": "-p cifix_pytest_plugin -p no:cacheprovider",
        "CIFIX_REPORT": str(report),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    proc = subprocess.run(args, cwd=tree, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    data = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
    report.unlink(missing_ok=True)
    return TestRun(
        args=args,
        exit_code=proc.returncode,
        outcomes=data.get("outcomes", {}),
        collection_errors=data.get("collection_errors", {}),
        output=proc.stdout.decode("utf-8", "replace")[-20000:],
    )


class LocalSandbox:
    def __init__(self):
        self.calls = 0

    def run_tests(self, slug, env, tree, test_cmd, select=None):
        self.calls += 1
        return run_local(tree, test_cmd, select)


def tool_use(name: str, args: dict, id_: str | None = None):
    return SimpleNamespace(type="tool_use", id=id_ or f"toolu_{uuid.uuid4().hex[:8]}", name=name, input=args)


def text_block(text: str):
    return SimpleNamespace(type="text", text=text)


def response(*blocks, stop_reason: str = "tool_use", model: str = "claude-sonnet-5-5",
             inp: int = 1000, out: int = 200, cw: int = 0, cr: int = 0):
    usage = SimpleNamespace(input_tokens=inp, output_tokens=out, cache_creation_input_tokens=cw,
                            cache_read_input_tokens=cr, iterations=None)
    return SimpleNamespace(content=list(blocks), stop_reason=stop_reason, usage=usage, model=model, stop_details=None)


class ScriptedModel:
    """Returns canned responses in order and records what it was sent."""

    def __init__(self, responses, model: str = "claude-sonnet-5-5"):
        self.responses = list(responses)
        self.model = model
        self.requests: list[dict] = []

    def create(self, **kw):
        self.requests.append({k: (list(v) if isinstance(v, list) else v) for k, v in kw.items()})
        if not self.responses:
            raise AssertionError("ScriptedModel ran out of responses")
        return self.responses.pop(0)


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(data_dir=tmp_path / "data", work_dir=tmp_path / "work")

"""Tools the model may call. All are read-only except run_tests, which only runs the
configured test command in the sandbox. There is no shell tool.

Every result is wrapped as untrusted content before it goes back to the model.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from ..guard import is_ci_path, is_test_path
from ..models import CauseCategory

if TYPE_CHECKING:
    from .context import TaskContext

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".tox", ".nox", ".mypy_cache", ".pytest_cache"}
MAX_FILE_BYTES = 1_000_000
MAX_READ_LINES = 400

CAUSE_HELP = (
    "dependency_or_version: a dependency release or version pin broke the build; "
    "import_or_missing_module: an import fails or a module is missing/renamed; "
    "type_or_attribute_error: wrong type, missing attribute or changed signature; "
    "logic_bug: code runs but computes the wrong result; "
    "config_or_environment: packaging, settings, environment variables or platform differences; "
    "flaky_test: the failure is nondeterministic and unrelated to the change."
)


def _obj(properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties),
        "additionalProperties": False,
    }


# Order is fixed so the tool block is byte-identical across requests (prompt caching).
TOOL_DEFS: list[dict[str, Any]] = [
    {
        "name": "read_file",
        "description": "Read a text file from the repository at the failing commit. Returns numbered lines "
        f"(at most {MAX_READ_LINES} per call). Use start_line/end_line for long files.",
        "strict": True,
        "input_schema": _obj(
            {
                "path": {"type": "string", "description": "Path relative to the repository root."},
                "start_line": {"type": ["integer", "null"], "description": "First line (1-based), or null."},
                "end_line": {"type": ["integer", "null"], "description": "Last line (inclusive), or null."},
            }
        ),
    },
    {
        "name": "search_repo",
        "description": "Search text files in the repository with a Python regular expression. "
        "Returns matching lines as path:line: text.",
        "strict": True,
        "input_schema": _obj(
            {
                "pattern": {"type": "string", "description": "Python regex, matched per line."},
                "path_glob": {"type": ["string", "null"], "description": "Optional glob such as 'src/**/*.py'."},
                "max_results": {"type": ["integer", "null"], "description": "Default 50, max 200."},
            }
        ),
    },
    {
        "name": "list_dir",
        "description": "List a directory of the repository.",
        "strict": True,
        "input_schema": _obj(
            {
                "path": {"type": "string", "description": "Directory relative to the root; '.' for the root."},
                "depth": {"type": ["integer", "null"], "description": "How many levels to show (default 1, max 4)."},
            }
        ),
    },
    {
        "name": "view_diff",
        "description": "Show the diff from the last green commit to the failing commit, optionally for one path.",
        "strict": True,
        "input_schema": _obj({"path": {"type": ["string", "null"], "description": "Limit to this file, or null."}}),
    },
    {
        "name": "run_tests",
        "description": "Run the configured test command on the failing commit (unpatched) in the sandbox, "
        "optionally only some tests. Slow: use it sparingly, e.g. for a full traceback.",
        "strict": True,
        "input_schema": _obj(
            {
                "test_ids": {
                    "type": ["array", "null"],
                    "items": {"type": "string"},
                    "description": "pytest node IDs or file paths, or null for the whole suite.",
                }
            }
        ),
    },
    {
        "name": "submit_diagnosis",
        "description": "Record your diagnosis. Call once, before submit_patch. Cause categories: " + CAUSE_HELP,
        "strict": True,
        "input_schema": _obj(
            {
                "failing_step": {"type": "string"},
                "failing_tests": {"type": "array", "items": {"type": "string"}},
                "cause_category": {"type": "string", "enum": [c.value for c in CauseCategory]},
                "suspected_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Files that need to change to fix the failure, most likely first.",
                },
                "explanation": {"type": "string", "description": "One paragraph: what broke and why."},
            }
        ),
    },
    {
        "name": "submit_patch",
        "description": "Submit a fix as a unified diff against the failing commit. It is guarded, applied with "
        "git apply, and verified by running the failing tests and then the full suite.",
        "strict": True,
        "input_schema": _obj(
            {
                "diff": {"type": "string", "description": "Unified diff in git format with a/ and b/ prefixes."},
                "summary": {"type": "string", "description": "One sentence describing the change."},
            }
        ),
    },
]

_EDIT_FILE = {
    "name": "edit_file",
    "description": "Replace text in a file of your working copy. old_string must match the file exactly (without the "
    "line numbers read_file adds) and occur once; include surrounding lines to make it unique. To create a file, "
    "pass an empty old_string and a path that doesn't exist yet.",
    "strict": True,
    "input_schema": _obj(
        {
            "path": {"type": "string", "description": "Path relative to the repository root."},
            "old_string": {"type": "string"},
            "new_string": {"type": "string"},
        }
    ),
}
_DECLINE_FIX = {
    "name": "decline_fix",
    "description": "Stop without a patch because a source change is not the right correction. Give the evidence: "
    "file, line, test output or history that shows it.",
    "strict": True,
    "input_schema": _obj(
        {
            "reason": {
                "type": "string",
                "enum": ["test_is_wrong_or_outdated", "flaky_or_not_reproducible", "outside_service_or_ci_machine",
                         "intended_behavior_unclear"],
            },
            "evidence": {"type": "string"},
        }
    ),
}


def tool_defs(features: set[str]) -> list[dict[str, Any]]:
    """The tool list for a loop variant. With no features it is TOOL_DEFS, unchanged."""
    defs = list(TOOL_DEFS)
    if "worktree" in features:
        by_name = {t["name"]: t for t in defs}
        run_tests = {**by_name["run_tests"], "description": "Run the configured test command on your working copy, "
                     "including your edits, in the sandbox, optionally only some tests. The full suite is slow and "
                     "submit_patch runs it anyway: pass test IDs."}
        submit = {**by_name["submit_patch"], "description": "Submit your working copy's changes as the fix. They are "
                  "guarded, then verified by running the failing tests and the full suite.",
                  "input_schema": _obj({"summary": {"type": "string",
                                                    "description": "One sentence describing the change."}})}
        swap = {"run_tests": run_tests, "submit_patch": submit}
        defs = [swap.get(t["name"], t) for t in defs]
        defs.insert(-2, _EDIT_FILE)  # before the two submit tools
    if "honest" in features:
        defs.append(_DECLINE_FIX)
    return defs


TERMINAL_TOOLS = {"submit_diagnosis", "submit_patch", "decline_fix"}


def wrap_untrusted(tool: str, text: str) -> str:
    safe = text.replace("</untrusted_tool_output", "<\\/untrusted_tool_output")
    return f'<untrusted_tool_output tool="{tool}">\n{safe}\n</untrusted_tool_output>'


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    head = int(max_chars * 0.7)
    tail = max_chars - head
    return f"{text[:head]}\n... [{len(text) - max_chars} characters omitted] ...\n{text[-tail:]}"


class ToolError(Exception):
    pass


def _is(path: Path, kind: str) -> bool:
    """is_file()/is_dir() that say no for a link Windows can't follow (WinError 5) instead of raising."""
    try:
        return getattr(path, f"is_{kind}")()
    except OSError:
        return False


def source_only(rel: str) -> str | None:
    """Why the agent may not edit this file, or None."""
    return "tests, test configuration and CI configuration are read-only" if is_test_path(rel) or is_ci_path(rel) else None


class ToolBox:
    def __init__(self, ctx: "TaskContext", run_tests_fn, max_output_chars: int, max_run_tests: int,
                 working_copy: Path | None = None, locked: Callable[[str], str | None] = source_only):
        self.locked = locked
        self.ctx = ctx
        self.working_copy = working_copy  # set: edit_file is allowed, and every tool sees the edits
        self.root = (working_copy or ctx.workspace).resolve()
        self.run_tests_fn = run_tests_fn
        self.max_output_chars = max_output_chars
        self.max_run_tests = max_run_tests
        self.run_tests_calls = 0
        self.extra: dict[str, Callable[..., str]] = {}  # tools of the experimental features (variants.py)

    # -- helpers -------------------------------------------------------------
    def _resolve(self, rel: str) -> Path:
        rel = (rel or ".").replace("\\", "/").strip()
        if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
            raise ToolError("use a path relative to the repository root")
        parts = PurePosixPath(rel).parts
        if ".." in parts:
            raise ToolError("path escapes the repository")
        if parts and parts[0] == ".git":
            raise ToolError("git internals are not available")
        path = (self.root / rel).resolve()
        if path != self.root and self.root not in path.parents:
            raise ToolError("path escapes the repository")
        return path

    def _iter_files(self, glob: str | None):
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root)
            if any(p in SKIP_DIRS for p in rel.parts) or not _is(path, "file"):
                continue
            relp = rel.as_posix()
            if glob and not (fnmatch.fnmatch(relp, glob) or fnmatch.fnmatch(relp, glob.replace("**/", ""))):
                continue
            yield relp, path

    # -- tools ---------------------------------------------------------------
    def read_file(self, path: str, start_line: int | None = None, end_line: int | None = None) -> str:
        p = self._resolve(path)
        if not p.is_file():
            raise ToolError(f"{path}: no such file")
        if p.stat().st_size > MAX_FILE_BYTES:
            raise ToolError(f"{path}: file too large ({p.stat().st_size} bytes)")
        data = p.read_bytes()
        if b"\0" in data[:8192]:
            raise ToolError(f"{path}: binary file")
        lines = data.decode("utf-8", "replace").splitlines()
        start = max(1, start_line or 1)
        end = min(len(lines), end_line or start + MAX_READ_LINES - 1, start + MAX_READ_LINES - 1)
        body = "\n".join(f"{i:>5}  {lines[i - 1]}" for i in range(start, end + 1))
        more = f"\n[lines {start}-{end} of {len(lines)}]" if (start > 1 or end < len(lines)) else ""
        return f"{path}\n{body}{more}"

    def edit_file(self, path: str, old_string: str, new_string: str) -> str:
        if self.working_copy is None:
            raise ToolError("editing is not available")
        p = self._resolve(path)
        rel = p.relative_to(self.root).as_posix()
        if self.locked(rel):
            raise ToolError(f"{rel}: {self.locked(rel)}")
        if not old_string:
            if p.exists():
                raise ToolError(f"{rel} already exists: give the old_string to replace")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(new_string.encode("utf-8"))
            return f"created {rel}"
        if not p.is_file():
            raise ToolError(f"{rel}: no such file")
        try:
            text = p.read_bytes().decode("utf-8")  # bytes: keeps the file's own line endings
        except UnicodeDecodeError as exc:
            raise ToolError(f"{rel}: not a UTF-8 text file") from exc
        if "\r\n" in text and "\r\n" not in old_string:
            old_string, new_string = old_string.replace("\n", "\r\n"), new_string.replace("\n", "\r\n")
        n = text.count(old_string)
        if n != 1:
            hint = "not found: read the exact lines again" if n == 0 else f"occurs {n} times: include more lines"
            raise ToolError(f"{rel}: old_string {hint}")
        if old_string == new_string:
            raise ToolError("old_string and new_string are the same")
        p.write_bytes(text.replace(old_string, new_string).encode("utf-8"))
        line = text[: text.index(old_string)].count("\n") + 1
        return f"edited {rel} at line {line}"

    def search_repo(self, pattern: str, path_glob: str | None = None, max_results: int | None = None) -> str:
        try:
            rx = re.compile(pattern)
        except re.error as exc:
            raise ToolError(f"invalid regex: {exc}") from exc
        limit = min(max(1, max_results or 50), 200)
        hits = []
        for rel, path in self._iter_files(path_glob):
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            data = path.read_bytes()
            if b"\0" in data[:8192]:
                continue
            for no, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{rel}:{no}: {line.strip()[:200]}")
                    if len(hits) >= limit:
                        return "\n".join(hits) + f"\n[stopped at {limit} matches]"
        return "\n".join(hits) if hits else "no matches"

    def list_dir(self, path: str = ".", depth: int | None = None) -> str:
        base = self._resolve(path)
        if not base.is_dir():
            raise ToolError(f"{path}: not a directory")
        depth = min(max(1, depth or 1), 4)
        out = []

        def walk(d: Path, level: int):
            for child in sorted(d.iterdir(), key=lambda c: (_is(c, "file"), c.name)):
                if child.name in SKIP_DIRS:
                    continue
                rel = child.relative_to(self.root).as_posix()
                out.append(f"{'  ' * (level - 1)}{rel}{'/' if _is(child, "dir") else ''}")
                if _is(child, "dir") and level < depth:
                    walk(child, level + 1)
                if len(out) > 500:
                    return

        walk(base, 1)
        return "\n".join(out[:500]) or "(empty)"

    def view_diff(self, path: str | None = None) -> str:
        diff = self.ctx.task.diff_from_green
        if not diff:
            return "no diff from a previous green commit is available"
        if path:
            path = path.replace("\\", "/")
            chunks = re.split(r"(?m)^(?=diff --git )", diff)
            diff = "".join(c for c in chunks if f" b/{path}" in c.split("\n", 1)[0] or f" a/{path}" in c.split("\n", 1)[0])
            return diff or f"{path} did not change since the last green commit"
        return diff

    def run_tests(self, test_ids: list[str] | None = None) -> str:
        if self.run_tests_calls >= self.max_run_tests:
            raise ToolError(f"run_tests limit reached ({self.max_run_tests} calls per task)")
        self.run_tests_calls += 1
        from ..sandbox.docker import ImageBuildError, SandboxError, manifest_hash

        try:
            run = self.run_tests_fn(self.root, test_ids or None)
        except ImageBuildError as exc:
            if self.working_copy is None or manifest_hash(self.root) == manifest_hash(self.ctx.workspace):
                raise
            raise ToolError(f"the environment no longer installs with your dependency changes:\n{str(exc)[-4000:]}") from exc
        if run.infra_error:
            raise SandboxError(f"sandbox error in run_tests: {run.infra_error[:1500]}")
        failed = sorted(run.failed)
        head = run.summary()
        listing = ("\nfailed: " + ", ".join(failed[:30])) if failed else ""
        return f"{head}{listing}\n\n{run.output}"

    # -- dispatch ------------------------------------------------------------
    def call(self, name: str, args: dict) -> tuple[str, bool]:
        """Run a non-terminal tool; returns (wrapped content, is_error)."""
        fn = {
            "read_file": self.read_file,
            "search_repo": self.search_repo,
            "list_dir": self.list_dir,
            "view_diff": self.view_diff,
            "run_tests": self.run_tests,
            **({"edit_file": self.edit_file} if self.working_copy else {}),
            **self.extra,
        }.get(name)
        if fn is None:
            return wrap_untrusted(name, f"unknown tool {name}"), True
        try:
            text = fn(**{k: v for k, v in (args or {}).items()})
            return wrap_untrusted(name, truncate(text, self.max_output_chars)), False
        except ToolError as exc:
            return wrap_untrusted(name, f"error: {exc}"), True
        except TypeError as exc:
            return wrap_untrusted(name, f"bad arguments: {exc}"), True
        except OSError as exc:
            if name == "run_tests" or name in self.extra:
                raise  # Docker's trouble, not the model's: stop the run
            return wrap_untrusted(name, f"error: cannot access that path ({type(exc).__name__})"), True


def referenced_files(text: str, root: Path, limit: int = 8) -> list[str]:
    """Repo files mentioned in a traceback or log, mapped to repo-relative paths."""
    candidates: dict[str, None] = {}
    for m in re.finditer(r'File "([^"]+\.py)", line \d+|^([\w./\\-]+\.py):\d+:', text, re.M):
        raw = (m.group(1) or m.group(2)).replace("\\", "/")
        if "site-packages/" in raw or "/lib/python" in raw:
            continue
        parts = PurePosixPath(raw).parts
        for i in range(len(parts)):
            rel = "/".join(parts[i:])
            if (root / rel).is_file():
                candidates[rel] = None
                break
        if len(candidates) >= limit:
            break
    return list(candidates)

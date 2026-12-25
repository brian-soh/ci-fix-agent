"""Features built for the design experiments of 2026-12-24. Each is off unless named; see EXPERIMENTAL for what it does.

They change one thing each: a tool, a part of the first message, or how a patch is checked.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from pathlib import Path

from .. import gitutil
from ..guard import is_test_path, parse_diff
from ..logs import TrimmedLog
from . import prompts
from .context import TaskContext
from .tools import SKIP_DIRS, ToolBox, ToolError, _is, _obj, truncate

EXPERIMENTAL = {
    "scoped": "check a patch with the failing tests' files and the test files that mention the changed modules, not the full suite",
    "confirm": "runs the whole suite once a patch is green on the scoped tests (needs scoped)",
    "headers": "adds the `diff --git` line a submitted diff may lack, so a diff that changes two files can apply",
    "shell": "one shell tool instead of the file and test tools (needs worktree)",
    "fewtools": "only read_file and search_repo besides the submit tools",
    "symbols": "adds find_symbol: definitions and uses of a name, from the syntax tree",
    "history": "adds git_log and git_blame, up to the failing commit",
    "try": "adds run_python: try the edited code on inputs the tests don't cover (needs worktree)",
    "nodiag": "no diagnosis step: the agent may submit a patch at once",
    "rawlog": "the end of the raw log instead of the trimmed log",
    "nolog": "no log at all, only the names of the failing tests",
    "repomap": "a map of the repository's modules and top-level names in the first message",
    "diffup": "the diff since the last green commit in the first message, instead of behind a tool",
    "counter": "a reviewer's objection goes back to the agent only if a script shows it in the sandbox (needs review)",
    "fresh": "after a failed attempt, start a new conversation with a note on what failed",
}
NEEDS_WORKTREE = {"shell", "try"}
MAX_SCOPE_FILES = 8


# ------------------------------------------------------------------ checking a patch
def _module_names(rel: str) -> set[str]:
    """Ways a test file may refer to a source file: its dotted path, and its last two parts."""
    parts = Path(rel).with_suffix("").parts
    parts = parts[1:] if parts and parts[0] in ("src", "lib") else parts
    parts = parts[:-1] if parts and parts[-1] == "__init__" else parts
    return {".".join(parts), ".".join(parts[-2:])} - {""}


def scope_tests(ctx: TaskContext, diff: str) -> list[str]:
    """Test files worth running for a patch: those of the failing tests, then those that mention a changed module most."""
    chosen = dict.fromkeys(t.split("::", 1)[0] for t in ctx.task.failing_tests)
    names = {n for f in parse_diff(diff).files if f.endswith(".py") for n in _module_names(f)}
    known = {n.split("::", 1)[0] for n in ctx.baseline_full.outcomes}  # only files the suite really collects
    counts = {}
    for rel in known - set(chosen):
        path = ctx.workspace / rel
        if names and path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            hits = sum(len(re.findall(rf"\b{re.escape(n)}\b", text)) for n in names)
            if hits:
                counts[rel] = hits
    for rel in sorted(counts, key=lambda r: (-counts[r], r))[:MAX_SCOPE_FILES]:
        chosen[rel] = None
    return list(chosen)


# ------------------------------------------------------------------ first message
def log_for(ctx: TaskContext, features: set[str], tokens: int, chars_per_token: float) -> TrimmedLog:
    if "nolog" in features:
        return _with_text(ctx.trimmed, "(the log is not available)")
    if "rawlog" in features:
        return _with_text(ctx.trimmed, ctx.task.raw_log[-int(tokens * chars_per_token):])
    return ctx.trimmed


def _with_text(trimmed: TrimmedLog, text: str) -> TrimmedLog:
    import copy

    out = copy.copy(trimmed)
    out.text = text
    return out


def repo_map(root: Path, max_chars: int = 24_000) -> str:
    """Every source module with its top-level classes (and their methods) and functions, shortest form that fits."""
    rows = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if any(p in SKIP_DIRS for p in rel.parts) or is_test_path(rel.as_posix()) or not _is(path, "file"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, ValueError):
            continue
        full, short = [], []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                full.append(node.name)
                short.append(node.name)
            elif isinstance(node, ast.ClassDef):
                methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                           and not n.name.startswith("__")]
                full.append(f"class {node.name}({', '.join(methods)})")
                short.append(f"class {node.name}")
        if full:
            rows.append((rel.as_posix(), "; ".join(full), "; ".join(short)))
    for pick in (1, 2):
        text = "\n".join(f"{r[0]}: {r[pick]}" for r in rows)
        if len(text) <= max_chars:
            return text
    return truncate(text, max_chars)


def first_message_extras(ctx: TaskContext, features: set[str]) -> str:
    parts = []
    if "repomap" in features:
        parts.append("Map of the source modules (top-level names, methods in brackets):\n"
                     f'<untrusted_input source="repo_map">\n{repo_map(ctx.workspace)}\n</untrusted_input>')
    if "diffup" in features:
        parts.append("Changes since the last green commit:\n<untrusted_input source=\"diff_from_last_green\">\n"
                     f"{truncate(ctx.task.diff_from_green or '(not available)', 30_000)}\n</untrusted_input>")
    if ctx.notes:
        parts.append(ctx.notes)
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


# ------------------------------------------------------------------ tools
_DEFS = {
    "symbols": [{
        "name": "find_symbol",
        "description": "Find a Python name: where it is defined (class, function, method, assignment) and where it is used, "
        "from the syntax tree, so comments and strings don't match.",
        "strict": True,
        "input_schema": _obj({"name": {"type": "string", "description": "A bare name such as resolve_command, without dots."}}),
    }],
    "history": [{
        "name": "git_log",
        "description": "The latest commits that touched a file, up to the failing commit, newest first, with each commit's "
        "message. With `lines`, the commits and diffs that changed those lines.",
        "strict": True,
        "input_schema": _obj({"path": {"type": "string"},
                              "lines": {"type": ["string", "null"], "description": "A range such as '120,160', or null."}}),
    }, {
        "name": "git_blame",
        "description": "Who last changed each line of a range, when, and in which commit.",
        "strict": True,
        "input_schema": _obj({"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}),
    }],
    "try": [{
        "name": "run_python",
        "description": "Run a Python script in the sandbox, from the root of your working copy with your edits, without network. "
        "Print what you want to see. Use it to check how the changed code treats inputs the tests don't cover. "
        "Files the script writes are thrown away.",
        "strict": True,
        "input_schema": _obj({"code": {"type": "string"}}),
    }],
    "shell": [{
        "name": "shell",
        "description": "Run a bash command in the sandbox, from the root of your working copy, without network. Edits to files "
        "under the repository are kept for the next command; everything else (current directory, variables, /tmp, "
        "processes) is not, so chain steps with && and use absolute or root-relative paths. git is not available. "
        "Changes to tests, test configuration and CI configuration are undone.",
        "strict": True,
        "input_schema": _obj({"command": {"type": "string"},
                              "timeout_s": {"type": ["integer", "null"], "description": "Default 120, at most 600."}}),
    }],
}
FEW = {"read_file", "search_repo", "edit_file", "run_tests", "submit_diagnosis", "submit_patch", "decline_fix"}
SHELL_REPLACES = {"read_file", "search_repo", "list_dir", "run_tests", "edit_file"}


def adjust_tools(defs: list[dict], features: set[str]) -> list[dict]:
    if "fewtools" in features:
        defs = [d for d in defs if d["name"] in FEW and (d["name"] != "run_tests" or "worktree" in features)]
    if "diffup" in features:
        defs = [d for d in defs if d["name"] != "view_diff"]
    if "nodiag" in features:
        defs = [d for d in defs if d["name"] != "submit_diagnosis"]
    if "shell" in features:
        defs = [d for d in defs if d["name"] not in SHELL_REPLACES]
    extra = [d for f in ("shell", "symbols", "history", "try") if f in features for d in _DEFS[f]]
    return [*extra, *defs]


def find_symbol(root: Path, box: ToolBox, name: str) -> str:
    name = name.strip().split(".")[-1]
    if not name.isidentifier():
        raise ToolError("give one bare Python name")
    defs, uses = [], []
    for rel, path in box._iter_files("*.py"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if name not in text:
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        lines = text.splitlines()
        for node in ast.walk(tree):
            line = getattr(node, "lineno", None)
            if line is None:
                continue
            shown = f"{rel}:{line}: {lines[line - 1].strip()[:160]}"
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
                defs.append(f"{shown}  [to line {node.end_lineno}]")
            elif isinstance(node, ast.Name) and node.id == name:
                (defs if isinstance(node.ctx, ast.Store) else uses).append(shown)
            elif isinstance(node, ast.Attribute) and node.attr == name:
                (defs if isinstance(node.ctx, ast.Store) else uses).append(shown)
            elif isinstance(node, ast.alias) and name in (node.name, node.asname):
                uses.append(shown)
    if not defs and not uses:
        return f"no Python definition or use of {name}"
    uses = list(dict.fromkeys(uses))
    return "\n".join([f"defined ({len(defs)}):", *defs[:30], f"used ({len(uses)}):", *uses[:80]])


def _history_repo(ctx: TaskContext, repos: Path) -> Path:
    repo = repos / ctx.task.repo.replace("/", "__")
    if not (repo / ".git").exists() or not gitutil.has_commit(repo, ctx.task.commit_a):
        raise ToolError("no history is available for this repository")
    return repo


def extra_tools(ctx: TaskContext, features: set[str], box: ToolBox, sandbox, repos: Path) -> dict[str, Callable[..., str]]:
    """The functions behind the added tools. History is read from commits reachable from the failing commit only."""
    task = ctx.task
    out: dict[str, Callable[..., str]] = {}
    if "symbols" in features:
        out["find_symbol"] = lambda name: find_symbol(box.root, box, name)
    if "history" in features:
        def git_log(path: str, lines: str | None = None) -> str:
            repo = _history_repo(ctx, repos)
            box._resolve(path)
            if lines and not re.fullmatch(r"\d+,\d+", lines.strip()):
                raise ToolError("lines must look like '120,160'")
            args = (["log", "-n", "6", f"-L{lines.strip()}:{path}", task.commit_a] if lines else
                    ["log", "-n", "12", "--format=%h %as %an%n%B", "--stat=100", task.commit_a, "--", path])
            proc = gitutil.git(args, repo, check=False, timeout=120)
            return proc.stdout.decode("utf-8", "replace") or f"no history: {proc.stderr.decode('utf-8', 'replace')[:300]}"

        def git_blame(path: str, start_line: int, end_line: int) -> str:
            repo = _history_repo(ctx, repos)
            box._resolve(path)
            proc = gitutil.git(["blame", "--date=short", f"-L{int(start_line)},{int(end_line)}", task.commit_a, "--", path],
                               repo, check=False, timeout=120)
            return proc.stdout.decode("utf-8", "replace") or f"no blame: {proc.stderr.decode('utf-8', 'replace')[:300]}"

        out["git_log"], out["git_blame"] = git_log, git_blame
    if "try" in features:
        def run_python(code: str) -> str:
            text, _, _ = sandbox.script(task.repo, task.env, box.root, ["python", "-c", code], 120)
            return text

        out["run_python"] = run_python
    if "shell" in features:
        def shell(command: str, timeout_s: int | None = None) -> str:
            text, changed, deleted = sandbox.script(task.repo, task.env, box.root, ["bash", "-lc", command],
                                                    min(max(5, timeout_s or 120), 600))
            undone = []
            for rel, data in changed.items():
                path = box._resolve(rel)
                if box.locked(rel):
                    undone.append(rel)
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            for rel in deleted:
                path = box._resolve(rel)
                if box.locked(rel):
                    undone.append(rel)
                elif path.is_file():
                    path.unlink()
            note = f"\n[undone, read-only: {', '.join(undone[:10])}]" if undone else ""
            return text + note

        out["shell"] = shell
    return out


def failure_note(result, max_chars: int = 6000) -> str:
    """What a fresh conversation is told about the attempts before it."""
    rows = []
    for a in result.attempts:
        run = a.full or a.targeted
        rows.append(f"Attempt {a.attempt}: {a.reason}\nPatch:\n{truncate(a.diff, 3000)}\n"
                    + (f"Test output:\n{run.output[-1500:]}" if run else ""))
    return ("Earlier attempts at this failure, all rejected. Work out why they failed; don't repeat them.\n"
            '<untrusted_input source="failed_attempts">\n'
            + truncate("\n\n".join(rows), max_chars).replace("</untrusted_input", "<\\/untrusted_input") + "\n</untrusted_input>")


def system_prompt(features: set[str], names: dict[str, str]) -> str:
    """The system prompt for a set of features; with none of the experimental ones it is the normal one."""
    base = "system_shell" if "shell" in features else "system_tree" if "worktree" in features else "system"
    text = prompts.load(names.get(base, base))
    if "nodiag" in features:
        text = prompts.without_diagnosis(text)
    return text

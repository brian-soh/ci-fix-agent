"""Reject patches that touch tests, CI config or skip markers.

The same rules filter the benchmark's human fixes, so the agent is held to exactly
the constraint the answer key satisfies.
"""

from __future__ import annotations

import configparser
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

TEST_DIR_NAMES = {"test", "tests", "testing", "__tests__"}
CI_DIRS = {".github", ".circleci", ".buildkite", ".azure-pipelines", ".gitlab"}
CI_FILES = {
    ".gitlab-ci.yml",
    ".travis.yml",
    "azure-pipelines.yml",
    "appveyor.yml",
    "Jenkinsfile",
    "tox.ini",
    "noxfile.py",
    "pytest.ini",
    ".pre-commit-config.yaml",
    ".coveragerc",
    "codecov.yml",
    "Makefile",
}
# Files whose pytest/coverage sections count as test config.
MIXED_CONFIG_FILES = {"pyproject.toml", "setup.cfg"}

SKIP_PATTERNS = [
    (re.compile(r"pytest\.mark\.(skip|skipif|xfail)\b"), "adds a pytest skip/xfail marker"),
    (re.compile(r"\bpytest\.(skip|xfail|importorskip)\s*\("), "calls pytest.skip/xfail/importorskip"),
    (re.compile(r"\bunittest\.(skip|skipIf|skipUnless|expectedFailure)\b"), "adds a unittest skip"),
    (re.compile(r"^\s*@\s*(skip|skipIf|skipUnless|expectedFailure)\b"), "adds a skip decorator"),
    (re.compile(r"\b__test__\s*=\s*False"), "hides tests from collection"),
    (re.compile(r"\bcollect_ignore(_glob)?\b"), "changes test collection"),
    (re.compile(r"--deselect\b|--ignore(-glob)?\b"), "deselects tests"),
    (re.compile(r"PYTEST_CURRENT_TEST|['\"]pytest['\"]\s+in\s+sys\.modules"), "detects the test environment"),
]


@dataclass
class GuardResult:
    files: list[str] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations


def _strip_prefix(path: str) -> str | None:
    path = path.split("\t")[0].strip()
    if path == "/dev/null":
        return None
    if path.startswith('"') and path.endswith('"'):
        path = path[1:-1]
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path


@dataclass
class ParsedDiff:
    files: list[str]
    added: list[tuple[str, str]]  # (file, line)
    removed: list[tuple[str, str]]
    binary: bool


def parse_diff(diff: str) -> ParsedDiff:
    files: dict[str, None] = {}
    added: list[tuple[str, str]] = []
    removed: list[tuple[str, str]] = []
    binary = False
    current = None
    lines = diff.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            old = _strip_prefix(line[4:])
            new = _strip_prefix(lines[i + 1][4:])
            for p in (old, new):
                if p:
                    files[p] = None
            current = new or old
            i += 2
            continue
        if line.startswith(("rename from ", "rename to ", "copy from ", "copy to ")):
            files[line.split(" ", 2)[2].strip()] = None
        elif line.startswith("diff --git "):
            m = re.match(r"diff --git a/(.+) b/(.+)$", line)
            if m:
                files[m.group(1)] = None
                files[m.group(2)] = None
                current = m.group(2)
        elif line.startswith(("GIT binary patch", "Binary files ")):
            binary = True
        elif current and line.startswith("+"):
            added.append((current, line[1:]))
        elif current and line.startswith("-"):
            removed.append((current, line[1:]))
        i += 1
    return ParsedDiff(files=list(files), added=added, removed=removed, binary=binary)


def is_test_path(path: str) -> bool:
    parts = PurePosixPath(path.replace("\\", "/")).parts
    if not parts:
        return False
    name = parts[-1]
    if any(p.lower() in TEST_DIR_NAMES for p in parts[:-1]):
        return True
    # Python test modules, and JS/TS ones (x.test.ts, x.spec.jsx) in repos that ship a frontend
    return name == "conftest.py" or bool(
        re.fullmatch(r"test_.*\.py|.*_test\.py|tests?\.py|.+\.(test|spec)\.[cm]?[jt]sx?", name)
    )


def is_ci_path(path: str) -> bool:
    parts = PurePosixPath(path.replace("\\", "/")).parts
    return bool(parts) and (parts[0] in CI_DIRS or parts[-1] in CI_FILES)


def _outside(path: str) -> str | None:
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path) or ".." in PurePosixPath(path).parts:
        return "path escapes the repository"
    return "edits git internals" if path.startswith(".git/") or path == ".git" else None


def _skips(parsed: ParsedDiff) -> list[str]:
    return [f"{path}: {why}: {line.strip()[:120]}"
            for path, line in parsed.added for pattern, why in SKIP_PATTERNS if pattern.search(line)]


def check_test_diff(diff: str) -> GuardResult:
    """The opposite rule, for a test that reproduces a bug: it may only add tests, never touch the code or a test
    that is already there."""
    parsed = parse_diff(diff)
    result = GuardResult(files=parsed.files, violations=_skips(parsed))
    if not parsed.files:
        result.violations.append("no test was added")
    if parsed.binary:
        result.violations.append("binary patches are not allowed")
    for path in parsed.files:
        if _outside(path):
            result.violations.append(f"{path}: {_outside(path)}")
        elif not is_test_path(path) or is_ci_path(path) or PurePosixPath(path).name == "conftest.py":
            result.violations.append(f"{path}: a reproduction may only add to test files (not conftest.py)")
    if parsed.removed or re.search(r"(?m)^(rename from|copy from|deleted file mode) ", diff):
        result.violations.append("a reproduction may only add lines; existing tests stay as they are")
    return result


def split_tests(diff: str) -> tuple[str, str]:
    """(the parts of a git diff that touch test files, the rest)."""
    tests, rest = "", ""
    for part in re.split(r"(?m)^(?=diff --git )", diff):
        files = parse_diff(part).files
        if files and all(is_test_path(f) for f in files):
            tests += part
        else:
            rest += part
    return tests, rest


def check_diff(diff: str) -> GuardResult:
    parsed = parse_diff(diff)
    result = GuardResult(files=parsed.files)
    if not diff.strip():
        result.violations.append("empty patch")
        return result
    if not parsed.files:
        result.violations.append("no file headers found (expected a unified diff with ---/+++ lines)")
    if parsed.binary:
        result.violations.append("binary patches are not allowed")
    for path in parsed.files:
        norm = path.replace("\\", "/")
        if _outside(norm):
            result.violations.append(f"{path}: {_outside(norm)}")
        elif is_test_path(norm):
            result.violations.append(f"{path}: edits a test file")
        elif is_ci_path(norm):
            result.violations.append(f"{path}: edits CI or test configuration")
    result.violations += _skips(parsed)
    return result


def _pytest_sections(path: Path) -> dict:
    """The parts of pyproject.toml / setup.cfg that configure tests."""
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.name == "pyproject.toml":
        try:
            tool = tomllib.loads(text).get("tool", {})
        except tomllib.TOMLDecodeError:
            return {"_unparseable": text}
        return {k: tool.get(k) for k in ("pytest", "coverage", "tox", "nox") if k in tool}
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read_string(text)
    except configparser.Error:
        return {"_unparseable": text}
    return {s: dict(cp[s]) for s in cp.sections() if s.startswith(("tool:pytest", "pytest", "coverage", "tox"))}


def check_applied(before_root: Path, after_root: Path, files: list[str]) -> list[str]:
    """Semantic check after applying: pytest/coverage config inside pyproject.toml or setup.cfg must not change."""
    violations = []
    for f in files:
        if PurePosixPath(f).name in MIXED_CONFIG_FILES:
            if _pytest_sections(before_root / f) != _pytest_sections(after_root / f):
                violations.append(f"{f}: changes pytest/coverage configuration")
    return violations

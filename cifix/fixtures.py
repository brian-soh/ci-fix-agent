"""Three tiny local repos with one known bug each, built into git repos with three commits:

    green (tests pass) -> A (the bug lands, tests fail) -> B (the human fix)

Definitions live in tests/fixtures/<name>/: fixture.toml, base/, bug/ and fix/ overlays.
"""

from __future__ import annotations

import ast
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import gitutil
from .config import PROJECT_ROOT
from .models import CauseCategory, EnvSpec

FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
FIXTURE_ENV = EnvSpec(python="3.12", install=["uv pip install 'pytest>=8,<10'"])
TEST_CMD = ["python", "-m", "pytest", "-q"]


@dataclass
class FixtureRepo:
    name: str
    path: Path
    green: str
    commit_a: str
    commit_b: str
    cause_label: CauseCategory
    expected_files: list[str]
    description: str


def fixture_names() -> list[str]:
    return sorted(p.name for p in FIXTURES_DIR.iterdir() if (p / "fixture.toml").exists())


def _overlay(src: Path, dest: Path) -> None:
    for path in src.rglob("*"):
        if path.is_file():
            target = dest / path.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            # binary copy keeps LF line endings exactly as stored
            target.write_bytes(path.read_bytes())


def build_fixture(name: str, root: Path) -> FixtureRepo:
    spec_dir = FIXTURES_DIR / name
    meta = tomllib.loads((spec_dir / "fixture.toml").read_text(encoding="utf-8"))
    repo = root / name
    gitutil.remove_tree(repo)
    gitutil.init_repo(repo)
    _overlay(spec_dir / "base", repo)
    green = gitutil.commit_all(repo, meta.get("green_message", "Initial version"), date="2026-01-01T10:00:00Z")
    for rel in meta.get("bug_delete", []):
        (repo / rel).unlink()
    _overlay(spec_dir / "bug", repo)
    commit_a = gitutil.commit_all(repo, meta["bug_message"], date="2026-01-02T10:00:00Z")
    for rel in meta.get("fix_delete", []):
        (repo / rel).unlink()
    _overlay(spec_dir / "fix", repo)
    commit_b = gitutil.commit_all(repo, meta["fix_message"], date="2026-01-03T10:00:00Z")
    return FixtureRepo(
        name=name,
        path=repo,
        green=green,
        commit_a=commit_a,
        commit_b=commit_b,
        cause_label=CauseCategory(meta["cause"]),
        expected_files=list(meta["expected_files"]),
        description=meta.get("description", ""),
    )


def hide_bug(name: str, root: Path) -> tuple[Path, str, str]:
    """The fixture as a user meets the bug: it is there, but no test covers it yet. (repo, commit, bug report)."""
    fx = build_fixture(name, root)
    meta = tomllib.loads((FIXTURES_DIR / name / "fixture.toml").read_text(encoding="utf-8"))
    gitutil.git(["checkout", "-q", fx.commit_a], fx.path)
    for node_id in meta["covering_tests"]:
        rel, test = node_id.split("::")
        lines = (fx.path / rel).read_text(encoding="utf-8").split("\n")
        node = next(n for n in ast.parse("\n".join(lines)).body if getattr(n, "name", "") == test)
        del lines[node.lineno - 1 : node.end_lineno + 2]  # with the two blank lines after it
        (fx.path / rel).write_bytes("\n".join(lines).encode())
    sha = gitutil.commit_all(fx.path, "Trim the tests", date="2026-01-02T11:00:00Z")
    return fx.path, sha, (FIXTURES_DIR / name / "report.md").read_text(encoding="utf-8")


def build_all(root: Path) -> list[FixtureRepo]:
    root.mkdir(parents=True, exist_ok=True)
    return [build_fixture(n, root) for n in fixture_names()]


def checkout(fx: FixtureRepo, rev: str, dest: Path) -> Path:
    gitutil.remove_tree(dest)
    gitutil.export_tree(fx.path, rev, dest)
    return dest

"""Open a fix PR on GitHub, inside the design's safety limits.

- Only repos on the allowlist (config `allowlist`, empty by default: every write is refused).
- Only a new branch `cifix/run-<id>`, created from the failing commit: never the default branch,
  never an existing branch, never a force-push. The PR targets the failing branch. Nothing is merged.
- At most one open cifix/ PR per failing branch, and at most `daily_pr_cap` PRs a day.
- The patch guard runs before anything is written.
- The token needs contents and pull-request write (and actions read); it comes from GITHUB_TOKEN.
"""

from __future__ import annotations

import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .. import gitutil
from ..config import Config
from ..guard import check_diff
from ..sources.github import GitHub

BRANCH_PREFIX = "cifix/"


class LiveRefused(RuntimeError):
    """A safety limit stopped the action. Nothing was written."""


def branch_for(run_id: int) -> str:
    return f"{BRANCH_PREFIX}run-{run_id}"


def require_allowed(cfg: Config, repo: str) -> None:
    allowed = {r.lower() for r in cfg.allowlist}
    if repo.lower() not in allowed:
        raise LiveRefused(
            f"{repo} is not on the allowlist (config 'allowlist' = {sorted(allowed) or 'empty'}); nothing was written"
        )


class PRLog:
    """Every PR cifix opens, for the daily cap."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS prs (ts TEXT, repo TEXT, base TEXT, branch TEXT, url TEXT)")

    def count_today(self) -> int:
        day = datetime.now(timezone.utc).date().isoformat()
        with sqlite3.connect(self.path) as db:
            (n,) = db.execute("SELECT COUNT(*) FROM prs WHERE substr(ts, 1, 10) = ?", (day,)).fetchone()
        return int(n)

    def record(self, repo: str, base: str, branch: str, url: str) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO prs VALUES (?,?,?,?,?)",
                       (datetime.now(timezone.utc).isoformat(), repo, base, branch, url))


@dataclass
class PRPlan:
    repo: str
    run_id: int
    base_branch: str  # the failing branch the PR targets
    head_branch: str  # cifix/run-<id>
    parent_sha: str  # the failing commit
    files: dict[str, bytes | None]  # path -> new content (None = deleted)


def plan_fix_pr(cfg: Config, gh: GitHub, repo: str, run_id: int, diff: str) -> PRPlan:
    """Run every safety check and compute the new file contents. Writes nothing."""
    require_allowed(cfg, repo)
    guard = check_diff(diff)
    if not guard.ok:
        raise LiveRefused("patch rejected by the guard: " + "; ".join(guard.violations))
    run = gh.run(repo, run_id)
    head_repo = (run.get("head_repository") or {}).get("full_name", "")
    if head_repo.lower() != repo.lower():
        raise LiveRefused(f"run {run_id} is from the fork {head_repo}; cifix only opens PRs against branches of {repo}")
    base = run["head_branch"]
    head = branch_for(run_id)
    if base.startswith(BRANCH_PREFIX):
        raise LiveRefused(f"run {run_id} is on a cifix branch ({base}); not stacking fix PRs")
    for pr in gh.open_pulls(repo, base=base):
        if pr.get("head", {}).get("ref", "").startswith(BRANCH_PREFIX):
            raise LiveRefused(f"an open cifix PR already targets {base}: {pr.get('html_url')}")
    if PRLog(cfg.data_dir / "live.db").count_today() >= cfg.daily_pr_cap:
        raise LiveRefused(f"daily PR cap reached ({cfg.daily_pr_cap})")
    files = apply_to_remote_files(gh, repo, run["head_sha"], diff, guard.files)
    return PRPlan(repo, run_id, base, head, run["head_sha"], files)


def apply_to_remote_files(gh: GitHub, repo: str, sha: str, diff: str, paths: list[str],
                          exact: bool = False) -> dict[str, bytes | None]:
    """Apply the diff to just the files it touches, fetched at `sha`."""
    with tempfile.TemporaryDirectory(prefix="cifix-pr-") as tmp:
        root = Path(tmp)
        for path in paths:
            content = gh.file_at(repo, path, sha)
            if content is not None:
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(content)
        gitutil.snapshot(root, "files at the failing commit")
        error = gitutil.apply_patch(root, diff, exact=exact)
        if error:
            raise LiveRefused(f"patch does not apply at {sha[:12]}: {error[:300]}")
        return {p: (root / p).read_bytes() if (root / p).exists() else None for p in paths}


def open_fix_pr(cfg: Config, gh: GitHub, repo: str, run_id: int, diff: str, title: str, body: str) -> dict:
    plan = plan_fix_pr(cfg, gh, repo, run_id, diff)
    entries = []
    for path, content in plan.files.items():
        blob = gh.create_blob(repo, content) if content is not None else None
        entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob})
    base_tree = gh.commit(repo, plan.parent_sha)["commit"]["tree"]["sha"]
    tree = gh.create_tree(repo, base_tree, entries)
    commit = gh.create_commit(repo, title, tree, plan.parent_sha)
    gh.create_branch(repo, plan.head_branch, commit)  # fails if the branch exists: never overwrites
    pr = gh.create_pull(repo, plan.head_branch, plan.base_branch, title, body)
    PRLog(cfg.data_dir / "live.db").record(repo, plan.base_branch, plan.head_branch, pr.get("html_url", ""))
    return {"url": pr.get("html_url"), "number": pr.get("number"), "branch": plan.head_branch,
            "base": plan.base_branch, "commit": commit, "files": sorted(plan.files)}


def rerun_failed(cfg: Config, gh: GitHub, repo: str, run_id: int) -> dict:
    """Re-run a run's failed jobs. Needs Actions write, which the design's token scopes don't grant."""
    require_allowed(cfg, repo)
    gh.rerun_failed_jobs(repo, run_id)
    return {"rerun_requested": True, "run_id": run_id}

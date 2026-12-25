"""Find test failures on public repos' default branches right now. Reads only: nothing is written to GitHub.

A repo counts as broken when the newest finished run of its test workflow on the default branch failed with
pytest failures. Repos that don't take outside PRs, by their GitHub setting or their written policy, are
reported but never offered as candidates.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

import httpx
from pydantic import BaseModel, Field

from ..bench.mine import pick_job, python_from_log, python_from_text
from ..bench.repos import RepoRecipe
from ..logs import trim_log
from ..sources.github import GitHub, GitHubError
from .policy import BLOCKED, policy_for

EVENTS = {"push", "schedule", "workflow_dispatch"}
WORKERS = 8  # parallel requests; well under GitHub's limit of 100


class Finding(BaseModel):
    repo: str
    state: str  # green | failing | failing_not_tests | no_recent_run | closed_to_prs | error
    note: str = ""
    policy: str = ""
    policy_note: str = ""
    run_id: int | None = None
    run_url: str = ""
    sha: str = ""
    created_at: str = ""
    red_since: str = ""  # start of the current unbroken series of failed runs, as far back as one page shows
    green_sha: str | None = None
    job_name: str = ""
    python: str | None = None
    failed_tests: list[str] = Field(default_factory=list)


def latest_state(runs: list[dict]) -> tuple[dict | None, dict | None, str]:
    """(newest finished run, last green run before it, when the current failures started). Runs newest first."""
    done = [r for r in runs if r.get("event") in EVENTS and r.get("conclusion") in ("success", "failure")]
    if not done:
        return None, None, ""
    green = next((r for r in done if r["conclusion"] == "success"), None)
    red = done[: done.index(green)] if green else done
    return done[0], green, (red[-1]["created_at"] if red else "")


def scan_repo(gh: GitHub, recipe: RepoRecipe) -> tuple[Finding, str]:
    """One repo's state, and the failing job's raw log when tests failed."""
    pol = policy_for(recipe.repo)
    f = Finding(repo=recipe.repo, state="error", policy=pol.status, policy_note=pol.note)
    meta = gh.repo(recipe.repo)
    setting = meta.get("pull_request_creation_policy") or "all"
    if meta.get("archived") or meta.get("has_pull_requests") is False or setting != "all":
        f.state, f.note = "closed_to_prs", "archived" if meta.get("archived") else f"PR setting: {setting}"
        return f, ""
    ids = {w["name"]: w["id"] for w in gh.workflows(recipe.repo)}
    f.state = "no_recent_run"
    for name in recipe.workflows:
        if name not in ids:
            f.note = f"workflow {name!r} not found"
            continue
        runs = gh.get(f"/repos/{recipe.repo}/actions/workflows/{ids[name]}/runs",
                      branch=meta["default_branch"], status="completed", per_page=50).get("workflow_runs", [])
        # a fork's pull request can come from a branch that is also called main
        runs = [r for r in runs if (r.get("head_repository") or {}).get("full_name", "").lower() == recipe.repo.lower()]
        newest, green, since = latest_state(runs)
        if newest is None:
            continue
        f.run_id, f.run_url, f.sha = newest["id"], newest.get("html_url", ""), newest["head_sha"]
        f.created_at, f.red_since, f.green_sha = newest["created_at"], since, green["head_sha"] if green else None
        if newest["conclusion"] == "success":
            f.state = "green"
            continue
        f.state = "failing_not_tests"
        job = pick_job(gh.run_jobs(recipe.repo, newest["id"]))
        if job is None:
            f.note = "no failed Linux CPython job"
            continue
        raw = gh.job_log(recipe.repo, job["id"])
        trimmed = trim_log(raw)
        f.job_name, f.note = job.get("name", ""), f"failing step: {trimmed.step_name[:80]}"
        if trimmed.failed_tests:
            f.state, f.failed_tests = "failing", trimmed.failed_tests
            f.python = python_from_text(f.job_name) or python_from_log(raw) or recipe.python
            return f, raw
    return f, ""


def scan_popular_repo(gh: GitHub, item: dict) -> tuple[Finding, str]:
    """A repo without a recipe (`item` from GitHub search): any workflow whose newest default-branch run
    failed with pytest failures. The PR setting is only looked up when there is something to report."""
    repo = item["full_name"]
    pol = policy_for(repo)
    f = Finding(repo=repo, state="no_recent_run", policy=pol.status, policy_note=pol.note)
    runs = gh.get(f"/repos/{repo}/actions/runs", branch=item["default_branch"], status="completed",
                  per_page=100).get("workflow_runs", [])
    by_workflow: dict[int, list[dict]] = {}
    for r in runs:
        if (r.get("head_repository") or {}).get("full_name", "").lower() == repo.lower():
            by_workflow.setdefault(r["workflow_id"], []).append(r)
    for rs in by_workflow.values():
        newest, green, since = latest_state(rs)
        if newest is None:
            continue
        if newest["conclusion"] == "success":
            f.state = "green" if f.state == "no_recent_run" else f.state
            continue
        f.state = "failing_not_tests"
        job = pick_job(gh.run_jobs(repo, newest["id"]))
        if job is None:
            continue
        raw = gh.job_log(repo, job["id"])
        trimmed = trim_log(raw)
        if not trimmed.failed_tests:
            continue
        meta = gh.repo(repo)
        setting = meta.get("pull_request_creation_policy") or "all"
        if meta.get("has_pull_requests") is False or setting != "all":
            f.state, f.note = "closed_to_prs", f"PR setting: {setting}"
            return f, ""
        return Finding(
            repo=repo, state="failing", policy=pol.status, policy_note=pol.note,
            note=f"{newest.get('name', '')}: {trimmed.step_name[:80]}", run_id=newest["id"],
            run_url=newest.get("html_url", ""), sha=newest["head_sha"], created_at=newest["created_at"],
            red_since=since, green_sha=green["head_sha"] if green else None, job_name=job.get("name", ""),
            python=python_from_text(job.get("name", "")) or python_from_log(raw),
            failed_tests=trimmed.failed_tests), raw
    return f, ""


def popular_repos(gh: GitHub, count: int, min_stars: int = 1000) -> list[dict]:
    """The most-starred active Python repos (GitHub search returns 1000 at most)."""
    items: list[dict] = []
    for page in range(1, (min(count, 1000) + 99) // 100 + 1):
        items += gh.get("/search/repositories", q=f"language:python stars:>={min_stars} archived:false",
                        sort="stars", order="desc", per_page=100, page=page).get("items", [])
    return items[:count]


def is_candidate(f: Finding) -> bool:
    return f.state == "failing" and f.policy != BLOCKED


def scan(items: Iterable, inspect: Callable[..., tuple[Finding, str]], name: Callable[[object], str],
         log: Callable[[str], None] = print) -> list[tuple[Finding, str]]:
    """Inspect every item, a few at a time. One repo's error is reported and doesn't end the scan."""
    def one(item) -> tuple[Finding, str]:
        try:
            return inspect(item)
        except (GitHubError, httpx.HTTPError) as exc:
            pol = policy_for(name(item))
            return Finding(repo=name(item), state="error", note=str(exc)[:160], policy=pol.status), ""

    out = []
    with ThreadPoolExecutor(WORKERS) as pool:
        for found in pool.map(one, items):
            out.append(found)
            f = found[0]
            if f.state not in ("green", "no_recent_run"):
                log(f"{f.repo:<38} {f.state:<18} {f.policy:<11} {f.created_at[:10]} {len(f.failed_tests) or ''} {f.note[:80]}")
    return out

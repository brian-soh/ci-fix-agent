"""Pure mining logic over GitHub API JSON: failure -> success pairs, job choice, Python version, cause label.

A pair is (A, B): a run of the test workflow on commit A failed and the next run on the same head
repository and branch, on a different commit B, passed. Runs are grouped by workflow, head repository
and head branch, because forks reuse branch names like main or patch-1.
"""

from __future__ import annotations

import re
from collections import defaultdict

from pydantic import BaseModel, Field

from ..models import CauseCategory

EVENTS = {"push", "pull_request"}
PYTHONS = {f"3.{m}" for m in range(9, 16)}  # python:<v>-slim images used by the sandbox


class Candidate(BaseModel):
    key: str  # repo#run_a
    repo: str
    workflow: str
    workflow_id: int
    event: str
    head_repo: str
    branch: str
    run_a: int
    sha_a: str
    started_a: str  # when A's run started: dependency resolution is pinned to this time
    run_b: int
    sha_b: str
    green_sha: str | None = None  # last green run's commit on the same branch before A
    pr_numbers: list[int] = Field(default_factory=list)
    url_a: str = ""
    # filled in by later stages
    diff_lines: int | None = None
    b_descends: bool | None = None  # False when A was amended or rebased and force-pushed
    files: list[str] = Field(default_factory=list)
    job_id: int | None = None
    job_name: str = ""
    python: str | None = None
    log_failed: list[str] = Field(default_factory=list)


def _head_repo(run: dict) -> str:
    return (run.get("head_repository") or {}).get("full_name") or ""


def find_pairs(repo: str, runs: list[dict], workflow_names: set[str] | None = None) -> list[Candidate]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in runs:
        if r.get("event") not in EVENTS or r.get("status") != "completed":
            continue
        if r.get("conclusion") not in ("success", "failure"):
            continue  # cancelled, skipped, action_required, startup_failure...
        if workflow_names and r.get("name") not in workflow_names:
            continue
        groups[(r["workflow_id"], _head_repo(r), r.get("head_branch") or "")].append(r)

    out: list[Candidate] = []
    for (workflow_id, head_repo, branch), rs in groups.items():
        rs.sort(key=lambda r: (r["created_at"], r["id"]))
        passed_shas = {r["head_sha"] for r in rs if r["conclusion"] == "success"}
        last_green = None
        for i, a in enumerate(rs):
            if a["conclusion"] == "success":
                last_green = a["head_sha"]
                continue
            if i + 1 >= len(rs):
                continue
            b = rs[i + 1]
            if b["conclusion"] != "success" or b["head_sha"] == a["head_sha"]:
                continue
            if a["head_sha"] in passed_shas:
                continue  # the same commit also passed: flaky, not a fix
            out.append(Candidate(
                key=f"{repo}#{a['id']}", repo=repo, workflow=a.get("name", ""), workflow_id=workflow_id,
                event=a["event"], head_repo=head_repo, branch=branch,
                run_a=a["id"], sha_a=a["head_sha"], started_a=a.get("run_started_at") or a["created_at"],
                run_b=b["id"], sha_b=b["head_sha"], green_sha=last_green,
                pr_numbers=[p["number"] for p in a.get("pull_requests") or [] if "number" in p],
                url_a=a.get("html_url", ""),
            ))
    out.sort(key=lambda c: c.started_a)
    return out


_VER = re.compile(r"(?<![\d.])3\.(\d{1,2})(?![\d])")
_PYVER = re.compile(r"\bpy3(\d{1,2})\b", re.I)


def python_from_text(text: str) -> str | None:
    for rx in (_VER, _PYVER):
        for m in rx.finditer(text):
            v = f"3.{int(m.group(1))}"
            if v in PYTHONS:
                return v
    return None


_SETUP_PY = re.compile(r"(?:Successfully set up CPython \(|Python version: |python-version: )(3\.\d{1,2})")


def python_from_log(raw: str) -> str | None:
    m = _SETUP_PY.search(raw[:200_000])
    if m and m.group(1) in PYTHONS:
        return m.group(1)
    return None


def _is_linux(job: dict) -> bool:
    text = " ".join([job.get("name", "")] + list(job.get("labels") or [])).lower()
    if "windows" in text or "macos" in text or "mac-" in text:
        return False
    return True


def pick_job(jobs: list[dict]) -> dict | None:
    """The failed Linux CPython job with the highest Python version in its name."""
    failed = [j for j in jobs if j.get("conclusion") == "failure" and _is_linux(j)
              and "pypy" not in j.get("name", "").lower()]
    if not failed:
        return None

    def rank(j):
        v = python_from_text(j.get("name", ""))
        return tuple(int(x) for x in v.split(".")) if v else (0, 0)

    return max(failed, key=rank)


DEP_FILES = re.compile(
    r"(^|/)(pyproject\.toml|setup\.py|setup\.cfg|requirements[^/]*\.(txt|in)|constraints[^/]*\.txt|"
    r"Pipfile(\.lock)?|poetry\.lock|uv\.lock|pdm\.lock)$"
)


def label_cause(first_failure: str, human_files: list[str]) -> CauseCategory:
    """Heuristic cause label from the failure text and the files the human fix touched."""
    if human_files and all(DEP_FILES.search(f) for f in human_files):
        return CauseCategory.DEPENDENCY
    text = first_failure
    if re.search(r"\b(ModuleNotFoundError|ImportError)\b|cannot import name", text):
        return CauseCategory.IMPORT
    if re.search(r"\b(AttributeError|TypeError|NameError)\b", text):
        return CauseCategory.TYPE_ATTR
    if re.search(r"\bAssertionError\b|^E\s+assert\b|^E\s+where\b", text, re.M):
        return CauseCategory.LOGIC
    if re.search(r"\b(ValueError|KeyError|IndexError|RuntimeError|ZeroDivisionError)\b", text):
        return CauseCategory.LOGIC
    return CauseCategory.CONFIG_ENV

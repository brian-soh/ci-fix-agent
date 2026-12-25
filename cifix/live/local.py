"""Turn a failure the scanner found into a task the agent can work on here. Reads GitHub, writes nothing to it.

There is no answer key: nobody has fixed this yet. `suite` is the part of the repo's tests to use as the
regression check when the whole suite takes hours in CI; the hand-off has to say which part that was.
"""

from __future__ import annotations

import base64
from pathlib import Path

from .. import gitutil
from ..config import Config, get_secret
from ..logs import trim_log
from ..models import EnvSpec, TaskSpec
from .scan import Finding

SAME_COMMIT = (
    "(empty: this same commit passed before. Nothing in the repository changed between the last green run and "
    "this failure, so something outside it did, most likely a new release of a dependency.)"
)


def git_auth() -> dict[str, str]:
    """Environment that lets one git command sign in to github.com with GITHUB_TOKEN, for private repositories.
    The token never appears in an argument, a URL or a config file, and git can't open a sign-in window."""
    env = {"GCM_INTERACTIVE": "never"}
    if token := get_secret("GITHUB_TOKEN"):
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env |= {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}"}
    return env


def fetch_commits(cfg: Config, repo: str, *shas: str | None) -> Path:
    """A local repository holding just these commits, without their history."""
    path = cfg.work_dir / "live" / repo.replace("/", "__")
    if not (path / ".git").exists():
        path.mkdir(parents=True, exist_ok=True)
        gitutil.git(["init", "-q"], path)
        gitutil.git(["remote", "add", "origin", f"https://github.com/{repo}.git"], path)
    for sha in filter(None, shas):
        if not gitutil.has_commit(path, sha):
            gitutil.git(["fetch", "-q", "--depth", "1", "origin", sha], path, timeout=900, env=git_auth())
    return path


def live_task(cfg: Config, f: Finding, raw_log: str, source: Path, env: EnvSpec, suite: list[str]) -> TaskSpec:
    trimmed = trim_log(raw_log, cfg.log_token_budget, cfg.chars_per_token)
    same = f.green_sha == f.sha
    diff = SAME_COMMIT if same else gitutil.diff(source, f.green_sha, f.sha) if f.green_sha else ""
    return TaskSpec(
        task_id=f"live-{f.repo.replace('/', '__')}-{f.run_id}", repo=f.repo, commit_a=f.sha, green_commit=f.green_sha,
        failing_tests=f.failed_tests, failing_step=trimmed.step_name, raw_log=raw_log, diff_from_green=diff,
        test_cmd=["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", *suite], env=env, split="live",
        meta={"url_a": f.run_url, "job": f.job_name, "red_since": f.red_since},
    )

"""Build the frozen replay benchmark: mine pairs, filter, reproduce in the sandbox, freeze tasks.

Stages, cheapest first (each candidate records the stage it reached and why it stopped):
  mined  a run of the test workflow on A failed and the next run on the same branch, on B, passed
  diff   A..B changes at most 50 lines and no test, CI or test-config file
  log    the failed Linux job's log is still available and shows pytest failures
  repro  in the sandbox the failing tests fail at A and pass at B, and the full suite at B has no
         failure that A didn't have (the scoring rule); a rerun at A decides the flaky label

Frozen tasks keep A's files as a tarball, so they don't depend on GitHub keeping the commit.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from .. import gitutil
from ..config import Config
from ..guard import check_applied, check_diff
from ..logs import trim_log
from ..models import CauseCategory, EnvSpec, TaskSpec, TestRun
from ..sandbox.docker import Sandbox
from ..sources.github import GitHub, GitHubError
from .mine import Candidate, find_pairs, label_cause, pick_job, python_from_log, python_from_text
from .repos import RepoRecipe
from .store import BenchStore

MAX_DIFF_LINES = 50
DEV_SHARE = 0.4  # 40% dev, 60% held-out test
MAX_GREEN_DIFF_CHARS = 200_000


def split_for(c: Candidate) -> str:
    """Deterministic, and the same for every task from one branch, so related tasks share a split."""
    h = hashlib.sha256(f"{c.repo}|{c.head_repo}|{c.branch}".encode()).digest()
    return "dev" if h[0] / 256 < DEV_SHARE else "test"


def task_id_for(c: Candidate) -> str:
    return f"{c.repo.replace('/', '__')}-{c.run_a}"


def _windows(since: date, until: date, days: int = 15) -> list[str]:
    out, start = [], since
    while start <= until:
        end = min(start + timedelta(days=days - 1), until)
        out.append(f"{start.isoformat()}..{end.isoformat()}")
        start = end + timedelta(days=1)
    return out


def _first_error(output: str) -> str:
    """pytest's most telling line for a run that collected nothing: an exception, a skip reason, a usage error."""
    lines = [ln.strip() for ln in output.splitlines()]
    for prefix in ("E ", "SKIPPED [", "ERROR: "):
        for ln in lines:
            if ln.startswith(prefix):
                return ln[:180]
    return ""


def _what_ran(tests: list[str], run: TestRun) -> str:
    """For tests that didn't fail: how many passed, were skipped, or weren't run at all."""
    counts = {"passed": 0, "skipped": 0, "not run": 0}
    for t in tests:
        got = {o for i, o in run.outcomes.items() if i == t or i.startswith((t + "::", t + "["))}
        got = got or {o for i, o in run.outcomes.items() if i == t.split("::", 1)[0]}  # module skipped at collection
        key = "not run" if not got else "skipped" if got & {"skipped", "xfailed"} else "passed"
        counts[key] += 1
    return ", ".join(f"{n} {k}" for k, n in counts.items() if n)


def _matches(test_id: str, ids: set[str]) -> bool:
    """A log's test id matches a sandbox id exactly, or as a file/class prefix of it."""
    return test_id in ids or any(i.startswith(test_id + "::") for i in ids)


class Builder:
    def __init__(self, cfg: Config, gh: GitHub, sandbox: Sandbox, store: BenchStore,
                 log: Callable[[str], None] = print):
        self.cfg, self.gh, self.sandbox, self.store, self.log = cfg, gh, sandbox, store, log
        self.repos_dir = cfg.work_dir / "repos"
        self.bench_dir = cfg.data_dir / "bench"
        self.remote_url = lambda repo: f"https://github.com/{repo}.git"

    # ---------------------------------------------------------------- mine
    def mine(self, recipe: RepoRecipe, since: date, until: date | None = None) -> int:
        until = until or datetime.now(timezone.utc).date()
        workflows = {w["name"]: w for w in self.gh.workflows(recipe.repo)}
        missing = [n for n in recipe.workflows if n not in workflows]
        if missing:
            self.log(f"{recipe.repo}: workflow(s) not found: {missing}; have {sorted(workflows)}")
        runs: list[dict] = []
        for name in recipe.workflows:
            if name in workflows:
                for window in _windows(since, until):
                    runs += list(self.gh.iter_workflow_runs(recipe.repo, workflows[name]["id"], window))
        added = sum(self.store.add_candidate(c) for c in find_pairs(recipe.repo, runs, set(recipe.workflows)))
        self.log(f"{recipe.repo}: {len(runs)} runs, {added} new candidate pairs")
        return added

    # ---------------------------------------------------------------- git
    def clone(self, repo: str) -> Path:
        path = self.repos_dir / repo.replace("/", "__")
        if not (path / ".git").exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            gitutil.git(["clone", "-q", "--no-checkout", self.remote_url(repo), str(path)],
                        self.repos_dir, timeout=1800)
        return path

    def ensure_commits(self, path: Path, *shas: str | None) -> list[str]:
        """Fetch commits by SHA (works for fork PR heads too). Returns the ones still missing."""
        missing = []
        for sha in filter(None, shas):
            if not gitutil.has_commit(path, sha):
                gitutil.git(["fetch", "-q", "origin", sha], path, check=False, timeout=900)
                if not gitutil.has_commit(path, sha):
                    missing.append(sha)
        return missing

    # ---------------------------------------------------------------- diff
    def check_diff(self, c: Candidate) -> str | None:
        """None if the pair passes, else the rejection reason."""
        path = self.clone(c.repo)
        if self.ensure_commits(path, c.sha_a, c.sha_b):
            return "commit not fetchable"
        # B may be an amended, force-pushed A: the design's rules are about the tree diff A..B, and a
        # rebase onto newer upstream code shows up there and is caught by the size and test-file rules
        c.b_descends = gitutil.is_ancestor(path, c.sha_a, c.sha_b)
        lines = gitutil.numstat(path, c.sha_a, c.sha_b)
        c.diff_lines = lines
        c.files = gitutil.changed_files(path, c.sha_a, c.sha_b)
        if lines == 0:
            return "empty diff"
        if lines > MAX_DIFF_LINES:
            return f"diff over {MAX_DIFF_LINES} lines"
        guard = check_diff(gitutil.diff(path, c.sha_a, c.sha_b))
        if not guard.ok:
            return "fix touches tests or CI"
        return None

    # ----------------------------------------------------------------- log
    def log_path(self, c: Candidate) -> Path:
        return self.bench_dir / "logs" / f"{c.repo.replace('/', '__')}-{c.run_a}.log"

    def fetch_log(self, c: Candidate, recipe: RepoRecipe) -> str | None:
        try:
            jobs = self.gh.run_jobs(c.repo, c.run_a)
        except GitHubError as exc:
            return f"jobs unavailable: {str(exc)[:80]}"
        if not jobs:
            return "run has no jobs (it failed before any job started)"
        job = pick_job(jobs)
        if job is None:
            return "no failed Linux CPython job"
        try:
            raw = self.gh.job_log(c.repo, job["id"])
        except GitHubError:
            return "log unavailable (expired or needs a token)"
        trimmed = trim_log(raw, self.cfg.log_token_budget, self.cfg.chars_per_token)
        if not trimmed.failed_tests:
            return "no pytest failures in the log"
        c.job_id, c.job_name = job["id"], job.get("name", "")
        c.python = python_from_text(c.job_name) or python_from_log(raw) or recipe.python
        c.log_failed = trimmed.failed_tests
        p = self.log_path(c)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(raw, encoding="utf-8")
        return None

    # --------------------------------------------------------------- repro
    def env_for(self, c: Candidate, recipe: RepoRecipe) -> EnvSpec:
        return EnvSpec(python=c.python or recipe.python, apt_packages=recipe.apt_packages,
                       install=recipe.install_for(c.job_name), exclude_newer=c.started_a,
                       test_timeout_s=recipe.test_timeout_s)

    def _tree(self, path: Path, sha: str, dest: Path) -> Path:
        gitutil.remove_tree(dest)
        gitutil.export_tree(path, sha, dest)
        return dest

    def reproduce(self, c: Candidate, recipe: RepoRecipe) -> tuple[TaskSpec | None, str]:
        path = self.clone(c.repo)
        env = self.env_for(c, recipe)
        slug = c.repo
        work = self.cfg.work_dir / "bench" / task_id_for(c)
        tree_a = self._tree(path, c.sha_a, work / "a")
        tree_b = self._tree(path, c.sha_b, work / "b")
        try:
            task, outcome = self._reproduce(c, recipe, path, env, slug, tree_a, tree_b)
            if task is None and hasattr(self.sandbox, "remove_image"):
                for tree in (tree_a, tree_b):  # one image per candidate (exclude_newer): don't keep rejects
                    self.sandbox.remove_image(slug, env, tree)
            return task, outcome
        finally:
            gitutil.remove_tree(work)

    def _run(self, slug, env, tree, cmd, select=None) -> TestRun:
        try:
            return self.sandbox.run_tests(slug, env, tree, cmd, select)
        except Exception as exc:  # image build failure and the like
            return TestRun(args=[], exit_code=-1, infra_error=str(exc)[-3000:])

    def _reproduce(self, c, recipe, path, env, slug, tree_a, tree_b) -> tuple[TaskSpec | None, str]:
        cmd = recipe.test_cmd
        # Logs also name tests from nested runs (pytest's own suite, plugin test suites) that aren't files in
        # the repo; pytest stops with exit 4 on a path that doesn't exist, so keep only the real ones.
        present = [t for t in c.log_failed if (tree_a / t.split("::", 1)[0]).is_file()]
        if not present:
            return None, "none of the log's failing tests is a file in the repo (nested or generated tests)"
        at_a = self._run(slug, env, tree_a, cmd, present)
        files = sorted({t.split("::", 1)[0] for t in present})
        if at_a.exit_code in (4, 5) and not at_a.infra_error and files != present:
            # pytest drops the whole selection when one node id can't be found (renamed or parametrized
            # differently, or its module skips itself): exit 4, or 5 under pytest-xdist. Run the files
            # instead, and still match the log's ids
            at_a = self._run(slug, env, tree_a, cmd, files)
        if at_a.infra_error:
            return None, "sandbox error at A: " + at_a.infra_error.splitlines()[-1][:200]
        if not at_a.outcomes and not at_a.collection_errors or at_a.exit_code in (4, 5):
            why = _first_error(at_a.output) or "test ids not found or setup failed"
            return None, f"nothing ran at A (exit {at_a.exit_code}): {why}"
        failing = [t for t in present if _matches(t, at_a.failed)]
        if not failing:
            return None, f"the log's failing tests don't fail at A in the sandbox ({_what_ran(present, at_a)})"
        at_b = self._run(slug, env, tree_b, cmd, failing)
        if at_b.infra_error:
            if any(m in at_b.infra_error for m in ("image build failed", "failed to build", "cifix_install")):
                # e.g. B requires a release newer than A's run (infra_error keeps only the tail of the build log)
                return None, "B's dependencies don't install as of A's run date (the fix needs a later release?)"
            return None, "sandbox error at B: " + at_b.infra_error.splitlines()[-1][:200]
        passed_b = {i for i, o in at_b.outcomes.items() if o == "passed"}
        fixed = [t for t in failing if _matches(t, passed_b) and not _matches(t, at_b.failed)]
        if not fixed:
            return None, f"B doesn't make the failing tests pass in the sandbox ({at_b.summary()[:120]})"

        full_a = self._run(slug, env, tree_a, cmd)
        full_b = self._run(slug, env, tree_b, cmd)
        for name, run in (("A", full_a), ("B", full_b)):
            if run.infra_error or run.timed_out:
                return None, f"full suite at {name}: {run.summary()[:200]}"
        new = sorted(full_b.failed - full_a.failed)
        if new:  # big suites have unrelated flaky tests: give each new failure one more chance
            again = self._run(slug, env, tree_b, cmd, new[:50])
            new = [t for t in new if again.infra_error or t not in again.outcomes or _matches(t, again.failed)]
        if new:
            # as verify counts them: failures not already failing in A's full run (not run at A counts too)
            return None, f"B fails {len(new)} test(s) that don't fail at A: {', '.join(new[:3])[:200]}"
        semantic = check_applied(tree_a, tree_b, c.files)
        if semantic:
            return None, "fix changes test configuration"

        reruns = [self._run(slug, env, tree_a, cmd, fixed) for _ in range(2)]
        flaky = any(r.infra_error is None and not all(_matches(t, r.failed) for t in fixed) for r in reruns)

        task = self._freeze(c, recipe, path, env, fixed, flaky, full_a)
        return task, "flaky" if flaky else "frozen"

    # -------------------------------------------------------------- freeze
    def _freeze(self, c: Candidate, recipe: RepoRecipe, path: Path, env: EnvSpec, failing: list[str],
                flaky: bool, full_a: TestRun) -> TaskSpec:
        raw = self.log_path(c).read_text(encoding="utf-8")
        trimmed = trim_log(raw, self.cfg.log_token_budget, self.cfg.chars_per_token)
        green = c.green_sha
        if green and self.ensure_commits(path, green):
            green = None
        if not green:
            default = gitutil.out(["rev-parse", "--abbrev-ref", "origin/HEAD"], path, check=False).strip()
            mb = gitutil.merge_base(path, c.sha_a, default) if default else None
            green = mb if mb and mb != c.sha_a else gitutil.out(["rev-parse", f"{c.sha_a}^"], path).strip()
        human_diff = gitutil.diff(path, c.sha_a, c.sha_b)
        label = CauseCategory.FLAKY if flaky else label_cause(trimmed.text, c.files)
        task = TaskSpec(
            task_id=task_id_for(c),
            repo=c.repo,
            commit_a=c.sha_a,
            green_commit=green,
            failing_tests=failing,
            failing_step=trimmed.step_name,
            raw_log=raw,
            diff_from_green=gitutil.diff(path, green, c.sha_a)[:MAX_GREEN_DIFF_CHARS],
            test_cmd=recipe.test_cmd,
            env=env,
            commit_b=c.sha_b,
            human_diff=human_diff,
            human_files=c.files,
            cause_label=label,
            split=split_for(c),
            meta={
                "run_a": c.run_a, "run_b": c.run_b, "url_a": c.url_a, "workflow": c.workflow,
                "event": c.event, "head_repo": c.head_repo, "branch": c.branch, "job": c.job_name,
                "label_source": "flaky rerun" if flaky else "heuristic", "diff_lines": c.diff_lines,
                "b_descends_from_a": c.b_descends,
                "frozen_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        trees = self.bench_dir / "trees"
        trees.mkdir(parents=True, exist_ok=True)
        (trees / f"{task.task_id}.tar.gz").write_bytes(gitutil.archive_bytes(path, c.sha_a))
        # the full run at A is the baseline every agent run compares against: cache it now
        cache = self.cfg.work_dir / "tasks" / task.task_id / "baseline_full.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        key = {"commit": task.commit_a, "cmd": task.test_cmd, "env": task.env.key()}
        cache.write_text(json.dumps({"key": key, "run": full_a.model_dump()}), encoding="utf-8")
        self.store.save_task(task)
        return task

    # ---------------------------------------------------------------- smoke
    def smoke(self, recipe: RepoRecipe) -> dict:
        """Run a repo's full suite at its default branch head with the recipe: is the recipe right?"""
        path = self.clone(recipe.repo)
        gitutil.git(["fetch", "-q", "origin"], path, check=False, timeout=900)
        sha = gitutil.out(["rev-parse", "origin/HEAD"], path).strip()
        tree = self._tree(path, sha, self.cfg.work_dir / "bench" / f"smoke-{recipe.repo.replace('/', '__')}")
        env = EnvSpec(python=recipe.python, apt_packages=recipe.apt_packages, install=recipe.install,
                      test_timeout_s=recipe.test_timeout_s)
        try:
            run = self._run(recipe.repo, env, tree, recipe.test_cmd)
            if hasattr(self.sandbox, "remove_image"):  # a head-of-branch image is never reused by a task
                self.sandbox.remove_image(recipe.repo, env, tree)
        finally:
            gitutil.remove_tree(tree)
        reported = pytest_counts(run.output)
        counts = run.counts
        agree = bool(reported) and all(counts.get(k, 0) == v for k, v in reported.items()
                                       if k in ("passed", "failed", "skipped", "xfailed", "xpassed"))
        ok = not run.infra_error and not run.timed_out and agree and not run.failed
        log_path = self.cfg.data_dir / "bench" / "smoke" / f"{recipe.repo.replace('/', '__')}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(f"{recipe.repo} @ {sha}\n{run.summary()}\n\n{run.infra_error or ''}\n{run.output}",
                            encoding="utf-8")
        return {"repo": recipe.repo, "sha": sha[:12], "ok": ok, "summary": run.summary(),
                "pytest_says": reported, "plugin_agrees": agree, "seconds": round(run.duration_s),
                "error": "" if ok else str(log_path), "failed": sorted(run.failed)[:10]}

    # ----------------------------------------------------------- pipeline
    def advance(self, recipes: list[RepoRecipe], stages: set[str], max_tasks: int) -> None:
        """Move pending candidates through the requested stages, round-robin over repos for repro."""
        by_repo = {r.repo: r for r in recipes}
        for stage, fn in (("diff", self._stage_diff), ("log", self._stage_log)):
            if stage not in stages:
                continue
            prev = "mined" if stage == "diff" else "diff"
            for c in self.store.candidates(stage=prev, status="pending" if prev == "mined" else "ok"):
                if c.repo in by_repo:
                    fn(c, by_repo[c.repo])
        if "repro" in stages:
            self._stage_repro(by_repo, max_tasks)

    def _stage_diff(self, c: Candidate, recipe: RepoRecipe) -> None:
        try:
            reason = self.check_diff(c)
        except gitutil.GitError as exc:
            reason = f"git error: {str(exc)[:120]}"
        self.store.update_candidate(c, "diff", "rejected" if reason else "ok", reason or "")

    def _stage_log(self, c: Candidate, recipe: RepoRecipe) -> None:
        reason = self.fetch_log(c, recipe)
        self.store.update_candidate(c, "log", "rejected" if reason else "ok", reason or "")

    def _stage_repro(self, by_repo: dict[str, RepoRecipe], max_tasks: int) -> None:
        frozen = [t for t in self.store.tasks() if t.cause_label != CauseCategory.FLAKY]
        per_repo: dict[str, int] = {}
        for t in frozen:
            per_repo[t.repo] = per_repo.get(t.repo, 0) + 1
        queues = {repo: self.store.candidates(stage="log", status="ok", repo=repo) for repo in by_repo}
        while len(frozen) < max_tasks and any(queues.values()):
            for repo, queue in queues.items():
                if not queue:
                    continue
                c = queue.pop(0)
                recipe = by_repo[repo]
                if per_repo.get(repo, 0) >= recipe.max_tasks:
                    queue.clear()
                    continue
                self.log(f"reproducing {c.key} ({c.diff_lines} lines, {len(c.log_failed)} failing in log)")
                task, outcome = self.reproduce(c, recipe)
                self.store.update_candidate(c, "repro", "ok" if task else "rejected", outcome)
                self.log(f"  -> {outcome}")
                if task and task.cause_label != CauseCategory.FLAKY:
                    frozen.append(task)
                    per_repo[repo] = per_repo.get(repo, 0) + 1
                if len(frozen) >= max_tasks:
                    return


_COUNT = re.compile(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b")


def pytest_counts(output: str) -> dict[str, int]:
    """Counts from pytest's final summary line, e.g. '3 failed, 120 passed, 2 skipped in 4.1s'."""
    for line in reversed(output.strip().splitlines()[-15:]):
        found = _COUNT.findall(line)
        if found and (" in " in line or "no tests ran" in line):
            out: dict[str, int] = {}
            for n, kind in found:
                kind = "error" if kind.startswith("error") else kind
                out[kind] = out.get(kind, 0) + int(n)
            return out
    return {}

"""cifix command line.

  cifix doctor                      check Docker, keys, spend
  cifix sandbox-check               milestone 1: red on each bug commit, green on its fix
  cifix diagnose --fixture NAME     milestone 2: structured diagnosis (paid)
  cifix fix --fixture NAME          milestone 3: diagnose, patch, verify, retry (paid)
  cifix issue REPO --number N       turn a bug report into a tested fix and a PR draft (paid)
  cifix open-pr CHANGE.json         check that draft; --post opens the PR
  cifix respond CHANGE.json         draft answers to the PR's review comments (paid); --post sends the draft
  cifix guard FILE.diff             run the patch guard on a diff
  cifix spend                       paid API spend so far
  cifix bench build                 milestone 4: mine, filter, reproduce and freeze benchmark tasks
  cifix bench smoke                 check each repo's recipe at its default branch (free)
  cifix bench status                the mining funnel and the frozen task set
  cifix bench run --set dev         run the full loop (or --config baseline) over a split (paid)
  cifix mcp                         the MCP server, on stdio
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer

from .config import Config, get_secret, load_config
from .cost import Ledger
from .sandbox.docker import Sandbox, docker_available

app = typer.Typer(add_completion=False, no_args_is_help=True, help="CI Fix Agent")


def _cfg(model: str | None = None, attempts: int | None = None, effort: str | None = None) -> Config:
    return load_config(model=model, attempt_budget=attempts, effort=effort)


def _require_docker() -> None:
    ok, msg = docker_available()
    if not ok:
        typer.echo(f"Docker is not available: {msg}", err=True)
        raise typer.Exit(2)


def _agent(cfg: Config):
    from .agent.client import AnthropicModel
    from .agent.loop import Agent

    key = get_secret("ANTHROPIC_API_KEY")
    if not key:
        typer.echo("ANTHROPIC_API_KEY is not set.", err=True)
        raise typer.Exit(2)
    ledger = Ledger(cfg.spend_db, cfg.spend_cap_usd)
    typer.echo(f"Spend so far ${ledger.total():.2f} of ${cfg.spend_cap_usd:.2f} cap; model {cfg.model}")
    reviewer = AnthropicModel(cfg.model_copy(update={"model": cfg.review_model}), key) if cfg.review_model else None
    return Agent(cfg, AnthropicModel(cfg, key), ledger, Sandbox(cfg.sandbox), reviewer)


def _model_check(key: str, model: str) -> str:
    import anthropic

    try:
        info = anthropic.Anthropic(api_key=key, max_retries=1).models.retrieve(model)
    except anthropic.APIStatusError as exc:
        return f"FAILED - HTTP {exc.status_code} {type(exc).__name__}"
    except anthropic.APIConnectionError as exc:
        return f"FAILED - cannot reach the API ({type(exc).__name__})"
    return f"ok - {getattr(info, 'display_name', None) or info.id}"


def _github_check(token: str) -> str:
    from .sources.github import GitHub, GitHubError

    gh = GitHub(token)
    try:
        core = gh.rate_limit()
    except GitHubError as exc:
        return f"FAILED - {str(exc)[:120]}"
    finally:
        gh.close()
    return f"ok - {core['remaining']}/{core['limit']} requests left this hour"


@app.command()
def doctor() -> None:
    """Check prerequisites."""
    cfg = _cfg()
    ok, msg = docker_available()
    typer.echo(f"docker:            {'ok' if ok else 'MISSING'} - {msg}")
    typer.echo(f"python:            {sys.version.split()[0]}")
    key = get_secret("ANTHROPIC_API_KEY")
    typer.echo(f"ANTHROPIC_API_KEY: {'set' if key else 'not set'}")
    if key:
        # Model lookups are free: they prove the key works and the models are available to it.
        for model in dict.fromkeys([cfg.model, "claude-opus-5-5"]):
            typer.echo(f"  {model + ':':<17}{_model_check(key, model)}")
    token = get_secret("GITHUB_TOKEN")
    typer.echo(f"GITHUB_TOKEN:      {'set' if token else 'not set'}")
    if token:
        typer.echo(f"  {'rate limit:':<17}{_github_check(token)}")
    ledger = Ledger(cfg.spend_db, cfg.spend_cap_usd)
    typer.echo(f"spend:             ${ledger.total():.2f} of ${cfg.spend_cap_usd:.2f} cap")


@app.command()
def spend() -> None:
    """Show paid API spend by purpose."""
    cfg = _cfg()
    ledger = Ledger(cfg.spend_db, cfg.spend_cap_usd)
    for purpose, calls, cost in ledger.by_purpose():
        typer.echo(f"{purpose:<40} {calls:>5} calls  ${cost:.4f}")
    typer.echo(f"total ${ledger.total():.4f} of ${cfg.spend_cap_usd:.2f}")


@app.command()
def guard(diff_file: Path) -> None:
    """Run the patch guard on a diff file."""
    from .guard import check_diff

    result = check_diff(diff_file.read_text(encoding="utf-8"))
    typer.echo(json.dumps({"ok": result.ok, "files": result.files, "violations": result.violations}, indent=1))
    raise typer.Exit(0 if result.ok else 1)


@app.command("sandbox-check")
def sandbox_check(fixture: list[str] = typer.Option(None, help="Fixture name(s); default all")) -> None:
    """Milestone 1: run_tests is red on each bug commit and green on its fix commit."""
    from .fixtures import FIXTURE_ENV, TEST_CMD, checkout, fixture_names
    from .tasks import fixture_root, load_fixture

    _require_docker()
    cfg = _cfg()
    sandbox = Sandbox(cfg.sandbox)
    all_ok = True
    for name in fixture or fixture_names():
        fx = load_fixture(name, cfg)
        row = []
        for label, rev, want_red in (("bug", fx.commit_a, True), ("fix", fx.commit_b, False)):
            tree = checkout(fx, rev, fixture_root(cfg) / "trees" / f"{name}-{label}")
            run = sandbox.run_tests(f"fixture:{name}", FIXTURE_ENV, tree, TEST_CMD)
            red = bool(run.failed) or run.exit_code != 0
            ok = (red == want_red) and not run.infra_error
            all_ok &= ok
            row.append(f"{label} {'red' if red else 'green'} ({run.summary()}){'' if ok else '  <-- UNEXPECTED'}")
        typer.echo(f"{name:<10} " + " | ".join(row))
    raise typer.Exit(0 if all_ok else 1)


def _fixture_context(name: str, cfg: Config, sandbox: Sandbox):
    from .agent.context import prepare
    from .tasks import fixture_task, load_fixture

    fx = load_fixture(name, cfg)
    task = fixture_task(fx, sandbox, cfg)
    return task, prepare(task, fx.path, sandbox, cfg)


@app.command()
def diagnose(fixture: str = typer.Option(..., help="Fixture name"),
             model: str = typer.Option(None), effort: str = typer.Option(None)) -> None:
    """Milestone 2: structured diagnosis with read-only tools (paid API call)."""
    from .scoring import score

    _require_docker()
    cfg = _cfg(model=model, effort=effort)
    agent = _agent(cfg)
    task, ctx = _fixture_context(fixture, cfg, agent.sandbox)
    result = score(agent.run(ctx, stop_after_diagnosis=True), task)
    typer.echo(json.dumps(
        {
            "task": task.task_id,
            "diagnosis": result.diagnosis.model_dump(mode="json") if result.diagnosis else None,
            "names_right_file": result.diagnosis_file_hit,
            "cause_match": result.cause_match,
            "status": result.status,
            "error": result.error,
            "cost_usd": round(result.usage.cost_usd, 4),
            "seconds": result.wall_seconds,
        },
        indent=1,
    ))


@app.command()
def fix(fixture: str = typer.Option(..., help="Fixture name"),
        baseline: bool = typer.Option(False, help="Single attempt, no tools"),
        attempts: int = typer.Option(None), model: str = typer.Option(None),
        effort: str = typer.Option(None)) -> None:
    """Milestone 3: diagnose, patch, guard, verify, retry (paid API calls)."""
    from .scoring import score

    _require_docker()
    cfg = _cfg(model=model, attempts=attempts, effort=effort)
    agent = _agent(cfg)
    task, ctx = _fixture_context(fixture, cfg, agent.sandbox)
    result = agent.run_baseline(ctx) if baseline else agent.run(ctx)
    result = score(result, task)
    out = cfg.results_dir / "adhoc" / f"{task.task_id}-{result.config}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result.model_dump_json(indent=1), encoding="utf-8")
    for a in result.attempts:
        typer.echo(f"attempt {a.attempt}: {'GREEN' if a.passed else 'red'} - {a.reason[:200]}")
    typer.echo(f"{task.task_id}: {result.status}  attempts={len(result.attempts)}  "
               f"cost=${result.usage.cost_usd:.4f}  time={result.wall_seconds:.0f}s  -> {out}")


def _agent_for_issues(model: str | None, review_model: str | None):
    from .agent.issue import FEATURES

    _require_docker()
    cfg = _cfg(model=model)
    cfg.features = list(FEATURES)
    cfg.review_model = review_model or cfg.review_model
    return cfg, _agent(cfg)


def _issue_source(cfg: Config, repo: str, sha: str | None) -> tuple[Path, str, str]:
    """(local git repository, commit, bug report if the repo is a fixture)."""
    if repo.startswith("fixture:"):
        from .fixtures import hide_bug

        path, at, report = hide_bug(repo.removeprefix("fixture:"), cfg.work_dir / "issue-fixtures")
        if sha and sha != at:
            raise typer.BadParameter(f"the fixture has changed since this draft ({sha[:12]} -> {at[:12]})")
        return path, at, report
    from .live.local import fetch_commits
    from .sources.github import GitHub

    if not sha:
        gh = GitHub()
        sha = gh.commit(repo, gh.default_branch(repo))["sha"]
    return fetch_commits(cfg, repo, sha), sha, ""


@app.command()
def issue(repo: str = typer.Argument(..., help="owner/name, or fixture:pricing"),
          number: int = typer.Option(None, help="GitHub issue to fix"),
          report: Path = typer.Option(None, help="Or a text file: title on the first line, then the report"),
          python: str = typer.Option("3.12"),
          install: list[str] = typer.Option(None, help="Install step(s); default: the project with its test dependencies"),
          test_cmd: str = typer.Option("python -m pytest -q", help="How to run the whole suite"),
          model: str = typer.Option(None), review_model: str = typer.Option(None)) -> None:
    """Reproduce a reported bug as a failing test, fix it, prove it, and draft the PR (paid). Posts nothing."""
    import shlex

    from .agent.issue import BugReport, run_issue
    from .bench.repos import recipe_for
    from .fixtures import FIXTURE_ENV
    from .models import EnvSpec
    from .sandbox.docker import GENERIC_INSTALL
    from .sources.github import GitHub

    cfg, agent = _agent_for_issues(model, review_model)
    source, sha, text = _issue_source(cfg, repo, None)
    if number:
        data = GitHub().issue(repo, number)
        if "pull_request" in data:
            raise typer.BadParameter(f"{number} is a pull request, not an issue")
        title, body = data["title"], data.get("body") or ""
    else:
        text = report.read_text(encoding="utf-8") if report else text
        if not text.strip():
            raise typer.BadParameter("give --number or --report")
        title, _, body = text.strip().partition("\n")
    env, command = EnvSpec(python=python, install=install or list(GENERIC_INSTALL)), shlex.split(test_cmd)
    if repo.startswith("fixture:"):
        env = FIXTURE_ENV
    elif not install:
        try:
            recipe = recipe_for(repo)
            env = EnvSpec(python=recipe.python, apt_packages=recipe.apt_packages, install=recipe.install,
                          test_timeout_s=recipe.test_timeout_s)
            command = recipe.test_cmd
        except KeyError:
            pass
    bug = BugReport(repo=repo, number=number, title=title, body=body)
    result = run_issue(cfg, agent, bug, source, sha, env, command, log=typer.echo)
    out = cfg.data_dir / "issues" / bug.slug
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(result.model_dump_json(indent=1), encoding="utf-8")
    typer.echo(f"{result.status}, ${result.cost_usd:.3f}")
    change = result.change
    if change is None:
        why = result.reproduction.reason
        if result.fix:
            declined = result.fix.declined
            why = f"{declined.reason}: {declined.evidence}" if declined else result.fix.error or "no attempt passed"
        typer.echo(why)
        raise typer.Exit(1)
    path = out / "change.json"
    path.write_text(change.model_dump_json(indent=1), encoding="utf-8")
    (out / "change.diff").write_bytes(change.diff.encode("utf-8"))
    typer.echo(f"\n{change.message}\n\n{'-' * 72}\n{change.body}\n{'-' * 72}\n{change.diff}")
    for p in change.problems:
        typer.echo(f"problem: {p}")
    for n in change.notes:
        typer.echo(f"note: {n}")
    typer.echo(f"Nothing was posted. Draft: {path}")


@app.command("open-pr")
def open_pr(change_file: Path, post: bool = typer.Option(False, help="Really push the branch and open the PR")) -> None:
    """Check a drafted change against the PR rules; with --post, open the PR."""
    from .agent.issue import Change
    from .live.github_app import LiveRefused
    from .live.policy import policy_for
    from .live.pull_request import check_can_open, open_issue_pr
    from .sources.github import GitHub

    cfg = _cfg()
    change = Change.model_validate_json(change_file.read_text(encoding="utf-8"))
    gh = GitHub()
    try:
        base = check_can_open(cfg, gh, change)
        policy = policy_for(change.repo)
        typer.echo(f"{change.repo}: {change.branch} -> {base}\npolicy: {policy.status}, {policy.note}\n\n{change.title}\n\n{change.body}")
        if not post:
            typer.echo("\nNothing was posted. Add --post to open this PR.")
            return
        opened, url = open_issue_pr(cfg, gh, change)
    except LiveRefused as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(1) from exc
    change_file.write_text(opened.model_dump_json(indent=1), encoding="utf-8")
    typer.echo(f"\nOpened {url}")


@app.command()
def respond(change_file: Path,
            comments: Path = typer.Option(None, help="Read the comments from this JSON file, not from GitHub"),
            post: bool = typer.Option(False, help="Send the draft that the last run without --post made"),
            model: str = typer.Option(None), review_model: str = typer.Option(None)) -> None:
    """Draft an answer to every new review comment, with the edits they need (paid); --post sends that draft."""
    from pydantic import TypeAdapter

    from .agent.issue import Change
    from .agent.respond import Comment, Round
    from .agent.respond import respond as draft_answers
    from .live.github_app import LiveRefused
    from .live.pull_request import post_round, read_comments
    from .sources.github import GitHub

    change = Change.model_validate_json(change_file.read_text(encoding="utf-8"))
    draft_file = change_file.with_name("round.json")
    try:
        if post:
            if comments:
                raise typer.BadParameter("--post sends answers to comments on GitHub, not to a file's")
            cfg = _cfg()
            draft = Round.model_validate_json(draft_file.read_text(encoding="utf-8"))
            done = post_round(cfg, GitHub(), change, draft,
                              lambda c: change_file.write_text(c.model_dump_json(indent=1), encoding="utf-8"))
            draft_file.unlink()
            typer.echo("\n".join(done))
            return
        cfg = _cfg()
        if comments:
            found, notes = TypeAdapter(list[Comment]).validate_json(comments.read_bytes()), []
        else:
            found, notes = read_comments(cfg, GitHub(), change)
    except LiveRefused as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(1) from exc
    for n in notes:
        typer.echo(n)
    if not found:
        typer.echo("No new comments.")
        return
    cfg, agent = _agent_for_issues(model, review_model)
    source, _, _ = _issue_source(cfg, change.repo, change.base_sha)
    out = draft_answers(cfg, agent, change, source, found)
    draft_file.write_text(out.model_dump_json(indent=1), encoding="utf-8")
    typer.echo(f"{out.status}, ${out.usage.cost_usd:.3f} {out.error or ''}")
    by_key = {c.key: c for c in found}
    for a in out.answers:
        typer.echo(f"\n{a.comment} {by_key[a.comment].author}: {by_key[a.comment].body}\n-> {a.outcome}: {a.reply}")
    if out.diff:
        typer.echo(f"\n{out.message}\n\n{out.diff}")
    for p in out.problems:
        typer.echo(f"problem: {p}")
    typer.echo(f"\nNothing was posted. Draft: {draft_file}")


bench_app = typer.Typer(no_args_is_help=True, help="Replay benchmark: build the task set, run the agent on it.")
app.add_typer(bench_app, name="bench")


def _recipes(repo: list[str] | None):
    from .bench.repos import RECIPES, recipe_for

    return [recipe_for(r) for r in repo] if repo else list(RECIPES)


@bench_app.command("build")
def bench_build(
    repo: list[str] = typer.Option(None, help="Repo(s) to use (default: the 10 in bench/repos.py)"),
    stage: list[str] = typer.Option(None, help="Stages to run: mine, diff, log, repro (default all)"),
    since_days: int = typer.Option(90, help="Mine runs from the last N days (logs expire after 90)"),
    max_tasks: int = typer.Option(50, help="Stop reproducing once this many non-flaky tasks are frozen"),
) -> None:
    """Mine failure->fix pairs, filter them, reproduce them in the sandbox and freeze tasks."""
    from datetime import datetime, timedelta, timezone

    from .bench.build import Builder
    from .bench.store import BenchStore
    from .sources.github import GitHub

    stages = set(stage or ["mine", "diff", "log", "repro"])
    cfg = _cfg()
    gh = GitHub()
    if not gh.authenticated:
        if "log" in stages:
            typer.echo("GITHUB_TOKEN is not set: job logs can't be downloaded without one "
                       "(mine and diff work without it: --stage mine --stage diff).", err=True)
            raise typer.Exit(2)
        typer.echo("no GITHUB_TOKEN: unauthenticated, 60 API requests an hour")
    if "repro" in stages:
        _require_docker()
    builder = Builder(cfg, gh, Sandbox(cfg.sandbox), BenchStore(cfg.bench_db), log=typer.echo)
    recipes = _recipes(repo)
    if "mine" in stages:
        since = (datetime.now(timezone.utc) - timedelta(days=since_days)).date()
        for recipe in recipes:
            builder.mine(recipe, since)
    builder.advance(recipes, stages, max_tasks)
    _print_status(BenchStore(cfg.bench_db))


def _print_status(store) -> None:
    from collections import Counter

    rows: dict[str, Counter] = {}
    for repo, stage, status, n in store.funnel():
        rows.setdefault(repo, Counter())[f"{stage}:{status}"] += n
    order = ["mined:pending", "diff:rejected", "diff:ok", "log:rejected", "log:ok", "repro:rejected", "repro:ok"]
    typer.echo(f"{'repo':<32}" + "".join(f"{k:>15}" for k in order))
    for repo, counts in sorted(rows.items()):
        typer.echo(f"{repo:<32}" + "".join(f"{counts.get(k, 0):>15}" for k in order))
    tasks = store.tasks()
    by_split = Counter((t.split, t.cause_label.value if t.cause_label else "?") for t in tasks)
    flaky = sum(1 for t in tasks if t.cause_label and t.cause_label.value == "flaky_test")
    typer.echo(f"\nfrozen tasks: {len(tasks)} ({flaky} flaky)  "
               f"dev {sum(1 for t in tasks if t.split == 'dev')}  test {sum(1 for t in tasks if t.split == 'test')}")
    for (split, label), n in sorted(by_split.items()):
        typer.echo(f"  {split:<5} {label:<28} {n}")


@bench_app.command("smoke")
def bench_smoke(repo: list[str] = typer.Option(None, help="Repo(s); default the 10 in bench/repos.py")) -> None:
    """Check each repo's recipe: its full suite at the default branch head should pass in the sandbox,
    and the outcome counts cifix records should match pytest's own summary line. Free (no API)."""
    from .bench.build import Builder
    from .bench.store import BenchStore
    from .sources.github import GitHub

    _require_docker()
    cfg = _cfg()
    builder = Builder(cfg, GitHub(), Sandbox(cfg.sandbox), BenchStore(cfg.bench_db), log=typer.echo)
    for recipe in _recipes(repo):
        try:
            r = builder.smoke(recipe)
        except Exception as exc:  # one repo's trouble (a clone, a file Windows won't read) shouldn't end the batch
            typer.echo(f"FAIL {recipe.repo:<30} {type(exc).__name__}: {str(exc)[:200]}")
            continue
        mark = "ok  " if r["ok"] else "FAIL"
        typer.echo(f"{mark} {r['repo']:<30} {r['summary']:<55} {r['seconds']:>5}s  pytest: {r['pytest_says']}"
                   + (f"\n     failed: {r['failed']}" if r["failed"] else "")
                   + (f"\n     full output: {r['error']}" if r["error"] else ""))


@bench_app.command("status")
def bench_status(reasons: bool = typer.Option(False, help="Also list rejection reasons")) -> None:
    """Show the mining funnel per repo and the frozen task set."""
    from .bench.store import BenchStore

    store = BenchStore(_cfg().bench_db)
    _print_status(store)
    if reasons:
        typer.echo("\nrejections:")
        for stage, reason, n in store.reasons():
            typer.echo(f"  {n:>4}  {stage:<6} {reason[:100]}")
    runs = store.run_names()
    if runs:
        typer.echo("\nruns:")
        for name, n in runs:
            typer.echo(f"  {name}: {n} results")


@bench_app.command("run")
def bench_run(
    set_: str = typer.Option(..., "--set", help="dev or test"),
    config: str = typer.Option("full", help="full (the loop) or baseline (one attempt, no tools)"),
    model: str = typer.Option(None), attempts: int = typer.Option(None), effort: str = typer.Option(None),
    limit: int = typer.Option(None, help="Only the first N tasks (a partial run writes no RESULTS.md entry)"),
    task: list[str] = typer.Option(None, help="Only these task ids"),
    name: str = typer.Option(None, help="Run name (default derived from the settings; reuse it to resume)"),
    feature: list[str] = typer.Option(None, help="Loop variant to switch on (repeatable)"),
    review_model: str = typer.Option(None, help="Model that reviews patches with --feature review"),
    rep: int = typer.Option(1, help="Repeat number: 2, 3, ... reruns the same settings as a separate run"),
    final: bool = typer.Option(False, "--final", help="Required with --set test: the one held-out run"),
) -> None:
    """Run the agent over a split and write per-task JSON, a summary (Markdown + CSV) and RESULTS.md."""
    from .bench.run import other_final_runs, run_bench, run_name_for
    from .bench.store import BenchStore
    from .report import markdown_table, summary_row

    if set_ not in ("dev", "test"):
        raise typer.BadParameter("--set must be dev or test")
    cfg = _cfg(model=model, attempts=attempts, effort=effort)
    cfg.features = list(feature or cfg.features)
    cfg.review_model = review_model or cfg.review_model
    store = BenchStore(cfg.bench_db)
    name = name or run_name_for(cfg, set_, config, rep)
    if set_ == "test":
        # the held-out set is run once per configuration and model, whole, for the final table
        if not final:
            typer.echo("The test set is held out: it runs once, for the final table. Add --final.", err=True)
            raise typer.Exit(2)
        if limit is not None or task:
            typer.echo("A test-set run can't be partial (no --limit or --task).", err=True)
            raise typer.Exit(2)
        others = other_final_runs(cfg, store, config, name)
        if others:
            typer.echo(f"There is already a test-set run for {config} on {cfg.model}: {others}. Not running another.",
                       err=True)
            raise typer.Exit(2)
    _require_docker()
    agent = _agent(cfg)
    summary = run_bench(cfg, store, agent, set_, config, name=name, limit=limit,
                        task_ids=task or None, log=typer.echo)
    from .agent import prompts

    typer.echo("\n" + markdown_table([summary_row(config, summary, cfg.model, prompts.PROMPT_VERSION)]))
    typer.echo(f"total cost ${summary['total_cost_usd']:.2f}; results in {cfg.results_dir / summary['run']}")


@app.command("scan")
def scan_cmd(top: int = typer.Option(0, help="Scan the N most-starred Python repos instead of the ones with recipes")) -> None:
    """Find public repos whose default branch fails tests right now. Reads GitHub only; costs nothing."""
    import json

    from .bench.repos import RECIPES
    from .live.scan import is_candidate, popular_repos, scan, scan_popular_repo, scan_repo
    from .sources.github import GitHub

    cfg = _cfg()
    gh = GitHub()
    if top:
        items = popular_repos(gh, top)
        found = scan(items, lambda i: scan_popular_repo(gh, i), lambda i: i["full_name"], log=lambda m: None)
    else:
        found = scan(RECIPES, lambda r: scan_repo(gh, r), lambda r: r.repo, log=lambda m: None)
    out = cfg.data_dir / "live"
    out.mkdir(parents=True, exist_ok=True)
    (out / (f"popular-{top}.json" if top else "scan.json")).write_text(
        json.dumps([f.model_dump() for f, _ in found], indent=1), encoding="utf-8")
    failing = [(f, raw) for f, raw in found if f.state == "failing"]
    for f, raw in failing:
        (out / f"{f.repo.replace('/', '__')}-{f.run_id}.log").write_text(raw, encoding="utf-8")
        typer.echo(f"{f.repo} [{f.policy if is_candidate(f) else 'NOT ELIGIBLE'}: {f.policy_note}]\n  {f.run_url}\n"
                   f"  red since {f.red_since[:10]}, {len(f.failed_tests)} failing, first: {f.failed_tests[0][:120]}")
    errors = sum(f.state == "error" for f, _ in found)
    typer.echo(f"{len(found)} repos: {len(failing)} fail tests on the default branch, {errors} could not be read. "
               "Before working on one, check for an open issue or PR and re-read the repo's rules.")


@app.command()
def mcp() -> None:
    """Run the cifix MCP server on stdio."""
    from .mcp_server import main

    main()


if __name__ == "__main__":
    app()

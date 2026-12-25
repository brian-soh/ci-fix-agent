"""From a bug report to a change that is ready to open as a PR. Nothing here writes to GitHub.

1. reproduce: the agent may only add a test. It counts when it fails, twice, on the unchanged code, and a fresh
   reviewer who sees only the report agrees that it tests the reported bug. Then the test is fixed in place.
2. fix: the normal loop (agent/loop.py) with that test as the failing test. It can't edit the test.
3. confirm: the test passes, the rest of the suite is no worse, and the reviewer has read the patch.
4. describe: the commit message and PR text, checked against Google's rules and against the diff.
"""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

from pydantic import BaseModel, Field

from .. import gitutil
from ..config import Config
from ..guard import check_test_diff, is_ci_path, is_test_path, parse_diff
from ..logs import as_actions_log
from ..models import EnvSpec, Review, TaskResult, TaskSpec, TestRun
from ..sandbox.docker import SandboxError
from ..standards import check_code, check_message, check_size
from . import prompts
from .context import TaskContext, prepare
from .loop import Agent
from .stage import Finish, Stage, ask_json, escaped, run_stage, untrusted, visible_text
from .tools import _obj, ToolBox, tool_defs, truncate
from .verify import describe_run

FEATURES = ["worktree", "honest", "review", "google"]
PROMPTS = {"system_tree": "system_issue", "diagnose": "diagnose_issue"}
SIGNATURE = "Written by CI Fix Agent, an AI agent. The test results above come from its test runner, not from the model."


class BugReport(BaseModel):
    repo: str  # owner/name, or fixture:<name>
    number: int | None = None
    title: str
    body: str = ""

    @property
    def text(self) -> str:
        return f"{visible_text(self.title)}\n\n{visible_text(self.body)}".strip()

    @property
    def slug(self) -> str:
        return re.sub(r"[^\w.-]+", "__", self.repo) + (f"-{self.number}" if self.number else "-report")


class Reproduction(Stage):
    status: str = "not_reproduced"  # reproduced | not_reproduced | declined
    diff: str = ""
    tests: list[str] = Field(default_factory=list)  # node IDs that fail on the unchanged code
    output: str = ""  # of the failing run
    explanation: str = ""
    reason: str = ""  # why there is no reproduction
    attempts: list[str] = Field(default_factory=list)  # what was wrong with each rejected one


class Change(BaseModel):
    """Everything needed to open the PR, and later to answer comments on it. Built here, posted by cifix.live."""

    repo: str
    issue: int | None = None
    report: str
    base_sha: str
    branch: str
    env: EnvSpec
    test_cmd: list[str]
    tests: list[str]  # fail without the change, pass with it
    test_diff: str
    fix_diff: str
    diff: str  # both
    message: str
    prose: str  # the part of the PR text that the model wrote
    body: str  # the whole PR text
    already_failing: list[str] = Field(default_factory=list)  # tests that fail here without the change, for other reasons
    suite_seconds: float = 0.0
    review: Review | None = None
    problems: list[str] = Field(default_factory=list)  # anything here blocks opening the PR
    notes: list[str] = Field(default_factory=list)
    pr: int | None = None
    head_sha: str | None = None

    @property
    def title(self) -> str:
        return self.message.split("\n", 1)[0]

    @property
    def task_id(self) -> str:
        return "issue-" + BugReport(repo=self.repo, number=self.issue, title="").slug


class IssueResult(BaseModel):
    status: str  # drafted | not_reproduced | declined | not_fixed
    model: str
    review_model: str
    prompt_version: str
    reproduction: Reproduction
    fix: TaskResult | None = None
    change: Change | None = None
    cost_usd: float = 0.0


# ------------------------------------------------------------------- reproduce
_SUBMIT = {
    "name": "submit_reproduction",
    "description": "Submit the tests you added. They must fail on the unchanged code because of the reported bug.",
    "strict": True,
    "input_schema": _obj({
        "test_ids": {"type": "array", "items": {"type": "string"}, "description": "pytest node IDs of your new tests."},
        "explanation": {"type": "string", "description": "What the report says should happen, what happens instead, "
                        "and how the test shows it."},
    }),
}
_CANNOT = {
    "name": "cannot_reproduce",
    "description": "Stop without a test, with the evidence you found.",
    "strict": True,
    "input_schema": _obj({
        "reason": {"type": "string", "enum": ["behaves_as_documented", "already_fixed", "needs_information",
                                              "outside_the_repository"]},
        "evidence": {"type": "string", "description": "What you ran or read that shows it: file, line, output."},
    }),
}
_JUDGE = {
    "type": "object",
    "properties": {
        "evidence": {"type": "string", "description": "What in the report and the test decides it."},
        "problem": {"type": "string", "enum": ["none", "different_bug", "wrong_expectation", "fails_for_another_reason",
                                               "tied_to_one_solution"]},
        "verdict": {"type": "string", "enum": ["accept", "reject"]},
    },
    "required": ["evidence", "problem", "verdict"],
    "additionalProperties": False,
}


def _tests_only(rel: str) -> str | None:
    ok = is_test_path(rel) and not is_ci_path(rel) and Path(rel).name != "conftest.py"
    return None if ok else "you may only add tests now, in the project's test files (not conftest.py)"


def _box(agent: Agent, ctx: TaskContext, work: Path, locked) -> ToolBox:
    return ToolBox(ctx, lambda tree, select: ctx.run_tests(agent.sandbox, tree, select),
                   int(agent.cfg.tool_output_token_budget * agent.cfg.chars_per_token),
                   agent.cfg.max_run_tests_calls_per_task * 2, working_copy=work, locked=locked)


def matching(test_id: str, run: TestRun) -> dict[str, str]:
    """The outcomes of a test, or of each of its parameter sets."""
    return {n: o for n, o in run.outcomes.items() if n == test_id or n.startswith((test_id + "[", test_id + "::"))}


def _new_tests(diff: str, tests: list[str]) -> str | None:
    if not tests:
        return "test_ids is empty"
    added = added_tests(diff)
    old = [t for t in tests if test_name(t) not in added]
    return f"not tests that you added: {', '.join(old)}" if old else None


def test_name(node_id: str) -> tuple[str, str]:
    """(file, function name) of a pytest node ID."""
    return node_id.split("::")[0], node_id.split("[")[0].split("::")[-1]


def added_tests(diff: str) -> set[tuple[str, str]]:
    found = ((p, re.match(r"\s*(?:async )?def (test\w*)\(", line)) for p, line in parse_diff(diff).added)
    return {(p, m[1]) for p, m in found if m}


def fails_twice(agent: Agent, ctx: TaskContext, tree: Path, tests: list[str]) -> tuple[list[str], str, str]:
    """(failing node IDs, output, problem). The tests must fail in their own body, the same way both times."""
    seen = []
    run = None
    for _ in range(2):
        run = ctx.run_tests(agent.sandbox, tree, tests)
        if run.infra_error:
            raise SandboxError(f"sandbox error while reproducing: {run.infra_error[:1500]}")
        if run.timed_out or run.collection_errors:
            return [], run.output, "the tests don't run:\n" + describe_run(run, 4000)
        outcomes = {n: o for t in tests for n, o in matching(t, run).items()}
        missing = [t for t in tests if not matching(t, run)]
        if missing:
            return [], run.output, f"pytest found no such test: {', '.join(missing)}\n" + describe_run(run, 3000)
        if "error" in outcomes.values():
            return [], run.output, "a test stops in its setup, before it reaches the bug:\n" + describe_run(run, 4000)
        seen.append(sorted(n for n, o in outcomes.items() if o == "failed"))
    passing = [t for t in tests if not any(n in seen[0] for n in matching(t, run))]
    if passing:
        return [], run.output, f"these pass on the unchanged code, so they don't show the bug: {', '.join(passing)}"
    if seen[0] != seen[1]:
        return [], run.output, "the tests fail only some of the time; make them deterministic"
    return seen[0], run.output, ""


def reproduce(agent: Agent, ctx: TaskContext, report: BugReport) -> Reproduction:
    """Have the agent add a test that fails because of the reported bug. Its code changes are limited to new tests."""
    out = Reproduction()
    work = ctx.attempts_dir / "work"
    gitutil.copy_tree(ctx.workspace, work)
    waived = agent.cfg.style_waivers.get(report.repo, ())
    purpose = f"reproduce:{ctx.task.task_id}"

    def submit(args: dict) -> tuple[str, bool, bool]:
        diff = gitutil.working_diff(work)
        tests = [t.replace("\\", "/") for t in args.get("test_ids") or []]
        guard = check_test_diff(diff)
        if not guard.ok:
            return "Not submitted: " + "; ".join(guard.violations), True, False
        if stale := _new_tests(diff, tests):
            return f"Not submitted: {stale}", True, False
        if broken := check_code(work, diff, waived):
            return prompts.render("style", findings="\n".join(map(str, broken[:30]))), True, False
        failing, output, problem = fails_twice(agent, ctx, work, tests)
        if not problem:
            verdict = ask_json(
                agent, out, f"judge-test:{ctx.task.task_id}", prompts.load("system_judge_test"),
                "\n\n".join([untrusted("bug_report", report.text), untrusted("new_test", diff),
                             untrusted("test_output", truncate(output, 8000)),
                             "Answer with JSON in the required schema."]),
                _JUDGE, model=agent.reviewer) or {"verdict": "reject", "problem": "no_verdict", "evidence": ""}
            if verdict["verdict"] != "accept" or verdict["problem"] != "none":
                problem = f"a reviewer who read only the report and your test objects ({verdict['problem']}): {verdict['evidence']}"
        if not problem:
            out.status, out.diff, out.tests, out.output = "reproduced", diff, failing, output
            out.explanation = str(args.get("explanation", ""))
            return "The test reproduces the bug. Stop here.", False, True
        out.attempts.append(problem)
        left = agent.cfg.attempt_budget - len(out.attempts)
        if left <= 0:
            out.reason = problem
            return "No attempts left; stop.", False, True
        return prompts.render("retry_reproduce", problem=untrusted("result", truncate(problem, 8000)), left=left), False, False

    def give_up(args: dict) -> tuple[str, bool, bool]:
        out.status, out.reason = "declined", f"{args.get('reason')}: {args.get('evidence')}"
        return "Recorded. Stop here.", False, True

    finish: dict[str, Finish] = {"submit_reproduction": submit, "cannot_reproduce": give_up}
    by_name = {t["name"]: t for t in tool_defs({"worktree"})}
    run_tests = {**by_name["run_tests"], "description": "Run tests in the sandbox, with the tests you added. Pass test IDs."}
    tools = [by_name["read_file"], by_name["search_repo"], by_name["list_dir"], run_tests, by_name["edit_file"],
             _SUBMIT, _CANNOT]
    box = _box(agent, ctx, work, _tests_only)
    run_stage(agent, out, purpose, prompts.load("system_reproduce") + "\n\n" + prompts.load("google"),
              prompts.render("reproduce", repo=report.repo, commit=ctx.task.commit_a, attempts=agent.cfg.attempt_budget,
                             report=untrusted("bug_report", report.text),
                             listing=untrusted("repo_listing", box.list_dir(".", 2))),
              tools, box, finish, ctx.attempts_dir.parent / "transcript-reproduce.json")
    out.reason = out.reason or out.error or ""
    return out


# -------------------------------------------------------------------- describe
_DESCRIPTION = {
    "type": "object",
    "properties": {
        "first_line": {"type": "string"},
        "problem": {"type": "string"},
        "solution": {"type": "string"},
        "limitations": {"type": "string", "description": "Shortcomings a reviewer should know, or an empty string."},
    },
    "required": ["first_line", "problem", "solution", "limitations"],
    "additionalProperties": False,
}
_FACTS = {
    "type": "object",
    "properties": {
        "evidence": {"type": "string", "description": "The first claim that isn't true of the code, and why; or 'none'."},
        "all_true": {"type": "boolean"},
    },
    "required": ["evidence", "all_true"],
    "additionalProperties": False,
}


def commit_message(first_line: str, paragraphs: list[str], footer: str = "") -> str:
    wrapped = [textwrap.fill(" ".join(p.split()), 72, break_long_words=False, break_on_hyphens=False)
               for p in paragraphs if p.strip()]
    return "\n\n".join([first_line.strip(), *wrapped, *([footer] if footer else [])])


def pr_body(prose: str, issue: int | None, evidence: str) -> str:
    return "\n\n".join([prose, *([f"Fixes #{issue}"] if issue else []), evidence, SIGNATURE])


def false_claim(agent: Agent, stage: Stage, task_id: str, context: str, text: str) -> str | None:
    """What a fresh reader finds untrue in a text about the change, or None."""
    facts = ask_json(agent, stage, f"check-claims:{task_id}", prompts.load("system_check_claims"),
                     context + "\n\n" + untrusted("description", text), _FACTS, model=agent.reviewer)
    if facts is None:
        return "not checked: the checker gave no answer"
    return None if facts["all_true"] else facts["evidence"]


def change_context(report: str, diff: str, files: str) -> str:
    return "\n\n".join([untrusted("bug_report", report), untrusted("change", truncate(diff, 40_000)),
                        untrusted("changed_files", truncate(files, 40_000))])


def describe(agent: Agent, stage: Stage, task_id: str, context: str, issue: int | None) -> tuple[str, str, list[str]]:
    """(commit message, prose for the PR, problems left). The harness adds the test evidence itself."""
    footer = f"Fixes #{issue}" if issue else ""
    problems, message, prose = ["no description"], "", ""
    feedback = ""
    for _ in range(3):
        data = ask_json(agent, stage, f"describe:{task_id}", prompts.load("system_describe"),
                        context + "\n\n" + (feedback or "Write the description."), _DESCRIPTION)
        if data is None:
            continue
        parts = [data["problem"], data["solution"]]
        if data["limitations"].strip().lower().rstrip(".") not in ("", "none", "n/a"):
            parts.append(data["limitations"])
        message = commit_message(data["first_line"], parts, footer)
        prose = "\n\n".join(p.strip() for p in parts)
        problems = check_message(message)
        if not all(p.strip() for p in parts[:2]):
            problems.append("the body needs both the problem and why this change is the right fix")
        if re.search(r"(?<![\w`/])@\w", " ".join(parts)):
            problems.append("don't mention accounts with @: it notifies people")
        if not problems and (wrong := false_claim(agent, stage, task_id, context, message)):
            problems.append(f"a claim isn't true of the code: {wrong}")
        if not problems:
            break
        feedback = "Your last description:\n\n" + untrusted("description", message) + "\n\nCorrect this:\n- " + "\n- ".join(problems)
    return message, prose, problems


def test_evidence(tests: list[str], full: TestRun, already_failing: int) -> str:
    counts = ", ".join(f"{n} {k}" for k, n in sorted(full.counts.items()))
    lines = ["How this was tested:", ""]
    lines += [f"- `{t}` fails without this change and passes with it." for t in tests[:5]]
    if len(tests) > 5:
        lines.append(f"- So do {len(tests) - 5} more parameter sets.")
    lines.append(f"- Full test suite with this change: {counts}. No test fails that passed before.")
    if already_failing:
        lines.append(f"- {already_failing} other tests already fail without this change in the environment used here.")
    return "\n".join(lines)


def changed_sources(tree: Path, files: list[str]) -> str:
    return "\n\n".join(f"=== {f} ===\n" + truncate((tree / f).read_text(encoding="utf-8", errors="replace"), 20_000)
                       for f in files if (tree / f).is_file())


# ------------------------------------------------------------------------- all
def run_issue(cfg: Config, agent: Agent, report: BugReport, source: Path, base_sha: str, env: EnvSpec,
              test_cmd: list[str], log=print) -> IssueResult:
    """`source` is a git repository that holds base_sha. `agent` must have FEATURES switched on."""
    if set(agent.features) != set(FEATURES):
        raise ValueError(f"run_issue needs the features {FEATURES}")
    task = TaskSpec(task_id=f"issue-{report.slug}", repo=report.repo, commit_a=base_sha, test_cmd=test_cmd, env=env,
                    split="live")
    ctx = prepare(task, source, agent.sandbox, cfg, run_baseline=False, run="reproduce")
    log("1/4 reproducing the bug as a failing test")
    found = reproduce(agent, ctx, report)
    result = IssueResult(status=found.status, model=agent.model.model, review_model=agent.reviewer.model,
                         prompt_version=prompts.PROMPT_VERSION, reproduction=found, cost_usd=found.usage.cost_usd)
    if found.status != "reproduced":
        return result
    log(f"    reproduced: {', '.join(found.tests)}")

    root = ctx.attempts_dir.parent
    frozen = root / "frozen"
    gitutil.copy_tree(ctx.workspace, frozen)
    if error := gitutil.apply_patch(frozen, found.diff, exact=True):
        raise ValueError(f"the reproduction doesn't apply: {error[:300]}")
    with_test = gitutil.commit_all(frozen, "reproduction test")
    task = task.model_copy(update={"commit_a": with_test, "failing_tests": found.tests, "failing_step": "pytest",
                                   "raw_log": as_actions_log("pytest", found.output, 1)})
    log("2/4 fixing it; first the whole suite once, to know what already fails")
    fix_ctx = prepare(task, frozen, agent.sandbox, cfg, run="fix")
    fix_ctx.prompt_names = PROMPTS
    fix_ctx.trimmed.text = escaped(
        f"Bug report:\n{report.text}\n\nOutput of the test that reproduces it:\n{fix_ctx.trimmed.text}")
    fix = result.fix = agent.run(fix_ctx)
    result.cost_usd += fix.usage.cost_usd
    patch = fix.final_patch
    if patch is None:
        result.status = "declined" if fix.declined else "not_fixed"
        return result
    log(f"3/4 confirmed: {patch.reason}")

    final = root / "final"
    gitutil.copy_tree(ctx.workspace, final)
    for part in (found.diff, patch.diff):
        if error := gitutil.apply_patch(final, part, exact=True):
            raise ValueError(f"the finished change doesn't apply: {error[:300]}")
    diff = gitutil.working_diff(final)
    others = fix_ctx.baseline_full.failed - set(found.tests)
    writing = Stage()
    log("4/4 writing the commit message and PR text")
    sources = changed_sources(final, parse_diff(patch.diff).files)
    message, prose, problems = describe(agent, writing, task.task_id, change_context(report.text, diff, sources),
                                        report.number)
    body = pr_body(prose, report.number, test_evidence(found.tests, patch.full, len(others)))
    result.cost_usd += writing.usage.cost_usd
    size_problems, notes = check_size(diff)
    problems = problems + size_problems + [str(f) for f in check_code(final, diff, cfg.style_waivers.get(report.repo, ()))]
    if patch.review and not patch.review.accepted:
        notes.append(f"the reviewer still objects ({patch.review.defect}): {patch.review.evidence}")
    result.change = Change(
        repo=report.repo, issue=report.number, report=report.text, base_sha=base_sha,
        branch=f"cifix/issue-{report.number or 'report'}", env=env, test_cmd=test_cmd, tests=found.tests,
        test_diff=found.diff, fix_diff=patch.diff, diff=diff, message=message, prose=prose, body=body,
        already_failing=sorted(others), suite_seconds=patch.full.duration_s, review=patch.review,
        problems=problems, notes=notes)
    result.status = "drafted"
    return result

"""Answer the review comments on a PR that cifix opened. Nothing here writes to GitHub.

The agent reads every new comment in one go, as Google's guide asks of an author: it changes the code where the
reviewer is right, says why where it disagrees, asks where it doesn't understand, and passes on to the user what isn't
its decision. Every comment gets exactly one answer.

A comment can ask for anything, but the limits don't move: the harness works out the whole change again from the PR's
base and applies the same rules as before (tests may only be added, CI files are untouchable, Google's rules hold, the
whole suite is no worse), and it proves again that the PR's test fails without the fix and passes with it.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

from pydantic import BaseModel, Field

from .. import gitutil
from ..config import Config
from ..guard import check_diff, check_test_diff, parse_diff, split_tests
from ..models import PatchAttempt, TaskSpec, TestRun
from ..sandbox.docker import SandboxError
from ..standards import check_code, check_message, check_reply, check_size
from . import prompts
from .context import SLACK, TaskContext, prepare
from .issue import (Change, _box, _tests_only, added_tests, change_context, changed_sources, commit_message, describe,
                    fails_twice, false_claim, pr_body, test_evidence, test_name)
from .loop import Agent
from .stage import Stage, run_stage, untrusted, visible_text
from .tools import _obj, tool_defs, truncate
from .verify import attempt_feedback, describe_run, verify_patch

TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
OUTCOMES = ["changed", "no_change_needed", "disagree", "clarify", "ask_user"]
OPTIONAL = re.compile(r"\W*(nit|optional|consider|fyi)\b", re.I)


class Comment(BaseModel):
    kind: str  # inline | review | conversation
    id: int
    author: str
    association: str
    body: str
    path: str | None = None
    line: int | None = None
    hunk: str = ""
    thread: int | None = None  # the first comment of an inline thread, which replies go to
    earlier: list[str] = Field(default_factory=list)  # what was said in the thread before

    @property
    def key(self) -> str:
        return f"{self.kind}-{self.id}"

    @property
    def optional(self) -> bool:
        return bool(OPTIONAL.match(visible_text(self.body)))


class Answer(BaseModel):
    comment: str  # Comment.key
    outcome: str
    reply: str  # for ask_user: what to tell the user; it isn't posted


class Round(Stage):
    status: str = "failed"  # drafted | nothing_to_do | failed
    model: str = ""
    review_model: str = ""
    prompt_version: str = ""
    head_sha: str | None = None  # the PR's head that the answers are based on
    comments: list[Comment] = Field(default_factory=list)
    answers: list[Answer] = Field(default_factory=list)
    diff: str = ""  # what this round changes, on top of head_sha
    message: str = ""  # its commit message
    change: Change | None = None  # the whole PR after this round
    problems: list[str] = Field(default_factory=list)  # block posting
    attempts: list[str] = Field(default_factory=list)  # why earlier submissions were sent back


_ANSWER = {
    "name": "answer_comment",
    "description": "Record your answer to one comment. Calling it again for the same comment replaces the answer.",
    "strict": True,
    "input_schema": _obj({
        "comment": {"type": "string", "description": "The comment's id, as given."},
        "outcome": {"type": "string", "enum": OUTCOMES},
        "reply": {"type": "string", "description": "The reply to post. For ask_user: what the user has to decide."},
    }),
}
_FINISH = {
    "name": "finish_round",
    "description": "Submit your answers and your edits. The harness then checks and tests the whole change.",
    "strict": True,
    "input_schema": _obj({
        "first_line": {"type": "string", "description": "First line of the commit message; empty if you edited nothing."},
        "body": {"type": "string", "description": "Rest of the commit message: what was wrong and why this is better."},
    }),
}


def _editable(rel: str) -> str | None:
    """Code and tests may change on a reviewer's word; test configuration and CI may not."""
    from .tools import source_only

    return None if _tests_only(rel) is None else source_only(rel)


def show(comment: Comment) -> str:
    where = f" on {comment.path}" + (f" line {comment.line}" if comment.line else "") if comment.path else ""
    label = " (marked as not required)" if comment.optional else ""
    parts = [f"Comment {comment.key}{where}{label}:"]
    if comment.hunk:
        parts.append(untrusted("code_commented_on", truncate(comment.hunk, 3000)))
    if comment.earlier:
        parts.append(untrusted("earlier_in_this_thread", truncate("\n---\n".join(map(visible_text, comment.earlier)), 6000)))
    parts.append(untrusted("review_comment", truncate(visible_text(comment.body), 8000)))
    return "\n".join(parts)


def _base(agent: Agent, change: Change, source: Path) -> TaskContext:
    task = TaskSpec(task_id=change.task_id, repo=change.repo, commit_a=change.base_sha, test_cmd=change.test_cmd,
                    env=change.env, split="live")
    ctx = prepare(task, source, agent.sandbox, agent.cfg, run_baseline=False, run="respond")
    ctx.baseline_full = TestRun(args=[], exit_code=1, outcomes=dict.fromkeys(change.already_failing, "failed"))
    ctx.limit_s = max(ctx.limit_s or 0, int(SLACK * change.suite_seconds))
    return ctx


def _tree(base: Path, dest: Path, *diffs: str) -> Path:
    gitutil.copy_tree(base, dest)
    for diff in filter(str.strip, diffs):
        if error := gitutil.apply_patch(dest, diff, exact=True):
            raise ValueError(f"the change doesn't apply to its base: {error[:300]}")
    return dest


def confirm(agent: Agent, base: TaskContext, tests_before: list[str], test_diff: str,
            fix_diff: str) -> tuple[list[str], PatchAttempt | None, str]:
    """(tests that show the bug, the verified change, problem): the PR's tests fail without the fix and pass with it,
    and the rest of the suite is no worse."""
    guard = check_test_diff(test_diff)
    if not guard.ok:
        return [], None, "; ".join(guard.violations)
    frozen = _tree(base.workspace, base.attempts_dir.parent / "frozen", test_diff)
    gitutil.commit_all(frozen, "the PR's tests")
    run = base.run_tests(agent.sandbox, frozen, guard.files)
    if run.infra_error:
        raise SandboxError(f"sandbox error while confirming: {run.infra_error[:1500]}")
    if run.timed_out or run.collection_errors:
        return [], None, "the PR's tests don't run:\n" + describe_run(run, 4000)
    names = added_tests(test_diff)
    mine = {n: o for n, o in run.outcomes.items() if test_name(n) in names}
    showing = sorted(n for n, o in mine.items() if o == "failed")
    if blind := [t for t in tests_before if t in mine and t not in showing]:
        return [], None, f"without the fix these pass now, so they no longer show the bug: {', '.join(blind)}"
    if not showing:
        return [], None, "no test in this PR fails without the fix any more; one has to show the reported bug"
    _, _, problem = fails_twice(agent, base, frozen, showing)
    if problem:
        return [], None, problem
    task = base.task.model_copy(update={"failing_tests": sorted(mine)})
    attempt = verify_patch(dataclasses.replace(base, task=task, workspace=frozen, guard=check_diff), agent.sandbox,
                           fix_diff, 1, exact=True)
    return showing, attempt, "" if attempt.passed else f"{attempt.reason}\n{truncate(attempt_feedback(attempt), 8000)}"


def respond(cfg: Config, agent: Agent, change: Change, source: Path, comments: list[Comment]) -> Round:
    """Draft the answers to `comments` and the commit that goes with them. `source` holds change.base_sha."""
    out = Round(comments=comments, head_sha=change.head_sha, model=agent.model.model,
                review_model=agent.reviewer.model, prompt_version=prompts.PROMPT_VERSION)
    if not comments:
        out.status = "nothing_to_do"
        return out
    base = _base(agent, change, source)
    root = base.attempts_dir.parent
    work = _tree(base.workspace, base.attempts_dir / "work", change.test_diff, change.fix_diff)
    gitutil.commit_all(work, "the PR as reviewed")
    known = {c.key: c for c in comments}
    answers: dict[str, Answer] = {}
    waived = cfg.style_waivers.get(change.repo, ())
    task_id = change.task_id

    def answer(args: dict) -> tuple[str, bool, bool]:
        try:
            a = Answer.model_validate(args)
        except ValueError:
            return "Give the comment's id, an outcome and a reply.", True, False
        if a.comment not in known:
            return f"No comment {a.comment}. The ids are: {', '.join(known)}", True, False
        if problems := [] if a.outcome == "ask_user" else check_reply(a.outcome, a.reply):
            return "Not recorded: " + "; ".join(problems), True, False
        answers[a.comment] = a
        left = [k for k in known if k not in answers]
        return f"Recorded. Not answered yet: {', '.join(left) or 'none; call finish_round'}", False, False

    def send_back(problem: str) -> tuple[str, bool, bool]:
        out.attempts.append(problem)
        left = cfg.attempt_budget - len(out.attempts)
        if left <= 0:
            out.error = problem
            return "No submissions left; stop.", False, True
        return prompts.render("retry_respond", problem=untrusted("result", truncate(problem, 10_000)), left=left), False, False

    def finish(args: dict) -> tuple[str, bool, bool]:
        diff = gitutil.working_diff(work)
        changed = [k for k, a in answers.items() if a.outcome == "changed"]
        if left := [k for k in known if k not in answers]:
            return f"Not submitted: no answer yet for {', '.join(left)}", True, False
        if changed and not diff.strip():
            return f"Not submitted: {', '.join(changed)} says changed, but you edited nothing", True, False
        if diff.strip() and not changed:
            return "Not submitted: you edited files, but no answer says changed. Undo the edits or correct the answer.", True, False
        after, message = change, ""
        if diff.strip():
            message = commit_message(str(args.get("first_line", "")), str(args.get("body", "")).split("\n\n"))
            if problems := check_message(message):
                return "Not submitted, the commit message breaks Google's rules: " + "; ".join(problems), True, False
            whole = _whole(base.workspace, root / "whole", change, diff)
            if broken := check_code(work, whole, waived):
                return prompts.render("style", findings="\n".join(map(str, broken[:30]))), True, False
            test_diff, fix_diff = split_tests(whole)
            if not fix_diff.strip():
                return send_back("with these edits nothing is left of the fix, so the reported bug is back")
            guard = check_diff(fix_diff)
            if not guard.ok:
                return "Not submitted: " + "; ".join(guard.violations), True, False
            tests, attempt, problem = confirm(agent, base, change.tests, test_diff, fix_diff)
            if problem:
                return send_back(problem)
            after = change.model_copy(update={
                "tests": tests, "test_diff": test_diff, "fix_diff": fix_diff, "diff": whole,
                "suite_seconds": attempt.full.duration_s})
        replies = "\n\n".join(f"Reply to {k}:\n{a.reply}" for k, a in answers.items() if a.outcome != "ask_user")
        context = change_context(change.report, after.diff, changed_sources(work, parse_diff(after.diff).files))
        asked = "\n\n".join(map(show, comments))
        this_round = untrusted("edits_of_this_round", truncate(diff, 20_000) or "(none)")
        said = "\n\n".join(filter(None, [message, replies]))
        if said and (wrong := false_claim(agent, out, task_id, "\n\n".join([context, asked, this_round]), said)):
            return send_back(f"a claim in your commit message or replies isn't true of the code: {wrong}")
        if diff.strip():
            _redescribe(agent, out, after, context, attempt)
        out.diff, out.message, out.change = diff, message, after
        out.status = "drafted"
        return "Accepted. Stop here.", False, True

    by_name = {t["name"]: t for t in tool_defs({"worktree"})}
    tools = [by_name[n] for n in ("read_file", "search_repo", "list_dir", "run_tests", "edit_file")] + [_ANSWER, _FINISH]
    box = _box(agent, base, work, _editable)
    run_stage(
        agent, out, f"respond:{task_id}", prompts.load("system_respond") + "\n\n" + prompts.load("google"),
        prompts.render(
            "respond", repo=change.repo, attempts=cfg.attempt_budget, tests=", ".join(change.tests),
            waived=", ".join(waived) or "none", report=untrusted("bug_report", change.report),
            description=untrusted("pr_description", f"{change.title}\n\n{change.body}"),
            change=untrusted("change", truncate(change.diff, 40_000)), comments="\n\n".join(map(show, comments))),
        tools, box, {"answer_comment": answer, "finish_round": finish}, root / "transcript-respond.json")
    out.answers = [answers[k] for k in known if k in answers]
    return out


def _whole(base: Path, dest: Path, change: Change, diff: str) -> str:
    """The PR's complete diff against its base once this round is added."""
    return gitutil.working_diff(_tree(base, dest, change.test_diff, change.fix_diff, diff))


def _redescribe(agent: Agent, out: Round, after: Change, context: str, attempt: PatchAttempt) -> None:
    """Google: read the description again before submitting, it may no longer match the change."""
    if false_claim(agent, out, after.task_id, context, f"{after.title}\n\n{after.prose}"):
        after.message, after.prose, problems = describe(agent, out, after.task_id, context, after.issue)
        out.problems += problems
    after.body = pr_body(after.prose, after.issue, test_evidence(after.tests, attempt.full, len(after.already_failing)))
    size_problems, after.notes = check_size(after.diff)
    out.problems += size_problems

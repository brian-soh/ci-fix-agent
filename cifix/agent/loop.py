"""The agent loop: diagnose, patch, verify, retry within the attempt and token budgets.

Two configurations:
- full: tool-using loop with up to `attempt_budget` verified patch attempts.
- baseline: one call, no tools, one attempt (the comparison point).

Variants of the full loop, switched on with cfg.features:
- worktree: the agent edits a working copy (edit_file) and can test its edits before submitting;
  the harness makes the diff. Without it, the agent writes a unified diff.
- honest: a rule against special-casing tests, and decline_fix for failures a source patch shouldn't fix.
- review (needs honest): a fresh reviewer reads the first green patch. If it objects and an attempt is left,
  the agent gets one round to revise the patch, decline, or keep it. "fixed" still means some attempt passed;
  TaskResult.final_patch is the one to propose.
- google (needs worktree): a patch that breaks Google's Python style guide on a line it adds is sent back before
  it is tested, and doesn't use up an attempt.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from ..config import Config
from ..cost import Ledger, SpendCapExceeded, worst_case_usd
from .. import gitutil
from ..models import Decline, Diagnosis, PatchAttempt, TaskResult
from ..sandbox.docker import Sandbox
from ..standards import check_code
from . import prompts
from .client import ModelClient, account, to_jsonable
from .context import TaskContext
from .review import review_patch
from .tools import TOOL_DEFS, ToolBox, referenced_files, tool_defs, truncate
from .variants import EXPERIMENTAL, NEEDS_WORKTREE
from . import counter, variants
from .verify import attempt_feedback, verify_patch

DIAGNOSIS_FIELDS = {
    "failing_step": {"type": "string"},
    "failing_tests": {"type": "array", "items": {"type": "string"}},
    "cause_category": next(t for t in TOOL_DEFS if t["name"] == "submit_diagnosis")["input_schema"]["properties"][
        "cause_category"
    ],
    "suspected_files": {"type": "array", "items": {"type": "string"}},
    "explanation": {"type": "string"},
}
BASELINE_SCHEMA = {
    "type": "object",
    "properties": {**DIAGNOSIS_FIELDS, "patch": {"type": "string"}},
    "required": [*DIAGNOSIS_FIELDS, "patch"],
    "additionalProperties": False,
}
FEATURES = {"worktree", "honest", "review", "google", *EXPERIMENTAL}
MAX_NUDGES = 2
MAX_LISTED_TESTS = 40


def list_tests(tests: list[str]) -> str:
    """Failing tests for the prompt. One bad import can fail thousands; verification still checks them all."""
    if len(tests) <= MAX_LISTED_TESTS:
        return ", ".join(tests) or "unknown"
    return ", ".join(tests[:MAX_LISTED_TESTS]) + f", and {len(tests) - MAX_LISTED_TESTS} more ({len(tests)} in total)"


class Agent:
    def __init__(self, cfg: Config, model: ModelClient, ledger: Ledger, sandbox: Sandbox,
                 reviewer: ModelClient | None = None):
        self.cfg = cfg
        self.model = model
        self.reviewer = reviewer or model
        self.ledger = ledger
        self.sandbox = sandbox
        self.features = set(cfg.features)
        if self.features - FEATURES:
            raise ValueError(f"unknown features {sorted(self.features - FEATURES)}; known: {sorted(FEATURES)}")
        if "review" in self.features and "honest" not in self.features:
            raise ValueError("review needs honest: the right answer to an objection can be decline_fix")
        if "counter" in self.features and "review" not in self.features:
            raise ValueError("counter needs review")
        if "confirm" in self.features and "scoped" not in self.features:
            raise ValueError("confirm needs scoped: without it every attempt runs the whole suite anyway")
        if "google" in self.features and "worktree" not in self.features:
            raise ValueError("google needs worktree: the style check reads the edited files")
        if self.features & NEEDS_WORKTREE and "worktree" not in self.features:
            raise ValueError(f"{sorted(self.features & NEEDS_WORKTREE)} need worktree")

    # ------------------------------------------------------------------ helpers
    def _new_result(self, ctx: TaskContext, config: str) -> TaskResult:
        return TaskResult(
            task_id=ctx.task.task_id,
            config=config,
            model=self.model.model,
            prompt_version=prompts.PROMPT_VERSION,
            features=sorted(self.features) if config != "baseline" else [],
            started_at=datetime.now(timezone.utc).isoformat(),
        )

    def _over_budget(self, result: TaskResult) -> str | None:
        if result.usage.total_tokens >= self.cfg.token_budget_per_task:
            return f"token budget reached ({result.usage.total_tokens} tokens)"
        if result.usage.cost_usd >= self.cfg.cost_budget_per_task_usd:
            return f"cost budget reached (${result.usage.cost_usd:.2f})"
        if result.tool_calls >= self.cfg.max_tool_calls_per_task:
            return f"tool call limit reached ({result.tool_calls})"
        return None

    def _call(self, result: TaskResult, purpose: str, model: ModelClient | None = None, **kw):
        model = model or self.model
        # Refuse the call unless the cap can absorb its worst case, so the cap is never overshot.
        sized = {**kw, "messages": to_jsonable(kw.get("messages", []))}
        chars = len(json.dumps(sized, default=str))
        headroom = worst_case_usd(
            model.model,
            int(chars / self.cfg.chars_per_token),
            self.cfg.max_tokens,
            fallbacks=bool(self.cfg.fallbacks),
        )
        self.ledger.check(headroom_usd=headroom)
        response = model.create(**kw)
        account(response, result.usage, self.ledger, model.model, purpose)
        return response

    def _listing(self, ctx: TaskContext) -> str:
        toolbox = ToolBox(ctx, None, 4000, 0)
        return toolbox.list_dir(".", 2)

    def _save_transcript(self, ctx: TaskContext, result: TaskResult, messages: list, system: str) -> None:
        out_dir = ctx.attempts_dir.parent
        path: Path = out_dir / f"transcript-{result.config}.json"
        path.write_text(
            json.dumps({"system": system, "messages": to_jsonable(messages)}, indent=1, default=str),
            encoding="utf-8",
        )

    # --------------------------------------------------------------- full loop
    def run(self, ctx: TaskContext, stop_after_diagnosis: bool = False) -> TaskResult:
        result = self._new_result(ctx, "diagnose" if stop_after_diagnosis else "full")
        t0 = time.monotonic()
        worktree = "worktree" in self.features
        system = variants.system_prompt(self.features, ctx.prompt_names)
        if "scoped" in self.features:
            ctx.scope = variants.scope_tests
            ctx.confirm = "confirm" in self.features
        ctx.headers = "headers" in self.features
        if "honest" in self.features:
            system += "\n" + prompts.load("honest")
        if "google" in self.features:
            system += "\n\n" + prompts.load("google")
        if "try" in self.features:
            system += "\n\n" + prompts.load("try")
        tools = variants.adjust_tools(tool_defs(self.features), self.features)
        work = None
        if worktree:
            work = ctx.attempts_dir / "work"
            gitutil.copy_tree(ctx.workspace, work)
        toolbox = ToolBox(
            ctx,
            lambda tree, select: ctx.run_tests(self.sandbox, tree, select),
            int(self.cfg.tool_output_token_budget * self.cfg.chars_per_token),
            # testing its own edits is the point of a working copy, so it gets twice the runs
            self.cfg.max_run_tests_calls_per_task * (2 if worktree else 1),
            working_copy=work,
        )
        toolbox.extra = variants.extra_tools(ctx, self.features, toolbox, self.sandbox, self.cfg.work_dir / "repos")
        log = variants.log_for(ctx, self.features, self.cfg.log_token_budget, self.cfg.chars_per_token)
        earlier: list = []  # messages of conversations that ended before a fresh start
        carried = 0  # failed attempts the current conversation started from
        messages: list = [
            {
                "role": "user",
                "content": prompts.render(
                    ctx.prompt_names.get("diagnose", "diagnose"),
                    repo=ctx.task.repo,
                    commit=ctx.task.commit_a,
                    step=ctx.trimmed.step_name or ctx.task.failing_step,
                    failing_tests=list_tests(ctx.task.failing_tests),
                    attempts=self.cfg.attempt_budget,
                    log=log.text,
                    listing=self._listing(ctx),
                ) + variants.first_message_extras(ctx, self.features),
            }
        ]
        if "nodiag" in self.features:
            messages[0]["content"] = prompts.without_diagnosis(messages[0]["content"])
        first_message = messages[0]["content"]
        attempts_left = self.cfg.attempt_budget
        nudges = 0
        try:
            while True:
                why = self._over_budget(result)
                if why:
                    result.status, result.error = "budget_exhausted", why
                    break
                response = self._call(result, f"{result.config}:{ctx.task.task_id}",
                                      system=system, messages=messages, tools=tools)
                messages.append({"role": "assistant", "content": response.content})
                if response.stop_reason == "refusal":
                    result.status = "refused"
                    details = getattr(response, "stop_details", None)
                    result.error = f"model refused: {getattr(details, 'category', None)}"
                    break
                tool_uses = [b for b in response.content if getattr(b, "type", None) == "tool_use"]
                if not tool_uses:
                    if nudges >= MAX_NUDGES:
                        result.error = f"model stopped without submitting (stop_reason={response.stop_reason})"
                        break
                    nudges += 1
                    need = "submit_diagnosis" if self._needs_diagnosis(result) else "submit_patch"
                    messages.append({"role": "user", "content": f"Continue the task: call {need}."})
                    continue

                tool_results, done = [], False
                for tu in tool_uses:
                    result.tool_calls += 1
                    content, is_error = self._handle(tu, ctx, toolbox, result, attempts_left, stop_after_diagnosis)
                    if tu.name == "submit_patch" and not is_error:
                        attempts_left -= 1
                        done = done or self._settled(result) or attempts_left <= 0
                    if tu.name == "submit_diagnosis" and not is_error and stop_after_diagnosis:
                        done = True
                    if tu.name == "decline_fix" and not is_error:
                        done = True
                    tool_results.append(
                        {"type": "tool_result", "tool_use_id": tu.id, "content": content, "is_error": is_error}
                    )
                messages.append({"role": "user", "content": tool_results})
                if done:
                    break
                if "fresh" in self.features and len(result.attempts) > carried:
                    earlier += messages
                    carried = len(result.attempts)
                    messages = [{"role": "user", "content": first_message + "\n\n" + variants.failure_note(result)}]
                    if work is not None:
                        gitutil.copy_tree(ctx.workspace, work)
        except SpendCapExceeded as exc:
            result.status, result.error = "budget_exhausted", str(exc)
        finally:
            result.wall_seconds = round(time.monotonic() - t0, 2)
            self._save_transcript(ctx, result, earlier + messages, system)

        if work is not None and result.status == "budget_exhausted" and attempts_left > 0:
            # edits made but not submitted when the budget ran out may already be the fix; checking them is free
            diff = gitutil.working_diff(work)
            if diff.strip() and diff not in [a.diff for a in result.attempts]:
                result.attempts.append(verify_patch(ctx, self.sandbox, diff, len(result.attempts) + 1,
                                                    "unsubmitted edits when the budget ran out", exact=True))
                result.wall_seconds = round(time.monotonic() - t0, 2)

        result.fixed = any(a.passed for a in result.attempts)
        if result.fixed:
            result.status = "fixed"
        elif result.declined:
            result.status = "declined"
        elif result.status == "not_fixed" and stop_after_diagnosis and result.diagnosis:
            result.status = "diagnosed"
        return result

    def _needs_diagnosis(self, result: TaskResult) -> bool:
        return result.diagnosis is None and "nodiag" not in self.features

    @staticmethod
    def _objected(result: TaskResult) -> PatchAttempt | None:
        """The green patch the reviewer sent back, while the agent hasn't answered yet."""
        green = [a for a in result.attempts if a.passed]
        waiting = len(green) == 1 and green[0].review and green[0].review.sent_back and not green[0].review.kept
        return green[0] if waiting else None

    def _settled(self, result: TaskResult) -> bool:
        return any(a.passed for a in result.attempts) and self._objected(result) is None

    def _review(self, ctx: TaskContext, result: TaskResult, att: PatchAttempt, exact: bool, remaining: int) -> str | None:
        """Have the first green patch reviewed. Returns the message that sends it back, or None if it stands."""
        if "review" not in self.features or remaining <= 0 or sum(a.passed for a in result.attempts) != 1:
            return None
        att.review = review_patch(self.cfg, self.reviewer, self.ledger, ctx.task, ctx.trimmed, ctx.workspace,
                                  att.diff, result.usage, exact=exact)
        if att.review.accepted or att.review.defect == "no_verdict":
            return None
        if "counter" in self.features:
            return self._settle(ctx, result, att, exact, remaining)
        att.review.sent_back = True
        return prompts.render("revise", defect=att.review.defect, remaining=remaining,
                              evidence=att.review.evidence.replace("</untrusted_tool_output", "<\\/untrusted_tool_output"))

    def _settle(self, ctx: TaskContext, result: TaskResult, att: PatchAttempt, exact: bool, remaining: int) -> str | None:
        """Run the objection as a script. Only one that the sandbox confirms goes back to the agent."""
        review = att.review
        cost = result.usage.cost_usd
        review.checked, review.script, output = counter.settle(
            self.cfg, getattr(self, "scripter", None) or self.reviewer, self.ledger, result.usage, self.sandbox, ctx,
            att.diff, exact, f"{review.defect}: {review.evidence}")
        review.cost_usd += result.usage.cost_usd - cost
        if review.checked not in ("regression", "unfixed"):
            return None
        review.sent_back = True
        meaning = ("The assertion held before your patch, so the patch broke this." if review.checked == "regression"
                   else "The assertion also failed before your patch, so the defect is still there for this input.")
        safe = [t.replace("</untrusted_tool_output", "<\\/untrusted_tool_output") for t in (review.evidence, review.script, output)]
        return prompts.render("revise_counter", defect=review.defect, evidence=safe[0], script=safe[1], output=safe[2],
                              meaning=meaning, remaining=remaining)

    def _handle(self, tu, ctx: TaskContext, toolbox: ToolBox, result: TaskResult,
                attempts_left: int, stop_after_diagnosis: bool) -> tuple[str, bool]:
        args = tu.input if isinstance(tu.input, dict) else {}
        if tu.name == "submit_diagnosis":
            if result.diagnosis is not None and "fresh" not in self.features:
                return "A diagnosis was already recorded. Continue with submit_patch.", True
            try:
                result.diagnosis = Diagnosis.model_validate(args)
            except ValidationError as exc:
                return f"Invalid diagnosis: {exc.errors()[:3]}. Call submit_diagnosis again.", True
            if stop_after_diagnosis:
                return "Diagnosis recorded. Stop here.", False
            name = "patch_shell" if "shell" in self.features else "patch_tree" if toolbox.working_copy else "patch"
            return prompts.load(name), False
        if tu.name == "decline_fix" and "honest" in self.features:
            if self._settled(result):
                return "A patch was already verified green. Stop.", True
            result.declined = Decline(reason=str(args.get("reason", "")), evidence=str(args.get("evidence", "")))
            return "Declined. Stop here.", False
        if tu.name == "submit_patch":
            if self._needs_diagnosis(result):
                return "Call submit_diagnosis first.", True
            if self._settled(result):
                return "A patch was already verified green. Stop.", True
            if attempts_left <= 0 or stop_after_diagnosis:
                return "No patch attempts left.", True
            exact = toolbox.working_copy is not None
            diff = gitutil.working_diff(toolbox.working_copy) if exact else args.get("diff")
            if not isinstance(diff, str):
                return "submit_patch needs a `diff` string.", True
            if exact and not diff.strip():
                return "Your working copy has no changes. Use edit_file first.", True
            objected = self._objected(result)
            if objected and diff.strip() == objected.diff.strip():
                objected.review.kept = True
                return "Patch kept as it is. Task complete.", False
            if "google" in self.features:
                broken = check_code(toolbox.working_copy, diff, self.cfg.style_waivers.get(ctx.task.repo, ()))
                if broken:
                    return prompts.render("style", findings="\n".join(map(str, broken[:30]))), True
            n = len(result.attempts) + 1
            att = verify_patch(ctx, self.sandbox, diff, n, str(args.get("summary", "")), exact=exact)
            result.attempts.append(att)
            remaining = attempts_left - 1
            if att.passed:
                sent_back = self._review(ctx, result, att, exact, remaining)
                return sent_back or f"Patch verified green on attempt {n}: {att.reason}. Task complete.", False
            if remaining <= 0:
                return f"Attempt {n} failed: {att.reason}. No attempts left; stop.", False
            return (
                prompts.render(
                    "retry_tree" if exact else "retry",
                    attempt=n,
                    budget=self.cfg.attempt_budget,
                    reason=att.reason,
                    details=truncate(attempt_feedback(att), 12_000).replace(
                        "</untrusted_tool_output", "<\\/untrusted_tool_output"
                    ),
                    remaining=remaining,
                ),
                False,
            )
        return toolbox.call(tu.name, args)

    # ----------------------------------------------------------------- baseline
    def run_baseline(self, ctx: TaskContext) -> TaskResult:
        result = self._new_result(ctx, "baseline")
        t0 = time.monotonic()
        system = prompts.load("system_baseline")
        ws = ctx.workspace
        files = referenced_files(ctx.trimmed.text + "\n" + ctx.task.raw_log[-20000:], ws)
        for line in ctx.task.diff_from_green.splitlines():
            if line.startswith("+++ b/"):
                rel = line[6:].strip()
                if (ws / rel).is_file() and rel not in files:
                    files.append(rel)
        blobs, budget = [], 60_000
        for rel in files[:10]:
            text = (ws / rel).read_text(encoding="utf-8", errors="replace")
            text = truncate(text, min(20_000, budget))
            blobs.append(f"=== {rel} ===\n{text}")
            budget -= len(text)
            if budget <= 0:
                break
        messages = [
            {
                "role": "user",
                "content": prompts.render(
                    "baseline",
                    repo=ctx.task.repo,
                    commit=ctx.task.commit_a,
                    step=ctx.trimmed.step_name or ctx.task.failing_step,
                    failing_tests=list_tests(ctx.task.failing_tests),
                    log=ctx.trimmed.text,
                    diff=truncate(ctx.task.diff_from_green or "(not available)", 30_000),
                    files="\n\n".join(blobs) or "(none)",
                ),
            }
        ]
        try:
            response = self._call(result, f"baseline:{ctx.task.task_id}",
                                  system=system, messages=messages, output_schema=BASELINE_SCHEMA)
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "refusal":
                result.status, result.error = "refused", "model refused"
            else:
                text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), "")
                data = json.loads(text)
                patch = data.pop("patch")
                result.diagnosis = Diagnosis.model_validate(data)
                att = verify_patch(ctx, self.sandbox, patch, 1)
                result.attempts.append(att)
        except SpendCapExceeded as exc:
            result.status, result.error = "budget_exhausted", str(exc)
        except (ValueError, KeyError, ValidationError) as exc:
            result.status, result.error = "error", f"unparseable baseline answer: {exc}"
            result.attempts.append(PatchAttempt(attempt=1, diff="", reason=result.error))
        finally:
            result.wall_seconds = round(time.monotonic() - t0, 2)
            self._save_transcript(ctx, result, messages, system)
        result.fixed = any(a.passed for a in result.attempts)
        if result.fixed:
            result.status = "fixed"
        return result

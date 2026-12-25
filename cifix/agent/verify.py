"""Guard, apply and verify one patch attempt. Green means: every originally failing test
passes and the full suite has no failures that weren't already failing at the failing commit."""

from __future__ import annotations

from pathlib import Path

from .. import gitutil
from ..guard import check_applied
from ..models import PatchAttempt, TestRun
from ..sandbox.docker import ImageBuildError, Sandbox, SandboxError, manifest_hash
from .context import TaskContext


def target_passed(target: str, run: TestRun) -> bool:
    if target in run.collection_errors:
        return False
    if target in run.outcomes:
        return run.outcomes[target] == "passed"
    # A file path or a parametrized parent: every matching test ran clean, at least one passed.
    prefix_hits = [n for n in run.collection_errors if n.startswith(target)]
    if prefix_hits:
        return False
    matches = [o for n, o in run.outcomes.items() if n.startswith(target + "::") or n.startswith(target + "[")]
    return bool(matches) and "passed" in matches and not any(o in ("failed", "error", "xpassed") for o in matches)


def still_failing(targets: list[str], run: TestRun) -> list[str]:
    return [t for t in targets if not target_passed(t, run)]


def _ran(target: str, run: TestRun) -> bool:
    names = [*run.outcomes, *run.collection_errors]
    return any(n == target or n.startswith((target + "::", target + "[")) or target.startswith(n + "::") for n in names)


def failing_in_full(targets: list[str], full: TestRun, baseline: TestRun) -> list[str]:
    """Targets that fail in the patched full run. CI may run a test the full command never collects (another
    folder): its targeted run already passed, so skip it, unless the unpatched full run did collect it."""
    baseline_known = not baseline.infra_error
    return [t for t in still_failing(targets, full)
            if _ran(t, full) or not baseline_known or _ran(t, baseline)]


def describe_run(run: TestRun, max_chars: int = 8000) -> str:
    failed = sorted(run.failed)
    lines = [run.summary()]
    if failed:
        lines.append("failed: " + ", ".join(failed[:20]))
    for nodeid, msg in list(run.collection_errors.items())[:3]:
        lines.append(f"collection error in {nodeid}:\n{msg[-2000:]}")
    out = run.output
    if len(out) > max_chars:
        out = "...\n" + out[-max_chars:]
    lines.append(out)
    return "\n".join(lines)


def verify_patch(ctx: TaskContext, sandbox: Sandbox, diff: str, attempt_no: int, summary: str = "",
                 exact: bool = False) -> PatchAttempt:
    try:
        return _verify(ctx, sandbox, diff, attempt_no, summary, exact)
    except ImageBuildError as exc:
        trial = ctx.attempts_dir / f"attempt-{attempt_no}"
        if manifest_hash(trial) == manifest_hash(ctx.workspace):
            raise  # the patch didn't touch the dependency files: an infrastructure problem
        return PatchAttempt(attempt=attempt_no, diff=diff, summary=summary,
                            build_error=str(exc)[-6000:],
                            reason="the environment no longer installs with this patch's dependency changes")


def _verify(ctx: TaskContext, sandbox: Sandbox, diff: str, attempt_no: int, summary: str, exact: bool) -> PatchAttempt:
    if ctx.headers:
        diff = gitutil.with_git_headers(diff)
    att = PatchAttempt(attempt=attempt_no, diff=diff, summary=summary)
    guard = ctx.guard(diff)
    if not guard.ok:
        att.guard_violations = guard.violations
        att.reason = "patch rejected by the guard: " + "; ".join(guard.violations)
        return att

    trial = ctx.attempts_dir / f"attempt-{attempt_no}"
    gitutil.copy_tree(ctx.workspace, trial)
    err = gitutil.apply_patch(trial, diff, exact=exact)
    if err:
        att.apply_error = err
        att.reason = f"git apply failed: {err[:1500]}"
        return att
    semantic = check_applied(ctx.workspace, trial, guard.files)
    if semantic:
        att.guard_violations = semantic
        att.reason = "patch rejected by the guard: " + "; ".join(semantic)
        return att

    targets = ctx.task.failing_tests
    if targets:
        targeted = ctx.run_tests(sandbox, trial, select=targets)
        att.targeted = targeted
        if targeted.infra_error:  # Docker trouble is not the patch's fault: abort the task, don't count it
            raise SandboxError(f"sandbox error while verifying: {targeted.infra_error[:1500]}")
        att.still_failing = still_failing(targets, targeted)
        if att.still_failing:
            att.reason = "the originally failing tests still fail: " + ", ".join(att.still_failing[:10])
            return att

    att.scope = ctx.scope(ctx, diff) if ctx.scope else None
    _check_suite(ctx, sandbox, trial, att)
    if att.passed and att.scope is not None and ctx.confirm:
        att.scope, att.passed = None, False
        _check_suite(ctx, sandbox, trial, att)
    return att


def _check_suite(ctx: TaskContext, sandbox: Sandbox, trial: Path, att: PatchAttempt) -> None:
    """Run the suite, or att.scope of it, on the patched tree and fill in the verdict."""
    targets = ctx.task.failing_tests
    full = ctx.run_tests(sandbox, trial, select=att.scope)
    att.full = full
    if full.infra_error:
        raise SandboxError(f"sandbox error while verifying: {full.infra_error[:1500]}")
    if full.timed_out:  # a patch can hang the suite: that is a failed attempt
        att.reason = f"full suite did not complete: {full.summary()}"
        return
    att.still_failing = failing_in_full(targets, full, ctx.baseline_full) if targets else []
    known = ctx.baseline_full.failed if not ctx.baseline_full.infra_error else set()
    att.new_failures = sorted(full.failed - known - set(targets))
    if targets and not att.still_failing and att.new_failures:
        # The benchmark's reproduction rule: big suites have unrelated flaky tests, so each
        # new failure gets one more run on its own; only those that fail again count.
        again = ctx.run_tests(sandbox, trial, select=att.new_failures[:50])
        if not again.infra_error:
            att.passed_on_rerun = [t for t in att.new_failures[:50] if t in again.outcomes and t not in again.failed]
            att.new_failures = [t for t in att.new_failures if t not in att.passed_on_rerun]
    if targets:
        att.passed = not att.still_failing and not att.new_failures
    else:
        att.passed = not full.failed and full.exit_code == 0
    if att.passed:
        att.reason = f"green: {full.summary()}"
    elif att.still_failing:
        att.reason = "the originally failing tests fail in the full suite: " + ", ".join(att.still_failing[:10])
    else:
        att.reason = "the patch breaks other tests: " + ", ".join(att.new_failures[:10])


def attempt_feedback(att: PatchAttempt) -> str:
    """Error output sent back to the model after a red attempt."""
    if att.guard_violations or att.apply_error:
        return att.reason
    if att.build_error:
        return att.build_error
    run = att.full or att.targeted
    return describe_run(run) if run else att.reason

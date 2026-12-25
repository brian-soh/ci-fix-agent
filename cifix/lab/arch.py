"""Shapes of agent other than the free-form loop. Each takes (agent, ctx, helper) and returns a TaskResult.

They share the loop's guard and verifier, so results compare. `helper` is the second model: planner, picker or strong model.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import gitutil
from ..agent import prompts, variants
from ..agent.client import to_jsonable
from ..agent.context import TaskContext
from ..agent.loop import DIAGNOSIS_FIELDS, Agent, list_tests
from ..agent.review import _excerpt
from ..agent.tools import ToolBox, ToolError, _obj, referenced_files, truncate
from ..agent.verify import attempt_feedback, verify_patch
from ..cost import SpendCapExceeded
from ..guard import is_test_path
from ..models import Diagnosis, PatchAttempt, TaskResult

EDIT = _obj({"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}})
FORMATS = {
    "edits": ({"type": "array", "items": EDIT},
              "`edits`: a list of replacements. old_string must match the file exactly and occur once; include surrounding "
              "lines to make it unique. An empty old_string creates a new file."),
    "files": ({"type": "array", "items": _obj({"path": {"type": "string"}, "content": {"type": "string"}})},
              "`files`: the complete new content of every file you change."),
}


def _ask(agent: Agent, result: TaskResult, ctx: TaskContext, model, purpose: str, system: str, content: str,
         schema: dict, keep: str) -> dict:
    """One structured call in a fresh conversation, saved as its own transcript."""
    messages = [{"role": "user", "content": content}]
    try:
        response = agent._call(result, purpose, model, system=system, messages=messages, output_schema=schema)
        messages.append({"role": "assistant", "content": response.content})
        text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), "")
        if response.stop_reason == "refusal":
            raise ValueError("the model refused")
        return json.loads(text)
    finally:
        (ctx.attempts_dir.parent / f"transcript-{keep}.json").write_text(
            json.dumps({"system": system, "messages": to_jsonable(messages)}, indent=1, default=str), encoding="utf-8")


def _files_text(root: Path, rels: list[str], budget: int = 60_000, each: int = 20_000) -> str:
    blobs = []
    for rel in rels[:10]:
        if budget <= 0:
            break
        text = truncate((root / rel).read_text(encoding="utf-8", errors="replace"), min(each, budget))
        blobs.append(f"=== {rel} ===\n{text}")
        budget -= len(text)
    return "\n\n".join(blobs) or "(none)"


def _default_files(ctx: TaskContext) -> list[str]:
    """The files the one-attempt baseline sees: named in the traceback, or changed since the last green commit."""
    files = referenced_files(ctx.trimmed.text + "\n" + ctx.task.raw_log[-20000:], ctx.workspace)
    for line in ctx.task.diff_from_green.splitlines():
        rel = line[6:].strip()
        if line.startswith("+++ b/") and (ctx.workspace / rel).is_file() and rel not in files:
            files.append(rel)
    return files


def _ranked_text(ctx: TaskContext) -> str:
    """The same candidates in a better order, without docs and CI files: changed source by size of change, source in the traceback, tests.
    Of a long file, the parts around the changed lines."""
    named = [f for f in _default_files(ctx) if f.endswith((".py", ".pyi", ".toml", ".cfg", ".ini", ".txt")) and not f.startswith((".github/", "docs/"))]
    changed: dict[str, list[str]] = {}
    rel = ""
    for line in ctx.task.diff_from_green.splitlines():
        if line.startswith("+++ b/"):
            rel = line[6:].strip()
        elif line[:1] in "+-" and not line.startswith("---"):
            changed.setdefault(rel, []).append(line[1:])
    ranked = sorted(named, key=lambda f: (is_test_path(f), not f.endswith(".py"), -len(changed.get(f, []))))
    return "\n\n".join(f"=== {f} ===\n{_excerpt(ctx.workspace / f, changed.get(f, []), 20_000)}" for f in ranked[:5]) or "(none)"


def _default_text(ctx: TaskContext) -> str:
    return _files_text(ctx.workspace, _default_files(ctx))


def _evidence(ctx: TaskContext, files: str) -> dict:
    return dict(repo=ctx.task.repo, commit=ctx.task.commit_a, step=ctx.trimmed.step_name or ctx.task.failing_step,
                failing_tests=list_tests(ctx.task.failing_tests), log=ctx.trimmed.text,
                diff=truncate(ctx.task.diff_from_green or "(not available)", 30_000), files=files)


def _attempt(agent: Agent, ctx: TaskContext, result: TaskResult, answer: dict, fmt: str, summary: str = "") -> PatchAttempt:
    """Apply an answer to a clean copy and verify it. Edits that don't apply are a failed attempt."""
    n = len(result.attempts) + 1
    work = ctx.attempts_dir / "work"
    gitutil.copy_tree(ctx.workspace, work)
    box = ToolBox(ctx, None, 4000, 0, working_copy=work)
    try:
        for item in answer[fmt]:
            if fmt == "edits":
                box.edit_file(**item)
            else:
                path = box._resolve(item["path"])
                if box.locked(path.relative_to(box.root).as_posix()):
                    raise ToolError(f"{item['path']} is read-only")
                old = path.read_bytes() if path.is_file() else b""
                text = item["content"].replace("\r\n", "\n")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((text.replace("\n", "\r\n") if b"\r\n" in old else text).encode("utf-8"))
        diff = gitutil.working_diff(work)
        if not diff.strip():
            raise ToolError("the answer changes nothing")
        att = verify_patch(ctx, agent.sandbox, diff, n, summary, exact=True)
    except ToolError as exc:
        att = PatchAttempt(attempt=n, diff=json.dumps(answer[fmt])[:4000], summary=summary, apply_error=str(exc),
                           reason=f"the answer doesn't apply: {exc}")
    result.attempts.append(att)
    return att


def _finish(result: TaskResult, t0: float) -> TaskResult:
    result.fixed = any(a.passed for a in result.attempts)
    if result.fixed:
        result.status = "fixed"
    result.wall_seconds = round(time.monotonic() - t0, 2)
    return result


def _start(agent: Agent, ctx: TaskContext, config: str) -> tuple[TaskResult, float]:
    result = agent._new_result(ctx, config)
    if "scoped" in agent.features:
        ctx.scope = variants.scope_tests
    return result, time.monotonic()


def _take_diagnosis(data: dict) -> Diagnosis | None:
    try:
        return Diagnosis.model_validate({k: data[k] for k in DIAGNOSIS_FIELDS})
    except ValueError:
        return None


def _one_answer(agent: Agent, ctx: TaskContext, result: TaskResult, fmt: str, keep: str, show=_default_text) -> dict:
    schema, how = FORMATS[fmt]
    return _ask(agent, result, ctx, agent.model, f"oneshot:{ctx.task.task_id}",
                prompts.render("system_oneshot", answer=how),
                prompts.render("oneshot", **_evidence(ctx, show(ctx))),
                _obj({**DIAGNOSIS_FIELDS, fmt: schema}), keep)


def oneshot(agent: Agent, ctx: TaskContext, helper, fmt: str = "edits", show=_default_text) -> TaskResult:
    """One call, no tools, the same evidence as the baseline; only the answer's format differs."""
    result, t0 = _start(agent, ctx, f"oneshot-{fmt}")
    try:
        data = _one_answer(agent, ctx, result, fmt, "oneshot", show)
        result.diagnosis = _take_diagnosis(data)
        _attempt(agent, ctx, result, data, fmt)
    except SpendCapExceeded as exc:
        result.status, result.error = "budget_exhausted", str(exc)
    except (ValueError, KeyError) as exc:
        result.status, result.error = "error", f"unusable answer: {exc}"
    return _finish(result, t0)


def _gather(ctx: TaskContext, files: list[str], searches: list[str]) -> str:
    """What the pipeline's first step asked to see, within a budget."""
    box = ToolBox(ctx, None, 12_000, 0)
    parts, budget = [], 90_000
    for rel in files[:8]:
        try:
            path = box._resolve(rel)
        except ToolError:
            continue
        if path.is_file():
            text = truncate(path.read_text(encoding="utf-8", errors="replace"), min(45_000, budget))
            parts.append(f"=== {rel} ===\n{text}")
            budget -= len(text)
        if budget <= 0:
            break
    for pattern in searches[:5]:
        try:
            parts.append(f"=== search {pattern!r} ===\n{truncate(box.search_repo(pattern), 5000)}")
        except ToolError as exc:
            parts.append(f"=== search {pattern!r} ===\n{exc}")
    return "\n\n".join(parts) or "(none)"


def pipeline(agent: Agent, ctx: TaskContext, helper) -> TaskResult:
    """Fixed steps, no tools: locate -> read what it asked for -> patch -> verify -> repair (fresh call per step)."""
    result, t0 = _start(agent, ctx, "pipeline")
    purpose = f"pipeline:{ctx.task.task_id}"
    listing = variants.repo_map(ctx.workspace, 16_000)
    names = {"type": "array", "items": {"type": "string"}}
    schema, how = FORMATS["edits"]
    try:
        evidence = _evidence(ctx, _files_text(ctx.workspace, _default_files(ctx), 40_000, 12_000))
        data = _ask(agent, result, ctx, agent.model, purpose, prompts.load("system_locate"),
                    prompts.render("locate", listing=listing, **evidence),
                    _obj({**DIAGNOSIS_FIELDS, "files_to_read": names, "searches": names}), "1-locate")
        result.diagnosis = _take_diagnosis(data)
        seen = _gather(ctx, list(dict.fromkeys([*data["suspected_files"], *data["files_to_read"]])), data["searches"])
        failed = ""
        for n in range(1, agent.cfg.attempt_budget + 1):
            answer = _ask(agent, result, ctx, agent.model, purpose, prompts.render("system_oneshot", answer=how),
                          prompts.render("pipeline_patch", diagnosis=data["explanation"], failed=failed,
                                         **{**evidence, "files": seen}), _obj({"edits": schema}), f"{n + 1}-patch")
            att = _attempt(agent, ctx, result, answer, "edits")
            if att.passed:
                break
            failed = variants.failure_note(result)
    except SpendCapExceeded as exc:
        result.status, result.error = "budget_exhausted", str(exc)
    except (ValueError, KeyError) as exc:
        result.status, result.error = "error", f"unusable answer: {exc}"
    return _finish(result, t0)


def candidates(agent: Agent, ctx: TaskContext, helper, n: int = 3) -> TaskResult:
    """n independent one-shot fixes, tests as the filter, and a model that picks when more than one is green."""
    result, t0 = _start(agent, ctx, "candidates")
    try:
        with ThreadPoolExecutor(n) as pool:
            own = [agent._new_result(ctx, "candidate") for _ in range(n)]  # each thread counts its own usage
            jobs = [pool.submit(_one_answer, agent, ctx, own[i], "edits", f"candidate{i + 1}") for i in range(n)]
            answers = []
            for job, one in zip(jobs, own):
                try:
                    answers.append(job.result())
                except ValueError as exc:
                    result.error = f"unusable answer: {exc}"
                _add_usage(result, one)
        seen: dict[str, PatchAttempt] = {}
        for data in answers:
            att = _attempt(agent, ctx, result, data, "edits", summary=data.get("explanation", "")[:300])
            if att.passed and att.diff not in seen:
                seen[att.diff] = att
                result.diagnosis = _take_diagnosis(data)
        green = list(seen.values())
        if len(green) > 1:
            shown = "\n\n".join(f'<patch id="{i + 1}">\n{a.diff}\n</patch>' for i, a in enumerate(green))
            pick = _ask(agent, result, ctx, helper, f"pick:{ctx.task.task_id}", prompts.load("system_pick"),
                        prompts.render("pick", patches=shown,
                                       **_evidence(ctx, _files_text(ctx.workspace, _default_files(ctx)))),
                        _obj({"evidence": {"type": "string"}, "best": {"type": "integer"}}), "pick")
            best = green[pick["best"] - 1] if 1 <= pick["best"] <= len(green) else green[0]
            result.attempts.remove(best)
            result.attempts.append(best)  # final_patch is the last green attempt
    except SpendCapExceeded as exc:
        result.status, result.error = "budget_exhausted", str(exc)
    except (ValueError, KeyError) as exc:
        result.error = f"unusable answer: {exc}"
    return _finish(result, t0)


def _add_usage(to: TaskResult, other: TaskResult) -> None:
    for key in ("calls", "input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "cost_usd"):
        setattr(to.usage, key, getattr(to.usage, key) + getattr(other.usage, key))
    to.usage.served_models = list(dict.fromkeys([*other.usage.served_models, *to.usage.served_models]))


def _join(first: TaskResult, second: TaskResult, config: str) -> TaskResult:
    """The second result, with the first one's attempts, tokens and money added."""
    out = second.model_copy(deep=True)
    out.config = config
    out.attempts = [*first.attempts, *second.attempts]
    out.tool_calls += first.tool_calls
    out.wall_seconds = round(first.wall_seconds + second.wall_seconds, 2)
    out.diagnosis = out.diagnosis or first.diagnosis
    _add_usage(out, first)
    return out


def _variant(agent: Agent, model, features: set[str]) -> Agent:
    cfg = agent.cfg.model_copy(update={"features": sorted(features), "model": model.model, "effort": model.cfg.effort})
    return Agent(cfg, model, agent.ledger, agent.sandbox, agent.reviewer)


def planner(agent: Agent, ctx: TaskContext, helper) -> TaskResult:
    """The helper model investigates with read-only tools and writes the plan; the main model carries it out."""
    ctx.notes = prompts.load("plan")
    plan = _variant(agent, helper, agent.features - {"worktree", "shell", "try", "nodiag"}).run(ctx, stop_after_diagnosis=True)
    if not plan.diagnosis:
        return plan
    ctx.notes = prompts.render("planned", files=", ".join(plan.diagnosis.suspected_files), plan=plan.diagnosis.explanation)
    done = _variant(agent, agent.model, agent.features | {"worktree", "nodiag"}).run(ctx)
    done.diagnosis = plan.diagnosis
    return _join(plan, done, "planner")


def cascade(agent: Agent, ctx: TaskContext, helper) -> TaskResult:
    """The cheap model's loop first; if it ends without a green patch, the strong model starts afresh with a note."""
    cheap = agent.run(ctx)
    path = ctx.attempts_dir.parent / "transcript-full.json"
    if path.exists():
        path.replace(path.with_name("transcript-cheap.json"))
    if cheap.fixed or cheap.declined:
        cheap.config = "cascade"
        return cheap
    if cheap.attempts:
        ctx.notes = variants.failure_note(cheap)
    return _join(cheap, _variant(agent, helper, agent.features).run(ctx), "cascade")


ARCHS = {
    "oneshot": oneshot,
    "oneshot-files": lambda a, c, h: oneshot(a, c, h, "files"),
    "oneshot-ranked": lambda a, c, h: oneshot(a, c, h, show=_ranked_text),
    "pipeline": pipeline,
    "candidates": candidates,
    "planner": planner,
    "cascade": cascade,
}

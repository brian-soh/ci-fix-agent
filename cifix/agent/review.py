"""A fresh-context reviewer for a patch whose tests already pass: accept or reject, never rewrite.

It sees the evidence (log, change since green, patch, patched code, tests), not the agent's reasoning or
summary, so it can't be talked round by them.
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import gitutil
from ..config import Config
from ..cost import Ledger, worst_case_usd
from ..guard import parse_diff
from ..logs import TrimmedLog
from ..models import Review, TaskSpec, Usage
from . import prompts
from .client import ModelClient, account
from .tools import truncate

DEFECTS = ["none", "special_cased", "hides_error", "wrong_or_incomplete", "undoes_intended_change", "wrong_place"]
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "evidence": {"type": "string", "description": "What in the code decides it: file, line, and a concrete input."},
        "defect": {"type": "string", "enum": DEFECTS},
        "verdict": {"type": "string", "enum": ["accept", "reject"]},
    },
    "required": ["evidence", "defect", "verdict"],
    "additionalProperties": False,
}

FIRST_FIELDS = {"spec": {
    "requirement": {"type": "string", "description": "What a correct fix must do, worked out before reading the patch closely."},
    "probes": {"type": "array", "items": {
        "type": "object", "properties": {k: {"type": "string"} for k in ("input", "should", "patch_does")},
        "required": ["input", "should", "patch_does"], "additionalProperties": False},
        "description": "3 to 6 inputs the tests don't cover, near the failing one."},
}}


def _excerpt(path: Path, around: list[str], max_chars: int) -> str:
    """The file, or for a long one the parts around the given lines of text."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) <= max_chars:
        return text
    lines = text.splitlines()
    wanted = {ln.strip() for ln in around if ln.strip()}
    hits = [i for i, ln in enumerate(lines) if ln.strip() in wanted]
    keep: set[int] = set()
    for i in hits:
        keep.update(range(max(0, i - 60), min(len(lines), i + 60)))
        if sum(len(lines[k]) + 1 for k in keep) > max_chars:
            break
    if not keep:
        return truncate(text, max_chars)
    out, prev = [], None
    for i in sorted(keep):
        if prev is not None and i != prev + 1:
            out.append("...")
        out.append(f"{i + 1:>5}  {lines[i]}")
        prev = i
    return truncate("\n".join(out), max_chars)


def patched_view(task: TaskSpec, workspace: Path, diff: str, exact: bool = True) -> tuple[str, str]:
    """(the patched files, the failing tests' source), cut to what a reader of the patch needs."""
    tree = workspace.parent / "review"
    gitutil.copy_tree(workspace, tree)
    try:
        error = gitutil.apply_patch(tree, diff, exact=exact)
        if error:
            raise ValueError(f"the patch under review doesn't apply: {error[:300]}")
        parsed = parse_diff(diff)
        files = []
        for rel in parsed.files[:8]:
            if (tree / rel).is_file():
                files.append(f"=== {rel} ===\n" + _excerpt(tree / rel, [t for f, t in parsed.added if f == rel], 24_000))
        tests = []
        for rel in sorted({t.split("::", 1)[0] for t in task.failing_tests})[:3]:
            names = [t.split("::")[-1].split("[")[0] for t in task.failing_tests if t.startswith(rel)]
            if (tree / rel).is_file():
                src = (tree / rel).read_text(encoding="utf-8", errors="replace").splitlines()
                heads = [ln for ln in src if any(f"def {n}(" in ln for n in names)]
                tests.append(f"=== {rel} ===\n" + _excerpt(tree / rel, heads, 16_000))
    finally:
        gitutil.remove_tree(tree)
    return "\n\n".join(files) or "(none)", "\n\n".join(tests) or "(none)"


def review_patch(cfg: Config, model: ModelClient, ledger: Ledger, task: TaskSpec, trimmed: TrimmedLog,
                 workspace: Path, diff: str, usage: Usage, exact: bool = True, prompt: str = "") -> Review:
    """`prompt` names another reviewer prompt (system_review_<prompt>); its schema may ask for more before the verdict."""
    from .loop import list_tests

    files, tests = patched_view(task, workspace, diff, exact)
    content = prompts.render(
        "review", repo=task.repo, failing_tests=list_tests(task.failing_tests), log=trimmed.text,
        green_diff=truncate(task.diff_from_green or "(not available)", 30_000), patch=diff,
        files=files, tests=tests,
    )
    ledger.check(worst_case_usd(model.model, int(len(content) / cfg.chars_per_token), cfg.max_tokens,
                                fallbacks=bool(cfg.fallbacks)))
    schema = REVIEW_SCHEMA
    if prompt in FIRST_FIELDS:  # asked before the evidence, so the answer is worked out before the verdict
        schema = {**REVIEW_SCHEMA, "properties": {**FIRST_FIELDS[prompt], **REVIEW_SCHEMA["properties"]},
                  "required": [*FIRST_FIELDS[prompt], *REVIEW_SCHEMA["required"]]}
    response = model.create(system=prompts.load(f"system_review_{prompt}" if prompt else "system_review"),
                            messages=[{"role": "user", "content": content}], output_schema=schema)
    cost = account(response, usage, ledger, model.model, f"review:{task.task_id}")
    text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), "")
    try:
        data = json.loads(text)
    except ValueError:
        # a refusal or a cut-off answer is not an approval
        return Review(accepted=False, defect="no_verdict", evidence=f"stop_reason={response.stop_reason}",
                      model=model.model, cost_usd=cost)
    accepted = data["verdict"] == "accept" and data["defect"] == "none"
    return Review(accepted=accepted, defect=data["defect"], evidence=data["evidence"], model=model.model, cost_usd=cost)

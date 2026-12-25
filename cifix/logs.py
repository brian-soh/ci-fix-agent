"""Trim a raw GitHub Actions job log to the failing step, the first error and its traceback."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_TS = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z ?")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_SECTION = re.compile(r"^=+ (FAILURES|ERRORS|short test summary info|warnings summary|PASSES) =+$")
_FINAL = re.compile(r"^=+ .*\b(failed|passed|errors?|skipped|deselected|no tests ran)\b.*=+$")
_TEST_HEADER = re.compile(r"^_{3,} (.+?) _{3,}$")
_SUMMARY_LINE = re.compile(r"^(FAILED|ERROR) (.+?)(?: - .*)?$")


@dataclass
class Step:
    name: str
    lines: list[str] = field(default_factory=list)

    @property
    def has_error(self) -> bool:
        return any(line.startswith("##[error]") for line in self.lines)


def clean(raw: str) -> list[str]:
    out = []
    for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = _ANSI.sub("", _TS.sub("", line))
        out.append(line.rstrip())
    return out


def split_steps(lines: list[str]) -> list[Step]:
    steps = [Step("Set up job")]
    for line in lines:
        if line.startswith("##[group]Run "):
            steps.append(Step(line[len("##[group]Run ") :].strip()))
        steps[-1].lines.append(line)
    return [s for s in steps if s.lines]


def failing_step(steps: list[Step]) -> Step:
    for s in steps:
        if s.has_error:
            return s
    for s in steps:
        if any(_SECTION.match(line) for line in s.lines):
            return s
    return steps[-1]


def parse_failed_tests(text: str) -> list[str]:
    """Node IDs from pytest's short test summary (FAILED x::y / ERROR x)."""
    seen: dict[str, None] = {}
    for line in clean(text):
        m = _SUMMARY_LINE.match(line.strip())
        if m and ("::" in m.group(2) or m.group(2).endswith(".py")):
            seen[m.group(2).strip()] = None
    return list(seen)


def _block(lines: list[str], start: int, stop_pred) -> list[str]:
    out = [lines[start]]
    for line in lines[start + 1 :]:
        if stop_pred(line):
            break
        out.append(line)
    return out


def _fit(lines: list[str], max_chars: int, head_share: float = 0.4) -> list[str]:
    text_len = sum(len(line) + 1 for line in lines)
    if text_len <= max_chars:
        return lines
    head_budget = int(max_chars * head_share)
    tail_budget = max_chars - head_budget
    head, used = [], 0
    for line in lines:
        if used + len(line) + 1 > head_budget:
            break
        head.append(line)
        used += len(line) + 1
    tail, used = [], 0
    for line in reversed(lines[len(head) :]):
        if used + len(line) + 1 > tail_budget:
            break
        tail.append(line)
        used += len(line) + 1
    tail.reverse()
    omitted = len(lines) - len(head) - len(tail)
    return head + [f"... [{omitted} lines omitted] ..."] + tail


@dataclass
class TrimmedLog:
    step_name: str
    text: str
    failed_tests: list[str]


def trim_log(raw: str, token_budget: int = 8000, chars_per_token: float = 3.0) -> TrimmedLog:
    lines = clean(raw)
    steps = split_steps(lines)
    step = failing_step(steps)
    body = [line for line in step.lines if not line.startswith(("##[group]", "##[endgroup]"))]
    error_lines = [line for line in body if line.startswith("##[error]")]
    max_chars = int(token_budget * chars_per_token)

    first_failure: list[str] = []
    summary: list[str] = []
    in_section = None
    for i, line in enumerate(body):
        sec = _SECTION.match(line)
        if sec:
            in_section = sec.group(1)
            if in_section == "short test summary info" and not summary:
                summary = _block(body, i, lambda ln: ln.startswith("##[") )
            continue
        if in_section in ("FAILURES", "ERRORS") and not first_failure and _TEST_HEADER.match(line):
            first_failure = _block(
                body, i, lambda ln: bool(_TEST_HEADER.match(ln) or _SECTION.match(ln) or _FINAL.match(ln))
            )
    if not summary:
        finals = [line for line in body if _FINAL.match(line)]
        summary = finals[-1:]

    parts = [f"Failing step: {step.name}"]
    if error_lines:
        parts.append(error_lines[0])
    if first_failure:
        parts.append("")
        parts.append("--- first failure ---")
        parts.extend(_fit(first_failure, int(max_chars * 0.75)))
        if summary:
            parts.append("")
            parts.append("--- short test summary ---")
            parts.extend(_fit(summary, int(max_chars * 0.2), head_share=0.6))
    else:
        # No pytest failure sections (e.g. an import error before collection): keep the tail.
        tail = [line for line in body if not line.startswith("##[error]")]
        parts.append("")
        parts.append("--- end of step output ---")
        parts.extend(_fit(tail[-400:], int(max_chars * 0.9), head_share=0.2))

    text = "\n".join(parts)
    if len(text) > max_chars:  # final guard
        text = "\n".join(_fit(text.split("\n"), max_chars))
    return TrimmedLog(step_name=step.name, text=text, failed_tests=parse_failed_tests("\n".join(body)))


def as_actions_log(step_name: str, output: str, exit_code: int) -> str:
    """Wrap local test output in the shape of a GitHub Actions job log."""
    return "\n".join(
        [
            "##[group]Run actions/checkout@v4",
            "##[endgroup]",
            f"##[group]Run {step_name}",
            step_name,
            "##[endgroup]",
            output.rstrip(),
            f"##[error]Process completed with exit code {exit_code}.",
        ]
    )

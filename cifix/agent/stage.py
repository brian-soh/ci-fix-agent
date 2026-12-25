"""What the stages around the fix loop share: a small tool loop, one-shot JSON questions, and safe text from GitHub."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..cost import SpendCapExceeded
from ..models import Usage
from .client import ModelClient, to_jsonable
from .loop import MAX_NUDGES, Agent
from .tools import ToolBox

Finish = Callable[[dict], tuple[str, bool, bool]]  # arguments -> (answer, is_error, done)


class Stage(BaseModel):
    """What one stage cost, and why it ended early if it did."""

    usage: Usage = Field(default_factory=Usage)
    tool_calls: int = 0
    error: str | None = None


def visible_text(text: str) -> str:
    """What a person sees of a GitHub comment: no HTML comments, link-definition comments or invisible characters,
    which are the usual places to hide instructions for an agent."""
    text = re.sub(r"<!--.*?(-->|\Z)", "", text or "", flags=re.S)
    text = re.sub(r"(?m)^\s*\[[^\]]*\]:\s*(#|<>).*$", "", text)
    return "".join(
        ch for ch in text.replace("\r\n", "\n")
        if ch in "\n\t" or not (unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cn")
                                or 0xFE00 <= ord(ch) <= 0xFE0F or 0xE0100 <= ord(ch) <= 0xE01EF)
    ).strip()


def escaped(text: str) -> str:
    """Text that can't close the tag it is wrapped in."""
    return re.sub(r"<\s*/\s*(?=untrusted_)", r"<\\/", text, flags=re.I)


def untrusted(source: str, text: str) -> str:
    return f'<untrusted_input source="{source}">\n{escaped(text)}\n</untrusted_input>'


def ask_json(agent: Agent, stage: Stage, purpose: str, system: str, content: str, schema: dict,
             model: ModelClient | None = None) -> dict | None:
    """One question with a structured answer. None if there was no usable answer (a refusal, a cut-off)."""
    response = agent._call(stage, purpose, model=model, system=system,
                           messages=[{"role": "user", "content": content}], output_schema=schema)
    text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), "")
    try:
        return json.loads(text)
    except ValueError:
        return None


def run_stage(agent: Agent, stage: Stage, purpose: str, system: str, prompt: str, tools: list[dict[str, Any]],
              toolbox: ToolBox, finish: dict[str, Finish], transcript: Path) -> None:
    """Let the model use the tools until one of the `finish` tools says it is done, or a budget runs out."""
    messages: list = [{"role": "user", "content": prompt}]
    nudges = 0
    try:
        while True:
            stage.error = agent._over_budget(stage)
            if stage.error:
                return
            response = agent._call(stage, purpose, system=system, messages=messages, tools=tools)
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "refusal":
                stage.error = "model refused"
                return
            calls = [b for b in response.content if getattr(b, "type", None) == "tool_use"]
            if not calls:
                if nudges >= MAX_NUDGES:
                    stage.error = f"model stopped without an answer (stop_reason={response.stop_reason})"
                    return
                nudges += 1
                messages.append({"role": "user", "content": f"Continue the task: call {' or '.join(finish)}."})
                continue
            results, done = [], False
            for call in calls:
                stage.tool_calls += 1
                args = call.input if isinstance(call.input, dict) else {}
                if done:
                    content, is_error = "Already finished.", True
                elif call.name in finish:
                    content, is_error, done = finish[call.name](args)
                else:
                    content, is_error = toolbox.call(call.name, args)
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": content, "is_error": is_error})
            messages.append({"role": "user", "content": results})
            if done:
                return
    except SpendCapExceeded as exc:
        stage.error = str(exc)
    finally:
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcript.write_text(json.dumps({"system": system, "messages": to_jsonable(messages)}, indent=1, default=str),
                              encoding="utf-8")

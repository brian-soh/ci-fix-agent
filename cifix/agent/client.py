"""The model client: one streamed Messages API call per turn, with prompt caching,
adaptive thinking (the model default), an effort level and a server-side refusal fallback.
Every call is checked against and recorded in the spend ledger."""

from __future__ import annotations

from typing import Any, Protocol

from ..config import NO_FALLBACK, Config
from ..cost import Ledger
from ..models import Usage

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ModelClient(Protocol):
    model: str

    def create(self, *, system: str, messages: list, tools: list | None = None,
               output_schema: dict | None = None) -> Any: ...


class AnthropicModel:
    def __init__(self, cfg: Config, api_key: str):
        import anthropic

        self.cfg = cfg
        self.model = cfg.model
        self.client = anthropic.Anthropic(api_key=api_key, max_retries=4)

    def create(self, *, system: str, messages: list, tools: list | None = None,
               output_schema: dict | None = None) -> Any:
        output_config: dict[str, Any] = {"effort": self.cfg.effort}
        if output_schema:
            output_config["format"] = {"type": "json_schema", "schema": output_schema}
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.cfg.max_tokens,
            "system": system,
            "messages": messages,
            "cache_control": {"type": "ephemeral"},  # caches the growing conversation prefix
            "output_config": output_config,
        }
        if tools:
            params["tools"] = tools
        if self.cfg.fallbacks and self.model not in NO_FALLBACK:
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = self.cfg.fallbacks
        with self.client.beta.messages.stream(**params) as stream:
            return stream.get_final_message()


def fallback_used(response: Any) -> bool:
    iterations = getattr(getattr(response, "usage", None), "iterations", None) or []
    if any(getattr(it, "type", None) == "fallback_message" for it in iterations):
        return True
    return any(getattr(b, "type", None) == "fallback" for b in getattr(response, "content", []) or [])


def account(response: Any, usage: Usage, ledger: Ledger, model: str, purpose: str) -> float:
    u = response.usage
    inp = getattr(u, "input_tokens", 0) or 0
    out = getattr(u, "output_tokens", 0) or 0
    cw = getattr(u, "cache_creation_input_tokens", 0) or 0
    cr = getattr(u, "cache_read_input_tokens", 0) or 0
    served = getattr(response, "model", None) or model
    cost = ledger.record(purpose, model, served, inp, out, cw, cr)
    usage.calls += 1
    usage.input_tokens += inp
    usage.output_tokens += out
    usage.cache_creation_input_tokens += cw
    usage.cache_read_input_tokens += cr
    usage.cost_usd += cost
    if served not in usage.served_models:
        usage.served_models.append(served)
    usage.fallback_used = usage.fallback_used or fallback_used(response) or served != model
    return cost


def to_jsonable(messages: list) -> list:
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            content = [c.model_dump(mode="json", exclude_none=True) if hasattr(c, "model_dump") else c for c in content]
        out.append({**m, "content": content})
    return out

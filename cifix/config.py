"""Configuration: model, budgets, test command, sandbox limits, prices, paths.

Values come from defaults below, then `cifix.toml` in the project root, then CLI flags.
Secrets (ANTHROPIC_API_KEY, GITHUB_TOKEN) are read from the environment only.
"""

from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Price(BaseModel):
    """US dollars per million tokens."""

    input: float
    cache_write_5m: float
    cache_read: float
    output: float
    # A request whose whole prompt (cached tokens included) is longer than this pays `long_factor` times every price.
    long_over: int | None = None
    long_factor: float = 1.0

    def at(self, prompt_tokens: int) -> Price:
        if self.long_over is None or prompt_tokens <= self.long_over:
            return self
        f = self.long_factor
        return Price(input=self.input * f, cache_write_5m=self.cache_write_5m * f, cache_read=self.cache_read * f,
                     output=self.output * f)


# From https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-18).
# The last three are possible server-side fallback targets, listed so a fallback
# is priced at the model that actually served it.
PRICES: dict[str, Price] = {
    "claude-sonnet-5-5": Price(input=2.00, cache_write_5m=2.50, cache_read=0.10, output=10.00),
    "claude-opus-5-5": Price(input=4.00, cache_write_5m=5.00, cache_read=0.20, output=20.00),
    "claude-sonnet-5": Price(input=2.00, cache_write_5m=2.50, cache_read=0.20, output=10.00),
    "claude-opus-5": Price(input=5.00, cache_write_5m=6.25, cache_read=0.50, output=25.00),
    "claude-opus-4-8": Price(input=5.00, cache_write_5m=6.25, cache_read=0.50, output=25.00),
    # Read 2026-12-24 for the design experiments, on the pricing page and each model's own page.
    "claude-sonnet-5-6": Price(input=2.00, cache_write_5m=2.50, cache_read=0.10, output=10.00),
    "claude-opus-5-6": Price(input=4.00, cache_write_5m=5.00, cache_read=0.20, output=20.00),
    "claude-haiku-5-5": Price(input=0.10, cache_write_5m=0.125, cache_read=0.01, output=0.50,
                              long_over=100_000, long_factor=5.0),
    "claude-fable-5-2": Price(input=8.00, cache_write_5m=10.00, cache_read=0.20, output=40.00),
}
# Models the server may hand a refused request to: what the dearest answer to a request with fallbacks can cost.
FALLBACK_TARGETS = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-sonnet-5", "claude-opus-5", "claude-opus-4-8")
# Models without server-side fallback (Prompting Claude Haiku 5.5, read 2026-12-24).
NO_FALLBACK = ("claude-haiku-5-5",)


class SandboxConfig(BaseModel):
    cpus: float = 2.0
    memory: str = "4g"
    pids_limit: int = 512
    test_timeout_s: int = 600
    output_tail_chars: int = 20_000


class Config(BaseModel):
    model: str = "claude-sonnet-5-5"
    effort: str = "medium"  # low | medium | high | xhigh | max
    max_tokens: int = 32_000  # per response; requests are streamed
    fallbacks: str | None = "default"  # server-side refusal fallback; None turns it off

    # Loop variants under test (see FEATURES in agent/loop.py). Empty = the v1 loop of the design doc.
    features: list[str] = Field(default_factory=list)
    review_model: str | None = None  # who reviews with the review feature; None = the same model as the agent

    attempt_budget: int = 3
    # Per-task budgets. Tokens count every input token sent (cached or not) plus output.
    token_budget_per_task: int = 2_000_000
    cost_budget_per_task_usd: float = 2.00
    max_tool_calls_per_task: int = 60
    max_run_tests_calls_per_task: int = 6

    log_token_budget: int = 8_000
    tool_output_token_budget: int = 6_000
    chars_per_token: float = 3.0  # conservative estimate for code and logs

    spend_cap_usd: float = 100.0  # across every paid run of the project

    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)

    # Live mode safety limits
    allowlist: list[str] = Field(default_factory=list)
    daily_pr_cap: int = 3
    max_review_rounds: int = 5  # times the agent answers comments on one PR before it stops and asks you

    # Sections of Google's Python style guide to leave out, per repository whose own style differs:
    # {"owner/name": ["2.2", "3.2"]}, or ["all"]. See cifix/standards.py.
    style_waivers: dict[str, list[str]] = Field(default_factory=dict)

    data_dir: Path = PROJECT_ROOT / "data"
    work_dir: Path = PROJECT_ROOT / ".cifix"

    @property
    def spend_db(self) -> Path:
        return self.data_dir / "spend.db"

    @property
    def bench_db(self) -> Path:
        return self.data_dir / "cifix.db"

    @property
    def results_dir(self) -> Path:
        return self.data_dir / "results"


def load_config(path: Path | None = None, **overrides) -> Config:
    path = path or PROJECT_ROOT / "cifix.toml"
    data: dict = {}
    if path.exists():
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    data.update({k: v for k, v in overrides.items() if v is not None})
    return Config(**data)


def get_secret(name: str) -> str | None:
    """Read a secret from the process environment.

    On Windows a variable set at User scope after this process started is not in
    os.environ yet, so fall back to HKCU\\Environment (the user's environment).
    """
    value = os.environ.get(name)
    if value:
        return value
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, _ = winreg.QueryValueEx(key, name)
                return str(value) or None
        except OSError:
            return None
    return None

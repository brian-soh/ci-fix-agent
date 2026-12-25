"""Structured data passed between components and stored with results."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class CauseCategory(StrEnum):
    DEPENDENCY = "dependency_or_version"
    IMPORT = "import_or_missing_module"
    TYPE_ATTR = "type_or_attribute_error"
    LOGIC = "logic_bug"
    CONFIG_ENV = "config_or_environment"
    FLAKY = "flaky_test"


class Diagnosis(BaseModel):
    failing_step: str
    failing_tests: list[str]
    cause_category: CauseCategory
    suspected_files: list[str]
    explanation: str

    @field_validator("cause_category", mode="before")
    @classmethod
    def _casefold(cls, v):
        # structured outputs don't guarantee enum capitalization
        return v.strip().lower() if isinstance(v, str) else v


class EnvSpec(BaseModel):
    """How to build the sandbox image for a repo at a commit."""

    python: str = "3.12"
    apt_packages: list[str] = Field(default_factory=list)
    # Shell commands run at image build time, with network, from /src.
    install: list[str] = Field(default_factory=lambda: ["pip install --no-cache-dir pytest"])
    # Resolve packages as of this date (uv --exclude-newer) to reproduce old failures.
    exclude_newer: str | None = None
    # Per-repo override of the sandbox's test time limit, for slow suites. Not part of key(): it doesn't
    # change what a run computes, only how long it may take.
    test_timeout_s: int | None = None

    def key(self) -> str:
        import hashlib

        return hashlib.sha256(self.model_dump_json(exclude={"test_timeout_s"}).encode()).hexdigest()[:12]


class TestRun(BaseModel):
    """One run of the test command in the sandbox."""

    __test__ = False  # not a pytest class

    args: list[str]
    exit_code: int
    timed_out: bool = False
    duration_s: float = 0.0
    outcomes: dict[str, str] = Field(default_factory=dict)  # nodeid -> passed|failed|error|skipped|xfailed|xpassed
    collection_errors: dict[str, str] = Field(default_factory=dict)  # nodeid -> message
    output: str = ""  # tail of stdout+stderr
    infra_error: str | None = None  # docker or runner failure, not a test failure

    @property
    def failed(self) -> set[str]:
        bad = {n for n, o in self.outcomes.items() if o in ("failed", "error")}
        return bad | set(self.collection_errors)

    @property
    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for o in self.outcomes.values():
            out[o] = out.get(o, 0) + 1
        if self.collection_errors:
            out["collection_error"] = len(self.collection_errors)
        return out

    def summary(self) -> str:
        if self.infra_error:
            return f"sandbox error: {self.infra_error}"
        if self.timed_out:
            return f"timed out after {self.duration_s:.0f}s"
        parts = ", ".join(f"{v} {k}" for k, v in sorted(self.counts.items())) or "no tests ran"
        return f"exit {self.exit_code}: {parts} in {self.duration_s:.1f}s"


class PatchAttempt(BaseModel):
    attempt: int
    diff: str
    summary: str = ""
    guard_violations: list[str] = Field(default_factory=list)
    apply_error: str | None = None
    build_error: str | None = None  # the patch's dependency changes don't install
    targeted: TestRun | None = None
    full: TestRun | None = None
    scope: list[str] | None = None  # test files `full` was limited to; None = the whole suite
    new_failures: list[str] = Field(default_factory=list)
    passed_on_rerun: list[str] = Field(default_factory=list)  # new failures in the full run that passed alone (flaky)
    still_failing: list[str] = Field(default_factory=list)
    passed: bool = False
    reason: str = ""
    review: Review | None = None  # with the review feature, the verdict on the first green patch


class Usage(BaseModel):
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float = 0.0
    served_models: list[str] = Field(default_factory=list)
    fallback_used: bool = False

    @property
    def total_tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_input_tokens
            + self.cache_read_input_tokens
        )


class Decline(BaseModel):
    """The agent's answer when a source patch isn't the right correction (feature `honest`)."""

    reason: str
    evidence: str


class Review(BaseModel):
    """A fresh reviewer's verdict on a green patch."""

    accepted: bool
    defect: str  # none, or what's wrong
    evidence: str
    model: str
    cost_usd: float = 0.0
    sent_back: bool = False  # the agent was given this objection
    kept: bool = False  # and stood by its patch
    checked: str | None = None  # feature counter: what running the objection as a script showed
    script: str = ""


class TaskSpec(BaseModel):
    """A failure to fix. commit_b, human_* and cause_label are the answer key: never shown to the agent."""

    task_id: str
    repo: str  # owner/name, or fixture:<name>
    commit_a: str
    green_commit: str | None = None
    failing_tests: list[str] = Field(default_factory=list)
    failing_step: str = ""
    raw_log: str = ""
    diff_from_green: str = ""
    test_cmd: list[str] = Field(default_factory=lambda: ["python", "-m", "pytest", "-q"])
    env: EnvSpec = Field(default_factory=EnvSpec)
    # answer key
    commit_b: str | None = None
    human_diff: str | None = None
    human_files: list[str] = Field(default_factory=list)
    cause_label: CauseCategory | None = None
    split: str | None = None  # dev | test
    # provenance (benchmark tasks): run ids, workflow, branch, how the label was set
    meta: dict = Field(default_factory=dict)


class TaskResult(BaseModel):
    task_id: str
    config: str  # baseline | full
    model: str
    prompt_version: str
    features: list[str] = Field(default_factory=list)
    started_at: str
    wall_seconds: float = 0.0
    status: str = "not_fixed"  # fixed | not_fixed | declined | budget_exhausted | refused | error
    fixed: bool = False
    diagnosis: Diagnosis | None = None
    declined: Decline | None = None
    attempts: list[PatchAttempt] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    tool_calls: int = 0
    diagnosis_file_hit: bool | None = None
    cause_match: bool | None = None
    error: str | None = None

    @property
    def final_patch(self) -> PatchAttempt | None:
        """The patch to propose. None if nothing passed, or the agent withdrew its patch after a review."""
        return None if self.declined else next((a for a in reversed(self.attempts) if a.passed), None)

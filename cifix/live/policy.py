"""What each repository says about outside and AI-assisted pull requests, read on 2026-12-24.

Sources and links: `research_notes/CI repair agent design methods/pr_acceptance_and_policies.md`.
Policies change: re-read the linked file on the day of a PR. A repo that isn't listed is UNSTATED, and
silence is not permission.
"""

from __future__ import annotations

from dataclasses import dataclass

READ_ON = "2026-12-24"
BLOCKED = "blocked"  # outside or AI-written PRs are refused
GATED = "gated"  # an issue, discussion or assignment has to come first
CONDITIONS = "conditions"  # open, with rules for AI-assisted work
UNSTATED = "unstated"  # no AI policy found


@dataclass(frozen=True)
class Policy:
    status: str
    note: str = ""


POLICIES: dict[str, Policy] = {
    "textualize/rich": Policy(BLOCKED, "collaborators only"),
    "psf/requests": Policy(BLOCKED, "collaborators only; closes PRs listing an LLM as co-author"),
    "pallets/click": Policy(BLOCKED, "AI-looking work from newcomers is closed, author likely blocked"),
    "pallets/flask": Policy(BLOCKED, "same policy as click"),
    "pallets/werkzeug": Policy(BLOCKED, "same policy as click (Pallets-wide)"),
    "openai/openai-agents-python": Policy(BLOCKED, "collaborators only; open an issue instead"),
    "pydantic/pydantic": Policy(BLOCKED, "no outside code; can bring a permanent ban"),
    "pydantic/pydantic-settings": Policy(BLOCKED, "assumed same as pydantic: not checked separately"),
    "matplotlib/matplotlib": Policy(BLOCKED, "agents may not open PRs or work across several projects at once"),
    "scikit-learn/scikit-learn": Policy(BLOCKED, "not suited to automatic processing by AI tools"),
    "modelcontextprotocol/python-sdk": Policy(GATED, "needs an open issue assigned to you or labelled help wanted"),
    "fastapi/fastapi": Policy(GATED, "start a Discussion; PR only if a team member asks"),
    "kedro-org/kedro": Policy(GATED, "only tickets on the open-source board; DCO sign-off"),
    "encode/httpx": Policy(GATED, "start with a discussion"),
    "benoitc/gunicorn": Policy(GATED, "bugs start in Discussions; needs a test"),
    "huggingface/transformers": Policy(GATED, "triaged issue, or a script failing on main if no issue exists"),
    "pandas-dev/pandas": Policy(GATED, "claim a triaged issue; agents may not open PRs"),
    "django/django": Policy(GATED, "claimed Trac ticket; disclosure box"),
    "pypa/virtualenv": Policy(CONDITIONS, "you read and tested everything; no fully automated submissions"),
    "reflex-dev/reflex": Policy(CONDITIONS, "a human is responsible; every changed line needs a real test"),
    "marimo-team/marimo": Policy(CONDITIONS, "say it's agent-written at the top; start as draft; CLA"),
    "holoviz/panel": Policy(CONDITIONS, "issue first; disclose tool; write the description yourself; Assisted-by"),
    "ansible/ansible-lint": Policy(CONDITIONS, "full responsibility; Assisted-by suggested"),
    "pytest-dev/pytest": Policy(CONDITIONS, "credit the tool in a trailer; purely agentic PRs are closed"),
    "agronholm/anyio": Policy(CONDITIONS, "only problems real users hit; keep the template"),
    "python-trio/trio": Policy(CONDITIONS, "an AI-written description gets the PR closed"),
    "numpy/numpy": Policy(CONDITIONS, "disclose; no AI-written description; a person must submit"),
    "sphinx-doc/sphinx": Policy(CONDITIONS, "disclose; same rules as numpy"),
}


def policy_for(repo: str) -> Policy:
    return POLICIES.get(repo.lower(), Policy(UNSTATED, "no AI policy found: silence is not permission"))

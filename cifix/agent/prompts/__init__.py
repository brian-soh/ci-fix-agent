"""Versioned prompts. Bump PROMPT_VERSION and add *_v<N>.md files for any prompt change;
the version is stored with every result so runs stay comparable."""

from __future__ import annotations

from pathlib import Path
from string import Template

PROMPT_VERSION = "v1"
_DIR = Path(__file__).resolve().parent


def load(name: str, version: str = PROMPT_VERSION) -> str:
    return (_DIR / f"{name}_{version}.md").read_text(encoding="utf-8").strip()


def without_diagnosis(text: str) -> str:
    """A prompt with its diagnosis step taken out (feature `nodiag`)."""
    for old, new in (
        ("1. Diagnose. Investigate with the read-only tools, then call submit_diagnosis once.\n",
         "1. Investigate as much as you need to.\n"),
        ("1. Diagnose. Investigate with the shell, then call submit_diagnosis once.\n",
         "1. Investigate as much as you need to.\n"),
        ("A CI job failed. Find the root cause.", "A CI job failed. Fix it."),
        (", then call submit_diagnosis.", ", fix the cause, then call submit_patch."),
    ):
        text = text.replace(old, new)
    return text


def render(name: str, version: str = PROMPT_VERSION, **values) -> str:
    return Template(load(name, version)).substitute({k: str(v) for k, v in values.items()})

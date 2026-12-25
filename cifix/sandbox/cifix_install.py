"""Runs at image build time, from /src, with network: install the project and its test dependencies.

Editable install (so a run's source edits take effect) plus the first test dependency source found:
a PEP 735 dependency group, an optional-dependency extra, or a requirements file.
Overrides: --groups a,b  --extras a,b  --req FILE  --pip PKG (repeatable)  --no-editable-fallback
uv honours UV_EXCLUDE_NEWER, which pins resolution to the date of the failing run.
"""

import os
import subprocess
import sys

NAMES = ("tests", "test", "testing", "dev")
REQ_FILES = (
    "requirements/tests.txt", "requirements/test.txt", "requirements/testing.txt", "requirements/tests.in",
    "requirements-test.txt", "requirements-tests.txt", "requirements_test.txt", "test-requirements.txt",
    "test_requirements.txt", "tests/requirements.txt", "requirements/dev.txt", "requirements-dev.txt",
    "dev-requirements.txt", "requirements.txt",  # a root requirements.txt last: often the dev/test set
)


def sh(*args):
    print("+ " + " ".join(args), flush=True)
    return subprocess.run(args).returncode


def load_pyproject():
    if not os.path.exists("pyproject.toml"):
        return {}
    try:
        import tomllib
    except ModuleNotFoundError:  # Python < 3.11
        sh("uv", "pip", "install", "tomli")
        import tomli as tomllib
    with open("pyproject.toml", "rb") as fh:
        return tomllib.load(fh)


def parse_args(argv):
    opts = {"groups": None, "extras": None, "req": [], "pip": []}
    it = iter(argv)
    for arg in it:
        if arg in ("--groups", "--extras"):
            opts[arg[2:]] = [x for x in next(it).split(",") if x]
        elif arg in ("--req", "--pip"):
            opts[arg[2:]].append(next(it))
        else:
            sys.exit(f"cifix_install: unknown argument {arg}")
    return opts


def main(argv):
    opts = parse_args(argv)
    data = load_pyproject()
    groups = opts["groups"]
    if groups is None:
        groups = [n for n in NAMES if n in data.get("dependency-groups", {})][:1]
    extras = opts["extras"]
    if extras is None and not groups:
        extras = [n for n in NAMES if n in data.get("project", {}).get("optional-dependencies", {})][:1]
    reqs = opts["req"] or ([] if groups or extras else [f for f in REQ_FILES if os.path.exists(f)][:1])
    target = ".[{}]".format(",".join(extras)) if extras else "."
    cmd = ["uv", "pip", "install", "-e", target]
    for g in groups:
        cmd += ["--group", g]
    for r in reqs:
        cmd += ["-r", r]
    cmd += opts["pip"]
    if sh(*cmd) != 0:
        sys.exit("cifix_install: install failed")
    if sh(sys.executable, "-c", "import pytest") != 0 and sh("uv", "pip", "install", "pytest") != 0:
        sys.exit("cifix_install: could not install pytest")


if __name__ == "__main__":
    main(sys.argv[1:])

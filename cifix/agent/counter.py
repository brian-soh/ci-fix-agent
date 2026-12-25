"""Feature `counter` (needs review): a reviewer's objection is only sent back if a script can show it.

A model turns the objection into a script with one assertion. The sandbox runs it on the last green commit, on the failing
commit and on the patched code:
- fails only on the patched code: the patch broke something. Sent back.
- fails on the failing commit and on the patched code: the patch left the defect in. Sent back.
- held only between the breaking change and the patch: the patch takes back what that change did. A question for a person.
- holds on the patched code, or doesn't run there: the objection is dropped.
"""

from __future__ import annotations

import base64
import json
import tempfile
from pathlib import Path

from .. import gitutil
from ..guard import is_test_path, parse_diff
from ..models import Usage
from . import prompts
from .client import account
from .review import patched_view
from .tools import truncate

DIRNAME = "cifix_probe_tmp"
SCHEMA = {"type": "object", "properties": {"testable": {"type": "boolean"}, "script": {"type": "string"}},
          "required": ["testable", "script"], "additionalProperties": False}
DRIVER = r'''
import base64, json, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
results = {}
for name, files in json.load(open(os.path.join(here, "variants.json"))).items():
    saved = {}
    for rel, data in files.items():
        saved[rel] = open(rel, "rb").read() if os.path.exists(rel) else None
        os.makedirs(os.path.dirname(rel) or ".", exist_ok=True)
        if data is None:
            os.path.exists(rel) and os.unlink(rel)
        else:
            open(rel, "wb").write(base64.b64decode(data))
    try:
        p = subprocess.run([sys.executable, "-B", os.path.join(here, "case.py")], capture_output=True, text=True, timeout=90,
                           env={**os.environ, "PYTHONPATH": os.getcwd()})
        # only the script's own assertion counts: the project can crash with an AssertionError too
        own = "AssertionError" in p.stderr and "case.py" in p.stderr.rsplit('File "', 1)[-1].split("\n", 1)[0]
        state = "holds" if p.returncode == 0 else "fails" if own else "broken"
        results[name] = [state, (p.stdout[-1500:] + "\n" + p.stderr[-1500:]).strip()]
    except subprocess.TimeoutExpired:
        results[name] = ["broken", "timed out after 90 s"]
    for rel, data in saved.items():
        if data is None:
            os.path.exists(rel) and os.unlink(rel)
        else:
            open(rel, "wb").write(data)
json.dump(results, open(os.path.join(here, "results.json"), "w"))
'''


def classify(green: str, before: str, after: str) -> str:
    if after == "holds":
        return "refuted"
    if after == "fails":
        if before == "holds":
            return "intent" if green == "fails" else "regression"
        return "unfixed" if before == "fails" else "unclear"
    return "broken"


def green_files(task, repos: Path = Path(".cifix/repos")) -> dict[str, str | None]:
    """The non-test files that the breaking change touched, as they were at the last green commit."""
    repo, out = repos / task.repo.replace("/", "__"), {}
    if not task.green_commit or not (repo / ".git").exists():
        return out
    for rel in gitutil.changed_files(repo, task.green_commit, task.commit_a):
        if not is_test_path(rel):
            data = gitutil.git(["show", f"{task.green_commit}:{rel}"], repo, check=False)
            out[rel] = base64.b64encode(data.stdout).decode() if data.returncode == 0 else None
    return out


def _patched_files(workspace: Path, diff: str, exact: bool, scratch: Path) -> dict[str, str | None]:
    tree = scratch / "patched"
    gitutil.copy_tree(workspace, tree)
    if error := gitutil.apply_patch(tree, diff, exact=exact):
        raise ValueError(error[:300])
    return {rel: base64.b64encode((tree / rel).read_bytes()).decode() if (tree / rel).is_file() else None
            for rel in parse_diff(diff).files}


def _compiles(code: str) -> bool:
    try:
        compile(code, "case.py", "exec")
    except (SyntaxError, ValueError):
        return False
    return True


def unescaped(script: str) -> str:
    """Models sometimes escape the script twice, so it arrives on one line with a literal backslash-n. Seen with Haiku 5.5 (E05)."""
    if _compiles(script) or "\n" in script.strip() or "\\n" not in script:
        return script
    once = script.replace("\\\\", "\0").replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"').replace("\0", "\\")
    return once if _compiles(once) else script


def write_script(cfg, model, ledger, usage: Usage, task, workspace: Path, diff: str, exact: bool, objection: str) -> dict:
    files, tests = patched_view(task, workspace, diff, exact)
    response = model.create(system=prompts.load("system_counterexample"), output_schema=SCHEMA, messages=[{"role": "user", "content": (
        prompts.render("counterexample", repo=task.repo, patch=diff, files=files, tests=tests, objection=objection))}])
    account(response, usage, ledger, model.model, f"counterexample:{task.task_id}")
    try:
        answer = json.loads(next((b.text for b in response.content if b.type == "text"), "{}"))
        return {**answer, "script": unescaped(answer.get("script", ""))}
    except ValueError:
        return {"testable": False, "script": ""}


def settle(cfg, model, ledger, usage: Usage, sandbox, ctx, diff: str, exact: bool, objection: str) -> tuple[str, str, str]:
    """(verdict, script, its output on the patched code) for one objection to a green patch."""
    answer = write_script(cfg, model, ledger, usage, ctx.task, ctx.workspace, diff, exact, objection)
    if not answer.get("testable") or not answer.get("script", "").strip():
        return "not_testable", "", ""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        tree = Path(d) / "ws"
        gitutil.copy_tree(ctx.workspace, tree)
        variants = {"green": green_files(ctx.task), "before": {}, "after": _patched_files(ctx.workspace, diff, exact, Path(d))}
        (tree / DIRNAME).mkdir()
        for name, text in {"driver.py": DRIVER, "case.py": answer["script"], "variants.json": json.dumps(variants)}.items():
            (tree / DIRNAME / name).write_text(text, encoding="utf-8")
        gitutil.git(["add", "-A", "-f"], tree)
        _, changed, _ = sandbox.script(ctx.task.repo, ctx.task.env, tree, ["python", f"{DIRNAME}/driver.py"], 330)
    got = json.loads(changed.get(f"{DIRNAME}/results.json", b"{}"))
    state = {k: got.get(k, ["broken", ""]) for k in variants}
    if not variants["green"]:
        state["green"] = state["before"]
    return classify(state["green"][0], state["before"][0], state["after"][0]), answer["script"], truncate(state["after"][1], 3000)

"""Google's rules as checks: the code rules on added lines, then titles, messages, size and replies."""

import difflib

import pytest

from cifix import standards
from cifix.standards import added_lines, check_code, check_message, check_reply, check_size, check_title


@pytest.fixture(autouse=True)
def no_pylint(request, monkeypatch):
    """Our own checks are tested alone; the tests named pylint run the real thing."""
    if "pylint" not in request.node.name:
        monkeypatch.setattr(standards, "run_pylint", lambda path, source: [])


def findings(tmp_path, after: str, before: str = "", path: str = "pkg/mod.py", waived=()):
    for rel in ("pkg/__init__.py", "pkg/other.py", "pkg/sub/__init__.py", path):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"")
    (tmp_path / path).write_bytes(after.encode())
    diff = difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{path}", f"b/{path}")
    return check_code(tmp_path, "".join(diff), waived)


CLEAN = '''"""Totals for orders."""

import collections
from collections.abc import Iterable, Sequence
from pkg import other

class TotalError(ValueError):
    """An order total that can't be computed."""


def total(prices: Sequence[float], rate: float | None = None) -> float:
    """Returns the sum of prices, reduced by rate."""
    # TODO(github.com/o/r/issues/12): Support currencies.
    if rate is None:
        rate = other.DEFAULT
    return sum(p * (1 - rate) for p in prices if p > 0)


def _count(names: Iterable[str]) -> dict[str, int]:
    return collections.Counter(names)
'''


def test_clean_code_has_no_findings(tmp_path):
    assert findings(tmp_path, CLEAN) == []


@pytest.mark.parametrize(("code", "rule"), [
    ("x = 1; y = 2\n", "3.1"),
    ("total = 1 + \\\n    2\n", "3.2"),
    (f"VALUE = call({'a, ' * 30}b)\n", "3.2"),
    ("if True:\n\tx = 1\n", "3.4"),
    ("x = 1  \n", "3.6"),
    ("import os, sys\n", "3.13"),
    ("from . import other\n", "2.2"),
    ("from pkg.other import helper\n", "2.2"),  # a module of this repo: helper must be a symbol
    ("from requests import Session\n", "2.2"),
    ("from typing import List\n", "3.19.12"),
    ("try:\n    x = 1\nexcept:\n    pass\n", "2.4"),
    ("try:\n    x = 1\nexcept (ValueError, Exception):\n    x = 2\n", "2.4"),
    ("class Broken(Exception):\n    \"\"\"A broken thing.\"\"\"\n", "2.4"),
    ("x = [a + b for a in c for b in d]\n", "2.7"),
    ("def _f(a=[]):\n    return a\n", "2.12"),
    ("def _f(*, a=dict()):\n    return a\n", "2.12"),
    ("ok = x == None\n", "2.14"),
    ("ok = x != False\n", "2.14"),
    ("class _A:\n    @staticmethod\n    def f():\n        return 1\n", "2.17"),
    ("def area(w: int) -> int:\n    return w\n", "3.8.3"),
    ("class Shape:\n    pass\n", "3.8.4"),
    ('def _f():\n    """Do a thing"""\n', "3.8.1"),
    ("def _f():\n    '''Does a thing.'''\n", "3.8.1"),
    ('def _f():\n    """Does a thing.\n    More.\n    """\n', "3.8.1"),
    ('def area(w) -> int:\n    """Returns w."""\n    return w\n', "3.19.1"),
    ("def _f(a: str = None):\n    return a\n", "3.19.5"),
    ("logger.info(f'got {x}')\n", "3.10.1"),
    ("x = 1  # TODO: later\n", "3.12"),
    ("x = 1  # TODO(brian): later\n", "3.12"),
    ("try: x = 1\nexcept ValueError:\n    x = 2\n", "3.14"),
    ("def _doThing():\n    return 1\n", "3.16"),
    ("class my_class_:\n    \"\"\"A thing.\"\"\"\n", "3.16"),
    ("def _f(:\n", "syntax"),
])
def test_each_rule_is_found(tmp_path, code, rule):
    assert rule in {f.rule for f in findings(tmp_path, code)}


@pytest.mark.parametrize("code", [
    "# See https://example.com/" + "a" * 90 + "\n",
    "URL = 'https://example.com/" + "a" * 90 + "'\n",
    "import pkg.sub\n",
    "x = '''one\\\ntwo  \n'''\n",  # inside a string
    "x = f'''one;\n\ttwo {1}  \n'''\n",
    "try:\n    x = 1\nexcept Exception:\n    raise\n",
    "def _f(a: int | None = None, b: tuple = ()):\n    return a, b\n",
    "ok = count == 0\n",
])
def test_stated_exceptions_are_allowed(tmp_path, code):
    assert findings(tmp_path, code) == []


def test_only_added_lines_count_and_rules_can_be_waived(tmp_path):
    old = "import os, sys\n\n\ndef area(w):\n    return w\n"
    assert findings(tmp_path, old.replace("return w", "return w * w"), before=old) == []
    assert [f.rule for f in findings(tmp_path, old + "x = 1;\n", before=old)] == ["3.1"]
    assert findings(tmp_path, "from requests import Session\n", waived=["2.2"]) == []
    assert findings(tmp_path, "from typing import List\n", waived=["3.19"]) == []
    assert findings(tmp_path, "x = 1;\n", waived=["all"]) == []


def test_tests_need_no_docstrings_or_annotations(tmp_path):
    code = "def test_area_of_square():\n    assert 2 * 2 == 4\n"
    assert findings(tmp_path, code, path="tests/test_mod.py") == []
    assert {f.rule for f in findings(tmp_path, code)} == {"3.8.3", "3.19.1"}


def test_pylint_adds_what_our_checks_miss(tmp_path):
    code = CLEAN.replace("import collections\n", "import collections\nimport os\n").replace(
        "def _count(names", "def _bad(id: int) -> int:\n    camelCase = id\n    return missing\n\n\ndef _count(names")
    found = [(f.rule, f.message.split("pylint: ")[-1].rstrip(")")) for f in findings(tmp_path, code)]
    assert sorted(found) == [("2.1", "redefined-builtin"), ("2.1", "undefined-variable"), ("2.1", "unused-import"),
                             ("2.1", "unused-variable"), ("3.16", "invalid-name")]
    assert {f.rule for f in findings(tmp_path, code, waived=["2.1"])} == {"3.16"}
    assert findings(tmp_path, code + "\nX = 1\n", before=code) == []  # only added lines


def test_pylint_and_our_checks_agree_on_clean_code(tmp_path):
    assert findings(tmp_path, CLEAN) == []


def test_pylint_knows_pytest_fixtures(tmp_path):
    code = ("import pytest\n\n\n@pytest.fixture\ndef area():\n    return 4\n\n\n"
            "def test_area(area, tmp_path):\n    assert area == 4\n")
    assert findings(tmp_path, code, path="tests/test_mod.py") == []


def test_pylint_never_imports_from_the_checked_repo(tmp_path):
    flag = tmp_path / "planted"
    for name in ("json", "isort", "astroid", "tomlkit", "mod"):
        (tmp_path / f"{name}.py").write_text(f"open({str(flag)!r}, 'w').close()\n", encoding="utf-8")
    findings(tmp_path, '"""A module."""\n\nimport json\nimport isort\n\nprint(json, isort)\n', path="mod.py")
    assert not flag.exists()


def test_pylint_that_cannot_run_is_not_a_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(standards, "PYLINTRC", tmp_path / "gone")
    with pytest.raises(RuntimeError, match="pylint failed"):
        findings(tmp_path, CLEAN + "\n\nNOT_CHECKED_BEFORE = 1\n")


def test_added_lines_survive_content_that_looks_like_headers():
    diff = ("diff --git a/a.sql b/a.sql\n--- a/a.sql\n+++ b/a.sql\n@@ -1,2 +1,3 @@\n keep\n--- old comment\n"
            "+++ new comment\n+last\n\\ No newline at end of file\n")
    assert added_lines(diff) == {"a.sql": {2, 3}}


# ---------------------------------------------------------------- descriptions
@pytest.mark.parametrize("title", [
    "Delete the FizzBuzz RPC and replace it with the new system.",
    "RPC: Remove size limit on RPC server message freelist.",
    "[banana] Peel the banana before eating.",
    "Create a Python3 build rule for status.py.",
    "Pass the original name to NoSuchOption.",
    "Fix the build rule for status.py on Windows.",
])
def test_good_titles(title):
    assert check_title(title) == []


@pytest.mark.parametrize("title", [
    "Address review comments.", "Apply the reviewer's suggestions.", "Fix bug.", "Fix build.", "Add patch.", "Add convenience functions.", "Phase 1.", "kill weird URLs.",
    "Moving code from A to B.", "Deleting the FizzBuzz RPC.", "Fixed the threshold in pricing.",
    "Fixes the threshold in pricing.", "Fix the threshold in pricing", "", "This change fixes pricing.",
    "Restore " + "very " * 15 + "long titles.",
])
def test_bad_titles(title):
    assert check_title(title)


def test_message_needs_a_blank_line_and_a_body():
    title = "Restore the bulk rate at the threshold."
    assert check_message(f"{title}\n\nOrders of exactly 10 items lost it.") == []
    assert "body" in check_message(title)[0]
    assert "blank line" in check_message(f"{title}\nOrders lost it.")[0]


def test_size_and_missing_tests():
    def diff(path, n):
        return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +1,{n} @@\n" + "+x\n" * n

    assert check_size(diff("a.py", 5))[0] and check_size(diff("tests/test_a.py", 5)) == ([], [])
    assert check_size(diff("tests/test_a.py", 300))[1] and check_size(diff("tests/test_a.py", 1001))[0]


def test_replies():
    assert check_reply("changed", "Done. The limit is now a named constant.") == []
    assert check_reply("disagree", "I kept >= because the docs say 10 items or more get the rate, and > would drop "
                                   "exactly 10. Is there a case I'm missing?") == []
    assert "question" in check_reply("clarify", "I don't follow this one.")[0]
    assert len(check_reply("disagree", "No, I'm not going to do that.")) == 3
    assert "@" in check_reply("changed", "Done, thanks @someone.")[0]
    assert check_reply("changed", "Use `@property`; mail me at a@b.c.") == []
    assert check_reply("changed", " ")

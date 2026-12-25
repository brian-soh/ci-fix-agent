"""Google's published rules as checks: the Python style guide for code, eng-practices for descriptions and replies.

Sources, read 2026-12-24:
- https://google.github.io/styleguide/pyguide.html (the numbers in the findings are its sections)
- https://google.github.io/eng-practices/review/developer/ (cl-descriptions, small-cls, handling-comments)

check_code covers the part of the style guide that a program can decide, on added lines only: our own checks on the
syntax tree, plus pylint with the settings Google publishes (google_pylintrc, unchanged, Apache 2.0). It is not the
whole guide: naming quality, comment quality, import order and the like stay with the prompt and the reviewer.
Limits that Google doesn't give as a number are marked "ours".
"""

from __future__ import annotations

import ast
import functools
import io
import json
import re
import subprocess
import sys
import tempfile
import tokenize
from dataclasses import dataclass
from pathlib import Path

from .guard import is_test_path

MAX_LINE = 80
TITLE_MAX = 72  # ours: Google says "short"; GitHub cuts longer titles
USUAL_CHANGE = 100  # lines; "usually a reasonable size"
MAX_CHANGE = 1000  # lines; "usually too large"
REPLY_MAX = 1500  # characters, ours

TYPING_MODULES = {"typing", "typing_extensions", "collections.abc", "__future__"}  # 2.2.4.1
OLD_GENERICS = {"List", "Dict", "Tuple", "Set", "FrozenSet", "Type", "Text"}
SNAKE = re.compile(r"_{0,2}[a-z][a-z0-9_]*$")
CAPWORDS = re.compile(r"_?[A-Z][a-zA-Z0-9]*$")
XUNIT = {"setUp", "tearDown", "setUpClass", "tearDownClass", "setUpModule", "tearDownModule", "setUpTestData"}
TODO_OK = re.compile(r"TODO\((?=[^)]*[/#.\d])[^)\s]+\): \S")
FuncDef = ast.FunctionDef | ast.AsyncFunctionDef

PYLINTRC = Path(__file__).with_name("google_pylintrc")
PYLINT_OFF = {  # the checks above cover these, with the exceptions that the guide's text allows
    "line-too-long", "trailing-whitespace", "multiple-statements", "unnecessary-semicolon", "bare-except",
    "broad-exception-caught", "dangerous-default-value", "singleton-comparison", "multiple-imports",
    "logging-fstring-interpolation", "missing-class-docstring", "bad-indentation", "mixed-indentation"}
PYLINT_OFF_IN_TESTS = {  # 3.8.2.1: test modules need no docstring; the other two are how pytest fixtures work
    "missing-module-docstring", "redefined-outer-name", "unused-argument"}
PYLINT_SECTIONS = {"invalid-name": "3.16", "missing-module-docstring": "3.8.2", "inconsistent-quotes": "3.10",
                   "logging-not-lazy": "3.10.1", "logging-format-interpolation": "3.10.1", "wrong-import-position": "3.13"}


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str  # section of the style guide
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


# ------------------------------------------------------------------------ code
def added_lines(diff: str) -> dict[str, set[int]]:
    """Line numbers, in the new version of each file, that a git diff adds."""
    out: dict[str, set[int]] = {}
    path, line, old_left, new_left = None, 0, 0, 0
    for text in diff.split("\n"):
        if old_left > 0 or new_left > 0:  # inside a hunk, where a line may itself start with ---
            if text.startswith("+"):
                out.setdefault(path, set()).add(line)
                line, new_left = line + 1, new_left - 1
            elif text.startswith("-"):
                old_left -= 1
            elif not text.startswith("\\"):
                line, old_left, new_left = line + 1, old_left - 1, new_left - 1
        elif text.startswith("+++ "):
            name = text[4:].split("\t")[0].strip().strip('"')
            path = name[2:] if name.startswith("b/") else name
        elif m := re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", text):
            old_left, line, new_left = int(m[1] or 1), int(m[2]), int(m[3] or 1)
    return out


def changed_line_count(diff: str) -> int:
    from .guard import parse_diff

    parsed = parse_diff(diff)
    return len(parsed.added) + len(parsed.removed)


def _symbol_import(root: Path, node: ast.ImportFrom, name: str) -> bool:
    """Whether `from module import name` imports something that isn't a module."""
    rel = Path(*node.module.split("."))
    for base in (root, root / "src"):
        if (base / rel).is_dir():
            return not ((base / rel / name).is_dir() or (base / rel / f"{name}.py").is_file())
        if (base / rel).with_suffix(".py").is_file():
            return True
    return bool(CAPWORDS.match(name)) and not name.isupper()  # not in this repo: only a class name is certain


def _docstring(node, lines: list[str]) -> list[tuple[int, str, str]]:
    first = node.body[0]
    raw = ast.get_docstring(node, clean=False)
    out = []
    if not lines[first.lineno - 1].lstrip().lstrip("rRuU").startswith('"""'):
        out.append((first.lineno, "3.8.1", 'use """ for docstrings'))
    text = raw.split("\n")
    if not text[0].strip():
        out.append((first.lineno, "3.8.1", "start the docstring's summary on the first line"))
    elif not text[0].rstrip().endswith((".", "?", "!")):
        out.append((first.lineno, "3.8.1", "the docstring's first line must be a full summary ending in . ? or !"))
    if len(text) > 1 and text[0].strip() and text[1].strip():
        out.append((first.lineno, "3.8.1", "leave a blank line after the docstring's summary"))
    return out


def _function(node: FuncDef, public: bool, method: bool, test: bool) -> list[tuple[int, str, str]]:
    out = []
    at = node.lineno
    decorators = {getattr(d, "attr", getattr(d, "id", "")) for d in node.decorator_list}
    if not SNAKE.match(node.name) and node.name not in XUNIT and not node.name.startswith("__"):
        out.append((at, "3.16", f"function name {node.name} should be lower_with_under"))
    args = node.args
    named = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    for a in named:
        if not SNAKE.match(a.arg):
            out.append((a.lineno, "3.16", f"parameter name {a.arg} should be lower_with_under"))
    positional = [*args.posonlyargs, *args.args]
    pairs = [*zip(positional[len(positional) - len(args.defaults):], args.defaults), *zip(args.kwonlyargs, args.kw_defaults)]
    for a, default in pairs:
        if default is None:
            continue
        called = default.func.id if isinstance(default, ast.Call) and isinstance(default.func, ast.Name) else ""
        if isinstance(default, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)) or called in (
                "list", "dict", "set"):
            out.append((default.lineno, "2.12", f"parameter {a.arg} has a mutable default; use None and create it inside"))
        if isinstance(default, ast.Constant) and default.value is None and a.annotation is not None:
            hint = ast.unparse(a.annotation)
            if not re.search(r"\bNone\b|\bOptional\b|\bAny\b|^object$", hint):
                out.append((a.lineno, "3.19.5", f"parameter {a.arg} can be None: write {hint} | None"))
    if "staticmethod" in decorators:
        out.append((at, "2.17", "don't use @staticmethod; write a module-level function"))
    if test or not public or "overload" in decorators:
        return out
    if ast.get_docstring(node) is None and "override" not in decorators and not node.name.startswith("__"):
        out.append((at, "3.8.3", f"public function {node.name} needs a docstring"))
    skip_first = method and "staticmethod" not in decorators
    bare = [a.arg for i, a in enumerate(named) if a.annotation is None and not (skip_first and i == 0)]
    if bare or (node.returns is None and node.name != "__init__"):
        what = ", ".join([*bare, *(["the return value"] if node.returns is None and node.name != "__init__" else [])])
        out.append((at, "3.19.1", f"public function {node.name} needs type annotations: {what}"))
    return out


def _nodes(tree: ast.Module, root: Path, test: bool, lines: list[str]) -> list[tuple[int, str, str]]:
    out: list[tuple[int, str, str]] = []

    def visit(node: ast.AST, public: bool, in_class: bool) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            shown = public and not (node.name.startswith("_") and not node.name.startswith("__"))
            if isinstance(node, ast.ClassDef):
                if not CAPWORDS.match(node.name):
                    out.append((node.lineno, "3.16", f"class name {node.name} should be CapWords"))
                bases = [getattr(b, "attr", getattr(b, "id", "")) for b in node.bases]
                if any(re.search(r"(Error|Exception)$", b) for b in bases) and not node.name.endswith("Error"):
                    out.append((node.lineno, "2.4", f"exception name {node.name} should end in Error"))
                if shown and not test and ast.get_docstring(node) is None:
                    out.append((node.lineno, "3.8.4", f"public class {node.name} needs a docstring"))
            else:
                out.extend(_function(node, shown, in_class, test))
            if ast.get_docstring(node) is not None:
                out.extend(_docstring(node, lines))
            is_class = isinstance(node, ast.ClassDef)
            for child in ast.iter_child_nodes(node):
                visit(child, shown and is_class, is_class)  # a function inside a function isn't public
            return
        if isinstance(node, ast.Import) and len(node.names) > 1:
            out.append((node.lineno, "3.13", "put each import on its own line"))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                out.append((node.lineno, "2.2", "no relative imports; use the full package name"))
            elif node.module in ("typing", "typing_extensions"):
                for a in node.names:
                    if a.name in OLD_GENERICS:
                        out.append((node.lineno, "3.19.12", f"use the built-in type, not typing.{a.name}"))
            elif node.module not in TYPING_MODULES:
                if len(node.names) > 1:
                    out.append((node.lineno, "3.13", "put each import on its own line"))
                for a in node.names:
                    if a.name == "*" or _symbol_import(root, node, a.name):
                        out.append((node.lineno, "2.2", f"import the module, not {a.name} from {node.module}"))
        elif isinstance(node, ast.ExceptHandler):
            names = [getattr(n, "id", "") for n in ast.walk(node.type)] if node.type else []
            if node.type is None:
                out.append((node.lineno, "2.4", "no bare except:"))
            elif {"Exception", "BaseException"} & set(names) and not any(isinstance(n, ast.Raise) for n in ast.walk(node)):
                out.append((node.lineno, "2.4", "don't catch Exception without re-raising; name the errors you expect"))
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            if len(node.generators) > 1 or any(len(g.ifs) > 1 for g in node.generators):
                out.append((node.lineno, "2.7", "one for clause and one filter at most in a comprehension"))
        elif isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators):
                value = right.value if isinstance(right, ast.Constant) else ...
                if isinstance(op, (ast.Eq, ast.NotEq)) and (value is None or value is False):
                    fix = "is None / is not None" if value is None else "if not x"
                    out.append((right.lineno, "2.14", f"don't compare to {value} with == or !=; use {fix}"))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args:
            logger = getattr(node.func.value, "id", getattr(node.func.value, "attr", ""))
            if (node.func.attr in ("debug", "info", "warning", "error", "exception", "critical")
                    and re.search(r"(^|_)log(ging|ger)?$", logger, re.I) and isinstance(node.args[0], ast.JoinedStr)):
                out.append((node.lineno, "3.10.1", "pass a pattern string and arguments to the logger, not an f-string"))
        elif isinstance(node, ast.Try):
            if node.body[0].lineno == node.lineno:
                out.append((node.lineno, "3.14", "put the body of try on its own line"))
        elif isinstance(node, ast.If) and node.orelse and node.body[0].lineno == node.test.end_lineno:
            out.append((node.lineno, "3.14", "an if with an else can't share a line with its body"))
        for child in ast.iter_child_nodes(node):
            visit(child, public, in_class)

    visit(tree, True, False)
    return out


def _text(source: str, lines: list[str], tree: ast.Module) -> list[tuple[int, str, str]]:
    out: list[tuple[int, str, str]] = []
    imports: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.update(range(node.lineno, node.end_lineno + 1))
    in_string: set[int] = set()  # lines whose end is inside a multi-line string
    starts = {getattr(tokenize, n) for n in ("FSTRING_START", "TSTRING_START") if hasattr(tokenize, n)}
    ends = {getattr(tokenize, n) for n in ("FSTRING_END", "TSTRING_END") if hasattr(tokenize, n)}
    opened: list[int] = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.STRING:
            in_string.update(range(tok.start[0], tok.end[0]))
        elif tok.type in starts:
            opened.append(tok.start[0])
        elif tok.type in ends:
            in_string.update(range(opened.pop(), tok.end[0]))
        elif tok.type == tokenize.OP and tok.string == ";":
            out.append((tok.start[0], "3.1", "no semicolons"))
        elif tok.type == tokenize.COMMENT:
            if re.search(r"\bTODO\b", tok.string) and not TODO_OK.search(tok.string):
                out.append((tok.start[0], "3.12", "write TODOs as `# TODO(link-to-bug): explanation`"))
    for no, line in enumerate(lines, 1):
        if no not in in_string:
            if line.endswith("\\"):
                out.append((no, "3.2", "no backslash continuation; use brackets"))
            if line != line.rstrip():
                out.append((no, "3.6", "trailing whitespace"))
        if re.match(r" *\t", line) and no - 1 not in in_string:
            out.append((no, "3.4", "indent with 4 spaces, not tabs"))
        if len(line) > MAX_LINE and no not in imports:
            exempt = (re.search(r"#.*(https?://|pylint: disable)", line)
                      or re.fullmatch(r"""[A-Z_][A-Z0-9_]*(: \w+)? = \(?["'][^\s"']+["']\)?""", line)
                      or (no - 1 in in_string and len(line.split()) == 1))  # one long URL or path
            if not exempt:
                out.append((no, "3.2", f"line is {len(line)} characters; the limit is {MAX_LINE}"))
    return out


@functools.lru_cache(maxsize=64)  # a change is checked again after every step, mostly with the same files
def run_pylint(path: str, source: str) -> tuple[tuple[int, str, str], ...]:
    """(line, section, message) for one file, with Google's settings. 2.1 is the guide's rule to run pylint.

    The text goes in through stdin and pylint runs in an empty folder: it puts the folders of the files it checks on
    its own import path, where a file from the target repository could replace one of pylint's modules.
    """
    with tempfile.TemporaryDirectory(prefix="cifix-pylint-") as empty:
        proc = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-m", "pylint", f"--rcfile={PYLINTRC}", "--output-format=json2",
             "--jobs=1", "--from-stdin", path],
            cwd=empty, input=source.encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    try:
        messages = json.loads(proc.stdout)["messages"]
    except (ValueError, KeyError) as exc:  # not a clean bill of health
        raise RuntimeError(f"pylint failed on {path}: {proc.stderr.decode('utf-8', 'replace')[-500:]}") from exc
    off = PYLINT_OFF | (PYLINT_OFF_IN_TESTS if is_test_path(path) else set())
    return tuple((m["line"], PYLINT_SECTIONS.get(m["symbol"], "2.1"), f"{m['message']} (pylint: {m['symbol']})")
                 for m in messages if m["symbol"] not in off)


def check_code(root: Path, diff: str, waived: list[str] | tuple[str, ...] = ()) -> list[Finding]:
    """Style-guide violations on the lines a diff adds. `root` holds the files after the change.

    `waived` lists sections to leave out for a project whose own style differs, e.g. ["3.2"]; "2.1" is everything only
    pylint finds, and "all" skips the check.
    """
    if "all" in waived:
        return []
    found: set[Finding] = set()
    for path, added in added_lines(diff).items():
        target = root / path
        if not path.endswith(".py") or not target.is_file():
            continue
        source = target.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            found.add(Finding(path, exc.lineno or 1, "syntax", f"doesn't parse: {exc.msg}"))
            continue
        lines = source.split("\n")
        hits = _text(source, lines, tree) + _nodes(tree, root, is_test_path(path), lines)
        have = {(no, rule) for no, rule, _ in hits}
        hits += [h for h in run_pylint(path, source) if h[:2] not in have]
        found.update(Finding(path, no, rule, msg) for no, rule, msg in hits
                     if no in added and not any(rule == w or rule.startswith(w + ".") for w in waived))
    return sorted(found, key=lambda f: (f.path, f.line, f.rule, f.message))


# ---------------------------------------------------------------- descriptions
VAGUE = re.compile(
    r"(fix|update|change|improve|patch|add|resolve|correct|handle)( up)?( the| a| an| some| this)?"
    r"( failing| broken| small| minor)?"
    r" (bugs?|build|issues?|tests?|code|ci|problems?|patch|errors?|things?|it|stuff|convenience functions)"
    r"( #?\d+)?[.!]?"
    r"|(address|apply|incorporate|respond to)( the| all)?( pr| code)?( review(er)?(['\u2019]?s)?)?( review)?"
    r" (comments?|feedback|suggestions?|changes)[.!]?", re.I)
NOT_AN_ORDER = re.compile(r"(\w+ing|\w+ed|this|these|the|a|an|i|we|it|\w*[^s\W]s)$", re.I)
ORDERS = {  # imperative verbs the pattern above would refuse
    "bring", "ping", "string", "embed", "feed", "seed", "speed", "shed", "need", "proceed", "exceed", "focus", "alias",
    "canvas", "bias"}


def check_title(title: str) -> list[str]:
    """cl-descriptions, "First Line": a short, complete sentence, written as an order, that stands alone."""
    if not title.strip():
        return ["the first line is empty"]
    out = []
    if "\n" in title or title != title.strip():
        out.append("the first line must be one line, without spaces around it")
    text = re.sub(r"^(\[[^\]]+\]|#\w+|[\w./-]+:)\s+", "", title)  # an optional short tag
    word = re.split(r"[\s,]", text, maxsplit=1)[0]
    if NOT_AN_ORDER.match(word) and word.lower() not in ORDERS:
        out.append(f'start the first line with an order such as "Delete" or "Replace", not "{word}"')
    if not word[:1].isupper():
        out.append("start the first line with a capital letter")
    if not text.endswith("."):
        out.append("the first line must be a complete sentence ending in a period")
    if VAGUE.fullmatch(text) or len(text.split()) < 3:
        out.append("the first line must say specifically what changes; it has to make sense on its own")
    if len(title) > TITLE_MAX:
        out.append(f"the first line is {len(title)} characters; keep it to {TITLE_MAX}")
    return out


def check_message(message: str) -> list[str]:
    """A whole commit message: a good first line, a blank line, and a body with the what and the why."""
    title, _, rest = message.partition("\n")
    out = check_title(title)
    if not rest.strip():
        out.append("add a body that explains the problem and why this change is the right fix")
    elif not rest.startswith("\n"):
        out.append("leave a blank line after the first line")
    return out


def check_size(diff: str) -> tuple[list[str], list[str]]:
    """small-cls: (problems, notes) about a change's size and tests."""
    n = changed_line_count(diff)
    problems = [f"{n} changed lines; Google calls 1000 usually too large"] if n > MAX_CHANGE else []
    notes = [f"{n} changed lines; about 100 is the usual size"] if USUAL_CHANGE < n <= MAX_CHANGE else []
    if not any(is_test_path(p) for p in added_lines(diff)):
        problems.append("the change has no test; a change in behavior needs one in the same change")
    return problems, notes


def check_reply(outcome: str, reply: str) -> list[str]:
    """handling-comments: courteous, gives reasons, and asks when it disagrees or doesn't understand."""
    text = reply.strip()
    if not text:
        return ["the reply is empty"]
    out = []
    if len(text) > REPLY_MAX:
        out.append(f"the reply is {len(text)} characters; keep it under {REPLY_MAX}")
    if re.match(r"(no\b[,.!]|i won't|i'm not going to|that's wrong|you're wrong|you are wrong)", text, re.I):
        out.append("don't open with a refusal; give the reasons and tradeoffs")
    if outcome in ("disagree", "clarify") and "?" not in text:
        out.append("end with a question the reviewer can answer")
    if outcome == "disagree" and len(text.split()) < 15:
        out.append("explain why: the tradeoffs you weighed and what the alternative would cost")
    if re.search(r"(?<![\w`/])@\w", text):
        out.append("don't mention accounts with @: it notifies people")
    if "<!--" in text:
        out.append("no hidden comments in a reply")
    return out

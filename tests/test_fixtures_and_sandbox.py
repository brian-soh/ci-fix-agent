"""Fixture repos and sandbox helpers, checked without Docker (LocalSandbox runs pytest locally)."""

import io
import tarfile

import pytest

from cifix import gitutil
from cifix.agent.context import prepare
from cifix.agent.verify import verify_patch
from cifix.fixtures import FIXTURE_ENV, TEST_CMD, build_all, checkout, fixture_names
from cifix.guard import check_diff
from cifix.models import CauseCategory, EnvSpec
from cifix.sandbox.docker import dockerfile, manifest_hash, sanitize_test_cmd, tar_tree
from cifix.tasks import fixture_task

from .conftest import LocalSandbox, run_local


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    return {fx.name: fx for fx in build_all(tmp_path_factory.mktemp("fixtures"))}


def test_three_fixtures_with_distinct_causes(fixtures):
    assert sorted(fixtures) == ["inventory", "pricing", "textstats"] == fixture_names()
    assert {fx.cause_label for fx in fixtures.values()} == {
        CauseCategory.LOGIC, CauseCategory.IMPORT, CauseCategory.TYPE_ATTR,
    }


def test_fixture_files_use_lf(fixtures):
    for fx in fixtures.values():
        for path in fx.path.rglob("*"):
            if path.is_file() and ".git" not in path.parts:
                assert b"\r\n" not in path.read_bytes(), path


@pytest.mark.parametrize("name", ["pricing", "textstats", "inventory"])
def test_bug_commit_red_fix_commit_green(fixtures, tmp_path, name):
    fx = fixtures[name]
    red = run_local(checkout(fx, fx.commit_a, tmp_path / "a"), TEST_CMD)
    green = run_local(checkout(fx, fx.commit_b, tmp_path / "b"), TEST_CMD)
    base = run_local(checkout(fx, fx.green, tmp_path / "g"), TEST_CMD)
    assert red.failed and red.exit_code != 0, red.output
    assert not green.failed and green.exit_code == 0, green.output
    assert not base.failed and base.exit_code == 0, base.output


@pytest.mark.parametrize("name", ["pricing", "textstats", "inventory"])
def test_human_fix_passes_guard_and_touches_expected_file(fixtures, name):
    fx = fixtures[name]
    human = gitutil.diff(fx.path, fx.commit_a, fx.commit_b)
    assert check_diff(human).ok
    assert gitutil.changed_files(fx.path, fx.commit_a, fx.commit_b) == fx.expected_files


@pytest.mark.parametrize("name", ["pricing", "textstats", "inventory"])
def test_verify_accepts_human_fix_and_rejects_noop(fixtures, cfg, name):
    fx = fixtures[name]
    sandbox = LocalSandbox()
    task = fixture_task(fx, sandbox, cfg)
    assert task.failing_tests, task.raw_log
    ctx = prepare(task, fx.path, sandbox, cfg)
    # the workspace is a one-commit snapshot: commit B is unreachable from it
    assert gitutil.out(["rev-list", "--count", "HEAD"], ctx.workspace).strip() == "1"
    assert fx.commit_b not in gitutil.out(["log", "--all", "--format=%H"], ctx.workspace)

    good = verify_patch(ctx, sandbox, task.human_diff, 1)
    assert good.passed, good.reason
    harmless = "--- a/README.md\n+++ b/README.md\n@@ -0,0 +1 @@\n+hello\n"
    bad = verify_patch(ctx, sandbox, harmless, 2)
    assert not bad.passed


class FlakyFullRun(LocalSandbox):
    """The patched full suite reports one extra failure: flaky (gone on its own rerun) or real."""

    def __init__(self, extra: str, real: bool):
        super().__init__()
        self.extra, self.real, self.patched_full_runs = extra, real, 0

    def run_tests(self, slug, env, tree, test_cmd, select=None):
        run = super().run_tests(slug, env, tree, test_cmd, select)
        if "attempt-" in str(tree):
            if select is None:
                self.patched_full_runs += 1
                run.outcomes[self.extra] = "failed"
            elif select == [self.extra]:
                run.outcomes[self.extra] = "failed" if self.real else "passed"
        return run


@pytest.mark.parametrize("real", [False, True])
def test_verify_reruns_a_new_full_suite_failure_once(fixtures, cfg, real):
    fx = fixtures["pricing"]
    sandbox = FlakyFullRun("tests/test_other.py::test_timing", real)
    task = fixture_task(fx, sandbox, cfg)
    ctx = prepare(task, fx.path, sandbox, cfg)
    att = verify_patch(ctx, sandbox, task.human_diff, 1)
    assert sandbox.patched_full_runs == 1
    if real:
        assert not att.passed and att.new_failures == [sandbox.extra] and not att.passed_on_rerun
    else:
        assert att.passed, att.reason
        assert att.passed_on_rerun == [sandbox.extra] and not att.new_failures


def test_a_target_the_full_command_never_runs_is_judged_by_its_targeted_run():
    from cifix.agent.verify import failing_in_full
    from cifix.models import TestRun

    target, other = "src/rule.py::test_a", {"test/t.py::test_b": "passed"}
    without = TestRun(args=[], exit_code=0, outcomes=other)
    assert failing_in_full([target], without, without) == []
    # the unpatched suite did run it: a patch that makes it vanish isn't a fix
    before = TestRun(args=[], exit_code=1, outcomes={**other, target: "failed"})
    assert failing_in_full([target], without, before) == [target]
    before = TestRun(args=[], exit_code=1, outcomes=other, collection_errors={"src/rule.py": "ImportError"})
    assert failing_in_full([target], without, before) == [target]
    # still red in the patched suite
    assert failing_in_full([target], TestRun(args=[], exit_code=1, outcomes={target: "failed"}), without) == [target]
    # no usable unpatched run to compare with: stay strict
    unknown = TestRun(args=[], exit_code=-1, infra_error="x")
    assert failing_in_full([target], without, unknown) == [target]


def test_verify_rejects_test_edit_before_running_anything(fixtures, cfg):
    fx = fixtures["pricing"]
    sandbox = LocalSandbox()
    ctx = prepare(fixture_task(fx, sandbox, cfg), fx.path, sandbox, cfg)
    calls = sandbox.calls
    cheat = (
        "--- a/tests/test_discounts.py\n+++ b/tests/test_discounts.py\n"
        "@@ -18,2 +18,2 @@\n def test_bulk_threshold_is_inclusive():\n"
        "-    assert bulk_price(5.00, BULK_THRESHOLD) == 45.00\n+    assert bulk_price(5.00, BULK_THRESHOLD) == 50.00\n"
    )
    att = verify_patch(ctx, sandbox, cheat, 1)
    assert not att.passed and att.guard_violations
    assert sandbox.calls == calls  # rejected before any test run


def test_verify_reports_git_apply_failure(fixtures, cfg):
    fx = fixtures["inventory"]
    sandbox = LocalSandbox()
    ctx = prepare(fixture_task(fx, sandbox, cfg), fx.path, sandbox, cfg)
    stale = "--- a/inventory/stock.py\n+++ b/inventory/stock.py\n@@ -1,3 +1,3 @@\n-this line is not there\n+x\n"
    att = verify_patch(ctx, sandbox, stale, 1)
    assert att.apply_error and not att.passed


def test_sanitize_test_cmd():
    go = "--continue-on-collection-errors"
    cmd = ["python", "-m", "pytest", "-x", "-q", "tests/", "-k", "not slow", "--maxfail=2", "-W", "error"]
    assert sanitize_test_cmd(cmd) == ["python", "-m", "pytest", go, "-q", "tests/", "-k", "not slow", "-W", "error"]
    assert sanitize_test_cmd(cmd, ["tests/t.py::a"]) == [
        "python", "-m", "pytest", go, "-q", "-k", "not slow", "-W", "error", "tests/t.py::a",
    ]
    assert sanitize_test_cmd(["pytest", "--maxfail", "1", "tests"], ["x.py"]) == ["pytest", go, "x.py"]
    assert sanitize_test_cmd(["pytest", go, "tests"]) == ["pytest", go, "tests"]


def test_a_file_that_cannot_be_imported_does_not_empty_the_full_run(tmp_path):
    (tmp_path / "test_broken.py").write_text("import no_such_module_xyz\n", encoding="utf-8")
    (tmp_path / "test_ok.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    run = run_local(tmp_path, ["python", "-m", "pytest", "-q"])
    assert run.outcomes == {"test_ok.py::test_a": "passed"} and list(run.collection_errors) == ["test_broken.py"]


def test_dockerfile_and_manifest_hash(tmp_path):
    env = EnvSpec(python="3.11", apt_packages=["libxml2-dev"], install=["uv pip install -e ."],
                  exclude_newer="2025-06-01T00:00:00Z")
    text = dockerfile(env)
    assert text.startswith("FROM python:3.11-slim")
    assert "UV_EXCLUDE_NEWER=2025-06-01T00:00:00Z" in text and "RUN uv pip install -e ." in text
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    (tmp_path / "pkg.py").write_text("x = 1\n")
    h1 = manifest_hash(tmp_path)
    (tmp_path / "pkg.py").write_text("x = 2\n")
    assert manifest_hash(tmp_path) == h1  # source edits reuse the image
    (tmp_path / "pyproject.toml").write_text("[project]\nname='y'\n")
    assert manifest_hash(tmp_path) != h1  # dependency edits rebuild it
    assert FIXTURE_ENV.key() == EnvSpec(**FIXTURE_ENV.model_dump()).key()


def test_tar_tree_skips_git_and_normalizes(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_bytes(b"x = 1\n")
    data = tar_tree(tmp_path, {"spec.json": b"{}"})
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        names = tf.getnames()
        assert "pkg/a.py" in names and "spec.json" in names
        assert not any(n.startswith(".git") for n in names)
        assert tf.getmember("pkg/a.py").mode == 0o644



def test_tar_tree_writes_symlink_targets_with_forward_slashes(tmp_path):
    import os

    (tmp_path / "roles").mkdir()
    (tmp_path / "roles" / "r.yml").write_text("x")
    (tmp_path / "playbooks").mkdir()
    try:  # needs Developer Mode (or admin) on Windows
        os.symlink(os.path.join("..", "roles"), tmp_path / "playbooks" / "roles", target_is_directory=True)
    except OSError:
        pytest.skip("can't create symlinks here")
    with tarfile.open(fileobj=io.BytesIO(tar_tree(tmp_path))) as tf:
        link = tf.getmember("playbooks/roles")
        assert link.issym() and link.linkname == "../roles"

def test_run_drops_files_the_reused_image_has_but_the_tree_lacks(tmp_path):
    from cifix.sandbox.cifix_run import drop_stale_files
    from cifix.sandbox.docker import tree_files

    src = tmp_path / "src"
    (src / "pkg").mkdir(parents=True)
    for rel in ("pkg/old.py", "pkg/keep.py", "tests/test_old.py", "pkg/_version.py"):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text("x\n")
    manifest = tmp_path / "manifest.txt"
    manifest.write_text("pkg/old.py\npkg/keep.py\ntests/test_old.py\n")  # _version.py came from the install
    tree = tmp_path / "tree"
    (tree / "pkg").mkdir(parents=True)
    (tree / "pkg" / "keep.py").write_text("y\n")
    removed = drop_stale_files({"files": tree_files(tree), "src_manifest": str(manifest)}, root=str(src))
    assert sorted(removed) == ["pkg/old.py", "tests/test_old.py"]
    assert (src / "pkg" / "keep.py").exists() and (src / "pkg" / "_version.py").exists()
    assert "RUN find . -type f -o -type l" in dockerfile(EnvSpec())

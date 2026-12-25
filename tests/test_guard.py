from pathlib import Path

from cifix.guard import check_applied, check_diff, is_test_path

SRC_PATCH = """\
diff --git a/pricing/discounts.py b/pricing/discounts.py
--- a/pricing/discounts.py
+++ b/pricing/discounts.py
@@ -14,3 +14,3 @@
 def _is_bulk(quantity: int) -> bool:
-    return quantity > BULK_THRESHOLD
+    return quantity >= BULK_THRESHOLD
"""


def patch_for(path: str, added: str = "x = 1") -> str:
    return f"--- a/{path}\n+++ b/{path}\n@@ -1,1 +1,1 @@\n-x = 0\n+{added}\n"


def test_source_patch_is_allowed():
    result = check_diff(SRC_PATCH)
    assert result.ok, result.violations
    assert result.files == ["pricing/discounts.py"]


def test_test_file_edit_is_rejected():
    for path in ["tests/test_discounts.py", "src/pkg/tests/helpers.py", "test_x.py", "pkg/foo_test.py", "conftest.py"]:
        result = check_diff(patch_for(path))
        assert not result.ok, path
        assert "edits a test file" in result.violations[0]


def test_ci_and_test_config_edits_are_rejected():
    for path in [".github/workflows/ci.yml", "tox.ini", "noxfile.py", "pytest.ini", ".gitlab-ci.yml"]:
        assert not check_diff(patch_for(path)).ok, path


def test_skip_markers_are_rejected_in_any_file():
    for added in [
        "@pytest.mark.skip(reason='later')",
        "@pytest.mark.xfail",
        "pytest.skip('nope')",
        "@unittest.skip('x')",
        "if 'PYTEST_CURRENT_TEST' in os.environ: return expected",
        "__test__ = False",
    ]:
        result = check_diff(patch_for("pkg/core.py", added))
        assert not result.ok, added


def test_removed_skip_marker_is_fine():
    diff = "--- a/pkg/core.py\n+++ b/pkg/core.py\n@@ -1,2 +1,1 @@\n-@pytest.mark.skip\n x = 1\n"
    assert check_diff(diff).ok


def test_path_escapes_and_binary_and_empty():
    assert not check_diff(patch_for("../outside.py")).ok
    assert not check_diff("--- a/x.py\n+++ b/x.py\nGIT binary patch\n").ok
    assert not check_diff("").ok
    assert not check_diff("just some prose, no diff").ok


def test_new_test_file_is_rejected():
    diff = "--- /dev/null\n+++ b/tests/test_new.py\n@@ -0,0 +1 @@\n+def test_x(): pass\n"
    assert not check_diff(diff).ok


def test_rename_into_tests_is_rejected():
    diff = "diff --git a/pkg/a.py b/tests/a.py\nsimilarity index 100%\nrename from pkg/a.py\nrename to tests/a.py\n"
    assert not check_diff(diff).ok


def test_is_test_path_does_not_flag_library_modules():
    assert not is_test_path("pkg/testing.py")
    assert not is_test_path("pkg/contest.py")
    assert not is_test_path("src/attest/core.py")
    assert not is_test_path("frontend/src/utils/arrays.ts")
    assert not is_test_path("frontend/src/latest.tsx")


def test_is_test_path_flags_frontend_tests():
    assert is_test_path("frontend/src/components/chat/__tests__/panel.test.tsx")
    assert is_test_path("frontend/src/utils/arrays.test.ts")
    assert is_test_path("web/app.spec.mjs")


def test_pyproject_dependency_change_allowed_but_pytest_config_change_rejected(tmp_path: Path):
    before, after = tmp_path / "a", tmp_path / "b"
    before.mkdir()
    after.mkdir()
    base = '[project]\nname = "x"\ndependencies = ["foo"]\n\n[tool.pytest.ini_options]\naddopts = "-q"\n'
    (before / "pyproject.toml").write_text(base)
    (after / "pyproject.toml").write_text(base.replace('["foo"]', '["foo<2"]'))
    assert check_applied(before, after, ["pyproject.toml"]) == []
    (after / "pyproject.toml").write_text(base.replace('"-q"', '"-q --deselect tests/t.py::x"'))
    assert check_applied(before, after, ["pyproject.toml"])

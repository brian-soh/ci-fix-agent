from cifix.logs import as_actions_log, clean, parse_failed_tests, trim_log

TS = "2026-03-04T10:00:00.1234567Z "

PYTEST_OUTPUT = """\
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-8.3.2
collected 5 items

tests/test_discounts.py ...F.                                            [100%]

=================================== FAILURES ===================================
_______________________ test_bulk_threshold_is_inclusive _______________________

    def test_bulk_threshold_is_inclusive():
>       assert bulk_price(5.00, BULK_THRESHOLD) == 45.00
E       assert 50.0 == 45.0
E        +  where 50.0 = bulk_price(5.0, 10)

tests/test_discounts.py:21: AssertionError
_______________________________ test_second_one ________________________________

    def test_second_one():
>       assert False
E       assert False

tests/test_discounts.py:30: AssertionError
=========================== short test summary info ============================
FAILED tests/test_discounts.py::test_bulk_threshold_is_inclusive - assert 50.0 == 45.0
FAILED tests/test_discounts.py::test_second_one - assert False
========================= 2 failed, 3 passed in 0.05s ==========================
"""


def actions_log(output: str) -> str:
    lines = [
        "##[group]Run actions/checkout@v4",
        "with:",
        "  repository: acme/pricing",
        "##[endgroup]",
        "Syncing repository: acme/pricing",
        "##[group]Run pip install pytest",
        "pip install pytest",
        "##[endgroup]",
        "Successfully installed pytest-8.3.2",
        "##[group]Run python -m pytest -q",
        "python -m pytest -q",
        "shell: /usr/bin/bash -e {0}",
        "##[endgroup]",
        *output.splitlines(),
        "##[error]Process completed with exit code 1.",
        "Post job cleanup.",
    ]
    return "\n".join(TS + line for line in lines)


def test_clean_strips_timestamps_and_ansi():
    assert clean(TS + "\x1b[31mred\x1b[0m text") == ["red text"]


def test_trim_picks_failing_step_and_first_failure():
    trimmed = trim_log(actions_log(PYTEST_OUTPUT))
    assert trimmed.step_name == "python -m pytest -q"
    assert "Failing step: python -m pytest -q" in trimmed.text
    assert "test_bulk_threshold_is_inclusive" in trimmed.text
    assert "E       assert 50.0 == 45.0" in trimmed.text
    # only the first failure's traceback is kept; the second shows up in the summary only
    first_failure = trimmed.text.split("--- short test summary ---")[0]
    assert "def test_second_one" not in first_failure
    assert "2 failed, 3 passed" in trimmed.text
    assert "Syncing repository" not in trimmed.text
    assert trimmed.failed_tests == [
        "tests/test_discounts.py::test_bulk_threshold_is_inclusive",
        "tests/test_discounts.py::test_second_one",
    ]


def test_trim_respects_token_budget():
    huge = PYTEST_OUTPUT.replace("E       assert 50.0 == 45.0", "\n".join(f"E   line {i}" for i in range(5000)))
    trimmed = trim_log(actions_log(huge), token_budget=1000, chars_per_token=3.0)
    assert len(trimmed.text) <= 3000
    assert "lines omitted" in trimmed.text
    assert "tests/test_discounts.py:21: AssertionError" in trimmed.text  # tail of the traceback kept


def test_collection_error_without_failures_section():
    output = """\
==================================== ERRORS ====================================
___________________ ERROR collecting tests/test_textstats.py ___________________
ImportError while importing test module '/src/tests/test_textstats.py'.
E   ModuleNotFoundError: No module named 'textstats.tokenize'
=========================== short test summary info ============================
ERROR tests/test_textstats.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=============================== 1 error in 0.08s ===============================
"""
    trimmed = trim_log(actions_log(output))
    assert "No module named 'textstats.tokenize'" in trimmed.text
    assert trimmed.failed_tests == ["tests/test_textstats.py"]


def test_no_pytest_sections_keeps_tail():
    output = "Collecting foo\nERROR: Could not find a version that satisfies the requirement foo==9.9\n"
    trimmed = trim_log(actions_log(output))
    assert "Could not find a version" in trimmed.text
    assert "end of step output" in trimmed.text


def test_parse_failed_tests_with_params_and_messages():
    text = "FAILED tests/t.py::test_a[1-x] - ValueError: bad - worse\nERROR tests/u.py::test_b\nnoise"
    assert parse_failed_tests(text) == ["tests/t.py::test_a[1-x]", "tests/u.py::test_b"]


def test_as_actions_log_round_trips():
    log = as_actions_log("python -m pytest -q", PYTEST_OUTPUT, 1)
    trimmed = trim_log(log)
    assert trimmed.step_name == "python -m pytest -q"
    assert len(trimmed.failed_tests) == 2

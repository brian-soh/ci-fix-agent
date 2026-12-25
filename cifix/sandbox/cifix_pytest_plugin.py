"""Loaded into the repo's own pytest inside the sandbox; writes per-test outcomes as JSON."""

import json
import os

_RANK = {"passed": 0, "skipped": 0, "xfailed": 0, "xpassed": 1, "failed": 2, "error": 3}
_outcomes = {}
_collection_errors = {}


def _set(nodeid, outcome):
    prev = _outcomes.get(nodeid)
    if prev is None or _RANK.get(outcome, 0) >= _RANK.get(prev, 0):
        _outcomes[nodeid] = outcome


def pytest_runtest_logreport(report):
    if hasattr(report, "wasxfail"):
        _set(report.nodeid, "xfailed" if report.skipped else "xpassed")
    elif report.when == "call":
        _set(report.nodeid, report.outcome)
    elif report.outcome == "failed":  # setup or teardown failure
        _set(report.nodeid, "error")
    elif report.outcome == "skipped":
        _set(report.nodeid, "skipped")


def pytest_collectreport(report):
    if report.skipped and report.nodeid:  # a module skipped at collection (importorskip): pytest counts it
        _set(report.nodeid, "skipped")
    if report.failed:
        _collection_errors[report.nodeid or "<session>"] = str(report.longrepr)[-4000:]


def pytest_sessionfinish(session, exitstatus):
    if hasattr(session.config, "workerinput"):  # a pytest-xdist worker: the controller gets its reports and writes the file
        return
    path = os.environ.get("CIFIX_REPORT", "/tmp/cifix_report.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(
            {"exitstatus": int(exitstatus), "outcomes": _outcomes, "collection_errors": _collection_errors},
            fh,
        )

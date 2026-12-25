"""The default-branch scanner against canned GitHub responses: no network."""

import httpx

from cifix.bench.repos import RepoRecipe
from cifix.live.policy import BLOCKED, policy_for
from cifix.live.scan import is_candidate, latest_state, scan_repo
from cifix.sources.github import GitHub

LOG = ("##[group]Run pytest\n=== FAILURES ===\n___ test_a ___\nE   assert 1 == 2\n"
       "=== short test summary info ===\nFAILED tests/t.py::test_a - assert 1 == 2\n##[error]Process completed with exit code 1.\n")


def run(id_, conclusion, created, event="push", repo="o/r"):
    return {"id": id_, "conclusion": conclusion, "created_at": created, "event": event, "head_sha": f"sha{id_}",
            "html_url": f"u/{id_}", "head_repository": {"full_name": repo}}


def client(repo_meta, runs):
    calls = []

    def handler(request):
        calls.append(request.method)
        path = request.url.path
        if path.endswith("/actions/workflows"):
            return httpx.Response(200, json={"workflows": [{"name": "Tests", "id": 7}]})
        if path.endswith("/workflows/7/runs"):
            return httpx.Response(200, json={"workflow_runs": runs})
        if path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": [{"id": 1, "name": "py 3.12", "conclusion": "failure", "labels": []}]})
        if path.endswith("/logs"):
            return httpx.Response(200, text=LOG)
        return httpx.Response(200, json={"default_branch": "main", **repo_meta})
    return GitHub(token="", transport=httpx.MockTransport(handler)), calls


RECIPE = RepoRecipe(repo="o/r", workflows=["Tests"])


def test_scan_reports_a_failing_default_branch_and_only_reads():
    runs = [run(4, "failure", "2026-12-24", repo="fork/r"), run(3, "failure", "2026-12-23"),
            run(2, "failure", "2026-12-22"), run(1, "success", "2026-12-20")]
    gh, calls = client({}, runs)
    f, raw = scan_repo(gh, RECIPE)
    assert (f.state, f.run_id, f.red_since, f.green_sha) == ("failing", 3, "2026-12-22", "sha1")  # not the fork's run
    assert f.failed_tests == ["tests/t.py::test_a"] and f.python == "3.12" and raw == LOG
    assert is_candidate(f) and set(calls) == {"GET"}


def test_a_green_or_closed_repo_is_not_a_candidate():
    f, _ = scan_repo(client({}, [run(2, "success", "2026-12-24"), run(1, "failure", "2026-12-20")])[0], RECIPE)
    assert f.state == "green" and not is_candidate(f)
    f, _ = scan_repo(client({"pull_request_creation_policy": "collaborators_only"}, [])[0], RECIPE)
    assert f.state == "closed_to_prs" and not is_candidate(f)
    failing = [run(1, "failure", "2026-12-24")]
    f, _ = scan_repo(client({}, failing)[0], RepoRecipe(repo="pallets/click", workflows=["Tests"]))
    assert not is_candidate(f) and policy_for("Pallets/Click").status == BLOCKED


def test_latest_state_skips_cancelled_and_pull_request_runs():
    runs = [run(3, "cancelled", "d3"), run(2, "failure", "d2", event="pull_request"), run(1, "success", "d1")]
    newest, green, since = latest_state(runs)
    assert newest["id"] == 1 and green["id"] == 1 and since == ""
    assert latest_state([]) == (None, None, "")


def test_popular_scan_looks_at_every_workflow_and_survives_one_bad_repo():
    from cifix.live.scan import scan, scan_popular_repo

    item = {"full_name": "o/r", "default_branch": "main"}
    runs = [{**run(5, "success", "d5"), "workflow_id": 1, "name": "Lint"},
            {**run(4, "failure", "d4"), "workflow_id": 7, "name": "Tests"},
            {**run(3, "success", "d3"), "workflow_id": 7, "name": "Tests"}]

    def client_for(meta):
        def handler(request):
            path = request.url.path
            if path.startswith("/repos/bad/"):
                return httpx.Response(404, json={})
            if path.endswith("/actions/runs"):
                return httpx.Response(200, json={"workflow_runs": runs})
            if path.endswith("/jobs"):
                return httpx.Response(200, json={"jobs": [{"id": 1, "name": "3.12", "conclusion": "failure", "labels": []}]})
            if path.endswith("/logs"):
                return httpx.Response(200, text=LOG)
            return httpx.Response(200, json=meta)
        return GitHub(token="", transport=httpx.MockTransport(handler))

    gh = client_for({})
    found = scan([item, {"full_name": "bad/r", "default_branch": "main"}],
                 lambda i: scan_popular_repo(gh, i), lambda i: i["full_name"], log=lambda m: None)
    states = {f.repo: f for f, _ in found}
    assert states["o/r"].state == "failing" and states["o/r"].green_sha == "sha3" and states["bad/r"].state == "error"
    closed, raw = scan_popular_repo(client_for({"pull_request_creation_policy": "collaborators_only"}), item)
    assert closed.state == "closed_to_prs" and raw == ""


def test_live_task_says_when_the_same_commit_used_to_pass(cfg, tmp_path):
    from cifix import gitutil
    from cifix.live.local import SAME_COMMIT, live_task
    from cifix.live.scan import Finding
    from cifix.models import EnvSpec

    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_bytes(b"X = 1\n")
    gitutil.snapshot(src, "one")
    one = gitutil.out(["rev-parse", "HEAD"], src).strip()
    f = Finding(repo="o/r", state="failing", sha=one, green_sha=one, run_id=5, failed_tests=["tests/t.py::test_a"])
    task = live_task(cfg, f, LOG, src, EnvSpec(), ["tests/t.py"])
    assert task.diff_from_green == SAME_COMMIT and task.split == "live" and task.commit_b is None
    assert task.failing_tests == ["tests/t.py::test_a"] and task.test_cmd[-1] == "tests/t.py"

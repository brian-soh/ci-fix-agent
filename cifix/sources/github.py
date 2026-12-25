"""GitHub REST API via httpx: failed runs, job logs, commits and diffs.

Auth: a personal access token from GITHUB_TOKEN. Requests send a generic User-Agent.
"""

from __future__ import annotations

import time
from typing import Any, Iterator

import httpx

from ..config import get_secret

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


class GitHub:
    def __init__(self, token: str | None = None, timeout: float = 30.0,
                 transport: httpx.BaseTransport | None = None):
        token = token if token is not None else get_secret("GITHUB_TOKEN")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "cifix",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.authenticated = bool(token)
        # httpx drops the Authorization header when a redirect leaves api.github.com (log downloads).
        self.http = httpx.Client(base_url=API, headers=headers, timeout=timeout, follow_redirects=True,
                                 transport=transport)

    def close(self) -> None:
        self.http.close()

    # ------------------------------------------------------------------ core
    def _request(self, method: str, path: str, **kw) -> httpx.Response:
        for _ in range(3):
            resp = self.http.request(method, path, **kw)
            if resp.status_code in (403, 429) and resp.headers.get("x-ratelimit-remaining") == "0":
                wait = int(resp.headers.get("x-ratelimit-reset", "0")) - int(time.time()) + 2
                if 0 < wait <= 900:
                    time.sleep(wait)
                    continue
                raise GitHubError(f"GitHub rate limit exhausted; resets in {wait}s")
            if resp.status_code in (502, 503, 504):
                time.sleep(3)
                continue
            return resp
        return resp

    def get(self, path: str, **params) -> Any:
        resp = self._request("GET", path, params=params or None)
        if resp.status_code >= 400:
            raise GitHubError(f"GET {path} -> {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def post(self, path: str, body: dict | None = None) -> Any:
        resp = self._request("POST", path, json=body or {})
        if resp.status_code >= 400:
            raise GitHubError(f"POST {path} -> {resp.status_code}: {resp.text[:300]}")
        return resp.json() if resp.content else {}

    def patch(self, path: str, body: dict) -> Any:
        resp = self._request("PATCH", path, json=body)
        if resp.status_code >= 400:
            raise GitHubError(f"PATCH {path} -> {resp.status_code}: {resp.text[:300]}")
        return resp.json() if resp.content else {}

    def pages(self, path: str, max_pages: int = 10) -> list[dict]:
        out: list[dict] = []
        for page in range(1, max_pages + 1):
            batch = self.get(path, per_page=100, page=page)
            out += batch
            if len(batch) < 100:
                return out
        raise GitHubError(f"GET {path}: more than {max_pages * 100} entries")

    def rate_limit(self) -> dict:
        return self.get("/rate_limit")["resources"]["core"]

    # ----------------------------------------------------------------- reads
    def repo(self, full: str) -> dict:
        return self.get(f"/repos/{full}")

    def workflow_runs(self, full: str, page: int = 1, per_page: int = 100, **filters) -> list[dict]:
        data = self.get(f"/repos/{full}/actions/runs", page=page, per_page=per_page, **filters)
        return data.get("workflow_runs", [])

    def iter_runs(self, full: str, max_pages: int = 10, **filters) -> Iterator[dict]:
        for page in range(1, max_pages + 1):
            runs = self.workflow_runs(full, page=page, **filters)
            yield from runs
            if len(runs) < 100:
                return

    def run(self, full: str, run_id: int) -> dict:
        return self.get(f"/repos/{full}/actions/runs/{run_id}")

    def run_jobs(self, full: str, run_id: int) -> list[dict]:
        return self.get(f"/repos/{full}/actions/runs/{run_id}/jobs", per_page=100, filter="latest").get("jobs", [])

    def job_log(self, full: str, job_id: int) -> str:
        resp = self._request("GET", f"/repos/{full}/actions/jobs/{job_id}/logs")
        if resp.status_code >= 400:
            raise GitHubError(f"job log {job_id} -> {resp.status_code} (logs need a token and expire after 90 days)")
        return resp.text

    def file_at(self, full: str, path: str, ref: str) -> bytes | None:
        """Raw file content at a commit, or None if the file doesn't exist there."""
        resp = self._request("GET", f"/repos/{full}/contents/{path}", params={"ref": ref},
                             headers={"Accept": "application/vnd.github.raw+json"})
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise GitHubError(f"GET contents {path}@{ref} -> {resp.status_code}: {resp.text[:200]}")
        return resp.content

    def commit(self, full: str, sha: str) -> dict:
        return self.get(f"/repos/{full}/commits/{sha}")

    def compare(self, full: str, base: str, head: str) -> dict:
        return self.get(f"/repos/{full}/compare/{base}...{head}")

    def workflows(self, full: str) -> list[dict]:
        return self.get(f"/repos/{full}/actions/workflows", per_page=100).get("workflows", [])

    def iter_workflow_runs(self, full: str, workflow_id: int, created: str, max_pages: int = 10) -> Iterator[dict]:
        """Runs of one workflow created in a date range such as '2026-09-19..2026-10-19' (1000 at most)."""
        for page in range(1, max_pages + 1):
            data = self.get(f"/repos/{full}/actions/workflows/{workflow_id}/runs",
                            per_page=100, page=page, created=created)
            runs = data.get("workflow_runs", [])
            yield from runs
            if len(runs) < 100:
                return

    def failed_jobs(self, full: str, run_id: int) -> list[dict]:
        return [j for j in self.run_jobs(full, run_id) if j.get("conclusion") == "failure"]

    def previous_green_sha(self, full: str, run: dict) -> str | None:
        """Head SHA of the latest successful run of the same workflow and branch before `run`."""
        head_repo = (run.get("head_repository") or {}).get("full_name")
        for other in self.iter_runs(
            full, max_pages=3, branch=run["head_branch"], status="success", event=run.get("event")
        ):
            # forks reuse branch names like main or patch-1: match the head repository too
            same_repo = (other.get("head_repository") or {}).get("full_name") == head_repo
            if same_repo and other["workflow_id"] == run["workflow_id"] and other["created_at"] < run["created_at"]:
                return other["head_sha"]
        return None

    # ---------------------------------------------------------------- writes
    # Only cifix.live calls these, after its safety checks (allowlist, branch rules, PR caps).
    def default_branch(self, full: str) -> str:
        return self.repo(full)["default_branch"]

    def open_pulls(self, full: str, base: str | None = None) -> list[dict]:
        params = {"state": "open", "per_page": 100}
        if base:
            params["base"] = base
        return self.get(f"/repos/{full}/pulls", **params)

    def create_blob(self, full: str, content: bytes) -> str:
        import base64

        body = {"content": base64.b64encode(content).decode(), "encoding": "base64"}
        return self.post(f"/repos/{full}/git/blobs", body)["sha"]

    def create_tree(self, full: str, base_tree: str, entries: list[dict]) -> str:
        return self.post(f"/repos/{full}/git/trees", {"base_tree": base_tree, "tree": entries})["sha"]

    def create_commit(self, full: str, message: str, tree: str, parent: str) -> str:
        return self.post(f"/repos/{full}/git/commits", {"message": message, "tree": tree, "parents": [parent]})["sha"]

    def create_branch(self, full: str, branch: str, sha: str) -> None:
        """Create a new branch; fails if it exists (never moves or force-updates a ref)."""
        self.post(f"/repos/{full}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})

    def create_pull(self, full: str, head: str, base: str, title: str, body: str) -> dict:
        return self.post(f"/repos/{full}/pulls", {"head": head, "base": base, "title": title, "body": body})

    def issue(self, full: str, number: int) -> dict:
        return self.get(f"/repos/{full}/issues/{number}")

    def pull(self, full: str, number: int) -> dict:
        return self.get(f"/repos/{full}/pulls/{number}")

    def review_comments(self, full: str, number: int) -> list[dict]:
        """Comments on lines of the diff."""
        return self.pages(f"/repos/{full}/pulls/{number}/comments")

    def reviews(self, full: str, number: int) -> list[dict]:
        """Submitted reviews: their body is the summary the reviewer wrote."""
        return self.pages(f"/repos/{full}/pulls/{number}/reviews")

    def issue_comments(self, full: str, number: int) -> list[dict]:
        """Comments in the PR's conversation."""
        return self.pages(f"/repos/{full}/issues/{number}/comments")

    def file_modes(self, full: str, tree: str) -> dict[str, str]:
        data = self.get(f"/repos/{full}/git/trees/{tree}", recursive=1)
        if data.get("truncated"):
            raise GitHubError(f"{full} has too many files to list")
        return {e["path"]: e["mode"] for e in data["tree"] if e["type"] != "tree"}

    def advance_branch(self, full: str, branch: str, sha: str) -> None:
        """Add commits to a branch. Without force, GitHub refuses anything that would drop a commit."""
        self.patch(f"/repos/{full}/git/refs/heads/{branch}", {"sha": sha, "force": False})

    def update_pull(self, full: str, number: int, title: str, body: str) -> None:
        self.patch(f"/repos/{full}/pulls/{number}", {"title": title, "body": body})

    def reply_to_review_comment(self, full: str, number: int, comment: int, body: str) -> dict:
        return self.post(f"/repos/{full}/pulls/{number}/comments/{comment}/replies", {"body": body})

    def create_issue_comment(self, full: str, number: int, body: str) -> dict:
        return self.post(f"/repos/{full}/issues/{number}/comments", {"body": body})

    def rerun_failed_jobs(self, full: str, run_id: int) -> None:
        self.post(f"/repos/{full}/actions/runs/{run_id}/rerun-failed-jobs")

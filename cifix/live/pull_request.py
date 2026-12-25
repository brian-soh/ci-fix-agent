"""Open the PR for a drafted bug fix, read the comments on it, and post the agent's answers.

The limits of github_app.py hold here too (allowlist, daily cap, new cifix/ branches only, nothing merged). On top:
- The PR's base is the repository's default branch, but nothing is ever pushed there: every commit goes to the
  change's own cifix/ branch, and follow-up commits only ever add to it (no force).
- A repository whose policy refuses AI-written or unannounced PRs (live/policy.py) is refused, allowlist or not.
- Only comments by people with write access are answered. The agent's own replies are recognised by their ids and
  signature, not by account: with a personal token they come from your account, and so do your own comments.
- Everything is drafted first. Posting sends that draft, and only if the PR hasn't moved since.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import httpx

from ..agent.issue import Change
from ..agent.respond import OUTCOMES, TRUSTED, Answer, Comment, Round
from ..agent.stage import visible_text
from ..config import Config
from ..guard import check_diff, check_test_diff, parse_diff, split_tests
from ..sources.github import GitHub, GitHubError
from ..standards import check_message, check_reply
from .github_app import BRANCH_PREFIX, LiveRefused, PRLog, apply_to_remote_files, require_allowed
from .policy import BLOCKED, GATED, policy_for

REPLY_SIGNATURE = "*CI Fix Agent, an AI agent*"


class CommentLog:
    """Which comments have been answered, so none is answered twice, and how many rounds a PR has had."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS answered (repo TEXT, pr INT, comment TEXT, outcome TEXT, reply_id INT, "
                       "ts TEXT, PRIMARY KEY (repo, pr, comment))")
            db.execute("CREATE TABLE IF NOT EXISTS rounds (repo TEXT, pr INT, ts TEXT)")

    def answered(self, repo: str, pr: int) -> dict[str, int | None]:
        with sqlite3.connect(self.path) as db:
            rows = db.execute("SELECT comment, reply_id FROM answered WHERE repo=? AND pr=?", (repo.lower(), pr))
            return dict(rows.fetchall())

    def record(self, repo: str, pr: int, answer: Answer, reply_id: int | None) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO answered VALUES (?,?,?,?,?,?)", (
                repo.lower(), pr, answer.comment, answer.outcome, reply_id, datetime.now(timezone.utc).isoformat()))

    def rounds(self, repo: str, pr: int) -> int:
        with sqlite3.connect(self.path) as db:
            return int(db.execute("SELECT COUNT(*) FROM rounds WHERE repo=? AND pr=?", (repo.lower(), pr)).fetchone()[0])

    def add_round(self, repo: str, pr: int) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO rounds VALUES (?,?,?)", (repo.lower(), pr, datetime.now(timezone.utc).isoformat()))


def _log(cfg: Config) -> Path:
    return cfg.data_dir / "live.db"


def _check_diffs(test_diff: str, fix_diff: str) -> None:
    for guard in (check_test_diff(test_diff), check_diff(fix_diff)):
        if not guard.ok:
            raise LiveRefused("change rejected by the guard: " + "; ".join(guard.violations))


def _commit(gh: GitHub, repo: str, parent: str, diff: str, message: str) -> str:
    """Create (but don't publish) a commit that adds `diff` to `parent`. Files keep their mode."""
    files = apply_to_remote_files(gh, repo, parent, diff, parse_diff(diff).files, exact=True)
    base_tree = gh.commit(repo, parent)["commit"]["tree"]["sha"]
    modes = gh.file_modes(repo, base_tree)
    if odd := [p for p in files if modes.get(p, "100644") not in ("100644", "100755")]:
        raise LiveRefused(f"not a regular file: {', '.join(odd)}")
    entries = [{"path": p, "mode": modes.get(p, "100644"), "type": "blob",
                "sha": gh.create_blob(repo, content) if content is not None else None} for p, content in files.items()]
    return gh.create_commit(repo, message, gh.create_tree(repo, base_tree, entries), parent)


# ---------------------------------------------------------------------- open
def check_can_open(cfg: Config, gh: GitHub, change: Change) -> str:
    """Every check before a PR is opened. Returns the branch the PR would target. Writes nothing."""
    require_allowed(cfg, change.repo)
    policy = policy_for(change.repo)
    if policy.status in (BLOCKED, GATED):
        raise LiveRefused(f"{change.repo} doesn't take this kind of PR ({policy.status}): {policy.note}")
    if change.pr:
        raise LiveRefused(f"this change is already open as PR {change.pr}")
    if change.problems:
        raise LiveRefused("the draft still has problems: " + "; ".join(change.problems))
    if problems := check_message(change.message):
        raise LiveRefused("the commit message breaks Google's rules: " + "; ".join(problems))
    _check_diffs(change.test_diff, change.fix_diff)
    base = gh.default_branch(change.repo)
    if not change.branch.startswith(BRANCH_PREFIX) or change.branch == base:
        raise LiveRefused(f"{change.branch} is not a {BRANCH_PREFIX} branch")
    if gh.compare(change.repo, change.base_sha, base)["status"] not in ("ahead", "identical"):
        raise LiveRefused(f"{change.base_sha[:12]} is not on {base}; draft the change again")
    for pr in gh.open_pulls(change.repo, base=base):
        if pr["head"]["ref"] == change.branch:
            raise LiveRefused(f"a PR for this issue is already open: {pr.get('html_url')}")
    if PRLog(_log(cfg)).count_today() >= cfg.daily_pr_cap:
        raise LiveRefused(f"daily PR cap reached ({cfg.daily_pr_cap})")
    return base


def open_issue_pr(cfg: Config, gh: GitHub, change: Change) -> tuple[Change, str]:
    """Push the change to its new branch and open the PR. Returns the change with its PR number, and the URL."""
    base = check_can_open(cfg, gh, change)
    commit = _commit(gh, change.repo, change.base_sha, change.diff, change.message)
    gh.create_branch(change.repo, change.branch, commit)  # fails if the branch exists: never overwrites
    pr = gh.create_pull(change.repo, change.branch, base, change.title, change.body)
    PRLog(_log(cfg)).record(change.repo, base, change.branch, pr.get("html_url", ""))
    return change.model_copy(update={"pr": pr["number"], "head_sha": commit}), pr.get("html_url", "")


# ------------------------------------------------------------------ comments
def _open_pr(gh: GitHub, change: Change) -> dict:
    if not change.pr:
        raise LiveRefused("this change has no PR yet")
    pr = gh.pull(change.repo, change.pr)
    if pr["state"] != "open":
        raise LiveRefused(f"PR {change.pr} is {'merged' if pr.get('merged') else 'closed'}; nothing to do")
    head = pr["head"]
    if head["ref"] != change.branch or ((head.get("repo") or {}).get("full_name") or "").lower() != change.repo.lower():
        raise LiveRefused(f"PR {change.pr} is not on {change.branch}")
    if head["sha"] != change.head_sha:
        raise LiveRefused(f"someone else pushed to {change.branch} (now {head['sha'][:12]}); take over from here yourself")
    return pr


def read_comments(cfg: Config, gh: GitHub, change: Change) -> tuple[list[Comment], list[str]]:
    """(new comments to answer, notes on what was left out)."""
    _open_pr(gh, change)
    log = CommentLog(_log(cfg))
    done = log.answered(change.repo, change.pr)
    if log.rounds(change.repo, change.pr) >= cfg.max_review_rounds:
        raise LiveRefused(f"PR {change.pr} has had {cfg.max_review_rounds} rounds; read it yourself before going on")
    ours = {r for r in done.values() if r}
    raw = [("inline", c) for c in gh.review_comments(change.repo, change.pr)]
    raw += [("review", c) for c in gh.reviews(change.repo, change.pr) if c.get("state") not in ("PENDING", "DISMISSED")]
    raw += [("conversation", c) for c in gh.issue_comments(change.repo, change.pr)]

    def mine(c: dict) -> bool:
        return c["id"] in ours or REPLY_SIGNATURE in (c.get("body") or "")

    def trusted(c: dict) -> bool:
        user = c.get("user") or {}
        return c.get("author_association") in TRUSTED and user.get("type") != "Bot"

    threads: dict[int, list[dict]] = {}
    for kind, c in raw:
        if kind == "inline":
            threads.setdefault(c.get("in_reply_to_id") or c["id"], []).append(c)
    out, strangers, bots = [], 0, 0
    for kind, c in raw:
        body = visible_text(c.get("body") or "")
        if mine(c) or not body or f"{kind}-{c['id']}" in done:
            continue
        if not trusted(c):
            bot = (c.get("user") or {}).get("type") == "Bot"
            bots, strangers = bots + bot, strangers + (not bot)
            continue
        thread = (c.get("in_reply_to_id") or c["id"]) if kind == "inline" else None
        earlier = [x["body"] for x in sorted(threads.get(thread, []), key=lambda x: x["id"])
                   if x["id"] < c["id"] and (mine(x) or trusted(x))]
        out.append(Comment(kind=kind, id=c["id"], author=(c.get("user") or {}).get("login", ""),
                           association=c["author_association"], body=c["body"], path=c.get("path"),
                           line=c.get("line") or c.get("original_line"), hunk=c.get("diff_hunk") or "", thread=thread,
                           earlier=earlier))
    notes = [f"left out {strangers} comment(s) by people without write access"] if strangers else []
    notes += [f"left out {bots} comment(s) by bots"] if bots else []
    return out, notes


def reply_text(comment: Comment, answer: Answer) -> str:
    quote = ""
    if comment.kind != "inline":  # no threads there: say what this answers
        first = visible_text(comment.body).split("\n", 1)[0].replace("@", "")
        quote = f"> {first[:200]}\n\n"
    return f"{quote}{answer.reply.strip()}\n\n{REPLY_SIGNATURE}"


def check_can_post(cfg: Config, gh: GitHub, change: Change, answers: Round) -> dict:
    """Every check before a round is posted. Returns the PR. Writes nothing."""
    require_allowed(cfg, change.repo)
    if answers.status != "drafted":
        raise LiveRefused("there is no finished draft to post")
    if answers.problems:
        raise LiveRefused("the draft still has problems: " + "; ".join(answers.problems))
    if answers.head_sha != change.head_sha:
        raise LiveRefused("the draft answers an older version of the PR; run respond again")
    pr = _open_pr(gh, change)
    current, _ = read_comments(cfg, gh, change)
    if [(c.key, c.body) for c in current] != [(c.key, c.body) for c in answers.comments]:
        raise LiveRefused("comments were added, edited or deleted since the draft; run respond again")
    for a in answers.answers:
        if a.outcome not in OUTCOMES or (a.outcome != "ask_user" and check_reply(a.outcome, a.reply)):
            raise LiveRefused(f"the answer to {a.comment} breaks the rules for replies")
    if answers.diff.strip():
        if problems := check_message(answers.message):
            raise LiveRefused("the commit message breaks Google's rules: " + "; ".join(problems))
        _check_diffs(*split_tests(answers.change.diff))
    return pr


def post_round(cfg: Config, gh: GitHub, change: Change, answers: Round,
               save: Callable[[Change], None]) -> list[str]:
    """Post a drafted round: the commit first, then the replies. Returns what was done.

    `save` gets the PR's new state as soon as the commit is out: without it the next round would take the agent's
    own commit for someone else's.
    """
    pr = check_can_post(cfg, gh, change, answers)
    log = CommentLog(_log(cfg))
    done: list[str] = []
    log.add_round(change.repo, change.pr)
    if answers.diff.strip():
        commit = _commit(gh, change.repo, change.head_sha, answers.diff, answers.message)
        gh.advance_branch(change.repo, change.branch, commit)
        after = answers.change.model_copy(update={"pr": change.pr, "head_sha": commit})
        save(after)
        done.append(f"pushed {commit[:12]} to {change.branch}: {answers.message.splitlines()[0]}")
        if (pr.get("body") or "").replace("\r\n", "\n").strip() == change.body.strip() and pr["title"] == change.title:
            if (after.title, after.body) != (change.title, change.body):
                try:
                    gh.update_pull(change.repo, change.pr, title=after.title, body=after.body)
                    done.append("updated the PR description to match the change")
                except (GitHubError, httpx.HTTPError) as exc:  # the commit is out: its replies still have to follow
                    done.append(f"could not update the PR description: {str(exc)[:200]}")
        else:
            done.append("left the PR description alone: someone edited it")
    comments = {c.key: c for c in answers.comments}
    for a in answers.answers:
        c = comments[a.comment]
        if a.outcome == "ask_user":
            log.record(change.repo, change.pr, a, None)
            done.append(f"for you to decide ({c.author} in {c.key}): {a.reply}")
            continue
        text = reply_text(c, a)
        try:
            sent = (gh.reply_to_review_comment(change.repo, change.pr, c.thread, text) if c.kind == "inline"
                    else gh.create_issue_comment(change.repo, change.pr, text))
        except (GitHubError, httpx.HTTPError) as exc:  # go on, and leave this one for the next round
            done.append(f"could not reply to {c.key}: {str(exc)[:200]}")
            continue
        log.record(change.repo, change.pr, a, sent["id"])
        done.append(f"replied to {c.key} ({a.outcome})")
    return done

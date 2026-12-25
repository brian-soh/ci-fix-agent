# CI Fix Agent

Reads a failed GitHub Actions run, finds the root cause, writes a patch, and proves it by
getting the tests green in a sandbox. Built from the design doc
"CI Fix Agent — Design Doc" (Claude Doc).

## Setup

Needs Docker Desktop (WSL 2 backend), uv and git. Python 3.12 is managed by uv.

```powershell
uv sync
uv run cifix doctor
```

Secrets are read from the environment only: `ANTHROPIC_API_KEY` (paid runs) and
`GITHUB_TOKEN` (benchmark mining, live mode). On Windows a variable set at User scope is
picked up without restarting the shell.

## On another computer

```powershell
git clone https://github.com/brian-soh/ci-fix-agent.git
cd ci-fix-agent
uv sync
uv run pytest -q
uv run cifix doctor
```

The tests need no Docker and no key. For real runs, install Docker Desktop and set the two secrets with `scripts/set-secret.ps1`.

Not in the repository: the frozen source trees (`data/bench/trees/`, 670 MB), the raw CI logs (`data/bench/logs/`, `data/live/`)
and the scratch folder `.cifix/`. `cifix bench run` and the experiments in `experiments/` need the trees. This rebuilds them from their
public repositories (about 1.7 GB of downloads) and checks each one:

```powershell
uv run python experiments/setup_computer.py
```

To go on with the experiments there, read [HANDOFF.md](HANDOFF.md).

`data/spend.db` is a copy. Each computer counts only its own spending from then on, so the $100 cap no longer covers both.

## Commands

| Command | Milestone | Paid |
|---|---|---|
| `cifix sandbox-check` | 1: red on each fixture's bug commit, green on its fix | no |
| `cifix diagnose --fixture pricing` | 2: structured diagnosis with read-only tools | yes |
| `cifix fix --fixture pricing [--baseline]` | 3: diagnose, patch, guard, verify, retry | yes |
| `cifix bench smoke [--repo o/r]` | check each repo's recipe: full suite green at the default branch, counts match pytest's | no |
| `cifix bench build` | 4: mine failure→fix pairs, filter, reproduce in the sandbox, freeze tasks. The log stage needs `GITHUB_TOKEN`; `--stage mine --stage diff` runs without one (60 API requests an hour) | no |
| `cifix bench status --reasons` | the mining funnel per repo, rejection reasons, frozen tasks | no |
| `cifix bench run --set dev [--config baseline]` | run the loop (or the one-attempt, no-tools baseline) over a split; rerun the same command to resume | yes |
| `cifix bench run --set test --final --model <name>` | the held-out run for the final table: whole set only, once per config and model | yes |
| `cifix bench run --set dev --feature worktree --rep 2` | the loop with an optional feature switched on (below); `--rep` repeats the same settings as a separate run | yes |
| `cifix scan [--top 300]` | public repos whose default branch fails tests right now: the ones with recipes, or the most-starred Python repos | no |
| `cifix mcp` | MCP server on stdio: `get_failed_runs`, `get_job_log`, `run_tests`, `open_fix_pr`, `rerun_workflow` | no |
| `cifix issue owner/name --number 12` (or `--report bug.txt`) | bug report → failing test → fix → PR draft. Posts nothing | yes |
| `cifix open-pr data/issues/<name>/change.json [--post]` | check that draft against the PR rules; `--post` opens the PR | no |
| `cifix respond data/issues/<name>/change.json` | draft an answer, and the edits it needs, for every new review comment | yes |
| `cifix respond data/issues/<name>/change.json --post` | send that draft: the commit first, then the replies | no |
| `cifix guard my.diff` | run the patch guard on a diff | no |
| `cifix spend` | paid spend so far, by purpose | no |

Set a secret without it showing on screen: `.\scripts\set-secret.ps1 ANTHROPIC_API_KEY` (or `GITHUB_TOKEN`).

### Benchmark

Repos and their recipes are in `cifix/bench/repos.py`. A task is frozen only if, in the sandbox, its
failing tests fail at the failing commit A and pass at the fixing commit B, and B's full suite has no
failure A didn't have (each new failure gets one rerun on its own first, and the agent's patches are
verified the same way). B's diff must be at most 50 lines and touch no test or CI file (a frontend's
`*.test.ts` or `__tests__/` counts too, for the agent's patches as well). A failing test
that passes on a rerun of A labels the task flaky, and flaky tasks are left out of the fix rate. Tasks
live in `data/cifix.db`, with A's files in `data/bench/trees/`. Commit B is never reachable from the
agent's workspace. The dev/test split (40/60) is fixed per branch. B may be an amended, force-pushed
A: the rules apply to the tree diff A..B. Reproduction keeps only the log's test IDs whose file exists
in the repo, which drops names from nested pytester runs. If pytest can't find one of the IDs (exit 4, or 5 under xdist),
it reruns those files and still matches by ID. Both A and B install packages as of A's run date, so
a fix that needs a later release is rejected. Each rejection reason says what the log's tests did at
A (passed, skipped, not run), and `bench status --reasons` lists them. Each task runs on the Python its
CI job used (3.9 to 3.15, from the job name or the log). A recipe can give a slow suite its own time
limit (`test_timeout_s`) and give pairs from some CI jobs their own install steps (`install_by_job`,
e.g. marimo's optional-deps jobs); the frozen task keeps the env it was reproduced with. A run stops, without saving a result for the task in hand,
on sandbox trouble, a network or API error, or the spend cap, so rerunning resumes it; only a request
too large for one task is recorded as that task's failure.

### Optional features

Off by default; `--feature` switches one on, and the features are part of the run's name and saved settings.

- `worktree`: the agent edits a working copy with `edit_file` and can test it before submitting; the harness
  makes the diff. Edits still unsubmitted when a budget runs out are verified too.
- `honest`: adds "do not special-case tests" and a `decline_fix` tool, for failures that a source change
  shouldn't fix (an outdated test, a flaky test, an outside service).

- `review` (needs `honest`): a fresh reviewer (`cifix/agent/review.py`) reads the first green patch; an objection
  gives the agent one round to revise, decline or keep it. `--review-model` picks another model for it.
- `google` (needs `worktree`): a patch that breaks Google's Python style guide on a line it adds is sent back.

### From a bug report to a pull request

`cifix issue` has four stages (`cifix/agent/issue.py`), and each has to pass before the next one starts:

1. **Reproduce.** The agent may only add tests. The test has to fail twice on the unchanged code, and a reviewer who
   sees the report and the test, but not the agent's reasoning, has to agree that it tests the reported bug. The agent
   can also stop with evidence: works as documented, already fixed, not enough information, not this repo's bug.
2. **Fix.** The normal loop with all four features on. The new test is read-only from here.
3. **Confirm.** The new test passes, and nothing in the full suite fails that passed before.
4. **Describe.** Commit message and PR text. A checker compares every claim in them with the code; the test results
   are written by the harness, not by the model.

`cifix respond` (`cifix/agent/respond.py`) gives each comment one of five outcomes: changed, no change needed,
disagree (with reasons and a question), clarify, or ask you. After an edit it proves again, from the PR's base, that a
test fails without the fix and passes with it and that the suite is no worse. Limits that no comment can lift: old
tests, `conftest.py`, test configuration and CI stay as they are. Only comments by owners, members and collaborators
are answered. It stops if someone else pushed to the branch, and after `max_review_rounds` rounds (default 5).

`tests/fixtures/pricing` has a hidden version of its bug to try this on: `cifix issue fixture:pricing`, then
`cifix respond <change.json> --comments <file.json>` with comments from a file.

### Google's rules

`cifix/standards.py` checks added lines against the parts of Google's Python style guide that a program can decide:
its own checks, plus pylint with the settings Google publishes (`cifix/google_pylintrc`, unchanged). Each finding names
its section of the guide. Commit messages, PR size and replies are checked against Google's code review guide.
It is a subset: naming quality, comment quality and import order are left to the prompt and the reviewer.
Google's rules win over a project's own style. To leave sections out for one repo (`2.1` is what only pylint finds):

```toml
[style_waivers]
"owner/name" = ["2.2", "3.2"]  # or ["all"]
```

### Finding live failures

`cifix scan` only reads GitHub. It skips repos that block outside pull requests, by setting or by the
written policies in `cifix/live/policy.py` (read on 2026-12-24; check them again on the day).
`cifix/live/local.py` turns a finding into a task to reproduce and fix here. Nothing is posted: a pull
request to someone else's project is yours to review, describe and open.

### Live mode and writes

`open_fix_pr` and `rerun_workflow` refuse any repo not listed in `allowlist` in `cifix.toml`, and the
list is empty by default. A fix PR is a new `cifix/run-<id>` branch from the failing commit, opened
against the failing branch. cifix never merges, force-pushes or pushes to the default branch. It opens
at most one cifix PR per branch and `daily_pr_cap` PRs a day, and the guard checks every patch.
A bug-report PR (`open-pr --post`) comes from a new `cifix/issue-<number>` branch and asks to be merged into the
default branch; nothing is pushed there. The token must be able to push to the repo: there is no fork support, so
other people's projects are out of reach for now. Repos whose policy refuses such PRs are refused even if they are on the list.

Every paid call is recorded in `data/spend.db` and refused once the total reaches
`spend_cap_usd` (default $100). Defaults live in `cifix/config.py`; override them in a
`cifix.toml` next to this file (for example `model = "claude-opus-5-5"`).

## Layout

- `cifix/agent/` — loop, tools, verification, versioned prompts (`prompts/*_v1.md`)
- `cifix/sandbox/docker.py` — image per repo env; each test run is a fresh container with `--network none`, CPU/memory/pid limits
- `cifix/guard.py` — rejects patches that touch tests, CI/test config or add skip markers
- `cifix/logs.py` — trims a job log to the failing step, first error and traceback (~8k tokens)
- `cifix/sources/github.py` — GitHub REST via httpx
- `cifix/bench/` — mining (`mine.py`), freezing (`build.py`), running (`run.py`), SQLite store
- `cifix/live/scan.py`, `policy.py`, `local.py` — find failures on public default branches, each repo's rules for AI help, local tasks
- `cifix/live/github_app.py` — the safety-limited PR opener used by the MCP server and live mode
- `cifix/live/pull_request.py` — opens bug-report PRs, reads review comments, posts the drafted answers
- `cifix/agent/issue.py`, `respond.py`, `stage.py` — bug report to PR draft, answers to review comments, what they share
- `cifix/standards.py` — Google's rules for code, commit messages and replies
- `cifix/mcp_server.py` — the MCP server (official SDK)
- `tests/fixtures/` — three tiny repos, one known bug each (logic, import, attribute)

## Tests

```powershell
uv run pytest -q
```

The offline suite needs neither Docker nor an API key: a local stand-in runs the fixture
tests with the same pytest plugin the container uses, and a scripted model drives the loop.

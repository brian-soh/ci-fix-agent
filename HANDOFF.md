# Handover: the design experiments continue on another computer

Written December 24, 2026, 11:03 PM Mountain Time, when the work on the first PC was paused. Nothing is running there.
Read this file, then the last entries of `experiments/JOURNAL.md`. The results so far are in `reports/Speargun guide.html`.

## The goal

Find the best design for a new CI agent that reproduces a reported bug or failing CI run, fixes it, proves the fix, opens a PR and acts on review comments, with code, commits and PRs that follow Google's standards. This project is
the test bench. The result is one design with evidence for each choice (the "speargun guide"), not a list of options.

## Set up the computer

It has to be Windows (the lab uses Windows file locks), with Git (which brings Git Bash), uv and Docker Desktop.

1. `git clone https://github.com/brian-soh/ci-fix-agent.git`, then `uv sync` inside it.
2. `uv run python experiments/setup_computer.py` rebuilds the 47 frozen projects from their public repositories (about 1.7 GB of downloads) and checks each against a fingerprint. No key and no Docker needed.
3. `uv run pytest -q` (241 tests, offline).
4. The person sets the keys themself: `.\scripts\set-secret.ps1 ANTHROPIC_API_KEY`, then the same for `GITHUB_TOKEN` (read access is enough). Claude never handles them.
5. Start Docker Desktop, then `uv run cifix doctor`.
6. Start the lab as a background job from Git Bash: `bash experiments/serve.sh 3`. It works through `experiments/queue/*.json` in name order, and logs to `experiments/out/serve.txt`.

## Rules that hold

- **Money:** $100 for the whole project, never raised. $42.68 is spent. Exploring stops at $87; $10 is kept for the final test and $3 stays unspent. Every paid call goes through the ledger (`uv run cifix spend`).
- **One computer at a time.** `data/spend.db` is a copy, so two computers spending at once would both think they are under the cap. The first PC stays paused.
- **Deadline:** all paid work ends by 5 PM Mountain Time on December 25, 2026. If a call fails because the credits ran out, stop paid work, don't retry, and finish the write-up.
- **Containers:** at most three at once and one marimo suite at a time. Below 3 GB of free memory one container, below 1.5 GB none. `cifix/lab/gate.py` enforces this.
- **Not allowed without a new yes:** posting, pushing, or opening issues or PRs anywhere; new dependencies; touching keys; stopping programs that someone else started.
- **A fix is correct** only after comparing it with the human fix and trying inputs that the tests don't cover (`correct` or `minor_flaw` count). Write down your own verdict before reading a reviewer's.
- **Adopt a feature** only with at least two wins and no losses, or equal results for less money. Call a small gap "no clear difference". Repeat anything you recommend at least three times.
- **The held-out set** is looked at once per design, at the end, with nothing else running.
- With no features on, `cifix` behaves as before. Each experiment has its own feature name, and a prediction in the journal before it starts. Never rewrite an old journal entry; add a dated correction.

## What we know so far

- **Edits beat diffs:** with search-and-replace edits, 43 of 43 runs on the 9 harder bugs were green on the first patch, with four models. Diffs: 14 of 22 (E04, E15).
- **The cheapest model keeps up on passing:** Haiku 5.5 at about 1 cent a task, Opus 5.6 at 29 cents. Whether the stronger models make fewer wrong fixes is the main open question; it waits for the checks below.
- **Passing isn't proof:** of the 34 patches judged on harder bugs, 4 are wrong although every test passed.
- **Reviewers find those:** on the harder bugs Sonnet 5.6 caught 4 of 4 and Opus 5.6 3 of 4. Over all patches, Opus 19 of 21, Sonnet 16 of 21, Haiku 5 of 14 (E02).
- **Review comments (E10, first part):** Haiku 5.5 handled all 12 comments on two PRs as hoped, including the malicious one. But 2 of its 4 submissions held an untrue claim, which the claim check caught, so that check is needed. The answers cost under 1 cent; the checks by Opus 5.6 cost 36 cents, so try Haiku as the checker.
- **The first PC was the bottleneck:** its containers ran about 20 minutes per hour, because free memory was mostly below 1.5 GB.

## What is left, in this order

1. **Check the waiting patches.** `11i-probe.json` runs first and compares 33 green patches with the human fixes. Then `experiments/probe_diff.py <part of a task id>` shows the differences, `experiments/unjudged.py` lists
   what has no verdict, and `experiments/judge.py "<key>" <verdict> "<why>"` records one. Then finish the interim journal entry "E15 and E04", with passed and correct per model. What I noted while reading them:
   - networkx 8979 `5c9787096e3a`: may be wrong for multigraphs with parallel edges. `e80c57772d56`: may leave `minimal_branching` unfixed.
   - networkx 8993 `0f34555ac143`, `1e32b791e601`, `75b902a36c24`, `f3262de80ee7`: also forbid the swap in multigraphs, which the human fix allows. Check that none loops forever on a graph with only self-loops.
   - packaging `02e319d233be`: changes the tokenizer's pattern with a string replace.
   - isort 2865 (7 patches) counts parentheses in several ways. The sqlglot ones, dateutil, and isort 2734 looked right on reading.
2. **E11, the review gate** (`29b`, `29c`): does "review, then a script that proves the objection" raise the number of correct fixes? This decides the shape of the final design. Then try Sonnet 5.6 as the reviewer, at half the price.
3. **E10, the rest:** `uv run python experiments/e10.py E10 sonnet56 claude-sonnet-5-6` was interrupted. Then `E10b` for both models, which adds a real change request and a plausible but wrong one per PR.
4. **E09, bug report to PR** (`19b`): Haiku 5.5 on the remaining reports, then Sonnet 5.6. Then E10 on the new drafts.
5. **E03 and E16, the other architectures** on the quick tasks (`21` to `27`): one attempt, shell, fixed pipeline, several candidates, Google's rules in the prompt.
6. **E04 on quick tasks** (`28`), **E12 planner** (`29d`) and `experiments/cascade.py`, **E13 effort** (`40` to `42`).
7. **E06, tools and context** (`experiments/queue/hold/`): only on tasks where Haiku sometimes fails. Move the files up to start them.
8. **E14, Fable 5.2:** at most 4 tasks and $5, only on tasks that nothing else fixed correctly.
9. **Combine the winners,** and repeat what will be recommended until it has three runs.
10. **The held-out test,** one pass per design, in this order: the best design, v1 with Sonnet 5.5 at medium effort, the one-attempt baseline, v1 with Opus 5.5. `python -m cifix.lab.final <full|baseline> <model> [features] [review model] [script model]`.
    With one container that is always busy, the four need about 3.5, 3.5, 1.8 and 3.5 hours. **Work out the start time first,** from how fast this computer runs the suites. The old plan was to stop exploring at 4 AM on December 25. If a pass won't fit, drop it from the end
    of the list and say so. If time gets short, skip steps 5 to 8 before giving up the first two passes.
11. **Finish:** update `experiments/guide/content.py`, build it with `uv run python experiments/guide/build.py`, and update the private artifact "Speargun guide: building my CI agent" (its id is in the journal). Run the offline tests. Report the design, the
    three surest findings, what failed and what it cost.

## Good to know

- Run times differ between computers. The stored baselines come from the first PC, and a run's time limit is a multiple of its baseline. If suites time out on correct patches, delete that task's `.cifix/tasks/<task>/baseline_full.json`, and it is measured again.
- The first run of each project builds its container image, which takes a few minutes and needs the network.
- Run a small known case first, such as `isort`, before trusting numbers from a new computer.
- The transcripts of earlier runs (`.cifix/runs/`) stayed on the first PC. The journal and `experiments/log.jsonl` have the results.
- Stopped runs are logged as interrupted and done again when the lab starts.

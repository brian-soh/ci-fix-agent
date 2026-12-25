# CI-specific repair: benchmarks, research systems, shipped products and techniques worth testing

Researched 2026-12-24. Evidence labels used below:
- **[full]** = the whole page or paper was retrieved. I read the text directly for Eon, FlowAgent, ESEM 2026, FSE 2017 and PR Steward. For every other [full] item the figures come from a fetch tool's summary of the full text, so re-check them before quoting exactly.
- **[excerpt]** = search or fetch excerpts only. **[abstract]** = abstract only (paywalled or not opened).
- **[vendor]** = the company describing its own product; not independently checked. **[self-reported]** = a small project or blog scoring itself.
- **(computed)** = arithmetic I did on the source's figures.

Success rates below are **not comparable with each other**. Each uses a different denominator and check (all CI jobs re-run green, expert judgement, PR merged, suggestion applied, test stays green afterwards). The check is stated each time.

## 1. Benchmarks and datasets: what are the best reported success rates, on what setup, and how were fixes validated?

### Takeaway
On public CI-repair benchmarks with strict validation, published success is still low: about 17% on Long Code Arena (2024 models), 18.9% on CI-Repair-Bench (Python, GPT-5-mini) and 25–28% on average for the two better tools on CI-Bench (Java, manually checked). For failures like this agent's (failing tests and runtime errors), the closest public figures are 13.0% and 10.6%. I found no published result for a late-2026 frontier model on any of these three.

### Cited Findings

**CI-Repair-Bench (2026) — closest match to this project: Python only, GitHub Actions**
- 567 CI failures from 103 repositories, scored only by re-running the original workflows. Pass@1: GPT-5-mini 18.9%, DeepSeek-Coder 15.9%, DeepSeek-Chat 13.2%, GPT-4o-mini 7.9% [excerpt] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)
- A patch passes only if every job in the workflow succeeds. Runs used hosted GitHub Actions with simplified workflows. Flaky and unstable instances were removed. Every instance was re-run on both the failing commit and the ground-truth patch [full] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)
- GPT-5-mini success by failure type: formatting 43/121 (35.5%), linting 37/208 (17.8%), test failure 15/115 (13.0%), runtime error 9/85 (10.6%), syntax error 7/68 (10.3%) [excerpt] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)
- Same model, hard categories: dependency issues 10/148 (6.8%), package install 0/48, configuration 1/34, environment 1/32 (percentages computed) [excerpt] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)
- Labels overlap: 893 labels over 567 instances. Per-type rows must not be summed into shares of the dataset [excerpt] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)
- For GPT-5-mini, 455 patches applied but only 107 passed CI. The paper's stated reasons include logs that show only the first failing step, cross-file and dependency-driven errors, and later errors hidden by fail-fast [full] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)
- Cost with GPT-5-mini: about $0.52 per instance with agent-based log analysis, about $0.11 with BM25 retrieval (computed from $295.12 and $62.03 totals) [full] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)

**JetBrains Long Code Arena, "CI builds repair" (Python)**
- Original paper: 77 items. Pass@1: GPT-3.5 16.9%, GPT-4 15.6%, Llama-2-34B 9.1%, Mistral-7B 6.5%, Mixtral-8x7B 3.9% [excerpt] — [Long Code Arena paper](https://arxiv.org/html/2406.11612)
- 35 of the 77 are difficulty 1 [excerpt] — [Long Code Arena paper](https://arxiv.org/html/2406.11612). Difficulty 1 means the repair needs only code formatting [full] — [dataset card](https://huggingface.co/datasets/JetBrains-Research/lca-ci-builds-repair)
- Log length is very skewed: median 6.5K characters, mean 145K [excerpt] — [Long Code Arena paper](https://arxiv.org/html/2406.11612)
- The dataset card now lists 68 current rows plus 144 in an "old" subset. Evaluation pushes the repaired repo to GitHub and reads the workflow result. Fields include step logs, the failed-to-green diff and the changed files [full] — [dataset card](https://huggingface.co/datasets/JetBrains-Research/lca-ci-builds-repair)

**CI-Bench on BugSwarm (ICSE 2026, Java)**
- 100 Java build failures from 63 projects. Best correct-patch counts: SWE-Agent 35% (DeepSeek-V3), Agentless 28% (GPT-4o), AutoCodeRover 13%. Averages after manual comparison with developer fixes: 28.3%, 25.3%, 11.3% [excerpt] — [CI-Bench](http://cdn.zhuhaonan.com/files/icse-26-cibench.pdf)
- The excerpts also give peaks of 32%, 36% and 13% for Agentless, SWE-Agent and AutoCodeRover. These look like plausible-patch rates, as opposed to correct ones, but I did not confirm that [excerpt] — [CI-Bench](http://cdn.zhuhaonan.com/files/icse-26-cibench.pdf)
- Main failure causes: Agentless mis-localised the bug; SWE-Agent hit its cost limit before producing a patch [excerpt] — [CI-Bench](http://cdn.zhuhaonan.com/files/icse-26-cibench.pdf)
- BugSwarm holds more than 3,500 reproducible CI failures with environments and logs [excerpt] — [CI-Bench](http://cdn.zhuhaonan.com/files/icse-26-cibench.pdf)

**GitBug-Java (Java)**
- 199 bugs from 2023 commits in 55 repositories, kept in fully reproducible environments [abstract] — [GitBug-Java](https://dl.acm.org/doi/10.1145/3643991.3644884)
- RepairAgent on 100 of them: 19 plausible (tests pass) but only 13 correct. By bug shape: single-line 9/19 correct, multi-line 4/64, multi-file 0/17 [excerpt] — [RepairAgent](https://arxiv.org/html/2403.17134)

**Other CI/build benchmarks**
- PhantomRun (MSR 2026): repairs up to 45% of CI compilation failures in four embedded C projects (4,248 reproduced failures). Same-project human-fix examples beat other-project examples, e.g. CodeLlama 45% vs 41% on Zephyr. "Pass" means compiles, not behaves correctly [excerpt] — [PhantomRun](https://dl.acm.org/doi/10.1145/3793302.3793346)
- GHA-Repair (ICSME 2026): fixes workflow "smells", not failing runs. 80.7% smell-removal recall but only 41.3% of patches verified in scope (Qwen2.5-Coder-14B) [abstract] — [GHA-Repair](https://store.computer.org/csdl/proceedings-article/icsme/2026/325500a109/2l76O2X178c)
- LogChunks: 797 Travis CI logs from 80 repositories in 29 languages, each with a hand-labelled chunk saying why the build failed; validated with the developers [abstract] — [LogChunks](https://dl.acm.org/doi/10.1145/3379597.3387485)

**Do not cite as evidence**
- "LLM-Driven CI Failure Diagnosis and Automated Repair" looks like Long Code Arena work, but all its numbers come from a locally generated stand-in dataset (classification Macro-F1 = 1.000; logs average 413 characters) [excerpt] — [JTIE paper](https://jtie.stekom.ac.id/index.php/jtie/article/view/484)

### Inferences
- Headline CI-repair rates are lifted by formatting and lint fixes. An agent scoped to pytest failures should compare itself with the test-failure and runtime-error rows, not with 18.9%.
- The published scores mostly use small or older models, so they probably understate what a current frontier model would do. Use them to compare methods, not as a forecast.
- "Plausible" versus "correct" differs materially (19 vs 13 for RepairAgent). Rerunning the failing test plus the full suite measures plausibility only, so some independent correctness check is still needed before a public PR.
- CI-Repair-Bench and Long Code Arena are both Python and GitHub Actions, so they are candidate external task sources. Expect to discard many tasks for dependency drift.

### Gaps
- No 2025–2026 agent score on Long Code Arena CI repair surfaced. Unchecked lead: JetBrains publishes raw results in [lca-results](https://huggingface.co/datasets/JetBrains-Research/lca-results), whose `ci_builds_repair` subset has 18 rows, more than the 7 models in the paper. OpenHands also ships an evaluation script for it, with no published result found.
- CI-Repair-Bench gives no breakdown of which file types the true fixes touch.
- I did not reach the GitBug-Actions tool paper.

## 2. Research and in-house systems: which techniques gave measured gains?

### Takeaway
The clearest measured gain is letting the agent run tests inside its loop (Meta: 28.5% to 43.9% solved on the first try). Large deployments also filter hard before trying, check determinism first, and re-check results without trusting the model. Reported merge or landing rates in the two papers that give them are 25.5% (Meta) and 66.4% (Eon).

### Cited Findings

**Meta Engineering Agent (2025)**
- Offline ablation, 123 real test failures, first-try solve rate (best of 5 in brackets) [full]:

| Setup | First try | Within 5 |
|---|---|---|
| ReAct agent only | 28.5% | 46.3% |
| + static analysis | 34.1% | 49.0% |
| + test execution | 43.9% | 61.0% |
| + both | 42.3% | 58.5% |

  — [Meta](https://arxiv.org/html/2507.18755v1)
- Patch format, 210 tasks, Llama-405B (high-level / detailed instructions): search-replace 42% / 53%, unified diff 26% / 30%, line diff 20% / 26% [full; source table header was garbled, assignment follows the paper's text] — [Meta](https://arxiv.org/html/2507.18755v1)
- LLM-as-judge on 244 patches (57 acceptable, 187 not): the judge appears to have caught only 72 of 187 bad patches (38.5%) and wrongly rejected 11 of 57 good ones (19.3%). **This is my reconstruction** from the reported 72 true negatives and 11 false negatives; the retrieved summary was inconsistent (it gave the same precision as both .286 and .86), so check the paper's table before quoting [full] — [Meta](https://arxiv.org/html/2507.18755v1)
- Production, Feb–Apr 2025: 1,589 fixes published, 1,285 reviewed, 405 landed = 25.5% of published, 31.5% of reviewed [full] — [Meta](https://arxiv.org/html/2507.18755v1)
- In 100 sampled engineer comments, the largest theme (47) was "test already fixed or flaky". Production then added a test run **before** the loop to confirm the failure is reliable [full] — [Meta](https://arxiv.org/html/2507.18755v1)
- The benchmark kept only failures whose human fix changed source files, not test, build or config files [full] — [Meta](https://arxiv.org/html/2507.18755v1)

**Google FlowAgent (deployed October 2025, paper 2026)**
- Expert review: 131 of 195 suggested fixes correct (67.18%) [full] — [FlowAgent](https://arxiv.org/pdf/2610.07289)
- Production funnel [full] — [FlowAgent](https://arxiv.org/pdf/2610.07289):
  - 2,567,829 changes with failing tests; 1,785,955 skipped by pre-filters (69.6%, computed)
  - 781,874 attempted; 421,818 produced a passing fix (53.95%)
  - 126,310 of those dropped because the developer had already moved on
  - 295,508 posted; 65,069 previewed (22.0%); 28,554 applied (43.9% of previewed, 9.7% of posted, computed)
- Pre-filters: build failure (not test), test already failing in the repository, known flaky, bot-authored change, stale change, unsupported file types, more than 100 files, more than 1,000 lines [full] — [FlowAgent](https://arxiv.org/pdf/2610.07289)
- Starting context: test logs, change description, file list and diff. Caps: 100 tool calls and 30 minutes. Average use: 21.37 tool calls and 424,149 tokens [full] — [FlowAgent](https://arxiv.org/pdf/2610.07289)
- A final deterministic check confirms tests were actually run and passed, because the model can claim success falsely [full] — [FlowAgent](https://arxiv.org/pdf/2610.07289)
- Passing-but-wrong fixes seen in production: adding `@Ignore`, swallowing an assertion in try/catch, asserting "> 2" instead of "== 3", reverting the developer's change. The authors list an extra verification step as future work [full] — [FlowAgent](https://arxiv.org/pdf/2610.07289)

**Eon production system (Dec 2026; TypeScript end-to-end tests, GitHub Actions)**
- 441 distinct failures attempted; 280 PRs opened, 186 merged (66.4%); 220 failures addressed. Of 172 fixes with enough later runs to judge, 154 held (89.5%, 95% CI 84.1–93.3%) [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- Cost, two different denominators [full] — [Eon](https://arxiv.org/html/2612.14604v1):
  - per unit of work: diagnosis $3.30 per run; repair $7.06 per attempt and $20.96 per merged PR
  - per confirmed fix: diagnosis $37.39 plus repair $25.32 = $62.70
- Each cause class needs named evidence. "Flaky" needs a pass and a fail on the same commit plus a named source of nondeterminism. "Product regression" needs failure on every run and a first appearance with a commit touching the code involved [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- The agent drafts up to three ranked causes, looks for a fact the top cause does not explain, and re-investigates at most twice if confidence is under 0.90. Under 0.60 it returns "unknown"; under 0.70 no fix is attempted [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- The coding agent must check the diagnosis before editing. It contradicted the diagnosis on 41 of 441 failures (9.3%) and opened a PR for a different cause in 31 of them [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- Higher diagnosis confidence went with fixes that held: 84.2% at 0.70–0.79, 89.1% at 0.80–0.89, 9 of 9 at 0.90+ [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- Explicit bans: skipping the test, marking it unfinished, retry-until-pass loops, catching and ignoring the error. Across 186 merged PRs only one added a skip, and engineers reverted one [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- Of 9 rejected PRs with a stated reason, 5 concerned time limits, 4 of them raising a timeout without fixing the slow step [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- Limits: one company, authors run the system, no run without the diagnosis step, no threshold sensitivity test [full] — [Eon](https://arxiv.org/html/2612.14604v1)

**ByteDance LogSage (ASE 2025)**
- 1.07M CI/CD failures processed. Diagnosis accuracy above 85% and end-to-end accuracy above 80% on 150 manually checked cases a week for 10 weeks [full] — [LogSage](https://arxiv.org/html/2506.03691v2)
- Automatic fixes are limited to four tools (lint fix, image fix, clear cache, request resources). These covered 22.4% of failures on average; where one applied, the re-run passed 47.4% of the time [full] — [LogSage](https://arxiv.org/html/2506.03691v2)

**Other in-house reports**
- Google ML build repair (2024): about 34% of users who hit a build break in a month applied a suggested fix, and code-change throughput rose about 2% in a controlled experiment [excerpt] — [Google Research](https://research.google/blog/safely-repairing-broken-builds-with-ml)
- Red Hat Pipeline Failure Analyzer (since June 2026): 110 failures diagnosed, 78 auto-fix merge requests merged, "68% resolution rate" with no stated denominator. AI is used in one of five stages; the rest is deterministic code [full, self-reported] — [Red Hat](https://developers.redhat.com/articles/2026/09/29/how-we-cut-ci-failure-triage-from-hours-to-minutes-using-ai)

**Dependency-breakage repair**
- PyDFix (Python, ISSTA 2021): 1,921 of 2,702 old builds (71.1%) could not be reproduced because of dependency errors. It fully fixed 44.7% of those and partly fixed 32.9% [excerpt] — [PyDFix](https://par.nsf.gov/servlets/purl/10284919)
- DepRepair (2026; 95 cases, only 9 Python): pasting the raw changelog **lowered** pass rates by 7–23 points; a distilled old-API → new-API rule list raised them (GPT-5.5 direct 82.1% → 89.5%). Pass = the breakage-related tests pass [full] — [DepRepair](https://arxiv.org/html/2607.17957v1)
- BBCFixer (2026): choosing upstream evidence by execution raised average pass rate by up to 17% and cut agent steps per success by up to 27% versus an agent with no upgrade evidence [abstract] — [BBCFixer](https://arxiv.org/html/2610.09267v1)
- "Update from Hell" (2026): the best agent and model pairing fixed 49.3% of 203 dependency upgrades (Python: 6 of 10) [excerpt] — [Update from Hell](https://arxiv.org/html/2608.30300)
- Byam (Java): o3-mini fully fixed 27% of 103 broken builds with error line, API differences and step-by-step instructions in the prompt [excerpt] — [Byam](https://link.springer.com/article/10.1007/s10664-026-10835-1)

**Flaky-test repair**
- FlakyGuard (Uber): 1,115 attempted, 798 reproduced (71.6%), 380 fixed (47.6% of reproduced), 197 accepted (51.8% of fixes, or 17.7% of attempts, computed). It selects context by exploring the code graph and beat baselines by at least 22% [excerpt] — [FlakyGuard](https://arxiv.org/html/2511.14002v1)
- FlakyFix: predicts one of 13 fix categories, then gives that label to the model; estimates 51–83% of repairs pass. It covers only flakiness whose cause is in the test code [abstract] — [FlakyFix](https://arxiv.org/abs/2307.00012)
- FlakyDoctor: 57% of order-dependent and 59% of implementation-dependent flaky tests repaired (873 tests, 243 projects); its non-LLM parts gave 12–31% of performance [abstract] — [FlakyDoctor](https://dl.acm.org/doi/10.1145/3650212.3680369)
- Python, 155 order-dependent flaky tests: Gemini CLI 54.2%, Claude Code 51.6% repaired. 67% of successes came on the first attempt, with steep decline after [excerpt] — [TUM study](https://mediatum.ub.tum.de/doc/1847500/uz70xgu4kwj76cdbnka2ornhw.pdf)
- Kong: 12 of its 15 flakiest tests fixed, 100–200k tokens and 4–5 hours each, mostly spent in repeated CI verification [excerpt, self-reported] — [Kong](https://konghq.com/blog/engineering/how-we-used-agentic-ai-to-fix-kong-gateways-flakiest-tests)

### Inferences
Ranked shortlist for this agent, by strength of evidence and fit. None has been measured on this project.

1. **Test execution inside the repair loop, not only as a final gate.** Strongest ablation available (+15.4 points first try). Adding static analysis on top did not help further at Meta, so test it separately or skip it.
2. **Reproduce the failure before spending repair tokens.** Meta added this in production, and FlakyGuard could not reproduce 28.4% of its cases.
3. **Deterministic anti-gaming check on the diff.** Reject added skips or xfails, swallowed exceptions, removed or loosened assertions, raised timeouts and retry loops. Google saw several of these in fixes that passed tests.
4. **Independent samples with verification.** Meta's rate rose from 43.9% to 61.0% within five tries. The Python flaky-test study suggests repeated iteration in one session has falling returns, so compare fresh samples with longer loops.
5. **Evidence required per cause category, plus an "unknown" outcome.** The current six categories have no external-service, infrastructure or outdated-test class.
6. **Make the fixer check the diagnosis before editing.** Eon's coder disagreed 9.3% of the time.
7. **Search-replace edits instead of unified diffs.** Large gap at Meta, but on Llama models; it may be smaller now.
8. **For dependency breaks, give a distilled API-change list, not a raw changelog.**
9. **Do not rely on an LLM judge as the only correctness gate.** Meta's seems to have missed about 61% of bad patches (reconstructed figure, see above).

### Gaps
- No ablation isolates "diff since last green commit" as context, although FlowAgent and Eon both use change information.
- Eon did not measure repair without a diagnosis, so the value of a separate diagnosis step is unproven.
- No measured CI-repair system for Uber beyond flaky tests surfaced.

## 3. Shipped products: how do they work, what guardrails do they use, what do they publish?

### Takeaway
Products converge on one shape: trigger on a failed check, read the failing log and the PR diff, push a commit to the PR branch or open a stacked PR, let real CI decide, and leave merging to a human. Only some document verifying a fix before proposing it, and published results are thin vendor figures without independent checks.

### Cited Findings

| Product | Trigger and context | Checked before proposing? | Output | Documented guardrails |
|---|---|---|---|---|
| GitHub Copilot "Fix with Copilot" [full, vendor] | Button on a failed run's log page | Not described | Pushes to your branch, tags you to review | Human review — [changelog](https://blog.github.com/changelog/2026-05-18-one-click-fixes-for-failing-actions-with-copilot-cloud-agent/) |
| GitHub Agent Merge [full, vendor] | Watches opted-in PRs, starts on a failed workflow | Not described | Work done in a cloud environment | No fork or stacked PRs; does not replace review — [docs](https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/watch-and-fix-pull-requests) |
| Claude Code PR Steward [full, vendor] | Watches PRs; acts on failing checks | Not described | Commits plus a comment saying how to undo | Fixes only failures in code the PR touches; re-runs a job once if it failed before any test ran or passed earlier on the same commit — [docs](https://code.claude.com/docs/en/pr-steward-pull-requests) |
| Nx Self-Healing CI [full, vendor] | Failed task; logs plus project graph | Yes: re-runs the failed task (a human may approve before it finishes) | PR comment or editor; auto-commit optional | Auto-apply only if task matches patterns AND confidence is high AND fix is verified; "never fix" patterns; protected branches — [docs](https://nx.dev/docs/features/ci-features/self-healing-ci), [launch post](https://nx.dev/blog/nx-self-healing-ci) |
| Gitar [full, vendor] | Failed check on latest commit; logs | Conflicting: docs describe no separate step, [homepage](http://gitar.ai/) says it "commits only on green" | Comment; commits if auto-apply is on | Fixes only failures confirmed as PR-caused; unrelated ones trigger retries; recovery stops after 3 consecutive bot commits; duplicate failures merged — [docs](https://docs.gitar.ai/features/ci-failure-analysis) |
| CodeRabbit fix-ci [full, vendor] | PR comment command, or automation; logs plus CI config | No; real CI is "the source of truth" | Stacked PR by default, or commit | CI config, lock files and dependency manifests are excluded and listed for a human — [docs](https://docs.coderabbit.ai/finishing-touches/fix-ci), [automation](https://docs.coderabbit.ai/triage/guides/repair-failing-pull-requests) |
| Cursor CI autofix template [full, vendor] | Failed CI webhook; logs | Page says it reproduces the failure; the prompt does not require it | Prompt opens a new PR (page says it commits to the branch) | De-duplication lock (30 min); may skip a flaky test; do nothing if unsure — [template](https://cursor.com/workflows/autonomous-agents/ci-autofix) |
| Devin CI fix recipe [full, vendor] | Failed workflow on a PR; job names and run link | Not explicit | Pushes to PR branch, comments cause | Runs only for test, lint and typecheck jobs; tags prevent duplicates — [docs](https://docs.devin.ai/use-cases/gallery/api-github-actions-ci-fix.md) |
| CircleCI Chunk [excerpt, vendor] | Schedule (flaky tests) or button on a failed build; logs and test history | Yes: repeated runs in isolation | New PR | PR only after validation — [docs](https://circleci.com/docs/guides/test/fix-flaky-tests) |
| Dagger agent [excerpt, vendor] | Failure on a PR; failure output | Yes: loops until tests or lint pass | One-click code suggestions on the PR | Small tool set (read, list, write, run tests, run lint) — [blog](https://dagger.io/blog/automate-your-ci-fixes-self-healing-pipelines-with-ai-agents) |
| Semaphore self-healing [excerpt, vendor] | Failed pipeline; job logs | Yes: PR opened only if the fix branch's CI passes | Separate branch, then PR | Full pipeline as gate — [docs](http://docs.semaphore.io/using-semaphore/ai/self-healing-ci) |
| Trunk [excerpt, vendor] | GitHub Actions run URL | Left to the user's agent | Structured failures for a coding agent | Leaves out tests Trunk has quarantined — [docs](https://docs.trunk.io/flaky-tests/recipes/autofix-ci-failures) |
| Datadog Bits Code [excerpt, vendor] | Detected flaky test; history and traces | Yes: repeated runs | Draft PR labelled "Attempt to Fix" | Only categories where a code fix is likely — [blog](https://www.datadoghq.com/blog/bits-ai-test-optimization) |
| JetBrains Air [excerpt, vendor] | Failed workflow; logs and code | Not described | PR, or a report instead | Reports rather than fixes when the fix would disable a test, loosen an assertion or hide an error — [docs](https://www.jetbrains.com/help/air/fix-failed-ci-automatically.html) |

**More on GitHub Copilot**
- The Copilot CLI command `/pr fix ci` finds failing jobs, reads logs, pushes fixes and repeats until checks pass or it judges no further progress is possible. It says so when a failure is unrelated to the branch [excerpt, vendor] — [docs](http://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-cli/use-copilot-cli/manage-pull-requests)
- By default Copilot is treated like an outside contributor: Actions workflows on its changes wait for a human to approve them. Since March 2026 this can be switched off [excerpt, vendor] — [changelog](https://github.blog/changelog/2026-03-13-optionally-skip-approval-for-copilot-coding-agent-actions-workflows/)

**Published results (all vendor-reported)**
- CircleCI: Chunk opened PRs for 90% of the flaky tests it analysed in private beta. This counts PRs opened, not fixes shown correct [excerpt, vendor] — [CircleCI](https://circleci.com/blog/introducing-chunk)
- Mendral: 68.3% of 628 decided fix PRs merged over 60 days. The company says merge rate is a weak accuracy signal: one customer merged 1 of 14 high-confidence PRs, yet the three rejected ones its author checked had correct diagnoses [full, vendor] — [Mendral](https://mendral.com/blog/how-we-know-if-our-agent-is-right)
- Mendral's confidence score was poorly calibrated: at 90, 41% of findings were resolved and 42% dismissed; at 70, 52% and 21% [full, vendor] — [Mendral](https://mendral.com/blog/how-we-know-if-our-agent-is-right)
- Wayfair (Google Cloud case study): recovery time down 58%, from 26 to 11 minutes [excerpt, vendor] — [Google Cloud](https://cloud.google.com/customers/wayfair-developer)
- Gitar's homepage shows "Fix rate 84%", but it sits in a product mock-up. Do not cite it as a result [excerpt, vendor] — [Gitar](http://gitar.ai/)

**A reusable "safe to fix alone" rule**
- Datadog's public agent repository allows an autonomous CI fix only if the cause is clear (PR caused it, intended behaviour independently established, one reasonable correction), small, contained, checkable (without suppressing the failing signal) and clean (only expected changes) [excerpt] — [datadog-agent skill](https://github.com/DataDog/datadog-agent/blob/main/.agents/skills/handle-pr-ci-failure/SKILL.md)

**What happens to agent PRs on public repositories (context for the PR stage)**
- In a study of failed agent PRs, the main patterns were no human review (228), duplicate of existing work (142) and CI/test failure (99, 17%) [excerpt] — [MSR 2026](https://dl.acm.org/doi/full/10.1145/3793302.3793579)
- In unmerged fix-related agent PRs, 18.1% were closed for failing tests and 15.3% for incorrect or incomplete fixes [excerpt] — [MSR 2026](https://dl.acm.org/doi/10.1145/3793302.3793611)

### Inferences
- Verifying in a sandbox before proposing, as this agent already does, puts it in the stricter group (Nx, CircleCI, Dagger, Semaphore, Datadog).
- Most products act inside the user's own PR. An unsolicited PR to a public repository lacks that context, so staleness and duplicate checks matter more: confirm the failure still exists on the current default branch and that no open PR or issue already covers it.
- Confidence evidence conflicts. At Eon, higher confidence went with better outcomes; at Mendral, 90 was no better than 70. Calibrate any threshold on this project's own tasks.
- Borrow directly: cap on consecutive attempts, one attempt per failure fingerprint, dependency and CI-config edits reported rather than applied, and "report instead of fix" when the only passing patch weakens a test.

### Gaps
- Sweep: nothing current about CI fixing surfaced. The generic Claude Code GitHub Action was not reviewed separately from PR Steward.
- No product publishes a correctness rate with a stated method. "Not described" means the page I read does not say, not that the check is absent.

## 4. CI log handling: how much log, which error, which reduction method?

### Takeaway
Reduced logs beat raw logs when the model gets one look: pattern-matched lines with context, falling back to the tail, scored 0.670 versus 0.353 for the full log. If the agent can re-query the log itself, the choice of reducer barely changes quality, though it still changes cost.

### Cited Findings
- LogDx-CI (2026): 35 real GitHub Actions failures, 11 reducers, 3 model families. Ground truth was AI-drafted and author-verified, and the corpus is small, so treat rankings as indicative. Single-shot diagnosis scores [excerpt] — [LogDx-CI](https://logdx-bench.github.io/):

| Method | Score | Tokens per case |
|---|---|---|
| grep if ≤120k tokens, else RTK error extract or last 200 lines | 0.670 | 19,844 |
| grep if ≤120k tokens, else last 200 lines | 0.666 | 19,753 |
| LLM summary (gpt-5-mini) | 0.664 | 537,638 |
| grep (failure patterns with "3/8" lines of context) | 0.639 | 88,355 |
| last 200 lines | 0.614 | 6,108 |
| full log | 0.353 | 275,248 |

- With a tool-using agent that can query the raw log, the best-to-worst spread shrank from 0.42 to 0.059, about 7 times. Weak starting context still cost 2–4 times more tool calls [excerpt] — [LogDx-CI paper](https://arxiv.org/html/2605.28876)
- CI-Repair-Bench tested log strategy on actual repair: agent-based log analysis versus BM25 retrieval gave 18.9% vs 10.6% (GPT-5-mini) and 15.9% vs 9.9% (DeepSeek-Coder). Weak log diagnosis also hurt fault localisation: Top-1 45.3% vs 19.4% [excerpt] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)
- Dependency build repair (SANER 2026): parsed error log up to 83% fixed, full log up to 77%. Preliminary evaluation [abstract] — [SANER 2026](https://store.computer.org/csdl/proceedings-article/saner/2026/858200a158/2hNeR10Tbqw)
- LogSage's pipeline: learn line templates from the last 3 **successful** runs and treat lines not seen there as candidates; add keyword matches; keep 4 lines before and 6 after; rank blocks; cap at 22,000 tokens. On 250 GitHub failures it located the key lines with F1 about 0.99 versus at most 0.60 for LLM baselines. It has no ablation, so the gain from comparing with green logs is not isolated [full] — [LogSage](https://arxiv.org/html/2506.03691v2)
- LogSieve (MSR 2026): 42% fewer lines and 40% fewer tokens with "minimal semantic loss", on 20 Android projects [excerpt] — [LogSieve](https://dl.acm.org/doi/full/10.1145/3793302.3793380)
- Red Hat's rules: strip ANSI codes and section markers, collapse progress bars, match 22 error patterns, keep 50 lines before and 20 after, merge windows. If the only match is a generic "exit code 1", keep the last 200 lines. Claims 95–98% reduction [full, self-reported] — [Red Hat](https://developers.redhat.com/articles/2026/09/29/how-we-cut-ci-failure-triage-from-hours-to-minutes-using-ai)
- The tail alone can miss everything: on 4 OpenStack logs that end in cleanup steps, the last 200 lines held 0 of 13 needed facts; on 5 GitHub logs, 15 of 19 [excerpt, vendor, 9 logs] — [Amazap](https://amazap.com/blog/log-squeezer-benchmark)
- Mendral found its agent blaming import warnings that appeared equally in passing and failing jobs. Its fix: discount evidence that is just as frequent in passing jobs [full, vendor] — [Mendral](https://mendral.com/blog/how-we-know-if-our-agent-is-right)
- Counter-evidence on needing logs at all: across 80 runs on 20 red Go PRs, agents fixed every PR at all four levels of CI feedback, including just "CI failed". More feedback mainly saved time, especially for checks the agent could not run locally. Every arm hit 100%, so this set was too easy to separate them [excerpt, self-reported] — [Lamplit Labs](https://blogs.lamplitlabs.com/posts/ai-sdlc-ci-feedback-fix-agent-measured)

### Inferences
- The current trimmed log (failing step, first error, traceback) is in the right family. The most promising additions are cheap: (a) give the agent a tool to search the full raw log, (b) fall back to the tail when only a generic exit-code line matches, (c) drop lines that also appear in the last green run's log.
- Expect gains mainly on long or multi-failure logs. If the agent can already rerun tests in the sandbox, the traceback is regenerated locally and log trimming should matter less for quality.
- "First error only" has a known blind spot: CI-Repair-Bench lists later errors hidden by fail-fast as a cause of failed patches.

### Gaps
- I found **no controlled comparison of first error versus last error**. Tail-versus-grep results are the nearest proxy.
- LogDx-CI scores diagnosis, not repair. Only CI-Repair-Bench links log strategy to repair success, and it compares two whole strategies, not log sizes.

## 5. Separating real failures from flaky, infrastructure or dependency-drift failures

### Takeaway
Rerunning the same commit is the most dependable signal, and several products use a version of it. Log classifiers reach roughly 70–88% F1 inside one organisation, but classifiers can mislabel many real bugs as flaky, so "flaky" should need evidence, not a guess.

### Cited Findings

**How common**
- Across 1,960 Java projects on GitHub Actions, 3.2% of builds were rerun. After exclusions, 67.73% of rerun builds were flaky, touching about 51% of projects [full] — [Flaky builds in GitHub Actions](https://arxiv.org/html/2602.02307)
- Causes of those flaky failures: flaky tests 64.99%, network 15.8%, dependency resolution 6.32%, external environment inconsistency 4.7% [full] — [Flaky builds in GitHub Actions](https://arxiv.org/html/2602.02307)
- An older Java study re-executed failing Travis builds: 12.8% (120 of 935) failed non-deterministically [full] — [Labuschagne et al., FSE 2017](https://www.cs.ubc.ca/~rtholmes/papers/fse_2017_labuschange.pdf)
- At Eon, infrastructure problems were 37.1% and test bugs 32.1% of 1,772 diagnoses [full] — [Eon](https://arxiv.org/html/2612.14604v1)

**Methods and accuracy**
- Failure-symptom matching at SAP HANA: at least 96% precision on recurring flaky failures, using about 58% less machine time than reruns [abstract] — [ICSME 2024](https://www.computer.org/csdl/proceedings-article/icsme/2024/956800a741/22NQFcf26dy)
- Few-shot log classifier for intermittent job failures: 70–88% F1 with 12 labelled examples, versus 34–52% for the earlier method in 4 projects [abstract] — [ICSME 2025](https://www.computer.org/csdl/proceedings-article/icsme/2025/958700a632/2bgfVwagU9i)
- FlaXifyer: 84.3% macro F1 at naming the category of an intermittent failure from its log, 12 examples per category, 2,458 failures at TELUS [abstract] — [FSE 2026](https://dl.acm.org/doi/10.1145/3803437.3805224)
- Failure-message de-duplication is project-dependent: 100% specificity on some projects, useless on others (230,439 failures, 22 Java projects) [abstract] — [ICST 2024](https://www.computer.org/csdl/proceedings-article/icst/2024/081800a257/1ZKz2t3hxXG)

**Why guessing is risky**
- In Chromium's CI, flakiness predictors with about 99% precision and recall still labelled 76.2% of fault-revealing failures as flaky. Training on failures cut this to 20.3% [excerpt] — [ASE 2024](https://guillaumehaben.github.io/papers/ASE_2024_The_Importance_of_Accounting_for_Execution_Failures_when_Predicting_Test_Flakiness.pdf)
- On a realistic dataset, a leading flaky-test classifier fell from 81.82% to 56.62% F1, and the best zero-shot LLM reached 14.86% [excerpt] — [FlakyLens, OOPSLA 2025](https://dl.acm.org/doi/10.1145/3763098)
- For 86 end-to-end tests that passed and failed on the same commit, test code plus CI log explained only 42%; the other 58% needed execution evidence. The authors recommend classifying the observed **failure**, not the test [full] — [How far are we from detecting flaky tests?](https://arxiv.org/html/2607.09345)
- Rerun labels are imperfect too: a test failing 1% of the time can pass hundreds of reruns [full] — [same paper](https://arxiv.org/html/2607.09345)

**Confirming that a flaky fix worked**
- Eon's rule: estimate the prior failure rate p, then require n = ⌈ln 0.05 / ln(1 − p)⌉ passes, at least 3. That is 5 passes at p = 0.50, 29 at 0.10 and 59 at 0.05. After confirmation, 9 of 224 fixes (4.0%) later recurred [full] — [Eon](https://arxiv.org/html/2612.14604v1)

**Dependency drift**
- 71.1% of 2,702 historical Python builds could not be reproduced because of dependency errors [excerpt] — [PyDFix](https://par.nsf.gov/servlets/purl/10284919)

### Inferences
A cheap ordered gate, assembled from the methods above and not itself validated anywhere:
1. Rerun the failing test on the failing commit several times. Mixed results mean flaky; stop or switch to the flaky path.
2. Run the same test on the last green commit in the **same** freshly built environment. If it now fails there too, the cause is probably the environment or dependency drift, not the diff.
3. Check for failure before any test ran, or known network, quota or runner messages. Report, do not patch.
4. Check whether the test already fails on the current default branch, or is already fixed there.
5. Only then allow "logic bug" or "type error" and start a source repair.

- Step 2 fits this project well, since the last green commit is already known, but I found no paper measuring it as a classifier.
- A no-network sandbox hides network-dependent flakiness: a network failure there may look deterministic.

### Gaps
- No Python-specific accuracy figure for flaky-versus-real CI failure classification surfaced; most data is Java or company-internal.
- I found no measured accuracy for detecting dependency drift specifically.

## 6. How often are CI failures fixed in source versus tests, dependencies or CI config?

### Takeaway
A source-only agent can plausibly address somewhat over half of deterministic test failures: 58.7% were fixed by source changes alone, 19.3% by tests alone and 22.0% by both in the best available study. That study is Java and dates from 2017; I found no equivalent Python breakdown.

### Cited Findings

**Test failures**
- Labuschagne et al. (Java, Travis CI), non-flaky failing builds: 58.7% fixed by source changes alone, 19.3% by tests alone, 22.0% by both. The authors attribute 74.1% to real code defects and 25.9% to outdated or wrong tests [full] — [FSE 2017](https://www.cs.ubc.ca/~rtholmes/papers/fse_2017_labuschange.pdf)
- 64% of failed builds had more than one failing test, usually with the same root cause [full] — [FSE 2017](https://www.cs.ubc.ca/~rtholmes/papers/fse_2017_labuschange.pdf)
- "Test Alert Snooze" (ESEM 2026; 27 Python and Java projects on GitHub Actions), for tests failing in two or more consecutive revisions: 70.0% of resolutions touched a single file category, with product and test files equally common. 32.4% of resolving commits were typed "test" and 11.8% "fix". Only 34 resolved cases in 4 projects, and no Python split [full] — [ESEM 2026](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESEM.2026.24)
- Eon's 186 merged agent PRs: 100 test code only (53.8%), 76 product code (40.9%), 10 infrastructure or config only (5.4%) (percentages computed). This population is mostly **intermittent end-to-end** failures, so it overstates test fixes relative to ordinary regressions [full] — [Eon](https://arxiv.org/html/2612.14604v1)
- Test-only fixes held more often than product-code fixes at Eon: 93.0% vs 84.4% [full] — [Eon](https://arxiv.org/html/2612.14604v1)

**All CI failures**
- 375 failed GitHub Actions runs: test failures 32.0%, compilation-stage problems 40.3% (source errors 14.4% and dependency conflicts 12% of all runs), quality checks 11.7%, workflow-specific causes 16.0% (group shares computed from the paper's table) [excerpt] — [Why Do GitHub Actions Workflows Fail?](https://dl.acm.org/doi/full/10.1145/3749371)
- 1,187 Travis CI fixes: 10.8% changed only build scripts and 25.6% changed both build scripts and source [excerpt] — [Hassan, ASE 2019](https://foyzulhassan.github.io/files/DoctoralSymp_ASE.pdf)
- For **build** issues, 67.96% are fixed by changing build-script code for plugins and dependencies [abstract] — [FSE 2020](https://dl.acm.org/doi/10.1145/3368089.3409760)
- Python, CI-Repair-Bench labels (overlapping, share of 567 instances, computed): linting 36.7%, dependency 26.1%, formatting 21.3%, test failure 20.3%, runtime error 15.0%, syntax 12.0%, package install 8.5%, configuration 6.0%, environment 5.6%. Instances had to include a changed Python source file, so this under-counts pure config or dependency fixes [full for the filter, excerpt for the counts] — [CI-Repair-Bench](https://arxiv.org/html/2604.27148v2)

**Who fixes CI today**
- In 1,717 failure–fix pairs in agent PRs, agents caused 79.15% of failures and made 60.63% of fixes; median time to fix was 17.2 minutes for agents and 71.7 for humans [excerpt] — [MSR 2026](https://dl.acm.org/doi/full/10.1145/3793302.3793585)

### Inferences
- Rough ceiling for a source-only agent on deterministic test failures: 58.7% as a floor for "source alone", up to about 74% if mixed cases are mostly code defects. Allowing test edits adds roughly 19–26% but opens the main route to gaming, so it needs a stricter gate: evidence that the intended behaviour changed.
- Across all CI failures the reachable share is lower, because lint, dependency, workflow and environment problems take a large part.
- Dependency fixes are doubly hard here: low published success (6.8% on CI-Repair-Bench), and a no-network sandbox cannot install a new version to verify the patch. Either pre-download candidate wheels or limit the agent to adapting source to the installed version.
- For selecting candidate failures in public repositories, filter to deterministic pytest failures that a recent source diff explains. That is where source repair is both possible and checkable.

### Gaps
- **No study found gives a source / test / dependency / CI-config split for Python CI fixes.** The Long Code Arena dataset has a `changed_files` field, so this could be computed directly from its rows.
- The GitHub Actions failure study classifies causes, not which files the fixes changed, and I did not confirm its language mix.

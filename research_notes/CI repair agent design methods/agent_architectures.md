# LLM agent architectures and scaffolds for automated program repair: measured ablations

*Compiled 2026-12-24. Evidence tags on every finding:*
- **[PR]** peer-reviewed (venue named on the paper). **[PP]** preprint. **[V]** vendor claim or vendor docs. **[LB]** leaderboard.
- **[PP*]** = Liu & Han only: an arXiv preprint whose header says "Accepted as a conference paper at ICLR 2027". I could not confirm the acceptance, so treat it as a preprint.
- **(self)** = the authors are evaluating their own system.
- **(text)** = I read the number in the paper's own text or table. **(extract)** = the number came from an automated page extraction or search excerpt and was not checked against the source table.
- "pp" = percentage points. "Verified" = SWE-bench Verified. "hard45" = the 45 hardest Verified tasks used by Liu & Han.

## 1. How do the main designs differ, what do they score, and which comparisons hold the model constant?

### Takeaway
With 2026 models, swapping one production harness for another changes pass rate about as much as rerunning the same harness. Specific harness features still matter in specific cases (test execution, output cut-offs, tight context), and cost moves more reliably than fix rate.

### Cited Findings

**Same-model comparisons, strongest first**
- [PP*, v3 Dec 2026] (text) Seven models in Claude Code, mini-SWE-agent and OpenCode, all offline. **Claude Opus 5.5** at high effort passed 36/37/36 of hard45 in Claude Code (three runs), 37 in mini-SWE-agent and 38 in OpenCode. On the 391 easier Verified tasks all three completed it scored 95.1 / 93.1 / 93.4%. — [Liu & Han, "What Does a Harness Buy? Tokens, Mostly"](https://arxiv.org/pdf/2610.04433)
- Same paper: averaged over four models on 445 tasks, Claude Code minus mini-SWE-agent = +0.2 pp (90% interval -0.9 to +1.2). Median share of tasks that change outcome: 13% for a rerun, 13% for a harness swap, 26% for a model swap (hard45). — [Liu & Han](https://arxiv.org/pdf/2610.04433)
- Same paper: real harness effects exist in particular pairings and change direction by model. OpenCode trailed by 8 to 9 pp with Qwen3.8-27B (445 tasks) and led mini-SWE-agent by 14 pp with DeepSeek-V4.1-Flash (hard45). — [Liu & Han](https://arxiv.org/pdf/2610.04433)
- Same paper, cost: the dearest harness cost 1.08x the cheapest per trial on Opus 5.5 ($0.42 vs $0.39, hard45) but 3.2x to 4.0x on GLM-5.3-Flash. Fixed preamble per step: 16.6k tokens (Claude Code), 7.0k (OpenCode), 0.8k (mini-SWE-agent). — [Liu & Han](https://arxiv.org/pdf/2610.04433)
- [PP, Sep 2026] (text) Private, contamination-controlled suite, 80 tasks. **Claude Opus 4.8**: 48.8% in Anthropic's Agent SDK vs 50.0% in a neutral harness (difference -1.25 pp, 95% CI -10.0 to +7.5). GPT-5.5: 55.6% vs 54.4%. The neutral harness cost 1.3x to 1.6x as much per solved task on Opus 4.8; the author says the billed ordering is unresolved because 58 runs lack usage records. — [Arjmandi](https://arxiv.org/pdf/2609.11987)
- Same paper, split chosen after seeing the data: on the 61 **repository** tasks the Agent SDK trailed the neutral harness by 9.0 pp on Opus 4.8 (37.7 vs 46.7%, CI -17.2 to -0.8). On 19 contest tasks it led by 23.7 pp. Repository tasks are the closer match to CI repair, but the author says this needs a designed replication. — [Arjmandi, Table 5](https://arxiv.org/pdf/2609.11987)
- [PP, Apr 2026] (text) 19 agents, 9,374 Verified trajectories: the spread between frameworks on a fixed model shrank from 19.4 pp (Claude 3.5 Sonnet) to 3.8 pp (Claude Sonnet 4) to 0.9 pp (newest generation). Two frameworks agree on 93% of task outcomes with Claude Opus 4.5. — [Mehtiyev & Assunção](https://arxiv.org/pdf/2604.02547)
- [PP, Jul 2026] (text) 35 consecutive releases of one harness (Qwen Code) on a fixed model, 50 Verified tasks: no significant change in resolve rate (mean 30.5%), while tokens per task rose from 391K to 668K. — [Ben Sghaier et al.](https://arxiv.org/pdf/2607.03691)
- [PP, Nov 2026] (text) Item-response model of 166 Verified runs. Where models and scaffolds cross: 81% of ability variance is the model, 14% the scaffold, 5% the pairing. — [Bulut](https://arxiv.org/pdf/2611.41619)

**Evidence pointing the other way**
- [PP, May 2026] (extract) GPT-5.4, Kimi K2.6 and GLM-5.1 on 100 Verified tasks, two runs per cell, 50-step cap. A "full" harness with a verifier beat a minimal one by 8.5, 8.5 and 13.0 pp (e.g. GPT-5.4 55.0 to 63.5%). No significance tests reported. — [Zhang et al.](https://arxiv.org/html/2605.23950)
- [LB, observational] (extract) Claude Opus 4.5 on SWE-bench Pro: 45.9% under the standard SEAL scaffold vs 55.4% under Claude Code. — quoted in [Zhang et al.](https://arxiv.org/html/2605.23950)

**Named systems**

| System | Design | Reported result | Same-model comparison? |
|---|---|---|---|
| mini-SWE-agent | bash only, about 0.8k-token preamble | Feb 2026 bash-only board: Opus 4.5 76.8%, Opus 4.6 75.6%, Sonnet 4.5 72.8%, Haiku 4.5 70.0% [LB] (extract) — [Willison](https://simonwillison.net/2026/Feb/19/swe-bench/) | Yes, one prompt for all models |
| Live-SWE-agent | mini-SWE-agent that writes its own helper tools mid-run | Sonnet 4.5, full Verified: 75.4% at $0.68 vs 70.6% at $0.56 for mini-SWE-agent [PP] (text, self) — [Xia et al.](https://arxiv.org/pdf/2511.13646) | Yes |
| Anthropic 2024 scaffold | bash + string-replace edit tool, minimal prompt | Claude 3.5 Sonnet (new) 49% Verified [V] (extract) — [Anthropic](https://www.anthropic.com/engineering/swe-bench-sonnet) | Across Claude models only |
| Anthropic Claude 4 scaffold | same two tools, bash + string-replace edit; the planning tool used for Claude 3.7 Sonnet was dropped | Scores reported on all 500 Verified tasks [V] (extract) — [Opus 4.1 announcement](https://www.anthropic.com/news/claude-opus-4-1) | Across Claude models only |
| OpenHands / Agentless / Tools+Claude | open agent / fixed pipeline / minimal agent | 53.0 / 50.8 / 49.0% Verified, all on Claude 3.5 Sonnet [PP] (text) — [Liu et al.](https://arxiv.org/pdf/2509.13941) | Yes |
| Trae Agent | generate many patches, prune with regression tests, select | Claude 3.7 Sonnet 66.4% vs 63.6% without pruning [PP] (text, self) — [Trae](https://arxiv.org/pdf/2507.23370) | Yes |
| Kozuchi (2026) | phase graph over mini-SWE-agent, best of 8 | Qwen3.5-27B: 67.7% mean single run, 74.8% best-of-8 official [PR, ASE '26] (text, self) — [Bahrami et al.](https://arxiv.org/pdf/2608.15579) | Yes |
| AutoCodeRover / SpecRover | AST search + spec inference + reviewer | SpecRover 19.3% full, 31% Lite, $0.65/issue; AutoCodeRover $0.43 (extract) — [SpecRover](https://arxiv.org/html/2408.02232v2), [AutoCodeRover](https://arxiv.org/html/2404.05427v3) | No, 2024 models |

- [PP, 2025] (extract) Five scaffolds on Qwen3-32B, 50 Verified tasks: Agentless 48%, AutoCodeRover 38%, OpenHands 34%, SWE-agent 28%, Agentless-Mini 28%. For a weak model the fixed pipeline won. — [SWE-Effi](https://arxiv.org/html/2509.09853v2)

**Contamination and noise**
- [PP*] (text) With web access, 312 of 439 DeepSeek/Qwen trials fetched the upstream fix from GitHub; Claude models did so in 4 of 445. Trials that fetched it passed 96% vs 71% for trials that never touched the network. — [Liu & Han, App. D](https://arxiv.org/pdf/2610.04433)
- [V] (extract) OpenAI stopped reporting Verified in Feb 2026, citing training exposure and flawed tests in at least 59.4% of an audited 27.6% subset. It later estimated about 30% of SWE-bench Pro tasks are broken and withdrew its recommendation of Pro. — [OpenAI, Feb 2026](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/), [OpenAI follow-up](https://openai.com/index/separating-signal-from-noise-coding-evaluations)
- [PP*] (text) 45 tasks detect a 13 pp difference only about half the time; 445 tasks detect about 5 pp four times in five. — [Liu & Han](https://arxiv.org/pdf/2610.04433)

### Inferences
- Opus 5.5 at 93 to 95% on Verified is near ceiling and probably partly memorised (its [training cutoff is June 2026](https://platform.claude.com/docs/en/models/opus-5-5/overview)). The roughly 49% for Opus 4.8 on private tasks is the more realistic picture of headroom.
- For the CI agent, a benchmark of a few dozen tasks can only show very large fix-rate effects. Score features on cost, tokens, steps, patch-apply failures and attempts used as well, and run a no-change rerun as the control.
- Build evaluation tasks from commits after June 2026 for Opus 5.5, and keep the no-network sandbox.
- The two camps can be reconciled: Zhang et al. used a tight 50-step cap and weaker-than-ceiling models, where a verifier has room to help. That is my reading, not a tested result.

### Gaps
- No usable numbers found for Moatless or RepairAgent.
- No Anthropic description of its SWE-bench scaffold for the 5.x models, and no Anthropic-published 5.x SWE-bench figure, was retrieved.
- No independent SWE-rebench figures found for Opus 5.5 or Sonnet 5.5. The [July 2026 SWE-rebench post](https://teletype.in/@ibragim_bad/swe-rebench-2026-07) predates both.
- None of these benchmarks hands the agent a failing CI log. They start from an issue description, so transfer to CI repair is an assumption throughout.

## 2. Edit format: unified diff vs search/replace vs whole-file or working-tree edits

### Takeaway
Search/replace is the safer format for a model to write. In the one direct benchmark that includes Claude, about 1 in 9 unified diffs failed to apply even with format instructions. No source measures this on Claude 4.5 or later.

### Cited Findings
- [PP, Oct 2025] (text) Diff-XYZ, 1,000 single-file edits, model writes a diff from known old and new code. Exact-match rate, **Claude Sonnet 4: search/replace 0.94, unified diff 0.82**; GPT-4.1: 0.95 vs 0.81; GPT-4o: 0.73 vs 0.41. — [Diff-XYZ, Table 5](https://arxiv.org/pdf/2510.12487v2)
- Same benchmark, unified diff only, Claude Sonnet 4: **apply rate 0.89 with format instructions, 0.65 without**; parse rate 1.00 vs 0.79. — [Diff-XYZ, Table 2](https://arxiv.org/pdf/2510.12487v2)
- [PP, Apr 2026] (text) Qwen2.5-Coder-7B fine-tuned per format, average pass@1 over five edit benchmarks: full code 57.1, content-anchored diff 54.4, unified diff with numbered source 37.7, unified diff 33.2. The authors blame line-number offsets. — [Cheng et al., Table 1](https://arxiv.org/pdf/2604.27296)
- [LB] (extract) Aider's leaderboard, search/replace format, share of responses well-formed: Opus 4 97.3 to 98.7%, Sonnet 4 97.3 to 98.2%, Sonnet 3.7 93.3 to 97.8%, GPT-5 86.7 to 91.6%. — [Aider](https://aider.chat/docs/leaderboards/)
- [V, 2024] (extract) Anthropic tried several edit strategies and found string replacement most reliable, with an error returned unless the old text matches exactly once. — [Anthropic](https://www.anthropic.com/engineering/swe-bench-sonnet)
- [PP, Jul 2026] (text) Source-code study of eleven harnesses: those aimed at frontier models have converged on exact unique-substring replacement; those serving weaker models add fuzzy matching. It advises against line-number-based edits. — [Barbaste et al.](https://arxiv.org/pdf/2609.00006)
- [PR, ASE '26] (text) Kozuchi, whose agent edits a checked-out repository, had 494 of 495 patches apply cleanly and zero unresolved cases caused by a patch that did not apply. — [Bahrami et al.](https://arxiv.org/pdf/2608.15579)
- [PP*] (text) Removing Claude Code's edit tools, so Claude Opus 5 edits through the shell, gave 36 and 37 of 45 vs 36/35/35 for controls, at $1.42 and $1.63 per task vs $1.51 to $1.83. — [Liu & Han, App. I](https://arxiv.org/pdf/2610.04433)

### Inferences
- **The lowest-risk change is to let the model edit a working copy with an exact string-replace tool and have the harness produce the diff with `git diff`.** This removes hunk-header arithmetic from the model's job, so `git apply` failures should nearly vanish.
- The expected gain is fewer wasted attempts and tokens, not necessarily more fixes. Log the current `git apply` failure rate first: if it is under about 2%, this feature has little to give.
- Diff-XYZ isolates formatting from bug-fixing, and Sonnet 4 is several generations old, so treat 11% as an upper-end prior for current models.

### Gaps
- No apply-failure measurement for Claude 4.5 or later, and no end-to-end repair ablation that varies only the edit format on a Claude model.
- A 2026 preprint, "Physics of Coding Agents" (preprints.org 202610.1889), reportedly finds a rejected first edit raises run cost up to 1.8x. The page blocked access, so this is unverified.

## 3. Tool set: shell vs restricted tools, running tests on the edited tree, and code search

### Takeaway
Letting the agent execute code is the best-supported single feature: in one harness with the model fixed, it went with +10 to +14 pp on Verified for three strong open-weight models. That "off" condition was harsh, though: no repository environment, a different prompt, and Python and pytest banned. The one Claude test (Opus 5) showed no detectable loss without a shell, but it was one run on 45 tasks. Graph or AST search has not beaten grep for strong agents.

### Cited Findings

**Execution on vs off, same model, same harness family (OpenHands)**

| Model [PP, May 2026] (text) | Verified: off → on | Multilingual: off → on |
|---|---|---|
| MiniMax-M2.5 | 69.5 → 80.2 (+10.7) | 57.2 → 74.1 (+16.9) |
| Qwen3-Coder-Next | 56.9 → 71.3 (+14.4) | 50.7 → 64.3 (+13.6) |
| Qwen3-Coder-480B | 59.4 → 69.6 (+10.2) | 44.3 → 54.7 (+10.4) |

— [Ludwig et al. (NVIDIA), Table 1](https://arxiv.org/pdf/2604.01496). Execution-free trajectories used about 40% fewer tokens. **Not a clean one-variable ablation:** the "off" arm also used a generic image without the repository's dependencies, a separate five-phase prompt, and a ban on python, pytest and pip. It is a vendor preprint and the number of runs is not stated.

- [PP*] (text) **Claude Opus 5 in Claude Code with the shell removed: 34/45 vs 36/35/35 for controls** (one run, McNemar p = 0.50). Median reasoning tokens roughly doubled (10,031 vs 4,916 to 5,927) and cost was $1.86 vs $1.51 to $1.83. — [Liu & Han, App. I](https://arxiv.org/pdf/2610.04433)

**Testing behaviour during the run**
- [PP, Apr 2026] (text) Across 19 agents, resolution rate correlates with share of steps spent validating (rho +0.50), with delaying the first edit (rho +0.68), and negatively with patching early (rho -0.78). These are between-agent correlations, confounded with model strength. — [Mehtiyev & Assunção](https://arxiv.org/pdf/2604.02547)
- [PP, Feb 2026] (extract) Agent-*written* tests add little. Discouraging them cut input tokens 49% (Kimi K2) and 33% (DeepSeek v3.2) for changes of -2.6 and -1.8 pp, neither significant. Encouraging them changed GPT-5.2 by 0.0 pp. Running the repository's existing tests was not studied. — [Rethinking agent-generated tests](https://arxiv.org/html/2602.07900v2)
- [V] Sonnet 5.5 at low effort sometimes reports a change as done without a real check. A prompt paragraph requiring one makes skipped checks rare; Anthropic reports unchanged quality at slightly higher cost. — [Anthropic, prompting Sonnet 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-5)

**Shell vs structured tools**
- [PP, Sep 2026] (text) Bash-only vs a full tool set, Verified, one harness: Nemotron-550B 69.4 vs 65.8% at $1.11 vs $2.33; Mistral-Medium-3.5 45.4 vs 68.6%; Nemotron-30B 10.2 vs 25.2%. The effect flips with the model. — [Fan et al., Table 3](https://arxiv.org/pdf/2609.20804)
- [PR, KDD 2026 workshop] (text) **Claude Sonnet 4.6** in Claude Code, 100 SWE-bench Mini tasks: a single code-execution tool vs native tools gave -1.7 pp (p = 0.47), +14.4% cost (p = 0.12) and +39.9% output tokens (p < 0.001). Pass rates across all tool surfaces stayed within 3 pp. The authors advise keeping native edit tools for repository edits on Claude. — [Yang et al.](https://arxiv.org/pdf/2607.10569)
- [PP, Nov 2025] (text, self) Letting Sonnet 4.5 write its own tools: +4.8 pp on the full Verified set. The 62% to 76% in its ablation is only 7 of 50 tasks, too few to rely on. It hurt a weak model badly (GPT-5-Nano 44% to 14%). — [Live-SWE-agent](https://arxiv.org/pdf/2511.13646)

**Code search**
- [PR, ISSTA 2026] (text) Grep-based Codex vs graph-based LocAgent on SWE-bench Lite: 83.2 vs 59.5% function-level localisation (Func@5). In a 20-task pilot, agents given an optional call-graph tool mostly ignored it. — [Lin et al.](https://arxiv.org/pdf/2606.26979)
- Same paper, GPT-5.1-codex fixed: call and inheritance links injected as code comments gave +2.2 pp Func@5 on Lite, +1.2 pp on Verified and about 1.5 fewer rounds, for roughly 10% more input tokens. — [Lin et al.](https://arxiv.org/pdf/2606.26979)

### Inferences
- **Top feature to test: `run_tests` on the agent's own edited working copy before it submits.** The current design sits between the "off" and "on" conditions: it sees failures on the unpatched tree and gets feedback from up to 3 verified submissions. Expect a smaller gain than +10 to +14 pp, and possibly mainly fewer attempts.
- Start with a restricted runner (named tests or the originally failing tests) rather than a full shell. Nothing found shows that Claude needs a general shell, and the restricted form keeps the sandbox boundary simple.
- Graph or AST search is low priority. If localisation turns out to be a problem, inject caller information into `read_file` output rather than adding a tool.

### Gaps
- **No study isolates "test the edited tree before submitting" against "submit, verify, retry".** The execution ablation removes the whole runtime environment, which is a harsher condition than the current agent's.
- A blog claim that a structural index lifted Opus 4.7 from 41.9 to 50.4% could not be traced to a primary source.

## 4. Planning or diagnosis first, structured output, context, prompt length, effort, and multi-agent

### Takeaway
For strong models, planning scaffolds and context management change cost more than fix rate. Two parts of a forced structured-diagnosis step conflict with current Claude API behaviour and should be checked first.

### Cited Findings

**Planning**
- [PP, Sep 2026] (text) Explicit plan tool on vs off, Verified: Nemotron-30B +11.6 pp (significant). Stronger models: Nemotron-550B -2.0 pp with cost down 30% ($3.31 to $2.33); Mistral-Medium-3.5 -0.4 pp with cost down 32% ($4.65 to $3.14). The saving came mostly from less repeated checking after the edit. — [Fan et al.](https://arxiv.org/pdf/2609.20804)

**Structured output and forced calls on Claude 5.5 (all [V], official docs)**
- **`tool_choice` of `any` or `tool` returns a 400 error on Opus 5.5 and Sonnet 5.5** (and both 5.6 models). Use `auto` plus strict tool schemas or structured outputs, and handle a reply with no tool call. — [Define tools](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools)
- A tool parameter asking for the model's step-by-step reasoning can be declined under the `reasoning_extraction` refusal category. Ask for a short explanation or supporting evidence instead. — [Define tools](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools)
- With structured outputs, Sonnet 5.5 often skips thinking at low and medium effort and is then less accurate. Adding "Think the problem through before you answer." at the end of the system prompt raises accuracy; at high effort it comes close to `xhigh`. — [Prompting Sonnet 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-5)

**Context management**
- [PP, Sep 2026] (text) Average gain over no management, Verified: +35.7 pp at a 32k window, +15.9 at 64k, +5.5 at 96k, +2.7 at 128k. Dropping old tool output first and summarising only later was cheapest. A tool to recall dropped output was almost never used. — [Fan et al.](https://arxiv.org/pdf/2609.20804)
- [PP, Aug 2026] (text) Shortening old tool results plus stall detection, Qwen3.6, 169 Verified tasks: 43 to 72 solved at a 20k window; no difference at 262k (-0.3 pp on the partial-fix score, CI -4.5 to +3.9). The two mechanisms were not tested separately. — [Lewis](https://arxiv.org/pdf/2608.26218)

**Prompt length and prompt-only changes**
- [PP, Apr 2026] (text, self) Automatically evolved harness parts, one at a time, GPT-5.4, 89 Terminal-Bench 2 tasks: memory +5.6 pp, tools +3.3, a finish-time check +2.2, **longer system prompt -2.3**. These are 2 to 5 tasks each. Moved to Verified, the full harness scored 75.6 vs 75.2% with 12% fewer tokens. — [Lin et al. (AHE)](https://arxiv.org/pdf/2604.25850)
- [PP, Apr 2026] (extract) System prompts of 350 vs 5,602 characters (SWE-agent vs OpenHands) on Claude Sonnet 4 went with a difference of about 4 pp. — [Mehtiyev & Assunção](https://arxiv.org/html/2604.02547v1)

**Effort and thinking**
- [V] Opus 5.5 defaults to `medium`; Sonnet 5.5 defaults to `high`, with `medium` advised for well-specified agentic coding. Anthropic says Opus 5.5 at `medium` matches or beats Opus 5 at `high` on coding, and `low` comes close on several coding evaluations at much lower cost. Set `max_tokens` to 128,000 for agentic coding. — [Effort](https://platform.claude.com/docs/en/build-with-claude/effort), [Prompting Opus 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5)
- [V] Changing top-level effort mid-conversation invalidates the prompt cache; per-message effort (beta) does not. — [Effort](https://platform.claude.com/docs/en/build-with-claude/effort)
- [PP*] (text) Turning thinking off, hard45: Qwen3.6-35B lost 11.1 pp in mini-SWE-agent (p = 0.04) but gained 2.2 and 3.4 pp in the other two harnesses (not significant). — [Liu & Han, App. J](https://arxiv.org/pdf/2610.04433)

**Several candidates, selectors and multi-agent**
- [PR, ASE '26] (text, self) Qwen3.5-27B on Verified: one run 67.7% on average; best-of-8 chosen by run order 72.4%, by each run's own tests 69.2%, **by running every candidate against every other run's tests 75.2%**; perfect selection would give 81.6%. Cost is about 8x. — [Bahrami et al.](https://arxiv.org/pdf/2608.15579)
- [PP, Jul 2025] (text, self) Trae with Claude 3.7 Sonnet: 66.4% in full, 64.6% without regression-test filtering, 63.6% without majority voting. — [Trae Agent, Table 2](https://arxiv.org/pdf/2507.23370)
- [PP, Sep 2025] (text) Adding a supervising "expert" agent solved 24 of 108 issues a baseline had failed; a single agent with Claude Sonnet 4 solved 7 of them. — [Liu et al.](https://arxiv.org/pdf/2509.13941)
- [V] At `max` effort, telling Sonnet 5.5 not to start its own review rounds or reviewer subagents cut session cost by about a third with no change in quality. — [Prompting Sonnet 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-5)

### Inferences
- **Check the diagnosis step now.** If it is enforced with `tool_choice`, it fails on both configured models. If a field asks for reasoning, reword it to ask for evidence (file, line, failing assertion).
- Test "diagnosis required" vs "diagnosis optional" as a cost question. No evidence found shows that a forced diagnosis raises fix rate on strong models.
- Context management is not a priority for models with a 1M-token window unless runs get very long. Trimming long pytest output is still a cheap cost test.
- If more fix rate is needed later, independent attempts compared by cross-running tests have better evidence than role-based multi-agent teams. In CI repair the failing tests already exist, which makes selection easier than on SWE-bench.
- An effort sweep (Opus 5.5 low/medium/high, Sonnet 5.5 medium/high) is cheap to run and has a large expected cost effect.

### Gaps
- No same-model, cost-matched study of role-based multi-agent vs single-agent repair found on a 2026 frontier model.
- No independent effort sweep found for Opus 5.5 or Sonnet 5.5. Blog figures exist for SWE-bench Pro but disagree with each other, so they are left out.
- No ablation of a forced diagnosis step specifically.

## 5. Which older scaffold features stopped mattering with 2025-2026 models?

### Takeaway
Elaborate tool interfaces, planning scaffolds, graph search and long system prompts show little or no fix-rate benefit on strong models. Execution feedback, reliable edits and clean handling of run endings still have support.

### Cited Findings

| Older feature | Then | Now |
|---|---|---|
| Custom agent-computer interface instead of a shell | +10.7 pp in the original SWE-agent ablation, as cited by [Yang et al.](https://arxiv.org/pdf/2607.10569) | Within noise for Opus 5, and within 3 pp for Sonnet 4.6 — [Liu & Han](https://arxiv.org/pdf/2610.04433), [Yang et al.](https://arxiv.org/pdf/2607.10569) |
| Choice of framework | 19.4 pp spread (Claude 3.5 Sonnet) | 0.9 pp in the newest generation — [Mehtiyev & Assunção](https://arxiv.org/pdf/2604.02547) |
| Explicit planning tool | +11.6 pp for a 30B model | -0.4 to -2.0 pp, about 30% cheaper on stronger models — [Fan et al.](https://arxiv.org/pdf/2609.20804) |
| Separate planning tool in Anthropic's own scaffold | Used for Claude 3.7 Sonnet | Dropped for Claude 4 [V] (extract) — [Anthropic](https://www.anthropic.com/news/claude-opus-4-1) |
| Graph-based localisation | Motivated many 2024 systems | Trails grep by 23.7 pp Func@5 — [Lin et al.](https://arxiv.org/pdf/2606.26979) |
| A year of harness releases | n/a | Claude Code from Sept 2025 vs Sept 2026 on Opus 5: 34 vs 35 to 36 of 45, at 0.44x the cost (the old version had thinking off) — [Liu & Han, App. I](https://arxiv.org/pdf/2610.04433) |
| Agent-written reproduction tests | Standard prompt advice | No significant fix-rate effect on four models — [2602.07900](https://arxiv.org/html/2602.07900v2) (extract) |

**Claude-specific behaviour to design around (all [V])**
- Thinking cannot be disabled on Opus 5.5, and prefilled assistant messages are rejected on Claude 4.6 and later. — [Thinking configuration](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration)
- Opus 5.5 can end a turn with a text-only progress report before the task is done. Anthropic advises treating that as a report, then sending a short "continue" message at most two or three times. — [Prompting Opus 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5)
- Sonnet 5.5 may read harness text placed after every tool result (such as a token countdown) as a prompt injection. — [Prompting Sonnet 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-5)
- Opus 5.5 is now listed as a legacy model. Opus 5.6 is current at the same price ($4 / $20 per million tokens), and Sonnet 5.6 is available at $2 / $10. — [Opus 5.5 overview](https://platform.claude.com/docs/en/models/opus-5-5/overview)

### Inferences

**Ranked features to test (my ranking, from the evidence above)**

| # | Feature | Main metric | Evidence strength |
|---|---|---|---|
| 0 | Only if the diagnosis step uses forced `tool_choice`, or a field asks for reasoning: change it (I have not seen the agent's code) | API errors, refusals | Documented by the vendor |
| 1 | Run tests on the edited working copy before submitting | Fix rate, attempts used | Large effect on open-weight models in a confounded comparison; unproven on Claude |
| 2 | String-replace edits in a working copy; harness generates the diff | Apply-failure rate, cost | Moderate, older models |
| 3 | Save the best patch when time or budget runs out; resume after a cut-off or text-only turn | Fix rate on long runs | Moderate |
| 4 | Effort sweep | Cost per fix | Vendor claims only |
| 5 | Diagnosis optional vs required | Cost, steps | Indirect |
| 6 | Trim old and long tool output | Cost | Strong at small windows, weak at large |
| 7 | 2 to 4 independent attempts plus test-based selection | Fix rate | Good, but multiplies cost |
| 8 | Caller information inlined in file reads | Steps | Small effect |

- Not worth testing first: graph search tools, role-based agent teams, longer system prompts, recall tools.

### Gaps
- The "stopped mattering" evidence for Claude rests mainly on 45 hard Verified tasks and one 100-task study. "No detectable effect" is not proof of no effect.

## 6. Known failure categories and their relative frequency

### Takeaway
In recent systems most failures are plausible patches that apply but are wrong. Localisation errors, malformed patches and empty submissions are much smaller, unless the edit interface is a poor fit for the model.

### Cited Findings

| Study | Sample | Breakdown |
|---|---|---|
| [Kozuchi](https://arxiv.org/pdf/2608.15579) [PR, ASE '26] (text) | 126 unresolved Verified tasks, Qwen3.5-27B, after best-of-8 | Wrong fix 91.3%; regression 4.8%; missing output 4.0%; patch did not apply 0%; empty patch 0% |
| [SWE-Next](https://arxiv.org/pdf/2603.20691) [PP, Mar 2026] (text) | Failed runs from Sonnet 4.5 and GPT-5-mini data collection | Patch quality 75.7%; no valid diff 13.2%; localisation 8.7%; environment 2.4%. 87.4% of failures hit the step limit |
| [Liu et al.](https://arxiv.org/pdf/2509.13941) [PP, Sep 2025] (text) | 150 issues read by hand, Claude 3.5 Sonnet tools, categories overlap | Fixed pipeline: 51.3% of failures include a localisation error. Agents: about half include iteration or validation errors (49.1%, 51.7%). Causes: flawed reasoning about 65%, missing knowledge about 25%, environment about 10% |
| [Mehtiyev & Assunção](https://arxiv.org/html/2604.02547v1) [PP, Apr 2026] (extract) | 12 simple-looking tasks no agent solved | Poor architectural judgement in 10 of 12; the best agent found the right file in all 12 |

**Run endings that lose fixes**
- [PP, Sep 2026] (text) Of 81 graded runs stopped at a 20-minute limit, **22 already contained a passing patch**. — [Arjmandi](https://arxiv.org/pdf/2609.11987)
- [PP*] (text) Qwen3.8-27B in OpenCode: 34 of 447 trials ended on the output-token cap, and all but one failed. 32 of the 34 had not changed any file. — [Liu & Han, App. H](https://arxiv.org/pdf/2610.04433)
- [PP] (text) Mistral-Medium-3.5 with bash only: 32.8% of runs ended without editing a file, vs 1.2% with structured tools. — [Fan et al.](https://arxiv.org/pdf/2609.20804)

- [V] Sonnet 5.5 occasionally calls a tool with the wrong letter case or a slightly wrong parameter name. Anthropic advises accepting unambiguous matches or returning an error that names the right tool, not ending the run. — [Prompting Sonnet 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-5)

**Run length and patch size**
- [PP] (text) Failed runs look longer overall, but on the same task resolved runs are slightly longer (44.0 vs 39.6 steps). Length mostly reflects difficulty. — [Mehtiyev & Assunção](https://arxiv.org/pdf/2604.02547)
- [PR] (text) Kozuchi resolved 81.7% of tasks where its patch was 1 to 4 lines and 41.7% where it was over 100 lines. The link disappears after adjusting for difficulty. — [Bahrami et al.](https://arxiv.org/pdf/2608.15579)

### Inferences
- Use these labels in the agent's own logs so results are comparable: wrong fix, regression, patch did not apply, no submission, budget or time exhausted, output cut off, wrong file, environment failure.
- Because most failures are wrong fixes, features that add evidence before submission (running the tests on the edit) target a bigger share of failures than better search or formatting.
- A stuck run should be stopped by repeated identical actions, not by length alone, since long runs on hard tasks can still succeed.
- CI repair supplies the failing test, so expect fewer "misread the requirement" failures than SWE-bench and proportionally more regressions, flaky tests and environment failures. This is an expectation to check, not a finding.

### Gaps
- No failure breakdown found for Claude 5.x models, or for repairs that start from a failing CI run.
- Categories differ between studies and overlap in one, so shares should not be averaged.

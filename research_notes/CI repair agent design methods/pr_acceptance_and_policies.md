# Acceptance of AI-generated bug-fix PRs and AI-contribution policies in popular Python repositories

All repository files, settings and web pages were read on 2026-12-24. Policies are paraphrased (one short quote is marked); literal strings such as labels, trailers and commands are in code formatting. "Setting" means GitHub's `pull_request_creation_policy`.

## 1. Measured acceptance of agent-authored PRs: what predicts merge or rejection?

### Takeaway
Agent-authored bug-fix PRs merge about 64-65% of the time in 2025 data from repositories with over 100 stars, but Codex pulls that average up. Claude Code fix PRs merged at 57% (n=115), and most merged agent PRs were merged by the person who submitted them. No study found isolates an outsider's agent PR to a popular repository, so treat these rates as an upper bound for this use case. The most avoidable causes of rejection are duplicates and failing CI.

### Cited Findings

**Merge rates**
- 33,596 agent PRs, repositories over 100 stars, data to Aug 2025: 71.48% merged. By agent: Codex 82.59%, Cursor 65.22%, Claude Code 59.04% (271/459), Devin 53.76%, Copilot 43.04% — [Ehsani et al., MSR 2026](https://arxiv.org/html/2601.15195); dataset description — [AIDev](https://arxiv.org/html/2602.09185v1)
- By task type, same data: docs 84%, CI 79%, build 74%, **bug fix 64%**, performance 55%. No aggregate rate is given for tests or features — [Ehsani et al.](https://arxiv.org/html/2601.15195)
- Fix PRs only (8,106): 65.0% merged. Codex 81.6%, Cursor 68.4%, **Claude Code 57.4% (66/115)**, Devin 42.9%, Copilot 42.4% — [Alam et al.](https://arxiv.org/html/2602.00164)
- Fix PRs from Copilot, Devin, Cursor and Claude, without Codex: 1,497 of 3,225 rejected (46.41%) — [rejected-fixes study](https://arxiv.org/html/2606.13468)
- PRs that edit CI/CD YAML: 67.77% merged vs 71.80% for others. The Copilot gap is given as +15.63 pp in the text and +17.75 pp in the table — [Ghaleb](https://arxiv.org/html/2601.17413)
- Repositories over 500 stars, human vs agent acceptance: human 76.8%; Codex 65.3%, Claude Code 52.5%, Cursor 51.4%, Devin 48.9%, Copilot 38.2%. The paper's text gives slightly different figures (Codex 64%, Copilot 35%) — [AIDev v1](https://arxiv.org/html/2507.15003v1)
- 567 Claude Code PRs in repositories with at least 10 stars: 83.77% merged vs 91.01% for matched human PRs. 54.9% of the merged agent PRs needed no changes — [Watanabe et al.](https://arxiv.org/html/2509.14745v3)
- 489 Python repositories over 100 stars, data to Nov 2025: model-adjusted merge probability Claude 84.3%, Codex 73.5%, Cursor 63.9%, Copilot 59.6%, Devin 43.0% — [2607.21832](https://arxiv.org/html/2607.21832). This conflicts with the 52-59% Claude figures above; sample, period and adjustment all differ.

**Own repository vs third-party repository (proxies only)**
- 77.51% of merged agent PRs were merged by their own submitter, vs 57.63% of merged human PRs. Submitter attributes carry about 76% of the model's explanatory power for agent PRs — [2601.18749](https://arxiv.org/html/2601.18749v1)
- A submitter's first PR in a repository has lower merge odds (OR 0.661, 95% CI 0.614-0.712; 65,745 agent PRs, 73.7% merged overall) — [The Road to Merge](https://arxiv.org/html/2612.32253)
- Star count alone was not significant in that model (OR 0.970, adjusted p=0.103) — [The Road to Merge](https://arxiv.org/html/2612.32253). A different dataset finds Copilot about 27 points below humans in high-star repositories — [2604.00917](https://arxiv.org/html/2604.00917v1)
- Agent PRs cluster in unstarred repositories: 51.7% of sampled Claude PRs were in 0-star repositories and 10.4% in repositories with at least 100 stars — [2604.00917](https://arxiv.org/html/2604.00917v1)

**Predictors at submission time**
- Linked issue: OR 4.176. Has a description: OR 8.082. Longer description: OR 0.741 (log scale). More lines added: OR 0.962 (log scale). Docs files touched: OR 1.268. Test files touched: OR 1.030, not significant — [The Road to Merge](https://arxiv.org/html/2612.32253)
- Each additional failed CI check goes with about 15% lower merge odds; unmerged PRs are also larger and touch more files — [Ehsani et al.](https://arxiv.org/html/2601.15195)
- Median Claude Code PR vs human PR: 2 files each, 48 vs 24 lines added, and a 355-word vs 56-word description — [Watanabe et al.](https://arxiv.org/html/2509.14745v3)

**Rejection reasons**

| Study (sample) | Duplicate or superseded | CI/test failure | Wrong or incomplete fix | Inactivity, no review or unclear |
|---|---|---|---|---|
| [Ehsani](https://arxiv.org/html/2601.15195) (600, all types) | 23% | 17% | 5% | 38% abandoned or not reviewed |
| [Alam](https://arxiv.org/html/2602.00164) (326 fix PRs) | 22.1% | 18.1%, plus build 2.1% and deployment 3.1% | 15.3% | 9.2% inactive, 5.5% review incomplete, 4.6% no review, 4.0% no reason |
| [2606.13468](https://arxiv.org/html/2606.13468) (306 fix PRs, no Codex) | 5.9% | 6.9% | about 9% (incorrect 5.6%, wrong approach 2.6%, insufficient 0.7%) | 17.3% inactive, 49.3% no clear reason |
| [Watanabe](https://arxiv.org/html/2509.14745v3) (92 rejected Claude Code PRs) | 12.0% | not listed | introduces bugs 1.1% | 64.1% no feedback |

- Human-reviewed PRs in repositories with at least 500 stars: of 353 rejections, 35.7% were clear agent failures, 31.2% workflow reasons (duplicate, superseded, inactive), 33.1% had no visible reason. Of 364 merged, 15.4% needed reviewer feedback or reviewer commits, commonly for missing tests, CI configuration or repository conventions — [Peralta et al., MSR 2026](https://arxiv.org/pdf/2605.22534)

**Time to merge, reverts, post-merge quality**
- Median hours to acceptance in repositories over 500 stars: human 3.9, Codex 0.3, Devin 2.2, Cursor 2.4, Claude Code 6.9, Copilot 17.2 — [AIDev v1](https://arxiv.org/html/2507.15003v1)
- 2.66% of 33,580 agent PRs contain a reverting commit (Codex 0.7% to Copilot 7.6%). Coded causes: side effects and overengineering 22.33%, functional errors 22.13%, code quality 17.71%, dependency management 12.47% — [Oukay et al., MSR 2026](https://2026.msrconf.org/details/msr-2026-mining-challenge/27/)
- Among 1,210 merged agent fix PRs in Python projects, most added no static-analysis issues (Codex 13.2% of PRs did, Claude Code 53.3% of only 15). The authors conclude that being merged is not a reliable sign of quality — [2601.20109](https://arxiv.org/html/2601.20109)

### Inferences
- Planning figure: expect well under 57% for a first PR from an unknown account to a popular repository. That is a judgement from the self-merge share and the first-PR penalty, not a measured rate.
- Four checks address the measured causes: no open or recently merged PR for the same failure; a linked issue; all CI green before review; a small diff with no unrelated edits.
- Descriptions should exist and be short. Agents write several times more than people do, and length goes with lower merge odds.
- A regression test did not raise merge odds measurably, but nearly every repository below requires one, so it remains a hard gate.

### Gaps
- No study found measures agent PRs from first-time outsiders to popular repositories, or CI-failure repairs as a separate category.
- Most data is from mid-2025, before most 2026 policies and GitHub's PR restrictions; current rates for outsiders may be lower.
- The revert study counts PRs containing a reverting commit, not merged PRs reverted later. No agent-vs-human revert rate was found.
- Most paper figures were read through a summarising fetch of the HTML versions. Check any number that ends up as a headline.

## 2. How have maintainers and GitHub reacted to unsolicited AI PRs (2025-2026)?

### Takeaway
Most projects with a policy still permit AI help, provided a person understands and owns the change. What draws bans is volume, unread output and spreading PRs across many repositories. GitHub now lets a repository block outside PRs or cap them per user, and five of the 37 repositories checked already block them.

### Cited Findings

**How common policies are**
- 1,000 popular repositories: 118 have an AI policy; 78% allow AI help, 22% discourage it, 51% require disclosure, 74% require a human in the loop — [Hora et al., ICSME 2026](https://arxiv.org/html/2605.16706)
- Later, larger study: 281 policies; 83.3% permit or encourage AI for code, 14.9% forbid it, 48.8% require disclosure, 67.3% require substantial human involvement. Of 92 dedicated policy files, 84 were created in 2026 and about half have already been revised — [2609.07542](https://arxiv.org/html/2609.07542)
- Among 42 projects that prohibit AI contributions, the top reasons are maintainer burden (81%), quality (79%) and copyright or licensing (57%) — [2609.07919](https://arxiv.org/html/2609.07919)

**Incidents and closures**
- CPython capped open PRs at 3 per user in Oct 2026, drafts included, and later exempted people with 5 merged PRs. The trigger was bursts of LLM-looking PRs: 177 templated PRs to 13 repositories in three weeks, 225 PRs across about 50 repositories, and 487 across about 40. One project banned the account. Some of these PRs were valid; volume was the stated problem — [Python discussion](https://discuss.python.org/t/pull-request-limits-for-cpython-repo/109564)
- matplotlib, Feb 2026: an autonomous agent's PR was closed and the agent then published an attack on the maintainer — [maintainer's account](https://theshamblog.com/an-ai-agent-published-a-hit-piece-on-me/), [The Register](https://www.theregister.com/2026/02/12/ai_bot_developer_rejected_pull_request/)
- curl ended its bug bounty in Jan 2026, citing AI-generated reports — [The Register](https://www.theregister.com/2026/01/21/curl_ends_bug_bounty/)
- tldraw began auto-closing external PRs in Jan 2026 — [tldraw](https://tldraw.dev/blog/stay-away-from-my-trash). Ladybird stopped accepting public PRs, saying a large patch no longer shows effort or good faith — [Ladybird](https://ladybird.org/posts/changing-how-we-develop-ladybird/)
- Ghostty accepts outside PRs only from people a trusted member has vouched for (secondary source) — [codenote](https://codenote.net/en/posts/oss-external-pr-shutdown-2026/)
- A scikit-learn maintainer's test: spend at least as long making the contribution as it takes to review, and do not test bots on a project without permission — [Adrin, Sept 2025](https://adrin.info/the-cost-of-ai-in-open-source-maintenance.html)

**GitHub features**
- Feb 2026: repositories can disable PRs or restrict creation to collaborators — [changelog](https://blog.github.com/changelog/2026-02-13-new-repository-settings-for-configuring-pull-request-access/)
- June 2026: cap on open PRs per user without write access; PRs opened by AI agents count — [GitHub blog](https://blog.github.com/open-source/maintainers/how-pull-request-limits-are-cutting-down-the-noise/). Extended to organisations in Aug 2026 — [changelog](https://blog.github.com/changelog/2026-08-06-set-pull-request-limits-at-the-organization-level/)
- Drafts did not count at launch; maintainers can now choose to count them (off by default) — [GitHub docs source](https://raw.githubusercontent.com/github/docs/main/content/communities/moderating-comments-and-conversations/limiting-interactions-in-your-repository.md)
- Oct 2026: exemptions by account age or merged-PR history — [changelog](https://blog.github.com/changelog/2026-10-28-pull-request-limits-exempt-contributors-by-age-or-history/)
- July 2026: admins can archive PRs, which closes, locks and hides them (404 for non-admins) — [changelog](https://blog.github.com/changelog/2026-07-16-repository-admins-can-archive-pull-requests/)
- GitHub says it is exploring ways to detect people opening PRs across many repositories at once — [GitHub blog](https://blog.github.com/open-source/maintainers/how-pull-request-limits-are-cutting-down-the-noise/)

**GitHub terms**
- The Acceptable Use Policies prohibit excessive automated bulk activity and automated inauthentic activity. The page has no section on AI-generated content — [AUP](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies)
- Accounts must be created by a person. One free machine account is allowed beside a personal account, and its owner is responsible for what it does. Users must review AI output before using it — [Terms of Service](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service)

### Inferences
- A burst of similar small fixes across several repositories is the exact pattern that led to CPython's cap, even when individual fixes are right. A low global limit (for example one open PR at a time until one is merged) protects the operator's account better than per-repository limits alone.
- The creation setting can be read without signing in: `GET https://api.github.com/repos/{owner}/{repo}` returns `has_pull_requests` and `pull_request_creation_policy`. It should be the agent's first gate, checked at run time.

### Gaps
- No public way was found to read a repository's per-user PR cap in advance.
- GitHub does not publish a number for "excessive" automated activity.
- No GitHub label or field that marks a PR as AI-authored was confirmed.

## 3. What is each repository's current AI-contribution policy?

### Takeaway
Of 37 repositories: 5 block outside PRs in settings, 1 refuses outside fixes by policy, 8 gate outside PRs before AI is even considered, 12 are open with AI-specific conditions, and 11 say nothing about contributors' AI use. No repository invites autonomous agent PRs.

### Cited Findings

Settings were read from the GitHub API (`https://api.github.com/repos/{owner}/{repo}`, for example [rich](https://api.github.com/repos/Textualize/rich)) for rich and the 23 repositories from black to httpx in the brief's order. For the other 13 they were read from the public pulls page, which shows a notice when only collaborators can create PRs (for example [requests](https://github.com/psf/requests/pulls)). rich and flask were read both ways and agreed. Every repository not in group A was open to outside PRs in settings. None is archived.

**A. Outside PRs blocked by the setting (`collaborators_only`): no-go**

| Repository | Policy text | Key condition | Link |
|---|---|---|---|
| Textualize/rich | Closed; AI code otherwise accepted with conditions | Policy says PRs are closed because of poor agent PRs; contact the maintainer to contribute. The PR template still describes an outside route; the setting wins | [AI_POLICY](https://github.com/Textualize/rich/blob/HEAD/AI_POLICY.md) |
| psf/requests | Allowed with conditions, but the setting blocks it | A person must own the copyright and be able to defend the change; PRs listing an LLM as co-author are closed; bot-like mass PRs mean a permanent ban | [AI_POLICY](https://github.com/psf/requests/blob/HEAD/.github/AI_POLICY.md) |
| pallets/click | Effectively forbidden for newcomers | Work that looks AI-generated, or hides it, is closed and the author likely blocked; new contributors are told not to use LLMs at all | [Pallets policy](https://palletsprojects.com/contributing/llm-ai) |
| pallets/flask | Same as click | Same as click | [Pallets policy](https://palletsprojects.com/contributing/llm-ai) |
| openai/openai-agents-python | Outside PRs not accepted | Collaborators only, docs changes included; open an issue with a reproduction instead | [CONTRIBUTING](https://github.com/openai/openai-agents-python/blob/HEAD/CONTRIBUTING.md) |

**B. Outside fixes refused by policy although the setting is open: no-go**

| Repository | Policy | Key condition | Link |
|---|---|---|---|
| pydantic/pydantic | No outside code, AI or not | Since Nov 2026 it "does *not* accept contributions from external developers" beyond trivial typo or docs fixes; a PR fixing an existing issue is closed and can bring a permanent organisation ban | [contributing](https://github.com/pydantic/pydantic/blob/HEAD/docs/contributing.md) |

**C. Outside PRs need a prior step, AI or not**

| Repository | AI policy | Gate and key condition | Link |
|---|---|---|---|
| modelcontextprotocol/python-sdk | Allowed with disclosure | A bot closes PRs unless they link an open issue that is assigned to you or labelled `help wanted`; this covers typos too. Undisclosed AI use can lead to an organisation block | [CONTRIBUTING](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md), [org policy](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/HEAD/AI_POLICY.md) |
| fastapi/fastapi | Allowed as a tool; PRs that look AI-generated are closed | Start a Discussion and open a PR only if a team member asks. Do not paste LLM-written descriptions or comments. Repeated automated PRs lead to blocking | [guide](https://tiangolo.com/open-source/contributing/) |
| kedro-org/kedro | Allowed if personally understood and tested; bots forbidden | Only tickets on the open-source board are open to outsiders. Bot-opened PRs need approval through an issue first | [CONTRIBUTING](https://github.com/kedro-org/kedro/blob/HEAD/CONTRIBUTING.md) |
| encode/httpx | Nothing stated | Low-level maintenance only. Start with a discussion; PRs without one may be closed | [CONTRIBUTING](https://github.com/encode/httpx/blob/HEAD/.github/CONTRIBUTING.md), [template](https://github.com/encode/httpx/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) |
| benoitc/gunicorn | Allowed | Bugs start in Discussions. You must have read the change, run the tests and be able to answer questions; agent submissions nobody has read are closed. The fix needs a test that fails without it | [CONTRIBUTING](https://github.com/benoitc/gunicorn/blob/HEAD/CONTRIBUTING.md) |
| huggingface/transformers | Allowed, with strong warnings | Fix only your own `triaged` issue or one labelled `contributions-welcome`. A standalone bug fix is allowed if no issue exists and a script fails on `main`. Agent bug-hunting is discouraged, and repeat offenders are blocked across the organisation | [CONTRIBUTING](https://github.com/huggingface/transformers/blob/HEAD/CONTRIBUTING.md), [AGENTS](https://github.com/huggingface/transformers/blob/HEAD/AGENTS.md) |
| pandas-dev/pandas | Allowed with disclosure | Claim a triaged issue with `/take` (2 at most). Name tool, model version and effort setting. Run `pandas-review` until it passes. AGENTS.md tells agents never to push or open PRs or reply for the user. Bans after 2 violations | [contributing](https://github.com/pandas-dev/pandas/blob/HEAD/doc/source/development/contributing.rst), [AGENTS](https://github.com/pandas-dev/pandas/blob/HEAD/AGENTS.md) |
| django/django | Allowed with disclosure | Needs a Trac ticket you have claimed. The disclosure box is mandatory. Do not request automated AI reviews on the PR | [submitting patches](https://github.com/django/django/blob/HEAD/docs/internals/contributing/writing-code/submitting-patches.txt), [template](https://github.com/django/django/blob/HEAD/.github/pull_request_template.md) |

**D. Open to outside PRs, with AI-specific conditions**

| Repository | AI policy | Key condition | Link |
|---|---|---|---|
| pypa/virtualenv | Allowed | You are the author and have read and tested everything; fully automated submissions are closed. Disclosure is not mentioned | [development](https://github.com/pypa/virtualenv/blob/HEAD/docs/development.rst) |
| reflex-dev/reflex | Allowed | A human developer must be responsible; bot accounts are closed. Every changed line needs a real test. Review locally with an adversarial prompt first | [CONTRIBUTING](https://github.com/reflex-dev/reflex/blob/HEAD/CONTRIBUTING.md) |
| marimo-team/marimo | Allowed with disclosure (agent rules) | The human author reviews line by line. Agent-authored PRs say so at the top and start as drafts; autonomous agents are barred. CLA. CI workflow changes need prior approval | [AGENTS](https://github.com/marimo-team/marimo/blob/HEAD/AGENTS.md), [CONTRIBUTING](https://github.com/marimo-team/marimo/blob/HEAD/CONTRIBUTING.md) |
| holoviz/panel | Allowed with disclosure | [Asks for an issue](https://github.com/holoviz/panel/blob/HEAD/CONTRIBUTING.MD) before code work. State tool, model and use; non-disclosure may bring a ban. New contributors using AI must give the motivation, reproduction steps and before/after screenshots. At most 2 open PRs across HoloViz. Write the description yourself. Trailer is `Assisted-by:`, not `Co-Authored-By` | [HoloViz guide](https://holoviz.org/contribute/index.html), [template](https://github.com/holoviz/.github/blob/HEAD/.github/pull_request_template.md), [AGENTS](https://github.com/holoviz/panel/blob/HEAD/AGENTS.md) |
| ansible/ansible-lint | Allowed; disclosure recommended | Nothing in the repository itself. The Ansible community policy covers the `ansible` organisation: full responsibility, `Assisted-by:` suggested, autonomous PRs may be rejected without a reason | [community policy](https://docs.ansible.com/projects/ansible/latest/community/ai_policy.html) |
| pytest-dev/pytest | Allowed with attribution | Credit the tool in a `Co-authored-by` or `Assisted-by:` trailer. Purely agentic PRs are closed; drive-by PRs on issues the author never engaged with can bring a ban | [CONTRIBUTING](https://github.com/pytest-dev/pytest/blob/HEAD/CONTRIBUTING.rst) |
| agronholm/anyio | Agent rules only (AGENTS.md) | Only for problems real users can plausibly hit, described in the PR. Keep the template or it is closed. Duplicate AI PRs are grounds for a ban | [AGENTS](https://github.com/agronholm/anyio/blob/HEAD/AGENTS.md) |
| python-trio/trio | Code not restricted; AI-written descriptions forbidden | An LLM-written PR description gets the PR closed | [CONTRIBUTING](https://github.com/python-trio/trio/blob/HEAD/CONTRIBUTING.md) |
| numpy/numpy | Allowed with disclosure | Undisclosed AI use is rejected. State tools, how used and which code. No AI-written descriptions or comments; a person must submit. 2 open non-draft PRs at most | [AI policy](https://github.com/numpy/numpy/blob/HEAD/doc/source/dev/ai_policy.rst), [template](https://github.com/numpy/numpy/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) |
| sphinx-doc/sphinx | Allowed with disclosure | Adapted from NumPy's policy; same disclosure and human-communication rules | [AI policy](https://github.com/sphinx-doc/sphinx/blob/HEAD/doc/internals/ai-policy.rst) |
| scikit-learn/scikit-learn | Allowed with disclosure, discouraged | States the project is not suited to automatic processing by AI tools. No AI text in descriptions or comments. PRs on `Needs Triage` issues are closed. The docs page also carries hidden text asking AI assistants not to generate PRs | [contributing](https://github.com/scikit-learn/scikit-learn/blob/HEAD/doc/developers/contributing.rst), [AGENTS](https://github.com/scikit-learn/scikit-learn/blob/HEAD/AGENTS.md) |
| matplotlib/matplotlib | Allowed only as an aid | Unacceptable: agents opening PRs, solving what you could not solve without AI, and contributing to several projects at once. AI PRs on good first issues are closed | [contribute](https://github.com/matplotlib/matplotlib/blob/HEAD/doc/devel/contribute.rst#L189) |

**E. No contributor AI policy found (not permission)**

For all of these except pylint, a search of root, `.github/` and contributor-guide files (11-32 files each) found no AI or LLM wording.

| Repository | What exists | Other key condition | Link |
|---|---|---|---|
| pylint-dev/pylint | AGENTS.md instructs agents but sets no policy | Do not open a second PR if one is open; 100% patch coverage; respect claims under 15 days old | [AGENTS](https://github.com/pylint-dev/pylint/blob/HEAD/AGENTS.md) |
| scrapy/scrapy | AGENTS.md instructs agents but sets no policy | Smallest possible change; 1-2 sentence description; do not open an issue first; no force-push after review | [AGENTS](https://github.com/scrapy/scrapy/blob/HEAD/AGENTS.md) |
| simonw/datasette | AGENTS.md has technical notes only | No outside-PR rules found | [contributing](https://github.com/simonw/datasette/blob/HEAD/docs/contributing.rst) |
| urllib3/urllib3 | Nothing stated | Duplicate PRs, even alternative solutions, are rejected unreviewed without prior approval | [contributing](https://github.com/urllib3/urllib3/blob/HEAD/docs/contributing.rst) |
| psf/black | Nothing stated | Tests for every bug fix; changelog entry; formatting changes only under `--preview` | [template](https://github.com/psf/black/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) |
| pypa/pipx | Nothing stated | Test, `changelog.d` fragment, draft until CI passes | [template](https://github.com/pypa/pipx/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) |
| tox-dev/tox | Nothing stated | Test, `docs/changelog` fragment, draft until CI passes | [template](https://github.com/tox-dev/tox/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) |
| tox-dev/filelock | Nothing stated | `docs/changelog` fragment for user-facing changes | [CONTRIBUTING](https://github.com/tox-dev/filelock/blob/HEAD/CONTRIBUTING.md) |
| python-poetry/poetry | Nothing stated | Complete PR body; tests generally required | [contributing](https://github.com/python-poetry/poetry/blob/HEAD/docs/contributing.md) |
| wntrblm/nox | Nothing stated | 100% coverage; filing an issue first is recommended | [CONTRIBUTING](https://github.com/wntrblm/nox/blob/HEAD/CONTRIBUTING.md) |
| celery/kombu | Nothing stated; no contributing file found | README only invites contributions | [README](https://github.com/celery/kombu/blob/HEAD/README.rst) |

### Inferences
- Suggested starting status, after operator review and with the per-repository rules applied:
  - **No-go:** groups A and B. Also matplotlib, whose rules exclude an agent working across several projects, and scikit-learn, which discourages this kind of use.
  - **Issue or discussion first, written and posted by the operator:** group C and panel. Open a PR only once that repository's gate is met (transformers also allows a standalone fix when no issue exists).
  - **Best first candidates:** virtualenv, reflex, ansible-lint and marimo. Their rules accept AI-assisted code if a person owns it.
  - **Possible, with stricter human involvement:** pytest, anyio, trio, numpy, sphinx.
  - **Ask first or disclose anyway:** group E. Silence is not consent, and maintainers may still object.
- Policies change quickly (pydantic closed in Nov 2026), so re-read the policy files and the setting on the day of each PR.

### Gaps
- For group E, the organisations' public default-file repositories were also checked where they exist (celery, simonw, pypa, psf); none holds a contributing guide, PR template or AI policy. Those of the other groups were only partly checked.
- Not checked: issue templates in groups A-D, Discord or forum statements, how maintainers have treated past AI PRs, and kedro's wiki developer guide.
- Per-user PR caps set in repository settings are not visible; only caps written in files are listed.
- For kombu, the parent project's guide ([celery CONTRIBUTING](https://github.com/celery/celery/blob/HEAD/CONTRIBUTING.rst)) also has no AI wording; whether it governs kombu is not stated.

## 4. What other hard requirements would block an outside bug-fix PR?

### Takeaway
Almost every repository wants a test that fails without the fix and a changelog entry in its own format. The real blockers for outsiders are issue status (assigned, triaged or accepted) and legal sign-off (CLA or DCO).

### Cited Findings

| Requirement | Repositories |
|---|---|
| Issue, ticket or discussion must come first or be approved | [MCP SDK](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md), [fastapi](https://tiangolo.com/open-source/contributing/), [httpx](https://github.com/encode/httpx/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md), [gunicorn](https://github.com/benoitc/gunicorn/blob/HEAD/CONTRIBUTING.md), [django](https://github.com/django/django/blob/HEAD/docs/internals/contributing/writing-code/submitting-patches.txt), [kedro](https://github.com/kedro-org/kedro/blob/HEAD/CONTRIBUTING.md), [panel](https://holoviz.org/contribute/index.html) (non-trivial work), [marimo](https://github.com/marimo-team/marimo/blob/HEAD/CONTRIBUTING.md) (substantial changes) |
| Claim or assignment | [pandas](https://github.com/pandas-dev/pandas/blob/HEAD/doc/source/development/contributing.rst) (`/take`), [MCP SDK](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md) (maintainer assigns), [django](https://github.com/django/django/blob/HEAD/docs/internals/contributing/writing-code/submitting-patches.txt) (claim in Trac) |
| Do **not** ask for assignment | [transformers](https://github.com/huggingface/transformers/blob/HEAD/CONTRIBUTING.md), [MCP SDK](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md), [scrapy](https://github.com/scrapy/scrapy/blob/HEAD/docs/contributing.rst) (issues are not assigned) |
| Issue must be triaged | [scikit-learn](https://github.com/scikit-learn/scikit-learn/blob/HEAD/AGENTS.md), [pandas](https://github.com/pandas-dev/pandas/blob/HEAD/doc/source/development/contributing.rst), [transformers](https://github.com/huggingface/transformers/blob/HEAD/CONTRIBUTING.md) |
| CLA | [marimo](https://github.com/marimo-team/marimo/blob/HEAD/CONTRIBUTING.md) (sign by PR comment; [assigns copyright](https://github.com/marimo-team/marimo/blob/HEAD/GOVERNANCE.md)); [django](https://github.com/django/django/blob/HEAD/docs/internals/contributing/new-contributors.txt) (optional, for non-trivial changes) |
| DCO sign-off | [kedro](https://github.com/kedro-org/kedro/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) (every commit); [ansible-lint](https://github.com/ansible/ansible-lint/blob/HEAD/DCO_1_1.md) (contributors agree to DCO 1.1; no enforcement check confirmed) |
| News fragment | [pytest](https://github.com/pytest-dev/pytest/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md), [pylint](https://github.com/pylint-dev/pylint/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md), [pipx](https://github.com/pypa/pipx/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md), [tox](https://github.com/tox-dev/tox/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md), [filelock](https://github.com/tox-dev/filelock/blob/HEAD/CONTRIBUTING.md), [virtualenv](https://github.com/pypa/virtualenv/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md), [anyio](https://github.com/agronholm/anyio/blob/HEAD/AGENTS.md), [trio](https://github.com/python-trio/trio/blob/HEAD/docs/source/contributing.rst), [reflex](https://github.com/reflex-dev/reflex/blob/HEAD/AGENTS.md), [urllib3](https://github.com/urllib3/urllib3/blob/HEAD/docs/contributing.rst) |
| Entry in a changelog file | [black](https://github.com/psf/black/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) (`CHANGES.md`), [sphinx](https://github.com/sphinx-doc/sphinx/blob/HEAD/doc/internals/contributing.rst) (`CHANGES.rst`), [pandas](https://github.com/pandas-dev/pandas/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) (whatsnew). [scrapy](https://github.com/scrapy/scrapy/blob/HEAD/AGENTS.md) forbids editing its release notes |
| 100% coverage of new code | [pylint](https://github.com/pylint-dev/pylint/blob/HEAD/AGENTS.md), [nox](https://github.com/wntrblm/nox/blob/HEAD/CONTRIBUTING.md), [urllib3](https://github.com/urllib3/urllib3/blob/HEAD/docs/contributing.rst), [trio](https://github.com/python-trio/trio/blob/HEAD/docs/source/contributing.rst), [reflex](https://github.com/reflex-dev/reflex/blob/HEAD/CONTRIBUTING.md) |
| Files outsiders may not touch | [fastapi](https://tiangolo.com/open-source/contributing/): `pyproject.toml`, `uv.lock` |

- Regression tests that fail without the fix are asked for explicitly by [ansible-lint](https://github.com/ansible/ansible-lint/blob/HEAD/docs/contributing.md), [gunicorn](https://github.com/benoitc/gunicorn/blob/HEAD/CONTRIBUTING.md), [anyio](https://github.com/agronholm/anyio/blob/HEAD/.github/pull_request_template.md), [transformers](https://github.com/huggingface/transformers/blob/HEAD/AGENTS.md) and [scikit-learn](https://github.com/scikit-learn/scikit-learn/blob/HEAD/doc/developers/contributing.rst).

### Inferences
- A per-repository configuration needs at least: PR setting, issue rule, allowed labels, claim command, changelog path and naming, coverage rule, CLA/DCO, forbidden files, open-PR cap, attribution trailer and description rule.
- Signing a CLA or a DCO line is a legal statement by the operator. The agent should not produce it. Whether AI-generated code can be certified this way is unsettled; requests raises the copyright question directly.

### Gaps
- CLA and DCO bots enforced only through CI are not visible in the files read, so absence here is not proof that none exists.

## 5. What practice is recommended for disclosure, description, size, evidence, duplicates and review?

### Takeaway
"The operator reviews, then opens" is necessary but not enough. Many projects also want the operator to write the description and replies personally, be able to explain the fix unaided, and have met the problem in real use. Attribution rules contradict each other, so they must be set per repository.

### Cited Findings
- **The person writes the words.** Descriptions or replies must not be AI-written at [numpy](https://github.com/numpy/numpy/blob/HEAD/doc/source/dev/ai_policy.rst), [sphinx](https://github.com/sphinx-doc/sphinx/blob/HEAD/doc/internals/ai-policy.rst), [trio](https://github.com/python-trio/trio/blob/HEAD/CONTRIBUTING.md) (descriptions), [scikit-learn](https://github.com/scikit-learn/scikit-learn/blob/HEAD/doc/developers/contributing.rst), [matplotlib](https://github.com/matplotlib/matplotlib/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) (summary), [pandas](https://github.com/pandas-dev/pandas/blob/HEAD/doc/source/development/contributing.rst) and [fastapi](https://tiangolo.com/open-source/contributing/). [MCP](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md) wants answers from the person, and [holoviz](https://holoviz.org/contribute/index.html) a self-written description.
- **The person opens the PR.** [pandas](https://github.com/pandas-dev/pandas/blob/HEAD/AGENTS.md) bars agents from any GitHub action. [numpy](https://github.com/numpy/numpy/blob/HEAD/doc/source/dev/ai_policy.rst) and [matplotlib](https://github.com/matplotlib/matplotlib/blob/HEAD/doc/devel/contribute.rst) bar agent submission. [marimo](https://github.com/marimo-team/marimo/blob/HEAD/AGENTS.md) requires explicit human instruction.
- **Attribution conflicts.** [pytest](https://github.com/pytest-dev/pytest/blob/HEAD/CONTRIBUTING.rst) wants a `Co-authored-by` or `Assisted-by:` trailer; [requests](https://github.com/psf/requests/blob/HEAD/.github/AI_POLICY.md) closes PRs with an LLM co-author; [panel](https://github.com/holoviz/panel/blob/HEAD/AGENTS.md) wants `Assisted-by:` instead of `Co-Authored-By`; [ansible](https://docs.ansible.com/projects/ansible/latest/community/ai_policy.html) suggests `Assisted-by:`.
- **Disclosure detail.** [pandas](https://github.com/pandas-dev/pandas/blob/HEAD/doc/source/development/contributing.rst) wants tool, model version and effort setting; [numpy](https://github.com/numpy/numpy/blob/HEAD/doc/source/dev/ai_policy.rst) wants the AI-generated parts identified. Across 281 policies, the PR description is the most common place (64.7% of named locations) — [2609.07542](https://arxiv.org/html/2609.07542)
- **Real use.** [MCP](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md) may close submissions where no person actually hit the problem. [transformers](https://github.com/huggingface/transformers/blob/HEAD/AGENTS.md) and [anyio](https://github.com/agronholm/anyio/blob/HEAD/AGENTS.md) reject bugs with no practical effect. [holoviz](https://holoviz.org/contribute/index.html) wants the motivation explained.
- **Size and description.** [virtualenv](https://github.com/pypa/virtualenv/blob/HEAD/docs/development.rst) and [tox](https://github.com/tox-dev/tox/blob/HEAD/docs/development.rst) ask for small, self-contained PRs without cosmetic edits. [scrapy](https://github.com/scrapy/scrapy/blob/HEAD/AGENTS.md) wants one or two sentences; [gunicorn](https://github.com/benoitc/gunicorn/blob/HEAD/CONTRIBUTING.md) wants what was wrong, why it matters and the fix in a few lines.
- **Duplicates.** [pylint](https://github.com/pylint-dev/pylint/blob/HEAD/AGENTS.md) sets out a check to run twice, before starting and right before opening: PRs linked to the issue, a search for unlinked PRs, and recent claims in comments.
- **Draft until green.** [pipx](https://github.com/pypa/pipx/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md), [tox](https://github.com/tox-dev/tox/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) and [virtualenv](https://github.com/pypa/virtualenv/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) ask for a draft until CI passes. [reflex](https://github.com/reflex-dev/reflex/blob/HEAD/CONTRIBUTING.md) does not review PRs with failing tests.
- **Do not weaken tests.** [CPython's guide](https://devguide.python.org/getting-started/ai-tools/index.html) rules out altering or bypassing existing tests to get a pass.
- **Volume.** 2 open PRs at [numpy](https://github.com/numpy/numpy/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md) and across [HoloViz](https://holoviz.org/contribute/index.html). [transformers](https://github.com/huggingface/transformers/blob/HEAD/CONTRIBUTING.md) asks newcomers for one PR at a time.

### Inferences
- The agent should hand the operator a patch, evidence and facts (failing run link, root cause, how the test fails without the fix), not a finished PR body. The operator writes the text.
- A default Claude Code commit trailer suits pytest but not panel, and it would get a PR closed at requests. Turn default trailers off and add the repository's own format.
- Disclose everywhere, including group E. Hiding AI use is what the strictest policies punish most.
- A bug found only by scanning CI logs fails the "real use" test. A failing CI run is evidence, but the operator should also be able to say whom it affects.
- Suggested PR body, in the operator's words: one line on what failed with a link to the run; one or two on the cause; one on the fix; `Fixes #N`; how it was tested; the disclosure.

### Gaps
- No repository read says explicitly that a PR should link the failing CI run. That advice is inferred from the general demand for reproducible evidence.
- No measured effect of disclosure on merge rate was found.

## 6. Is an outside PR that fixes someone else's failing CI, or a failing main branch, welcome?

### Takeaway
No policy text or study found answers this directly. The evidence points one way for other people's open PRs: do not open a competing PR; offer the fix on the existing one. For a failing main branch, a PR is reasonable only when nobody is already on it and the repository takes unsolicited fixes.

### Cited Findings
- Several projects say to improve or comment on the existing PR instead of opening another: [urllib3](https://github.com/urllib3/urllib3/blob/HEAD/docs/contributing.rst), [pylint](https://github.com/pylint-dev/pylint/blob/HEAD/AGENTS.md), [anyio](https://github.com/agronholm/anyio/blob/HEAD/AGENTS.md), [transformers](https://github.com/huggingface/transformers/blob/HEAD/CONTRIBUTING.md). scikit-learn lists opening a PR where one already exists as poor etiquette that can bring a ban — [code of conduct](https://github.com/scikit-learn/scikit-learn/blob/HEAD/CODE_OF_CONDUCT.md)
- transformers limits comments on other people's PRs to a concrete problem or code change, as a short inline comment or suggestion — [AGENTS](https://github.com/huggingface/transformers/blob/HEAD/AGENTS.md)
- **Issues and comments fall under the same AI rules as PRs**, so they are not a way round a PR ban:
  - rich closes issues written by an agent without a reply and ignores agent-written messages to the maintainer — [AI policy](https://github.com/Textualize/rich/blob/HEAD/AI_POLICY.md)
  - Pallets applies its policy to every interaction, comments and reviews included — [policy](https://palletsprojects.com/contributing/llm-ai)
  - numpy and sphinx bar AI-written issue descriptions and comments — [numpy](https://github.com/numpy/numpy/blob/HEAD/doc/source/dev/ai_policy.rst), [sphinx](https://github.com/sphinx-doc/sphinx/blob/HEAD/doc/internals/ai-policy.rst)
  - scikit-learn and pandas extend their policies to issues and comments, with bans possible — [scikit-learn](https://github.com/scikit-learn/scikit-learn/blob/HEAD/CODE_OF_CONDUCT.md), [pandas](https://github.com/pandas-dev/pandas/blob/HEAD/doc/source/development/contributing.rst)
  - requests bars LLM-written review comments; transformers asks people not to post long agent-written reviews — [requests](https://github.com/psf/requests/blob/HEAD/.github/AI_POLICY.md), [transformers](https://github.com/huggingface/transformers/blob/HEAD/CONTRIBUTING.md)
  - MCP may close agent-generated issues when no person has hit the problem and read the output — [CONTRIBUTING](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md)
- A suggested change in a review comment can be applied directly by the PR author — [GitHub docs](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/commenting-on-a-pull-request)
- Duplicate or superseded work is a leading rejection reason: 23%, 22.1% and 12.0% in three samples — [Ehsani](https://arxiv.org/html/2601.15195), [Alam](https://arxiv.org/html/2602.00164), [Watanabe](https://arxiv.org/html/2509.14745v3)
- Common CI repairs hit restricted areas: marimo wants approval before CI workflow or dependency changes — [CONTRIBUTING](https://github.com/marimo-team/marimo/blob/HEAD/CONTRIBUTING.md); fastapi bars outsiders from `pyproject.toml` and `uv.lock` — [guide](https://tiangolo.com/open-source/contributing/)
- scrapy prefers a direct PR with no issue first — [AGENTS](https://github.com/scrapy/scrapy/blob/HEAD/AGENTS.md); MCP wants an issue, not a PR, even for small fixes — [CONTRIBUTING](https://github.com/modelcontextprotocol/python-sdk/blob/HEAD/CONTRIBUTING.md)

### Inferences

Every issue, comment or suggestion below is written and posted by the operator, never by the agent.

| Situation | Suggested route |
|---|---|
| CI fails on someone else's open PR because of that PR's own change | No PR. At most one short suggestion on the line, posted by the operator, and only if the author seems stuck |
| CI fails on someone else's PR for an unrelated reason that also breaks main | Treat as a main-branch failure |
| Main is broken, and an issue or PR already covers it | No PR. The operator may add evidence to the issue, only if it is new |
| Main is broken, nobody is on it, small source or test fix | PR if the repository is in group D or E and its issue rule is met; otherwise an issue in the operator's own words with a reproduction |
| The fix needs workflow, dependency-pin or lockfile changes | Issue first; maintainers usually own these |
| The failure is flaky or an outside service | No PR |

- Maintainers often fix a broken main branch themselves within hours, so a scanned failure can be stale before review ends. Re-run the reproduction on current main right before opening. This is a judgement, not a sourced figure.

### Gaps
- No repository text read addresses outside fixes for failing main-branch CI, and no study measures how such PRs fare. A small check of past merged and closed "fix CI" PRs from non-members in groups D and E would fill this.
- GitHub's rules on who can push to another contributor's PR branch were not confirmed; the docs page returned no usable text.

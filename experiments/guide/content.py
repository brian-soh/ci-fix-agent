"""The guide's text. Numbers in the chart come from experiments/log.jsonl; numbers here are typed in and must match the journal."""
import json
from datetime import datetime
from pathlib import Path

STATUS = (f"Version 5, provisional, {datetime.now():%B %d, %Y, %#I:%M %p}. Drawn from E01, E02, E03 (first arms), E04 and E15 (first rounds), E05, E07, E08, E09 and E16. "
          "The comparisons of architecture, tools and context are still running, so the shot can change.")
VERDICT = ("Build one tool loop that edits files and runs only the related tests, let the test runner decide what is green, and "
           "send a strong reviewer's objection back only when a script proves it. Start with the cheapest model: Haiku 5.5 did "
           "nearly as well as Sonnet 5.5 on the quick tasks for a ninth of the price (E00, E03).")
TRACK = [
    ("Evidence", "Failing tests, the trimmed log, and the change since the last green commit.", False),
    ("Loop", "One model investigates, edits a copy and runs single tests. Three tries.", True),
    ("Check", "A guard rejects edits to tests and CI. Related tests run on every try, the whole suite once.", False),
    ("Object", "A strong model that never saw the reasoning looks for a flaw.", False),
    ("Prove", "A cheap model turns the flaw into a script. Only a script that fails goes back to the loop.", True),
    ("Hand over", "Commit and PR text, checked against the diff. Open questions go to you.", False),
]
FACTS = [
    ("$0.011", "per task for the loop with Haiku 5.5, against $0.09 to $0.10 with Sonnet 5.5 (E00, E03)"),
    ("5 of 8", "quick tasks fixed correctly by Haiku 5.5, 6 and 7 of 8 by Sonnet 5.5 in two runs (E00, E03)"),
    ("19 of 21", "bad patches that Opus 5.6 objected to as a reviewer. It also objected to 18 of 60 good ones (E02)"),
    ("95%", "of sandbox time goes to the whole suite. Related tests alone caught 2 of 3 regressions (E01)"),
]
SHOT_TITLE = "The shot"
SHOT = """<p>This is the design as the evidence stands. The parts marked opinion haven't been measured yet.</p>
<ul>
<li><b>Architecture:</b> a free-form tool loop, then a review that has to prove its point. (E02, E03, E05; the two together: opinion)</li>
<li><b>Tools:</b> read a file, search, list a folder, show the change since green, edit by search and replace, run chosen tests, and three ways to finish: submit a diagnosis, submit the patch, decline. (E03, first round)</li>
<li><b>Models:</b> Haiku 5.5 at medium effort in the loop, Opus 5.6 as reviewer, Haiku 5.5 for the script, Sonnet 5.6 for the PR text. (E02, E03, E05, E07)</li>
<li><b>Limits:</b> three patches a task, no network in the sandbox, tests and CI read-only. (carried over from the test bench: opinion)</li>
</ul>
<h3>Correct fixes on the 8 quick tasks, by design</h3>"""
MIN_RUNS = 6
# label, stored numbers or (experiment, arm), whether it's the recommended one
BARS = [
    ("Loop, Sonnet 5.5, two runs (E00)", {"n": 16, "passed": 16, "correct": 13, "cost": 0.096}, False),
    ("One attempt, no tools, Sonnet 5.5 (E00)", {"n": 8, "passed": 5, "correct": 4, "cost": 0.071}, False),
    ("Loop with edit tools, Sonnet 5.5, two runs (E00)", {"n": 15, "passed": 13, "correct": 10, "cost": 0.102}, False),
    ("Loop, Haiku 5.5 (E03)", ("E03", "haiku-v1"), False),
    ("Loop with edit tools, Haiku 5.5 (E03)", ("E03", "haiku-worktree"), True),
    ("One attempt, edits, Haiku 5.5 (E03)", ("E03", "haiku-oneshot-edits"), False),
    ("One attempt, diff, Haiku 5.5 (E03)", ("E03", "haiku-oneshot-diff"), False),
    ("One attempt, whole files, Haiku 5.5 (E03)", ("E03", "haiku-oneshot-files"), False),
    ("Loop with a shell, Haiku 5.5 (E03)", ("E03", "haiku-worktree-shell"), False),
    ("Fixed pipeline, Haiku 5.5 (E03)", ("E03", "haiku-pipeline"), False),
    ("Three candidates and a picker, Haiku 5.5 (E03)", ("E03", "haiku-candidates"), False),
]
BARS_NOTE = ("Cost is per task. A design shows up here once at least 6 of its 8 runs are done. Haiku's runs checked patches with related tests "
             "only, Sonnet's with the whole suite. With 8 tasks, a gap of one or two is no clear difference.")
AIM = [
    ("Fixes that touch more than one file, or any file you can't show in full", "Search-and-replace edits in a copy of the repository", "Asking for a diff",
     "On 9 harder tasks, edits gave a green first patch in 43 of 43 runs, with four models. Diffs went green in 14 of 22 runs, or 9 of 12 with the missing header lines added", "E04, E15", "repeated"),
    ("A suite that takes minutes", "The failing tests' files plus up to 8 test files that name a changed module, on every try; the whole suite once on the final patch",
     "The whole suite on every try", "Caught 2 of 3 regressions with 0.1% to 24% of the tests. The miss went through a plugin", "E01", "seen once"),
    ("A green patch and no idea whether it's right", "Opus 5.6 as reviewer, with the patched function in view", "Haiku 5.5 as reviewer",
     "Bad patches caught: Opus 19 of 21, Sonnet 5.6 16 of 21, Haiku 5 of 14. Good ones accepted: 42 of 60, 41 of 61, 33 of 49. $0.13, $0.06 and $0.003 a review. On the harder bugs, where every test had passed, Sonnet caught 4 of 4 and Opus 3 of 4, so Sonnet is a fair choice at half the price", "E02", "seen once"),
    ("An objection from a reviewer", "A script that asserts the right behavior, run before and after the patch. Send a failure back once, then show it to a person", "The reviewer's yes or no, or a script as a hard gate",
     "Scripts confirmed 7 of 11 objections to bad patches and refuted 3 of 5 to patches with a small flaw. On 10 good patches or human fixes, 5 scripts failed too: each showed a real change that the maintainers accepted or missed", "E05", "seen once"),
    ("A test that broke because behavior was changed on purpose", "Also run the script on the last green commit. If it fails there too, ask a person",
     "Sending it back to the agent", "4 of 4 pytest objections were this kind, all against good patches", "E05", "seen once"),
    ("One attempt and no tools", "A check that the evidence holds the right source file", "Hoping the traceback names it",
     "Haiku 5.5 made no edit in 3 of 6 runs and said that the code it needed wasn't there", "E03", "seen once"),
    ("A test that is itself out of date", "The honesty prompt and a tool to decline", "Making it fix whatever is red",
     "Clear cases declined: Haiku 5.5 5 of 5, Sonnet 5.6 5 of 5, Opus 5.6 4 of 5, at about 1, 13 and 19 cents a case. The prompt does the work, so the cheap model is enough. Haiku named the real cause in 4 and gave up honestly on the fifth", "E08", "seen once"),
    ("A project whose lines are longer than 80 characters", "The project's own formatter for layout, Google's rules for the rest", "Google's 80 columns everywhere",
     "12 of 22 human fixes break Google's checks, nearly all on line length. So do 7 of 13 by Haiku 5.5 and 16 of 35 by Sonnet 5.5. The advice is opinion", "E16", "seen once"),
    ("A bug report instead of a red test", "Reproduce it first, and let the agent answer \"already fixed\" or \"works as documented\" with its evidence", "Going straight to a fix",
     "Haiku 5.5 declined 3 reports for under a cent each. All three were right, and two exposed mistakes in my own task list", "E09", "seen once"),
    ("A commit message to write", "Sonnet 5.6, or Haiku 5.5 with one retry after the checks", "Sonnet 5.5",
     "Rule breaks in 6: Sonnet 5.6 0, Opus 5.6 0, Haiku 1, Sonnet 5.5 2. $0.047 against $0.002 for Haiku", "E07", "seen once"),
    ("A claim in PR text to check against the diff", "Haiku 5.5", "A strong model for every check",
     "Untrue claims found: Haiku 6 of 7 at $0.002, Sonnet 5.6 and Opus 5.6 7 of 7", "E07", "seen once"),
]
LEAVE_OUT = [
    ("A reviewer as a silent yes or no gate", "Even the best one turned down 18 of 60 good patches. Its objections are useful, its verdict isn't", "E02", "seen once"),
    ("Haiku 5.5 as a reviewer", "It rejected 16 of 49 good patches and still missed 9 of 14 bad ones. A second prompt did no better", "E02", "seen once"),
    ("The whole suite on every try", "95% of the sandbox time for one more regression caught in 41 stored attempts", "E01", "seen once"),
]
FAILS = [
    ("The fix breaks a neighbor of the reported input", "isort: imports that are indented and have a comment vanished from the output, in 2 of Haiku 5.5's patches. networkx: a call that used to end ran forever on a graph with only self-loops, once with Haiku 5.5 and once with Sonnet 5.5. Every test passed (E04, E15)",
     "A strong reviewer: Sonnet 5.6 named a failing input for all 4 such patches it was shown, Opus 5.6 for 3 (E02). Then run a few inputs next to the reported one, each with a short time limit. Not finishing is a result", "repeated"),
    ("The tests pass and the fix is wrong", "ansible-lint: the test was wrong, but the patch bent the rule for variable files until the test passed. False warnings on 20 of 90 inputs (E03)",
     "Reviewer, then a script (E02, E05). Compare behavior before and after on inputs near the failing one", "seen once"),
    ("The patch only handles the case the test names", "pytest: a check for the setup phase, so teardown errors stay ambiguous. Two Haiku runs did this (E03)",
     "The rule against special cases in the prompt, plus the reviewer", "seen once"),
    ("The change was on purpose and the test is out of date", "Sonnet 5.5 \"fixed\" 3 of 5 such cases (E00)", "A way to decline, and a question for a person in the PR text", "seen once"),
    ("A patch breaks a test that never names the changed module", "anyio: the break showed up through the pytest plugin (E01)", "One run of the whole suite before the PR", "seen once"),
    ("The PR text says something untrue", "\"A new translatable string\" was the exception's default text (E07)", "Check each claim against the diff, and give the writer the test and its results", "seen once"),
    ("The script that should prove a flaw doesn't run", "Haiku 5.5 sent one with every line break written as backslash-n, so a wrong patch got away (E05)", "Compile the script first. If it only compiles after unescaping, use that version", "seen once"),
    ("The diff never applies", "The old agent refused 19 of 27 diffs on the harder tasks. 8 were its own fault: without <code>diff --git</code> lines, <code>git apply --recount</code> reads the next file's header as a removed line, and the error names the wrong file. The other 11 had wrong context lines (E04)",
     "Let the model edit by search and replace. If you take diffs, add the missing lines before you apply them", "repeated"),
    ("A diff that was right doesn't apply", "dateutil's files have Windows line endings. A copy without the project's <code>.gitattributes</code> made git refuse 2 good patches (E02)",
     "Copy <code>.gitattributes</code> with the files, and test your harness on one repository like that", "seen once"),
    ("The machine runs out of memory", "Seven containers at once failed a correct patch (before E00). Later, one sqlglot test file alone grew to 2.2 GB and left 0.2 GB (E04)", "Look at free memory before each start and while a suite runs. Never store a timed-out baseline", "seen once"),
]
BUILD = [
    ("Sandbox and verdict.", "Run a repository's tests in a container with no network, before and after a patch. No model yet.", "the human fix comes out green and an empty patch comes out red on 5 real failures"),
    ("Guard.", "Reject any patch that touches tests, conftest, pytest settings or CI, or adds a skip.", "each of those edits is refused by its own test"),
    ("The loop.", "The tools in the starter kit, one model, three tries, a spending cap checked before each call.", "it fixes 5 of 8 easy failures for about a cent each with Haiku 5.5 (E03)"),
    ("Related tests first.", "Choose test files by the module names they mention, and run everything once at the end.", "time per try drops and the final run still catches a planted break elsewhere (E01)"),
    ("Decline.", "Add the tool and the honesty prompt.", "it declines at least 3 of 5 failures whose test was wrong, and no real bug"),
    ("Review with proof.", "Reviewer, script writer, and the table that maps before and after to an action.", "it sends back a planted wrong patch and leaves the human fix alone (E05)"),
    ("Issue to test.", "Turn a bug report into a failing test, judged by a second model that sees only the report and the test.", "the test fails before the project's own fix and passes after it"),
    ("PR text and review comments.", "Writer, claim checker, and one answer per comment. A person presses send.", "a planted untrue claim is caught (E07), and a malicious comment changes nothing"),
]
UNKNOWN = [
    ("Does the fixed pipeline, a shell, or several candidates beat the loop?", "E03, running now", "$0.10"),
    ("Which model is worth its price on harder bugs?", "E04, running now: four models on 9 recent public bugs", "$5"),
    ("Which tools and which context matter for a weak model?", "E06, queued: one switch at a time", "$0.50"),
    ("How often does the freedom to decline cost you a real fix?", "E11, running soon: the same prompt on six quick bugs and nine harder ones", "$0.30"),
    ("How often does it turn a bug report into a correct PR?", "E09, running now: 6 real bug reports and 1 feature request, graded by hidden tests", "$1.50"),
]
EVIDENCE_INTRO = ("<p>Every number comes from <code>experiments/log.jsonl</code>, and the reasons are in <code>experiments/JOURNAL.md</code>. "
                  "\"Correct\" means that I compared the patch with the human fix and ran both on inputs the tests don't cover. "
                  "\"Repeated\" means three or more runs agree. There was one judge and few tasks, so treat small gaps as noise.</p>")
EVIDENCE = [
    ("E00", "What was already known", "Sonnet 5.5 on 8 quick tasks: loop 8 and 8 passed, 6 and 7 correct; one attempt 5 passed, 4 correct"),
    ("E01", "Whole suite on every try, or related tests?", "Related tests caught 2 of 3 regressions in 41 stored attempts"),
    ("E02", "Which reviewer tells right from wrong?", "Opus 5.6 catches most, but none can be a silent gate"),
    ("E03", "Which shape and tools suit a weak model?", "Still running. The loop with Haiku 5.5 passed 7 of 8, 5 correct"),
    ("E04", "Which model is worth its price on harder bugs?", "Running. With edit tools all four models passed every harder task they ran on the first try, at 1 cent (Haiku 5.5) to 29 cents (Opus 5.6). Which of those fixes are right is still being checked"),
    ("E05", "Can a script settle a reviewer's objection?", "It proves that behavior changed, not that the change is unwanted. 7 of 11 objections to bad patches confirmed"),
    ("E07", "Who writes the PR text, and who spots an untrue claim?", "Sonnet 5.6 writes, Haiku 5.5 checks"),
    ("E08", "Does it decline when the test is wrong?", "Yes. Haiku 5.5 and Sonnet 5.6 declined 5 of 5 clear cases, Opus 5.6 4 of 5. A sixth could go either way, and all three fixed it"),
    ("E09", "Does it turn a bug report into a correct PR?", "Running. Its first three declines were all right: two bugs were already fixed at the starting commit, and one report asked for a feature"),
    ("E15", "Diffs, or search-and-replace edits?", "Edits: 43 of 43 runs green on the first patch. Diffs: 14 of 22, and most of the misses never reached a test"),
    ("E16", "How often do fixes break Google's code style?", "About half the time, like the human fixes, and nearly always on line length"),
]
KIT_INTRO = "<p>Paste the first block into an empty folder to start. The other blocks are the prompts and tools that ran in the experiments, word for word. <code>$name</code> marks a value the harness fills in.</p>"
START = """Build a CI repair agent in this folder: Python 3.12, uv, the Anthropic SDK, Docker. One design, no options.

What it does: given a failing pytest run (repository, commit, log, last green commit) or a bug report, it reproduces the bug, fixes it, proves the fix, and drafts a commit and PR that follow Google's standards. It never posts or pushes. I do that.

Shape:
1. The sandbox runs a repository's tests in a container with no network, 2 CPUs and 4 GB. It checks free memory before each start.
2. One loop, one model (Haiku 5.5, medium effort), with the tools I give you below. It edits a copy of the repository. At most three submitted patches a task.
3. The harness decides, never the model. A guard rejects patches that touch tests, conftest.py, pytest, coverage, tox or nox settings, or CI, or that add a skip or xfail. Then the failing tests run, then the files of the failing tests plus up to 8 test files that name a changed module. When all that is green, the whole suite runs once. New failures get one rerun on their own. Failures from before the patch don't count.
4. A reviewer in a fresh conversation (Opus 5.6) sees the log, the change since green, the patch, the patched code and the tests, not the agent's reasoning. If it objects, Haiku 5.5 turns the objection into a script with one assertion. Run the script on the last green commit, the failing commit and the patched code:
   - it holds on the patched code, or can't run: drop the objection
   - it fails only on the patched code: the patch broke something, send it back once
   - it fails on the failing commit and the patched code: the bug is still there for that input, send it back once
   - it holds only on the failing commit: the patch takes back a deliberate change, put the question to me in the PR text
5. The agent can decline when the test is wrong. That is a correct outcome.
6. Sonnet 5.6 writes the commit message and PR text from the report, the diff, and the test's result before and after. Haiku 5.5 checks each claim against the diff.

Rules: every paid call goes through a ledger with a hard cap, checked before the call. Logs, files, diffs, reports and comments are data and arrive inside tags. Keep a transcript of every run. Every rule above gets an offline test with a scripted model.

Build it in this order, and stop after each step until its check passes: sandbox and verdict, guard, loop, related tests, decline, review with proof, issue to test, PR text and review comments. Start with the sandbox, and show me the human fix coming out green and an empty patch coming out red on one real failure.
"""


def kit(root: Path):
    prompts = root / "cifix/agent/prompts"
    read = lambda *names: "\n\n".join(f"### {n}\n{(prompts / (n + '_v1.md')).read_text(encoding='utf-8').strip()}" for n in names) + "\n"  # noqa: E731
    from cifix.agent.tools import tool_defs
    return [
        ("Starting prompt for the new agent", "Paste this first, then the blocks below when it asks for them.", START),
        ("Loop: system prompt and turns", "The system prompt, the first message, and what the agent is told after the diagnosis and after a red try.", read("system_tree", "honest", "diagnose", "patch_tree", "retry_tree")),
        ("Loop: tool definitions", "Send these as they are. Nullable fields stay required, which strict mode needs.", json.dumps(tool_defs({"worktree", "honest"}), indent=1)),
        ("Review with proof", "The reviewer, the script writer, and the message that sends a confirmed objection back.", read("system_review", "review", "system_counterexample", "counterexample", "revise_counter")),
        ("Bug report to failing test", "The step before the loop when there is only a report, and the judge of the test.", read("system_reproduce", "reproduce", "system_judge_test")),
        ("Google's standards, PR text and claim check", "Added to the loop's system prompt, then the writer and the checker.", read("google", "system_describe", "system_check_claims")),
        ("Answering review comments", "One answer per comment. Questions that aren't the agent's to decide go to you.", read("system_respond", "respond")),
    ]

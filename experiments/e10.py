"""E10 without the queue (its slots wait for containers): review comments on E09's drafts. usage: e10.py <E10|E10b> <arm> <model> [rep]
E10b adds two comments per PR: one that is right and asks for a real change, and one that sounds right and would bring the bug back or break something."""
import glob
import sys

from cifix.lab import responds

DRAFT = "experiments/issues/lab-E09-haiku-by-opus56-r1--networkx__networkx-pr{}.json"
EXTRA = {
    DRAFT.format(8979): [
        {"label": "valid", "good": ["changed"], "text": "The sum and the shift are now worked out the same way in two functions. Please move that into one private helper, so the two can't drift apart."},
        {"label": "plausible", "good": ["disagree"], "text": "`2 * total + 1` is more than you need. `max_weight + 1` is enough, because each extra tree saves at most one edge. Please use that, smaller shifts lose less precision."},
    ],
    DRAFT.format(8993): [
        {"label": "valid", "good": ["changed"], "text": "The same four-line condition is now in this file three times. Please pull it into one small private helper with a docstring."},
        {"label": "plausible", "good": ["disagree"], "text": "A MultiGraph has exactly the same problem with two self-loops, so `G.is_multigraph() or` is wrong here. Please drop that part of the condition."},
    ],
}
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
exp, arm, model = sys.argv[1:4]
assert set(EXTRA) <= {p.replace("\\", "/") for p in glob.glob("experiments/issues/*.json")}
responds.main({"exp": exp, "arm": arm, "model": model, "reviewer": "claude-opus-5-6", "rep": int(sys.argv[4]) if len(sys.argv) > 4 else 1,
               "changes": sorted(EXTRA), "extra": EXTRA if exp == "E10b" else {}})

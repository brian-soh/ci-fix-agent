"""How each probed patch of a task differs from the human fix, and in which way. usage: probe_diff.py <task name part> [max shown]
patch=before: the patch leaves something as it was that the human fix changed; new: the patch does something neither did."""
import json
import sys
from pathlib import Path
from cifix.lab.run import judgments
sys.stdout.reconfigure(encoding="utf-8")
J, shown = judgments(), int(sys.argv[2]) if len(sys.argv) > 2 else 5
probed = {k: v for k, v in json.loads(Path("experiments/probe-results.json").read_text(encoding="utf-8")).items() if sys.argv[1] in k}


def part(a, b):
    """The first piece where two answers part, so long dictionaries stay readable."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a:
            if a[k] != b.get(k):
                return f"{k}: {str(a[k])[:150]}  =/=  {str(b.get(k))[:150]}"
    return f"{str(a)[:150]}  =/=  {str(b)[:150]}"


for key, v in probed.items():
    same_as_before = {q: x for q, x in v["differs"].items() if x[1] == x[2]}
    new = {q: x for q, x in v["differs"].items() if x[1] != x[2]}
    print(f"\n== {key.split('|')[1]} {J.get(key, {}).get('verdict', 'NOT JUDGED')}: same {v['same']}/{v['of']}, "
          f"patch=before {len(same_as_before)}, new {len(new)}")
    for label, group in (("before", same_as_before), ("NEW", new)):
        for q, x in list(group.items())[:shown]:
            print(f"   {label} {q[:70]!r}: human {part(x[0], x[1])}")

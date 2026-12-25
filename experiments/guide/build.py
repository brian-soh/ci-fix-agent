"""Build the guide from content.py, the prompts and the log. usage: uv run python experiments/guide/build.py"""
import importlib.util
import json
import statistics
from html import escape
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
OUT = ROOT / "reports" / "Speargun guide.html"
spec = importlib.util.spec_from_file_location("content", HERE / "content.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
ROWS = [json.loads(line) for line in (ROOT / "experiments/log.jsonl").read_text(encoding="utf-8").splitlines()]
SURE = {"repeated": "repeated", "seen once": "once", "opinion": "opinion"}


def table(heads: list[str], rows: list[tuple]) -> str:
    def cell(head: str, value: str) -> str:
        if head == "How sure":
            value = f'<span class="sure {SURE[value]}">{value}</span>'
        return f'<td data-l="{escape(head)}">{value}</td>'
    head = "".join(f"<th>{h}</th>" for h in heads)
    return (f'<table class="stack"><thead><tr>{head}</tr></thead><tbody>'
            + "".join("<tr>" + "".join(cell(h, v) for h, v in zip(heads, r, strict=True)) + "</tr>" for r in rows) + "</tbody></table>")


def arm(exp: str, name: str, tasks: set[str] | None = None) -> dict | None:
    """Finished runs of an arm: counts, cost and time per task."""
    rows = [r for r in ROWS if r.get("exp") == exp and r.get("arm") == name and "passed" in r and r["ended"] != "aborted" and (not tasks or r["task"] in tasks)]
    if not rows:
        return None
    return {"n": len(rows), "passed": sum(bool(r["passed"]) for r in rows), "correct": sum(r["correct"] is True for r in rows),
            "cost": statistics.mean(r["cost_usd"] for r in rows), "seconds": statistics.median(r.get("seconds") or 0 for r in rows)}


def bars() -> str:
    out = []
    for label, source, hot in c.BARS:
        a = source if isinstance(source, dict) else arm(*source)
        if a is None or a["n"] < c.MIN_RUNS:
            continue
        good, bad = 100 * a["correct"] / a["n"], 100 * (a["passed"] - a["correct"]) / a["n"]
        out.append((a["correct"] / a["n"], a["cost"], f'<div class="bar{" hot" if hot else ""}" role="row"><span role="cell">{label}</span><i role="cell" aria-label="{a["correct"]} correct, {a["passed"]} passed of {a["n"]}">'
                   f'<span class="c" style="width:{good:.1f}%"></span><span class="p" style="width:{bad:.1f}%"></span></i>'
                   f'<em role="cell">{a["correct"]} correct, {a["passed"]} passed of {a["n"]}, ${a["cost"]:.3f}</em></div>'))
    return "".join(html for *_, html in sorted(out, key=lambda x: (-x[0], x[1])))


def kit() -> str:
    parts, n = [c.KIT_INTRO], 0
    for title, why, text in c.kit(ROOT):
        n += 1
        parts.append(f'<details{" open" if n == 1 else ""}><summary>{title}</summary><p>{why}</p><button data-copy="k{n}">Copy</button><pre id="k{n}">{escape(text)}</pre></details>')
    return "".join(parts)


fill = {
    "status": c.STATUS, "verdict": c.VERDICT, "shot_title": c.SHOT_TITLE, "shot": c.SHOT, "bars": bars(), "bars_note": c.BARS_NOTE,
    "track": "".join(f'<li{" class=hot" if hot else ""}><b>{name}</b>{text}</li>' for name, text, hot in c.TRACK),
    "facts": "".join(f"<div><b>{n}</b>{text}</div>" for n, text in c.FACTS),
    "aim": table(["When you have", "Use", "Not", "Numbers", "Experiment", "How sure"], c.AIM),
    "out": table(["What", "Why", "Experiment", "How sure"], c.LEAVE_OUT),
    "fails": table(["What goes wrong", "Seen in", "Guard", "How sure"], c.FAILS),
    "build": "".join(f"<li><b>{name}</b> {what}<br><span class=soft>Works when: {check}</span></li>" for name, what, check in c.BUILD),
    "kit": kit(),
    "unknown": table(["Question", "Cheapest experiment that settles it", "About"], c.UNKNOWN),
    "evidence": c.EVIDENCE_INTRO + table(["Id", "Question", "What came out"], c.EVIDENCE),
}
page = (HERE / "template.html").read_text(encoding="utf-8")
for key, value in fill.items():
    assert "{{" + key + "}}" in page, key
    page = page.replace("{{" + key + "}}", value)
assert "{{" not in page.replace("${{", ""), page[page.index("{{"):][:60]
OUT.write_text(page, encoding="utf-8", newline="\n")
print(OUT, len(page) // 1024, "KB")

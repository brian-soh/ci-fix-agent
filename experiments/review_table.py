"""One row per labelled patch, one column per reviewer arm: + right, x wrong."""
import json, sys
rows = [r for r in map(json.loads, open("experiments/log.jsonl", encoding="utf-8")) if r.get("exp") == sys.argv[1] and r["ended"] == "reviewed"]
arms = sorted({r["arm"] for r in rows}); by = {}
for r in rows: by.setdefault((r["good"], r["patch_key"], r["label"], r["source"][:40]), {})[r["arm"]] = r
print("arms:", arms)
for k, v in sorted(by.items()):
    print("good" if k[0] else "BAD ", " ".join(("+" if v[a]["right"] else "x") if a in v else "." for a in arms), k[1][:62], k[2], k[3][:22], {a[:8]: v[a]["defect"][:14] for a in arms if a in v and not v[a]["accepted"]})
if len(sys.argv) > 2:
    for k, v in by.items():
        if sys.argv[2] in k[1]:
            for a in arms:
                if a in v: print("\n##", a, k[1], "good" if k[0] else "BAD", v[a]["defect"], "\n", v[a]["evidence"][:900])

import json, isort, itertools
out = {}
def run(name, src, **kw):
    r = {}
    for what, f in {"code": lambda: isort.code(src, **kw), "check": lambda: isort.check_code(src, **kw),
                    "imports": lambda: [str(i) for i in isort.find_imports_in_code(src, **kw)]}.items():
        try: r[what] = f()
        except Exception as e: r[what] = f"{type(e).__name__}: {e}"
    try:
        compile(src, "x", "exec")
        try: compile(r["code"], "x", "exec"); r["still parses"] = True
        except SyntaxError: r["still parses"] = False
    except SyntaxError: pass
    out[name] = r
heads = ["import sys;", "import sys; import abc;", "import sys; x = 1;", "from b import z, a;", "import sys; import abc", "import sys; x = 1", "    import sys;", "import sys ;", "import sys;;", "x = 1; import sys", 'x = "a;b"', "import sys; from b import ("]
tails = ["", " # comment", "# comment", " # a; b", " # import foo", " # isort: skip", " # noqa", " # isort:skip", "  ", " # x # y", " # noqa: E401"]
for h, t in itertools.product(heads, tails):
    src = h + t + "\n" + ("    b, a)\n" if h.endswith("(") else "") + "import os\nimport a\n"
    if h.startswith("    "): src = "if x:\n" + h + t + "\n    import os\n"
    run(f"{h!r}{t!r}", src)
    if "noqa" in t: run(f"noqa {h!r}{t!r}", src, honor_noqa=True)
    if t in (" # comment", " # isort: skip"): run(f"float {h!r}{t!r}", "x = 1\n" + src, float_to_top=True)
print("@@PROBE@@" + json.dumps(out))

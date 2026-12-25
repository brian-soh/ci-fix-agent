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
    except SyntaxError: r["input"] = "invalid"
    out[name] = r
opens = ["from pkg.mod import (\n    y,\n", "from pkg.mod import (\n    y\n", "from pkg.mod import (  # why\n    y,  # z\n    b,\n", "from pkg.mod \\\n    import (\n    y,\n", "import os\nfrom pkg.mod import (y,\n", "from a import (\n    y,\n    ) ; from b import (\n    z,\n", "from pkg.mod import (\n    y,  # (c)\n    # ); not here\n"]
closes = [")", ");", ") ;", "); import os", "); x = 1", ");x=1", ") ; x = 1", "); import os  # note", '); x = "a#b"', "); f(1)", "); f(\n    1)", "); x = (1,\n    2)", "); from c import d", "); from c import (\n    d,\n)", "); import os; import abc", ")  # ; import os", "); x = 1; # c", '); x = ")"', "); x = '('", ") # isort: skip", "); import os # isort: skip"]
for (i, o), c in itertools.product(enumerate(opens), closes):
    src = o + c + "\nimport zlib\nimport abc\n\nprint(1)\n"
    run(f"{i} {c!r}", src)
    if i in (0, 3): run(f"float {i} {c!r}", "import sys\ny = 2\n" + src, float_to_top=True)
    if i == 0: run(f"black {i} {c!r}", src, profile="black"); run(f"single {i} {c!r}", src, force_single_line=True)
print("@@PROBE@@" + json.dumps(out))

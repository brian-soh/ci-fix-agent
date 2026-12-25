import json
from nox.manifest import _normalize_arg, _normalized_session_match
out = {}
for a in ["test(arg='Jane')", 'test ( arg = "Jane" )', "test (arg='Jane')", " test(arg='Jane')", "test", " test ", "test()", "test( )", "test (x", "a b (c=1)", "test-3.12(a=1, b=2)", "test-3.12( b=2, a=1 )",
          "test  ('x')", "test\t(x=1)", "test(x=(1, 2))", "test(x='a (b)')", "test (x='a (b)')", "", "(", "(a=1)", " (a=1)", "test(a=1) ", "te st"]:
    try: out[a] = _normalize_arg(a)
    except Exception as e: out[a] = f"{type(e).__name__}: {e}"
print("@@PROBE@@" + json.dumps(out))

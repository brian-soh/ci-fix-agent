import json
from packaging.requirements import Requirement
out = {}
specs = ["===0,>= 0", "===0, >=0", "===0,!= 1.0", " (===0,>= 0)", "===0,>=0", "===bar===", "===a,>=1", ">=1,===a", ">= 1 , ===a", "===a , != 1.0", "===a", " === a", "=== a", "===a,", "===a,,>=1", "===a b", "===a >=1", "(===a)", " (===a", "===a)",
         "===a;python_version>='3'", "===a ; python_version >= '3'", "===a,>= 1 ; python_version >= '3'", "===a,==1.*", "===a, ~=1.4.2", "===a,===b", "===a, === b", "===1.0+local,>= 1", "===a;b", "===", "=== ,>=1", "===a,foo", "===a, foo", "===a,>= foo",
         "===1.0,<2, >1", ">=1, <2", ">=1 <2", "~=1.4", "==1.*", ">=1.*", "[x]===a, >=1", "[x,y] (===a, >=1)", " @ https://e.com/a", " @ https://e.com/a ; python_version>'3'", "===a@b", "===a#c", "===a|b,>=1", "===\ta,>= 1", "===a\t,\t>= 1", "===a,\n>=1", "(===a,>=1);python_version>'3'", ""]
for s in specs:
    for name in ("foo", "x"):
        try:
            r = Requirement(name + s)
            out[name + s] = [r.name, sorted(r.extras), sorted((x.operator, x.version) for x in r.specifier), str(r.specifier), str(r.marker), str(r.url), str(r), str(Requirement(str(r)))]
        except Exception as e: out[name + s] = f"{type(e).__name__}: {str(e)[:160]}"
print("@@PROBE@@" + json.dumps(out))

import json, black
A, B = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa(first_argument)", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb(second_argument)"
S = {
 "assert eq": f"assert {A} == {B}\n", "assert paren": f"assert ({A} == {B})\n", "assert inner paren": f"assert ({A}) == ({B})\n",
 "assert short": "assert some_function(argument) == other_function(argument)\n",
 "assert short paren": "assert (some_function(argument) == other_function(argument))\n",
 "assert short split": "assert (\n    some_function(argument)\n    == other_function(argument)\n)\n",
 "assert exact fits": "assert xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx(first) == yyyyyyyyyyyyyyyyyyyyyyyyyyyyy(second_arg)\n",
 "standalone comment left": "assert (\n    # comment\n    " + A + "\n) == " + B + "\n", "standalone comment mid": f"assert (\n    {A}\n    # comment\n    == {B}\n)\n",
 "standalone short": "assert (\n    # comment\n    a\n) == b\n", "standalone right": "assert a == (\n    # comment\n    b\n)\n",
 "eol comment left": f"assert (\n    {A}  # why\n    == {B}\n)\n", "eol comment right": f"assert (\n    {A}\n    == {B}  # why\n)\n",
 "type ignore left": f"assert (\n    {A}  # type: ignore\n    == {B}\n)\n", "type ignore right": f"assert (\n    {A}\n    == {B}  # type: ignore\n)\n",
 "type ignore end": f"assert {A} == {B}  # type: ignore\n",
 "return eq": f"def f():\n    return {A} == {B}\n", "return plus": f"def f():\n    return {A} + {B}\n", "assign plus": f"xxxxxxx = {A} + {B}\n", "assign eq": f"xxxxxxx = {A} == {B}\n",
 "assign comment": f"xxxxxxx = (\n    # c\n    {A}\n    + {B}\n)\n", "assign long head fits": "some_object.attribute_name = first_call(argument_one) + second_call(argument_two_x)\n",
 "assign long head": "some_object.attribute_name_that_is_long = first_call(argument_one, two) + second_call(argument_two_x)\n",
 "if eq": f"if {A} == {B}:\n    pass\n", "if in": f"if {A} in {B}:\n    pass\n", "if not in": f"if {A} not in {B}:\n    pass\n", "while lt": f"while {A} < {B}:\n    pass\n",
 "for in": f"for x in {A} + {B}:\n    pass\n", "await": f"async def f():\n    assert await {A} == {B}\n", "nested call": f"foo({A} == {B})\n",
 "redundant parens cmp": f"assert (({A}) == ({B}))\n", "redundant parens short": "assert ((a) == (b))\n", "collection right": f"assert {A} == [1111111111, 2222222222, 3333333333, 4444444444]\n",
 "magic comma": f"assert aaaaaaaaaaaaaaaaaaaa(\n    x,\n) == {B}\n", "three ops": f"assert {A} == {B} == ccccccc\n", "chain plus": f"x = {A} + {B} + ccccccccccccccc(1)\n",
 "too long left": f"assert {'a' * 90}(x) == b(y)\n", "string right": f"assert {A} == 'some string literal that is long enough to split'\n", "yield": f"def g():\n    yield {A} | {B}\n", "del": f"del {A}[1], {B}[2]\n",
 "lambda": f"f = lambda: {A} == {B}\n", "unpack": f"a, b = {A} + {B}\n", "deep": f"class C:\n    def f(self):\n        if x:\n            assert {A} == {B}\n",
 "multi comment": f"assert (\n    # one\n    # two\n    {A}\n    == {B}\n)\n", "comment before op": f"x = (\n    {A}\n    # c\n    + {B}\n)\n",
}
out = {}
for mode_name, mode in {"preview": black.Mode(preview=True), "unstable": black.Mode(preview=True, unstable=True), "stable": black.Mode(), "narrow": black.Mode(preview=True, line_length=60)}.items():
    for k, s in S.items():
        try:
            once = black.format_str(s, mode=mode); twice = black.format_str(once, mode=mode)
            out[f"{mode_name}: {k}"] = once if once == twice else "UNSTABLE\n" + once + "---\n" + twice
        except Exception as e:
            out[f"{mode_name}: {k}"] = f"{type(e).__name__}: {str(e)[:200]}"
print("@@PROBE@@" + json.dumps(out))

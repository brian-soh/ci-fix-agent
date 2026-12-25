import json, black
S = {
 "plain skip import, stmt": "import a  # fmt: skip\nx = 1\n", "plain skip from, stmt": "from a import (b)  # fmt: skip\nx = 1\n",
 "multi skip, stmt": "from a import (\n    b,\n)  # fmt: skip\nx = 1\n", "multi skip; stmt same line": "from a import (\n    b,\n); x = 1  # fmt: skip\ny = 2\n",
 "one line ; skip": "import a; x = 1  # fmt: skip\ny = 2\n", "one line ; import skip": "import a; import b  # fmt: skip\ny = 2\n",
 "multi ; import": "from a import (\n    b,\n); import c  # fmt: skip\ny = 2\n", "skip then blank": "import a  # fmt: skip\n\nx = 1\n", "skip then two blanks": "import a  # fmt: skip\n\n\nx = 1\n",
 "skip then import": "import a  # fmt: skip\nimport b\nx = 1\n", "skip then comment": "import a  # fmt: skip\n# c\nx = 1\n", "multi skip then comment": "from a import (\n    b,\n)  # fmt: skip\n# c\nx = 1\n",
 "off on import": "# fmt: off\nimport   a\n# fmt: on\nx = 1\n", "off on two imports": "# fmt: off\nimport   a\nimport  b\n# fmt: on\nx = 1\n", "off on import stmt": "# fmt: off\nimport   a\ny  = 1\n# fmt: on\nx = 1\n",
 "in function skip": "def f():\n    import a  # fmt: skip\n    x = 1\n", "in function multi": "def f():\n    from a import (\n        b,\n    )  # fmt: skip\n    x = 1\n", "in try": "try:\n    import a  # fmt: skip\nexcept E:\n    pass\n",
 "in if multi": "if x:\n    from a import (\n        b,\n    )  # fmt: skip\n    y = 1\n", "skip def": "import a  # fmt: skip\ndef f(): pass\n", "skip class": "from a import (\n  b)  # fmt: skip\nclass C: pass\n",
 "normal import": "import a\nx = 1\n", "normal multi": "from a import (\n    b,\n)\nx = 1\n", "call then import skip": "f(\n 1); import a  # fmt: skip\nx = 1\n", "skip not import": "x   = 1  # fmt: skip\ny = 2\n",
 "skip string ;": "from a import (\n    b,\n); x = ';import '  # fmt: skip\ny = 2\n", "skip hash": "from a import (\n    b,  # c; d\n)  # fmt: skip\ny = 2\n", "future": "from __future__ import annotations  # fmt: skip\nx = 1\n",
}
out = {}
for mode_name, mode in {"stable": black.Mode(), "preview": black.Mode(preview=True), "pyi": black.Mode(is_pyi=True)}.items():
    for k, s in S.items():
        try: out[f"{mode_name}: {k}"] = black.format_str(s, mode=mode)
        except Exception as e: out[f"{mode_name}: {k}"] = f"{type(e).__name__}: {str(e)[:200]}"
print("@@PROBE@@" + json.dumps(out))

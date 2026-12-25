import json, os, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from virtualenv.seed.embed.pip_invoke import PipInvoke
out = {}
def case(name, exe, first, body=b"import sys\n", member="pip"):
    d = Path(tempfile.mkdtemp())
    lib, scripts = d / "lib", d / "bin"
    info = lib / f"{member}-1.0.dist-info"
    info.mkdir(parents=True); scripts.mkdir()
    exe = str(d / exe)
    script = scripts / member
    script.write_bytes(first.replace(b"EXE", exe.encode()) + body); script.chmod(0o755)
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {member}\nVersion: 1.0\n")
    (info / "RECORD").write_text(f"../bin/{member},sha256=x,1\n{member}-1.0.dist-info/RECORD,,\n")
    creator = SimpleNamespace(exe=Path(exe), purelib=lib, platlib=lib, script_dir=scripts)
    me = SimpleNamespace(distribution_to_versions=lambda: {"pip": "1"})
    try:
        PipInvoke._rewrite_launchers(me, creator)
        out[name] = [script.read_bytes().decode("utf-8", "replace").replace(str(d), "D"), "sha256=x,1" in (info / "RECORD").read_text(), oct(script.stat().st_mode)]
    except Exception as e:
        out[name] = f"{type(e).__name__}: {e}"
long = "x" * 140 + "/python"
for label, exe in {"plain": "bin/python", "space": "my env/bin/python", "tab": "my\tenv/bin/python", "long": long, "unicode": "é/bin/python", "nbsp": "a\u00a0b/python"}.items():
    case(f"{label} simple", exe, b"#!EXE\n")
    case(f"{label} quoted", exe, b'#!"EXE"\n')
    case(f"{label} exec", exe, b"#!/bin/sh\n'''exec' \"EXE\" \"$0\" \"$@\"\n' '''\n")
    case(f"{label} args", exe, b"#!EXE -E\n")
case("other python", "my env/bin/python", b"#!/usr/bin/env python\n")
case("other with space", "my env/bin/python", b"#!/usr/bin/env python3 -x\n")
case("crlf", "my env/bin/python", b"#!EXE\r\n")
case("no newline", "my env/bin/python", b"#!EXE", b"")
case("not selected", "my env/bin/python", b"#!EXE\n", member="other")
print("@@PROBE@@" + json.dumps(out))

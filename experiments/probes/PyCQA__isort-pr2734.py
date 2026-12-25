import json, itertools, subprocess, sys, tempfile
from pathlib import Path
import isort
from isort.settings import Config
out = {}
def run(name, f):
    try: out[name] = f()
    except Exception as e: out[name] = f"{type(e).__name__}: {e}"
src = "import zlib\nimport tensorflow\nimport abc\nimport torch\nfrom torch import nn\nfrom tensorflow import keras\nimport numpy\nfrom . import local\nimport b10\nimport b9\nfrom torch.utils import data\n"
names = [["torch", "tensorflow"], ["tensorflow", "torch"], ["zlib", "abc"], ["b10", "b9", "torch"], ["torch"], [], ["missing", "torch"], ["torch", "torch", "abc"], [f"m{i}" for i in range(12)] + ["torch", "tensorflow"], ["torch.utils", "torch"], ["numpy", "b9", "b10", "tensorflow", "torch"]]
modes = [{}, {"force_sort_within_sections": True}, {"length_sort": True}, {"force_sort_within_sections": True, "length_sort": True}, {"force_alphabetical_sort": True}, {"lexicographical": True}, {"from_first": True}, {"case_sensitive": True}, {"no_sections": True}, {"reverse_sort": True}, {"profile": "google"}, {"force_sort_within_sections": True, "reverse_sort": True}]
many = "".join(f"import m{i}\n" for i in range(12, -1, -1)) + src
for (i, n), (j, m) in itertools.product(enumerate(names), enumerate(modes)):
    run(f"list {n[:3]} {m}", lambda: isort.code(many if i == 8 else src, force_to_top=list(n), **m))
for kind in (tuple, set, frozenset):
    run(f"{kind.__name__}", lambda: isort.code(src, force_to_top=kind(["torch", "tensorflow", "zlib"])))
run("string", lambda: isort.code(src, force_to_top="torch,tensorflow"))
run("config object", lambda: isort.code(src, config=Config(force_to_top=["torch", "tensorflow"])))
run("config copied", lambda: isort.code(src, config=Config(config=Config(force_to_top=["torch", "tensorflow"]), line_length=100)))
run("config overridden", lambda: isort.code(src, config=Config(config=Config(force_to_top=["torch"]), force_to_top=["tensorflow", "torch"])))
run("hashable", lambda: isinstance(hash(Config(force_to_top=["a", "b"])), int))
run("type kept", lambda: isinstance(Config().force_to_top, (tuple, frozenset, list)))
def cli(files, *args):
    d = Path(tempfile.mkdtemp())
    (d / "t.py").write_text(src)
    for n, t in files.items(): (d / n).write_text(t)
    p = subprocess.run([sys.executable, "-m", "isort", "t.py", "-d", *args], cwd=d, capture_output=True, text=True, env={"PYTHONPATH": __import__("os").getcwd(), "PATH": "/usr/bin:/bin"})
    return [[l for l in p.stdout.splitlines() if l[:1] in "+-" and l[:3] not in ("+++", "---")], p.returncode, p.stderr[-300:]]
run("cli -t", lambda: cli({}, "-t", "torch", "-t", "tensorflow"))
run("cli -t reversed", lambda: cli({}, "-t", "tensorflow", "-t", "torch"))
run("pyproject", lambda: cli({"pyproject.toml": '[tool.isort]\nforce_to_top = ["torch", "tensorflow"]\n'}))
run("pyproject string", lambda: cli({"pyproject.toml": '[tool.isort]\nforce_to_top = "torch,tensorflow"\n'}))
run("isort.cfg", lambda: cli({".isort.cfg": "[settings]\nforce_to_top=torch,tensorflow\n"}))
run("cfg lines", lambda: cli({".isort.cfg": "[settings]\nforce_to_top=\n    torch\n    tensorflow\n"}))
run("cfg and cli", lambda: cli({".isort.cfg": "[settings]\nforce_to_top=torch,tensorflow\n"}, "-t", "tensorflow", "-t", "torch"))
run("show settings", lambda: subprocess.run([sys.executable, "-m", "isort", "--show-settings", "-t", "b", "-t", "a"], capture_output=True, text=True).returncode)
print("@@PROBE@@" + json.dumps(out))

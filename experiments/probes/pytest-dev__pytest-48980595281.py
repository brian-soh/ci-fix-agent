import contextlib, io, json, re, sys, tempfile
import pytest
from pathlib import Path
FILES = {
 "one setup error": {"test_a.py": "import pytest\n@pytest.fixture\ndef f(): raise ValueError\ndef test_x(f): pass\n"},
 "same name two files": {n: "import pytest\n@pytest.fixture\ndef f(): raise ValueError\ndef test_x(f): pass\n" for n in ("test_a.py", "test_b.py")},
 "same name in classes": {"test_a.py": "import pytest\n@pytest.fixture\ndef f(): raise ValueError\nclass TestA:\n    def test_x(self, f): pass\nclass TestB:\n    def test_x(self, f): pass\n"},
 "setup and teardown": {"test_a.py": "import pytest\n@pytest.fixture\ndef s(): raise ValueError\n@pytest.fixture\ndef t():\n    yield\n    raise KeyError\ndef test_x(s): pass\ndef test_y(t): pass\n"},
 "same test both phases": {"test_a.py": "import pytest\n@pytest.fixture\ndef t():\n    yield\n    raise KeyError\n@pytest.fixture\ndef s(t): raise ValueError\ndef test_x(s): pass\n"},
 "teardown twice": {n: "import pytest\n@pytest.fixture\ndef t():\n    yield\n    raise KeyError\ndef test_y(t): pass\n" for n in ("test_a.py", "test_b.py")},
 "collect error": {"test_a.py": "import nope\n", "test_b.py": "import nope\n"},
 "failure and error": {"test_a.py": "import pytest\n@pytest.fixture\ndef f(): raise ValueError\ndef test_x(f): pass\ndef test_z(): assert 0\n", "test_b.py": "def test_z(): assert 0\n"},
 "param": {"test_a.py": "import pytest\n@pytest.fixture\ndef f(): raise ValueError\n@pytest.mark.parametrize('a', [1, 2])\ndef test_x(f, a): pass\n"},
 "three": {n: "import pytest\n@pytest.fixture\ndef f(): raise ValueError\ndef test_x(f): pass\n" for n in ("test_a.py", "test_b.py", "test_c.py")} ,
 "mixed": {"test_a.py": "import pytest\n@pytest.fixture\ndef f(): raise ValueError\ndef test_x(f): pass\ndef test_y(f): pass\n", "test_b.py": "import pytest\n@pytest.fixture\ndef f(): raise ValueError\ndef test_x(f): pass\n"},
}
out = {}
for name, files in FILES.items():
    d = Path(tempfile.mkdtemp())
    (d / "pytest.ini").write_text("[pytest]\n")
    for f, t in files.items(): (d / f).write_text(t)
    for flags in ([], ["-v"], ["--tb=line"]):
        text = io.StringIO()  # in one process: starting Python 400 times took ten minutes
        with contextlib.redirect_stdout(text):
            pytest.main(["-p", "no:cacheprovider", "--import-mode=importlib", *flags, str(d)])
        out[f"{name} {' '.join(flags)}"] = [re.sub(r"\S*" + d.name, "D", ln).strip("_= ") for ln in text.getvalue().splitlines() if re.match(r"_+ .* _+$|=+ (ERRORS|FAILURES|short).*|(ERROR|FAILED) ", ln)]
print("@@PROBE@@" + json.dumps(out))

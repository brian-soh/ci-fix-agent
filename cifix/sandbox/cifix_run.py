"""Runs inside the sandbox container: executes the test command and prints one JSON result line."""

import json
import os
import subprocess
import sys
import time

MARKER = "<<<CIFIX_RESULT>>>"


def drop_stale_files(spec, root="/src"):
    """The image was built from some other commit's tree: delete files it baked in that this tree lacks,
    so removed modules and tests don't linger. Files the install generated are left alone."""
    keep = spec.get("files")
    manifest = spec.get("src_manifest")
    if keep is None or not manifest or not os.path.exists(manifest):
        return []
    keep = set(keep)
    removed = []
    with open(manifest, encoding="utf-8") as fh:
        for line in fh:
            rel = line.rstrip("\n")
            if not rel or rel in keep:
                continue
            path = os.path.join(root, rel)
            if os.path.lexists(path) and (os.path.islink(path) or not os.path.isdir(path)):
                os.remove(path)
                removed.append(rel)
    return removed


def main():
    with open("/cifix/spec.json", encoding="utf-8") as fh:
        spec = json.load(fh)
    drop_stale_files(spec)
    env = dict(os.environ)
    env["PYTHONPATH"] = "/cifix" + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTEST_ADDOPTS"] = (env.get("PYTEST_ADDOPTS", "") + " -p cifix_pytest_plugin").strip()
    env["CIFIX_REPORT"] = "/tmp/cifix_report.json"
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    start = time.time()
    timed_out = False
    try:
        proc = subprocess.run(
            spec["args"], cwd="/src", env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=spec["timeout"],
        )
        code, output = proc.returncode, proc.stdout
    except subprocess.TimeoutExpired as exc:
        code, output, timed_out = -9, exc.stdout or b"", True
    except FileNotFoundError as exc:
        code, output = 127, str(exc).encode()
    report = {}
    try:
        with open(env["CIFIX_REPORT"], encoding="utf-8") as fh:
            report = json.load(fh)
    except (OSError, ValueError):
        pass
    tail = spec.get("tail", 20000)
    result = {
        "exit_code": code,
        "timed_out": timed_out,
        "duration_s": round(time.time() - start, 2),
        "output": output.decode("utf-8", "replace")[-tail:],
        "outcomes": report.get("outcomes", {}),
        "collection_errors": report.get("collection_errors", {}),
    }
    sys.stdout.write(MARKER + json.dumps(result) + "\n")


if __name__ == "__main__":
    main()

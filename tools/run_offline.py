"""Explicit offline suite runner. No hardware access or dependency installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
SUITES = ("test_offline_runner.py",)


def summarize(output, code):
    counts = re.findall(r"^Ran (\d+) tests? in ", output, re.M)
    count = int(counts[0]) if len(counts) == 1 else None
    passed = code == 0 and count is not None and count > 0 and bool(
        re.search(r"^OK\s*$", output, re.M))
    return {"count": count, "exit_code": code, "status": "passed" if passed else "failed"}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ci", action="store_true")
    args = parser.parse_args()
    if args.ci:
        if os.environ.get("GITHUB_ACTIONS") != "true":
            raise SystemExit("CI mode requires GitHub Actions")
    elif (sys.version_info[:3] != (3, 14, 10)
          or Path(sys.prefix).name.lower() != "plant-shuttle"
          or Path(os.environ.get("CONDA_PREFIX", ".")).resolve() != Path(sys.prefix).resolve()):
        raise SystemExit("Activate plant-shuttle Python 3.14.10 first")
    head = git("rev-parse", "HEAD")
    if git("status", "--porcelain"):
        raise SystemExit("Clean committed worktree required")
    root = ROOT / "my_test_images"
    if root.resolve() != root:
        raise SystemExit("Unexpected output root")
    root.mkdir(exist_ok=True)
    out = root / ("offline_" + uuid.uuid4().hex)
    out.mkdir()
    rows = []
    for suite in SUITES:
        started = time.monotonic()
        try:
            p = subprocess.run([sys.executable, "-m", "unittest", "discover",
                                "-s", "tests", "-p", suite, "-v"],
                               cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=120)
            raw, code = p.stdout, p.returncode
        except subprocess.TimeoutExpired as exc:
            raw, code = exc.stdout or b"", None
        log = out / (suite + ".log")
        log.write_bytes(raw)
        row = summarize(raw.decode("utf-8", errors="replace"), code)
        row.update(suite=suite, duration_s=round(time.monotonic()-started, 3),
                   log=log.name, sha256=hashlib.sha256(raw).hexdigest())
        rows.append(row)
    stable = git("rev-parse", "HEAD") == head and not git("status", "--porcelain")
    ok = stable and all(r["status"] == "passed" for r in rows)
    result = {"schema_version": 1, "kind": "offline_tests",
              "status": "passed" if ok else "failed", "commit": head,
              "environment": {"mode": "ci" if args.ci else "local",
                              "python": platform.python_version(), "os": platform.system()},
              "conditions": {"clean_head_unchanged": stable},
              "metrics": {"suites": rows},
              "evidence": [{"path": r["log"], "sha256": r["sha256"]} for r in rows],
              "limitations": ["no hardware validation", "allowlisted suites only",
                              "CI is not designated local environment"]}
    payload = json.dumps(result, indent=2, allow_nan=False)
    (out / "summary.json").write_text(payload + "\n", encoding="utf-8")
    print(payload)
    print("Result directory:", out.relative_to(ROOT))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

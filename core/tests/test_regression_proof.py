#!/usr/bin/env python3
"""A fix's regression test is proven: with the fix's code taken back to before the slice's commit, the slice's tests
must fail (superpowers verification-before-completion: "revert the fix → test MUST FAIL → restore"); the code comes
back byte for byte. A test that still passes without the fix does not catch the bug. python3 .claude/tests/test_regression_proof.py"""
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / ".claude" / "skills" / "tf" / "scripts" / "run_state.py").is_file())
SCRIPTS = ROOT / ".claude" / "skills" / "tf" / "scripts"
TASK = ROOT / ".tf" / "factory" / "task_state.py"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("rs_proof", SCRIPTS / "run_state.py")
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

BUGGY = "def norm(p):\n    return p\n"
FIXED = "def norm(p):\n    return p.strip().lower()\n"
GOOD_TEST = "from a import norm\nassert norm(' HIGH ') == 'high'\nprint('1 passed')\n"
WEAK_TEST = "from a import norm\nassert norm('high') == 'high'\nprint('1 passed')\n"


def project(base: Path, name: str, test: str, message: str) -> tuple[Path, str]:
    p = base / name
    p.mkdir()
    g = ["git", "-C", str(p), "-c", "user.name=T", "-c", "user.email=t@example.invalid"]
    subprocess.run(g + ["init", "-q", "-b", "main"], capture_output=True)
    (p / "a.py").write_text(BUGGY, encoding="utf-8")
    (p / ".claude").mkdir()
    (p / ".claude" / "quality-gate.json").write_text(json.dumps({"command": f"{sys.executable} test_a.py"}))
    subprocess.run(g + ["add", "-A"], capture_output=True)
    subprocess.run(g + ["commit", "-qm", "base"], capture_output=True)
    subprocess.run(g + ["switch", "-qc", "story/fix"], capture_output=True)
    subprocess.run([sys.executable, str(TASK), "start", "BUG-1", "--title", "priority case"], cwd=p, capture_output=True)
    (p / "a.py").write_text(FIXED, encoding="utf-8")
    (p / "test_a.py").write_text(test, encoding="utf-8")
    subprocess.run([sys.executable, str(TASK), "verify", "BUG-1", "S1", "--files", "a.py,test_a.py"], cwd=p,
                   capture_output=True)
    subprocess.run(g + ["add", "-A"], capture_output=True)
    subprocess.run(g + ["commit", "-qm", message, "-m", "Slice S1: priority case"], capture_output=True)
    return p, "main"


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        p, b = project(base, "good", GOOD_TEST, "fix(prio): accept any case")
        rows = rs.prove_fixes(p, "BUG-1", b)
        check(len(rows) == 1 and rows[0]["slice"] == "S1" and rows[0]["proven"] is True
              and (p / "a.py").read_text(encoding="utf-8") == FIXED,
              f"RP-1: without the fix the test fails → proven; the code is back: {rows}")
        p, b = project(base, "weak", WEAK_TEST, "fix(prio): accept any case")
        rows = rs.prove_fixes(p, "BUG-1", b)
        check(len(rows) == 1 and rows[0]["proven"] is False and (p / "a.py").read_text(encoding="utf-8") == FIXED,
              f"RP-2: a test that passes without the fix is not proof: {rows}")
        p, b = project(base, "feat", GOOD_TEST, "feat(prio): accept any case")
        check(rs.prove_fixes(p, "BUG-1", b) == [], "RP-3: only fix slices are checked")
        p, b = project(base, "dirty", GOOD_TEST, "fix(prio): accept any case")
        (p / "a.py").write_text(FIXED + "# local edit\n", encoding="utf-8")
        rows = rs.prove_fixes(p, "BUG-1", b)
        check(len(rows) == 1 and rows[0]["proven"] is None and "uncommitted" in rows[0]["note"]
              and (p / "a.py").read_text(encoding="utf-8").endswith("# local edit\n"),
              f"RP-4: uncommitted changes in the fix's files → skipped, never touched: {rows}")
        docs = base / "docs"
        (docs / "evidence").mkdir(parents=True)
        (docs / "evidence" / rs.REGRESSION).write_text(json.dumps([{"slice": "S1", "commit": "abc", "proven": False}]))
        md = "\n".join(rs.regression_section(docs))
        check("## Regression proof" in md and "does not catch the bug" in md,
              f"RP-5: the PR description shows a test that does not catch the bug: {md}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} regression proof tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

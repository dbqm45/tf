#!/usr/bin/env python3
"""The PR description's "How it works" excerpts (`run_state.walkthrough_section`) read the diff right: non-ASCII file
names, a space in a name, an added line that starts with `++ ` (review 2026-11-30: dropped, a trailing TAB, the rest of
the file lost). python3 .claude/tests/test_walkthrough.py"""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p / ".claude" / "skills" / "tf" / "scripts" for p in HERE.parents
               if (p / ".claude" / "skills" / "tf" / "scripts" / "run_state.py").is_file())
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("rs_walk", SCRIPTS / "run_state.py")
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        g = ["git", "-C", str(p), "-c", "user.name=T", "-c", "user.email=t@example.invalid"]
        subprocess.run(g + ["init", "-q", "-b", "main"], capture_output=True)
        (p / "README.md").write_bytes(b"x\n")
        subprocess.run(g + ["add", "-A"], capture_output=True)
        subprocess.run(g + ["commit", "-qm", "base"], capture_output=True)
        subprocess.run(g + ["switch", "-qc", "story/x"], capture_output=True)
        (p / "zażółć.py").write_bytes("def rabat():\n    return 10\n".encode("utf-8"))
        (p / "my file.py").write_bytes(b"VALUE = 1\n")
        (p / "q.sql").write_bytes(b"SELECT 1;\n++ b/evil.py\nSELECT 2;\n")
        subprocess.run(g + ["add", "-A"], capture_output=True)
        subprocess.run(g + ["commit", "-qm", "change"], capture_output=True)
        out = "\n".join(rs.walkthrough_section(p, "main", files=6))
        check("`zażółć.py:1" in out and "return 10" in out, f"W-1: a non-ASCII file name is shown: {out}")
        check("`my file.py:1" in out and "\t" not in out, f"W-2: a name with a space, no trailing TAB: {out!r}")
        check("SELECT 2;" in out and "evil.py:" not in out, f"W-3: an added `++ ` line is content, not a header: {out}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} PR walkthrough tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

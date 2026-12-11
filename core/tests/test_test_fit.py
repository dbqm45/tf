#!/usr/bin/env python3
"""Production code fitted to a test's data (plan point 14b): `test_fit.py` takes the literals of the slice's test files
and finds added production lines that compare or branch on them, minus the values the spec or the plan names (legitimate
constants) and the values the file already had. A hint for the human, never a block: `finish-slice` records it as
evidence and the PR description shows it. No network and no model.
python3 .claude/tests/test_test_fit.py"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
ENGINE = ROOT / ".tf" / "factory"
SCRIPTS = ROOT / ".claude" / "skills" / "tf" / "scripts"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(root: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com"}
    subprocess.run(["git", "-C", str(root), *args], env=env, capture_output=True, text=True, check=True)


def write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


SPEC = "## Acceptance criteria\n\n- AC-1: Given an order of 250 or more, when it is paid, then the fee is 5.\n"


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    tf = load(ENGINE / "test_fit.py", "tf_test_fit")
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        git(root, "init", "-q", "-b", "main")
        write(root, "src/card.py", 'PREFIX = "acct_"\n\n\ndef valid(n):\n    return luhn(n)\n')
        write(root, "tests/test_card.py", "from src.card import valid\n")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "init")
        write(root, "tests/test_card.py",
              'from src.card import valid, fee, route\n\n\ndef test_ac1():\n    assert valid("4111111111111111")\n'
              '    assert fee(250) == 5\n    assert route("GET") == 1\n    assert valid("acct_")\n    assert fee(42) == 0\n')
        write(root, "src/card.py",
              'PREFIX = "acct_"\n\n\ndef valid(n):\n    if n == "4111111111111111":\n        return True\n'
              '    if n.startswith("acct_"):\n        return True\n    return luhn(n)\n\n\n'
              'def fee(x):\n    return 5 if x >= 250 else 0\n\n\n'
              'def route(method):\n    return 1 if method == "GET" else 0\n')
        write(root, "tests/test_codes.py", 'def test_code():\n    assert parse("ABC-123") == 7\n')
        write(root, "src/codes.py", 'def parse(code):\n    if code == "ABC-123":\n        return 7\n    return 0\n')
        files = ["src/card.py", "tests/test_card.py", "src/codes.py", "tests/test_codes.py"]
        hits = tf.find(root, files, SPEC)
        got = sorted((h["file"], h["line"], h["literal"]) for h in hits)
        # TF-1: the card number only the test uses; the code in a new file; not 250 (in the spec), not "GET" (a common
        # token), not "acct_" (the file had it before), not 42 (two digits)
        check(got == [("src/card.py", 5, "4111111111111111"), ("src/codes.py", 2, "ABC-123")],
              f"TF-1: special cases for the test's data: {got}")
        check(all(h.get("test", "").startswith("tests/") and ":" in h["test"] for h in hits),
              f"TF-1b: each hit names where the test uses the value: {hits}")
        # TF-2: no test files among the files → nothing; only test files → nothing
        check(tf.find(root, ["src/card.py"], SPEC) == [] and tf.find(root, ["tests/test_card.py"], SPEC) == [],
              "TF-2: a hint needs both a test file and a production file of the slice")
        # TF-3: the CLI — JSON, exit 0 even with hits (a hint, not a gate); the spec and the plan from files
        spec_file = root / "spec.md"
        spec_file.write_text(SPEC, encoding="utf-8")
        r = subprocess.run([sys.executable, str(ENGINE / "test_fit.py"), "--files", ",".join(files), "--spec",
                            str(spec_file), "--json"], cwd=root, capture_output=True, text=True, timeout=60,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)})
        data = json.loads(r.stdout) if r.returncode == 0 else []
        check(r.returncode == 0 and len(data) == 2, f"TF-3: the CLI: {r.returncode} {r.stdout}{r.stderr}")

    # TF-4: the PR description shows the recorded hints; none → no section
    sys.path.insert(0, str(SCRIPTS))
    rs = load(SCRIPTS / "run_state.py", "tf_run_state_tf")
    with tempfile.TemporaryDirectory() as t:
        docs = Path(t)
        check(rs.test_fit_section(docs) == [], "TF-4a: no evidence → no section")
        (docs / "evidence").mkdir()
        (docs / "evidence" / "S1-test-fit.json").write_text(json.dumps({"slice": "S1", "hits": [
            {"file": "src/card.py", "line": 5, "literal": "4111111111111111", "test": "tests/test_card.py:5"}]}))
        text = "\n".join(rs.test_fit_section(docs))
        check("## Possible special cases for test data" in text and "src/card.py:5" in text and "4111111111111111" in text,
              f"TF-4b: the section: {text}")

    # TF-5: the plan's slice files feed `risk_triage.py --rigor` at the plan (plan point 15)
    plan = ("- [ ] S1 — fee · criteria: AC-1 · files: src/billing/fee.py, tests/test_fee.py · verify: `x`\n"
            "- [x] S2 — ui · criteria: AC-2 · files: `src/ui/a.tsx`, src/billing/fee.py\n- not a slice · files: x.py\n")
    check(rs.plan_slice_files(plan) == ["src/billing/fee.py", "tests/test_fee.py", "src/ui/a.tsx"],
          f"TF-5: slice files: {rs.plan_slice_files(plan)}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} test-data fit: {'all passed' if not fails else f'{len(fails)} failed'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

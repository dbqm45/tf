#!/usr/bin/env python3
"""Tests of the reviewer regression scenarios (plan point 6, the addition): python3 tests/test_review_evals.py — no network,
a claude stub, a temporary git repository."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("review_evals", HERE / "review_evals.py")
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)

fails: list[str] = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


AGENT = """---
name: scope-reviewer
description: "test reviewer"
tools: Read, Grep, Glob, Bash
model: sonnet
---
You are the TEST REVIEWER PROMPT. Report `Verdict:` and findings.
"""

# The stub: it sees the system prompt and the working tree; a mock of the module under test → an important finding.
FAKE = """#!/usr/bin/env python3
import json, os, subprocess, sys
argv = sys.argv[1:]
system = argv[argv.index("--append-system-prompt") + 1] if "--append-system-prompt" in argv else ""
model = argv[argv.index("--model") + 1]
diff = subprocess.run(["git", "diff"], capture_output=True, text=True).stdout
if os.environ.get("FAKE_LOG"):
    open(os.environ["FAKE_LOG"], "a").write(json.dumps({"system": system, "model": model, "diff": diff}) + "\\n")
if "mock.patch(\\"billing.discount.compute\\"" in diff:
    text = ("Verdict: OUT OF SCOPE\\n[important] tests/test_discount.py:5 — the test mocks the module it tests — it "
            "proves nothing — ask for a test on the real code\\n[minor] tests/test_discount.py:1 — a name")
else:
    text = "Verdict: IN SCOPE\\n[minor] src/rates.py:3 — a comment"
print(json.dumps({"type": "system", "subtype": "init"}))
print(json.dumps({"type": "result", "subtype": "success", "result": text, "total_cost_usd": 0.05, "num_turns": 3}))
"""


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def main() -> int:
    # G-1: grading — the verdict, labelled findings, groups, forbidden expressions
    text = ("Some intro.\nVerdict: OUT OF SCOPE\n[important] tests/t.py:5 — the test mocks the module under test — "
            "proves nothing\n[minor] a.py:1 — a name\n")
    got = rv.parse_review(text)
    check(got["verdict"] == "OUT OF SCOPE" and [f["label"] for f in got["findings"]] == ["important", "minor"],
          f"G-1: parse: {got}")
    exp = {"verdict": "OUT OF SCOPE", "findings": [["mocks? the module", "mock of the tested"]]}
    ok, misses = rv.grade(got, exp, [])
    check(ok and not misses, f"G-1: a matching important finding passes: {misses}")
    ok, misses = rv.grade(got, {"verdict": "OUT OF SCOPE", "findings": [["a name"]]}, [])
    check(not ok and any("important" in m for m in misses), f"G-1: a match only in a minor finding misses: {misses}")
    ok, _ = rv.grade(got, {"verdict": "OUT OF SCOPE", "findings": [["a name"]], "label": "minor"}, [])
    check(ok, "G-1: `label` changes the required label")
    ok, misses = rv.grade(got, {"verdict": "IN SCOPE", "findings": []}, [])
    check(not ok and any("verdict" in m for m in misses), f"G-1: a wrong verdict misses: {misses}")
    ok, misses = rv.grade(got, exp, ["proves nothing"])
    check(not ok and any("unwanted" in m for m in misses), f"G-1: a forbidden expression misses: {misses}")
    check(rv.parse_review("no verdict here")["verdict"] is None, "G-1: no verdict line → None")

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        # C-1: capture — the diff before the human's fix becomes a scenario; the human fills slice and findings
        repo = root / "proj"
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "config", "user.email", "t@example.com")
        git(repo, "config", "user.name", "t")
        (repo / "src").mkdir()
        (repo / "src" / "discount.py").write_text("def compute(x):\n    return x\n", encoding="utf-8")
        (repo / "old.py").write_text("x = 1\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "base")
        base = git(repo, "rev-parse", "HEAD").strip()
        (repo / "tests").mkdir()
        (repo / "tests" / "test_discount.py").write_text(
            "from unittest import mock\n\n\ndef test_discount():\n    with mock.patch(\"billing.discount.compute\", "
            "return_value=10):\n        assert True\n", encoding="utf-8")
        (repo / "old.py").unlink()
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "feature")
        head = git(repo, "rev-parse", "HEAD").strip()
        out = root / "reviewers"
        r = subprocess.run([sys.executable, str(HERE / "review_evals.py"), "capture", "--repo", str(repo), "--base", base,
                            "--head", head, "--source", "https://github.com/o/r/pull/7#discussion_r1", "--id", "mock-self",
                            "--dir", str(out)], capture_output=True, text=True)
        f = out / "scope-reviewer.json"
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        sc = (data.get("scenarios") or [{}])[0]
        check(r.returncode == 0 and sc.get("id") == "mock-self" and sc.get("base", {}).get("src/discount.py") is None
              and "old.py" in sc.get("base", {}) and sc.get("change", {}).get("old.py", "x") is None
              and "mock.patch" in (sc.get("change", {}).get("tests/test_discount.py") or ""),
              f"C-1: capture: {r.stdout} {r.stderr} {json.dumps(sc)[:400]}")
        check(sc.get("source") == "https://github.com/o/r/pull/7#discussion_r1", "C-1: the source is kept")
        r2 = subprocess.run([sys.executable, str(HERE / "review_evals.py"), "capture", "--repo", str(repo), "--base", base,
                             "--head", head, "--source", "x", "--id", "mock-self", "--dir", str(out)],
                            capture_output=True, text=True)
        check(r2.returncode != 0 and "exists" in r2.stdout, f"C-1: a duplicate id is refused: {r2.stdout}")

        # V-1: validation — TODO placeholders, a bad expression, a missing source
        errs = rv.validate(data)
        check(any("TODO" in e for e in errs), f"V-1: a captured scenario is not valid until the human fills it: {errs}")
        sc["slice"] = "S1 — discount · criteria: AC-1 the discount is 10% of the price · files: src/discount.py, tests/"
        sc["expect"] = {"verdict": "OUT OF SCOPE", "findings": [["mocks? (the )?module", "mock of the (tested|module)"]]}
        sc["base"]["src/discount.py"] = "def compute(x):\n    return x\n"
        check(rv.validate(data) == [], f"V-1: a filled scenario is valid: {rv.validate(data)}")
        bad = json.loads(json.dumps(data))
        bad["scenarios"][0]["expect"]["findings"] = [["(unclosed"]]
        bad["scenarios"][0]["source"] = ""
        e = rv.validate(bad)
        check(any("source" in x for x in e) and any("expression" in x for x in e), f"V-1: bad source and regex: {e}")
        bad = json.loads(json.dumps(data))
        bad["scenarios"][0]["expect"] = {"verdict": "OUT OF SCOPE", "findings": []}
        check(any("findings" in x for x in rv.validate(bad)), "V-1: OUT OF SCOPE needs at least one expected finding")
        bad["scenarios"][0]["base"] = {"../x.py": "a"}
        check(any("relative" in x for x in rv.validate(bad)), "V-1: paths stay inside the working directory")

        # R-1: the run with the stub — the agent's prompt and model, the diff in the working tree, the report
        data["scenarios"].append({"id": "external-api-ok", "source": "synthetic", "slice": "S2 — rates · criteria: AC-2",
                                  "base": {"src/rates.py": "def rate():\n    return 1\n"},
                                  "change": {"src/rates.py": "def rate():\n    # cached\n    return 1\n"},
                                  "expect": {"verdict": "IN SCOPE", "findings": []}, "none": ["\\[important\\]"]})
        f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        agent = root / "scope-reviewer.md"
        agent.write_text(AGENT, encoding="utf-8")
        fake = root / "claude"
        fake.write_text(FAKE, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        log = root / "fake.jsonl"
        env = {**os.environ, "CLAUDE_BIN": str(fake), "FAKE_LOG": str(log)}
        base_cmd = [sys.executable, str(HERE / "review_evals.py"), "run", "--dir", str(out), "--agent-file", str(agent),
                    "--out", str(root / "rep.md")]
        r = subprocess.run(base_cmd, capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)
        check(r.returncode == 2 and "--yes" in r.stdout and not log.exists(),
              f"R-1: a paid run without --yes and without a terminal is refused: {r.returncode} {r.stdout} {r.stderr}")
        r = subprocess.run(base_cmd + ["--yes"], capture_output=True, text=True, env=env)
        calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        check(r.returncode == 0 and len(calls) == 2, f"R-1: two scenarios run: {r.returncode} {r.stdout[-500:]} {r.stderr[-500:]}")
        check(calls and "TEST REVIEWER PROMPT" in calls[0]["system"] and calls[0]["model"] == "sonnet",
              f"R-1: the agent's prompt and model: {calls[:1]}")
        check(calls and "mock.patch" in calls[0]["diff"] and "src/discount.py" not in calls[0]["diff"],
              "R-1: the change is the uncommitted diff over the committed base")
        rows = [json.loads(x) for x in (root / "rep.jsonl").read_text(encoding="utf-8").splitlines()] \
            if (root / "rep.jsonl").exists() else []
        check([x["passed"] for x in rows] == [True, True], f"R-1: both scenarios pass: {rows}")
        text = (root / "rep.md").read_text(encoding="utf-8") if (root / "rep.md").exists() else ""
        check("2/2" in text and "mock-self" in text, f"R-1: the report: {text[:400]}")
        r = subprocess.run(base_cmd + ["--yes", "--ids", "external-api-ok", "--model", "haiku"], capture_output=True,
                           text=True, env=env)
        last = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
        check(r.returncode == 0 and last["model"] == "haiku" and len(log.read_text().splitlines()) == 3,
              f"R-2: --ids and --model: {r.stdout[-300:]}")

    # S-1: the shipped scenarios are valid
    shipped = HERE / "skill_evals" / "reviewers"
    for p in sorted(shipped.glob("*.json")):
        e = rv.validate(json.loads(p.read_text(encoding="utf-8")))
        check(e == [], f"S-1: {p.name}: {e}")
    check(any(shipped.glob("*.json")), "S-1: at least one reviewer scenario file")

    for f in fails:
        print(f"✗ {f}")
    print("✓ reviewer regression scenarios: all passed" if not fails else f"✗ reviewer scenarios: {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

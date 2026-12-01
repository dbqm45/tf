#!/usr/bin/env python3
"""Extra steps before a gate of the /tf-task loop (`loop.extra_steps`, the light version of "add a step before a
gate"): a command the script runs, or an agent's review the loop records, before the plan gate or the PR gate; a
required step that fails blocks the gate, `when_paths` limits it to changes that touch some files.
python3 .claude/tests/test_extra_steps.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REL = Path(".claude") / "skills" / "tf" / "scripts" / "run_state.py"
ROOT = next(p for p in Path(__file__).resolve().parents if (p / REL).is_file())
SCRIPT = ROOT / REL
REPORT = SCRIPT.with_name("run_report.py")
sys.path.insert(0, str(SCRIPT.parent))
import run_state  # noqa: E402

SPEC = ("# Spec\n\n## Acceptance criteria\n\n- AC-1: Given a list, when the admin sorts it, then it is by name.\n"
        "\n## Unchanged\n\n- Paging.\n\n## Out of scope\n\n- Dates.\n")
PLAN = "- [ ] S1 — sort by name · criteria: AC-1 · files: src/a.py · verify: `true` · tier: std\n"
OK = f'{sys.executable} -c "print(\'licenses ok\')"'
BAD = f'{sys.executable} -c "import sys; print(\'GPL-3.0 in left-pad\'); sys.exit(1)"'


def run(script, args, cwd):
    env = {**os.environ, "TF_DASHBOARD": "0", "TF_DASHBOARD_OPEN": "0", "CLAUDE_CONFIG_DIR": str(cwd.parent / "cfg")}
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True, env=env,
                          encoding="utf-8", errors="replace", timeout=120, input="")


def project(base: Path, name: str, steps: dict) -> tuple[Path, Path]:
    p = base / name
    p.mkdir()
    (p / ".tf" / "config").mkdir(parents=True)
    (p / ".tf" / "config" / "config.yaml").write_text(json.dumps({"loop": {"extra_steps": steps}}), encoding="utf-8")
    for c in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"]):
        subprocess.run(["git", *c], cwd=p, check=True, capture_output=True)
    r = run(REPORT, ["start", "Sort the list", "--story", "As an admin I want to sort the list by name."], p)
    assert r.returncode == 0, r.stdout + r.stderr
    d = next((p / ".tf" / "runs").glob("T-*"))
    docs = p / "docs" / "project" / "changes" / d.name
    (docs / "spec.md").write_text(SPEC, encoding="utf-8")
    (docs / "plan.md").write_text(PLAN, encoding="utf-8")
    return p, d


def plan(p: Path, d: Path):
    return run(SCRIPT, ["plan", d.relative_to(p).as_posix(), "--weight", "normal", "--rationale", "one module",
                        "--flag", "none", "--flag-reason", "small"], p)


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    # ES-1: the configuration is checked; a bad step is reported, not run
    steps, errors = run_state.extra_steps_config({
        "lic": {"before": "pr", "run": "x"}, "bad-gate": {"before": "deploy", "run": "x"},
        "both": {"before": "plan", "run": "x", "agent": "y"}, "Bad Id": {"before": "plan", "run": "x"}})
    check([s["id"] for s in steps] == ["lic"] and len(errors) == 3, f"ES-1: one valid step, three errors: {steps} {errors}")

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        # ES-2: a required command before the plan gate that fails blocks the plan, with its output
        p, d = project(t, "p1", {"licenses": {"before": "plan", "run": BAD, "label": "License check"}})
        r = plan(p, d)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 2 and "License check" in r.stdout and "GPL-3.0" in r.stdout and meta.get("stage") != "needs",
              f"ES-2: a failing required step blocks the plan gate: {r.stdout[-600:]}")
        ev = p / "docs" / "project" / "changes" / d.name / "evidence" / "extra-licenses.json"
        rec = json.loads(ev.read_text(encoding="utf-8")) if ev.is_file() else {}
        check(rec.get("exit_code") == 1 and rec.get("gate") == "plan", f"ES-2b: the evidence is recorded: {rec}")

        # ES-3: a passing step lets the gate through; an optional failing one only warns
        p, d = project(t, "p2", {"licenses": {"before": "plan", "run": OK},
                                  "changelog": {"before": "plan", "run": BAD, "required": False}})
        r = plan(p, d)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 0 and meta.get("stage") == "needs" and "✓ extra step licenses" in r.stdout
              and "⚠ extra step changelog" in r.stdout, f"ES-3: pass + optional failure → the gate: {r.stdout[-700:]}")

        # ES-4: when_paths — a step for package.json changes is skipped when the plan does not touch it
        p, d = project(t, "p3", {"npm-audit": {"before": "plan", "run": BAD, "when_paths": ["package.json", "**/package.json"]}})
        r = plan(p, d)
        check(r.returncode == 0 and "skipped" in r.stdout and "npm-audit" in r.stdout, f"ES-4: skipped by when_paths: {r.stdout[-500:]}")

        # ES-5: an agent step before the PR gate: the assignment is printed and the gate waits for the recorded verdict
        p, d = project(t, "p4", {"a11y": {"before": "pr", "agent": "ux-reviewer",
                                          "brief": "Check the changed screens for WCAG 2.2 AA"}})
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        ok, lines = run_state.run_extra_steps(p, d, meta, "pr", None)
        text = "\n".join(lines)
        check(not ok and "ux-reviewer" in text and "WCAG" in text and "run_state.py extra" in text,
              f"ES-5a: the agent step's assignment and how to record it: {text}")
        rd = d.relative_to(p).as_posix()
        r = run(SCRIPT, ["extra", rd, "a11y", "pass"], p)
        check(r.returncode == 2 and "--note" in r.stdout, f"ES-5b: a verdict needs a note: {r.stdout}")
        r = run(SCRIPT, ["extra", rd, "a11y", "fail", "--note", "contrast 3.1:1 on the export button"], p)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        ok, lines = run_state.run_extra_steps(p, d, meta, "pr", None)
        check(not ok and "contrast" in "\n".join(lines), f"ES-5c: a fail verdict blocks: {lines}")
        r = run(SCRIPT, ["extra", rd, "a11y", "pass", "--note", "contrast fixed, 4.8:1"], p)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        ok, lines = run_state.run_extra_steps(p, d, meta, "pr", None)
        check(r.returncode == 0 and ok, f"ES-5d: a pass verdict for the current commit lets the gate through: {r.stdout} {lines}")
        (p / "x.txt").write_text("x", encoding="utf-8")
        subprocess.run(["git", "add", "x.txt"], cwd=p, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "more"], cwd=p, check=True)
        ok, lines = run_state.run_extra_steps(p, d, meta, "pr", None)
        check(not ok and "commit" in "\n".join(lines), f"ES-5e: a verdict for an older commit no longer counts: {lines}")
        r = run(SCRIPT, ["extra", rd, "nope", "pass", "--note", "x"], p)
        check(r.returncode == 2 and "a11y" in r.stdout, f"ES-5f: an unknown step is refused with the list: {r.stdout}")

    if fails:
        print("\n".join(f"✗ {f}" for f in fails))
        return 1
    print("✓ extra steps tests: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

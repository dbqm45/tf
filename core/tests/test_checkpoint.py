#!/usr/bin/env python3
"""The checkpoint brief, revisions at the plan gate and the process fingerprint (the tf skill, scripts/checkpoint.py,
`run_state.py brief|revise`, `run_report.py start`, `intake.py resolve`).
python3 .claude/tests/test_checkpoint.py"""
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
INTAKE = SCRIPT.with_name("intake.py")
sys.path.insert(0, str(SCRIPT.parent))
import checkpoint  # noqa: E402

CHANGES = Path("docs") / "project" / "changes"
SPEC = ("# Spec\n\n## Acceptance criteria\n\n- AC-1: Given a list, when the admin sorts it, then it is ordered by name.\n"
        "- AC-2: Given an empty list, when the admin sorts it, then it stays empty.\n"
        "\n## Unchanged\n\n- Paging.\n\n## Out of scope\n\n- Sorting by date.\n"
        "\n## Open questions\n\n- Should ties keep their order? [assumption] yes, a stable sort\n")
PLAN = ("- [ ] S1 — sort by name · criteria: AC-1 · files: a.py · verify: `true` · tier: std\n"
        "- [ ] S2 — an empty list · criteria: AC-2 · files: a.py · verify: `true` · tier: std\n")


def run(script, args, cwd, cfg):
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(cfg), "TF_DASHBOARD_OPEN": "0", "TF_DASHBOARD": "0"}
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True, env=env,
                          timeout=120, encoding="utf-8", errors="replace")


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    # CP-1: compose is pure and deterministic; sections and provenance
    meta = {"key": "T-1", "stage": "needs", "needs": "plan",
            "revisions": [{"target": "plan", "note": "split S1", "by": "human:ala"}]}
    task = {"weight": "normal", "approach": {"weight": "normal", "rationale": "one module", "by": "process:approach"},
            "flag": {"none": "small change"}, "findings": [{"id": "F1", "slice": "S1", "text": "an unused import"}]}
    evs = [{"type": "question", "text": "Which column?"}, {"type": "answer", "text": "The name", "by": "human:ala"}]
    args = dict(run_dir=".tf/runs/T-1", meta=meta, task=task, spec_md=SPEC, plan_md=PLAN,
                parked_md="# Postponed\n\nFormat: `- <what> — …`\n- duplicate names\n", events_list=evs,
                review=["docs/project/changes/T-1/spec.md"])
    a, b = checkpoint.compose(**args), checkpoint.compose(**args)
    text = "\n".join(a)
    check(a == b, "CP-1a: the same input gives the same brief")
    check("Done: specified 2 criteria (AC-1, AC-2) and planned 2 slice(s) at weight normal" in text, f"CP-1b: Done: {text}")
    check("- parked: duplicate names" in text and "open question: Should ties" in text and "assumption:" in text,
          f"CP-1c: the open risks come from parked.md and the spec: {text}")
    check("Which column? → The name — the human (ala)" in text, f"CP-1d: an answer is decided by the human: {text}")
    check("weight normal: one module — the run" in text, f"CP-1e: the approach is decided by the run: {text}")
    check("revision 1 (plan): split S1 — the human (ala)" in text, f"CP-1f: revisions are listed with who asked: {text}")
    check("F1 (S1): an unused import" in text, f"CP-1g: findings are fixed by the run: {text}")
    check("1. Continue to the slice loop (Recommended)" in text and "Revisions left: 2 of 3" in text,
          f"CP-1h: the question with the recommended answer first and the revisions left: {text}")
    check("Format:" not in text, f"CP-1i: the parked.md template is not an item: {text}")
    meta3 = {**meta, "revisions": [{"target": "plan", "note": str(i), "by": "human:ala"} for i in range(3)]}
    t3 = "\n".join(checkpoint.compose(**{**args, "meta": meta3}))
    check("Revise the plan" not in t3 and "revisions are used" in t3, f"CP-1j: no revise option after the limit: {t3}")
    red = "\n".join(checkpoint.compose(**{**args, "meta": {"key": "T-1", "stage": "pr"},
                                          "full_suite": {"exit_code": 1, "command": "pytest"}}))
    check("Recommended: none" in red and "whole suite before the PR is red" in red,
          f"CP-1k: a red whole suite → no recommendation: {red}")

    # CP-2: the fingerprint and the drift sentence
    fp = checkpoint.fingerprint()
    check(len(fp.get("process") or "") == 12, f"CP-2a: a process hash: {fp}")
    check(checkpoint.drift(fp) is None, "CP-2b: the same process → no warning")
    check(checkpoint.drift(None) is None and checkpoint.drift({}) is None, "CP-2c: an old run without a fingerprint → no warning")
    d = checkpoint.drift({"version": "1.0.0", "process": "000000000000"})
    check(d and "1.0.0 →" in d, f"CP-2d: a changed process → one sentence with the versions: {d}")

    with tempfile.TemporaryDirectory() as t:
        proj, cfg = Path(t) / "proj", Path(t) / "cfg"
        proj.mkdir()
        for c in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", *c], cwd=proj, check=True)
        r = run(REPORT, ["start", "Sort the list", "--story", "As an admin I want to sort the list by name."], proj, cfg)
        d = next((proj / ".tf" / "runs").glob("T-*-sort-the-list"), None)
        check(r.returncode == 0 and d is not None, f"CP-3: start: {r.stdout} {r.stderr}")
        if d is None:
            print("\n".join(f"✗ {f}" for f in fails))
            return 1
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(meta.get("factory", {}).get("process") == fp["process"], f"CP-3a: start records the fingerprint: {meta}")
        doc = proj / CHANGES / d.name
        (doc / "spec.md").write_text(SPEC, encoding="utf-8")
        (doc / "plan.md").write_text(PLAN, encoding="utf-8")
        rd = d.relative_to(proj).as_posix()

        # CP-4: revise refuses outside the plan gate, without a human, without a note
        r = run(SCRIPT, ["revise", rd, "plan", "--note", "x", "--by", "human:ala"], proj, cfg)
        check(r.returncode == 2 and "plan gate" in r.stdout, f"CP-4a: no revise before the plan gate: {r.stdout}")

        r = run(SCRIPT, ["plan", rd, "--weight", "normal", "--rationale", "one module", "--flag", "none",
                         "--flag-reason", "small", "--park", "duplicate names"], proj, cfg)
        check(r.returncode == 0, f"CP-5: plan: {r.stdout}")
        check("Checkpoint — " in r.stdout and "Continue to the slice loop (Recommended)" in r.stdout,
              f"CP-5a: plan prints the checkpoint at the gate: {r.stdout}")
        r = run(SCRIPT, ["brief", rd], proj, cfg)
        check(r.returncode == 0 and "parked: duplicate names" in r.stdout and f"Review: {CHANGES.as_posix()}" in r.stdout,
              f"CP-5b: brief: {r.stdout}")

        r = run(SCRIPT, ["revise", rd, "plan", "--note", "x"], proj, cfg)
        check(r.returncode == 2 and "human:" in r.stdout, f"CP-4b: a revision needs the human: {r.stdout}")
        r = run(SCRIPT, ["revise", rd, "plan", "--note", " ", "--by", "human:ala"], proj, cfg)
        check(r.returncode == 2, f"CP-4c: a revision needs a note: {r.stdout}")

        # CP-6: revise records the note, goes back, and plan asks again
        r = run(SCRIPT, ["revise", rd, "plan", "--note", "Merge S1 and S2 into one slice", "--by", "human:ala"], proj, cfg)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 0 and "revision 1 of 3" in r.stdout, f"CP-6a: {r.stdout}")
        check(meta.get("stage") == "plan" and "needs" not in meta and meta.get("waits"),
              f"CP-6b: back to the plan step, the wait closed: {meta}")
        ev = [json.loads(x) for x in (doc / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        check(any(e.get("type") == "revise" and e.get("target") == "plan" and e.get("by") == "human:ala" for e in ev),
              f"CP-6c: the note is in events.jsonl: {ev}")
        r = run(SCRIPT, ["plan", rd, "--weight", "normal", "--rationale", "one module", "--flag", "none",
                         "--flag-reason", "small"], proj, cfg)
        check(r.returncode == 0 and "revision 1 (plan): Merge S1 and S2" in r.stdout and "Revisions left: 2 of 3" in r.stdout,
              f"CP-6d: the gate asks again and shows the revision: {r.stdout}")
        r = run(SCRIPT, ["revise", rd, "spec", "--note", "AC-2 is not needed", "--by", "human:ala"], proj, cfg)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 0 and meta.get("stage") == "intake", f"CP-6e: a spec revision goes back to intake: {meta}")
        for i in range(2):
            run(SCRIPT, ["plan", rd, "--weight", "normal", "--rationale", "one module", "--flag", "none",
                         "--flag-reason", "small"], proj, cfg)
            r = run(SCRIPT, ["revise", rd, "plan", "--note", f"again {i}", "--by", "human:ala"], proj, cfg)
        check(r.returncode == 2 and "split" in r.stdout, f"CP-6f: the 4th revision is refused with a STOP: {r.stdout}")

        # CP-7: a resume warns when the process changed under the run
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        r = run(INTAKE, ["resolve", d.name], proj, cfg)
        check("factory changed" not in r.stdout, f"CP-7a: the same process → no warning: {r.stdout}")
        meta["factory"] = {"version": "1.0.0", "process": "000000000000"}
        (d / "run.json").write_text(json.dumps(meta), encoding="utf-8")
        r = run(INTAKE, ["resolve", d.name], proj, cfg)
        check("resume" in r.stdout and "factory changed since this run started (1.0.0 →" in r.stdout,
              f"CP-7b: a resume warns about the changed process: {r.stdout}")
        r = run(SCRIPT, ["brief", rd], proj, cfg)
        check("factory changed" in r.stdout, f"CP-7c: the brief shows it among the risks: {r.stdout}")

        # CP-8: standard candidates — recorded per task, proposed once seen in two tasks
        rule = "Services return Result objects instead of throwing"
        r = run(SCRIPT, ["convention", rd, rule], proj, cfg)
        check(r.returncode == 2 and "file:line" in r.stdout, f"CP-8a: a candidate needs evidence: {r.stdout}")
        r = run(SCRIPT, ["convention", rd, rule, "--evidence", "src/orders.py:12"], proj, cfg)
        check(r.returncode == 0 and "seen in 1 task" in r.stdout, f"CP-8b: {r.stdout}")
        r = run(SCRIPT, ["convention", rd, rule.lower() + ".", "--evidence", "src/users.py:3"], proj, cfg)
        check(r.returncode == 0 and "already recorded" in r.stdout, f"CP-8c: the same rule once per task: {r.stdout}")
        r = run(SCRIPT, ["conventions"], proj, cfg)
        check("No standard candidates seen in 2+" in r.stdout, f"CP-8d: one task is not enough: {r.stdout}")
        other = proj / CHANGES / "T-20260101-older"
        other.mkdir(parents=True)
        (other / "conventions.jsonl").write_text(
            json.dumps({"at": "2026-11-20T10:00:00+00:00", "text": "services return result objects instead of throwing",
                        "evidence": "src/pay.py:7"}) + "\n"
            + json.dumps({"at": "2020-01-01T10:00:00+00:00", "text": "an expired one", "evidence": "a.py:1"}) + "\n",
            encoding="utf-8")
        r = run(SCRIPT, ["conventions"], proj, cfg)
        check("seen in 2 task(s)" in r.stdout and rule.lower() in r.stdout.lower() and "the human decides" in r.stdout,
              f"CP-8e: seen in two tasks → ready for the human: {r.stdout}")
        r = run(SCRIPT, ["conventions", "--all"], proj, cfg)
        check("expired" not in r.stdout, f"CP-8f: old sightings expire: {r.stdout}")
        cands = checkpoint.candidates(proj / CHANGES, "2026-12-01")
        check(cands and cands[0]["ready"] and len(cands[0]["tasks"]) == 2, f"CP-8g: candidates(): {cands}")

        # CP-9 (plan 2026-12-12): a human takes the task over and finishes it by hand — recorded, the run ends
        r = run(REPORT, ["start", "Rename the column", "--story", "As a DBA I want the column renamed."], proj, cfg)
        d9 = next((proj / ".tf" / "runs").glob("T-*-rename-the-column"), None)
        check(r.returncode == 0 and d9 is not None, f"CP-9: start: {r.stdout} {r.stderr}")
        if d9 is not None:
            rd9 = d9.relative_to(proj).as_posix()
            r = run(SCRIPT, ["takeover", rd9, "--by", "ala"], proj, cfg)
            check(r.returncode == 2 and "human:" in r.stdout, f"CP-9a: a takeover needs --by human:<id>: {r.stdout}")
            r = run(SCRIPT, ["takeover", rd9, "--by", "human:ala", "--reason", "I finish the migration by hand"], proj, cfg)
            m9 = json.loads((d9 / "run.json").read_text(encoding="utf-8"))
            tk = m9.get("takeover") or {}
            evf = proj / CHANGES / d9.name / "events.jsonl"
            ev = [json.loads(x) for x in evf.read_text(encoding="utf-8").splitlines()] if evf.is_file() else []
            check(r.returncode == 0 and m9.get("stage") == "done" and tk.get("by") == "human:ala"
                  and tk.get("reason") == "I finish the migration by hand" and tk.get("stage") and tk.get("at")
                  and any(e.get("type") == "takeover" and e.get("by") == "human:ala" for e in ev),
                  f"CP-9b: the takeover is recorded and the run ends: {r.stdout} {m9} {ev}")
            r = run(SCRIPT, ["takeover", rd9, "--by", "human:ala"], proj, cfg)
            check(r.returncode == 2, f"CP-9c: a finished task is not taken over again: {r.stdout}")
        perms = {}
        for name in ("settings.json", "settings.local.json"):
            f = ROOT / ".claude" / name
            if f.is_file():
                for k, v in (json.loads(f.read_text(encoding="utf-8")).get("permissions") or {}).items():
                    perms.setdefault(k, []).extend(v if isinstance(v, list) else [])
        check("Bash(python3 .claude/skills/tf/scripts/run_state.py takeover *)" in (perms.get("ask") or []),
              f"CP-9d: takeover is an `ask` rule — the human's statement: {perms.get('ask')}")

    if fails:
        print("\n".join(f"✗ {f}" for f in fails))
        return 1
    print("✓ checkpoint tests: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

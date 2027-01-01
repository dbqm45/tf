#!/usr/bin/env python3
"""Tests of inbox_sync.py: what waits in the pdi inbox and gate decisions written back (L3 + L10), fake pdi-records."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

REL_WORK = Path(".claude") / "hooks" / "inbox_sync.py"
REL_SRC = Path("modes") / "mode-pdi" / "hooks" / "inbox_sync.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL_WORK).is_file() or (p / REL_SRC).is_file()), None)
HOOK = (ROOT / REL_WORK) if ROOT and (ROOT / REL_WORK).is_file() else ((ROOT / REL_SRC) if ROOT else None)
RECORD = HOOK.parent.parent / "skills" / "pdi-decisions" / "scripts" / "decision_record.py" if HOOK else None

FAKE = textwrap.dedent('''
    """Fake `pdi-records inbox`: answers from BOX like pdi (cursor inclusive, --change filter)."""
    import json, os, sys
    args = sys.argv[1:]
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps(args) + "\\n")
    if os.environ.get("FAKE_FAIL"):
        sys.exit(3)
    assert args[0] == "inbox", args
    since = args[args.index("--since") + 1] if "--since" in args else None
    wanted = {args[i + 1] for i, a in enumerate(args) if a == "--change"}
    box = json.load(open(os.environ["FAKE_BOX"], encoding="utf-8"))
    keep = lambda e: not wanted or e.get("change") in wanted
    decided = [e for e in box["decided"] if keep(e) and (since is None or e["decided_at"] >= since)]
    print(json.dumps({"now": box["now"], "next": box["now"], "truncated": False,
                      "waiting": [w for w in box["waiting"] if keep(w)], "decided": decided}))
''')

DECISION = {"id": "DEC-41", "statement": "Poprawki przed B2.", "why": "Za mało testów.", "decided_at": "2026-12-07",
            "decided_by": "Ola Test", "kind": "gate", "source_kind": "console", "drafted_by": "human",
            "answers": [{"question": "Czy B2 obejmuje API?", "answer": "Tak, tylko publiczne."}]}


def run(project: Path, env: dict, args: tuple = ()) -> subprocess.CompletedProcess:
    stdin = "" if args else json.dumps({"hook_event_name": "SessionStart", "session_id": "s-1", "cwd": str(project)})
    full = {"PATH": os.environ.get("PATH", ""), "HOME": str(project), "CLAUDE_PROJECT_DIR": str(project), **env}
    if not (HOOK.parent / "hook_errors.py").is_file():
        full["PYTHONPATH"] = str(ROOT / "core" / "hooks")   # source tree: the core hooks live apart from the mode's
    return subprocess.run([sys.executable, str(HOOK), *args], input=stdin, capture_output=True, text=True, env=full,
                          cwd=project, timeout=60)


def main() -> int:
    if HOOK is None or RECORD is None or not RECORD.is_file():
        print("✗ nie znaleziono inbox_sync.py albo decision_record.py")
        return 1
    fails: list[str] = []
    total = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        project = base / "sklep"
        project.mkdir()
        (base / "fake.py").write_text(FAKE, encoding="utf-8")
        box_file, log = base / "box.json", base / "calls.jsonl"
        box = {"now": "2026-12-07T10:00:00Z",
               "waiting": [{"item": "evt-2", "kind": "gate", "change": "CHG-12", "gate": "B3", "stage": "overdue",
                            "due_at": "2026-12-05T10:00:00Z", "decides": ["Ola Test"]},
                           {"item": "evt-9", "kind": "gate", "change": "CHG-99", "gate": "B1", "stage": "new"}],
               "decided": [{"item": "evt-1", "kind": "gate", "change": "CHG-12", "gate": "B2",
                            "outcome": "changes_requested", "decided_at": "2026-12-07T09:00:00Z",
                            "decision": DECISION}]}
        box_file.write_text(json.dumps(box), encoding="utf-8")
        on = {"TF_DECISION_CACHE_CMD": f"{sys.executable} {base / 'fake.py'}", "FAKE_BOX": str(box_file),
              "FAKE_LOG": str(log)}
        state = project / ".tf" / "cache" / "inbox-sync.json"

        # I-1: off without configuration or with TF_INBOX_SYNC=0; on but without local changes: pdi is not asked
        r1 = run(project, {"FAKE_LOG": str(log)})
        r2 = run(project, {**on, "TF_INBOX_SYNC": "0"})
        r3 = run(project, on)
        check(all(r.returncode == 0 and not r.stdout for r in (r1, r2, r3)) and not log.exists(), "I-1: off")

        # I-2: a change of this repo — the waiting item is named, a decision that came back is written as a gate entry
        r = subprocess.run([sys.executable, str(RECORD), "change", "new", "CHG-12", "--author", "ola"], cwd=project,
                           capture_output=True, text=True, timeout=30)
        check(r.returncode == 0, f"I-2: change new {r.stdout}{r.stderr}")
        r = run(project, on)
        out = r.stdout
        check(r.returncode == 0 and "czeka na człowieka 1 — CHG-12 B3 (po terminie, decyduje Ola Test)" in out,
              f"I-2: waiting line {out}{r.stderr}")
        check("CHG-99" not in out, f"I-2: only this repo's changes {out}")
        check("Wróciło z pdi 1" in out and "CHG-12 B2 changes_requested (DEC-41)" in out, f"I-2: back line {out}")
        calls = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]
        check(calls[-1] == ["inbox", "--change", "CHG-12"], f"I-2: call {calls}")
        decisions = (project / "docs" / "project" / "changes" / "CHG-12" / "decisions.md").read_text(encoding="utf-8")
        check("## Gate B2: changes_requested" in decisions and "- id: DEC-41" in decisions
              and "- sent: yes" in decisions and "Czy B2 obejmuje API?" in decisions, f"I-2: entry {decisions[-400:]}")

        # I-3: the next session asks from the cursor; the same decision again writes nothing and is not reported
        r = run(project, on)
        calls = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]
        check(calls[-1] == ["inbox", "--since", "2026-12-07T10:00:00Z", "--change", "CHG-12"], f"I-3: cursor {calls}")
        box["decided"][0]["decided_at"] = "2026-12-07T10:00:00Z"   # same second as the cursor: returned again
        box_file.write_text(json.dumps(box), encoding="utf-8")
        r = run(project, on)
        again = (project / "docs" / "project" / "changes" / "CHG-12" / "decisions.md").read_text(encoding="utf-8")
        check(again == decisions and "Wróciło" not in r.stdout, f"I-3: repeat writes nothing {r.stdout}")

        # I-5: a gate passed by a gate policy rule (contract 0.48.0) keeps its rule and policy version in decisions.md
        automation = {"level": 2, "rule": "docs-only", "policy_version": "ab" * 32, "veto_until": "2026-12-07T09:30:00Z"}
        box["decided"].append({"item": "evt-3", "kind": "gate", "change": "CHG-12", "gate": "B1", "outcome": "approved",
                               "decided_at": "2026-12-07T10:00:00Z",
                               "decision": {**DECISION, "id": "DEC-42", "statement": "B1 przepuszczona regułą.",
                                            "decided_by": "polityka bramek (docs-only)", "answers": [],
                                            "authority": "policy", "automation": automation}})
        box_file.write_text(json.dumps(box), encoding="utf-8")
        r = run(project, on)
        passed = (project / "docs" / "project" / "changes" / "CHG-12" / "decisions.md").read_text(encoding="utf-8")
        entry = passed.split("- id: DEC-42")[-1]
        check(r.returncode == 0 and "## Gate B1: approved" in passed and "- authority: policy" in entry
              and "- policy_rule: docs-only" in entry and f"- policy_version: {'ab' * 32}" in entry
              and "- veto_until: 2026-12-07T09:30:00Z" in entry, f"I-5: policy pass written {r.stdout}{entry}")

        # I-4: pdi unavailable — the last state stays, the line says so, the session goes on; `status` reads the state
        r = run(project, {**on, "FAKE_FAIL": "1"})
        check(r.returncode == 0 and "nieaktualne, pdi niedostępne" in r.stdout, f"I-4: stale line {r.stdout}")
        errors = project / ".tf" / "logs" / "hook-errors.jsonl"
        check(errors.is_file() and "inbox" in errors.read_text(encoding="utf-8"), "I-4: error logged")
        check(json.loads(state.read_text(encoding="utf-8")).get("next") == "2026-12-07T10:00:00Z", "I-4: state kept")
        r = run(project, {}, args=("status",))
        check("CHG-12 B3" in r.stdout, f"I-4: status {r.stdout}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} testów skrzynki pdi w sesji (mode-pdi)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

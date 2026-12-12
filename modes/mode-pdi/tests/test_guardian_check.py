#!/usr/bin/env python3
"""Tests of guardian_check.py: signals waiting for the pdi assumption guardian at session start (pdi DM8), fake pdi-records."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

REL_WORK = Path(".claude") / "hooks" / "guardian_check.py"
REL_SRC = Path("modes") / "mode-pdi" / "hooks" / "guardian_check.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL_WORK).is_file() or (p / REL_SRC).is_file()), None)
HOOK = (ROOT / REL_WORK) if ROOT and (ROOT / REL_WORK).is_file() else ((ROOT / REL_SRC) if ROOT else None)

FAKE = textwrap.dedent('''
    """Fake `pdi-records guardian pending`: answers from QUEUE like pdi."""
    import json, os, sys
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps(sys.argv[1:]) + "\\n")
    if os.environ.get("FAKE_FAIL"):
        sys.exit(3)
    assert sys.argv[1:] == ["guardian", "pending"], sys.argv
    print(open(os.environ["FAKE_QUEUE"], encoding="utf-8").read())
''')


def queue(*ids: str, stopped: str | None = None) -> dict:
    signals = [{"signal": {"id": i, "type": "problem"}, "candidates": [{"decision": "DEC-1"}, {"decision": "DEC-2"}],
                "queued_at": f"2026-12-1{n}T08:00:00Z", "handled": {}} for n, i in enumerate(ids)]
    return {"count": len(signals), "oldest_queued_at": signals[0]["queued_at"] if signals else None,
            "stopped": stopped, "signals": signals}


def run(project: Path, env: dict, args: tuple = ()) -> subprocess.CompletedProcess:
    stdin = "" if args else json.dumps({"hook_event_name": "SessionStart", "session_id": "s-1", "cwd": str(project)})
    full = {"PATH": os.environ.get("PATH", ""), "HOME": str(project), "CLAUDE_PROJECT_DIR": str(project), **env}
    if not (HOOK.parent / "hook_errors.py").is_file():
        full["PYTHONPATH"] = str(ROOT / "core" / "hooks")   # source tree: the core hooks live apart from the mode's
    return subprocess.run([sys.executable, str(HOOK), *args], input=stdin, capture_output=True, text=True, env=full,
                          cwd=project, timeout=60)


def main() -> int:
    if HOOK is None:
        print("✗ nie znaleziono guardian_check.py")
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
        queue_file, log = base / "queue.json", base / "calls.jsonl"
        on = {"TF_DECISION_CACHE_CMD": f"{sys.executable} {base / 'fake.py'}", "FAKE_QUEUE": str(queue_file),
              "FAKE_LOG": str(log)}

        # G-1: off without configuration or with TF_GUARDIAN=0: pdi is not asked, nothing printed
        queue_file.write_text(json.dumps(queue("PRB-1")), encoding="utf-8")
        r1 = run(project, {"FAKE_LOG": str(log)})
        r2 = run(project, {**on, "TF_GUARDIAN": "0"})
        check(all(r.returncode == 0 and not r.stdout for r in (r1, r2)) and not log.exists(), "G-1: off")

        # G-2: an empty queue says nothing (an unnecessary line is noise)
        queue_file.write_text(json.dumps(queue()), encoding="utf-8")
        r = run(project, on)
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        check(r.returncode == 0 and r.stdout == "" and calls == [["guardian", "pending"]], f"G-2: empty {r.stdout}")

        # G-3: waiting signals — count, oldest day, up to three ids, the command to run
        queue_file.write_text(json.dumps(queue("PRB-1", "evt-m2", "PRB-3", "PRB-4")), encoding="utf-8")
        r = run(project, on)
        out = r.stdout.strip()
        check(r.returncode == 0 and out.startswith("Strażnik założeń pdi: 4 sygnały czekają na ocenę"), f"G-3: {out}")
        check("najstarszy z 2026-12-10" in out and "PRB-1, evt-m2, PRB-3, …" in out and "/guardian" in out,
              f"G-3: details {out}")
        queue_file.write_text(json.dumps(queue("PRB-1")), encoding="utf-8")
        out = run(project, on).stdout.strip()
        check(out.startswith("Strażnik założeń pdi: 1 sygnał czeka na ocenę") and "…" not in out, f"G-3: one {out}")

        # G-4: a stopped guardian (pdi DM9) is said even with an empty queue, with pdi's reason
        reason = "po 30 ocenionych pozycjach: trafność 20% < 40% — tryb tylko-log do przeglądu metody"
        queue_file.write_text(json.dumps(queue(stopped=reason)), encoding="utf-8")
        out = run(project, on).stdout.strip()
        check("zatrzymany" in out and reason in out and "pdi-records guardian resume" in out, f"G-4: {out}")

        # G-5: pdi unavailable or a broken answer — nothing printed, the error logged, the session goes on
        r = run(project, {**on, "FAKE_FAIL": "1"})
        errors = project / ".tf" / "logs" / "hook-errors.jsonl"
        check(r.returncode == 0 and r.stdout == "", f"G-5: quiet {r.stdout}")
        check(errors.is_file() and "guardian" in errors.read_text(encoding="utf-8"), "G-5: error logged")
        queue_file.write_text("[]", encoding="utf-8")
        r = run(project, on)
        check(r.returncode == 0 and r.stdout == "", f"G-5: not an object {r.stdout}")

        # G-6: by hand (`check`) the same line; an empty queue is said there, so the person sees it was asked
        queue_file.write_text(json.dumps(queue()), encoding="utf-8")
        r = run(project, on, args=("check",))
        check(r.returncode == 0 and "nic nie czeka na ocenę" in r.stdout, f"G-6: check {r.stdout}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} testów strażnika założeń pdi w sesji (mode-pdi)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

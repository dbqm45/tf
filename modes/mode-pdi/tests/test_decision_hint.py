#!/usr/bin/env python3
"""Tests of decision_hint.py: what pdi decided or is deciding in the area of a prompt (pdi P2), fake pdi-records."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

REL_WORK = Path(".claude") / "hooks" / "decision_hint.py"
REL_SRC = Path("modes") / "mode-pdi" / "hooks" / "decision_hint.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL_WORK).is_file() or (p / REL_SRC).is_file()), None)
HOOK = (ROOT / REL_WORK) if ROOT and (ROOT / REL_WORK).is_file() else ((ROOT / REL_SRC) if ROOT else None)
PROMPT = "Przenieśmy kolejkę zadań z Redisa do Postgresa"
LINES = ("pdi — decyzje związane z tą prośbą (powiedz o nich człowiekowi, zanim zaproponujesz rozwiązanie):\n"
         "- zapadła: DEC-0001 (2026-12-01) — Kolejka zadań w Postgresie. → przejrzyj")

FAKE = textwrap.dedent('''
    """Fake `pdi-records hints`: logs the arguments and the stdin, answers from ANSWER like pdi."""
    import json, os, sys
    text = sys.stdin.read()
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": sys.argv[1:], "stdin": text}) + "\\n")
    if os.environ.get("FAKE_FAIL"):
        sys.exit(3)
    print(open(os.environ["FAKE_ANSWER"], encoding="utf-8").read())
''')


def answer(*refs: str) -> dict:
    hints = [{"ref": r, "state": "decided", "kind": "decision"} for r in refs]
    return {"hints": hints, "count": len(hints), "text": LINES if hints else ""}


def run(project: Path, env: dict, prompt: str = PROMPT, args: tuple = ()) -> subprocess.CompletedProcess:
    stdin = prompt if args else json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s-1",
                                            "cwd": str(project), "prompt": prompt})
    full = {"PATH": os.environ.get("PATH", ""), "HOME": str(project), "CLAUDE_PROJECT_DIR": str(project), **env}
    if not (HOOK.parent / "hook_errors.py").is_file():
        full["PYTHONPATH"] = str(ROOT / "core" / "hooks")   # source tree: the core hooks live apart from the mode's
    return subprocess.run([sys.executable, str(HOOK), *args], input=stdin, capture_output=True, text=True, env=full,
                          cwd=project, timeout=60)


def main() -> int:
    if HOOK is None:
        print("✗ nie znaleziono decision_hint.py")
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
        project = base / "sklep-lokalny"
        project.mkdir()
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        subprocess.run(["git", "-C", str(project), "remote", "add", "origin", "git@github.com:acme/sklep.git"],
                       check=True)
        (base / "fake.py").write_text(FAKE, encoding="utf-8")
        answer_file, log = base / "answer.json", base / "calls.jsonl"
        on = {"TF_DECISION_CACHE_CMD": f"{sys.executable} {base / 'fake.py'}", "FAKE_ANSWER": str(answer_file),
              "FAKE_LOG": str(log)}

        def calls() -> list:
            return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

        # H-1: off without configuration or with TF_DECISION_HINTS=0: pdi is not asked, nothing printed
        answer_file.write_text(json.dumps(answer("DEC-0001")), encoding="utf-8")
        r1 = run(project, {"FAKE_LOG": str(log)})
        r2 = run(project, {**on, "TF_DECISION_HINTS": "0"})
        check(all(r.returncode == 0 and not r.stdout for r in (r1, r2)) and not calls(), "H-1: off")

        # H-2: a match — pdi's lines into the context; the prompt only on stdin, the repo's name as the project
        r = run(project, on)
        call = calls()[-1]
        check(r.returncode == 0 and r.stdout.strip() == LINES, f"H-2: lines {r.stdout!r}")
        check(call["argv"] == ["hints", "--project", "sklep", "--source", "hook"] and call["stdin"] == PROMPT,
              f"H-2: call {call}")

        # H-3: nothing matches — silence (an unnecessary line is noise)
        answer_file.write_text(json.dumps(answer()), encoding="utf-8")
        r = run(project, on)
        check(r.returncode == 0 and r.stdout == "", f"H-3: silent {r.stdout!r}")

        # H-4: a prompt with fewer than two content words does not ask pdi at all
        before = len(calls())
        r = run(project, on, prompt="tak")
        check(r.returncode == 0 and r.stdout == "" and len(calls()) == before, "H-4: short prompt spared")

        # H-5: pdi unavailable or a broken answer — nothing printed, the error logged without the prompt
        r = run(project, {**on, "FAKE_FAIL": "1"})
        errors = project / ".tf" / "logs" / "hook-errors.jsonl"
        logged = errors.read_text(encoding="utf-8") if errors.is_file() else ""
        check(r.returncode == 0 and r.stdout == "", f"H-5: quiet {r.stdout!r}")
        check("decision_hint" in logged and "Redisa" not in logged, f"H-5: logged {logged}")
        answer_file.write_text("[]", encoding="utf-8")
        r = run(project, on)
        check(r.returncode == 0 and r.stdout == "", f"H-5: not an object {r.stdout!r}")

        # H-6: broken hook input — nothing, never a block
        r = subprocess.run([sys.executable, str(HOOK)], input="{not json", capture_output=True, text=True,
                           env={**os.environ, **on, "CLAUDE_PROJECT_DIR": str(project)}, cwd=project, timeout=60)
        check(r.returncode == 0 and r.stdout == "", f"H-6: {r.stdout!r}")

        # H-7: by hand (`check`) the words come on stdin; no match is said there, so the person sees it was asked
        answer_file.write_text(json.dumps(answer()), encoding="utf-8")
        r = run(project, on, args=("check",))
        check(r.returncode == 0 and "nic nie zapadło" in r.stdout, f"H-7: check {r.stdout!r}")

        # H-8: without origin the directory's name is the project
        plain = base / "magazyn"
        plain.mkdir()
        answer_file.write_text(json.dumps(answer("DEC-0001")), encoding="utf-8")
        run(plain, on)
        check(calls()[-1]["argv"][2] == "magazyn", f"H-8: {calls()[-1]}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} testów podpowiedzi decyzji pdi (mode-pdi)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

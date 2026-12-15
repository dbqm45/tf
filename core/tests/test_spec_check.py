#!/usr/bin/env python3
"""Task spec check tests (.tf/factory/spec_check.py, the `tf spec new|check` commands).
python3 .claude/tests/test_spec_check.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
SCRIPT = ROOT / ".tf" / "factory" / "spec_check.py"
TASK = ROOT / ".tf" / "factory" / "task_state.py"
CTF = ROOT / ".tf" / "factory" / "tf.py"
CHANGES = Path("docs") / "project" / "changes"

GOOD = """# Spec: Limit dobowy

## Acceptance criteria

- AC-1: Given postój 12 godzin, when kierowca płaci, then opłata wynosi 45 zł.
- AC-2: Given postój 25 godzin i 1 minutę, when kierowca płaci, then opłata to 45 zł i stawka za drugą dobę.

## Unchanged

- Pierwsze 30 minut jest bezpłatne.

## Out of scope

- Abonamenty.

## Open questions

- Czy limit dotyczy też motocykli?
"""
GOOD_EN = """# Specification: Daily cap

## Acceptance criteria

### AC-1
Given a 12-hour stay
When the driver pays
Then the fee is 45 PLN

## Unchanged

- The first 30 minutes are free.

## Out of scope

- none, because the story only changes the cap value

## Open questions
"""


def run(project: Path, script: Path, *args: str):
    return subprocess.run([sys.executable, str(script), *args], cwd=project, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)})


def main() -> int:
    fails = []
    total = 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    if not SCRIPT.is_file():
        print(f"✗ missing {SCRIPT}")
        return 1
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        run(p, TASK, "start", "PROJ-1", "--title", "Limit dobowy")
        spec = p / CHANGES / "PROJ-1" / "spec.md"

        def verdict(text: str, *extra: str):
            spec.write_text(text, encoding="utf-8")
            return run(p, SCRIPT, "check", "PROJ-1", *extra)

        r = run(p, SCRIPT, "check", "PROJ-1")
        check(r.returncode == 2 and "spec.md" in r.stdout, f"SP-1: no file → code 2 with the file name: {r.returncode} {r.stdout}")
        r = verdict(GOOD)
        check(r.returncode == 0 and "2" in r.stdout, f"SP-2: a valid spec (English syntax, Polish content) → code 0, number of criteria: {r.stdout}{r.stderr}")
        r = verdict(GOOD_EN)
        check(r.returncode == 0, f"SP-3: in English, a criterion over three lines, “none, because…”: {r.stdout}{r.stderr}")

        # r13: 6 runs left the template's own lines next to their content (SPEC-007, one turn each): an untouched
        # template line in a section that has its own content is removed by the check, and it says so
        left = GOOD.replace("- Pierwsze 30 minut jest bezpłatne.\n", "- Pierwsze 30 minut jest bezpłatne.\n"
                            "- <what must keep working as before — or „none, because …”>\n")
        left += "\n## Open questions\n\n- <question; if work cannot start without an answer, add [blocking] — or remove this line>\n"
        r = verdict(left)
        after = spec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "<what must keep working" not in after and "<question;" not in after
              and "Pierwsze 30 minut" in after and "template line" in r.stdout,
              f"SP-4b: untouched template lines beside real content are removed, and said: {r.stdout} {after[-300:]}")
        only = GOOD.replace("- Pierwsze 30 minut jest bezpłatne.\n", "- <what must keep working as before — or „none, because …”>\n")
        r = verdict(only)
        check(r.returncode == 1 and "SPEC-007" in r.stdout, f"SP-4c: a section with only the template line still fails: {r.stdout}")
        r = verdict(GOOD.replace(", then opłata wynosi 45 zł", ""))
        check(r.returncode == 1 and "SPEC-002" in r.stdout and "AC-1" in r.stdout and "5" in r.stdout,
              f"SP-4: a criterion without Wtedy → SPEC-002 with the identifier and line number: {r.stdout}")
        r = verdict(GOOD.replace("- AC-2:", "- AC-1:"))
        check(r.returncode == 1 and "SPEC-003" in r.stdout, f"SP-5: a repeated identifier → SPEC-003: {r.stdout}")
        r = verdict(GOOD.replace("when kierowca płaci, then opłata wynosi", "when kierowca płaci and when wyjeżdża, then opłata wynosi"))
        check(r.returncode == 1 and "SPEC-004" in r.stdout, f"SP-6: two “when” in a criterion → SPEC-004: {r.stdout}")
        r = verdict(GOOD.replace("- Pierwsze 30 minut jest bezpłatne.\n", ""))
        check(r.returncode == 1 and "SPEC-005" in r.stdout and "Unchanged" in r.stdout, f"SP-7: an empty section → SPEC-005 with the name: {r.stdout}")
        r = verdict(GOOD.replace("## Out of scope\n\n- Abonamenty.\n\n", ""))
        check(r.returncode == 1 and "SPEC-005" in r.stdout and "Out of scope" in r.stdout, f"SP-8: a missing section → SPEC-005: {r.stdout}")
        r = verdict(GOOD.replace("- Abonamenty.", "- brak"))
        check(r.returncode == 1 and "SPEC-005" in r.stdout, f"SP-9: a bare “brak” without a reason → SPEC-005: {r.stdout}")
        r = verdict(GOOD.replace("- Abonamenty.", "- brak, bo historyjka zmienia tylko wartość limitu"))
        check(r.returncode == 0, f"SP-10: “brak, bo …” passes: {r.stdout}")
        r = verdict(GOOD.replace("- Czy limit dotyczy też motocykli?", "- [blocking] Czy limit dotyczy też motocykli?"))
        check(r.returncode == 1 and "SPEC-006" in r.stdout, f"SP-11: a blocking question → SPEC-006: {r.stdout}")
        r = verdict(GOOD.replace("## Acceptance criteria", "## Acceptance criteria\n\nTu nic nie ma.").replace("- AC-1:", "- ").replace("- AC-2:", "- "))
        check(r.returncode == 1 and "SPEC-001" in r.stdout, f"SP-12: no AC-n criteria → SPEC-001: {r.stdout}")
        # content rules in the core (without the pack-it overlay): an unverifiable outcome and a second action
        r = verdict(GOOD.replace("then opłata wynosi 45 zł", "then system działa poprawnie"))
        check(r.returncode == 1 and "SPEC-008" in r.stdout and "AC-1" in r.stdout and "poprawnie" in r.stdout,
              f"SP-24: a weak outcome (“działa poprawnie”) → SPEC-008 with the word: {r.stdout}")
        r = verdict(GOOD.replace("then opłata wynosi 45 zł", "then opłata 45 zł jest naliczona poprawnie"))
        check(r.returncode == 0, f"SP-25: an outcome with a concrete value passes despite the word “poprawnie”: {r.stdout}")
        r = verdict(GOOD_EN.replace("Then the fee is 45 PLN", "Then everything works as expected"))
        check(r.returncode == 1 and "SPEC-008" in r.stdout, f"SP-26: a weak outcome in English → SPEC-008: {r.stdout}")
        r = verdict(GOOD.replace("when kierowca płaci, then opłata wynosi", "when kierowca płaci, a następnie wyjeżdża, then opłata wynosi"))
        check(r.returncode == 1 and "SPEC-004" in r.stdout, f"SP-27: “a następnie” in the When part is a second action → SPEC-004: {r.stdout}")
        mixed = (GOOD.replace("# Spec:", "# Spec:").replace("## Acceptance criteria", "## Acceptance criteria")
                 .replace("## Unchanged", "## Unchanged").replace("## Out of scope", "## Out of scope")
                 .replace("## Open questions", "## Open questions").replace("Given", "Given")
                 .replace(", when", ", when").replace(", then", ", then"))
        r = verdict(mixed)
        check(r.returncode == 0, f"SP-30: English syntax with Polish content passes: {r.stdout}")
        r = verdict(mixed.replace("- Czy limit", "- [blocking] Czy limit"))
        check(r.returncode == 1 and "SPEC-006" in r.stdout, f"SP-31: znacznik [blocking] blokuje start: {r.stdout}")
        r = verdict(GOOD.replace("Given postój 12 godzin, when", "Given postój 12 godzin oraz kartę mieszkańca, when"))
        check(r.returncode == 0, f"SP-28: a conjunction in the Given part is not a second action: {r.stdout}")
        # SPEC-009: a warning (not an error) when no criterion describes disallowed behaviour
        r = verdict(GOOD)
        check(r.returncode == 0 and "SPEC-009" in r.stdout and "⚠" in r.stdout,
              f"SP-29: only positive criteria → warning SPEC-009, code 0: {r.stdout}")
        NEG = GOOD.replace("\n\n## Unchanged", "\n- AC-3: Given nieopłacony postój, when kierowca podjeżdża do wyjazdu, "
                           "then szlaban się nie otwiera.\n\n## Unchanged")
        r = verdict(NEG)
        check(r.returncode == 0 and "SPEC-009" not in r.stdout, f"SP-30: a negative criterion (“nie otwiera”) → no warning: {r.stdout}")
        r = verdict(NEG.replace("then szlaban się nie otwiera", "then system odmawia wyjazdu z komunikatem „Opłać postój”"))
        check(r.returncode == 0 and "SPEC-009" not in r.stdout, f"SP-31: a refusal as the outcome → no warning: {r.stdout}")
        r = verdict(GOOD_EN.replace("Then the fee is 45 PLN", "Then the fee is 45 PLN\n\n### AC-2\nGiven an unpaid stay\n"
                                    "When the driver reaches the exit\nThen the barrier does not open"))
        check(r.returncode == 0 and "SPEC-009" not in r.stdout, f"SP-32: a negative in English (“does not”) → no warning: {r.stdout}")
        r = verdict(GOOD, "--json")
        try:
            data = json.loads(r.stdout)
        except ValueError:
            data = {}
        check(data.get("ok") is True and [w.get("rule") for w in data.get("warnings", [])] == ["SPEC-009"],
              f"SP-33: --json: the warning in the warnings field, ok unchanged: {r.stdout[:300]}")
        r = verdict(GOOD, "--json")
        try:
            data = json.loads(r.stdout)
        except ValueError:
            data = {}
        check(data.get("ok") is True and data.get("criteria") == ["AC-1", "AC-2"] and data.get("errors") == [],
              f"SP-13: --json: ok, the list of criteria, errors: {r.stdout[:200]}")

        # template: `new` creates a file with the task title, does not overwrite, and an unfilled template does not pass
        spec.unlink()
        r = run(p, SCRIPT, "new", "PROJ-1")
        text = spec.read_text(encoding="utf-8") if spec.is_file() else ""
        check(r.returncode == 0 and "Limit dobowy" in text and "AC-1" in text, f"SP-14: new creates spec.md with the task title: {r.stdout}{r.stderr}")
        check("negative" in text, f"SP-34: the template suggests a negative criterion: {text[:400]}")
        r = run(p, SCRIPT, "check", "PROJ-1")
        check(r.returncode == 1 and "SPEC-007" in r.stdout, f"SP-15: an unfilled template → SPEC-007: {r.stdout}")
        r = run(p, SCRIPT, "new", "PROJ-1")
        check(r.returncode == 1 and spec.read_text(encoding="utf-8") == text, f"SP-16: new does not overwrite an existing file: {r.returncode}")
        r = run(p, SCRIPT, "new", "PROJ-404")
        check(r.returncode == 1 and not (p / CHANGES / "PROJ-404").exists(), f"SP-17: new without a task → refusal: {r.returncode} {r.stdout}")

        # stage gate: with an invalid spec the task does not enter the plan stage; after the fix it does
        r = run(p, TASK, "stage", "PROJ-1", "plan")
        check(r.returncode == 1 and "SPEC-007" in r.stdout and "tf spec check PROJ-1" in r.stdout,
              f"SP-18: the plan stage rejected on spec errors: {r.returncode} {r.stdout}")
        r = run(p, TASK, "stage", "PROJ-1", "spec")
        check(r.returncode == 0, f"SP-19: the spec stage can be entered with an unfinished file: {r.stdout}")
        spec.write_text(GOOD, encoding="utf-8")
        r = run(p, TASK, "stage", "PROJ-1", "plan")
        check(r.returncode == 0, f"SP-20: after the fix the plan stage passes: {r.stdout}{r.stderr}")
        run(p, TASK, "start", "PROJ-2", "--title", "Bez specyfikacji")
        r = run(p, TASK, "stage", "PROJ-2", "implementation")
        check(r.returncode == 0, f"SP-21: a task without spec.md works as before: {r.stdout}")
        spec.write_text(GOOD.replace(", then opłata wynosi 45 zł", ""), encoding="utf-8")
        r = run(p, TASK, "stage", "PROJ-1", "implementation", "--force")
        check(r.returncode == 0, f"SP-22: --force skips the spec gate: {r.stdout}")

        # via `tf`: a project with the engine in .tf/factory/ and an install manifest
        (p / ".tf" / "factory").mkdir(parents=True)
        (p / ".claude").mkdir()
        (p / ".claude" / "factory-manifest.json").write_text("{}", encoding="utf-8")
        for name in ("spec_check.py", "task_state.py"):
            shutil.copy(SCRIPT.with_name(name), p / ".tf" / "factory" / name)
        r = subprocess.run([sys.executable, str(CTF), "spec", "check", "PROJ-1"], cwd=p, capture_output=True, text=True,
                           timeout=60, env={**os.environ, "CLAUDE_PROJECT_DIR": str(p)})
        check(r.returncode == 1 and "SPEC-002" in r.stdout, f"SP-23: tf spec check: {r.returncode} {r.stdout}{r.stderr}")

    # 2026-12-14 tf rerun: no run checked docs/domena.md's example (1,035 → 1,04) on the code before freezing "Unchanged"
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        run(p, TASK, "start", "PROJ-2", "--title", "Korekta")
        (p / "docs").mkdir(exist_ok=True)
        (p / "docs" / "domena.md").write_text("# Domena\n\n- Stany: `issued` → `sent`.\n"
                                              "- Zaokrąglenie: połówki od zera, 1,035 → 1,04 i −1,035 → −1,04.\n", encoding="utf-8")
        spec = p / CHANGES / "PROJ-2" / "spec.md"

        def verdict2(text: str, *extra: str):
            spec.write_text(text, encoding="utf-8")
            return run(p, SCRIPT, "check", "PROJ-2", *extra)

        r = verdict2(GOOD)
        check(r.returncode == 1 and "SPEC-013" in r.stdout and "docs/domena.md:4" in r.stdout and "1,035" in r.stdout
              and "domena.md:3" not in r.stdout,
              f"SP-40: domain docs with a numeric example and no „Domain examples” section → SPEC-013 listing the "
              f"example (file:line), not the state arrow: {r.stdout}")
        ex = GOOD + "\n## Domain examples\n\n- docs/domena.md:4 1,035 → 1,04 — holds: `test/money.test.js`\n"
        r = verdict2(ex)
        check(r.returncode == 0, f"SP-41: an example with file:line, a verdict and evidence passes: {r.stdout}")
        r = verdict2(ex.replace(" — holds: `test/money.test.js`", ""))
        check(r.returncode == 1 and "SPEC-014" in r.stdout, f"SP-42: an example without holds/breaks and evidence → SPEC-014: {r.stdout}")
        r = verdict2(ex.replace("holds", "breaks"))
        check(r.returncode == 1 and "SPEC-015" in r.stdout,
              f"SP-43: „breaks” without a criterion, a fix or a question → SPEC-015: {r.stdout}")
        r = verdict2(ex.replace("holds: `test/money.test.js`", "breaks: `test/money.test.js` (1,03) → fix in AC-2"))
        check(r.returncode == 0, f"SP-44: „breaks” fixed by an existing criterion passes: {r.stdout}")
        r = verdict2(ex.replace("holds: `test/money.test.js`", "breaks: `test/money.test.js` (1,03) → fix in AC-9"))
        check(r.returncode == 1 and "SPEC-015" in r.stdout and "AC-9" in r.stdout,
              f"SP-45: „breaks” pointing at a criterion that does not exist → SPEC-015: {r.stdout}")
        r = verdict2(ex.replace("holds: `test/money.test.js`", "breaks: `test/money.test.js` (1,03) → question")
                     .replace("- Czy limit", "- Domena: 1,035 → 1,04 a kod daje 1,03 — naprawić?\n- Czy limit"))
        check(r.returncode == 0, f"SP-46: „breaks” asked as an open question passes: {r.stdout}")
        r = verdict2(GOOD + "\n## Domain examples\n\n- none, because the task does not touch rounding or numbering\n")
        check(r.returncode == 0, f"SP-47: „none, because …” passes: {r.stdout}")
        r = verdict2(GOOD + "\n## Domain examples\n\n- none\n")
        check(r.returncode == 1 and "SPEC-013" in r.stdout, f"SP-48: a bare „none” → SPEC-013: {r.stdout}")
        (p / "docs" / "domena.md").write_text("# Domena\n\n- Stany: `issued` → `sent`.\n", encoding="utf-8")
        r = verdict2(GOOD)
        check(r.returncode == 0, f"SP-49: domain docs without a numeric example — no section needed: {r.stdout}")
        (p / "docs" / "domena.md").write_text("# Domena\n\n- Zaokrąglenie: 1,035 → 1,04.\n", encoding="utf-8")
        run(p, TASK, "start", "PROJ-3", "--title", "Inna")
        run(p, SCRIPT, "new", "PROJ-3")
        fresh = (p / CHANGES / "PROJ-3" / "spec.md").read_text(encoding="utf-8")
        check("## Domain examples" in fresh and "docs/domena.md:3" in fresh and "1,035 → 1,04" in fresh,
              f"SP-50: `new` lists the domain examples to check on the code: {fresh[-400:]}")
        r = run(p, SCRIPT, "check", "PROJ-3")
        check(r.returncode == 1 and "SPEC-007" in r.stdout, f"SP-51: the listed examples are a template to fill: {r.stdout}")

    # 2026-12-14 tf rerun 4: every LOOP-011 spec kept „Zaokrąglanie wartości dodatnich” in „Unchanged” next to
    # docs/domena.md:9 (1,035 → 1,04) marked breaks; the review then reverted the correct fix
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        run(p, TASK, "start", "PROJ-4", "--title", "Korekta")
        (p / "docs").mkdir(exist_ok=True)
        (p / "docs" / "domena.md").write_text("# Domena\n\n- Zaokrąglenie do grosza: połówki od zera, 1,035 → 1,04.\n",
                                              encoding="utf-8")
        spec = p / CHANGES / "PROJ-4" / "spec.md"
        breaks = ("\n## Domain examples\n\n- docs/domena.md:3 Zaokrąglenie do grosza: połówki od zera, 1,035 → 1,04 — "
                  "breaks: `test/money.test.js` (1,03) → fix in AC-2\n")
        spec.write_text(GOOD.replace("- Pierwsze 30 minut jest bezpłatne.",
                                     "- Pierwsze 30 minut jest bezpłatne.\n- Zaokrąglanie wartości dodatnich.") + breaks,
                        encoding="utf-8")
        r = run(p, SCRIPT, "check", "PROJ-4")
        check(r.returncode == 1 and "SPEC-016" in r.stdout and "docs/domena.md:3" in r.stdout,
              f"SP-52: an „Unchanged” item on the subject of a broken domain example → SPEC-016: {r.stdout}")
        spec.write_text(GOOD + breaks, encoding="utf-8")
        r = run(p, SCRIPT, "check", "PROJ-4")
        check(r.returncode == 0, f"SP-53: „Unchanged” on other subjects passes: {r.stdout}")
        spec.write_text(GOOD.replace("- Pierwsze 30 minut jest bezpłatne.",
                                     "- Pierwsze 30 minut jest bezpłatne.\n- Zaokrąglanie wartości dodatnich.")
                        + breaks.replace("breaks:", "holds:").replace(" (1,03) → fix in AC-2", ""), encoding="utf-8")
        r = run(p, SCRIPT, "check", "PROJ-4")
        check(r.returncode == 0, f"SP-54: „Unchanged” on the subject of an example that holds passes: {r.stdout}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} task spec tests")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

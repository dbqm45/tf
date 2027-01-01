#!/usr/bin/env python3
"""Tests of the change log (mode-pdi, skill pdi-decisions, scripts/decision_record.py): `change new` and `check`
against the header from the pdi 0.3.0 contract (contract/change.schema.json). python3 .claude/tests/test_decision_record.py"""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REL = Path(".claude") / "skills" / "pdi-decisions" / "scripts" / "decision_record.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL).is_file()), None)
SCRIPT = ROOT / REL if ROOT else None

# Header fields from pdi/contract/change.schema.json 0.3.0 (additionalProperties: false).
SCHEMA_KEYS = {"artifact", "phase", "status", "version", "author", "created", "updated", "inputs", "change", "source",
               "source_reported_at", "tasks", "superseded_by"}   # change.schema.json of the pdi contract 0.5.0
REQUIRED = {"artifact", "phase", "status", "version", "created", "updated", "change"}
FIX = Path(__file__).resolve().parent / "fixtures" / "pdi-contract"   # copy of the pdi contract (version in VERSION, unchanged)

# Release plan from pdi docs/plan-g1-g2.md §5.2 (rows TSK-59 and TSK-60 added to R2, as in the contract example).
RELEASE_OK = """# docs/project/changes/CHG-12/release.yaml   (contract 0.4.0)
change: CHG-12
mvp:
  release: R1
  outcome: Klient może ponowić nieudaną płatność bez podwójnego obciążenia
  metric: { name: odzyskane_platnosci, target: ">= 25%", horizon_days: 30 }
  guardrails: [podwojne_obciazenia = 0]
releases:
  - { id: R1, name: MVP, tasks: [TSK-57, TSK-58] }
  - { id: R2, tasks: [TSK-59, TSK-60] }
flags:
  - key: payment-retry
    tasks: [TSK-57, TSK-58]
    owner: PO Payments
    remove_by: 2026-12-31
    rollout:
      - { stage: internal, min_days: 3, exit: "0 błędów krytycznych" }
      - { stage: "10%", min_days: 7, exit: "odzyskane >= 15%, duplikaty = 0" }
      - { stage: "100%" }
"""
PLAN_ROWS = """| Slice | Release | Flag | Value | Files | Verification |
|---|---|---|---|---|---|
| TSK-57 | R1 | payment-retry | ponowienie płatności | | |
| TSK-58 | R1 | payment-retry | brak podwójnego obciążenia | | |
| TSK-59 | R2 | — | historia prób | | |
| TSK-60 | R2 | | powiadomienie | | |
"""


def run(args, cwd):
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


def header(path: Path) -> dict:
    """Simple header YAML: `key: value` and lists `[a, b]`."""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), path
    out = {}
    for line in text.split("---\n")[1].splitlines():
        k, _, v = line.partition(":")
        v = v.split(" #")[0].strip()
        out[k.strip()] = [x.strip() for x in v[1:-1].split(",") if x.strip()] if v.startswith("[") else v
    return out


def jl(r) -> list:
    try:
        return json.loads(r.stdout) if r.returncode == 0 else []
    except ValueError:
        return []


def write(path: Path, head: str, body: str = "# x\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{head.strip()}\n---\n{body}", encoding="utf-8")


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    if SCRIPT is None:
        print(f"✗ brak skryptu {REL}")
        return 1
    today = dt.date.today().isoformat()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        r = run(["change", "new", "CHG-12", "--source", "PRB-34"], repo)
        d = repo / "docs" / "project" / "changes" / "CHG-12"
        check(r.returncode == 0, f"D-1: change new succeeds: {r.stdout}{r.stderr}")
        names = sorted(p.name for p in d.glob("*.md")) if d.is_dir() else []
        check(names == ["decisions.md", "intent.md", "plan.md"], f"D-2: trzy artefakty zmiany: {names}")
        for n in names:
            h = header(d / n)
            check(set(h) <= SCHEMA_KEYS, f"D-3 {n}: tylko pola ze schematu: {set(h) - SCHEMA_KEYS}")
            check(REQUIRED <= set(h), f"D-4 {n}: pola wymagane: {REQUIRED - set(h)}")
            check(h.get("artifact") == n[:-3] and h.get("change") == "CHG-12" and h.get("source") == "PRB-34"
                  and h.get("status") == "draft" and h.get("version") == "1"
                  and h.get("created") == today and h.get("updated") == today,
                  f"D-5 {n}: header values: {h}")
            check(("tasks" in h) == (n == "plan.md"), f"D-6 {n}: tasks tylko w plan.md")
        intent = (d / "intent.md").read_text(encoding="utf-8") if d.is_dir() else ""
        for sec in ("## Problem", "## Success metrics", "## Out of scope", "## Constraints", "## When it is a failure",
                    "## Related"):
            check(sec in intent, f"D-2a: intent.md has the section {sec!r} (constraints, failure and related items are written by a human)")
        r = run(["check"], repo)
        check(r.returncode == 0, f"D-7: a fresh log passes check: {r.stdout}{r.stderr}")
        # a factory task folder next to a change (task.json, files without a pdi header) is not a change — check skips it
        for key in ("CHG-12-TSK-57", "PROJ-123"):
            folder = repo / "docs/project/changes" / key
            folder.mkdir(parents=True)
            (folder / "task.json").write_text('{"schema": 1, "key": "%s"}\n' % key, encoding="utf-8")
            for name in ("ticket.md", "plan.md", "spec.md", "report.md"):
                (folder / name).write_text(f"# {name}\n\n- [ ] S1 — coś\n", encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode == 0 and "ticket.md" not in r.stdout,
              f"D-7a: check skips task folders (task.json without intent.md): {r.returncode} {r.stdout}{r.stderr}")
        (d / "task.json").write_text('{"schema": 1, "key": "CHG-12"}\n', encoding="utf-8")
        (d / "notatka.md").write_text("# bez nagłówka\n", encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode == 1 and "notatka.md" in r.stdout,
              f"D-7b: zmiana z task.json (ma intent.md) jest nadal sprawdzana: {r.returncode} {r.stdout}")
        (d / "notatka.md").unlink()
        (d / "task.json").unlink()
        import shutil
        for key in ("CHG-12-TSK-57", "PROJ-123"):
            shutil.rmtree(repo / "docs/project/changes" / key)
        r = run(["change", "new", "CHG-12"], repo)
        check(r.returncode != 0 and "already exists" in r.stdout + r.stderr, "D-8: existing directory → error")
        check(header(d / "intent.md").get("source") == "PRB-34", "D-9: existing files not overwritten")
        r = run(["change", "new", "chg-1"], repo)
        check(r.returncode != 0, "D-10: bad change key shape → error")
        r = run(["change", "new", "CHG-13", "--source", "34"], repo)
        check(r.returncode != 0 and not (d.parent / "CHG-13").exists(), "D-11: bad report key → error without a directory")
        r = run(["change", "new", "CHG-14"], repo)
        check(r.returncode == 0 and "source" not in header(d.parent / "CHG-14" / "intent.md"),
              "D-12: without --source the header has no source field")

    bad = {
        "brak change": "artifact: intent\nphase: discovery\nstatus: draft\nversion: 1\ncreated: 2026-10-23\nupdated: 2026-10-23",
        "change != katalog": "artifact: intent\nphase: discovery\nstatus: draft\nversion: 1\ncreated: 2026-10-23\n"
                             "updated: 2026-10-23\nchange: CHG-99",
        "nieznany artifact": "artifact: memo\nphase: discovery\nstatus: draft\nversion: 1\ncreated: 2026-10-23\n"
                             "updated: 2026-10-23\nchange: CHG-1",
        "nieznany status": "artifact: intent\nphase: discovery\nstatus: done\nversion: 1\ncreated: 2026-10-23\n"
                           "updated: 2026-10-23\nchange: CHG-1",
        "unknown field": "artifact: intent\nphase: discovery\nstatus: draft\nversion: 1\ncreated: 2026-10-23\n"
                         "updated: 2026-10-23\nchange: CHG-1\nowner: ja",
        "tasks outside the plan": "artifact: intent\nphase: discovery\nstatus: draft\nversion: 1\ncreated: 2026-10-23\n"
                           "updated: 2026-10-23\nchange: CHG-1\ntasks: [TSK-1]",
        "bad source key": "artifact: intent\nphase: discovery\nstatus: draft\nversion: 1\ncreated: 2026-10-23\n"
                            "updated: 2026-10-23\nchange: CHG-1\nsource: prb-1",
        "bad date": "artifact: intent\nphase: discovery\nstatus: draft\nversion: 1\ncreated: 23.10.2026\n"
                    "updated: 2026-10-23\nchange: CHG-1",
        "bad version": "artifact: intent\nphase: discovery\nstatus: draft\nversion: 0\ncreated: 2026-10-23\n"
                      "updated: 2026-10-23\nchange: CHG-1",
    }
    for label, head in bad.items():
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "docs" / "project" / "changes" / "CHG-1" / "intent.md", head)
            r = run(["check"], tmp)
            check(r.returncode != 0, f"D-13 check detects: {label} ({r.stdout.strip()[:200]})")
    with tempfile.TemporaryDirectory() as tmp:
        # A plan in a status other than draft (Z7b-1a, DZ6, DZ7, N20) must have the "Options considered" and "Change targets" sections.
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-1" / "plan.md",
              "artifact: plan\nphase: plan\nstatus: accepted\nversion: 2\nauthor: x\ncreated: 2026-10-23\n"
              "updated: 2026-10-24\ninputs: [docs/project/changes/CHG-1/intent.md]\nchange: CHG-1\nsource: PRB-3\n"
              "tasks: [TSK-57, TSK-58]",
              "## Options considered\n\n### Option A\n\n### Option B\n\n## Change targets (targets)\n\n")
        r = run(["check"], tmp)
        check(r.returncode == 0, f"D-14: a valid plan (contract example) passes: {r.stdout}{r.stderr}")
        r = run(["check"], Path(tmp) / "docs")
        check(r.returncode == 0 and "no change artifacts" in r.stdout.lower(), f"D-15: bez docs/project/changes — nic do sprawdzenia: {r.stdout}")
        # D-15a: `check --change` checks only that change — old artifacts of other changes do not block the phase (CHG-4, 2026-11-07).
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-2" / "intent.md",
              "artifact: intent\nphase: discovery\nstatus: draft\nversion: 0\ncreated: 2026-10-23\n"
              "updated: 2026-10-23\nchange: CHG-2")
        r = run(["check"], tmp)
        check(r.returncode != 0 and "CHG-2" in r.stdout, f"D-15a: bez --change dalej sprawdza wszystkie zmiany: {r.stdout}")
        r = run(["check", "--change", "CHG-1"], tmp)
        check(r.returncode == 0 and "CHG-2" not in r.stdout, f"D-15b: --change CHG-1 skips the error in CHG-2: {r.stdout}")
        r = run(["check", "--change", "CHG-2"], tmp)
        check(r.returncode != 0 and "CHG-2" in r.stdout, f"D-15c: --change CHG-2 still detects its error: {r.stdout}")
        r = run(["check", "--change", "CHG-9"], tmp)
        check(r.returncode != 0 and "CHG-9" in r.stdout, f"D-15d: unknown change → error, not a silent OK: {r.stdout}")
        r = run(["check", "--change", "../x"], tmp)
        check(r.returncode != 0, f"D-15e: bad change key → error: {r.stdout}")

    # F0b: decisions — add, pending, mark, export, check of entries.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12", "--source", "PRB-34"], repo)
        dec = repo / "docs" / "project" / "changes" / "CHG-12" / "decisions.md"
        add = ["decision", "add", "CHG-12", "--statement", "Eksport do CSV zamiast XLSX.",
               "--why", "Klienci i tak otwierają go w arkuszu.", "--kind", "product", "--by", "właściciel produktu"]
        r = run(add, repo)
        check(r.returncode == 0 and "CHG-12/D1" in r.stdout, f"E-1: decision add zwraca ref CHG-12/D1: {r.stdout}{r.stderr}")
        text = dec.read_text(encoding="utf-8")
        check("## Eksport do CSV zamiast XLSX." in text and "- ref: CHG-12/D1" in text and "- id:\n" in text
              and "- sent: no" in text and f"- date: {today}" in text and "- drafted_by: ai" in text,
              f"E-2: decisions.md entry with ref, empty id, sent: no, date and draft: {text[-400:]}")
        r = run(add[:3] + ["--statement", "Druga.", "--why", "Bo tak.", "--kind", "technical", "--by", "zespół",
                           "--source-kind", "slack", "--drafted-by", "human"], repo)
        check(r.returncode == 0 and "CHG-12/D2" in r.stdout, "E-3: kolejny wpis dostaje D2")
        r = run(add[:3] + ["--statement", "Zła.", "--why", "x", "--kind", "decyzja", "--by", "x"], repo)
        check(r.returncode != 0, "E-4: unknown decision kind → error")
        r = run(["decision", "add", "CHG-99", "--statement", "x", "--why", "x", "--kind", "other", "--by", "x"], repo)
        check(r.returncode != 0 and "change new" in r.stdout + r.stderr, "E-5: no change log → error with a hint")
        r = run(["decision", "pending"], repo)
        items = jl(r)
        first = items[0] if items else {}
        check(r.returncode == 0 and [i.get("ref") for i in items] == ["CHG-12/D1", "CHG-12/D2"],
              f"E-6: pending lists unsent entries in order: {r.stdout[:300]}")
        check(first.get("record_decision") == {
                  "statement": "Eksport do CSV zamiast XLSX.", "why": "Klienci i tak otwierają go w arkuszu.",
                  "kind": "product", "source": {"kind": "claude-cli"}, "drafted_by": "ai",
                  "decided_by": "właściciel produktu", "decided_at": today, "links": {"chg": "CHG-12", "prb": "PRB-34"}},
              f"E-7: argumenty record_decision zgodne z kontraktem decyzji: {first}")
        check(first.get("present_decision_draft") == first.get("record_decision"),
              f"E-7b: pdi takes the decision as a draft (present_decision_draft), record_decision is the old name: {first}")
        r = run(["decision", "mark", "CHG-12/D1", "--id", "DEC-41"], repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "- id: DEC-41" in text and text.count("- sent: yes") == 1,
              f"E-8: mark wpisuje id i sent: yes: {r.stdout}{r.stderr}")
        r = run(["decision", "mark", "CHG-12/D1", "--id", "DEC-42"], repo)
        check(r.returncode != 0 and "DEC-41" in dec.read_text(encoding="utf-8"), "E-9: marking again with another id → error, no change")
        r = run(["decision", "mark", "CHG-12/D2", "--id", "dec-1"], repo)
        check(r.returncode != 0, "E-10: bad DEC number shape → error")
        r = run(["decision", "pending"], repo)
        check([i.get("ref") for i in jl(r)] == ["CHG-12/D2"], "E-11: after mark one unsent entry remains")
        r = run(["decision", "export"], repo)
        allx = jl(r)
        check([(d.get("ref"), d.get("id"), d.get("sent")) for d in allx] == [("CHG-12/D1", "DEC-41", True),
                                                                            ("CHG-12/D2", None, False)]
              and len(allx) > 1 and allx[1].get("source") == {"kind": "slack"} and allx[1].get("drafted_by") == "human",
              f"E-12: export of all decisions with id and sent state: {r.stdout[:400]}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"E-13: dziennik z decyzjami przechodzi check: {r.stdout}")
        dec.write_text(dec.read_text(encoding="utf-8").replace("- id: DEC-41", "- id: 41"), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "CHG-12/D1" in r.stdout, f"E-14: check detects a bad number in a decision: {r.stdout}")
        dec.write_text(dec.read_text(encoding="utf-8").replace("- id: 41\n- sent: yes", "- id:\n- sent: yes"),
                       encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0, f"E-15: check wykrywa sent: yes bez numeru: {r.stdout}")

    # Contract 0.32.0: a decision made in an agent tool (source.kind agent) names the tool (source.tool).
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12"], repo)
        dec = repo / "docs" / "project" / "changes" / "CHG-12" / "decisions.md"
        add = ["decision", "add", "CHG-12", "--statement", "Kolejka zamiast crona.", "--why", "Mniej opóźnień.",
               "--kind", "technical", "--by", "zespół"]
        r = run(add + ["--source-kind", "agent"], repo)
        check(r.returncode != 0 and "--tool" in r.stdout + r.stderr, f"AG-1: source agent without --tool → error: {r.stdout}")
        r = run(add + ["--source-kind", "agent", "--tool", "Cursor"], repo)
        check(r.returncode != 0, "AG-2: a tool outside the contract's pattern (capitals) → error")
        r = run(add + ["--source-kind", "slack", "--tool", "cursor"], repo)
        check(r.returncode != 0, "AG-3: --tool only with --source-kind agent")
        r = run(add + ["--source-kind", "agent", "--tool", "claude-code"], repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "- source: agent\n" in text and "- tool: claude-code\n" in text,
              f"AG-4: the entry keeps the tool: {r.stdout}{text[-300:]}")
        items = jl(run(["decision", "pending"], repo))
        check(items and items[0].get("record_decision", {}).get("source") == {"kind": "agent", "tool": "claude-code"},
              f"AG-5: record_decision carries source.tool: {items}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"AG-6: the log with an agent decision passes check: {r.stdout}")
        dec.write_text(dec.read_text(encoding="utf-8").replace("- tool: claude-code\n", ""), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "tool" in r.stdout, f"AG-7: an unsent agent decision without a tool fails check: {r.stdout}")

    # PRB-16: a response to a ci_for_sdlc finding (finding field, optional effect), read by ci_for_sdlc from the repo.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12", "--source", "PRB-34"], repo)
        dec = repo / "docs" / "project" / "changes" / "CHG-12" / "decisions.md"
        add = ["decision", "add", "CHG-12"]
        plan = repo / "docs" / "project" / "changes" / "CHG-12" / "plan.md"
        plan.write_text(plan.read_text(encoding="utf-8").rstrip("\n") + "\n\n| Slice | Value |\n|---|---|\n| TSK-57 | ponowienie płatności |\n",
                        encoding="utf-8")
        fadd = add[:3] + ["--statement", "Błędy płatności pokazują kontakt do wsparcia.", "--why", "Ustalone ze wsparciem.",
                          "--kind", "product", "--by", "Ann", "--drafted-by", "human"]
        r = run(fadd + ["--finding", "DES-001:TSK-57", "--effect", "accept_risk"], repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "- finding: DES-001:TSK-57\n- effect: accept_risk\n" in text,
              f"F-1: decision add --finding zapisuje ustalenie i skutek: {r.stdout}{r.stderr}{text[-300:]}")
        r = run(fadd + ["--finding", "REQ-001:CHG-12"], repo)
        last = dec.read_text(encoding="utf-8").rsplit("\n## ", 1)[1]
        check(r.returncode == 0 and "- finding: REQ-001:CHG-12\n" in last and "effect" not in last,
              f"F-2: a finding of the change itself, no effect (resolve by default): {r.stdout}{last}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"F-3: entries with a finding pass check: {r.stdout}")
        for bad, why in ((["--finding", "des-1"], "finding id"), (["--finding", "DES-001:TSK-99"], "TSK-99"),
                         (["--effect", "resolve"], "--effect only with --finding")):
            r = run(fadd + bad, repo)
            check(r.returncode != 0 and why in r.stdout + r.stderr, f"F-4: {bad} → error ({why}): {r.stdout}{r.stderr}")
        dec.write_text(dec.read_text(encoding="utf-8").replace("- finding: DES-001:TSK-57", "- finding: DES-001:TSK-98"), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "TSK-98" in r.stdout, f"F-5: check: finding about an element outside the change → error: {r.stdout}")
        dec.write_text(dec.read_text(encoding="utf-8").replace("- finding: DES-001:TSK-98", "- finding: DES-001:TSK-57")
                       .replace("- effect: accept_risk", "- effect: ignore"), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "effect" in r.stdout, f"F-6: check: unknown effect → error: {r.stdout}")

    # G1.1: release plan release.yaml (pdi contract 0.4.0, release-plan.schema.json) and consistency with plan.md
    near = SCRIPT.parent / "release-plan.schema.json"
    check(near.is_file() and FIX.is_dir() and json.loads(near.read_text(encoding="utf-8"))
          == json.loads((FIX / "release-plan.schema.json").read_text(encoding="utf-8"))
          and (FIX / "VERSION").read_text(encoding="utf-8").strip(),
          "R-0: schemat obok skryptu = kopia z kontraktu pdi (fixtures/pdi-contract/VERSION)")
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        r = run(["change", "new", "CHG-12"], repo)
        rel = repo / "docs" / "project" / "changes" / "CHG-12" / "release.yaml"
        text = rel.read_text(encoding="utf-8") if rel.is_file() else ""
        check(r.returncode == 0 and "change: CHG-12" in text and "R1" in text and "release.yaml" in r.stdout,
              f"R-1: change new creates release.yaml with the R1 line: {r.stdout} {text[:300]}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"R-2: a fresh release.yaml passes check: {r.stdout}")

    def release_case(release: str, plan_tasks: str = "TSK-57, TSK-58, TSK-59, TSK-60", rows: str = PLAN_ROWS):
        tmp = tempfile.mkdtemp()
        d = Path(tmp) / "docs" / "project" / "changes" / "CHG-12"
        write(d / "plan.md", "artifact: plan\nphase: plan\nstatus: draft\nversion: 1\ncreated: 2026-10-25\n"
              f"updated: 2026-10-25\nchange: CHG-12\ntasks: [{plan_tasks}]", "# Plan zmiany CHG-12\n\n" + rows)
        (d / "release.yaml").write_text(release, encoding="utf-8")
        return run(["check"], tmp)

    example = (FIX / "release-plan.json").read_text(encoding="utf-8") if FIX.is_dir() else ""
    r = release_case(RELEASE_OK)
    check(r.returncode == 0, f"R-3: release plan from §5.2 of the G1 plan (YAML) + a matching plan.md passes: {r.stdout}")
    r = release_case(example)
    check(r.returncode == 0, f"R-4: the contract example (JSON is also YAML) passes: {r.stdout}")
    bad_release = {
        "schema: line X1": (RELEASE_OK.replace("id: R2", "id: X2"), "X2"),
        "schema: bad TSK key": (RELEASE_OK.replace("TSK-60]", "tsk-60]"), "tsk-60"),
        "schema: unknown field": (RELEASE_OK.replace("change: CHG-12", "change: CHG-12\nowner: ja"), "owner"),
        "mvp.release outside the lines": (RELEASE_OK.replace("release: R1", "release: R3"), "R3"),
        "TSK differs from plan.md": (RELEASE_OK.replace(", TSK-60]", "]"), "TSK-60"),
        "TSK in two lines": (RELEASE_OK.replace("tasks: [TSK-59, TSK-60]", "tasks: [TSK-58, TSK-59, TSK-60]"), "TSK-58"),
        "flag without stages": (RELEASE_OK.split("    rollout:")[0], "payment-retry"),
        "flag without remove_by": (RELEASE_OK.replace("    remove_by: 2026-12-31\n", ""), "remove_by"),
        "flag TSK outside the lines": (RELEASE_OK.replace("tasks: [TSK-57, TSK-58]\n    owner", "tasks: [TSK-57, TSK-99]\n    owner"),
                                  "TSK-99"),
        "invalid YAML": ("change: CHG-12\nreleases: [\n", "YAML"),
    }
    for label, (text, needle) in bad_release.items():
        r = release_case(text)
        check(r.returncode != 0 and needle in r.stdout and "release.yaml" in r.stdout,
              f"R-5 check wykrywa: {label} ({r.stdout.strip()[:300]})")
    r = release_case(RELEASE_OK, rows=PLAN_ROWS.replace("| TSK-59 | R2 |", "| TSK-59 | R1 |"))
    check(r.returncode != 0 and "TSK-59" in r.stdout and "Release" in r.stdout,
          f"R-6: kolumna „Release” w plan.md niezgodna z release.yaml: {r.stdout}")
    r = release_case(RELEASE_OK, rows=PLAN_ROWS.replace("| TSK-58 | R1 | payment-retry |", "| TSK-58 | R1 | — |"))
    check(r.returncode != 0 and "TSK-58" in r.stdout and "Flag" in r.stdout,
          f"R-7: kolumna „Flag” w plan.md niezgodna z release.yaml: {r.stdout}")
    # Self-check of the cut plan (core-delivery-lifecycle cut-plan.md) = REL-008 in ci_for_sdlc: a foundation with "Unblocks",
    # a cut with a requirement or verification. Columns as in the template: Kind, Requirements, Unblocks.
    plan_head = ("| Slice | Kind | Release | Flag | Value | Requirements | Unblocks | Files | Verification |\n|"
                 + "---|" * 9 + "\n")
    rows_ok = plan_head + (
        "| TSK-57 | fundament | R1 | payment-retry | (fundament) klucz idempotencji jest gotowy | | TSK-58 | | test klucza |\n"
        "| TSK-58 | cięcie | R1 | payment-retry | użytkownik może ponowić płatność | US-02 | — | | e2e ponowienia |\n"
        "| TSK-59 | cięcie | R2 | — | użytkownik widzi historię prób | US-03 | — | | |\n"
        "| TSK-60 | cięcie | R2 | | użytkownik dostaje powiadomienie | | — | | test powiadomienia |\n")
    r = release_case(RELEASE_OK, rows=rows_ok)
    check(r.returncode == 0, f"P-1: a plan with the Kind, Requirements, Unblocks columns and a correct self-check passes: {r.stdout}")
    bad_plan = {
        "foundation without Unblocks": (rows_ok.replace("| | TSK-58 | | test klucza |", "| | — | | test klucza |"),
                                      "TSK-57", "Unblocks"),
        "Unblocks outside the plan": (rows_ok.replace("| | TSK-58 | | test klucza |", "| | TSK-99 | | test klucza |"),
                                    "TSK-99", "Unblocks"),
        "foundation recognized by outcome": (rows_ok.replace("| TSK-57 | fundament |", "| TSK-57 | |")
                                        .replace("| | TSK-58 | | test klucza |", "| | | | test klucza |"),
                                        "TSK-57", "Unblocks"),
        "cut without a requirement and verification": (rows_ok.replace("| US-03 | — | | |", "| | — | | |"), "TSK-59", "Requirements"),
        "foundation only in the Kind column": (rows_ok.replace("(fundament) klucz idempotencji", "klucz idempotencji")
                                               .replace("| | TSK-58 | | test klucza |", "| | — | | test klucza |"),
                                               "TSK-57", "Unblocks"),
        "foundation in the KIND column (case-insensitive header)": (rows_ok.replace("| Slice | Kind |", "| Slice | KIND |")
                                       .replace("(fundament) klucz idempotencji", "klucz idempotencji")
                                       .replace("| | TSK-58 | | test klucza |", "| | — | | test klucza |"),
                                       "TSK-57", "Unblocks"),
    }
    for label, (rows, who, needle) in bad_plan.items():
        r = release_case(RELEASE_OK, rows=rows)
        check(r.returncode != 0 and who in r.stdout and needle in r.stdout and "plan.md" in r.stdout,
              f"P-2 check wykrywa: {label} ({r.stdout.strip()[:300]})")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-2" / "plan.md",
              "artifact: plan\nphase: plan\nstatus: draft\nversion: 1\ncreated: 2026-10-27\nupdated: 2026-10-27\n"
              "change: CHG-2\ntasks: [TSK-1, TSK-2]", "# Plan\n\n" + plan_head
              + "| TSK-1 | fundament | R1 | — | (fundament) schemat | | | | |\n| TSK-2 | cięcie | R1 | — | x | US-1 | | | |\n")
        r = run(["check"], tmp)
        check(r.returncode != 0 and "TSK-1" in r.stdout and "Unblocks" in r.stdout,
              f"P-3: the plan self-check also works without release.yaml: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        run(["change", "new", "CHG-3"], tmp)
        plan = Path(tmp) / "docs" / "project" / "changes" / "CHG-3" / "plan.md"
        head = next((ln for ln in plan.read_text(encoding="utf-8").splitlines() if ln.startswith("| Slice")), "")
        check(all(c in head for c in ("Kind", "Release", "Flag", "Requirements", "Unblocks", "Verification")),
              f"P-4: szablon plan.md ma kolumny samokontroli planu: {head}")
        r = run(["check"], tmp)
        check(r.returncode == 0, f"P-5: a fresh template passes check: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-1" / "plan.md",
              "artifact: plan\nphase: plan\nstatus: draft\nversion: 1\ncreated: 2026-10-23\nupdated: 2026-10-23\n"
              "change: CHG-1\ntasks: [TSK-1]")
        r = run(["check"], tmp)
        check(r.returncode == 0, f"R-8: zmiana sprzed G1.1 (bez release.yaml) nadal przechodzi: {r.stdout}")

    # Z7b-1a (DZ6, DZ7, N20): a non-draft plan needs the "Options considered" (≥2) and "Change targets" sections.
    head_accepted = ("artifact: plan\nphase: plan\nstatus: accepted\nversion: 1\ncreated: 2026-10-23\n"
                     "updated: 2026-10-23\nchange: CHG-5\ntasks: [TSK-1]")
    head_draft = ("artifact: plan\nphase: plan\nstatus: draft\nversion: 1\ncreated: 2026-10-23\n"
                  "updated: 2026-10-23\nchange: CHG-5\ntasks: [TSK-1]")
    body_two = "## Options considered\n\n### Option A\nPlusy.\n### Option B\nPlusy.\n\n## Change targets (targets)\n\n"
    body_one = "## Options considered\n\n### Option A\nPlusy.\n\n## Change targets (targets)\n\n"
    body_no_targets = "## Options considered\n\n### Option A\nPlusy.\n### Option B\nPlusy.\n\n"
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_accepted, body_two)
        r = run(["check"], tmp)
        check(r.returncode == 0, f"Z-1: plan accepted z dwiema opcjami i celami przechodzi: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_accepted, body_one)
        r = run(["check"], tmp)
        check(r.returncode != 0 and "at least two" in r.stdout,
              f"Z-2: a plan with one option gets a finding: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_accepted,
              "## Change targets (targets)\n\n")
        r = run(["check"], tmp)
        check(r.returncode != 0 and "Options considered" in r.stdout,
              f"Z-3: a plan without the Options considered section gets a finding: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_accepted, body_no_targets)
        r = run(["check"], tmp)
        check(r.returncode != 0 and "Change targets" in r.stdout,
              f"Z-4: plan bez sekcji „Change targets” dostaje ustalenie: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        # A draft (`draft`) need not have the new sections — the architect adds them before the status moves on.
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_draft, "")
        r = run(["check"], tmp)
        check(r.returncode == 0, f"Z-5: a draft plan without the new sections passes: {r.stdout}")
    # Z-6..Z-8: English template (4c-x) — the "Options considered", "Option", "Change targets" headings and plan columns
    # in English (as in ci_for_sdlc connectors/repo.ts); the Polish forms are still accepted (Z-1..Z-4).
    body_en = ("| Slice | Kind | Release | Flag | Value | Requirements | Unblocks | Files | Verification |\n"
               "|---|---|---|---|---|---|---|---|---|\n"
               "| TSK-1 | slice | R1 | — | the user can pay | US-2 | — | | npm test |\n\n"
               "## Options considered\n\n### Option A\nPros.\n### Option B\nPros.\n\n## Change targets (`targets`)\n\n")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_accepted, body_en)
        r = run(["check"], tmp)
        check(r.returncode == 0, f"Z-6: plan po angielsku (opcje, cele, kolumny) przechodzi: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_accepted,
              body_en.replace("### Option B\nPros.\n", ""))
        r = run(["check"], tmp)
        check(r.returncode != 0 and "at least two" in r.stdout, f"Z-7: jedna opcja po angielsku dostaje ustalenie: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp) / "docs" / "project" / "changes" / "CHG-5" / "plan.md", head_accepted,
              body_en.replace("| TSK-1 | slice | R1 | — | the user can pay | US-2 | — |",
                              "| TSK-1 | foundation | R1 | — | (foundation) the schema is ready | | — |"))
        r = run(["check"], tmp)
        check(r.returncode != 0 and "Unblocks" in r.stdout,
              f"Z-8: fundament bez „Unblocks” w angielskim planie dostaje ustalenie: {r.stdout}")

    # decision gate: decyzja z bramki w pdi (gate.decided) zapisana w repo z numerem z rejestru (F4, D2/R1)
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12"], repo)
        dec = repo / "docs" / "project" / "changes" / "CHG-12" / "decisions.md"
        gate = ["decision", "gate", "CHG-12", "--gate", "B1", "--outcome", "approved", "--id", "DEC-41"]
        r = run(gate, repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "CHG-12/D1" in r.stdout, f"G-1: decision gate dopisuje wpis D1: {r.stdout}{r.stderr}")
        check("## Gate B1: approved" in text and "- id: DEC-41" in text and "- sent: yes" in text
              and "- kind: gate" in text and "- by: pdi" in text and "- source: manual" in text
              and "- drafted_by: human" in text and "DEC-41" in text.split("- why:")[-1].splitlines()[0],
              f"G-2: wpis z numerem z pdi, sent: yes, rodzaj gate: {text[-500:]}")
        r = run(gate, repo)
        check(r.returncode == 0 and dec.read_text(encoding="utf-8").count("DEC-41") == text.count("DEC-41")
              and "already" in r.stdout, f"G-3: ponowienie z tym samym numerem nic nie dopisuje: {r.stdout}")
        r = run(["decision", "pending"], repo)
        check(jl(r) == [], "G-4: a gate decision does not wait to be sent")
        r = run(["check"], repo)
        check(r.returncode == 0, f"G-5: a log with a gate decision passes check: {r.stdout}")
        r = run(["decision", "gate", "CHG-12", "--gate", "B2", "--outcome", "changes_requested", "--id", "DEC-42",
                 "--by", "PO Payments", "--date", "2026-10-26"], repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "## Gate B2: changes_requested" in text and "- by: PO Payments" in text
              and "- date: 2026-10-26" in text, f"G-6: --by i --date: {r.stdout}{text[-300:]}")
        for bad, why in ((["--outcome", "maybe"], "outcome"), (["--id", "41"], "id"), (["--gate", ""], "gate")):
            args = gate[:3] + ["--gate", "B3", "--outcome", "approved", "--id", "DEC-43"]
            i = args.index(bad[0])
            args[i + 1] = bad[1]
            r = run(args, repo)
            check(r.returncode != 0, f"G-7: bad {why} → error: {r.stdout}")
        r = run(["decision", "gate", "CHG-12", "--gate", "B3", "--outcome", "approved", "--id", "DEC-45",
                 "--why", "Bez zmian w config/build.json.\n Dlaczego: DEC-0003   to rozstrzyga."], repo)
        line = dec.read_text(encoding="utf-8").split("- id: DEC-45")[-1].split("- why:")[1].splitlines()[0]
        check(r.returncode == 0 and line.strip() == "Bez zmian w config/build.json. Dlaczego: DEC-0003 to rozstrzyga. "
              "(decision in the pdi gate inbox, DEC-45)", f"G-9: --why trafia do wpisu w jednym wierszu: {line!r}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"G-10: wpis z --why przechodzi check: {r.stdout}")
        # contract 0.21.0: the gate entry keeps the hash of the artifact version the human approved
        sha = "ab" * 32
        r = run(["decision", "gate", "CHG-12", "--gate", "B4", "--outcome", "approved", "--id", "DEC-46",
                 "--artifact-sha256", sha], repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and f"- artifact_sha256: {sha}" in text.split("- id: DEC-46")[-1],
              f"G-11: --artifact-sha256 goes into the entry: {r.stdout}{text[-300:]}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"G-12: an entry with artifact_sha256 passes check: {r.stdout}")
        r = run(["decision", "gate", "CHG-12", "--gate", "B5", "--outcome", "approved", "--id", "DEC-47",
                 "--artifact-sha256", "nie-skrot"], repo)
        check(r.returncode != 0 and "DEC-47" not in dec.read_text(encoding="utf-8"),
              f"G-13: a bad hash → error, nothing written: {r.stdout}")
        r = run(["decision", "gate", "CHG-99", "--gate", "B1", "--outcome", "approved", "--id", "DEC-44"], repo)
        check(r.returncode != 0 and "change new" in r.stdout, "G-8: no change log → error with a hint")

        # contract 0.48.0 (DV2 part 2): a gate passed by a gate policy rule, not by a person — rule and policy version
        version = "cd" * 32
        policy = repo / "policy.json"

        def write_policy(**over):
            policy.write_text(json.dumps({"rule": "docs-only", "version": version,
                                          "veto_until": "2027-01-01T12:00:00Z", **over}), encoding="utf-8")
            return ["--policy", str(policy)]

        r = run(["decision", "gate", "CHG-12", "--gate", "B1", "--outcome", "approved", "--id", "DEC-48",
                 "--by", "gate policy (docs-only)", *write_policy()], repo)
        entry = dec.read_text(encoding="utf-8").split("- id: DEC-48")[-1].split("\n## ")[0]
        check(r.returncode == 0 and "- authority: policy" in entry and "- policy_rule: docs-only" in entry
              and f"- policy_version: {version}" in entry and "- veto_until: 2027-01-01T12:00:00Z" in entry
              and "- drafted_by: human" in entry and "rule docs-only" in entry.split("- why:")[1].splitlines()[0],
              f"GP-1: --policy records the rule, the policy version and the veto window: {r.stdout}{entry}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"GP-2: an entry passed by a policy rule passes check: {r.stdout}")
        r = run(["decision", "export"], repo)
        exported = next((d for d in jl(r) if d.get("id") == "DEC-48"), {})
        check(exported.get("authority") == "policy" and exported.get("automation") == {
            "level": 2, "rule": "docs-only", "policy_version": version, "veto_until": "2027-01-01T12:00:00Z"},
              f"GP-3: export gives authority policy and automation as in decision.schema.json: {exported}")
        for n, (args, why) in enumerate((
                (["--gate", "B2", "--outcome", "changes_requested"], "outcome other than approved"),
                (["--gate", "B3", "--outcome", "approved"], "B3 always stays with a person"),
                (["--gate", "B2", "--outcome", "approved", "*rule"], "bad rule id"),
                (["--gate", "B2", "--outcome", "approved", "*version"], "bad policy version"),
                (["--gate", "B2", "--outcome", "approved", "*veto"], "bad veto_until"),
                (["--gate", "B2", "--outcome", "approved", "*missing"], "veto_until missing"))):
            over = {"*rule": {"rule": "Docs Only"}, "*version": {"version": "abc"}, "*veto": {"veto_until": "jutro"},
                    "*missing": {"veto_until": None}}.get(args[-1], {})
            flags = write_policy(**over)
            if over.get("veto_until", "") is None:
                data = json.loads(policy.read_text(encoding="utf-8"))
                del data["veto_until"]
                policy.write_text(json.dumps(data), encoding="utf-8")
            dec_id = f"DEC-6{n}"
            r = run(["decision", "gate", "CHG-12", *[a for a in args if not a.startswith("*")], "--id", dec_id,
                     *flags], repo)
            check(r.returncode != 0 and dec_id not in dec.read_text(encoding="utf-8"),
                  f"GP-4: {why} → error, nothing written: {r.stdout}")

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-7"], repo)
        dec = repo / "docs" / "project" / "changes" / "CHG-7" / "decisions.md"
        base = dec.read_text(encoding="utf-8")
        entry = ("\n## Gate B1: approved\n- ref: CHG-7/D1\n- id: DEC-9\n- sent: yes\n- date: 2027-01-01\n"
                 "- by: gate policy (docs-only)\n- kind: gate\n- why: passed by a rule\n- source: manual\n"
                 "- drafted_by: human\n")
        for extra, why in (("- policy_rule: docs-only\n", "policy fields without authority: policy"),
                           ("- authority: policy\n- policy_rule: docs-only\n", "authority: policy without a version"),
                           ("- authority: decider\n", "authority other than policy")):
            dec.write_text(base + entry + extra, encoding="utf-8")
            r = run(["check"], repo)
            check(r.returncode != 0 and "CHG-7/D1" in r.stdout, f"GP-5: {why} → check error: {r.stdout}")
        dec.write_text(base + entry.replace("approved", "rejected") + "- authority: policy\n- policy_rule: docs-only\n"
                       f"- policy_version: {'ef' * 32}\n- veto_until: 2027-01-01T12:00:00Z\n", encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "approved" in r.stdout, f"GP-6: a policy entry is an approved gate only: {r.stdout}")

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12"], repo)
        # --- report date in the header (pdi contract 0.5.0, lead time from the report in ShipScope) ---
        r = run(["change", "new", "CHG-30", "--source", "PRB-3", "--source-reported-at", "2026-10-20"], repo)
        h = header(repo / "docs" / "project" / "changes" / "CHG-30" / "intent.md")
        check(r.returncode == 0 and h.get("source_reported_at") == "2026-10-20" and h.get("source") == "PRB-3",
              f"S-1: change new writes the report date in the header: {r.stdout} {h}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"S-2: a header with the report date passes check: {r.stdout}")
        r = run(["change", "new", "CHG-31", "--source", "PRB-3", "--source-reported-at", "wczoraj"], repo)
        check(r.returncode != 0 and not (repo / "docs" / "project" / "changes" / "CHG-31").exists(),
              f"S-3: bad report date → error, nothing is created: {r.stdout}")
        r = run(["change", "new", "CHG-32", "--source-reported-at", "2026-10-20"], repo)
        check(r.returncode != 0 and "--source" in r.stdout, f"S-4: date without a source → error: {r.stdout}")
        intent = repo / "docs" / "project" / "changes" / "CHG-30" / "intent.md"
        intent.write_text(intent.read_text(encoding="utf-8").replace("source_reported_at: 2026-10-20",
                                                                     "source_reported_at: 20.10.2026"), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "source_reported_at" in r.stdout, f"S-5: bad date in the header → check: {r.stdout}")

    # Z1 (PRB-3): odpowiedzi na pytania bramki i decyzje zmiany z rejestru pdi (kontrakt pdi 0.12.0)
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12"], repo)
        dec = repo / "docs" / "project" / "changes" / "CHG-12" / "decisions.md"
        answers = repo / "answers.json"
        answers.write_text(json.dumps([
            {"question": "Czy config/build.json zostaje w repo? (adresat: właściciel)",
             "answer": "Nie —\n generuje go build (DEC-0003)."},
            {"question": "Kto zatwierdza teksty?", "answer": "Właściciel produktu."}], ensure_ascii=False),
            encoding="utf-8")
        r = run(["decision", "gate", "CHG-12", "--gate", "B2", "--outcome", "approved", "--id", "DEC-7",
                 "--answers", str(answers)], repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "- question: Czy config/build.json zostaje w repo? (adresat: właściciel)\n"
              "- answer: Nie — generuje go build (DEC-0003).\n- question: Kto zatwierdza teksty?\n"
              "- answer: Właściciel produktu.\n" in text, f"Z1-1: --answers writes the pairs in the gate entry: {r.stdout}{text[-600:]}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"Z1-2: wpis z odpowiedziami przechodzi check: {r.stdout}")
        bad = repo / "bad.json"
        for content in ('[{"question": "Q?"}]', '{"question": "Q?", "answer": "A"}', "not json"):
            bad.write_text(content, encoding="utf-8")
            r = run(["decision", "gate", "CHG-12", "--gate", "B3", "--outcome", "approved", "--id", "DEC-8",
                     "--answers", str(bad)], repo)
            check(r.returncode != 0 and "DEC-8" not in dec.read_text(encoding="utf-8"),
                  f"Z1-3: bad --answers ({content}) → error, nothing appended: {r.stdout}")

        linked = repo / "linked.json"
        decisions = [
            {"id": "DEC-3", "statement": "config/build.json nie jest w repo — generuje go build.",
             "why": "Powtarzalne buildy.\nZgoda zespołu.", "decided_at": "2026-10-30", "decided_by": "właściciel",
             "kind": "technical", "source_kind": "ci_for_sdlc", "drafted_by": "human"},
            {"id": "DEC-5", "statement": "Eksport tylko CSV.", "why": "Zgłaszający pracuje w arkuszu.",
             "decided_at": "2026-10-30", "decided_by": "PO", "kind": "product", "source_kind": "meeting",
             "drafted_by": "ai", "answers": [{"question": "Jaki format?", "answer": "CSV."}]},
            {"id": "DEC-7", "statement": "Bramka B2", "why": "x", "decided_at": "2026-10-31", "decided_by": "pdi",
             "kind": "gate", "source_kind": "console", "drafted_by": "human"},
        ]
        linked.write_text(json.dumps(decisions, ensure_ascii=False), encoding="utf-8")
        imp = ["decision", "import", "CHG-12", "--json", str(linked)]
        r = run(imp, repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "## config/build.json nie jest w repo — generuje go build.\n" in text
              and "- id: DEC-3\n- sent: yes\n" in text and "- why: Powtarzalne buildy. Zgoda zespołu.\n" in text
              and "- source: ci_for_sdlc\n" in text and text.count("- origin: pdi") == 2
              and "- question: Jaki format?\n- answer: CSV.\n" in text,
              f"Z1-4: import dopisuje decyzje z pdi z numerem i pochodzeniem: {r.stdout}{text[-900:]}")
        check(text.count("- id: DEC-7") == 1 and "skipped" in r.stdout,
              f"Z1-5: a decision whose number is already in decisions.md (gate) is skipped: {r.stdout}")
        r = run(imp, repo)
        check(r.returncode == 0 and dec.read_text(encoding="utf-8") == text,
              f"Z1-6: ponowny import nic nie zmienia (idempotentny po id): {r.stdout}")
        r = run(["check"], repo)
        check(r.returncode == 0, f"Z1-7: imported entries pass check: {r.stdout}")
        r = run(["decision", "pending"], repo)
        check(jl(r) == [], f"Z1-8: imported decisions do not wait to be sent to pdi: {r.stdout}")
        for broken, why in (([{**decisions[0], "id": "41"}], "bad id"), ([{**decisions[0], "kind": "x"}], "bad kind"),
                            ({"id": "DEC-1"}, "not a list")):
            linked.write_text(json.dumps(broken), encoding="utf-8")
            r = run(imp, repo)
            check(r.returncode != 0 and dec.read_text(encoding="utf-8") == text, f"Z1-9: {why} → error: {r.stdout}")
        r = run(["decision", "import", "CHG-99", "--json", str(linked)], repo)
        check(r.returncode != 0 and "change new" in r.stdout, f"Z1-10: no log → error: {r.stdout}")
        dec.write_text(text.replace("- origin: pdi", "- origin: slack", 1), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "origin" in r.stdout, f"Z1-11: nieznane pochodzenie → check: {r.stdout}")
        dec.write_text(text.replace("- answer: CSV.\n", "", 1), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode != 0 and "in pairs" in r.stdout, f"Z1-12: pytanie bez odpowiedzi → check: {r.stdout}")

    # Kontrakt pdi 0.12.0: decision.schema.json (kopia z tagu) zgodny z tym, co dziennik zapisuje i importuje
    import importlib.util
    spec = importlib.util.spec_from_file_location("decision_record", SCRIPT)
    drec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drec)
    schema = json.loads((FIX / "decision.schema.json").read_text(encoding="utf-8"))
    near = SCRIPT.parent / "decision.schema.json"
    check(near.is_file() and json.loads(near.read_text(encoding="utf-8")) == schema,
          "K-1: decision.schema.json obok skryptu = kopia z kontraktu pdi (fixtures/pdi-contract)")
    props = schema["properties"]
    check(set(props["kind"]["enum"]) == set(drec.KINDS),
          f"K-2: rodzaje decyzji = kind z kontraktu: {props['kind']['enum']} wobec {drec.KINDS}")
    check(set(props["source"]["properties"]["kind"]["enum"]) == set(drec.SOURCE_KINDS),
          f"K-3: source = source.kind z kontraktu: {props['source']['properties']['kind']['enum']}")
    check(props["source"]["properties"]["tool"]["pattern"] == drec.TOOL.pattern,
          f"K-3b: the tool pattern = source.tool from the contract: {props['source']['properties'].get('tool')}")
    item = props.get("answers", {}).get("items", {})
    check(set(item.get("required", [])) == {"question", "answer"} and item.get("additionalProperties") is False,
          f"K-4: answers in the contract = question/answer pairs written by --answers and import: {item}")
    auto = props["automation"]["properties"]
    events = json.loads((FIX / "event.schema.json").read_text(encoding="utf-8"))
    gate_policy = events["$defs"]["gate_decided"]["properties"]["policy"]["properties"]
    check("policy" in props["authority"]["enum"] and drec.POLICY_RULE.pattern == gate_policy["rule"]["pattern"]
          and drec.SHA256.pattern == gate_policy["version"]["pattern"] == auto["policy_version"]["pattern"]
          and drec.MOMENT.pattern == gate_policy["veto_until"]["pattern"] == auto["veto_until"]["pattern"],
          "K-4b: --policy checks rule, version and veto_until as gate.decided.policy and automation (contract 0.48.0)")
    example = json.loads((FIX / "decision.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12"], repo)
        src = repo / "linked.json"
        # shape from pdi (pdi.phase_decisions): decision fields from the contract, source.kind as source_kind
        src.write_text(json.dumps([{**{k: example[k] for k in ("id", "statement", "why", "decided_at", "decided_by",
                                                              "kind", "drafted_by")},
                                    "source_kind": example["source"]["kind"]}], ensure_ascii=False), encoding="utf-8")
        r = run(["decision", "import", "CHG-12", "--json", str(src)], repo)
        text = (repo / "docs/project/changes/CHG-12/decisions.md").read_text(encoding="utf-8")
        check(r.returncode == 0 and f"- id: {example['id']}" in text and run(["check"], repo).returncode == 0,
              f"K-5: the decision example from the contract imports and passes check: {r.stdout}")

    # Contract 0.22.0: what a decision applies to in the code (applies_to: path patterns and components).
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12"], repo)
        dec = repo / "docs" / "project" / "changes" / "CHG-12" / "decisions.md"
        base = ["decision", "add", "CHG-12", "--statement", "Dokumenty idą przez kolejkę.", "--why", "Skoki ruchu.",
                "--kind", "technical", "--by", "zespół"]
        r = run(base + ["--applies-to", "services/docs/**", "--applies-to", "src/*.py", "--component", "billing"], repo)
        text = dec.read_text(encoding="utf-8")
        check(r.returncode == 0 and "- applies_to: services/docs/**, src/*.py\n" in text
              and "- components: billing\n" in text, f"AT-1: the entry lists the patterns and components: {r.stdout}{text[-300:]}")
        r = run(["decision", "pending"], repo)
        args = (jl(r) or [{}])[0].get("record_decision", {})
        check(args.get("applies_to") == {"paths": ["services/docs/**", "src/*.py"], "components": ["billing"]},
              f"AT-2: pending passes applies_to to record_decision: {args}")
        check(run(["check"], repo).returncode == 0, "AT-3: an entry with applies_to passes check")
        for bad in (["--applies-to", "../secrets"], ["--applies-to", "/src"], ["--applies-to", "a, b"],
                    ["--component", "Billing"]):
            r = run(base + bad, repo)
            check(r.returncode != 0, f"AT-4: {bad} → error: {r.stdout}")
        dec.write_text(dec.read_text(encoding="utf-8").replace("- applies_to: services/docs/**", "- applies_to: ./services"),
                       encoding="utf-8")
        check(run(["check"], repo).returncode != 0, "AT-5: check rejects a hand-edited invalid pattern")
        r = run(base, repo)
        args = [i["record_decision"] for i in jl(run(["decision", "pending"], repo))]
        check(r.returncode == 0 and "applies_to" not in args[-1], f"AT-6: without --applies-to no applies_to: {args[-1:]}")
    schema = json.loads((SCRIPT.parent / "decision.schema.json").read_text(encoding="utf-8"))
    contract_pattern = schema["properties"].get("applies_to", {}).get("properties", {}).get("paths", {}).get("items", {})
    check(contract_pattern.get("pattern") is not None, "AT-7: the contract copy has applies_to.paths (0.22.0)")

    # DV3: the context of a change at the start of a task, locally (without the pdi server: decision_record.py context).
    cases = json.loads((FIX / "applies-to-cases.json").read_text(encoding="utf-8")) if FIX.is_dir() else {"cases": []}
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12", "--source", "PRB-34"], repo)
        d = repo / "docs" / "project" / "changes" / "CHG-12"
        intent = d / "intent.md"
        intent.write_text(intent.read_text(encoding="utf-8")
                          .replace("<Whose problem, in what situation, how we know (a report, data, a conversation).>",
                                   "Operator zmienia cennik w 200 sklepach przez dzień.")
                          .replace("- <A measurable outcome and a threshold.>", "- zmiana cennika w 200 sklepach < 10 min"),
                          encoding="utf-8")
        plan = d / "plan.md"
        plan.write_text(plan.read_text(encoding="utf-8").rstrip("\n")
                        + "\n\n## Gate questions\n- Czy limit to 1000 sklepów? [local; default: 1000]\n- Czy migrujemy stare?\n",
                        encoding="utf-8")
        base = ["decision", "add", "CHG-12", "--why", "Skoki ruchu.", "--kind", "technical", "--by", "zespół"]
        run(base + ["--statement", "Zmiany idą przez kolejkę.", "--applies-to", "services/bulk/**"], repo)
        run(base + ["--statement", "Bez zmian w API."], repo)
        r = run(["context", "CHG-12", "--paths", "services/bulk/queue.py", "README.md"], repo)
        ctx = json.loads(r.stdout) if r.returncode == 0 else {}
        check(ctx.get("change") == "CHG-12" and ctx.get("source") == "PRB-34" and ctx.get("origin") == "local",
              f"CX-1: context names the change, its report and that it is local: {r.stdout[:300]}{r.stderr}")
        check("Operator zmienia cennik" in ctx.get("intent", {}).get("problem", "")
              and ctx.get("intent", {}).get("success_metrics") == ["zmiana cennika w 200 sklepach < 10 min"]
              and "options" not in ctx.get("intent", {}),
              f"CX-2: intent sections without template placeholders: {ctx.get('intent')}")
        check([e.get("ref") for e in ctx.get("decisions", [])] == ["CHG-12/D1", "CHG-12/D2"]
              and ctx["decisions"][0].get("applies_to") == {"paths": ["services/bulk/**"]},
              f"CX-3: decisions of the change with applies_to: {ctx.get('decisions')}")
        check([q.get("question") for q in ctx.get("open_questions", [])] == ["Czy limit to 1000 sklepów?", "Czy migrujemy stare?"]
              and ctx["open_questions"][0].get("default") == "1000",
              f"CX-4: unanswered gate questions with their markers: {ctx.get('open_questions')}")
        check([m.get("ref") for m in ctx.get("code_decisions", [])] == ["CHG-12/D1"]
              and ctx["code_decisions"][0].get("matched") == ["services/bulk/queue.py"],
              f"CX-5: local decisions whose applies_to covers --paths: {ctx.get('code_decisions')}")
        check(run(["context", "CHG-99"], repo).returncode != 0, "CX-6: an unknown change → error")
    # Spec/plan/tasks consistency: decision fields reversibility, verify and supersedes, and the „## Decisions” trace
    # in plan.md (decision → cuts → requirement → how), checked as warnings that do not fail `check` (yet).
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-12", "--source", "PRB-34"], repo)
        d = repo / "docs" / "project" / "changes" / "CHG-12"
        (d / "release.yaml").unlink()   # the release plan has its own tests; here only plan.md and decisions.md
        base = ["decision", "add", "CHG-12", "--why", "Skoki ruchu.", "--by", "zespół"]
        r = run(base + ["--statement", "Kolejka.", "--kind", "technical", "--reversibility", "one_way"], repo)
        check(r.returncode != 0 and "--verify" in r.stdout, f"TR-1: one_way without --verify → error: {r.stdout}{r.stderr}")
        r = run(base + ["--statement", "Kolejka.", "--kind", "technical", "--reversibility", "sideways",
                        "--verify", "x"], repo)
        check(r.returncode != 0 and "sideways" in r.stdout, f"TR-2: unknown reversibility → error: {r.stdout}")
        r = run(base + ["--statement", "Kolejka.", "--kind", "technical", "--verify-kind", "test"], repo)
        check(r.returncode != 0, f"TR-3: --verify-kind without --verify → error: {r.stdout}")
        r = run(base + ["--statement", "Zmiany idą przez kolejkę.", "--kind", "technical", "--reversibility", "broad",
                        "--verify", "test e2e kolejki", "--verify-kind", "test"], repo)
        run(base + ["--statement", "Limit 1000 sklepów.", "--kind", "product", "--reversibility", "local"], repo)
        run(base + ["--statement", "Szablon commita.", "--kind", "process"], repo)
        r2 = run(base + ["--statement", "Limit 2000 sklepów.", "--kind", "product", "--supersedes", "CHG-12/D2"], repo)
        check(r.returncode == 0 and r2.returncode == 0, f"TR-4: decision add with the new fields: {r.stdout}{r2.stdout}")
        text = (d / "decisions.md").read_text(encoding="utf-8")
        check("- reversibility: broad\n- verify: test e2e kolejki\n- verify_kind: test\n" in text
              and "- supersedes: CHG-12/D2\n" in text, f"TR-5: the fields in the entry: {text[-600:]}")
        items = {i["ref"]: i["present_decision_draft"] for i in jl(run(["decision", "pending"], repo))}
        check(items.get("CHG-12/D1", {}).get("reversibility") == "broad"
              and items.get("CHG-12/D1", {}).get("confirmation") == {"how": "test e2e kolejki", "kind": "test"}
              and "confirmation" not in items.get("CHG-12/D2", {}) and "supersedes" not in items.get("CHG-12/D4", {}),
              f"TR-6: pending passes reversibility and confirmation; a local supersedes waits for a number: {items}")
        run(["decision", "mark", "CHG-12/D2", "--id", "DEC-7"], repo)
        items = {i["ref"]: i["present_decision_draft"] for i in jl(run(["decision", "pending"], repo))}
        check(items.get("CHG-12/D4", {}).get("supersedes") == "DEC-7",
              f"TR-7: once numbered, supersedes goes to pdi as the number: {items.get('CHG-12/D4')}")
        dec = d / "decisions.md"
        dec.write_text(text.replace("- reversibility: broad\n- verify: test e2e kolejki\n", "- reversibility: broad\n"),
                       encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode == 1 and "without verify" in r.stdout, f"TR-8: broad without verify in an entry → error: {r.stdout}")
        dec.write_text(text.replace("CHG-12/D2\n- id:\n- sent: no", "CHG-12/D2\n- id: DEC-7\n- sent: yes"), encoding="utf-8")

        plan = d / "plan.md"
        draft = plan.read_text(encoding="utf-8")
        cut_table = ("\n## Cuts\n\n| Slice | Kind | Release | Flag | Value | Requirements | Unblocks | Files | Verification |\n"
                     "|---|---|---|---|---|---|---|---|---|\n| TSK-57 | value | | | kolejka | US-1 | | | |\n"
                     "| TSK-58 | value | | | limit | US-2 | | | |\n")
        no_section = draft.split("## Decisions")[0] + "## Change targets" + draft.split("## Change targets", 1)[1]
        plan.write_text(no_section.replace("tasks: []", "tasks: [TSK-57, TSK-58]") + cut_table, encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode == 0 and "⚠" not in r.stdout,
              f"TR-9: a draft plan without the section and without requirements → no warnings: {r.stdout}")

        def plan_with(section, status="proposed"):
            body = no_section.replace("status: draft", f"status: {status}").replace("tasks: []", "tasks: [TSK-57, TSK-58]")
            plan.write_text(body + cut_table + ("\n## Decisions\n\n" + section if section is not None else ""),
                            encoding="utf-8")
            return run(["check"], repo)

        r = plan_with(None)
        check(r.returncode == 0 and r.stdout.count("⚠") == 1 and "no „## Decisions” section" in r.stdout
              and "CHG-12/D1, CHG-12/D4" in r.stdout and "warnings: 1" in r.stdout,
              f"TR-10: an older plan without the section → one warning naming the decisions in force: {r.stdout}")
        (d / "requirements.md").write_text("---\nartifact: requirements\nphase: requirements\nstatus: accepted\nversion: 1\n"
                                           "created: 2026-10-23\nupdated: 2026-10-23\nchange: CHG-12\n---\n"
                                           "# R\n\n## US-1 Kolejka\n## US-2 Limit\n", encoding="utf-8")
        head = "| Decision | Cuts | Requirement | How |\n|---|---|---|---|\n"
        good = head + "| CHG-12/D1 | TSK-57 | US-1 | worker czyta z kolejki |\n| DEC-9 | TSK-58 | US-2 | walidacja limitu |\n"
        r = plan_with(good.replace("DEC-9", "CHG-12/D4"))
        check(r.returncode == 0 and "⚠" not in r.stdout, f"TR-11: a complete trace → no warnings: {r.stdout}")
        r = plan_with(head + "| CHG-12/D1 | TSK-57 | US-1 | worker czyta z kolejki |\n")
        check(r.returncode == 0 and "does not trace CHG-12/D4" in r.stdout and "D3" not in r.stdout,
              f"TR-12: a product decision without a row → warning (a process one is not traced): {r.stdout}")
        r = plan_with(good.replace("DEC-9", "CHG-12/D4").replace("CHG-12/D4 | TSK-58 | US-2 | walidacja limitu",
                                                                 "CHG-12/D4 | TSK-58 | US-2 | walidacja limitu |\n"
                                                                 "| CHG-12/D2 | TSK-58 | US-2 | stary limit"))
        check(r.returncode == 0 and "cites CHG-12/D2, superseded by CHG-12/D4" in r.stdout,
              f"TR-13: a row citing a superseded decision → contradiction warning: {r.stdout}")
        r = plan_with(good.replace("DEC-9", "DEC-7"))
        check("cites DEC-7, superseded by CHG-12/D4" in r.stdout and "does not trace CHG-12/D4" in r.stdout,
              f"TR-14: the superseded decision by its pdi number too: {r.stdout}")
        r = plan_with(good)
        check("DEC-9, which is not in any decisions.md" in r.stdout, f"TR-15: a nonexistent decision → warning: {r.stdout}")
        r = plan_with(good.replace("DEC-9", "CHG-12/D4").replace("TSK-58 | US-2", "TSK-99 | US-7")
                      .replace("worker czyta z kolejki", ""))
        check("TSK-99 is not a cut of CHG-12" in r.stdout and "requirement US-7 is not in requirements.md" in r.stdout
              and "empty „How”" in r.stdout and r.returncode == 0,
              f"TR-16: a nonexistent cut and requirement, an empty How → warnings, exit 0: {r.stdout}")
        r = plan_with(good.replace("DEC-9", "CHG-12/D4").replace("TSK-58 | US-2", "TSK-58 | n/a — limit to reguła biznesowa"))
        check("⚠" not in r.stdout, f"TR-17: a requirement „n/a — reason” is a trace: {r.stdout}")
        r = plan_with(good.replace("DEC-9", "CHG-12/D4").replace("TSK-58 | US-2", "TSK-58 | n/a"))
        check("„n/a” without a reason" in r.stdout, f"TR-18: n/a without a reason → warning: {r.stdout}")
        r = plan_with("n/a — zmiana bez decyzji produktowych\n")
        check("says n/a, but CHG-12 has decisions to trace: CHG-12/D1, CHG-12/D4" in r.stdout,
              f"TR-19: section n/a while decisions exist → warning: {r.stdout}")
        r = plan_with("n/a\n")
        check("n/a without a reason" in r.stdout, f"TR-20: section n/a without a reason → warning: {r.stdout}")
        r = plan_with(None, status="draft")
        check("⚠" not in r.stdout, f"TR-21: a draft plan is not traced yet: {r.stdout}")
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        run(["change", "new", "CHG-3"], repo)
        run(["decision", "add", "CHG-3", "--statement", "Proces.", "--why", "w", "--kind", "process", "--by", "x"], repo)
        p = repo / "docs" / "project" / "changes" / "CHG-3" / "plan.md"
        t = p.read_text(encoding="utf-8").replace("status: draft", "status: accepted")
        p.write_text(t.split("## Decisions")[0] + "## Change targets" + t.split("## Change targets", 1)[1], encoding="utf-8")
        r = run(["check"], repo)
        check("⚠" not in r.stdout, f"TR-22: a plan without the section and without decisions to trace → no warning: {r.stdout}")
        p.write_text(t.replace("| {CHG}/D1", "| CHG-3/D1"), encoding="utf-8")
        r = run(["check"], repo)
        check(r.returncode == 0 and "CHG-3/D1" in r.stdout and "⚠" in r.stdout,
              f"TR-23: the template row left as is in an accepted plan → warnings, not errors: {r.stdout}")
    sys.path.insert(0, str(SCRIPT.parent))
    import decision_record as dr
    wrong = [c for c in cases["cases"] if dr.path_matches(c["pattern"], c["path"]) is not c["match"]]
    check(cases["cases"] and not wrong, f"CX-7: path matching passes the contract cases (applies-to-cases.json): {wrong}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tests of the change log (mode-pdi)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

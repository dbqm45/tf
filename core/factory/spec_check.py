#!/usr/bin/env python3
"""
A task specification checked by a script (step D of the run axis): `docs/project/changes/<KEY>/spec.md`.

  tf spec new <KEY>                 # spec.md template with the task title (does not overwrite an existing one)
  tf spec check <KEY> [--json]      # whether the specification is ready for the plan

File format (no artifact header — the file's state is kept by task.json):

  # Spec: <title>
  ## Acceptance criteria   - AC-1: Given <state>, when <one action>, then <observable result>.
  ## Unchanged             what should keep working as before (or "none, because …")
  ## Out of scope          what the story does not cover (or "none, because …")
  ## Open questions        a question without which work cannot start carries the marker [blocking]

A criterion may also take several lines under a `### AC-1` heading. Keywords and sections are in English (the Polish ones
from before 14.x are rewritten in open tasks by the 14.0.0 and 19.0.0 migrations); the criterion text may be in any language.

Rules — structural, no model:
  SPEC-001 no `AC-n` criteria · SPEC-002 a criterion without a Given, When or Then part · SPEC-003 duplicated
  identifier · SPEC-004 more than one "When" (one action per criterion) · SPEC-005 an "Unchanged" or "Out of
  scope" section empty, absent or just "none" without a reason · SPEC-006 an open question with the [blocking] marker ·
  SPEC-007 an unfilled template (`<…>` in a criterion or section) · SPEC-008 a result that cannot be verified
  ("działa poprawnie", "works as expected") without a number or a quoted value in the Then part.
An optional `## Rejected` section lists variants decided against. An item taken from the issue's comments
(`intake.py comments`) carries `[comment #N, <author>, <YYYY-MM-DD>: "<quote>"]`: SPEC-010 a criterion with such a source
(criteria come from the human, not from comments) · SPEC-011 a source in a wrong format or — with `comments.md` next to
spec.md — one whose number, author, date or quote does not match that comment. A finding a person accepted in DI
Definition (`intake.py definition`, `story_findings.py`, AN12) carries `[DI Definition, comment #N, <author>, <YYYY-MM-DD>:
"<quote>"]` under „Rejected”, „Out of scope” or „Decisions”: SPEC-010 in a criterion as well · SPEC-011 a wrong form,
no `definition.json` next to spec.md, or a finding no longer accepted there (struck) or with another author, day or
quote; `new` adds the accepted findings to the template.
Module specs (`module_spec.py`, a pilot): a criterion may carry `[replaces <KEY> AC-n]` (it takes that requirement's
place) and an optional `## Removed` section lists `- <KEY> AC-n: <reason>`; SPEC-012 either in another form.
Domain examples: when the project's domain docs (`domain*.md`, `domena*.md` at the root or under `docs/`) hold numeric
examples (`1,035 → 1,04`), `## Domain examples` says for each relevant one whether it holds on the current code
(`- <file:line> <example> — holds|breaks: `<test>``, or „none, because …”); `new` lists them. SPEC-013 no such section,
SPEC-014 an item without the source, holds/breaks or evidence, SPEC-015 a broken example without a fix (an existing
AC-n, [assumption]) or a question — a documented rule the code breaks is a bug, not „Unchanged” (2026-12-14 tf rerun).
SPEC-016 an „Unchanged” item on the subject of a broken example (a shared word stem with the example's line, the item does not name the
example's file:line) — the spec contradicts itself and the review reverts the fix (2026-12-14 tf rerun 4).
SPEC-009 (warning, does not block the stage): no criterion describes forbidden behavior — a refusal, an error,
"nie …" in the Then part; checked only for a specification without errors.
SPEC-004 also covers a connector of a further action in the When part ("a następnie", "potem", "oraz", "and then").
The remaining language rules (implementation detail, several actions in a story, the full dictionary) are checked by
`requirements_lint.py` from the pack-it pack, when installed.

With an invalid specification `tf task stage <KEY> plan` (and later stages) is refused. A task without `spec.md`
works as before.

Exit code: 0 — ready; 1 — errors (or `new` refused); 2 — missing file or invocation error. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")


def _engine_module(name: str):
    """A module of the engine next to this file, without touching sys.path; None when this engine has none."""
    import importlib.util
    path = Path(__file__).resolve().with_name(f"{name}.py")
    if name in sys.modules:
        return sys.modules[name]
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


story_findings = _engine_module("story_findings")   # DI Definition's accepted findings (AN12)

CHANGES = Path("docs") / "project" / "changes"
KEY = re.compile(r"[A-Z][A-Z0-9]*-[A-Za-z0-9][A-Za-z0-9-]*")
SECTIONS = {"criteria": ("acceptance criteria", "criteria"),
            "unchanged": ("unchanged",),
            "out": ("out of scope",),
            "rejected": ("rejected",),
            "removed": ("removed",),
            "questions": ("open questions",),
            "examples": ("domain examples",)}
LABEL = {"unchanged": "Unchanged", "out": "Out of scope"}
AC_START = re.compile(r"^\s*(?:[-*]\s+|#{3,6}\s+)?\**(AC-\d+)\**\s*[:—–-]?\s*(.*)$")
GIVEN = re.compile(r"\b(given)\b", re.I)
WHEN = re.compile(r"\b(when)\b", re.I)
THEN = re.compile(r"\b(then)\b", re.I)
NEXT_ACTION = re.compile(r"\b(a następnie|następnie|potem|oraz|po czym|and then|after that|afterwards)\b", re.I)
WEAK = re.compile(r"\b(poprawnie|prawidłowo|właściwie|odpowiednio|dobrze|sprawnie|bez problemu|bez problemów|zgodnie z oczekiwani\w+|"
                  r"działa|działają|correctly|properly|successfully|as expected|works|work fine|is fine)\b", re.I)
CONCRETE = re.compile(r"\d|[\"„“”'`«»]")       # a number or a quoted value — the result can be compared in a test
PLACEHOLDER = re.compile(r"<[^<>\n]{2,}>")
NONE_ONLY = re.compile(r"^(brak|nie dotyczy|none|n/a|-|—)[.!]?$", re.I)
BLOCKING = re.compile(r"\[blocking\]", re.I)
# a result describing forbidden behavior: a refusal, a block, an error, "nie …" (SPEC-009, warning only)
NEGATIVE = re.compile(r"\b(nie|odmaw\w*|odmow\w*|odrzuc\w*|blokuj\w*|zablok\w*|błęd\w*|zabron\w*|brak\w*|"
                      r"not|no|never|cannot|rejects?|rejected|denie[sd]|deny|error|forbidden|blocked)\b", re.I)
# an item taken from the issue's comments: [comment #N, <author>, <YYYY-MM-DD>: "<quote>"] (intake.py comments)
COMMENT_REF = re.compile(r"\[comment #")
# module specs (module_spec.py): a criterion that takes an earlier one's place, and the requirements a task removes
REPLACES_ANY = re.compile(r"\[replaces\b[^\]]*\]")
REPLACES_OK = re.compile(r"\[replaces [A-Z][A-Z0-9]*-[A-Za-z0-9][A-Za-z0-9-]* AC-\d+\]")
REMOVED_OK = re.compile(r"^[A-Z][A-Z0-9]*-[A-Za-z0-9][A-Za-z0-9-]* AC-\d+:\s*\S")
COMMENT_TAG = re.compile(r"\[comment #(\d+), ([^,\]]+), (\d{4}-\d{2}-\d{2}): [\"„“]([^\"”\]]+)[\"”]\]")
COMMENT_HEAD = re.compile(r"^### Comment #(\d+) · (.+?) · (\d{4}-\d{2}-\d{2})\s*$")
# a finding a person accepted in DI Definition (story_findings.py, AN12): [DI Definition, comment #N, <author>, <date>: "<quote>"]
DEF_REF = re.compile(r"\[DI Definition, comment #")
DEF_TAG = re.compile(r"\[DI Definition, comment #(\d+), ([^,\]]+), (\d{4}-\d{2}-\d{2}): \"([^\"\]]+)\"\]")
# domain docs (glossary and rules of the project) and the numeric examples in them: `1,035 → 1,04`, `10 -> 12`
DOMAIN_STEMS = ("domain", "domen")
EXAMPLE = re.compile(r"\d[^\s→]*\s*(?:→|->|=>)\s*\S*\d")
ITEM = re.compile(r"^\s*[-*]\s+(.*\S)\s*$")
EX_SOURCE = re.compile(r"[\w./-]+\.md:\d+")
EX_VERDICT = re.compile(r"\b(holds|breaks)\b", re.I)
EX_EVIDENCE = re.compile(r"`[^`]+`")
EX_FIX = re.compile(r"\bAC-\d+\b|\bquestion\b|\[assumption\]", re.I)
MAX_EXAMPLES = 12
TEMPLATE = """# Spec: {title}

Source: `ticket.md`. Each criterion is one behaviour: Given <state>, when <one action>, then <result that a test can
check>. Check: `tf spec check {key}`.

## Acceptance criteria

- AC-1: Given <initial state>, when <one action>, then <observable result>.
- AC-2: Given <state>, when <forbidden action or invalid data>, then <what the system does not do — refusal, message>.
  (negative criterion: what the result must not be; remove it if the story has none)

## Unchanged

- <what must keep working as before — or „none, because …”>

## Out of scope

- <what this story does not cover — or „none, because …”>

## Open questions

- <question; if work cannot start without an answer, add [blocking] — or remove this line>
"""


def domain_examples(root: Path) -> list[dict]:
    """Numeric examples (`1,035 → 1,04`) from the project's domain docs: `domain*.md`/`domena*.md` at the root or under
    `docs/` (not the task folders). The spec must say for each relevant one whether it holds on the current code."""
    files = [f for f in root.glob("*.md") if f.stem.lower().startswith(DOMAIN_STEMS)]
    docs = root / "docs"
    if docs.is_dir():
        files += [f for f in sorted(docs.rglob("*.md")) if f.stem.lower().startswith(DOMAIN_STEMS)
                  and CHANGES.as_posix() not in f.relative_to(root).as_posix()]
    out = []
    for f in files[:20]:
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            if EXAMPLE.search(line):
                text = re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip()
                out.append({"file": f.relative_to(root).as_posix(), "line": n, "text": text})
    return out[:MAX_EXAMPLES]


def examples_section(examples: list[dict]) -> str:
    """The spec template's section listing the domain examples to run on the current code."""
    if not examples:
        return ""
    items = "".join(f"- {e['file']}:{e['line']} {e['text']} — <holds|breaks>: `<the test or command that ran it>`\n"
                    for e in examples)
    return ("\n## Domain examples\n\n(Run each relevant example on the current code before writing „Unchanged”: "
            "holds, or breaks → fix in AC-n, [assumption] or question; an unrelated one → remove it.)\n\n" + items)


def check_examples(data: dict, examples: list[dict] | None, add) -> None:
    """SPEC-013 the project's domain docs have numeric examples and the spec does not say whether they hold;
    SPEC-014 an example without its source (file:line), holds/breaks or evidence; SPEC-015 a broken example with no
    fix (an existing AC-n, [assumption]) or question."""
    lines = data["sections"].get("examples")
    items = [(n, m.group(1)) for n, line in (lines or []) if (m := ITEM.match(line))]
    listing = "; ".join(f"{e['file']}:{e['line']} {e['text'][:80]}" for e in (examples or [])[:6])
    if not items or (len(items) == 1 and NONE_ONLY.match(items[0][1])):
        if examples:
            start = lines[0][0] if lines else 1
            add("SPEC-013", start, "the domain docs have examples — run the relevant ones on the current code and add "
                                   "„## Domain examples” (`- <file:line> <example> — holds|breaks: `<test>``, or "
                                   f"„none, because …”): {listing}")
        return
    if len(items) == 1 and re.match(r"^(brak|none)\b", items[0][1], re.I):
        return
    ids = set(data["criteria_ids"])
    questions = [x for _, x in filled(data["sections"].get("questions", [])) if not PLACEHOLDER.search(x)]
    for n, body in items:
        if PLACEHOLDER.search(body):
            add("SPEC-007", n, "„Domain examples”: template not filled in (`<…>`) — run the example and write holds or breaks")
            continue
        if not (EX_SOURCE.search(body) and EX_VERDICT.search(body) and EX_EVIDENCE.search(body)):
            add("SPEC-014", n, "a domain example needs its source (file:line), holds or breaks, and the test or "
                               "command that ran it in backticks")
            continue
        if EX_VERDICT.search(body).group(1).lower() != "breaks":
            continue
        refs = re.findall(r"\bAC-\d+\b", body)
        missing = [r for r in refs if r not in ids]
        if missing:
            add("SPEC-015", n, f"the broken example points at {', '.join(missing)}, which is not a criterion")
        elif not EX_FIX.search(body):
            add("SPEC-015", n, "a broken domain example is a bug: fix it (an AC-n, or [assumption] fix in this task) or "
                               "ask (question) — not „Unchanged”")
        elif re.search(r"\bquestion\b", body, re.I) and not refs and not questions:
            add("SPEC-015", n, "the broken example says „question”, but „Open questions” is empty — write the question")
    unchanged_contradictions(data, items, add)


LOOP_WORDS = {"break", "holds", "fixed", "assum", "quest", "unver", "denie", "comma", "readi", "sessi", "confi",
              "crite", "tests", "these", "there", "which", "while", "about", "would", "could"}


def subject_stems(text: str) -> set[str]:
    """The subject of a line: the first five letters of each word of five or more letters, without the loop's own
    words (breaks, question, unverified…). Five letters bridge inflection („zaokrąglenie”/„zaokrąglanie”) and English
    evidence next to a Polish example („rounds”/„Rounding”)."""
    return {w[:5].lower() for w in re.findall(r"[^\W\d_]{5,}", text)} - LOOP_WORDS


def unchanged_contradictions(data: dict, items: list[tuple[int, str]], add) -> None:
    """SPEC-016: an „Unchanged” item on the subject of a domain example marked `breaks` — the spec keeps what the
    domain docs call a bug, and the review then reverts the fix (2026-12-14 tf rerun 4: „Zaokrąglanie wartości
    dodatnich” next to docs/domena.md:9 1,035 → 1,04 breaks). An item that names the example's source on purpose
    (`docs/domena.md:9`) is not flagged."""
    broken = []
    for _, body in items:
        verdict = EX_VERDICT.search(body)
        source = EX_SOURCE.search(body)
        if verdict and source and verdict.group(1).lower() == "breaks":
            broken.append((source.group(0), subject_stems(body.replace(source.group(0), " "))))
    if not broken:
        return
    for n, body in filled(data["sections"].get("unchanged", [])):
        stems = subject_stems(body)
        for source, subject in broken:
            shared = stems & subject
            if shared and source not in body:
                add("SPEC-016", n, f"„Unchanged” keeps the subject of {source}, which the spec marks breaks "
                                   f"({', '.join(sorted(shared))}…) — the documented rule wins: drop or narrow this "
                                   "item; never edit the domain docs to fit the code")
                break


def parse(text: str) -> dict:
    """Sections (name → lines with numbers) and criteria (id, line number, text)."""
    sections: dict[str, list[tuple[int, str]]] = {}
    criteria: list[dict] = []
    current, item = None, None
    for n, line in enumerate(text.splitlines(), 1):
        head = re.match(r"^##\s+(.+?)\s*#*\s*$", line)
        if head:
            name = head.group(1).strip().lower()
            current = next((k for k, names in SECTIONS.items() if name in names), None)
            item = None
            if current:
                sections.setdefault(current, [])
            continue
        if current is None:
            continue
        sections[current].append((n, line))
        if current == "criteria":
            m = AC_START.match(line)
            if m:
                item = {"id": m.group(1), "line": n, "text": m.group(2)}
                criteria.append(item)
            elif item is not None and line.strip():
                item["text"] += "\n" + line.strip()
    return {"sections": sections, "criteria": criteria}


def filled(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Lines with content: without empty ones and without list markers."""
    out = []
    for n, line in lines:
        body = re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip()
        if body:
            out.append((n, body))
    return out


def parse_comments(md: str) -> dict[int, dict]:
    """comments.md (written by `intake.py comments`): number → {author, date, text}."""
    out: dict[int, dict] = {}
    cur = None
    for line in md.splitlines():
        m = COMMENT_HEAD.match(line)
        if m:
            cur = out.setdefault(int(m.group(1)), {"author": m.group(2).strip(), "date": m.group(3), "text": ""})
        elif cur is not None:
            cur["text"] += line.lstrip("\\") + "\n"
    return out


def _norm(text: str) -> str:
    return " ".join(str(text).lower().split())


def check_definition(n: int, line: str, definition: list[dict] | None, add) -> None:
    """SPEC-011 for `[DI Definition, comment #N, …]`: the form, and the finding in definition.json (accepted, its author,
    day and quote as story_findings.py writes them)."""
    tags = list(DEF_TAG.finditer(line))
    if len(tags) != len(DEF_REF.findall(line)):
        add("SPEC-011", n, 'a DI Definition source needs the form [DI Definition, comment #N, <author>, <YYYY-MM-DD>: "<quote>"]')
        return
    if definition is None:
        add("SPEC-011", n, "a DI Definition source, but no definition.json next to spec.md — fetch it (intake.py "
                           "definition <KEY>) or remove the item")
        return
    for m in tags:
        found = [f for f in definition if (f.get("source") or {}).get("ref") == f"#{m.group(1)}"]
        if not found:
            add("SPEC-011", n, f"comment #{m.group(1)} has no finding accepted in DI Definition (definition.json) — it "
                               "was struck or never accepted: remove the item")
            continue
        src = found[0]["source"]
        author = " ".join(str(src.get("author")).replace(",", " ").replace("]", ")").replace("[", "(").split())
        if _norm(author) != _norm(m.group(2)) or src.get("at") != m.group(3):
            add("SPEC-011", n, f"comment #{m.group(1)} is by {author} on {src.get('at')}, not {m.group(2).strip()} on "
                               f"{m.group(3)}")
            continue
        quotes = [" ".join(str(f["source"].get("quote")).replace('"', "'").replace("”", "'").replace("„", "'")
                           .replace("“", "'").replace("]", ")").replace("[", "(").split()) for f in found]
        if not any(_norm(m.group(4)) in _norm(q) for q in quotes):
            add("SPEC-011", n, f"the quote is not the one accepted in DI Definition for comment #{m.group(1)} — copy "
                               "the marker as intake.py definition wrote it")


def check_sources(text: str, comments: dict[int, dict] | None, add, definition: list[dict] | None = None) -> None:
    """SPEC-010: a criterion taken from a comment (only the human adds one); SPEC-011: a comment source in a wrong
    format or — with comments.md — one that does not match the comment (number, author, date, the quote); a DI
    Definition source checked against definition.json (`check_definition`)."""
    section = None
    for n, line in enumerate(text.splitlines(), 1):
        head = re.match(r"^##\s+(.+?)\s*#*\s*$", line)
        if head:
            name = head.group(1).strip().lower()
            section = next((k for k, names in SECTIONS.items() if name in names), None)
            continue
        if not (COMMENT_REF.search(line) or DEF_REF.search(line)):
            continue
        if section == "criteria":
            add("SPEC-010", n, "a criterion taken from an issue comment — the human decides the criteria: put it in "
                               "„Open questions” and ask")
            continue
        if DEF_REF.search(line):
            check_definition(n, line, definition, add)
        if not COMMENT_REF.search(line):
            continue
        tags = list(COMMENT_TAG.finditer(line))
        if len(tags) != len(COMMENT_REF.findall(line)):
            add("SPEC-011", n, 'a comment source needs the form [comment #N, <author>, <YYYY-MM-DD>: "<quote>"]')
            continue
        for m in tags if comments is not None else []:
            c = comments.get(int(m.group(1)))
            if c is None:
                add("SPEC-011", n, f"comment #{m.group(1)} is not in comments.md (dropped as noise or never there)")
            elif _norm(c["author"]) != _norm(m.group(2)) or c["date"] != m.group(3):
                add("SPEC-011", n, f"comment #{m.group(1)} is by {c['author']} on {c['date']}, not {m.group(2).strip()} "
                                   f"on {m.group(3)}")
            elif _norm(m.group(4)) not in _norm(c["text"]):
                add("SPEC-011", n, f"the quote is not in comment #{m.group(1)} — quote its words exactly")


def check_text(text: str, comments: dict[int, dict] | None = None, examples: list[dict] | None = None,
               definition: list[dict] | None = None) -> dict:
    """The spec's errors and warnings. `comments`: comments.md parsed; `definition`: the accepted findings of
    definition.json (story_findings.py), None when the task has none."""
    data = parse(text)
    errors: list[dict] = []

    def add(rule: str, line: int, msg: str) -> None:
        errors.append({"rule": rule, "line": line, "message": msg})

    criteria = data["criteria"]
    if not criteria:
        add("SPEC-001", 1, "no criteria: in the „Acceptance criteria” section add items `- AC-1: Given …, when …, then …`")
    seen: dict[str, int] = {}
    for c in criteria:
        if c["id"] in seen:
            add("SPEC-003", c["line"], f"{c['id']} repeated (first on line {seen[c['id']]}) — use the next number")
        seen.setdefault(c["id"], c["line"])
        if PLACEHOLDER.search(c["text"]):
            add("SPEC-007", c["line"], f"{c['id']}: template not filled in (`<…>`) — write the state, the action and the result")
            continue
        missing = [name for name, rx in (("Given", GIVEN), ("When", WHEN), ("Then", THEN)) if not rx.search(c["text"])]
        if missing:
            add("SPEC-002", c["line"], f"{c['id']}: missing part {', '.join(missing)}")
        when, then = WHEN.search(c["text"]), THEN.search(c["text"])
        action = c["text"][when.end():then.start()] if when and then and then.start() > when.end() else ""
        if len(WHEN.findall(c["text"])) > 1:
            add("SPEC-004", c["line"], f"{c['id']}: more than one „when” — one action per criterion, describe the second one in a separate AC")
        elif NEXT_ACTION.search(action):
            add("SPEC-004", c["line"], f"{c['id']}: second action in the When part („{NEXT_ACTION.search(action).group(0)}”) — "
                                       "one action per criterion, describe the second one in a separate AC")
        outcome = c["text"][then.end():] if then else ""
        weak = [m.group(0) for m in WEAK.finditer(outcome)]
        if weak and not CONCRETE.search(outcome):
            add("SPEC-008", c["line"], f"{c['id']}: a test cannot check the result „{' '.join(weak)}” — write what "
                                       "exactly is visible (value, message, state)")
    for name in ("unchanged", "out"):
        if name not in data["sections"]:
            add("SPEC-005", 1, f"no „{LABEL[name]}” section — add items or „none, because …”")
            continue
        body = filled(data["sections"][name])
        start = data["sections"][name][0][0] if data["sections"][name] else 1
        if not body:
            add("SPEC-005", start, f"section „{LABEL[name]}” is empty — add items or „none, because …”")
        for n, line in body:
            if PLACEHOLDER.search(line):
                add("SPEC-007", n, f"section „{LABEL[name]}”: template not filled in (`<…>`)")
            elif NONE_ONLY.match(line) and len(body) == 1:
                add("SPEC-005", n, f"section „{LABEL[name]}”: only „{line}” — add the reason („none, because …”)")
    for n, line in filled(data["sections"].get("questions", [])):
        if not PLACEHOLDER.search(line) and BLOCKING.search(line):
            add("SPEC-006", n, "open question blocks the start — a human must answer: " + line[:120])
    check_sources(text, comments, add, definition)
    data["criteria_ids"] = [c["id"] for c in criteria]
    check_examples(data, examples, add)
    for c in criteria:
        for m in REPLACES_ANY.finditer(c["text"]):
            if not REPLACES_OK.fullmatch(m.group(0)):
                add("SPEC-012", c["line"], f"{c['id']}: write the replaced requirement as [replaces <KEY> AC-n]")
    for n, line in filled(data["sections"].get("removed", [])):
        if not REMOVED_OK.match(line):
            add("SPEC-012", n, "a „Removed” item is `<KEY> AC-n: <reason>` — the requirement of the module spec and why it goes")
    errors.sort(key=lambda e: (e["line"], e["rule"]))
    warnings: list[dict] = []
    outcomes = [c["text"][THEN.search(c["text"]).end():] for c in criteria if THEN.search(c["text"])]
    if criteria and not errors and not any(NEGATIVE.search(o) for o in outcomes):
        line = data["sections"]["criteria"][0][0] if data["sections"].get("criteria") else 1
        warnings.append({"rule": "SPEC-009", "line": line,
                         "message": "no criterion describes forbidden behaviour (refusal, error, „not …”) — "
                                    "add a negative criterion or confirm that the story has none"})
    return {"ok": not errors, "criteria": [c["id"] for c in criteria], "errors": errors, "warnings": warnings}


def spec_path(root: Path, key: str) -> Path:
    return root / CHANGES / key / "spec.md"


# the template's own placeholder lines, exactly as `tf spec new` writes them
TEMPLATE_LINES = {ln.strip() for ln in TEMPLATE.splitlines() if ln.strip().startswith("- ") and PLACEHOLDER.search(ln)}


def drop_template_leftovers(text: str) -> tuple[str, int]:
    """An untouched template line next to real content in its section is the template's hint, not the author's text
    (tf stress r13: 6 runs failed SPEC-007 on it and spent a turn): it is removed. The open-questions hint is removed
    always — "or remove this line". A section with only the template line keeps it, and SPEC-007 asks to fill it."""
    lines = text.split("\n")
    sections, current = {}, None
    for i, line in enumerate(lines):
        head = re.match(r"^##\s+(.+?)\s*#*\s*$", line)
        if head:
            name = head.group(1).strip().lower()
            current = next((k for k, names in SECTIONS.items() if name in names), None)
            continue
        if current:
            sections.setdefault(current, []).append(i)
    drop = set()

    def own_lines(idx):
        return [i for i in idx if lines[i].strip() and lines[i].strip() not in TEMPLATE_LINES
                and not lines[i].strip().startswith("(")]
    started = any(own_lines(idx) for idx in sections.values())   # a bare template stays as `tf spec new` wrote it
    for name, idx in sections.items():
        tmpl = [i for i in idx if lines[i].strip() in TEMPLATE_LINES]
        own = own_lines(idx)
        if tmpl and (own or (name == "questions" and started)):
            drop.update(tmpl)
            # the hint under the template's negative criterion goes with it
            drop.update(i + 1 for i in tmpl if i + 1 < len(lines) and lines[i + 1].strip().startswith("(negative criterion"))
    if not drop:
        return text, 0
    return "\n".join(ln for i, ln in enumerate(lines) if i not in drop), len([i for i in drop if lines[i].strip().startswith("- ")])


def check_task(root: Path, key: str) -> dict | None:
    """Result of checking a task's spec.md; None when there is no file (a task without a specification). Untouched
    template lines beside real content are removed from the file first (`dropped` in the result)."""
    path = spec_path(root, key)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    clean, dropped = drop_template_leftovers(text)
    if dropped:
        path.write_bytes(clean.encode("utf-8"))
    notes = path.with_name("comments.md")
    comments = parse_comments(notes.read_text(encoding="utf-8", errors="replace")) if notes.is_file() else None
    definition = story_findings.read_definition(path.parent)[0] if story_findings else None
    result = check_text(clean, comments, domain_examples(root), definition)
    result["dropped"] = dropped
    return result


def cmd_check(root: Path, key: str, as_json: bool) -> int:
    result = check_task(root, key)
    rel = CHANGES / key / "spec.md"
    if result is None:
        print(f"✗ {rel} does not exist — create the template: tf spec new {key}")
        return 2
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0 if result["ok"] else 1
    if result.get("dropped"):
        print(f"ℹ {rel}: removed {result['dropped']} untouched template line(s) beside your own content")
    if result["ok"]:
        print(f"✓ {rel}: {len(result['criteria'])} criteria ({', '.join(result['criteria'])}), ready for the plan")
        for w in result.get("warnings", []):
            print(f"  ⚠ {rel}:{w['line']}  {w['rule']}  {w['message']}")
        return 0
    print(f"✗ {rel}: {len(result['errors'])} to fix")
    for e in result["errors"]:
        print(f"  {rel}:{e['line']}  {e['rule']}  {e['message']}")
    return 1


def cmd_new(root: Path, key: str) -> int:
    folder = root / CHANGES / key
    try:
        task = json.loads((folder / "task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"✗ task {key} does not exist — create it: tf task start {key} --title \"…\"")
        return 1
    path = folder / "spec.md"
    if path.exists():
        print(f"✗ {CHANGES / key / 'spec.md'} already exists — not overwriting; check: tf spec check {key}")
        return 1
    text = TEMPLATE.format(title=task.get("title") or key, key=key) + examples_section(domain_examples(root))
    found = story_findings.read_definition(folder)[0] if story_findings else None
    if found:   # what a person accepted in DI Definition from the issue's comments (intake.py definition)
        text = story_findings.merge_into_spec(text, found)[0]
    path.write_bytes(text.encode("utf-8"))
    print(f"✓ {CHANGES / key / 'spec.md'} — fill in the criteria, then: tf spec check {key}"
          + (f" ({len(found)} finding(s) accepted in DI Definition already in it)" if found else ""))
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="tf spec", description="Task spec: template and check.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("key")
    c = sub.add_parser("check")
    c.add_argument("key")
    c.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv[1:])
    except SystemExit as e:
        return 2 if e.code else 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    if not KEY.fullmatch(a.key):
        print(f"✗ key „{a.key}” does not match the pattern (e.g. PROJ-123, CHG-12, T-20261113-limit)")
        return 2
    return cmd_new(root, a.key) if a.cmd == "new" else cmd_check(root, a.key, a.json)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

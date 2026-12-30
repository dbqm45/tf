#!/usr/bin/env python3
"""
The checkpoint brief and the process fingerprint (skill tf). A library for `run_state.py brief|revise`,
`run_report.py start` and `intake.py resolve`, standard library only.

The brief is composed by the script from the task's files, not written by the model: what the run did, what comes
next, what to read, the open risks, what the run fixed and what it decided (and who decided), with the question for
the human and the recommended answer. The same input gives the same text (no clock, no network).

The fingerprint is the factory version and a hash of the files that define the /tf-task process (the tf-task skill and
the tf scripts). `start` stores it in run.json; a resume and the brief compare it with the installed factory and warn
when an update changed the process under a run in progress. A warning, not a refusal: the run goes on under the
current rules, and the human knows it.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
# the files that define the process of a run: a change in any of them is a change of the rules under the run
PROCESS_FILES = (HERE.parent.parent / "tf-task" / "SKILL.md", HERE / "run_state.py", HERE / "run_report.py",
                 HERE / "checkpoint.py", HERE / "intake.py")
MAX_REVISIONS = 3          # revisions at the plan gate per run; then a STOP (the task is unclear or too big), not a 4th round
MAX_ITEMS = 8              # items per section of the brief; the rest is counted ("… and 3 more")
ITEM_CHARS = 220
REVISE_TARGETS = ("spec", "plan")


# ---- fingerprint -----------------------------------------------------------------------------------------------------

def factory_version(start: Path = HERE) -> str | None:
    """The installed factory's version (.tf/factory/VERSION in the project, core/factory/VERSION in the factory repo)."""
    for base in (start, *start.parents):
        for f in (base / ".tf" / "factory" / "VERSION", base / "core" / "factory" / "VERSION"):
            if f.is_file():
                try:
                    return f.read_text(encoding="utf-8").strip() or None
                except OSError:
                    return None
    return None


def process_hash(files=PROCESS_FILES) -> str:
    h = hashlib.sha256()
    for f in files:
        h.update(f.name.encode("utf-8") + b"\0")
        try:
            h.update(f.read_bytes().replace(b"\r\n", b"\n"))
        except OSError:
            h.update(b"<missing>")
    return h.hexdigest()[:12]


def fingerprint() -> dict:
    return {"version": factory_version(), "process": process_hash()}


def drift(recorded, current: dict | None = None) -> str | None:
    """One sentence when the process changed since the run started; None when it did not or nothing was recorded."""
    if not isinstance(recorded, dict) or not recorded.get("process"):
        return None
    current = current or fingerprint()
    if recorded.get("process") == current.get("process"):
        return None
    was, now = recorded.get("version") or "?", current.get("version") or "?"
    return (f"the factory changed since this run started ({was} → {now}" + ("" if was != now else ", the same version")
            + "): the run goes on under the installed rules — tell the human in one sentence")


# ---- reading the task's files ----------------------------------------------------------------------------------------

def one_line(text, limit: int = ITEM_CHARS) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def definition_items(spec_md: str) -> list[str]:
    """The spec's items a person accepted in DI Definition from the issue's comments (`[DI Definition, comment #N, …]`,
    intake.py definition, AN12), one line each."""
    return [one_line(re.sub(r"^\s*[-*]\s+", "", ln), 240) for ln in spec_md.splitlines()
            if "[DI Definition, comment #" in ln and re.match(r"^\s*[-*]\s+", ln)]


def section(md: str, title: str) -> list[str]:
    """The bullets of a `## <title>` section (empty placeholders like `- …` or `- none` dropped)."""
    out, inside = [], False
    for line in md.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower() == title.lower()
            continue
        m = re.match(r"^\s*[-*]\s+(.*\S)", line) if inside else None
        if m and m.group(1).strip(" .…").lower() not in ("", "none", "brak", "-"):
            out.append(one_line(m.group(1)))
    return out


def parked_items(md: str) -> list[str]:
    """The items of parked.md (the template's header and format line are not items)."""
    return [one_line(m.group(1)) for m in (re.match(r"^- (.*\S)", ln) for ln in md.splitlines())
            if m and not m.group(1).startswith("<")]


def marked(md: str, marker: str) -> list[str]:
    """Lines carrying a marker such as [assumption] (the spec and the plan label claims that way)."""
    return [one_line(re.sub(r"^\s*[-*]\s+", "", ln)) for ln in md.splitlines() if marker in ln.lower()]


def slice_rows(plan_md: str) -> list[tuple[str, bool, str]]:
    rows = []
    for ln in plan_md.splitlines():
        m = re.match(r"^\s*- \[([ xX])\]\s+(S\d+)\s*[—-]\s*(.+)$", ln)
        if m:
            rows.append((m.group(2), m.group(1) != " ", one_line(m.group(3).split(" · ")[0], 80)))
    return rows


def events(text: str) -> list[dict]:
    import json
    out = []
    for ln in text.splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def who(by) -> str:
    """`human:ala` → the human (ala); `process:…` → the run; empty → the run."""
    by = str(by or "")
    return f"the human ({by.split(':', 1)[1]})" if by.startswith("human:") and ":" in by else "the run"


# ---- the brief -------------------------------------------------------------------------------------------------------

def gate_of(meta: dict) -> str:
    stage, needs = meta.get("stage"), meta.get("needs")
    if stage == "needs" and needs == "stop":
        return "stop"
    if (stage == "needs" and needs == "plan") or stage == "plan":
        return "plan"
    if stage in ("pr", "done"):
        return "pr"
    return "progress"


def capped(items: list[str]) -> list[str]:
    seen, out = set(), []
    for i in items:
        if i and i not in seen:
            seen.add(i)
            out.append(i)
    return out[:MAX_ITEMS] + ([f"… and {len(out) - MAX_ITEMS} more"] if len(out) > MAX_ITEMS else [])


def compose(*, run_dir: str, meta: dict, task: dict, spec_md: str, plan_md: str, parked_md: str, events_list: list[dict],
            review: list[str], slice_states: dict | None = None, full_suite: dict | None = None,
            drift_line: str | None = None) -> list[str]:
    """The checkpoint brief as lines. Pure: everything it shows comes from the arguments."""
    gate, key = gate_of(meta), meta.get("key") or Path(run_dir).name
    rows = slice_rows(plan_md)
    acs = sorted(set(re.findall(r"\bAC-\d+\b", spec_md)), key=lambda a: int(a[3:]))
    revisions = [r for r in meta.get("revisions") or [] if isinstance(r, dict)]
    slice_states = slice_states or {}
    weight = task.get("weight") or (task.get("approach") or {}).get("weight") or "?"
    done_n = sum(1 for _, ok, _ in rows if ok)

    # Done: one line, what the run has to show at this gate
    if gate == "plan":
        done = (f"specified {len(acs)} criteria ({', '.join(acs[:6])}{'…' if len(acs) > 6 else ''}) and planned "
                f"{len(rows)} slice(s) at weight {weight}") if acs else f"planned {len(rows)} slice(s) at weight {weight}"
    elif gate == "pr":
        done = f"{done_n}/{len(rows)} slice(s) done with commits; the PR description is ready"
    elif gate == "stop":
        done = f"{done_n}/{len(rows)} slice(s) done; the run stopped ({meta.get('stop_code') or 'stop'})"
    else:
        done = f"{done_n}/{len(rows)} slice(s) done"
    nxt = {"plan": "the slice loop from the first slice (after `approve`)",
           "pr": "the push and one PR (asked first); the run never merges",
           "stop": "the human's decision: " + one_line(meta.get("stop_text") or "see the STOP block"),
           "progress": "the next slice of plan.md"}[gate]

    # Open risks: postponed matters, open questions, assumptions, red evidence, a red suite, a changed process
    risks = [f"parked: {p}" for p in parked_items(parked_md)]
    risks += [f"open question: {q}" for q in section(spec_md, "Open questions")]
    risks += [f"assumption: {a}" for a in marked(spec_md + "\n" + plan_md, "[assumption]")]
    if gate in ("pr", "progress"):
        risks += [f"{k} has no green evidence ({s})" for k, s in sorted(slice_states.items())
                  if s in ("fail", "stale", "red", "blocked") and any(k == r[0] for r in rows)]
    suite_red = isinstance(full_suite, dict) and full_suite.get("exit_code") not in (0, None)
    if suite_red:
        risks.append(f"the whole suite before the PR is red (exit {full_suite.get('exit_code')}): "
                     f"`{one_line(full_suite.get('command'), 80)}`")
    if drift_line:
        risks.append(drift_line)

    # Fixed by the run: important review findings (each one reverted and redone) and the revisions applied
    fixed = [f"{f.get('id', '?')}" + (f" ({f['slice']})" if f.get("slice") else "") + f": {one_line(f.get('text'))}"
             + (f" → control: {one_line(f['control'], 80)}" if f.get("control") else "")
             for f in task.get("findings") or [] if isinstance(f, dict)]

    # Decided by the run: the approach, the weight, the flag, the human's answers, the revisions asked for
    decided = []
    ap = task.get("approach") if isinstance(task.get("approach"), dict) else None
    if ap and ap.get("weight"):
        decided.append(f"weight {ap['weight']}: {one_line(ap.get('rationale'), 160)} — {who(ap.get('by'))}")
    for w in task.get("weight_log") or []:
        if isinstance(w, dict) and str(w.get("by", "")).startswith("human:") and w.get("to"):
            decided.append(f"weight {w.get('from', '?')} → {w['to']} — {who(w.get('by'))}")
    flag = task.get("flag") if isinstance(task.get("flag"), dict) else None
    if flag and flag.get("key"):
        decided.append(f"feature flag {flag['key']} — the run")
    elif flag and flag.get("none"):
        decided.append(f"no feature flag: {one_line(flag['none'], 120)} — the run")
    pending_q = None
    for e in events_list:
        if e.get("type") == "question":
            pending_q = e.get("text")
        elif e.get("type") == "answer" and pending_q is not None:
            decided.append(f"{one_line(pending_q, 100)} → {one_line(e.get('text'), 100)} — {who(e.get('by'))}")
            pending_q = None
    for i, r in enumerate(revisions, 1):
        decided.append(f"revision {i} ({r.get('target')}): {one_line(r.get('note'), 160)} — {who(r.get('by'))}")

    lines = [f"Checkpoint — {key} · {gate}", f"Done: {one_line(done)}", f"Next: {nxt}"]
    if review:
        lines.append("Review: " + " · ".join(review))
    # Taken from the issue's comments (intake.py comments): the human keeps them by approving, or strikes them in a revision
    sourced = [one_line(re.sub(r"^\s*[-*]\s+", "", ln), 240) for ln in spec_md.splitlines()
               if "[comment #" in ln and re.match(r"^\s*[-*]\s+", ln)] if gate == "plan" else []
    # Accepted by a person in DI Definition (AN12): the source is a human's decision there, not the run's reading
    accepted = definition_items(spec_md) if gate == "plan" else []
    for title, items in (("Open risks", risks), ("Fixed by the run", fixed), ("Decided by the run", decided),
                         ("Accepted in DI Definition from the issue's comments (keep, or strike there and in a spec "
                          "revision)", accepted),
                         ("From the issue's comments (keep, or strike in a spec revision)", sourced)):
        shown = capped(items)
        if shown:
            lines.append(f"{title}: {len(set(i for i in items if i))}")
            lines += [f"- {i}" for i in shown]

    # The question and the recommendation, by the gate
    left = MAX_REVISIONS - len(revisions)
    if gate == "plan":
        lines.append("Question: approve the plan? — AskUserQuestion with these options, in this order:")
        lines.append("  1. Continue to the slice loop (Recommended) → run_state.py approve " + run_dir)
        if left > 0:
            note = '--note "<the human\'s note>" --by human:<id>'
            lines.append(f"  2. Revise the plan → run_state.py revise {run_dir} plan {note}")
            lines.append(f"  3. Revise the specification → run_state.py revise {run_dir} spec {note}")
            lines.append("  4. Stop here")
            hints = capped([p for p in parked_items(parked_md)] + section(spec_md, "Open questions"))
            if hints:
                lines.append("Suggested notes for a revision (the human picks or writes their own):")
                lines += [f"- {h}" for h in hints[:4]]
            lines.append(f"Revisions left: {left} of {MAX_REVISIONS}")
        else:
            lines.append(f"  2. Stop here — the {MAX_REVISIONS} revisions are used: an unclear or too big task "
                         "(STOP with the code split or question)")
    elif gate == "pr":
        if suite_red:
            lines.append("Recommended: none — the whole suite is red; the human judges whether it was red on the base")
        else:
            lines.append("Recommended: push and open the PR (git-questions: the human's consent)")
    elif gate == "stop":
        lines.append("Recommended: stop — the run waits for the decision in the STOP block")
    return lines


def revision_notes(meta: dict, target: str | None = None) -> list[str]:
    return [one_line(r.get("note"), 400) for r in meta.get("revisions") or []
            if isinstance(r, dict) and (target is None or r.get("target") == target)]


# ---- standard candidates: a convention seen in several tasks ---------------------------------------------------------
# A run never edits the project's standards. A convention the code follows and no standard names is recorded as a
# candidate in the task's directory (`conventions.jsonl`, committed with the task files, so it reaches other branches
# through merges). It is proposed to the human only once seen in CANDIDATE_TASKS different tasks within CANDIDATE_DAYS.
CANDIDATE_TASKS = 2
CANDIDATE_DAYS = 180
CONVENTIONS = "conventions.jsonl"


def rule_id(text: str) -> str:
    """The same rule written a little differently is one candidate: lower case, letters and digits only."""
    return " ".join(re.findall(r"[0-9a-ząćęłńóśźż]+", str(text or "").lower()))[:160]


def candidates(changes_dir: Path, today: str) -> list[dict]:
    """Candidates across the tasks in docs/project/changes/*/conventions.jsonl: [{rule, tasks, evidence, ready}],
    the most seen first. `today` (YYYY-MM-DD) is passed in, so the result does not depend on the clock."""
    from datetime import date, timedelta
    try:
        cutoff = (date.fromisoformat(today) - timedelta(days=CANDIDATE_DAYS)).isoformat()
    except ValueError:
        cutoff = ""
    found: dict[str, dict] = {}
    for f in sorted(changes_dir.glob(f"*/{CONVENTIONS}")):
        for e in events(read(f)):
            rid = rule_id(e.get("text"))
            if not rid or str(e.get("at", ""))[:10] < cutoff:
                continue
            c = found.setdefault(rid, {"rule": one_line(e.get("text"), 300), "tasks": [], "evidence": []})
            if f.parent.name not in c["tasks"]:
                c["tasks"].append(f.parent.name)
            if e.get("evidence") and len(c["evidence"]) < 4:
                c["evidence"].append(one_line(e["evidence"], 120))
    out = sorted(found.values(), key=lambda c: (-len(c["tasks"]), c["rule"]))
    for c in out:
        c["ready"] = len(c["tasks"]) >= CANDIDATE_TASKS
    return out

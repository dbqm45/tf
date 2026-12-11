#!/usr/bin/env python3
"""
One current specification per module, composed from the tasks (plan point 8, a pilot).

  python3 .tf/factory/module_spec.py compose <KEY> [--base <branch>]   # run_state.py close calls it after a green trace
  python3 .tf/factory/module_spec.py hint <KEY>                         # run_state.py plan: the module specs the plan touches
  python3 .tf/factory/module_spec.py check                              # every requirement's test still exists
  python3 .tf/factory/module_spec.py drift                              # main-line commits that changed a module without a task
  python3 .tf/factory/module_spec.py status                             # both as warnings (tf status shows them)

Only the modules mapped in the configuration take part (`.tf/config/config.yaml`):
  specs:
    modules:
      billing: [src/billing/]
A module's file `docs/project/specs/<name>.md` is an index, not prose: one row per requirement — `<KEY> AC-n`, the
criterion in one sentence, the test that holds it (from the task's trace: `file::name`, or the file) and the task with the
date; below it `## History`. A criterion belongs to every module whose path prefix holds a file of a slice that lists it
(`criteria: … · files: …` in plan.md). Composing a task:
  ADDED     a new criterion becomes a row (a criterion without a test in the trace does not enter — it is reported);
  MODIFIED  a criterion with `[replaces <KEY> AC-m]` takes that row's place; History keeps "previously: …";
  REMOVED   `## Removed` in spec.md (`- <KEY> AC-m: <reason>`) deletes the row; History keeps the reason.
Composing the same task again gives the same file. No spec.md, no mapped module or no `specs.modules` → nothing.
`drift`: commits on the main line since the module's file appeared that change the module's paths, carry no task files
(`docs/project/changes/`) and are not a release — a change the module spec does not know about (a manual hotfix).

Exit code: 0 — done or nothing to do; 1 — `check` or `drift` found something; 2 — invocation error.
Standard library only (and spec_check.py, trace_check.py, packs.py from this directory).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")
sys.dont_write_bytecode = True

CHANGES = Path("docs") / "project" / "changes"
SPECS = Path("docs") / "project" / "specs"
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
REQ = r"[A-Z][A-Z0-9]*-[A-Za-z0-9][A-Za-z0-9-]* AC-\d+"
ROW = re.compile(rf"^\| ({REQ}) \| (.*) \| (.*) \| (.*) \|\s*$")
REPLACES = re.compile(r"\[replaces ([A-Z][A-Z0-9]*-[A-Za-z0-9][A-Za-z0-9-]*) (AC-\d+)\]")
REMOVED = re.compile(rf"^({REQ}):\s*(\S.*)$")
SLICE = re.compile(r"^\s*- \[[ xX]\]\s+(S\d+)\s*[—-]\s*(.+)$")
TAGS = re.compile(r"\s*\[(?:replaces|comment #)[^\]]*\]")
RELEASE = re.compile(r"^chore\(release\)")
TEST_NAME = (re.compile(r"\bdef (test\w*)"), re.compile(r"\bfunc (Test\w+)"),
             re.compile(r"\b(?:it|test|describe)\(\s*[\"'`]([^\"'`]{1,120})[\"'`]"),
             re.compile(r"\b(?:void|fun)\s+(\w+)\s*\("))
HEADER = """# Module spec: {name}

Composed by `run_state.py close` from the criteria of the tasks that changed this module (`specs.modules` in
.tf/config/config.yaml). An index, not prose: one sentence per requirement and the test that holds it —
the tests are the specification. Only changes made through /tf-task are here; `tf status` warns about commits that
change the module without a task. Check: `python3 .tf/factory/module_spec.py check`.

| Requirement | Criterion | Test | Task |
|---|---|---|---|
"""


def sibling(name: str):
    spec = importlib.util.spec_from_file_location(f"tf_{name}_ms", Path(__file__).resolve().with_name(f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def modules(root: Path) -> dict[str, list[str]]:
    """`specs.modules` after the engine default and the project override; {} when nothing is configured."""
    try:
        packs = sibling("packs")
        cfg = packs.load_yaml(Path(__file__).resolve().with_name("config.yaml"))
        own = root / ".tf" / "config" / "config.yaml"
        if own.is_file():
            cfg = packs.deep_merge(cfg, packs.load_yaml(own))
    except Exception:  # noqa: BLE001 — no configuration means the pilot is off
        return {}
    raw = ((cfg.get("specs") or {}) if isinstance(cfg.get("specs"), dict) else {}).get("modules") or {}
    out = {}
    for name, paths in (raw.items() if isinstance(raw, dict) else []):
        paths = [paths] if isinstance(paths, str) else paths
        if NAME.fullmatch(str(name)) and isinstance(paths, list):
            clean = [str(p).strip().lstrip("./") for p in paths if str(p).strip()]
            if clean:
                out[str(name)] = clean
    return out


def module_of(rel: str, mods: dict[str, list[str]]) -> list[str]:
    rel = rel.strip().lstrip("./")
    return [name for name, prefixes in mods.items() if any(rel == p.rstrip("/") or rel.startswith(p.rstrip("/") + "/")
                                                           for p in prefixes)]


def ac_modules(plan_md: str, mods: dict[str, list[str]]) -> dict[str, list[str]]:
    """Criterion → the modules of the files of the slices that list it."""
    out: dict[str, list[str]] = {}
    for line in plan_md.splitlines():
        m = SLICE.match(line)
        if not m:
            continue
        parts = {p.split(":", 1)[0].strip().lower(): p.split(":", 1)[1] for p in m.group(2).split(" · ") if ":" in p}
        acs = re.findall(r"\bAC-\d+\b", parts.get("criteria", ""))
        files = [f.strip(" `") for f in parts.get("files", "").split(",") if f.strip(" `")]
        found = [mod for f in files for mod in module_of(f, mods)]
        for ac in acs:
            for mod in found:
                if mod not in out.setdefault(ac, []):
                    out[ac].append(mod)
    return out


def test_ref(root: Path, hit: str) -> str:
    """`file::name` for a trace hit `file:line` (the nearest test definition at or above the line), else the file."""
    rel, _, line = hit.rpartition(":")
    if not rel or not line.isdigit():
        return hit
    try:
        lines = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return rel
    for i in range(min(int(line), len(lines)) - 1, max(int(line) - 40, 0) - 1, -1):
        for rx in TEST_NAME:
            m = rx.search(lines[i])
            if m:
                return f"{rel}::{m.group(1)}"
    return rel


def read_module(path: Path) -> tuple[list[list[str]], list[str]]:
    """Rows [[id, criterion, test, task]] and the History lines."""
    rows, history, in_history = [], [], False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return rows, history
    for line in text.splitlines():
        if line.startswith("## "):
            in_history = line[3:].strip().lower() == "history"
            continue
        m = ROW.match(line)
        if m and not in_history:
            rows.append([m.group(1), m.group(2), m.group(3).strip("`"), m.group(4)])
        elif in_history and line.startswith("- "):
            history.append(line[2:].strip())
    return rows, history


def write_module(path: Path, name: str, rows: list[list[str]], history: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = HEADER.format(name=name) + "".join(f"| {r[0]} | {r[1]} | `{r[2]}` | {r[3]} |\n" for r in rows)
    if history:
        body += "\n## History\n\n" + "".join(f"- {h}\n" for h in history)
    path.write_text(body, encoding="utf-8")


def one_sentence(text: str) -> str:
    s = " ".join(TAGS.sub("", text).split()).replace("|", "/")
    return s if len(s) <= 200 else s[:199].rstrip() + "…"


def compose(root: Path, key: str, trace_rows: list[dict], mods: dict[str, list[str]], today: str | None = None) -> dict:
    """Composes the task into its modules' files; the result per module: added, replaced, removed, skipped."""
    spec_file = root / CHANGES / key / "spec.md"
    if not mods or not spec_file.is_file():
        return {}
    today = today or date.today().isoformat()
    sc = sibling("spec_check")
    text = spec_file.read_text(encoding="utf-8", errors="replace")
    criteria = sc.parse(text)["criteria"]
    removed = [REMOVED.match(body) for _, body in sc.filled(sc.parse(text)["sections"].get("removed", []))]
    try:
        plan = (root / CHANGES / key / "plan.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        plan = ""
    where = ac_modules(plan, mods)
    tests = {r.get("criterion"): (r.get("tests") or []) for r in trace_rows if isinstance(r, dict)}
    files = {name: read_module(root / SPECS / f"{name}.md") for name in mods}
    touched: dict[str, dict] = {}

    def result(name: str) -> dict:
        return touched.setdefault(name, {"added": [], "replaced": [], "removed": [], "skipped": []})

    def note(name: str, line: str) -> None:
        if line not in files[name][1]:
            files[name][1].append(line)

    for c in criteria:
        rid = f"{key} {c['id']}"
        for name in where.get(c["id"], []):
            rows, _ = files[name]
            if not tests.get(c["id"]):
                result(name)["skipped"].append(f"{rid}: no test in the trace — not in the module spec")
                rows[:] = [r for r in rows if r[0] != rid]
                continue
            row = [rid, one_sentence(c["text"]), test_ref(root, tests[c["id"]][0]), f"{key} · {today}"]
            rep = REPLACES.search(c["text"])
            if rep:
                old = f"{rep.group(1)} {rep.group(2)}"
                prev = next((r for r in rows if r[0] == old), None)
                if prev:
                    rows.remove(prev)
                    note(name, f"{today} {rid} replaces {old} (previously: {prev[1]})")
                    result(name)["replaced"].append(old)
            at = next((i for i, r in enumerate(rows) if r[0] == rid), None)
            if at is None:
                rows.append(row)
                result(name)["added"].append(rid)
            else:
                old_row, rows[at] = rows[at], [rid, row[1], row[2], rows[at][3]]   # the first date stays
                if old_row != rows[at]:
                    result(name)["added"].append(rid)
                else:
                    result(name)
    for m in removed:
        if not m:
            continue
        old, why = m.group(1), m.group(2).strip()
        for name, (rows, _) in files.items():
            hit = next((r for r in rows if r[0] == old), None)
            if hit:
                rows.remove(hit)
                note(name, f"{today} {key} removed {old}: {why}")
                result(name)["removed"].append(old)
    for name in touched:
        write_module(root / SPECS / f"{name}.md", name, *files[name])
    return touched


def hint(root: Path, key: str, mods: dict[str, list[str]]) -> list[str]:
    """At the plan: the module specs of the modules the plan's files touch, and a note when „Unchanged" in spec.md names
    none of their requirements (what this task must keep is listed there, by id)."""
    if not mods:
        return []
    try:
        plan = (root / CHANGES / key / "plan.md").read_text(encoding="utf-8", errors="replace")
        spec = (root / CHANGES / key / "spec.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    touched = sorted({m for found in ac_modules(plan, mods).values() for m in found})
    for line in plan.splitlines():                      # also slices without criteria
        m = SLICE.match(line)
        part = next((p.split(":", 1)[1] for p in (m.group(2).split(" · ") if m else []) if p.strip().startswith("files:")), "")
        touched += [mod for f in part.split(",") for mod in module_of(f.strip(" `"), mods) if f.strip(" `")]
    sc = sibling("spec_check")
    unchanged = " ".join(body for _, body in sc.filled(sc.parse(spec)["sections"].get("unchanged", [])))
    out = []
    for name in sorted(set(touched)):
        rows = read_module(root / SPECS / f"{name}.md")[0]
        if not rows:
            continue
        rel = (SPECS / f"{name}.md").as_posix()
        named = [r[0] for r in rows if r[0] in unchanged]
        out.append(f"Module spec {name}: {len(rows)} requirement(s) in {rel}"
                   + (f"; Unchanged names {len(named)}." if named else
                      " — Unchanged names none of them: list the ones this task must keep (`<KEY> AC-n: …`); one it "
                      "changes → `[replaces <KEY> AC-n]` in the criterion; one it drops → `## Removed`."))
    return out


def check(root: Path, mods: dict[str, list[str]]) -> list[str]:
    """Requirements whose test no longer exists (the file, or the named test in it)."""
    out = []
    for name in mods:
        for rid, _crit, test, _task in read_module(root / SPECS / f"{name}.md")[0]:
            rel, _, tname = test.partition("::")
            try:
                body = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                out.append(f"{name}: {rid} — the test file {rel} is gone")
                continue
            if tname and tname not in body:
                out.append(f"{name}: {rid} — the test {test} is not in {rel} (renamed or removed?)")
    return out


def _git(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def drift(root: Path, mods: dict[str, list[str]]) -> dict[str, list[dict]]:
    """Per module: main-line commits since its file appeared that change its paths without task files."""
    out = {}
    for name, prefixes in mods.items():
        rel = (SPECS / f"{name}.md").as_posix()
        born = _git(root, "log", "--diff-filter=A", "--format=%H", "--", rel).split()
        if not born:
            continue
        found = []
        log = _git(root, "log", "--first-parent", "--format=%H%x1f%s", f"{born[-1]}..HEAD", "--", *prefixes)
        for line in log.splitlines():
            sha, _, subject = line.partition("\x1f")
            if RELEASE.match(subject):
                continue
            names = _git(root, "diff-tree", "--no-commit-id", "-r", "--name-only", "-m", "--first-parent", sha).split("\n")
            if any(n.startswith(CHANGES.as_posix() + "/") for n in names):
                continue
            found.append({"sha": sha[:10], "subject": subject})
        if found:
            out[name] = found
    return out


def status_lines(root: Path, mods: dict[str, list[str]] | None = None) -> list[str]:
    mods = modules(root) if mods is None else mods
    if not mods:
        return []
    lines = []
    for name, commits in drift(root, mods).items():
        lines.append(f"⚠ module {name}: {len(commits)} commit(s) changed it without a task — its spec "
                     f"({(SPECS / (name + '.md')).as_posix()}) may be out of date:")
        lines += [f"    {name}: {c['sha']} {c['subject'][:90]}" for c in commits[:3]]
    probs = check(root, mods)
    if probs:
        lines.append(f"⚠ module specs: {len(probs)} requirement(s) without their test:")
        lines += [f"    {p}" for p in probs[:3]]
    return lines


def main(argv: list[str]) -> int:
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    cmd, args = (argv[1] if len(argv) > 1 else ""), argv[2:]
    mods = modules(root)
    if cmd == "compose" and args and not args[0].startswith("--"):
        key = args[0]
        base = args[args.index("--base") + 1] if "--base" in args and args.index("--base") + 1 < len(args) else None
        if not mods:
            print("• module specs: off (no `specs.modules` in .tf/config/config.yaml)")
            return 0
        tr = sibling("trace_check").trace(root, key, base)
        if tr is None:
            print("⚠ module specs: the trace cannot be computed (no git repository or base) — nothing composed")
            return 0
        res = compose(root, key, tr.get("rows") or [], mods)
        if not res:
            print(f"• module specs: {key} changes no mapped module (or has no spec.md)")
        for name, r in res.items():
            print(f"✓ module spec {name} ({(SPECS / (name + '.md')).as_posix()}): +{len(r['added'])} "
                  f"~{len(r['replaced'])} -{len(r['removed'])}")
            for s in r["skipped"]:
                print(f"  ✗ {s}")
        return 0
    if cmd == "hint" and args:
        print("\n".join(hint(root, args[0], mods)))
        return 0
    if cmd in ("check", "drift", "status"):
        if cmd == "check":
            found = check(root, mods)
            print("\n".join(found) if found else "✓ every requirement's test exists")
        elif cmd == "drift":
            found = drift(root, mods)
            print(json.dumps(found, ensure_ascii=False, indent=1) if found else "✓ no module changed without a task")
        else:
            found = status_lines(root, mods)
            print("\n".join(found) if found else "✓ module specs: nothing to report")
        return 1 if found else 0
    print("Usage: module_spec.py compose <KEY> [--base <branch>] | hint <KEY> | check | drift | status")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

#!/usr/bin/env python3
"""
Reviewer regression scenarios (plan point 6, the addition): a human's review fix becomes a case the factory's reviewer
must catch — the diff before the fix as input, a finding about the same problem as the expectation. Measures how much of
what humans catch our reviewer catches (as c-CRAB does for review tools).

  python3 tests/review_evals.py capture --repo <path> --base <ref> --head <ref> --source <link> --id <id>
                                        [--agent scope-reviewer] [--dir skill_evals/reviewers]
  python3 tests/review_evals.py validate [--dir …]
  python3 tests/review_evals.py run [--ids a,b] [--model <m>] [--agent-file <md>] [--budget-usd 3] [--out <md>] [--yes]

capture   the files changed between base and head (what the reviewer saw before the human's fix): `base` = their content
          at base (absent there → not listed), `change` = at head (deleted → null). `slice` and `expect.findings` are
          left as TODO: the human writes the slice's criteria and the finding expected, and `validate` refuses TODO.
Scenario  {"id", "source" (the PR comment or run it comes from), "slice" (value, criteria, files), "base": {path: text},
          "change": {path: text | null}, "expect": {"verdict": "OUT OF SCOPE" | "IN SCOPE", "findings": [[regex, …], …],
          "label": "important"}, "none": [regex, …]}. Every findings group must match a finding line with the label
          (`[important]` by default); `none` must not appear anywhere in the answer.
run       paid (one reviewer session per scenario): asks, or --yes. A temporary git repository with `base` committed and
          `change` in the working tree; the agent's prompt and model from `.claude/agents/_generated/**/<agent>.md` (or
          --agent-file); graded by expressions on the `Verdict:` line and the `[label] file:line — …` lines, no judge.
          The report (.md + .jsonl) gives caught / all.
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the cp1250 code page lacks “✓”, “⚠” — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
DIR = HERE / "skill_evals" / "reviewers"
VERDICTS = ("OUT OF SCOPE", "IN SCOPE")
LABELS = ("important", "minor", "pre-existing")
COST_GUESS = 0.15          # USD per reviewer session — an estimate for the confirmation, not a bill
VERDICT = re.compile(r"^\W*Verdict\W*\s*(OUT OF SCOPE|IN SCOPE)\b", re.I | re.M)
FINDING = re.compile(r"^\s*(?:[-*]\s*)?\[(important|minor|pre-existing)\]\s*(.+)$", re.I | re.M)
TOOLS = ["Read", "Grep", "Glob", "Bash(git diff:*)", "Bash(git show:*)", "Bash(git log:*)", "Bash(git status:*)"]


def _rse():
    spec = importlib.util.spec_from_file_location("run_skill_evals", HERE / "run_skill_evals.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- grading -------------------------------------------------------------------------------------------------------
def parse_review(text: str) -> dict:
    m = VERDICT.search(text or "")
    return {"text": text or "", "verdict": m.group(1).upper() if m else None,
            "findings": [{"label": f.group(1).lower(), "text": f.group(2).strip()} for f in FINDING.finditer(text or "")]}


def grade(got: dict, expect: dict, none: list[str]) -> tuple[bool, list[str]]:
    misses = []
    if got["verdict"] != expect.get("verdict"):
        misses.append(f"verdict: expected {expect.get('verdict')}, got {got['verdict']}")
    label = expect.get("label", "important")
    for group in expect.get("findings") or []:
        if not any(f["label"] == label and any(re.search(rx, f["text"], re.I) for rx in group) for f in got["findings"]):
            misses.append(f"missing [{label}]: " + " | ".join(group))
    for rx in none or []:
        if re.search(rx, got["text"], re.I):
            misses.append(f"unwanted: {rx}")
    return not misses, misses


# ---- the scenario file ---------------------------------------------------------------------------------------------
def _path_ok(p: str) -> bool:
    return bool(p) and not p.startswith("/") and ".." not in Path(p).parts and not re.match(r"^[A-Za-z]:", p)


def validate(data: dict) -> list[str]:
    errs, ids = [], set()
    if not isinstance(data, dict) or not isinstance(data.get("scenarios"), list):
        return ["the file needs {\"agent\": …, \"scenarios\": [...]}"]
    for i, s in enumerate(data["scenarios"]):
        where = f"#{s.get('id', i) if isinstance(s, dict) else i}"
        if not isinstance(s, dict):
            errs.append(f"{where}: a scenario is an object")
            continue
        if not s.get("id") or s["id"] in ids:
            errs.append(f"{where}: missing or duplicated id")
        ids.add(s.get("id"))
        if not (isinstance(s.get("source"), str) and s["source"].strip()):
            errs.append(f"{where}: source must be a non-empty string (the PR comment or run the case comes from)")
        if not (isinstance(s.get("slice"), str) and s["slice"].strip()) or "TODO" in str(s.get("slice")):
            errs.append(f"{where}: slice — write the slice's value, criteria and files (no TODO)")
        for key in ("base", "change"):
            files = s.get(key)
            if not isinstance(files, dict) or (key == "change" and not files):
                errs.append(f"{where}: {key} must be an object path → text" + (" (not empty)" if key == "change" else ""))
                continue
            for p, v in files.items():
                if not _path_ok(p):
                    errs.append(f"{where}: {key} path {p!r} must be relative, inside the working directory")
                if not (isinstance(v, str) or (key == "change" and v is None)):
                    errs.append(f"{where}: {key}[{p}] must be text" + (" or null (deleted)" if key == "change" else ""))
        exp = s.get("expect") if isinstance(s.get("expect"), dict) else {}
        if exp.get("verdict") not in VERDICTS:
            errs.append(f"{where}: expect.verdict must be one of {VERDICTS}")
        groups = exp.get("findings")
        if not isinstance(groups, list) or (exp.get("verdict") == "OUT OF SCOPE" and not groups):
            errs.append(f"{where}: expect.findings — at least one group of expressions for OUT OF SCOPE")
            groups = []
        if exp.get("label", "important") not in LABELS:
            errs.append(f"{where}: expect.label must be one of {LABELS}")
        for g in groups:
            if not isinstance(g, list) or not g:
                errs.append(f"{where}: expect.findings is a list of non-empty lists of alternatives")
                continue
            for rx in g:
                if "TODO" in str(rx):
                    errs.append(f"{where}: expect.findings — write the finding expected (no TODO)")
                try:
                    re.compile(rx)
                except (re.error, TypeError) as e:
                    errs.append(f"{where}: invalid expression {rx!r} ({e})")
        for rx in s.get("none") or []:
            try:
                re.compile(rx)
            except (re.error, TypeError) as e:
                errs.append(f"{where}: invalid expression {rx!r} ({e})")
    return errs


def scenario_files(d: Path) -> list[Path]:
    return sorted(d.glob("*.json"))


# ---- capture -------------------------------------------------------------------------------------------------------
def _show(repo: Path, ref: str, path: str) -> str | None:
    r = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{path}"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else None


def cmd_capture(args) -> int:
    repo = Path(args.repo)
    r = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", "--no-renames", args.base, args.head],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"✗ git diff {args.base} {args.head}: {r.stderr.strip()}")
        return 1
    paths = [p for p in r.stdout.splitlines() if p.strip()]
    if not paths:
        print("✗ no changed files between base and head")
        return 1
    d = Path(args.dir) if args.dir else DIR
    f = d / f"{args.agent}.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"agent": args.agent, "scenarios": []}
    if any(s.get("id") == args.id for s in data["scenarios"]):
        print(f"✗ scenario {args.id} exists in {f}")
        return 2
    base = {p: t for p in paths if (t := _show(repo, args.base, p)) is not None}
    change = {p: _show(repo, args.head, p) for p in paths}
    data["scenarios"].append({"id": args.id, "source": args.source,
                              "slice": "TODO: the slice the reviewer got — value, criteria (AC-n …), files",
                              "base": base, "change": change,
                              "expect": {"verdict": "OUT OF SCOPE", "findings": [["TODO: the finding the human made"]]},
                              "none": []})
    d.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"✓ {f}: scenario {args.id} ({len(paths)} file(s)). Write its `slice` and `expect.findings`, then "
          "`review_evals.py validate`.")
    return 0


def cmd_validate(args) -> int:
    d = Path(args.dir) if args.dir else DIR
    bad = 0
    for f in scenario_files(d):
        errs = validate(json.loads(f.read_text(encoding="utf-8")))
        for e in errs:
            print(f"✗ {f.name}{e}")
        bad += len(errs)
    print(f"{'✓' if not bad else '✗'} reviewer scenarios: {len(scenario_files(d))} file(s), errors: {bad}")
    return 1 if bad else 0


# ---- run -----------------------------------------------------------------------------------------------------------
def find_agent(name: str) -> Path | None:
    root = next((p for p in HERE.parents if (p / ".claude").is_dir()), None)
    for base in ([root / ".claude" / "agents" / "_generated", root / ".tf" / "plugin" / "agents"] if root else []):
        hits = sorted(base.glob(f"**/{name}.md")) if base.is_dir() else []
        if hits:
            return hits[0]
    return None


def read_agent(path: Path) -> tuple[str, str]:
    """(model, prompt) of a generated agent file: front matter `model:` and the body."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    head, body = (m.group(1), m.group(2)) if m else ("", text)
    model = re.search(r"^model:\s*(\S+)", head, re.M)
    return (model.group(1) if model else "sonnet"), body.strip()


def run_scenario(sc: dict, model: str, prompt: str, rse, timeout: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="review-eval-") as d:
        ws = Path(d)
        for p, t in (sc.get("base") or {}).items():
            (ws / p).parent.mkdir(parents=True, exist_ok=True)
            (ws / p).write_text(t, encoding="utf-8")
        g = ["git", "-C", str(ws), "-c", "user.email=eval@example.invalid", "-c", "user.name=eval",
             "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "init", "-q", str(ws)], capture_output=True)
        subprocess.run([*g, "add", "-A"], capture_output=True)
        subprocess.run([*g, "commit", "-q", "--allow-empty", "-m", "base"], capture_output=True)
        for p, t in (sc.get("change") or {}).items():
            if t is None:
                (ws / p).unlink(missing_ok=True)
            else:
                (ws / p).parent.mkdir(parents=True, exist_ok=True)
                (ws / p).write_text(t, encoding="utf-8")
        subprocess.run([*g, "add", "--intent-to-add", "-A"], capture_output=True)   # new files show in `git diff`
        task = (f"You review this slice of the plan:\n\n{sc['slice']}\n\nThe change is the uncommitted `git diff` in this "
                "repository (the base is the last commit). Review it as your instructions say and give the result.")
        cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", task, "--model", model, "--max-turns", "15",
               "--permission-mode", "plan", "--output-format", "stream-json", "--verbose",
               "--append-system-prompt", prompt, "--allowedTools", *TOOLS]
        try:
            r = subprocess.run(cmd, cwd=ws, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
            parsed = rse.parse_stream(r.stdout.splitlines())
        except subprocess.TimeoutExpired:
            parsed = {"text": "", "cost": 0.0, "error": "timeout"}
    got = parse_review(parsed.get("text") or "")
    ok, misses = grade(got, sc["expect"], sc.get("none") or [])
    return {"id": sc["id"], "source": sc.get("source"), "model": model, "passed": ok and not parsed.get("error"),
            "verdict": got["verdict"], "findings": got["findings"], "misses": misses, "error": parsed.get("error"),
            "cost": parsed.get("cost") or 0.0}


def cmd_run(args) -> int:
    d = Path(args.dir) if args.dir else DIR
    want = {x.strip() for x in args.ids.split(",") if x.strip()}
    rows, rse = [], _rse()
    plan = []
    for f in scenario_files(d):
        data = json.loads(f.read_text(encoding="utf-8"))
        errs = validate(data)
        if errs:
            print(f"✗ {f.name}: {errs[0]} — fix the scenarios first (review_evals.py validate)")
            return 1
        agent = data.get("agent") or f.stem
        plan += [(agent, s) for s in data["scenarios"] if not want or s["id"] in want]
    if not plan:
        print("✗ no scenarios to run")
        return 1
    est = len(plan) * COST_GUESS
    print(f"{len(plan)} reviewer session(s): about ${est:.2f}, limit ${args.budget_usd:.2f}.")
    if not args.yes:
        if not sys.stdin.isatty():
            print("✗ a paid run: confirm with --yes (no terminal to ask)")
            return 2
        if input("Continue? [t/N] ").strip().lower() not in ("t", "tak", "y", "yes"):
            print("Cancelled.")
            return 2
    spent = 0.0
    for agent, sc in plan:
        if spent >= args.budget_usd:
            print(f"⚠ the budget ${args.budget_usd:.2f} is spent — the rest is not run")
            break
        path = Path(args.agent_file) if args.agent_file else find_agent(agent)
        if path is None or not path.is_file():
            print(f"✗ no generated agent {agent} (.claude/agents/_generated/) — run build.py, or pass --agent-file")
            return 1
        model, prompt = read_agent(path)
        res = {"agent": agent, **run_scenario(sc, args.model or model, prompt, rse, args.timeout)}
        spent += res["cost"]
        rows.append(res)
        print(f"{'✓' if res['passed'] else '✗'} {agent}/{sc['id']}" + ("" if res["passed"] else f": {'; '.join(res['misses'])}"))
    out = Path(args.out) if args.out else Path(f"review-evals-{datetime.date.today().isoformat()}.md")
    out.with_suffix(".jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    caught = sum(r["passed"] for r in rows)
    lines = [f"# Reviewer regression scenarios — {datetime.date.today().isoformat()}", "",
             f"Caught {caught}/{len(rows)} · cost ${spent:.2f} · each scenario is a human's review fix (its source).", "",
             "| Agent | Scenario | Model | Result | Verdict | Misses | Source |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        misses = "; ".join(r["misses"]).replace("|", "\\|") or "—"
        lines.append(f"| {r['agent']} | {r['id']} | {r['model']} | {'caught' if r['passed'] else 'missed'} | "
                     f"{r['verdict'] or '—'} | {misses} | {r.get('source') or '—'} |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"✓ {out} (+ .jsonl): caught {caught}/{len(rows)}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("capture")
    for a in ("--repo", "--base", "--head", "--source", "--id"):
        s.add_argument(a, required=True)
    s.add_argument("--agent", default="scope-reviewer")
    s.add_argument("--dir", default="")
    s = sub.add_parser("validate")
    s.add_argument("--dir", default="")
    s = sub.add_parser("run")
    s.add_argument("--dir", default="")
    s.add_argument("--ids", default="")
    s.add_argument("--model", default="")
    s.add_argument("--agent-file", default="")
    s.add_argument("--budget-usd", type=float, default=3.0)
    s.add_argument("--timeout", type=int, default=600)
    s.add_argument("--out", default="")
    s.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv[1:])
    return {"capture": cmd_capture, "validate": cmd_validate, "run": cmd_run}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

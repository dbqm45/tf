#!/usr/bin/env python3
"""
SessionStart: what waits in the pdi inbox for this repo's changes and which gate decisions came back (L3 + L10).
  python3 .claude/hooks/inbox_sync.py           # as the hook: sync, one or two lines into the session context
  python3 .claude/hooks/inbox_sync.py sync      # by hand, the same
  python3 .claude/hooks/inbox_sync.py status    # the last result, without asking pdi
Reads the pdi inbox for the changes this repo has in docs/project/changes/CHG-n/: from pdi as a service
(GET <PDI_URL>/api/v1/inbox with a suite token from TF_PDI_TOKEN_CMD or the person's tf login session, pdi_api.py) when set, else the local
`pdi-records inbox` — the same command and register as decision_cache.py (TF_DECISION_CACHE_CMD, default
`pdi-records`, register from PDI_REGISTRY_PATH). Each decision that came back is written to the change's
decisions.md through decision_record.py: a gate as `decision gate` (number from pdi, sent: yes; a gate passed by a
gate policy rule, `authority: policy` with `automation`, with its rule and policy version), anything else as
`decision import`; a number already in the file is skipped, so a repeat writes nothing. The written entries are left
for the next commit. Opt-in like decision_cache.py: on only when PDI_URL with TF_PDI_TOKEN_CMD or tf login, TF_DECISION_CACHE_CMD
or PDI_REGISTRY_PATH is set; TF_INBOX_SYNC=0 turns it off. Without pdi the last result stays and the line says so (with
pdi's reason when it refused the token); the session is never blocked
(errors to .tf/logs/hook-errors.jsonl, exit 0). Review: docs/plans/2026-12-07-przeglad-luk-pdi-l1-l10.md.
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HOOK = "inbox_sync"
STATE = Path(".tf") / "cache" / "inbox-sync.json"
CHANGES = Path("docs") / "project" / "changes"
RECORD = Path(__file__).resolve().parent.parent / "skills" / "pdi-decisions" / "scripts" / "decision_record.py"
KEY = re.compile(r"^[A-Z][A-Z0-9]+-[0-9]+$")
GATE_OUTCOMES = ("approved", "changes_requested", "rejected")
BUDGET_S = 8           # the hook timeout is 10 s
MAX_PAGES = 20
SHOWN = 3              # items named in the context line

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record   # core hook in the same directory
except ImportError:   # the hook copied alone: errors go nowhere, the session still never breaks
    def record(hook: str, exc: BaseException) -> None:  # noqa: ARG001
        return None
try:
    import pdi_api   # same directory: the read API of pdi as a service (DA4)
except ImportError:   # copied alone: only the local command
    pdi_api = None  # type: ignore[assignment]


def remote(env: dict[str, str]) -> bool:
    return pdi_api is not None and pdi_api.configured(env)


def enabled(env: dict[str, str]) -> bool:
    return env.get("TF_INBOX_SYNC", "1") != "0" and (
        remote(env) or bool(env.get("TF_DECISION_CACHE_CMD") or env.get("PDI_REGISTRY_PATH")))


def local_changes(root: Path) -> list[str]:
    folder = root / CHANGES
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if KEY.match(p.name) and (p / "decisions.md").is_file())


def load_state(root: Path) -> dict:
    path = root / STATE
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def save_state(root: Path, state: dict) -> None:
    path = root / STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def fetch(env: dict[str, str], since: str | None, changes: list[str], deadline: float) -> tuple[list, list, str | None]:
    """Waiting items and every decision since the cursor (all pages); raises on a failing command or timeout."""
    api = pdi_api.Client(env, deadline) if remote(env) else None
    cmd = shlex.split(env.get("TF_DECISION_CACHE_CMD") or "pdi-records")
    picked = [a for c in changes for a in ("--change", c)]
    decided: list[dict] = []
    waiting: list[dict] = []
    cursor = since
    for _ in range(MAX_PAGES):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("inbox sync took too long")
        if api is not None:
            answer = api.get("inbox", [*([("since", cursor)] if cursor else []), *(("change", c) for c in changes)])
        else:
            args = ["inbox", *(["--since", cursor] if cursor else []), *picked]
            r = subprocess.run([*cmd, *args], capture_output=True, text=True, timeout=left, env=env)
            if r.returncode != 0:
                raise RuntimeError(f"pdi-records inbox exited {r.returncode}")
            answer = json.loads(r.stdout)
        waiting = answer["waiting"]
        known = {(d.get("item"), (d.get("decision") or {}).get("id")) for d in decided}
        decided += [d for d in answer["decided"] if (d.get("item"), (d.get("decision") or {}).get("id")) not in known]
        cursor = answer.get("next") or cursor
        if not answer.get("truncated"):
            return waiting, decided, cursor
    raise RuntimeError("too many pages")


def write_back(root: Path, entry: dict, env: dict[str, str]) -> bool:
    """One decision into its change's decisions.md through decision_record.py; True when the call succeeded."""
    change, d = entry.get("change"), entry.get("decision") or {}
    if not (isinstance(change, str) and KEY.match(change) and (root / CHANGES / change / "decisions.md").is_file()):
        return False
    with tempfile.TemporaryDirectory() as tmp:
        if entry.get("kind") == "gate" and entry.get("outcome") in GATE_OUTCOMES and entry.get("gate"):
            answers = Path(tmp) / "answers.json"
            answers.write_text(json.dumps(d.get("answers") or [], ensure_ascii=False), encoding="utf-8")
            args = ["decision", "gate", change, "--gate", str(entry["gate"]), "--outcome", entry["outcome"],
                    "--id", str(d.get("id", "")), "--by", str(d.get("decided_by") or "pdi"),
                    "--date", str(d.get("decided_at", ""))[:10], "--why", str(d.get("why") or ""),
                    "--answers", str(answers)]
            auto = d.get("automation") or {}
            if d.get("authority") == "policy" and isinstance(auto, dict):
                # contract 0.48.0: a gate passed by a gate policy rule keeps its rule and policy version in the entry
                policy = Path(tmp) / "policy.json"
                policy.write_text(json.dumps({"rule": auto.get("rule"), "version": auto.get("policy_version"),
                                              "veto_until": auto.get("veto_until")}), encoding="utf-8")
                args += ["--policy", str(policy)]
        else:
            data = Path(tmp) / "decision.json"
            data.write_text(json.dumps([d], ensure_ascii=False), encoding="utf-8")
            args = ["decision", "import", change, "--json", str(data)]
        r = subprocess.run([sys.executable, str(RECORD), *args], capture_output=True, text=True, cwd=root,
                           timeout=30, env=env)
    if r.returncode != 0:
        record(HOOK, RuntimeError(f"decision_record.py {args[1]} {change} {d.get('id')}: {r.stdout.strip()[:300]}"))
        return False
    return "nothing to add" not in r.stdout and "imported from pdi 0" not in r.stdout


def sync(root: Path, env: dict[str, str], budget_s: float = BUDGET_S) -> dict:
    """Asks pdi and writes back what came back; returns the state (with ok). Never raises for pdi problems."""
    state = load_state(root)
    changes = local_changes(root)
    if not changes:
        return {**state, "ok": True, "waiting": [], "written": [], "changes": 0}
    try:
        waiting, decided, cursor = fetch(env, state.get("next"), changes, time.monotonic() + budget_s)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as e:
        record(HOOK, e)
        refused = pdi_api is not None and isinstance(e, pdi_api.Refused)
        return {**state, "ok": False, **({"refused": pdi_api.refused_line(env, e)} if refused else {})}
    written = []
    for entry in decided:
        if write_back(root, entry, env):
            d = entry.get("decision") or {}
            written.append({"change": entry.get("change"), "gate": entry.get("gate"), "outcome": entry.get("outcome"),
                            "id": d.get("id"), "statement": d.get("statement")})
    state = {"next": cursor, "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "waiting": waiting, "written": written, "changes": len(changes)}
    save_state(root, state)
    return {**state, "ok": True}


def _item(w: dict) -> str:
    what = f"{w.get('change')} {w.get('gate')}" if w.get("gate") else f"{w.get('change') or w.get('item')} {w.get('kind')}"
    stage = {"overdue": "po terminie", "paused": "wstrzymana", "review": "do przeglądu", "due_today": "termin dziś"}
    tail = stage.get(w.get("stage", ""), f"termin {str(w.get('due_at', ''))[:10]}" if w.get("due_at") else "")
    who = f", decyduje {', '.join(w['decides'])}" if w.get("decides") else ""
    return f"{what} ({tail}{who})" if tail or who else what


def lines(state: dict) -> list[str]:
    if not state.get("changes"):
        return []
    out = []
    waiting = state.get("waiting") or []
    if waiting:
        named = "; ".join(_item(w) for w in waiting[:SHOWN]) + ("; …" if len(waiting) > SHOWN else "")
        out.append(f"Skrzynka pdi: czeka na człowieka {len(waiting)} — {named}.")
    else:
        out.append("Skrzynka pdi: nic nie czeka na człowieka w zmianach tego repo.")
    written = state.get("written") or []
    if written:
        named = "; ".join(f"{w['change']} {w.get('gate') or ''} {w.get('outcome') or ''} ({w['id']})".replace("  ", " ")
                          for w in written[:SHOWN]) + ("; …" if len(written) > SHOWN else "")
        out.append(f"Wróciło z pdi {len(written)}, zapisane w changes/*/decisions.md (do commita): {named}.")
    if not state.get("ok", True):
        out[0] = f"{out[0][:-1]} — nieaktualne, pdi niedostępne (stan z {state.get('fetched_at') or 'nigdy'})."
        if state.get("refused"):
            out.append(str(state["refused"]))
    return out


def main(argv: list[str], stdin: str, env: dict[str, str]) -> int:
    root = Path(env.get("CLAUDE_PROJECT_DIR") or ".")
    command = argv[0] if argv else "hook"
    if command == "status":
        print("\n".join(lines({**load_state(root), "written": []})) or "Skrzynka pdi: brak zmian w tym repo.")
        return 0
    if not enabled(env):
        return 0
    if command == "hook":
        hook = json.loads(stdin) if stdin.strip() else {}
        root = Path(env.get("CLAUDE_PROJECT_DIR") or hook.get("cwd") or ".")
    text = "\n".join(lines(sync(root, env)))
    if text:
        print(text)
    return 0


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    for _stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        raise SystemExit(main(sys.argv[1:], "" if sys.stdin.isatty() else sys.stdin.read(), dict(os.environ)))
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — a hook never blocks the session
        record(HOOK, exc)
        raise SystemExit(0) from None

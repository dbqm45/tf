#!/usr/bin/env python3
"""
SubagentStop / SessionEnd: records token usage per agent and model, and the skills used, to .tf/logs/usage.jsonl.
Each entry has a harness fingerprint (`harness`): the Claude Code version from the transcript, the factory and overlay versions
from `.claude/factory-manifest.json`, and a digest of the checksums of installed files — results and costs can be
compared across versions (step H20).
PostToolUse of the Agent tool (formerly Task): a delegation entry to .tf/logs/delegation.jsonl — executor, model,
task class from the „Klasa: …” line of the brief, brief and report length; agent_id links it to the entry in usage.jsonl.
PreToolUse / PostToolUse / PostToolUseFailure of AskUserQuestion: the question's start and end go to the active /tf-task
run's `waits` in `.tf/runs/<KEY>/run.json` (the run report's "Waiting for the human") with the question's header —
never the answer or the options. No active run → nothing. The hook never blocks and exits 0 on any error.
Report: python3 .tf/factory/cost_report.py [--delegation]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record as record_error  # hook error to .tf/logs/hook-errors.jsonl (tf doctor)
except ImportError:  # older install without the log module — the hook works as before
    def record_error(hook: str, exc: BaseException) -> None:
        return None

for _stream in (sys.stdin, sys.stdout, sys.stderr):  # Windows: strona kodowa (cp1250) ≠ UTF-8 Claude Code
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

TIER_RE = re.compile(r"Tier:\**\s*(?:za\s+)?(niski|wysoki|too\s+low|too\s+high)", re.I)
TIER_EN = {"too low": "too low", "too high": "too high", "niski": "too low", "wysoki": "too high"}   # recorded in English; the former Polish signal too
KLASA_RE = re.compile(r"^[\s*_`>#-]*(?:Klasa|Class)\s*:[\s*_`]*([^\s—–,.;:*_`-]+)", re.I | re.M)
CLASSES = ("reading", "parallel", "review", "mechanical", "decision", "other",   # core-cost-control §0
           "init")   # work tf init left for the session (/tf-init: pages, PR reviews, the cheapest model)
# A brief in Polish („Klasa: Przegląd”) — the same class; the log entry is always in English.
PL_CLASSES = {"czytanie": "reading", "rownolegle": "parallel", "przeglad": "review", "mechaniczna": "mechanical",
              "decyzja": "decision", "inne": "other"}


SKILL_READ_RE = re.compile(r"(?:\.claude|\.tf/plugin)/skills/([^/]+)/SKILL\.md$")   # also the factory plugin (factory mode)

def task_class(brief: str) -> str | None:
    """Class from the „Klasa: …” line of the brief (without diacritics, lowercase); outside the list → "other", no line → None."""
    m = KLASA_RE.search(brief[:2000])
    if not m:
        return None
    word = unicodedata.normalize("NFKD", m.group(1).lower().replace("ł", "l"))
    word = "".join(c for c in word if not unicodedata.combining(c))
    word = PL_CLASSES.get(word, word)
    return word if word in CLASSES else "other"


def text_len(value) -> int:
    """Length of the report text: a string, a list of {type: text} blocks, or a dict with `content`/`result`
    (in the background — status async_launched — there is no report yet: 0)."""
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(text_len(v.get("text", "")) if isinstance(v, dict) else text_len(v) for v in value)
    if isinstance(value, dict):
        return next((text_len(value[k]) for k in ("content", "result") if k in value), 0)
    return 0


def delegation_record(data: dict) -> dict:
    inp = data.get("tool_input") or {}
    resp = data.get("tool_response")
    resp_d = resp if isinstance(resp, dict) else {}
    brief = str(inp.get("prompt") or "")
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session": data.get("session_id"),
        "tool": data.get("tool_name"),
        "agent": inp.get("subagent_type") or "general-purpose",
        "model": inp.get("model"),
        "resolved_model": resp_d.get("resolvedModel"),
        "klass": task_class(brief),
        "brief_chars": len(brief),
        "result_chars": text_len(resp),
        "agent_id": resp_d.get("agentId") or resp_d.get("agent_id"),
        "background": bool(inp.get("run_in_background")) or resp_d.get("status") == "async_launched",
        "usage": resp_d.get("usage"),        # foreground only; in the background usage comes from SubagentStop (agent_id)
        "duration_ms": resp_d.get("totalDurationMs"),
    }


def log_dir_for(data: dict) -> Path:
    d = Path(os.environ.get("CLAUDE_PROJECT_DIR", data.get("cwd", "."))) / ".tf" / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def usage_from_transcript(path: Path) -> dict:
    """Sums usage from the transcript. The same response (message.id) may be written on several lines
    during streaming — we take the LAST (complete) entry for each id."""
    per_msg: dict[str, tuple[str, dict]] = {}
    skills: list[str] = []
    last_text = ""
    version = None
    if path.is_file():
        with path.open(encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(entry.get("version"), str) and entry["version"].strip():
                    version = entry["version"].strip()[:40]
                msg = entry.get("message") or {}
                for c in (msg.get("content") or []) if entry.get("type") == "assistant" else []:
                    if isinstance(c, dict) and c.get("type") == "text" and c.get("text"):
                        last_text = c["text"]
                    if not isinstance(c, dict) or c.get("type") != "tool_use":
                        continue
                    inp = c.get("input") or {}
                    if c.get("name") == "Skill" and inp.get("skill"):
                        skills.append(str(inp["skill"]).split(":")[-1])
                    elif c.get("name") == "Read":
                        m = SKILL_READ_RE.search(str(inp.get("file_path", "")).replace("\\", "/"))
                        if m:
                            skills.append(m.group(1))
                usage = msg.get("usage")
                if entry.get("type") != "assistant" or not usage:
                    continue
                mid = msg.get("id") or entry.get("uuid")
                prev = per_msg.get(mid)
                if prev is None or (usage.get("output_tokens") or 0) >= (prev[1].get("output_tokens") or 0):
                    per_msg[mid] = (msg.get("model", "unknown"), usage)
    totals = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "requests": len(per_msg)}
    models: dict[str, int] = {}
    for model, u in per_msg.values():
        totals["input"] += u.get("input_tokens") or 0
        totals["output"] += u.get("output_tokens") or 0
        totals["cache_read"] += u.get("cache_read_input_tokens") or 0
        totals["cache_write"] += u.get("cache_creation_input_tokens") or 0
        models[model] = models.get(model, 0) + (u.get("output_tokens") or 0)
    m = TIER_RE.search(last_text[-2000:])     # the executor's self-assessment from the report: „Tier: too low/too high — reason”
    return {**totals, "models": models, "skills": list(dict.fromkeys(skills)),
            "tier_feedback": TIER_EN.get(" ".join(m.group(1).lower().split()), m.group(1).lower()) if m else None, "claude_code": version}


def harness(root: Path, claude_code: str | None) -> dict:
    """Harness fingerprint: the Claude Code, factory and overlay versions, and 12 characters of a SHA-256 over the file checksums
    from the install manifest. Without a manifest — only what can be determined."""
    out = {"claude_code": claude_code} if claude_code else {}
    try:
        man = json.loads((root / ".claude" / "factory-manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    if not isinstance(man, dict):
        return out
    if isinstance(man.get("version"), str):
        out["factory"] = man["version"][:40]
    if isinstance(man.get("packs"), dict):
        out["packs"] = {str(k)[:60]: str(v)[:40] for k, v in sorted(man["packs"].items())}
    if isinstance(man.get("files"), dict) and man["files"]:
        digest = hashlib.sha256(json.dumps(man["files"], sort_keys=True, ensure_ascii=False).encode("utf-8"))
        out["files"] = digest.hexdigest()[:12]
    return out


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        sys.exit(0)
    if not isinstance(data, dict):   # data outside the Claude Code format: nothing to record
        sys.exit(0)
    try:
        log(data)
    except Exception as e:  # noqa: BLE001 — a usage log never interrupts the session (e.g. an unwritable .tf/logs)
        record_error("log_usage", e)
    sys.exit(0)


ASK_TOOL = "AskUserQuestion"
ACTIVE_HOURS = 6                 # the same notion of an active run as the quality gate's (`quality_gate.active_run`)
DONE_STAGES = ("done", "closed")


def active_run_file(root: Path) -> Path | None:
    """run.json of the active /tf-task run: a stage other than done/closed, updated within ACTIVE_HOURS; the newest."""
    best = None
    now = datetime.now(timezone.utc).timestamp()
    for f in (root / ".tf" / "runs").glob("*/run.json"):
        try:
            age = now - f.stat().st_mtime
            meta = json.loads(f.read_text(encoding="utf-8")) if age <= ACTIVE_HOURS * 3600 else None
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict) and meta.get("stage") not in DONE_STAGES and (best is None or age < best[0]):
            best = (age, f)
    return best[1] if best else None


def question_headers(tool_input) -> str:
    """The questions' short headers (the question text when there is no header); never the answers or the options."""
    qs = tool_input.get("questions") if isinstance(tool_input, dict) else None
    out = []
    for q in qs if isinstance(qs, list) else []:
        if isinstance(q, dict):
            text = q.get("header") or str(q.get("question") or "")[:60]
            if text:
                out.append(" ".join(str(text).split())[:40])
    return " · ".join(out)[:120] or "question"


def ask_wait(data: dict, event: str) -> None:
    """The question's start (PreToolUse) is kept as `ask_open`; its end (PostToolUse or a failure) appends a wait."""
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".")
    f = active_run_file(root)
    if f is None:
        return
    try:
        meta = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(meta, dict):
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tid = str(data.get("tool_use_id") or "")
    opened = meta.get("ask_open") if isinstance(meta.get("ask_open"), dict) else None
    if event == "PreToolUse":
        if opened and tid and opened.get("id") == tid:
            return            # the same call again (a deferred question): the first start stays
        meta["ask_open"] = {"from": now, "id": tid, "question": question_headers(data.get("tool_input"))}
    else:
        if not opened or not opened.get("from") or (tid and opened.get("id") and opened["id"] != tid):
            return
        meta.pop("ask_open", None)
        waits = meta.get("waits") if isinstance(meta.get("waits"), list) else []
        waits.append({"from": opened["from"], "to": now, "question": opened.get("question") or "question"})
        meta["waits"] = waits
    tmp = f.with_name("run.json.ask.tmp")
    tmp.write_bytes((json.dumps(meta, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    os.replace(tmp, f)


def log(data: dict) -> None:
    event = data.get("hook_event_name", "")
    transcript = data.get("transcript_path") or ""

    if data.get("tool_name") == ASK_TOOL:
        if event in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
            ask_wait(data, event)
        return

    if event == "PostToolUse":
        if data.get("tool_name") in ("Agent", "Task"):
            with (log_dir_for(data) / "delegation.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(delegation_record(data), ensure_ascii=False) + "\n")
        return
    if event == "SubagentStop":
        agent = data.get("agent_type") or "subagent"
        path = data.get("agent_transcript_path")
        if not path and transcript and data.get("agent_id"):
            path = str(Path(transcript).with_suffix("") / "subagents" / f"agent-{data['agent_id']}.jsonl")
    else:  # SessionEnd — the main thread (a persona started with --agent, or a regular session)
        agent = data.get("agent_type") or "main"
        path = transcript
    if not path:
        return

    usage = usage_from_transcript(Path(path).expanduser())
    if usage["requests"] == 0:
        return
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", data.get("cwd", ".")))
    usage["harness"] = harness(root, usage.pop("claude_code", None))
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session": data.get("session_id"),
        "event": event,
        "agent": agent,
        "effort": (data.get("effort") or {}).get("level"),
        **usage,
    }
    if event == "SubagentStop" and data.get("agent_id"):
        record["agent_id"] = data["agent_id"]
    with (log_dir_for(data) / "usage.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    main()

#!/usr/bin/env python3
"""
PostToolUse / PostToolUseFailure / Stop / SessionEnd: the agents' actions as audit records for DI Decision (pdi), in the
shape of the suite contract's `agent-audit-event` (0.39.0, AN15: which agent, whose, which model, which tool, on what,
with what outcome).

  PostToolUse, PostToolUseFailure → one record per action, appended to .tf/logs/agent-audit.jsonl (the project's own
                                    log) and, when pdi is configured, to the send queue (.tf/cache/agent-audit/)
  Stop, SessionEnd                → the queue goes to pdi's POST <PDI_EVENTS_URL>/audit/tf in signed batches of at
                                    most 200 (`x-pdi-event: agent.audit`, the same signature as the run events)

Recorded: a file edit or write (`propose`: it reaches others through a branch and a pull request), a shell command and
an MCP call that is not a read (`execute`). Reads, searches and the agent's own tools are not. A record carries names,
ids, times and paths relative to the project only: never a command, file content, prompt or answer, and no path outside
the project. The agent is the subagent's type, else TF_AGENT_NAME, else `claude-code`; its owner the person signed in
with `tf login` (name and `sub` from the session file, never its token), else `git config user.name`. The model is the
one the transcript names last; TF_AI_SYSTEM names the AI inventory entry, TF_RUN_CHANGE the change, and the run id is
run_report.py's, so pdi links the record to the run.

Opt-in: nothing is recorded without PDI_SUITE_ORGANIZATION (the organization's alias, as on pdi's side), nothing is
sent without PDI_EVENTS_URL and PDI_TF_SIGNING_SECRET; TF_AUDIT_REPORT=0 turns it off. A batch pdi refuses (4xx) is
dropped and logged; an unreachable or failing pdi keeps the queue for the next Stop. Never blocks the session: short
timeouts, every error goes to .tf/logs/hook-errors.jsonl, exit code 0. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import uuid
from datetime import datetime, timezone
from pathlib import Path

HOOK = "audit_report"
CONTRACT_VERSION = "0.39.0"
EVENT = "agent.audit"
TIMEOUT_S = 3
BATCH = 200            # pdi's agent_audit.MAX_BATCH
MAX_BATCHES = 3        # per Stop: the hook has 10 s
LOG = Path(".tf") / "logs" / "agent-audit.jsonl"
LOG_MAX_BYTES = 5_000_000
QUEUE_DIR = Path(".tf") / "cache" / "agent-audit"
QUEUE = QUEUE_DIR / "pending.jsonl"
FILE_TOOLS = {"Edit": "Edited a file.", "MultiEdit": "Edited a file.", "Write": "Wrote a file.",
              "NotebookEdit": "Edited a notebook."}
READ_VERBS = ("get", "list", "search", "read", "fetch", "query", "find", "describe", "view", "lookup", "retrieve")
RUN_ID = re.compile(r"[^A-Za-z0-9._-]")
KEY = re.compile(r"^[A-Z][A-Z0-9]+-[0-9]+$")
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
REPO = re.compile(r"[:/]([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
SYSTEM = re.compile(r"[^a-z0-9_.-]")
MODEL = re.compile(r'"model"\s*:\s*"([^"]{1,200})"')

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record   # core hook in the same directory
except ImportError:   # the hook copied alone: errors go nowhere, the session still never breaks
    def record(hook: str, exc: BaseException) -> None:  # noqa: ARG001
        return None


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_id(session_id: str) -> str:
    """The same id as run_report.py, so the record and the run card meet in pdi."""
    return ("session-" + RUN_ID.sub("-", session_id or "unknown"))[:128]


def action(name: str, tool_input: dict, root: Path) -> dict | None:
    """`action` of the contract for a tool call, or None when it is not recorded (a read, the agent's own tools)."""
    if name in FILE_TOOLS:
        target: dict = {"system": "repo"}
        raw = tool_input.get("file_path") or tool_input.get("notebook_path")
        if isinstance(raw, str) and raw:
            target["files"] = 1
            try:
                rel = (root / raw).resolve().relative_to(root.resolve()).as_posix()
                target["paths"] = [rel[:300]]
            except (ValueError, OSError):
                pass   # outside the project: counted, never named
        return {"kind": "propose", "tool": name, "target": target, "summary": FILE_TOOLS[name]}
    if name == "Bash":
        return {"kind": "execute", "tool": name, "target": {"system": "repo"}, "summary": "Ran a shell command."}
    if name.startswith("mcp__"):
        parts = name.split("__")
        server, verb = (parts[1], "__".join(parts[2:])) if len(parts) >= 3 else (name[5:], "")
        if not verb or verb.lower().startswith(READ_VERBS):
            return None
        system = SYSTEM.sub("-", server.lower())[:64] or "mcp"
        return {"kind": "execute", "tool": f"mcp:{server}.{verb}"[:120], "target": {"system": system},
                "summary": f"Called {verb[:100]} on {server[:60]}."}
    return None


def repo_name(root: Path) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True, text=True,
                           timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    m = REPO.search(r.stdout.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def owner(root: Path, env: dict[str, str]) -> dict:
    """The person signed in with `tf login` (name and sub only), else the git user; DI4: never an agent without one."""
    own = env.get("TF_SUITE_CREDENTIALS")
    path = Path(own).expanduser() if own else Path(env.get("HOME") or Path.home()) / ".tf" / "credentials" / "suite.json"
    try:
        if path.is_file() and not (os.name == "posix" and path.stat().st_mode & 0o077):
            data = json.loads(path.read_text(encoding="utf-8"))
            name, sub = str(data.get("name") or "").strip(), str(data.get("sub") or "").strip()
            if name or sub:
                return {"name": (name or sub)[:120], **({"id": sub[:255]} if sub else {})}
    except (OSError, ValueError, AttributeError):
        pass
    try:
        r = subprocess.run(["git", "-C", str(root), "config", "user.name"], capture_output=True, text=True, timeout=2)
        name = r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        name = ""
    return {"name": (name or "unknown")[:120]}


def model(transcript: object) -> str | None:
    """The model the transcript names last (its last 256 KB), as the provider or gateway named it."""
    if not isinstance(transcript, str) or not transcript:
        return None
    try:
        with open(transcript, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 256_000))
            tail = f.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    found = [m for m in MODEL.findall(tail) if not m.startswith("<")]   # `<synthetic>`: no model answered
    return found[-1] if found else None


def build(hook: dict, root: Path, env: dict[str, str]) -> dict | None:
    act = action(str(hook.get("tool_name", "")), hook.get("tool_input") or {}, root)
    if act is None:
        return None
    if act["target"].get("system") == "repo":
        repo = repo_name(root)
        if repo:
            act["target"]["repo"] = repo
    name = str(hook.get("agent_type") or env.get("TF_AGENT_NAME") or "claude-code").strip()[:120] or "claude-code"
    agent: dict = {"name": name, "owner": owner(root, env)}
    if env.get("TF_AGENT_SUB"):
        agent = {"name": name, "id": env["TF_AGENT_SUB"][:255], "owner": agent["owner"]}
    rec: dict = {"contract_version": CONTRACT_VERSION, "id": uuid.uuid4().hex, "at": now_iso(),
                 "organization": env["PDI_SUITE_ORGANIZATION"].strip(), "agent": agent}
    if SLUG.match(env.get("TF_AI_SYSTEM", "")) and len(env["TF_AI_SYSTEM"]) <= 64:
        rec["ai_system"] = env["TF_AI_SYSTEM"]
    answered = model(hook.get("transcript_path"))
    if answered:
        rec["model"] = {"answered": answered}
    rec["action"] = act
    rec["outcome"] = "failed" if hook.get("hook_event_name") == "PostToolUseFailure" else "done"
    if KEY.match(env.get("TF_RUN_CHANGE", "")):
        rec["change"] = env["TF_RUN_CHANGE"]
    rec["run"] = run_id(str(hook.get("session_id", "")))
    return rec


def append(path: Path, lines: list[str], cap: int | None = None) -> None:
    if not lines:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in lines))
    if cap and path.stat().st_size > cap:   # keep the newer half
        kept = path.read_text(encoding="utf-8", errors="replace").splitlines()
        path.write_text("\n".join(kept[len(kept) // 2:]) + "\n", encoding="utf-8")


def sending(env: dict[str, str]) -> bool:
    return bool(env.get("PDI_EVENTS_URL")) and bool(env.get("PDI_TF_SIGNING_SECRET"))


def post(records: list[dict], env: dict[str, str]) -> int:
    """Signed like the run events (`.tf/factory/event_post.py`: `x-pdi-signature: v1=<HMAC-SHA256(secret, "<ts>.<body>")>`)."""
    import importlib.util
    bases = [*Path(__file__).resolve().parents, Path(env.get("CLAUDE_PROJECT_DIR") or ".")]
    helper = next((b / d / "event_post.py" for b in bases for d in (Path(".tf") / "factory", Path("core") / "factory")
                   if (b / d / "event_post.py").is_file()), Path(".tf") / "factory" / "event_post.py")
    spec = importlib.util.spec_from_file_location("tf_event_post_audit", helper)
    ep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ep)
    url = env["PDI_EVENTS_URL"].rstrip("/")
    try:
        ep.check_url(url)
    except ValueError:
        raise ValueError("PDI_EVENTS_URL must be https:// (http only for localhost)") from None
    body = json.dumps({"records": records}, ensure_ascii=False).encode()
    return ep.post_signed(f"{url}/audit/tf", body, env["PDI_TF_SIGNING_SECRET"], "pdi", EVENT, TIMEOUT_S)


class Refused(Exception):
    """pdi refused a batch (4xx): it would refuse it again, so it is dropped."""


def flush(root: Path, env: dict[str, str]) -> None:
    queue = root / QUEUE
    if not queue.is_file():
        return
    taken = queue.with_name(f"sending-{os.getpid()}-{uuid.uuid4().hex[:8]}.jsonl")
    os.replace(queue, taken)   # new records written meanwhile start a fresh queue
    lines = [line for line in taken.read_text(encoding="utf-8").splitlines() if line.strip()]
    records = []
    for line in lines:
        try:
            records.append(json.loads(line))
        except ValueError:
            continue   # a broken line is never sent
    done = 0
    try:
        for _ in range(MAX_BATCHES):
            batch = records[done:done + BATCH]
            if not batch:
                break
            try:
                post(batch, env)
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    record(HOOK, Refused(f"pdi refused {len(batch)} records: HTTP {e.code}"))
                else:
                    raise
            done += len(batch)
    except (OSError, ValueError) as e:   # unreachable, 5xx, a bad address: kept for the next Stop
        record(HOOK, e)
    finally:
        append(queue, [json.dumps(r, ensure_ascii=False) for r in records[done:]])
        taken.unlink(missing_ok=True)


def main(stdin: str, env: dict[str, str]) -> int:
    if env.get("TF_AUDIT_REPORT", "1") == "0" or not env.get("PDI_SUITE_ORGANIZATION", "").strip():
        return 0
    hook = json.loads(stdin or "{}")
    root = Path(env.get("CLAUDE_PROJECT_DIR") or hook.get("cwd") or ".")
    kind = str(hook.get("hook_event_name", ""))
    if kind in ("Stop", "SessionEnd"):
        if sending(env):
            flush(root, env)
        return 0
    if kind not in ("PostToolUse", "PostToolUseFailure"):
        return 0
    rec = build(hook, root, env)
    if rec is None:
        return 0
    line = json.dumps(rec, ensure_ascii=False)
    append(root / LOG, [line], LOG_MAX_BYTES)
    if sending(env):
        append(root / QUEUE, [line])
    return 0


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    try:
        for _stream in (sys.stdin, sys.stdout, sys.stderr):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError):
                pass
        main(sys.stdin.read(), dict(os.environ))
    except Exception as e:  # noqa: BLE001 — the audit must never break the session; record() never raises
        record(HOOK, e)
    sys.exit(0)

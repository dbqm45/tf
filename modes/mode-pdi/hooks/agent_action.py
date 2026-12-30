#!/usr/bin/env python3
"""
What an agent's tool call does, in the vocabulary of the suite contract (`agent-audit-event` `action`, AN15, and the
agent permissions matrix, AN16): the kind (`read` / `propose` / `execute`) and the system it touches. One function for
both hooks: audit_report.py records the call, permissions_guard.py checks it against the organization's matrix, so
the record and the check never disagree about what a call was.

  Read, Grep, Glob, LS, NotebookRead        → read in `repo` (the guard checks reads; the audit skips them)
  Edit, MultiEdit, Write, NotebookEdit      → propose in `repo` (it reaches others through a branch and a pull request)
  Bash                                      → execute in `prod` when guard_bash counts the command as touching
                                              production (prod_command, infra_change, destructive_sql), else in `repo`
  mcp__<server>__<verb>                     → read in <server> for get/list/search/… verbs, else execute in <server>
  anything else (the agent's own tools)     → None: neither recorded nor checked

The agent is the subagent's type, else TF_AGENT_NAME, else `claude-code`. Standard library only.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

FILE_TOOLS = {"Edit": "Edited a file.", "MultiEdit": "Edited a file.", "Write": "Wrote a file.",
              "NotebookEdit": "Edited a notebook."}
READ_TOOLS = {"Read", "Grep", "Glob", "LS", "NotebookRead"}
READ_VERBS = ("get", "list", "search", "read", "fetch", "query", "find", "describe", "view", "lookup", "retrieve")
PROD_OPERATIONS = {"prod_command", "infra_change", "destructive_sql"}   # guard_bash's ASK types, decision 3 of AN16
SYSTEM = re.compile(r"[^a-z0-9_.-]")
_GUARD: list = []


def _guard_bash():
    """guard_bash.py (a core hook, next to this one when installed; core/hooks/ in the factory repo), or None."""
    if not _GUARD:
        here = Path(__file__).resolve().parent
        for d in (here, *(p / "core" / "hooks" for p in here.parents)):
            if (d / "guard_bash.py").is_file():
                import importlib.util
                spec = importlib.util.spec_from_file_location("tf_guard_bash_actions", d / "guard_bash.py")
                mod = importlib.util.module_from_spec(spec)
                try:
                    spec.loader.exec_module(mod)
                except Exception:  # noqa: BLE001 — a broken guard_bash: shell commands stay in `repo`
                    mod = None
                _GUARD.append(mod)
                break
        else:
            _GUARD.append(None)
    return _GUARD[0]


def shell_system(command: str) -> str:
    """`prod` for a command guard_bash counts as touching production, else `repo`."""
    gb = _guard_bash()
    if gb is None or not isinstance(command, str):
        return "repo"
    cmd = gb.normalize(command)
    variants = (cmd, gb.normalize(gb.dequote(cmd)))
    for pattern, _reason, op in gb.ASK:
        if op in PROD_OPERATIONS and any(re.search(pattern, v, re.IGNORECASE) for v in variants):
            return "prod"
    return "repo"


def classify(name: str, tool_input: dict, root: Path, reads: bool = True) -> dict | None:
    """The contract's `action` for a tool call (kind, tool, target, summary), or None when it is neither recorded
    nor checked. `reads=False` leaves reads out (the audit records only what changes something)."""
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if name in READ_TOOLS:
        if not reads:
            return None
        return {"kind": "read", "tool": name, "target": {"system": "repo"}, "summary": "Read the code."}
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
        system = shell_system(tool_input.get("command", ""))
        return {"kind": "execute", "tool": name, "target": {"system": system},
                "summary": "Ran a command against production." if system == "prod" else "Ran a shell command."}
    if name.startswith("mcp__"):
        parts = name.split("__")
        server, verb = (parts[1], "__".join(parts[2:])) if len(parts) >= 3 else (name[5:], "")
        system = SYSTEM.sub("-", server.lower())[:64] or "mcp"
        if not verb or verb.lower().startswith(READ_VERBS):
            if not reads:
                return None
            return {"kind": "read", "tool": f"mcp:{server}.{verb}"[:120], "target": {"system": system},
                    "summary": f"Read {verb[:100] or 'data'} from {server[:60]}."}
        return {"kind": "execute", "tool": f"mcp:{server}.{verb}"[:120], "target": {"system": system},
                "summary": f"Called {verb[:100]} on {server[:60]}."}
    return None


def agent_name(hook: dict, env: dict[str, str]) -> str:
    """The agent as the audit names it: the subagent's type, else TF_AGENT_NAME, else `claude-code`."""
    return str(hook.get("agent_type") or env.get("TF_AGENT_NAME") or "claude-code").strip()[:120] or "claude-code"


if __name__ == "__main__":   # a helper of audit_report.py and permissions_guard.py, not a hook of its own
    sys.exit(0)

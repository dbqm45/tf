#!/usr/bin/env python3
"""
PreToolUse: the organization's agent permissions (AN16, plan in dbqm45/pdi docs/plan-an16-uprawnienia-agentow.md).

Before a tool call it works out what the call does with agent_action.py (the same classification as the agents' audit
records: read / propose / execute in a system such as `repo`, `prod` or an MCP server) and asks the copy of the
organization's matrix, `.tf/config/permissions.yaml` (written by `tf permissions pull` and `tf update` from DI
Identity), what this agent may do there: its own row's entry, else the `*` row's, else `read`. A call above that level
is blocked (exit 2) with the row that decided, so the agent stays within its level or asks a person.

Only tightens: it never answers "allow", so the project's `autonomy.operations`, guard_bash's questions, guard_paths and
the core's blocks stay as they are; `execute` in the matrix removes none of them. No copy (an organization without a
matrix, or no `tf permissions pull` yet): nothing happens, as before AN16. A copy changed by hand or broken counts as
`read` everywhere until it is pulled again. An error of the hook itself never stops work: it goes to
.tf/logs/hook-errors.jsonl and the call goes on. Standard library only.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

HOOK = "permissions_guard"

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record   # core hook in the same directory
except ImportError:   # the hook copied alone: errors go nowhere, the session still never breaks
    def record(hook: str, exc: BaseException) -> None:  # noqa: ARG001
        return None


def engine(root: Path):
    """agent_permissions.py of the project's engine (.tf/factory/; core/factory/ in the factory repo), or None."""
    bases = [root, *Path(__file__).resolve().parents]
    path = next((b / d / "agent_permissions.py" for b in bases for d in (Path(".tf") / "factory", Path("core") / "factory")
                 if (b / d / "agent_permissions.py").is_file()), None)
    if path is None:
        return None
    spec = importlib.util.spec_from_file_location("tf_agent_permissions_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def reason(hook: dict, env: dict[str, str]) -> str | None:
    """Why this call is above the agent's level, or None."""
    root = Path(env.get("CLAUDE_PROJECT_DIR") or hook.get("cwd") or ".")
    if not (root / ".tf" / "config" / "permissions.yaml").is_file():
        return None   # no copy: as before AN16 (and nothing else is loaded)
    from agent_action import agent_name, classify   # noqa: PLC0415 — mode-pdi helper in the same directory
    act = classify(str(hook.get("tool_name", "")), hook.get("tool_input") or {}, root)
    if act is None:
        return None
    mod = engine(root)
    if mod is None:
        return None
    return mod.check(root, agent_name(hook, env), act["target"]["system"], act["kind"])


def main() -> int:
    env = dict(os.environ)
    try:
        hook = json.loads(sys.stdin.read() or "{}")
        why = reason(hook if isinstance(hook, dict) else {}, env)
    except Exception as exc:  # noqa: BLE001 — a bug here never stops the session
        record(HOOK, exc)
        return 0
    if why is None:
        return 0
    try:
        from hook_errors import record_block
        record_block(HOOK, "deny")
    except ImportError:
        pass
    print(why, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    for _stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())

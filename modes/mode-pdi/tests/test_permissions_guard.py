#!/usr/bin/env python3
"""Tests of the permissions_guard.py hook (AN16): the organization's agent permissions from .tf/config/permissions.yaml
checked before a tool call with the same classification as the audit records (agent_action.py). Without a copy
nothing changes; the hook only blocks, never allows, so the project's autonomy policy and guard_bash stay as they are.
python3 .claude/tests/test_permissions_guard.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REL_WORK = Path(".claude") / "hooks" / "permissions_guard.py"
REL_SRC = Path("modes") / "mode-pdi" / "hooks" / "permissions_guard.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL_WORK).is_file() or (p / REL_SRC).is_file()), None)
HOOK = (ROOT / REL_WORK) if ROOT and (ROOT / REL_WORK).is_file() else ((ROOT / REL_SRC) if ROOT else None)
if HOOK is None:
    raise SystemExit("permissions_guard.py not found")
ENGINE = next(p for p in (ROOT / ".tf" / "factory", ROOT / "core" / "factory") if (p / "agent_permissions.py").is_file())
sys.path.insert(0, str(ENGINE))
import agent_permissions as ap  # noqa: E402

# the contract's example (agent-permissions 0.45.0, ck-global): `*` repo propose, github/jira read, prod none; jan:
# repo/github/jira propose, di-decision read; marek-devops: repo propose, github execute, prod read
EXAMPLE = {
    "contract_version": "0.45.0", "organization": "ck-global", "updated_at": "2026-12-30T14:20:00Z",
    "updated_by": {"name": "Marek", "id": "8a2d4c6e-1f3b-4a59-b7c8-2e9d0f4a6b13"},
    "agents": [
        {"agent": "*", "systems": {"repo": "propose", "github": "read", "jira": "read", "prod": "none"}},
        {"agent": "jan", "owner": {"name": "Marek"},
         "systems": {"repo": "propose", "github": "propose", "jira": "propose", "di-decision": "read"}},
        {"agent": "marek-devops", "owner": {"name": "Ola"}, "systems": {"repo": "propose", "github": "execute",
                                                                         "prod": "read"}},
    ],
}
SETTINGS = next((p for p in (ROOT / "modes" / "mode-pdi" / "settings.json", ROOT / ".claude" / "settings.json")
                 if p.is_file()), None)


def run(project: Path, name: str, tool_input: dict, env: dict | None = None, **extra) -> subprocess.CompletedProcess:
    stdin = json.dumps({"hook_event_name": "PreToolUse", "session_id": "s-1", "cwd": str(project), "tool_name": name,
                        "tool_input": tool_input, **extra})
    full = {"PATH": os.environ.get("PATH", ""), "HOME": str(project), "CLAUDE_PROJECT_DIR": str(project), **(env or {})}
    if HOOK.parent.name != "hooks" or not (HOOK.parent / "hook_errors.py").is_file():
        full["PYTHONPATH"] = str(ROOT / "core" / "hooks")   # source tree: the core hooks live apart from the mode's
    return subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, env=full, timeout=30)


def main() -> int:
    fails: list[str] = []
    total = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    def blocked(r: subprocess.CompletedProcess) -> bool:
        return r.returncode == 2 and r.stdout == ""

    def allowed(r: subprocess.CompletedProcess) -> bool:
        return r.returncode == 0 and r.stdout == "" and r.stderr == ""

    edit = ("Edit", {"file_path": "src/a.ts", "old_string": "a", "new_string": "b"})
    bash = ("Bash", {"command": "npm test"})
    prod = ("Bash", {"command": "kubectl apply -f deploy.yaml --context production"})
    pr = ("mcp__github__create_pull_request", {"title": "x"})
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)

        # P-1: without a copy every call goes on as before AN16, whatever it is
        for name, ti in (edit, bash, prod, pr, ("Read", {"file_path": "a"})):
            r = run(project, name, ti)
            check(allowed(r), f"P-1: no copy, {name}: {r.returncode} {r.stdout!r} {r.stderr!r}")

        ap.write_copy(project, EXAMPLE, "https://id.example.com/api/suite/agent-permissions?organization=ck-global")

        # P-2: the `*` row: an edit (propose in repo) is within `propose`; a shell command (execute in repo) is not, and
        # the message names the row, the agent, the level and the kind; reads are within `read`
        check(allowed(run(project, *edit)), "P-2: an edit within repo=propose")
        r = run(project, *bash)
        check(blocked(r) and "`*` row" in r.stderr and "claude-code" in r.stderr and "`propose`" in r.stderr
              and "`execute`" in r.stderr and "ck-global" in r.stderr, f"P-2: shell above propose: {r.stderr}")
        check("npm test" not in r.stderr, "P-2: the message does not repeat the command")
        check(allowed(run(project, "Read", {"file_path": "a"})) and allowed(run(project, "Grep", {"pattern": "x"})),
              "P-2: reads within read")
        check(allowed(run(project, "mcp__jira__get_issue", {"key": "EV-1"})), "P-2: an MCP read within jira=read")

        # P-3: a command against production is in the system `prod` (none in the `*` row)
        r = run(project, *prod)
        check(blocked(r) and "`prod`" in r.stderr and "`none`" in r.stderr, f"P-3: prod: {r.stderr}")

        # P-4: an agent's own row decides before `*`; names without case; a subagent is named by its type
        r = run(project, *pr, {"TF_AGENT_NAME": "JAN"})
        check(blocked(r) and "row `jan`" in r.stderr and "`github`" in r.stderr, f"P-4: jan github=propose: {r.stderr}")
        check(allowed(run(project, *pr, agent_type="marek-devops")), "P-4: marek-devops github=execute")
        r = run(project, *prod, agent_type="marek-devops")
        check(blocked(r) and "row `marek-devops`" in r.stderr and "`read`" in r.stderr, f"P-4: prod=read: {r.stderr}")

        # P-5: a system neither the agent's row nor `*` names: `read` (an MCP write to slack is blocked, a read is not)
        r = run(project, "mcp__slack__post_message", {"text": "x"}, {"TF_AGENT_NAME": "jan"})
        check(blocked(r) and "default `read`" in r.stderr, f"P-5: no row names slack: {r.stderr}")
        check(allowed(run(project, "mcp__slack__search_messages", {"q": "x"}, {"TF_AGENT_NAME": "jan"})),
              "P-5: a slack read is within the default read")

        # P-6: the agent's own tools are not checked
        check(allowed(run(project, "TodoWrite", {"todos": []})) and allowed(run(project, "Task", {"prompt": "x"})),
              "P-6: own tools")

        # P-7: `none` stops reads too; an empty matrix gives every agent `read` everywhere
        ap.write_copy(project, {**EXAMPLE, "agents": [{"agent": "*", "systems": {"repo": "none"}}]}, "x")
        check(blocked(run(project, "Read", {"file_path": "a"})), "P-7: repo=none blocks a read")
        ap.write_copy(project, {**EXAMPLE, "agents": []}, "x")
        check(blocked(run(project, *edit)) and allowed(run(project, "Glob", {"pattern": "*"})), "P-7: empty matrix = read")

        # P-8: a copy changed by hand (the digest no longer matches) or broken counts as `read` everywhere
        ap.write_copy(project, EXAMPLE, "x")
        path = project / ".tf" / "config" / "permissions.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace('"prod": "none"', '"prod": "execute"'), encoding="utf-8")
        r = run(project, *prod, agent_type="marek-devops")
        check(blocked(r) and "changed after it was fetched" in r.stderr and "tf permissions pull" in r.stderr,
              f"P-8: tampered: {r.stderr}")
        check(allowed(run(project, "Read", {"file_path": "a"})), "P-8: a tampered copy still lets reads through")
        path.write_text("# header\n{not json", encoding="utf-8")
        check(blocked(run(project, *edit)), "P-8: a broken copy blocks an edit")

        # P-9: an `execute` everywhere matrix allows the call without saying "allow": the hook prints nothing on
        # stdout, so autonomy.operations' confirm and guard_bash's questions still apply (the matrix only tightens)
        ap.write_copy(project, {**EXAMPLE, "agents": [{"agent": "*", "systems": {"repo": "execute", "prod": "execute",
                                                                                 "github": "execute"}}]}, "x")
        for name, ti in (bash, prod, pr, ("Bash", {"command": "git push origin main"})):
            r = run(project, name, ti)
            check(allowed(r) and "allow" not in r.stdout, f"P-9: execute, {name}: {r.returncode} {r.stdout!r}")

        # P-10: a hook error never stops the session (bad payload → exit 0)
        r = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True, timeout=30,
                           env={"PATH": os.environ.get("PATH", ""), "CLAUDE_PROJECT_DIR": str(project), "HOME": tmp,
                                **({"PYTHONPATH": str(ROOT / "core" / "hooks")} if HOOK.parent.name != "hooks" else {})})
        check(r.returncode == 0, f"P-10: bad payload: {r.returncode} {r.stderr}")

    # P-11: the mode registers the hook before every tool call, after the kill switch (agents_pause)
    if SETTINGS is not None:
        pre = json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        commands = [a for entry in pre if entry.get("matcher") == "*" for h in entry["hooks"] for a in h.get("args", [])]
        names = [Path(c).name for c in commands]
        check("permissions_guard.py" in names and names.index("agents_pause.py") < names.index("permissions_guard.py"),
              f"P-11: PreToolUse hooks: {names}")

    if fails:
        print(f"✗ {len(fails)}/{total}:")
        for f in fails:
            print("  -", f)
        return 1
    print(f"✓ permissions_guard: {total} checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests of the audit_report.py hook: the agents' actions as `agent-audit-event` records (contract 0.39.0, AN15),
kept in .tf/logs/agent-audit.jsonl and sent in signed batches to pdi's POST /audit/tf."""
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REL_WORK = Path(".claude") / "hooks" / "audit_report.py"
REL_SRC = Path("modes") / "mode-pdi" / "hooks" / "audit_report.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL_WORK).is_file() or (p / REL_SRC).is_file()), None)
HOOK = (ROOT / REL_WORK) if ROOT and (ROOT / REL_WORK).is_file() else ((ROOT / REL_SRC) if ROOT else None)
if HOOK is None:
    raise SystemExit("audit_report.py not found")
FIX = next((p / "modes" / "mode-pdi" / "tests" / "fixtures" / "pdi-contract" for p in Path(__file__).resolve().parents
            if (p / "modes" / "mode-pdi" / "tests" / "fixtures" / "pdi-contract").is_dir()),
           Path(__file__).resolve().parent / "fixtures" / "pdi-contract")
SECRET = "sekret-tf"  # noqa: S105 — test secret
SCHEMA = json.loads((FIX / "agent-audit-event.schema.json").read_text(encoding="utf-8"))


def problems(v, s: dict, at: str = "") -> list[str]:
    """The JSON Schema keywords agent-audit-event.schema.json uses, $ref into $defs included."""
    if "$ref" in s:
        s = {**SCHEMA["$defs"][s["$ref"].rsplit("/", 1)[1]], **{k: x for k, x in s.items() if k != "$ref"}}
    types = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float)}
    t = s.get("type")
    if t and (not isinstance(v, types[t]) or isinstance(v, bool)):
        return [f"{at}: expected {t}"]
    out = []
    if isinstance(v, dict):
        out += [f"{at}: missing {k}" for k in s.get("required", []) if k not in v]
        props = s.get("properties", {})
        if s.get("additionalProperties") is False:
            out += [f"{at}: unknown {k}" for k in v if k not in props]
        for k, sub in props.items():
            if k in v:
                out += problems(v[k], sub, f"{at}.{k}")
    elif isinstance(v, list):
        if len(v) > s.get("maxItems", len(v)):
            out.append(f"{at}: too many items")
        for i, x in enumerate(v):
            out += problems(x, s.get("items", {}), f"{at}[{i}]")
    elif isinstance(v, str):
        if not s.get("minLength", 0) <= len(v) <= s.get("maxLength", len(v)):
            out.append(f"{at}: length")
        if "pattern" in s and not re.search(s["pattern"], v):
            out.append(f"{at}: pattern")
    elif isinstance(v, (int, float)):
        if v < s.get("minimum", v) or v > s.get("maximum", v):
            out.append(f"{at}: range")
    if "enum" in s and v not in s["enum"]:
        out.append(f"{at}: not in enum")
    return out


class Receiver(BaseHTTPRequestHandler):
    got: list = []
    status = 200

    def do_POST(self) -> None:  # noqa: N802 — http.server API
        body = self.rfile.read(int(self.headers["content-length"]))
        ts, sig = self.headers["x-pdi-timestamp"], self.headers["x-pdi-signature"]
        good = "v1=" + hmac.new(SECRET.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
        Receiver.got.append({"path": self.path, "event": self.headers["x-pdi-event"], "signed": sig == good,
                             "body": json.loads(body)})
        self.send_response(Receiver.status)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"accepted": 0}')

    def log_message(self, *args) -> None:  # noqa: D102 — quiet
        pass


def run_hook(project: Path, hook: dict, env: dict, session: str = "abc-123") -> subprocess.CompletedProcess:
    stdin = json.dumps({"session_id": session, "cwd": str(project), **hook})
    full = {"PATH": os.environ.get("PATH", ""), "HOME": str(project), "CLAUDE_PROJECT_DIR": str(project), **env}
    if HOOK.parent.name != "hooks" or not (HOOK.parent / "hook_errors.py").is_file():
        full["PYTHONPATH"] = str(ROOT / "core" / "hooks")   # source tree: the core hooks live apart from the mode's
    return subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, env=full,
                          timeout=30)


def tool(name: str, tool_input: dict, failed: bool = False, **extra) -> dict:
    return {"hook_event_name": "PostToolUseFailure" if failed else "PostToolUse", "tool_name": name,
            "tool_input": tool_input, **extra}


def log(project: Path) -> list[dict]:
    path = project / ".tf" / "logs" / "agent-audit.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def pending(project: Path) -> list[str]:
    path = project / ".tf" / "cache" / "agent-audit" / "pending.jsonl"
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def main() -> int:
    fails: list[str] = []
    total = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    srv = HTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    org = {"PDI_SUITE_ORGANIZATION": "ck-global"}
    send = {**org, "PDI_EVENTS_URL": url, "PDI_TF_SIGNING_SECRET": SECRET}

    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        subprocess.run(["git", "-C", str(project), "config", "user.name", "Ola"], check=True)
        subprocess.run(["git", "-C", str(project), "remote", "add", "origin", "git@github.com:ck-global/ev-platform.git"],
                       check=True)
        edit = tool("Edit", {"file_path": str(project / "src" / "tariff.ts"), "old_string": "SEKRET-STARY",
                             "new_string": "SEKRET-NOWY"})

        # A-1: off without the organization, or with TF_AUDIT_REPORT=0 — nothing written, exit 0
        r1 = run_hook(project, edit, {})
        r2 = run_hook(project, edit, {**org, "TF_AUDIT_REPORT": "0"})
        check(r1.returncode == 0 and r2.returncode == 0 and log(project) == [], f"A-1: off: {log(project)}")

        # A-2: an edit is a `propose` record on the repo, valid against the contract, with no file content
        transcript = project / "t.jsonl"
        transcript.write_text(json.dumps({"type": "assistant", "message": {"model": "claude-test-1"}}) + "\n",
                              encoding="utf-8")
        r = run_hook(project, {**edit, "transcript_path": str(transcript)},
                     {**org, "TF_RUN_CHANGE": "CHG-12", "TF_AI_SYSTEM": "agent-jan", "TF_AGENT_NAME": "jan"})
        rows = log(project)
        rec = rows[0] if rows else {}
        check(r.returncode == 0 and len(rows) == 1, f"A-2: one record: {rows} {r.stderr}")
        check(problems(rec, SCHEMA) == [], f"A-2: valid: {problems(rec, SCHEMA)}")
        check(rec.get("contract_version") == "0.48.0" and rec.get("organization") == "ck-global",
              f"A-2: version and organization: {rec}")
        check(rec.get("action", {}).get("kind") == "propose" and rec["action"].get("tool") == "Edit"
              and rec["action"].get("target") == {"system": "repo", "repo": "ck-global/ev-platform",
                                                  "paths": ["src/tariff.ts"], "files": 1},
              f"A-2: action: {rec.get('action')}")
        check(rec.get("agent") == {"name": "jan", "owner": {"name": "Ola"}}, f"A-2: agent from git: {rec.get('agent')}")
        check(rec.get("model") == {"answered": "claude-test-1"} and rec.get("change") == "CHG-12"
              and rec.get("ai_system") == "agent-jan" and rec.get("run") == "session-abc-123"
              and rec.get("outcome") == "done", f"A-2: model, change, run: {rec}")
        check("SEKRET" not in json.dumps(rows), "A-2: no file content in the record")
        check(len(pending(project)) == 0, "A-2: nothing queued without the pdi address")

        # A-3: a shell command is `execute`, never with the command; a failure is `failed`; a path outside the
        # project is not named; reads and the agent's own tools are not recorded
        before = len(log(project))
        run_hook(project, tool("Bash", {"command": "rm -rf build && echo SEKRET"}, failed=True), org)
        run_hook(project, tool("Write", {"file_path": "/etc/hosts", "content": "x"}), org)
        run_hook(project, tool("Read", {"file_path": str(project / "a.ts")}), org)
        run_hook(project, tool("Grep", {"pattern": "x"}), org)
        run_hook(project, tool("mcp__github__get_issue", {"issue": 1}), org)
        run_hook(project, tool("mcp__github__create_pull_request", {"title": "SEKRET"}), org)
        new = log(project)[before:]
        check([(x["action"]["tool"], x["action"]["kind"], x["outcome"]) for x in new]
              == [("Bash", "execute", "failed"), ("Write", "propose", "done"),
                  ("mcp:github.create_pull_request", "execute", "done")], f"A-3: recorded: {new}")
        check(all(problems(x, SCHEMA) == [] for x in new), f"A-3: valid: {[problems(x, SCHEMA) for x in new]}")
        check("SEKRET" not in json.dumps(new) and "/etc/hosts" not in json.dumps(new) and "rm -rf" not in json.dumps(new),
              f"A-3: no command, content or outside path: {new}")
        check(new[2]["action"]["target"]["system"] == "github", f"A-3: an MCP call's system: {new[2]}")

        # A-4: the owner comes from the tf login session (name and sub), never its token; a subagent is named by its type
        cred = project / "suite.json"
        cred.write_text(json.dumps({"issuer": "https://id.example", "client_id": "tf", "sub": "8a2d-sub",
                                    "name": "Marek", "refresh_token": "TOKEN-XYZ"}), encoding="utf-8")
        cred.chmod(0o600)
        run_hook(project, {**edit, "agent_type": "marek-devops"}, {**org, "TF_SUITE_CREDENTIALS": str(cred)})
        rec = log(project)[-1]
        check(rec["agent"] == {"name": "marek-devops", "owner": {"name": "Marek", "id": "8a2d-sub"}},
              f"A-4: owner from tf login: {rec['agent']}")
        check("TOKEN-XYZ" not in json.dumps(log(project)), "A-4: no token")

        # A-5: with the pdi address the records are queued and Stop sends them, signed, in one batch to /audit/tf
        Receiver.got, Receiver.status = [], 200
        run_hook(project, edit, send)
        run_hook(project, tool("Bash", {"command": "npm test"}), send)
        check(len(pending(project)) == 2 and Receiver.got == [], f"A-5: queued, not sent per tool: {Receiver.got}")
        r = run_hook(project, {"hook_event_name": "Stop"}, send)
        got = Receiver.got
        check(r.returncode == 0 and len(got) == 1 and got[0]["path"] == "/audit/tf" and got[0]["event"] == "agent.audit"
              and got[0]["signed"] and len(got[0]["body"]["records"]) == 2 and list(got[0]["body"]) == ["records"],
              f"A-5: sent: {got}")
        check(pending(project) == [], "A-5: the queue is empty after a 200")

        # A-6: pdi unreachable or failing (5xx) keeps the queue for the next Stop; a refusal (4xx) drops it and logs why
        run_hook(project, edit, send)
        r = run_hook(project, {"hook_event_name": "SessionEnd"}, {**send, "PDI_EVENTS_URL": "http://127.0.0.1:9"})
        check(r.returncode == 0 and len(pending(project)) == 1, f"A-6: unreachable keeps it: {pending(project)}")
        Receiver.got, Receiver.status = [], 503
        run_hook(project, {"hook_event_name": "Stop"}, send)
        check(len(Receiver.got) == 1 and len(pending(project)) == 1, "A-6: 503 keeps it")
        Receiver.got, Receiver.status = [], 400
        run_hook(project, {"hook_event_name": "Stop"}, send)
        errors = project / ".tf" / "logs" / "hook-errors.jsonl"
        check(len(Receiver.got) == 1 and pending(project) == [], "A-6: 400 drops it")
        check(errors.is_file() and "audit_report" in errors.read_text(encoding="utf-8"), "A-6: the refusal is logged")

        # A-7: more than one batch goes in several requests of at most 200 records
        Receiver.got, Receiver.status = [], 200
        queue = project / ".tf" / "cache" / "agent-audit" / "pending.jsonl"
        queue.write_text("".join(json.dumps(dict(log(project)[0], id=f"bulk-record-{i:04d}")) + "\n" for i in range(450)),
                         encoding="utf-8")
        run_hook(project, {"hook_event_name": "Stop"}, send)
        check([len(g["body"]["records"]) for g in Receiver.got] == [200, 200, 50] and pending(project) == [],
              f"A-7: batches: {[len(g['body']['records']) for g in Receiver.got]}")

        # A-8: an https-only address: plain http to another host is refused and the queue is kept
        run_hook(project, edit, send)
        Receiver.got = []
        run_hook(project, {"hook_event_name": "Stop"}, {**send, "PDI_EVENTS_URL": "http://pdi.example"})
        check(Receiver.got == [] and len(pending(project)) == 1, "A-8: http elsewhere refused, queue kept")

        # A-9 (AN16): a command guard_bash counts as touching production is `execute` in the system `prod`, without
        # the repo; any other command stays in `repo` (agent_action.py, the same classification as permissions_guard)
        before = len(log(project))
        run_hook(project, tool("Bash", {"command": "kubectl apply -f deploy.yaml --context prod"}), org)
        run_hook(project, tool("Bash", {"command": "psql -c 'DROP TABLE orders'"}), org)
        run_hook(project, tool("Bash", {"command": "npm test"}), org)
        new = log(project)[before:]
        check([(x["action"]["kind"], x["action"]["target"]["system"]) for x in new]
              == [("execute", "prod"), ("execute", "prod"), ("execute", "repo")], f"A-9: systems: {new}")
        check("repo" not in new[0]["action"]["target"] and new[2]["action"]["target"].get("repo") == "ck-global/ev-platform",
              f"A-9: the repo only on a repo record: {new}")
        check(all(problems(x, SCHEMA) == [] for x in new) and "kubectl" not in json.dumps(new),
              f"A-9: valid, no command: {new}")

    srv.shutdown()
    if fails:
        print(f"✗ {len(fails)}/{total}:")
        for f in fails:
            print("  -", f)
        return 1
    print(f"✓ audit_report: {total} checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())

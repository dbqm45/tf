#!/usr/bin/env python3
"""Tests of pdi_api.py through inbox_sync.py, decision_cache.py, guardian_check.py and decision_hint.py: pdi as a
service (DA4), a fake HTTP pdi."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REL_WORK = Path(".claude") / "hooks" / "pdi_api.py"
REL_SRC = Path("modes") / "mode-pdi" / "hooks" / "pdi_api.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL_WORK).is_file() or (p / REL_SRC).is_file()), None)
HOOKS = ((ROOT / REL_WORK) if ROOT and (ROOT / REL_WORK).is_file() else ((ROOT / REL_SRC) if ROOT else None))
HOOKS = HOOKS.parent if HOOKS else None
RECORD = HOOKS.parent / "skills" / "pdi-decisions" / "scripts" / "decision_record.py" if HOOKS else None
TOKEN = "dummy-suite-token-123"   # noqa: S105 — a fake token

DECISION = {"id": "DEC-41", "statement": "Poprawki przed B2.", "why": "Za mało testów.", "decided_at": "2026-12-07",
            "decided_by": "Ola Test", "kind": "gate", "source_kind": "console", "drafted_by": "human", "answers": []}
DEC_TEXT = ('---\nrecord: "decision"\nid: "DEC-0007"\nstatement: "Kolejka w Postgresie"\nstatus: "recorded"\n---\n\n'
            "# DEC-0007: Kolejka w Postgresie\n")


class FakePdi(BaseHTTPRequestHandler):
    """GET /api/v1/inbox, /decisions/changes, /guardian/pending, POST /hints like pdi.read_api; `answer`: a refusal."""
    calls: list = []
    answer = "ok"

    def log_message(self, *args) -> None:  # noqa: ANN002
        return None

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802 — the suite issuer's token endpoint, for a tf login session; pdi hints
        if self.path.startswith("/api/v1/hints"):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            FakePdi.calls.append((self.path, body, self.headers.get("authorization")))
            if self.headers.get("authorization") != f"Bearer {TOKEN}" or FakePdi.answer == "403":
                return self._send(403, {"error": "You are not a member of acme."})
            hint = {"ref": "DEC-0007", "state": "decided", "kind": "decision"}
            return self._send(200, {"hints": [hint], "count": 1, "text": "pdi — decyzje: DEC-0007 Kolejka w Postgresie"})
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["content-length"])).decode()))
        if form.get("refresh_token") != "login-refresh" or FakePdi.answer == "ended":
            return self._send(400, {"error": "invalid_grant", "error_description": "Offline session not active"})
        return self._send(200, {"access_token": TOKEN, "refresh_token": "login-refresh"})

    def do_GET(self) -> None:  # noqa: N802
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qsl(url.query)
        if url.path == "/realms/suite/.well-known/openid-configuration":
            base = f"http://127.0.0.1:{self.server.server_address[1]}/realms/suite"
            return self._send(200, {"issuer": base, "token_endpoint": f"{base}/token",
                                    "device_authorization_endpoint": f"{base}/device"})
        FakePdi.calls.append((url.path, query, self.headers.get("authorization")))
        if self.headers.get("authorization") != f"Bearer {TOKEN}" or FakePdi.answer == "401":
            return self._send(401, {"error": "The suite access token is not valid for DI Decision."})
        if FakePdi.answer == "403":
            return self._send(403, {"error": "You are not a member of acme."})
        if url.path == "/api/v1/inbox":
            wanted = {v for k, v in query if k == "change"}
            decided = [] if ("since", "2026-12-07T10:00:00Z") in query else [
                {"item": "evt-1", "kind": "gate", "change": "CHG-12", "gate": "B2", "outcome": "changes_requested",
                 "decided_at": "2026-12-07T09:00:00Z", "decision": DECISION}]
            waiting = [{"item": "evt-2", "kind": "gate", "change": "CHG-12", "gate": "B3", "stage": "overdue"},
                       {"item": "evt-9", "kind": "gate", "change": "CHG-99", "gate": "B1", "stage": "new"}]
            return self._send(200, {"now": "2026-12-07T10:00:00Z", "next": "2026-12-07T10:00:00Z", "truncated": False,
                                    "waiting": [w for w in waiting if w["change"] in wanted], "decided": decided})
        if url.path == "/api/v1/decisions/changes":
            row = {"id": "DEC-0007", "statement": "Kolejka w Postgresie", "status": "recorded", "text": DEC_TEXT,
                   "origin": {"app": "pdi"}, "changed_at": "2026-12-07T09:00:00Z"}
            return self._send(200, {"decisions": [row], "next": "2026-12-07T09:00:00Z/DEC-0007", "complete": True})
        if url.path == "/api/v1/guardian/pending":
            signal = {"signal": {"id": "PRB-7", "type": "problem"}, "candidates": [{"decision": "DEC-41"}],
                      "queued_at": "2026-12-06T08:00:00Z", "handled": {}}
            return self._send(200, {"count": 1, "oldest_queued_at": "2026-12-06T08:00:00Z", "stopped": None,
                                    "signals": [signal]})
        return self._send(404, {"error": "not found"})


def run(hook: str, project: Path, env: dict, stdin: str = "") -> subprocess.CompletedProcess:
    stdin = stdin or json.dumps({"hook_event_name": "SessionStart", "session_id": "s-1", "cwd": str(project)})
    full = {"PATH": os.environ.get("PATH", ""), "HOME": str(project), "CLAUDE_PROJECT_DIR": str(project), **env}
    if not (HOOKS / "hook_errors.py").is_file():
        full["PYTHONPATH"] = str(ROOT / "core" / "hooks")   # source tree: the core hooks live apart from the mode's
    return subprocess.run([sys.executable, str(HOOKS / hook)], input=stdin, capture_output=True, text=True, env=full,
                          cwd=project, timeout=60)


def main() -> int:
    if HOOKS is None or RECORD is None or not RECORD.is_file():
        print("✗ nie znaleziono pdi_api.py albo decision_record.py")
        return 1
    fails: list[str] = []
    total = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    server = ThreadingHTTPServer(("127.0.0.1", 0), FakePdi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "sklep"
            project.mkdir()
            subprocess.run(["git", "init", "-q", str(project)], check=True)
            subprocess.run(["git", "-C", str(project), "remote", "add", "origin",
                            "https://github.com/dbqm45/sklep.git"], check=True)
            r = subprocess.run([sys.executable, str(RECORD), "change", "new", "CHG-12", "--author", "ola"],
                               cwd=project, capture_output=True, text=True, timeout=30)
            check(r.returncode == 0, f"A-0: change new {r.stdout}{r.stderr}")
            token_cmd = f"{sys.executable} -c \"print('{TOKEN}')\""
            on = {"PDI_URL": f"{url}/mcp", "TF_PDI_TOKEN_CMD": token_cmd}
            errors = project / ".tf" / "logs" / "hook-errors.jsonl"

            # A-1: without the token command the API is not used (and nothing else is configured: off)
            r = run("inbox_sync.py", project, {"PDI_URL": url})
            check(r.returncode == 0 and not r.stdout and not FakePdi.calls, f"A-1: off {r.stdout} {FakePdi.calls}")

            # A-2: the inbox from the API — bearer token, this repo's changes, /mcp dropped; the decision written back
            r = run("inbox_sync.py", project, on)
            path, query, auth = FakePdi.calls[-1] if FakePdi.calls else ("", [], "")
            check(path == "/api/v1/inbox" and query == [("change", "CHG-12")] and auth == f"Bearer {TOKEN}",
                  f"A-2: request {FakePdi.calls}")
            check("czeka na człowieka 1 — CHG-12 B3" in r.stdout and "Wróciło z pdi 1" in r.stdout,
                  f"A-2: lines {r.stdout}{r.stderr}")
            decisions = (project / "docs" / "project" / "changes" / "CHG-12" / "decisions.md").read_text(
                encoding="utf-8")
            check("## Gate B2: changes_requested" in decisions and "- id: DEC-41" in decisions, "A-2: entry")

            # A-3: the next session asks from the cursor
            run("inbox_sync.py", project, on)
            check(FakePdi.calls[-1][1] == [("since", "2026-12-07T10:00:00Z"), ("change", "CHG-12")],
                  f"A-3: cursor {FakePdi.calls[-1]}")

            # A-4: pdi refuses — the reason in the context, never the token; the session goes on
            for code, reason in (("401", "not valid for DI Decision"), ("403", "not a member of acme")):
                FakePdi.answer = code
                r = run("inbox_sync.py", project, on)
                check(r.returncode == 0 and "nieaktualne" in r.stdout and reason in r.stdout
                      and "TF_PDI_TOKEN_CMD" in r.stdout, f"A-4: {code} {r.stdout}")
            FakePdi.answer = "ok"
            logged = errors.read_text(encoding="utf-8") if errors.is_file() else ""
            check("403" in logged and TOKEN not in logged and TOKEN not in r.stdout + r.stderr, "A-4: no token")

            # A-5: a failing token command or a plain-http remote address: pdi is not asked
            before = len(FakePdi.calls)
            r = run("inbox_sync.py", project, {**on, "TF_PDI_TOKEN_CMD": f"{sys.executable} -c \"exit(4)\""})
            check(r.returncode == 0 and "nieaktualne" in r.stdout and len(FakePdi.calls) == before,
                  f"A-5: token command {r.stdout}")
            r = run("inbox_sync.py", project, {**on, "PDI_URL": "http://pdi.example.test"})
            check("nieaktualne" in r.stdout and len(FakePdi.calls) == before
                  and "must be https" in errors.read_text(encoding="utf-8"), f"A-5: http {r.stdout}")

            # A-6: the suite decision copy from the API
            r = run("decision_cache.py", project, on)
            path, query, _ = FakePdi.calls[-1]
            check(path == "/api/v1/decisions/changes" and query == [("limit", "200")], f"A-6: request {query}")
            copy = project / ".tf" / "cache" / "suite-decisions" / "DEC-0007.md"
            check(copy.is_file() and "kopia z indeksu suity" in copy.read_text(encoding="utf-8")
                  and "1 obowiązująca" in r.stdout, f"A-6: copy {r.stdout}{r.stderr}")
            FakePdi.answer = "401"
            r = run("decision_cache.py", project, on)
            check("nieaktualna" in r.stdout and "not valid for DI Decision" in r.stdout and TOKEN not in r.stdout,
                  f"A-6: refused {r.stdout}")

            # A-7: no TF_PDI_TOKEN_CMD, but a tf login session (S4): the hook asks `.tf/factory/suite_login.py token`
            FakePdi.answer = "ok"
            engine = next((b / "suite_login.py" for b in (ROOT / ".tf" / "factory", ROOT / "core" / "factory")
                           if (b / "suite_login.py").is_file()), None)
            check(engine is not None, "A-7: suite_login.py not found")
            (project / ".tf" / "factory").mkdir(parents=True, exist_ok=True)
            shutil.copy(engine, project / ".tf" / "factory" / "suite_login.py")
            creds = project / ".tf" / "credentials" / "suite.json"   # HOME is the project in run()
            creds.parent.mkdir(parents=True, exist_ok=True)
            creds.parent.chmod(0o700)
            creds.write_text(json.dumps({"issuer": f"{url}/realms/suite", "client_id": "di-agent-factory-cli",
                                         "sub": "person-ola", "name": "Ola Test", "refresh_token": "login-refresh"}),
                             encoding="utf-8")
            creds.chmod(0o600)
            login = {"PDI_URL": url}
            before = len(FakePdi.calls)
            r = run("inbox_sync.py", project, login)
            check(len(FakePdi.calls) > before and FakePdi.calls[-1][2] == f"Bearer {TOKEN}"
                  and "czeka na człowieka" in r.stdout, f"A-7: login {r.stdout}{r.stderr}")
            r = run("decision_cache.py", project, login)
            check(FakePdi.calls[-1][0] == "/api/v1/decisions/changes" and "nieaktualna" not in r.stdout,
                  f"A-7: cache {r.stdout}{r.stderr}")

            # A-8: the session has ended: pdi is not asked, the context says to sign in again, no token anywhere
            FakePdi.answer = "ended"
            before = len(FakePdi.calls)
            r = run("inbox_sync.py", project, login)
            check(len(FakePdi.calls) == before and "tf login" in r.stdout and "zaloguj się ponownie" in r.stdout
                  and "login-refresh" not in r.stdout + r.stderr, f"A-8: {r.stdout}")
            FakePdi.answer = "ok"
            # The command wins over the session when both are there.
            r = run("inbox_sync.py", project, {**login, "TF_PDI_TOKEN_CMD": f"{sys.executable} -c \"exit(4)\""})
            check("nieaktualne" in r.stdout, f"A-8: command first {r.stdout}")

            # A-9: the assumption guardian queue from the API (pdi DM8); a refusal is quiet, only logged
            r = run("guardian_check.py", project, on)
            path, query, auth = FakePdi.calls[-1]
            check(path == "/api/v1/guardian/pending" and query == [] and auth == f"Bearer {TOKEN}",
                  f"A-9: request {FakePdi.calls[-1]}")
            check("1 sygnał czeka na ocenę (najstarszy z 2026-12-06; PRB-7)" in r.stdout, f"A-9: line {r.stdout}")
            FakePdi.answer = "403"
            r = run("guardian_check.py", project, on)
            check(r.returncode == 0 and r.stdout == "" and TOKEN not in r.stderr, f"A-9: refused {r.stdout}")
            FakePdi.answer = "ok"

            # A-10: hints for a prompt (pdi P2) — POST with the prompt in the body, never in the URL; a refusal is quiet
            prompt = {"hook_event_name": "UserPromptSubmit", "prompt": "Przenieśmy kolejkę zadań do Postgresa"}
            r = run("decision_hint.py", project, on, json.dumps(prompt))
            path, body, auth = FakePdi.calls[-1]
            check(path == "/api/v1/hints" and auth == f"Bearer {TOKEN}" and body == {
                "text": prompt["prompt"], "project": "sklep", "source": "hook"}, f"A-10: request {FakePdi.calls[-1]}")
            check("DEC-0007" in r.stdout, f"A-10: lines {r.stdout}{r.stderr}")
            FakePdi.answer = "403"
            r = run("decision_hint.py", project, on, json.dumps(prompt))
            check(r.returncode == 0 and r.stdout == "" and TOKEN not in r.stderr, f"A-10: refused {r.stdout}")
            FakePdi.answer = "ok"
    finally:
        server.shutdown()

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} testów API pdi jako usługi (mode-pdi)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

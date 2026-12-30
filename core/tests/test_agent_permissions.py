#!/usr/bin/env python3
"""tf permissions pull / show (AN16, .tf/factory/agent_permissions.py) against a fake DI Identity on localhost: the
matrix fetched with the tf login token from the issuer's origin, the copy in .tf/config/permissions.yaml (the matrix
unchanged, its digest), 404 removing the copy, refusals and outages keeping it, the level rules (own row → `*` →
read) and `tf update`'s step that says nothing without a session.
python3 .claude/tests/test_agent_permissions.py"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / ".tf" / "factory" / "agent_permissions.py").is_file()
            or (p / "core" / "factory" / "agent_permissions.py").is_file())
ENGINE = (ROOT / ".tf" / "factory" / "agent_permissions.py") if (ROOT / ".tf" / "factory" / "agent_permissions.py").is_file() \
    else ROOT / "core" / "factory" / "agent_permissions.py"
sys.path.insert(0, str(ENGINE.parent))
import agent_permissions as ap  # noqa: E402
import suite_login as sl  # noqa: E402

ACCESS = "access-token-secret"
REFRESH = "refresh-secret"
# the contract's schema and example, once tf's copies of the contract reach 0.45.0 (tools/pdi-contract.json)
FIX = next((p / "modes" / "mode-pdi" / "tests" / "fixtures" / "pdi-contract" for p in Path(__file__).resolve().parents
            if (p / "modes" / "mode-pdi" / "tests" / "fixtures" / "pdi-contract" / "agent-permissions.schema.json")
            .is_file()), None)
MATRIX = {
    "contract_version": "0.45.0", "organization": "ck-global", "updated_at": "2026-12-30T14:20:00Z",
    "updated_by": {"name": "Marek", "id": "sub-marek"},
    "agents": [
        {"agent": "*", "systems": {"repo": "propose", "prod": "none"}, "note": "Every other agent."},
        {"agent": "jan", "owner": {"name": "Marek"}, "systems": {"repo": "execute", "github": "propose"}},
        {"agent": "marek-devops", "systems": {"github": "execute"}},
    ],
}


class Identity(BaseHTTPRequestHandler):
    """Keycloak's discovery and token endpoints and DI Identity's matrix route; `status` picks the answer."""
    base = ""
    status = 200
    body: object = MATRIX
    seen: list = []

    def log_message(self, *args) -> None:  # noqa: ANN002
        return None

    def _send(self, status: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/realms/suite/.well-known/openid-configuration":
            b = f"{Identity.base}/realms/suite"
            return self._send(200, {"issuer": b, "token_endpoint": f"{b}/protocol/openid-connect/token",
                                    "device_authorization_endpoint": f"{b}/protocol/openid-connect/auth/device"})
        if self.path.startswith(ap.PATH):
            Identity.seen.append((self.path, self.headers.get("authorization")))
            return self._send(Identity.status, Identity.body if Identity.status == 200 else {"error": "x"})
        return self._send(404, {})

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers["content-length"]))
        return self._send(200, {"access_token": ACCESS, "refresh_token": REFRESH})


def main() -> int:
    fails: list[str] = []
    total = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    # AP-1: the contract's rules — the example is valid; duplicates, an owner on `*`, bad levels or names are not
    check(ap.matrix_problems(MATRIX) == [], f"AP-1: valid: {ap.matrix_problems(MATRIX)}")
    if FIX is not None:
        example = json.loads((FIX / "agent-permissions.json").read_text(encoding="utf-8"))
        schema = json.loads((FIX / "agent-permissions.schema.json").read_text(encoding="utf-8"))
        check(ap.matrix_problems(example) == [], f"AP-1: the contract's example: {ap.matrix_problems(example)}")
        agent = schema["$defs"]["agent"]
        check(agent["properties"]["agent"]["pattern"] == ap.AGENT.pattern
              and agent["properties"]["systems"]["propertyNames"]["pattern"] == ap.SYSTEM.pattern
              and schema["properties"]["organization"]["pattern"] == ap.ORGANIZATION.pattern
              and tuple(schema["$defs"]["level"]["enum"]) == ap.LEVELS
              and schema["properties"]["agents"]["maxItems"] == ap.MAX_AGENTS
              and agent["properties"]["systems"]["maxProperties"] == ap.MAX_SYSTEMS, "AP-1: patterns as in the schema")
    bad = {**MATRIX, "agents": [{"agent": "Jan", "systems": {}}, {"agent": "*", "owner": {"name": "x"}, "systems": {}},
                                {"agent": "ola", "systems": {"Repo": "all"}}, {"agent": "ola", "systems": {}}]}
    text = " | ".join(ap.matrix_problems(bad))
    for needle in ("agents[0].agent", "agents[1].owner", "'Repo'", "'all'", "ola twice"):
        check(needle in text, f"AP-1: {needle} not in {text}")
    check(ap.matrix_problems(MATRIX, "other") == ["organization: ck-global, not other"], "AP-1: another organization")

    # AP-2: the level: the agent's row (without case), else `*`, else read — as DI Identity's levelFor
    check(ap.decide(MATRIX, "JAN", "repo") == ("execute", "jan"), "AP-2: own row")
    check(ap.decide(MATRIX, "jan", "prod") == ("none", "*"), "AP-2: a system the row does not name → `*`")
    check(ap.decide(MATRIX, "kuba", "repo") == ("propose", "*"), "AP-2: no row → `*`")
    check(ap.decide(MATRIX, "marek-devops", "jira") == ("read", None), "AP-2: neither → read")
    check(ap.level_for({"agents": []}, "x", "repo") == "read", "AP-2: empty matrix → read")

    with tempfile.TemporaryDirectory() as tmp:
        project, home = Path(tmp) / "project", Path(tmp) / "home"
        project.mkdir()

        # AP-3: no copy → nothing is blocked; a copy → blocked above the level, with the row; within it → None
        check(ap.check(project, "kuba", "prod", "execute") is None, "AP-3: no copy")
        ap.write_copy(project, MATRIX, "https://id/x")
        why = ap.check(project, "kuba", "prod", "execute") or ""
        check("`*` row" in why and "`none`" in why and "ck-global" in why, f"AP-3: blocked: {why}")
        check(ap.check(project, "jan", "repo", "execute") is None, "AP-3: within the level")
        check(ap.check(project, "jan", "repo", "nonsense") is None, "AP-3: an unknown kind is not checked")

        # AP-4: the copy is the matrix unchanged with its digest; editing it makes it untrusted (read everywhere)
        path = project / ".tf" / "config" / "permissions.yaml"
        text = path.read_text(encoding="utf-8")
        body, broken = ap.read_copy(project)
        check(text.startswith("#") and broken is None and body["matrix"] == MATRIX and body["sha256"] == ap.digest(MATRIX),
              f"AP-4: copy: {broken} {text[:200]}")
        path.write_text(text.replace('"none"', '"execute"'), encoding="utf-8")
        why = ap.check(project, "kuba", "prod", "execute") or ""
        check("changed after it was fetched" in why and ap.check(project, "kuba", "repo", "read") is None,
              f"AP-4: tampered: {why}")

        server = ThreadingHTTPServer(("127.0.0.1", 0), Identity)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        Identity.base = f"http://127.0.0.1:{server.server_address[1]}"
        issuer = f"{Identity.base}/realms/suite"
        try:
            def cli(*args: str, **extra: str) -> subprocess.CompletedProcess:
                env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "CLAUDE_PROJECT_DIR": str(project), **extra}
                return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, env=env,
                                      timeout=60)

            # AP-5: usage, no organization, a bad alias, not signed in (exit 3, the previous copy stays)
            path.unlink()
            check(cli("pull", "--x").returncode == 2 and cli().returncode == 2, "AP-5: usage")
            r = cli("pull")
            check(r.returncode == 2 and "--organization" in r.stderr, f"AP-5: no organization: {r.stderr}")
            check(cli("pull", "--organization", "Bad_Org").returncode == 2, "AP-5: bad alias")
            r = cli("pull", PDI_SUITE_ORGANIZATION="ck-global")
            check(r.returncode == 3 and "tf login" in r.stderr, f"AP-5: not signed in: {r.returncode} {r.stderr}")
            check(ap.after_update(project, {"HOME": str(home), "PDI_SUITE_ORGANIZATION": "ck-global"}) is None,
                  "AP-5: tf update says nothing without a session")

            sl.save(sl.Session(issuer, "di-agent-factory-cli", "person-ola", "Ola", REFRESH), {"HOME": str(home)})

            # AP-6: pull — the token as a bearer to the issuer's origin, the organization in the query; the copy written;
            # the token never printed; the execute grants named
            r = cli("pull", "--organization", "ck-global")
            check(r.returncode == 0 and "3 row(s)" in r.stdout and "jan@repo" in r.stdout and "marek-devops@github" in r.stdout,
                  f"AP-6: pull: {r.returncode} {r.stdout} {r.stderr}")
            p, auth = Identity.seen[-1]
            check(urllib.parse.urlsplit(p).path == ap.PATH and urllib.parse.parse_qs(urllib.parse.urlsplit(p).query)
                  == {"organization": ["ck-global"]} and auth == f"Bearer {ACCESS}", f"AP-6: request {Identity.seen[-1]}")
            body, broken = ap.read_copy(project)
            check(broken is None and body["matrix"] == MATRIX and body["source"].startswith(Identity.base + ap.PATH),
                  f"AP-6: copy {broken}")
            check(ACCESS not in r.stdout + r.stderr and REFRESH not in path.read_text(encoding="utf-8")
                  and ACCESS not in path.read_text(encoding="utf-8"), "AP-6: no token printed or written")

            # AP-7: show lists the rows; the organization then comes from the copy
            r = cli("show")
            check(r.returncode == 0 and "ck-global" in r.stdout and "jan: repo=execute, github=propose" in r.stdout,
                  f"AP-7: show {r.stdout}")
            check(cli("pull").returncode == 0 and Identity.seen[-1][0].endswith("organization=ck-global"),
                  "AP-7: organization from the copy")

            # AP-8: refusals and a bad answer keep the previous copy (exit 1)
            for status, needle in ((403, "not a member"), (401, "audience"), (500, "HTTP 500")):
                Identity.status = status
                r = cli("pull")
                check(r.returncode == 1 and needle in r.stderr and "previous copy stays" in r.stderr and path.is_file(),
                      f"AP-8: {status}: {r.stderr}")
            Identity.status, Identity.body = 200, {**MATRIX, "organization": "other-org"}
            r = cli("pull")
            check(r.returncode == 1 and "does not follow the contract" in r.stderr and ap.read_copy(project)[0]["matrix"]
                  == MATRIX, f"AP-8: another organization's matrix: {r.stderr}")
            Identity.body = MATRIX

            # AP-9: tf update's step pulls with a session and an organization, in one line
            line = ap.after_update(project, {"HOME": str(home)})
            check(line is not None and line.startswith("✓ Agent permissions of ck-global"), f"AP-9: after update {line}")

            # AP-10: no matrix in DI Identity (404) removes the copy: every agent as before AN16
            Identity.status = 404
            r = cli("pull")
            check(r.returncode == 0 and "as before AN16" in r.stdout and "removed" in r.stdout and not path.exists(),
                  f"AP-10: 404: {r.stdout} {r.stderr}")
            r = cli("show")
            check(r.returncode == 0 and "No copy" in r.stdout, f"AP-10: show without a copy {r.stdout}")
            Identity.status = 200
        finally:
            server.shutdown()

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tf permissions checks")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

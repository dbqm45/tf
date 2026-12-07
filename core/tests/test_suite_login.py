#!/usr/bin/env python3
"""tf login / whoami / token / logout (S4, .tf/factory/suite_login.py) against a fake suite issuer on localhost: the
device code with PKCE, slow_down, a declined and an expired code, the session file (0600, never a token in the output),
refresh with a rotated refresh token, an ended session (exit 3), logout with revocation.
python3 .claude/tests/test_suite_login.py"""
import base64
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / ".tf" / "factory" / "suite_login.py").is_file() or (p / "core" / "factory" / "suite_login.py").is_file())
ENGINE = (ROOT / ".tf" / "factory" / "suite_login.py") if (ROOT / ".tf" / "factory" / "suite_login.py").is_file() \
    else ROOT / "core" / "factory" / "suite_login.py"
sys.path.insert(0, str(ENGINE.parent))
import suite_login as sl  # noqa: E402

REFRESH_1 = "refresh-one-secret"
REFRESH_2 = "refresh-two-secret"
ACCESS = "access-token-secret"


def jwt(claims: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


class Issuer(BaseHTTPRequestHandler):
    """Keycloak's endpoints for the device grant, as the suite realm answers them; `mode` picks an outcome."""
    base = ""
    mode = "ok"
    polls = 0
    calls: list = []
    challenge = ""
    revoked: list = []
    refresh_ok = {REFRESH_1, REFRESH_2}

    def log_message(self, *args) -> None:  # noqa: ANN002
        return None

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/realms/suite/.well-known/openid-configuration":
            b = f"{Issuer.base}/realms/suite"
            return self._send(200, {"issuer": b, "token_endpoint": f"{b}/protocol/openid-connect/token",
                                    "device_authorization_endpoint": f"{b}/protocol/openid-connect/auth/device",
                                    "revocation_endpoint": f"{b}/protocol/openid-connect/revoke"})
        return self._send(404, {})

    def do_POST(self) -> None:  # noqa: N802
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["content-length"])).decode()))
        Issuer.calls.append((self.path, form))
        issuer = f"{Issuer.base}/realms/suite"
        id_token = jwt({"iss": issuer, "aud": "di-agent-factory-cli", "sub": "person-ola", "name": "Ola Test",
                        "exp": int(time.time()) + 300})
        if self.path.endswith("/auth/device"):
            Issuer.challenge = form.get("code_challenge", "")
            return self._send(200, {"device_code": "dev-1", "user_code": "ABCD-EFGH", "expires_in": 600, "interval": 1,
                                    "verification_uri": f"{issuer}/device",
                                    "verification_uri_complete": f"{issuer}/device?user_code=ABCD-EFGH"})
        if self.path.endswith("/revoke"):
            Issuer.revoked.append(form.get("token"))
            return self._send(200, {})
        if form.get("grant_type") == sl.DEVICE_GRANT:
            verifier = form.get("code_verifier", "")
            digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            if digest != Issuer.challenge:
                return self._send(400, {"error": "invalid_grant", "error_description": "PKCE verification failed"})
            Issuer.polls += 1
            if Issuer.mode in ("denied", "expired"):
                return self._send(400, {"error": "access_denied" if Issuer.mode == "denied" else "expired_token"})
            if Issuer.polls == 1:
                return self._send(400, {"error": "authorization_pending"})
            return self._send(200, {"access_token": ACCESS, "refresh_token": REFRESH_1, "id_token": id_token})
        if form.get("grant_type") == "refresh_token":
            if form.get("refresh_token") not in Issuer.refresh_ok:
                return self._send(400, {"error": "invalid_grant", "error_description": "Offline session not active"})
            return self._send(200, {"access_token": ACCESS, "refresh_token": REFRESH_2})
        return self._send(400, {"error": "unsupported_grant_type"})


def main() -> int:
    fails: list[str] = []
    total = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Issuer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Issuer.base = f"http://127.0.0.1:{server.server_address[1]}"
    issuer = f"{Issuer.base}/realms/suite"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            creds = home / ".tf" / "credentials" / "suite.json"

            def cli(*args: str, **extra: str) -> subprocess.CompletedProcess:
                env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), **extra}
                return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, env=env,
                                      timeout=60)

            # L-1: the issuer must be https (http only for localhost); without one, tf login asks for it
            for bad in ("http://id.example.com/realms/suite", "https://id.example.com/realms/suite?x=1", "id.example.com"):
                try:
                    sl.issuer_url(bad)
                    check(False, f"L-1: {bad} accepted")
                except sl.LoginError:
                    check(True, "")
            r = cli("login")
            check(r.returncode == 2 and "--issuer" in r.stderr, f"L-1: no issuer {r.returncode} {r.stderr}")

            # L-2: tf login — the code and address printed, PKCE checked by the issuer, the session saved 0600
            r = cli("login", "--issuer", issuer + "/")
            check(r.returncode == 0, f"L-2: login {r.returncode} {r.stdout} {r.stderr}")
            check("ABCD-EFGH" in r.stdout and f"{issuer}/device" in r.stdout and "Ola Test" in r.stdout,
                  f"L-2: output {r.stdout}")
            device = [f for p, f in Issuer.calls if p.endswith("/auth/device")]
            check(bool(device) and device[-1]["client_id"] == "di-agent-factory-cli"
                  and device[-1]["scope"] == "openid organization:* offline_access"
                  and device[-1]["code_challenge_method"] == "S256", f"L-2: device request {device}")
            check(creds.is_file() and stat.S_IMODE(creds.stat().st_mode) == 0o600
                  and stat.S_IMODE(creds.parent.stat().st_mode) == 0o700, "L-2: file modes")
            saved = json.loads(creds.read_text(encoding="utf-8"))
            check(saved == {"issuer": issuer, "client_id": "di-agent-factory-cli", "sub": "person-ola", "name": "Ola Test",
                            "refresh_token": REFRESH_1}, f"L-2: saved {saved}")
            check(all(s not in r.stdout + r.stderr for s in (REFRESH_1, ACCESS)), "L-2: a token in the output")

            # L-3: tf token — a fresh access token on stdout; the rotated refresh token saved
            r = cli("token")
            check(r.returncode == 0 and r.stdout.strip() == ACCESS, f"L-3: token {r.returncode} {r.stdout} {r.stderr}")
            check(json.loads(creds.read_text(encoding="utf-8"))["refresh_token"] == REFRESH_2, "L-3: rotation not saved")

            # L-4: tf whoami — the name and issuer, never a token
            r = cli("whoami")
            check(r.returncode == 0 and "Ola Test" in r.stdout and issuer in r.stdout
                  and ACCESS not in r.stdout + r.stderr, f"L-4: whoami {r.stdout} {r.stderr}")

            # L-5: an ended session (the issuer no longer accepts the refresh token): exit 3 with what to do
            Issuer.refresh_ok = set()
            for cmd in ("token", "whoami"):
                r = cli(cmd)
                check(r.returncode == 3 and "tf login" in r.stderr and not r.stdout.strip()
                      and REFRESH_2 not in r.stderr, f"L-5: {cmd} {r.returncode} {r.stdout} {r.stderr}")
            Issuer.refresh_ok = {REFRESH_1, REFRESH_2}

            # L-6: a session file others can read is refused, not used
            creds.chmod(0o644)
            r = cli("token")
            check(r.returncode == 1 and "read by others" in r.stderr and not r.stdout.strip(), f"L-6: {r.stderr}")
            creds.chmod(0o600)

            # L-7: tf logout — revoked at the issuer and deleted; a second logout says so
            r = cli("logout")
            check(r.returncode == 0 and "Signed out" in r.stdout and Issuer.revoked[-1:] == [REFRESH_2]
                  and not creds.exists(), f"L-7: logout {r.stdout} {Issuer.revoked}")
            r = cli("logout")
            check(r.returncode == 0 and "Not signed in" in r.stdout, f"L-7: again {r.stdout}")
            r = cli("token")
            check(r.returncode == 3 and "tf login" in r.stderr, f"L-7: token after logout {r.stderr}")

            # L-8: TF_SUITE_ISSUER and TF_SUITE_CREDENTIALS; a declined and an expired code end with a reason
            other = home / "elsewhere" / "s.json"
            Issuer.polls = 0
            r = cli("login", TF_SUITE_ISSUER=issuer, TF_SUITE_CREDENTIALS=str(other))
            check(r.returncode == 0 and other.is_file(), f"L-8: env {r.stdout} {r.stderr}")
            for mode, reason in (("denied", "declined"), ("expired", "expired")):
                Issuer.mode, Issuer.polls = mode, 0
                r = cli("login", "--issuer", issuer)
                check(r.returncode == 1 and reason in r.stderr, f"L-8: {mode} {r.stderr}")
            Issuer.mode = "ok"

            # L-9: slow_down makes the poll wait longer (RFC 8628 3.5); an ID token for another client is refused
            waits: list[float] = []
            answers = iter([(400, {"error": "slow_down"}), (400, {"error": "authorization_pending"}),
                            (200, {"refresh_token": "r", "id_token": jwt({"iss": issuer, "aud": "other", "sub": "x",
                                                                          "exp": time.time() + 60})})])

            def http(url: str, form: dict | None) -> tuple[int, dict]:
                return next(answers)

            code = sl.DeviceCode("d", "U", f"{issuer}/device", None, 600, 2, "v")
            try:
                sl.wait(issuer, {"token": f"{issuer}/token"}, code, http=http, sleep=waits.append)
                check(False, "L-9: an ID token for another client accepted")
            except sl.LoginError as e:
                check("not from this issuer for tf" in str(e), f"L-9: {e}")
            check(waits == [2, 7, 7], f"L-9: waits {waits}")

            # L-10: the issuer's endpoints must be at its own address
            def foreign(url: str, form: dict | None) -> tuple[int, dict]:
                return 200, {"issuer": issuer, "token_endpoint": "https://evil.example/token",
                             "device_authorization_endpoint": f"{issuer}/device"}
            try:
                sl.discover(issuer, foreign)
                check(False, "L-10: a foreign token endpoint accepted")
            except sl.LoginError:
                check(True, "")
    finally:
        server.shutdown()

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tf login checks")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

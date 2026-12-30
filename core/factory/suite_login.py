#!/usr/bin/env python3
"""
tf login — sign a person in to DI Suite on their own computer (S4, plan docs/plans/2026-12-01-suite-etap-1.md).

  tf login [--issuer https://id.example.com/realms/suite]   # device code: open the address, type the code, sign in
  tf whoami                                                  # who is signed in (asks the identity service)
  tf token                                                   # a fresh access token on stdout, for scripts and hooks
  tf logout                                                  # end the session at the identity service, delete it here

The OAuth 2.0 Device Authorization Grant (RFC 8628) with PKCE S256, public client `di-agent-factory-cli` of DI
Identity (dbqm45/di-identity): the command prints a short code, the person confirms it in any browser (their
organization's sign-in, no password here) and the command polls the token endpoint until they do. It works over SSH
and needs no local web server. The token goes only to suite services that accept this client: DI Decision (pdi's read
API: the inbox and the suite decision copy of mode-pdi), DI Identity (`tf permissions pull`) and DI Definition (a
story's accepted comment findings, `story_findings.py`); the session is an offline one, ending after 24 h without use
and after 14 days at most.

What is kept, in `~/.tf/credentials/suite.json` (directory 0700, file 0600; `TF_SUITE_CREDENTIALS` overrides the
path), never in a repository: the issuer, the client id, the person's `sub` and name, and the refresh token. Neither
token is ever printed except by `tf token`, which prints only the access token. The issuer comes from `--issuer`,
`TF_SUITE_ISSUER` or the saved session; https only (http for localhost). Standard library only.

Exit codes: 0 ok; 1 a failure (network, the identity service's answer); 2 usage; 3 not signed in or the session
ended: `tf login` again.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

os.environ.setdefault("PYTHONUTF8", "1")  # child processes also write and read UTF-8

CLIENT_ID = "di-agent-factory-cli"
SCOPE = "openid organization:* offline_access"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
TIMEOUT_S = 10
DEFAULT_INTERVAL_S = 5
SLOW_DOWN_S = 5          # RFC 8628 3.5: after slow_down wait this much longer between polls
CLOCK_SKEW_S = 60
MAX_ANSWER = 1_000_000
MAX_NAME = 200


class LoginError(Exception):
    """Signing in, refreshing or reading the session failed; the message says why (never a token)."""


class NotSignedIn(LoginError):
    """No session, or the identity service no longer accepts it: `tf login` again."""


@dataclass
class Session:
    issuer: str
    client_id: str
    sub: str
    name: str
    refresh_token: str = field(repr=False)


# --- addresses and the session file ---

def issuer_url(text: str) -> str:
    """The issuer address: https (http only for localhost), no query or fragment, no trailing slash."""
    url = (text or "").strip().rstrip("/")
    parts = urllib.parse.urlsplit(url)
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS)):
        raise LoginError("the suite issuer must be https:// (http only for localhost), e.g. "
                         "https://id.example.com/realms/suite")
    if parts.query or parts.fragment or parts.username or parts.password:
        raise LoginError("the suite issuer is an address alone, e.g. https://id.example.com/realms/suite")
    return url


def session_path(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    own = (env.get("TF_SUITE_CREDENTIALS") or "").strip()
    return Path(own).expanduser() if own else Path(env.get("HOME") or Path.home()) / ".tf" / "credentials" / "suite.json"


def load(env: dict[str, str] | None = None) -> Session | None:
    """The saved session, or None. A file another user can read is refused rather than used."""
    path = session_path(env)
    if not path.is_file():
        return None
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise LoginError(f"{path} can be read by others: delete it and run tf login again")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Session(issuer=issuer_url(data["issuer"]), client_id=str(data["client_id"]), sub=str(data["sub"]),
                       name=str(data.get("name") or ""), refresh_token=str(data["refresh_token"]))
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise LoginError(f"{path} is not a tf login session ({type(e).__name__}): delete it and run tf login") from None


def save(session: Session, env: dict[str, str] | None = None) -> Path:
    """Write the session atomically: directory 0700, file 0600."""
    path = session_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(path.parent, 0o700)
    data = {"issuer": session.issuer, "client_id": session.client_id, "sub": session.sub, "name": session.name,
            "refresh_token": session.refresh_token}
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".suite-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        if os.name == "posix":
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def delete(env: dict[str, str] | None = None) -> bool:
    path = session_path(env)
    if path.is_file():
        path.unlink()
        return True
    return False


# --- HTTP ---

def _request(url: str, form: dict[str, str] | None = None) -> tuple[int, dict[str, Any]]:
    """GET (form None) or POST a form; the status and the JSON object (empty when the answer is not one)."""
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request(url, data=data, headers={"accept": "application/json", "user-agent": "tf-login"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 — https checked in issuer_url
            status, body = resp.status, resp.read(MAX_ANSWER)
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read(MAX_ANSWER)
    except (urllib.error.URLError, OSError) as e:
        raise LoginError(f"the identity service did not answer ({getattr(e, 'reason', e)})") from None
    try:
        answer = json.loads(body)
    except ValueError:
        answer = {}
    return status, answer if isinstance(answer, dict) else {}


Http = Callable[[str, "dict[str, str] | None"], "tuple[int, dict[str, Any]]"]


def _same_origin(value: object, issuer: str, what: str) -> str:
    if not isinstance(value, str) or not value.startswith(urllib.parse.urlsplit(issuer)._replace(path="", query="",
                                                                                                    fragment="").geturl() + "/"):
        raise LoginError(f"the identity service gave no {what} at its own address")
    return value


def discover(issuer: str, http: Http = _request) -> dict[str, str]:
    status, meta = http(f"{issuer}/.well-known/openid-configuration", None)
    if status != 200 or meta.get("issuer") != issuer:
        raise LoginError(f"{issuer} is not a suite issuer (HTTP {status})")
    endpoints = {"token": _same_origin(meta.get("token_endpoint"), issuer, "token endpoint"),
                 "device": _same_origin(meta.get("device_authorization_endpoint"), issuer, "device sign-in")}
    revoke = meta.get("revocation_endpoint")
    if isinstance(revoke, str):
        endpoints["revoke"] = _same_origin(revoke, issuer, "revocation endpoint")
    return endpoints


def _oauth_error(body: dict[str, Any]) -> str:
    code = str(body.get("error") or "")[:60]
    text = " ".join(str(body.get("error_description") or "").split())[:200]
    return f"{code}: {text}" if text else (code or "no reason given")


def _claims(jwt: object) -> dict[str, Any]:
    """The payload of a JWT the token endpoint just gave over TLS (OpenID Connect Core 3.1.3.7: read, not verified)."""
    try:
        payload = str(jwt).split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        raise LoginError("the identity service gave no readable ID token") from None
    if not isinstance(data, dict):
        raise LoginError("the identity service gave no readable ID token")
    return data


def _session(issuer: str, client_id: str, body: dict[str, Any], now: float, refresh_token: str | None = None) -> Session:
    claims = _claims(body.get("id_token"))
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if claims.get("iss") != issuer or client_id not in auds:
        raise LoginError("the ID token is not from this issuer for tf")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] + CLOCK_SKEW_S < now:
        raise LoginError("the ID token has expired")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise LoginError("the ID token names no person")
    name = claims.get("name") or claims.get("preferred_username") or sub
    token = body.get("refresh_token") or refresh_token
    if not isinstance(token, str) or not token:
        raise LoginError("the identity service gave no refresh token")
    return Session(issuer=issuer, client_id=client_id, sub=sub, name=str(name)[:MAX_NAME], refresh_token=token)


# --- the flows ---

@dataclass
class DeviceCode:
    device_code: str = field(repr=False)
    user_code: str
    verification_uri: str
    verification_uri_complete: str | None
    expires_in: int
    interval: int
    verifier: str = field(repr=False)


def start(issuer: str, client_id: str = CLIENT_ID, http: Http = _request) -> tuple[dict[str, str], DeviceCode]:
    endpoints = discover(issuer, http)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    status, body = http(endpoints["device"], {"client_id": client_id, "scope": SCOPE, "code_challenge": challenge,
                                              "code_challenge_method": "S256"})
    if status != 200:
        raise LoginError(f"the identity service refused the sign-in (HTTP {status}, {_oauth_error(body)})")
    try:
        code = DeviceCode(device_code=str(body["device_code"]), user_code=str(body["user_code"]),
                          verification_uri=_same_origin(body["verification_uri"], issuer, "sign-in page"),
                          verification_uri_complete=(_same_origin(body["verification_uri_complete"], issuer,
                                                                  "sign-in page")
                                                     if body.get("verification_uri_complete") else None),
                          expires_in=int(body.get("expires_in") or 600),
                          interval=max(1, int(body.get("interval") or DEFAULT_INTERVAL_S)), verifier=verifier)
    except (KeyError, TypeError, ValueError):
        raise LoginError("the identity service gave no device code") from None
    return endpoints, code


def wait(issuer: str, endpoints: dict[str, str], code: DeviceCode, client_id: str = CLIENT_ID, http: Http = _request,
         sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time) -> Session:
    deadline = clock() + code.expires_in
    interval = code.interval
    while True:
        sleep(interval)
        if clock() > deadline:
            raise LoginError("the code expired before the sign-in: run tf login again")
        status, body = http(endpoints["token"], {"grant_type": DEVICE_GRANT, "client_id": client_id,
                                                 "device_code": code.device_code, "code_verifier": code.verifier})
        if status == 200:
            return _session(issuer, client_id, body, clock())
        error = body.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += SLOW_DOWN_S
            continue
        if error == "access_denied":
            raise LoginError("the sign-in was declined in the browser")
        if error == "expired_token":
            raise LoginError("the code expired before the sign-in: run tf login again")
        raise LoginError(f"the sign-in failed (HTTP {status}, {_oauth_error(body)})")


def refresh(session: Session, http: Http = _request, clock: Callable[[], float] = time.time) -> tuple[Session, str]:
    """A fresh access token; the identity service may rotate the refresh token, so the new session must be saved."""
    endpoints = discover(session.issuer, http)
    status, body = http(endpoints["token"], {"grant_type": "refresh_token", "client_id": session.client_id,
                                             "refresh_token": session.refresh_token})
    if status != 200:
        if body.get("error") == "invalid_grant":
            raise NotSignedIn("the tf login session has ended: run tf login again")
        raise LoginError(f"the identity service refused the refresh (HTTP {status}, {_oauth_error(body)})")
    access = body.get("access_token")
    if not isinstance(access, str) or not access:
        raise LoginError("the identity service gave no access token")
    renewed = _session(session.issuer, session.client_id, body, clock(), session.refresh_token) \
        if body.get("id_token") else Session(session.issuer, session.client_id, session.sub, session.name,
                                             str(body.get("refresh_token") or session.refresh_token))
    if renewed.sub != session.sub:
        raise LoginError("the identity service answered for another person: run tf login again")
    return renewed, access


def revoke(session: Session, http: Http = _request) -> bool:
    try:
        endpoints = discover(session.issuer, http)
        if "revoke" not in endpoints:
            return False
        status, _ = http(endpoints["revoke"], {"client_id": session.client_id, "token": session.refresh_token,
                                               "token_type_hint": "refresh_token"})
        return status == 200
    except LoginError:
        return False


def access_token(env: dict[str, str] | None = None, http: Http = _request) -> str:
    """A fresh access token from the saved session (saved again with a rotated refresh token)."""
    session = load(env)
    if session is None:
        raise NotSignedIn("not signed in to DI Suite: run tf login")
    renewed, access = refresh(session, http)
    if renewed.refresh_token != session.refresh_token or renewed.name != session.name:
        save(renewed, env)
    return access


# --- the commands ---

def cmd_login(args: list[str], env: dict[str, str], http: Http = _request, sleep: Callable[[float], None] = time.sleep) -> int:
    issuer = None
    if args[:1] == ["--issuer"] and len(args) == 2:
        issuer = args[1]
    elif args:
        print("✗ Usage: tf login [--issuer https://id.example.com/realms/suite]", file=sys.stderr)
        return 2
    try:
        if not issuer:
            issuer = (env.get("TF_SUITE_ISSUER") or "").strip()
        if not issuer:
            saved = load(env)
            issuer = saved.issuer if saved else ""
        if not issuer:
            print("✗ Which suite? tf login --issuer https://id.<your domain>/realms/suite (or TF_SUITE_ISSUER)",
                  file=sys.stderr)
            return 2
        issuer = issuer_url(issuer)
        endpoints, code = start(issuer, http=http)
        print(f"Open {code.verification_uri} in a browser and type the code {code.user_code}")
        if code.verification_uri_complete:
            print(f"  (or open {code.verification_uri_complete})")
        print(f"Waiting for the sign-in (the code is valid for {code.expires_in // 60} min)…", flush=True)
        session = wait(issuer, endpoints, code, http=http, sleep=sleep)
        path = save(session, env)
    except LoginError as e:
        print(f"✗ tf login: {e}", file=sys.stderr)
        return 1
    print(f"✓ Signed in to DI Suite as {session.name} ({issuer}); session in {path}")
    return 0


def cmd_whoami(env: dict[str, str], http: Http = _request) -> int:
    try:
        session = load(env)
        if session is None:
            raise NotSignedIn("not signed in to DI Suite: run tf login")
        renewed, _ = refresh(session, http)
        if renewed.refresh_token != session.refresh_token or renewed.name != session.name:
            save(renewed, env)
    except NotSignedIn as e:
        print(f"✗ {e}", file=sys.stderr)
        return 3
    except LoginError as e:
        print(f"✗ tf whoami: {e}", file=sys.stderr)
        return 1
    print(f"{renewed.name} — DI Suite {renewed.issuer}")
    return 0


def cmd_token(env: dict[str, str], http: Http = _request) -> int:
    try:
        print(access_token(env, http))
    except NotSignedIn as e:
        print(f"✗ {e}", file=sys.stderr)
        return 3
    except LoginError as e:
        print(f"✗ tf token: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_logout(env: dict[str, str], http: Http = _request) -> int:
    try:
        session = load(env)
    except LoginError:
        session = None
    ended = revoke(session, http) if session else False
    removed = delete(env)
    if not removed:
        print("Not signed in to DI Suite.")
    elif ended:
        print("✓ Signed out: the session ended at the identity service and was deleted here.")
    else:
        print("✓ Signed out here; the identity service could not be told (the session ends on its own).")
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    env = dict(os.environ)
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "login":
        return cmd_login(rest, env)
    if cmd in ("whoami", "token", "logout") and not rest:
        return {"whoami": cmd_whoami, "token": cmd_token, "logout": cmd_logout}[cmd](env)
    print("✗ Usage: tf login [--issuer <url>] | tf whoami | tf token | tf logout", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

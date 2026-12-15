#!/usr/bin/env python3
"""
Read API of pdi as a service (DA4 step 3, pdi docs/plan-da4-konsola-uslugi.md) for inbox_sync.py and decision_cache.py.
Not a hook itself: the two hooks import it from the same directory.

PDI_URL is the address of the remote pdi MCP (`pdi-mcp --http`, e.g. https://mcp.example.com; a trailing /mcp is
dropped); the hooks read GET <PDI_URL>/api/v1/inbox and /api/v1/decisions/changes, which answer like
`pdi-records inbox` and `pdi-records changes`. The suite access token comes from TF_PDI_TOKEN_CMD, a command that prints
it (e.g. an agent's client credentials script), or else from the person's `tf login` session (S4:
`.tf/factory/suite_login.py token`, the session in ~/.tf/credentials/suite.json): run once per refresh, so a
short-lived token is fresh. PDI_URL and one of the two must be there; without them the hooks keep the local
`pdi-records` command. https only (http for localhost). The token never goes into output, logs or error messages.
Standard library only.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_TIMEOUT_S = 5
LOGIN_TIMEOUT_S = 12      # `tf token` asks the identity service (discovery and a refresh)
MAX_RESPONSE = 5_000_000
LOCAL = ("localhost", "127.0.0.1", "::1")


class Refused(RuntimeError):
    """pdi answered 401 or 403, or the tf login session has ended: the reason is for the person, not an outage."""


def login_engine(env: dict[str, str]) -> Path | None:
    """The project's `.tf/factory/suite_login.py` when a `tf login` session is saved, else None."""
    own = (env.get("TF_SUITE_CREDENTIALS") or "").strip()
    session = Path(own).expanduser() if own else Path(env.get("HOME") or Path.home()) / ".tf" / "credentials" / "suite.json"
    if not session.is_file():
        return None
    for base in (env.get("CLAUDE_PROJECT_DIR"), os.getcwd()):
        engine = Path(base) / ".tf" / "factory" / "suite_login.py" if base else None
        if engine and engine.is_file():
            return engine
    return None


def token_source(env: dict[str, str]) -> str | None:
    """`command` (TF_PDI_TOKEN_CMD), `login` (the tf login session) or None."""
    if (env.get("TF_PDI_TOKEN_CMD") or "").strip():
        return "command"
    return "login" if login_engine(env) else None


def refused_line(env: dict[str, str], error: Exception) -> str:
    """The context line for a refusal, naming where the token came from."""
    if token_source(env) == "command":
        return f"pdi odmówiło tokenu z TF_PDI_TOKEN_CMD: {error}"
    return f"pdi odmówiło tokenu z tf login: {error} — zaloguj się ponownie: tf login"


def configured(env: dict[str, str]) -> bool:
    return bool((env.get("PDI_URL") or "").strip() and token_source(env))


def base_url(env: dict[str, str]) -> str:
    base = (env.get("PDI_URL") or "").strip().rstrip("/")
    base = base[: -len("/mcp")] if base.endswith("/mcp") else base
    url = urllib.parse.urlsplit(base)
    if not url.hostname or not (url.scheme == "https" or (url.scheme == "http" and url.hostname in LOCAL)):
        raise ValueError("PDI_URL must be https:// (http only for localhost)")
    if url.path or url.query or url.fragment or url.username or url.password:
        raise ValueError("PDI_URL is the address alone, e.g. https://mcp.example.com")
    return base


class Client:
    """One refresh: the token is asked for once, every call keeps to the deadline."""

    def __init__(self, env: dict[str, str], deadline: float) -> None:
        self.base = base_url(env)
        self.env = env
        self.deadline = deadline
        self._token: str | None = None

    def _left(self) -> float:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("pdi API took too long")
        return left

    def token(self) -> str:
        if self._token is None:
            source = token_source(self.env)
            if source == "command":
                cmd, what = shlex.split(self.env["TF_PDI_TOKEN_CMD"]), "TF_PDI_TOKEN_CMD"
            else:
                engine = login_engine(self.env)
                if engine is None:
                    raise RuntimeError("no token: set TF_PDI_TOKEN_CMD or run tf login")
                cmd, what = [sys.executable, str(engine), "token"], "tf token"
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=min(self._left(), LOGIN_TIMEOUT_S
                               if source == "login" else TOKEN_TIMEOUT_S), env=self.env)
            lines = r.stdout.strip().splitlines()
            if source == "login" and r.returncode == 3:
                raise Refused("the tf login session has ended")
            if r.returncode != 0 or not lines or not lines[0].strip():
                raise RuntimeError(f"{what} exited {r.returncode} without a token")   # never its output
            self._token = lines[0].strip()
        return self._token

    def get(self, path: str, params: list[tuple[str, str]]) -> dict:
        query = urllib.parse.urlencode(params)
        return self._call(path, f"{self.base}/api/v1/{path}" + (f"?{query}" if query else ""), None)

    def post(self, path: str, payload: dict) -> dict:
        """JSON in the body — for text that must not land in a URL (proxy and server logs), e.g. a prompt."""
        return self._call(path, f"{self.base}/api/v1/{path}", json.dumps(payload).encode())

    def _call(self, path: str, url: str, data: bytes | None) -> dict:
        headers = {"authorization": f"Bearer {self.token()}", "accept": "application/json", "user-agent": "tf-mode-pdi"}
        if data is not None:
            headers["content-type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self._left()) as resp:  # noqa: S310 — scheme checked in base_url
                body = resp.read(MAX_RESPONSE)
        except urllib.error.HTTPError as e:
            reason = _reason(e)
            if e.code in (401, 403):
                raise Refused(f"pdi API {e.code}: {reason}") from None
            raise RuntimeError(f"pdi API {path} {e.code}: {reason}") from None
        answer = json.loads(body)
        if not isinstance(answer, dict):
            raise ValueError(f"pdi API {path}: not an object")
        return answer


def _reason(e: urllib.error.HTTPError) -> str:
    try:
        data = json.loads(e.read(10_000))
        text = data.get("error") if isinstance(data, dict) else None
    except (OSError, ValueError):
        text = None
    return " ".join(str(text or e.reason or "").split())[:200]

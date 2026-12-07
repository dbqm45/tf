#!/usr/bin/env python3
"""
Read API of pdi as a service (DA4 step 3, pdi docs/plan-da4-konsola-uslugi.md) for inbox_sync.py and decision_cache.py.
Not a hook itself: the two hooks import it from the same directory.

PDI_URL is the address of the remote pdi MCP (`pdi-mcp --http`, e.g. https://mcp.example.com; a trailing /mcp is
dropped); the hooks read GET <PDI_URL>/api/v1/inbox and /api/v1/decisions/changes, which answer like
`pdi-records inbox` and `pdi-records changes`. The suite access token comes from TF_PDI_TOKEN_CMD, a command that prints
it (an agent's client credentials script, later `tf login`): run once per refresh, so a short-lived token is fresh.
Both must be set; without them the hooks keep the local `pdi-records` command. https only (http for localhost). The
token never goes into output, logs or error messages. Standard library only.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

TOKEN_TIMEOUT_S = 5
MAX_RESPONSE = 5_000_000
LOCAL = ("localhost", "127.0.0.1", "::1")


class Refused(RuntimeError):
    """pdi answered 401 or 403: the reason is for the person, not a passing outage."""


def configured(env: dict[str, str]) -> bool:
    return bool((env.get("PDI_URL") or "").strip() and (env.get("TF_PDI_TOKEN_CMD") or "").strip())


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
            cmd = shlex.split(self.env["TF_PDI_TOKEN_CMD"])
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=min(self._left(), TOKEN_TIMEOUT_S),
                               env=self.env)
            lines = r.stdout.strip().splitlines()
            if r.returncode != 0 or not lines or not lines[0].strip():
                raise RuntimeError(f"TF_PDI_TOKEN_CMD exited {r.returncode} without a token")   # never its output
            self._token = lines[0].strip()
        return self._token

    def get(self, path: str, params: list[tuple[str, str]]) -> dict:
        query = urllib.parse.urlencode(params)
        url = f"{self.base}/api/v1/{path}" + (f"?{query}" if query else "")
        req = urllib.request.Request(url, headers={"authorization": f"Bearer {self.token()}",
                                                   "accept": "application/json", "user-agent": "tf-mode-pdi"})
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

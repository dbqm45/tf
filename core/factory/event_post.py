#!/usr/bin/env python3
"""
Signed event delivery shared by the factory's channels to DI Suite: the run events of the /tf-task loop
(`suite_events.py`, prefix `tf`) and the mode-pdi run report (prefix `pdi`). One scheme for both (decision 4 of
docs/plans/2026-12-01-suite-etap-1.md): headers `x-<prefix>-timestamp`, `x-<prefix>-event` and
`x-<prefix>-signature: v1=<HMAC-SHA256(secret, "<timestamp>.<body>")>`; HTTPS only, plain http only to localhost.
A library, standard library only; the callers never let a delivery error break a session.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import sys
import time
import urllib.parse
import urllib.request

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")  # child processes also write and read UTF-8
sys.dont_write_bytecode = True

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def check_url(url: str) -> None:
    """ValueError unless the address is https://, or http:// to localhost."""
    parts = urllib.parse.urlsplit(url)
    if not (parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS)):
        raise ValueError("the address must be https:// (http only for localhost)")


def headers(body: bytes, secret: str, prefix: str, event: str, ts: str | None = None) -> dict:
    ts = ts or str(int(time.time()))
    sig = "v1=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {"content-type": "application/json", f"x-{prefix}-timestamp": ts, f"x-{prefix}-event": event,
            f"x-{prefix}-signature": sig}


def post_signed(url: str, body: bytes, secret: str, prefix: str, event: str, timeout: float = 4) -> int:
    """POST `body` to the full `url`, signed; returns the HTTP status (urllib errors propagate to the caller)."""
    check_url(url)
    req = urllib.request.Request(url, data=body, method="POST", headers=headers(body, secret, prefix, event))
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — the address is checked above
        return resp.status

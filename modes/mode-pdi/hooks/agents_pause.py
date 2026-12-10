#!/usr/bin/env python3
"""
PreToolUse: honors the organization's agent kill switch in pdi (AN6) and a paused change (OM1 §5) during a session.

Before a tool call it asks pdi `GET /agents/status[?change=…]` (signed with PDI_TF_SIGNING_SECRET over
"<timestamp>.<path with query>"), at most once a minute (answer cached in .tf/cache/agents-pause.json). When agents are
paused for the organization, or the change of a phase run (TF_RUN_CHANGE) is paused, the tool call is blocked (exit 2)
with who paused it and why, so the agent stops at its next tool. phase_run.py checks the same before a phase starts.

Opt-in like the rest of mode-pdi: nothing is asked unless PDI_EVENTS_URL and PDI_TF_SIGNING_SECRET are set;
TF_AGENTS_PAUSE=0 turns it off. pdi unreachable or a bad answer never stops work (a kill switch must not become the
outage): the error goes to .tf/logs/hook-errors.jsonl and the call goes on. Standard library only.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HOOK = "agents_pause"
PATH = "/agents/status"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TIMEOUT_S = 4
TTL_S = 60
CACHE = Path(".tf") / "cache" / "agents-pause.json"
KEY = re.compile(r"^[A-Z][A-Z0-9]+-[0-9]+$")

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record   # core hook in the same directory
except ImportError:   # the hook copied alone: errors go nowhere, the session still never breaks
    def record(hook: str, exc: BaseException) -> None:  # noqa: ARG001
        return None


def enabled(env: dict[str, str]) -> bool:
    return env.get("TF_AGENTS_PAUSE", "1") != "0" and bool(env.get("PDI_EVENTS_URL")) and bool(env.get("PDI_TF_SIGNING_SECRET"))


def target(change: str | None) -> str:
    """The signed path: /agents/status, with ?change=… for a known change key."""
    return f"{PATH}?{urllib.parse.urlencode({'change': change})}" if change and KEY.match(change) else PATH


def fetch(env: dict[str, str], change: str | None, *, now: float | None = None) -> dict:
    """pdi's answer {paused, since, by, reason, change_paused}; raises OSError/ValueError on any failure."""
    base = env["PDI_EVENTS_URL"].rstrip("/")
    url = urllib.parse.urlsplit(base)
    if not (url.scheme == "https" or (url.scheme == "http" and url.hostname in LOCAL_HOSTS)):
        raise ValueError("PDI_EVENTS_URL must be https:// (http only for localhost)")
    path = target(change)
    ts = str(int(now if now is not None else time.time()))
    sig = "v1=" + hmac.new(env["PDI_TF_SIGNING_SECRET"].encode(), f"{ts}.{path}".encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(base + path, headers={
        "x-pdi-timestamp": ts, "x-pdi-signature": sig, "x-pdi-event": "agents.status"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 — scheme checked above
        answer = json.load(resp)
    if not isinstance(answer, dict) or not isinstance(answer.get("paused"), bool):
        raise ValueError("pdi answered /agents/status without a boolean `paused`")
    return answer


def status(env: dict[str, str], change: str | None, *, cache: Path | None = CACHE, now: float | None = None) -> dict:
    """The answer, from the cache when younger than TTL_S and for the same change; else fetched and cached."""
    at = now if now is not None else time.time()
    if cache is not None and cache.is_file():
        try:
            kept = json.loads(cache.read_text(encoding="utf-8"))
            if kept.get("change") == change and 0 <= at - float(kept.get("at", 0)) < TTL_S:
                return kept["answer"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    answer = fetch(env, change, now=at)
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"at": at, "change": change, "answer": answer}), encoding="utf-8")
    return answer


def reason(answer: dict, change: str | None) -> str | None:
    """Why work must stop, or None."""
    if answer.get("paused"):
        return (f"Agents are paused for the organization in pdi (by {answer.get('by') or '?'} since "
                f"{answer.get('since') or '?'}: {answer.get('reason') or 'no reason given'}).")
    held = answer.get("change_paused")
    if change and isinstance(held, dict):
        return (f"{change} is paused in pdi since {held.get('since') or '?'} ({held.get('reason') or 'an overdue decision'}); "
                "it waits for the decision on the item that paused it.")
    return None


def main() -> int:
    env = dict(os.environ)
    if not enabled(env):
        return 0
    try:
        sys.stdin.read()   # the PreToolUse payload: not needed, the state is per organization and change
        change = env.get("TF_RUN_CHANGE") or None
        why = reason(status(env, change), change)
    except Exception as exc:  # noqa: BLE001 — never break the session because pdi is unreachable
        record(HOOK, exc)
        return 0
    if why is None:
        return 0
    print(f"{why} Stop: save the state of the work in .tf/wip/ and end the session; do not run further tools. "
          "A person resumes agents in the pdi console (Inbox → Agents).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    sys.exit(main())

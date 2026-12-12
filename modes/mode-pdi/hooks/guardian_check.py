#!/usr/bin/env python3
"""
SessionStart: signals waiting for the pdi assumption guardian (pdi DM8) — one line into the session context.
  python3 .claude/hooks/guardian_check.py           # as the hook: one line when something waits or the guardian stopped
  python3 .claude/hooks/guardian_check.py check     # by hand, the same; says so also when nothing waits
Reads the guardian queue: from pdi as a service (GET <PDI_URL>/api/v1/guardian/pending with a suite token from
TF_PDI_TOKEN_CMD or the person's tf login session, pdi_api.py) when set, else the local `pdi-records guardian pending`
— the same command and register as decision_cache.py (TF_DECISION_CACHE_CMD, default `pdi-records`, register from
PDI_REGISTRY_PATH). The line names how many signals wait, the oldest day and a few ids, and points at /guardian, where
the model judges them against the decisions' assumptions; it changes nothing in pdi. A guardian stopped by its own
measures (pdi DM9, log-only mode) is said with pdi's reason, also with an empty queue. Opt-in like decision_cache.py: on
only when PDI_URL with TF_PDI_TOKEN_CMD or tf login, TF_DECISION_CACHE_CMD or PDI_REGISTRY_PATH is set;
TF_GUARDIAN=0 turns it off. Without pdi nothing is printed; the session is never blocked (errors to
.tf/logs/hook-errors.jsonl, exit 0). Standard library only.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

HOOK = "guardian_check"
BUDGET_S = 8           # the hook timeout is 10 s
SHOWN = 3              # signal ids named in the context line

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record   # core hook in the same directory
except ImportError:   # the hook copied alone: errors go nowhere, the session still never breaks
    def record(hook: str, exc: BaseException) -> None:  # noqa: ARG001
        return None
try:
    import pdi_api   # same directory: the read API of pdi as a service (DA4)
except ImportError:   # copied alone: only the local command
    pdi_api = None  # type: ignore[assignment]


def remote(env: dict[str, str]) -> bool:
    return pdi_api is not None and pdi_api.configured(env)


def enabled(env: dict[str, str]) -> bool:
    return env.get("TF_GUARDIAN", "1") != "0" and (
        remote(env) or bool(env.get("TF_DECISION_CACHE_CMD") or env.get("PDI_REGISTRY_PATH")))


def fetch(env: dict[str, str], budget_s: float = BUDGET_S) -> dict:
    """The guardian queue as pdi gives it; raises on a failing command, a timeout or a broken answer."""
    deadline = time.monotonic() + budget_s
    if remote(env):
        answer = pdi_api.Client(env, deadline).get("guardian/pending", [])
    else:
        cmd = shlex.split(env.get("TF_DECISION_CACHE_CMD") or "pdi-records")
        r = subprocess.run([*cmd, "guardian", "pending"], capture_output=True, text=True, timeout=budget_s, env=env)
        if r.returncode != 0:
            raise RuntimeError(f"pdi-records guardian pending exited {r.returncode}")
        answer = json.loads(r.stdout)
    if not isinstance(answer, dict) or not isinstance(answer.get("count"), int):
        raise ValueError("guardian pending: not a queue")
    return answer


def _signals(n: int) -> str:
    if n == 1:
        return "1 sygnał czeka"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} sygnały czekają"
    return f"{n} sygnałów czeka"


def lines(queue: dict, by_hand: bool = False) -> list[str]:
    out = []
    count = queue["count"]
    if count:
        ids = [str((s.get("signal") or {}).get("id")) for s in queue.get("signals") or [] if isinstance(s, dict)]
        named = ", ".join(ids[:SHOWN]) + (", …" if len(ids) > SHOWN else "")
        oldest = str(queue.get("oldest_queued_at") or "")[:10]
        detail = "; ".join(x for x in (f"najstarszy z {oldest}" if oldest else "", named) if x)
        out.append(f"Strażnik założeń pdi: {_signals(count)} na ocenę ({detail}) — oceń je komendą /guardian.")
    elif by_hand:
        out.append("Strażnik założeń pdi: nic nie czeka na ocenę.")
    if queue.get("stopped"):
        out.append(f"Strażnik założeń pdi zatrzymany (tryb tylko-log): {queue['stopped']}. "
                   "Wznowienie po przeglądzie: pdi-records guardian resume --reason \"…\".")
    return out


def main(argv: list[str], stdin: str, env: dict[str, str]) -> int:  # noqa: ARG001 — the hook input is not needed
    by_hand = bool(argv) and argv[0] == "check"
    if not enabled(env):
        if by_hand:
            print("Strażnik założeń pdi: wyłączony (brak PDI_URL, TF_DECISION_CACHE_CMD i PDI_REGISTRY_PATH "
                  "albo TF_GUARDIAN=0).")
        return 0
    try:
        queue = fetch(env)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        record(HOOK, e)
        if by_hand:
            print(f"Strażnik założeń pdi: pdi niedostępne ({type(e).__name__}).")
        return 0
    text = "\n".join(lines(queue, by_hand))
    if text:
        print(text)
    return 0


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    for _stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        raise SystemExit(main(sys.argv[1:], "" if sys.stdin.isatty() else sys.stdin.read(), dict(os.environ)))
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — a hook never blocks the session
        record(HOOK, exc)
        raise SystemExit(0) from None

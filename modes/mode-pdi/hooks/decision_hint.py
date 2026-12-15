#!/usr/bin/env python3
"""
UserPromptSubmit: what pdi already decided, or is deciding, in the area of the prompt (pdi P2) — up to three lines into
the context before the model answers.
  python3 .claude/hooks/decision_hint.py                 # as the hook: the prompt comes in the hook input (stdin)
  echo "words" | python3 .claude/hooks/decision_hint.py check   # by hand, the same; says so also when nothing matches
Asks pdi for hints for the prompt's words: from pdi as a service (POST <PDI_URL>/api/v1/hints with a suite token from
TF_PDI_TOKEN_CMD or the person's tf login session, pdi_api.py) when set, else the local `pdi-records hints` — the same
command and register as decision_cache.py (TF_DECISION_CACHE_CMD, default `pdi-records`, register from
PDI_REGISTRY_PATH). The prompt goes only in the request body or on stdin, never in a URL or the command line, and pdi
keeps no prompt text — only how many hints it showed and their ids (pdi DP8). pdi matches without a model: two content
words of the prompt in a decision, a draft or an inbox item of this repo's project (or general ones), at most three
hints, nothing when nothing matches (pdi DP7). The lines say "decided" or "in progress" with ids and links, so the model
tells the person before it answers. Opt-in like decision_cache.py: on only when PDI_URL with TF_PDI_TOKEN_CMD or tf
login, TF_DECISION_CACHE_CMD or PDI_REGISTRY_PATH is set; TF_DECISION_HINTS=0 turns it off. Without pdi nothing is
printed; the prompt is never blocked (errors to .tf/logs/hook-errors.jsonl, exit 0). Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

HOOK = "decision_hint"
BUDGET_S = 4           # the hook timeout is 5 s; the person waits for it on every prompt
MAX_TEXT = 20_000      # pdi reads no more of the prompt than this
WORD = re.compile(r"\w{4,}")

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record   # core hook in the same directory
except ImportError:   # the hook copied alone: errors go nowhere, the prompt still never breaks
    def record(hook: str, exc: BaseException) -> None:  # noqa: ARG001
        return None
try:
    import pdi_api   # same directory: the API of pdi as a service (DA4)
except ImportError:   # copied alone: only the local command
    pdi_api = None  # type: ignore[assignment]


def remote(env: dict[str, str]) -> bool:
    return pdi_api is not None and pdi_api.configured(env)


def enabled(env: dict[str, str]) -> bool:
    return env.get("TF_DECISION_HINTS", "1") != "0" and (
        remote(env) or bool(env.get("TF_DECISION_CACHE_CMD") or env.get("PDI_REGISTRY_PATH")))


def project_of(root: Path) -> str:
    """The repo's name, as pdi files its decisions (decisions/<project>/): from origin, else the directory."""
    try:
        r = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True, text=True,
                           timeout=2)
        url = r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        url = ""
    name = re.sub(r"\.git$", "", url.rstrip("/")).replace(":", "/").rsplit("/", 1)[-1] if url else ""
    return name or root.resolve().name


def fetch(text: str, project: str, env: dict[str, str], budget_s: float = BUDGET_S) -> dict:
    """pdi's hints for the prompt; raises on a failing command, a timeout or a broken answer."""
    deadline = time.monotonic() + budget_s
    if remote(env):
        answer = pdi_api.Client(env, deadline).post("hints", {"text": text, "project": project, "source": "hook"})
    else:
        cmd = shlex.split(env.get("TF_DECISION_CACHE_CMD") or "pdi-records")
        r = subprocess.run([*cmd, "hints", "--project", project, "--source", "hook"], input=text, capture_output=True,
                           text=True, timeout=budget_s, env=env)
        if r.returncode != 0:
            raise RuntimeError(f"pdi-records hints exited {r.returncode}")
        answer = json.loads(r.stdout)
    if not isinstance(answer, dict) or not isinstance(answer.get("count"), int):
        raise ValueError("hints: not an answer")
    return answer


def prompt_of(stdin: str, by_hand: bool) -> str:
    if by_hand:
        return stdin
    try:
        data = json.loads(stdin) if stdin.strip() else {}
    except ValueError:
        return ""
    prompt = data.get("prompt") if isinstance(data, dict) else None
    return prompt if isinstance(prompt, str) else ""


def main(argv: list[str], stdin: str, env: dict[str, str]) -> int:
    by_hand = bool(argv) and argv[0] == "check"
    if not enabled(env):
        if by_hand:
            print("Podpowiedzi pdi: wyłączone (brak PDI_URL, TF_DECISION_CACHE_CMD i PDI_REGISTRY_PATH "
                  "albo TF_DECISION_HINTS=0).")
        return 0
    text = prompt_of(stdin, by_hand)[:MAX_TEXT]
    if len(set(WORD.findall(text.lower()))) < 2:   # pdi needs two content words; spare the call
        if by_hand:
            print("Podpowiedzi pdi: za mało słów do dopasowania.")
        return 0
    root = Path(env.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    try:
        answer = fetch(text, project_of(root), env)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        record(HOOK, e)
        if by_hand:
            print(f"Podpowiedzi pdi: pdi niedostępne ({type(e).__name__}).")
        return 0
    lines = str(answer.get("text") or "").strip() if answer["count"] else ""
    if lines:
        print(lines)   # pdi's own lines: what to tell the person and which move to offer
    elif by_hand:
        print("Podpowiedzi pdi: nic nie zapadło ani nie jest w trakcie w tym obszarze.")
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
    except Exception as exc:  # noqa: BLE001 — a hook never blocks the prompt
        record(HOOK, exc)
        raise SystemExit(0) from None

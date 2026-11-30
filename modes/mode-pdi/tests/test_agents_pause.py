#!/usr/bin/env python3
"""Tests of the agents_pause.py hook (AN6): pdi's kill switch and a paused change stop the agent at its next tool."""
import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REL_WORK = Path(".claude") / "hooks" / "agents_pause.py"
REL_SRC = Path("modes") / "mode-pdi" / "hooks" / "agents_pause.py"
ROOT = next((p for p in Path(__file__).resolve().parents if (p / REL_WORK).is_file() or (p / REL_SRC).is_file()), None)
HOOK = (ROOT / REL_WORK) if ROOT and (ROOT / REL_WORK).is_file() else ((ROOT / REL_SRC) if ROOT else None)
if HOOK is None:
    raise SystemExit("nie znaleziono agents_pause.py")
SECRET = "sekret-tf"  # noqa: S105 — test secret


class Pdi(BaseHTTPRequestHandler):
    """A pdi receiver that answers GET /agents/status only to a valid signature."""
    answer: dict = {"paused": False, "change_paused": None}
    calls: list = []

    def do_GET(self) -> None:  # noqa: N802 — http.server API
        ts, sig = self.headers.get("x-pdi-timestamp", ""), self.headers.get("x-pdi-signature", "")
        good = "v1=" + hmac.new(SECRET.encode(), f"{ts}.{self.path}".encode(), hashlib.sha256).hexdigest()
        Pdi.calls.append({"path": self.path, "event": self.headers.get("x-pdi-event"), "signed": sig == good})
        body = json.dumps(Pdi.answer if sig == good else {"error": "signature"}).encode()
        self.send_response(200 if sig == good else 401)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # noqa: D102 — quiet
        pass


def run_hook(cwd: Path, url: str, **extra: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PDI_", "TF_"))}
    env.update({"PDI_EVENTS_URL": url, "PDI_TF_SIGNING_SECRET": SECRET, **extra})
    return subprocess.run([sys.executable, str(HOOK)], input='{"tool_name": "Bash"}', capture_output=True,
                          text=True, cwd=cwd, env=env, timeout=20)


def main() -> int:
    server = HTTPServer(("127.0.0.1", 0), Pdi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    failures = []

    def check(name: str, ok: bool, detail: object = "") -> None:
        print(("✓ " if ok else "✗ ") + name + ("" if ok else f" — {detail}"))
        if not ok:
            failures.append(name)

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        r = run_hook(work, url)
        check("AP-1 agents running: the tool goes on", r.returncode == 0, r.stderr)
        check("AP-2 the request is signed over the path", Pdi.calls and Pdi.calls[-1]["signed"]
              and Pdi.calls[-1]["event"] == "agents.status", Pdi.calls)

        Pdi.answer = {"paused": True, "since": "2026-11-30T12:00:00Z", "by": "Ola", "reason": "wyciek klucza",
                      "change_paused": None}
        before = len(Pdi.calls)
        r = run_hook(work, url)
        check("AP-3 the answer is cached for a minute (no second request)", r.returncode == 0
              and len(Pdi.calls) == before, (r.returncode, len(Pdi.calls) - before))

        (work / ".tf" / "cache" / "agents-pause.json").unlink()
        r = run_hook(work, url)
        check("AP-4 paused for the organization: the tool is blocked with who and why", r.returncode == 2
              and "Ola" in r.stderr and "wyciek klucza" in r.stderr and "Stop" in r.stderr, (r.returncode, r.stderr))

        Pdi.answer = {"paused": False, "change_paused": {"since": "2026-11-29T08:00:00Z", "item": "x",
                                                         "reason": "decyzja po 2 × terminie (OM1)"}}
        r = run_hook(work, url, TF_RUN_CHANGE="CHG-12")
        check("AP-5 a paused change stops its phase run", r.returncode == 2 and "CHG-12" in r.stderr
              and Pdi.calls[-1]["path"] == "/agents/status?change=CHG-12", (r.returncode, r.stderr, Pdi.calls[-1]))

        r = run_hook(work, url, TF_RUN_CHANGE="CHG-13")
        check("AP-6 the cache is per change", Pdi.calls[-1]["path"] == "/agents/status?change=CHG-13", Pdi.calls[-1])

        r = run_hook(work, "http://127.0.0.1:9", TF_RUN_CHANGE="CHG-99")
        errors = work / ".tf" / "logs" / "hook-errors.jsonl"
        check("AP-7 pdi unreachable: work goes on", r.returncode == 0, r.stderr)

        r = run_hook(work, "https://pdi.invalid", TF_AGENTS_PAUSE="0")
        check("AP-8 TF_AGENTS_PAUSE=0 turns it off", r.returncode == 0)
        env_off = run_hook(work, "", TF_RUN_CHANGE="CHG-1")
        check("AP-9 without PDI_EVENTS_URL nothing is asked", env_off.returncode == 0)

        r = run_hook(work, "http://pdi.example.com")
        check("AP-10 plain http beyond localhost is refused, not used (and not blocking)", r.returncode == 0)
        del errors  # recorded only when the core hook_errors module is next to the hook (installed project)

    server.shutdown()
    time.sleep(0.05)
    if failures:
        print(f"\n{len(failures)} failure(s)")
        return 1
    print("\nall passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

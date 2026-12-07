#!/usr/bin/env python3
"""
Run events for DI Suite (stage 1, docs/plans/2026-12-01-suite-etap-1.md): the developer works in the terminal and
Suite shows the view. The /tf-task loop queues events in `.tf/outbox/` (outside git); a Stop hook and `flush` send
them. Nothing leaves the machine unless the project turned it on. Standard library only; never blocks the loop.

  python3 .tf/factory/suite_events.py outbox [--json]   # the queued events
  python3 .tf/factory/suite_events.py flush             # send them (exit 0 sent or nothing to send, 1 refused, 2 setup)
  python3 .tf/factory/suite_events.py status            # level, address, queue
  python3 .tf/factory/suite_events.py contract          # the contract suite-run/1.0 as JSON (for the Suite team)

The contract `suite-run/1.0`: an envelope {id, type, occurred_at, source: "tf", contract, level, payload}, types
task.started, task.stage, task.checkpoint, task.stop, task.finished. Every payload field has the lowest send level
that carries it (FIELDS):
- `metadata`: keys, stages, numbers, codes, times, costs, the model and who decided. No text written by people or the
  model. A task key `T-<date>-<slug>` carries the slug of its title.
- `summary`: adds the title, the checkpoint lines and the stop reason.
- `full`: adds the spec and the report.

Configuration (`.tf/config/config.yaml`, later the company's settings in Suite): `suite.level`
off|metadata|summary|full, `suite.url`, `suite.outbox_max` (default 500). Without a level, sending is `metadata` once a
Suite address is set (`suite.url` or TF_SUITE_URL) and `off` without one (decision 2); an explicit `off` stays off.
The signing secret comes only from TF_SUITE_SECRET, never a file. One channel with the mode-pdi run report (decision 4):
without a Suite address and secret, PDI_EVENTS_URL and PDI_TF_SIGNING_SECRET are used, though they alone never turn
sending on. The request is `POST <url>/events/tf-runs` signed by `event_post.py` (`x-tf-timestamp`, `x-tf-event`,
`x-tf-signature: v1=<HMAC-SHA256(secret, "<ts>.<body>")>`, the same scheme as the pdi channel). It is HTTPS only
(http only for localhost) and sends in queue order. `contract` prints the contract as JSON for the Suite team, who
draw the dashboard from it (decision 1). The model is sent by name only, never its provider or gateway (decision 6). A refused
event stops the send, so the order is kept; delivered events leave the queue. Over `outbox_max` the oldest progress
events go first; started and finished events stay.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONUTF8", "1")  # child processes (git) also write and read UTF-8

CONTRACT = "suite-run/1.0"
LEVELS = ("off", "metadata", "summary", "full")
TYPES = ("task.started", "task.stage", "task.checkpoint", "task.stop", "task.finished")
FIELDS = {   # payload field → (lowest level that carries it, type)
    "key": ("metadata", str), "repo": ("metadata", str), "stage": ("metadata", str), "weight": ("metadata", str),
    "mode": ("metadata", str), "gate": ("metadata", str), "slices_total": ("metadata", int),
    "slices_done": ("metadata", int), "stop_code": ("metadata", str), "needs": ("metadata", str),
    "risks": ("metadata", int), "decided": ("metadata", int), "fixed": ("metadata", int), "revisions": ("metadata", int),
    "pr": ("metadata", int), "cost_usd": ("metadata", float), "duration_s": ("metadata", int),
    "model": ("metadata", str), "by": ("metadata", str), "factory_version": ("metadata", str),
    "title": ("summary", str), "checkpoint": ("summary", list), "stop_text": ("summary", str),
    "spec": ("full", str), "report": ("full", str),
}
OUTBOX = Path(".tf") / "outbox"
OUTBOX_MAX = 500
KEEP = ("task.started", "task.finished")
TIMEOUT_S = 4
FLUSH_MAX = 100
SAFE_ID = re.compile(r"[^A-Za-z0-9._-]")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def settings(root: Path) -> dict:
    """`suite` from the configuration layers (engine ← company ← team ← project ← person); {} without an engine."""
    try:
        import importlib.util
        here = Path(__file__).resolve().parent
        spec = importlib.util.spec_from_file_location("tf_packs_suite", here / "packs.py")
        packs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(packs)
        value = packs.load_config(root).get("suite")
        return value if isinstance(value, dict) else {}
    except Exception:  # noqa: BLE001 — an unreadable configuration means: send nothing
        return {}


def suite_address(root: Path, env: dict | None = None) -> str | None:
    env = os.environ if env is None else env
    return (env.get("TF_SUITE_URL") or str(settings(root).get("url") or "")).strip().rstrip("/") or None


def level(root: Path) -> str:
    """The send level: the configured one; without it metadata when a Suite address is set, else off."""
    raw = settings(root).get("level")
    v = "off" if raw is False else str(raw or "").strip().lower()   # YAML reads a bare `off` as false
    if v in LEVELS:
        return v
    return "metadata" if suite_address(root) else "off"


def channel(root: Path, env: dict) -> tuple[str | None, str]:
    """(address, secret): the Suite channel, else the mode-pdi one (the same Suite ingress, decision 4)."""
    url = suite_address(root, env) or (env.get("PDI_EVENTS_URL") or "").strip().rstrip("/") or None
    secret = env.get("TF_SUITE_SECRET") or env.get("PDI_TF_SIGNING_SECRET") or ""
    return url, secret


def build(kind: str, fields: dict, lvl: str, seq: int) -> dict | None:
    """The event for `kind` with only the fields `lvl` carries; None at level off."""
    if lvl not in LEVELS or lvl == "off":
        return None
    rank = LEVELS.index(lvl)
    payload = {}
    for k, v in fields.items():
        spec = FIELDS.get(k)
        if spec is None or v in (None, "", []) or LEVELS.index(spec[0]) > rank:
            continue
        if spec[1] is float and isinstance(v, (int, float)):
            v = float(v)
        payload[k] = v
    key = SAFE_ID.sub("-", str(fields.get("key") or "run"))
    return {"id": f"{key}-{seq}"[:128], "type": kind, "occurred_at": now_iso(), "source": "tf", "contract": CONTRACT,
            "level": lvl, "payload": payload}


def validate(event: dict) -> list[str]:
    errs = []
    if event.get("type") not in TYPES:
        errs.append(f"type {event.get('type')!r} is not one of {', '.join(TYPES)}")
    if event.get("contract") != CONTRACT:
        errs.append(f"contract {event.get('contract')!r} is not {CONTRACT}")
    lvl = event.get("level")
    if lvl not in LEVELS[1:]:
        errs.append(f"level {lvl!r} is not one of {', '.join(LEVELS[1:])}")
        return errs
    for k, v in (event.get("payload") or {}).items():
        spec = FIELDS.get(k)
        if spec is None:
            errs.append(f"payload field {k!r} is not in the contract")
        elif LEVELS.index(spec[0]) > LEVELS.index(lvl):
            errs.append(f"payload field {k!r} needs level {spec[0]}, the event is {lvl}")
        elif not isinstance(v, spec[1]) or (spec[1] is list and not all(isinstance(x, str) for x in v)):
            errs.append(f"payload field {k!r} is not {spec[1].__name__}")
    if not (event.get("payload") or {}).get("key"):
        errs.append("payload has no key")
    return errs


def queued(root: Path) -> list[Path]:
    return sorted((root / OUTBOX).glob("*.json"))


def emit(root: Path, kind: str, fields: dict) -> Path | None:
    """Queue one event when the project sends at all; returns the file or None. Never raises."""
    try:
        lvl = level(root)
        box = root / OUTBOX
        event = build(kind, fields, lvl, time.time_ns() // 1000)
        if event is None or validate(event):
            return None
        box.mkdir(parents=True, exist_ok=True)
        gi = box / ".gitignore"
        if not gi.is_file():
            gi.write_bytes(b"*\n")
        name = f"{event['occurred_at'].replace(':', '').replace('.', '')}-{SAFE_ID.sub('-', event['id'])}.json"
        tmp = box / (name + ".tmp")
        tmp.write_bytes((json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
        os.replace(tmp, box / name)
        cap(root)
        return box / name
    except Exception:  # noqa: BLE001 — the view must never break the loop
        return None


def cap(root: Path) -> None:
    try:
        limit = int(settings(root).get("outbox_max") or OUTBOX_MAX)
    except (TypeError, ValueError):
        limit = OUTBOX_MAX
    files = queued(root)
    extra = len(files) - max(limit, 1)
    if extra <= 0:
        return
    def kind(f: Path) -> str:
        try:
            return json.loads(f.read_text(encoding="utf-8")).get("type", "")
        except (OSError, ValueError):
            return ""
    drop = [f for f in files if kind(f) not in KEEP][:extra]
    drop += [f for f in files if f not in drop][: extra - len(drop)]
    for f in drop:
        f.unlink(missing_ok=True)


def event_post():
    import importlib.util
    spec = importlib.util.spec_from_file_location("tf_event_post", Path(__file__).resolve().parent / "event_post.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def flush(root: Path, env: dict) -> tuple[int, str]:
    """Send the queue in order. (0, msg) sent or nothing to send; (1, msg) refused or unreachable; (2, msg) setup."""
    files = queued(root)
    if not files:
        return 0, "nothing to send"
    url, secret = channel(root, env)
    if not url or not secret:
        return 2, "not configured — suite.url (or TF_SUITE_URL) and TF_SUITE_SECRET"
    ep = event_post()
    try:
        ep.check_url(url)
    except ValueError:
        return 2, "the Suite address must be https:// (http only for localhost)"
    sent = 0
    for f in files[:FLUSH_MAX]:
        try:
            data = f.read_bytes()
            kind = json.loads(data).get("type", "")
            status = ep.post_signed(f"{url}/events/tf-runs", data, secret, "tf", kind, TIMEOUT_S)
        except urllib.error.HTTPError as e:
            return 1, f"sent {sent}; Suite refused {f.name} with {e.code} — the queue is kept"
        except (OSError, ValueError) as e:
            return 1, f"sent {sent}; Suite unreachable ({type(e).__name__}) — the queue is kept"
        if not 200 <= status < 300:
            return 1, f"sent {sent}; Suite answered {status} — the queue is kept"
        f.unlink(missing_ok=True)
        sent += 1
    left = len(queued(root))
    return 0, f"sent {sent}" + (f", {left} left for the next flush" if left else "")


def contract() -> dict:
    """The contract as data, for the Suite team (decision 1): types, fields with their level and type, the endpoint."""
    names = {str: "string", int: "integer", float: "number", list: "array of strings"}
    return {"contract": CONTRACT, "types": list(TYPES), "levels": list(LEVELS[1:]),
            "envelope": {"id": "string", "type": "one of types", "occurred_at": "RFC 3339 UTC", "source": "tf",
                         "contract": CONTRACT, "level": "one of levels", "payload": "object of fields"},
            "fields": {k: {"level": lvl, "type": names[t]} for k, (lvl, t) in FIELDS.items()},
            "endpoint": "POST <suite url>/events/tf-runs",
            "signature": {"headers": ["x-tf-timestamp", "x-tf-event", "x-tf-signature"],
                          "x-tf-signature": "v1=<hex HMAC-SHA256(secret, '<x-tf-timestamp>.<body>')>"},
            "order": "events arrive in the order they happened; a refused event is sent again with the same id",
            "retention": {"live events": "30 days after the task ends", "task summaries": "24 months",
                          "content (level full)": "12 months", "note": "Suite's policy; the full report stays in git"}}


def repo_name(root: Path) -> str | None:
    """owner/name of the `origin` remote (metadata: no host, no credentials)."""
    try:
        url = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True, text=True,
                             timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"[/:]([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "outbox":
        events = [json.loads(f.read_text(encoding="utf-8")) for f in queued(root)]
        if "--json" in argv:
            print(json.dumps(events, ensure_ascii=False, indent=1))
            return 0
        print(f"Queued for Suite: {len(events)} event(s) · level {level(root)}")
        for e in events:
            p = e.get("payload") or {}
            print(f"  {e.get('occurred_at', '?')[:19]}  {e.get('type', '?'):<16} {p.get('key', '')} "
                  + " ".join(f"{k}={p[k]}" for k in ("stage", "gate", "stop_code", "pr") if k in p))
        return 0
    if cmd == "flush":
        code, msg = flush(root, dict(os.environ))
        print(("✓ " if code == 0 else "✗ ") + msg)
        return code
    if cmd == "contract":
        print(json.dumps(contract(), ensure_ascii=False, indent=1))
        return 0
    if cmd == "status":
        url = channel(root, dict(os.environ))[0]
        print(f"level: {level(root)} · address: {url or 'not set'} · secret: "
              f"{'set' if os.environ.get('TF_SUITE_SECRET') else 'not set'} · queued: {len(queued(root))}")
        print(f"signed in: {signed_in()}")
        return 0
    print(__doc__)
    return 2


def signed_in() -> str:
    """Who `tf login` signed in, from the saved session only (no request; `tf whoami` asks the identity service)."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import suite_login
        session = suite_login.load()
    except Exception as e:  # noqa: BLE001 — status only reports
        return f"unreadable session ({e})"
    return f"{session.name} ({session.issuer})" if session else "no (tf login)"


if __name__ == "__main__":
    sys.exit(main(sys.argv))

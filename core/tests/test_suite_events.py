#!/usr/bin/env python3
"""Run events for DI Suite (stage 1, plan docs/plans/2026-12-01-suite-etap-1.md): the `suite-run/1.0` contract with
send levels (S1), the outbox the /tf-task loop fills (S2) and the signed sender (S3), tried against a local server.
python3 .claude/tests/test_suite_events.py"""
import hashlib
import hmac
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

os.environ["TF_NO_PLUGIN_REGISTER"] = "1"
ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".claude" / "hooks").is_dir())
ENGINE = ROOT / ".tf" / "factory" / "suite_events.py"
SCRIPTS = ROOT / ".claude" / "skills" / "tf" / "scripts"
HOOK = ROOT / ".claude" / "hooks" / "suite_flush.py"
sys.path.insert(0, str(ENGINE.parent))
import suite_events as se  # noqa: E402

SPEC = ("# Spec\n\n## Acceptance criteria\n\n- AC-1: Given a quokka list, when the admin sorts it, then it is by name.\n"
        "\n## Unchanged\n\n- Paging.\n\n## Out of scope\n\n- Dates.\n")
PLAN = "- [ ] S1 — sort by name · criteria: AC-1 · files: a.py · verify: `true` · tier: std\n"


def run(script, args, cwd, extra=None):
    env = {**os.environ, "TF_DASHBOARD": "0", "TF_DASHBOARD_OPEN": "0", "CLAUDE_CONFIG_DIR": str(cwd.parent / "cfg"),
           "CLAUDE_PROJECT_DIR": str(cwd), **(extra or {})}
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True, env=env, input="{}",
                          encoding="utf-8", errors="replace", timeout=120)


def project(base: Path, name: str, level: str | None, extra_cfg: str = "") -> Path:
    p = base / name
    p.mkdir()
    for c in (["init", "-q"], ["-c", "user.name=ala", "-c", "user.email=a@a", "commit", "-q", "--allow-empty", "-m", "i"],
              ["remote", "add", "origin", "git@github.com:acme/orders-web.git"]):
        subprocess.run(["git", *c], cwd=p, check=True)
    if level:
        (p / ".tf" / "config").mkdir(parents=True)
        (p / ".tf" / "config" / "config.yaml").write_text(f"suite:\n  level: {level}\n{extra_cfg}", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=p, check=True)
        subprocess.run(["git", "-c", "user.name=ala", "-c", "user.email=a@a", "commit", "-qm", "cfg"], cwd=p, check=True)
    return p


def outbox(p: Path) -> list[dict]:
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted((p / ".tf" / "outbox").glob("*.json"))]


def loop(p: Path) -> Path:
    """Start a task, write the spec and the plan, reach the plan gate, then a STOP."""
    r = run(SCRIPTS / "run_report.py", ["start", "Zebra palette sorting", "--story", "Unicorn marmalade story text."], p)
    assert r.returncode == 0, r.stdout + r.stderr
    d = next((p / ".tf" / "runs").glob("T-*"))
    docs = p / "docs" / "project" / "changes" / d.name
    (docs / "spec.md").write_text(SPEC, encoding="utf-8")
    (docs / "plan.md").write_text(PLAN, encoding="utf-8")
    rd = d.relative_to(p).as_posix()
    r = run(SCRIPTS / "run_state.py", ["plan", rd, "--weight", "normal", "--rationale", "one module", "--flag", "none",
                                       "--flag-reason", "small"], p)
    assert r.returncode == 0, r.stdout
    run(SCRIPTS / "run_state.py", ["stage", rd, "needs", "--needs", "stop", "--code", "question",
                                   "--reason", "Which walrus column?"], p)
    return d


class Sink(http.server.BaseHTTPRequestHandler):
    got: list = []
    status = 202
    secret = b"s3cret"

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["content-length"]))
        ts = self.headers.get("x-tf-timestamp", "")
        want = "v1=" + hmac.new(self.secret, ts.encode() + b"." + body, hashlib.sha256).hexdigest()
        ok = hmac.compare_digest(want, self.headers.get("x-tf-signature", ""))
        Sink.got.append((self.path, ok, json.loads(body)))
        self.send_response(Sink.status if ok else 401)
        self.end_headers()

    def log_message(self, *a):
        pass


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    # SE-1 the contract: fields by level, validation
    fields = {"key": "T-1", "stage": "plan", "title": "Zebra", "checkpoint": ["Done: x"], "spec": "Quokka"}
    m = se.build("task.stage", fields, "metadata", seq=1)
    s = se.build("task.stage", fields, "summary", seq=1)
    f = se.build("task.stage", fields, "full", seq=1)
    check(set(m["payload"]) == {"key", "stage"} and m["contract"] == "suite-run/1.0" and m["source"] == "tf",
          f"SE-1a: metadata keeps only metadata fields: {m}")
    check("title" in s["payload"] and "spec" not in s["payload"] and "spec" in f["payload"], f"SE-1b: summary and full: {s} {f}")
    check(se.validate(m) == [] and se.validate(s) == [], f"SE-1c: valid: {se.validate(m)} {se.validate(s)}")
    bad = dict(m, payload={**m["payload"], "title": "Zebra"})
    check(any("title" in e for e in se.validate(bad)), f"SE-1d: a summary field at metadata level is invalid: {se.validate(bad)}")
    check(any("nope" in e for e in se.validate(dict(m, type="nope"))), "SE-1e: an unknown type is invalid")
    check(se.build("task.stage", fields, "off", seq=1) is None, "SE-1f: level off builds nothing")

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        # SE-2 off by default: the loop writes no outbox
        p0 = project(t, "p0", None)
        loop(p0)
        check(not (p0 / ".tf" / "outbox").exists() or not outbox(p0), "SE-2: no events without suite.level")

        # SE-3 metadata: the loop's events, without story, spec or title text
        p1 = project(t, "p1", "metadata")
        d = loop(p1)
        ev = outbox(p1)
        types = [e["type"] for e in ev]
        check(types[:1] == ["task.started"] and "task.stage" in types and "task.checkpoint" in types and "task.stop" in types,
              f"SE-3a: started, stages, the checkpoint and the stop: {types}")
        raw = "\n".join(json.dumps(e) for e in ev)
        check("Unicorn" not in raw and "quokka" not in raw.lower() and "walrus" not in raw.lower()
              and '"title"' not in raw, f"SE-3b: no story, spec, title or stop text at metadata level: {raw[:600]}")
        check(all(e["payload"].get("key") == d.name for e in ev) and ev[0]["payload"].get("repo") == "acme/orders-web",
              f"SE-3c: the key and the repository on every event: {ev[0]}")
        stop = next(e for e in ev if e["type"] == "task.stop")
        check(stop["payload"].get("stop_code") == "question", f"SE-3d: the stop code: {stop}")
        cp = next(e for e in ev if e["type"] == "task.checkpoint")
        check(cp["payload"].get("gate") == "plan" and isinstance(cp["payload"].get("decided"), int)
              and "checkpoint" not in cp["payload"], f"SE-3e: checkpoint counts only: {cp}")
        check(all(se.validate(e) == [] for e in ev), "SE-3f: every queued event is valid")
        r = run(ENGINE, ["outbox"], p1)
        check(r.returncode == 0 and "task.started" in r.stdout and str(len(ev)) in r.stdout, f"SE-3g: outbox listing: {r.stdout}")

        # SE-4 summary: the title and the checkpoint lines go too
        p2 = project(t, "p2", "summary")
        loop(p2)
        ev = outbox(p2)
        check(ev[0]["payload"].get("title") == "Zebra palette sorting"
              and any(e["type"] == "task.checkpoint" and e["payload"].get("checkpoint") for e in ev)
              and any(e["type"] == "task.stop" and "walrus" in e["payload"].get("stop_text", "") for e in ev),
              f"SE-4: summary carries the title, the checkpoint and the stop text: {ev[:2]}")

        # SE-5 the outbox is capped: the oldest progress events go first, start and finish stay
        p3 = project(t, "p3", "metadata", "  outbox_max: 3\n")
        for i, kind in enumerate(("task.started", "task.stage", "task.stage", "task.stage", "task.finished")):
            se.emit(p3, kind, {"key": "T-9", "stage": "plan"})
        kinds = [e["type"] for e in outbox(p3)]
        check(len(kinds) == 3 and kinds[0] == "task.started" and kinds[-1] == "task.finished",
              f"SE-5: capped at 3, start and finish kept: {kinds}")

        # SE-6 flush: signed POSTs in order; delivered events leave the outbox; a failure keeps them
        srv = http.server.HTTPServer(("127.0.0.1", 0), Sink)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        n = len(outbox(p1))
        env = {"TF_SUITE_URL": url, "TF_SUITE_SECRET": "s3cret"}
        Sink.status = 500
        r = run(ENGINE, ["flush"], p1, env)
        check(len(outbox(p1)) == n and Sink.got and r.returncode == 1, f"SE-6a: a refused send keeps the outbox: {r.stdout}")
        Sink.got.clear()
        Sink.status = 202
        r = run(ENGINE, ["flush"], p1, env)
        check(r.returncode == 0 and not outbox(p1) and len(Sink.got) == n and all(ok for _, ok, _ in Sink.got)
              and all(path == "/events/tf-runs" for path, _, _ in Sink.got) and Sink.got[0][2]["type"] == "task.started",
              f"SE-6b: delivered, signed, in order: {r.stdout} {[(p, ok) for p, ok, _ in Sink.got]}")
        r = run(ENGINE, ["flush"], p2, {"TF_SUITE_URL": "http://example.org", "TF_SUITE_SECRET": "x"})
        check(r.returncode == 2 and "https" in r.stdout and outbox(p2), f"SE-6c: plain http only to localhost: {r.stdout}")
        srv.shutdown()

        # SE-7 the Stop hook: silent and exit 0 without configuration or with an unreachable server
        r = run(HOOK, [], p0)
        check(r.returncode == 0 and not r.stdout.strip(), f"SE-7a: nothing configured → silent: {r.stdout}")
        r = run(HOOK, [], p2, {"TF_SUITE_URL": "http://127.0.0.1:9", "TF_SUITE_SECRET": "x"})
        check(r.returncode == 0 and outbox(p2), f"SE-7b: an unreachable server never breaks the session: {r.stdout} {r.stderr}")

    if fails:
        print("\n".join(f"✗ {f}" for f in fails))
        return 1
    print("✓ suite events tests: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

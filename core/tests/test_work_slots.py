#!/usr/bin/env python3
"""`tf work`: each run gets a slot, and from it its own ports and compose project (`TF_SLOT`, `TF_PORT_BASE`,
`COMPOSE_PROJECT_NAME`), so parallel runs of `--drain` do not collide on a port or a database; the optional
`work.setup` / `work.teardown` commands prepare and clean the worktree, teardown also after a run whose process died.
A fake agent (`TF_WORK_AGENT`), no model calls. python3 .claude/tests/test_work_slots.py"""
import importlib.util
import json
import socket
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("wo", HERE / "test_work_once.py")
wo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wo)

# the agent: records its slot variables, holds a socket on TF_PORT_BASE for a while (a dev server), fails if it is taken
AGENT = '''import json, os, socket, sys, time
from pathlib import Path
names = ("TF_SLOT", "TF_PORT_BASE", "COMPOSE_PROJECT_NAME")
rec = {n: os.environ.get(n) for n in names}
rec["cwd"] = os.getcwd()
rec["setup_seen"] = Path("slot-marks.txt").is_file() and Path("slot-marks.txt").read_text(encoding="utf-8")
s = socket.socket()
try:
    s.bind(("127.0.0.1", int(os.environ["TF_PORT_BASE"])))
    s.listen(1)
    rec["bound"] = True
except OSError as e:
    rec["bound"] = False
    rec["error"] = str(e)
with Path(os.environ["TF_FAKE_OUT"]).open("a", encoding="utf-8") as f:
    f.write(json.dumps(rec) + "\\n")
time.sleep(float(os.environ.get("TF_FAKE_SLEEP", "0")))
raise SystemExit(0 if rec["bound"] else 7)
'''
# setup/teardown: append "<what> slot=<TF_SLOT> port=<TF_PORT_BASE>" to slot-marks.txt in the worktree (their cwd)
HOOK = '''import os, sys
from pathlib import Path
with Path("slot-marks.txt").open("a", encoding="utf-8") as f:
    f.write(f"{sys.argv[1]} slot={os.environ.get('TF_SLOT')} port={os.environ.get('TF_PORT_BASE')} "
            f"compose={os.environ.get('COMPOSE_PROJECT_NAME')}\\n")
raise SystemExit(int(sys.argv[2]) if len(sys.argv) > 2 else 0)
'''


def free_base(step: int = 10, n: int = 8) -> int:
    """A port base whose n slots are free now (the test binds them, so a busy CI machine does not fail it)."""
    for base in range(41000, 60000, 1000):
        socks = []
        try:
            for i in range(n):
                s = socket.socket()
                s.bind(("127.0.0.1", base + i * step))
                socks.append(s)
            return base
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    return 41000


def configure(p: Path, text: str) -> None:
    d = p / ".tf" / "config"
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.yaml").write_text(text, encoding="utf-8")


def marks(p: Path, key: str) -> list[str]:
    f = p / ".tf" / "worktrees" / key / "slot-marks.txt"
    return f.read_text(encoding="utf-8").splitlines() if f.is_file() else []


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        agent, hook = base / "slot_agent.py", base / "slot_hook.py"
        agent.write_text(AGENT, encoding="utf-8")
        hook.write_text(HOOK, encoding="utf-8")
        py = sys.executable.replace("\\", "/")
        port = free_base()
        run_env = {"TF_WORK_AGENT": f"{sys.executable} {agent}"}

        def calls(p: Path) -> list[dict]:
            return wo.agent_calls(p)

        # S-1/S-2: one run — slot 0, the default base, a compose project named after the task
        p = wo.project(base, "one")
        wo.task(p, "", "start", "AB-1", "--title", "One", "--mode", "auto")
        r = wo.work(p, "--once", "--budget", "1", "--dry-run", **run_env)
        check(r.returncode == 0 and "slot 0" in r.stdout and "TF_PORT_BASE=20000" in r.stdout
              and "COMPOSE_PROJECT_NAME=tf-ab-1" in r.stdout and not calls(p),
              f"S-1: dry-run shows the slot, its port base and compose project: {r.stdout}{r.stderr}")
        configure(p, f"work:\n  port_base: {port}\n  port_step: 10\n")
        r = wo.work(p, "--once", "--budget", "1", **run_env)
        c = calls(p)
        check(r.returncode == 0 and c and c[0]["TF_SLOT"] == "0" and c[0]["TF_PORT_BASE"] == str(port)
              and c[0]["COMPOSE_PROJECT_NAME"] == "tf-ab-1" and c[0]["bound"],
              f"S-2: the agent gets TF_SLOT, TF_PORT_BASE and COMPOSE_PROJECT_NAME: {c} {r.stdout[-400:]}{r.stderr[-300:]}")
        lock_seen = [e for e in wo.log(p) if e.get("event") == "start"]
        check(lock_seen and lock_seen[-1].get("slot") == 0 and lock_seen[-1].get("port_base") == port,
              f"S-3: the journal's start entry names the slot and its port base: {lock_seen[-1:]}")

        # S-4: --drain --parallel 3 — three runs at once, each on its own slot and port; the socket of one does not
        # block another (each agent holds its port for the whole run)
        q = wo.project(base, "drain")
        configure(q, f"work:\n  port_base: {port}\n  port_step: 10\n")
        for i in range(1, 4):
            wo.task(q, "", "start", f"P-{i}", "--title", f"Par {i}", "--mode", "auto")
        r = wo.work(q, "--drain", "--budget", "1", "--parallel", "3", TF_FAKE_SLEEP="1.5", **run_env)
        c = calls(q)
        slots = sorted(x["TF_SLOT"] for x in c)
        ports = {x["TF_PORT_BASE"] for x in c}
        check(r.returncode == 0 and slots == ["0", "1", "2"] and len(ports) == 3 and all(x["bound"] for x in c)
              and {x["COMPOSE_PROJECT_NAME"] for x in c} == {"tf-p-1", "tf-p-2", "tf-p-3"},
              f"S-4: parallel runs get distinct slots and ports and all bind: {c} {r.stdout[-500:]}{r.stderr[-300:]}")
        # S-5: a slot is given back when its run ends — 4 tasks with --parallel 2 use only slots 0 and 1
        q2 = wo.project(base, "reuse")
        configure(q2, f"work:\n  port_base: {port}\n  port_step: 10\n")
        for i in range(1, 5):
            wo.task(q2, "", "start", f"R-{i}", "--title", f"Reuse {i}", "--mode", "auto")
        r = wo.work(q2, "--drain", "--budget", "1", "--parallel", "2", TF_FAKE_SLEEP="0.3", **run_env)
        c = calls(q2)
        check(r.returncode == 0 and len(c) == 4 and {x["TF_SLOT"] for x in c} == {"0", "1"},
              f"S-5: slots are reused after a run ends: {[x['TF_SLOT'] for x in c]} {r.stdout[-300:]}")

        # S-6: setup before the agent, teardown after, both in the worktree with the slot's variables
        s = wo.project(base, "setup")
        configure(s, f"work:\n  port_base: {port}\n  port_step: 10\n"
                     f"  setup: [\"{py}\", \"{hook.as_posix()}\", \"setup\"]\n"
                     f"  teardown: [\"{py}\", \"{hook.as_posix()}\", \"teardown\"]\n")
        wo.task(s, "", "start", "ST-1", "--title", "Setup", "--mode", "auto")
        r = wo.work(s, "--once", "--budget", "1", **run_env)
        m, c = marks(s, "ST-1"), calls(s)
        check(r.returncode == 0 and m == [f"setup slot=0 port={port} compose=tf-st-1",
                                          f"teardown slot=0 port={port} compose=tf-st-1"]
              and c and "setup slot=0" in (c[0]["setup_seen"] or ""),
              f"S-6: setup runs before the agent and teardown after it: {m} {c} {r.stdout[-400:]}{r.stderr[-300:]}")

        # S-7: a failed setup — the agent does not run, teardown cleans up, exit code 2 and a journal entry
        f = wo.project(base, "setupfail")
        configure(f, f"work:\n  port_base: {port}\n  port_step: 10\n"
                     f"  setup: \"{py} {hook.as_posix()} setup 3\"\n"
                     f"  teardown: [\"{py}\", \"{hook.as_posix()}\", \"teardown\"]\n")
        wo.task(f, "", "start", "SF-1", "--title", "Setup fails", "--mode", "auto")
        r = wo.work(f, "--once", "--budget", "1", **run_env)
        ends = [e for e in wo.log(f) if e.get("key") == "SF-1" and e.get("event") == "setup_failed"]
        check(r.returncode == 2 and not calls(f) and "work.setup" in r.stdout and ends
              and marks(f, "SF-1") == [f"setup slot=0 port={port} compose=tf-sf-1",
                                       f"teardown slot=0 port={port} compose=tf-sf-1"],
              f"S-7: a failed setup stops the run before the agent, teardown still runs: {r.returncode} {marks(f, 'SF-1')} "
              f"{ends} {r.stdout[-400:]}")

        # S-8: a failed teardown is a warning; the run's exit code stays the agent's
        g = wo.project(base, "teardownfail")
        configure(g, f"work:\n  port_base: {port}\n  port_step: 10\n"
                     f"  teardown: [\"{py}\", \"{hook.as_posix()}\", \"teardown\", \"4\"]\n")
        wo.task(g, "", "start", "TF-1", "--title", "Teardown fails", "--mode", "auto")
        r = wo.work(g, "--once", "--budget", "1", **run_env)
        check(r.returncode == 0 and "⚠" in r.stdout and "work.teardown" in r.stdout,
              f"S-8: a failed teardown warns, the exit code stays 0: {r.returncode} {r.stdout[-400:]}")

        # S-9: a dead run's lock names its slot; taking it over runs teardown with that slot before the new run
        d = wo.project(base, "dead")
        configure(d, f"work:\n  port_base: {port}\n  port_step: 10\n"
                     f"  teardown: [\"{py}\", \"{hook.as_posix()}\", \"teardown\"]\n")
        wo.task(d, "", "start", "DD-1", "--title", "Dead", "--mode", "auto")
        wo.work(d, "--once", "--budget", "1", "--key", "DD-1", **run_env)
        lock = d / ".tf" / "locks" / "DD-1.json"
        lock.write_text(json.dumps({"pid": 999999, "host": socket.gethostname(), "at": time.time() - 7 * 3600,
                                    "slot": 2}), encoding="utf-8")
        before = len(marks(d, "DD-1"))
        r = wo.work(d, "--once", "--budget", "1", "--key", "DD-1", **run_env)
        m = marks(d, "DD-1")[before:]
        check(r.returncode == 0 and m[:1] == [f"teardown slot=2 port={port + 20} compose=tf-dd-1"]
              and m[-1:] == [f"teardown slot=0 port={port} compose=tf-dd-1"] and "took over the lock" in r.stdout,
              f"S-9: a taken-over lock's teardown runs with the dead run's slot first: {m} {r.stdout[-400:]}")

        # S-10: broken settings are refused before anything runs
        b = wo.project(base, "bad")
        wo.task(b, "", "start", "BB-1", "--title", "Bad", "--mode", "auto")
        for cfg, why in (("work:\n  port_base: 80\n", "port_base"),
                         ("work:\n  port_base: 65500\n  port_step: 100\n", "port_base"),
                         ("work:\n  port_step: 0\n", "port_step"),
                         ("work:\n  setup: 5\n", "work.setup")):
            configure(b, cfg)
            r = wo.work(b, "--once", "--budget", "1", **run_env)
            check(r.returncode == 2 and why in r.stdout and not calls(b),
                  f"S-10: {cfg.strip()!r} is refused naming {why}: {r.returncode} {r.stdout[-300:]}")
        r = wo.work(b, "--once", "--budget", "1", "--slot", "8", **run_env)
        check(r.returncode == 2 and "--slot" in r.stdout + r.stderr, f"S-11: --slot outside 0–7 is refused: {r.stdout}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} slot tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

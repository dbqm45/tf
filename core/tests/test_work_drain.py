#!/usr/bin/env python3
"""`tf work --drain [--parallel N] [--max-total-usd X]`: the queue until it is empty, N runs at a time, each one a
`--once --key` run; stops at the drain's limit, the account's usage limit or 3 failed runs in a row; one summary.
A fake agent (`TF_WORK_AGENT`), no model calls. python3 .claude/tests/test_work_drain.py"""
import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("wo", HERE / "test_work_once.py")
wo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wo)


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        p = wo.project(base, "q")
        for i in range(1, 5):
            wo.task(p, "", "start", f"Q-{i}", "--title", f"Zadanie {i}", "--mode", "auto")
        wo.task(p, "", "start", "Q-9", "--title", "Payments", "--weight", "full", "--mode", "auto")

        r = wo.work(p, "--drain", "--budget", "2", "--parallel", "3", "--dry-run")
        check(r.returncode == 0 and all(f"Q-{i}" in r.stdout for i in range(1, 5)) and "Q-9" not in r.stdout
              and not wo.agent_calls(p), f"D-1: dry-run lists the queue (no full weight), runs nothing: {r.stdout}{r.stderr}")
        r = wo.work(p, "--drain", "--budget", "2", "--parallel", "9")
        check(r.returncode == 2 and "--parallel" in r.stdout, f"D-2: --parallel above 8 is refused: {r.stdout}")

        t0 = time.monotonic()
        r = wo.work(p, "--drain", "--budget", "2", "--parallel", "4", TF_FAKE_SLEEP="1.5", TF_FAKE_COST="0.5")
        took = time.monotonic() - t0
        calls = wo.agent_calls(p)
        keys = sorted({c["argv"][1].split()[1] for c in calls if c["argv"][:1] == ["-p"]})
        end = [e for e in wo.log(p) if e.get("event") == "drain"]
        check(r.returncode == 0 and keys == ["Q-1", "Q-2", "Q-3", "Q-4"] and len(calls) == 4,
              f"D-3: the whole queue, each task once: {r.returncode} {keys} {r.stdout[-600:]}{r.stderr[-300:]}")
        check(took < 1.5 * 4, f"D-4: 4 runs of 1.5 s with --parallel 4 take less than one after another: {took:.1f} s")
        check(end and end[-1]["runs"] == 4 and end[-1]["ok"] == 4 and abs(end[-1]["cost_usd"] - 2.0) < 1e-6
              and "the queue is empty" in r.stdout and "cost 2.00 USD" in r.stdout,
              f"D-5: one summary: 4 runs, 4 finished, 2.00 USD, journal entry: {end[-1:]} {r.stdout[-400:]}")
        r = wo.work(p, "--drain", "--budget", "2")
        check(r.returncode == 3, f"D-6: an empty queue (all have worktrees) → code 3: {r.returncode} {r.stdout[-300:]}")

        # the drain's limit: 3 tasks of 2 USD with a 5 USD limit → 2 runs start, the third would pass the limit
        q2 = wo.project(base, "q2")
        for i in range(1, 4):
            wo.task(q2, "", "start", f"L-{i}", "--title", f"Limit {i}", "--mode", "auto")
        r = wo.work(q2, "--drain", "--budget", "2", "--max-total-usd", "5", TF_FAKE_COST="2")
        check(len(wo.agent_calls(q2)) == 2 and "the drain's limit 5 USD" in r.stdout,
              f"D-7: the drain stops starting runs at --max-total-usd: {len(wo.agent_calls(q2))} {r.stdout[-400:]}")

        # 3 failed runs in a row → stop, the 4th task is not started
        q3 = wo.project(base, "q3")
        for i in range(1, 5):
            wo.task(q3, "", "start", f"F-{i}", "--title", f"Fail {i}", "--mode", "auto")
        r = wo.work(q3, "--drain", "--budget", "1", TF_FAKE_EXIT="5")
        check(r.returncode == 1 and len(wo.agent_calls(q3)) == 3 and "3 failed runs in a row" in r.stdout,
              f"D-8: after 3 failures in a row the drain stops: {len(wo.agent_calls(q3))} {r.stdout[-400:]}")

        # the account's usage limit in a run's output → stop at once
        q4 = wo.project(base, "q4")
        for i in range(1, 4):
            wo.task(q4, "", "start", f"U-{i}", "--title", f"Usage {i}", "--mode", "auto")
        fake = base / "fake_agent.py"
        original = fake.read_text(encoding="utf-8")
        fake.write_text(original.replace("raise SystemExit", "print(\"You've hit your 5-hour limit\")\nraise SystemExit"),
                        encoding="utf-8")
        r = wo.work(q4, "--drain", "--budget", "1", TF_FAKE_EXIT="1")
        fake.write_text(original, encoding="utf-8")
        check(len(wo.agent_calls(q4)) == 1 and "usage limit" in r.stdout,
              f"D-9: the account's usage limit stops the drain after the first run: {len(wo.agent_calls(q4))} {r.stdout[-400:]}")
        logs = list((q4 / ".tf" / "logs").glob("drain-*/U-1.log"))
        check(logs and "5-hour limit" in logs[0].read_text(encoding="utf-8"),
              f"D-10: each run's full output is kept in the drain's log directory: {logs}")

        # a split into dependent tasks: the drain takes only the ready frontier
        q5 = wo.project(base, "q5")
        wo.task(q5, "", "start", "S-1", "--title", "Part 1", "--mode", "auto")
        wo.task(q5, "", "start", "S-2", "--title", "Part 2", "--mode", "auto", "--after", "S-1")
        r = wo.task(q5, "", "start", "S-3", "--title", "Part 3", "--mode", "auto", "--after", "S-2")
        bad = wo.task(q5, "", "start", "S-4", "--title", "Part 4", "--after", "S-9")
        cyc = wo.task(q5, "", "after", "S-1", "S-3")
        check(r.returncode == 0 and bad.returncode == 2 and "no such task" in bad.stdout + bad.stderr
              and cyc.returncode == 2 and "cycle" in cyc.stdout + cyc.stderr,
              f"D-11: --after needs an existing task and refuses a cycle: {bad.stdout}{bad.stderr} {cyc.stdout}{cyc.stderr}")
        r = wo.work(q5, "--drain", "--budget", "1", "--dry-run")
        once = wo.work(q5, "--once", "--budget", "1", "--key", "S-2", "--dry-run")
        check("- S-1 —" in r.stdout and "- S-2" not in r.stdout and "- S-3" not in r.stdout
              and once.returncode == 2 and "S-2: waits for S-1" in once.stdout + once.stderr,
              f"D-12: only the task without open dependencies is in the queue; --key says what it waits for: "
              f"{r.stdout}{once.stdout}{once.stderr}")
        r = wo.work(q5, "--drain", "--budget", "1")
        keys = [c["argv"][1].split()[1] for c in wo.agent_calls(q5) if c["argv"][:1] == ["-p"]]
        check(keys == ["S-1"], f"D-13: the drain runs S-1 only; S-2 waits for its merge: {keys} {r.stdout[-300:]}")
        f = q5 / "docs" / "project" / "changes" / "S-1" / "task.json"
        t1 = json.loads(f.read_text(encoding="utf-8"))
        t1.update(stage="closed", closed=True)
        f.write_bytes(json.dumps(t1).encode("utf-8"))
        r = wo.work(q5, "--drain", "--budget", "1", "--dry-run")
        check("- S-2 —" in r.stdout and "- S-3" not in r.stdout,
              f"D-14: S-1 merged and closed → S-2 is ready, S-3 still waits: {r.stdout}")
        # review 2026-11-30: task.json comes from git — a malformed `after` (a number, a string) must not crash the drain
        f2 = q5 / "docs" / "project" / "changes" / "S-2" / "task.json"
        t2 = json.loads(f2.read_text(encoding="utf-8"))
        t2["after"] = 1
        f2.write_bytes(json.dumps(t2).encode("utf-8"))
        r = wo.work(q5, "--drain", "--budget", "1", "--dry-run")
        r1 = wo.work(q5, "--once", "--budget", "1", "--key", "S-2", "--dry-run")
        cyc = wo.task(q5, "", "after", "S-3", "S-2")
        check(r.returncode in (0, 3) and "Traceback" not in r.stdout + r.stderr and "- S-2" not in r.stdout
              and "after" in r1.stdout + r1.stderr and "Traceback" not in cyc.stdout + cyc.stderr,
              f"D-14b: a malformed `after` makes the task wait with a reason, no crash: {r.stdout[-300:]}{r.stderr[-300:]} "
              f"{r1.stdout}{r1.stderr} {cyc.stderr[-300:]}")
        t2["after"] = ["S-1"]
        f2.write_bytes(json.dumps(t2).encode("utf-8"))
        clr = wo.task(q5, "", "after", "S-3", "-")
        t3 = json.loads((q5 / "docs" / "project" / "changes" / "S-3" / "task.json").read_text(encoding="utf-8"))
        check(clr.returncode == 0 and "after" not in t3, f"D-15: `after <KEY> -` clears the dependencies: {t3}")

    # D-16: one `git worktree add` at a time across the drain's processes — concurrent ones failed on CI with
    # "failed to read .git/worktrees/<other>/commondir" (2026-11-30); the mutex makes a second holder wait
    import threading
    engine = next(p for p in HERE.parents if (p / ".tf" / "factory" / "work.py").is_file()) / ".tf" / "factory" / "work.py"
    spec_w = importlib.util.spec_from_file_location("tf_work_mutex", engine)
    work = importlib.util.module_from_spec(spec_w)
    spec_w.loader.exec_module(work)
    with tempfile.TemporaryDirectory() as t:
        root, order = Path(t), []

        def second():
            with work.worktree_mutex(root):
                order.append("second")

        with work.worktree_mutex(root):
            th = threading.Thread(target=second)
            th.start()
            time.sleep(0.3)
            order.append("first done")
        th.join(5)
        check(order == ["first done", "second"] and not (root / work.WORKTREE_MUTEX).exists(),
              f"D-16: the worktree mutex serializes holders and is removed after: {order}")
        stale = root / work.WORKTREE_MUTEX
        stale.write_text("")
        old = time.time() - work.WORKTREE_MUTEX_STALE - 5
        import os
        os.utime(stale, (old, old))
        t0 = time.monotonic()
        with work.worktree_mutex(root, wait_s=5):
            took = time.monotonic() - t0
        check(took < 2, f"D-17: a mutex left by a crashed run (older than the stale limit) is taken over: {took:.1f} s")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} drain tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

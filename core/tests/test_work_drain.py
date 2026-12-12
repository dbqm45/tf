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

    # D-18..21 (plan 2026-12-12): a STOP of a queued task reaches the human with its content, by their channel
    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        notify, sent = base / "notify.py", base / "sent.jsonl"
        notify.write_text("import json, os, sys\nwith open(sys.argv[1], 'a', encoding='utf-8') as f:\n"
                          "    f.write(json.dumps({'text': sys.stdin.read(), 'key': os.environ.get('TF_NOTIFY_KEY'),"
                          " 'code': os.environ.get('TF_NOTIFY_CODE')}) + '\\n')\n", encoding="utf-8")
        q5 = wo.project(base, "q5")
        for i in (1, 2):
            wo.task(q5, "", "start", f"S-{i}", "--title", f"Stop {i}", "--mode", "auto")
        r = wo.work(q5, "--drain", "--budget", "1", TF_FAKE_STOP="which currency should the limit use?",
                    TF_WORK_NOTIFY=f"{sys.executable} {notify} {sent}")
        msgs = [json.loads(x) for x in sent.read_text(encoding="utf-8").splitlines()] if sent.is_file() else []
        check(r.returncode == 0 and sorted(m.get("key") for m in msgs) == ["S-1", "S-2"]
              and all(m.get("code") == "question" and "which currency should the limit use?" in m["text"]
                      and "missing information" in m["text"] and "Answers to the questions" in m["text"]
                      and m["key"] in m["text"] for m in msgs),
              f"D-18: each STOP is sent with the key, the reason and what is needed: {msgs} {r.stdout[-600:]}{r.stderr[-300:]}")
        ends = [e for e in wo.log(q5) if e.get("event") == "end"]
        tail = r.stdout.split("drain:")[-1]
        check("waiting for you" in tail and "S-1" in tail and "S-2" in tail
              and all((e.get("stop") or {}).get("code") == "question" for e in ends) and len(ends) == 2,
              f"D-19: the drain summary lists the STOPs; the journal keeps them: {r.stdout[-700:]} {ends}")
        q6 = wo.project(base, "q6")
        wo.task(q6, "", "start", "S-3", "--title", "Stop 3", "--mode", "auto")
        r = wo.work(q6, "--drain", "--budget", "1", TF_FAKE_STOP="a reason",
                    TF_WORK_NOTIFY=f"{sys.executable} {base / 'missing.py'}")
        check(r.returncode == 0 and "TF_WORK_NOTIFY" in r.stdout and "waiting for you" in r.stdout,
              f"D-20: a failing channel is a warning; the drain goes on: {r.returncode} {r.stdout[-600:]}")
        q7 = wo.project(base, "q7")
        wo.task(q7, "", "start", "S-4", "--title", "Stop 4", "--mode", "auto")
        before = sent.read_text(encoding="utf-8") if sent.is_file() else ""
        (q7 / ".tf" / "config").mkdir(parents=True, exist_ok=True)
        (q7 / ".tf" / "config" / "config.yaml").write_text(f"work:\n  notify: \"{sys.executable} {notify} {sent}\"\n",
                                                          encoding="utf-8")
        r = wo.work(q7, "--drain", "--budget", "1", TF_FAKE_STOP="a reason")
        after = sent.read_text(encoding="utf-8") if sent.is_file() else ""
        check(r.returncode == 0 and before == after and "S-4" in r.stdout.split("drain:")[-1],
              f"D-21: no channel without the human's variable (not from the repository's config): {r.stdout[-500:]}")

    # D-22..27 (plan 2026-12-12): the reset time of the account's limit is recorded; the drain resumes after it
    from datetime import datetime, timedelta, timezone
    noon = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
    rt = lambda text: work.reset_time(text, noon)
    check(rt("Claude AI usage limit reached|1765555200") == datetime.fromtimestamp(1765555200, timezone.utc)
          and rt("You've hit your 5-hour limit · resets 3pm (UTC)") == noon.replace(hour=15)
          and rt("5-hour limit reached ∙ resets 2am (UTC)") == noon.replace(hour=2) + timedelta(days=1)
          and rt("You've hit your limit · resets 3:30pm (Europe/Warsaw)") == noon.replace(hour=14, minute=30)
          and rt("usage limit reached, resets 14:00 (UTC)") == noon.replace(hour=14)
          and rt("You've hit your limit") is None and rt("resets 3pm (Mars/Base)") is None,
          f"D-22: the reset time from the limit message: {[rt(x) for x in ('resets 3pm (UTC)', 'resets 2am (UTC)')]}")
    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        q8 = wo.project(base, "q8")
        for i in range(1, 4):
            wo.task(q8, "", "start", f"R-{i}", "--title", f"Reset {i}", "--mode", "auto")
        fake = base / "fake_agent.py"
        original = fake.read_text(encoding="utf-8")
        fake.write_text(original.replace("raise SystemExit",
                                         "print(\"You've hit your 5-hour limit · resets 3pm (UTC)\")\nraise SystemExit"),
                        encoding="utf-8")
        r = wo.work(q8, "--drain", "--budget", "1", "--max-total-usd", "9")   # no cost JSON: the run's limit is the spend
        fake.write_text(original, encoding="utf-8")
        limf = q8 / ".tf" / "work-limit.json"
        lim = json.loads(limf.read_text(encoding="utf-8")) if limf.is_file() else {}
        check(lim.get("reset_at") and lim.get("budget") == "1" and lim.get("max_total") == 9 and abs(lim.get("spent", 0) - 1) < 1e-6
              and lim.get("key") == "R-1" and "--resume-after-reset" in r.stdout and "resets" in r.stdout,
              f"D-23: the limit is recorded with its reset time and the drain's settings: {lim} {r.stdout[-500:]}")
        none = wo.project(base, "q9")
        r = wo.work(none, "--drain", "--resume-after-reset")
        check(r.returncode == 2 and "no recorded" in r.stdout, f"D-24: nothing to resume → refusal: {r.stdout}")
        limf.write_text(json.dumps({**lim, "reset_at": None}), encoding="utf-8")
        r = wo.work(q8, "--drain", "--resume-after-reset")
        check(r.returncode == 2 and "unknown" in r.stdout, f"D-25: an unknown reset time → refusal: {r.stdout}")
        far = (datetime.now(timezone.utc) + timedelta(hours=20)).isoformat()
        limf.write_text(json.dumps({**lim, "reset_at": far}), encoding="utf-8")
        r = wo.work(q8, "--drain", "--resume-after-reset")
        check(r.returncode == 2 and "--max-wait-hours" in r.stdout, f"D-26: a reset too far away → refusal: {r.stdout}")
        soon = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
        limf.write_text(json.dumps({**lim, "reset_at": soon}), encoding="utf-8")
        before = len(wo.agent_calls(q8))
        r = wo.work(q8, "--drain", "--resume-after-reset", TF_WORK_RESET_MARGIN_S="0", TF_FAKE_COST="1")
        calls = wo.agent_calls(q8)[before:]
        check(r.returncode == 0 and len(calls) == 2 and "waiting until" in r.stdout and "8 USD in total" in r.stdout
              and "limit 1 USD per run" in r.stdout and not limf.exists(),
              f"D-27: after the reset the drain resumes with the recorded settings and the rest of its limit: "
              f"{r.returncode} {len(calls)} {r.stdout[-700:]}")

    # D-28..30 (plan 2026-12-12): --dry-run shows per task whether it qualifies for unattended work (core-async-delegation)
    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        qa = wo.project(base, "qa")
        for key in ("A-1", "A-2", "A-3"):
            wo.task(qa, "", "start", key, "--title", f"Task {key}", "--mode", "auto")
        doc = qa / "docs" / "project" / "changes" / "A-1"
        (doc / "spec.md").write_text("# Spec\n\n## Acceptance criteria\n\n- AC-1: Given a, when b, then c.\n"
                                     "- AC-2: Given d, when e, then f.\n", encoding="utf-8")
        (doc / "plan.md").write_text("- [ ] S1 — a · criteria: AC-1 · files: src/a.py, src/b.py · verify: `true`\n"
                                     "- [ ] S2 — b · criteria: AC-2 · files: src/b.py, tests/ · verify: `true`\n", encoding="utf-8")
        tj = qa / "docs" / "project" / "changes" / "A-3" / "task.json"
        t3 = json.loads(tj.read_text(encoding="utf-8"))
        t3["flag"] = {"key": "new_export", "allowed": {"prod": {"by": "human:ala", "at": "2026-12-12T10:00:00Z"}}}
        tj.write_text(json.dumps(t3), encoding="utf-8")
        r = wo.work(qa, "--drain", "--budget", "1", "--dry-run", TF_WORK_ENV_ALLOW="TF_FAKE_OUT,GITHUB_TOKEN,MY_FLAG",
                    GITHUB_TOKEN="ghp_secretvalue")
        out = r.stdout
        part = lambda key: out.split(f"- {key}", 1)[-1].split("\n  - ", 1)[0]
        check(r.returncode == 0 and "✓ done check: 2 criteria" in part("A-1") and "✓ scope: 3 files" in part("A-1")
              and "? done check" in part("A-2") and "? scope" in part("A-2"),
              f"D-28: the criteria and the scope from spec.md and plan.md; unknown without them: {out}")
        check("✗ production" in part("A-3") and "prod" in part("A-3") and "✓ production" in part("A-1"),
              f"D-29: a flag consent for production is marked: {out}")
        check("GITHUB_TOKEN" in out and "MY_FLAG" not in out.split("secrets", 1)[-1].split("\n", 1)[0]
              and "ghp_secretvalue" not in out and "never a merge" in out,
              f"D-30: once per batch — reversible, and the secret-like variables passed (names only): {out}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} drain tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

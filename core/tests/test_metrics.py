#!/usr/bin/env python3
"""B3: factory effectiveness metrics (`tf metrics`, .tf/factory/metrics.py) on an artificial git repository.

python3 tests/test_metrics.py

The revert rate, accepted changes (merged and not reverted for N days), changes in progress, causes of rework
(the `Rework-Cause:` trailer), the cost of an accepted change from `.tf/logs/usage.jsonl`, the cycle time from the PR history (`gh`, a stub)
and the baseline window; the plan review, the cost by phase and the lines changed again within 14 days (plan points
9, 11, 16); human interventions per task (STOPs by code, answers, revisions, area consents). No network and no model.
"""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory").is_dir())
ENGINE = ROOT / ".tf" / "factory"
NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)

FAKE_GH = """#!/usr/bin/env python3
import json, sys
if sys.argv[1:3] == ["pr", "list"]:
    prs = [
        {"number": 1, "createdAt": "2026-10-28T10:00:00Z", "mergedAt": "2026-10-28T14:00:00Z", "commits": [{}, {}],
         "comments": [{"author": {"login": "ala"}, "body": "please rename it"},
                      {"author": {"login": "ala"}, "body": "<!-- tf:pr-round -->\\nDone: renamed."}], "reviews": []},
        {"number": 2, "createdAt": "2026-10-29T08:00:00Z", "mergedAt": "2026-10-30T08:00:00Z", "commits": [{}],
         "comments": [{"author": {"login": "github-actions[bot]"}, "body": "coverage 90%"},
                      {"author": {"login": "app/renovate", "is_bot": True}, "body": "x"}],
         "reviews": [{"author": {"login": "ala"}, "state": "COMMENTED", "body": "<!-- tf:pr-round --> answered"}]},
        {"number": 9, "createdAt": "2026-09-30T08:00:00Z", "mergedAt": "2026-10-01T10:00:00Z", "commits": [{}],
         "comments": [], "reviews": [{"author": {"login": "ola"}, "state": "APPROVED", "body": ""}]}]
    fields = sys.argv[sys.argv.index("--json") + 1].split(",") if "--json" in sys.argv else []
    print(json.dumps([{k: v for k, v in p.items() if k in fields} for p in prs]))
    raise SystemExit(0)
raise SystemExit(1)
"""


def load():
    spec = importlib.util.spec_from_file_location("tf_metrics", ENGINE / "metrics.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(repo: Path, *args, when: datetime | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com"}
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when.isoformat()
    return subprocess.run(["git", "-C", str(repo), *args], env=env, capture_output=True, text=True,
                          check=True).stdout.strip()


def commit(repo: Path, msg: str, when: datetime) -> str:
    f = repo / "f.txt"
    f.write_text(f.read_text() + msg + "\n" if f.exists() else msg + "\n")
    git(repo, "add", "f.txt")
    git(repo, "commit", "-q", "-m", msg, when=when)
    return git(repo, "rev-parse", "HEAD")


def build(repo: Path) -> None:
    git(repo, "init", "-q", "-b", "main")
    d = lambda days: NOW - timedelta(days=days)
    # the baseline window (28–56 days ago): 2 changes, none reverted
    commit(repo, "feat: baseline one (#9)", d(40))
    commit(repo, "fix: baseline two", d(35))
    commit(repo, "chore(release): 1.0.0", d(34))                       # a release — not a change
    # the current window (0–28 days): 4 changes; one reverted within 7 days; one younger than 7 days (in progress)
    commit(repo, "feat: add export (#1)", d(13))
    bad = commit(repo, "feat: add import (#2)", d(11))
    commit(repo, f'Revert "feat: add import (#2)"\n\nThis reverts commit {bad}.', d(10))
    commit(repo, "fix: correct totals\n\nRework-Cause: spec-gap", d(9))
    commit(repo, "fix: rounding\n\nRework-Cause: luka-specyfikacji", d(8))   # a pre-19.0.0 value: not mapped
    commit(repo, "feat: fresh change", d(2))


CASES = 25
H = lambda when: when.isoformat(timespec="seconds")


def run_fixture(repo: Path, key: str, started: datetime, waits: list, revisions: int, approved: datetime | None,
                timeline: list, auto: bool = False) -> None:
    run = repo / ".tf" / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    meta = {"key": key, "task_dir": f"docs/project/changes/{key}", "started_at": H(started), "stage": "done",
            "waits": [{"from": H(a), "to": H(b), "needs": "plan"} for a, b in waits],
            "revisions": [{"target": "plan", "note": "n", "by": "human:x", "at": H(started)}] * revisions,
            "timeline": [dict(e, at=H(e["at"])) for e in timeline]}
    if auto:
        meta["auto"] = True
    (run / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    task = repo / "docs" / "project" / "changes" / key
    task.mkdir(parents=True, exist_ok=True)
    art = {"status": "approved", "verified": [{"by": "human:x", "at": H(approved)}]} if approved else {"status": "draft"}
    (task / "task.json").write_text(json.dumps({"key": key, "artifacts": {"plan.md": art}}), encoding="utf-8")


def plan_and_phases(m, repo: Path) -> list[str]:
    fails = []
    d = lambda days, hours=0.0: NOW - timedelta(days=days) + timedelta(hours=hours)
    # A-1: approved 2 minutes after the Checkpoint, no revision; one slice committed, then the PR rounds
    run_fixture(repo, "A-1", d(12), [(d(12, 1), d(12, 1 + 2 / 60))], 0, d(12, 1 + 2 / 60),
                [{"at": d(12, 1), "stage": "needs"}, {"at": d(12, 3), "slice": "S1", "step": "commit", "state": "pass"},
                 {"at": d(12, 5), "stage": "done"}])
    # A-2: one revision — the first Checkpoint, a revise, a second Checkpoint; approved 5 h after the first one
    run_fixture(repo, "A-2", d(10), [(d(10, 0), d(10, 3)), (d(10, 4), d(10, 5))], 1, d(10, 5),
                [{"at": d(10, 6), "slice": "S1", "step": "commit", "state": "pass"}, {"at": d(10, 8), "stage": "done"}])
    # A-3: Auto — no human consent, not a reviewed plan
    run_fixture(repo, "A-3", d(9), [], 0, None, [{"at": d(9, 2), "stage": "done"}], auto=True)
    # A-4: approved in the baseline window
    run_fixture(repo, "A-4", d(40), [(d(40, 1), d(40, 2))], 0, d(40, 2), [{"at": d(40, 4), "stage": "done"}])
    runs = m.task_runs(repo)
    cur = m.plan_review(runs, NOW - timedelta(weeks=4), NOW)
    base = m.plan_review(runs, NOW - timedelta(weeks=8), NOW - timedelta(weeks=4))
    # M-9: plans approved by a human in the window, the share without a revision, the median Checkpoint → consent
    if (cur["plans"], cur["no_revision"]) != (2, 1) or abs(cur["no_revision_rate"] - 0.5) > 1e-9 \
            or cur["approve_median_h"] != 2.52 or cur["stamp"] or base["plans"] != 1:
        fails.append(f"M-9: 2 plans (Auto excluded), 1 without revision, median (2 min, 5 h) = 2.52 h, baseline 1: "
                         f"{cur} {base}")
    empty = m.plan_review([], NOW - timedelta(weeks=4), NOW)
    if empty["plans"] != 0 or empty["no_revision_rate"] is not None or empty["approve_median_h"] is not None \
            or empty["stamp"]:
        fails.append(f"M-9: no runs → no data, no warning: {empty}")
    stamped = [{"key": f"S-{i}", "started": d(5), "checkpoint": d(5, 1), "approved": d(5, 1.01), "revisions": 0,
                "slices_end": None, "end": d(5, 2)} for i in range(5)]
    if not m.plan_review(stamped, NOW - timedelta(weeks=4), NOW)["stamp"]:
        fails.append("M-9: 5 plans, all without revision, approved within a minute → the rubber-stamp warning")

    # M-10: cost by phase — subagent records by their time; the main thread (SessionEnd) is not split
    mtok = lambda usd: int(usd * 1_000_000 / 2)          # input tokens costing `usd` at $2 per million
    rec = lambda when, usd, event="SubagentStop": {"ts": H(when), "event": event, "models": {"claude-sonnet-5-5": 1},
                                                   "input": mtok(usd), "output": 0, "cache_read": 0, "cache_write": 0}
    usage = [rec(d(12, 0.5), 1.0),            # A-1 specification and plan
             rec(d(12, 2), 2.0),              # A-1 building
             rec(d(12, 4), 0.5),              # A-1 closing (PR rounds)
             rec(d(10, 3.5), 1.0),            # A-2 between the first Checkpoint and consent: spec/plan and a revision
             rec(d(11), 1.0),                 # no run at that time
             rec(d(12, 5), 3.0, "SessionEnd")]  # the whole main thread
    prices = {"sonnet": {"input": 2, "output": 10, "cache_read": 0.2, "cache_write": 2.5}}
    pc = m.phase_cost(runs, usage, prices, NOW - timedelta(weeks=4), NOW)
    want = {"spec_plan": 2.0, "build": 2.0, "close": 0.5, "outside_tasks": 1.0, "main_thread": 3.0, "revisions": 1.0}
    if any(abs((pc.get(k) or 0) - v) > 1e-9 for k, v in want.items()):
        fails.append(f"M-10: cost by phase {want}: {pc}")
    if m.phase_cost(runs, None, prices, NOW - timedelta(weeks=4), NOW) is not None:
        fails.append("M-10: without usage.jsonl the cost by phase is unknown (None), not zero")

    # M-10b: the report shows both sections; without data it says so and warns of nothing
    res = m.compute(repo, now=NOW, weeks=4, revert_days=7, prices=prices, prs=None)
    if res["current"].get("plan_review", {}).get("plans") != 2:
        fails.append(f"M-10b: compute() puts the plan review into the window: {res['current'].get('plan_review')}")
    res["current"]["phase_cost"] = pc
    m.write_report(repo, res)
    md = (repo / ".tf" / "reports" / "metrics.md").read_text(encoding="utf-8")
    if "## Plan review" not in md or "50%" not in md or "## Cost by phase" not in md or "main thread" not in md \
            or "rubber stamp" in md:
        fails.append(f"M-10b: the report sections for the plan review and the cost by phase: {md}")
    return fails


def churn_cases(m, repo: Path) -> list[str]:
    fails = []
    d = lambda days: NOW - timedelta(days=days)
    git(repo, "init", "-q", "-b", "main")

    def put(msg: str, when: datetime, files: dict) -> str:
        for name, text in files.items():
            p = repo / name
            if text is None:
                git(repo, "rm", "-q", name)
                continue
            if isinstance(text, bytes):
                p.write_bytes(text)
            else:
                p.write_text(text, encoding="utf-8")
            git(repo, "add", name)
        git(repo, "commit", "-q", "-m", msg, when=when)
        return git(repo, "rev-parse", "HEAD")

    a = [f"a{i}" for i in range(10)]
    put("feat: a (#1)", d(40), {"a.txt": "\n".join(a) + "\n"})                         # 10 lines
    b = a[:3] + ["B0", "B1", "B2"] + a[6:]
    put("fix: b (#2)", d(35), {"a.txt": "\n".join(b) + "\n"})                          # 3 of A's lines changed in 5 days
    put("feat: d (#3)", d(22), {"b.txt": "d0\nd1\nd2\nd3\n", "bin.dat": b"\x00\x01\x02"})  # binary: not counted
    c = ["C0", "C1"] + b[2:]
    put("feat: c (#4)", d(20), {"a.txt": "\n".join(c) + "\n"})                         # 2 lines; A's window is over
    git(repo, "mv", "a.txt", "c.txt")
    git(repo, "commit", "-q", "-m", "refactor: rename (#5)", when=d(18))               # a rename: C's lines survive
    put("chore(release): 1.0.0", d(17), {"VERSION": "1.0.0\n"})                        # a release: not a change
    put("fix: drop b (#6)", d(16), {"b.txt": None})                                    # D's lines gone within 14 days
    put("feat: fresh (#7)", d(5), {"e.txt": "e\n"})                                    # younger than 14 days: pending
    log = m.git_log(repo)
    cur = m.churn(repo, log, NOW - timedelta(weeks=4), NOW, NOW)
    base = m.churn(repo, log, NOW - timedelta(weeks=8), NOW - timedelta(weeks=4), NOW)
    # M-11: lines of a change changed again within 14 days of it, against the lines it added; per change and the median
    if (cur["changes"], cur["added"], cur["churned"], cur["pending"]) != (2, 6, 4, 1) \
            or abs(cur["rate"] - 4 / 6) > 1e-9 or cur["median"] != 0.5:
        fails.append(f"M-11: current — C 0/2 (survives the rename), D 4/4 (file deleted), fresh pending: {cur}")
    if (base["changes"], base["added"], base["churned"]) != (2, 13, 3) or base["median"] != 0.15:
        fails.append(f"M-11: baseline — A 3/10, B 0/3, median 0.15: {base}")
    top = cur["top"][0] if cur["top"] else {}
    if top.get("subject") != "feat: d (#3)" or top.get("rate") != 1.0 or (top.get("added"), top.get("churned")) != (4, 4):
        fails.append(f"M-11: the change with the highest share first, with its subject: {cur['top']}")
    res = m.compute(repo, now=NOW, weeks=4, revert_days=7, prices={}, prs=None)
    m.write_report(repo, res)
    md = (repo / ".tf" / "reports" / "metrics.md").read_text(encoding="utf-8")
    if res["current"].get("churn", {}).get("churned") != 4 or "Lines changed again within 14 days" not in md \
            or "feat: d (#3)" not in md:
        fails.append(f"M-11: churn in compute() and in the report: {md}")
    return fails


def interventions_cases(m, repo: Path) -> list[str]:
    """M-12: human interventions per task from run.json and the task's events.jsonl (the window by the run's start)."""
    fails = []
    d = lambda days, hours=0.0: NOW - timedelta(days=days) + timedelta(hours=hours)

    def put(key: str, started: datetime, waits: list, events: list, **extra) -> None:
        run = repo / ".tf" / "runs" / key
        run.mkdir(parents=True, exist_ok=True)
        meta = {"key": key, "task_dir": f"docs/project/changes/{key}", "started_at": H(started), "stage": "done",
                "waits": waits, **extra}
        (run / "run.json").write_text(json.dumps(meta), encoding="utf-8")
        task = repo / "docs" / "project" / "changes" / key
        task.mkdir(parents=True, exist_ok=True)
        (task / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events) + "not json\n",
                                           encoding="utf-8")

    stop = lambda at, code=None: dict({"from": H(at), "to": H(at + timedelta(hours=1)), "needs": "stop"},
                                      **({"code": code} if code else {}))
    # B-1 (Auto): a STOP with a code, an old STOP without one, an area consent, a human answer; the process's
    # question and answer-like entries of a process are not a human's
    put("B-1", d(12), [stop(d(12, 1), "permissions"), stop(d(12, 3))],
        [{"type": "question", "by": "process:tf"}, {"type": "answer", "by": "human:ala"},
         {"type": "answer", "by": "process:tf"}, {"type": "revise", "by": "human:ala"}],
        auto=True, area_approvals=[{"fingerprint": "x", "by": "human:ala"}])
    # B-2: a plan wait (not an intervention), a revision, an open STOP (question)
    put("B-2", d(10), [{"from": H(d(10, 1)), "to": H(d(10, 2)), "needs": "plan"}], [],
        revisions=[{"target": "plan", "by": "human:ala", "at": H(d(10, 2))}],
        stage="needs", needs="stop", stop_code="question", needs_at=H(d(10, 5)))
    # B-3 (Auto): no intervention; B-4: the baseline window, one STOP
    put("B-3", d(8), [], [], auto=True)
    put("B-4", d(40), [stop(d(40, 1), "push")], [])
    # B-5: a human took the task over (finished it by hand)
    put("B-5", d(6), [], [], takeover={"by": "human:ala", "at": H(d(6, 2)), "stage": "slices"})
    runs = m.task_runs(repo)
    cur = m.interventions(runs, NOW - timedelta(weeks=4), NOW)
    base = m.interventions(runs, NOW - timedelta(weeks=8), NOW - timedelta(weeks=4))
    want = {"tasks": 4, "stops": 3, "answers": 1, "revisions": 1, "area_approvals": 1, "takeovers": 1, "total": 7,
            "per_task": 1.75, "untouched": 1, "auto_tasks": 2, "auto_untouched": 1}
    if any(cur.get(k) != v for k, v in want.items()) or abs((cur.get("untouched_rate") or 0) - 1 / 4) > 1e-9 \
            or cur.get("stop_codes") != {"permissions": 1, "question": 1, "unknown": 1}:
        fails.append(f"M-12: interventions in the current window {want}, codes permissions/question/unknown: {cur}")
    if (base.get("tasks"), base.get("stops"), base.get("untouched"), base.get("stop_codes")) != (1, 1, 0, {"push": 1}):
        fails.append(f"M-12: the baseline window — one task, one STOP (push): {base}")
    empty = m.interventions([], NOW - timedelta(weeks=4), NOW)
    if empty.get("tasks") != 0 or empty.get("per_task") is not None or empty.get("untouched_rate") is not None:
        fails.append(f"M-12: no runs → no data (None), not zero: {empty}")
    res = m.compute(repo, now=NOW, weeks=4, revert_days=7, prices={}, prs=None)
    m.write_report(repo, res)
    md = (repo / ".tf" / "reports" / "metrics.md").read_text(encoding="utf-8")
    if res["current"].get("interventions", {}).get("tasks") != 4 or "## Human interventions per task" not in md \
            or "permissions 1" not in md or "25%" not in md or "Taken over by a human" not in md:
        fails.append(f"M-12: compute() and the report section: {res['current'].get('interventions')} {md[-900:]}")
    return fails


def main() -> int:
    fails = []
    m = load()
    with tempfile.TemporaryDirectory() as t:
        repo = Path(t) / "p"
        repo.mkdir()
        build(repo)
        logs = repo / ".tf" / "logs"
        logs.mkdir(parents=True)
        usage = [{"ts": (NOW - timedelta(days=12)).isoformat(), "models": {"claude-sonnet-5-5": 1},
                  "input": 1_000_000, "output": 0, "cache_read": 0, "cache_write": 0},
                 {"ts": (NOW - timedelta(days=40)).isoformat(), "models": {"claude-sonnet-5-5": 1},
                  "input": 500_000, "output": 0, "cache_read": 0, "cache_write": 0}]
        (logs / "usage.jsonl").write_text("\n".join(json.dumps(u) for u in usage) + "\n", encoding="utf-8")
        prices = {"sonnet": {"input": 2, "output": 10, "cache_read": 0.2, "cache_write": 2.5}}

        res = m.compute(repo, now=NOW, weeks=4, revert_days=7, prices=prices, prs=None)
        cur, base = res["current"], res["baseline"]
        # M-1: changes without releases and reverts; 5 changes in the current window (export, import, totals, rounding, fresh)
        if cur["changes"] != 5 or base["changes"] != 2:
            fails.append(f"M-1: changes on the main line without chore(release) and revert commits: {cur['changes']}/"
                         f"{base['changes']}")
        # M-2: reverts — import reverted within 7 days; fresh (2 days) in progress, outside the denominator
        if (cur["reverted"], cur["pending"], cur["accepted"]) != (1, 1, 3) or abs(cur["revert_rate"] - 0.25) > 1e-9:
            fails.append(f"M-2: reverted 1, in progress 1, accepted 3, revert rate 1/4: {cur}")
        # M-3: rework causes from the trailer; an unknown value (also a former Polish one) → unknown
        if cur["rework_causes"] != {"spec-gap": 1, "unknown": 1}:
            fails.append(f"M-3: Rework-Cause: {cur['rework_causes']}")
        # M-4: cost from usage.jsonl in the window; cost of an accepted change = cost / accepted; a mark for no human work
        if abs((cur["cost_usd"] or 0) - 2.0) > 1e-9 or abs((cur["cost_per_accepted"] or 0) - 2.0 / 3) > 1e-9 \
                or abs((base["cost_usd"] or 0) - 1.0) > 1e-9 or cur.get("human_time") is not False:
            fails.append(f"M-4: cost $2, per accepted change $0.667, baseline $1, without human time: {cur} {base}")
        # M-5: without PR data the cycle time is unknown (not zero)
        if cur["cycle_median_h"] is not None:
            fails.append(f"M-5: without the PR history the median cycle time = no data: {cur['cycle_median_h']}")

        # M-6: the PR history from gh (a stub in PATH): the median from opening to merge in the window, the number of commits per PR
        bin_dir = Path(t) / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        old = os.environ["PATH"]
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{old}"
        try:
            prs = m.pr_history(repo)
        finally:
            os.environ["PATH"] = old
        res2 = m.compute(repo, now=NOW, weeks=4, revert_days=7, prices=prices, prs=prs)
        c2, b2 = res2["current"], res2["baseline"]
        if c2["cycle_median_h"] != 14.0 or c2["prs"] != 2 or c2["commits_per_pr_median"] != 1.5 \
                or b2["cycle_median_h"] != 26.0:
            fails.append(f"M-6: the cycle time from PRs (4 h and 24 h → median 14 h), baseline 26 h, commits per PR 1.5: "
                         f"{c2} {b2}")
        # M-13: a human's voice in a PR — a comment or a review not by a bot and without the factory's round marker
        if (c2.get("human_comments"), c2.get("prs_without_human")) != (1, 1) \
                or abs((c2.get("prs_without_human_rate") or 0) - 0.5) > 1e-9 \
                or (b2.get("human_comments"), b2.get("prs_without_human")) != (1, 0):
            fails.append(f"M-13: one human comment (PR 1), PR 2 only bots and the marker → without a human (50%); "
                         f"baseline an approval: {c2} {b2}")
        old_gh = [{k: v for k, v in p.items() if k not in ("comments", "reviews")} for p in prs]
        c3 = m.compute(repo, now=NOW, weeks=4, revert_days=7, prices=prices, prs=old_gh)["current"]
        if c3.get("human_comments") is not None or c3.get("prs_without_human_rate") is not None:
            fails.append(f"M-13: a PR history without comments → no data (None), not zero: {c3}")
        if m.pr_history(Path(t) / "missing") != []:
            fails.append("M-6: without gh or outside a repository the PR history is empty, no exception")

        # M-7: the .md and .json report in .tf/reports/, the acceptance definition in the header, current and baseline columns
        out = m.write_report(repo, res2)
        md = (repo / ".tf" / "reports" / "metrics.md").read_text(encoding="utf-8")
        js = json.loads((repo / ".tf" / "reports" / "metrics.json").read_text(encoding="utf-8"))
        if out != repo / ".tf" / "reports" / "metrics.md" or "not reverted for 7 days" not in md \
                or "Revert rate" not in md or "without human work" not in md or js["current"]["changes"] != 5 \
                or "Merged PRs without a human comment or review" not in md or "tf:pr-round" not in md:
            fails.append(f"M-7: the metrics.md and metrics.json report: {md[:400]}")

        # M-7b: failed tool calls of the tasks' runs in the window, summed per call kind (failures.json of each run)
        for i, (at, errs) in enumerate([((NOW - timedelta(days=2)).isoformat(), 3), ((NOW - timedelta(days=5)).isoformat(), 1),
                                        ((NOW - timedelta(days=60)).isoformat(), 9)]):
            d = repo / ".tf" / "runs" / f"K-{i}"
            d.mkdir(parents=True, exist_ok=True)
            (d / "failures.json").write_text(json.dumps({"at": at, "calls": 10, "errors": errs, "failed": [
                {"label": "run_report.py start", "n": 2, "errors": errs, "example": "unrecognized arguments"}]}))
        tfail = m.tool_failures(repo, NOW - timedelta(weeks=4), NOW)
        m.write_report(repo, dict(res2, tool_failures=tfail))
        md = (repo / ".tf" / "reports" / "metrics.md").read_text(encoding="utf-8")
        if tfail["runs"] != 2 or tfail["errors"] != 4 or tfail["top"][0]["errors"] != 4 \
                or "## Failed tool calls in tasks" not in md or "`run_report.py start` | 4" not in md:
            fails.append(f"M-7b: failed tool calls from the runs in the window: {tfail} {md[-500:]}")

    # M-9 … M-11 (plan points 9, 11, 16): the plan review, the cost by phase, lines changed again within 14 days
    with tempfile.TemporaryDirectory() as t:
        fails += plan_and_phases(m, Path(t))
    with tempfile.TemporaryDirectory() as t:
        fails += churn_cases(m, Path(t))
    with tempfile.TemporaryDirectory() as t:
        fails += interventions_cases(m, Path(t))

    # M-8: `tf metrics` in the launcher starts the engine (help without an error)
    tf = (ENGINE / "tf.py").read_text(encoding="utf-8")
    if "metrics" not in tf.split('"""')[1] or '"metrics"' not in tf:
        fails.append("M-8: tf metrics in the launcher's help and dispatch")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} factory metrics: {CASES - len(fails)}/{CASES}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

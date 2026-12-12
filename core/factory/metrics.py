#!/usr/bin/env python3
"""Factory effectiveness metrics (B3): whether changes made with the factory are accepted, reverted, and what they cost.

  python3 .tf/factory/metrics.py                    # the last 4 weeks against the 4 weeks before
  python3 .tf/factory/metrics.py --weeks 2 --revert-days 14
  python3 .tf/factory/metrics.py --no-gh            # without PR history (git only)
  tf metrics [options]
  python3 .tf/factory/metrics.py --after-update [--json]   # whether anything got worse after the last factory update

Counts from git (main line, `--first-parent`, without `chore(release)` and revert commits):
- changes and accepted changes — accepted = merged and not reverted within N days (`--revert-days`, default 7);
  changes younger than N days are "in progress" and do not enter the percentage;
- revert rate — the main quality indicator;
- rework causes from the `Rework-Cause:` trailer (spec-gap, agent-error, requirement-change, unknown; any other value,
  including the pre-19.0.0 Polish ones in old commits, counts as unknown);
- token cost from `.tf/logs/usage.jsonl` (price list `prices_usd_per_mtok`) and the cost of an accepted change — without human labor;
- from PR history (`gh pr list`, when available): median time from PR opening to merge and the number of commits per PR;
  human comments and reviews (not a bot, without the factory's `<!-- tf:pr-round -->` marker) and the share of merged
  PRs without one.
- plan review (`.tf/runs/<KEY>/run.json` waits and revisions, the consent in `task.json`): plans approved by a human,
  the share without a revision, the median from the first Checkpoint to consent; many plans, none revised, approved
  within minutes → a "rubber stamp" note;
- human interventions per task (the tasks started in the window; run.json `waits` with the STOP code, `revisions`,
  `area_approvals`, `takeover` and the human's answers in the task's `events.jsonl`): STOPs by code, answers, revisions,
  area consents, takeovers, interventions per task and the share of tasks without one (Auto separately; the plan consent not counted);
- cost by phase: subagent records of `usage.jsonl` by the phase of the run they fall into (specification and plan,
  building, closing; plan revisions); the main thread has one record per session and is shown unsplit;
- lines changed again within 14 days: of the lines a change added, the share the main line changed or deleted within
  14 days (`git diff -U0`, renames followed) — per change, the median and the highest five.
The number of changes by itself is not a goal — it is easy to inflate. Report: `.tf/reports/metrics.md` and `metrics.json`.

`--after-update` (step H29, decision D13): the latest copy in `.tf/backup/` marks the moment of the factory update
and the version before it. The window after the update (up to 14 days) is compared with a window of the same length before it:
revert rate (a warning on a rise of ≥ 15 points when both windows have ≥ 5 settled changes),
hook blocks from `.tf/logs/hook-blocks.jsonl` (≥ 5 after and at least a twofold rise) and hook errors from
`.tf/logs/hook-errors.jsonl` (≥ 3 after and more than a twofold rise). The warning gives the rollback command
(`update.py --rollback`); the factory does not roll back by itself — with few changes this indicator is noisy.
"""
from __future__ import annotations

import os
import sys

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")  # child processes (build.py, tests, hooks) also write and read UTF-8

sys.dont_write_bytecode = True   # the engine in .tf/factory/ without __pycache__ (like node_modules — code only)
import argparse
import importlib.util
import json
import re
import shutil
import statistics
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAUSES = ("spec-gap", "agent-error", "requirement-change", "unknown")
RELEASE = re.compile(r"^chore\(release\)")
REVERT_SUBJECT = re.compile(r'^(Revert "|revert(\([^)]*\))?!?:)')
REVERTS_SHA = re.compile(r"This reverts commit ([0-9a-f]{7,40})")
CAUSE_RE = re.compile(r"^Rework-Cause:\s*(\S+)", re.M | re.I)


def _cost_module():
    spec = importlib.util.spec_from_file_location("tf_cost_report", Path(__file__).resolve().parent / "cost_report.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git_log(repo: Path) -> list[dict]:
    """Main-line commits (newest first): sha, time, subject, body."""
    try:
        out = subprocess.run(["git", "-C", str(repo), "log", "--first-parent", "--format=%H%x1f%ct%x1f%B%x1e", "HEAD"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    if out.returncode != 0:
        return []
    rows = []
    for rec in out.stdout.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, ts, body = rec.split("\x1f", 2)
        rows.append({"sha": sha, "ts": datetime.fromtimestamp(int(ts), timezone.utc),
                     "subject": body.split("\n", 1)[0].strip(), "body": body})
    return rows


def pr_history(repo: Path) -> list[dict]:
    """Merged PRs from `gh` (number, createdAt, mergedAt, commits, comments, reviews); without `gh`, without login or outside a repo — []."""
    if not shutil.which("gh") or not repo.is_dir():
        return []
    try:
        r = subprocess.run(["gh", "pr", "list", "--state", "merged", "--limit", "500", "--json",
                            "number,createdAt,mergedAt,commits,comments,reviews"], cwd=repo, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        data = json.loads(r.stdout) if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def _parse(ts: str) -> datetime | None:
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _usage(repo: Path) -> list[dict] | None:
    log = repo / ".tf" / "logs" / "usage.jsonl"
    if not log.exists():
        return None
    out = []
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


PR_MARK = "<!-- tf:pr-round -->"   # the factory's own answers in a PR round (work.py, references/pr-round.md)


def human_voices(pr: dict) -> int | None:
    """A human's comments and reviews in a PR: not by a bot (`is_bot`, a login with `[bot]` or `app/`) and without the
    factory's round marker. The factory writes from the human's account, so the author decides nothing; an agent's
    comment without the marker counts as a human's. None: the history has no comments (an older `gh`)."""
    if "comments" not in pr and "reviews" not in pr:
        return None
    n = 0
    for c in (pr.get("comments") or []) + (pr.get("reviews") or []):
        if not isinstance(c, dict):
            continue
        a = c.get("author") or {}
        login = str(a.get("login") or "")
        if a.get("is_bot") or login.endswith("[bot]") or login.startswith("app/") or PR_MARK in str(c.get("body") or ""):
            continue
        n += 1
    return n


def _window(commits: list[dict], start: datetime, end: datetime, reverts: dict, now: datetime, revert_days: int,
            usage: list[dict] | None, prices: dict, prs: list[dict] | None) -> dict:
    changes = [c for c in commits if start < c["ts"] <= end]
    limit = timedelta(days=revert_days)
    reverted = [c for c in changes if c["sha"] in reverts and reverts[c["sha"]] - c["ts"] <= limit]
    pending = [c for c in changes if c not in reverted and now - c["ts"] < limit]
    decided = len(changes) - len(pending)
    accepted = decided - len(reverted)
    causes: dict[str, int] = {}
    for c in changes:
        for v in CAUSE_RE.findall(c["body"]):
            v = v.lower() if v.lower() in CAUSES else "unknown"
            causes[v] = causes.get(v, 0) + 1
    cost = None
    if usage is not None:
        rc = _cost_module().record_cost
        cost = 0.0
        for u in usage:
            ts = _parse(u.get("ts") or "")
            if ts and start < ts <= end:
                cost += rc(u, prices) or 0.0
    w = {"from": start.isoformat(), "to": end.isoformat(), "changes": len(changes), "reverted": len(reverted),
         "pending": len(pending), "accepted": accepted,
         "revert_rate": (len(reverted) / decided) if decided else None,
         "rework_causes": causes, "cost_usd": cost,
         "cost_per_accepted": (cost / accepted) if cost is not None and accepted else None, "human_time": False,
         "prs": 0, "cycle_median_h": None, "commits_per_pr_median": None, "human_comments": None,
         "prs_without_human": None, "prs_without_human_rate": None}
    if prs:
        mine, voices = [], []
        for p in prs:
            created, merged = _parse(p.get("createdAt") or ""), _parse(p.get("mergedAt") or "")
            if created and merged and start < merged <= end:
                mine.append(((merged - created).total_seconds() / 3600, len(p.get("commits") or [])))
                voices.append(human_voices(p))
        known = [v for v in voices if v is not None]
        if known:
            w["human_comments"] = sum(known)
            w["prs_without_human"] = len([v for v in known if not v])
            w["prs_without_human_rate"] = w["prs_without_human"] / len(known)
        if mine:
            w["prs"] = len(mine)
            w["cycle_median_h"] = round(statistics.median(h for h, _ in mine), 2)
            w["commits_per_pr_median"] = statistics.median(n for _, n in mine)
    return w


def _reverts(log: list[dict]) -> dict[str, datetime]:
    """change sha → time of the first commit that reverts it."""
    reverts: dict[str, datetime] = {}
    for c in log:
        if REVERT_SUBJECT.match(c["subject"]):
            for sha in REVERTS_SHA.findall(c["body"]):
                full = next((x["sha"] for x in log if x["sha"].startswith(sha)), sha)
                reverts[full] = min(reverts.get(full, c["ts"]), c["ts"])
    return reverts


BACKUP = Path(".tf") / "backup"
BLOCKS = Path(".tf") / "logs" / "hook-blocks.jsonl"
ERRORS = Path(".tf") / "logs" / "hook-errors.jsonl"
ROLLBACK = "python3 .tf/factory/update.py --rollback"
MIN_DECIDED, REVERT_RISE, MIN_BLOCKS, MIN_ERRORS = 5, 0.15, 5, 3


def last_update(repo: Path) -> tuple[datetime, str] | None:
    """Time of the last update and the version before it — from the name and marker of the newest copy in `.tf/backup/`."""
    best = None
    for d in (repo / BACKUP).glob("*/backup.json") if (repo / BACKUP).is_dir() else []:
        m = re.match(r"(\d{8}-\d{6})-v", d.parent.name)
        if not m:
            continue
        try:
            at = datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").astimezone()   # the copy name is in local time
            version = str(json.loads(d.read_text(encoding="utf-8")).get("version") or "?")
        except (ValueError, OSError, AttributeError):
            continue
        if best is None or at > best[0]:
            best = (at.astimezone(timezone.utc), version)
    return best


def _events(path: Path, start: datetime, end: datetime) -> int:
    """Log entries (field `ts` in seconds) in the window (start, end]."""
    n = 0
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    for line in lines:
        try:
            ts = datetime.fromtimestamp(float(json.loads(line).get("ts")), timezone.utc)
        except (ValueError, TypeError, AttributeError, OverflowError, OSError):
            continue
        n += start < ts <= end
    return n


def update_health(repo: Path, now: datetime | None = None, days: int = 14, revert_days: int = 7) -> dict:
    """Comparison of the window after the last factory update with a window of the same length before it (D13: warns only)."""
    now = now or datetime.now(timezone.utc)
    up = last_update(repo)
    if up is None:
        return {"update": None, "warnings": [], "notes": ["no pre-update backup in .tf/backup/ — nothing to compare with "
                                                          "(every factory update makes a backup)"]}
    at, old = up
    try:
        new = json.loads((repo / ".claude" / "factory-manifest.json").read_text(encoding="utf-8")).get("version") or "?"
    except (OSError, ValueError, AttributeError):
        new = "?"
    res = compare_windows(repo, at, now, days, revert_days)
    return {"update": at.isoformat(), "from": old, "to": new, **res}


def compare_windows(repo: Path, at: datetime, now: datetime, days: int = 14, revert_days: int = 7) -> dict:
    """The same measures in a window after `at` and one of the same length before it (a factory update, a model change)."""
    span = min(timedelta(days=days), max(now - at, timedelta(0)))
    log = git_log(repo)
    reverts = _reverts(log)
    commits = [c for c in log if not RELEASE.match(c["subject"]) and not REVERT_SUBJECT.match(c["subject"])]
    side = {}
    for name, (a, b) in (("before", (at - span, at)), ("after", (at, at + span))):
        w = _window(commits, a, b, reverts, now, revert_days, None, {}, None)
        side[name] = {"decided": w["changes"] - w["pending"], "reverted": w["reverted"], "revert_rate": w["revert_rate"],
                      "blocks": _events(repo / BLOCKS, a, b), "errors": _events(repo / ERRORS, a, b)}
    before, after = side["before"], side["after"]
    warnings, notes = [], []
    if before["decided"] >= MIN_DECIDED and after["decided"] >= MIN_DECIDED:
        if after["revert_rate"] - before["revert_rate"] >= REVERT_RISE - 1e-9:
            warnings.append(f"revert rate rose from {before['revert_rate']:.0%} to {after['revert_rate']:.0%}")
    else:
        notes.append(f"too few decided changes to compare reverts ({before['decided']} before, "
                     f"{after['decided']} after; need at least {MIN_DECIDED} in each window)")
    if after["blocks"] >= MIN_BLOCKS and after["blocks"] >= 2 * before["blocks"]:
        warnings.append(f"hook blocks: {before['blocks']} before, {after['blocks']} after")
    if after["errors"] >= MIN_ERRORS and after["errors"] > 2 * before["errors"]:
        warnings.append(f"hook errors: {before['errors']} before, {after['errors']} after")
    return {"window_days": round(span.total_seconds() / 86400, 1),
            "before": before, "after": after, "warnings": warnings, "notes": notes,
            "rollback": ROLLBACK if warnings else None}


def _main_model(r: dict) -> str | None:
    models = r.get("models") if isinstance(r.get("models"), dict) else {}
    models = {m: v for m, v in models.items() if m and not m.startswith("<") and m != "unknown"}
    return max(models, key=lambda m: models[m] or 0) if models else None


def model_change(repo: Path, now: datetime | None = None, days: int = 14, revert_days: int = 7) -> dict:
    """Plan point 1, the passive signal: the main thread's model changed (`usage.jsonl`) — the first record of the model
    of the latest record, after records of another model — and the same measures before and after it."""
    now = now or datetime.now(timezone.utc)
    recs = []
    for r in _usage(repo) or []:
        ts = _parse(r.get("ts")) if isinstance(r, dict) else None
        model = _main_model(r) if ts and r.get("agent", "main") == "main" else None
        if model:
            recs.append((ts, model))
    recs.sort()
    if not recs:
        return {"change": None}
    latest = recs[-1][1]
    i = len(recs) - 1
    while i > 0 and recs[i - 1][1] == latest:
        i -= 1
    if i == 0:
        return {"change": None}
    at, prev = recs[i][0], recs[i - 1][1]
    return {"change": at.isoformat(), "from": prev, "to": latest, **compare_windows(repo, at, now, days, revert_days)}


def model_text(res: dict) -> str:
    if not res.get("change"):
        return ""
    head = (f"after the model change {res['from']} → {res['to']} ({res['change'][:10]}, windows of {res['window_days']} "
            "days)")
    if res["warnings"]:
        return (f"⚠ {head}: {'; '.join(res['warnings'])}. Check the skills with the new model "
                "(skill_review.py status; the review itself is paid and needs the human's consent).")
    return f"✓ {head}: no regression" + (f" ({'; '.join(res['notes'])})" if res.get("notes") else "")


def health_text(res: dict) -> str:
    if not res.get("update"):
        return "• after the factory update: " + "; ".join(res.get("notes") or [])
    head = f"after the factory update {res['from']} → {res['to']} ({res['update'][:10]}, windows of {res['window_days']} days)"
    if res["warnings"]:
        return (f"⚠ {head}: {'; '.join(res['warnings'])}. If the update caused this, go back to the previous version: "
                f"{ROLLBACK} (pre-update backup). The factory does not roll back by itself — the decision is yours.")
    return f"✓ {head}: no regression" + (f" ({'; '.join(res['notes'])})" if res.get("notes") else "")


def tool_failures(repo: Path, start: datetime, end: datetime) -> dict:
    """Failed tool calls of the tasks' runs in the window (`.tf/runs/*/failures.json`, written by `run_report.py finish`):
    which calls fail most often in real work — the cheapest place to improve the factory."""
    rows: dict[str, dict] = {}
    runs, calls, errors = 0, 0, 0
    for f in sorted((repo / ".tf" / "runs").glob("*/failures.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        at = _parse(str(d.get("at") or ""))
        if at is None or not (start <= at < end):
            continue
        runs += 1
        calls += int(d.get("calls") or 0)
        errors += int(d.get("errors") or 0)
        for r in d.get("failed") or []:
            row = rows.setdefault(str(r.get("label")), {"errors": 0, "n": 0, "runs": 0, "example": ""})
            row["errors"] += int(r.get("errors") or 0)
            row["n"] += int(r.get("n") or 0)
            row["runs"] += 1
            row["example"] = row["example"] or str(r.get("example") or "")
    top = sorted(({"label": k, **v} for k, v in rows.items()), key=lambda r: (-r["errors"], r["label"]))[:10]
    return {"runs": runs, "calls": calls, "errors": errors, "top": top}


STAMP_MIN_PLANS, STAMP_NO_REVISION, STAMP_MEDIAN_H = 5, 0.9, 5 / 60
CHURN_DAYS = 14


def task_runs(repo: Path) -> list[dict]:
    """The tasks' runs (`.tf/runs/<KEY>/run.json` + the plan consent from `task.json`): start, the first Checkpoint (a wait
    for the plan consent), consent, revisions, the last slice commit and the last timeline stamp."""
    out = []
    for f in sorted((repo / ".tf" / "runs").glob("*/run.json")):
        try:
            meta = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict) or not meta.get("key"):
            continue
        started = _parse(str(meta.get("started_at") or ""))
        waits = [_parse(str(w.get("from") or "")) for w in meta.get("waits") or []
                 if isinstance(w, dict) and w.get("needs") == "plan"]
        if meta.get("stage") == "needs" and meta.get("needs") == "plan":
            waits.append(_parse(str(meta.get("needs_at") or "")))
        waits = [w for w in waits if w]
        approved = None
        try:
            task = json.loads((repo / str(meta.get("task_dir") or "") / "task.json").read_text(encoding="utf-8"))
            ver = ((task.get("artifacts") or {}).get("plan.md") or {}).get("verified") or []
            approved = _parse(str(ver[-1].get("at") or "")) if ver and isinstance(ver[-1], dict) else None
        except (OSError, ValueError, AttributeError):
            pass
        tl = [e for e in meta.get("timeline") or [] if isinstance(e, dict)]
        stamps = [t for t in (_parse(str(e.get("at") or "")) for e in tl) if t]
        commits = [t for t in (_parse(str(e.get("at") or "")) for e in tl
                               if e.get("step") == "commit" and e.get("state") == "pass" and e.get("slice") != "PR") if t]
        ends = stamps + ([_parse(str(meta.get("updated_at") or ""))] if meta.get("updated_at") else [])
        stops = [str(w.get("code") or "unknown") for w in meta.get("waits") or []
                 if isinstance(w, dict) and w.get("needs") == "stop"]
        if meta.get("stage") == "needs" and meta.get("needs") == "stop":
            stops.append(str(meta.get("stop_code") or "unknown"))
        answers = 0
        try:
            for line in (repo / str(meta.get("task_dir") or "") / "events.jsonl").read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                answers += isinstance(e, dict) and e.get("type") == "answer" and str(e.get("by") or "").startswith("human:")
        except OSError:
            pass
        out.append({"key": meta["key"], "started": started, "checkpoint": min(waits) if waits else None,
                    "approved": approved, "revisions": len([r for r in meta.get("revisions") or [] if isinstance(r, dict)]),
                    "slices_end": max(commits) if commits else None,
                    "auto": bool(meta.get("auto")), "stops": stops, "answers": answers,
                    "takeover": isinstance(meta.get("takeover"), dict),
                    "area_approvals": len([a for a in meta.get("area_approvals") or [] if isinstance(a, dict)]),
                    "end": max([e for e in ends if e] or [started]) if started else None})
    return out


def plan_review(runs: list[dict], start: datetime, end: datetime) -> dict:
    """Point 9: the plans a human approved in the window — the share without a revision and the median time from the first
    Checkpoint to consent. Many plans, none revised, approved within minutes → the review may be a rubber stamp."""
    mine = [r for r in runs if r.get("approved") and start < r["approved"] <= end]
    clean = [r for r in mine if not r.get("revisions")]
    hours = [(r["approved"] - r["checkpoint"]).total_seconds() / 3600 for r in mine
             if r.get("checkpoint") and r["checkpoint"] <= r["approved"]]
    rate = len(clean) / len(mine) if mine else None
    median = round(statistics.median(hours), 2) if hours else None
    stamp = bool(len(mine) >= STAMP_MIN_PLANS and rate is not None and rate >= STAMP_NO_REVISION
                 and hours and statistics.median(hours) < STAMP_MEDIAN_H)
    return {"plans": len(mine), "no_revision": len(clean), "no_revision_rate": rate, "approve_median_h": median,
            "stamp": stamp}


def interventions(runs: list[dict], start: datetime, end: datetime) -> dict:
    """Human interventions per task (the tasks started in the window): STOPs by code (a wait recorded before the code was
    kept → `unknown`), the human's answers, plan revisions, area consents and takeovers (`run_state.py takeover`). The plan consent is the gate by design —
    not counted. A STOP and the answer that ends it count separately. `untouched`: tasks without an intervention."""
    mine = [r for r in runs if r.get("started") and start < r["started"] <= end]
    codes: dict[str, int] = {}
    for r in mine:
        for c in r.get("stops") or []:
            codes[c] = codes.get(c, 0) + 1
    count = lambda r: len(r.get("stops") or []) + (r.get("answers") or 0) + (r.get("revisions") or 0) \
        + (r.get("area_approvals") or 0) + bool(r.get("takeover"))
    total = sum(count(r) for r in mine)
    untouched = [r for r in mine if not count(r)]
    auto = [r for r in mine if r.get("auto")]
    n = len(mine)
    return {"tasks": n, "stops": sum(codes.values()), "stop_codes": dict(sorted(codes.items())),
            "answers": sum(r.get("answers") or 0 for r in mine), "revisions": sum(r.get("revisions") or 0 for r in mine),
            "area_approvals": sum(r.get("area_approvals") or 0 for r in mine),
            "takeovers": len([r for r in mine if r.get("takeover")]), "total": total,
            "per_task": round(total / n, 2) if n else None, "untouched": len(untouched),
            "untouched_rate": len(untouched) / n if n else None, "auto_tasks": len(auto),
            "auto_untouched": len([r for r in auto if not count(r)])}


def phase_cost(runs: list[dict], usage: list[dict] | None, prices: dict, start: datetime, end: datetime) -> dict | None:
    """Point 11: subagent cost (a `SubagentStop` record, at the subagent's end) by the phase of the run it falls into:
    specification and plan (until the plan consent), building (until the last slice commit), closing (until the last
    stamp). The main thread has one record per session (`SessionEnd`) — its cost is not split. `revisions`: the cost
    between the first Checkpoint and consent in runs with a revision."""
    if usage is None:
        return None
    rc = _cost_module().record_cost
    out = dict.fromkeys(("spec_plan", "build", "close", "outside_tasks", "main_thread", "revisions"), 0.0)
    for u in usage:
        ts = _parse(u.get("ts") or "")
        if not ts or not (start < ts <= end):
            continue
        cost = rc(u, prices) or 0.0
        if u.get("event") != "SubagentStop":
            out["main_thread"] += cost
            continue
        run = next((r for r in runs if r.get("started") and r.get("end") and r["started"] <= ts <= r["end"]), None)
        if run is None:
            out["outside_tasks"] += cost
            continue
        plan_end = run.get("approved") or run.get("slices_end") or run["end"]
        if ts <= plan_end:
            out["spec_plan"] += cost
            if run.get("revisions") and run.get("checkpoint") and ts >= run["checkpoint"]:
                out["revisions"] += cost
        elif run.get("slices_end") and ts <= run["slices_end"]:
            out["build"] += cost
        else:
            out["close"] += cost
    return out


def _git(repo: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _lines(repo: Path, a: str, b: str, side: str, paths: list[str] | None = None) -> dict[str, set[int]]:
    """From `git diff -U0 -M a b [-- paths]`: the line numbers added in `b` (side "+", by the new path) or removed from
    `a` (side "-", by the old path; a deleted file — all its lines). Binary files have no hunks."""
    out = _git(repo, "-c", "core.quotePath=false", "diff", "-U0", "-M", "--no-color", "--no-ext-diff", a, b,
               *(["--", *paths] if paths is not None else [])) or ""
    res: dict[str, set[int]] = {}
    old = new = None
    for ln in out.splitlines():
        if ln.startswith("--- "):
            old = None if ln[4:] == "/dev/null" else ln[6:]
        elif ln.startswith("+++ "):
            new = None if ln[4:] == "/dev/null" else ln[6:]
        elif ln.startswith("@@"):
            m = HUNK.match(ln)
            if not m:
                continue
            start, count, path = ((int(m.group(3)), m.group(4), new) if side == "+" else (int(m.group(1)), m.group(2), old))
            n = 1 if count is None else int(count)
            if path and n:
                res.setdefault(path, set()).update(range(start, start + n))
    return res


def _removed(repo: Path, sha: str, later: str, added: dict[str, set[int]]) -> dict[str, set[int]]:
    """The lines of the change's files removed by `later` — the diff limited to those files (the whole tree is slow on a
    long history). A file that looks deleted is checked for a rename (name-status of the added files only)."""
    removed = _lines(repo, sha, later, "-", sorted(added))
    gone = [p for p, v in added.items() if v and len(removed.get(p, ())) and
            not (_git(repo, "cat-file", "-e", f"{later}:{p}") is not None)]
    if gone:
        new = (_git(repo, "-c", "core.quotePath=false", "diff", "--no-renames", "--name-only", "--diff-filter=A", sha, later) or "").split("\n")
        status = (_git(repo, "-c", "core.quotePath=false", "diff", "--name-status", "-z", "-M", sha, later, "--",
                       *gone, *[n for n in new if n]) or "").split("\0")
        renamed = {status[i + 1]: status[i + 2] for i in range(len(status) - 2) if status[i].startswith("R")}
        for p in gone:
            if p in renamed:
                removed[p] = _lines(repo, sha, later, "-", [p, renamed[p]]).get(p, set())
    return removed


def churn(repo: Path, log: list[dict], start: datetime, end: datetime, now: datetime, days: int = CHURN_DAYS) -> dict:
    """Point 16: of the lines a change added, how many were changed again (or deleted) within `days` days: the lines it
    added (`git diff -U0` against its first parent) that the diff from it to the last main-line commit at most `days` days
    later removes or replaces (a rename is followed, `-M`). Changes younger than `days` are pending."""
    limit = timedelta(days=days)
    changes = [c for c in log if start < c["ts"] <= end and not RELEASE.match(c["subject"])
               and not REVERT_SUBJECT.match(c["subject"])]
    pending = [c for c in changes if now - c["ts"] < limit]
    rows = []
    for c in changes:
        if c in pending:
            continue
        parent = (_git(repo, "rev-parse", "--verify", "-q", f"{c['sha']}^1") or "").strip()
        base = parent or (_git(repo, "hash-object", "-t", "tree", "/dev/null") or "").strip()
        added = _lines(repo, base, c["sha"], "+") if base else {}
        total = sum(len(v) for v in added.values())
        if not total:
            continue
        later = next((x for x in log if x["ts"] <= c["ts"] + limit), c)     # the log is newest first
        removed = _removed(repo, c["sha"], later["sha"], added) if later["sha"] != c["sha"] else {}
        changed = sum(len(v & removed.get(p, set())) for p, v in added.items())
        kept = total - changed
        rows.append({"sha": c["sha"][:12], "subject": c["subject"][:80], "added": total, "churned": total - kept,
                     "rate": round((total - kept) / total, 4)})
    added_all = sum(r["added"] for r in rows)
    churned = sum(r["churned"] for r in rows)
    return {"days": days, "changes": len(rows), "pending": len(pending), "added": added_all, "churned": churned,
            "rate": churned / added_all if added_all else None,
            "median": round(statistics.median(r["rate"] for r in rows), 4) if rows else None,
            "top": sorted(rows, key=lambda r: (-r["rate"], -r["churned"]))[:5]}


def compute(repo: Path, now: datetime | None = None, weeks: int = 4, revert_days: int = 7, prices: dict | None = None,
            prs: list[dict] | None = None) -> dict:
    """The current window (the last `weeks` weeks) and the base window (`weeks` weeks earlier)."""
    now = now or datetime.now(timezone.utc)
    log = git_log(repo)
    reverts = _reverts(log)
    commits = [c for c in log if not RELEASE.match(c["subject"]) and not REVERT_SUBJECT.match(c["subject"])]
    if prices is None:
        try:
            prices = _cost_module()._tf_config(repo).get("prices_usd_per_mtok") or {}
        except Exception:   # no project configuration — cost without a price list is zero, the report says where prices come from
            prices = {}
    usage = _usage(repo)
    span = timedelta(weeks=weeks)
    args = (reverts, now, revert_days, usage, prices, prs)
    runs = task_runs(repo)
    windows = {}
    for name, (a, b) in (("current", (now - span, now)), ("baseline", (now - 2 * span, now - span))):
        w = _window(commits, a, b, *args)
        w["plan_review"] = plan_review(runs, a, b)
        w["interventions"] = interventions(runs, a, b)
        w["phase_cost"] = phase_cost(runs, usage, prices, a, b)
        w["churn"] = churn(repo, log, a, b, now)
        windows[name] = w
    return {"generated": now.isoformat(), "weeks": weeks, "revert_days": revert_days, "pr_history": bool(prs),
            **windows, "tool_failures": tool_failures(repo, now - span, now)}


def _fmt(v, kind: str) -> str:
    if v is None:
        return "—"
    if kind == "pct":
        return f"{v:.0%}"
    if kind == "usd":
        return f"${v:.2f}"
    if kind == "h":
        return f"{v:.1f} h"
    return str(v)


def _table(rows: list[tuple], cur: dict | None, base: dict | None) -> list[str]:
    out = ["| Metric | Current | Baseline |", "|---|---|---|"]
    return out + [f"| {label} | {_fmt((cur or {}).get(key), kind)} | {_fmt((base or {}).get(key), kind)} |"
                  for label, key, kind in rows]


def review_sections(cur: dict, base: dict) -> list[str]:
    """The plan review (point 9), the cost by phase (point 11) and the lines changed again (point 16)."""
    lines = ["", "## Plan review (Checkpoint → consent)", ""]
    pc, pb = cur.get("plan_review") or {}, base.get("plan_review") or {}
    if pc.get("plans") or pb.get("plans"):
        lines += _table([("Plans approved by a human", "plans", "n"), ("Approved without a revision", "no_revision_rate", "pct"),
                         ("Median time from the first Checkpoint to consent", "approve_median_h", "h")], pc, pb)
        if pc.get("stamp"):
            lines += ["", f"⚠ {pc['plans']} plans, {pc['no_revision_rate']:.0%} without a revision, consent within "
                          f"{pc['approve_median_h'] * 60:.0f} min (median): the review may be a rubber stamp. Compare with "
                          "the reverts and the `scope fail` rounds of the same tasks before you drop or shorten it."]
    else:
        lines.append("No plan approved by a human in either window (Auto runs have no consent).")
    lines += ["", "## Human interventions per task", ""]
    ic, ib = cur.get("interventions") or {}, base.get("interventions") or {}
    if ic.get("tasks") or ib.get("tasks"):
        lines += _table([("Tasks started", "tasks", "n"), ("STOPs", "stops", "n"), ("Human answers", "answers", "n"),
                         ("Plan revisions", "revisions", "n"), ("Area consents (gated areas)", "area_approvals", "n"),
                         ("Taken over by a human (finished by hand)", "takeovers", "n"),
                         ("Interventions per task", "per_task", "n"), ("Tasks without an intervention", "untouched_rate", "pct"),
                         ("Of which Auto tasks", "auto_tasks", "n"), ("Auto tasks without an intervention", "auto_untouched", "n")],
                        ic, ib)
        if ic.get("stop_codes"):
            lines += ["", "STOPs by code (current window): "
                      + ", ".join(f"{k} {v}" for k, v in ic["stop_codes"].items()) + "."]
        lines.append("The plan consent is not counted (the gate by design); a STOP and its answer count separately.")
    else:
        lines.append("No task started in either window.")
    lines += ["", "## Cost by phase (subagents)", ""]
    cc, cb = cur.get("phase_cost"), base.get("phase_cost")
    if cc is None and cb is None:
        lines.append("No `.tf/logs/usage.jsonl` — cost unknown.")
    else:
        lines += _table([("Specification and plan (until consent)", "spec_plan", "usd"), ("Building (slices)", "build", "usd"),
                         ("Closing (after the last slice: PR rounds)", "close", "usd"),
                         ("Of which plan revisions (first Checkpoint → consent)", "revisions", "usd"),
                         ("Subagents outside a task's run", "outside_tasks", "usd"),
                         ("The main thread (one record per session — not split by phase)", "main_thread", "usd")], cc, cb)
    ch, chb = cur.get("churn") or {}, base.get("churn") or {}
    days = ch.get("days") or CHURN_DAYS
    lines += ["", f"## Lines changed again within {days} days", ""]
    if ch.get("changes") or chb.get("changes"):
        lines += _table([("Changes counted (older than the threshold)", "changes", "n"),
                         ("Changes pending (younger)", "pending", "n"),
                         ("Share of added lines changed again", "rate", "pct"),
                         ("Median share per change", "median", "pct")], ch, chb)
        if ch.get("top"):
            lines += ["", "| Change (current window) | Added | Changed again | Share |", "|---|---|---|---|"]
            lines += [f"| {r['subject'].replace('|', '/')} | {r['added']} | {r['churned']} | {r['rate']:.0%} |"
                      for r in ch["top"]]
    else:
        lines.append(f"No change older than {days} days with added lines in either window.")
    return lines


def write_report(repo: Path, res: dict) -> Path:
    out = repo / ".tf" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    cur, base = res["current"], res["baseline"]
    rows = [("Changes (main line, without releases and reverts)", "changes", "n"),
            ("Accepted", "accepted", "n"), ("Reverted", "reverted", "n"), ("Pending (younger than the threshold)", "pending", "n"),
            ("Revert rate", "revert_rate", "pct"), ("Token cost (without human work)", "cost_usd", "usd"),
            ("Cost per accepted change (without human work)", "cost_per_accepted", "usd"),
            ("Merged PRs (PR history)", "prs", "n"), ("Median time from PR open to merge", "cycle_median_h", "h"),
            ("Median commits per PR", "commits_per_pr_median", "n"),
            ("Human comments and reviews in merged PRs", "human_comments", "n"),
            ("Merged PRs without a human comment or review", "prs_without_human_rate", "pct")]
    lines = [f"# Factory metrics — {res['generated'][:10]}", "",
             f"Accepted change = merged and not reverted for {res['revert_days']} days (a new definition = a new series). "
             f"Current window: last {res['weeks']} weeks; baseline: {res['weeks']} weeks before that. Cost without human "
             f"work (human time is not measured). The number of changes is not a goal by itself.", "",
             "| Metric | Current | Baseline |", "|---|---|---|"]
    for label, key, kind in rows:
        lines.append(f"| {label} | {_fmt(cur.get(key), kind)} | {_fmt(base.get(key), kind)} |")
    causes = sorted(set(cur["rework_causes"]) | set(base["rework_causes"]))
    lines += ["", "## Rework causes (trailer `Rework-Cause:`)", ""]
    if causes:
        lines += ["| Cause | Current | Baseline |", "|---|---|---|"]
        lines += [f"| {c} | {cur['rework_causes'].get(c, 0)} | {base['rework_causes'].get(c, 0)} |" for c in causes]
    else:
        lines.append("No commits with `Rework-Cause:` — add the trailer to rework commits after review "
                     "(spec-gap, agent-error, requirement-change, unknown).")
    lines += review_sections(cur, base)
    tf_ = res.get("tool_failures") or {}
    lines += ["", "## Failed tool calls in tasks (current window)", ""]
    if tf_.get("runs"):
        lines.append(f"{tf_['errors']} of {tf_['calls']} tool call(s) in {tf_['runs']} run(s) ended in an error or a refusal. "
                     "The most frequent are where a skill, a script or a permission costs turns:")
        lines += ["", "| Call | Failed | Of | Runs | Example |", "|---|---|---|---|---|"]
        lines += [f"| `{r['label']}` | {r['errors']} | {r['n']} | {r['runs']} | {r['example'][:100].replace('|', '/')} |"
                  for r in tf_.get("top", [])]
    else:
        lines.append("No run with `failures.json` in the window (`run_report.py finish` writes it).")
    if not res["pr_history"]:
        lines += ["", "No PR history (`gh` not available or not logged in) — cycle time unknown."]
    else:
        lines += ["", "A human's voice in a PR: a comment or a review not by a bot and without the `<!-- tf:pr-round -->` "
                      "marker of the factory's answers; the factory writes from the human's account, so an agent's "
                      "comment without the marker counts as a human's. A merge alone is not counted."]
    if res.get("after_update"):
        lines += ["", "## After the last factory update", "", health_text(res["after_update"])]
    p = out / "metrics.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--weeks", type=int, default=4, help="length of the current and the baseline window (weeks)")
    ap.add_argument("--revert-days", type=int, default=7, help="how many days a change must last without a revert")
    ap.add_argument("--no-gh", action="store_true", help="without PR history from gh")
    ap.add_argument("--after-update", action="store_true", help="compare before and after the last factory update")
    ap.add_argument("--json", action="store_true", help="with --after-update: result as JSON")
    args = ap.parse_args(argv)
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()
    if args.after_update:
        res = update_health(root, revert_days=args.revert_days)
        mc = model_change(root, revert_days=args.revert_days)
        if args.json:
            print(json.dumps({**res, "model_change": mc}, ensure_ascii=False, indent=1))
        else:
            print(health_text(res) + (("\n" + model_text(mc)) if model_text(mc) else ""))
        return 0
    if not (root / ".git").exists() and subprocess.run(["git", "-C", str(root), "rev-parse"], capture_output=True).returncode:
        print("✗ This is not a git repository.")
        return 2
    res = compute(root, weeks=args.weeks, revert_days=args.revert_days, prs=None if args.no_gh else pr_history(root))
    res["after_update"] = update_health(root, revert_days=args.revert_days)
    out = write_report(root, res)
    print(out.read_text(encoding="utf-8"))
    print(f"✓ Report: {out.relative_to(root)} (+ metrics.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

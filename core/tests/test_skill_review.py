#!/usr/bin/env python3
"""Tests of the skill review after a model change (plan point 1): python3 tests/test_skill_review.py — no network, no model."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next((p for p in HERE.parents if (p / ".tf" / "factory").is_dir()), None)
ENGINE = (ROOT / ".tf" / "factory") if ROOT else HERE.parent / "factory"
HOOKS = (ROOT / ".claude" / "hooks") if ROOT else HERE.parent / "hooks"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sr = load(ENGINE / "skill_review.py", "skill_review")
fails: list[str] = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


def runs(skill, sid, model, baseline, oks, triggered=True):
    return [{"skill": skill, "id": sid, "expect": "trigger", "model": model, "baseline": baseline, "repeat": i,
             "triggered": (False if baseline else triggered), "checks_ok": ok, "error": None, "passed": ok and triggered}
            for i, ok in enumerate(oks)]


def main() -> int:
    # M-1: exact McNemar, two-sided
    check(abs(sr.mcnemar(6, 0) - 0.03125) < 1e-9, f"M-1: 6/0 → {sr.mcnemar(6, 0)}")
    check(abs(sr.mcnemar(5, 0) - 0.0625) < 1e-9, f"M-1: 5/0 → {sr.mcnemar(5, 0)}")
    check(sr.mcnemar(3, 3) == 1.0 and sr.mcnemar(0, 0) == 1.0, "M-1: equal sides → p = 1")

    th = {"model": "claude-opus-5-5", "repeats": 3, "alpha": 0.05, "min_discordant": 6, "same_max_share": 0.10,
          "same_min_pairs": 10}
    m = "claude-opus-5-5"
    # V-1..4: the verdicts
    helps = []
    for i in range(7):
        helps += runs("a", f"s{i}", m, False, [True] * 3) + runs("a", f"s{i}", m, True, [True, False, True])
    rows = sr.review(helps, th)
    a = rows["a"]
    check(a["b"] == 7 and a["c"] == 0 and a["verdict"] == "helps", f"V-1: helps: {a}")
    harms = []
    for i in range(6):
        harms += runs("h", f"s{i}", m, False, [True, True, False]) + runs("h", f"s{i}", m, True, [True] * 3)
    check(sr.review(harms, th)["h"]["verdict"] == "harms", f"V-2: harms: {sr.review(harms, th)['h']}")
    same = []
    for i in range(12):
        same += runs("n", f"s{i}", m, False, [True] * 3) + runs("n", f"s{i}", m, True, [i > 0] * 3)
    r = sr.review(same, th)["n"]
    check(r["verdict"] == "no difference" and r["pairs"] == 12 and r["b"] == 1, f"V-3: no difference: {r}")
    few = []
    for i in range(5):
        few += runs("u", f"s{i}", m, False, [True] * 3) + runs("u", f"s{i}", m, True, [False] * 3)
    check(sr.review(few, th)["u"]["verdict"] == "undecided", f"V-4: 5 changed pairs → undecided: {sr.review(few, th)['u']}")
    # P-1: pass^k — fewer than k repeats in an arm keeps the pair out (counted apart); untriggered skill = fail
    part = runs("p", "x", m, False, [True] * 2) + runs("p", "x", m, True, [True] * 3) \
        + runs("p", "y", m, False, [True] * 3, triggered=False) + runs("p", "y", m, True, [False] * 3) \
        + runs("p", "z", "claude-haiku-5-5", False, [True] * 3) + runs("p", "z", "claude-haiku-5-5", True, [False] * 3)
    p = sr.review(part, th)["p"]
    check(p["incomplete"] == 1 and p["pairs"] == 1 and p["b"] == 0 and p["c"] == 0 and p["not_triggered"] == 1,
          f"P-1: pass^k, incomplete pairs, untriggered, another model ignored: {p}")

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), "TF_SKILL_REVIEWS": str(root / "reviews.json")}
        cli = lambda *a: subprocess.run([sys.executable, str(ENGINE / "skill_review.py"), *a], capture_output=True,
                                        text=True, env=env, cwd=root)
        # T-1: thresholds before the run — an alias is saved as the model's identifier
        out = root / "rev"
        r = cli("thresholds", "--model", "opus", "--out", str(out))
        files = sorted(out.glob("*-thresholds.json"))
        data = json.loads(files[0].read_text(encoding="utf-8")) if files else {}
        check(r.returncode == 0 and data.get("model") == "claude-opus-5-5" and data.get("repeats") == 3
              and data.get("alpha") == 0.05 and data.get("min_discordant") == 6 and data.get("created"),
              f"T-1: thresholds file: {r.stdout} {r.stderr} {data}")
        # T-2: the run refuses without thresholds and with another model's thresholds (before spending anything)
        r = cli("run", "--model", "opus", "--thresholds", str(root / "none.json"), "--yes")
        check(r.returncode == 2 and "thresholds" in r.stdout, f"T-2: no thresholds file: {r.returncode} {r.stdout}")
        r = cli("run", "--model", "sonnet", "--thresholds", str(files[0]), "--yes") if files else None
        check(r is not None and r.returncode == 2 and "claude-opus-5-5" in r.stdout, f"T-2: another model: {r and r.stdout}")
        # R-1: the report refuses results older than the thresholds
        res = root / "results.jsonl"
        res.write_text("\n".join(json.dumps(x) for x in helps) + "\n", encoding="utf-8")
        old = time.time() - 3600
        os.utime(res, (old, old))
        r = cli("report", "--thresholds", str(files[0]), str(res))
        check(r.returncode == 2 and "older" in r.stdout, f"R-1: results older than the thresholds: {r.returncode} {r.stdout}")
        # R-2: the report and the review record
        os.utime(res, None)
        r = cli("report", "--thresholds", str(files[0]), str(res), "--out", str(out))
        reviews = json.loads((root / "reviews.json").read_text(encoding="utf-8")) if (root / "reviews.json").exists() else {}
        rep = sorted(out.glob("*-review.md"))
        text = rep[0].read_text(encoding="utf-8") if rep else ""
        check(r.returncode == 0 and reviews.get(m, {}).get("verdicts", {}).get("a") == "helps",
              f"R-2: the review is recorded: {r.stdout} {r.stderr} {reviews}")
        check("| a |" in text and "helps" in text and "McNemar" in text and "pass^3" in text,
              f"R-2: the report table: {text[:600]}")

        # S-1: the trigger — models used in the last 30 days, current only, minus reviewed ones
        logs = root / ".tf" / "logs"
        logs.mkdir(parents=True)
        now = datetime.now(timezone.utc)
        rec = lambda days, model, agent="main": json.dumps({"ts": (now - timedelta(days=days)).isoformat(timespec="seconds"),
                                                            "agent": agent, "models": {model: 100}})
        (logs / "usage.jsonl").write_text("\n".join([
            rec(1, "claude-opus-5-5"), rec(2, "claude-sonnet-5-5", "scout"), rec(3, "claude-3-old"),
            rec(40, "claude-haiku-5-5"), rec(1, "<synthetic>"), "not json"]) + "\n", encoding="utf-8")
        line = sr.status_line(root, reviews_path=root / "reviews.json")
        check(line and "claude-sonnet-5-5" in line and "claude-opus-5-5" not in line and "haiku" not in line
              and "claude-3-old" not in line, f"S-1: status line: {line}")
        (root / "reviews.json").write_text(json.dumps({**reviews, "claude-sonnet-5-5": {"date": "2026-12-11"}}),
                                           encoding="utf-8")
        check(sr.status_line(root, reviews_path=root / "reviews.json") is None, "S-1: every used model reviewed → silence")
        check(sr.status_line(root / "nothing", reviews_path=root / "reviews.json") is None, "S-1: no usage log → silence")
        # S-2: the session start shows it (update_notice.messages)
        (root / "reviews.json").write_text(json.dumps(reviews), encoding="utf-8")
        eng = root / ".tf" / "factory"
        eng.mkdir(parents=True)
        for f in ("skill_review.py", "config.yaml"):
            (eng / f).write_bytes((ENGINE / f).read_bytes())
        os.environ["TF_SKILL_REVIEWS"] = str(root / "reviews.json")
        un = load(HOOKS / "update_notice.py", "update_notice_t")
        os.environ.pop("CTF_UPDATE_CHECK", None)
        msgs = [x for x in un.messages(root) if "claude-sonnet-5-5" in x]
        check(len(msgs) == 1 and "skill" in msgs[0], f"S-2: the session start line: {un.messages(root)}")

        # MC-1: metrics — a model change of the main thread with before/after windows
        mt = load(ENGINE / "metrics.py", "metrics_t")
        (logs / "usage.jsonl").write_text("\n".join(
            [rec(20 - i, "claude-sonnet-5-5") for i in range(10)] + [rec(9 - i, "claude-opus-5-5") for i in range(5)]
            + [rec(3, "claude-haiku-5-5", "scout")]) + "\n", encoding="utf-8")
        mc = mt.model_change(root, now=now)
        check(mc.get("from") == "claude-sonnet-5-5" and mc.get("to") == "claude-opus-5-5" and "before" in mc and "after" in mc,
              f"MC-1: model change: {mc}")
        check("after the model change claude-sonnet-5-5 → claude-opus-5-5" in mt.model_text(mc), f"MC-1: text: {mt.model_text(mc)}")
        (logs / "usage.jsonl").write_text(rec(2, "claude-opus-5-5") + "\n", encoding="utf-8")
        check(mt.model_change(root, now=now).get("change") is None, "MC-2: one model only → no change")

    for f in fails:
        print(f"✗ {f}")
    print("✓ skill review: all passed" if not fails else f"✗ skill review: {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

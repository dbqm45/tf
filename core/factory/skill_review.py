#!/usr/bin/env python3
"""
The skill review after a model change (plan point 1): does each skill still help the model, compared with the same
questions without the factory's skills?

  python3 .tf/factory/skill_review.py status [--days 30]              # the trigger: used models without a review
  python3 .tf/factory/skill_review.py thresholds --model <m> [--out DIR]   # the verdict thresholds, saved BEFORE the run
  python3 .tf/factory/skill_review.py run --model <m> --thresholds <file> [--skills tf,tf-task] [--budget-usd 5] [--yes]
  python3 .tf/factory/skill_review.py report --thresholds <file> <results.jsonl…> [--out DIR]

status      the models of `.tf/logs/usage.jsonl` from the last days that are current (`models_current`) and have no record
            in `skill_reviews.json` — one line for the session start and `tf doctor`; nothing is run by itself.
thresholds  the human's decision of 2026-12-11 ("careful"): a scenario passes only in all k=3 repeats (pass^3); exact
            McNemar, alpha 0.05; under 6 pairs with a changed result → undecided; "no difference" only with ≤ 10%
            changed pairs and ≥ 10 pairs. Saved with the time, so the verdict cannot be fitted to the result.
run         paid (the evaluated model, with and without skills, k repeats): run_skill_evals.py asks first; refuses
            without a thresholds file for this model.
report      per skill: pairs of scenarios with both arms (pass^k), b (with the skill yes, without no), c (the reverse),
            McNemar's p, the verdict helps / no difference / harms / undecided, SKILL.md size in tokens (≈ chars/4).
            Refuses results older than the thresholds. Records the review in `skill_reviews.json`. Shortening or
            removing a skill is the human's decision, through core-skill-authoring and the skill gate.
In the factory repository the files go to docs/evals/skill-review/ (tracked), elsewhere to .tf/reports/skill-review/.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the cp1250 code page lacks “✓”, “⚠” — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")  # child processes (run_skill_evals.py) also write and read UTF-8
sys.dont_write_bytecode = True

ENGINE = Path(__file__).resolve().parent
CAREFUL = {"repeats": 3, "alpha": 0.05, "min_discordant": 6, "same_max_share": 0.10, "same_min_pairs": 10}
DEFAULT_SKILLS = "tf,tf-task"     # the largest context cost first (plan point 1, step 2)


def project() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()


def reviews_file() -> Path:
    return Path(os.environ.get("TF_SKILL_REVIEWS") or ENGINE / "skill_reviews.json")


def load_reviews(path: Path | None = None) -> dict:
    try:
        data = json.loads((path or reviews_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def models_current() -> dict[str, str]:
    """alias → identifier from the engine's config.yaml (`models_current: {opus: claude-opus-5-5, …}`)."""
    try:
        text = (ENGINE / "config.yaml").read_text(encoding="utf-8")
    except OSError:
        return {}
    m = re.search(r"^models_current:\s*\{([^}]*)\}", text, re.M)
    return dict((k.strip(), v.strip()) for k, v in (p.split(":", 1) for p in m.group(1).split(",") if ":" in p)) if m else {}


def model_id(name: str) -> str:
    return models_current().get(name, name)


def out_dir(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    root = project()
    if (root / "docs" / "evals").is_dir() and (root / "core" / "factory").is_dir():
        return root / "docs" / "evals" / "skill-review"
    return root / ".tf" / "reports" / "skill-review"


# ---- the trigger ---------------------------------------------------------------------------------------------------
def used_models(root: Path, days: int = 30, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    current = set(models_current().values())
    seen: list[str] = []
    try:
        lines = (root / ".tf" / "logs" / "usage.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            r = json.loads(line)
            ts = datetime.fromisoformat(str(r["ts"]).replace("Z", "+00:00"))
        except (ValueError, KeyError, TypeError):
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if now - ts > timedelta(days=days):
            continue
        for model in (r.get("models") or {}) if isinstance(r.get("models"), dict) else []:
            if model in current and model not in seen:
                seen.append(model)
    return seen


def status_line(root: Path, days: int = 30, reviews_path: Path | None = None) -> str | None:
    reviewed = load_reviews(reviews_path)
    new = [m for m in used_models(root, days) if m not in reviewed]
    if not new:
        return None
    return (f"New model without a skill review: {', '.join(new)} — the factory's skills were not compared with and "
            "without them on this model. The review runs in the factory repository (`skill_review.py thresholds`, then "
            "`run`; paid, only with the human's consent).")


# ---- the verdict ---------------------------------------------------------------------------------------------------
def mcnemar(b: int, c: int) -> float:
    """Exact two-sided McNemar test: the binomial test of the changed pairs against 1/2."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def review(results: list[dict], th: dict) -> dict[str, dict]:
    """Per skill: pass^k pairs of the thresholds' model; b/c; p; the verdict."""
    k = int(th["repeats"])
    arms: dict[tuple, list[bool]] = {}
    untriggered: dict[str, set] = {}
    for r in results:
        if r.get("expect") != "trigger" or r.get("model") not in (th["model"], *[a for a, i in models_current().items()
                                                                                  if i == th["model"]]):
            continue
        base = bool(r.get("baseline"))
        ok = bool(r.get("checks_ok")) and not r.get("error") and (base or bool(r.get("triggered")))
        if not base and not r.get("triggered"):
            untriggered.setdefault(r["skill"], set()).add(r["id"])
        arms.setdefault((r["skill"], r["id"], base), []).append(ok)
    out: dict[str, dict] = {}
    for skill in sorted({s for s, _, _ in arms}):
        row = {"pairs": 0, "b": 0, "c": 0, "both": 0, "neither": 0, "incomplete": 0,
               "not_triggered": len(untriggered.get(skill, set()))}
        for sid in sorted({i for s, i, _ in arms if s == skill}):
            w, wo = arms.get((skill, sid, False), []), arms.get((skill, sid, True), [])
            if len(w) < k or len(wo) < k:
                row["incomplete"] += 1
                continue
            pw, pwo = all(w[:k]), all(wo[:k])
            row["pairs"] += 1
            row["b" if pw and not pwo else "c" if pwo and not pw else "both" if pw else "neither"] += 1
        row["p"] = mcnemar(row["b"], row["c"])
        changed = row["b"] + row["c"]
        if changed >= th["min_discordant"] and row["p"] < th["alpha"]:
            row["verdict"] = "helps" if row["b"] > row["c"] else "harms"
        elif row["pairs"] >= th["same_min_pairs"] and changed / row["pairs"] <= th["same_max_share"] + 1e-9:
            row["verdict"] = "no difference"
        else:
            row["verdict"] = "undecided"
        out[skill] = row
    return out


def skill_tokens(skill: str) -> int | None:
    for base in (project() / ".claude" / "skills", project() / "core" / "skills", ENGINE.parent / "skills"):
        f = base / skill / "SKILL.md"
        if f.is_file():
            return len(f.read_text(encoding="utf-8")) // 4
    return None


# ---- commands ------------------------------------------------------------------------------------------------------
def load_thresholds(path: Path) -> dict | None:
    try:
        th = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    need = ("model", "created", *CAREFUL)
    return th if isinstance(th, dict) and all(k in th for k in need) else None


def cmd_thresholds(args) -> int:
    now = datetime.now(timezone.utc)
    th = {"model": model_id(args.model), "created": now.isoformat(timespec="seconds"), **CAREFUL,
          "decision": "human 2026-12-11: careful thresholds (plan point 1)"}
    d = out_dir(args.out)
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{now:%Y-%m-%d}-{th['model']}-thresholds.json"
    if f.exists():
        print(f"✗ {f} exists — thresholds are written once, before the run")
        return 2
    f.write_text(json.dumps(th, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"✓ {f}: pass^{th['repeats']}, alpha {th['alpha']}, at least {th['min_discordant']} changed pairs; "
          f"\"no difference\" at ≤ {th['same_max_share']:.0%} changed of ≥ {th['same_min_pairs']} pairs")
    return 0


def evals_runner() -> Path | None:
    for d in (project() / "core" / "tests", project() / "tests", project() / ".claude" / "tests"):
        if (d / "run_skill_evals.py").is_file():
            return d / "run_skill_evals.py"
    return None


def cmd_run(args) -> int:
    th = load_thresholds(Path(args.thresholds))
    if th is None:
        print(f"✗ no valid thresholds file {args.thresholds} — write it first: skill_review.py thresholds --model {args.model}")
        return 2
    if th["model"] != model_id(args.model):
        print(f"✗ the thresholds are for {th['model']}, not {model_id(args.model)}")
        return 2
    runner = evals_runner()
    if runner is None:
        print("✗ no run_skill_evals.py — the review runs in the factory repository")
        return 2
    d = out_dir(args.out)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{datetime.now(timezone.utc):%Y-%m-%d}-{th['model']}-runs.md"
    cmd = [sys.executable, str(runner), "--skills", args.skills, "--models", th["model"], "--baseline", "--repeats",
           str(th["repeats"]), "--only", "trigger", "--budget-usd", str(args.budget_usd), "--out", str(out)]
    if args.yes:
        cmd.append("--yes")
    r = subprocess.run(cmd)
    if r.returncode != 0 or not out.with_suffix(".jsonl").is_file():
        print(f"✗ the run did not finish (exit {r.returncode}) — resume it with run_skill_evals.py --resume")
        return r.returncode or 1
    return report(th, Path(args.thresholds), [out.with_suffix(".jsonl")], d)


def report(th: dict, th_path: Path, files: list[Path], d: Path) -> int:
    created = datetime.fromisoformat(th["created"]).timestamp()
    results = []
    for f in files:
        if f.stat().st_mtime < created:
            print(f"✗ {f} is older than the thresholds ({th['created']}) — the thresholds must be set before the run")
            return 2
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                results.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    rows = review(results, th)
    if not rows:
        print(f"✗ no trigger results of {th['model']} with both arms in {', '.join(map(str, files))}")
        return 1
    k = th["repeats"]
    now = datetime.now(timezone.utc)
    lines = [f"# Skill review with and without skills — {th['model']} ({now:%Y-%m-%d})", "",
             f"Thresholds `{th_path}` ({th['created']}): pass^{k}; exact McNemar, alpha {th['alpha']}; at least "
             f"{th['min_discordant']} changed pairs; \"no difference\" at ≤ {th['same_max_share']:.0%} changed of ≥ "
             f"{th['same_min_pairs']} pairs. Results: {', '.join(f'`{f}`' for f in files)}.", "",
             "| Skill | Pairs | With yes, without no (b) | With no, without yes (c) | Both | Neither | McNemar p | Verdict | "
             "SKILL.md tokens | Incomplete | Not triggered |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for skill, r in rows.items():
        tok = skill_tokens(skill)
        lines.append(f"| {skill} | {r['pairs']} | {r['b']} | {r['c']} | {r['both']} | {r['neither']} | {r['p']:.3f} | "
                     f"{r['verdict']} | {tok if tok is not None else '?'} | {r['incomplete']} | {r['not_triggered']} |")
    lines += ["", "\"no difference\" and \"harms\" are candidates for shortening or removal — the human decides; the change "
              "goes through core-skill-authoring and the skill gate. \"undecided\" is not \"no difference\"."]
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{now:%Y-%m-%d}-{th['model']}-review.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path = reviews_file()
    data = load_reviews(path)
    data[th["model"]] = {"date": f"{now:%Y-%m-%d}", "report": str(out), "thresholds": str(th_path),
                         "verdicts": {s: r["verdict"] for s, r in rows.items()}}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("\n".join(lines[4:]))
    print(f"✓ {out}; the review is recorded in {path}")
    return 0


def cmd_report(args) -> int:
    th = load_thresholds(Path(args.thresholds))
    if th is None:
        print(f"✗ no valid thresholds file {args.thresholds}")
        return 2
    return report(th, Path(args.thresholds), [Path(f) for f in args.results], out_dir(args.out))


def cmd_status(args) -> int:
    line = status_line(project(), args.days)
    if line:
        print(f"• {line}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("--days", type=int, default=30)
    s = sub.add_parser("thresholds")
    s.add_argument("--model", required=True)
    s.add_argument("--out", default="")
    s = sub.add_parser("run")
    s.add_argument("--model", required=True)
    s.add_argument("--thresholds", required=True)
    s.add_argument("--skills", default=DEFAULT_SKILLS)
    s.add_argument("--budget-usd", type=float, default=5.0)
    s.add_argument("--out", default="")
    s.add_argument("--yes", action="store_true")
    s = sub.add_parser("report")
    s.add_argument("--thresholds", required=True)
    s.add_argument("results", nargs="+")
    s.add_argument("--out", default="")
    args = ap.parse_args(argv[1:])
    return {"status": cmd_status, "thresholds": cmd_thresholds, "run": cmd_run, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

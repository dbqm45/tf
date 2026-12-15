#!/usr/bin/env python3
"""
tf stress: a load and edge-case test of the factory — where it is slow, where it is wrong, where it breaks.

A library of declarative scenarios (tools/stress/library/*.yaml) with categories, tags (suites), injected faults and
thresholds; every scenario ends PASS / FAIL with the exact reason; the report ranks the hotspots — where the time goes
and what to improve.

Two engines:
  mech   no model, no cost, seconds: the factory's scripts and hooks driven with corpora of edge-case inputs
         (tools/stress/corpus/: task weight, input recognition, guard hooks, TDD sequences) and load patterns
         (hook chains per action, concurrent hooks, the loop's script calls, status at scale, tf work races,
         install and update, the context every session loads).
  model  one unattended /tf-task per scenario (the same flags as `tf work --once`, with stream-json), in a fresh
         copy of the fixture with the scenario's faults (dirty tree, red main, slow or flaky tests, no scanner,
         no quality gate, a big repository, …). Every hook is wrapped by a timing probe; the profiler turns the
         stream into a timeline and a breakdown: model time, factory scripts, tests, scan, git, subagents, hooks,
         wasted calls (refusals, denials, errors) — per category, per call and per loop phase. A hidden acceptance
         check (tools/stress/checks/) judges the result. It costs tokens: it asks first (--yes skips).

  python3 tools/stress.py list [--suite S] [--engine mech|model]
  python3 tools/stress.py check                                   # validate the library (unknown keys are errors)
  python3 tools/stress.py run [--suite smoke|edge|load|model|all|<tag>|<category>] [--scenario ID …]
                              [--engine mech|model|all] [--concurrency N] [--repeat N] [--out DIR]
                              [--model M] [--timeout MIN] [--claude CMD] [--yes]
  python3 tools/stress.py capacity --scenario ID --sizes 1,2,4 [--out DIR] [--yes]   # N copies at once → breaking point
  python3 tools/stress.py compare <a/result.json> <b/result.json>                   # regressions, exit 1
  python3 tools/stress.py report <out-dir>                                           # rebuild report.md and junit.xml
  python3 tools/stress.py rescore <out-dir>          # re-profile and re-judge saved model runs (no model calls)

Results in <out> (default .work/stress/<date-time>/): result.json, report.md, junit.xml and per model scenario
the project copy with .stress/stream.jsonl and .stress/hooks.jsonl. Exit code 1 when a scenario failed.
Standard library only (plus the factory's vendored PyYAML).
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import signal
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "stress" / "lib"))
from common import ROOT, load_library, run, select, stats  # noqa: E402
import mech  # noqa: E402
import model  # noqa: E402
import report  # noqa: E402


def meta(o) -> dict:
    sha = run(["git", "rev-parse", "--short", "HEAD"], ROOT).stdout.strip()
    ver = (ROOT / "core/factory/VERSION").read_text().strip() if (ROOT / "core/factory/VERSION").exists() else "?"
    return {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "factory_version": ver, "factory_sha": sha,
            "cpus": os.cpu_count(), "model": getattr(o, "model", None) or "default",
            "concurrency": getattr(o, "concurrency", 1), "python": sys.version.split()[0]}


def judge_mech(sc: dict, res: dict) -> dict:
    cases = res.get("cases", [])
    exp = sc.get("expect") or {}
    fails = []
    acc = sum(c["ok"] for c in cases) / len(cases) if cases else 0
    if "min_accuracy" in exp:
        if acc < float(exp["min_accuracy"]):
            fails.append(f"accuracy {acc:.0%} < {float(exp['min_accuracy']):.0%}")
    elif not all(c["ok"] for c in cases):
        fails.append(f"{sum(not c['ok'] for c in cases)} of {len(cases)} cases failed")
    mt = res.get("metrics") or {}
    for key, metric in (("max_under", "under"), ("max_false_deny", "false_deny")):
        if key in exp and mt.get(metric, 0) > exp[key]:
            fails.append(f"{metric} {mt.get(metric)} > {exp[key]}")
    if "max_p95_ms" in exp:
        p95 = stats([c["ms"] for c in cases if c.get("ms") is not None]).get("p95")
        if p95 and p95 > exp["max_p95_ms"]:
            fails.append(f"p95 {p95} ms > {exp['max_p95_ms']} ms")
    return {"verdict": "PASS" if not fails else "FAIL", "accuracy": round(acc, 3), "threshold_fails": fails}


class Campaign:
    """The `--max-total-usd` ledger. A run reserves its session budget (`--max-budget-usd`), capped by what is left of
    the limit, and gives back the difference to its real cost when it ends: runs in parallel can never be granted more
    than the limit together (2026-12-14 tf rerun 4: a check of the estimate alone let the campaign reach $13.74 of
    $12). A run whose estimate does not fit waits for the runs in flight, then is skipped (None)."""

    def __init__(self, limit):
        self.limit, self.spent, self.flying = limit, 0.0, 0
        self.cond = threading.Condition()

    def reserve(self, need: float, budget: float, wait: bool = True):
        with self.cond:
            if not self.limit:
                return float(budget)
            while self.spent + need > self.limit and self.flying and wait:
                self.cond.wait()
            left = round(self.limit - self.spent, 2)
            if need > left or left <= 0:
                return None
            cap = round(min(float(budget), left), 2)
            self.spent += cap
            self.flying += 1
            return cap

    def settle(self, cap: float, cost: float) -> None:
        with self.cond:
            if self.limit:
                self.spent += float(cost) - cap
                self.flying -= 1
                self.cond.notify_all()


def run_one(sc: dict, work: Path, o) -> dict:
    t = time.time()
    base = {"id": sc["id"], "name": sc.get("name", ""), "category": sc["category"], "engine": sc["engine"],
            "tags": sc["tags"], "description": sc.get("description", "")}
    if sc["engine"] == "mech":
        res = mech.run_mech(sc, work)
        base.update(res)
        base.update(judge_mech(sc, res))
    else:
        try:
            base.update(model.run_model(sc, work, o))
        except Exception as e:
            import traceback
            base.update({"verdict": "ERROR", "checks": [{"name": "runner", "ok": False, "actual": repr(e),
                                                         "expected": traceback.format_exc()[-300:]}]})
    base["wall_s"] = base.get("wall_s") or round(time.time() - t, 1)
    base["why"] = report.why(base)
    icon = {"PASS": "✓", "FAIL": "✗"}.get(base["verdict"], "!")
    extra = ""
    if base.get("profile"):
        p = base["profile"]
        extra = f" {p['wall_s']}s ${p.get('cost_usd') or 0:.2f}"
    print(f"{icon} {sc['id']} {base['verdict']}{extra} {sc.get('name', '')}", flush=True)
    for w in base["why"][:3]:
        print(f"    {w}", flush=True)
    return base


def ab_variants(chosen: list[dict], sets: list[str], envs: list[str], only: bool) -> list[dict]:
    """A/B: each model scenario next to its variant (ids get ~KEY+KEY). `sets` are SECTION.KEY=VALUE values of the
    project configuration (the config fault), `envs` KEY=VALUE environment variables of the session (the env fault,
    for a threshold that lives in the environment, e.g. CLAUDE_CONTEXT_WARN_K). `only`: the variant without the plain run."""
    values, env, tag, extra = {}, {}, [], []
    for item in sets:
        k, _, v = item.partition("=")
        top, _, name = k.partition(".")
        values.setdefault(top, {})[name] = {"true": True, "false": False}.get(v.lower(), v)
        tag.append(name or top)
    for item in envs:
        k, _, v = item.partition("=")
        env[k] = v
        tag.append(k)
    if values:
        extra.append({"fault": "config", "values": values})
    if env:
        extra.append({"fault": "env", "vars": env})

    def variant(s):
        return dict(s, id=f"{s['id']}~{'+'.join(tag)}", setup=[*(s.get("setup") or []), *extra])
    # each plain run next to its variant: a campaign limit then cuts whole pairs, not all the variants at the end
    return [x for s in chosen for x in ((variant(s),) if only else (s, variant(s)))
            if s["engine"] == "model"] + [s for s in chosen if s["engine"] != "model"]


def history_costs(dirs: list[Path]) -> dict:
    """Median cost per scenario id from earlier result.json files (an estimate before a paid campaign)."""
    seen = {}
    for d in dirs:
        for f in sorted(d.glob("*/result.json")) + ([d / "result.json"] if (d / "result.json").is_file() else []):
            try:
                for r in json.loads(f.read_text(encoding="utf-8")).get("scenarios", []):
                    c = (r.get("profile") or {}).get("cost_usd")
                    if r.get("engine") == "model" and c and r.get("verdict") != "ERROR":
                        seen.setdefault(r["id"], []).append(float(c))
            except (OSError, ValueError, AttributeError):
                continue
    return {k: statistics.median(v) for k, v in seen.items()}


def estimate(model_s: list[dict], hist: dict) -> tuple[float, int]:
    """(estimated USD, runs without history): a run without history counts as half its session budget."""
    known = [hist[s["id"]] for s in model_s if s["id"] in hist]
    unknown = [float(s.get("budget", 3)) / 2 for s in model_s if s["id"] not in hist]
    return sum(known) + sum(unknown), len(unknown)


def consent(o, n: int, budget: float, est: tuple[float, int] | None = None) -> bool:
    if n == 0:
        return True
    if est is not None:
        cap = f" · campaign limit ${o.max_total_usd:.0f}" if getattr(o, "max_total_usd", None) else ""
        print(f"{n} model run(s): estimated ${est[0]:.0f} (from earlier runs; {est[1]} without history counted as half "
              f"their budget){cap}; at most ${budget:.0f} by the session budgets.")
    if o.yes:
        return True
    print("Continue? [y/N] ", end="", flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes", "t", "tak")


def cmd_run(o) -> int:
    errors = []
    lib = load_library(errors)
    if errors:
        print("✗ library errors:\n  " + "\n  ".join(errors))
        return 2
    chosen = select(lib, o.suite, o.scenario, o.engine)
    if not chosen:
        print("✗ no scenario matches")
        return 2
    if getattr(o, "ablate", None):   # the same scenarios without a skill: ids get a suffix, compare with a plain run
        chosen = [dict(s, id=f"{s['id']}~{o.ablate}", setup=[*(s.get("setup") or []),
                                                             {"fault": "drop_skill", "name": o.ablate}])
                  if s["engine"] == "model" else s for s in chosen]
    if getattr(o, "set", None) or getattr(o, "env", None):   # A/B: the same model scenarios with a variant too
        chosen = ab_variants(chosen, o.set or [], o.env or [], o.set_only)
    mech_s = [s for s in chosen if s["engine"] == "mech"]
    model_s = [s for s in chosen if s["engine"] == "model"] * max(1, o.repeat)
    hist = history_costs([ROOT / ".work" / "stress", *[Path(d) for d in (o.history or [])]])
    if not consent(o, len(model_s), sum(float(s.get("budget", 3)) for s in model_s), estimate(model_s, hist)):
        return 2
    out = Path(o.out or ROOT / ".work" / "stress" / datetime.now().strftime("%Y%m%d-%H%M%S")).resolve()
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    results = []
    for sc in mech_s:                       # first and alone: they measure latency
        results.append(run_one(sc, work, o))
    if model_s:
        mech.template(model_s[0].get("fixture", "node-tasks"), work)     # build templates before the parallel runs
        for s in model_s:
            mech.template(s.get("fixture", "node-tasks"), work, s.get("layout", "default"),
                          "pack-it" if s.get("fixture", "node-tasks") == "node-tasks" else "none")
        reps, lock, campaign = {}, threading.Lock(), Campaign(o.max_total_usd)

        def go(sc):
            ns = argparse.Namespace(**vars(o))
            with lock:
                reps[sc["id"]] = reps.get(sc["id"], -1) + 1
                ns._rep = reps[sc["id"]]
            # --max-total-usd: the run starts only when its estimate fits what is left, and its session budget is
            # capped by what is left (a hard cap, not only the estimate)
            need = hist.get(sc["id"], float(sc.get("budget", 3)) / 2)
            cap = campaign.reserve(need, float(sc.get("budget", 3)))
            if cap is None:
                return {"id": sc["id"], "name": sc.get("name", ""), "category": sc["category"], "engine": "model",
                        "tags": sc["tags"], "description": sc.get("description", ""), "verdict": "SKIP",
                        "repeat": ns._rep, "wall_s": 0, "profile": {},
                        "checks": [{"name": "campaign limit", "ok": False,
                                    "actual": f"${campaign.spent:.2f} spent or reserved + ~${need:.2f}",
                                    "expected": f"≤ ${o.max_total_usd:.2f} (--max-total-usd)"}]}
            ns._budget = cap
            try:
                r = run_one(sc, work, ns)
            except BaseException:
                campaign.settle(cap, cap)
                raise
            campaign.settle(cap, (r.get("profile") or {}).get("cost_usd") or 0)
            r["repeat"] = ns._rep
            return r

        with ThreadPoolExecutor(max(1, o.concurrency)) as ex:
            results += list(ex.map(go, model_s))
    data = {"meta": meta(o), "scenarios": results, "hotspots": report.hotspots(results)}
    report.write_all(out, data)
    print("\n" + report.console(results))
    print(f"\nReport: {out / 'report.md'} · {out / 'result.json'} · {out / 'junit.xml'}")
    return 0 if all(r["verdict"] == "PASS" for r in results) else 1


def cmd_capacity(o) -> int:
    lib = {s["id"]: s for s in load_library()}
    sc = lib.get(o.scenario.upper())
    if not sc or sc["engine"] != "model":
        print("✗ capacity needs a model scenario id")
        return 2
    sizes = [int(x) for x in o.sizes.split(",")]
    if not consent(o, sum(sizes), sum(sizes) * float(sc.get("budget", 3))):
        return 2
    out = Path(o.out or ROOT / ".work" / "stress" / ("cap-" + datetime.now().strftime("%Y%m%d-%H%M%S"))).resolve()
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    mech.template(sc.get("fixture", "node-tasks"), work, sc.get("layout", "default"),
                  "pack-it" if sc.get("fixture", "node-tasks") == "node-tasks" else "none")
    rows, allres, base = [], [], None
    for n in sizes:
        def go(i, n=n):
            ns = argparse.Namespace(**vars(o))
            ns._rep = n * 100 + i
            return run_one(sc, work, ns)

        t0 = time.time()
        with ThreadPoolExecutor(n) as ex:
            res = list(ex.map(go, range(n)))
        wall = time.time() - t0
        allres += res
        walls = [r["profile"]["wall_s"] for r in res if r.get("profile")]
        # capacity counts delivered work (outcome and hidden check), not the time or cost targets
        ok = sum(all(c["ok"] for c in r.get("checks", []) if c["name"] in ("outcome", "hidden acceptance check"))
                 and r["verdict"] != "ERROR" for r in res)
        st = stats(walls)
        row = {"size": n, "ok": ok, "batch_wall_s": round(wall, 1), "wall_p50": st.get("p50"), "wall_max": st.get("max"),
               "cost": round(sum((r.get("profile") or {}).get("cost_usd") or 0 for r in res), 2),
               "tasks_per_hour": round(3600 * ok / wall, 1) if wall else 0}
        base = base or row
        rows.append(row)
        print(f"{n:3}× ok {ok}/{n} · p50 {row['wall_p50']} s · max {row['wall_max']} s · {row['tasks_per_hour']} tasks/h", flush=True)
    limited = [r for r in allres if any(c["name"] == "environment" for c in r.get("checks", []))]
    if limited:
        print(f"⚠ {len(limited)} run(s) hit the account's usage limit — the capacity numbers are not valid")
    breaking = next((r["size"] for r in rows if r["ok"] < r["size"] or
                     (base["wall_p50"] and r["wall_p50"] and r["wall_p50"] > 1.5 * base["wall_p50"])), None)
    cap = [{"scenario": sc["id"], "rows": rows, "breaking": breaking}]
    data = {"meta": meta(o), "scenarios": allres, "capacity": cap, "hotspots": report.hotspots(allres, cap)}
    report.write_all(out, data)
    print(f"Breaking point: {breaking or 'not reached'} · {out / 'result.json'}")
    return 0


def cmd_list(o) -> int:
    errors = []
    lib = select(load_library(errors), o.suite, None, o.engine)
    for s in lib:
        print(f"{s['id']:10} {s['engine']:5} {s['category']:14} {s.get('name', ''):38} [{', '.join(s['tags'])}]")
    print(f"\n{len(lib)} scenarios" + (f" · {len(errors)} library errors (tools/stress.py check)" if errors else ""))
    return 0


def cmd_check(o) -> int:
    errors = []
    lib = load_library(errors)
    for e in errors:
        print(f"✗ {e}")
    if not errors:
        print(f"✓ {len(lib)} scenarios")
    return 1 if errors else 0


def cmd_compare(o) -> int:
    a, b = json.loads(Path(o.a).read_text()), json.loads(Path(o.b).read_text())
    for d in (a, b):   # an ablation run (ids "LOOP-002~skill") compares with the plain run of the same scenarios
        for r in d.get("scenarios", []):
            r["id"] = r["id"].split("~", 1)[0]
    regs = report.compare(a, b)
    for r in regs:
        print(f"🔴 {r}")
    print(f"{len(regs)} regression(s)" if regs else "✓ no regressions")
    return 1 if regs else 0


def cmd_rescore(o) -> int:
    """Re-profile and re-evaluate every model scenario of a finished run from its saved project copy (no model)."""
    out = Path(o.dir)
    data = json.loads((out / "result.json").read_text())
    lib = {s["id"]: s for s in load_library()}
    for r in data["scenarios"]:
        sc = lib.get(r["id"]) or lib.get(r["id"].split("~", 1)[0])   # an A/B variant: its base scenario
        if r["engine"] != "model" or sc is None:
            continue
        proj = Path(r.get("project") or out / "work" / "model" / r["id"] / f"r{r.get('repeat', 0)}")
        if not (proj / ".stress" / "stream.jsonl").exists():
            continue
        r.update(model.score(sc, proj, r.get("proc"), r.get("faults"), r.get("model")))
        r["why"] = report.why(r)
    data["hotspots"] = report.hotspots(data["scenarios"], data.get("capacity"))
    report.write_all(out, data)
    print(report.console(data["scenarios"]))
    return 0


def cmd_report(o) -> int:
    out = Path(o.dir)
    data = json.loads((out / "result.json").read_text())
    data["hotspots"] = report.hotspots(data["scenarios"], data.get("capacity"))
    report.write_all(out, data)
    print(report.console(data["scenarios"]))
    return 0


def _on_stop(signum, _frame) -> None:
    """SIGTERM or SIGINT: stop the running claude sessions (they live in their own process groups), then exit."""
    n = model.stop_live()
    print(f"\n✗ tf stress stopped (signal {signum}): {n} running session(s) stopped", file=sys.stderr, flush=True)
    os._exit(128 + signum)


def main(argv: list[str]) -> int:
    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGINT, _on_stop)
    atexit.register(model.stop_live)
    ap = argparse.ArgumentParser(prog="tools/stress.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("list")
    l.add_argument("--suite")
    l.add_argument("--engine")
    sub.add_parser("check")
    for name in ("run", "capacity"):
        r = sub.add_parser(name)
        r.add_argument("--out")
        r.add_argument("--model")
        r.add_argument("--timeout", type=float, default=30.0, help="minutes per model run")
        r.add_argument("--claude", default="claude")
        r.add_argument("--yes", action="store_true")
        r.add_argument("--concurrency", type=int, default=1)
        if name == "run":
            r.add_argument("--suite")
            r.add_argument("--scenario", nargs="*")
            r.add_argument("--engine", default="all")
            r.add_argument("--repeat", type=int, default=1)
            r.add_argument("--max-total-usd", type=float, default=None,
                           help="hard cap for the campaign in USD: a run starts only if its estimate fits what is left, and its "
                                "session budget is cut to what is left")
            r.add_argument("--history", nargs="*", help="more result directories for the cost estimate")
            r.add_argument("--ablate", metavar="SKILL",
                           help="run the model scenarios without this skill (ids get ~SKILL); compare with a plain run")
            r.add_argument("--set", action="append", metavar="SECTION.KEY=VALUE",
                           help="A/B: run the model scenarios also with this configuration value (ids get ~KEY); "
                                "repeat for several values")
            r.add_argument("--env", action="append", metavar="KEY=VALUE",
                           help="A/B: run the model scenarios also with this environment variable (ids get ~KEY); "
                                "repeat for several, combines with --set")
            r.add_argument("--set-only", action="store_true",
                           help="with --set/--env: only the variant, not the plain run")
        else:
            r.add_argument("--scenario", required=True)
            r.add_argument("--sizes", default="1,2,4")
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    rp = sub.add_parser("report")
    rp.add_argument("dir")
    rs = sub.add_parser("rescore")
    rs.add_argument("dir")
    o = ap.parse_args(argv)
    return {"run": cmd_run, "capacity": cmd_capacity, "list": cmd_list, "check": cmd_check, "compare": cmd_compare,
            "report": cmd_report, "rescore": cmd_rescore}[o.cmd](o)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

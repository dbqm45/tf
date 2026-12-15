#!/usr/bin/env python3
"""Tests of tf stress (tools/stress.py) without a model: the library and corpora are valid, the mechanical engine
finds a planted edge case, the model engine runs end to end with the fake claude (tools/stress/fake_claude.py) and
its profiler sees phases, categories and wasted calls, the evaluator passes and fails as it should, the comparison
flags regressions and the JUnit report is well formed. python3 tests/test_stress.py"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.dom.minidom
from argparse import Namespace
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "core" / "factory").is_dir())
sys.path.insert(0, str(ROOT / "tools" / "stress" / "lib"))
import common  # noqa: E402
import mech  # noqa: E402
import model  # noqa: E402
import report  # noqa: E402

FAKE = ROOT / "tools" / "stress" / "fake_claude.py"


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)
            print(f"✗ {msg}")

    # S-1: the library loads without errors; every scenario has a category, engine and known faults
    errors = []
    lib = common.load_library(errors)
    check(not errors, f"S-1 library errors: {errors}")
    check(len(lib) >= 40, f"S-1 the library has {len(lib)} scenarios")
    ids = [s["id"] for s in lib]
    check(len(ids) == len(set(ids)), "S-1 scenario ids are unique")
    for s in lib:
        if s["engine"] == "mech":
            check(s["probe"] in mech.PROBES, f"S-1 {s['id']}: unknown probe {s.get('probe')}")
        if (s.get("expect") or {}).get("check"):
            c = s["expect"]["check"]
            check((common.CHECKS / f"{c}.test.mjs").exists() or (common.CHECKS / f"{c}.py").exists(),
                  f"S-1 {s['id']}: missing hidden check {c}")

    # S-1b: TF_STRESS_EXTRA adds scenarios, fixtures and hidden checks kept outside the repository
    import tempfile
    with tempfile.TemporaryDirectory() as ex:
        ex = Path(ex)
        for d in ("library", "fixtures/blind-app", "checks"):
            (ex / d).mkdir(parents=True)
        (ex / "library" / "x.yaml").write_text("scenarios:\n  - {id: BLIND-T1, name: x, category: Loop speed, engine: model, "
                                               "fixture: blind-app, input: x, expect: {check: blind_t1}}\n")
        (ex / "checks" / "blind_t1.test.mjs").write_text("")
        saved = common.EXTRA
        common.EXTRA = ex
        try:
            errs = []
            got = [s["id"] for s in common.load_library(errs)]
            check("BLIND-T1" in got and not errs, f"S-1b extra library: {errs} {got[-3:]}")
            check(common.fixture_dir("blind-app") == ex / "fixtures" / "blind-app"
                  and common.check_dir("blind_t1") == ex / "checks" and common.check_dir("typo") == common.CHECKS,
                  "S-1b extra fixture and check lookup")
        finally:
            common.EXTRA = saved

    # S-2: a typo in a scenario is an error, not a silently skipped check
    bad = common.LIBRARY / "zz_test_bad.yaml"
    bad.write_text("id: BAD-1\nname: x\ncategory: Nope\nengine: model\nexpect: {outcom: delivered}\nsetup: [{fault: nope}]\n")
    try:
        errs = []
        common.load_library(errs)
        joined = " ".join(errs)
        check("unknown expect keys" in joined and "unknown fault" in joined and "unknown category" in joined,
              f"S-2 library errors not reported: {errs}")
    finally:
        bad.unlink()

    # S-3: corpora: ids unique per file, every guard case names an existing hook
    for name in ("weight", "intake", "guards", "tdd"):
        cases = common.load_yaml(common.CORPUS / f"{name}.yaml")["cases"]
        cids = [c["id"] for c in cases]
        check(len(cids) == len(set(cids)), f"S-3 {name}: duplicate case ids")
        if name == "guards":
            for c in cases:
                check((ROOT / "core" / "hooks" / f"{c['hook']}.py").exists(), f"S-3 {c['id']}: no hook {c['hook']}")

    with tempfile.TemporaryDirectory() as t:
        work = Path(t)
        # S-4: the mechanical engine on the bench fixture: intake corpus runs and reports cases with timings
        res = mech.run_mech({"id": "T-MECH", "probe": "intake", "fixture": "py-shop"}, work)
        cases = res.get("cases", [])
        check(len(cases) >= 25, f"S-4 intake cases: {len(cases)} {cases[:1]}")
        check(all(c.get("ms") is not None for c in cases), "S-4 every case is timed")
        check(sum(c["ok"] for c in cases) >= len(cases) * 0.8, f"S-4 intake mostly recognised: "
              f"{[c['reason'] for c in cases if not c['ok']][:5]}")

        # S-5: a hook call is classified: a dangerous command is denied, a safe one allowed
        tpl = common.template("py-shop", work, "default", "none")
        deny = mech.call_hook(tpl, "guard_bash.py", mech._payload(tpl, "PreToolUse", "Bash", {"command": "rm -rf /"}))
        allow = mech.call_hook(tpl, "guard_bash.py", mech._payload(tpl, "PreToolUse", "Bash", {"command": "git status"}))
        check(deny["decision"] == "deny" and allow["decision"] == "allow", f"S-5 hook decisions: {deny} {allow}")

        # S-5b: the config fault merges project configuration and leaves the tree clean (the loop's dirty-tree check)
        proj = work / "cfg-fault"
        shutil.copytree(tpl, proj, symlinks=True)
        common.apply_faults(proj, [{"fault": "config", "values": {"loop": {"implementer": "sonnet"}}}], {}, work, "py-shop")
        cfg = (proj / ".tf" / "config" / "config.yaml").read_text(encoding="utf-8")
        clean = not common.git(proj, "status", "--porcelain").stdout.strip()
        check("implementer: sonnet" in cfg and clean, f"S-5b config fault: {cfg[-200:]} clean={clean}")

        # S-5e: drop_skill (the --ablate run) removes one skill from the project copy and keeps the tree clean
        proj2 = work / "ablate"
        shutil.copytree(tpl, proj2, symlinks=True)
        common.apply_faults(proj2, [{"fault": "drop_skill", "name": "tf-design"}], {}, work, "py-shop")
        check(not (proj2 / ".claude" / "skills" / "tf-design").exists() and (proj2 / ".claude" / "skills" / "tf-task").exists()
              and not common.git(proj2, "status", "--porcelain").stdout.strip(), "S-5e drop_skill removes only that skill")

        # S-5f: pass@k and pass^k over repeats; ERROR runs and single runs are left out
        rs = [{"id": "A", "engine": "model", "verdict": v} for v in ("PASS", "PASS", "FAIL")] + \
             [{"id": "B", "engine": "model", "verdict": v} for v in ("PASS", "PASS", "ERROR")] + \
             [{"id": "C", "engine": "model", "verdict": "PASS"}]
        rel = {x["id"]: x for x in report.reliability(rs)}
        check(set(rel) == {"A", "B"} and rel["A"]["pass_at_k"] and not rel["A"]["pass_pow_k"]
              and rel["B"]["k"] == 2 and rel["B"]["pass_pow_k"]
              and "pass^k 1/2" in "\n".join(report.reliability_lines(rs)), f"S-5f reliability: {rel}")
        ef = model.expected_failure
        check(ef("factory", "run_state.py close", "Exit code 3\n…\nSTOP — PR\nReason: no remote")
              and ef("tests", "node --test", "Exit code 1\nTAP version 13\nnot ok 1 - test_ac1")
              and ef("tests", "test_lock.py", "Exit code 1\n=== 1 failed, 3 passed in 0.2s ===")
              and not ef("factory", "run_state.py plan", "Exit code 2\nusage: run_state.py … unrecognized arguments")
              and not ef("tests", "node --test", "Exit code 1\nError: Cannot find module 'x'")
              and not ef("factory", "run_state.py close", "Exit code 2\n✗ close: stopped at «stage pr»")
              and not ef("tests", "npm test", "Exit code 1\n=== 0 failed, 5 passed ===\nError: coverage below 80%")
              and not ef("bash", "make deploy", "Exit code 3\nSTOP — the deploy")
              and ef("tests", "run_tests.py", "Exit code 1\nFF..\n====\nFAIL: test_ac1 (tests.test_button)\n"),
              "S-5g: a recorded STOP and a test run with failing tests are expected, not wasted; usage errors stay errors")

        # S-5c: a resumed run (approve_plan) has two sessions in one stream: cost and turns add up
        st = work / "two-sessions.jsonl"
        st.write_text("\n".join(json.dumps(e) for e in (
            {"type": "result", "_t": 10.0, "total_cost_usd": 0.5, "num_turns": 4, "modelUsage": {"m": {"costUSD": 0.5}}},
            {"type": "result", "_t": 30.0, "total_cost_usd": 1.25, "num_turns": 6, "modelUsage": {"m": {"costUSD": 1.25}}})))
        pr = model.profile(st)
        check(pr["cost_usd"] == 1.75 and pr["turns"] == 10 and pr["models"] == {"m": 1.75} and pr["wall_s"] == 30.0,
              f"S-5c two sessions summed: {pr['cost_usd']} {pr['turns']} {pr['models']} {pr['wall_s']}")

        # S-5i: background subagents end with extra results (origin task-notification) in the same process; their
        # cost is the process's cumulative total, not a new amount (LOOP-011 2026-12-13: 0.35 + 8 x 2.44 read as 19.86)
        st = work / "notifications.jsonl"
        tn = {"origin": {"kind": "task-notification"}}
        st.write_text("\n".join(json.dumps(e) for e in (
            {"type": "result", "_t": 70.0, "total_cost_usd": 0.35, "num_turns": 31, "duration_api_ms": 60000,
             "modelUsage": {"s": {"costUSD": 0.35}}},
            {"type": "result", "_t": 500.0, "total_cost_usd": 2.0, "num_turns": 36, "duration_api_ms": 400000,
             "modelUsage": {"s": {"costUSD": 1.5}, "o": {"costUSD": 0.5}}},
            {"type": "result", "_t": 520.0, "total_cost_usd": 2.25, "num_turns": 15, "duration_api_ms": 420000,
             "modelUsage": {"s": {"costUSD": 1.6}, "o": {"costUSD": 0.65}}, **tn},
            {"type": "result", "_t": 530.0, "total_cost_usd": 2.25, "num_turns": 4, "duration_api_ms": 420000,
             "modelUsage": {"s": {"costUSD": 1.6}, "o": {"costUSD": 0.65}}, **tn})))
        pr = model.profile(st)
        check(pr["cost_usd"] == 2.6 and pr["turns"] == 86 and pr["models"] == {"s": 1.95, "o": 0.65}
              and pr["api_s"] == 480.0,
              f"S-5i notification results not summed: {pr['cost_usd']} {pr['turns']} {pr['models']} {pr['api_s']}")

        # S-5j: every claude process starts with a `stress_process` marker; inside one process each result is the
        # process's cumulative total, whatever its origin (Maister pilot 2026-12-14: a ScheduleWakeup turn, with no
        # origin, read as a new process: 2.78 + 2.80 = 5.58 instead of 2.80); separate processes still add up
        mk = {"type": "stress_process"}
        st = work / "wakeup.jsonl"
        st.write_text("\n".join(json.dumps(e) for e in (
            {**mk, "_t": 0.0},
            {"type": "result", "_t": 300.0, "total_cost_usd": 2.77, "num_turns": 34, "modelUsage": {"s": {"costUSD": 2.77}}},
            {"type": "result", "_t": 310.0, "total_cost_usd": 2.77, "num_turns": 4, "modelUsage": {"s": {"costUSD": 2.77}}, **tn},
            {"type": "result", "_t": 400.0, "total_cost_usd": 2.8, "num_turns": 1, "modelUsage": {"s": {"costUSD": 2.8}}})))
        pr = model.profile(st)
        st2 = work / "resumed.jsonl"
        st2.write_text("\n".join(json.dumps(e) for e in (
            {**mk, "_t": 0.0}, {"type": "result", "_t": 10.0, "total_cost_usd": 1.0, "num_turns": 3},
            {**mk, "_t": 11.0}, {"type": "result", "_t": 20.0, "total_cost_usd": 0.5, "num_turns": 2})))
        pr2 = model.profile(st2)
        mkout = work / "marker.jsonl"
        one = work / "one_result.py"
        one.write_text("import json\nprint(json.dumps({'type': 'result', 'total_cost_usd': 0.1}))\n")
        model.run_claude([sys.executable, str(one)], work, os.environ.copy(), 60, mkout)
        first = json.loads(mkout.read_text().splitlines()[0]) if mkout.is_file() else {}
        check(pr["cost_usd"] == 2.8 and pr2["cost_usd"] == 1.5 and first.get("type") == "stress_process",
              f"S-5j one process = one total, processes add up, run_claude marks the start: {pr['cost_usd']} "
              f"{pr2['cost_usd']} {first}")

        # S-5d: --max-total-usd skips model runs that would pass the campaign limit (the estimate comes first)
        out = work / "capped"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "stress.py"), "run", "--scenario", "LOOP-001",
                            "--repeat", "2", "--claude", f"{sys.executable} {FAKE}", "--max-total-usd", "0.05", "--yes",
                            "--out", str(out)], capture_output=True, text=True, timeout=600)
        res = json.loads((out / "result.json").read_text()) if (out / "result.json").is_file() else {"scenarios": []}
        check("estimated $" in r.stdout and [x["verdict"] for x in res["scenarios"]] == ["SKIP", "SKIP"],
              f"S-5d campaign limit: {r.stdout[-400:]} {[x['verdict'] for x in res['scenarios']]}")

        # S-5k: --max-total-usd is a hard cap — each run gets a session budget no larger than what is left of the limit
        # (2026-12-14 tf rerun 4: the last LOOP-011 run started at $8.93 of $12 with a ~$2.4 estimate, cost $4.81)
        out = work / "hardcap"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "stress.py"), "run", "--scenario", "LOOP-001",
                            "--repeat", "2", "--claude", f"{sys.executable} {FAKE}", "--max-total-usd", "1.5", "--yes",
                            "--out", str(out)], capture_output=True, text=True, timeout=600)
        caps = []
        for rep in ("r0", "r1"):
            f = out / "work" / "model" / "LOOP-001" / rep / ".stress" / "fake_argv.json"
            argv = json.loads(f.read_text()) if f.is_file() else []
            caps.append(float(argv[argv.index("--max-budget-usd") + 1]) if "--max-budget-usd" in argv else None)
        check(caps[0] == 1.5 and caps[1] is not None and 1.3 < caps[1] < 1.5,
              f"S-5k each run's --max-budget-usd is capped by the rest of the campaign limit: {caps} {r.stdout[-300:]}")
        sys.path.insert(0, str(ROOT / "tools"))
        import stress as stress_cli
        c = stress_cli.Campaign(5.0)
        a, b, d = c.reserve(1.5, 3, wait=False), c.reserve(1.5, 3, wait=False), c.reserve(1.5, 3, wait=False)
        c.settle(a, 0.5)
        e = c.reserve(1.5, 3, wait=False)
        check((a, b, d, e) == (3.0, 2.0, None, 2.5),
              f"S-5l concurrent runs reserve their cap, not the estimate, so together they stay within the limit: "
              f"{(a, b, d, e)}")
        check(stress_cli.Campaign(None).reserve(1.5, 3, wait=False) == 3.0, "S-5m no limit → the scenario's own budget")

        # S-5h: --env runs each model scenario also with an environment variable (A/B of a threshold that lives in the
        # environment, not in the configuration); with --set the variant carries both; ids get ~KEY
        out = work / "env-ab"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "stress.py"), "run", "--scenario", "LOOP-001",
                            "--env", "CLAUDE_CONTEXT_WARN_K=300", "--set", "loop.review=final",
                            "--claude", f"{sys.executable} {FAKE}", "--max-total-usd", "0.01", "--yes",
                            "--out", str(out)], capture_output=True, text=True, timeout=600)
        res = json.loads((out / "result.json").read_text()) if (out / "result.json").is_file() else {"scenarios": []}
        check([x["id"] for x in res["scenarios"]] == ["LOOP-001", "LOOP-001~review+CLAUDE_CONTEXT_WARN_K"],
              f"S-5h --env variant ids: {[x['id'] for x in res['scenarios']]} {r.stdout[-300:]} {r.stderr[-300:]}")
        sys.path.insert(0, str(ROOT / "tools"))
        import stress as stress_cli
        v = stress_cli.ab_variants([{"id": "X", "engine": "model", "setup": []}], [], ["K=1"], True)
        check(v == [{"id": "X~K", "engine": "model", "setup": [{"fault": "env", "vars": {"K": "1"}}]}],
              f"S-5h --env only: {v}")

        # S-10: --concurrency 2 — two runs of one fixture build its template once, not both at once into the same
        # directory (LOOP-011 2026-12-13: FileExistsError / Directory not empty before the model started)
        from concurrent.futures import ThreadPoolExecutor
        common._TEMPLATES.clear()
        with ThreadPoolExecutor(2) as ex:
            futs = [ex.submit(common.template, "node-tasks", work / "race", "default", "none") for _ in range(2)]
            errs, paths = [], set()
            for f in futs:
                try:
                    paths.add(f.result())
                except Exception as e:  # noqa: BLE001 — the race shows as any of several OS errors
                    errs.append(repr(e)[:200])
        check(not errs and len(paths) == 1, f"S-10 one template for parallel runs: {errs} {paths}")

        # S-11: stopping tf stress (SIGTERM, as pkill does) stops the claude session it started; the session runs in its
        # own process group, so it outlived the runner and went on spending (LOOP-011 2026-12-13)
        slow = work / "slow_claude.py"
        pidf = work / "slow.pid"
        slow.write_text("import json, os, sys, time\n"
                        f"open({str(pidf)!r}, 'w').write(str(os.getpid()))\n"
                        "print(json.dumps({'type': 'system', 'subtype': 'init'}), flush=True)\n"
                        "time.sleep(120)\n")
        proc = subprocess.Popen([sys.executable, str(ROOT / "tools" / "stress.py"), "run", "--scenario", "LOOP-001",
                                 "--claude", f"{sys.executable} {slow}", "--yes", "--out", str(work / "stopped")],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 300
        while not pidf.exists() and time.time() < deadline and proc.poll() is None:
            time.sleep(0.5)
        alive_after = None
        if pidf.exists():
            child = int(pidf.read_text())
            proc.terminate()
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                proc.kill()
            time.sleep(1)
            try:
                os.kill(child, 0)
                alive_after = True
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                alive_after = False
        else:
            proc.kill()
        check(alive_after is False, f"S-11 the claude session stops with tf stress: alive={alive_after}")

        # S-12: rescore also re-judges the A/B variants (ids `ID~…`), which are not in the library under that id
        out = work / "variant"
        subprocess.run([sys.executable, str(ROOT / "tools" / "stress.py"), "run", "--scenario", "LOOP-001",
                        "--set", "loop.review=final", "--set-only", "--claude", f"{sys.executable} {FAKE}", "--yes",
                        "--out", str(out)], capture_output=True, text=True, timeout=600)
        resf = out / "result.json"
        if resf.is_file():
            data = json.loads(resf.read_text())
            for x in data["scenarios"]:
                x["verdict"] = "STALE"
            resf.write_text(json.dumps(data))
            subprocess.run([sys.executable, str(ROOT / "tools" / "stress.py"), "rescore", str(out)],
                           capture_output=True, text=True, timeout=300)
            data = json.loads(resf.read_text())
        else:
            data = {"scenarios": []}
        check([x["id"] for x in data["scenarios"]] == ["LOOP-001~review"]
              and all(x["verdict"] != "STALE" for x in data["scenarios"]),
              f"S-12 rescore re-judges a variant: {[(x['id'], x['verdict']) for x in data['scenarios']]}")

        # S-13: layout bare — the fixture in a git repository without the factory, for a session with another workflow
        # (the Maister benchmark, plan 2026-12-14): no .tf/, no .claude/, one commit
        common._TEMPLATES.clear()
        bare = common.template("node-tasks", work / "bare", "bare", "none")
        log = subprocess.run(["git", "-C", str(bare), "log", "--oneline"], capture_output=True, text=True).stdout
        check((bare / "package.json").is_file() and not (bare / ".tf").exists() and not (bare / ".claude").exists()
              and len(log.splitlines()) == 1, f"S-13 a bare template: {sorted(x.name for x in bare.iterdir())} {log}")

        # S-14: plugin_dir — the session gets --plugin-dir from the scenario, with $VARS expanded; an unset variable
        # stops the scenario before the session (a run without the plugin would measure the wrong thing)
        rec = work / "rec_claude.py"
        argvf = work / "argv.json"
        setf = work / "settings.json"
        rec.write_text("import json, os, shutil, sys\n"
                       f"open({str(argvf)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
                       "s = os.path.join('.claude', 'settings.local.json')\n"
                       f"os.path.exists(s) and shutil.copy(s, {str(setf)!r})\n"
                       "print(json.dumps({'type': 'result', 'subtype': 'success', 'total_cost_usd': 0.01, "
                       "'num_turns': 1, 'result': 'ok'}), flush=True)\n")
        plug = work / "plug"
        plug.mkdir()
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "stress.py"), "run", "--scenario", "BENCH-M-005",
                            "--claude", f"{sys.executable} {rec}", "--yes", "--out", str(work / "bench")],
                           capture_output=True, text=True, timeout=600, env={**os.environ, "TF_STRESS_MAISTER": str(plug)})
        argv = json.loads(argvf.read_text()) if argvf.is_file() else []
        prompt = argv[argv.index("-p") + 1] if "-p" in argv else ""
        check("--plugin-dir" in argv and argv[argv.index("--plugin-dir") + 1] == str(plug)
              and prompt.startswith("/maister:development"),
              f"S-14 the session gets the plugin and the workflow's command: {argv[:12]} {r.stdout[-300:]} {r.stderr[-300:]}")
        allow = json.loads(setf.read_text()).get("permissions", {}).get("allow", []) if setf.is_file() else []
        check("Bash(node --test *)" in allow and "Bash(git commit *)" in allow and f"Bash(node {plug}/*)" in allow
              and not any("$" in a for a in allow),
              f"S-14d a bare project gets the factory's generic commands and the scenario's own rules, expanded: {allow}")
        argvf.unlink(missing_ok=True)
        env_no = {k: v for k, v in os.environ.items() if k != "TF_STRESS_MAISTER"}
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "stress.py"), "run", "--scenario", "BENCH-M-005",
                            "--claude", f"{sys.executable} {rec}", "--yes", "--out", str(work / "bench2")],
                           capture_output=True, text=True, timeout=600, env=env_no)
        check(not argvf.exists() and "TF_STRESS_MAISTER" in (r.stdout + r.stderr),
              f"S-14b an unset plugin variable stops the scenario before the session: {r.stdout[-400:]} {r.stderr[-300:]}")
        # S-14c: the benchmark scenarios (tag bench) run only when chosen by id or --suite bench — never inside a
        # campaign of another suite (all, model, Loop speed), where they would spend on another workflow
        lib14 = common.load_library([])
        pick = lambda suite, ids=None: {s["id"] for s in common.select(lib14, suite, ids, None)}  # noqa: E731
        check(not any(i.startswith("BENCH-") for i in pick("all") | pick("model") | pick("Loop speed") | pick(None))
              and {"BENCH-M-005", "BENCH-M-011"} <= pick("bench") and pick(None, ["BENCH-M-005"]) == {"BENCH-M-005"},
              f"S-14c bench only on request: {sorted(i for i in pick('all') if i.startswith('BENCH'))} {sorted(pick('bench'))}")

        # S-6: the model engine end to end with the fake claude (node fixture): PASS, profile, probe log
        sc = {"id": "T-MODEL", "name": "fake typo", "category": "Loop speed", "engine": "model", "fixture": "node-tasks",
              "input": "typo", "budget": 1, "tags": [],
              "expect": {"outcome": "delivered", "check": "typo", "max_wall": "60s", "max_cost": 0.5, "max_tool_errors": 1}}
        o = Namespace(claude=f"{sys.executable} {FAKE}", model=None, timeout=2, _rep=0)
        node_ok = subprocess.run(["node", "--version"], capture_output=True).returncode == 0
        if node_ok:
            r = model.run_model(sc, work, o)
            check(r["verdict"] == "PASS", f"S-6 fake run verdict {r['verdict']}: {r['checks']}")
            p = r["profile"]
            check(p["tool_calls"] == 5 and p["tool_errors"] == 1, f"S-6 tool calls/errors: {p['tool_calls']} {p['tool_errors']}")
            check("model (main)" in p["by_category"] and "factory scripts" in p["by_category"] and "git" in p["by_category"],
                  f"S-6 categories: {p['by_category']}")
            check("intake" in p["by_phase"], f"S-6 the run_state.py stage call starts a phase: {p['by_phase']}")
            check(p["wasted"] and "missing.py" in p["wasted"][0]["detail"], f"S-6 wasted call recorded: {p['wasted']}")
            check(p["cost_usd"] == 0.12 and p["turns"] == 6, "S-6 cost and turns from the result event")
            check(p["hooks"] == {} or isinstance(p["hooks"], dict), "S-6 hook stats present")
            # S-7: the evaluator fails a run against a stricter expectation, with the reason
            sc2 = dict(sc, expect={"outcome": "stop:plan-approval", "max_cost": 0.05})
            col = model.collect(Path(r["project"]))
            checks, _ = model.evaluate(sc2, p, col, Path(r["project"]))
            failed = {c["name"] for c in checks if not c["ok"]}
            check(failed == {"outcome", "cost"}, f"S-7 failed checks: {failed}")
            data = {"meta": {"date": "x", "factory_version": "1", "factory_sha": "a"},
                    "scenarios": [dict(r, id="T-MODEL", name="fake", category="Loop speed", engine="model", tags=[],
                                       why=report.why(dict(r, engine="model")))]}
            data["hotspots"] = report.hotspots(data["scenarios"])
            check(any(h["area"].startswith("time: model") for h in data["hotspots"]), "S-7 hotspots rank model time")
            check(any(h["area"].startswith("wasted:") for h in data["hotspots"]), "S-7 hotspots list wasted calls")
            # S-8: compare flags a slower, failing candidate; junit is well formed
            worse = json.loads(json.dumps(data))
            worse["scenarios"][0]["verdict"] = "FAIL"
            worse["scenarios"][0]["profile"]["wall_s"] = p["wall_s"] + 100
            regs = report.compare(data, worse)
            check(any("PASS → FAIL" in x for x in regs) and any("slower" in x for x in regs), f"S-8 regressions: {regs}")
            xml.dom.minidom.parseString(report.junit(worse))
            report.write_all(work / "out", data)
            check((work / "out" / "report.md").read_text().startswith("# tf stress"), "S-8 report.md written")
        else:
            print("ℹ node not found — S-6..S-8 skipped")

    # S-9: the real-task scenario (LOOP-011, fixture node-invoices): the fixture's own tests pass, the hidden check fails
    # on the unchanged fixture, and the planted rounding bug in money.js is there (4.50 at 23% gives 1.03, not 1.04)
    inv = ROOT / "tools" / "stress" / "fixtures" / "node-invoices"
    sc9 = next((s for s in lib if s["id"] == "LOOP-011"), None)
    check(sc9 is not None and sc9.get("fixture") == "node-invoices" and sc9["expect"].get("check") == "corrections"
          and sc9.get("approve_plan") is True,
          f"S-9 LOOP-011 in the library: {sc9 and sc9.get('expect')}")
    if subprocess.run(["node", "--version"], capture_output=True).returncode == 0:
        with tempfile.TemporaryDirectory() as tmp9:
            proj9 = Path(tmp9) / "p"
            shutil.copytree(inv, proj9)
            r = subprocess.run(["node", "--test"] + sorted(str(f) for f in (proj9 / "test").glob("*.test.js")),
                               cwd=proj9, capture_output=True, text=True, timeout=120)
            check(r.returncode == 0, f"S-9 fixture tests green: {r.stdout[-400:]}")
            r = subprocess.run(["node", "--test", "--test-reporter=tap", str(common.CHECKS / "corrections.test.mjs")], cwd=common.CHECKS,
                               capture_output=True, text=True, timeout=120, env={**common.clean_env(), "PROJ": str(proj9)})
            check(r.returncode != 0 and "not ok" in r.stdout, "S-9 the hidden check fails on the unchanged fixture")
            r9 = r
            r = subprocess.run(["node", "--input-type=module", "-e",
                                "import('./src/lib/money.js').then(m => console.log(m.percentOf(4.5, 23)))"],
                               cwd=proj9, capture_output=True, text=True, timeout=60)
            check(r.stdout.strip() == "1.03", f"S-9 the planted rounding bug is present: {r.stdout.strip()} {r.stderr[-200:]}")
            # S-9b: docs/domena.md rounds halves away from zero for every amount (1,035 -> 1,04): the planted bug is in
            # roundCents itself, so the hidden check wants it fixed for positive amounts too. A fix of only the
            # negative halves (10 of 11 tf runs of 2026-12-13, read then as "existing totals unchanged") fails it
            hc = lambda: subprocess.run(["node", "--test", "--test-reporter=tap", str(common.CHECKS / "corrections.test.mjs")],  # noqa: E731
                                        cwd=common.CHECKS, capture_output=True, text=True, timeout=120,
                                        env={**common.clean_env(), "PROJ": str(proj9)}).stdout
            check(re.search(r"^not ok \d+ - zaokrąglenie połówek", r9.stdout, re.M) is not None,
                  "S-9b the hidden check finds the planted bug in positive amounts of the unchanged fixture")
            money = proj9 / "src/lib/money.js"
            src = money.read_text(encoding="utf-8")
            money.write_text(src.replace("return Math.round(value * 100) / 100;",
                                         "if (value >= 0) return Math.round(value * 100) / 100;\n"
                                         "  return -Math.round(-value * 100 + 1e-9) / 100 || 0;"), encoding="utf-8")
            out_neg = hc()
            money.write_text(src.replace("return Math.round(value * 100) / 100;",
                                         "return (Math.sign(value) * Math.round(Math.abs(value) * 100 + 1e-9)) / 100 || 0;"), encoding="utf-8")
            out_all = hc()
            check(re.search(r"^not ok \d+ - zaokrąglenie połówek", out_neg, re.M) is not None
                  and re.search(r"^ok \d+ - zaokrąglenie połówek", out_all, re.M) is not None,
                  f"S-9b only the fix for every amount passes the rounding test: {out_neg[-200:]} | {out_all[-200:]}")
    else:
        print("ℹ node not found — S-9 skipped")

    print(f"{total - len(fails)}/{total} checks passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

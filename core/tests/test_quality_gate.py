#!/usr/bin/env python3
"""Tests of the quality gate `.claude/hooks/quality_gate.py` (Stop/SubagentStop: build and tests green before finishing)
and of the test lock `.claude/hooks/test_lock.py` in a temporary git repository. python3 tests/test_quality_gate.py"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".claude" / "hooks").is_dir())
GATE = ROOT / ".claude" / "hooks" / "quality_gate.py"
LOCK = ROOT / ".claude" / "hooks" / "test_lock.py"

CHECK = """import pathlib, sys, time
p = pathlib.Path(__file__).parent
(p / "runs.log").open("a").write("run\\n")
mode = (p / "mode.txt").read_text().strip() if (p / "mode.txt").exists() else "pass"
if mode == "slow":
    time.sleep(5)
if mode == "long":   # a long log: the first error at the beginning, the summary at the end
    print("FIRST ERROR test_start: oczekiwano 1, jest 2")
    for i in range(400):
        print(f"line {i:04d} " + ("MIDDLE " if i == 200 else "") + "x" * 30)
    print("SUMMARY 1 failed, 399 passed")
    sys.exit(1)
if mode == "slowfail":   # red after 3 s: longer than stop_wait in the background tests
    time.sleep(3)
if mode == "zero":   # a runner that found no tests and still exits 0 (unittest before 3.12, mocha, node --test)
    print("Ran 0 tests in 0.000s")
    print("OK")
    sys.exit(0)
if mode in ("fail", "slowfail"):
    print("FAILED test_suma: expected 4, got 5")
    sys.exit(1)
print("2 passed")
"""


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def setup(tmp: Path, config: dict | None) -> Path:
    repo = tmp / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "src" / "app.py").write_text("x = 1\n")
    (repo / "docs" / "notes.md").write_text("# n\n")
    (repo / "check.py").write_text(CHECK)
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    (repo / ".claude").mkdir()
    if config is not None:
        (repo / ".claude" / "quality-gate.json").write_text(json.dumps(config))
    return repo


def hook(repo, event="Stop", **env):
    data = {"hook_event_name": event, "stop_hook_active": False, "session_id": "s1"}
    return subprocess.run([sys.executable, str(GATE)], input=json.dumps(data), capture_output=True, text=True,
                          timeout=60, env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo), **env})


def runs(repo) -> int:
    f = repo / "runs.log"
    return len(f.read_text().splitlines()) if f.exists() else 0


def blocked(r) -> dict | None:
    try:
        out = json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        return None
    return out if out.get("decision") == "block" else None


def main() -> int:
    fails = []
    total = 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)
            print(f"✗ {msg}")

    for f in (GATE, LOCK):
        if not f.is_file():
            print(f"✗ missing {f}")
            return 1
    cfg = {"command": f"{sys.executable} check.py", "watch": ["src/"], "timeout": 3, "max_blocks": 2}
    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "a", None)
        (repo / "src" / "app.py").write_text("x = 2\n")
        r = hook(repo)
        check(r.returncode == 0 and not r.stdout.strip() and runs(repo) == 0, f"Q-1: without a configuration it does nothing: {r.stdout}{r.stderr}")

        repo = setup(Path(t) / "b", cfg)
        r = hook(repo)
        check(r.returncode == 0 and runs(repo) == 0, f"Q-2: without changes the tests are not run: {runs(repo)}")

        (repo / "src" / "app.py").write_text("x = 2\n")
        (repo / "mode.txt").write_text("fail")
        r = hook(repo)
        b = blocked(r)
        check(b is not None and "test_suma" in b.get("reason", "") and runs(repo) == 1,
              f"Q-3: red tests after a change in watch -> a block with the end of the output: {r.stdout}{r.stderr}")

        (repo / "mode.txt").write_text("pass")
        (repo / "src" / "app.py").write_text("x = 3\n")
        r = hook(repo)
        n = runs(repo)
        r2 = hook(repo)
        check(blocked(r) is None and blocked(r2) is None and runs(repo) == n,
              f"Q-4: green -> no block, the same diff a second time without a run: {r.stdout} {runs(repo)} vs {n}")

        (repo / "docs" / "notes.md").write_text("# change\n")
        n = runs(repo)
        r = hook(repo)
        check(blocked(r) is None and runs(repo) == n, f"Q-5: a change outside watch does not run the tests: {runs(repo)} vs {n}")

        # the task directory (docs/project/changes/, written by `tf task`) is not a code change — also without `watch`
        wide = setup(Path(t) / "b2", {k: v for k, v in cfg.items() if k != "watch"})
        (wide / "mode.txt").write_text("fail")
        git(wide, "add", "-A")
        git(wide, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "configuration")
        (wide / "docs" / "project" / "changes" / "T-1").mkdir(parents=True)
        (wide / "docs" / "project" / "changes" / "T-1" / "task.json").write_text("{}")
        (wide / "docs" / "project" / "changes" / "INDEX.md").write_text("# Tasks\n")
        r = hook(wide)
        check(blocked(r) is None and runs(wide) == 0, f"Q-5a: a change only in the task directory does not run the gate: {r.stdout} {runs(wide)}")
        (wide / "src" / "app.py").write_text("x = 9\n")
        r = hook(wide)
        check(blocked(r) is not None and runs(wide) == 1, f"Q-5b: a code change next to task files still runs the gate: {r.stdout} {runs(wide)}")

        (repo / "mode.txt").write_text("fail")
        (repo / "src" / "app.py").write_text("x = 4\n")
        (repo / ".claude" / "quality-gate.expected-red").write_text("batch K2: a red test from the plan")
        r = hook(repo)
        check(blocked(r) is None, f"Q-6: a declared red batch (expected-red) let through: {r.stdout}")
        (repo / ".claude" / "quality-gate.expected-red").unlink()

        r1, r2, r3 = hook(repo), hook(repo), hook(repo)
        check(blocked(r1) and blocked(r2) and blocked(r3) is None and "human" in (r3.stdout + r3.stderr).lower(),
              f"Q-7: after max_blocks blocks of the same diff it lets through with a message: {r3.stdout}{r3.stderr}")

        (repo / "src" / "app.py").write_text("x = 5\n")
        n = runs(repo)
        r = hook(repo, QG_GATE_DISABLE="1")
        check(blocked(r) is None and runs(repo) == n, f"Q-8: QG_GATE_DISABLE=1 turns the gate off: {r.stdout}")

        # Q-9: the end of a subagent runs no tests by default (plan 2026-12-09, step 2: subagents queued on the test
        # lock and held the turn); `"subagent": "full"` brings the old behaviour back
        n = runs(repo)
        r = hook(repo, event="SubagentStop")
        check(blocked(r) is None and runs(repo) == n and "ℹ" in r.stderr and "subagent" in r.stderr,
              f"Q-9: SubagentStop runs nothing by default, one note: {runs(repo)} vs {n} {r.stdout}{r.stderr}")
        r = hook(repo, event="SubagentStop")
        check("ℹ" not in r.stderr, f"Q-9a: the note once per code state: {r.stderr}")
        gate_cfg = repo / ".claude" / "quality-gate.json"
        gate_cfg.write_text(json.dumps({**cfg, "subagent": "full"}))
        r = hook(repo, event="SubagentStop")
        check(blocked(r) is not None and runs(repo) == n + 1,
              f"Q-9b: subagent: full -> SubagentStop blocks red as before: {r.stdout}{r.stderr}")
        gate_cfg.write_text(json.dumps(cfg))

        (repo / "mode.txt").write_text("slow")
        (repo / "src" / "app.py").write_text("x = 6\n")
        r = hook(repo)
        b = blocked(r)
        check(b is not None and "limit" in b.get("reason", "").lower(), f"Q-10: timeout exceeded -> a block with a description: {r.stdout}{r.stderr}")

        # test lock
        holder = subprocess.Popen([sys.executable, str(LOCK), "--", sys.executable, "-c", "import time; time.sleep(4)"],
                                  cwd=repo, env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)})
        time.sleep(1)
        r = subprocess.run([sys.executable, str(LOCK), "--", sys.executable, "-c", "print('executed')"], cwd=repo,
                           capture_output=True, text=True, timeout=30,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo), "QG_LOCK_WAIT": "1"})
        check(r.returncode == 75 and "executed" not in r.stdout and "LOCK" in (r.stdout + r.stderr).upper(),
              f"L-1: the lock busy for longer than QG_LOCK_WAIT -> code 75 without running: {r.returncode} {r.stdout}{r.stderr}")
        r = subprocess.run([sys.executable, str(LOCK), "--", sys.executable, "-c", "print('executed')"], cwd=repo,
                           capture_output=True, text=True, timeout=30,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo), "QG_LOCK_WAIT": "1",
                                "TF_TEST_LOCK_HELD": "1"})
        check(r.returncode == 0 and "executed" in r.stdout, f"L-2: re-entrant (TF_TEST_LOCK_HELD) runs immediately: {r.stdout}{r.stderr}")
        holder.wait(timeout=20)
        r = subprocess.run([sys.executable, str(LOCK), "--", sys.executable, "-c", "import sys; sys.exit(3)"], cwd=repo,
                           capture_output=True, text=True, timeout=30, env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)})
        check(r.returncode == 3, f"L-3: a free lock -> the command's exit code: {r.returncode}")
        # L-4: a passing run prints its summary only (r11: ~4,200 chars of passing TAP per run stayed in the context);
        # a failing one prints everything; the factory's own callers (TF_TEST_LOCK_FULL=1) always get everything
        many = "for i in range(60): print(f'ok {i}')\nprint('# pass 60')"
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
        r_ok = subprocess.run([sys.executable, str(LOCK), "--", sys.executable, "-c", many], cwd=repo,
                              capture_output=True, text=True, timeout=30, env=env)
        r_full = subprocess.run([sys.executable, str(LOCK), "--", sys.executable, "-c", many], cwd=repo,
                                capture_output=True, text=True, timeout=30, env={**env, "TF_TEST_LOCK_FULL": "1"})
        r_bad = subprocess.run([sys.executable, str(LOCK), "--", sys.executable, "-c", many + "\nraise SystemExit(1)"],
                               cwd=repo, capture_output=True, text=True, timeout=30, env=env)
        check(r_ok.returncode == 0 and "ok 0\n" not in r_ok.stdout and "# pass 60" in r_ok.stdout and "lines of a passing"
              in r_ok.stdout and "ok 0\n" in r_full.stdout and r_bad.returncode == 1 and "ok 0\n" in r_bad.stdout
              and "exited with code 1" in r_bad.stderr,
              f"L-4: a passing run is brief, a failing or factory run is whole: {r_ok.stdout[-200:]} | {r_bad.stderr[-200:]}")

    # bounded output: the agent gets the beginning and the end of a long log, all of it is in a file
    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "o1", cfg)
        (repo / "src" / "app.py").write_text("x = 3\n")
        (repo / "mode.txt").write_text("long")
        b = blocked(hook(repo)) or {}
        reason = b.get("reason", "")
        full = repo / ".tf" / "logs" / "quality-gate-output.txt"
        saved = full.read_text(encoding="utf-8") if full.is_file() else ""
        check("FIRST ERROR test_start" in reason and "SUMMARY 1 failed" in reason and "MIDDLE" not in reason,
              f"B-1: a long log -> the message has the beginning and the end, without the middle: {reason[:200]} … {reason[-200:]}")
        check(".tf/logs/quality-gate-output.txt" in reason and "skipped" in reason and len(reason) < 5000,
              f"B-2: the message says how much was skipped and where the whole is; it stays short ({len(reason)} characters)")
        check("FIRST ERROR" in saved and "MIDDLE" in saved and "SUMMARY" in saved,
              f"B-3: the full output saved in .tf/logs/quality-gate-output.txt ({len(saved)} characters)")
        (repo / "src" / "app.py").write_text("x = 4\n")
        (repo / "mode.txt").write_text("fail")
        b = blocked(hook(repo)) or {}
        check("test_suma" in b.get("reason", "") and "skipped" not in b.get("reason", ""),
              f"B-4: short output goes into the message in full, without a note about skipping: {b.get('reason', '')[-200:]}")
        now = full.read_text(encoding="utf-8") if full.is_file() else ""
        check("test_suma" in now and "MIDDLE" not in now, "B-5: the file with the full output contains the last run, not the previous one")

    # `related`: only the tests related to the changed files (an Nx monorepo: the whole suite every turn is too slow)
    rel_py = ("import json, pathlib, sys\np = pathlib.Path(__file__).parent\n"
              "(p / 'related.log').open('a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
              "sys.exit(1 if (p / 'mode.txt').exists() and (p / 'mode.txt').read_text().strip() == 'fail' else 0)\n")

    def related_runs(repo) -> list:
        f = repo / "related.log"
        return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []

    spec = importlib.util.spec_from_file_location("quality_gate_mod", GATE)
    qg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qg)
    files = ["apps/web/a b.ts", "libs/ui/c.ts"]
    check(qg.expand_related("npx nx affected -t test --files={files,}", files)
          == ["npx", "nx", "affected", "-t", "test", "--files=apps/web/a b.ts,libs/ui/c.ts"],
          "R-0a: {files,} inside a token -> one argument joined with commas")
    check(qg.expand_related("npx jest --findRelatedTests {files} --ci", files)
          == ["npx", "jest", "--findRelatedTests", "apps/web/a b.ts", "libs/ui/c.ts", "--ci"],
          "R-0b: the token {files} -> one argument per file (a space in a name stays inside the argument)")
    check(qg.expand_related(["npx", "vitest", "related", "--run", "{files}"], files[1:])
          == ["npx", "vitest", "related", "--run", "libs/ui/c.ts"], "R-0c: an argument-list template")

    # R-0d..e: {dirs} — the directories of the changed source files (neutral: no test tool is known to the factory)
    check(qg.expand_related("go test {dirs}", ["pkg/tariff/tariff.go", "README.md", "main.go"]) == ["go", "test", ".", "./pkg/tariff"],
          "R-0d: {dirs} -> the directories of the changed source files only ('.' for the root)")
    check(qg.expand_related("run {dirs}", ["README.md"]) is None, "R-0e: a placeholder with nothing -> None (the full command)")
    # R-0f: {tests} — only the changed files that are tests (tf stress r11: `node --test {files}` ran public/index.html as a
    # test file and failed the slice); none changed → None (the full command)
    check(qg.expand_related("node --test {tests}", ["public/app.js", "public/index.html", "test/app.test.js",
                                                     "src/a_test.go", "pkg/test_b.py", "web/c.spec.ts"])
          == ["node", "--test", "test/app.test.js", "src/a_test.go", "pkg/test_b.py", "web/c.spec.ts"]
          and qg.expand_related("node --test {tests}", ["src/a.js"]) is None
          and qg.expand_related("node --test {files}", ["src/a.js", "test/a.test.js"]) == ["node", "--test", "test/a.test.js"]
          and qg.expand_related("npx jest --findRelatedTests {files}", ["src/a.js"]) == ["npx", "jest", "--findRelatedTests", "src/a.js"],
          "R-0f: {tests} -> the changed test files only; no test file -> None; a runner that executes its files reads "
          "{files} as {tests}, a related-tests runner keeps the source files")

    rcfg = {**cfg, "related": f"{sys.executable} related.py {{files}} --files={{files,}}"}
    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "r", rcfg)
        (repo / "related.py").write_text(rel_py)
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "related.py")
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "related")
        (repo / "docs" / "notes.md").write_text("# changed outside watch\n")
        r = hook(repo)
        check(r.returncode == 0 and related_runs(repo) == [] and runs(repo) == 0,
              f"R-1: no changed file in watch -> nothing runs: {related_runs(repo)} {r.stderr}")
        (repo / "src" / "app.py").write_text("x = 3\n")
        (repo / "src" / "new.py").write_text("y = 1\n")
        r = hook(repo)
        check(r.returncode == 0 and not r.stdout.strip() and runs(repo) == 0
              and related_runs(repo) == [["src/app.py", "src/new.py", "--files=src/app.py,src/new.py"]],
              f"R-2: related runs with the changed and new files ({{files}} and {{files,}}), not the full command: "
              f"{related_runs(repo)} {runs(repo)} {r.stdout}{r.stderr}")
        r = hook(repo)
        check(len(related_runs(repo)) == 1, f"R-3: green related -> the same state is not run again: {related_runs(repo)}")
        (repo / "mode.txt").write_text("fail")
        (repo / "src" / "app.py").write_text("x = 4\n")
        r = hook(repo)
        b = blocked(r)
        check(b is not None and "related.py" in b.get("reason", "") and "src/app.py" in b.get("reason", ""),
              f"R-4: red related blocks, the message names the command that ran: {r.stdout}{r.stderr}")
        (repo / "mode.txt").unlink()
        (repo / "src" / "app.py").write_text("x = 1\n")
        (repo / "src" / "new.py").unlink()
        git(repo, "rm", "-q", "src/app.py")
        r = hook(repo)
        check(runs(repo) == 1 and len(related_runs(repo)) == 2,
              f"R-5: only a deletion changed -> the full command (no file to pass): {runs(repo)} {related_runs(repo)}")
        r = subprocess.run([sys.executable, str(GATE), "--status"], capture_output=True, text=True, timeout=30,
                           env={**{k: v for k, v in os.environ.items() if k != "QG_GATE_DISABLE"},
                                "CLAUDE_PROJECT_DIR": str(repo)})
        check("gate on" in r.stdout and "related" in r.stdout and "related.py" in r.stdout and "check.py" in r.stdout,
              f"R-6: --status names the related command and the full one: {r.stdout}")

    # an active /tf-task run: the loop's `verify` checks every slice, so the gate does not repeat the whole suite
    def task_run(repo, stage="slices", age_h=0.0):
        d = repo / ".tf" / "runs" / "EBO-1"
        d.mkdir(parents=True, exist_ok=True)
        (d / "run.json").write_text(json.dumps({"key": "EBO-1", "stage": stage}))
        if age_h:
            old = time.time() - age_h * 3600
            os.utime(d / "run.json", (old, old))

    def gate_log(repo) -> list:
        f = repo / ".tf" / "logs" / "quality-gate-runs.jsonl"
        return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []

    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "t1", cfg)
        task_run(repo)
        (repo / "mode.txt").write_text("fail")
        (repo / "src" / "app.py").write_text("x = 5\n")
        r = hook(repo)
        check(r.returncode == 0 and blocked(r) is None and runs(repo) == 0 and "ℹ" in r.stderr and "EBO-1" in r.stderr,
              f"T-1: an active task run without related -> the full command is skipped with an ℹ note: "
              f"{runs(repo)} {r.stdout}{r.stderr}")
        r = hook(repo, "SubagentStop")
        check(runs(repo) == 0 and "ℹ" not in r.stderr, f"T-2: the note once per code state, not again: {r.stderr}")
        task_run(repo, stage="done")
        r = hook(repo)
        check(blocked(r) is not None and runs(repo) == 1, f"T-3: a finished run -> the gate as always: {runs(repo)} {r.stdout}")
        task_run(repo, stage="slices", age_h=7)
        (repo / "src" / "app.py").write_text("x = 6\n")
        r = hook(repo)
        check(blocked(r) is not None and runs(repo) == 2, f"T-4: a run idle for over 6 h is not active: {runs(repo)} {r.stdout}")
        log = gate_log(repo)
        check(len(log) == 2 and all(isinstance(x.get("duration_s"), (int, float)) and x.get("ok") is False for x in log),
              f"T-5: every gate run is logged with its duration (for the run report): {log}")

        repo = setup(Path(t) / "t2", {**cfg, "related": f"{sys.executable} related.py {{files}}"})
        (repo / "related.py").write_text(rel_py)
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "related.py")
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "related")
        task_run(repo)
        (repo / "src" / "app.py").write_text("x = 7\n")
        r = hook(repo, "SubagentStop")
        check(related_runs(repo) == [] and runs(repo) == 0 and blocked(r) is None and "ℹ" in r.stderr,
              f"T-6: an active task run with related -> nothing runs, the loop's verify checks the slice: "
              f"{related_runs(repo)} {runs(repo)} {r.stderr}")
        (repo / "src" / "app.py").write_text("x = 1\n")
        git(repo, "rm", "-q", "src/app.py")
        r = hook(repo)
        check(runs(repo) == 0 and related_runs(repo) == [] and blocked(r) is None,
              f"T-7: in a task run a deletion does not fall back to the full command: {runs(repo)}")

    # the factory's own files (.tf/, .claude/) are not project code: writing the gate config or a run file runs nothing
    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "f1", {k: v for k, v in cfg.items() if k != "watch"})   # watch: the whole repo
        (repo / "mode.txt").write_text("fail")
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "mode.txt")
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "mode")
        gate_cfg = repo / ".claude" / "quality-gate.json"
        gate_cfg.write_text(json.dumps({**json.loads(gate_cfg.read_text()), "related": "x {files}"}))
        (repo / ".tf" / "config").mkdir(parents=True, exist_ok=True)
        (repo / ".tf" / "config" / "config.yaml").write_text("security:\n  scanner: off\n")
        r = hook(repo, "SubagentStop")
        check(r.returncode == 0 and blocked(r) is None and runs(repo) == 0 and related_runs(repo) == [],
              f"F-1: only .claude/ and .tf/ changed -> the gate runs nothing: {runs(repo)} {r.stdout}{r.stderr}")
        check(qg.changed_files(repo, []) == [], f"F-2: changed_files leaves out .claude/ and .tf/: {qg.changed_files(repo, [])}")

    # only configuration dotfiles or documentation changed (e.g. the human edited .npmrc or a README): not code — the
    # gate runs nothing instead of the whole suite after every turn; a code file among them runs it as always
    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "n1", {k: v for k, v in cfg.items() if k != "watch"})
        (repo / "mode.txt").write_text("fail")
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "mode.txt")
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "mode")
        (repo / ".npmrc").write_text("min-release-age=7\n")
        (repo / "docs" / "notes.md").write_text("# changed\n")
        (repo / "README.md").write_text("# readme\n")
        r = hook(repo)
        check(r.returncode == 0 and blocked(r) is None and runs(repo) == 0 and "ℹ" in r.stderr,
              f"N-1: only dotfiles and docs changed -> no tests, one note: {runs(repo)} {r.stdout}{r.stderr}")
        r = hook(repo, "SubagentStop")
        check(runs(repo) == 0 and "ℹ" not in r.stderr, f"N-2: the note once per state: {r.stderr}")
        (repo / "src" / "app.py").write_text("x = 9\n")
        r = hook(repo)
        check(blocked(r) is not None and runs(repo) == 1, f"N-3: a code file among them -> the gate runs: {runs(repo)}")

    # background run (plan 2026-12-09, step 2): the end of a turn waits at most `stop_wait` seconds; longer tests go on
    # in a detached runner and their result is checked at the next end of a turn
    def bg_state(repo) -> dict:
        f = repo / ".tf" / "logs" / "quality-gate-bg.json"
        try:
            return json.loads(f.read_text())
        except (OSError, ValueError):
            return {}

    def wait_done(repo, limit=30.0) -> bool:
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if bg_state(repo).get("done"):
                return True
            time.sleep(0.2)
        return False

    with tempfile.TemporaryDirectory() as t:
        slow_cfg = {**cfg, "timeout": 30, "stop_wait": 1}
        repo = setup(Path(t) / "g1", slow_cfg)
        (repo / "mode.txt").write_text("slow")
        (repo / "src" / "app.py").write_text("x = 2\n")
        started = time.monotonic()
        r = hook(repo)
        took = time.monotonic() - started
        msg = (json.loads(r.stdout) if r.stdout.strip() else {}).get("systemMessage", "")
        check(r.returncode == 0 and blocked(r) is None and took < 4 and "background" in msg,
              f"G-1: slow tests -> the turn ends after stop_wait, the tests go on in the background: {took:.1f}s {r.stdout}{r.stderr}")
        r = hook(repo)
        check(blocked(r) is None and runs(repo) == 1, f"G-2: still running -> no second run of the same code: {runs(repo)}")
        check(wait_done(repo), f"G-3: the background run finishes and records its result: {bg_state(repo)}")
        r = hook(repo)
        st = json.loads((repo / ".tf" / "logs" / "quality-gate.json").read_text())
        check(blocked(r) is None and runs(repo) == 1 and st.get("green"),
              f"G-4: the next end of a turn takes the green result without running again: {runs(repo)} {st} {r.stdout}")

        (repo / "src" / "app.py").write_text("x = 3\n")
        (repo / "mode.txt").write_text("slowfail")
        r = hook(repo)
        check(blocked(r) is None and "background" in r.stdout, f"G-5: a slow red run starts in the background: {r.stdout}")
        check(wait_done(repo), f"G-5a: the run finishes: {bg_state(repo)}")
        r = hook(repo)
        b = blocked(r)
        check(b is not None and "test_suma" in b.get("reason", "") and runs(repo) == 2,
              f"G-6: a red background result blocks the next end of a turn: {runs(repo)} {r.stdout}{r.stderr}")
        r = hook(repo)
        check(runs(repo) == 3, f"G-7: a consumed result is not reused, the same code runs again: {runs(repo)}")
        wait_done(repo)

        # G-8: the code changed while the tests ran -> the old result is not used, the new code is tested
        repo = setup(Path(t) / "g2", slow_cfg)
        (repo / "mode.txt").write_text("slow")
        (repo / "src" / "app.py").write_text("x = 2\n")
        hook(repo)
        (repo / "src" / "app.py").write_text("x = 5\n")
        (repo / "mode.txt").write_text("fail")
        wait_done(repo)
        r = hook(repo)
        check(wait_done(repo) and runs(repo) == 2, f"G-8: changed code -> a new run, the old result ignored: {runs(repo)}")
        r = hook(repo)
        check(blocked(r) is not None and "test_suma" in blocked(r).get("reason", ""),
              f"G-8a: the new code's red result blocks: {r.stdout}{r.stderr}")

        # G-9: the test lock is busy (the agent runs tests) -> the gate skips with a note, never a block
        repo = setup(Path(t) / "g3", {**cfg, "stop_wait": 10})
        (repo / "src" / "app.py").write_text("x = 2\n")
        (repo / "mode.txt").write_text("fail")
        holder = subprocess.Popen([sys.executable, str(LOCK), "--", sys.executable, "-c", "import time; time.sleep(5)"],
                                  cwd=repo, env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)})
        time.sleep(1)
        r = hook(repo, QG_LOCK_WAIT="1")
        holder.wait(timeout=20)
        check(blocked(r) is None and runs(repo) == 0 and "lock" in r.stderr.lower(),
              f"G-9: a busy test lock -> skipped with a note: {runs(repo)} {r.stdout}{r.stderr}")

    # the gate state in plain language (tf doctor, session start)
    def status(repo, *flags, **env):
        base = {k: v for k, v in os.environ.items() if k != "QG_GATE_DISABLE"}
        return subprocess.run([sys.executable, str(GATE), "--status", *flags], capture_output=True, text=True,
                              timeout=30, env={**base, "CLAUDE_PROJECT_DIR": str(repo), **env})

    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "s1", None)
        r = status(repo)
        check(r.returncode == 0 and "disabled" in r.stdout and "quality-gate.json" in r.stdout
              and "will not block red tests" in r.stdout, f"S-1: no configuration -> disabled, with the reason and the effect: {r.stdout}{r.stderr}")
        repo = setup(Path(t) / "s2", cfg)
        r = status(repo)
        check(r.returncode == 0 and "gate on" in r.stdout and "check.py" in r.stdout and "disabled" not in r.stdout
              and "related" in r.stdout,
              f"S-2: a configuration with a command -> enabled, with the command: {r.stdout}{r.stderr}")
        r = status(repo, "--quiet-ok")
        check(r.returncode == 0 and r.stdout.strip() == "", f"S-3: --quiet-ok is silent when the gate works: {r.stdout!r}")
        r = status(repo, "--quiet-ok", QG_GATE_DISABLE="1")
        check("disabled" in r.stdout and "QG_GATE_DISABLE" in r.stdout, f"S-4: a switch in the environment -> disabled: {r.stdout}")
        (repo / ".claude" / "settings.local.json").write_text(json.dumps({"env": {"QG_GATE_DISABLE": "1"}}))
        r = status(repo)
        check("disabled" in r.stdout and "settings.local.json" in r.stdout, f"S-5: a switch in the settings -> the file is named: {r.stdout}")
        (repo / ".claude" / "settings.local.json").unlink()
        (repo / ".claude" / "quality-gate.expected-red").write_text("TDD batch: invoice import")
        r = status(repo, "--quiet-ok")
        check("lets red tests through" in r.stdout and "invoice import" in r.stdout, f"S-6: a red-batch marker -> a warning with the reason: {r.stdout}")
        repo = setup(Path(t) / "s6b", {"command": "npm test", "related_decision": {"state": "not-found",
                                                                                  "reason": "no per-file runner"}})
        r = status(repo)
        check("⚠" in r.stdout and "not found" in r.stdout and "no per-file runner" in r.stdout,
              f"S-6b: a recorded not-found related -> a warning with the reason (tf doctor): {r.stdout}")
        repo = setup(Path(t) / "s7", {"watch": ["src/"]})
        r = status(repo)
        check("disabled" in r.stdout and "command" in r.stdout, f"S-7: a configuration without a command -> disabled: {r.stdout}")
        (repo / ".claude" / "quality-gate.json").write_text("{not json")
        r = status(repo)
        check(r.returncode == 0 and "disabled" in r.stdout and "JSON" in r.stdout, f"S-8: a corrupted file -> disabled, no exception: {r.stdout}{r.stderr}")
    # 0 tests: a green full command that ran nothing is not green — a warning once per code state, never a block
    check(qg.zero_tests("Ran 0 tests in 0.000s\n\nOK") and qg.zero_tests("  0 passing (2ms)")
          and qg.zero_tests("# tests 0\n# pass 0") and qg.zero_tests("No tests found, exiting with code 0")
          and qg.zero_tests("?   \texample.com/a\t[no test files]\n?   \texample.com/b\t[no test files]"),
          "Z-0: the zero-test outputs of common runners are recognised")
    check(not qg.zero_tests("Ran 12 tests in 0.3s\n\nOK") and not qg.zero_tests("2 passed")
          and not qg.zero_tests("?   \texample.com/a\t[no test files]\nok  \texample.com/b\t0.01s")
          and not qg.zero_tests("Ran 0 tests\n...\n5 passed") and not qg.zero_tests(""),
          "Z-0a: an output with tests (or with nothing known) is not zero")
    with tempfile.TemporaryDirectory() as t:
        repo = setup(Path(t) / "z1", cfg)
        (repo / "mode.txt").write_text("zero")
        (repo / "src" / "app.py").write_text("x = 2\n")
        r = hook(repo)
        out = json.loads(r.stdout) if r.stdout.strip() else {}
        check(blocked(r) is None and "0 tests" in out.get("systemMessage", "") and "check.py" in out.get("systemMessage", ""),
              f"Z-1: a green command with 0 tests -> a warning naming the command, no block: {r.stdout}{r.stderr}")
        state = json.loads((repo / ".tf" / "logs" / "quality-gate.json").read_text())
        check(state.get("green") is None, f"Z-2: a run of 0 tests is not recorded as green: {state}")
        r = hook(repo)
        check(blocked(r) is None and "0 tests" not in r.stdout, f"Z-3: the warning once per code state: {r.stdout}")
        repo = setup(Path(t) / "z4", {**cfg, "related": f"{sys.executable} check.py {{files}}"})
        (repo / "mode.txt").write_text("zero")
        (repo / "src" / "app.py").write_text("x = 2\n")
        r = hook(repo)
        check(blocked(r) is None and "0 tests" not in r.stdout,
              f"Z-4: `related` with 0 tests is normal (a changed file without tests) -> no warning: {r.stdout}")

    # --self-test: the gate must go red on a probe test laid next to the project's tests (a gate never red proves nothing)
    def selftest(repo, **env):
        return subprocess.run([sys.executable, str(GATE), "--self-test"], capture_output=True, text=True, timeout=120,
                              env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo), **env})

    def with_tests(tmp: Path, config: dict) -> Path:
        repo = setup(tmp, config)
        (repo / "tests").mkdir()
        (repo / "tests" / "test_app.py").write_text(
            "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(1, 1)\n")
        git(repo, "add", "tests")
        git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "tests")
        return repo

    def untracked(repo) -> str:   # anything the probe left behind (the probe, its bytecode) — not the project's own cache
        out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all", "--", "tests", "src"], cwd=repo,
                             capture_output=True, text=True).stdout
        return "\n".join(line for line in out.splitlines() if "gate_probe" in line or "gate-probe" in line)

    unittest_cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]
    check(qg.probe_plan(["tests/test_a.py", "tests/test_b.py", "web/a.test.ts"])[0] == "tests/test_tf_gate_probe.py",
          "P-1: the most common form wins, the probe follows its naming (test_*.py)")
    check(qg.probe_plan(["src/cart.spec.tsx"])[0] == "src/tf-gate-probe.spec.tsx"
          and "export {}" in qg.probe_plan(["src/cart.spec.tsx"])[1] and "TF_GATE_PROBE" in qg.probe_plan(["src/cart.spec.tsx"])[1],
          "P-2: a TS spec -> a probe with the same suffix, a module (isolatedModules), with the marker")
    check(qg.probe_plan(["README.md", "src/app.py"]) is None, "P-3: no test file in a known form -> no probe")
    with tempfile.TemporaryDirectory() as t:
        repo = with_tests(Path(t) / "t1", {"command": unittest_cmd, "timeout": 60})
        r = selftest(repo)
        res = json.loads((repo / ".tf" / "logs" / "quality-gate-selftest.json").read_text())
        check(r.returncode == 0 and res.get("result") == "ok" and res.get("at"),
              f"T-1: a command that sees the tests goes red on the probe -> ok, recorded: {r.returncode} {res} {r.stdout}{r.stderr}")
        check(untracked(repo) == "" and not (repo / "tests" / "test_tf_gate_probe.py").exists(),
              f"T-2: the probe is always removed: {untracked(repo)!r}")
        check((repo / ".tf" / "logs" / "quality-gate.json").exists() is False,
              "T-3: the self-test does not touch the gate state (no green fingerprint)")
        r = status(repo)
        check(r.returncode == 0 and "self-test" in r.stdout.lower() and res["at"][:10] in r.stdout,
              f"T-4: --status shows the last successful self-test with its date: {r.stdout}")
        (repo / ".claude" / "quality-gate.json").write_text(json.dumps({"command": f"{sys.executable} check.py"}))
        r = status(repo)
        check("never" in r.stdout.lower(), f"T-5: a self-test of another command counts as never run: {r.stdout}")
        r = selftest(repo)
        res = json.loads((repo / ".tf" / "logs" / "quality-gate-selftest.json").read_text())
        check(r.returncode == 1 and res.get("result") == "failed" and "probe" in res.get("reason", ""),
              f"T-6: a command that does not see the tests stays green -> failed with the reason: {r.returncode} {res}")
        r = status(repo, "--quiet-ok")
        check("self-test" in r.stdout.lower() and "⚠" in r.stdout,
              f"T-7: a failed self-test is shown even with --quiet-ok (session start): {r.stdout!r}")
        check(untracked(repo) == "", f"T-8: the probe removed after a failed self-test too: {untracked(repo)!r}")
        (repo / "mode.txt").write_text("zero")
        r = selftest(repo)
        res = json.loads((repo / ".tf" / "logs" / "quality-gate-selftest.json").read_text())
        check(r.returncode == 1 and "0 tests" in res.get("reason", ""), f"T-9: 0 tests -> failed, the reason says so: {res}")
        (repo / "mode.txt").write_text("fail")
        r = selftest(repo)
        res = json.loads((repo / ".tf" / "logs" / "quality-gate-selftest.json").read_text())
        check(r.returncode == 2 and res.get("result") == "inconclusive",
              f"T-10: red without the probe in the output (red for another reason) -> inconclusive: {r.returncode} {res}")
        repo = with_tests(Path(t) / "t11", {"command": unittest_cmd, "timeout": 60,
                                             "related": [sys.executable, "check.py", "{files}"]})
        r = selftest(repo)
        res = json.loads((repo / ".tf" / "logs" / "quality-gate-selftest.json").read_text())
        check(r.returncode == 1 and "related" in res.get("reason", ""),
              f"T-11: `related` that does not see a new test file -> failed, naming related: {r.returncode} {res}")
        repo = setup(Path(t) / "t12", {"command": unittest_cmd, "timeout": 60})
        r = selftest(repo)
        check(r.returncode == 2 and untracked(repo) == "", f"T-12: no test file in a known form -> inconclusive, nothing written: {r.returncode} {r.stdout}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} quality gate tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

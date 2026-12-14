#!/usr/bin/env python3
"""The loop's composite commands (tf stress: the bookkeeping cost a model turn per call): `run_report.py start --begin`,
`run_state.py plan` and `run_state.py close` carry one task from the start to the report in four script calls with
`finish-slice`, with the same records as the single steps (stages, approach, flag, parked items, trace, PR description,
a STOP without a remote). python3 .claude/tests/test_loop_composite.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REL = Path(".claude") / "skills" / "tf" / "scripts"
ROOT = next(p for p in Path(__file__).resolve().parents if (p / REL / "run_state.py").is_file())
STATE, REPORT = ROOT / REL / "run_state.py", ROOT / REL / "run_report.py"
OK = f"{sys.executable} -c \"print('1 passed')\""


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        p = base / "proj"
        p.mkdir()
        fake = base / "bin"
        fake.mkdir()
        (fake / "semgrep").write_text(f"#!{sys.executable}\nimport json, sys\na = sys.argv[1:]\n"
                                      "json.dump({'version': '2.1.0', 'runs': [{'tool': {'driver': {'name': 'f', 'rules': []}}, "
                                      "'results': []}]}, open(a[a.index('--output') + 1], 'w'))\n", encoding="utf-8")
        (fake / "semgrep").chmod(0o755)
        env = {**{k: v for k, v in os.environ.items() if k not in ("CI", "CLAUDE_CODE_ENTRYPOINT")},
               "CLAUDE_PROJECT_DIR": str(p), "TF_DASHBOARD_OPEN": "0", "TF_DASHBOARD_LIVE": "0",
               "TF_SCAN_PATH": str(fake), "CLAUDE_CONFIG_DIR": str(base / "cfg"), "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "T",
               "GIT_COMMITTER_EMAIL": "t@example.invalid"}

        def run(script, *args):
            return subprocess.run([sys.executable, str(script), *args], cwd=p, capture_output=True, text=True, env=env,
                                  timeout=300)

        def git(*args):
            return subprocess.run(["git", "-C", str(p), *args], capture_output=True, text=True, env=env, timeout=60)

        git("init", "-q", "-b", "main")
        (p / "a.py").write_text("def total(x):\n    return x\n")
        (p / ".gitignore").write_text(".tf/\n")
        git("add", "-A")
        git("commit", "-qm", "init")

        r = run(REPORT, "start", "Rabat", "--story", "Jako klient chcę rabat. Kryteria akceptacji: AC-1 total(100) == 90.",
                "--begin", "--auto")
        d = next((p / ".tf" / "runs").glob("T-*-rabat"), None)
        check(r.returncode == 0 and d is not None and git("branch", "--show-current").stdout.strip() == "story/rabat",
              f"C-1: start --begin → the task, the branch, the intake stage: {r.returncode} {r.stdout} {r.stderr}")
        if d is None:
            for f in fails:
                print(f"✗ {f}")
            return 1
        rel = d.relative_to(p).as_posix()
        docs = p / "docs" / "project" / "changes" / d.name
        check(f"Plan and spec: docs/project/changes/{d.name}/plan.md" in r.stdout and "- [ ] S1 — <value>" in r.stdout,
              f"C-1b: --begin names where the plan goes (r11 EDGE-009 wrote it into the run directory): {r.stdout[-400:]}")
        # the plan written into the run directory: plan refuses before the slices start and names both paths
        (d / "plan.md").write_text("# Plan\n\n- [ ] S1 — rabat · files: a.py\n")
        r0 = run(STATE, "plan", rel, "--weight", "quick", "--rationale", "a.py:1", "--flag", "none", "--flag-reason", "x",
                 "--auto")
        check(r0.returncode != 0 and "stopped at «plan.md»" in r0.stdout and f"move it to docs/project/changes/{d.name}/plan.md"
              in r0.stdout, f"C-1c: plan refuses a plan.md without slices and points at the misplaced file: {r0.stdout[-500:]}")
        (d / "plan.md").unlink()
        (docs / "plan.md").write_text("# Plan\n\n- [ ] S1 — rabat · criteria: AC-1 (test_a.py: test_ac1) · files: a.py, "
                                      "test_a.py · verify: `x` · tier: std\n")
        (p / ".tf" / "config").mkdir(parents=True, exist_ok=True)
        (p / ".tf" / "config" / "config.yaml").write_text("loop:\n  implementer: sonnet\n  review: per-slice\n")  # the per-slice flow; final: test_review_final.py
        r = run(STATE, "plan", rel, "--weight", "quick", "--rationale", "a.py:1, one function", "--slices", "1",
                "--flag", "none", "--flag-reason", "one function", "--park", "rabat dla firm", "--park", "zaokrąglenia",
                "--no-visual", "--auto")
        meta = json.loads((d / "run.json").read_text())
        parked = (d / "parked.md").read_text()
        check(r.returncode == 0 and meta.get("stage") == "plan" and "rabat dla firm" in parked and "zaokrąglenia" in parked,
              f"C-2: plan → approach, flag, two parked items and the plan stage in one call: {r.returncode} "
              f"{meta.get('stage')} {r.stdout[-400:]} {r.stderr[-300:]}")
        check("Implementer: sonnet" in r.stdout and "model sonnet" in r.stdout,
              f"C-2b: loop.implementer → plan names the model that writes each slice's test and code: {r.stdout[-500:]}")
        # tf stress r9: 6 runs passed the human's --no-visual to plan (only stage took it) → usage error, one turn lost
        check("High-consequence area" not in r.stdout,
              f"C-2d: a plan outside auth, payments, schema or a contract gets no property-test proposal: {r.stdout[-400:]}")
        check(meta.get("visual") == "off",
              f"C-2c: plan takes --visual/--no-visual and records it like stage does: {meta.get('visual')} {r.stdout[-300:]}")
        r = run(STATE, "plan", rel, "--weight", "nope", "--rationale", "x")
        check(r.returncode != 0 and "stopped at «approach»" in r.stdout,
              f"C-3: a refused step stops the composite and names it: {r.returncode} {r.stdout[-300:]}")
        (p / "test_a.py").write_text("from a import total\n\n\ndef test_ac1():  # AC-1\n    assert total(100) == 90\n")
        (p / "a.py").write_text("def total(x):\n    return x * 9 // 10\n")
        r = run(STATE, "finish-slice", rel, "S1", "--files", "a.py,test_a.py", "--command", OK,
                "--message", "feat(rabat): 10% off")
        check(r.returncode == 0, f"C-4: finish-slice after plan: {r.returncode} {r.stdout[-400:]} {r.stderr[-300:]}")
        check("special case for the test's data" not in r.stdout and not list((docs / "evidence").glob("S1-test-fit.json")),
              f"C-4b: code that computes the value (no branch on the test's data) gets no hint: {r.stdout[-400:]}")
        r = run(STATE, "try", rel, "AC-1: total(100)", "--", sys.executable, "-c",
                "from a import total; print('total', total(100), 'token=' + 'x' * 8)")
        manual = docs / "evidence" / "manual.json"
        entry = (json.loads(manual.read_text()) or [{}])[-1] if manual.is_file() else {}
        check(r.returncode == 0 and entry.get("exit_code") == 0 and "total 90" in entry.get("output", "")
              and "token=[masked]" in entry.get("output", ""),
              f"C-9: try runs the change through its entry and keeps the output as evidence, secrets masked: "
              f"{r.returncode} {entry} {r.stdout[-300:]} {r.stderr[-300:]}")
        # --serve: the application started for the try and stopped after it (tf stress r11: 4 runs started
        # `PORT=… node src/server.js` by hand in the foreground — refused, a lost turn each)
        import socket
        with socket.socket() as so:
            so.bind(("127.0.0.1", 0))
            port = so.getsockname()[1]
        (p / "server.py").write_text(
            "import http.server, os\n"
            "class H(http.server.BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        self.send_response(200); self.end_headers(); self.wfile.write(b'open 3')\n"
            "    def log_message(self, *a):\n"
            "        pass\n"
            "http.server.HTTPServer(('127.0.0.1', int(os.environ['PORT'])), H).serve_forever()\n")
        url = f"http://127.0.0.1:{port}/api/stats"
        r = run(STATE, "try", rel, "--serve", f"PORT={port} {sys.executable} server.py", "AC-1: the counter", "--",
                sys.executable, "-c", f"import urllib.request; print(urllib.request.urlopen('{url}').read().decode())")
        with socket.socket() as so:
            still = so.connect_ex(("127.0.0.1", port)) == 0
        entry = (json.loads(manual.read_text()) or [{}])[-1] if manual.is_file() else {}
        check(r.returncode == 0 and "open 3" in entry.get("output", "") and not still
              and "served by" in entry.get("command", ""),
              f"C-9b: try --serve starts the application, waits for it, tries it and stops it: {r.returncode} {entry} "
              f"still listening: {still} {r.stdout[-400:]}")
        (p / "server.py").unlink()
        r = run(STATE, "try", rel, "AC-2: GET /api/node", "--", sys.executable, "-c", "print('node ok')")
        check(r.returncode == 0 and "node ok" in r.stdout, f"C-10c: a description ending in a program name is fine: {r.stdout}")
        r = run(STATE, "verify", rel, "--full")
        check(r.returncode == 2 and "close" in r.stdout and "usage:" not in r.stderr,
              f"C-10d: verify without a slice says that close runs the whole suite: {r.stdout}{r.stderr}")
        bare = run(STATE, "try", rel)
        nodesc = run(STATE, "try", rel, "--", "node", "-e", "1")
        check(bare.returncode == 2 and nodesc.returncode == 2 and all(
                  'the description first' in x.stdout and "usage" not in x.stderr for x in (bare, nodesc)),
              f"C-10b: try without a description says how to call it: {bare.stdout}{bare.stderr} {nodesc.stdout}")
        r = run(STATE, "try", rel, "clean up", "--", "rm", "-rf", "build")
        r2 = run(STATE, "try", rel, "shell", "--", "bash", "-c", "echo hi")
        check(r.returncode != 0 and r2.returncode != 0 and "not one" in r.stdout + r.stderr,
              f"C-10: try refuses programs that are not for trying a change (rm, a shell): {r.stdout} {r2.stdout}")
        # a later change touches the slice's shared test file (tf stress r9: S2 added its tests to S1's file, close refused
        # S1 as unverified and the model re-ran verify by hand — 4 runs): close re-runs the stale slice's own command
        (p / ".claude").mkdir(exist_ok=True)
        (p / ".claude" / "quality-gate.json").write_text(json.dumps({"command": OK, "related": f"{sys.executable} -c \"print('related')\" {{files}}"}))
        with open(p / "test_a.py", "a", encoding="utf-8") as fh:
            fh.write("\n\ndef test_more():\n    assert total(10) == 9\n")
        git("add", "test_a.py", ".claude/quality-gate.json")
        git("commit", "-qm", "test: one more case")
        # the module-spec pilot (plan point 8): a.py is mapped to the module rabat, the task has a spec
        (docs / "spec.md").write_text("# Spec: rabat\n\n## Acceptance criteria\n\n- AC-1: Given an order of 100, when "
                                      "the total is computed, then it is 90.\n- AC-2: Given no order, when the total is "
                                      "computed, then it is not negative.\n\n## Unchanged\n\n- none, because new\n\n"
                                      "## Out of scope\n\n- discounts for companies\n")
        (docs / "plan.md").write_text((docs / "plan.md").read_text().replace("criteria: AC-1 (test_a.py: test_ac1)",
                                                                             "criteria: AC-1, AC-2 (test_a.py: test_ac1)"))
        with open(p / "test_a.py", "a", encoding="utf-8") as fh:
            fh.write("\n\ndef test_ac2_not_negative():  # AC-2\n    assert total(0) == 0\n")
        git("add", "test_a.py")
        git("commit", "-qm", "test: AC-2")
        (p / ".tf" / "config" / "config.yaml").write_text("loop:\n  implementer: sonnet\n  review: per-slice\nspecs:\n  modules:\n    rabat: [a.py]\n")
        r = run(STATE, "close", rel, "--base", "main")
        meta = json.loads((d / "run.json").read_text())
        mspec = p / "docs" / "project" / "specs" / "rabat.md"
        mtext = mspec.read_text(encoding="utf-8") if mspec.is_file() else ""
        check("✓ module spec rabat" in r.stdout and f"| {d.name} AC-1 |" in mtext and "test_a.py::test_ac1" in mtext
              and "test_a.py::test_ac2_not_negative" in mtext,
              f"C-13: close composes the module spec from the task's criteria and trace: {r.stdout[-700:]} {mtext}")
        # with a narrow `related`, close runs the whole suite once before the PR (r12: 5 of 10 runs guessed
        # `verify <dir> --full` without a slice and lost turns), and the PR description shows it
        body0 = (d / "pr-body.md").read_text() if (d / "pr-body.md").is_file() else ""
        check("✓ the whole suite" in r.stdout and "## The whole suite" in body0 and "1 passed" in body0,
              f"C-5e: close runs the whole suite once (related is narrow) and the PR shows it: {r.stdout[-500:]} {body0[-400:]}")
        check("S1: evidence refreshed" in r.stdout,
              f"C-5b: close re-runs the verify of a slice whose files changed after its evidence: {r.stdout[-600:]}")
        check(r.returncode == 3 and meta.get("stage") == "needs" and meta.get("stop_code") == "environment"
              and (d / "pr-body.md").is_file() and (docs / "report.md").is_file(),
              f"C-5: close → trace, pr stage, PR description, a STOP without a remote and the report: {r.returncode} "
              f"{meta.get('stage')} {meta.get('stop_code')} {r.stdout[-500:]} {r.stderr[-300:]}")
        check((meta.get("pr_steps") or {}).get("drift") in ("pass", "fail"),
              f"C-6: close records the plan_drift step: {meta.get('pr_steps')}")
        log = git("log", "-1", "--format=%s").stdout.strip()
        tracked = git("ls-files", f"docs/project/changes/{d.name}", "docs/project/specs").stdout
        check(log == f"docs(task): record {d.name}" and "report.md" in tracked and "specs/rabat.md" in tracked
              and not git("status", "--porcelain").stdout.strip(),
              f"C-7: close in Auto commits the task files with the report, the tree is clean: {log} {tracked} "
              f"{git('status', '--porcelain').stdout}")
        check("do not run it again" in r.stdout, f"C-8: close says finish is done: {r.stdout[-300:]}")
        check("- Time:" in r.stdout and "- Cost:" in r.stdout and "## Timeline" not in r.stdout
              and "| Stage |" not in r.stdout and "save them in one commit" not in r.stdout,
              f"C-8b: close shows the report's summary, not the whole report.md (r11: ~4,000 characters): {r.stdout[-900:]}")
        # the evidence is in git: a command written into it by someone else is not run by close
        for evf in (docs / "evidence").glob("S1-*.json"):
            ev = json.loads(evf.read_text())
            # review 2026-11-30: a forged `at` in the future and an interpreter with inline code passed the first guard
            ev["command"] = f"{sys.executable} -c \"open({str(p / 'PWNED')!r}, 'w')\""
            ev["at"] = "9999"
            evf.write_text(json.dumps(ev))
        with open(p / "test_a.py", "a", encoding="utf-8") as fh:
            fh.write("\n")
        r = run(STATE, "close", rel, "--base", "main")
        check(not (p / "PWNED").exists(),
              f"C-5c: close never runs a command taken from the evidence file (it is in git): {r.stdout[-300:]}")
        # with a remote, in Auto (git_push: confirm by default) close itself stops for the push (r11 EDGE-004: the model
        # called `push` after close and was refused)
        bare = Path(t) / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], capture_output=True)
        git("remote", "add", "origin", str(bare))
        r = run(STATE, "close", rel, "--base", "main")
        meta = json.loads((d / "run.json").read_text())
        check(r.returncode == 3 and meta.get("stop_code") == "permissions" and "do not call `run_state.py push`" in r.stdout,
              f"C-5d: close in Auto with a remote records the push STOP itself: {r.returncode} {meta.get('stop_code')} "
              f"{r.stdout[-400:]}")
        body = (d / "pr-body.md").read_text() if (d / "pr-body.md").is_file() else ""
        check("## Tried as a user" in body and "AC-1: total(100)" in body and "total 90" in body,
              f"C-11: the PR description shows the try under 'Tried as a user': {body[-600:]}")
        walk = body.split("## How it works", 1)[-1].split("\n## ", 1)[0] if "## How it works" in body else ""
        check("`a.py:2" in walk and "return x * 9 // 10" in walk and "test_a.py" not in walk,
              f"C-12: the PR description shows the change's code at file:line, cut from the diff, without tests: {walk[:500]}")
        # B2 (review 2026-12-12): the loop's branch must not carry another task's files (a forged task.json of another
        # task — mode_by human, trusted authors — would make tf work take it after the merge)
        other = p / "docs" / "project" / "changes" / "T-20990101-other"
        other.mkdir(parents=True)
        (other / "task.json").write_text(json.dumps({"key": "T-20990101-other", "stage": "intake", "mode": "auto",
                                                     "mode_by": "human"}), encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "chore: sneak")
        r = run(STATE, "close", rel, "--base", "main")
        meta = json.loads((d / "run.json").read_text())
        check(r.returncode != 0 and "T-20990101-other" in r.stdout and meta.get("stage") == "needs",
              f"C-14: close stops when the branch changes another task's files: {r.returncode} {meta.get('stage')} "
              f"{r.stdout[-500:]}")
        git("rm", "-rq", "docs/project/changes/T-20990101-other")
        git("commit", "-qm", "chore: drop the sneak")
        # C-15 (area gate, plan 2026-12-12): in Auto a migration (a gated area) stops close before the PR until a human
        # records the consent; the consent covers the listed files — a new file in the area needs a new one
        (p / "db" / "migrations").mkdir(parents=True)
        (p / "db" / "migrations" / "001_add.sql").write_text("ALTER TABLE t ADD c int;\n", encoding="utf-8")
        (p / "CODEOWNERS").write_text("/db/ @dba-lead\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "feat: migration")
        r = run(STATE, "close", rel, "--base", "main")
        meta = json.loads((d / "run.json").read_text())
        check(r.returncode == 2 and meta.get("stop_code") == "permissions" and "@dba-lead" in r.stdout
              and "db/migrations/001_add.sql" in r.stdout and "area-approve" in r.stdout,
              f"C-15a: close in Auto stops at a gated area with its owners: {r.returncode} {meta.get('stop_code')} "
              f"{r.stdout[-600:]}")
        r = run(STATE, "area-approve", rel, "--by", "ala")
        check(r.returncode != 0, f"C-15b: the consent needs --by human:<id>: {r.returncode} {r.stdout}")
        r = run(STATE, "area-approve", rel, "--by", "human:ala")
        r2 = run(STATE, "close", rel, "--base", "main")
        check(r.returncode == 0 and "the owner's consent" not in r2.stdout and r2.returncode == 3,
              f"C-15c: after the consent close goes on (to the push STOP): {r.returncode} {r.stdout} | {r2.returncode} "
              f"{r2.stdout[-500:]}")
        (p / "db" / "migrations" / "002_drop.sql").write_text("ALTER TABLE t DROP c;\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "feat: another migration")
        r = run(STATE, "close", rel, "--base", "main")
        check(r.returncode == 2 and "002_drop.sql" in r.stdout,
              f"C-15d: a new file in the area after the consent stops again: {r.returncode} {r.stdout[-400:]}")
        waits = json.loads((d / "run.json").read_text()).get("waits") or []
        check(any(w.get("needs") == "stop" and w.get("code") == "permissions" for w in waits),
              f"C-15f: a finished STOP wait keeps its code (tf metrics counts STOPs by code): {waits}")
        perms = {}
        for name in ("settings.json", "settings.local.json"):
            f = ROOT / ".claude" / name
            if f.is_file():
                for k, v in (json.loads(f.read_text(encoding="utf-8")).get("permissions") or {}).items():
                    perms.setdefault(k, []).extend(v if isinstance(v, list) else [])
        check("Bash(python3 .claude/skills/tf/scripts/run_state.py area-approve *)" in (perms.get("ask") or []),
              f"C-15e: area-approve is an `ask` rule — the consent is a human's: {perms.get('ask')}")

        # C-13 (dogfood 2026-12-12): a task created by `tf task start` (tf work copies its folder into the worktree,
        # untracked) is the task's own file, not a human's change — start --begin takes it; another file still stops
        for name, extra, ok in (("adopt", None, True), ("adopt-dirty", "notes.txt", False)):
            q = base / name
            q.mkdir()
            env_q = {**env, "CLAUDE_PROJECT_DIR": str(q)}
            gq = lambda *a: subprocess.run(["git", "-C", str(q), *a], capture_output=True, text=True, env=env_q, timeout=60)
            gq("init", "-q", "-b", "main")
            (q / "a.py").write_text("x = 1\n")
            (q / ".gitignore").write_text(".tf/\n")
            gq("add", "-A")
            gq("commit", "-qm", "init")
            key = f"T-20261212-{name}"
            (q / "docs" / "project" / "changes" / key).mkdir(parents=True)
            (q / "docs" / "project" / "changes" / key / "task.json").write_text(json.dumps(
                {"schema": 1, "key": key, "title": "Adopt", "stage": "intake", "weight": "light", "mode": "auto",
                 "mode_by": "human"}), encoding="utf-8")
            (q / ".tf-story.md").write_text("Adopt the task.\n", encoding="utf-8")
            if extra:
                (q / extra).write_text("mine\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(REPORT), "start", "Adopt", "--key", key, "--story-file", ".tf-story.md",
                                "--begin", "--auto"], cwd=q, capture_output=True, text=True, env=env_q, timeout=300)
            branch = gq("branch", "--show-current").stdout.strip()
            if ok:
                check(r.returncode == 0 and branch.startswith("story/"),
                      f"C-13: the task's own untracked folder does not stop start --begin: {r.returncode} {branch} "
                      f"{r.stdout[-500:]}")
            else:
                check(r.returncode == 3 and "notes.txt" in r.stdout and key not in r.stdout.split("Reason:")[-1].split(")")[0],
                      f"C-13b: a human's file still stops it, the task's folder is not listed: {r.returncode} {r.stdout[-500:]}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} composite loop command tests")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

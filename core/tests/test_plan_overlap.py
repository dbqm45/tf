#!/usr/bin/env python3
"""Overlapping scopes of parallel tasks (plan 2026-12-12): when the /tf-task loop records its plan, `run_state.py plan`
compares the plan's files with the plans of the tasks in progress in the other worktrees of the repository
(`tf work --drain --parallel`). In Auto a shared file stops the run (STOP `overlap`) until a human decides the order or
records `run_state.py overlap-approve`; without Auto it is a warning before the plan consent. No model, no network.
python3 .claude/tests/test_plan_overlap.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REL = Path(".claude") / "skills" / "tf" / "scripts" / "run_state.py"
ROOT = next(p for p in Path(__file__).resolve().parents if (p / REL).is_file())
SCRIPT = ROOT / REL
REPORT = SCRIPT.with_name("run_report.py")
CHANGES = Path("docs") / "project" / "changes"
SPEC = ("# Spec\n\n## Acceptance criteria\n\n- AC-1: Given a list, when the admin sorts it, then it is ordered by name.\n"
        "\n## Unchanged\n\n- Paging.\n\n## Out of scope\n\n- Sorting by date.\n")
PLAN = "- [ ] S1 — sort by name · criteria: AC-1 · files: {files} · verify: `true` · tier: std\n"


def run(script, args, cwd, cfg):
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(cfg), "TF_DASHBOARD_OPEN": "0", "TF_DASHBOARD": "0"}
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True, env=env,
                          timeout=120, encoding="utf-8", errors="replace")


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                           *args], capture_output=True, text=True, timeout=60)


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        base, cfg = Path(t), Path(t) / "cfg"
        main_repo = base / "proj"
        main_repo.mkdir()
        git(main_repo, "init", "-q", "-b", "main")
        (main_repo / "src").mkdir()
        (main_repo / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
        git(main_repo, "add", "-A")
        git(main_repo, "commit", "-qm", "init")
        (main_repo / ".git" / "info" / "exclude").write_text(".tf/\n", encoding="utf-8")
        wts = main_repo / ".tf" / "worktrees"
        for name in ("OTHER-1", "DONE-1", "ME-1"):
            git(main_repo, "worktree", "add", "-q", "-b", f"story/{name.lower()}", str(wts / name))
        # the other task in progress plans src/a.py; a finished one plans it too (does not count)
        for name, stage in (("OTHER-1", "slices"), ("DONE-1", "done")):
            w = wts / name
            (w / ".tf" / "runs" / name).mkdir(parents=True)
            (w / ".tf" / "runs" / name / "run.json").write_text(json.dumps(
                {"key": name, "stage": stage, "task_dir": f"{CHANGES.as_posix()}/{name}"}), encoding="utf-8")
            (w / CHANGES / name).mkdir(parents=True)
            (w / CHANGES / name / "plan.md").write_text(PLAN.format(files="src/a.py, src/other.py"), encoding="utf-8")
        me = wts / "ME-1"
        r = run(REPORT, ["start", "Sort the list", "--story", "As an admin I want to sort the list by name."], me, cfg)
        d = next((me / ".tf" / "runs").glob("T-*-sort-the-list"), None)
        check(r.returncode == 0 and d is not None, f"PO-0: start in the worktree: {r.stdout}{r.stderr}")
        if d is None:
            print("\n".join(f"✗ {f}" for f in fails))
            return 1
        doc = me / CHANGES / d.name
        (doc / "spec.md").write_text(SPEC, encoding="utf-8")
        rd = d.relative_to(me).as_posix()
        plan_args = ["plan", rd, "--weight", "normal", "--rationale", "one module", "--flag", "none", "--flag-reason", "small"]

        # PO-1: no shared file → no warning, no stop
        (doc / "plan.md").write_text(PLAN.format(files="src/b.py"), encoding="utf-8")
        r = run(SCRIPT, [*plan_args, "--auto"], me, cfg)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 0 and "OTHER-1" not in r.stdout and meta.get("stop_code") != "overlap",
              f"PO-1: separate files → the plan goes on: {r.returncode} {r.stdout[-500:]}")

        # PO-2: a shared file in Auto → STOP overlap with the file and the other task (the finished one is not named)
        (doc / "plan.md").write_text(PLAN.format(files="src/a.py"), encoding="utf-8")
        r = run(SCRIPT, [*plan_args, "--auto"], me, cfg)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 2 and meta.get("stop_code") == "overlap" and "src/a.py" in r.stdout
              and "OTHER-1" in r.stdout and "DONE-1" not in r.stdout and "overlap-approve" in r.stdout,
              f"PO-2: a shared file in Auto stops the run: {r.returncode} {meta.get('stop_code')} {r.stdout[-700:]}")

        # PO-3: a directory in one plan covers a file in the other
        (doc / "plan.md").write_text(PLAN.format(files="src/"), encoding="utf-8")
        r = run(SCRIPT, [*plan_args, "--auto"], me, cfg)
        check(r.returncode == 2 and "OTHER-1" in r.stdout, f"PO-3: a directory overlaps the files under it: {r.stdout[-500:]}")

        # PO-4: the human's consent (human:<id> only) lets the run go on; a new shared file needs a new one
        (doc / "plan.md").write_text(PLAN.format(files="src/a.py"), encoding="utf-8")
        r = run(SCRIPT, ["overlap-approve", rd, "--by", "ala"], me, cfg)
        check(r.returncode != 0, f"PO-4a: the consent needs --by human:<id>: {r.stdout}")
        r = run(SCRIPT, ["overlap-approve", rd, "--by", "human:ala"], me, cfg)
        r2 = run(SCRIPT, [*plan_args, "--auto"], me, cfg)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 0 and r2.returncode == 0 and meta.get("stop_code") != "overlap"
              and any(a.get("by") == "human:ala" for a in meta.get("overlap_approvals") or []),
              f"PO-4b: after the consent the plan goes on: {r.stdout} | {r2.returncode} {r2.stdout[-500:]}")
        (doc / "plan.md").write_text(PLAN.format(files="src/a.py, src/other.py"), encoding="utf-8")
        r = run(SCRIPT, [*plan_args, "--auto"], me, cfg)
        check(r.returncode == 2 and "src/other.py" in r.stdout, f"PO-4c: a new shared file stops again: {r.stdout[-500:]}")

        # PO-5: without Auto a shared file is a warning before the plan consent, not a stop
        r = run(SCRIPT, plan_args, me, cfg)
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        check(r.returncode == 0 and "OTHER-1" in r.stdout and meta.get("needs") == "plan",
              f"PO-5: without Auto — a warning, then the plan consent: {r.returncode} {meta.get('needs')} {r.stdout[-600:]}")

        # PO-6: the consent is an `ask` rule; the message for the human exists
        perms = {}
        for name in ("settings.json", "settings.local.json"):
            f = ROOT / ".claude" / name
            if f.is_file():
                for k, v in (json.loads(f.read_text(encoding="utf-8")).get("permissions") or {}).items():
                    perms.setdefault(k, []).extend(v if isinstance(v, list) else [])
        r = run(SCRIPT, ["message", "overlap"], me, cfg)
        check("Bash(python3 .claude/skills/tf/scripts/run_state.py overlap-approve *)" in (perms.get("ask") or [])
              and r.returncode == 0, f"PO-6: overlap-approve is an `ask` rule; `message overlap` works: {r.stdout}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} plan overlap tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

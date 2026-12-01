#!/usr/bin/env python3
"""Bringing the task branch up to date with the default branch (`run_state.py update-branch`): one merge, never a rebase
or a force; a conflict is aborted and handed to the human; afterwards the three-dot diffs of the loop (plan_drift,
trace, the panel) count only the task's own work.
python3 .claude/tests/test_update_branch.py"""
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
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **GIT_ENV})


def commit(cwd: Path, name: str, text: str, msg: str) -> None:
    (cwd / name).write_text(text, encoding="utf-8")
    git(cwd, "add", name)
    git(cwd, "commit", "-qm", msg)


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        origin, proj, other = t / "origin.git", t / "proj", t / "other"
        git(t, "init", "-q", "--bare", "-b", "main", str(origin))
        git(t, "clone", "-q", str(origin), str(proj))
        git(proj, "checkout", "-q", "-b", "main")
        commit(proj, "app.py", "a = 1\n", "init")
        git(proj, "push", "-q", "origin", "main")
        env = {**os.environ, **GIT_ENV, "TF_DASHBOARD": "0", "TF_DASHBOARD_OPEN": "0", "CLAUDE_CONFIG_DIR": str(t / "cfg")}

        def run(script, *args):
            return subprocess.run([sys.executable, str(script), *args], cwd=proj, capture_output=True, text=True, env=env,
                                  timeout=120, encoding="utf-8", errors="replace")

        r = run(REPORT, "start", "Add b", "--story", "As a user I want b.")
        d = next((proj / ".tf" / "runs").glob("T-*-add-b"), None)
        check(r.returncode == 0 and d is not None, f"UB-0: start: {r.stdout} {r.stderr}")
        if d is None:
            print("\n".join(f"✗ {f}" for f in fails))
            return 1
        rd = d.relative_to(proj).as_posix()
        git(proj, "checkout", "-q", "-b", "story/add-b")
        commit(proj, "b.py", "b = 1\n", "feat: b")

        # someone else moves main on the remote
        git(t, "clone", "-q", str(origin), str(other))
        commit(other, "c.py", "c = 1\n", "feat: c")
        git(other, "push", "-q", "origin", "main")

        # UB-1: a dirty tree is refused, nothing merged
        (proj / "b.py").write_text("b = 2\n", encoding="utf-8")
        r = run(SCRIPT, "update-branch", rd)
        check(r.returncode == 2 and "uncommitted" in r.stdout, f"UB-1: a dirty tree is refused: {r.stdout}")
        git(proj, "checkout", "-q", "--", "b.py")

        git(proj, "fetch", "-q", "origin")
        sys.path.insert(0, str(SCRIPT.parent))
        import run_state  # noqa: E402
        moved = run_state.base_moved(proj, "origin/main")
        check(moved and "moved by 1 commit(s)" in moved, f"UB-6: close can tell the default branch moved: {moved}")

        # UB-2: fetch + merge; the local main is fast-forwarded, the diff counts only the task's work
        r = run(SCRIPT, "update-branch", rd)
        check(r.returncode == 0 and "1 commit(s)" in r.stdout, f"UB-2a: {r.stdout} {r.stderr}")
        check((proj / "c.py").is_file(), "UB-2b: the default branch's change is on the task branch")
        check(git(proj, "rev-parse", "main").stdout == git(proj, "rev-parse", "origin/main").stdout,
              "UB-2c: the local main follows origin/main")
        names = git(proj, "diff", "--name-only", "main...HEAD").stdout.split()
        check(names == ["b.py"], f"UB-2d: the three-dot diff holds only the task's work: {names}")
        log = git(proj, "log", "-1", "--format=%P").stdout.split()
        check(len(log) == 2, "UB-2e: a merge commit, not a rebase")
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        ups = meta.get("base_updates") or []
        check(len(ups) == 1 and ups[0].get("branch") == "main" and ups[0].get("commits") == 1,
              f"UB-2f: the update is recorded in run.json: {ups}")
        r = run(SCRIPT, "update-branch", rd)
        check(r.returncode == 0 and "up to date" in r.stdout, f"UB-3: nothing new → nothing done: {r.stdout}")

        # UB-4: a conflict is aborted, the tree stays clean, the human decides
        commit(other, "b.py", "b = 'theirs'\n", "feat: b on main")
        git(other, "push", "-q", "origin", "main")
        commit(proj, "b.py", "b = 'ours'\n", "feat: b again")
        head = git(proj, "rev-parse", "HEAD").stdout
        r = run(SCRIPT, "update-branch", rd)
        check(r.returncode == 3 and "b.py" in r.stdout and "STOP" in r.stdout, f"UB-4a: a conflict → STOP: {r.stdout}")
        check(git(proj, "rev-parse", "HEAD").stdout == head and not git(proj, "status", "--porcelain", "--untracked-files=no").stdout.strip()
              and not (proj / ".git" / "MERGE_HEAD").exists(), "UB-4b: the merge is aborted, nothing changed")

        # UB-5: on the default branch itself → refused
        git(proj, "checkout", "-q", "main")
        r = run(SCRIPT, "update-branch", rd)
        check(r.returncode == 2 and "task branch" in r.stdout, f"UB-5: not on the default branch: {r.stdout}")

    if fails:
        print("\n".join(f"✗ {f}" for f in fails))
        return 1
    print("✓ update-branch tests: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

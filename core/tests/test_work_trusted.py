#!/usr/bin/env python3
"""Trusted issue authors for unattended work: `tf work` takes a tracker task whose Auto mode came from the work style (not
from a human) only when its author is in `work.trusted_authors` or it carries a label from `work.trusted_labels`; a human's
`tf task mode <KEY> auto` and local `T-…` tasks are not filtered. The author comes from `task_state.py origin`, written by
`run_report.py start --from-tracker`. A fake agent (`TF_WORK_AGENT`), no model calls.
python3 .claude/tests/test_work_trusted.py"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("wo", HERE / "test_work_once.py")
wo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wo)
CHANGES = Path("docs") / "project" / "changes"


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    def task_json(p: Path, key: str) -> dict:
        try:
            return json.loads((p / CHANGES / key / "task.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        p = wo.project(base, "q")
        cfg = p / ".tf" / "config" / "config.yaml"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("task:\n  default_mode: auto\n", encoding="utf-8")    # the autonomous style: Auto by default

        # TW-1: the mode source is recorded: the style's default → style, an explicit --mode → human
        wo.task(p, "", "start", "GH-1", "--title", "From a stranger")
        wo.task(p, "", "start", "GH-2", "--title", "Explicit", "--mode", "auto")
        check(task_json(p, "GH-1").get("mode") == "auto" and task_json(p, "GH-1").get("mode_by") == "style",
              f"TW-1a: Auto from the style → mode_by style: {task_json(p, 'GH-1')}")
        check(task_json(p, "GH-2").get("mode_by") == "human", f"TW-1b: --mode auto → mode_by human: {task_json(p, 'GH-2')}")

        # TW-2: origin records the tracker, the authors and the labels
        r = wo.task(p, "", "origin", "GH-1", "--tracker", "github", "--author", "mallory", "--label", "bug")
        o = task_json(p, "GH-1").get("origin") or {}
        check(r.returncode == 0 and o.get("tracker") == "github" and o.get("authors") == ["mallory"]
              and o.get("labels") == ["bug"] and o.get("at"), f"TW-2: origin in task.json: {r.stdout}{r.stderr} {o}")

        # TW-3: strict by default — no trusted lists, an author from outside → refusal with the author and the command
        r = wo.work(p, "--once", "--budget", "3", "--key", "GH-1", "--dry-run")
        out = r.stdout + r.stderr
        check(r.returncode == 2 and "mallory" in out and "tf task mode GH-1 auto" in out and "trusted" in out,
              f"TW-3: an issue by an untrusted author is not taken: {r.returncode} {out}")
        r = wo.work(p, "--once", "--budget", "3", "--dry-run")
        check("GH-1" not in r.stdout.split("refus")[0] and "GH-2" in r.stdout,
              f"TW-3b: the queue skips it and takes the human's Auto task: {r.stdout}{r.stderr}")

        # TW-4: an author from work.trusted_authors (case-insensitive) → taken
        cfg.write_text("task:\n  default_mode: auto\nwork:\n  trusted_authors: [Mallory]\n", encoding="utf-8")
        r = wo.work(p, "--once", "--budget", "3", "--key", "GH-1", "--dry-run")
        check(r.returncode == 0 and "GH-1" in r.stdout, f"TW-4: a trusted author → taken: {r.returncode} {r.stdout}{r.stderr}")

        # TW-5: a label from work.trusted_labels → taken
        cfg.write_text("task:\n  default_mode: auto\nwork:\n  trusted_labels: [Bug]\n", encoding="utf-8")
        r = wo.work(p, "--once", "--budget", "3", "--key", "GH-1", "--dry-run")
        check(r.returncode == 0 and "GH-1" in r.stdout, f"TW-5: a trusted label → taken: {r.returncode} {r.stdout}{r.stderr}")

        # TW-6: no origin (the issue was read by the model, not the script) → the author is unknown → refusal
        wo.task(p, "", "start", "EBO-3", "--title", "Read through MCP")
        r = wo.work(p, "--once", "--budget", "3", "--key", "EBO-3", "--dry-run")
        check(r.returncode == 2 and "unknown" in r.stdout + r.stderr,
              f"TW-6: an unknown author → refusal: {r.returncode} {r.stdout}{r.stderr}")

        # TW-7: the human's tf task mode … auto is consent for this task → taken despite the author
        wo.task(p, "", "mode", "EBO-3", "auto")
        r = wo.work(p, "--once", "--budget", "3", "--key", "EBO-3", "--dry-run")
        check(r.returncode == 0 and "EBO-3" in r.stdout, f"TW-7: the human's Auto → taken: {r.returncode} {r.stdout}{r.stderr}")

        # TW-8: a local task (T-<date>-…) in Auto from the style is not filtered
        wo.task(p, "", "start", "T-20261211-local", "--title", "Local")
        r = wo.work(p, "--once", "--budget", "3", "--key", "T-20261211-local", "--dry-run")
        check(r.returncode == 0 and "T-20261211-local" in r.stdout,
              f"TW-8: a local task is not filtered: {r.returncode} {r.stdout}{r.stderr}")

        # TW-9: the loop's scripts (run_state.py) cannot give the human's consent: mode_by loop; the same mode keeps mode_by
        wo.task(p, "", "start", "GH-9", "--title", "Injected", "--mode", "normal")
        wo.task(p, "", "origin", "GH-9", "--tracker", "github", "--author", "mallory")
        run9 = p / ".tf" / "runs" / "GH-9"
        run9.mkdir(parents=True, exist_ok=True)
        (run9 / "run.json").write_text(json.dumps({"key": "GH-9", "task_dir": (CHANGES / "GH-9").as_posix()}),
                                       encoding="utf-8")
        state = HERE.parent / "skills" / "tf" / "scripts" / "run_state.py"
        r = wo.subprocess.run([sys.executable, str(state), "mode", str(run9), "auto"], cwd=p, capture_output=True,
                              text=True, env=wo.env(p), timeout=60)
        check(task_json(p, "GH-9").get("mode_by") == "loop", f"TW-9a: run_state mode → mode_by loop: {r.stdout}{r.stderr} "
              f"{task_json(p, 'GH-9')}")
        r = wo.work(p, "--once", "--budget", "3", "--key", "GH-9", "--dry-run")
        check(r.returncode == 2 and "mallory" in r.stdout + r.stderr,
              f"TW-9b: Auto from the loop is not the human's consent: {r.returncode} {r.stdout}{r.stderr}")
        wo.task(p, "", "mode", "EBO-3", "auto", "--by-loop")              # EBO-3 is the human's Auto from TW-7
        check(task_json(p, "EBO-3").get("mode_by") == "human",
              f"TW-9c: the same mode set by the loop keeps the human's mode_by: {task_json(p, 'EBO-3')}")

        # TW-10: identifiers are case-insensitive only in ASCII: a Kelvin sign is not a "k"
        cfg.write_text("task:\n  default_mode: auto\nwork:\n  trusted_authors: [kate]\n", encoding="utf-8")
        wo.task(p, "", "start", "GH-10", "--title", "Confusable")
        wo.task(p, "", "origin", "GH-10", "--tracker", "jira", "--author", "\u212aate")
        r = wo.work(p, "--once", "--budget", "3", "--key", "GH-10", "--dry-run")
        check(r.returncode == 2, f"TW-10: a confusable non-ASCII author does not match: {r.returncode} {r.stdout}{r.stderr}")

    if fails:
        print("\n".join(f"✗ {f}" for f in fails))
        return 1
    print(f"✓ {total}/{total} trusted-author tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())

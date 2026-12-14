#!/usr/bin/env python3
"""`loop.review: final` (plan 2026-12-13, measurement block A): the slices end without a scope review
(`finish-slice` defers them by itself; `--review final` says it explicitly), one review of the whole branch is recorded with `review-final`, and `stage pr` waits
for it; final is the default (2026-12-14). `per-slice` refuses `--review final`. python3 .claude/tests/test_review_final.py"""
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
        (p / "b.py").write_text("def fee(x):\n    return x\n")
        (p / ".gitignore").write_text(".tf/\n")
        git("add", "-A")
        git("commit", "-qm", "init")
        run(REPORT, "start", "Rabat", "--story", "Jako klient chcę rabat. Kryteria akceptacji: AC-1 total(100) == 90. "
            "AC-2 fee(10) == 11.", "--begin", "--auto")
        d = next((p / ".tf" / "runs").glob("T-*-rabat"), None)
        if d is None:
            print("✗ the task did not start")
            return 1
        rel = d.relative_to(p).as_posix()
        docs = p / "docs" / "project" / "changes" / d.name
        (docs / "spec.md").write_text(
            "# Spec\n\n## Acceptance criteria\n\n- AC-1: Given an order of 100, when the discount applies, then the total is "
            "90.\n- AC-2: Given an amount of 10, when the fee applies, then it is 11.\n\n## Unchanged\n\n- Other prices."
            "\n\n## Out of scope\n\n- Company discounts.\n", encoding="utf-8")
        (docs / "plan.md").write_text(
            "# Plan\n\n- [ ] S1 — rabat · criteria: AC-1 (test_a.py: test_ac1) · files: a.py, test_a.py · tier: std\n"
            "- [ ] S2 — opłata · criteria: AC-2 (test_b.py: test_ac2) · files: b.py, test_b.py · tier: std\n")
        cfg = p / ".tf" / "config" / "config.yaml"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("loop:\n  implementer: sonnet\n  review: per-slice\n")
        r = run(STATE, "plan", rel, "--weight", "normal", "--rationale", "a.py:1, b.py:1", "--slices", "2",
                "--flag", "none", "--flag-reason", "small", "--no-visual", "--auto")
        check("loop.review final" not in r.stdout, f"RF-0: per-slice → plan says nothing about the final review: {r.stdout[-300:]}")
        (p / "test_a.py").write_text("from a import total\n\n\ndef test_ac1():  # AC-1\n    assert total(100) == 90\n")
        (p / "a.py").write_text("def total(x):\n    return x * 9 // 10\n")

        def finish(slice_id, files, msg, *extra):
            return run(STATE, "finish-slice", rel, slice_id, "--files", files, "--command", OK, "--message", msg, *extra)

        r = finish("S1", "a.py,test_a.py", "feat(rabat): 10% off", "--review", "final")
        check(r.returncode != 0 and "loop.review" in r.stdout,
              f"RF-1: the default per-slice refuses --review final and names loop.review: {r.returncode} {r.stdout[-400:]}")

        cfg.write_text("loop:\n  implementer: sonnet\n  review: final\n")
        r = run(STATE, "plan", rel, "--weight", "normal", "--rationale", "a.py:1, b.py:1", "--slices", "2",
                "--flag", "none", "--flag-reason", "small", "--no-visual", "--auto")
        check("loop.review final" in r.stdout and "--review final" in r.stdout and "review-final" in r.stdout,
              f"RF-1b: loop.review final → plan tells the loop how the slices end (the loop does not read the config): "
              f"{r.stdout[-500:]}")
        r = finish("S1", "a.py,test_a.py", "feat(rabat): 10% off", "--review", "final")
        meta = json.loads((d / "run.json").read_text())
        check(r.returncode == 0 and meta.get("review_deferred") == ["S1"] and "review-final" in r.stdout,
              f"RF-2: loop.review final → the slice ends without a scope review, deferred, the hint names review-final: "
              f"{r.returncode} {meta.get('review_deferred')} {r.stdout[-500:]} {r.stderr[-300:]}")
        check("- [x] S1" in (docs / "plan.md").read_text(), "RF-2b: the deferred slice is ticked off")

        r = run(STATE, "stage", rel, "pr")
        check(r.returncode != 0 and "review-final" in r.stdout,
              f"RF-3: stage pr waits for the review of the whole branch: {r.returncode} {r.stdout[-400:]}")
        r = run(STATE, "review-final", rel, "maybe")
        check(r.returncode != 0, f"RF-4: review-final takes pass or fail: {r.returncode} {r.stdout[-300:]}")
        r = run(STATE, "review-final", rel, "pass")
        meta = json.loads((d / "run.json").read_text())
        check(r.returncode == 0 and (meta.get("final_review") or {}).get("result") == "pass"
              and (meta.get("final_review") or {}).get("slices") == ["S1"],
              f"RF-5: review-final records the result and the slices it covers: {r.returncode} {meta.get('final_review')} "
              f"{r.stdout[-300:]} {r.stderr[-300:]}")

        (p / "test_b.py").write_text("from b import fee\n\n\ndef test_ac2():  # AC-2\n    assert fee(10) == 11\n")
        (p / "b.py").write_text("def fee(x):\n    return x + x // 10\n")
        # LOOP-011 2026-12-13: in 3 of 3 runs the loop ignored the plan's hint and left out --review final; the mode
        # comes from the configuration, so finish-slice without --review defers the slice by itself
        r = finish("S2", "b.py,test_b.py", "feat(fee): 10% fee")
        meta = json.loads((d / "run.json").read_text())
        check(r.returncode == 0 and meta.get("review_deferred") == ["S1", "S2"] and "loop.review: final" in r.stdout,
              f"RF-6: loop.review final → finish-slice without --review defers the slice and says so: {r.returncode} "
              f"{meta.get('review_deferred')} {r.stdout[-400:]}")
        r = run(STATE, "stage", rel, "pr")
        check(r.returncode != 0 and "S2" in r.stdout,
              f"RF-7: a slice deferred after the final review → stage pr waits for a new one: {r.returncode} {r.stdout[-400:]}")
        run(STATE, "review-final", rel, "fail")
        r = run(STATE, "stage", rel, "pr")
        check(r.returncode != 0, f"RF-8: a failed final review does not let the PR stage in: {r.returncode} {r.stdout[-300:]}")
        run(STATE, "review-final", rel, "pass")
        r = run(STATE, "stage", rel, "pr")
        check(r.returncode == 0, f"RF-9: after a passed review of the whole branch stage pr goes: {r.returncode} "
                                 f"{r.stdout[-400:]} {r.stderr[-300:]}")
        r = run(STATE, "pr-body", rel)
        body = (d / "pr-body.md").read_text(encoding="utf-8") if (d / "pr-body.md").is_file() else ""
        check("in the review of the whole branch" in body,
              f"RF-10: the PR description says where the slices' scope review went: {r.returncode} {body[-600:]}")

        # 2026-12-14 (owner's decision after LOOP-011): the review of the whole branch caught the rounding regression
        # 2 of 2 times, the review after each slice 0 of 1 — without loop.review in the configuration the mode is final
        cfg.write_text("loop:\n  implementer: sonnet\n")
        r = run(STATE, "plan", rel, "--weight", "normal", "--rationale", "a.py:1, b.py:1", "--slices", "2",
                "--flag", "none", "--flag-reason", "small", "--no-visual", "--auto")
        check("loop.review final" in r.stdout, f"RF-12: the default loop.review is final: {r.stdout[-400:]}")

    skill = ROOT / ".claude" / "skills" / "tf-task" / "SKILL.md"
    body = skill.read_text(encoding="utf-8") if skill.is_file() else ""
    step3 = body.split("**The scope review:**", 1)[-1].split("4. **", 1)[0]
    check("loop.review: final" in step3 and "per-slice" in step3 and "review-final" in step3 and "defers" in step3
          and len(body) <= 15000,
          f"RF-11: tf-task step 3: the per-slice review only in per-slice, in final finish-slice defers it and one "
          f"review-final; SKILL.md within the limit ({len(body)})")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} final scope review tests")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""loop.parallel_slices: which ready slices may be written side by side — none open behind a dependency, none
blocked, no shared file; the default order (after the previous slice) keeps them one at a time.
python3 .claude/tests/test_parallel_slices.py"""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p / ".claude" / "skills" / "tf" / "scripts" for p in HERE.parents
               if (p / ".claude" / "skills" / "tf" / "scripts" / "run_state.py").is_file())
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("rs_par", SCRIPTS / "run_state.py")
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

API = "- [ ] S1 — API · criteria: AC-1 · files: src/routes.js, src/store.js, test/api.test.js · verify: `x`\n"
UI_FREE = "- [ ] S2 — UI · criteria: AC-2 · files: public/app.js, test/ui.test.js · verify: `x` · after: none\n"
UI_AFTER = "- [ ] S2 — UI · criteria: AC-2 · files: public/app.js, test/ui.test.js · verify: `x`\n"
UI_SHARED = "- [ ] S2 — UI · criteria: AC-2 · files: public/app.js, test/api.test.js · verify: `x` · after: none\n"
DOCS = "- [ ] S3 — docs · criteria: AC-3 · files: README.md · verify: `x` · after: none\n"


def ids(text: str, blocked=()) -> list[str]:
    return [s["id"] for s in rs.parallel_frontier(rs.plan_with_deps("# Plan\n\n" + text), set(blocked))]


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    check(ids(API + UI_FREE) == ["S1", "S2"], f"PS-1: after: none and disjoint files → together: {ids(API + UI_FREE)}")
    check(ids(API + UI_AFTER) == [], f"PS-2: without after: none the next slice waits (the default order): {ids(API + UI_AFTER)}")
    check(ids(API + UI_SHARED) == [], f"PS-3: a shared file (the same test file) → one at a time: {ids(API + UI_SHARED)}")
    check(ids(API + UI_FREE + DOCS) == ["S1", "S2", "S3"], f"PS-4: three independent slices: {ids(API + UI_FREE + DOCS)}")
    check(ids(API + UI_FREE, blocked=["S2"]) == [], f"PS-5: a blocked slice does not join: {ids(API + UI_FREE, ['S2'])}")
    check(ids(API.replace("[ ]", "[x]") + UI_FREE + DOCS) == ["S2", "S3"],
          f"PS-6: after S1 is done, the rest of the independent ones: {ids(API.replace('[ ]', '[x]') + UI_FREE + DOCS)}")
    nofiles = "- [ ] S1 — a · criteria: AC-1 · verify: `x`\n- [ ] S2 — b · criteria: AC-2 · verify: `x` · after: none\n"
    check(ids(nofiles) == [], f"PS-7: a slice without a files list is never parallel: {ids(nofiles)}")

    # the Next line: only with loop.parallel_slices: true
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        subprocess.run(["git", "init", "-q"], cwd=p, capture_output=True)
        (p / ".tf" / "config").mkdir(parents=True)
        meta = {"key": "PS-1", "task_dir": "docs/project/changes/PS-1"}
        docs = p / "docs/project/changes/PS-1"
        docs.mkdir(parents=True)
        (docs / "plan.md").write_text("# Plan\n\n" + API + UI_FREE, encoding="utf-8")
        run_dir = p / ".tf" / "runs" / "PS-1"
        run_dir.mkdir(parents=True)

        def next_line() -> str:
            import contextlib
            import io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rs.print_next(p, run_dir, meta)
            return buf.getvalue()

        off = next_line()
        (p / ".tf" / "config" / "config.yaml").write_text("loop:\n  parallel_slices: true\n", encoding="utf-8")
        on = next_line()
        check(off.startswith("Next: S1 —") and "in parallel" not in off, f"PS-8: off by default — one slice: {off}")
        check("Next: S1 + S2 in parallel" in on and "ONE message" in on and "finish-slice for each, in order" in on,
              f"PS-9: on → both slices, one Agent each, finish-slice in order: {on}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} parallel slice tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

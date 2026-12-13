#!/usr/bin/env python3
"""Reviewers in an unsupervised session (`tf work`, CI, `tf stress`) run one shell command per call: Claude Code refuses
a compound command (`&&`, `;`, a pipe, a redirection, a heredoc) and `git -C <path>` matches no allowed rule, and nobody
can approve it there. In the LOOP-011 runs of 2026-12-13 security-reviewer, scope-reviewer and spec-reviewer lost
`git diff` and the tests this way. python3 .claude/tests/test_reviewer_commands.py"""
import sys
from pathlib import Path

GEN = Path(".claude") / "agents" / "_generated"
ROOT = next(p for p in Path(__file__).resolve().parents if (p / GEN).is_dir())
REVIEWERS = ("security-reviewer", "scope-reviewer", "spec-reviewer")


def main() -> int:
    fails = []
    for name in REVIEWERS:
        files = sorted((ROOT / GEN).glob(f"*/{name}.md"))
        body = files[0].read_text(encoding="utf-8") if files else ""
        ok = ("one command per call" in body and "`&&`" in body and "`git -C`" in body and "Grep" in body)
        if not ok:
            fails.append(f"RC-1: {name} runs one command per call, no `git -C`, reads with Read/Grep "
                         f"({files[0] if files else 'no generated file'})")
    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {len(REVIEWERS) - len(fails)}/{len(REVIEWERS)} reviewer command tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

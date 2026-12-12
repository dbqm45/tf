#!/usr/bin/env python3
"""Fails a PR whose commits or description carry an AI author or co-author (rule: no AI co-author,
tests/test_no_ai_attribution.py).

  python3 scripts/check_ai_attribution.py --base <sha> --head <sha> [--body-env]   # CI: the PR's commits (and PR_BODY)

PRs are squash-merged, and GitHub adds `Co-authored-by:` to the squash commit for every author of the branch's
commits, so a commit made as "Claude <noreply@anthropic.com>" puts an AI co-author on main even when its message is
clean. Checked for each commit in base..head (a merge of main into the branch brings no main commits into the range):
the author and the committer, and the trailers Claude Code writes — `Co-Authored-By: Claude …`, `Claude-Session:`,
"Generated with Claude Code". With --body-env the PR description in the environment variable PR_BODY is checked the
same way. Standard library only.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

AI_EMAILS = {"noreply@anthropic.com"}
AI_NAMES = {"claude"}
TRAILERS = (
    re.compile(r"^co-authored-by:.*(claude|anthropic)", re.I | re.M),
    re.compile(r"^claude-session:", re.I | re.M),
    re.compile(r"generated (with|by) \[claude code\]\(", re.I),   # the footer's link, not a mention of it
)
FIX = ("Fix: make the commits as yourself (git config user.name / user.email), e.g.\n"
       "  git rebase --exec 'git commit --amend --no-edit --reset-author' <base>   # then drop the trailers\n"
       "and push the branch again (git push --force-with-lease).")


def ai_text(text: str) -> list[str]:
    return [m.group(0).strip() for rx in TRAILERS if (m := rx.search(text))]


def ai_person(name: str, email: str) -> bool:
    return email.strip().lower() in AI_EMAILS or name.strip().lower() in AI_NAMES


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def commit_problems(base: str, head: str) -> list[str]:
    problems = []
    for sha in git("rev-list", f"{base}..{head}").split():
        an, ae, cn, ce, body = git("log", "-1", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", sha).split("\0", 4)
        found = [f"author {an} <{ae}>"] if ai_person(an, ae) else []
        found += [f"committer {cn} <{ce}>"] if ai_person(cn, ce) else []
        found += ai_text(body)
        if found:
            subject = body.strip().splitlines()[0] if body.strip() else ""
            problems.append(f"{sha[:9]} {subject}: " + "; ".join(found))
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="No AI author or co-author in a PR.")
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--body-env", action="store_true", help="also check the PR description in PR_BODY")
    a = ap.parse_args(argv)
    problems = commit_problems(a.base, a.head)
    body = ai_text(os.environ.get("PR_BODY", "")) if a.body_env else []
    if problems or body:
        print("✗ AI attribution in this PR (rule: no AI co-author):", file=sys.stderr)
        for p in problems:
            print(f"  - commit {p}", file=sys.stderr)
        for b in body:
            print(f"  - PR description: {b} — remove it from the description", file=sys.stderr)
        if problems:
            print(FIX, file=sys.stderr)
        return 1
    print("✓ no AI author or co-author in the PR")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

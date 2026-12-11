#!/usr/bin/env python3
"""
Production code fitted to a test's data (plan point 14b) — a hint for the human, never a gate.

  python3 .tf/factory/test_fit.py --files <file>[,<file>…] [--spec <spec.md>] [--plan <plan.md>] [--json]

From the slice's files: the literals of its test files (strings of 3–60 characters, numbers of 3+ digits) and the added
lines of its production files (`git diff HEAD`, a new file — all its lines) that compare or branch on such a literal
(`==`, `!=`, `in`, `is`, `case`, `if`, `when`, `.equals(`, `startswith`, `endswith`, `?`). Dropped: values the spec or
the plan names (legitimate constants of the criteria), values the production file already had before the change,
common tokens (HTTP methods, `utf-8`, `true`…). What is left may be a special case for the test's data (a test that is
green and proves nothing) — the PR description lists it for the human; `finish-slice` records it as evidence.

Exit code: 0 (also with hits — a hint), 2 — invocation error. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")
sys.dont_write_bytecode = True

TEST = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/|\.(test|spec)\.|(^|/)test_[^/]*\.py$|_test\.(py|go)$|"
                  r"(Test|Tests)\.(java|cs)$")
CODE = re.compile(r"\.(py|js|jsx|ts|tsx|mjs|cjs|java|kt|go|rb|cs|php|rs|swift|scala)$")
STRING = re.compile(r"([\"'`])((?:(?!\1)[^\\\n]){3,60})\1")
NUMBER = re.compile(r"(?<![\w.-])(\d{3,}(?:\.\d+)?)(?![\w.-])")
BRANCH = re.compile(r"==|!=|\bin\b|\bis\b|\bcase\b|\bif\b|\belif\b|\bwhen\b|\.equals\(|startswith|endswith|startsWith|"
                    r"endsWith|\?")
COMMON = {"get", "post", "put", "patch", "delete", "head", "options", "utf-8", "utf8", "true", "false", "null", "none",
          "nil", "undefined", "http", "https", "json", "application/json", "text/plain", "text/html", "id", "name",
          "test", "localhost", "127.0.0.1", "100", "200", "201", "204", "400", "401", "403", "404", "500", "1000"}


def _git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def literals(text: str) -> dict[str, int]:
    """literal → the first line it is on."""
    out: dict[str, int] = {}
    for n, line in enumerate(text.splitlines(), 1):
        for m in STRING.finditer(line):
            v = m.group(2)
            if v.strip() and v.lower() not in COMMON:
                out.setdefault(v, n)
        for m in NUMBER.finditer(line):
            if m.group(1) not in COMMON:
                out.setdefault(m.group(1), n)
    return out


def added_lines(root: Path, rel: str) -> list[tuple[int, str]]:
    """The added lines of a production file against HEAD (a file new to git: all its lines)."""
    tracked = _git(root, "ls-files", "--error-unmatch", "--", rel)
    try:
        current = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    if not tracked:
        return list(enumerate(current, 1))
    out, new_no = [], 0
    for line in (_git(root, "diff", "-U0", "--no-color", "--no-ext-diff", "HEAD", "--", rel) or "").splitlines():
        h = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if h:
            new_no = int(h.group(1))
            continue
        if line.startswith("+") and not line.startswith("+++"):
            out.append((new_no, line[1:]))
            new_no += 1
    return out


def _uses(line: str, value: str) -> bool:
    if value.replace(".", "").isdigit():
        return re.search(rf"(?<![\w.]){re.escape(value)}(?![\w.])", line) is not None
    return any(f"{q}{value}{q}" in line for q in ("\"", "'", "`"))


def find(root: Path, files: list[str], spec_text: str = "") -> list[dict]:
    tests = [f for f in files if TEST.search(f)]
    prod = [f for f in files if not TEST.search(f) and CODE.search(f)]
    if not tests or not prod:
        return []
    values: dict[str, str] = {}
    for rel in tests:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for v, n in literals(text).items():
            values.setdefault(v, f"{rel}:{n}")
    hits = []
    for rel in prod:
        before = _git(root, "show", f"HEAD:{rel}") or ""
        for n, line in added_lines(root, rel):
            if not BRANCH.search(line):
                continue
            for v, where in values.items():
                if _uses(line, v) and v not in spec_text and not _uses(before, v):
                    hits.append({"file": rel, "line": n, "literal": v, "test": where, "code": line.strip()[:160]})
                    break
    return hits


def main(argv: list[str]) -> int:
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    opt = lambda name: argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None
    files = [f.strip() for f in (opt("--files") or "").split(",") if f.strip()]
    if not files:
        print("Usage: test_fit.py --files <file>[,<file>…] [--spec <spec.md>] [--plan <plan.md>] [--json]")
        return 2
    context = ""
    for name in ("--spec", "--plan"):
        if opt(name):
            try:
                context += Path(opt(name)).read_text(encoding="utf-8", errors="replace") + "\n"
            except OSError:
                pass
    hits = find(root, files, context)
    if "--json" in argv:
        print(json.dumps(hits, ensure_ascii=False))
    else:
        for h in hits:
            print(f"⚠ {h['file']}:{h['line']} branches on {h['literal']!r}, which the test uses ({h['test']}) and the "
                  "spec does not name — a special case for the test's data?")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

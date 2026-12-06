#!/usr/bin/env python3
"""Facts for a start prompt: reads local clones of Delivery Intelligence Suite repositories and prints JSON.

Only facts that can be read from the clones: git state, the commands CI runs (the gates), the commit rules from
CLAUDE.md, the pinned contract version, the suite manifest (suite.yaml) and the row of a step in
docs/polecenia-startowe*.md. Nothing is guessed: a missing source is reported as null, never filled in.

python3 gather_state.py --repos /path/pdi /path/tf [--step Z2a]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

PIN_FILES = ("tools/contract-pin.json", "tools/pdi-contract.json", "scripts/pdi-contract.json")
RULE_WORDS = re.compile(r"conventional commits|answer me in|pull request|branch|do not merge|never ", re.I)
RUN_LINE = re.compile(r"^\s*(?:-\s*)?run:\s*(\S.*)$")
GATES_MAX = 12
COMMITS_MAX = 8


def git(repo: Path, *args: str) -> str | None:
    """Output of a git command, None when it fails (not a repository, no tags, ...)."""
    try:
        out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def ci_gates(repo: Path) -> list[dict]:
    """Single-line `run:` commands of the repository's workflows (multi-line blocks are skipped on purpose)."""
    seen: dict[str, str] = {}
    for wf in sorted((repo / ".github" / "workflows").glob("*.y*ml")):
        for line in wf.read_text(encoding="utf-8", errors="replace").splitlines():
            m = RUN_LINE.match(line)
            if not m:
                continue
            cmd = m.group(1).strip()
            if cmd in ("|", ">", ">-", "|-") or cmd.startswith(("echo ", "docker ", "sudo ")):
                continue
            seen.setdefault(cmd, wf.name)
    return [{"command": c, "workflow": w} for c, w in list(seen.items())[:GATES_MAX]]


def repo_rules(repo: Path) -> list[str]:
    """Lines of CLAUDE.md or AGENTS.md that state a working rule (commits, branches, merging)."""
    rules: list[str] = []
    for name in ("CLAUDE.md", "AGENTS.md"):
        f = repo / name
        if f.is_file():
            rules += [ln.strip() for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()
                      if RULE_WORDS.search(ln)]
    return rules[:6]


def contract_pin(repo: Path) -> dict | None:
    for rel in PIN_FILES:
        f = repo / rel
        if f.is_file():
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                return {"file": rel, "version": None}
            version = data.get("version") or data.get("contract_version") or data.get("contract")
            return {"file": rel, "version": version if isinstance(version, str) else None}
    return None


def plans_for(repo: Path, step: str) -> list[str]:
    """docs/plan-*.md files that mention the step id (word match, case-insensitive)."""
    pat = re.compile(rf"(?<![\w-]){re.escape(step)}(?![\w-])", re.I)
    hits = []
    for f in sorted((repo / "docs").glob("plan-*.md")) if (repo / "docs").is_dir() else []:
        if pat.search(f.name) or pat.search(f.read_text(encoding="utf-8", errors="replace")):
            hits.append(f"docs/{f.name}")
    return hits[:8]


def start_row(repo: Path, step: str) -> str | None:
    """The step's table row in docs/polecenia-startowe*.md (its status and what it waits for), if there is one."""
    docs = repo / "docs"
    if not docs.is_dir():
        return None
    pat = re.compile(rf"^\|\s*\[{re.escape(step)}\]", re.I)
    for f in sorted(docs.glob("polecenia-startowe*.md")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if pat.match(line):
                return f"{f.name}: {line.strip()}"
    return None


def suite_manifest(repos: list[Path]) -> dict | None:
    """Release, contract and product versions from suite.yaml (in one of the repos or a sibling di-contract)."""
    candidates = [r / "suite.yaml" for r in repos] + [r.parent / "di-contract" / "suite.yaml" for r in repos]
    for f in candidates:
        if not f.is_file():
            continue
        try:
            import yaml
            data = yaml.safe_load(f.read_text(encoding="utf-8"))
        except Exception as exc:  # no PyYAML or a bad file: say so, do not guess
            return {"file": str(f), "error": f"cannot read: {exc}"}
        suite = data.get("suite", {})
        products = [{"name": p.get("name"), "repo": p.get("repo"), "version": p.get("version"),
                     "contract": p.get("contract")} for p in data.get("products", [])]
        return {"file": str(f), "release": suite.get("release"), "date": str(suite.get("date")),
                "contract": suite.get("contract"), "products": products}
    return None


def repo_state(repo: Path, step: str | None) -> dict:
    head = git(repo, "log", "-1", "--format=%h|%cs|%s")
    sha, day, subject = (head.split("|", 2) + [None, None])[:3] if head else (None, None, None)
    commits = (git(repo, "log", f"-{COMMITS_MAX}", "--format=%h %s") or "").splitlines()
    return {
        "name": repo.name,
        "path": str(repo),
        "remote": git(repo, "config", "--get", "remote.origin.url"),
        "branch": git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        "head": {"sha": sha, "date": day, "subject": subject},
        "latest_tag": git(repo, "describe", "--tags", "--abbrev=0"),
        "dirty": bool(git(repo, "status", "--porcelain")),
        "shallow": git(repo, "rev-parse", "--is-shallow-repository") == "true",
        "recent_commits": commits,
        "contract_pin": contract_pin(repo),
        "gates_from_ci": ci_gates(repo),
        "rules": repo_rules(repo),
        "plans_mentioning_step": plans_for(repo, step) if step else [],
        "start_row": start_row(repo, step) if step else None,
        "has_verification_rule_doc": (repo / "docs" / "plan-zespol-jednoosobowy.md").is_file(),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repos", nargs="+", required=True, help="paths of local clones")
    ap.add_argument("--step", help="step id, e.g. Z2a: finds its plans and its row in polecenia-startowe")
    a = ap.parse_args(argv)
    repos = [Path(p).resolve() for p in a.repos]
    missing = [str(r) for r in repos if not r.is_dir()]
    if missing:
        print(json.dumps({"error": "not a directory", "paths": missing}, ensure_ascii=False), file=sys.stderr)
        return 2
    out = {"generated": date.today().isoformat(), "step": a.step,
           "repos": [repo_state(r, a.step) for r in repos], "suite": suite_manifest(repos)}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

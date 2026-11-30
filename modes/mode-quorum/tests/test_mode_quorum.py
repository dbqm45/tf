#!/usr/bin/env python3
"""Tests of the mode-quorum mode in an installed project: the skill and its script, the permission, the SessionStart
line that stays silent without the ci-sdlc server, the skill on personas and the guide. python3 .claude/tests/test_mode_quorum.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "packs" / "mode-quorum").is_dir())
SCRIPT = ".claude/skills/qrm-task-check/scripts/quorum_check.py"


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    skill = ROOT / ".claude" / "skills" / "qrm-task-check"
    text = (skill / "SKILL.md").read_text(encoding="utf-8") if (skill / "SKILL.md").is_file() else ""
    check(text and SCRIPT in text and (ROOT / SCRIPT).is_file(), "M-1: skill and script installed, path in the skill")
    settings = {}
    allow, starts = [], []
    for name in ("settings.json", "settings.local.json"):
        f = ROOT / ".claude" / name
        if f.is_file():
            settings = json.loads(f.read_text(encoding="utf-8"))
            allow += settings.get("permissions", {}).get("allow", [])
            for group in (settings.get("hooks") or {}).get("SessionStart", []):
                for h in group.get("hooks", []):
                    starts.append(" ".join([h.get("command", ""), *h.get("args", [])]))
    check(any(SCRIPT in a for a in allow), "M-2: permission for the pre-check script")
    check(any(SCRIPT in s and "status --hook" in s for s in starts), f"M-3: SessionStart line: {starts}")
    agents = ROOT / ".claude" / "agents" / "_generated"
    personas = [p for p in agents.rglob("*.md") if p.parent.name not in ("shared", "consult") and p.stem == p.parent.name]
    check(personas == [] or all("qrm-task-check" in p.read_text(encoding="utf-8") for p in personas),
          "M-4: qrm-task-check on every persona")
    check((ROOT / ".tf" / "factory" / "packs" / "mode-quorum" / "GUIDE.md").is_file(), "M-5: the mode's guide in the project")
    # M-6: without the server the session start adds nothing (the factory works as without the mode)
    with tempfile.TemporaryDirectory() as home:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "CLAUDE_PROJECT_DIR": home}
        r = subprocess.run([sys.executable, str(ROOT / SCRIPT), "status", "--hook"], cwd=home, capture_output=True,
                           text=True, env=env, timeout=30)
        check(r.returncode == 0 and r.stdout == "", f"M-6: silent session start without ci-sdlc: {r.stdout!r} {r.stderr!r}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tests of mode quorum")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""The project profile for reviewers and the simplicity lens of the scope review (`run_state.py profile`, the `project`
configuration key, the scope-reviewer and security-reviewer prompts).
python3 .claude/tests/test_project_profile.py"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REL = Path(".claude") / "skills" / "tf" / "scripts" / "run_state.py"
ROOT = next(p for p in Path(__file__).resolve().parents if (p / REL).is_file())
SCRIPT = ROOT / REL


def run(args, cwd):
    env = {**os.environ, "TF_DASHBOARD_OPEN": "0", "TF_DASHBOARD": "0"}
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, env=env,
                          timeout=60, encoding="utf-8", errors="replace")


def agent_prompt(cfg_text: str, name: str) -> str:
    part = cfg_text.split(f"\n  {name}:", 1)
    return part[1].split("\n\n", 1)[0] if len(part) == 2 else ""


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    cfg_text = (ROOT / ".tf" / "factory" / "config.yaml").read_text(encoding="utf-8")
    scope, sec = agent_prompt(cfg_text, "scope-reviewer"), agent_prompt(cfg_text, "security-reviewer")
    check("Simplicity" in scope and "one use" in scope and "helper" in scope,
          f"PP-1: the scope review also judges the simplicity of the code that stays: {scope[:300]}")
    for name, prompt in (("scope-reviewer", scope), ("security-reviewer", sec)):
        check("run_state.py profile" in prompt and "rules out" in prompt,
              f"PP-2: {name} judges against the project profile")
    check("\nproject: {}" in cfg_text, "PP-3: the factory default profile is empty (unknown)")

    with tempfile.TemporaryDirectory() as t:
        proj = Path(t)
        r = run(["profile"], proj)
        check(r.returncode == 0 and "not set" in r.stdout and "`project`" in r.stdout,
              f"PP-4: no profile → reviewers judge as usual, and where to set it: {r.stdout} {r.stderr}")
        (proj / ".tf" / "config").mkdir(parents=True)
        (proj / ".tf" / "config" / "config.yaml").write_text(
            "project:\n  kind: cli\n  exposure: local\n  data: none\n  team: platform\n", encoding="utf-8")
        r = run(["profile"], proj)
        check(r.returncode == 0 and "kind: cli · exposure: local · data: none · team: platform" in r.stdout,
              f"PP-5: the profile from the project configuration, the known keys first: {r.stdout} {r.stderr}")

    if fails:
        print("\n".join(f"✗ {f}" for f in fails))
        return 1
    print("✓ project profile tests: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Baseline patterns chosen by the project (`patterns` in .tf/config/config.yaml, .tf/factory/patterns.py; plan
docs/plans/2026-12-12-wzorce-bazowe-projektu.md): the task gets the pattern when its plan touches the concern;
`check` finds entries whose file is gone. No network and no model.
python3 .claude/tests/test_patterns.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
ENGINE = ROOT / ".tf" / "factory"
CONFIG = """patterns:
  data-access:
    file: src/db/OrderRepo.ts
    when_paths: ["src/**/db/**", "**/*Repo.ts"]
    note: "a repository with one query per method"
  ui-component:
    file: src/ui/Card.tsx
    when_paths: ["src/ui/**"]
  broken:
    when_paths: ["x/**"]
"""


def run(project: Path, *args: str):
    return subprocess.run([sys.executable, str(ENGINE / "patterns.py"), *args], cwd=project, capture_output=True,
                          text=True, timeout=60, env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)})


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    if not (ENGINE / "patterns.py").is_file():
        print(f"✗ missing {ENGINE / 'patterns.py'}")
        return 1
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        (p / ".tf" / "config").mkdir(parents=True)
        (p / ".tf" / "config" / "config.yaml").write_text(CONFIG, encoding="utf-8")
        (p / "src" / "db").mkdir(parents=True)
        (p / "src" / "db" / "OrderRepo.ts").write_text("export class OrderRepo {}\n", encoding="utf-8")
        r = run(p, "hint", "--files", "src/orders/db/query.ts,README.md")
        check(r.returncode == 0 and "data-access" in r.stdout and "src/db/OrderRepo.ts" in r.stdout
              and "one query per method" in r.stdout and "ui-component" not in r.stdout,
              f"PT-1: a plan file under src/**/db/** gets the data-access pattern with its note: {r.stdout}{r.stderr}")
        r = run(p, "hint", "--files", "src/billing/InvoiceRepo.ts,src/ui/Table.tsx")
        check("data-access" in r.stdout and "ui-component" in r.stdout and "src/ui/Card.tsx" in r.stdout,
              f"PT-2: several concerns, a file-name glob (**/*Repo.ts): {r.stdout}")
        r = run(p, "hint", "--files", "docs/readme.md")
        check(r.returncode == 0 and not r.stdout.strip(), f"PT-3: no match → nothing printed: {r.stdout!r}")
        r = run(p, "check")
        check(r.returncode == 1 and "src/ui/Card.tsx" in r.stdout and "does not exist" in r.stdout
              and "broken" in r.stdout and "OrderRepo" not in r.stdout,
              f"PT-4: check reports a missing file and an entry without `file`, exit 1: {r.returncode} {r.stdout}")
        r = run(p, "hint", "--files", "src/a/db/x.ts", "--json")
        try:
            data = json.loads(r.stdout)
        except ValueError:
            data = None
        check(isinstance(data, list) and data and data[0].get("concern") == "data-access"
              and data[0].get("file") == "src/db/OrderRepo.ts",
              f"PT-5: --json lists the matched patterns: {r.stdout}")
        (p / ".tf" / "config" / "config.yaml").write_text("loop: {}\n", encoding="utf-8")
        r = run(p, "check")
        check(r.returncode == 0, f"PT-6: no patterns configured → check passes: {r.returncode} {r.stdout}")
    state = (ROOT / ".claude" / "skills" / "tf" / "scripts" / "run_state.py")
    state = state if state.is_file() else next(ROOT.glob("**/skills/tf/scripts/run_state.py"), state)
    tfpy = (ENGINE / "tf.py").read_text(encoding="utf-8")
    check('"patterns.py", "hint"' in state.read_text(encoding="utf-8") and "patterns.py" in tfpy,
          "PT-7: `run_state.py plan` prints the matched patterns and `tf doctor` runs the check")
    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} baseline pattern tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

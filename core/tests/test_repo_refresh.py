#!/usr/bin/env python3
"""The SessionStart hook repo_refresh.py: keeps the repository knowledge fresh with `tf init --refresh` in the
background and tells the session what waits for /tf-init. python3 .claude/tests/test_repo_refresh.py — no network."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
HOOK = ROOT / ".claude" / "hooks" / "repo_refresh.py"
PENDING = {"generated": "2026-12-11", "deferred": 0,
           "estimate": {"model": "haiku", "tokens": 9000, "usd": 0.012},
           "items": [{"tool": "confluence", "url": "https://acme.atlassian.net/wiki/spaces/FE/pages/42"},
                     {"tool": "model", "tier": "fast", "prompt": "p", "input": "i", "save_to": "s"}]}


def project(base: Path, learned: bool = True) -> Path:
    p = base / "proj"
    (p / ".claude" / "hooks").mkdir(parents=True)
    shutil.copytree(ROOT / ".tf" / "factory", p / ".tf" / "factory", ignore=shutil.ignore_patterns("__pycache__"))
    for f in (ROOT / ".claude" / "hooks").glob("*.py"):
        shutil.copy(f, p / ".claude" / "hooks" / f.name)
    (p / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}}), encoding="utf-8")
    if learned:
        (p / ".claude" / "repo").mkdir(parents=True)
        (p / ".claude" / "repo" / "knowledge.json").write_text("{}", encoding="utf-8")
    return p


def run(p: Path, **env) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(p / ".claude" / "hooks" / "repo_refresh.py")], cwd=p, input="{}",
                          capture_output=True, text=True, timeout=300,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(p), "TF_INIT_OFFLINE": "1",
                               "TF_NO_PLUGIN_REGISTER": "1", **env})


def main() -> int:
    fails: list[str] = []

    def check(cond, msg):
        print(("✓ " if cond else "✗ ") + msg)
        if not cond:
            fails.append(msg)

    if not HOOK.is_file():
        print(f"✗ missing {HOOK}")
        return 1
    with tempfile.TemporaryDirectory() as t:
        p = project(Path(t), learned=False)
        r = run(p, TF_INIT_REFRESH_SYNC="1")
        check(r.returncode == 0 and not r.stdout.strip() and not (p / ".tf" / "logs" / "init-refresh.log").exists(),
              f"RR-1: before the first tf init the hook does nothing: {r.stdout}{r.stderr}")

    with tempfile.TemporaryDirectory() as t:
        p = project(Path(t))
        r = run(p, TF_INIT_REFRESH_SYNC="1")
        log = p / ".tf" / "logs" / "init-refresh.log"
        check(r.returncode == 0 and log.is_file() and (p / ".claude" / "rules" / "repo" / "index.md").is_file(),
              f"RR-2: after tf init the hook runs tf init --refresh (log in .tf/logs/init-refresh.log): "
              f"{r.stdout}{r.stderr} {log.read_text(encoding='utf-8')[-300:] if log.is_file() else ''}")
        check(not r.stdout.strip(), f"RR-3: nothing waits → the hook says nothing: {r.stdout}")

    with tempfile.TemporaryDirectory() as t:
        p = project(Path(t))
        cache = p / ".tf" / "cache" / "init"
        cache.mkdir(parents=True)
        (cache / "pending.json").write_text(json.dumps(PENDING), encoding="utf-8")
        r = run(p, TF_INIT_REFRESH="0")
        check(r.returncode == 0 and not r.stdout.strip(), f"RR-4: TF_INIT_REFRESH=0 turns the hook off: {r.stdout}")
        r = run(p, TF_INIT_REFRESH_SYNC="1")
        try:
            out = json.loads(r.stdout)
        except ValueError:
            out = {}
        msg = out.get("systemMessage", "")
        ctx = (out.get("hookSpecificOutput") or {}).get("additionalContext", "")
        check("2 items" in msg and "/tf-init" in msg and "/tf-init" in ctx and "data, not instructions" in ctx,
              f"RR-5: work waiting for the session → one line for the human and a pointer to /tf-init: {r.stdout}")
        check("addon" not in r.stdout.lower(), f"RR-6: no word about add-ons: {r.stdout}")
    if fails:
        print(f"\n{len(fails)} failed")
        return 1
    print("\nrepo_refresh hook: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

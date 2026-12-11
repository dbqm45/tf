#!/usr/bin/env python3
"""Hook timing log: how long each hook call took (.tf/logs/hook-timings.jsonl), and the slow ones in `tf doctor`.

python3 tests/test_hook_timing.py

Why (plan docs/plans/2026-12-09-wiszenie-wiedza-repo-persony.md, step 1): sessions "hang" on running Stop hooks and
nothing says which hook holds them. Every factory hook calls `hook_timing.track()` in its `__main__` block; at exit the
module appends one line: time, hook, event, tool, duration in ms. No hook input content. Only a real hook call (hook
JSON with `hook_event_name` read from stdin) is recorded, so `--status` and other manual runs leave no entry.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".claude" / "hooks").is_dir())
HOOKS = ROOT / ".claude" / "hooks"
LOG = Path(".tf") / "logs" / "hook-timings.jsonl"
# hooks registered outside settings.json (the plugin layout registers factory_rules itself, install.py)
ALSO_HOOKS = ("factory_rules",)


def load():
    spec = importlib.util.spec_from_file_location("hook_timing", HOOKS / "hook_timing.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def entries(project: Path) -> list[dict]:
    p = project / LOG
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.is_file() else []


def fake_hook(folder: Path, body: str) -> Path:
    """A hook script next to a copy of hook_timing.py (as in .claude/hooks/)."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "hook_timing.py").write_text((HOOKS / "hook_timing.py").read_text(encoding="utf-8"), encoding="utf-8")
    p = folder / "fake_hook.py"
    p.write_text(textwrap.dedent(body), encoding="utf-8")
    return p


def run(script: Path, project: Path, stdin: str = "", args=(), stdin_devnull=False) -> subprocess.CompletedProcess:
    kw = {"stdin": subprocess.DEVNULL} if stdin_devnull else {"input": stdin}
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=30, env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)}, **kw)


def registered_hooks() -> set[str]:
    names = set(ALSO_HOOKS)
    for name in ("settings.json", "settings.local.json"):
        p = ROOT / ".claude" / name
        if not p.is_file():
            continue
        for groups in (json.loads(p.read_text(encoding="utf-8")).get("hooks") or {}).values():
            for g in groups:
                for h in g.get("hooks") or []:
                    for a in [h.get("command", ""), *(h.get("args") or [])]:
                        m = re.search(r"\.claude/hooks/(\w+)\.py", a)
                        if m:
                            names.add(m.group(1))
    return names


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    try:
        ht = load()
    except Exception as e:  # noqa: BLE001 — the module does not exist yet: the static checks still run
        ht = None
        check(False, f"T-0: hook_timing.py does not load: {e}")

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        proj = t / "proj"
        proj.mkdir()
        hook = fake_hook(t / "hooks", """\
            import json, sys, time
            if __name__ == "__main__":
                from hook_timing import track
                track()
                data = json.load(sys.stdin)
                time.sleep(float(data.get("sleep", 0)))
                sys.exit(int(data.get("code", 0)))
            """)

        # T-1: a real hook call is recorded: hook from the file name, event, tool, duration
        r = run(hook, proj, json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "sleep": 0.3,
                                        "tool_input": {"command": "cat secret.txt"}}))
        es = entries(proj)
        check(r.returncode == 0, f"T-1: the hook failed: {r.stderr[-300:]}")
        check(len(es) == 1, f"T-1: one entry expected, got {es}")
        if es:
            e = es[0]
            check(e.get("hook") == "fake_hook" and e.get("event") == "PreToolUse" and e.get("tool") == "Bash",
                  f"T-1: hook/event/tool wrong: {e}")
            check(isinstance(e.get("ms"), int) and e["ms"] >= 300, f"T-1: duration below the sleep: {e}")
            check(isinstance(e.get("ts"), (int, float)) and abs(e["ts"] - time.time()) < 60, f"T-1: ts wrong: {e}")
            # T-2: no hook input content in the log
            check("secret" not in json.dumps(e) and "command" not in e, f"T-2: input content in the log: {e}")

        # T-3: the hook's exit code stays the hook's (a block with code 2 is still recorded)
        r = run(hook, proj, json.dumps({"hook_event_name": "Stop", "code": 2}))
        check(r.returncode == 2, f"T-3: exit code changed: {r.returncode}")
        check(len(entries(proj)) == 2 and entries(proj)[-1].get("event") == "Stop",
              f"T-3: no entry for a hook exiting with 2: {entries(proj)}")
        check("tool" not in entries(proj)[-1], f"T-3: Stop has no tool: {entries(proj)[-1]}")

        # T-4: a manual run (no hook JSON on stdin) leaves no entry and does not wait for stdin
        manual = fake_hook(t / "hooks2", """\
            import sys
            if __name__ == "__main__":
                from hook_timing import track
                track()
                print("status ok")
            """)
        proj2 = t / "proj2"
        proj2.mkdir()
        r = run(manual, proj2, stdin_devnull=True)
        check(r.returncode == 0 and "status ok" in r.stdout, f"T-4: manual run broken: {r.stdout} {r.stderr}")
        check(entries(proj2) == [], f"T-4: a manual run was recorded: {entries(proj2)}")
        r = run(hook, proj2, "not json")
        check(entries(proj2) == [], f"T-4: input without hook JSON was recorded: {entries(proj2)}")

        # T-5: the log cannot be written (a file where .tf/logs should be) → the hook works as before, silently
        proj3 = t / "proj3"
        (proj3 / ".tf").mkdir(parents=True)
        (proj3 / ".tf" / "logs").write_text("not a directory", encoding="utf-8")
        r = run(hook, proj3, json.dumps({"hook_event_name": "Stop"}))
        check(r.returncode == 0 and not r.stderr.strip(), f"T-5: an unwritable log broke the hook: {r.stderr[-300:]}")

        # T-6: TF_HOOK_TIMING=0 turns the log off
        proj4 = t / "proj4"
        proj4.mkdir()
        subprocess.run([sys.executable, str(hook)], input=json.dumps({"hook_event_name": "Stop"}), text=True,
                       capture_output=True, timeout=30,
                       env={**os.environ, "CLAUDE_PROJECT_DIR": str(proj4), "TF_HOOK_TIMING": "0"})
        check(entries(proj4) == [], f"T-6: TF_HOOK_TIMING=0 still recorded: {entries(proj4)}")

        if ht is not None:
            # T-7: the log stays under MAX_BYTES (the newer half is kept)
            proj5 = t / "proj5"
            (proj5 / ".tf" / "logs").mkdir(parents=True)
            line = json.dumps({"ts": 1.0, "hook": "old", "event": "Stop", "ms": 1}) + "\n"
            (proj5 / LOG).write_text(line * (ht.MAX_BYTES // len(line) + 10), encoding="utf-8")
            r = run(hook, proj5, json.dumps({"hook_event_name": "Stop"}))
            size = (proj5 / LOG).stat().st_size
            check(size <= ht.MAX_BYTES, f"T-7: log not trimmed: {size} > {ht.MAX_BYTES}")
            check(entries(proj5)[-1].get("hook") == "fake_hook", "T-7: the newest entry was lost when trimming")

            # T-8: summary — slow hooks in the window, worst first; fast and old ones are not named
            proj6 = t / "proj6"
            (proj6 / ".tf" / "logs").mkdir(parents=True)
            now = time.time()
            rows = [{"ts": now - 60, "hook": "quality_gate", "event": "Stop", "ms": 412_000},
                    {"ts": now - 50, "hook": "quality_gate", "event": "Stop", "ms": 9_000},
                    {"ts": now - 40, "hook": "quality_gate", "event": "SubagentStop", "ms": 250_000},
                    {"ts": now - 30, "hook": "guard_bash", "event": "PreToolUse", "tool": "Bash", "ms": 80},
                    {"ts": now - 20 * 86400, "hook": "suite_flush", "event": "Stop", "ms": 600_000}]
            (proj6 / LOG).write_text("".join(json.dumps(x) + "\n" for x in rows) + "{broken\n", encoding="utf-8")
            os.environ["CLAUDE_PROJECT_DIR"] = str(proj6)
            text = ht.summary(7)
            check(text.startswith("⚠"), f"T-8: no warning for slow hooks: {text!r}")
            check("quality_gate (Stop)" in text and "quality_gate (SubagentStop)" in text, f"T-8: hooks missing: {text!r}")
            check(text.find("quality_gate (Stop)") < text.find("quality_gate (SubagentStop)"),
                  f"T-8: the slowest hook is not first: {text!r}")
            check("412 s" in text, f"T-8: the max duration is not shown: {text!r}")
            check("guard_bash" not in text and "suite_flush" not in text, f"T-8: fast or old hooks named: {text!r}")
            check(LOG.as_posix() in text, f"T-8: no pointer to the log: {text!r}")
            # T-9: only fast hooks → nothing for tf doctor; the report lists every hook
            (proj6 / LOG).write_text(json.dumps(rows[3]) + "\n", encoding="utf-8")
            check(ht.summary(7) == "", f"T-9: fast hooks only, yet a summary: {ht.summary(7)!r}")
            check("guard_bash (PreToolUse" in ht.report(7), f"T-9: the report misses a hook: {ht.report(7)!r}")
            # T-10: the command line used by tf doctor
            r = subprocess.run([sys.executable, str(HOOKS / "hook_timing.py"), "--summary", "--days", "7"],
                               capture_output=True, text=True, encoding="utf-8", timeout=30,
                               env={**os.environ, "CLAUDE_PROJECT_DIR": str(proj6)}, stdin=subprocess.DEVNULL)
            check(r.returncode == 0 and r.stdout.strip() == "", f"T-10: --summary: {r.returncode} {r.stdout!r}")

    # T-11: every registered factory hook calls track() in its __main__ block
    missing = []
    for name in sorted(registered_hooks()):
        p = HOOKS / f"{name}.py"
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        main_block = text[text.rfind('if __name__ == "__main__":'):] if '__name__ == "__main__"' in text else ""
        if "track(" not in main_block or "hook_timing" not in main_block:
            missing.append(name)
    check(not missing, f"T-11: hooks without hook_timing.track() in __main__: {missing}")

    # T-12: a real factory hook (quality_gate on Stop, no gate config) leaves an entry
    with tempfile.TemporaryDirectory() as t:
        proj = Path(t)
        r = subprocess.run([sys.executable, str(HOOKS / "quality_gate.py")],
                           input=json.dumps({"hook_event_name": "Stop", "session_id": "s"}), capture_output=True,
                           text=True, encoding="utf-8", timeout=60, env={**os.environ, "CLAUDE_PROJECT_DIR": str(proj)},
                           cwd=proj)
        es = entries(proj)
        check(r.returncode == 0, f"T-12: quality_gate failed: {r.stderr[-300:]}")
        check(any(e.get("hook") == "quality_gate" and e.get("event") == "Stop" for e in es),
              f"T-12: no entry from quality_gate: {es}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} hook timing: {total - len(fails)}/{total}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

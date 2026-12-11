#!/usr/bin/env python3
"""
Hook timing log: how long each factory hook call took, so a session that "hangs" on running hooks shows which one
holds it (plan docs/plans/2026-12-09-wiszenie-wiedza-repo-persony.md, step 1).

  # in a hook's __main__ block, before main():
  from hook_timing import track; track()
  python3 .claude/hooks/hook_timing.py --summary [--days 7]   # slow hooks, one line for `tf doctor` (empty when none)
  python3 .claude/hooks/hook_timing.py --report  [--days 7]   # every hook: calls, p95, max

`track()` wraps stdin, so it sees the hook JSON the hook itself reads, and at process exit appends one line to
`<project>/.tf/logs/hook-timings.jsonl`: time, hook (the script name), event, tool (PreToolUse/PostToolUse) and the
duration in ms from `track()` to exit (the interpreter start before it is not counted). Nothing of the hook input
(commands, paths, prompts) goes to the log. A run without hook JSON on stdin (`--status`, a manual call) is not
recorded, and `track()` never reads stdin itself, so it never waits for it. The log has at most MAX_BYTES — after
exceeding it the newer half is kept. Errors of the log never reach the hook. Off: TF_HOOK_TIMING=0.
Standard library only.
"""
from __future__ import annotations

import atexit
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

MAX_BYTES = 1_000_000
LOG = Path(".tf") / "logs" / "hook-timings.jsonl"
SLOW_MS = 5_000       # a call this long is named by `tf doctor`
TOP = 5


def _log_path() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".") / LOG


class _Tee:
    """stdin that keeps a copy of what the hook reads (the hook JSON); everything else goes to the real stream."""

    def __init__(self, stream):
        self._stream = stream
        self.seen: list[str] = []

    def read(self, *args):
        data = self._stream.read(*args)
        self.seen.append(data)
        return data

    def readline(self, *args):
        data = self._stream.readline(*args)
        self.seen.append(data)
        return data

    def __iter__(self):
        for line in self._stream:
            self.seen.append(line)
            yield line

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _append(entry: dict) -> None:
    p = _log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if p.stat().st_size > MAX_BYTES:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        keep, size = [], 0
        for line in reversed(lines):
            size += len(line.encode("utf-8")) + 1
            if size > MAX_BYTES // 2:
                break
            keep.append(line)
        p.write_text("\n".join(reversed(keep)) + "\n", encoding="utf-8")


def _finish(hook: str, tee: _Tee, started: float, ts: float) -> None:
    try:
        ms = int((time.perf_counter() - started) * 1000)
        data = json.loads("".join(tee.seen))
        if not isinstance(data, dict) or not data.get("hook_event_name"):
            return None
        entry = {"ts": round(ts, 3), "hook": hook[:40], "event": str(data["hook_event_name"])[:30], "ms": ms}
        if data.get("tool_name"):
            entry["tool"] = str(data["tool_name"])[:40]
        _append(entry)
    except Exception:  # noqa: BLE001 — the timing log must never break or slow down the hook's result
        return None


def track(hook: str | None = None) -> None:
    """Start timing this hook process; the entry is written at exit. Never raises."""
    try:
        if os.environ.get("TF_HOOK_TIMING", "1") == "0":
            return None
        name = hook or Path(sys.argv[0]).stem
        tee = _Tee(sys.stdin)
        sys.stdin = tee
        atexit.register(_finish, name, tee, time.perf_counter(), time.time())
    except Exception:  # noqa: BLE001
        return None


def _load(days: int) -> dict[tuple[str, str], list[int]]:
    p = _log_path()
    out: dict[tuple[str, str], list[int]] = defaultdict(list)
    if not p.is_file():
        return out
    since = time.time() - days * 86400
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
            if isinstance(e, dict) and float(e.get("ts", 0)) >= since:
                out[(str(e.get("hook")), str(e.get("event")))].append(int(e.get("ms", 0)))
        except (ValueError, TypeError):
            continue
    return out


def _p95(values: list[int]) -> int:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]


def _secs(ms: int) -> str:
    if ms < 1_000:
        return f"{ms} ms"
    return f"{ms / 1000:.0f} s" if ms >= 10_000 else f"{ms / 1000:.1f} s"


def summary(days: int = 7) -> str:
    """One line for `tf doctor`: hooks with a call of SLOW_MS or more in the window, slowest first; else ""."""
    slow = [(max(v), k, v) for k, v in _load(days).items() if max(v) >= SLOW_MS]
    if not slow:
        return ""
    slow.sort(reverse=True)
    top = "; ".join(f"{hook} ({event}) max {_secs(mx)}, p95 {_secs(_p95(v))}, slow ×{sum(x >= SLOW_MS for x in v)}"
                    f"/{len(v)}" for mx, (hook, event), v in slow[:TOP])
    return (f"⚠ slow hooks in the last {days} days (the session waits for them): {top}. "
            f"All hooks: python3 .claude/hooks/hook_timing.py --report; log: {LOG.as_posix()}")


def report(days: int = 7) -> str:
    """Every hook and event in the window: calls, p95, max — slowest first."""
    rows = sorted(((max(v), k, v) for k, v in _load(days).items()), reverse=True)
    if not rows:
        return f"No hook timings in the last {days} days ({LOG.as_posix()})."
    lines = [f"Hook timings, last {days} days (from track() to exit; the interpreter start is not counted):"]
    lines += [f"  {hook} ({event}): ×{len(v)}, p95 {_secs(_p95(v))}, max {_secs(mx)}" for mx, (hook, event), v in rows]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know „⚠”, „×” — always UTF-8
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    days = 7
    if "--days" in argv and argv.index("--days") + 1 < len(argv):
        try:
            days = int(argv[argv.index("--days") + 1])
        except ValueError:
            days = 7
    if "--summary" in argv:
        text = summary(days)
        if text:
            print(text)
        return 0
    if "--report" in argv:
        print(report(days))
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

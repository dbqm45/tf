#!/usr/bin/env python3
"""
Stop / SessionEnd: sends the queued run events to DI Suite (`.tf/factory/suite_events.py flush`, plan
docs/plans/2026-12-01-suite-etap-1.md). Silent and immediate when nothing is queued or nothing is configured; an
unreachable Suite keeps the queue for the next time. Never blocks the session: exit 0, errors to the hook error log.
Disable: TF_SUITE_FLUSH=0. Standard library only.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record as record_error
except ImportError:  # an older install without the error log
    def record_error(hook: str, exc: BaseException) -> None:
        return None


def main() -> int:
    if os.environ.get("TF_SUITE_FLUSH", "1") == "0":
        return 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    if not any((root / ".tf" / "outbox").glob("*.json")):
        return 0
    engine = root / ".tf" / "factory" / "suite_events.py"
    if not engine.is_file():
        return 0
    spec = importlib.util.spec_from_file_location("tf_suite_events", engine)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.flush(root, dict(os.environ))
    return 0


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    try:
        sys.stdin.read()
        main()
    except Exception as e:  # noqa: BLE001 — the view never breaks the session
        record_error("suite_flush", e)
    sys.exit(0)

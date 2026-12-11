#!/usr/bin/env python3
"""
Stop / SubagentStop: quality gate — a turn does not end with a red build and tests ("the prompt asks, the hook enforces").

Works only with the project configuration `.claude/quality-gate.json` (the factory does not know the project's commands):
  {"command": "npm test", "related": "npx jest --findRelatedTests {files}", "watch": ["src/", "test/"],
   "timeout": 600, "max_blocks": 3}
- `command` — build and tests (a string or an argument list, no shell), run under the test_lock.py lock;
- `related` — optional: the tests related to the changed files only (a string or an argument list, no shell). The token
  `{files}` expands into the changed files as separate arguments; `{files,}` inside a token is replaced with the files joined
  with commas; `{dirs}` gives the directories of the changed source files. The factory knows no test tool: the command
  for the project's stack is chosen in the project (the /tf-task loop proposes one). A placeholder that gives nothing → the
  full `command`. With `related` the gate runs
  it instead of `command` — in a big repository (an Nx monorepo) the whole suite on every turn is the bottleneck. The
  changed files are the ones the fingerprint sees (changed relative to HEAD and new, within `watch`) that still exist;
  when only deletions remain or there are more than RELATED_MAX files, the gate runs the full `command`;
- `related_decision` — who worked `related` out, when and why (`run_state.py gate-related`), or `state: not-found` with
  the reason: the loop does not search again and `--status` shows a ⚠;
- `watch` — paths whose change triggers the gate (default: the whole repository);
- `timeout` — seconds; exceeding it is a red result (the lock wait and the run together stay within HOOK_BUDGET, below
  the hook timeout in settings.json, so Claude Code never kills the gate and leaves the tests running);
- `max_blocks` — after this many blocks of the same code state the gate lets it through with a message for the human (protection
  against a loop, default 3);
- `stop_wait` — seconds the end of a turn waits for the tests (default 120). The tests run in a detached runner
  (`--run-bg`); when they take longer, the turn ends with a message, they go on in the background and the next end of
  a turn takes their result (a red one blocks then) — the session no longer hangs for the whole suite;
- `subagent` — what the end of a subagent (SubagentStop) runs: `off` (the default: nothing — the end of the turn
  checks; parallel subagents used to queue on the test lock and hold the turn), `related` (only `related`, nothing
  without it) or `full` (as at the end of a turn).
The command runs only when code in `watch` changed relative to HEAD (a fingerprint of the diff and new files); after a green
run the same fingerprint does not run the tests a second time. A deliberately red batch (TDD, test before code): the file
`.claude/quality-gate.expected-red` with a reason — the gate lets it through; delete it after the batch. `QG_GATE_DISABLE=1` disables
the gate (e.g. in `.claude/settings.local.json`). State: `.tf/logs/quality-gate.json`; every run (time, duration, result)
is appended to `.tf/logs/quality-gate-runs.jsonl` — the /tf-task run report sums it. Standard library only.
During an active /tf-task run (`.tf/runs/<KEY>/run.json` with a stage other than done/closed, updated within the last
6 hours) the gate does not run the full `command`: the loop's `verify` evidence is required before a slice is done and
before the PR, so tests after every turn and subagent only repeat it: the gate skips with one `ℹ` note per code state,
`related` or not. Outside a run nothing changes. Changes only in `.tf/`, `.claude/` or `docs/project/changes/` (the factory's
and the agent's own files, e.g. `related` written into the gate config) are not code and run nothing.
Nor does a change made only of documentation (`*.md`, `docs/`) or configuration dotfiles (`.npmrc`,
`.editorconfig`, `.github/…`): no test sees it, so it runs nothing (one `ℹ` note per state).
The agent gets long command output as its beginning and end; the whole of the last run is in
`.tf/logs/quality-gate-output.txt`. The background run's state: `.tf/logs/quality-gate-bg.json` (code fingerprint,
command, start, result); a result is used once and only for the same code state — changed code runs the tests again.

A green full `command` whose output says it ran 0 tests (`zero_tests`: unittest, mocha, `node --test`, jest/vitest with
passWithNoTests, Go `[no test files]`) is not recorded as green: one warning per code state, never a block (a project
without tests yet would otherwise be stopped every turn). A `related` run of 0 tests is normal and gives no warning.

`--self-test` checks that the gate can go red at all (a gate never red proves nothing — plan 2026-12-11, point 13): it
lays a probe next to a tracked test file of the most common known form (`probe_plan`), with the same naming, whose
import fails with the marker TF_GATE_PROBE, runs `command` (and `related` with the probe as the changed file) under the
test lock and removes the probe in `finally`. Red with the marker or the probe's name in the output → ok (exit 0);
green → failed (exit 1; 0 tests says so); red without them, or no test file in a known form → inconclusive (exit 2).
The gate state is not touched; the result goes to `.tf/logs/quality-gate-selftest.json` and `--status` reports it
(never / ok with the date / a failure, which is its own state `self-test-failed`; a result for another command counts
as never run).

  python3 .claude/hooks/quality_gate.py --status [--quiet-ok]   # whether the gate works and why not (tf doctor, session start)
  python3 .claude/hooks/quality_gate.py --self-test             # whether the gate can go red (a probe test)
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

for _stream in (sys.stdin, sys.stdout, sys.stderr):  # Windows: strona kodowa (cp1250) ≠ UTF-8 Claude Code
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

HERE = Path(__file__).resolve().parent
HEAD, TAIL = 1000, 2000   # this many characters of the output start and end go to the agent
OUTPUT = "quality-gate-output.txt"
RELATED_MAX = 200   # more changed files than this: the full command (Windows limits a command line to ~32k characters)


def clip(out: str, saved: str) -> str:
    """Output for the agent: short in full, long as a beginning and end with a note of how much was omitted and where
    the whole is. The first error is often at the start of the log and the summary at the end — the end alone loses the cause."""
    if len(out) <= HEAD + TAIL:
        return out
    return (out[:HEAD] + f"\n… [skipped {len(out) - HEAD - TAIL} characters; full output: {saved}] …\n" + out[-TAIL:])


def save_output(root: Path, name: str, out: str) -> str:
    """Saves the full output of the last run in .tf/logs/ and returns the relative path (a write error does not interrupt)."""
    rel = f".tf/logs/{name}"
    try:
        (root / ".tf" / "logs").mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(out, encoding="utf-8")
    except OSError:
        pass
    return rel


def _lock():
    spec = importlib.util.spec_from_file_location("test_lock", HERE / "test_lock.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(root: Path, *args: str) -> bytes:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=30)
    return r.stdout if r.returncode == 0 else b""


# Not project code: task files written by `tf task`, the factory's own files (.tf/: engine, runs, logs, config) and the
# agent's configuration (.claude/: the gate config `related` is written into, settings, hooks). A change there alone runs
# no tests — in a monorepo a root config file would otherwise make "affected" mean every project.
NOT_CODE = ("docs/project/changes", ".tf", ".claude")


def scope(watch: list[str]) -> list[str]:
    return ["--", *(watch or ["."]), *(f":(exclude){p}" for p in NOT_CODE)]


def fingerprint(root: Path, watch: list[str]) -> str | None:
    """Fingerprint of changes in `watch` relative to HEAD; None when nothing changed. Task files (`docs/project/changes/`,
    written by `tf task` after each step) are not a code change and do not trigger the gate."""
    paths = scope(watch)
    diff = git(root, "diff", "HEAD", "--binary", *paths)
    new = git(root, "ls-files", "--others", "--exclude-standard", *paths).decode(errors="replace").split()
    if not diff and not new:
        return None
    h = hashlib.sha256(diff)
    for rel in sorted(new):
        p = root / rel
        h.update(rel.encode())
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


def changed_files(root: Path, watch: list[str]) -> list[str]:
    """The files the fingerprint sees (changed relative to HEAD and new, within `watch`) that still exist, sorted."""
    paths = scope(watch)
    # --relative: paths relative to the project directory, which may lie below the repository root (a monorepo package)
    names = (git(root, "diff", "HEAD", "--relative", "--name-only", "-z", *paths)
             + git(root, "ls-files", "--others", "--exclude-standard", "-z", *paths)).decode(errors="replace")
    return sorted({n for n in names.split("\0") if n and (root / n).is_file()})


DOC_EXT = {".md", ".markdown", ".rst", ".adoc", ".txt"}


def not_code(name: str) -> bool:
    """A change that no test can see: documentation (`*.md`, `docs/`) or a configuration dotfile (`.npmrc`,
    `.editorconfig`, `.gitignore`, a file under `.github/`). Anything else counts as code — a template, a style, a build
    file — so the gate keeps running for it."""
    parts = name.replace("\\", "/").split("/")
    return (Path(name).suffix.lower() in DOC_EXT or parts[0] == "docs"
            or any(p.startswith(".") and p not in (".", "..") for p in parts))


def only_not_code(root: Path, watch: list[str]) -> bool:
    """True when every changed path (deleted ones included) is documentation or a dotfile."""
    paths = scope(watch)
    names = (git(root, "diff", "HEAD", "--relative", "--name-only", "-z", *paths)
             + git(root, "ls-files", "--others", "--exclude-standard", "-z", *paths)).decode(errors="replace")
    found = [n for n in names.split("\0") if n]
    return bool(found) and all(not_code(n) for n in found)


CODE_EXT = {".py", ".go", ".rs", ".java", ".kt", ".cs", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".rb", ".php", ".swift",
            ".c", ".cc", ".cpp", ".h", ".hpp", ".scala", ".ex", ".exs", ".dart", ".vue", ".svelte"}
PLACEHOLDER = re.compile(r"\{(files|tests|dirs)(,?)\}")
# runners that execute every file they get as a test file (node --test, pytest a.py): `{files}` would run source and
# page files as tests (tf stress r11 EDGE-004), so for them `{files}` means `{tests}`
EXECUTES_FILES = re.compile(r"^(node\s+(--\S+\s+)*--test|deno\s+test|bun\s+test|python3?\s+-m\s+pytest|pytest)\b")
# a test file by its name, the same patterns as the criteria trace (trace_check.py) and run_state.py
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/|\.(test|spec)\.|(^|/)test_[^/]*\.py$|_test\.(py|go)$|"
                       r"(Test|Tests)\.(java|cs)$")


def placeholder_values(root: Path | None, files: list[str], kind: str) -> list[str]:
    """`files` — the changed files; `tests` — the changed files that are tests by their name; `dirs` — the directories of the changed source files (`./pkg/a`; `.` for the root).
    Nothing here knows a test tool: the project's command (chosen for its stack) decides what to do with them."""
    if kind == "files":
        return files
    if kind == "tests":   # for a runner that executes the files it is given (node --test, pytest <file>)
        return [f for f in files if TEST_FILE.search(f) and Path(f).suffix in CODE_EXT]
    return sorted({("./" + Path(f).parent.as_posix()) if Path(f).parent.as_posix() != "." else "."
                   for f in files if Path(f).suffix in CODE_EXT})


def expand_related(template, files: list[str], root: Path | None = None) -> list[str] | None:
    """argv of the `related` command. A token that is exactly `{files}` or `{dirs}` becomes separate arguments; with a
    comma (`{files,}`) or inside a longer token — the values joined with commas (spaces without the comma). None when a
    placeholder gives nothing (e.g. only non-code files changed for `{dirs}`) — then the full command runs. No shell."""
    argv, cache = [], {}

    def values(kind: str) -> list[str]:
        if kind not in cache:
            cache[kind] = placeholder_values(root, files, kind)
        return cache[kind]

    tokens = shlex.split(template) if isinstance(template, str) else [str(t) for t in template]
    if EXECUTES_FILES.search(" ".join(tokens)):   # an older `node --test {files}`: such a runner gets the test files only
        tokens = [re.sub(r"\{files(,?)\}", r"{tests\1}", t) for t in tokens]
    for token in tokens:
        m = PLACEHOLDER.fullmatch(token)
        if m and not m.group(2):
            if not values(m.group(1)):
                return None
            argv.extend(values(m.group(1)))
            continue
        for m in PLACEHOLDER.finditer(token):
            if not values(m.group(1)):
                return None
        argv.append(PLACEHOLDER.sub(lambda m: ("," if m.group(2) else " ").join(values(m.group(1))), token))
    return argv


def related_command(root: Path, cfg: dict) -> list[str] | None:
    """`related` with the changed files; None when it is not set or there is nothing (or too much) to give it."""
    related = cfg.get("related")
    if not related:
        return None
    files = changed_files(root, list(cfg.get("watch") or []))
    return expand_related(related, files, root) if files and len(files) <= RELATED_MAX else None


def gate_command(root: Path, cfg: dict) -> list[str] | str:
    """What the gate runs: `related` with the changed files when it is set and there are files to give it, else `command`."""
    return related_command(root, cfg) or cfg["command"]


ACTIVE_HOURS = 6   # a /tf-task run updated within this many hours counts as active
DONE_STAGES = ("done", "closed")


def active_run(root: Path, now: float | None = None) -> str | None:
    """The key of an active /tf-task run: `.tf/runs/<KEY>/run.json` with a stage other than done/closed, updated within the
    last ACTIVE_HOURS hours (the file's time). None — no run, the gate works as always."""
    now = time.time() if now is None else now
    best = None
    for f in (root / ".tf" / "runs").glob("*/run.json"):
        try:
            meta = json.loads(f.read_text(encoding="utf-8"))
            age = now - f.stat().st_mtime
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict) and meta.get("stage") not in DONE_STAGES and age <= ACTIVE_HOURS * 3600:
            if best is None or age < best[0]:
                best = (age, str(meta.get("key") or f.parent.name))
    return best[1] if best else None


HOOK_BUDGET = 870   # seconds: below the 900 s timeout of this hook in settings.json (Stop, SubagentStop)


def budget(timeout: float, lock_wait: float) -> tuple[float, float]:
    """(lock wait, test timeout) that together stay within HOOK_BUDGET. Claude Code kills a hook past its timeout and
    the tests (their own process group) would go on running orphaned; a run cut by the budget is a red result."""
    timeout = max(1.0, min(float(timeout), HOOK_BUDGET - 1.0))
    return max(0.0, min(float(lock_wait), HOOK_BUDGET - 1.0 - timeout)), timeout


def lock_wait() -> float:
    try:
        return float(os.environ.get("QG_LOCK_WAIT", "900"))
    except ValueError:
        return 900.0


RUNS_LOG = "quality-gate-runs.jsonl"   # one line per gate run: time, duration, result (the run report sums it)


def log_run(root: Path, cmd, ok: bool, seconds: float, related: bool) -> None:
    try:
        (root / ".tf" / "logs").mkdir(parents=True, exist_ok=True)
        row = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "duration_s": round(seconds, 1), "ok": ok,
               "related": related, "command": shown(cmd)}
        with (root / ".tf" / "logs" / RUNS_LOG).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def shown(cmd) -> str:
    """A command for a message: a string as it is, an argument list joined (shortened when very long)."""
    text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
    return text if len(text) <= 300 else text[:300] + " …"


def save_state(path: Path, state: dict) -> bool:
    """Writes the gate state; False when it cannot (an unwritable .tf/logs) — the verdict stands without it."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
        return True
    except OSError:
        return False


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# Outputs of runners that found no tests and still passed; a count above zero anywhere means tests did run.
ZERO = re.compile(r"\bRan 0 tests\b|^\s*0 passing\b|^# tests 0\b|No tests found|No test files found|no tests ran"
                  r"|\[no test files\]", re.I | re.M)
SOME = re.compile(r"\bRan [1-9]\d* tests?\b|\b[1-9]\d* (?:passed|passing|failed|failing)\b|^# tests [1-9]"
                  r"|^ok\s+\S|^--- PASS|\brunning [1-9]\d* tests?\b|Tests:\s+.*\b[1-9]\d* (?:passed|total)", re.I | re.M)


def zero_tests(out: str) -> bool:
    """Whether a passing output says that no test ran (conservative: any count of tests above zero → False)."""
    return bool(out and ZERO.search(out) and not SOME.search(out))


def run(root: Path, cmd, timeout: float, output: str = OUTPUT) -> tuple[bool | None, str]:
    """(green?, output trimmed to the beginning and end); None = the test lock is busy. Full output: .tf/logs/."""
    lock = _lock()
    split = getattr(lock, "split_command", shlex.split)   # Windows: a backslash is a path separator, not an escape
    argv = split(cmd) if isinstance(cmd, str) else list(map(str, cmd))
    argv = lock.resolve(argv) if hasattr(lock, "resolve") else argv   # Windows: `npx` → `npx.cmd`
    wait, timeout = budget(timeout, lock_wait())
    with lock.held(root, wait) as ok:
        if not ok:
            return None, ""
        try:
            proc = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    errors="replace", start_new_session=os.name != "nt",
                                    env={**os.environ, "TF_TEST_LOCK_HELD": "1"})
        except OSError as e:   # the program was not found: an error, never a pass
            return False, (f"the command could not start: `{argv[0] if argv else cmd}` ({e.__class__.__name__}: {e}) "
                           "— fix the command in .claude/quality-gate.json")
        try:
            out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (OSError, AttributeError):
                proc.kill()
            out, _ = proc.communicate()
            saved = save_output(root, output, out or "")
            return False, f"time limit of {timeout:g} s exceeded\n" + clip(out or "", saved)
    saved = save_output(root, output, out or "")
    return proc.returncode == 0, clip(out or "", saved)


BG = "quality-gate-bg.json"   # the background run: {fp, cmd, related, timeout, started, done, ok, tail, used}
STOP_WAIT = 120               # seconds the end of a turn waits for the tests by default
BG_LOCK_WAIT = 300            # seconds the background runner waits for a busy test lock (QG_LOCK_WAIT overrides)


def bg_path(root: Path) -> Path:
    return root / ".tf" / "logs" / BG


def stop_wait(cfg: dict) -> float:
    try:
        return max(0.0, min(float(cfg.get("stop_wait", STOP_WAIT)), HOOK_BUDGET - 10.0))
    except (TypeError, ValueError):
        return float(STOP_WAIT)


def bg_stale(bg: dict, now: float | None = None) -> bool:
    """A run that should long have finished (the runner died): its state is not waited for."""
    now = time.time() if now is None else now
    try:
        limit = float(bg.get("timeout", 600)) + BG_LOCK_WAIT + 60
        return now - float(bg.get("started", 0)) > limit
    except (TypeError, ValueError):
        return True


def start_runner(root: Path, fp: str, cmd, related: bool, timeout: float) -> bool:
    """Starts the detached runner for this code state. Its stdin, stdout and stderr are not the hook's: Claude Code
    waits for the hook's pipes to close, so a child holding them would hold the session as before."""
    if not save_state(bg_path(root), {"fp": fp, "cmd": cmd, "related": related, "timeout": timeout,
                                      "started": time.time(), "done": False}):
        return False
    kwargs = {"start_new_session": True} if os.name != "nt" else \
        {"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    try:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--run-bg"], cwd=root,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**os.environ, "CLAUDE_PROJECT_DIR": str(root),
                              "QG_LOCK_WAIT": os.environ.get("QG_LOCK_WAIT", str(BG_LOCK_WAIT))}, **kwargs)
    except OSError:
        return False
    return True


def run_bg(root: Path) -> int:
    """`--run-bg`: runs the tests of the recorded code state and records the result — only while that state is still
    the recorded one (a newer start replaced it: its own runner records). ok None = the test lock stayed busy."""
    bg = load_state(bg_path(root))
    if not bg.get("fp") or bg.get("done"):
        return 0
    started = time.monotonic()
    ok, tail = run(root, bg.get("cmd"), float(bg.get("timeout", 600)))
    seconds = time.monotonic() - started
    if ok is not None:
        log_run(root, bg.get("cmd"), ok, seconds, bool(bg.get("related")))
    now = load_state(bg_path(root))
    if now.get("fp") == bg["fp"] and now.get("started") == bg.get("started") and not now.get("done"):
        save_state(bg_path(root), {**now, "done": True, "ok": ok, "tail": tail, "duration_s": round(seconds, 1)})
    return 0


def await_result(root: Path, fp: str, wait: float) -> dict | None:
    """The finished, unused background result for `fp`, waiting at most `wait` seconds; None while it still runs."""
    end = time.monotonic() + wait
    while True:
        bg = load_state(bg_path(root))
        if bg.get("fp") == fp and bg.get("done") and not bg.get("used"):
            save_state(bg_path(root), {**bg, "used": True})
            return bg
        if bg.get("fp") != fp or time.monotonic() >= end:
            return None
        time.sleep(0.2)


def tested(root: Path, fp: str, cmd, related: bool, cfg: dict) -> tuple[bool | None | str, str]:
    """(result, output) for this code state: True/False, None (the test lock was busy), "pending" (still running in the
    background after `stop_wait`). Reuses a finished result once, waits for a run of the same state, else starts one."""
    bg = load_state(bg_path(root))
    same = bg.get("fp") == fp
    fresh_result = same and bg.get("done") and not bg.get("used")
    running = same and not bg.get("done") and not bg_stale(bg)
    if not fresh_result and not running:
        if not start_runner(root, fp, cmd, related, float(cfg.get("timeout", 600))):
            return run(root, cmd, float(cfg.get("timeout", 600)))   # no runner (unwritable .tf/logs): in the hook
    got = await_result(root, fp, stop_wait(cfg))
    if got is None:
        return "pending", ""
    return got.get("ok"), got.get("tail") or ""


def decide(root: Path, data: dict) -> dict | None:
    if os.environ.get("QG_GATE_DISABLE") == "1":
        return None
    cfg_path = root / ".claude" / "quality-gate.json"
    if not cfg_path.is_file():
        return None
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    if not cfg.get("command"):
        return None
    fp = fingerprint(root, list(cfg.get("watch") or []))
    if fp is None:
        return None
    state_path = root / ".tf" / "logs" / "quality-gate.json"
    state = load_state(state_path)
    if state.get("green") == fp:
        return None
    marker = root / ".claude" / "quality-gate.expected-red"
    if marker.is_file():
        print(f"quality gate: a declared red batch — {marker.read_text(encoding='utf-8').strip()[:200]}",
              file=sys.stderr)
        return None
    max_blocks = int(cfg.get("max_blocks", 3))
    red = state.get("red") or {}
    if red.get("fp") == fp and red.get("count", 0) >= max_blocks:
        return {"systemMessage": f"Quality gate: the tests are still red after {max_blocks} attempts on the same state of "
                                 f"the code — letting it through, the decision is a human's (`{shown(cfg['command'])}`)."}
    if only_not_code(root, list(cfg.get("watch") or [])):
        # e.g. the human edited .npmrc or a README: no test sees it, so the whole suite after every turn is only waiting
        if state.get("doc_skip") != fp:
            print("ℹ quality gate: only documentation or configuration dotfiles changed — no tests run", file=sys.stderr)
            save_state(state_path, {**state, "doc_skip": fp})
        return None
    task = active_run(root)
    if task:
        # A /tf-task run verifies every slice itself (`verify` evidence, reused while the files are unchanged, is required
        # before done and the PR): tests after every turn and every subagent would only repeat that work and make the
        # human wait on "running stop hooks". One short note per code state, not per turn of the same state.
        if state.get("task_skip") != fp:
            print(f"ℹ quality gate: the /tf-task run {task} is active — the tests are left to its `verify`",
                  file=sys.stderr)
            save_state(state_path, {**state, "task_skip": fp})
        return None
    related = related_command(root, cfg)
    if data.get("hook_event_name") == "SubagentStop":
        mode = str(cfg.get("subagent", "off"))
        if mode == "off" or (mode == "related" and not related):
            # parallel subagents each ran the tests and queued on the lock while the turn waited (plan 2026-12-09)
            if state.get("sub_skip") != fp:
                print("ℹ quality gate: no tests at the end of a subagent (`subagent` in .claude/quality-gate.json: "
                      f"{mode}) — the end of the turn checks", file=sys.stderr)
                save_state(state_path, {**state, "sub_skip": fp})
            return None
    cmd = related or cfg["command"]
    ok, tail = tested(root, fp, cmd, bool(related), cfg)
    if ok == "pending":
        return {"systemMessage": f"Quality gate: the tests (`{shown(cmd)}`) take longer than {stop_wait(cfg):g} s — "
                                 "they go on in the background and the next end of a turn checks their result "
                                 f"(`stop_wait` in .claude/quality-gate.json; output: .tf/logs/{OUTPUT})."}
    if ok is None:
        print("quality gate: other tests of this repository are running (the lock is taken) — skipping", file=sys.stderr)
        return None
    if ok and not related and zero_tests(tail):
        # A command that runs nothing passes forever: not green, but no block (a project may have no tests yet).
        if state.get("zero_warn") != fp:
            save_state(state_path, {**state, "zero_warn": fp})
            return {"systemMessage": f"Quality gate: `{shown(cmd)}` passed but ran 0 tests — the gate checks nothing. "
                                     "Fix `command` in .claude/quality-gate.json (path, filter) or add the first test; "
                                     "`python3 .claude/hooks/quality_gate.py --self-test` checks that it can go red."}
        return None
    if ok:
        save_state(state_path, {"green": fp})
        return None
    count = red.get("count", 0) + 1 if red.get("fp") == fp else 1
    if not save_state(state_path, {"green": state.get("green"), "red": {"fp": fp, "count": count}}) \
            and data.get("stop_hook_active"):
        # Without a saved counter max_blocks cannot end a loop: on a repeated stop the human decides.
        return {"systemMessage": f"Quality gate: `{shown(cmd)}` does not pass, and the gate cannot save its state "
                                 f"({state_path.parent.as_posix()} is not writable) — letting it through, the decision is "
                                 "a human's."}
    who = "the subagent" if data.get("hook_event_name") == "SubagentStop" else "the turn"
    return {"decision": "block",
            "reason": f"Quality gate: `{shown(cmd)}` does not pass — fix it before ending {who} "
                      f"(attempt {count}/{max_blocks}). If the red test is intended (TDD), write the reason in "
                      f".claude/quality-gate.expected-red.\n--- output (full: .tf/logs/{OUTPUT}) ---\n{tail}"}


OFF = "The factory will not block red tests."
SELFTEST = "quality-gate-selftest.json"
PROBE_MARK = "TF_GATE_PROBE"
PROBE_MSG = f"{PROBE_MARK}: a probe of the quality gate self-test - this failure is expected"
JS_EXT = ("js", "jsx", "mjs", "cjs", "ts", "tsx", "mts", "cts")
# (form, test for a file name, probe name in its directory). The order breaks ties between equally common forms.
FORMS = (
    ("test_*.py", lambda n: n.startswith("test_") and n.endswith(".py"), lambda n: "test_tf_gate_probe.py"),
    ("*_test.py", lambda n: n.endswith("_test.py"), lambda n: "tf_gate_probe_test.py"),
    ("*.test|spec.js/ts", lambda n: bool(re.fullmatch(r"[^/]+\.(?:test|spec)\.(?:" + "|".join(JS_EXT) + ")", n)),
     lambda n: "tf-gate-probe." + n.split(".", 1)[1] if n.count(".") == 2 else
     "tf-gate-probe." + ".".join(n.split(".")[-2:])),
    ("*_test.go", lambda n: n.endswith("_test.go"), lambda n: "tf_gate_probe_test.go"),
    ("*_spec.rb", lambda n: n.endswith("_spec.rb"), lambda n: "tf_gate_probe_spec.rb"),
)


def probe_body(name: str, sibling_text: str = "") -> str:
    """A probe whose import fails with the marker — the same in every runner of the language."""
    ext = name.rsplit(".", 1)[-1]
    if ext == "py":
        return f"raise AssertionError({PROBE_MSG!r})\n"
    if ext == "go":
        m = re.search(r"^package\s+(\w+)", sibling_text, re.M)
        return f"package {m.group(1) if m else 'main'}\n\nfunc init() {{ panic({json.dumps(PROBE_MSG)}) }}\n"
    if ext == "rb":
        return f"raise {json.dumps(PROBE_MSG)}\n"
    module = "export {};\n" if ext in ("ts", "tsx", "mts", "cts") else ""   # TS isolatedModules: not a global script
    return f"{module}throw new Error({json.dumps(PROBE_MSG)});\n"


def probe_plan(files: list[str], read=None) -> tuple[str, str] | None:
    """(probe path, content) next to a test file of the most common known form among `files`; None without one."""
    best = None
    for i, (_, match, name) in enumerate(FORMS):
        hits = sorted(f for f in files if match(f.rsplit("/", 1)[-1]) and "node_modules/" not in f)
        if hits and (best is None or len(hits) > len(best[1])):
            best = (i, hits)
    if best is None:
        return None
    sibling = best[1][0]
    folder = sibling.rsplit("/", 1)[0] + "/" if "/" in sibling else ""
    probe = folder + FORMS[best[0]][2](sibling.rsplit("/", 1)[-1])
    text = ""
    if probe.endswith(".go") and read is not None:
        try:
            text = read(sibling)
        except OSError:
            text = ""
    return probe, probe_body(probe, text)


def selftest_path(root: Path) -> Path:
    return root / ".tf" / "logs" / SELFTEST


def self_test(root: Path) -> tuple[int, str]:
    """`--self-test`: (exit code, message). 0 ok, 1 failed, 2 inconclusive; the result is recorded for `--status`."""
    state, text = gate_status(root, checked=False)
    if state not in ("on", "expected-red"):
        return 2, text
    cfg = json.loads((root / ".claude" / "quality-gate.json").read_text(encoding="utf-8"))
    command = cfg["command"] if isinstance(cfg["command"], str) else " ".join(map(str, cfg["command"]))

    def done(code: int, result: str, reason: str, probe: str = "") -> tuple[int, str]:
        save_state(selftest_path(root), {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "result": result, "reason": reason,
                                         "command": command, "probe": probe})
        mark = {"ok": "✓", "failed": "✗"}.get(result, "?")
        return code, f"{mark} quality gate self-test: {result} — {reason}"

    files = git(root, "ls-files").decode(errors="replace").splitlines()
    plan = probe_plan(files, read=lambda rel: (root / rel).read_text(encoding="utf-8", errors="replace"))
    if plan is None:
        return done(2, "inconclusive", "no tracked test file in a known form (test_*.py, *_test.py, *.test.ts, "
                                       "*.spec.js, *_test.go, *_spec.rb) — nothing to lay a probe next to")
    probe, body = plan
    path = root / probe
    if path.exists():
        return done(2, "inconclusive", f"{probe} already exists — not overwriting it", probe)
    timeout = float(cfg.get("timeout", 600))
    checks = [("command", cfg["command"])]
    if cfg.get("related"):
        argv = expand_related(cfg["related"], [probe], root)
        if argv:
            checks.append(("related", argv))
    try:
        path.write_text(body, encoding="utf-8")
        for label, cmd in checks:
            ok, out = run(root, cmd, timeout, output="quality-gate-selftest-output.txt")
            if ok is None:
                return done(2, "inconclusive", "the test lock is busy (other tests are running) — try again", probe)
            seen = PROBE_MARK in out or Path(probe).name in out
            if ok:
                why = ("it ran 0 tests" if zero_tests(out) else f"it stays green with the failing probe {probe}")
                return done(1, "failed", f"`{label}` (`{shown(cmd)}`) does not see a new test: {why} — fix it in "
                                         ".claude/quality-gate.json", probe)
            if not seen:
                return done(2, "inconclusive", f"`{label}` (`{shown(cmd)}`) is red, but the probe {probe} is not in its "
                                               "output — it is red for another reason; run it after fixing the tests "
                                               "(output: .tf/logs/quality-gate-selftest-output.txt)", probe)
    finally:
        for left in [path, *path.parent.glob(f"__pycache__/{path.stem}.*.pyc")]:   # Python's bytecode of the probe too
            try:
                left.unlink()
            except OSError:
                pass
    names = " and ".join(f"`{label}`" for label, _ in checks)
    return done(0, "ok", f"{names} went red on the probe {probe}", probe)


def selftest_note(root: Path, command: str) -> tuple[bool, str]:
    """(failed?, one sentence) about the last self-test of this command, for `--status`."""
    res = load_state(selftest_path(root))
    if not res or res.get("command") != command:
        return False, ("Self-test never run for this command: `python3 .claude/hooks/quality_gate.py --self-test` checks "
                       "that the gate can go red.")
    when = str(res.get("at", ""))[:10]
    if res.get("result") == "ok":
        return False, f"Self-test ok ({when}): the gate goes red on a failing test."
    if res.get("result") == "failed":
        return True, (f"⚠ Quality gate self-test failed ({when}): {res.get('reason', '')} Then: "
                      "python3 .claude/hooks/quality_gate.py --self-test")
    return False, f"Self-test inconclusive ({when}): {res.get('reason', '')}"


def _disabled_by(root: Path, env) -> str | None:
    """Where the QG_GATE_DISABLE=1 switch comes from: the session environment or the project settings file."""
    for name in ("settings.local.json", "settings.json"):
        try:
            cfg = json.loads((root / ".claude" / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if str((cfg.get("env") or {}).get("QG_GATE_DISABLE", "")) == "1":
            return f"in .claude/{name}"
    return "in the session environment" if env.get("QG_GATE_DISABLE") == "1" else None


def gate_status(root: Path, env=None, checked: bool = True) -> tuple[str, str]:
    """Gate state in plain language: (state, message). States: on, expected-red, disabled, no-config, invalid,
    no-command, self-test-failed (with `checked`: the last `--self-test` of this command failed). Runs nothing."""
    env = os.environ if env is None else env
    where = _disabled_by(root, env)
    if where:
        return "disabled", (f"⚠ Quality gate disabled by the variable QG_GATE_DISABLE=1 ({where}). {OFF} "
                            "To turn it on: remove this variable.")
    cfg_path = root / ".claude" / "quality-gate.json"
    hint = 'To turn it on: tf init --yes (it detects the test command) or write it in this file, e.g. {"command": "npm test"}.'
    if not cfg_path.is_file():
        return "no-config", f"⚠ Quality gate disabled: no .claude/quality-gate.json file. {OFF} {hint}"
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = None
    if not isinstance(cfg, dict):
        return "invalid", (f"⚠ Quality gate disabled: the file .claude/quality-gate.json is not valid JSON. "
                           f"{OFF} Fix the file.")
    if not cfg.get("command"):
        return "no-command", (f"⚠ Quality gate disabled: .claude/quality-gate.json lacks the \"command\" field. "
                              f"{OFF} {hint}")
    command = cfg["command"] if isinstance(cfg["command"], str) else " ".join(map(str, cfg["command"]))
    marker = root / ".claude" / "quality-gate.expected-red"
    if marker.is_file():
        try:
            reason = marker.read_text(encoding="utf-8").strip()[:200]
        except OSError:
            reason = ""
        return "expected-red", ("⚠ Quality gate lets red tests through: the file .claude/quality-gate.expected-red"
                                + (f" ({reason})" if reason else "") + ". Remove it when the batch is done.")
    state, text = _on_status(cfg, command)
    if not checked:
        return state, text
    failed, note = selftest_note(root, command)
    return ("self-test-failed", note + " " + text) if failed else (state, text + " " + note)


def _on_status(cfg: dict, command: str) -> tuple[str, str]:
    related = cfg.get("related")
    if related:
        related = related if isinstance(related, str) else " ".join(map(str, related))
        return "on", (f"✓ Quality gate on: `{related}` for the changed files (`related`), "
                      f"the full `{command}` when there are none to pass (only deletions) or too many.")
    decision = cfg.get("related_decision") if isinstance(cfg.get("related_decision"), dict) else {}
    if decision.get("state") == "not-found":
        return "on", (f"⚠ Quality gate on: `{command}` — the whole suite on every check; a narrow `related` command was not "
                      f"found ({decision.get('reason') or 'no reason'}, {decision.get('at') or 'no date'}). To retry: remove "
                      "`related_decision` from .claude/quality-gate.json; the next /tf-task run works it out.")
    return "on", (f"✓ Quality gate on: `{command}` — the whole suite on every check; for speed add `related` (only the "
                  "tests of the changed files, a command for this project's stack — the /tf-task loop works one out).")


def main() -> int:
    if "--run-bg" in sys.argv[1:]:   # the detached runner started by the hook (start_runner)
        return run_bg(Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve())
    if "--self-test" in sys.argv[1:]:   # whether the gate can go red: a probe test (plan 2026-12-11, point 13)
        code, text = self_test(Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve())
        print(text)
        return code
    if "--status" in sys.argv[1:]:   # tf doctor and session start: one sentence about the gate state, always exit 0
        state, text = gate_status(Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve())
        if state != "on" or "--quiet-ok" not in sys.argv[1:]:
            print(text)
        return 0
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    try:
        out = decide(root, data)
    except Exception as e:  # noqa: BLE001 — the gate must not break the session
        print(f"quality gate: error ({e}) — skipping", file=sys.stderr)
        return 0
    if out:
        print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    sys.exit(main())

#!/usr/bin/env python3
"""Unattended work (step H19): `tf work --once` takes one task that a human marked with the Auto mode
(`tf task mode <KEY> auto`), and runs it with the `/tf-task` loop in a separate worktree with a spending limit. It does not merge or deploy:
the result is a `story/<key>` branch with a PR or a STOP block in the task's worktree.

  tf work --once --budget <USD> [--key <KEY>] [--base <branch>] [--dry-run]
  tf work --drain --budget <USD> [--parallel N] [--max-total-usd <USD>] [--base <branch>] [--dry-run]
  tf work --drain --resume-after-reset [--max-wait-hours N] [--budget <USD>] [--parallel N] [--dry-run]
  tf work --prs --budget <USD> [--key <KEY>] [--dry-run]      tf work --prs --reset --key <KEY>

`--drain` takes the queue until it is empty: up to N tasks at a time (`--parallel`, default 1, at most 8), each run exactly
as `--once --key <KEY>` (its own worktree, lock, limits and journal entries) on its own slot. It stops starting runs when the spend of this
drain plus the next run's limit would pass `--max-total-usd`, when a run reports the account's usage limit, or after 3
failed runs in a row; runs already going finish. At the end: one summary (done, STOPs, failures, cost, time).
`--drain --dry-run` lists the queue with, per task, whether it qualifies for unattended work (core-async-delegation):
the done check (AC-n in spec.md), the scope (files in plan.md), a flag consent for production; `?` when the loop has not
written the specification or the plan yet; once per batch: reversible (a branch and a PR) and the secret-like
variables passed to the agent (`TF_WORK_ENV_ALLOW`, names only).
The account's limit is recorded in `.tf/work-limit.json` with its reset time when the message gives one (`…|<epoch>`,
`resets 3pm (Europe/Warsaw)`) and the drain's settings; `--drain --resume-after-reset` waits until then (+2 min, at most
`--max-wait-hours`, default 12) and drains with those settings and the rest of the whole-drain limit.

Slots: each run has a slot (0 for `--once`, 0…N-1 in a drain, given back when the run ends). The agent, `work.setup` and
`work.teardown` get `TF_SLOT`, `TF_PORT_BASE` (= `work.port_base` + slot × `work.port_step`, default 20000 and 100: the
run's ports are TF_PORT_BASE…TF_PORT_BASE+port_step-1) and `COMPOSE_PROJECT_NAME=tf-<key>`, so parallel runs do not share
a port, a database or a compose project. `work.setup` (an argv list, or a string split like a shell line, without a
shell) runs in the worktree before the agent, after the control files check: dependencies, ports, a database; it must be
idempotent (it runs again on a resumed task). A failed setup stops the run (exit code 2) before the agent. `work.teardown`
runs after the agent, also after a failed setup, and before a run that takes over a dead run's lock (with that run's
slot, recorded in the lock); a failed teardown is only a warning. Both get `work.setup_timeout_minutes` (default 15).

PR watch (`--prs`): a task at the `pr` stage (its worktree's task.json), in Auto mode, not a pdi cut (pdi runs that PR
loop), whose PR (`gh pr view story/<key>`) is open and has a red check (not a pending one), a conflict or comments it has
not seen (issue comments, reviews with a body or changes requested, review comments; without the `<!-- tf:pr-round -->`
marker of the factory's own answers) gets one round: `/tf-task <KEY> --auto --budget <USD> --pr-round` in its worktree
with the signals in `.tf/runs/<KEY>/pr-signals.json` (references/pr-round.md: every comment answered, never a merge).
A human's comment from outside the team (its author's association is not OWNER, MEMBER or COLLABORATOR, and the login is
neither in `work.trusted_authors` nor the `gh` user) goes to the file without its body (`trusted: false`), does not start
a round by itself and is printed for a human. A red check or a conflict counts again only on a new head commit. At most `work.pr_rounds` rounds (default 3) per task
and the task's total limit; then, and after 5 failed reads of the PR in a row, the watch of that task stops
(`event: pr_watch_stop`) until a human runs `tf work --prs --reset --key <KEY>`. State: `.tf/runs/<KEY>/pr-watch.json`.
The `TF_WORK_GH` variable replaces the `gh` command (tests). Run it from cron or after `--drain`; it never merges.

Before any task (also `--dry-run` and PR rounds) the loop's own check `security_scan.py scanner` runs: semgrep missing and no
human's decision `security.scanner off` → refusal (exit 2), because every slice scan would stop the paid run.
A task that can be taken: Auto mode, light or normal weight, stage before PR, not waiting for a human, no worktree yet
(resuming in an existing worktree only via `--key`) and not taken by another run (`.tf/locks/<KEY>.json`).
Trusted authors: an issue from a tracker whose Auto mode came from the work style (`task.default_mode`, `mode_by: style`)
and not from a human is taken only when its author (`origin.authors` in task.json, written by `run_report.py start
--from-tracker`) is in `work.trusted_authors` or it has a label from `work.trusted_labels` (case-insensitive); empty lists
take none, and an issue the script did not read has an unknown author. Not filtered: the human's `tf task mode <KEY> auto`
or `tf task start … --mode auto`, a pdi cut and a local `T-<date>-…` task.
A run that ends waiting for a human (`run.json` of the worktree at `needs`): `⏸ STOP <KEY>` with the reason, what is
needed and the question (the loop's `stop_messages.json`), the `stop` field of the `end` entry, a "waiting for you" list in
the drain's summary, and the text sent by the human's channel `TF_WORK_NOTIFY` (a command in their environment, split like
a shell line, without a shell; the text on stdin; never from config.yaml — it would arrive with someone else's PR).
Exit code: 0 — run finished, 2 — refusal, 3 — no task to take, other — the agent's code.
Agent: `claude -p "/tf-task <KEY> --auto --budget <USD>" --max-budget-usd <USD> --permission-mode <mode, default acceptEdits>
--permission-prompts none --output-format json --strict-mcp-config`, only with allowed environment variables; before the start
the files controlling the agent in the worktree must be the same as in the human's copy. The `TF_WORK_AGENT` variable replaces
the `claude` command (tests). Journal: `.tf/logs/work.jsonl`.

`--permission-prompts none` (Claude Code >= 2.1.259): a call that would wait on a permission prompt is denied instead, and the
run goes on; permission rules, the factory's hooks and the permission mode still decide first
(https://code.claude.com/docs/en/headless#turn-off-permission-prompts-in-unattended-runs).
Cost: `--output-format json` returns `total_cost_usd` (https://code.claude.com/docs/en/headless). The end entry records it as
`cost_usd` with `cost_source: "claude"`; without the field (an older CLI, a run that printed no JSON) the run's limit is
recorded instead, with `cost_source: "estimate"`. The task's total limit (`work.task_budget_usd`) sums these.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import math
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("PYTHONUTF8", "1")
for _stream in (sys.stdout, sys.stderr):  # Windows: the code page lacks “✓” — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

CHANGES = Path("docs") / "project" / "changes"
LOCKS = Path(".tf") / "locks"
WORKTREES = Path(".tf") / "worktrees"
LOG = Path(".tf") / "logs" / "work.jsonl"
MANIFEST = Path(".claude") / "factory-manifest.json"
OWN_CONFIG = Path(".tf") / "config"
OPEN_STAGES = ("intake", "spec", "plan", "implementation", "review")
DEFAULTS = {"budget_usd": 0, "task_budget_usd": 20, "permission_mode": "acceptEdits", "lock_hours": 6, "timeout_minutes": 180, "model": "", "model_by_weight": {},
            "port_base": 20000, "port_step": 100, "setup": "", "teardown": "", "setup_timeout_minutes": 15, "pr_rounds": 3,
            "trusted_authors": [], "trusted_labels": []}
# unattended, nobody answers a permission question: in -p mode a tool outside the allowed list is rejected.
# acceptEdits (default) accepts file edits in the working directory (worktree) — without it the loop cannot write code, because
# the factory settings do not allow Edit/Write (pilot 2026-11-15); dontAsk rejects edits too; broader modes are out
MODES = ("acceptEdits", "dontAsk", "plan")
COPY_PREFIXES = (".claude/", ".tf/factory/")   # from the manifest only factory files are copied
MAX_RUN_USD = 500
# files that control the agent (permissions, hooks, instructions, MCP servers): in the worktree they must be the same as in the
# human's copy — otherwise a task branch (e.g. from someone else's push) would run its own hook or instruction without asking
CONTROL_FILES = (".claude/settings.json", ".claude/settings.local.json", ".mcp.json", "CLAUDE.md", "CLAUDE.local.md",
                 "AGENTS.md", ".claude/CLAUDE.md", ".claude/rules", ".claude/output-styles", ".claude/hooks",
                 ".claude/agents", ".claude/skills", ".claude/commands", ".tf/factory", ".tf/config",
                 ".tf/plugin")   # factory mode (install --layout plugin): the plugin the agent loads
INSTRUCTION_NAMES = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md")     # also nested in project directories
# environment variables passed to the agent: system, proxy and certificates, Claude authentication; the rest (GitHub,
# cloud, database tokens) only from the human's list in the TF_WORK_ENV_ALLOW variable
ENV_ALLOW = {"PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LANGUAGE", "TERM", "TMPDIR", "TMP", "TEMP", "TZ",
             "PWD", "PYTHONUTF8", "PYTHONIOENCODING", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy",
             "http_proxy", "no_proxy", "ALL_PROXY", "all_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
             "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "GIT_SSL_CAINFO", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
             "ANTHROPIC_BASE_URL", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME",
             "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "APPDATA", "LOCALAPPDATA", "USERPROFILE",
             "HOMEDRIVE", "HOMEPATH", "PROGRAMFILES", "PROGRAMDATA", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
             "TF_WORK_AGENT"}
ENV_PREFIXES = ("LC_", "CLAUDE_CODE_", "ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_")   # without TF_: Terraform keeps secrets there
ENV_EXTRA = "TF_WORK_ENV_ALLOW"   # extra variables (e.g. GITHUB_TOKEN) are given by the human in their own environment, not the repository
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
LOCAL_KEY = re.compile(r"^T-[0-9]{8}-")   # a task a person created in the project, not an issue from a tracker


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def config(root: Path) -> dict:
    """The `work` section: engine ← organization (company overlay) ← project; without configuration — default values."""
    try:
        spec = importlib.util.spec_from_file_location("tf_packs_cfg", Path(__file__).resolve().with_name("packs.py"))
        packs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(packs)
        cfg = packs.load_yaml(Path(__file__).resolve().with_name("config.yaml"))
        for _label, layer in packs.config_layers(root)[1:]:   # organization (company overlay), then project
            cfg = packs.deep_merge(cfg, layer)
        section = cfg.get("work") if isinstance(cfg.get("work"), dict) else {}
    except Exception:  # noqa: BLE001 — no configuration means the default settings
        section = {}
    return {**DEFAULTS, **section}


def load_task(root: Path, key: str) -> dict | None:
    try:
        data = json.loads((root / CHANGES / key / "task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def waits_for_human(root: Path, key: str) -> bool:
    try:
        run = json.loads((root / ".tf" / "runs" / key / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not (isinstance(run, dict) and run.get("stage") == "needs"):
        return False
    # A plan waiting for approval (after `/tf-task … --plan`) is answered by the human setting the Auto mode: that is the
    # consent to unsupervised work (tf stress W2: otherwise the documented path deadlocks). The full weight still waits.
    if run.get("needs") == "plan":
        task = load_task(root, key) or {}
        if task.get("mode") == "auto" and task.get("mode_by") == "human" and task.get("weight") != "full":
            return False
    return True


def clean(text, limit: int = 120) -> str:
    return CONTROL.sub(" ", str(text or ""))[:limit]


def _name(x) -> str:
    """Case-insensitive only in ASCII: a non-ASCII identifier is compared exactly (a Kelvin sign "K" is not a "k")."""
    x = str(x).strip()
    return x.lower() if x.isascii() else x


def _names(value) -> set[str]:
    return {_name(x) for x in value if str(x).strip()} if isinstance(value, list) else set()


def untrusted_author(root: Path, task: dict, key: str) -> str | None:
    """An issue from a tracker in Auto mode that did not come from a human (the work style's default) is taken only from
    an author in `work.trusted_authors` or with a label in `work.trusted_labels`; empty lists take none. Not filtered: the
    human's `tf task mode <KEY> auto` (consent for this task), a pdi cut (approved at the gate), a local `T-…` task."""
    if task.get("mode_by") == "human" or task.get("change") or LOCAL_KEY.match(key):
        return None
    cfg = config(root)
    origin = task.get("origin") if isinstance(task.get("origin"), dict) else {}
    authors, labels = _names(origin.get("authors")), _names(origin.get("labels"))
    if authors & _names(cfg.get("trusted_authors")) or labels & _names(cfg.get("trusted_labels")):
        return None
    who = ", ".join(clean(a, 60) for a in sorted(authors)) if authors else "an unknown author (the script did not read the issue)"
    return (f"{key}: an issue by {who}, not in work.trusted_authors and without a label from work.trusted_labels — "
            f"Auto from the work style is not enough for unattended work. After reading the issue: tf task mode {key} auto")


def refusal(root: Path, task: dict, folder: str) -> str | None:
    """Why the task must not be taken unattended; None — allowed. The key is the task folder name, and the `key` field
    in task.json must match it (task.json comes from the repository, e.g. from someone else's PR)."""
    if not KEY.fullmatch(folder) or task.get("key") != folder:
        return f"{clean(folder)}: the key in task.json does not match the task folder name. Task skipped"
    key = folder
    if task.get("closed") or task.get("stage") not in OPEN_STAGES:
        return f"{key}: stage {clean(task.get('stage'), 30)}. Unattended work takes a task only as far as a PR"
    if task.get("weight") == "full":
        return f"{key}: weight full. Unattended work takes only light and normal tasks (full needs a panel and a human)"
    if task.get("mode") != "auto":
        return (f"{key}: mode {clean(task.get('mode') or 'normal', 30)}, not auto. A human must allow unattended work: "
                f"tf task mode {key} auto")
    untrusted = untrusted_author(root, task, key)
    if untrusted:
        return untrusted
    if waits_for_human(root, key):
        return f"{key}: waits for a human (tf status). It returns to the queue after the answer"
    after = task.get("after")
    if after is not None and not (isinstance(after, list) and all(isinstance(x, str) and KEY.fullmatch(x) for x in after)):
        return (f"{key}: `after` in task.json is not a list of task keys ({clean(json.dumps(after), 60)}) — fix it: "
                f"tf task after {key} <KEY>[,<KEY>…] (or -). Task skipped")
    for dep in after or []:                  # a part of a split: its base must already hold the earlier parts
        d = load_task(root, dep)
        if not d or not (d.get("closed") or d.get("stage") in ("deploy", "closed")):
            return (f"{key}: waits for {clean(dep, 64)} (after). It joins the queue once {clean(dep, 64)} is merged "
                    "and closed")
    return None


def candidates(root: Path) -> list[dict]:
    """Tasks that can be taken, oldest first; skips those with a worktree (resuming only via --key)."""
    out = []
    for f in sorted((root / CHANGES).glob("*/task.json")):
        task = load_task(root, f.parent.name)
        if task and refusal(root, task, f.parent.name) is None and not (root / WORKTREES / f.parent.name).exists():
            out.append(task)
    return sorted(out, key=lambda t: str(t.get("created") or ""))


def alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True            # no permission or a system without signals — treat as alive
    return True


def claim(root: Path, key: str, hours: float, slot: int = 0) -> tuple[bool, str, dict | None]:
    """Takes the task atomically (`O_CREAT|O_EXCL`), recording the run's slot. Takes over a dead lock of this host older
    than `hours`; returns (taken, note, the dead lock's content or None)."""
    folder = root / LOCKS
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{key}.json"
    note, dead = "", None
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                held = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                held = {}
            held = held if isinstance(held, dict) else {}
            at = held.get("at") if isinstance(held.get("at"), (int, float)) else path.stat().st_mtime
            stale = (time.time() - at > hours * 3600 and held.get("host") == socket.gethostname()
                     and not alive(held.get("pid")))
            if not stale:
                return False, "", None
            note = (f"⚠ took over the lock on {key} held by dead process {held.get('pid')} since {datetime.fromtimestamp(at).isoformat(timespec='minutes')}")
            if not take_over(path, held, hours):
                return False, "", None
            dead = held
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "host": socket.gethostname(), "at": time.time(), "slot": slot}, f)
        return True, note, dead
    return False, "", None


def take_over(path: Path, seen: dict, hours: float) -> bool:
    """Removes a dead lock under a separate mutex (`<KEY>.json.takeover`, `O_EXCL`): one process takes over, and before
    removing it checks that the lock is still the same dead one it read (not a fresh lock of another process)."""
    mutex = path.with_name(path.name + ".takeover")
    try:
        if time.time() - mutex.stat().st_mtime > hours * 3600:
            mutex.unlink(missing_ok=True)          # mutex left after an interrupted takeover
    except OSError:
        pass
    try:
        fd = os.open(mutex, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except OSError:
        return False
    os.close(fd)
    try:
        try:
            now_held = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return True
        except (OSError, ValueError):
            now_held = {}
        if (now_held if isinstance(now_held, dict) else {}) != seen:
            return False
        path.unlink(missing_ok=True)
        return True
    finally:
        mutex.unlink(missing_ok=True)


def release(root: Path, key: str) -> None:
    (root / LOCKS / f"{key}.json").unlink(missing_ok=True)


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=120)


def inside(root: Path, rel: str) -> Path | None:
    p = (root / rel).resolve()
    return p if not Path(rel).is_absolute() and root.resolve() in p.parents else None


def within(base: Path, path: Path) -> bool:
    try:
        return base.resolve() in path.resolve().parents
    except OSError:
        return False


def copy_missing(src: Path, dst: Path, src_root: Path, dst_root: Path) -> int:
    """Copies a file or directory, skipping what already exists at the destination, symlinks and paths leading outside
    the source and destination directories; returns the number of files."""
    if src.is_symlink() or not within(src_root, src) or not within(dst_root, dst.parent / "x"):
        return 0
    if src.is_file():
        if dst.exists() or dst.is_symlink():
            return 0
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return 1
    n = 0
    for f in sorted(src.rglob("*")) if src.is_dir() else []:
        if f.is_file() and "__pycache__" not in f.parts:
            n += copy_missing(f, dst / f.relative_to(src), src_root, dst_root)
    return n


WORKTREE_MUTEX = LOCKS / "worktree-add.lock"
WORKTREE_MUTEX_STALE = 120     # seconds: `git worktree add` takes well under that; an older mutex is a crashed run's


@contextlib.contextmanager
def worktree_mutex(root: Path, wait_s: float = 300):
    """One `git worktree add` at a time across the runs of a drain (separate processes): concurrent ones fail with
    "failed to read .git/worktrees/<other>/commondir" (git reads a worktree another process is still creating).
    `O_CREAT|O_EXCL` works on Windows too; a mutex older than WORKTREE_MUTEX_STALE is taken over."""
    path = root / WORKTREE_MUTEX
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline, fd = time.monotonic() + wait_s, None
    while fd is None:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                if time.time() - path.stat().st_mtime > WORKTREE_MUTEX_STALE:
                    path.unlink(missing_ok=True)
                    continue
            except OSError:
                continue
            if time.monotonic() > deadline:
                break                    # better a possible git error than a run that hangs
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
            path.unlink(missing_ok=True)


def prepare_worktree(root: Path, key: str, base: str) -> tuple[Path | None, str]:
    """The task worktree on the `story/<key>` branch; in a private installation the factory files are not in git, so it copies
    the files from the manifest, the project configuration and the task folder that are missing in the worktree."""
    wt = root / WORKTREES / key
    if not within(root / WORKTREES, wt):
        return None, "worktree path is outside .tf/worktrees"
    if not wt.exists():
        branch = f"story/{key.lower()}"
        with worktree_mutex(root):   # parallel `git worktree add` reads another one's half-written .git/worktrees/<name>
            has = git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0
            r = git(root, "worktree", "add", "-q", str(wt), branch) if has else \
                git(root, "worktree", "add", "-q", "-b", branch, str(wt), base)
        if r.returncode != 0:
            return None, f"git worktree add failed: {(r.stdout + r.stderr).strip()}"
    try:
        files = json.loads((root / MANIFEST).read_text(encoding="utf-8")).get("files") or {}
    except (OSError, ValueError, AttributeError):
        files = {}
    referenced = sorted(r for r in settings_paths(root)            # without secrets, even when the command points to them
                        if not any(part.startswith((".env", ".git")) for part in Path(r).parts))
    rels = [MANIFEST.as_posix(), *CONTROL_FILES, *referenced, (CHANGES / key).as_posix(),
            (Path(".tf") / "runs" / key).as_posix(),
            *[r for r in files if isinstance(r, str) and r.startswith(COPY_PREFIXES) and ".." not in Path(r).parts]]
    # control files missing in the worktree (uncommitted or outside git) come from the human's copy; files that
    # the branch has different from that copy are not overwritten — control_drift detects them and the run is rejected
    copied = sum(copy_missing(src, wt / rel, root, wt) for rel in dict.fromkeys(rels)
                 if (src := inside(root, rel)) and src.exists())
    return wt, f"copied {copied} factory and task files to the worktree" if copied else ""


def has_plugin(root: Path) -> bool:
    """Factory mode (install --layout plugin): the factory lives in .tf/plugin/ and the agent must load it."""
    return (root / ".tf" / "plugin" / ".claude-plugin" / "plugin.json").is_file()


def session_settings(wt: Path) -> Path:
    """The worktree's factory session settings with the isolation level (isolation.py launch), as in `tf code`."""
    iso = Path(__file__).resolve().parent / "isolation.py"
    plain = wt / ".tf" / "plugin" / "session-settings.json"
    if not iso.is_file() or not plain.is_file():
        return plain
    spec = importlib.util.spec_from_file_location("tf_isolation_work", iso)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.launch_settings(wt)


MODEL = re.compile(r"[A-Za-z][A-Za-z0-9.\[\]_-]{1,63}")   # an alias (sonnet, opus) or a model id


WEIGHTS = ("light", "quick", "normal", "full")


def task_model(root: Path, task: dict, by_weight: dict, default: str | None) -> tuple[str | None, str]:
    """work.model_by_weight: the session model for the task's weight (task.json, else the proposal from ticket.md);
    a weight without an entry — work.model. Returns (model, why)."""
    if not by_weight:
        return default, ""
    weight = task.get("weight")
    if weight not in WEIGHTS:
        try:
            spec = importlib.util.spec_from_file_location("tf_task_weight_work",
                                                          Path(__file__).resolve().with_name("task_weight.py"))
            tw = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tw)
            weight = tw.propose(root, task["key"]).get("weight")
        except Exception:  # noqa: BLE001 — no proposal: the default model
            weight = None
    chosen = by_weight.get(weight) if weight else None
    return (chosen, f"weight {weight}, work.model_by_weight") if chosen else (default, "")


def agent_command(key: str, budget: str, mode: str, wt: Path | None = None, plugin_layout: bool = False,
                  model: str | None = None, pr_round: bool = False) -> list[str]:
    agent = shlex.split(os.environ.get("TF_WORK_AGENT") or "claude")
    plugin = []
    if wt is not None and plugin_layout:
        plugin = ["--plugin-dir", str(wt / ".tf" / "plugin"), "--settings", str(session_settings(wt))]
    # --permission-prompts none: nobody answers a prompt unattended, so it is denied and the run goes on (the guard hooks
    # and permission rules still apply); --output-format json: the run's cost (total_cost_usd) for the journal
    return [*agent, *plugin, "-p", f"/tf-task {key} --auto --budget {budget}" + (" --pr-round" if pr_round else ""), "--max-budget-usd", budget, "--permission-mode",
            mode, "--permission-prompts", "none", "--output-format", "json", *(["--model", model] if model else []),
            "--strict-mcp-config"]   # without --mcp-config: no MCP servers from the repository or from configuration


def agent_env() -> dict:
    """The agent's environment: variables from the allowed list and those the human named in `TF_WORK_ENV_ALLOW` of their
    environment (configuration from the repository cannot extend this list — it would arrive with someone else's PR)."""
    allow = set(ENV_ALLOW) | {x.strip() for x in (os.environ.get(ENV_EXTRA) or "").split(",") if x.strip()}
    return {k: v for k, v in os.environ.items() if k in allow or k.startswith(ENV_PREFIXES)}


NOTIFY_ENV = "TF_WORK_NOTIFY"   # the human's channel for a STOP: a command in their environment, never from the repository


def stop_summary(wt: Path, key: str) -> dict | None:
    """What the run waits for after the agent ended (`run.json` of the worktree at the `needs` stage), with the loop's
    message for the human (`stop_messages.json`): code, what, reason, need, question, recommended, then; None — no STOP."""
    try:
        run = json.loads((wt / ".tf" / "runs" / key / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(run, dict) or run.get("stage") != "needs":
        return None
    if run.get("needs") == "plan":
        return {"code": "plan-approval", "what": "the plan waits for your consent", "reason": None,
                "need": f"review docs/project/changes/{key}/plan.md", "question": "Do you approve the plan?",
                "recommended": None, "then": f"tf task approve {key} plan.md --by human:<id> (in the worktree)"}
    msg = {}
    try:
        spec = importlib.util.spec_from_file_location("tf_task_state_work", Path(__file__).resolve().with_name("task_state.py"))
        ts = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ts)
        msg = ts.stop_message(wt, run.get("stop_code")) or {}
    except Exception:  # noqa: BLE001 — without the messages the code and the reason still go out
        msg = {}
    rec = next((o.get("opcja") for o in msg.get("opcje") or [] if isinstance(o, dict) and o.get("rekomendowana")), None)
    return {"code": run.get("stop_code") or "unknown", "what": msg.get("co") or f"the run stopped ({run.get('stop_code') or 'no code'})",
            "reason": clean(run.get("stop_text"), 600) if run.get("stop_text") else None, "need": msg.get("potrzeba"),
            "question": msg.get("question"), "recommended": rec, "then": msg.get("potem")}


def stop_text(key: str, stop: dict, worktree: str) -> str:
    lines = [f"tf: STOP {key} — {stop['what']}"]
    lines += [f"Reason: {stop['reason']}"] if stop.get("reason") else []
    lines += [f"Needed from you: {stop['need']}"] if stop.get("need") else []
    if stop.get("question"):
        lines.append(f"Question: {stop['question']}" + (f" (recommended: {stop['recommended']})" if stop.get("recommended") else ""))
    lines += [f"Then: {stop['then']}"] if stop.get("then") else []
    lines.append(f"Worktree: {worktree} (tf status there)")
    return "\n".join(lines)


def notify(key: str, stop: dict, text: str) -> str:
    """Sends the STOP by the human's channel (`TF_WORK_NOTIFY`: a command, split like a shell line, run without a shell;
    the text on stdin, TF_NOTIFY_KEY and TF_NOTIFY_CODE in its environment). "" — sent or no channel; else a warning."""
    value = (os.environ.get(NOTIFY_ENV) or "").strip()
    if not value:
        return ""
    try:
        argv = shlex.split(value)
        proc = subprocess.run(argv, input=text, text=True, encoding="utf-8", errors="replace", capture_output=True,
                              timeout=30, env={**os.environ, "TF_NOTIFY_KEY": key, "TF_NOTIFY_CODE": str(stop.get("code"))})
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return f"{NOTIFY_ENV}: the STOP of {key} was not sent ({clean(e, 120)})"
    if proc.returncode != 0:
        return f"{NOTIFY_ENV}: the STOP of {key} was not sent (exit code {proc.returncode}: {clean(proc.stderr or proc.stdout, 160)})"
    return ""


def slot_settings(cfg: dict) -> tuple[dict | None, str]:
    """Ports and setup/teardown commands from the `work` section, checked; (settings, "") or (None, the reason)."""
    base, step = cfg.get("port_base"), cfg.get("port_step")
    if isinstance(step, bool) or not isinstance(step, int) or step < 1:
        return None, f"work.port_step \"{clean(step, 20)}\": a whole number of ports per slot, at least 1"
    if isinstance(base, bool) or not isinstance(base, int) or base < 1024 or base + MAX_PARALLEL * step - 1 > 65535:
        return None, (f"work.port_base \"{clean(base, 20)}\": a whole number from 1024, with room for {MAX_PARALLEL} slots "
                      f"of work.port_step = {step} ports below 65536")
    out = {"port_base": base, "port_step": step}
    for name in ("setup", "teardown"):
        value = cfg.get(name)
        if value in (None, "", []):
            out[name] = []
            continue
        try:
            argv = shlex.split(value) if isinstance(value, str) else value
        except ValueError as e:
            return None, f"work.{name}: {clean(e, 80)}"
        if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a and not CONTROL.search(a)
                                                              for a in argv):
            return None, (f"work.{name}: a command as a list of words ([\"./scripts/dev-setup.sh\", \"--quiet\"]) or one "
                          "line (\"npm ci\"), run without a shell")
        out[name] = argv
    try:
        minutes = float(cfg.get("setup_timeout_minutes"))
    except (TypeError, ValueError):
        minutes = float(DEFAULTS["setup_timeout_minutes"])
    out["timeout_s"] = (minutes if minutes > 0 else float(DEFAULTS["setup_timeout_minutes"])) * 60
    return out, ""


def slot_env(settings: dict, key: str, slot: int) -> dict:
    """The run's own resources: its slot, the first of its ports and a compose project named after the task."""
    return {"TF_SLOT": str(slot), "TF_PORT_BASE": str(settings["port_base"] + slot * settings["port_step"]),
            "COMPOSE_PROJECT_NAME": "tf-" + re.sub(r"[^a-z0-9_-]", "-", key.lower())}


def run_hook(name: str, argv: list[str], wt: Path, env: dict, timeout_s: float) -> tuple[bool, str]:
    """`work.setup` / `work.teardown` in the worktree with the agent's environment; (ok, the last lines of its output)."""
    try:
        proc = subprocess.run(argv, cwd=wt, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout_s)
    except FileNotFoundError:
        return False, f"work.{name}: command not found: {clean(argv[0], 80)}"
    except subprocess.TimeoutExpired:
        return False, f"work.{name}: stopped after {timeout_s / 60:g} min (work.setup_timeout_minutes)"
    tail = "\n".join((proc.stdout or "").strip().splitlines()[-5:])
    if proc.returncode != 0:
        return False, f"work.{name}: exit code {proc.returncode}" + (f"\n{tail}" if tail else "")
    return True, tail


def files_of(base: Path, rel: str) -> dict[str, str]:
    """Files of a control path (a file or directory) with their hash; a symlink gets a marker, not content."""
    import hashlib
    top = base / rel
    paths = [top] if top.is_file() or top.is_symlink() else (sorted(top.rglob("*")) if top.is_dir() else [])
    out = {}
    for f in paths:
        if "__pycache__" in f.parts or f.suffix == ".pyc" or (f.is_dir() and not f.is_symlink()):
            continue
        name = f.relative_to(base).as_posix()
        try:
            out[name] = (f"symlink:{os.readlink(f)}" if f.is_symlink() else
                         f"{hashlib.sha256(f.read_bytes()).hexdigest()}:{f.stat().st_mode & 0o111:o}")
        except OSError:
            out[name] = "unreadable"
    return out


def settings_paths(base: Path) -> set[str]:
    """Project files that the commands in settings point to (hooks, statusLine, apiKeyHelper…) and the quality gate command
    (`.claude/quality-gate.json`, e.g. `./verify.sh` from tf init): claude and the hooks execute them, so they belong to
    the control files. It takes every string from settings and every word of it that is a project file."""
    out: set[str] = set()

    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)

    for name in (".claude/settings.json", ".claude/settings.local.json", ".claude/quality-gate.json"):
        f = base / name
        try:
            if f.is_symlink() or not f.is_file() or f.stat().st_size > 1_000_000:
                continue                   # a symlink and a file of unnatural size reach the differences via files_of
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for text in strings(data):
            try:
                words = shlex.split(text)
            except ValueError:
                words = text.split()
            for w in words:
                w = re.sub(r"^\$\{?CLAUDE_PROJECT_DIR\}?/", "", w.strip("\"'"))
                if w and not w.startswith(("-", "/")) and ".." not in Path(w).parts and (base / w).is_file():
                    out.add(Path(w).as_posix())
    return out


def instruction_files(base: Path) -> set[str]:
    """Committed instruction files across the whole project (including nested module `CLAUDE.md` files)."""
    pats = [f":(glob)**/{n}" for n in INSTRUCTION_NAMES]
    out: set[str] = set()
    for extra in ([], ["-o", "--exclude-standard"]):          # committed and new, not ignored
        r = git(base, "ls-files", "-z", *extra, "--", *pats)
        out |= {p for p in r.stdout.split("\0") if p} if r.returncode == 0 else set()
    return out


def control_set(root: Path, wt: Path) -> list[str]:
    return sorted(set(CONTROL_FILES) | settings_paths(root) | settings_paths(wt) | instruction_files(root)
                  | instruction_files(wt))


def snapshot(base: Path, rels: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in rels:
        out.update(files_of(base, rel))
    return out


def control_drift(root: Path, wt: Path) -> list[str]:
    """Agent control files that differ in the worktree from the human's copy (absence on one side too)."""
    diff = [f"{d} (symlink)" for d in (".claude", ".tf") if (wt / d).is_symlink()]
    rels = control_set(root, wt)
    mine, theirs = snapshot(root, rels), snapshot(wt, rels)
    return diff + sorted(n for n in set(mine) | set(theirs) if mine.get(n) != theirs.get(n))


def budget_text(value) -> str | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return f"{v:g}" if 0 < v <= MAX_RUN_USD else None


def money(value) -> float | None:
    """A non-negative finite amount, else None (a bool or a string is not an amount)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def run_result(stdout: str) -> dict:
    """The result object of `claude -p --output-format json` (the whole output, or its last JSON line); {} without one."""
    text = (stdout or "").strip()
    for chunk in [text, *reversed(text.splitlines())]:
        try:
            data = json.loads(chunk)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return {}


def spent_detail(root: Path, key: str) -> tuple[float, bool]:
    """(spending of earlier task runs, whether any part is an estimate). A run counts with the cost Claude Code reported
    (`cost_usd` of its end entry, `cost_source: "claude"`); without it (an interrupted run, an older CLI, an old journal)
    with its limit (`budget_usd` of the start entry), an upper estimate."""
    try:
        lines = (root / LOG).read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0.0, False
    limits: dict[str, float] = {}
    reported: dict[str, float] = {}
    for i, line in enumerate(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("key") != key:
            continue
        run = str(e.get("run") or f"#{i}")              # the start and end entries of one run share `run`
        if money(e.get("budget_usd")) is not None:
            limits[run] = money(e["budget_usd"])
        if e.get("cost_source") == "claude" and money(e.get("cost_usd")) is not None:
            reported[run] = money(e["cost_usd"])
    total = sum(reported.get(run, limit) for run, limit in limits.items())
    total += sum(cost for run, cost in reported.items() if run not in limits)
    return total, any(run not in reported for run in limits)


def spent(root: Path, key: str) -> float:
    return spent_detail(root, key)[0]


def write_log(root: Path, entry: dict) -> None:
    f = root / LOG
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as h:
        h.write(json.dumps(entry, ensure_ascii=False) + "\n")


SCANNER_CHECK = (".claude/skills/tf/scripts/security_scan.py", ".tf/plugin/skills/tf/scripts/security_scan.py")


def scanner_refusal(root: Path) -> str | None:
    """The loop's own check (`security_scan.py scanner`) before the agent starts: exit 1 — semgrep missing and no human's
    decision to work without it, so every slice scan would stop the run at a cost (dogfood 2026-12-12). No script or a
    failed call: None (the loop checks it itself)."""
    script = next((root / rel for rel in SCANNER_CHECK if (root / rel).is_file()), None)
    if script is None:
        return None
    try:
        r = subprocess.run([sys.executable, str(script), "scanner"], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 1:
        return None
    return ("the security scanner (semgrep) is missing and there is no decision to work without it — every slice scan "
            "would stop the run. Install it (pipx install semgrep) or record the decision: python3 .tf/factory/tf.py "
            "config security.scanner off --by human:<id> --reason \"<why>\". The agent did not start")


def run_once(root: Path, key: str | None, budget_arg: str | None, base: str | None, dry: bool, slot: int = 0,
             pr: dict | None = None) -> int:
    """One run; with `pr` (from `run_prs`, already checked) a PR round of that task: no stage check, the signals file
    written into the worktree, `--pr-round` for the agent and `pr`/`pr_round` in the journal entries."""
    cfg = config(root)
    if not 0 <= slot < MAX_PARALLEL:
        print(f"✗ --slot: from 0 to {MAX_PARALLEL - 1}")
        return 2
    slots, why_not = slot_settings(cfg)
    if slots is None:
        print(f"✗ {why_not}")
        return 2
    budget = budget_text(budget_arg if budget_arg is not None else cfg.get("budget_usd"))
    if budget is None:
        print(f"✗ give a spending limit above 0 and up to {MAX_RUN_USD} USD: tf work --once --budget <USD> (or work.budget_usd "
              "in .tf/config/config.yaml). Unattended work does not start without a limit")
        return 2
    mode = str(cfg.get("permission_mode") or DEFAULTS["permission_mode"])
    if mode not in MODES:
        print(f"✗ work.permission_mode \"{clean(mode, 40)}\": unattended work allows only: {', '.join(MODES)}")
        return 2
    model = str(cfg.get("model") or "").strip() or None   # work.model: the session's model (empty: the CLI default)
    if model and not MODEL.fullmatch(model):
        print(f"✗ work.model \"{clean(model, 40)}\": give a model alias (sonnet, opus) or a model id")
        return 2
    by_weight = cfg.get("model_by_weight") or {}
    if not isinstance(by_weight, dict) or any(w not in WEIGHTS or not MODEL.fullmatch(str(m or ""))
                                              for w, m in by_weight.items()):
        print("✗ work.model_by_weight: a map of weights (light, quick, normal, full) to model aliases or ids, "
              "e.g. {normal: sonnet, light: sonnet}")
        return 2
    if base is not None and (not base or base.startswith("-") or CONTROL.search(base)):
        print("✗ --base: give a branch name or a commit")
        return 2
    why_scan = scanner_refusal(root)
    if why_scan:
        print(f"✗ {why_scan}")
        return 2
    try:
        cap = float(cfg.get("task_budget_usd"))        # 0 — deliberately without a total limit
        cap = cap if cap >= 0 and cap == cap else float(DEFAULTS["task_budget_usd"])
    except (TypeError, ValueError):
        cap = float(DEFAULTS["task_budget_usd"])       # a broken value does not disable the limit
    if key:
        task = load_task(root, key) if KEY.fullmatch(key) else None
        if task is None:
            print(f"✗ no task {clean(key, 64)}")
            return 2
        why = None if pr else refusal(root, task, key)
        if why:
            print(f"✗ {why}")
            return 2
        queue = [task]
    else:
        queue = candidates(root)
    for task in queue:
        k = task["key"]
        so_far, estimated = spent_detail(root, k)
        if cap and so_far + float(budget) > cap:
            msg = (f"{k}: total task limit work.task_budget_usd = {cap:g} USD. Earlier runs "
                   f"{so_far:g} USD{' (estimate: the limits of runs without a reported cost)' if estimated else ''} "
                   f"+ this run {budget} USD. A human decides on more spending")
            if key:
                print(f"✗ {msg}")
                return 2
            print(f"• {msg}")
            continue
        run_model, why = task_model(root, task, by_weight, model)
        own = slot_env(slots, k, slot)
        if dry:
            print(f"• task: {k} — {clean(task.get('title'))}")
            if why:
                print(f"• model: {run_model} ({why})")
            print(f"• worktree: {(root / WORKTREES / k).as_posix()} (branch story/{k.lower()} from {base or 'HEAD'})")
            print(f"• slot {slot}: " + " ".join(f"{n}={v}" for n, v in own.items() if n != "TF_SLOT")
                  + (f"; setup: {shlex.join(slots['setup'])}" if slots["setup"] else "")
                  + (f"; teardown: {shlex.join(slots['teardown'])}" if slots["teardown"] else ""))
            print(f"• command: {shlex.join(agent_command(k, budget, mode, root / WORKTREES / k, has_plugin(root), run_model))}")
            return 0
        ok, note, dead = claim(root, k, float(cfg.get("lock_hours") or 6), slot)
        if not ok:
            continue
        if note:
            print(note)
        old = dead.get("slot") if isinstance(dead, dict) else None
        if slots["teardown"] and dead is not None and (root / WORKTREES / k).is_dir() and isinstance(old, int) \
                and not isinstance(old, bool) and 0 <= old < MAX_PARALLEL:
            ok_td, msg = run_hook("teardown", slots["teardown"], root / WORKTREES / k,
                                  {**agent_env(), **slot_env(slots, k, old)}, slots["timeout_s"])
            print(f"• {k}: teardown of the dead run (slot {old})" if ok_td else f"⚠ {k}: {msg}")
        started, run_id = now(), uuid.uuid4().hex[:12]
        wt_ready: dict = {}
        try:
            wt, info = prepare_worktree(root, k, base or "HEAD")
            if wt is None:
                print(f"✗ {k}: {info}")
                write_log(root, {"key": k, "started": started, "ended": now(), "exit": 2, "error": info})
                return 2
            if info:
                print(f"• {info}")
            if pr:
                sig = wt / ".tf" / "runs" / k / "pr-signals.json"
                sig.parent.mkdir(parents=True, exist_ok=True)
                sig.write_text(json.dumps(pr["signals"], ensure_ascii=False, indent=1), encoding="utf-8")
            drift = control_drift(root, wt)
            if drift:
                shown = ", ".join(drift[:12]) + (f" and {len(drift) - 12} more" if len(drift) > 12 else "")
                print(f"✗ {k}: agent control files in the worktree differ from your copy of the project: {shown}. Unattended, "
                      "the agent does not run another person's hook, instructions or MCP server. Review the differences (git diff "
                      f"in {wt.relative_to(root).as_posix()}), commit your changes, or remove the worktree and the task branch")
                write_log(root, {"key": k, "event": "refused", "started": started, "ended": now(), "exit": 2,
                                 "drift": drift[:50]})
                return 2
            run_env = {**agent_env(), **own}
            wt_ready["wt"] = wt                      # from here on, teardown cleans up whatever happens
            if slots["setup"]:
                ok_su, msg = run_hook("setup", slots["setup"], wt, run_env, slots["timeout_s"])
                if not ok_su:
                    print(f"✗ {k}: {msg}\n  The agent did not start. Fix the command (work.setup in .tf/config/config.yaml) "
                          f"or the project, then run again: tf work --once --key {k}")
                    write_log(root, {"key": k, "event": "setup_failed", "started": started, "ended": now(), "exit": 2,
                                     "slot": slot, "error": msg[:500]})
                    return 2
            watched = control_set(root, wt)
            before = snapshot(root, [*watched, ".git/hooks", ".git/config"])
            print(f"• {k}: /tf-task loop in {wt.as_posix()}, limit {budget} USD"
                  + (f", model {run_model} ({why})" if why else ""))
            pr_fields = {"pr": pr["signals"]["pr"], "pr_round": pr["round"]} if pr else {}
            write_log(root, {"key": k, "event": "start", "run": run_id, "started": started, "budget_usd": float(budget),
                             "worktree": wt.relative_to(root).as_posix(), "slot": slot,
                             "port_base": int(own["TF_PORT_BASE"]), **pr_fields})   # before the agent: an interruption counts too
            out = ""
            try:
                proc = subprocess.run(agent_command(k, budget, mode, wt, has_plugin(wt), run_model, bool(pr)), cwd=wt, env=run_env,
                                      stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                      timeout=float(cfg.get("timeout_minutes") or 180) * 60)
                code, out = proc.returncode, proc.stdout or ""
            except FileNotFoundError:
                print("✗ the claude command (Claude Code) is not in PATH")
                code = 127
            except subprocess.TimeoutExpired as e:
                print(f"✗ {k}: run stopped after {cfg.get('timeout_minutes')} min")
                code = 124
                out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            result = run_result(out)
            if isinstance(result.get("result"), str):
                print(result["result"].rstrip())
            elif out.strip() and not result:
                print(out.rstrip())                     # not JSON (an older CLI): the output as it came
            cost = money(result.get("total_cost_usd"))
            after = load_task(wt, k) or {}
            now_root = snapshot(root, [*sorted(set(watched) | instruction_files(root)), ".git/hooks", ".git/config"])
            changed = sorted(n for n in set(before) | set(now_root) if before.get(n) != now_root.get(n))
            if changed:
                print(f"⚠ {k}: control files in your copy of the project (outside the worktree) changed during the run: "
                      f"{', '.join(changed[:12])}. Review them before the next session (git diff)")
            stop = stop_summary(wt, k)
            entry = {"key": k, "event": "end", "run": run_id, "started": started, "ended": now(), "exit": code,
                     "stage": after.get("stage"), "worktree": wt.relative_to(root).as_posix(),
                     "cost_usd": cost if cost is not None else float(budget),
                     "cost_source": "claude" if cost is not None else "estimate",
                     **pr_fields, **({"root_changed": changed[:50]} if changed else {}), **({"stop": stop} if stop else {})}
            write_log(root, entry)
            shown = (f"cost {cost:.2f} USD (reported by Claude Code)" if cost is not None else
                     f"cost up to {budget} USD (estimate: the run's limit — Claude Code reported no total_cost_usd)")
            if stop:
                text = stop_text(k, stop, entry["worktree"])
                print("⏸ " + text.replace("\n", "\n  "))
                warn = notify(k, stop, text)
                if warn:
                    print(f"⚠ {warn}")
            print(f"{'✓' if code == 0 else '✗'} {k}: exit code {code}, stage {after.get('stage') or '?'}, {shown}. Result in "
                  f"{entry['worktree']} (tf status in the worktree). A human does the merge")
            return code
        finally:
            if wt_ready.get("wt") is not None and slots["teardown"]:
                ok_td, msg = run_hook("teardown", slots["teardown"], wt_ready["wt"], {**agent_env(), **own},
                                      slots["timeout_s"])
                if not ok_td:
                    print(f"⚠ {k}: {msg}\n  The run's resources (ports, containers, database) may still be in use: "
                          f"clean them by hand (COMPOSE_PROJECT_NAME={own['COMPOSE_PROJECT_NAME']})")
            release(root, k)
    print("• no task to take. A task needs mode Auto (tf task mode <KEY> auto), weight light or normal, no worktree, "
          "and no lock" + (". All matching tasks are locked" if queue else ""))
    return 3


USAGE_LIMIT = re.compile(r"(?i)hit your [\w -]*limit|usage limit|rate limit (?:reached|exceeded)")
LIMIT_FILE = Path(".tf") / "work-limit.json"   # the account's limit hit by a drain: when it resets and the drain's settings
RESET_EPOCH = re.compile(r"\|(\d{10})\b")
RESET_CLOCK = re.compile(r"(?i)\bresets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?")


def reset_time(text: str, at: datetime | None = None) -> datetime | None:
    """When the account's limit resets, from the CLI's message: `…|<epoch>` or `resets 3pm`, `resets 3:30pm (Europe/Warsaw)`,
    `resets 14:00 (UTC)` (without a zone: the system's; a time already past: the next day). None — not given or not
    understood. [unverified] the message's wording changes between CLI versions."""
    at = at or datetime.now(timezone.utc)
    m = RESET_EPOCH.search(text or "")
    if m:
        return datetime.fromtimestamp(int(m.group(1)), timezone.utc)
    m = RESET_CLOCK.search(text or "")
    if not m:
        return None
    hour, minute, half, zone = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    if zone:
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(zone.strip())
        except Exception:  # noqa: BLE001 — an unknown zone: the time is not understood
            return None
    else:
        tz = datetime.now().astimezone().tzinfo
    local = at.astimezone(tz)
    when = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if when <= local:
        when = when + timedelta(days=1)
    return when.astimezone(timezone.utc)
MAX_PARALLEL = 8
FAILS_IN_A_ROW = 3


def run_cost(root: Path, key: str, since: str) -> float:
    """The cost of the runs of `key` that ended after `since` (end entries of the journal)."""
    total = 0.0
    try:
        lines = (root / LOG).read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0.0
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("key") == key and e.get("event") == "end" and str(e.get("ended") or "") >= since:
            total += float(money(e.get("cost_usd")) or 0.0)
    return total


def resume_after_reset(root: Path, budget_arg: str | None, base: str | None, parallel: int | None,
                       max_total: float | None, max_wait_h: float, dry: bool) -> int:
    """`--drain --resume-after-reset`: waits for the recorded reset of the account's limit (+ a margin) and drains the queue
    with the recorded settings (the command line's `--budget`, `--parallel`, `--base` and `--max-total-usd` win); the
    whole-drain limit is what was left of it."""
    f = root / LIMIT_FILE
    try:
        rec = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"✗ no recorded account limit ({LIMIT_FILE.as_posix()}): a drain records it when a run hits the limit")
        return 2
    reset = None
    try:
        reset = datetime.fromisoformat(str(rec.get("reset_at"))) if rec.get("reset_at") else None
    except ValueError:
        reset = None
    if reset is None:
        print(f"✗ the reset time is unknown (the message: {clean(rec.get('message'), 160) or '—'}) — start the drain "
              "yourself after the reset: tf work --drain --budget <USD>")
        return 2
    if reset.tzinfo is None:
        reset = reset.replace(tzinfo=timezone.utc)
    try:
        margin = float(os.environ.get("TF_WORK_RESET_MARGIN_S", "120"))
    except ValueError:
        margin = 120.0
    wait_s = (reset - datetime.now(timezone.utc)).total_seconds() + margin
    if wait_s > max_wait_h * 3600:
        print(f"✗ the limit resets {reset.astimezone().strftime('%Y-%m-%d %H:%M %Z')}, more than {max_wait_h:g} h from now "
              "(--max-wait-hours) — run it closer to the reset")
        return 2
    budget = budget_arg if budget_arg is not None else rec.get("budget")
    left = None
    if max_total is None and isinstance(rec.get("max_total"), (int, float)):
        left = round(float(rec["max_total"]) - float(rec.get("spent") or 0), 4)
        if left <= 0:
            print(f"✗ the drain's limit {rec['max_total']:g} USD was already spent — give a new one: --max-total-usd <USD>")
            return 2
    if dry:
        print(f"• would wait {max(0, wait_s) / 60:.0f} min (until the reset {reset.astimezone().strftime('%H:%M %Z')}) and "
              "drain the queue")
        return run_drain(root, budget, base or rec.get("base"), parallel or int(rec.get("parallel") or 1),
                         max_total if max_total is not None else left, True)
    if wait_s > 0:
        print(f"• waiting until {(reset.astimezone() + timedelta(seconds=margin)).strftime('%Y-%m-%d %H:%M:%S %Z')} "
              "(the account's limit resets), then the drain resumes", flush=True)
        time.sleep(wait_s)
    try:
        f.unlink()
    except OSError:
        pass
    return run_drain(root, budget, base or rec.get("base"), parallel or int(rec.get("parallel") or 1),
                     max_total if max_total is not None else left, False)


SECRET_NAME = re.compile(r"(?i)token|key|secret|passw|credential|auth")
PROD_ENV = re.compile(r"(?i)^(prod|production|live|prd)\b")
AC_LINE = re.compile(r"^\s*-\s*\**AC-\d+", re.M)


def qualify(root: Path, task: dict) -> list[tuple[str, str, str]]:
    """Whether the task qualifies for unattended work (core-async-delegation §1), from what exists before the start:
    (mark ✓/✗/?, the point, the reason). `?` — the loop writes the specification and the plan during the run."""
    doc = root / CHANGES / str(task.get("key") or "")
    read = lambda name: (doc / name).read_text(encoding="utf-8") if (doc / name).is_file() else ""
    spec, plan = read("spec.md"), read("plan.md")
    acs = len(AC_LINE.findall(spec))
    files: list[str] = []
    for ln in plan.splitlines():
        if re.match(r"^\s*- \[[ xX]\]\s+S\d+", ln):
            for part in ln.split(" · "):
                if part.strip().startswith("files:"):
                    files += [f.strip(" `") for f in part.split(":", 1)[1].split(",") if f.strip(" `") and f.strip(" `") not in files]
    allowed = (task.get("flag") or {}).get("allowed") if isinstance(task.get("flag"), dict) else None
    prod = sorted(e for e in (allowed or {}) if PROD_ENV.match(str(e)))
    return [
        ("✓", "done check", f"{acs} criteria in spec.md") if acs else
        ("?", "done check", "no specification yet — the loop writes it; check the story's acceptance criteria"),
        ("✓", "scope", f"{len(files)} files in plan.md") if files else ("?", "scope", "no plan yet — the loop writes it"),
        ("✗", "production", f"the flag has a consent for {', '.join(prod)} — a production step waits for a human")
        if prod else ("✓", "production", "no consent for a production environment"),
    ]


def run_drain(root: Path, budget_arg: str | None, base: str | None, parallel: int, max_total: float | None,
              dry: bool) -> int:
    """`--drain`: the queue until it is empty, up to `parallel` runs at a time, each one a `--once --key` run."""
    import threading
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    cfg = config(root)
    budget = budget_text(budget_arg if budget_arg is not None else cfg.get("budget_usd"))
    if budget is None:
        print(f"✗ give a spending limit above 0 and up to {MAX_RUN_USD} USD per run: tf work --drain --budget <USD>")
        return 2
    if not 1 <= parallel <= MAX_PARALLEL:
        print(f"✗ --parallel: from 1 to {MAX_PARALLEL}")
        return 2
    if max_total is not None and not max_total > 0:
        print("✗ --max-total-usd: a number above 0")
        return 2
    if base is not None and (not base or base.startswith("-") or CONTROL.search(base)):
        print("✗ --base: give a branch name or a commit")
        return 2
    queue = candidates(root)
    if dry:
        print(f"• drain: {len(queue)} task(s) to take, {parallel} at a time, limit {budget} USD per run"
              + (f", at most {max_total:g} USD in total" if max_total else ""))
        extra = sorted({x.strip() for x in (os.environ.get(ENV_EXTRA) or "").split(",") if x.strip()})
        secrets = [x for x in extra if SECRET_NAME.search(x)]
        print("  every run: a branch and a PR, never a merge or a deploy (reversible); secrets passed to the agent: "
              + (", ".join(secrets) + f" ({ENV_EXTRA}; give short-lived, read-only ones)" if secrets else "none"))
        for t in queue:
            print(f"  - {t['key']} — {clean(t.get('title'))}")
            for mark, point, why in qualify(root, t):
                print(f"      {mark} {point}: {why}")
        return 0 if queue else 3
    started, t0 = now(), time.monotonic()
    logdir = root / ".tf" / "logs" / f"drain-{started.replace(':', '').replace('-', '')[:15]}"
    logdir.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    state = {"spent": 0.0, "reserved": 0.0, "fails": 0, "stop": ""}
    free_slots = list(range(parallel))       # a run takes the lowest free slot and gives it back when it ends
    done: list[dict] = []
    tried: set[str] = set()

    def one(key: str, slot: int) -> dict:
        cmd = [sys.executable, str(Path(__file__).resolve()), "--once", "--key", key, "--budget", budget,
               "--slot", str(slot), *(["--base", base] if base else [])]
        t = time.monotonic()
        proc = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding="utf-8", errors="replace")
        out = proc.stdout or ""
        (logdir / f"{key}.log").write_bytes(out.encode("utf-8"))
        last = next((ln for ln in reversed(out.splitlines()) if ln.startswith(("✓", "✗", "•"))), "")
        return {"key": key, "slot": slot, "exit": proc.returncode, "s": round(time.monotonic() - t), "line": last,
                "cost": run_cost(root, key, started), "limit": bool(USAGE_LIMIT.search(out)),
                "limit_line": next((ln for ln in out.splitlines() if USAGE_LIMIT.search(ln)), ""),
                "stop": stop_summary(root / WORKTREES / key, key),
                "notify_warn": next((ln[2:] for ln in out.splitlines() if ln.startswith(f"⚠ {NOTIFY_ENV}:")), "")}

    def next_key() -> tuple[str, int] | None:
        with lock:
            if state["stop"]:
                return None
            key = next((t["key"] for t in candidates(root) if t["key"] not in tried), None)
            if key is None:                  # an empty queue is not a stop by the limit
                return None
            if max_total and state["spent"] + state["reserved"] + float(budget) > max_total:
                if not state["reserved"]:    # with runs still going, the limit is checked again when one ends
                    state["stop"] = (f"the drain's limit {max_total:g} USD: spent {state['spent']:.2f} USD, the next run "
                                     f"could take {budget} USD")
                return None
            tried.add(key)
            state["reserved"] += float(budget)
            return key, free_slots.pop(0)

    print(f"• drain: {parallel} run(s) at a time, limit {budget} USD per run"
          + (f", {max_total:g} USD in total" if max_total else "") + f"; logs in {logdir.relative_to(root).as_posix()}/")
    with ThreadPoolExecutor(parallel) as ex:
        running = set()
        while True:
            while len(running) < parallel:
                picked = next_key()
                if picked is None:
                    break
                k, slot = picked
                print(f"→ {k} (slot {slot})")
                running.add(ex.submit(one, k, slot))
            if not running:
                break
            finished, running = wait(running, return_when=FIRST_COMPLETED)
            for f in finished:
                r = f.result()
                done.append(r)
                print(f"  {r['line'] or ('exit code ' + str(r['exit']))} ({r['s']} s)")
                with lock:
                    free_slots.append(r["slot"])
                    free_slots.sort()
                    state["reserved"] -= float(budget)
                    state["spent"] += r["cost"]
                    state["fails"] = 0 if r["exit"] in (0, 3) else state["fails"] + 1
                    if r["limit"] and not state["stop"]:
                        state["stop"] = f"{r['key']}: the account's usage limit — the next runs would fail at once"
                        state["limit"] = r
                    elif state["fails"] >= FAILS_IN_A_ROW and not state["stop"]:
                        state["stop"] = f"{FAILS_IN_A_ROW} failed runs in a row — the cause is probably not in one task"
    ran = [r for r in done if r["exit"] != 3]
    ok = [r for r in ran if r["exit"] == 0]
    total = sum(r["cost"] for r in done)
    secs = round(time.monotonic() - t0)
    reset = None
    if state.get("limit"):
        hit = state["limit"]
        reset = reset_time(hit.get("limit_line") or "")
        try:
            (root / LIMIT_FILE).write_text(json.dumps({
                "at": now(), "key": hit["key"], "reset_at": reset.isoformat() if reset else None,
                "message": clean(hit.get("limit_line"), 200), "budget": budget, "parallel": parallel,
                "max_total": max_total, "spent": round(state["spent"], 4), "base": base}, ensure_ascii=False, indent=1) + "\n",
                encoding="utf-8")
        except OSError:
            pass
    write_log(root, {"event": "drain", "started": started, "ended": now(), "parallel": parallel, "runs": len(ran),
                     "ok": len(ok), "cost_usd": round(total, 4), "stopped": state["stop"] or None,
                     **({"reset_at": reset.isoformat()} if reset else {})})
    print(f"\n{'✓' if ran and len(ok) == len(ran) else '•'} drain: {len(ran)} run(s), {len(ok)} finished, "
          f"{len(ran) - len(ok)} with an error; cost {total:.2f} USD; {secs // 60} min {secs % 60} s"
          + (f"\n  stopped: {state['stop']}" if state["stop"] else "\n  the queue is empty")
          + "\n  each task's result: tf status in its worktree (.tf/worktrees/<KEY>); a human does the merge")
    if state.get("limit"):
        print(f"  the account's limit resets {reset.astimezone().strftime('%Y-%m-%d %H:%M %Z')} — resume then: "
              "tf work --drain --resume-after-reset" if reset else
              "  the limit's reset time is unknown (the message gave none) — start the drain again after the reset")
    stops = [r for r in done if r.get("stop")]
    if stops:
        print(f"  waiting for you ({len(stops)}):")
        for r in stops:
            st = r["stop"]
            print(f"    {r['key']}: {st['what']}" + (f" — {st['reason']}" if st.get("reason") else "")
                  + (f" | {st['question']}" if st.get("question") else ""))
            if r.get("notify_warn"):
                print(f"      ⚠ {r['notify_warn']}")
        if not (os.environ.get(NOTIFY_ENV) or "").strip():
            print(f"  (a STOP can be sent to you: set {NOTIFY_ENV} to a command that reads the message on stdin)")
    if not ran:
        return 3
    return 0 if len(ok) == len(ran) else 1


PR_MARK = "tf:pr-round"
PR_READ_FAILURES = 5
CHECK_FAILED = {"FAILURE", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}


def gh(root: Path, *args: str) -> tuple[bool, str]:
    """`gh` (or `TF_WORK_GH`, tests) in the project; (ok, stdout or the error)."""
    cmd = [*shlex.split(os.environ.get("TF_WORK_GH") or "gh"), *args]
    try:
        r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except FileNotFoundError:
        return False, "the gh command (GitHub CLI) is not in PATH"
    except subprocess.TimeoutExpired:
        return False, "gh did not answer in 120 s"
    return (True, r.stdout) if r.returncode == 0 else (False, clean((r.stderr or r.stdout).strip(), 300))


def pr_tasks(root: Path) -> list[tuple[str, dict, str | None]]:
    """(key, task from its worktree, why it is not watched or None) for every task worktree at the `pr` stage."""
    out = []
    for wt in sorted((root / WORKTREES).iterdir()) if (root / WORKTREES).is_dir() else []:
        key = wt.name
        task = load_task(wt, key) if KEY.fullmatch(key) else None
        if not task or task.get("key") != key or task.get("stage") != "pr" or task.get("closed"):
            continue
        why = None
        if task.get("change"):
            why = f"{key}: a pdi cut task — its PR loop belongs to pdi"
        elif task.get("mode") != "auto":
            why = f"{key}: mode {clean(task.get('mode') or 'normal', 30)}, not auto — a human watches its PR"
        elif task.get("weight") == "full":
            why = f"{key}: weight full — a human watches its PR"
        elif u := untrusted_author(root, task, key):   # B5: trust is checked again in every round, not only at the start
            why = u
        out.append((key, task, why))
    return out


def is_bot(login: str, flag) -> bool:
    return bool(flag) or login.endswith("[bot]") or login.startswith("app/")


TEAM_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}   # GitHub: people who can already write to the repository
WITHHELD = ("(withheld: the author is not a collaborator, not in work.trusted_authors and not the gh user — "
            "for a human, not for the agent)")


def pr_trusted(root: Path) -> set[str]:
    """Logins whose PR comments reach the agent besides the repository's team: work.trusted_authors and the gh user."""
    names = _names(config(root).get("trusted_authors"))
    ok, out = gh(root, "api", "user", "--jq", ".login")
    if ok and out.strip():
        names.add(_name(out))
    return names


def pr_signals(root: Path, key: str, seen: set[str], trusted: set[str] | None = None) -> tuple[dict | None, str]:
    """The PR of `story/<key>` and what is new on it; (signals, "") or (None, why: closed, merged, a read error).
    A human's comment from outside the team (association, `trusted`) is kept without its body: `trusted: false`."""
    trusted = pr_trusted(root) if trusted is None else trusted
    ok, out = gh(root, "pr", "view", f"story/{key.lower()}", "--json",
                 "number,state,mergeable,baseRefName,headRefOid,url,statusCheckRollup,comments,reviews")
    if not ok:
        return None, f"read error: {out}"
    try:
        v = json.loads(out)
        number = int(v["number"])
    except (ValueError, KeyError, TypeError):
        return None, "read error: gh pr view gave no PR number"
    state = str(v.get("state") or "")
    if state != "OPEN":
        return {"pr": number, "state": state}, f"PR #{number} is {state.lower() or 'not open'}: nothing to watch"
    failed = []
    for c in v.get("statusCheckRollup") or []:
        if not isinstance(c, dict):
            continue
        verdict = str(c.get("conclusion") or "").upper() if c.get("__typename") != "StatusContext" else \
            str(c.get("state") or "").upper()
        if verdict in CHECK_FAILED:
            failed.append({"name": clean(c.get("name") or c.get("context"), 120),
                           "url": clean(c.get("detailsUrl") or c.get("targetUrl"), 300)})
    comments = []

    def add(cid, kind, login, flag, body, url, when, assoc, **where):
        cid = str(cid)
        if not cid or cid in seen or PR_MARK in str(body or ""):
            return
        human = not is_bot(str(login), flag)
        item = {"id": cid, "kind": kind, "author": clean(login, 60), "human": human, "url": clean(url, 300),
                "at": str(when or ""), **where, "body": str(body or "")[:4000]}
        if human:
            item["trusted"] = str(assoc or "").upper() in TEAM_ASSOCIATIONS or _name(login) in trusted
            if not item["trusted"]:
                item["body"] = WITHHELD
        comments.append(item)

    for c in v.get("comments") or []:
        a = c.get("author") or {}
        add(c.get("id"), "issue", a.get("login", ""), a.get("is_bot"), c.get("body"), c.get("url"), c.get("createdAt"),
            c.get("authorAssociation"))
    for c in v.get("reviews") or []:
        a = c.get("author") or {}
        if (c.get("body") or "").strip() or c.get("state") == "CHANGES_REQUESTED":
            add(c.get("id"), "review", a.get("login", ""), a.get("is_bot"), c.get("body") or f"({c.get('state')})",
                c.get("url"), c.get("submittedAt"), c.get("authorAssociation"))
    ok, out = gh(root, "api", f"repos/{{owner}}/{{repo}}/pulls/{number}/comments?per_page=100")
    if not ok:
        return None, f"read error: {out}"
    try:
        inline = json.loads(out)
    except ValueError:
        return None, "read error: the review comments are not JSON"
    for c in inline if isinstance(inline, list) else []:
        u = c.get("user") or {}
        add(c.get("id"), "review_comment", u.get("login", ""), u.get("type") == "Bot", c.get("body"), c.get("html_url"),
            c.get("created_at"), c.get("author_association"), path=clean(c.get("path"), 200), line=c.get("line"))
    comments.sort(key=lambda c: (not c["human"], c["at"]))
    return {"pr": number, "state": state, "base": clean(v.get("baseRefName"), 100), "head": clean(v.get("headRefOid"), 64),
            "url": clean(v.get("url"), 300), "conflict": v.get("mergeable") == "CONFLICTING", "checks_failed": failed,
            "comments": comments}, ""


def watch_file(root: Path, key: str) -> Path:
    return root / ".tf" / "runs" / key / "pr-watch.json"


def load_watch(root: Path, key: str) -> dict:
    try:
        data = json.loads(watch_file(root, key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {"rounds": int(data.get("rounds") or 0), "seen": [str(x) for x in data.get("seen") or []],
            "handled": str(data.get("handled") or ""), "read_failures": int(data.get("read_failures") or 0),
            "stopped": str(data.get("stopped") or "")}


def save_watch(root: Path, key: str, data: dict) -> None:
    f = watch_file(root, key)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def red_mark(sig: dict) -> str:
    """What a red check or a conflict is about: counted again only on a new head commit."""
    names = sorted(c["name"] for c in sig["checks_failed"])
    return f"{sig['head']}|{int(sig['conflict'])}|{','.join(names)}" if names or sig["conflict"] else ""


def run_prs(root: Path, key: str | None, budget_arg: str | None, dry: bool, reset: bool) -> int:
    """`--prs`: one round per watched task whose PR has something new; see the module's description."""
    if reset:
        if not key or not KEY.fullmatch(key):
            print("✗ --reset needs --key <KEY>")
            return 2
        w = load_watch(root, key)
        w.update(stopped="", read_failures=0, rounds=0)
        save_watch(root, key, w)
        print(f"✓ {key}: the PR watch resumed (rounds counted again from 0)")
        return 0
    cfg = config(root)
    budget = budget_text(budget_arg if budget_arg is not None else cfg.get("budget_usd"))
    if budget is None:
        print(f"✗ give a spending limit above 0 and up to {MAX_RUN_USD} USD per round: tf work --prs --budget <USD>")
        return 2
    limit = cfg.get("pr_rounds")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        print(f"✗ work.pr_rounds \"{clean(limit, 20)}\": a whole number of rounds per task, at least 1")
        return 2
    tasks = [t for t in pr_tasks(root) if key is None or t[0] == key]
    if not tasks:
        print("• no task at the pr stage to watch" + (f" ({clean(key, 64)})" if key else ""))
        return 3
    ran, failed = 0, 0
    trusted: set[str] | None = None      # read once, at the first PR that is read
    for k, _task, why in tasks:
        if why:
            print(f"• {why}")
            continue
        w = load_watch(root, k)
        if w["stopped"]:
            print(f"• {k}: the PR watch stopped ({w['stopped']}). After a look: tf work --prs --reset --key {k}")
            failed += 1
            continue
        if trusted is None:
            trusted = pr_trusted(root)
        sig, note = pr_signals(root, k, set(w["seen"]), trusted)
        if sig is None:
            w["read_failures"] += 1
            if w["read_failures"] >= PR_READ_FAILURES:
                w["stopped"] = f"{PR_READ_FAILURES} failed reads of the PR in a row"
                write_log(root, {"key": k, "event": "pr_watch_stop", "at": now(), "reason": w["stopped"]})
                print(f"✗ {k}: {note}. The PR watch stopped after {PR_READ_FAILURES} failed reads in a row")
                failed += 1
            else:
                print(f"⚠ {k}: {note} ({w['read_failures']}/{PR_READ_FAILURES})")
            if not dry:
                save_watch(root, k, w)
            continue
        w["read_failures"] = 0
        if note:
            print(f"• {k}: {note}")
            if not dry:
                save_watch(root, k, w)
            continue
        red = red_mark(sig)
        if red == w["handled"]:
            red = ""
        if not red:                      # a red check or a conflict already handled on this head: only comments count
            sig = {**sig, "checks_failed": [], "conflict": False}
        outside = [c for c in sig["comments"] if c.get("trusted") is False]
        for c in outside:
            print(f"• {k}: PR #{sig['pr']}: a comment by {c['author']}, outside the team — for a human, not for the agent "
                  f"({c['url']})")
        humans = sum(c["human"] and c.get("trusted") is not False for c in sig["comments"])
        bots = sum(not c["human"] for c in sig["comments"])
        if not red and not humans and not bots:   # comments from outside the team alone start no round
            print(f"• {k}: PR #{sig['pr']}: nothing new" + (" for the agent" if outside else ""))
            if not dry:
                save_watch(root, k, w)
            continue
        what = ", ".join(x for x in (
            "conflict" if sig["conflict"] else "",
            f"{len(sig['checks_failed'])} failed check(s)" if sig["checks_failed"] else "",
            f"{humans} human comment(s)" if humans else "", f"{bots} bot comment(s)" if bots else "") if x)
        if dry:
            print(f"• {k}: PR #{sig['pr']} ({sig['url']}): {what} → round {w['rounds'] + 1} of {limit}")
            ran += 1
            continue
        if w["rounds"] >= limit:
            w["stopped"] = f"work.pr_rounds = {limit} rounds used"
            save_watch(root, k, w)
            write_log(root, {"key": k, "event": "pr_watch_stop", "at": now(), "pr": sig["pr"], "reason": w["stopped"]})
            print(f"✗ STOP {k}: PR #{sig['pr']} still has {what} after {limit} rounds (work.pr_rounds). A human takes over: "
                  f"{sig['url']}")
            failed += 1
            continue
        w["rounds"] += 1
        print(f"→ {k}: PR #{sig['pr']}: {what} — round {w['rounds']} of {limit}")
        code = run_once(root, k, budget, None, False, 0, {"signals": sig, "round": w["rounds"]})
        w["seen"] = sorted(set(w["seen"]) | {c["id"] for c in sig["comments"]})
        if red:
            w["handled"] = red
        save_watch(root, k, w)
        ran += 1
        failed += code != 0
    if failed:
        return 1
    return 0 if ran else 3


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="tf work", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true", help="one task, then stop")
    ap.add_argument("--drain", action="store_true", help="take the queue until it is empty")
    ap.add_argument("--prs", action="store_true", help="one round per task whose open PR has something new")
    ap.add_argument("--reset", action="store_true", help="with --prs --key: resume a stopped PR watch")
    ap.add_argument("--parallel", type=int, default=None, help="with --drain: runs at a time (1–8, default 1)")
    ap.add_argument("--resume-after-reset", action="store_true",
                    help="with --drain: wait for the recorded reset of the account's limit, then drain")
    ap.add_argument("--max-wait-hours", type=float, default=12, help="with --resume-after-reset: the longest wait")
    ap.add_argument("--max-total-usd", type=float, default=None, help="with --drain: the limit of the whole drain")
    ap.add_argument("--key", default=None)
    ap.add_argument("--budget", default=None)
    ap.add_argument("--base", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--slot", type=int, default=0, help=argparse.SUPPRESS)   # given by --drain to each of its runs
    args = ap.parse_args(argv[1:])
    if args.prs:
        return run_prs(Path.cwd(), args.key, args.budget, args.dry_run, args.reset)
    if args.drain and not args.once and not args.key and args.resume_after_reset:
        return resume_after_reset(Path.cwd(), args.budget, args.base, args.parallel, args.max_total_usd,
                                  args.max_wait_hours, args.dry_run)
    if args.drain and not args.once and not args.key:
        return run_drain(Path.cwd(), args.budget, args.base, args.parallel or 1, args.max_total_usd, args.dry_run)
    if not args.once:
        print("✗ usage: tf work --once --budget <USD> [--key <KEY>] [--base <branch>] [--dry-run]\n"
              "       tf work --drain --budget <USD> [--parallel N] [--max-total-usd <USD>] [--base <branch>] [--dry-run]\n"
              "       tf work --prs --budget <USD> [--key <KEY>] [--dry-run] | --prs --reset --key <KEY>")
        return 2
    return run_once(Path.cwd(), args.key, args.budget, args.base, args.dry_run, args.slot)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

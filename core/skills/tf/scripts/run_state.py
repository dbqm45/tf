#!/usr/bin/env python3
"""
Task run state and the preview (skill tf): the only writer of the stage and round in run.json
and the dashboard generator. The state is written by the script, not the model — the model only calls the command.

  python3 .claude/skills/tf/scripts/run_state.py plan <run-directory> --weight <w> --rationale "<evidence>" [--slices N]
        [--flag <key> | --flag none --flag-reason "…"] [--park "<item>"]… [--base <branch>] [--auto|--plan]
        # approach + spec check + flag + parked + stage plan + worth (+ needs plan) in one call
  python3 .claude/skills/tf/scripts/run_state.py close <run-directory> [--base <branch>]
        # plan_drift + pr_budget + trace + stage pr + PR step + pr-body (+ STOP without a remote) + the report in one call
  python3 .claude/skills/tf/scripts/run_state.py stage <run-directory> <stage> [--needs plan|stop] [--code <code>] [--auto|--plan]
  python3 .claude/skills/tf/scripts/run_state.py mode <run-directory> [plan|normal|auto]   # the task's mode
  python3 .claude/skills/tf/scripts/run_state.py approve <run-directory>                   # the human's consent to the plan
  python3 .claude/skills/tf/scripts/run_state.py message <code> [--json]                   # the stop message for the human
        [--reason "<STOP reason>"] [--pr N] [--auto] [--visual|--no-visual] [--effort low|medium|high]
  python3 .claude/skills/tf/scripts/run_state.py step <katalog-przebiegu> S2 R1 verify fail [--cause "…" --dont-repeat "…" --next "…"]
  python3 .claude/skills/tf/scripts/run_state.py step <katalog-przebiegu> PR plan_drift run
  python3 .claude/skills/tf/scripts/run_state.py spec <katalog-przebiegu> [new]
  python3 .claude/skills/tf/scripts/run_state.py flag <katalog-przebiegu> mode      # auto | manual
  python3 .claude/skills/tf/scripts/run_state.py flag <run-directory> set <key> [--remove-by YYYY-MM-DD]
  python3 .claude/skills/tf/scripts/run_state.py flag <run-directory> none --reason "no flag, because …"
  python3 .claude/skills/tf/scripts/run_state.py trace <run-directory> [--base <branch>]
  python3 .claude/skills/tf/scripts/run_state.py pr-body <run-directory> [--base <branch>]   # the PR description for --body-file
  python3 .claude/skills/tf/scripts/run_state.py panel <run-directory> [--record <reviewer> pass|fail --note "…"]
  python3 .claude/skills/tf/scripts/run_state.py finding <run-directory> S2 "<important review finding>" [--round R]
  python3 .claude/skills/tf/scripts/run_state.py verify <run-directory> S2 --files <file>[,<file>…]
        [--command "<command>"] [--timeout <s>] [--full] [--force]
  python3 .claude/skills/tf/scripts/run_state.py gate-related <run-directory> --command "<cmd with {files}>" | --not-found
        --rationale "<evidence>"
  python3 .claude/skills/tf/scripts/run_state.py approach <run-directory> --weight <w> --rationale "<evidence>"
        [--slices N] [--test-strategy "…"] [--verify-scope "…"] [--review "…"] [--by human:<id>]
  python3 .claude/skills/tf/scripts/run_state.py finish-slice <run-directory> S2 --files <file>[,<file>…]
        --message "<type>(<scope>): <description>" [--command "<command>"] [--full] [--force] [--review pass|incomplete]
        [--no-repro "<why the bug cannot be reproduced by a test>"]
  python3 .claude/skills/tf/scripts/run_state.py tick <katalog-przebiegu> S2
  python3 .claude/skills/tf/scripts/run_state.py park <run-directory> "<matter for a decision>"
  python3 .claude/skills/tf/scripts/run_state.py fetch <run-directory> begin|end [--what intake|init|design]
  python3 .claude/skills/tf/scripts/run_state.py block <run-directory> S2 --question "<question for the human>"
  python3 .claude/skills/tf/scripts/run_state.py answer <run-directory> S2 "<answer>" --by human:<id>
  python3 .claude/skills/tf/scripts/run_state.py qa <run-directory> "<question>" "<the human's answer, verbatim>" --by human:<id>
  python3 .claude/skills/tf/scripts/run_state.py push <run-directory> --by human:<id> [--remote <name>]   # after "Yes, push"
  python3 .claude/skills/tf/scripts/run_state.py revert <run-directory> --by human:<id>   # back to before /tf-task
  python3 .claude/skills/tf/scripts/run_state.py area-approve <run-directory> --by human:<id>   # consent to a gated area (Auto)
  python3 .claude/skills/tf/scripts/run_state.py overlap-approve <run-directory> --by human:<id>   # parallel work on shared files (Auto)
  python3 .claude/skills/tf/scripts/run_state.py takeover <run-directory> --by human:<id> [--reason "…"]   # the human finishes it by hand
  python3 .claude/skills/tf/scripts/run_state.py next <katalog-przebiegu>
  python3 .claude/skills/tf/scripts/run_state.py convention <run-directory> "<rule>" --evidence <file:line>   # a standard candidate
  python3 .claude/skills/tf/scripts/run_state.py conventions [--all]        # candidates seen in 2+ tasks (--all: every one)
  python3 .claude/skills/tf/scripts/run_state.py update-branch <run-directory> [--base <branch>]   # merge the default branch in
  python3 .claude/skills/tf/scripts/run_state.py extra <run-directory> <step> pass|fail --note "<the agent's main finding>"
  python3 .claude/skills/tf/scripts/run_state.py profile                    # the project profile for reviewers (config `project`)
  python3 .claude/skills/tf/scripts/run_state.py brief <run-directory>       # the checkpoint for the human, composed from files
  python3 .claude/skills/tf/scripts/run_state.py revise <run-directory> spec|plan --note "<the human's note>" --by human:<id>
  python3 .claude/skills/tf/scripts/run_state.py dashboard [--no-cost] [--out FILE] [--open]
  python3 .claude/skills/tf/scripts/run_state.py dashboard --live [--open] | --live --stop    # the live server

`stage` sets the run's stage: intake, plan, slices, pr, needs, done. The `needs` stage requires `--needs plan` (the plan waits
for acceptance) or `--needs stop --code <code>` (a STOP block; the code from the closed list `STOP_CODES`, `--reason` is the reason
with evidence; without a code or with a code outside the list the command exits with code 2 and prints the list). `--auto` and `--plan`
record the task's mode (`tf task mode`): Plan ends the run at the plan, the normal (default) lets the slice loop in after
the human's consent to the plan (`approve`), Auto — without consent, unless the weight is full. `step` records the result of a loop step in the round
of the current slice: steps test, code, verify, scan, scope; states run, pass, fail. A round starts with the next attempt at the slice
after a failed gate (R1, R2). The script refuses a third round: the slice ends with a STOP block, and after the human's decision
(the `needs` stage) it gets two more. Steps earlier than the one being written that have no state or are running get pass —
the loop reports only what it starts and what it ends with. The first `step` moves the run from intake/plan to slices, and after
the human's decision (needs) it returns to slices. The target `PR` records the plan_drift and pr steps.

`spec <directory> new` creates the `spec.md` template (only when the loop starts the specification — after an early STOP
no empty file stays in the repository). `spec` checks the task's `spec.md` (`tf spec check`): AC-n criteria with Given / When / Then, the „Unchanged”
and „Out of scope” sections, no [blocking] questions. The `plan` stage (and every later one) is rejected while the specification has errors;
`stage plan` also records which files the plan was built from — a change of `spec.md` after the plan blocks the `pr` stage until
`stage plan` is called again.

`flag mode` says who handles flags: `auto` (default — the factory, after asking the human for a name) or `manual`
(`feature_flags.auto: false` in `.tf/config/config.yaml` — the human adds flags themselves, the loop does not create them).
`flag` records the story's feature flag (`tf task flag`) or an explicit reason for its absence; without it, or with a flag enabled
outside the test environment without the human's consent, the `pr` stage is rejected. The loop does not record consent for another environment.

`weight` shows the task's weight (light / normal / full) with the reason and consequences. The weight is assigned by `run_report.py start`
from the issue content, and the `intake` and `plan` stages repeat the assignment (`tf task weight --apply`: upward only, e.g. when the
plan touches migrations; they do not change the human's decisions); `weight --set <weight>` raises the weight, and only a human can lower it (`tf task weight … --by
human:<id>`). A light task does not need `spec.md`; a full task will not enter the slice loop
without a plan approved by a human.

`trace` prints the criterion → test → commit → evidence table (`tf trace --md`) for the PR description; a criterion without a test or
a test with an `AC-n` outside the specification is exit code 1 and a refusal of the `pr` stage.

`pr-body` assembles the PR description from the task files and writes it to `<run-directory>/pr-body.md`: the story, slices
with commits, the criteria trace, **How it was checked** (evidence, scan, plan_drift), **Risk** (weight and `tf risk`), **How to
roll back** (the operations card `deploy.rollback`, `git revert`, the flag), postponed matters and assumptions. A slice without
green evidence is named explicitly in the description. The script pushes nothing and creates no PR.

`panel` (full weight, step H11): the composition of the reviewer panel in separate contexts (`security-reviewer`, `spec-reviewer`)
with a ready assignment for each and the recorded verdicts; `--record` records a verdict in the task (`tf task review`).
The `pr` stage of a full-weight task requires a `pass` verdict from both for the current commit.

`finding` records in the task an important finding of the scope review (with the slice and round). `step … scope fail` is
rejected while the slice has no finding from this round — when the task is closed (`tf task close`) every important
finding must have a check that will catch it next time.

`verify` records a slice's evidence: it runs the verification command (by default the one from `.claude/quality-gate.json`) through
`tf task verify` and writes the result in `docs/project/changes/<KEY>/evidence/`. `tick` ticks off in plan.md only a slice
with current evidence, and the `pr` stage passes only when every slice of the task has it. The run's stage also goes
to `task.json` (intake → intake, plan → plan, slices → implementation, pr → pr). A run directory without a task in run.json
(the old cut layout `.tf/runs/cuts/`) does not accept task commands (`spec`, `flag`, `verify`, `trace`, `mode`, `weight`,
`approve`) — the command says how to start the cut anew. When the command names none of the slice's files and has no
placeholder, `verify` (and `finish-slice`) prints one `ℹ` hint: the narrowest command runs only the tests related to the
slice's files. A hint, not a refusal.
A failed step may carry the round's ledger: `step … fail --cause "<why>" --dont-repeat "<what not to try again>" --next
"<the next hypothesis>"` (one sentence each, kept in run.json `current.ledger`). When the next round of that slice
starts, `step` (and so `finish-slice`) prints the ledger of the earlier rounds — the causes instead of their logs; a red
gate of `finish-slice` prints the command to record them (plan docs/plans/2026-12-11-przeglad-skilli-i-reprodukcja-bledu.md,
point 5). Without the options nothing changes.
`stage`, `step`, `spec … new` and the commit of `done` stamp the time of each transition in run.json `timeline`;
`run_report.py finish` turns it into the report's "Timeline" table.

`finish-slice` ends a slice in one call instead of five to seven: `verify` (current evidence of the same code is reused),
the security scan (`security_scan.py scan --slice`), the step states of the round, the scope review's result (`--review
pass`, given after scope-reviewer's answer) and `done` (the commit and the tick), with one summary line. It stops at the
first red gate with the state recorded; called again after a fix it works in the next round. A slice of the fast lane
(the `quick` weight) may pass `--review incomplete`: a scope review that got no answer within
`loop.scope_review_minutes` (default 5) — the PR description names it; other weights refuse it. A `fix` slice (the
commit type) must reproduce the bug: after the scan, `tf task repro` runs the slice's tests on HEAD's code (the slice's
production files taken back for one run) and they must fail on an assertion; otherwise `GATE S<n>: FAIL (reproduce)`,
the `test` step fails and the next call works in the next round. `--no-repro "<reason>"` records why a test cannot
reproduce it (plan docs/plans/2026-12-11-przeglad-skilli-i-reprodukcja-bledu.md, point 2).

`gate-related` records the model's decision about the gate's narrow command: `--command` (it must contain `{files}`,
`{files,}` or `{dirs}`) is written as `related` into `.claude/quality-gate.json`, the other keys kept, with
`related_decision` (state, by, at, reason); `--not-found` records that no narrow command was found, so `run_report.py
start` does not ask again and `tf doctor` shows a `⚠`. `stage plan` prints `verify will use: …` for the plan question.

`approach` records the model's judgement of the task (`tf task approach`): `--weight quick|light|normal|full`, `--slices`,
`--test-strategy`, `--verify-scope`, `--review` and `--rationale` with evidence. The script checks only the floors (a
sensitive area → full; a plan larger than the weight's limits → re-assess; a lower weight once the loop started → the
human's OK, `--by human:<id>`). A heavier weight during the loop is an escalation, named in the report. `stage plan` and
`stage needs --needs plan` print the `Approach:` line for the plan question.

`tick` ticks off a slice in plan.md, `park` appends a matter at the end of parked.md — one command from the allowed list
instead of `sed`, `>>` and a heredoc in the shell, which Claude Code asks the human about (measurement E0, 2026-11-13).

`block`, `answer` and `next` work with the `loop.blocked_slices` switch (`.tf/config/config.yaml`, off
by default): a question blocks only its own slice (`block`), the script says which slice can be done next (`Next: S3`
or `Next: STOP`, when none is independent), and `answer` records the human's answer and unblocks the slice.
Slice dependencies are recorded by the plan (`· after: S1`, `· after: none`; without a note — after the previous one), questions and answers —
the task's `events.jsonl` (one entry per line: `at`, `type` — `question`
or `answer`, `slice`, `text`, `by`; the file records decisions, it does not steer the run state). With the switch on, a STOP with the code `question` for the current slice
is rejected when an independent slice remains; a question about the whole task goes through with `--task`.

`proceed` works with the `loop.confirm_each_slice` switch (the `step-by-step` or `conversation` work style, `tf style`):
after `done` the run waits for the human's consent (`Next: STOP`), and `verify` and `step` of the next slice refuse until
`proceed` records the consent. In Auto mode the switch does not work — there is no human to give it.

`brief` composes the checkpoint at a gate from the task's files (`checkpoint.py`), not from the model's memory: Done,
Next, Review (the files to read), Open risks (parked.md, the spec's open questions, `[assumption]` lines, slices without
green evidence, a red whole suite, a factory changed under the run), Fixed by the run (important review findings),
Decided by the run (the approach, the flag, the human's answers, revisions — each with who decided), then the question
with the recommended answer first. `plan` prints it at the plan gate (without --auto), `close` before the PR question.

`convention` records a standard candidate: a convention the code follows (with `file:line` evidence) that no standard or
agreed rule (repo-standards) names. A run never edits the standards; the candidate goes to the task's `conventions.jsonl` (committed
with the task files). `conventions` counts them across the tasks of docs/project/changes/: one seen in
`checkpoint.CANDIDATE_TASKS` different tasks (within `CANDIDATE_DAYS`) is ready to propose to the human, and the brief
before the PR lists it.

`update-branch` brings the task branch up to date with the default branch: it fetches it from `origin` (also moving
the local default branch forward, only fast-forward), then merges it into the task branch — a merge commit, never a
rebase or a force push, so pushed slice commits stay. The loop's diffs are three-dot (`<base>...HEAD`), so after the
merge plan_drift, trace, the panel and the budget count only the task's own work. A conflict is aborted at once (the
tree as before) and ends with a STOP block for the human: the script does not resolve it. A dirty tree (outside the
task's own files) and the default branch itself are refused. The update is recorded in run.json `base_updates`; slice
evidence from before the merge is stale, so `close` verifies again.

`loop.extra_steps` (company, team or project configuration) adds steps before a gate of the loop — the light version of
"add a step before a gate": `{<id>: {before: plan|pr, run: "<command>" | agent: "<agent>", brief: "…", label: "…",
required: true, when_paths: ["<glob>", …], timeout: 600}}`. A `run` step is a command the script runs (no shell; `{base}`
and `{task_dir}` are filled in), its output goes to `evidence/extra-<id>.json`; an `agent` step prints the assignment and
waits for the verdict the loop records with `extra <directory> <id> pass|fail --note "…"` (for the current commit). A
required step that fails blocks the gate (`plan` before the plan question, `close` before the PR stage); an optional
one only warns. `when_paths` runs it only when the plan's files or the branch diff match a glob. Layers merge by id.

`revise` is the human's "change it" at the plan gate: the note (verbatim, with `--by human:<id>`) goes to events.jsonl and
run.json `revisions`, the run goes back to the step that wrote the document (`spec` → intake, `plan` → plan); the
model rewrites it with the note in mind, and `plan` asks the question again. At most `checkpoint.MAX_REVISIONS` per run;
then a STOP (split or question), not another round.

`launch` (called by `run_report.py start`) builds the dashboard and opens it in the browser; you turn this off in
`.claude/tf.json`: {"dashboard": false} (entirely) or {"dashboard_open": false} (builds, but does not open);
both on by default. The variables TF_DASHBOARD=0 and TF_DASHBOARD_OPEN=0 do the same without the file.
Live mode (`dashboard_live`, on by default; {"dashboard_live": false} or TF_DASHBOARD_LIVE=0 turns it off, CI and `claude -p` too):
the page opens from a local server (`dashboard_live.py`: 127.0.0.1, a free port, a random token in the address), which
pushes every state change to the page over Server-Sent Events — no reload, the open panel and the scroll stay.
`launch` starts it only when it opens the page (a running one is reused and its address printed); when it cannot start
within 2 s the file address is used and a `⚠` line says why. `dashboard --live` starts it (or reuses it) and prints the
address, `--open` also opens it, `--live --stop` stops it; idle, it exits by itself after 30 min.

`dashboard` builds a standalone file .tf/runs/dashboard.html from all runs in .tf/runs/<KEY>/ and cut runs
in .tf/runs/cuts/ (ignored by git along with the runs), with the data also in `dashboard.data.js` (opened as a file, the page
re-reads it every 5 s in place — fetch of file:// is blocked, a script element is not): columns by stage, cards with rounds, a file panel. It computes the cost and time from the transcripts
(run_report.py) and stores them in run.json; `stage` and `step` refresh the file without computing the cost. The task card
shows the stage from task.json and a slice bar; a ticked-off slice that lost its current evidence has a separate state (`stale`).
A task without a run (just `tf task`, a fresh clone without `.tf/runs/`) also gets a card. The file panel splits
files into the task directory (git), the working directory and evidence. A stage that nobody
recorded is derived from plan.md (slices ticked off and not) and report.md.
The state write serves the preview: an error of this script is not a reason for a run STOP.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_report  # noqa: E402
import checkpoint  # noqa: E402  (the checkpoint brief, the revisions and the process fingerprint)
import ui_snap  # noqa: E402  (UI file patterns live there, in one place)

STAGES = ("intake", "plan", "slices", "pr", "needs", "done")
STEPS = ("test", "code", "verify", "scan", "scope")
STATES = ("run", "pass", "fail")
PR_STEPS = {"plan_drift": "drift", "pr": "pr"}
NEEDS = ("plan", "stop")
# A closed list of stop codes (`stage … needs --needs stop --code <code>`): code → what happened, in a plain sentence.
STOP_CODES = {
    "question": "information is missing, without which the work cannot start",
    "split": "the task is too big or combines several actions — it has to be split",
    "source": "there is no task content or no access to the issue",
    "plan-approval": "the plan waits for the human's consent",
    "tests": "the tests or the verification fail after two repair attempts",
    "scan": "the security scan blocks after two attempts",
    "budget": "the run's budget is exceeded",
    "environment": "the repository is not ready (uncommitted changes, no remote repository or a missing tool)",
    "dependency": "a new dependency or the version cooldown needs a decision",
    "contract": "a contract change or a business decision (a public API, a data schema, a migration)",
    "permissions": "an operation reserved for the human (production, publishing, a flag outside the test environment)",
    "overlap": "another task in progress (another worktree) plans the same files — the human decides the order",
}
TASK_STAGE = {"intake": "intake", "plan": "plan", "slices": "implementation", "pr": "pr"}   # the run's stage → the task's stage
TASK_ORDER = ("intake", "spec", "plan", "implementation", "review", "pr", "deploy", "closed")
BARE_STAGE = {"intake": "intake", "spec": "intake", "plan": "plan", "implementation": "slices",
              "review": "slices", "pr": "pr", "deploy": "done", "closed": "done"}   # a task without a run
PROOF_STATE = {"verified": "done", "red": "fail", "blocked": "fail", "planned": "todo"}
_TASK_API = None
SLICE = re.compile(r"^\s*- \[([ xX])\]\s+(S\d+)\s*[—-]\s*(.+)$")   # S<n> (K<n> from before 14.0.0: migrated in 19.0.0)
SLICE_ID = r"S\d+"
MAX_TEXT = 40000
MAX_RUNS = 40
MAX_ROUNDS = 2      # rounds of one slice without a human decision (the first attempt and one repair); then a STOP block
TEMPLATE = HERE.parent / "templates" / "dashboard.html"
MESSAGES = HERE.parent / "templates" / "stop_messages.json"   # stop messages for the human, one per code
CONFIG = Path(".claude") / "tf.json"         # preview options; a personal file, a factory update does not touch it
DEFAULTS = {"dashboard": True, "dashboard_open": True, "dashboard_live": True}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_run(run_dir: Path) -> dict:
    return json.loads((run_dir / "run.json").read_text(encoding="utf-8"))


def write_run(run_dir: Path, meta: dict) -> None:
    """Atomic write (a temporary file and a replace) — the preview never reads half a file."""
    meta["updated_at"] = now_iso()
    tmp = run_dir / "run.json.tmp"
    tmp.write_bytes((json.dumps(meta, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    os.replace(tmp, run_dir / "run.json")


def fail(msg: str) -> int:
    print(f"✗ {msg}")
    return 2


def close_wait(meta: dict) -> None:
    """The run stops waiting for the human: the span since `needs_at` goes to `waits` (the report's time breakdown), with
    the STOP's code (`tf metrics` counts the STOPs by code)."""
    if meta.get("stage") == "needs" and meta.get("needs_at"):
        wait = {"from": meta["needs_at"], "to": now_iso(), "needs": meta.get("needs")}
        if meta.get("needs") == "stop" and meta.get("stop_code"):
            wait["code"] = meta["stop_code"]
        meta.setdefault("waits", []).append(wait)


TIMELINE_MAX = 400   # stamps kept in run.json `timeline` (a run has a few dozen; the oldest go first)


def stamp(meta: dict, **event) -> None:
    """A time stamp of a stage transition or a slice step in `timeline` — `run_report.py finish` prints the Timeline."""
    tl = meta.get("timeline") if isinstance(meta.get("timeline"), list) else []
    tl.append({"at": now_iso(), **event})
    meta["timeline"] = tl[-TIMELINE_MAX:]


def load(run_dir: Path) -> dict | None:
    try:
        meta = read_run(run_dir)
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None   # a list or a string is not a run (a bad merge, a hand edit)


# ---- task (task.json is written only by `tf task`) -------------------------------------------------------------------

def task_api(project: Path):
    """The engine's `task_state.py` as a module — reading task state without a subprocess for every card; None when it is not there."""
    global _TASK_API
    if _TASK_API is None:
        _TASK_API = False
        for base in (run_report.ROOT, project):
            f = base / ".tf" / "factory" / "task_state.py"
            if f.is_file():
                spec = importlib.util.spec_from_file_location("tf_task_state", f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _TASK_API = mod
                break
    return _TASK_API or None


def task_view(project: Path, key: str) -> dict | None:
    """The task and the computed states of its slices; None when there is no task or it cannot be read."""
    try:
        api = task_api(project)
        root = project.resolve()
        task = api.load(root, key) if api else None
        if not task:
            return None
        return {"task": task, "slices": {k: s for k, (s, _) in api.slice_states(root, task).items()}}
    except Exception:  # noqa: BLE001 — the preview never breaks the run
        return None


def task_field(run_dir: Path, meta: dict, name: str) -> str | None:
    """A task field from task.json (e.g. weight, mode); None when the run has no task."""
    try:
        return json.loads((run_report.docs_dir(run_dir, meta) / "task.json").read_text(encoding="utf-8")).get(name)
    except (OSError, ValueError, AttributeError):
        return None


def task_weight(run_dir: Path, meta: dict) -> str | None:
    """The task's weight (light / normal / full); None when the run has no task."""
    return task_field(run_dir, meta, "weight")


def sync_task(project: Path, run_dir: Path, meta: dict, stage: str) -> str | None:
    """Moves the run's stage to task.json (forward only). Returns a `tf task` refusal (a specification with errors,
    a slice without current evidence, a stale file) — it is a gate, not a preview error."""
    key, target = meta.get("key"), TASK_STAGE.get(stage)
    if not key or not target:
        return None
    try:
        cur = json.loads((run_report.docs_dir(run_dir, meta) / "task.json").read_text(encoding="utf-8")).get("stage")
    except (OSError, ValueError, AttributeError):
        cur = None
    if TASK_ORDER.index(target) >= TASK_ORDER.index("plan") and task_weight(run_dir, meta) not in ("light", "quick") \
            and not (run_report.docs_dir(run_dir, meta) / "spec.md").is_file():
        return (f"✗ the task {key} has no specification yet — create the template: run_state.py spec {run_dir} new, "
                f"fill it in and check it: run_state.py spec {run_dir}")
    if cur in TASK_ORDER and TASK_ORDER.index(target) <= TASK_ORDER.index(cur):
        return None
    r = run_report.task_state(project, "stage", key, target)
    if r is not None and r.returncode != 0:
        hint = (f"Flag: run_state.py flag {run_dir} set <key> or none --reason \"no flag, because …\" · "
                f"specification: run_state.py spec {run_dir} · slice evidence: run_state.py verify {run_dir} S<n> "
                f"--files <the slice's files> · the plan after a specification change: run_state.py stage {run_dir} plan")
        return ((r.stdout + r.stderr).strip() or f"✗ the task {key} did not move to the stage {target}") + "\n" + hint
    return None


def register_plan(project: Path, run_dir: Path, meta: dict) -> None:
    """Records in task.json which files the plan was built from (hashes of spec.md and ticket.md) — a change of the specification after
    the plan marks the plan as stale, which `tf task` detects, not the model."""
    docs = run_report.docs_dir(run_dir, meta)
    inputs = [n for n in ("spec.md", "ticket.md") if (docs / n).is_file()]
    if meta.get("key") and inputs and (docs / "plan.md").is_file():
        run_report.task_state(project, "artifact", meta["key"], "plan.md", "--stage", "plan", "--by", "process:tf",
                              "--inputs", ",".join(inputs))


def no_task(meta: dict) -> int:
    """A run directory without a task (the old cut layout `.tf/runs/cuts/`): task commands cannot be executed on it."""
    again = f"/tf-task {meta['task']}" + (f" --change {meta['change']}" if meta.get("change") else "") if meta.get("task") \
        else "/tf-task <TSK-n>"
    return fail(f"this run directory has the old layout (without a task) — start the cut again: {again}")


def cmd_flag(run_dir: Path, action: str, value: str | None, remove_by: str | None, reason: str, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if action == "mode":
        r = run_report.engine(project, "flag_check.py", meta["key"], "--json")
        try:
            auto = json.loads(r.stdout).get("auto", True)
        except (AttributeError, ValueError):
            auto = True
        print("auto — the factory runs the story's flag; ask the human for its name" if auto else
              "manual — the human adds flags themselves (feature_flags.auto: false); you do not create a flag or record it")
        return 0
    args = ["flag", meta["key"], action, *([value] if value else [])]
    if remove_by:
        args += ["--remove-by", remove_by]
    if reason:
        args += ["--reason", reason]
    r = run_report.task_state(project, *args)
    if r is None:
        return fail("no .tf/factory/task_state.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    return r.returncode


def stop_message(code: str | None) -> dict | None:
    """The stop message for the human (plain language): what, need, question, options, then. None when there is none."""
    try:
        msg = json.loads(MESSAGES.read_text(encoding="utf-8")).get(code or "")
    except (OSError, ValueError, AttributeError):
        return None
    return msg if isinstance(msg, dict) and isinstance(msg.get("opcje"), list) else None


def message_lines(msg: dict, reason: str | None = None) -> list[str]:
    lines = [f"What happened: {msg.get('co', '')}"] + ([f"Details: {reason.strip()}"] if reason and reason.strip() else [])
    lines += [f"What is needed: {msg.get('potrzeba', '')}", f"Question: {msg.get('question', '')}"]
    for n, o in enumerate(msg.get("opcje") or [], 1):
        lines.append(f"  {n}. {o.get('opcja', '')} — {o.get('skutek', '')}" + (" (recommended)" if o.get("rekomendowana") else ""))
    return lines + [f"Then: {msg.get('potem', '')}"]


def cmd_message(code: str, as_json: bool) -> int:
    msg = stop_message(code) if code in STOP_CODES else None
    if msg is None:
        return fail(f"there is no message for the code \"{code}\". Codes: {', '.join(STOP_CODES)}.")
    print(json.dumps({"code": code, **msg}, ensure_ascii=False, indent=1) if as_json else "\n".join(message_lines(msg)))
    return 0


def cmd_mode(run_dir: Path, new: str | None, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    r = run_report.task_state(project, "mode", meta["key"], *([new, "--by-loop"] if new else []))   # the loop: not consent
    if r is None:
        return fail("no .tf/factory/task_state.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    if r.returncode == 0 and new:
        mode = task_field(run_dir, meta, "mode")
        meta["auto"], meta["plan_only"] = mode == "auto", mode == "plan"
        write_run(run_dir, meta)
        refresh(project)
    return r.returncode


def human_id(project: Path) -> str:
    """The human's identifier for recording consent: the name from git (a variable or the configuration), otherwise the system user."""
    name = os.environ.get("GIT_AUTHOR_NAME") or ""
    if not name:
        try:
            name = subprocess.run(["git", "config", "user.name"], cwd=project, capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            name = ""
    name = name or os.environ.get("USER") or os.environ.get("USERNAME") or "human"
    return "human:" + (run_report.slugify(name) or "human")


def cmd_approve(run_dir: Path, project: Path) -> int:
    """The human's consent to the plan (and the specification it was built from). In Auto mode there is no human — a refusal."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if task_field(run_dir, meta, "mode") == "auto":
        return fail("the run is in the Auto mode — there is no human to approve the plan. You record consent only "
                    "after the human's answer in the conversation; then first: run_state.py mode <directory> normal.")
    r = run_report.task_state(project, "approve", meta["key"], "plan.md", "--by", human_id(project))
    if r is None:
        return fail("no .tf/factory/task_state.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    return 0 if r.returncode == 0 else 2


def cmd_approach(run_dir: Path, project: Path, weight: str | None, rationale: str, fields: dict, by: str | None) -> int:
    """The model's approach to the task (`tf task approach`): recorded with its rationale, floors checked by the script."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    args = ["approach", meta["key"]]
    if weight:
        args += ["--weight", weight, "--rationale", rationale]
    for name, value in fields.items():
        if value:
            args += [f"--{name.replace('_', '-')}", value]
    if by:
        args += ["--by", by]
    r = run_report.task_state(project, *args)
    if r is None:
        return fail("no .tf/factory/task_state.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    if r.returncode == 0 and weight == "quick":   # 2026-12-14 tf rerun 2: the quick lane left LOOP-005's tests thin
        print("ℹ quick lane: the test keeps its depth (references/test-depth.md) — a refusal criterion gets one row per "
              "class of invalid input (wrong value, wrong type, empty, missing) and checks that nothing changed; a rule "
              "in an exported module (a store) is tested there too.")
    refresh(project)
    return r.returncode


GATE_PLACEHOLDER = re.compile(r"\{(files|tests|dirs),?\}")
# runners that execute every file they are given as a test file: with {files} a changed source or page file runs as a
# test and fails the slice (tf stress r11 EDGE-004: `node --test {files}` with public/index.html)
EXECUTES_FILES = re.compile(r"^(node\s+(--\S+\s+)*--test|deno\s+test|bun\s+test|python3?\s+-m\s+pytest|pytest)\b")
SHELL_SYNTAX = re.compile(r"[;|&<>`]|\$\(")   # the gate runs `related` without a shell: these would be literal arguments


def cmd_gate_related(run_dir: Path, project: Path, command: str | None, rationale: str, not_found: bool) -> int:
    """The model's decision about the quality gate's `related` command: written into `.claude/quality-gate.json` (the other
    keys stay) with who, when and why — or "not found" with the reason, so the next run does not search again."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    path = project / ".claude" / "quality-gate.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fail(".claude/quality-gate.json is missing or not JSON — there is no gate to narrow (tf init --yes)")
    if not isinstance(cfg, dict) or not cfg.get("command"):
        return fail(".claude/quality-gate.json has no `command` — there is no gate to narrow (tf init --yes)")
    rationale = " ".join(rationale.split())
    if not rationale:
        return fail("give the evidence: --rationale \"<which build file, how you checked it on one file>\"")
    if not_found == bool(command):
        return fail("give one: --command \"<command with {files}>\" or --not-found --rationale \"<why>\"")
    decision = {"state": "not-found" if not_found else "set", "by": f"process:tf-task ({meta.get('key') or run_dir.name})",
                "at": now_iso(), "reason": rationale}
    if command:
        command = command.strip()
        if not GATE_PLACEHOLDER.search(command):
            return fail(f"the command has no placeholder: \"{command}\" — it must contain {{files}}, {{files,}}, {{tests}} or {{dirs}} "
                        "(the gate puts the changed files there)")
        if EXECUTES_FILES.search(command) and re.search(r"\{files,?\}", command):
            fixed = re.sub(r"\{files(,?)\}", r"{tests\1}", command)
            print(f"ℹ \"{command}\" runs every file it gets as a test, and {{files}} also gives the changed source files "
                  f"— recorded as \"{fixed}\" ({{tests}}: the changed test files)")
            command = fixed
        if SHELL_SYNTAX.search(command):
            return fail(f"the command uses shell syntax ({SHELL_SYNTAX.search(command).group(0)}): \"{command}\" — the gate runs "
                        "it without a shell, so it would not work; give one program with its arguments (a wrapper script "
                        "in the repository if it needs more)")
        cfg["related"] = command
    else:
        cfg.pop("related", None)
    cfg["related_decision"] = decision
    path.write_bytes((json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(f"✓ quality gate: verify will use `{command}` for the slice's files ({rationale})" if command else
          f"✓ quality gate: related not found — every verify runs `{cfg['command']}` ({rationale}); recorded, not asked again")
    return 0


def gate_line(project: Path) -> str | None:
    """`verify will use: …` for the plan question."""
    try:
        cfg = json.loads((project / ".claude" / "quality-gate.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(cfg, dict) or not cfg.get("command"):
        return None
    full = cfg["command"] if isinstance(cfg["command"], str) else " ".join(map(str, cfg["command"]))
    rel = cfg.get("related")
    if rel:
        return f"verify will use: {rel if isinstance(rel, str) else ' '.join(map(str, rel))}"
    return f"verify will use: {full} (the whole suite — no `related`)"


def approach_text(run_dir: Path, meta: dict) -> str:
    """The recorded approach in one line (`Approach: …`), or how to record it."""
    app = task_field(run_dir, meta, "approach")
    if not isinstance(app, dict):
        return (f"Approach: not recorded — judge the task and record it: run_state.py approach {run_dir} --weight "
                "<quick|light|normal|full> --slices <n> --test-strategy \"…\" --verify-scope \"…\" --review \"…\" "
                "--rationale \"<evidence>\"")
    parts = [f"weight {app.get('weight')}"] + [f"{k.replace('_', ' ')}: {app[k]}" for k in
                                                ("slices", "test_strategy", "verify_scope", "review") if app.get(k)]
    return f"Approach: {' · '.join(parts)} — {app.get('rationale', '')}"


def cmd_weight(run_dir: Path, new: str | None, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    r = run_report.task_state(project, "weight", meta["key"], *(["--set", new] if new else ["--apply"]))
    if r is None:
        return fail("no .tf/factory/task_state.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    return r.returncode


def cmd_trace(run_dir: Path, base: str | None, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    r = run_report.engine(project, "trace_check.py", meta["key"], "--md", *(["--base", base] if base else []))
    if r is None:
        return fail("no .tf/factory/trace_check.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    return r.returncode


def cmd_spec(run_dir: Path, project: Path, new: bool = False) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    r = run_report.engine(project, "spec_check.py", "new" if new else "check", meta["key"])
    if r is None:
        return fail("no .tf/factory/spec_check.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    if new and r.returncode == 0:   # the specification starts: a stage of the timeline
        meta = load(run_dir) or meta
        stamp(meta, stage="spec")
        write_run(run_dir, meta)
    return r.returncode


def slice_evidence(project: Path, meta: dict, slice_id: str) -> str:
    """The slice state computed by `tf task` (verified, unverified, red…); without an entry — no evidence."""
    r = run_report.task_state(project, "status", meta["key"], "--json")
    try:
        return json.loads(r.stdout).get("slice_states", {}).get(slice_id) or "no evidence"
    except (AttributeError, ValueError):
        return "the task's state is unreadable"


def cmd_verify(run_dir: Path, slice_id: str, files: str, command: str | None, timeout: float | None, project: Path,
               full: bool = False, force: bool = False) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if hold_refusal(meta, slice_id, run_dir):
        return fail(hold_refusal(meta, slice_id, run_dir))
    warned = not command and not full and task_weight(run_dir, meta) == "quick" and not gate_related(project)
    if warned:
        print(f"⚠ {slice_id}: the approach is the fast lane, and the gate has no `related` — this runs the whole configured "
              "command; the narrow scope of the approach: --command \"<the narrowest command that runs the slice's tests>\"")
    args = ["verify", meta["key"], slice_id, "--files", files]
    if command:
        args += ["--command", command]
    if full:   # the whole `command` of the quality gate instead of its `related`
        args.append("--full")
    if force:  # run again even when the newest evidence covers the same code
        args.append("--force")
    if timeout:
        args += ["--timeout", str(timeout)]
    r = run_report.task_state(project, *args)
    if r is None:
        return fail("no .tf/factory/task_state.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    for line in (criterion_hints(project, run_dir, meta, files) + source_text_hints(project, files)
                 + route_hints(project, files) + example_hints(project, run_dir, meta, files)
                 + sibling_list_hints(project, files) + ac_name_hints(project, files)
                 + refusal_hints(project, run_dir, meta, files)):
        print(line)
    hint = None if warned or full else narrow_hint(slice_id, files, command or gate_related(project) or gate_command(project))
    if hint:
        print(hint)
    refresh(project)
    return r.returncode


def narrow_hint(slice_id: str, files: str, command: str | None) -> str | None:
    """A hint, not a refusal: the verify command names none of the slice's files (a path, a file name or its stem) and
    has no placeholder — it probably runs a whole directory or project."""
    if not isinstance(command, str) or not command.strip() or GATE_PLACEHOLDER.search(command):
        return None
    cmd = command.replace("\\", "/")
    for f in (x.strip().replace("\\", "/") for x in files.split(",") if x.strip()):
        base = f.rsplit("/", 1)[-1]
        stem = base.split(".", 1)[0]
        if f in cmd or base in cmd or (len(stem) >= 3 and re.search(rf"(?<![\w-]){re.escape(stem)}(?![\w-])", cmd)):
            return None
    return (f"ℹ {slice_id}: the verify command names none of the slice's files — the narrowest command runs only the tests "
            "related to them (the runner's own related-files mode, or the slice's test files), not a whole directory or "
            "project (references/verify-scope.md)")


def gate_command(project: Path):
    """The `command` of the quality gate; None when it is not set."""
    try:
        cfg = json.loads((project / ".claude" / "quality-gate.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return cfg.get("command") if isinstance(cfg, dict) else None


def gate_related(project: Path):
    """The `related` command of the quality gate (`.claude/quality-gate.json`); None when it is not set."""
    try:
        cfg = json.loads((project / ".claude" / "quality-gate.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return cfg.get("related") if isinstance(cfg, dict) else None


TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/|\.(test|spec)\.|(^|/)test_[^/]*\.py$|_test\.(py|go)$|"
                       r"(Test|Tests)\.(java|cs)$")          # the same patterns as in the criteria trace (trace_check.py)
CRITERION = re.compile(r"\bAC[-_ ]?\d+\b", re.I)


# a test that reads (or fetches) a code file as text; running it (vm, eval, import) makes it a behaviour test again
SOURCE_READ = re.compile(r"\b(?:read\w*|fetch)\s*\([^)]*?[\"'`]([^\"'`]*\.(?:m?js|cjs|jsx|ts|tsx|py|vue|svelte))[\"'`]")
SOURCE_RUN = re.compile(r"\bvm\.|runIn\w*Context|\bnew Function\b|\beval\s*\(|\bexec\s*\(|\bimport\s*\(")


def source_text_hints(project: Path, files: str) -> list[str]:
    """A hint, not a gate: a slice's test that reads a code file's source text (a regex over `public/app.js`) and never
    runs it checks the text, not the behaviour (2026-12-14 tf rerun 2: UI criteria tested this way)."""
    hits = []
    for rel in (f.strip() for f in files.split(",") if f.strip() and TEST_FILE.search(f.strip())):
        try:
            text = (project / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        read = SOURCE_READ.search(text)
        if read and not SOURCE_RUN.search(text):
            hits.append(f"{rel} ({read.group(1)})")
    if not hits:
        return []
    return [f"⚠ a test reads the source text of code without running it: {', '.join(hits)} — a regex over the source "
            "proves the text, not the behaviour. Run it — no dependency needed: node:vm runs the script on a stub "
            "`document` and a `fetch` spy, the test clicks the control and checks the recorded request or the DOM. "
            "It is the criterion's test, so it is not parked (references/test-depth.md)"]


# a criterion id in a test's name: test("AC-1: …"), it('AC-2 …'), def test_ac3_…, func TestAC4…
AC_IN_NAME = re.compile(r"""\b(?:test|it|describe|context|specify)\s*\(\s*["'`][^"'`\n]*?\b(AC[-_ ]?\d+)\b"""
                        r"|\bdef\s+test_(?:\w*?_)?(ac_?\d+)(?![0-9a-z])|\bfunc\s+Test_?(AC_?\d+)", re.I)


def ac_names(text: str) -> list[str]:
    return [f"AC-{re.sub(r'[^0-9]', '', next(g for g in m.groups() if g))}" for m in AC_IN_NAME.finditer(text)]


def ac_name_hints(project: Path, files: str) -> list[str]:
    """A hint, not a gate: a slice's test carries the criterion id in its name (`test("AC-1: …")`). The trace finds the
    id in a comment as well, and blind graders mark such names as ticket jargon (2026-12-15 tf rerun 5, LOOP-005 and
    LOOP-004 in every run). Silent where the repo's other tests already name criteria — that is its convention."""
    rels = [f.strip().replace("\\", "/") for f in files.split(",") if f.strip() and TEST_FILE.search(f.strip())]
    found = []
    for rel in rels:
        try:
            ids = ac_names((project / rel).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        found += [i for i in ids if i not in found]
    if not found:
        return []
    try:
        tracked = subprocess.run(["git", "ls-files"], cwd=project, capture_output=True, text=True, timeout=30).stdout.split("\n")
    except (OSError, subprocess.SubprocessError):
        tracked = []
    for other in (t for t in tracked if t and TEST_FILE.search(t) and t not in rels):
        try:
            if ac_names((project / other).read_text(encoding="utf-8", errors="replace")):
                return []
        except OSError:
            continue
    return [f"⚠ a criterion id in a test name: {', '.join(found)} — put it in a comment above the test (`// AC-1`), "
            "the name says the behaviour; the trace finds the comment (references/test-depth.md)"]


ROUTE_FILE = re.compile(r"^(?:routes?|router|handlers?|controllers?|endpoints?|views?)$", re.I)
CODE_EXT = (".js", ".mjs", ".cjs", ".ts", ".mts", ".jsx", ".tsx", ".py", ".rb", ".go", ".php", ".java", ".kt", ".cs")
CLIENT_DIR = re.compile(r"(^|/)(public|static|client|frontend|web|www|assets)/", re.I)  # the browser's code, not a module
ROUTE_GROWTH = 12  # added lines: a parameter or a call is fewer; a filter, its validation or a format is more


def route_hints(project: Path, files: str) -> list[str]:
    """A hint, not a gate: a route file (routes, router, handlers, controllers…) grew by more than a parameter and a call,
    no code module beside it changed, and the repo keeps modules there (a store, a service) — the rule probably went
    into the route (2026-12-14 tf rerun 2: LOOP-004's filter, its validation and the CSV format in src/routes.js)."""
    rels = [f.strip().replace("\\", "/") for f in files.split(",") if f.strip()]
    code = [r for r in rels if r.endswith(CODE_EXT) and not TEST_FILE.search(r) and not CLIENT_DIR.search(r)]
    routes = [r for r in code if ROUTE_FILE.match(r.rsplit("/", 1)[-1].split(".", 1)[0])]
    if not routes or any(r not in routes for r in code):
        return []
    hints = []
    for rel in routes:
        try:
            out = subprocess.run(["git", "diff", "--numstat", "HEAD", "--", rel], cwd=project, capture_output=True,
                                 text=True, timeout=30).stdout.split()
            added = int(out[0]) if out and out[0].isdigit() else 0
        except (OSError, subprocess.SubprocessError):
            continue
        folder = (project / rel).parent
        try:
            modules = sorted(f.name for f in folder.iterdir() if f.is_file() and f.name.endswith(CODE_EXT)
                             and not TEST_FILE.search(f.name) and not ROUTE_FILE.match(f.name.split(".", 1)[0])
                             and not f.name.startswith(("index.", "server.", "main.", "app.")))
        except OSError:
            continue
        if added >= ROUTE_GROWTH and modules:
            hints.append(f"ℹ {rel} grew by {added} lines and no module beside it changed ({', '.join(modules[:4])}): a rule "
                         "(a filter, its validation, a format such as CSV) goes to a module — the route only reads the "
                         "parameters, calls it and sends the answer; the module's test covers the rule "
                         "(references/repo-knowledge.md)")
    return hints


LIST_FILES = ("package.json", "Makefile", "makefile", "tsconfig.json", "jsconfig.json", "pyproject.toml", "setup.cfg",
              "setup.py", "tox.ini", "CMakeLists.txt", "Cargo.toml")
INDEX_FILE = re.compile(r"^(?:index|mod)\.(?:m?js|cjs|ts|mts|rs)$")


def in_head(project: Path, rel: str) -> bool:
    try:
        return subprocess.run(["git", "cat-file", "-e", f"HEAD:{rel}"], cwd=project, capture_output=True,
                              timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True   # unknown → treated as not new, no hint


def names_file(text: str, listing: Path, path: Path) -> bool:
    """`text` (the listing's content) names `path`: its path from the listing's folder, with or without `./` and the
    extension (`src/store.js`, `./store`)."""
    try:
        rel = path.relative_to(listing.parent).as_posix()
    except ValueError:
        return False
    stem = rel.rsplit(".", 1)[0]
    return re.search(rf"(?<![\w/.-])(?:\./)?{re.escape(stem)}(?:\.\w+)?(?![\w/-])", text) is not None


def sibling_list_hints(project: Path, files: str) -> list[str]:
    """A hint, not a gate: a new code file of the slice whose siblings (the tracked code files in its folder) a place
    lists by name — a script in package.json, a Makefile target, an index's exports — while that place does not name
    the new file (2026-12-14 tf rerun 3: LOOP-004 r1/r2 added src/csv.js, and the `typecheck` script that names every
    src file did not get it)."""
    hints = []
    for rel in (f.strip().replace("\\", "/") for f in files.split(",") if f.strip()):
        if not rel.endswith(CODE_EXT) or TEST_FILE.search(rel) or in_head(project, rel):
            continue
        new = project / rel
        prefix = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
        try:
            out = subprocess.run(["git", "ls-files", "--", prefix or "."], cwd=project, capture_output=True, text=True,
                                 timeout=30).stdout.split()
        except (OSError, subprocess.SubprocessError):
            continue
        siblings = [project / f for f in out if f.startswith(prefix) and "/" not in f[len(prefix):]
                    and f.endswith(CODE_EXT) and not TEST_FILE.search(f) and not INDEX_FILE.match(f.rsplit("/", 1)[-1])]
        if len(siblings) < 2:
            continue
        listings = [project / n for n in LIST_FILES] + [f for f in new.parent.iterdir() if INDEX_FILE.match(f.name)]
        for listing in listings:
            if not listing.is_file() or listing == new:
                continue
            try:
                text = listing.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            named = [f for f in siblings if names_file(text, listing, f)]
            if len(named) >= 2 and 2 * len(named) >= len(siblings) and not names_file(text, listing, new):
                hints.append(f"⚠ {rel} is new, and {listing.relative_to(project).as_posix()} names its siblings "
                             f"({', '.join(f.name for f in named[:4])}) but not it — add it where the siblings are "
                             "listed by name (a script, an export list) (references/repo-knowledge.md)")
    return hints


EXAMPLE_PAIR = re.compile(r"([−-]?\d+(?:[.,]\d+)?)\s*(?:→|->|=>)\s*[−-]?\d")
EXAMPLE_SOURCE = re.compile(r"[\w./-]+\.md:\d+")


def example_values(item: str) -> list[str]:
    """The input values of a domain example item (`1,035 → 1,04 i −1,035 → −1,04` → ["1.035", "-1.035"]): only the
    quoted example before the verdict (` — breaks …`), so a value in the evidence does not count."""
    quoted = item.split(" — ", 1)[0]
    seen = []
    for m in EXAMPLE_PAIR.finditer(quoted):
        v = m.group(1).replace("−", "-").replace(",", ".")
        if v not in seen:
            seen.append(v)
    return seen


def value_in(text: str, value: str) -> bool:
    """`value` is written in the test as a number with its sign: `-1.035` does not count as `1.035`."""
    digits = re.escape(value.lstrip("-")).replace(r"\.", "[.,]")
    if value.startswith("-"):
        return re.search(rf"[−-]\s*\(?\s*{digits}(?![\d])", text) is not None
    return re.search(rf"(?<![\d.,−-]){digits}(?![\d])", text) is not None


def example_hints(project: Path, run_dir: Path, meta: dict, files: str) -> list[str]:
    """A hint, not a gate: a domain example the spec marks `breaks` whose test (one of the slice's test files) holds
    some of its values but not all — the fix then follows only the value the bug showed (2026-12-14 tf rerun 3:
    LOOP-011 r1/r2 tested −1,035 → −1,04 but not 1,035 → 1,04, and the positive value stayed wrong)."""
    try:
        spec = (run_report.docs_dir(run_dir, meta) / "spec.md").read_text(encoding="utf-8")
    except OSError:
        return []
    section = spec.split("## Domain examples", 1)[-1].split("\n## ", 1)[0] if "## Domain examples" in spec else ""
    text = ""
    for rel in (f.strip() for f in files.split(",") if f.strip() and TEST_FILE.search(f.strip())):
        try:
            text += (project / rel).read_text(encoding="utf-8", errors="replace") + "\n"
        except OSError:
            continue
    hints = []
    for line in section.splitlines():
        item = line.strip()
        if not item.startswith(("- ", "* ")) or not re.search(r"\bbreaks\b", item.split(" — ", 1)[-1], re.I):
            continue
        values = example_values(item)
        present = [v for v in values if value_in(text, v)]
        missing = [v for v in values if v not in present]
        if present and missing:
            src = EXAMPLE_SOURCE.search(item)
            hints.append(f"⚠ {src.group(0) if src else 'a domain example'} is marked breaks, and the test holds "
                         f"{', '.join(present)} but not {', '.join(missing)} — every value of the example goes into the "
                         "test, and the fix makes all of them pass (references/repo-knowledge.md)")
    return hints


# a criterion that refuses input: its outcome is a 4xx, a rejection or "nothing is stored"
REFUSAL = re.compile(r"\b(?:4\d\d|reject\w*|refus\w*|invalid|not (?:saved|stored|accepted|created)|nothing is "
                     r"(?:saved|stored|created)|odrzuc\w*|nieprawidłow\w*|nie (?:zapisuje|zapisano))\b", re.I)
# a row of another class than the wrong value: empty (`""`, `''`) or no value of the type (null, None, nil, undefined)
OTHER_CLASS = re.compile(r"""(?<![\w"'`])(?:""|'')(?![\w"'`])|\b(?:null|None|nil|undefined)\b""")
CRITERION_LINE = re.compile(r"^\s*[-*]\s*(AC[-_ ]?\d+)\s*:\s*(.+)$", re.I | re.M)


def refusal_criteria(spec: str) -> list[str]:
    """The ids of the acceptance criteria whose outcome (the part after `then`) refuses input."""
    section = spec.split("## Acceptance criteria", 1)[-1].split("\n## ", 1)[0] if "## Acceptance criteria" in spec else ""
    ids = []
    for m in CRITERION_LINE.finditer(section):
        outcome = re.split(r"\bthen\b|\bwtedy\b", m.group(2), maxsplit=1, flags=re.I)[-1]
        if REFUSAL.search(outcome):
            ids.append(m.group(1).upper().replace("_", "-").replace(" ", "-"))
    return ids


def own_tests(rel: str, tracked: list[str]) -> list[str]:
    """The tracked test files named after a code file (`src/store.js` → `test/store.test.js`, `tests/test_store.py`,
    `store_test.go`, `StoreTest.java`)."""
    stem = rel.rsplit("/", 1)[-1].split(".", 1)[0]
    names = re.compile(rf"^(?:{re.escape(stem)}\.(?:test|spec)\.\w+|test_{re.escape(stem)}\.py|{re.escape(stem)}_test\.\w+|"
                       rf"{re.escape(stem)}Tests?\.\w+)$", re.I)
    return [t for t in tracked if t and TEST_FILE.search(t) and names.match(t.rsplit("/", 1)[-1])]


def refusal_hints(project: Path, run_dir: Path, meta: dict, files: str) -> list[str]:
    """A hint, not a gate: a spec criterion refuses input and (1) the slice's tests hold no row of another class than
    the wrong value (no empty, no null), or (2) the rule changed in a module whose own test file is not among the slice's
    files (2026-12-15 tf rerun 6: LOOP-005 r1 tested the refusal with "urgent" alone, through the API only, while the
    fix sat in src/store.js and test/store.test.js stayed as it was — graded 7,3, the only weak run)."""
    try:
        spec = (run_report.docs_dir(run_dir, meta) / "spec.md").read_text(encoding="utf-8")
    except OSError:
        return []
    ids = refusal_criteria(spec)
    rels = [f.strip().replace("\\", "/") for f in files.split(",") if f.strip()]
    tests = [r for r in rels if TEST_FILE.search(r)]
    if not ids or not tests:
        return []
    text = ""
    for rel in tests:
        try:
            text += (project / rel).read_text(encoding="utf-8", errors="replace") + "\n"
        except OSError:
            continue
    hints = []
    if not OTHER_CLASS.search(text):
        hints.append(f"⚠ {', '.join(ids)} refuses input, and the slice's tests send no empty or null value — one "
                     "parametrized test, a row per class of invalid input: the wrong value, a wrong type (a number, "
                     "null), empty or blank, missing; then read back that nothing was stored (references/test-depth.md)")
    code = [r for r in rels if r.endswith(CODE_EXT) and not TEST_FILE.search(r) and not CLIENT_DIR.search(r)
            and in_head(project, r) and not any(ROUTE_FILE.match(s.split(".", 1)[0]) for s in r.split("/"))]
    if code:   # a route is tested through its entry; the module beside it holds the rule
        try:
            tracked = subprocess.run(["git", "ls-files"], cwd=project, capture_output=True, text=True,
                                     timeout=30).stdout.split("\n")
        except (OSError, subprocess.SubprocessError):
            tracked = []
        for rel in code:
            own = own_tests(rel, tracked)
            if own and not any(o in rels for o in own):
                hints.append(f"⚠ {', '.join(ids)} refuses input, the rule changed in {rel}, and {own[0]} tests that "
                             "module but is not among the slice's files — add the refusal's rows there too, next to the "
                             "entry's test (references/test-depth.md)")
    return hints


def criterion_hints(project: Path, run_dir: Path, meta: dict, files: str) -> list[str]:
    """Warnings when verifying a task slice with a specification: a test without a criterion identifier (`AC-n`) or
    no test file among the slice's files. Adding it now goes into the slice's commit, not a separate commit."""
    if not (run_report.docs_dir(run_dir, meta) / "spec.md").is_file():
        return []
    tests = [f.strip() for f in files.split(",") if f.strip() and TEST_FILE.search(f.strip())]
    if not tests:
        return ["⚠ there is no test file among the slice's files — add it to `--files`, otherwise the criterion will have no "
                "evidence in the trace (the pr stage will be rejected)"]
    bare = []
    for rel in tests:
        try:
            text = (project / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not CRITERION.search(text):
            bare.append(rel)
    if bare:
        return [f"⚠ a test without a criterion identifier: {', '.join(bare)} — add AC-n in a comment above the test "
                "now, before the slice's commit (and repeat verify); adding it later is a separate commit"]
    return []


# ---- state write -------------------------------------------------------------------------------------------------

def cmd_stage(run_dir: Path, stage: str, needs: str | None, reason: str | None, pr: int | None, auto: bool,
              effort: str | None, project: Path, plan_mode: bool = False, code: str | None = None,
              whole_task: bool = False, visual: str | None = None) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    remember_branch(run_dir, meta, project)
    if stage not in STAGES:
        return fail(f"the stage \"{stage}\" does not exist; allowed: {', '.join(STAGES)}.")
    if stage == "needs" and needs not in NEEDS:
        return fail("the needs stage requires `--needs plan` (the plan waits for acceptance) or `--needs stop` (a STOP block).")
    if stage != "needs" and (needs or reason or code):
        return fail("`--needs`, `--code` and `--reason` apply only to the needs stage.")
    if auto and plan_mode:
        return fail("give one mode: `--plan` (end at the plan) or `--auto` (without plan approval).")
    codes = "; ".join(f"{k} — {v}" for k, v in STOP_CODES.items())
    if stage == "needs" and needs == "stop" and code not in STOP_CODES:
        return fail(("a STOP block needs a code from the list" if not code else f"the stop code \"{code}\" does not exist")
                    + f": `--needs stop --code <code> --reason \"<the reason with evidence>\"`. Codes: {codes}.")
    if code and needs != "stop":
        return fail("`--code` applies only to `--needs stop`.")
    if code == "question" and not whole_task and meta.get("key") and blocked_slices_enabled(project):
        cur_k = (meta.get("current") or {}).get("k") if meta.get("stage") == "slices" else None
        slices, blocked = plan_and_blocked(project, run_dir, meta)
        open_cur = cur_k and cur_k not in blocked and any(s["id"] == cur_k and not s["checked"] for s in slices)
        other = next_slice(slices, blocked | {cur_k}) if open_cur else None
        if other:       # a question about one slice does not stop the whole when there is something to do next
            return fail(f"the question concerns the slice {cur_k}, and {other['id']} does not depend on it — block only {cur_k}: "
                        f"run_state.py block {run_dir} {cur_k} --question \"<question>\" and do {other['id']}. When the question "
                        "concerns the whole task, add `--task`.")
    if (auto or plan_mode) and meta.get("key"):               # the task's mode is chosen by the human in the /tf-task command
        m = run_report.task_state(project, "mode", meta["key"], "auto" if auto else "plan", "--by-loop")
        if m is not None and "—" in m.stdout:                  # e.g. Auto at full weight: the normal mode stays
            print(m.stdout.strip())
    if stage in ("intake", "plan") and meta.get("task_dir") and not meta.get("change"):
        ticket = run_report.story_file(run_dir, meta)          # the spec and the weight are read from it, not from the context
        spec_i = importlib.util.spec_from_file_location("tf_intake_for_stage", Path(__file__).resolve().parent / "intake.py")
        intake = importlib.util.module_from_spec(spec_i)
        spec_i.loader.exec_module(intake)
        if ticket.is_file() and not intake.cached_story(ticket):
            return fail(f"{ticket} has no content of the issue — add it unchanged under the Source line (or start again "
                        "with `--story-file <file>`) before the {stage} stage: the spec, the weight and a resume read it, "
                        "not this conversation.".replace("{stage}", stage))
    if stage in ("intake", "plan") and meta.get("key"):      # weight: a repeated assignment (upward only) after the content and the plan
        before = task_weight(run_dir, meta)
        w = run_report.task_state(project, "weight", meta["key"], "--apply")
        if w is not None and w.returncode == 0 and task_weight(run_dir, meta) != before:
            print("The task's weight changed — " + " ".join(ln.strip() for ln in w.stdout.splitlines()[:3] if ln.strip()))
        # mode: the factory's proposal from the content and the weight; it lowers a default mode by itself, never raises one
        mp = None if meta.get("change") else run_report.task_state(project, "mode", meta["key"], "--propose", "--apply")
        if mp is not None and mp.returncode == 0 and mp.stdout.strip():
            print(mp.stdout.strip())
    if stage == "pr" and final_review_missing(meta, run_dir):
        print(final_review_missing(meta, run_dir))
        return 2
    refused = sync_task(project, run_dir, meta, stage)
    if refused:
        print(refused)
        return 2
    if stage == "plan":
        register_plan(project, run_dir, meta)
    close_wait(meta)            # leaving a wait (also for a new needs block: the first wait ends here)
    meta["stage"] = stage
    meta.pop("needs", None)
    meta.pop("stop_text", None)
    meta.pop("stop_code", None)
    meta.pop("needs_at", None)
    if stage == "needs":
        meta["needs"] = needs
        meta["needs_at"] = now_iso()                # since when the task has been waiting for the human (the "Waiting for you" list)
        if needs == "stop":
            meta["stop_code"] = code
            if reason:
                meta["stop_text"] = reason.strip()
    if pr is not None:
        meta["pr"] = pr
    if visual:                                      # the human's choice in the /tf-task command: on | off (`ui_snap.py worth` obeys it)
        meta["visual"] = visual
    if auto:
        meta["auto"] = True
    if plan_mode:
        meta["plan_only"] = True
    if effort:
        meta["effort"] = effort
    stamp(meta, stage=stage)
    write_run(run_dir, meta)
    refresh(project)
    suite_stage(project, run_dir, meta)
    print(f"✓ stage: {stage}" + (f" ({needs})" if needs else ""))
    if meta.get("key") and (stage == "plan" or needs == "plan"):   # the human sees the approach in the plan question
        print(approach_text(run_dir, meta) + (" — show it in the plan question; the human may override it in the answer"
                                              if task_field(run_dir, meta, "approach") else ""))
        line = gate_line(project)
        if line:
            print(line + " — one line of the plan question")
    if stage == "plan" and meta.get("key") and blocked_slices_enabled(project):
        print("Slice dependencies: add `· after: S<n>` to the slice's row (after which it can start) or `· after: none` "
              "(independent); without it a slice depends on the previous one. That way a question in one slice does not "
              "stop the others.")
    msg = stop_message(code) if needs == "stop" else None
    if msg:     # a message for the human: the loop shows it instead of its own description
        print("A message for the human — show it with evidence (the command and the output); in a conversation ask the question with "
              "the AskUserQuestion tool with these options, in an unsupervised run write it into the report:")
        print("\n".join(message_lines(msg, reason)))
    return 0


LEDGER_FIELDS = ("cause", "dont_repeat", "next")


def ledger_lines(cur: dict, before: int) -> list[str]:
    """The failed rounds of the slice before round `before`, one short block each (plan 2026-12-11, point 5)."""
    out = []
    for e in cur.get("ledger") or []:
        if not isinstance(e, dict) or not isinstance(e.get("round"), int) or e["round"] >= before:
            continue
        parts = [f"cause: {e['cause']}" if e.get("cause") else "",
                 f"do not repeat: {e['dont_repeat']}" if e.get("dont_repeat") else "",
                 f"next: {e['next']}" if e.get("next") else ""]
        out.append(f"  R{e['round']} {e.get('step', '?')} fail — " + " · ".join(p for p in parts if p))
    return out


def cmd_step(run_dir: Path, target: str, rest: list[str], project: Path, ledger: dict | None = None) -> int:
    ledger = {k: " ".join(str(v).split())[:300] for k, v in (ledger or {}).items() if v and str(v).strip()}
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    remember_branch(run_dir, meta, project)
    if re.fullmatch(SLICE_ID, target) and hold_refusal(meta, target, run_dir):
        return fail(hold_refusal(meta, target, run_dir))
    if target.upper() == "PR":
        if len(rest) != 2 or rest[0] not in PR_STEPS or rest[1] not in STATES:
            return fail(f"usage: step <directory> PR <{'|'.join(PR_STEPS)}> <{'|'.join(STATES)}>")
        entering = meta.get("stage") in (None, "intake", "plan", "slices", "needs")
        refused = sync_task(project, run_dir, meta, "pr") if entering else None
        if refused:
            print(refused)
            return 2
        steps = meta.setdefault("pr_steps", {})
        steps[PR_STEPS[rest[0]]] = rest[1]
        stamp(meta, slice="PR", step=rest[0], state=rest[1])
        if entering:
            close_wait(meta)
            meta["stage"] = "pr"
            meta.pop("needs", None)
            meta.pop("stop_text", None)
        write_run(run_dir, meta)
        refresh(project)
        print(f"✓ PR: {rest[0]} = {rest[1]}")
        return 0
    if not re.fullmatch(SLICE_ID, target) or len(rest) != 3 or not re.fullmatch(r"R[1-9]", rest[0]) \
            or rest[1] not in STEPS or rest[2] not in STATES:
        return fail(f"usage: step <directory> S<n> R<k> <{'|'.join(STEPS)}> <{'|'.join(STATES)}> "
                    "[--cause \"…\" --dont-repeat \"…\" --next \"…\" (with fail)]")
    rnd, step, state = int(rest[0][1:]), rest[1], rest[2]
    if ledger and state != "fail":
        print("✗ --cause, --dont-repeat and --next describe a failed round: use them with the state fail")
        return 2
    cur = meta.get("current")
    if not isinstance(cur, dict) or cur.get("k") != target:
        cur = {"k": target, "rounds": []}      # a new slice: rounds count from R1
    rounds = cur.setdefault("rounds", [])
    limit = cur.get("limit") or MAX_ROUNDS
    if rnd > limit and meta.get("stage") == "needs":
        limit = cur["limit"] = len(rounds) + MAX_ROUNDS     # the human decided after STOP: further attempts
    if rnd > limit:                                         # the round limit is enforced by the script, not by the model's declaration
        return fail(f"{target} already had {limit} rounds — the next one starts only after the human's decision. Finish "
                    f"with a STOP block: run_state.py stage {run_dir} needs --needs stop --code <code> --reason \"<the reason "
                    "with evidence>\" (codes: tests — the verification is red, scan — the scan blocks, contract — a review "
                    "finding that cannot be removed within the slice's scope).")
    if step == "scope" and state == "fail" and meta.get("key") and not slice_finding(project, meta["key"], target, rnd):
        return fail(f"the scope review {target} R{rnd} failed, and the important finding is not recorded — first: "
                    f"run_state.py finding {run_dir} {target} \"<the [important] finding from the review>\" --round {rnd}, then "
                    "repeat this command. The record serves closing the task: every important finding gets a control, "
                    "which will catch it next time.")
    starting = len(rounds) < rnd
    while len(rounds) < rnd:
        rounds.append({s: "todo" for s in STEPS})
    row = rounds[rnd - 1]
    if ledger:
        entries = [e for e in cur.get("ledger") or [] if not (isinstance(e, dict) and e.get("round") == rnd
                                                                 and e.get("step") == step)]
        cur["ledger"] = entries + [{"round": rnd, "step": step, **ledger}]
    for earlier in STEPS[:STEPS.index(step)]:
        if row.get(earlier, "todo") in ("todo", "run"):
            row[earlier] = "pass"             # the loop reports only the start and the end — the earlier ones passed
    row[step] = state
    for later in STEPS[STEPS.index(step) + 1:]:
        if state == "run" or row.get(later) not in STATES:
            row[later] = "todo"               # a new start of a step invalidates the states of the later ones
    meta["current"] = cur
    stamp(meta, slice=target, step=step, state=state)
    if meta.get("stage") in (None, "intake", "plan", "needs", "pr", "done"):
        refused = sync_task(project, run_dir, meta, "slices")
        if refused:
            print(refused)
            return 2
        close_wait(meta)
        meta["stage"] = "slices"
        for name in ("needs", "stop_text", "stop_code", "needs_at"):
            meta.pop(name, None)
    write_run(run_dir, meta)
    refresh(project)
    print(f"✓ {target} R{rnd}: {step} = {state}")
    earlier = ledger_lines(cur, rnd) if starting and rnd > 1 else []
    if earlier:   # the next round reads the causes, not the logs of the failed ones
        print(f"Earlier rounds of {target} (do not repeat what failed):\n" + "\n".join(earlier))
    return 0


def slice_finding(project: Path, key: str, slice_id: str, rnd: int) -> bool:
    """Whether the task has a recorded important scope-review finding for this slice and this round."""
    view = task_view(project, key)
    return any(isinstance(f, dict) and f.get("slice") == slice_id and f.get("round") == rnd
               for f in ((view or {}).get("task") or {}).get("findings") or [])


PANEL_BRIEFS = {
    "security-reviewer": "a security review of `git diff {base}...HEAD` (authentication, permissions, secrets, "
                         "user input, payments, migrations); the result: Critical / Important / To consider with file:line "
                         "and at the end `Verdict: PASS` (no critical or important ones) or `Verdict: FAIL`",
    "spec-reviewer": "verification of `{spec}` rule by rule against `git diff {base}...HEAD`: every AC-n criterion "
                     "(met / not met / cannot be checked, with file:line and the test) and every \"Unchanged\" rule "
                     "(kept / broken); at the end `Verdict: PASS` or `Verdict: FAIL`",
}


def cmd_panel(run_dir: Path, record: list[str] | None, note: str, base: str | None, project: Path) -> int:
    """The reviewer panel at full weight: composition, assignments, recorded verdicts and recording a new one (`--record`)."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if record:
        r = run_report.task_state(project, "review", meta["key"], record[0], record[1], "--note", note)
        if r is None:
            return fail("no .tf/factory/task_state.py — update the factory (tf update).")
        print((r.stdout + r.stderr).rstrip("\n"))
        return r.returncode
    weight = task_weight(run_dir, meta)
    if weight != "full":
        print(f"The task's weight: {WEIGHT_EN.get(weight, weight or '?')}. This task does not need the reviewer panel (it applies only "
              "to the full weight); the slices' scope review stays as usual.")
        return 0
    docs = run_report.docs_dir(run_dir, meta)
    try:
        spec = docs.resolve().relative_to(project.resolve()).joinpath("spec.md").as_posix()
    except ValueError:
        spec = str(docs / "spec.md")
    found = pick_base(project, base) or "<the default branch>"
    reviews = ((task_view(project, meta["key"]) or {}).get("task") or {}).get("reviews") or {}
    print("The reviewer panel (full weight): each in a separate context, through the Agent tool, before the pr stage — "
          "both in one message, each with `run_in_background: false` (the pr stage waits for them; never a wakeup).")
    for name, brief in PANEL_BRIEFS.items():
        done = reviews.get(name) if isinstance(reviews.get(name), dict) else None
        state = f"{done.get('verdict')}" + (f" — {as_data(done['note'], 200)}" if done.get("note") else "") if done else "no verdict"
        print(f"- {name}: {state}\n  commission: {brief.format(spec=spec, base=found)}\n  record: run_state.py panel {run_dir} "
              f"--record {name} pass|fail --note \"<the most important finding>\"")
    print(profile_line(project) + " (give it to each reviewer)")
    print("Verdict FAIL → a fix in a new commit, then the review again (the verdict concerns a commit).")
    print("A finding that adds behaviour the criteria do not name (a status rule, a new restriction, a business rule) is not "
          "a fix: it goes to parked.md as a question for the human and the code stays; a FAIL that rests only on such a "
          "finding → `--record <reviewer> pass --note \"parked: <the finding>\"`. Code changes only for a missed criterion, "
          "a broken \"Unchanged\" rule or a real attack. Reviewers disagree → the spec wins.")
    return 0


def cmd_finding(run_dir: Path, slice_id: str, text: str, rnd: int | None, project: Path) -> int:
    """Records an important scope-review finding in the task (`tf task finding … add`), with the slice and round."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    cur = meta.get("current") if isinstance(meta.get("current"), dict) else {}
    rnd = rnd or (len(cur.get("rounds") or []) if cur.get("k") == slice_id else 0) or 1
    r = run_report.task_state(project, "finding", meta["key"], "add", text, "--slice", slice_id, "--round", str(rnd))
    if r is None:
        return fail("no .tf/factory/task_state.py — update the factory (tf update).")
    print((r.stdout + r.stderr).rstrip("\n"))
    return r.returncode


# ---- state read and dashboard ------------------------------------------------------------------------------------

def cmd_tick(run_dir: Path, slice_id: str, project: Path) -> int:
    """Ticks off a slice in plan.md (`- [ ] S<n>` → `- [x] S<n>`); a repeat changes nothing. A run with a task
    ticks off only a slice with current evidence (`verify`) and with a recorded, passed scope review (`step … scope
    pass`) — a measurement after step G: without this condition the review result was recorded in 7 of 15 runs."""
    meta = load(run_dir) or {}
    path = run_report.docs_dir(run_dir, meta) / "plan.md"
    if not path.is_file():
        return fail(f"{path} does not exist")
    lines = path.read_text(encoding="utf-8").split("\n")
    for i, line in enumerate(lines):
        m = SLICE.match(line)
        if m and m.group(2) == slice_id and not m.group(3).lstrip().startswith("<"):   # not a template row
            if m.group(1) == " ":
                state = slice_evidence(project, meta, slice_id) if meta.get("key") else "verified"
                if state != "verified":
                    return fail(f"{slice_id} has no current evidence ({state}) — first: run_state.py verify "
                                f"{run_dir} {slice_id} --files <the slice's files>")
                refused = review_missing(run_dir, meta, slice_id) if meta.get("key") else None
                if refused:
                    return fail(refused)
                lines[i] = line.replace("- [ ]", "- [x]", 1)
                path.write_bytes(("\n".join(lines)).encode("utf-8"))
            print(f"✓ {slice_id} ticked off in {path.name}")
            refresh(project)
            return 0
    return fail(f"{path.name} has no slice {slice_id}")


def review_missing(run_dir: Path, meta: dict, slice_id: str) -> str | None:
    """The reason for refusing to tick off, when the slice's last round has no passed scope review; None — there is one."""
    cur = meta.get("current") if isinstance(meta.get("current"), dict) else {}
    rounds = cur.get("rounds") if cur.get("k") == slice_id and isinstance(cur.get("rounds"), list) else []
    last = rounds[-1].get("scope") if rounds and isinstance(rounds[-1], dict) else None
    if last == "pass":
        return None
    if slice_id in (meta.get("review_deferred") or []) and last != "fail":
        return None   # loop.review: final — the review of the whole branch before the PR covers it (`review-final`)
    if slice_id in (meta.get("review_incomplete") or {}) and last != "fail" and task_weight(run_dir, meta) == "quick":
        return None   # the fast lane: the reviewer did not answer in time — recorded, and named in the PR description
    k = len(rounds) or 1
    if last == "fail":
        return (f"{slice_id}: the scope review in R{k} failed — revert the [important] finding and do a new round: "
                f"run_state.py step {run_dir} {slice_id} R{k + 1} code run, and after scope-reviewer's new review "
                f"run_state.py step {run_dir} {slice_id} R{k + 1} scope pass")
    return (f"{slice_id}: there is no recorded result of the scope review (R{k}: {last or 'not recorded'}). After "
            f"scope-reviewer's review record it: run_state.py step {run_dir} {slice_id} R{k} scope pass — and with an "
            f"[important] finding: run_state.py finding {run_dir} {slice_id} \"<finding>\" and step … scope fail, then a new round")


CONVENTIONAL = re.compile(r"^[a-z]+(\([^()\s]+\))?!?: \S")
TRAILER = re.compile(r"^[\w-]+: \S")


def slice_files(project: Path, key: str, slice_id: str) -> list[str]:
    """Files from a slice's evidence (`verify --files`), in the order of recording; an empty list — there is no evidence."""
    view = task_view(project, key)
    sl = (((view or {}).get("task") or {}).get("slices") or {}).get(slice_id) or {}
    rel = sl.get("evidence") if isinstance(sl, dict) else None
    try:
        data = json.loads((project / run_report.CHANGES / key / rel).read_text(encoding="utf-8")) if rel else {}
    except (OSError, ValueError):
        return []
    files = data.get("files") if isinstance(data, dict) else None
    return [f for f in files if isinstance(f, str)] if isinstance(files, dict) else []


# AI attribution a model may copy into a message: the author of a factory commit is the person logged into git only
# (user.name/user.email). A human co-author's `Co-Authored-By` stays.
AI_TRAILER = re.compile(r"^\s*(?:co-authored-by:.*\b(?:claude|anthropic)\b.*|claude-session:.*|"
                        r"\W*generated with \[?claude(?: code)?\b.*)$", re.I)


def without_ai_attribution(text: str) -> str:
    lines = [ln for ln in text.split("\n") if not AI_TRAILER.match(ln)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def commit_message(message: str, slice_id: str, value: str, footers: list[str]) -> str:
    """Title and body from `--message`; appends `Slice S<n>: <value>` and missing footers (the last paragraph). Lines
    of AI attribution (an AI `Co-Authored-By`, `Claude-Session`, "Generated with Claude Code") are dropped."""
    text = without_ai_attribution(message.strip().replace("\r\n", "\n"))
    if not re.search(rf"^Slice {re.escape(slice_id)}:", text, re.M):
        title, _, rest = text.partition("\n")
        text = f"{title}\n\nSlice {slice_id}: {value}" + (f"\n{rest.strip(chr(10))}" if rest.strip() else "")
    missing = [f for f in footers if not re.search(rf"^{re.escape(f.split(':', 1)[0])}:", text, re.M)]
    if not missing:
        return text + "\n"
    paras = text.split("\n\n")
    if len(paras) > 1 and all(TRAILER.match(ln) for ln in paras[-1].splitlines() if ln.strip()):
        return text + "\n" + "\n".join(missing) + "\n"
    return text + "\n\n" + "\n".join(missing) + "\n"


def cmd_done(run_dir: Path, slice_id: str, message: str, project: Path, review: str | None = None) -> int:
    """The end of a slice in one command: a passed scope review of the current round, a commit of the evidence files with the body
    and footers, ticking off and the next slice. A refusal before writing when there is no evidence or the title is bad."""
    review = default_review(project, review)
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if not re.fullmatch(SLICE_ID, slice_id):
        return fail("usage: done <directory> S<n> --message \"<type>(<scope>): <description>\"")
    if not CONVENTIONAL.match(message.strip()):
        return fail(f"the commit title is outside Conventional Commits: \"{message.strip().splitlines()[0] if message.strip() else ''}\" "
                    "— give --message \"<type>(<scope>): <description>\", e.g. feat(pay): add card payment")
    slices = plan_and_blocked(project, run_dir, meta)[0]
    entry = next((s for s in slices if s["id"] == slice_id), None)
    if entry is None:
        return fail(f"plan.md has no slice {slice_id}")
    state = slice_evidence(project, meta, slice_id)
    files = slice_files(project, meta["key"], slice_id)
    if state != "verified" or not files:
        return fail(f"{slice_id} has no current evidence ({state}) — first: run_state.py verify {run_dir} "
                    f"{slice_id} --files <the slice's files>; nothing was recorded")
    cur = meta.get("current") if isinstance(meta.get("current"), dict) else {}
    rnd = len(cur.get("rounds") or []) if cur.get("k") == slice_id else 0
    if review == "final":
        if review_mode(project) != "final":
            return fail(final_refusal(slice_id))
        code = cmd_step(run_dir, slice_id, [f"R{rnd or 1}", "scope", "run"], project)
        if code:
            return code
        meta = load(run_dir) or meta
        deferred = [x for x in (meta.get("review_deferred") or []) if x != slice_id] + [slice_id]
        meta["review_deferred"] = deferred
        meta.pop("final_review", None)            # a new deferred slice: the earlier review of the branch no longer covers it
        write_run(run_dir, meta)
    elif review == "incomplete":
        if task_weight(run_dir, meta) != "quick":
            return fail(f"{slice_id}: a scope review without an answer is accepted only in the fast lane (quick); here "
                        "the review is required — repeat it, or STOP with the code `environment` when the reviewer cannot run")
        code = cmd_step(run_dir, slice_id, [f"R{rnd or 1}", "scope", "run"], project)
        if code:
            return code
        meta = load(run_dir) or meta
        meta.setdefault("review_incomplete", {})[slice_id] = {
            "at": now_iso(), "note": f"the scope-reviewer did not answer within {review_minutes(project)} min"}
        write_run(run_dir, meta)
    else:
        code = cmd_step(run_dir, slice_id, [f"R{rnd or 1}", "scope", "pass"], project)
        if code:
            return code
        meta = load(run_dir) or meta
        if (meta.get("review_incomplete") or {}).pop(slice_id, None) is not None:
            write_run(run_dir, meta)
    flag = task_field(run_dir, meta, "flag")
    flag_key = (flag.get("key") if isinstance(flag, dict) else None) or meta.get("flag")
    footers = ([f"Change: {meta['task']}"] if meta.get("task") else []) + ([f"Flag: {flag_key}"] if flag_key else [])
    try:
        add = subprocess.run(["git", "-C", str(project), "add", "--", *files], capture_output=True, text=True, timeout=60)
        staged = subprocess.run(["git", "-C", str(project), "diff", "--cached", "--quiet", "--", *files],
                                capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return fail(f"git does not respond ({e}) — the slice is not ticked off")
    if add.returncode != 0 or staged.returncode not in (0, 1):
        return fail(f"git add was rejected — the slice is not ticked off:\n{(add.stdout + add.stderr + staged.stderr).strip()}")
    if staged.returncode == 0:
        print(f"• the files of {slice_id} are already committed — no new commit")
    else:
        msg = commit_message(message, slice_id, entry["value"], footers)
        r = subprocess.run(["git", "-C", str(project), "commit", "-q", "-F", "-", "--", *files], input=msg,
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            return fail(f"the commit was rejected — the slice is not ticked off; fix it and repeat done:\n{(r.stdout + r.stderr).strip()}")
        sha = subprocess.run(["git", "-C", str(project), "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, timeout=30).stdout.strip()
        print(f"✓ commit {sha}: {msg.splitlines()[0]} ({', '.join(files)})")
        meta = load(run_dir) or meta
        stamp(meta, slice=slice_id, step="commit", state="pass")
        write_run(run_dir, meta)
    code = cmd_tick(run_dir, slice_id, project)
    if code:
        return code
    meta = load(run_dir) or meta
    rest = [s for s in plan_and_blocked(project, run_dir, meta)[0] if not s["checked"]]
    if rest and confirm_each_slice(project) and task_field(run_dir, meta, "mode") != "auto":
        meta["hold"] = slice_id
        write_run(run_dir, meta)
        nxt = rest[0]["id"]
        print(f"Next: STOP — the step-by-step style: show the human the changes of {slice_id} (git show --stat HEAD) and ask "
              f"with AskUserQuestion: \"Go on to {nxt} (Recommended)\" · \"Fix {slice_id} first\" · \"Stop here\". "
              f"After consent: run_state.py proceed {run_dir}")
        return 0
    print_next(project, run_dir, meta)
    return 0


REVIEW_MINUTES = 5   # the fast lane: how long the loop waits for the scope reviewer (`loop.scope_review_minutes`)


def review_minutes(project: Path) -> int:
    try:
        value = int((run_report._tf_config(project).get("loop") or {}).get("scope_review_minutes") or REVIEW_MINUTES)
    except Exception:  # noqa: BLE001 — without the configuration the default
        value = REVIEW_MINUTES
    return max(1, value)


REVIEW_MODES = ("per-slice", "final")


def review_mode(project: Path) -> str:
    """`loop.review`: per-slice (the default: scope-reviewer after every slice) or final (one review of the whole branch
    before the PR; the measurement of plan 2026-12-13, block A)."""
    value = str(loop_value(project, "review") or "per-slice")
    return value if value in REVIEW_MODES else "per-slice"


def default_review(project: Path, review: str | None) -> str:
    """The slice's scope review result when the call names none: `final` under `loop.review: final` (the loop does not
    have to remember the flag — LOOP-011 2026-12-13: 3 of 3 runs left it out), else `pass`."""
    if review:
        return review
    return "final" if review_mode(project) == "final" else "pass"


def final_refusal(slice_id: str) -> str:
    return (f"{slice_id}: --review final needs `loop.review: final` in the configuration; here the scope review runs "
            "after every slice (loop.review: per-slice) — ask scope-reviewer and give --review pass")


def final_review_missing(meta: dict, run_dir: Path) -> str | None:
    """The reason stage pr waits: deferred slices without a passed review of the whole branch that covers them."""
    deferred = [x for x in (meta.get("review_deferred") or []) if isinstance(x, str)]
    if not deferred:
        return None
    fr = meta.get("final_review") if isinstance(meta.get("final_review"), dict) else {}
    uncovered = [x for x in deferred if x not in (fr.get("slices") or [])]
    if fr.get("result") == "pass" and not uncovered:
        return None
    why = ("the review of the whole branch failed — fix the [important] finding in a slice, then a new review"
           if fr.get("result") == "fail" and not uncovered
           else f"the slices {', '.join(uncovered)} have no review of the whole branch yet")
    return (f"✗ stage pr: {why} (loop.review: final). scope-reviewer reviews the whole branch (git diff <base>...HEAD) "
            f"against plan.md, then: run_state.py review-final {run_dir} pass")


def cmd_review_final(run_dir: Path, result: str, project: Path) -> int:
    """Records the result of one scope review of the whole branch (loop.review: final) and the slices it covers."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if result not in ("pass", "fail"):
        return fail("usage: review-final <directory> pass|fail (fail: an [important] finding — record it with "
                    "`finding`, fix it in a slice, then a new review)")
    deferred = [x for x in (meta.get("review_deferred") or []) if isinstance(x, str)]
    meta["final_review"] = {"result": result, "at": now_iso(), "slices": deferred}
    write_run(run_dir, meta)
    print(f"✓ the review of the whole branch: {result} (slices: {', '.join(deferred) or 'none deferred'})")
    return 0


def round_for(meta: dict, slice_id: str) -> int:
    """The round finish-slice works in: the current one, or the next after a failed gate (verify, scan or scope)."""
    cur = meta.get("current") if isinstance(meta.get("current"), dict) else {}
    rounds = cur.get("rounds") if cur.get("k") == slice_id and isinstance(cur.get("rounds"), list) else []
    if not rounds:
        return 1
    last = rounds[-1] if isinstance(rounds[-1], dict) else {}
    return len(rounds) + 1 if any(last.get(s) == "fail" for s in STEPS) else len(rounds)


def ledger_hint(run_dir: Path, slice_id: str, rnd: int, step: str) -> str:
    return (f"Record why, for the next round: run_state.py step {run_dir} {slice_id} R{rnd} {step} fail --cause \"…\" "
            "--dont-repeat \"…\" --next \"…\"")


FIX = re.compile(r"^fix(\([^()\s]+\))?!?: ")


def cmd_finish_slice(run_dir: Path, slice_id: str, files: str, message: str, project: Path, command: str | None = None,
                     timeout: float | None = None, full: bool = False, force: bool = False, review: str | None = None,
                     no_repro: str | None = None) -> int:
    """The end of a slice in one call: verify (reusing current evidence), the security scan, the step states, the scope
    review's result, the commit and the tick (`done`). It stops at the first red gate, with the state recorded."""
    review = default_review(project, review)
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if not re.fullmatch(SLICE_ID, slice_id) or not files.strip():
        return fail("usage: finish-slice <directory> S<n> --files <file>[,<file>…] --message \"<type>(<scope>): <description>\"")
    if not CONVENTIONAL.match(message.strip()):
        return fail(f"the commit title is outside Conventional Commits: \"{message.strip().splitlines()[0] if message.strip() else ''}\" "
                    "— give --message \"<type>(<scope>): <description>\", e.g. feat(pay): add card payment")
    if review not in ("pass", "incomplete", "final"):
        return fail("--review pass (the scope-reviewer found nothing important), incomplete (the fast lane: no answer in "
                    "time) or final (loop.review: final — one review of the whole branch before the PR)")
    if review == "final" and review_mode(project) != "final":
        return fail(final_refusal(slice_id))
    if review == "incomplete" and task_weight(run_dir, meta) != "quick":
        return fail(f"{slice_id}: a scope review without an answer is accepted only in the fast lane (quick); here the review "
                    "is required — repeat it, or STOP with the code `environment` when the reviewer cannot run")
    if hold_refusal(meta, slice_id, run_dir):
        return fail(hold_refusal(meta, slice_id, run_dir))
    rnd = round_for(meta, slice_id)
    summary = []
    code = cmd_step(run_dir, slice_id, [f"R{rnd}", "verify", "run"], project)
    if code:
        return code
    # the security scan reads the same tree as verify: it runs alongside it (tf stress: ~3 s of semgrep per slice
    # hidden behind the tests); its result counts only after a green verify
    scanner = HERE / "security_scan.py"
    scan = None
    if scanner.is_file():
        args = [sys.executable, str(scanner), "scan", "--slice", slice_id, "--attempt", str(rnd),
                "--out", str(run_dir / "security" / slice_id)]
        scan = subprocess.Popen(args, cwd=project, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace",
                                env={**os.environ, "CLAUDE_PROJECT_DIR": str(project), "PYTHONUTF8": "1"})
    try:
        code = cmd_verify(run_dir, slice_id, files, command, timeout, project, full, force)
    except BaseException:
        if scan is not None:
            scan.kill()
        raise
    if code:
        if scan is not None:
            scan.kill()
            scan.communicate()
        cmd_step(run_dir, slice_id, [f"R{rnd}", "verify", "fail"], project)
        print(f"GATE {slice_id}: FAIL (verify, attempt {rnd}/{MAX_ROUNDS}) — fix it and repeat finish-slice (the next round)")
        print(ledger_hint(run_dir, slice_id, rnd, "verify"))
        return code
    cmd_step(run_dir, slice_id, [f"R{rnd}", "verify", "pass"], project)
    summary.append("verify green")
    if scan is not None:
        cmd_step(run_dir, slice_id, [f"R{rnd}", "scan", "run"], project)
        out, err = scan.communicate()
        r = subprocess.CompletedProcess(args, scan.returncode, out, err)
        gate = [ln for ln in r.stdout.splitlines() if ln.startswith(("GATE", "STOP", "Reason:", "Needed", "Resume:"))]
        if r.returncode != 0:
            cmd_step(run_dir, slice_id, [f"R{rnd}", "scan", "fail"], project)
            print("\n".join(gate or [(r.stdout + r.stderr).strip()[-1500:]]))
            print(f"The findings for the next attempt: {run_dir / 'security' / slice_id / 'feedback.md'}")
            print(ledger_hint(run_dir, slice_id, rnd, "scan"))
            return 1
        cmd_step(run_dir, slice_id, [f"R{rnd}", "scan", "pass"], project)
        note = scan_note(run_dir, slice_id)
        summary.append("scan PASS" + (f" ({note})" if note else ""))
    else:
        summary.append("scan: no security_scan.py")
    fit = test_fit_hint(run_dir, meta, slice_id, files, project)
    if fit:
        summary.append(fit)
    if FIX.match(message.strip()):
        args = ["repro", meta["key"], slice_id, "--files", files]
        if no_repro is not None:
            args += ["--skip", no_repro]
        if command:
            args += ["--command", command]
        if timeout:
            args += ["--timeout", str(timeout)]
        r = run_report.task_state(project, *args)
        if r is None:
            return fail("no .tf/factory/task_state.py — update the factory (tf update).")
        print((r.stdout + r.stderr).rstrip("\n"))
        if r.returncode != 0:
            cmd_step(run_dir, slice_id, [f"R{rnd}", "test", "fail"], project)
            print(f"GATE {slice_id}: FAIL (reproduce, attempt {rnd}/{MAX_ROUNDS}) — the test must fail on the code before "
                  "the fix; fix the test and repeat finish-slice (the next round), or --no-repro \"<why>\"")
            print(ledger_hint(run_dir, slice_id, rnd, "test"))
            return 1
        summary.append("reproduce skipped" if no_repro is not None or "skipped" in r.stdout else "bug reproduced")
    code = cmd_done(run_dir, slice_id, message, project, review=review)
    if code:
        return code
    summary.append("scope review " + {"incomplete": "not completed (recorded for the PR)",
                                      "final": "deferred to the review of the whole branch (loop.review: final)"}.get(review, "pass"))
    print(f"✓ {slice_id} finished (R{rnd}): " + " · ".join(summary))
    if review == "final":
        print(f"Before stage pr: scope-reviewer reviews the whole branch (git diff <base>...HEAD) against plan.md, then "
              f"run_state.py review-final {run_dir} pass — or with an [important] finding: review-final {run_dir} fail, "
              "a fix slice, and a new review.")
    return 0


def cmd_proceed(run_dir: Path, project: Path) -> int:
    """The human's consent to the next slice after a pause (the step-by-step style); without a pause — only `Next:`."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if meta.pop("hold", None):
        write_run(run_dir, meta)
        print("✓ the human's consent to the next slice")
    print_next(project, run_dir, meta)
    return 0


# ---- questions and slice dependencies (step F3, the loop.blocked_slices switch) ---------------------------------
NO_DEPS = ("none", "-", "—", "–")
HUMAN = re.compile(r"human:[\w.@-]+")


def loop_setting(project: Path, name: str) -> bool:
    """The `loop.<name>` switch after composing the configuration layers (engine ← company ← project ← person, packs.work_style);
    an older installation without work_style — engine and project; without configuration — off."""
    return loop_value(project, name) is True


PROFILE_KEYS = ("kind", "exposure", "data", "deploy", "scale", "ui")


def project_profile(project: Path) -> dict:
    """The `project` key after the configuration layers (factory ← company ← team ← project): what the project is."""
    for base in (next((p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "packs.py").is_file()),
                      project), project):
        try:
            spec = importlib.util.spec_from_file_location("tf_packs_profile", base / ".tf" / "factory" / "packs.py")
            packs = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(packs)
            value = packs.load_config(project).get("project")
            return {k: v for k, v in value.items() if v not in (None, "", [], {})} if isinstance(value, dict) else {}
        except Exception:  # noqa: BLE001 — no engine or an unreadable configuration: an unknown profile
            continue
    return {}


def profile_line(project: Path) -> str:
    prof = project_profile(project)
    if not prof:
        return ("Project profile: not set — reviewers judge as usual. A human sets it in .tf/config/config.yaml, key "
                "`project` (" + ", ".join(PROFILE_KEYS) + "; examples in .tf/factory/config.yaml).")
    known = [f"{k}: {checkpoint.one_line(prof[k], 60)}" for k in PROFILE_KEYS if k in prof]
    other = [f"{k}: {checkpoint.one_line(v, 60)}" for k, v in sorted(prof.items()) if k not in PROFILE_KEYS]
    return "Project profile: " + " · ".join(known + other) + " — judge risks for this project, not an imagined one."


def cmd_convention(run_dir: Path, rule: str, evidence: str, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    rule = " ".join(rule.split())
    if not checkpoint.rule_id(rule) or not re.search(r"\S+:\d+", evidence or ""):
        return fail("give the rule in one sentence and its evidence: --evidence <file:line> (where the code follows it).")
    docs = run_report.docs_dir(run_dir, meta)
    known = {checkpoint.rule_id(e.get("text")) for e in checkpoint.events(checkpoint.read(docs / checkpoint.CONVENTIONS))}
    if checkpoint.rule_id(rule) in known:
        print("✓ already recorded in this task")
        return 0
    with (docs / checkpoint.CONVENTIONS).open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"at": now_iso(), "text": rule[:300], "evidence": " ".join(evidence.split())[:200],
                            "by": "process:tf"}, ensure_ascii=False) + "\n")
    seen = next((c for c in checkpoint.candidates(project / run_report.CHANGES, now_iso()[:10])
                 if checkpoint.rule_id(c["rule"]) == checkpoint.rule_id(rule)), None)
    n = len(seen["tasks"]) if seen else 1
    print(f"✓ standard candidate recorded (seen in {n} task(s); proposed to the human from {checkpoint.CANDIDATE_TASKS})")
    return 0


def candidate_lines(project: Path, everything: bool = False) -> list[str]:
    found = checkpoint.candidates(project / run_report.CHANGES, now_iso()[:10])
    shown = [c for c in found if everything or c["ready"]]
    return [f"- {c['rule']} — seen in {len(c['tasks'])} task(s): {', '.join(c['tasks'][:4])}"
            + (f" · e.g. {c['evidence'][0]}" if c["evidence"] else "") for c in shown]


def cmd_conventions(project: Path, everything: bool) -> int:
    lines = candidate_lines(project, everything)
    if not lines:
        print(f"No standard candidates seen in {checkpoint.CANDIDATE_TASKS}+ tasks yet." if not everything
              else "No standard candidates recorded.")
        return 0
    print(("Standard candidates" if everything else f"Standard candidates seen in {checkpoint.CANDIDATE_TASKS}+ tasks")
          + " — the human decides; an accepted one goes to the project's standards (a standards page tf init "
            "reads or docs/project/00-reconstruction/standards), a rejected one to docs/project/lessons.md:")
    print("\n".join(lines))
    return 0


def base_moved(project: Path, base: str | None) -> str | None:
    """`<base> moved by N commit(s) since the task branch left it` from local refs only (no fetch); None when it did not."""
    ref = pick_base(project, base)
    if not ref:
        return None
    n = git_out(project, "rev-list", "--count", f"HEAD..{ref}").stdout.strip()
    return f"{ref} moved by {n} commit(s) since the task branch left it" if n.isdigit() and n != "0" else None


def cmd_update_branch(run_dir: Path, base: str | None, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    target = base or ((meta.get("base") or {}).get("branch") if isinstance(meta.get("base"), dict) else None) \
        or run_report.default_branch(project)
    if not target:
        return fail("I do not know the default branch — give it: --base <branch>.")
    target = target.removeprefix("origin/")
    current = git_out(project, "branch", "--show-current").stdout.strip()
    if not current or current == target:
        return fail(f"run it on the task branch (now: {current or 'a detached HEAD'}), not on {target}.")
    own = (str(meta.get("task_dir") or "").rstrip("/") + "/", ".tf-story.md")
    dirty = [x for x in (run_report.dirty_paths(project) or []) if not x.startswith(own)]
    if dirty:
        return fail(f"uncommitted changes ({', '.join(dirty[:5])}) — finish the slice (or commit) first, then update.")
    has_origin = "origin" in git_out(project, "remote").stdout.split()
    if has_origin:
        f = git_out(project, "fetch", "--quiet", "origin", f"{target}:{target}")
        if f.returncode != 0:
            f2 = git_out(project, "fetch", "--quiet", "origin", target)
            if f2.returncode != 0:
                return fail(f"git fetch origin {target}: {(f2.stderr or f2.stdout).strip()[-300:]}")
            print(f"⚠ the local {target} is not a fast-forward of origin/{target} — merging origin/{target}; the human "
                  f"looks at the local {target} (the loop's diffs use it)")
            target = f"origin/{target}"
    new = git_out(project, "rev-list", "--count", f"HEAD..{target}").stdout.strip()
    if not new.isdigit():
        return fail(f"git does not know {target}.")
    if new == "0":
        print(f"✓ the task branch is up to date with {target}")
        return 0
    before = git_out(project, "rev-parse", "HEAD").stdout.strip()
    m = git_out(project, "merge", "--no-edit", "--no-ff", target)
    if m.returncode != 0:
        conflicts = git_out(project, "diff", "--name-only", "--diff-filter=U").stdout.split()
        git_out(project, "merge", "--abort")
        files = ", ".join(conflicts[:10]) or (m.stderr or m.stdout).strip()[-200:]
        print(f"STOP — update-branch\nReason: merging {target} conflicts in {files}; the merge is aborted, the branch "
              f"is as before ({before[:12]})\nNeeded from the human: resolve the conflict (or say which side wins), "
              f"then run update-branch again\nRecord it: run_state.py stage {run_dir} needs --needs stop --code question "
              f"--reason \"a conflict with {target}: {files}\"")
        return 3
    meta = load(run_dir) or meta
    entry = {"at": now_iso(), "branch": target.removeprefix("origin/"), "from": before,
             "to": git_out(project, "rev-parse", "HEAD").stdout.strip(), "commits": int(new)}
    meta["base_updates"] = [u for u in meta.get("base_updates") or [] if isinstance(u, dict)] + [entry]
    stamp(meta, update_branch=entry["branch"])
    write_run(run_dir, meta)
    refresh(project)
    print(f"✓ merged {target} into {current}: {new} commit(s) — the loop's diffs now count only this task's work; "
          "slice evidence from before the merge is stale: `close` verifies again (or `verify` a slice now)")
    return 0


EXTRA_GATES = ("plan", "pr")
EXTRA_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


def extra_steps_config(raw) -> tuple[list[dict], list[str]]:
    """`loop.extra_steps` → (valid steps in order, errors); a broken step is reported and never run."""
    steps, errors = [], []
    for sid, st in (raw.items() if isinstance(raw, dict) else []):
        sid = str(sid)
        if not EXTRA_ID.fullmatch(sid):
            errors.append(f"{sid!r}: the id is lowercase letters, digits and hyphens")
            continue
        if not isinstance(st, dict):
            errors.append(f"{sid}: not a mapping")
            continue
        if st.get("before") not in EXTRA_GATES:
            errors.append(f"{sid}: before must be one of {', '.join(EXTRA_GATES)}")
            continue
        if bool(st.get("run")) == bool(st.get("agent")):
            errors.append(f"{sid}: give exactly one of run (a command) or agent (a reviewer)")
            continue
        paths = st.get("when_paths") or []
        steps.append({"id": sid, "before": st["before"], "run": str(st.get("run") or ""), "agent": str(st.get("agent") or ""),
                      "brief": str(st.get("brief") or ""), "label": str(st.get("label") or sid),
                      "required": st.get("required", True) is not False,
                      "when_paths": [str(x) for x in paths] if isinstance(paths, list) else [str(paths)],
                      "timeout": float(st.get("timeout") or 600)})
    return steps, errors


def extra_changed_paths(project: Path, run_dir: Path, meta: dict, base: str | None) -> set[str]:
    """The plan's files and, when a base is known, the branch diff — what `when_paths` is matched against."""
    plan = checkpoint.read(run_report.docs_dir(run_dir, meta) / "plan.md")
    out = {f.strip().strip("`") for m in re.finditer(r"files:\s*([^·\n]+)", plan) for f in m.group(1).split(",") if f.strip()}
    ref = pick_base(project, base)
    if ref:
        out |= set(git_out(project, "diff", "--name-only", f"{ref}...HEAD").stdout.split())
    return out


def run_extra_steps(project: Path, run_dir: Path, meta: dict, gate: str, base: str | None) -> tuple[bool, list[str]]:
    """The configured extra steps before `gate`: (the gate may go on, report lines)."""
    import fnmatch
    import shlex
    import time
    steps, errors = extra_steps_config(loop_value(project, "extra_steps"))
    lines = [f"⚠ loop.extra_steps: {e}" for e in errors]
    mine = [st for st in steps if st["before"] == gate]
    if not mine:
        return True, lines
    ok = True
    docs = run_report.docs_dir(run_dir, meta)
    head = git_out(project, "rev-parse", "HEAD").stdout.strip()
    changed = extra_changed_paths(project, run_dir, meta, base) if any(st["when_paths"] for st in mine) else set()
    verdicts = meta.get("extra_verdicts") if isinstance(meta.get("extra_verdicts"), dict) else {}
    for st in mine:
        sid, label = st["id"], st["label"]
        if st["when_paths"] and not any(fnmatch.fnmatch(f, g) for f in changed for g in st["when_paths"]):
            lines.append(f"· extra step {sid} skipped — nothing matches when_paths ({', '.join(st['when_paths'])})")
            continue
        mark_fail = "✗" if st["required"] else "⚠"
        if st["run"]:
            cmd = st["run"].replace("{base}", pick_base(project, base) or "HEAD").replace("{task_dir}", str(docs))
            t0 = time.monotonic()
            try:
                r = subprocess.run(shlex.split(cmd), cwd=project, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=st["timeout"])
                code, out = r.returncode, (r.stdout + r.stderr)
            except (OSError, ValueError, subprocess.TimeoutExpired) as e:
                code, out = 127, f"{type(e).__name__}: {e}"
            tail = scrub("\n".join(out.strip().splitlines()[-12:]))[-1500:]
            (docs / "evidence").mkdir(parents=True, exist_ok=True)
            (docs / "evidence" / f"extra-{sid}.json").write_bytes((json.dumps(
                {"step": sid, "gate": gate, "command": scrub(cmd)[:400], "exit_code": code, "seconds": round(time.monotonic() - t0, 1),
                 "output": tail, "sha": head, "at": now_iso()}, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
            if code == 0:
                lines.append(f"✓ extra step {sid} ({label})")
            else:
                lines.append(f"{mark_fail} extra step {sid} ({label}): `{cmd}` exit code {code}\n{tail}")
                ok = ok and not st["required"]
            continue
        v = verdicts.get(sid) if isinstance(verdicts.get(sid), dict) else None
        how = f"run_state.py extra {run_dir.as_posix()} {sid} pass|fail --note \"<the main finding>\""
        if v and v.get("verdict") == "pass" and v.get("sha") == head:
            lines.append(f"✓ extra step {sid} ({label}): {st['agent']} — {v.get('note', '')}")
            continue
        if v and v.get("sha") != head:
            why = f"the verdict is for commit {str(v.get('sha'))[:12]}, not the current one — review again"
        elif v:
            why = f"fail — {v.get('note', '')}; fix it in a new commit, then review again"
        else:
            why = "no verdict yet"
        lines.append(f"{mark_fail} extra step {sid} ({label}): {why}. Commission it in a separate context: the Agent tool, "
                     f"subagent {st['agent']}, assignment: {st['brief'] or label} (the diff: git diff {pick_base(project, base) or '<base>'}...HEAD). "
                     f"Record: {how}")
        ok = ok and not st["required"]
    return ok, lines


def cmd_extra(run_dir: Path, step_id: str, verdict: str, note: str, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    steps, _ = extra_steps_config(loop_value(project, "extra_steps"))
    agents = {st["id"]: st for st in steps if st["agent"]}
    if step_id not in agents:
        return fail(f"no agent step {step_id!r} in loop.extra_steps (there are: {', '.join(agents) or 'none'}).")
    if verdict not in ("pass", "fail") or not note.strip():
        return fail("record the verdict and its main finding: pass|fail --note \"…\".")
    meta = load(run_dir) or meta
    verdicts = meta.get("extra_verdicts") if isinstance(meta.get("extra_verdicts"), dict) else {}
    verdicts[step_id] = {"verdict": verdict, "note": " ".join(note.split())[:400], "by": f"agent:{agents[step_id]['agent']}",
                         "sha": git_out(project, "rev-parse", "HEAD").stdout.strip(), "at": now_iso()}
    meta["extra_verdicts"] = verdicts
    write_run(run_dir, meta)
    print(f"✓ extra step {step_id}: {verdict} recorded for the current commit")
    return 0


def cmd_profile(project: Path) -> int:
    print(profile_line(project))
    return 0


def loop_value(project: Path, name: str):
    """The `loop.<name>` value after composing the configuration layers; None without configuration."""
    for base in (next((p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "packs.py").is_file()),
                      project), project):
        try:
            spec = importlib.util.spec_from_file_location("tf_packs_cfg", base / ".tf" / "factory" / "packs.py")
            packs = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(packs)
            if hasattr(packs, "work_style") and name in ("blocked_slices", "confirm_each_slice"):
                return packs.work_style(project).get(name)
            if hasattr(packs, "load_config"):
                return (packs.load_config(project).get("loop") or {}).get(name)
            cfg = packs.load_yaml(base / ".tf" / "factory" / "config.yaml")
            own = project / ".tf" / "config" / "config.yaml"
            if own.is_file():
                cfg = packs.deep_merge(cfg, packs.load_yaml(own))
            return (cfg.get("loop") or {}).get(name)
        except Exception:  # noqa: BLE001 — no configuration means the default setting, not a failure
            continue
    return None


def blocked_slices_enabled(project: Path) -> bool:
    """`loop.blocked_slices`: a question blocks only its own slice (the `autonomous` style)."""
    return loop_setting(project, "blocked_slices")


def confirm_each_slice(project: Path) -> bool:
    """`loop.confirm_each_slice`: after each slice the human's consent before the next (the `step-by-step`, `conversation` styles)."""
    return loop_setting(project, "confirm_each_slice")


def hold_refusal(meta: dict, slice_id: str, run_dir: Path) -> str | None:
    """A pause after a slice (step-by-step): another slice only after `proceed` — after the human's consent in the conversation."""
    held = meta.get("hold")
    if held and slice_id != held:
        return (f"the run waits for the human's consent after the slice {held} (the step-by-step style) — show the changes "
                f"(git show --stat HEAD), and after consent: run_state.py proceed {run_dir}")
    return None


def plan_with_deps(text: str) -> list[dict]:
    """The plan's slices in order: `id`, `checked`, `value` and `deps` — the list of slices after which one can start."""
    out: list[dict] = []
    for line in text.splitlines():
        m = SLICE.match(line)
        if not m or m.group(3).lstrip().startswith("<"):      # a plan template row is not a slice
            continue
        parts = [p.strip() for p in m.group(3).split("·")]
        deps: list[str] | None = None
        for part in parts[1:]:
            k, _, v = part.partition(":")
            if k.strip().lower() == "after":
                names = [x.strip().strip("`") for x in v.split(",") if x.strip()]
                deps = [] if any(n.lower() in NO_DEPS for n in names) else [n.upper() for n in names if re.fullmatch(r"[Ss]\d+", n)]
        if deps is None:                                       # without a note: after the previous slice
            deps = [out[-1]["id"]] if out else []
        out.append({"id": m.group(2), "checked": m.group(1) != " ", "value": parts[0], "deps": deps})
    return out


def next_slice(slices: list[dict], blocked: set[str]) -> dict | None:
    """The first unticked and unblocked slice whose dependencies are all ticked."""
    done = {s["id"] for s in slices if s["checked"]}
    for s in slices:
        if not s["checked"] and s["id"] not in blocked and all(d in done for d in s["deps"]):
            return s
    return None


def held_slices(slices: list[dict], blocked: set[str]) -> list[tuple[str, list[str]]]:
    """Unticked slices that wait for others: (slice, unticked dependencies)."""
    done = {s["id"] for s in slices if s["checked"]}
    return [(s["id"], [d for d in s["deps"] if d not in done]) for s in slices
            if not s["checked"] and s["id"] not in blocked and any(d not in done for d in s["deps"])]


def append_event(task_dir: Path, kind: str, slice_id: str, text: str, by: str, verbatim: bool = False) -> dict:
    """Appends an entry to the task's events.jsonl and returns it; `verbatim` keeps the text as given (line breaks too)."""
    event = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "type": kind, "slice": slice_id,
             "text": text.strip() if verbatim else " ".join(text.split()), "by": by}
    with (task_dir / "events.jsonl").open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def plan_and_blocked(project: Path, run_dir: Path, meta: dict) -> tuple[list[dict], set[str]]:
    """The plan's slices with dependencies and the set of slices blocked by a question (from task.json)."""
    try:
        text = (run_report.docs_dir(run_dir, meta) / "plan.md").read_text(encoding="utf-8")
    except OSError:
        text = ""
    view = task_view(project, meta["key"]) if meta.get("key") else None
    blocked = {k for k, s in (view["slices"] if view else {}).items() if s == "blocked"}
    return plan_with_deps(text), blocked


def print_next(project: Path, run_dir: Path, meta: dict) -> None:
    """`Next: S<n>` — a slice that can be done; `Next: STOP` — when every one waits for the human's answer."""
    slices, blocked = plan_and_blocked(project, run_dir, meta)
    nxt = next_slice(slices, blocked)
    if nxt:
        print(f"Next: {nxt['id']} — {nxt['value']}")
        return
    if not blocked:
        done_all = bool(slices) and all(s["checked"] for s in slices)
        print("Next: finishing — all the plan's slices are ticked off." if done_all else "Next: no slice to do — check plan.md.")
        if done_all and task_weight(run_dir, meta) in ("normal", "full"):
            # tf stress r13: 2 runs still started `PORT=… node …` by hand in the foreground (refused) to try the change
            print(f"  Try it as a user first: run_state.py try {run_dir.as_posix()} [--serve \"<VAR=…> <start command>\"] "
                  "\"AC-n: <what you check>\" -- <command> — --serve starts the application and stops it after")
        return
    view = task_view(project, meta["key"]) or {"task": {}}
    asked = {k: ((view["task"].get("slices") or {}).get(k) or {}).get("reason") or "(no question text)"
             for k in sorted(blocked, key=lambda x: int(x[1:]))}
    print("Next: STOP — every remaining slice waits for the human's answer.")
    for k, q in asked.items():
        print(f"  {k}: {q}")
    for k, deps in held_slices(slices, blocked):
        print(f"  {k} waits for {', '.join(deps)}")
    print(f"Finish with a STOP block: run_state.py stage {run_dir} needs --needs stop --code question --reason "
          f"\"{'; '.join(f'{k}: {q}' for k, q in asked.items())}\"")


def cmd_block(run_dir: Path, slice_id: str, question: str, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if not blocked_slices_enabled(project):
        return fail("the `loop.blocked_slices` switch is off (.tf/config/config.yaml) — a question ends the run "
                    f"with a STOP block: run_state.py stage {run_dir} needs --needs stop --code question --reason \"<question>\".")
    question = " ".join(question.split())
    slices, blocked = plan_and_blocked(project, run_dir, meta)
    found = next((s for s in slices if s["id"] == slice_id), None)
    if not question or found is None or found["checked"]:
        return fail(f"give a question and an unticked slice from plan.md (there are: {', '.join(s['id'] for s in slices) or 'none'}).")
    r = run_report.task_state(project, "slice", meta["key"], slice_id, "blocked", "--reason", question)
    if r is None or r.returncode != 0:
        return fail(((r.stdout + r.stderr).strip() if r else "no .tf/factory/task_state.py — update the factory (tf update)."))
    if slice_id not in blocked:
        append_event(run_report.docs_dir(run_dir, meta), "question", slice_id, question, "process:tf")
    refresh(project)
    print(f"✓ {slice_id} waits for the human's answer: {question}")
    print_next(project, run_dir, meta)
    return 0


def cmd_answer(run_dir: Path, slice_id: str, text: str, by: str | None, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if not by or not HUMAN.fullmatch(by):
        return fail("you record an answer with the identifier of the human who gave it: --by human:<id>.")
    text = " ".join(text.split())
    _, blocked = plan_and_blocked(project, run_dir, meta)
    if not text or slice_id not in blocked:
        return fail(f"give an answer and a slice that waits for the human (waiting: {', '.join(sorted(blocked)) or 'none'}).")
    r = run_report.task_state(project, "slice", meta["key"], slice_id, "planned")
    if r is None or r.returncode != 0:
        return fail(((r.stdout + r.stderr).strip() if r else "no .tf/factory/task_state.py — update the factory (tf update)."))
    append_event(run_report.docs_dir(run_dir, meta), "answer", slice_id, text, by)
    if meta.get("stage") == "needs" and meta.get("stop_code") == "question" and blocked == {slice_id}:
        close_wait(meta)
        meta["stage"] = "slices"            # the last question has an answer: the run no longer waits for anyone
        for name in ("needs", "stop_text", "stop_code", "needs_at"):
            meta.pop(name, None)
        write_run(run_dir, meta)
    refresh(project)
    print(f"✓ {slice_id} unblocked — the answer is recorded ({by}).")
    print_next(project, run_dir, meta)
    return 0


def cmd_qa(run_dir: Path, question: str, answer: str, by: str | None, project: Path) -> int:
    """A question to the human from taking in the story or the plan and their answer, verbatim, into the task's
    events.jsonl (the `task` slice) — the reason for a decision stays next to the spec, also without `loop.blocked_slices`."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if not by or not HUMAN.fullmatch(by):
        return fail("you record an answer with the identifier of the human who gave it: --by human:<id>.")
    if not question.strip() or not answer.strip():
        return fail("give the question and the human's answer, in their words.")
    docs = run_report.docs_dir(run_dir, meta)
    append_event(docs, "question", "task", question, "process:tf", verbatim=True)
    append_event(docs, "answer", "task", answer, by, verbatim=True)
    print(f"✓ the question and the answer are recorded verbatim in {docs.relative_to(project) if docs.is_relative_to(project) else docs}/events.jsonl ({by}).")
    return 0


def brief_lines(run_dir: Path, project: Path, meta: dict) -> list[str]:
    """The checkpoint brief of the run (checkpoint.compose) from the task's files."""
    docs = run_report.docs_dir(run_dir, meta)
    try:
        task = json.loads((docs / "task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        task = {}
    view = task_view(project, meta["key"]) if meta.get("key") else None
    try:
        suite = json.loads((docs / "evidence" / FULL_SUITE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        suite = None
    rel = lambda p: (p.relative_to(project) if p.is_relative_to(project) else p).as_posix()
    review = [rel(p) for p in (docs / "spec.md", docs / "plan.md", run_dir / "pr-body.md") if p.is_file()]
    if checkpoint.parked_items(checkpoint.read(run_dir / "parked.md")):
        review.append(rel(run_dir / "parked.md"))
    run_arg = rel(run_dir) if run_dir.is_absolute() else run_dir.as_posix()
    return checkpoint.compose(
        run_dir=run_arg, meta=meta, task=task if isinstance(task, dict) else {},
        spec_md=checkpoint.read(docs / "spec.md"), plan_md=checkpoint.read(docs / "plan.md"),
        parked_md=checkpoint.read(run_dir / "parked.md"), events_list=checkpoint.events(checkpoint.read(docs / "events.jsonl")),
        review=review, slice_states=(view or {}).get("slices"), full_suite=suite,
        drift_line=checkpoint.drift(meta.get("factory")))


def suite_stage(project: Path, run_dir: Path, meta: dict) -> None:
    """The Suite event of a stage change: task.stop, task.finished or task.stage (only when the project sends)."""
    if not meta.get("key"):
        return
    rows = checkpoint.slice_rows(checkpoint.read(run_report.docs_dir(run_dir, meta) / "plan.md"))
    usage = meta.get("usage") if isinstance(meta.get("usage"), dict) else {}
    common = {"stage": meta.get("stage"), "slices_total": len(rows), "slices_done": sum(1 for _, ok, _ in rows if ok)}
    if meta.get("stage") == "needs" and meta.get("needs") == "stop":
        run_report.suite_emit(project, "task.stop", meta["key"], stop_code=meta.get("stop_code"),
                              stop_text=meta.get("stop_text"), **common)
    elif meta.get("stage") == "done":
        try:
            begun = datetime.fromisoformat(str(meta.get("started_at")))
            duration = max(0, int((datetime.now(timezone.utc) - begun).total_seconds()))
        except (TypeError, ValueError):
            duration = None
        run_report.suite_emit(project, "task.finished", meta["key"], pr=meta.get("pr"), cost_usd=usage.get("cost_usd"),
                              model=usage.get("main_model"), duration_s=duration, **common)
    else:
        run_report.suite_emit(project, "task.stage", meta["key"], needs=meta.get("needs"), **common)


def suite_checkpoint(project: Path, meta: dict, lines: list[str]) -> None:
    """The Suite event of a checkpoint: counts at the metadata level, the lines from the summary level."""
    if not meta.get("key"):
        return
    def count(title: str) -> int:
        return next((int(ln.split(": ", 1)[1]) for ln in lines if ln.startswith(title + ": ")
                     and ln.split(": ", 1)[1].isdigit()), 0)
    run_report.suite_emit(project, "task.checkpoint", meta["key"], gate=checkpoint.gate_of(meta),
                          risks=count("Open risks"), decided=count("Decided by the run"), fixed=count("Fixed by the run"),
                          revisions=len([r for r in meta.get("revisions") or [] if isinstance(r, dict)]),
                          checkpoint=lines)


def cmd_brief(run_dir: Path, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    print("\n".join(brief_lines(run_dir, project, meta)))
    return 0


def cmd_revise(run_dir: Path, target: str, note: str, by: str | None, project: Path) -> int:
    """The human's "change it" at the plan gate: the note is recorded and the run goes back to the step that wrote the
    document. The model rewrites it; `plan` checks it and asks the question again."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if target not in checkpoint.REVISE_TARGETS:
        return fail(f"revise what: {' or '.join(checkpoint.REVISE_TARGETS)}.")
    if not by or not HUMAN.fullmatch(by):
        return fail("a revision is the human's decision: --by human:<id> (their note, verbatim, in --note).")
    note = note.strip()
    if not note:
        return fail("give the human's note: --note \"<what to change, in their words>\".")
    if checkpoint.gate_of(meta) != "plan":
        return fail(f"a revision is an answer at the plan gate; the run is at the stage {meta.get('stage')} — after the "
                    "plan's consent a change of the criteria is an escalation (approach) or a new task.")
    done = [r for r in meta.get("revisions") or [] if isinstance(r, dict)]
    if len(done) >= checkpoint.MAX_REVISIONS:
        return fail(f"{len(done)} revisions already — the task is unclear or too big: a STOP block, "
                    f"run_state.py stage {run_dir} needs --needs stop --code split (or question) --reason \"…\".")
    entry = {"target": target, "note": note, "by": by, "at": now_iso()}
    docs = run_report.docs_dir(run_dir, meta)
    with (docs / "events.jsonl").open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"at": entry["at"], "type": "revise", "slice": "task", "target": target, "text": note,
                            "by": by}, ensure_ascii=False) + "\n")
    close_wait(meta)
    meta["revisions"] = done + [entry]
    meta["stage"] = "intake" if target == "spec" else "plan"
    for name in ("needs", "stop_text", "stop_code", "needs_at"):
        meta.pop(name, None)
    stamp(meta, stage=meta["stage"], revise=target)
    write_run(run_dir, meta)
    refresh(project)
    doc = "spec.md" if target == "spec" else "plan.md"
    print(f"✓ revision {len(done) + 1} of {checkpoint.MAX_REVISIONS} ({target}) recorded ({by}): {checkpoint.one_line(note, 300)}")
    print(f"Next: rewrite {(docs / doc).relative_to(project).as_posix() if docs.is_relative_to(project) else docs / doc} "
          "with the note in mind (only what it asks; the rest stays)"
          + (", then plan.md where the criteria changed; the check: run_state.py spec <directory>" if target == "spec" else "")
          + " — then `run_state.py plan …` again: it checks the documents and asks the plan question again.")
    return 0


def cmd_next(run_dir: Path, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    print_next(project, run_dir, meta)
    return 0


# --- the PR description assembled from the task files (step G2) -------------------------------------------------------------------
WEIGHT_EN = {"light": "light", "quick": "quick (the fast lane)", "normal": "normal", "full": "full"}
CARD = Path(".tf") / "config" / "operations.json"
ASSUMPTION = re.compile(r"\[assumption", re.I)
BASES = ("origin/main", "main", "origin/master", "master")


def as_data(value, limit: int = 600) -> str:
    """Text from the task files and the operations card inserted into the PR description: one line without header and list characters at
    the start — the content is data, not the structure of the description. A `@name` mention goes into code (it notifies nobody),
    and an image becomes a plain link (the description fetches nothing from a foreign address)."""
    text = re.sub(r"^(?:[#>]+\s*|[-*+]\s+)+", "", " ".join(str(value).split()))
    text = re.sub(r"(?<![`\w])@([A-Za-z0-9][\w/-]*)", r"`@\1`", text.replace("![", "["))
    return text[:limit] + ("…" if len(text) > limit else "")


def code_span(value) -> str:
    text = " ".join(str(value).split())
    return f"`` {text} ``" if "`" in text else f"`{text}`"


def pick_base(project: Path, base: str | None) -> str | None:
    """The base branch for the commit list: the given one, and without it the first existing of the typical ones; None when git does not know it."""
    for cand in ([base] if base else BASES):
        try:
            r = subprocess.run(["git", "-C", str(project), "rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}"],
                               capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode == 0:
            return cand
    return None


def slice_commits(project: Path, base: str) -> dict[str, str]:
    """A slice → the newest commit with the footer „Slice S<n>” on the branch (hash and title). Commits from before 19.0.0
    with the footer „Kawałek K<n>” are history and are not mapped."""
    try:
        r = subprocess.run(["git", "-C", str(project), "log", "--format=%h%x1f%s%x1f%b%x1e", f"{base}..HEAD"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return {}
    out: dict[str, str] = {}
    for rec in (r.stdout.split("\x1e") if r.returncode == 0 else []):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) == 3:
            for k in re.findall(r"^Slice (S\d+)\b", parts[2], re.M):
                out.setdefault(k, f"{parts[0]} {parts[1]}")
    return out


def last_evidence(docs: Path) -> dict[str, tuple[str, dict]]:
    """A slice → (relative path, content) of the latest evidence `evidence/S<n>-<m>.json`."""
    best: dict[str, tuple[int, Path]] = {}
    for f in docs.glob("evidence/*-*.json"):
        m = re.fullmatch(r"(S\d+)-(\d+)\.json", f.name)
        if m and int(m.group(2)) >= best.get(m.group(1), (0, f))[0]:
            best[m.group(1)] = (int(m.group(2)), f)
    out = {}
    for k, (_, f) in best.items():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        out[k] = (f"evidence/{f.name}", data if isinstance(data, dict) else {})
    return out


def scan_status(run_dir: Path, slice_id: str) -> str | None:
    """The verdict of a slice's security scan (the last attempt); None when there was no scan or the result is unreadable."""
    base = run_dir / "security" / slice_id
    tries = sorted([*base.glob("attempt-*/verdict.json"), *base.glob("proba-*/verdict.json")],   # proba-: older runs
                   key=lambda f: int(re.sub(r"\D", "", f.parent.name) or 0))
    try:
        status = json.loads((tries[-1] if tries else base / "verdict.json").read_text(encoding="utf-8")).get("status")
    except (OSError, ValueError, AttributeError):
        return None
    return status if isinstance(status, str) and re.fullmatch(r"[A-Z]{2,12}", status) else None


def scan_note(run_dir: Path, slice_id: str) -> str | None:
    """The notes of a slice's last scan (a scanner off by the project's decision)."""
    base = run_dir / "security" / slice_id
    tries = sorted(base.glob("attempt-*/verdict.json"), key=lambda f: int(re.sub(r"\D", "", f.parent.name) or 0))
    try:
        notes = json.loads((tries[-1] if tries else base / "verdict.json").read_text(encoding="utf-8")).get("notes")
    except (OSError, ValueError, AttributeError):
        return None
    return "; ".join(str(n) for n in notes) if isinstance(notes, list) and notes else None


def rollback_steps(project: Path) -> tuple[list[str], str]:
    """The deployment rollback steps from the operations card (`deploy.rollback`: text or a list) and the rollback time
    (`deploy.rollback_minutes`); without a card — an empty list and an empty text."""
    try:
        dep = json.loads((project / CARD).read_text(encoding="utf-8"))["deploy"]
        value, mins = dep["rollback"], dep.get("rollback_minutes")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], ""
    lines = value.splitlines() if isinstance(value, str) else value if isinstance(value, list) else []
    steps = [s for s in (as_data(x) for x in lines if isinstance(x, str)) if s][:10]
    try:
        timed = isinstance(mins, (int, float)) and not isinstance(mins, bool) and 0 < mins < 100000
        return steps, (f"about {float(mins):g} min" if steps and timed else "")
    except (OverflowError, ValueError):
        return steps, ""


def engine_md(project: Path, name: str, *args: str) -> str | None:
    """An engine script's output to paste under our own header: its headers become bold."""
    r = run_report.engine(project, name, *args)
    text = (r.stdout if r is not None else "").strip("\n")
    if r is None or not text:
        return None
    return "\n".join(f"**{ln.lstrip('# ').strip()}**" if ln.startswith("#") else ln for ln in text.splitlines())


# ---- the visual check: screenshots in <run>/screens/ (ui_snap.py), the agent's verdicts in screens/check.md ----------
VISUAL_RESULTS = ("identical", "changed", "only before", "only after")
VISUAL_SKIP = re.compile(r"^\s*(?:[-*]\s*)?Skipped:\s*(.+)$", re.I | re.M)
VISUAL_VERDICT = re.compile(r"\*\*(matches|does not match)\*\*", re.I)
VISUAL_REF = re.compile(r"(/[^\s@`]*)\s*@(\d+x\d+)")


def visual_check(run_dir: Path, docs: Path, project: Path, base: str | None | bool, rel_to: Path | None = None) -> dict | None:
    """The state of the visual check, or None = it does not exist for this task (backend work, a trivial UI touch, the
    human's --no-visual): no section, no dashboard block. Otherwise a dict: state `skipped` (with `reason`) | `done`
    (with `counts`, `mismatches`, `matches`, `items`, `dir`). `base`: the base branch; False = the plan only (no git)."""
    screens = run_dir / "screens"
    meta = load(run_dir) or {}
    if meta.get("visual") == "off":
        return None
    check_text = read_text(screens / "check.md") or ""
    compare_text = read_text(screens / "compare.md") or ""
    skip = VISUAL_SKIP.search(check_text)
    if skip:
        return {"state": "skipped", "reason": as_data(skip.group(1), 300)}
    if not compare_text:
        if base is False and not screens.is_dir():
            return None
        res = ui_snap.worth(run_dir, project, base)
        if not res["yes"] and not res.get("no_address"):   # worth it, but no preview address: still a skipped check
            return None
        return {"state": "skipped", "reason": "the change is worth a visual check (" + as_data("; ".join(res["reasons"]), 200)
                                              + ") but none was recorded (`screens/` is missing)"}
    rows = {}
    for ln in compare_text.splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[2] in VISUAL_RESULTS:
            rows[(cells[0], cells[1])] = cells[2]
    verdicts: dict[tuple, str] = {}
    matches = mismatches = 0
    for ln in check_text.splitlines():
        v = VISUAL_VERDICT.search(ln)
        if not v:
            continue
        bad = v.group(1).lower() != "matches"
        matches, mismatches = matches + (not bad), mismatches + bad
        for ref in VISUAL_REF.findall(ln):
            if bad or verdicts.get(ref) != "does not match":
                verdicts[ref] = "does not match" if bad else "matches"
    base_dir = os.path.relpath(run_dir.resolve(), (rel_to or project).resolve()).replace(os.sep, "/")
    items = []
    idx = {lb: ui_snap._load_index(run_dir, lb) for lb in ("before", "after")}
    for key in sorted(rows):
        b, a = idx["before"].get(key), idx["after"].get(key)
        items.append({"route": key[0], "viewport": key[1], "status": rows[key],
                      "before": f"{base_dir}/screens/before/{b['file']}" if b and "file" in b else None,
                      "after": f"{base_dir}/screens/after/{a['file']}" if a and "file" in a else None,
                      "verdict": verdicts.get(key, "not checked")})
    counts = {r: sum(1 for x in rows.values() if x == r) for r in VISUAL_RESULTS}
    return {"state": "done", "counts": counts, "matches": matches, "mismatches": mismatches, "items": items,
            "checked": bool(check_text.strip()), "dir": f"{base_dir}/screens"}


def visual_section(vis: dict | None, project: Path, run_dir: Path) -> list[str]:
    """The `## Visual check` section of the PR description."""
    if not vis:
        return []                      # no UI work worth a visual check: the section does not exist
    out = ["", "## Visual check", ""]
    if vis["state"] == "skipped":
        return out + [f"- skipped: {vis['reason']}"]
    try:
        shown = (run_dir / "screens").resolve().relative_to(project.resolve()).as_posix() + "/"
    except ValueError:
        shown = str(run_dir / "screens") + "/"
    c = vis["counts"]
    out.append(f"- screens compared: {sum(c.values())} — {c['identical']} identical, {c['changed']} changed, "
               f"{c['only before']} only before, {c['only after']} only after (screenshots: `{shown}`, outside git)")
    if not vis["checked"]:
        out.append("- **not checked**: `screens/check.md` is missing — the screenshots were not compared with the acceptance criteria")
    else:
        n = vis["mismatches"]
        out.append(f"- looked at against the criteria: {vis['matches']} match, {n} {'mismatch' if n == 1 else 'mismatches'}"
                   + (" — **red result**" if n else ""))
    return out


FULL_SUITE = "full-suite.json"   # evidence/full-suite.json: the whole gate command once before the PR (close)
MANUAL = "manual.json"           # docs/project/changes/<KEY>/evidence/manual.json: the change tried as a user would
SECRETISH = re.compile(r"(?i)((?:password|passwd|secret|token|api[_-]?key|authorization)\s*[:=]\s*)\S+|"
                       r"\b[A-Za-z0-9_\-]{32,}\b")


def scrub(text: str) -> str:
    """Output that goes into the PR: values after secret-like names and long token-like strings are masked."""
    return SECRETISH.sub(lambda m: (m.group(1) or "") + "[masked]", text)


TRY_PROGRAMS = {"curl", "wget", "http", "node", "python3", "python", "deno", "bun", "npm", "npx", "pnpm", "yarn", "go",
                "cargo", "java", "dotnet", "ruby", "php"}


def try_refusal(project: Path, command: list[str], background: bool = False) -> str | None:
    """`try` runs the program itself, so it keeps the guards of a Bash call: only programs for trying a change (an HTTP
    client, a runtime, the package manager's scripts, the project's own script — the tests already run project code), and
    the project's `guard_bash` hook decides on the whole command as it would on Bash."""
    prog = command[0]
    own = prog.startswith("./") and (project / prog).resolve().is_relative_to(project.resolve())
    if Path(prog).name not in TRY_PROGRAMS and not own:
        return (f"try runs only programs for trying a change ({', '.join(sorted(TRY_PROGRAMS))}, or ./<a script of the "
                f"project>); \"{prog}\" is not one — run it with Bash, where the permission rules apply")
    hook = project / ".claude" / "hooks" / "guard_bash.py"
    if hook.is_file():
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": shlex.join(command),
                                                                   **({"run_in_background": True} if background else {})},
                              "cwd": str(project)})
        r = subprocess.run([sys.executable, str(hook)], input=payload, cwd=project, capture_output=True, text=True,
                           timeout=30, env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)})
        try:
            out = (json.loads(r.stdout).get("hookSpecificOutput") or {}) if r.stdout.strip() else {}
        except ValueError:
            out = {}
        if out.get("permissionDecision") in ("deny", "ask"):
            return f"the guard refused the command: {out.get('permissionDecisionReason', '')}"
    return None


ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
LOCAL_URL = re.compile(r"https?://(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(?::\d+)?[^\s'\"]*")


def start_server(project: Path, serve: str, wait_url: str | None, timeout: float = 30.0):
    """`try --serve "<VAR=value…> <program> <args>"`: the application started in the background for one try (tf stress
    r11: 4 runs started `PORT=… node src/server.js` by hand in the foreground and were refused). The same program list
    and guard as the try itself; leading VAR=value words become its environment. Waits until the URL answers (any HTTP
    status). Returns (process, None) or (None, the refusal)."""
    import urllib.error
    import urllib.request
    try:
        words = shlex.split(serve)
    except ValueError as e:
        return None, f"--serve: {e}"
    env = {}
    while words and ENV_ASSIGN.match(words[0]):
        k, _, v = words.pop(0).partition("=")
        env[k] = v
    if not words:
        return None, "--serve needs a program: --serve \"PORT=3000 node src/server.js\""
    refusal = try_refusal(project, words, background=True)
    if refusal:
        return None, f"--serve: {refusal}"
    proc = subprocess.Popen(words, cwd=project, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", start_new_session=os.name != "nt",
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **env})
    if not wait_url:
        return proc, None
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc.poll() is not None:
            err = (proc.stderr.read() if proc.stderr else "")[-600:]
            return None, f"--serve: the application ended with code {proc.returncode} before it answered: {scrub(err)}"
        try:
            urllib.request.urlopen(wait_url, timeout=2)
            return proc, None
        except urllib.error.HTTPError:
            return proc, None                       # it answers — an error status is the try's business
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    stop_server(proc)
    return None, f"--serve: {wait_url} did not answer within {timeout:g} s"


def stop_server(proc) -> None:
    """The application and what it started (its process group) stopped; never left running after the try."""
    import signal
    if proc.poll() is not None:
        return
    try:
        if os.name != "nt":
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.terminate()
        proc.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL) if os.name != "nt" else proc.kill()
        except OSError:
            pass


def cmd_try(run_dir: Path, project: Path, what: str, command: list[str], timeout: float,
            serve: str | None = None, wait_url: str | None = None) -> int:
    """The change tried the way a user would (Willison's "agentic manual testing"): one command against the running
    application or its public entry (curl, the CLI, a one-line script), its exit code and the tail of its output kept as
    evidence for the PR. A passing test suite does not prove the feature works as intended."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if command[:1] == ["--"]:
        command = command[1:]
    # tf stress r9: `try <dir> node -e …` / `try <dir> -- node …` — the program taken for the description
    # the program in the place of the description: one word that is a program or a path (review 2026-11-30: a
    # description like "AC-2: GET /api/node" was refused because its last path part was `node`)
    w = what.strip()
    if not command or not w or (" " not in w and (Path(w).name in TRY_PROGRAMS or w.startswith(("./", "/")))):
        return fail('usage: try <directory> "<what you check, e.g. AC-1: the counter after adding 3 tasks>" -- <command> '
                    '[args…] — the description first, in quotes, then -- and the command')
    refusal = try_refusal(project, command)
    if refusal:
        return fail(refusal)
    server = None
    if serve:
        url = wait_url or next(iter(LOCAL_URL.findall(" ".join(command))), None)
        server, refusal = start_server(project, serve, url)
        if refusal:
            return fail(refusal)
    try:
        r = subprocess.run(command, cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})   # no artifacts left
        code, output = r.returncode, (r.stdout + r.stderr)
    except FileNotFoundError:
        code, output = 127, f"command not found: {command[0]}"
    except subprocess.TimeoutExpired as e:
        code, output = 124, f"timed out after {timeout:g} s: " + (str(e.stdout or "") + str(e.stderr or ""))
    finally:
        if server is not None:
            stop_server(server)
    tail = scrub("\n".join(output.strip().splitlines()[-15:]))[-1200:]
    target = run_report.docs_dir(run_dir, meta) / "evidence" / MANUAL
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        entries = json.loads(target.read_text(encoding="utf-8"))
        entries = entries if isinstance(entries, list) else []
    except (OSError, ValueError):
        entries = []
    shown = " ".join(command) + (f"   (served by: {serve})" if serve else "")
    entries.append({"what": what.strip()[:200], "command": scrub(shown)[:400], "exit_code": code,
                    "output": tail, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    target.write_bytes((json.dumps(entries, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    print(tail)
    print(f"{'✓' if code == 0 else '✗'} tried: {what.strip()[:120]} — exit code {code} (evidence: "
          f"{target.relative_to(project).as_posix() if target.is_relative_to(project) else target})")
    if code != 0:
        print("A behaviour that is wrong when tried → first a red test for it (the next round), then the fix.")
    return 0 if code == 0 else 1


def plan_slice_files(plan_md: str) -> list[str]:
    """The files named in the slices of plan.md (`· files: a.py, b.py`), in order, without repeats."""
    out: list[str] = []
    for ln in plan_md.splitlines():
        if not re.match(r"^\s*- \[[ xX]\]\s+S\d+", ln):
            continue
        for part in ln.split(" · "):
            if part.strip().startswith("files:"):
                out += [f.strip(" `") for f in part.split(":", 1)[1].split(",") if f.strip(" `") and f.strip(" `") not in out]
    return out


def test_fit_hint(run_dir: Path, meta: dict, slice_id: str, files: str, project: Path) -> str | None:
    """Plan point 14b: production lines of the slice that branch on a value only its test uses (`test_fit.py`) — a
    hint, never a gate: printed, kept as evidence `S<n>-test-fit.json` and shown in the PR description."""
    docs = run_report.docs_dir(run_dir, meta)
    args = ["--files", files, "--json"]
    for name, opt in (("spec.md", "--spec"), ("plan.md", "--plan")):
        if (docs / name).is_file():
            args += [opt, str(docs / name)]
    r = run_report.engine(project, "test_fit.py", *args)
    try:
        hits = json.loads(r.stdout) if r is not None and r.returncode == 0 else []
    except ValueError:
        hits = []
    target = docs / "evidence" / f"{slice_id}-test-fit.json"
    if not hits:
        target.unlink(missing_ok=True)
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((json.dumps({"slice": slice_id, "hits": hits}, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    for h in hits[:5]:
        print(f"⚠ {h['file']}:{h['line']} branches on {h['literal']!r}, which the test uses ({h['test']}) and the spec "
              "does not name — a special case for the test's data? (a hint, not a gate: the PR description lists it)")
    return f"{len(hits)} possible special case(s) for test data"


def test_fit_section(docs: Path) -> list[str]:
    """The PR description: the hints of test_fit.py recorded by finish-slice (none → no section)."""
    rows = []
    for f in sorted((docs / "evidence").glob("S*-test-fit.json")) if (docs / "evidence").is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for h in data.get("hits") or [] if isinstance(data, dict) else []:
            rows.append(f"- {data.get('slice', '?')}: `{as_data(h.get('file'), 200)}:{h.get('line')}` branches on "
                        f"{code_span(h.get('literal'))}, which the test uses ({as_data(h.get('test'), 200)}) and the spec "
                        "does not name")
    if not rows:
        return []
    return ["", "## Possible special cases for test data", "",
            "A script's hint (`test_fit.py`), not a verdict: check that the code does not special-case the test's values."] \
        + [""] + rows


def tried_section(docs: Path, weight: str | None) -> list[str]:
    out = ["", "## Tried as a user", ""]
    try:
        entries = json.loads((docs / "evidence" / MANUAL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        entries = []
    for e in entries if isinstance(entries, list) else []:
        out.append(f"- **{as_data(e.get('what') or '?', 200)}**: {code_span(e.get('command') or '?')} → exit code "
                   f"{e.get('exit_code')} ({as_data(e.get('at') or '', 40)})")
        if e.get("output"):
            out += ["  ```text", *[f"  {ln}" for ln in str(e['output']).splitlines()[:15]], "  ```"]
    if not entries:
        out.append("- **not recorded** — the change was not tried through its real entry (`run_state.py try`)"
                   if weight in ("normal", "full") else "- not recorded (optional at this weight)")
    return out


WALK_SKIP = re.compile(r"(^|/)(docs/project/|\.tf/|\.claude/)|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|"
                       r"poetry\.lock|uv\.lock|Cargo\.lock|go\.sum)$|\.(md|lock|svg|png|jpg|snap)$")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)$")


def walkthrough_section(project: Path, base: str | None, files: int = 4, hunks: int = 2, lines: int = 8) -> list[str]:
    """Where the change lives in the code, as excerpts cut from the diff by the script (not retyped by the model, so they
    cannot be invented): the changed source files, each with its first hunks at `file:line` and the added lines. The human
    who approves the PR sees how it works without opening every file (Willison: cognitive debt; Howard: understanding debt)."""
    if not base:
        return []
    # core.quotePath=false: a non-ASCII name as it is, not "b/za\305\274…" (review 2026-11-30: such files vanished)
    r = subprocess.run(["git", "-C", str(project), "-c", "core.quotePath=false", "diff", "--unified=0", "--no-color",
                        "--no-ext-diff", f"{base}...HEAD"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0 or not r.stdout.strip():
        return []
    sections, cur, header = [], None, False
    for ln in r.stdout.splitlines():
        if ln.startswith("diff --git "):          # a file's header runs from here to its first @@
            header, cur = True, None
            continue
        if header and ln.startswith("+++ "):      # only in the header: an added line `++ x` is `+++ x` in the diff
            name = ln[4:].rstrip("\t")            # git ends a name with a space by a TAB
            if name.startswith('"') and name.endswith('"'):
                name = name[1:-1]
            path = name[2:] if name.startswith("b/") else None
            if path and not WALK_SKIP.search(path) and not TEST_FILE.search(path) and len(sections) < files:
                sections.append({"path": path, "hunks": []})
                cur = sections[-1]
            continue
        if ln.startswith("@@"):
            header = False
        if header or cur is None:
            continue
        m = HUNK.match(ln)
        if m:
            if len(cur["hunks"]) < hunks:
                cur["hunks"].append({"line": int(m.group(1)), "ctx": m.group(2).strip(), "added": []})
            else:
                cur = None
            continue
        if ln.startswith("+") and cur["hunks"] and len(cur["hunks"][-1]["added"]) < lines:
            cur["hunks"][-1]["added"].append(scrub(ln[1:])[:160])
    sections = [x for x in sections if any(h["added"] for h in x["hunks"])]
    if not sections:
        return []
    out = ["", "## How it works (excerpts from the change)", ""]
    for x in sections:
        for h in x["hunks"]:
            if not h["added"]:
                continue
            where = f"{x['path']}:{h['line']}" + (f" — in {as_data(h['ctx'], 80)}" if h["ctx"] else "")
            fence = "````" if any("```" in a for a in h["added"]) else "```"
            out += [f"- {code_span(where)}", f"  {fence}", *[f"  {a}" for a in h["added"]], f"  {fence}"]
    out.append("- Excerpts cut from `git diff` by the script; the whole change is in the diff of this PR.")
    return out


def pr_body(run_dir: Path, meta: dict, project: Path, base: str | None) -> tuple[str, list[str]]:
    """The PR description and the list of slices without green evidence."""
    key, docs = meta["key"], run_report.docs_dir(run_dir, meta)
    view = task_view(project, key) or {"task": {}, "slices": {}}
    task, states = view["task"], view["slices"]
    slices, proofs = parse_slices(run_dir), last_evidence(docs)
    found = pick_base(project, base)
    commits = slice_commits(project, found) if found else {}
    base_args = ["--base", found] if found else []

    ticket = read_text(docs / "ticket.md") or ""
    source = next((ln for ln in ticket.splitlines() if ln.startswith("Source:")), None)
    out = ["## Story", "", f"**{as_data(meta.get('title') or task.get('title') or key, 200)}** ({code_span(key)})", ""]
    if source:
        out.append(f"- {as_data(source, 300)}")
    if meta.get("change") or task.get("change"):
        out.append(f"- pdi change: {as_data(meta.get('change') or task.get('change'), 40)}"
                   + (f", cut {as_data(meta['task'], 40)}" if meta.get("task") else ""))
    try:
        rel_docs = docs.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        rel_docs = str(docs)
    out.append(f"- Task files: `{rel_docs}/` (issue, specification, plan, evidence)")

    out += ["", "## Slices", ""]
    for s in slices:
        out.append(f"- [{'x' if s['checked'] else ' '}] **{s['id']}** — {as_data(s['value'], 200)} · state: "
                   f"{states.get(s['id'], 'no entry in the task')} · commit: "
                   + (code_span(commits[s['id']]) if s['id'] in commits else "none"))
    if not slices:
        out.append("- no plan (`plan.md`)")
    if not found:
        out.append(f"- The slices' commits were not determined: git does not know the base branch {code_span(base or ', '.join(BASES))}.")

    out += walkthrough_section(project, found)
    out += ["", "## Criteria trace", ""]
    if (docs / "spec.md").is_file():
        out.append(engine_md(project, "trace_check.py", key, "--md", *base_args)
                   or "- The trace could not be computed (`tf trace`).")
    else:
        out.append(f"- The task has no specification (`spec.md`) — the {task.get('weight') or 'light'} weight does not need "
                   "one, so there is no criteria trace; the tests carry the ticket's criteria.")

    out += ["", "## How it was checked", ""]
    missing = []
    for s in slices:
        rel, ev = proofs.get(s["id"], (None, {}))
        scan = scan_status(run_dir, s["id"]) or "no result"
        if rel is None:
            line, why = "**no verification evidence**", "no evidence"
        else:
            code = ev.get("exit_code")
            green = code == 0
            why = None if green else f"red evidence, exit code {code}"
            line = (f"{'green' if green else '**red**'}: {code_span(ev.get('command') or '?')} (exit code {code}, "
                    f"{as_data(ev.get('at') or 'no date', 40)}, evidence `{rel}`)")
            state = states.get(s["id"])
            if green and state and state != "verified":
                line += f" — **evidence out of date** (state: {state})"
                why = f"evidence out of date, state: {state}"
        if why:
            missing.append(f"{s['id']} ({why})")
        note = scan_note(run_dir, s["id"])
        review = (meta.get("review_incomplete") or {}).get(s["id"])
        out.append(f"- **{s['id']}** — {line} · security scan: {scan}" + (f" ({as_data(note, 200)})" if note else "")
                   + (f" · scope review: **not completed** — {as_data(review.get('note') or 'no answer in time', 200)}"
                      if isinstance(review, dict) else "")
                   + (" · scope review: in the review of the whole branch (`loop.review: final`)"
                      if s["id"] in (meta.get("review_deferred") or []) else ""))
    if not slices:
        out.append("- no slices in the plan, so there is no verification evidence")
    drift = (meta.get("pr_steps") or {}).get("drift")
    out += [f"- Agreement with the plan (`plan_drift`): {drift if drift in STATES else 'not recorded'}",
            f"- The evidence is in `{rel_docs}/evidence/` (in this PR); the full command output stays outside the repository."]

    out += visual_section(visual_check(run_dir, docs, project, found or None), project, run_dir)
    out += tried_section(docs, task.get("weight"))
    out += test_fit_section(docs)
    out += full_suite_section(docs)
    out += regression_section(docs)

    sysdiff = (engine_md(project, "system_diff.py", "--md", *base_args) or "").splitlines()
    out += ["", "## System diff", ""]
    out += [ln for ln in sysdiff if ln.strip() and not ln.startswith("**System diff")] or \
        ["- The system diff could not be computed (`system_diff.py`)."]
    out += ["", "## Risk", "", f"- The task's weight: {WEIGHT_EN.get(task.get('weight'), 'not recorded')}", ""]
    out.append(engine_md(project, "risk_triage.py", "--md", *base_args) or "- The risk triage could not be computed (`tf risk`).")

    flag = task.get("flag") if isinstance(task.get("flag"), dict) else {}
    steps = []
    if flag.get("key"):
        steps.append(f"Turn off the flag {code_span(flag['key'])} — the change stops working without a deployment.")
    card_steps, card_time = rollback_steps(project)
    steps += [f"{s} _(from the operations card `{CARD.as_posix()}`)_" for s in card_steps]
    steps.append("Code: `git revert <merge commit>` on the default branch, then an ordinary deployment.")
    out += ["", "## How to roll back", "", *(f"{i}. {s}" for i, s in enumerate(steps, 1)), ""]
    if not flag.get("key"):
        out.append(f"- Flag: none — {as_data(flag['none'], 300)}." if flag.get("none") else
                   "- Flag: not recorded in the task (a human may run the flags).")
    if card_time:
        out.append(f"- The rollback time according to the operations card: {card_time}.")
    if not card_steps:
        out.append(f"- The operations card (`{CARD.as_posix()}`, the `deploy.rollback` field) does not describe rolling back a "
                   "deployment — the default step above.")

    out += ["", "## Postponed for a decision", "", *([f"- {as_data(x, 400)}" for x in run_report.parked_items(run_dir)] or ["- none"])]
    notes = [as_data(ln, 400) for name in ("plan.md", "spec.md")
             for ln in (read_text(docs / name) or "").splitlines() if ASSUMPTION.search(ln)]
    out += ["", "## Assumptions", "", *([f"- {n}" for n in notes] or ["- no recorded assumptions"])]
    usage = meta.get("usage") if isinstance(meta.get("usage"), dict) else None
    if usage and isinstance(usage.get("cost_usd"), (int, float)):
        tok = usage.get("tokens") if isinstance(usage.get("tokens"), dict) else None
        out += ["", "## Run", "", f"- The cost so far: {usage['cost_usd']:.2f} USD (an estimate from the API price list), "
                f"time: {usage.get('minutes', '?')} min"
                + (f", tokens: {run_report.tokens_line(tok)}" if tok else "")
                + ". The full report: `report.md` in the task directory."]
    out += ["", "_The description was assembled by the `run_state.py pr-body` script from the task's files._"]
    return "\n".join(out) + "\n", missing


def cmd_pr_body(run_dir: Path, base: str | None, project: Path) -> int:
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    try:
        update_usage(run_dir, meta, project)
    except Exception:  # noqa: BLE001 — the cost is an addition to the description
        pass
    text, missing = pr_body(run_dir, meta, project, base)
    target = run_dir / "pr-body.md"
    target.write_bytes(text.encode("utf-8"))
    try:
        shown = target.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        shown = str(target)
    print(f"✓ the PR description: {shown}\n  use: gh pr create --title \"<type>(<scope>): <description>\" --body-file {shown}\n"
          "  add your own remarks (deviations from the plan, an artifact budget exception) at the end of the file")
    if task_field(run_dir, meta, "mode") != "auto":
        print("Next: ask the human with AskUserQuestion — push the branch (yes / keep it local) and the PR title (your "
              f"proposal / an alternative), one call; after \"Yes, push\": run_state.py push {run_dir} --by human:<id> "
              "(tf-task references/git-questions.md)")
    if missing:
        print(f"⚠ without green evidence: {', '.join(missing)} — the description says so plainly")
    if not has_remote(project):
        print(f"⚠ the repository has no remote (git remote) — the branch cannot be pushed or a PR opened. Do not "
              f"try to push; finish with a STOP block: run_state.py stage {run_dir} needs --needs stop --code environment "
              "--reason \"no remote repository; the PR description is ready in pr-body.md\"")
    return 0


def has_remote(project: Path) -> bool:
    """Whether the repository has a remote configured; on a git error we assume it has (no false STOP)."""
    try:
        r = subprocess.run(["git", "-C", str(project), "remote"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return True
    return r.returncode != 0 or bool(r.stdout.strip())


FETCH_WHAT = re.compile(r"[a-z][a-z0-9-]{0,30}")


def cmd_fetch(run_dir: Path, action: str, what: str) -> int:
    """A tracker or MCP read the model makes (a direct call or an `mcp-runner` brief): `begin` opens a span in `fetches`
    of run.json, `end` closes the last open one of the same kind. `run_report.py finish` shows their time."""
    if not FETCH_WHAT.fullmatch(what):
        return fail(f"--what \"{what}\": a short lowercase name (intake, init, design)")
    meta = load(run_dir)
    if meta is None:
        return fail(f"no {run_dir / 'run.json'} — `run_report.py start` creates the run")
    if not isinstance(meta.get("fetches"), list):   # an old run.json (null) or a hand-edited one
        meta["fetches"] = []
    spans = meta["fetches"]
    open_ = [f for f in spans if isinstance(f, dict) and f.get("what") == what and not f.get("to")]
    if action == "begin":
        if open_:
            print(f"ℹ a read „{what}” is already open since {open_[-1].get('from')}")
            return 0
        spans.append({"what": what, "from": now_iso(), "to": None})
        write_run(run_dir, meta)
        print(f"✓ read „{what}” started")
        return 0
    if not open_:
        return fail(f"no open read „{what}” — call `fetch {run_dir} begin --what {what}` first")
    open_[-1]["to"] = now_iso()
    write_run(run_dir, meta)
    print(f"✓ read „{what}” ended")
    return 0


def spec_criteria_named(run_dir: Path, item: str) -> list[str]:
    """The spec's `AC-n` ids that a parked item names."""
    meta = load(run_dir) or {}
    spec = run_report.docs_dir(run_dir, meta) / "spec.md"
    try:
        have = {f"AC-{int(n)}" for n in re.findall(r"^\s*-\s*AC-(\d+)\s*:", spec.read_text(encoding="utf-8"), re.M)}
    except (OSError, ValueError):
        return []
    named = []
    for m in CRITERION.finditer(item):
        ac = f"AC-{int(re.sub(r'[^0-9]', '', m.group(0)))}"
        if ac in have and ac not in named:
            named.append(ac)
    return named


def cmd_park(run_dir: Path, item: str, project: Path) -> int:
    """Appends a matter postponed for the human's decision at the end of parked.md (one row)."""
    item = " ".join(item.split())
    if not item:
        return fail("an empty item — give what you postpone and why")
    path = run_dir / "parked.md"
    if not run_dir.is_dir():
        return fail(f"the run directory {run_dir} does not exist")
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    path.write_bytes((text.rstrip("\n") + ("\n" if text.strip() else "") + f"- {item.lstrip('- ')}\n").encode("utf-8"))
    print(f"✓ postponed for a decision in {path.name}")
    named = spec_criteria_named(run_dir, item)
    if named:   # 2026-12-15 tf rerun 5: a criterion's UI test parked as "needs jsdom"
        print(f"⚠ the item names {', '.join(named)} of the spec: a criterion and its test are in scope — do them now, "
              "park only what the criteria do not name (a UI test needs no dependency: references/test-depth.md)")
    refresh(project)
    return 0


def parse_slices(run_dir: Path) -> list[dict]:
    path = run_report.docs_dir(run_dir) / "plan.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    out = []
    for line in text.splitlines():
        m = SLICE.match(line)
        if not m:
            continue
        value = m.group(3).split(" · ")[0].strip()
        if value.startswith("<"):               # a row from the plan.md template, not yet a plan
            continue
        out.append({"id": m.group(2), "value": value, "checked": m.group(1) in "xX"})
    return out


def infer_stage(meta: dict, run_dir: Path, slices: list[dict]) -> str:
    if meta.get("stage") in STAGES:
        return meta["stage"]
    if (run_report.docs_dir(run_dir, meta) / "report.md").is_file():
        return "done"
    if not slices:
        return "intake"
    if all(s["checked"] for s in slices):
        return "pr"
    if any(s["checked"] for s in slices) or meta.get("current"):
        return "slices"
    return "plan"


def clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n…(cut)"


def read_text(path: Path) -> str | None:
    try:
        return clip(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None


def dot_for(text: str) -> str:
    if re.search(r"\bFAIL\b", text):
        return "bad"
    return "ok" if re.search(r"\bPASS\b", text) else "warn"


def evidence_items(docs: Path) -> list[dict]:
    """The latest evidence of every slice (evidence/S<n>-<m>.json): a green dot when the exit code is 0."""
    last: dict[int, tuple[int, Path]] = {}
    for f in docs.glob("evidence/*-*.json"):
        m = re.fullmatch(r"S(\d+)-(\d+)\.json", f.name)
        if m and int(m.group(2)) >= last.get(int(m.group(1)), (0, f))[0]:
            last[int(m.group(1))] = (int(m.group(2)), f)
    out = []
    for _, (_, f) in sorted(last.items()):
        text = read_text(f)
        if text is None:
            continue
        try:
            ok = json.loads(text).get("exit_code") == 0
        except (ValueError, AttributeError):
            ok = False
        out.append({"name": f"evidence/{f.name}", "dot": "ok" if ok else "bad", "text": text})
    return out


def code_items(run_dir: Path, proofs: list[dict]) -> list[dict]:
    """The code files of every slice — from the last verification evidence, so also those the agent did not mention."""
    project, out = run_dir.resolve().parents[2], []
    for proof in proofs:
        m = re.match(r"evidence/(S\d+)-", proof["name"])
        try:
            files = json.loads(proof["text"]).get("files") or {}
        except (ValueError, AttributeError):
            files = {}
        for rel in sorted(files) if m else []:
            text = read_text(project / rel)
            out.append({"name": f"{m.group(1)} · {rel}", "dot": "ok" if text is not None else "warn",
                        "text": text if text is not None else "(the file no longer exists)"})
    return out


def file_groups(run_dir: Path, meta: dict, stage: str, needs: str | None, parked: list[str]) -> list[dict]:
    groups: list[dict] = []
    main, work = [], []
    task_dir = meta.get("task_dir")
    docs = run_report.docs_dir(run_dir, meta)       # the new layout: the story, plan and report in the task directory
    for path in (run_report.story_file(run_dir, meta), docs / "spec.md", docs / "plan.md", docs / "events.jsonl",
                 run_dir / "parked.md"):
        name, text = path.name, read_text(path)
        if text is None:
            continue
        dot = "ok"
        if name == "plan.md":
            dot = "warn" if stage == "needs" and needs == "plan" else "ok"
        if name == "parked.md":
            dot = "warn" if parked else ""
        (work if task_dir and name == "parked.md" else main).append({"name": name, "dot": dot, "text": text})
    if main:
        groups.append({"grp": f"Task (git) · {task_dir}/" if task_dir else "Run", "items": main})
    if work:
        groups.append({"grp": f"Working · .tf/runs/{meta.get('key')}/", "items": work})
    proofs = evidence_items(docs) if task_dir else []
    if proofs:
        groups.append({"grp": "Evidence", "items": proofs})
    code = code_items(run_dir, proofs) if task_dir else []
    if code:
        groups.append({"grp": "The slices' code (files from the evidence)", "items": code})
    sec_root = run_dir / "security"
    sec = []
    for f in sorted(sec_root.glob("**/summary.md")) if sec_root.is_dir() else []:
        text = read_text(f)
        if text is not None:
            sec.append({"name": f"security/{f.parent.relative_to(sec_root).as_posix()}/summary.md".replace("//", "/"),
                        "dot": dot_for(text), "text": text})
    if sec:
        groups.append({"grp": "Security", "items": sec})
    result = []
    if stage == "needs" and needs == "stop":
        cur = (meta.get("current") or {}).get("k")
        result.append({"name": "STOP", "dot": "bad", "text": "\n".join(
            [f"Stopped — {cur or 'the run'}"]
            + (message_lines(stop_message(meta.get("stop_code")), meta.get("stop_text"))
               if stop_message(meta.get("stop_code")) else [f"Reason: {meta.get('stop_text') or '(no description)'}"])
            + [
             f"Resume: from {cur or 'the place where the factory stopped'}"])})
    report = read_text(docs / "report.md")
    if report is not None:
        result.append({"name": "report.md", "dot": "ok", "text": report})
    if result:
        groups.append({"grp": "Result", "items": result})
    if not groups:
        groups.append({"grp": "Run", "items": [{"name": "run.json", "dot": "",
                                                       "text": json.dumps(meta, ensure_ascii=False, indent=1)}]})
    return groups


def normalize_rounds(cur: dict) -> list[dict]:
    rounds = []
    for r in cur.get("rounds") or []:
        rounds.append({s: (r.get(s) if r.get(s) in STATES else "todo") for s in STEPS})
    return rounds


def update_usage(run_dir: Path, meta: dict, project: Path) -> None:
    """Cost, time and models from the transcripts (run_report.collect), stored in run.json (`usage`). A finished run
    with an already computed cost is not computed again. Missing transcripts are not an error — the card will not show the cost."""
    if meta.get("stage") == "done" and isinstance(meta.get("usage"), dict) and "tokens" in meta["usage"]:
        return
    since = run_report.parse_ts(meta.get("started_at", ""))
    if since is None:
        return
    try:
        data = run_report.collect(project, since, None)
    except OSError:
        return
    if not data or not data.get("requests"):
        return
    models = data["models"]
    meta["usage"] = {"cost_usd": round(sum(t.get("_cost", 0.0) for t in models.values()), 4),
                     "minutes": max(0, round((data["last"] - since).total_seconds() / 60)),
                     "tokens": run_report.token_totals(models), "requests": data["requests"],
                     "models": sorted(models), "at": now_iso(),
                     "main_model": max(models, key=lambda m: models[m].get("_cost", 0.0)) if models else None}
    write_run(run_dir, meta)


def run_object(run_dir: Path, project: Path, costs: bool, rel_to: Path | None = None) -> dict | None:
    meta = load(run_dir)
    if meta is None:
        return None
    if costs:
        update_usage(run_dir, meta, project)
    slices = parse_slices(run_dir)
    stage = infer_stage(meta, run_dir, slices)
    needs = meta.get("needs") if stage == "needs" else None
    cur = meta.get("current") if isinstance(meta.get("current"), dict) else None
    view = task_view(project, meta["key"]) if meta.get("key") else None
    out_slices = slice_items(slices, view, cur, stage, needs)
    parked = [ln[2:].strip() for ln in run_report.parked_items(run_dir)]
    m = re.match(r"(\d{4}-\d{2}-\d{2})-", run_dir.name)
    usage = meta.get("usage") if isinstance(meta.get("usage"), dict) else {}
    pr_steps = meta.get("pr_steps") or {}
    obj = {"slug": meta.get("slug") or run_dir.name, "title": meta.get("title") or run_dir.name,
           "date": m.group(1) if m else str(meta.get("started_at", ""))[:10],
           "stage": stage, "needs": needs, "auto": bool(meta.get("auto")), "effort": meta.get("effort"),
           "key": meta.get("task") or meta.get("key"), "change": meta.get("change"), "flag": meta.get("flag"), "pr": meta.get("pr"),
           "stopText": meta.get("stop_text"), "stopCode": meta.get("stop_code"),
           "stopLabel": (stop_message(meta.get("stop_code")) or {}).get("co") or STOP_CODES.get(meta.get("stop_code") or ""),
           "stopHint": stop_hint(meta, cur) if needs == "stop" else None,
           "stopNeed": (stop_message(meta.get("stop_code")) or {}).get("potrzeba"),
           "stopQuestion": (stop_message(meta.get("stop_code")) or {}).get("question"),
           "stopOptions": [{"opcja": o.get("opcja"), "skutek": o.get("skutek"), "rekomendowana": bool(o.get("rekomendowana"))}
                           for o in (stop_message(meta.get("stop_code")) or {}).get("opcje") or []],
           "slices": out_slices, "parked": len(parked), "parkedList": parked,
           "cost": usage.get("cost_usd"), "min": usage.get("minutes"), "models": usage.get("models") or [],
           "tokens": usage.get("tokens") if isinstance(usage.get("tokens"), dict) else None,
           "started": meta.get("started_at", ""),
           "dir": run_dir.resolve().relative_to(project.resolve()).as_posix()
           if run_dir.resolve().is_relative_to(project.resolve()) else str(run_dir),
           "taskDir": meta.get("task_dir"), "taskStage": view["task"].get("stage") if view else None,
           "waiting": waiting_items(project, view)}
    if cur and stage in ("slices", "needs"):
        obj["cur"] = {"k": cur.get("k"), "rounds": normalize_rounds(cur) or [{s: "todo" for s in STEPS}]}
    if stage == "pr":
        obj["prSteps"] = {"drift": pr_steps.get("drift", "todo"), "pr": pr_steps.get("pr", "todo")}
    obj["files"] = file_groups(run_dir, meta, stage, needs, parked)
    if (run_dir / "screens").is_dir():     # the visual check: relative paths to the screenshots (from the dashboard file)
        vis = visual_check(run_dir, run_report.docs_dir(run_dir, meta), project, False, rel_to or project / run_report.WORK)
        if vis:
            obj["visual"] = vis
    return obj


def sentence(text: str | None, capital: bool = False) -> str:
    """Text ending with a single period (without „..”), capitalized on request; empty stays empty."""
    s = (text or "").strip()
    if not s:
        return s
    return (s[0].upper() + s[1:] if capital else s) + ("" if s[-1] in ".!?…" else ".")


def stop_hint(meta: dict, cur: dict | None) -> str:
    """The stop description on the card: what happened, the reason from the run and what to do — each part in a separate sentence."""
    label = (stop_message(meta.get("stop_code")) or {}).get("co") or STOP_CODES.get(meta.get("stop_code") or "")
    resume = (cur or {}).get("k") or "the current slice"
    return " ".join(x for x in (sentence(label, capital=True), sentence(meta.get("stop_text") or "STOP"),
                                f"Decide and write in the session: resume from {resume}") if x)


def waiting_items(project: Path, view: dict | None) -> list[dict]:
    """What the task waits for from the human — the same list as in `tf status` (`task_state.waiting`)."""
    try:
        api = task_api(project)
        return api.waiting(project.resolve(), view["task"]) if api and view and hasattr(api, "waiting") else []
    except Exception:  # noqa: BLE001 — the preview never breaks the run
        return []


def slice_items(slices: list[dict], view: dict | None, cur: dict | None, stage: str, needs: str | None) -> list[dict]:
    """The state of the plan's slices on the card. With a task (`view`) a ticked-off slice without current evidence has the state `stale`,
    and every slice carries `proof` — the state computed by `tf task`."""
    out = []
    first_open = next((s["id"] for s in slices if not s["checked"]), None)
    for s in slices:
        proof = (view["slices"].get(s["id"]) or "no evidence") if view else None
        if s["checked"]:
            state = "stale" if view and proof != "verified" else "done"
        elif cur and cur.get("k") == s["id"]:
            state = "fail" if stage == "needs" and needs == "stop" else "cur"
        elif not cur and stage == "slices" and s["id"] == first_open:
            state = "cur"
        else:
            state = "todo"
        item = {"id": s["id"], "value": s["value"], "state": state}
        if view:
            item["proof"] = proof
        out.append(item)
    return out


def task_object(task_dir: Path, project: Path) -> dict | None:
    """A card of a task that has no run in `.tf/runs/` (just `tf task` or a fresh clone): the stage from task.json,
    the slices from plan.md, and without a plan — from the task itself."""
    key = task_dir.name
    view = task_view(project, key)
    if view is None:
        return None
    task = view["task"]
    stage = BARE_STAGE.get(task.get("stage"), "intake")
    rel = task_dir.resolve().relative_to(project.resolve()).as_posix()
    meta = {"key": key, "task_dir": rel}
    plan = parse_slices(task_dir)
    if plan:
        slices = slice_items(plan, view, None, stage, None)
    else:
        slices = [{"id": k, "value": (task.get("slices", {}).get(k) or {}).get("title") or "", "proof": s,
                   "state": PROOF_STATE.get(s, "stale")} for k, s in view["slices"].items()]
    work = project / run_report.WORK / key          # may not exist — then the panel shows only the task directory
    files = file_groups(work, meta, stage, None, [])
    if not any(g["grp"] != "Dowody" for g in files):
        files.insert(0, {"grp": f"Task (git) · {rel}/", "items": [
            {"name": "task.json", "dot": "", "text": json.dumps(task, ensure_ascii=False, indent=1)}]})
    created = str(task.get("created", ""))
    obj = {"slug": key, "title": task.get("title") or key, "date": created[:10], "stage": stage, "needs": None,
           "auto": False, "effort": None, "key": key, "change": None, "flag": None, "pr": None, "stopText": None,
           "slices": slices, "parked": 0, "parkedList": [], "cost": None, "min": None, "models": [],
           "waiting": waiting_items(project, view),
           "started": created, "dir": None, "taskDir": rel, "taskStage": task.get("stage"), "files": files}
    if stage == "pr":
        obj["prSteps"] = {"drift": "todo", "pr": "todo"}
    return obj


def collect_runs(project: Path, rel_to: Path, costs: bool = True) -> list[dict]:
    """The dashboard data (RUNS): runs from `.tf/runs/` and tasks without a run; `rel_to` is the directory the page's
    relative links (screenshots) start from — the dashboard file's directory, also the live server's root."""
    root = project / run_report.RUNS                # the old cut layout (no longer created): the history stays in the preview
    work = project / run_report.WORK                # the tasks' working directories: .tf/runs/<KEY>/
    runs = []
    for d in sorted({*root.glob("*/run.json"), *work.glob("*/run.json")}):
        obj = run_object(d.parent, project, costs, rel_to)
        if obj:
            runs.append(obj)
    seen = {r["key"] for r in runs}
    for f in sorted((project / run_report.CHANGES).glob("*/task.json")):   # tasks without a run in .tf/runs/
        obj = task_object(f.parent, project) if f.parent.name not in seen else None
        if obj:
            runs.append(obj)
    runs.sort(key=lambda r: (r["date"], r["started"]), reverse=True)
    return runs[:MAX_RUNS]


def runs_data(runs: list[dict]) -> str:
    """RUNS as JSON safe inside a <script> element (`</` cannot close it)."""
    return json.dumps(runs, ensure_ascii=False).replace("</", "<\\/")


def render_html(runs: list[dict], data_js: str = "") -> str:
    """The one renderer: the template with the data inline. `data_js` is the side file's name, which the page re-reads
    every 5 s when it is opened as a file (file://); the live server leaves it empty — the page listens to events."""
    html = TEMPLATE.read_text(encoding="utf-8")
    return (html.replace("/*RUNS_JSON*/[]", runs_data(runs), 1)
            .replace("/*DATA_JS*/", data_js.replace("\\", "/").replace('"', ""), 1)
            .replace("/*GENERATED*/", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


def data_file(target: Path) -> Path:
    """The side file next to the dashboard file: `dashboard.data.js` with `tfRuns([…])` — a script element can load it
    from file:// (fetch cannot), so the page refreshes in place without reloading."""
    return target.with_name(target.stem + ".data.js")


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)


def build_dashboard(project: Path, out: Path | None = None, costs: bool = True) -> Path:
    target = out or (project / run_report.WORK / "dashboard.html")
    runs = collect_runs(project, target.parent, costs)
    target.parent.mkdir(parents=True, exist_ok=True)
    side = data_file(target)
    write_atomic(side, f"tfRuns({runs_data(runs)});\n")
    write_atomic(target, render_html(runs, side.name))
    return target


def options(project: Path) -> dict:
    """Options from `.claude/tf.json` (no file or key = on by default); the variables TF_DASHBOARD=0,
    TF_DASHBOARD_OPEN=0 and TF_DASHBOARD_LIVE=0 turn the option off without editing the file."""
    opts = dict(DEFAULTS)
    try:
        data = json.loads((project / CONFIG).read_text(encoding="utf-8"))
        opts.update({k: bool(v) for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError, AttributeError):
        pass
    for key, env in (("dashboard", "TF_DASHBOARD"), ("dashboard_open", "TF_DASHBOARD_OPEN"),
                     ("dashboard_live", "TF_DASHBOARD_LIVE")):
        if os.environ.get(env, "").strip().lower() in ("0", "false", "no", "off"):
            opts[key] = False
    if not opts["dashboard"]:
        opts["dashboard_live"] = False
    if os.environ.get("CI"):          # CI and tests: without opening the browser and without the live server
        opts["dashboard_open"] = opts["dashboard_live"] = False
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "sdk-cli":   # `claude -p` (tf work, scripts): nobody opens a page, and a
        opts["dashboard_open"] = opts["dashboard_live"] = False  # live server would idle 30 min per run (tf stress)
    return opts


def open_file(path: Path | str) -> str | None:
    """Opens a local file or a http://127.0.0.1 address in the default browser: Windows `os.startfile` (a native path —
    `webbrowser` with a file:// address can do nothing there without a message), macOS `open`, otherwise `webbrowser`.
    None = opened, else the reason it was not."""
    url = isinstance(path, str)
    target = path if url else str(path.resolve())
    try:
        if os.name == "nt":
            os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606 — a local file or address, no shell
            return None
        if sys.platform == "darwin":
            r = subprocess.run(["open", target], capture_output=True, text=True)
            return None if r.returncode == 0 else (r.stderr.strip() or f"open: exit code {r.returncode}")
        return None if webbrowser.open(target if url else path.resolve().as_uri()) else "no browser found (a cloud or SSH session)"
    except Exception as e:  # noqa: BLE001 — no browser is not an error of the run
        return str(e) or type(e).__name__


def live_url(project: Path, start: bool) -> tuple[str | None, str | None]:
    """The live dashboard's address (`dashboard_live.py`): a running server of this project is reused; `start` starts
    one when none answers. Returns (address, None) or (None, the reason for the fallback to the file)."""
    try:
        import dashboard_live
        info = dashboard_live.running(project)
        if info:
            return dashboard_live.url(info), None
        if not start:
            return None, None
        return dashboard_live.start(project)
    except Exception as e:  # noqa: BLE001 — the preview never breaks the run
        return None, str(e) or type(e).__name__


def launch(project: Path, open_browser: bool = True) -> str | None:
    """Run start: build the dashboard and (when the options and `open_browser` allow) open it in the browser.
    With `dashboard_live` (default) the page opens from the local live server (`dashboard_live.py`), which pushes
    every state change to it; a new server starts only when the page is to be opened, a running one is reused.
    Returns the address (http:// or file://) or None when the dashboard is off. An error never interrupts the run."""
    opts = options(project)
    if not opts["dashboard"]:
        return None
    try:
        path = build_dashboard(project, costs=False).resolve()
        uri = path.as_uri()
    except Exception:  # noqa: BLE001 — the preview never breaks the run
        return None
    want = open_browser and opts["dashboard_open"]
    if opts["dashboard_live"]:
        url, why = live_url(project, start=want)
        if url:
            uri = url
        elif why:
            print(f"⚠ The live dashboard did not start ({why}) — the file instead, it re-reads the state every 5 s.",
                  file=sys.stderr)
    if want:
        why = open_file(uri if uri.startswith("http") else path)
        if why:
            print(f"⚠ The dashboard did not open ({why}) — open it with `tf status --open` or the address below.",
                  file=sys.stderr)
    elif open_browser and os.environ.get("CI"):
        print("ℹ The dashboard does not open by itself: the CI variable is set.", file=sys.stderr)
    return uri


# ---- revert: back to the state before /tf-task, a human's decision ----------------------------------------------------

def git_out(project: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, timeout=120)


def remember_branch(run_dir: Path, meta: dict, project: Path) -> None:
    """The task branch, once the loop is on it (a branch other than the recorded base): `revert` deletes only this one."""
    base = meta.get("base") if isinstance(meta.get("base"), dict) else None
    if not base or meta.get("branch"):
        return
    try:
        cur = git_out(project, "branch", "--show-current").stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return
    if cur and cur != base.get("branch"):
        meta["branch"] = cur
        write_run(run_dir, meta)


def pushed(project: Path, branch: str, base_sha: str) -> list[str]:
    """Remote branches that hold any of the task branch's own commits (empty: never pushed)."""
    own = git_out(project, "rev-list", f"{base_sha}..{branch}").stdout.split()
    if not own:
        return []
    r = git_out(project, "branch", "-r", "--format=%(refname:short)", "--contains", own[-1])
    return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]


def cmd_takeover(run_dir: Path, by: str | None, reason: str, project: Path) -> int:
    """The human takes the task over and finishes it by hand: the wait ends, `run.json` `takeover` keeps who, when, why and
    the stage before, events.jsonl gets a `takeover` entry, and the run is `done` — the loop and `tf work` leave it.
    `tf metrics` counts takeovers among the human interventions."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if not by or not HUMAN.fullmatch(by):
        return fail("a takeover is the human's statement: run it after they said they finish the task themselves, "
                    "with --by human:<id>.")
    if meta.get("stage") == "done":
        return fail(f"the task {meta['key']} is already done" + (" (taken over)" if meta.get("takeover") else "")
                    + " — nothing to take over.")
    reason = " ".join((reason or "").split())
    entry = {"by": by, "at": now_iso(), "stage": meta.get("stage") or "intake"}
    if reason:
        entry["reason"] = reason
    docs = run_report.docs_dir(run_dir, meta)
    if docs.is_dir():
        append_event(docs, "takeover", "task", reason or "the human finishes the task by hand", by)
    close_wait(meta)
    meta["takeover"] = entry
    meta["stage"] = "done"
    for name in ("needs", "stop_text", "stop_code", "needs_at"):
        meta.pop(name, None)
    write_run(run_dir, meta)
    refresh(project)
    print(f"✓ {meta['key']} taken over by {by} — the run is done; the loop and `tf work` leave it.")
    return 0


def cmd_revert(run_dir: Path, by: str | None, project: Path) -> int:
    """The human's "Revert everything for <KEY>": back to the base branch at its current state, the task branch deleted
    when it was never pushed, the task files moved to .tf/backup/revert-<KEY>-<date>/. Never `git reset --hard` or
    `git clean`; the human's own uncommitted changes and stash stay as they are."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if not by or not HUMAN.fullmatch(by):
        return fail("a revert is the human's decision: run it after they chose \"Revert everything\", with --by human:<id>.")
    key = meta["key"]
    base = meta.get("base") if isinstance(meta.get("base"), dict) else None
    if not base or not base.get("sha"):
        return fail(f"the run {key} has no recorded base (it started before the factory recorded one), so the script does "
                    "not know what to return to. Revert by hand: `git switch <your branch>`, then delete the task branch "
                    f"and move {run_report.CHANGES.as_posix()}/{key}/ and .tf/runs/{key}/ away yourself.")
    base_branch, base_sha = base.get("branch"), base["sha"]
    if not base_branch:
        return fail("the task started on a detached HEAD — there is no branch to return to; switch by hand "
                    f"(`git switch --detach {base_sha[:12]}`).")
    docs = run_report.docs_dir(run_dir, meta)
    try:
        docs_rel = docs.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        docs_rel = (run_report.CHANGES / key).as_posix()
    dirty = run_report.dirty_paths(project)
    if dirty is None:
        return fail("git does not answer — nothing was changed.")
    before = set(base.get("dirty") or [])
    foreign = [f for f in dirty if f not in before and not f.startswith(docs_rel.rstrip("/") + "/")
               and not f.startswith(".tf/")]
    if foreign:
        return fail("uncommitted changes that are not the task's files — the revert does not touch them, so it stops:\n"
                    + "\n".join(f"  {f}" for f in foreign)
                    + "\nCommit them, or set them aside yourself (`git stash push -m <name> -- <files>`), then ask again. "
                      "Nothing was changed.")
    cur = git_out(project, "branch", "--show-current").stdout.strip()
    branch = meta.get("branch") or (cur if cur and cur != base_branch else None)
    if branch == base_branch:
        branch = None
    if cur not in (base_branch, branch):
        return fail(f"you are on `{cur or 'a detached HEAD'}`, not on the task branch `{branch or '—'}` or the base "
                    f"`{base_branch}` — switch to one of them first. Nothing was changed.")
    if branch is None and git_out(project, "rev-parse", "HEAD").stdout.strip() != base_sha:
        return fail(f"the task's commits are on `{base_branch}` itself; the revert does not rewrite that branch. Undo them "
                    f"with `git revert {base_sha[:12]}..HEAD` if you want. Nothing was changed.")
    tip = git_out(project, "rev-parse", branch).stdout.strip() if branch else ""
    remote = pushed(project, branch, base_sha) if branch else []
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    target = project / ".tf" / "backup" / f"revert-{key}-{stamp}"
    n = 2
    while target.exists():
        target, n = project / ".tf" / "backup" / f"revert-{key}-{stamp}-{n}", n + 1
    try:
        if docs.is_dir():
            shutil.copytree(docs, target / "changes" / key)
        if run_dir.is_dir():
            shutil.copytree(run_dir, target / "runs" / key)
    except OSError as e:
        shutil.rmtree(target, ignore_errors=True)
        return fail(f"the task files could not be archived ({e}) — nothing was changed.")
    if branch and cur != base_branch:
        r = git_out(project, "switch", base_branch)
        if r.returncode != 0:
            shutil.rmtree(target, ignore_errors=True)
            return fail(f"git switch {base_branch} was refused — nothing was changed:\n{(r.stdout + r.stderr).strip()}")
    rel = target.relative_to(project).as_posix()
    print(f"✓ back on `{base_branch}` (its current state); the task files are in {rel}/")
    if docs.is_dir():
        if git_out(project, "ls-files", "--", docs_rel).stdout.strip():
            print(f"⚠ {docs_rel}/ is committed on `{base_branch}` — left in place (the copy is in {rel}/changes/)")
        else:
            shutil.rmtree(docs, ignore_errors=True)
    shutil.rmtree(run_dir, ignore_errors=True)
    deleted = False
    if branch and remote:
        print(f"⚠ the branch `{branch}` was pushed ({', '.join(remote)}), so it is kept; the revert does not delete it. "
              f"Deleting it on the remote is your call: git push origin --delete {branch}")
    elif branch:
        r = git_out(project, "branch", "-D", branch)
        deleted = r.returncode == 0
        print(f"✓ the task branch `{branch}` was never pushed — deleted (tip {tip[:12]})" if deleted
              else f"⚠ the branch `{branch}` could not be deleted: {(r.stdout + r.stderr).strip()}")
    record = {"key": key, "by": by, "at": now_iso(), "base": base, "branch": branch, "tip": tip,
              "branch_deleted": deleted, "pushed_to": remote}
    (target / "revert.json").write_bytes((json.dumps(record, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    print("Undo the revert:")
    if deleted:
        print(f"  git branch {branch} {tip}")
    if branch:
        print(f"  git switch {branch}")
    if (target / "changes" / key).is_dir():
        print(f"  move {rel}/changes/{key} back to {docs_rel}  (only the untracked files; the committed ones come back with the branch)")
    print(f"  move {rel}/runs/{key} back to {run_report.WORK.as_posix()}/{key}")
    refresh(project)
    return 0


def push_policy(project: Path) -> tuple[str, list[str]]:
    """The level of `git_push` in the autonomy policy, read the way the guard_bash hook reads it (engine ← company ←
    team ← project ← person; a policy only tightens). Without the hook the default: confirm."""
    for hook in (project / ".claude" / "hooks" / "guard_bash.py", run_report.ROOT / ".claude" / "hooks" / "guard_bash.py"):
        if not hook.is_file():
            continue
        try:
            spec = importlib.util.spec_from_file_location("tf_guard_bash_policy", hook)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            levels, warns = mod.load_policy(project)
            return levels.get("git_push", "confirm"), warns
        except Exception as e:  # noqa: BLE001 — a policy error never loosens: the default stays
            return "confirm", [f"could not load the autonomy policy: {e}"]
    return "confirm", []


def cmd_push(run_dir: Path, by: str | None, remote: str | None, project: Path) -> int:
    """The human's "Yes, push" in the loop's question: `git push -u <remote> <task branch>` run here, without a shell, so
    no second permission window appears. Only the task branch recorded in run.json, never forced; the autonomy policy
    (`git_push`) applies as in guard_bash."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not meta.get("key"):
        return no_task(meta)
    if os.environ.get("TF_CONTAINER") == "1":
        return fail("the factory's container has no git keys (decision D1): the human pushes from their own terminal "
                    "(`git push` in the project).")
    level, warns = push_policy(project)
    for w in warns:
        print(f"⚠ {w}")
    stop = (f"run_state.py stage {run_dir} needs --needs stop --code permissions --reason \"the push of the task branch "
            "waits for the human\"")
    if level == "deny":
        return fail(f"the project's autonomy policy says `git_push: deny` — the factory does not push. Finish with a STOP: "
                    f"{stop}; the human pushes by hand.")
    if task_field(run_dir, meta, "mode") == "auto":
        return fail(f"Auto mode: nobody answered the push question, and the policy is `git_push: {level}` — no push "
                    f"without a human. Finish with a STOP: {stop}")
    if not by or not HUMAN.fullmatch(by):
        return fail("a push needs the human's answer \"Yes, push\" in the loop's question: --by human:<id>.")
    branch = meta.get("branch")
    base_branch = (meta.get("base") or {}).get("branch") if isinstance(meta.get("base"), dict) else None
    cur = git_out(project, "branch", "--show-current").stdout.strip()
    if not branch:
        return fail("run.json records no task branch (the loop records it at `stage`/`step` once it is on the story "
                    "branch) — nothing pushed.")
    if branch == base_branch or branch in ("main", "master"):
        return fail(f"`{branch}` is the base branch, not a task branch — the factory pushes only the task's own branch.")
    if cur != branch:
        return fail(f"you are on `{cur or 'a detached HEAD'}`, not on the task branch `{branch}` — the factory pushes only "
                    "the task branch; switch to it first. Nothing pushed.")
    remotes = git_out(project, "remote").stdout.split()
    if not remote:
        up = git_out(project, "config", "--get", f"branch.{branch}.remote").stdout.strip()
        remote = up if up in remotes else ("origin" if "origin" in remotes else (remotes[0] if len(remotes) == 1 else None))
    if not remote or remote not in remotes:
        return fail(f"no such remote ({remote or 'none configured'}; known: {', '.join(remotes) or 'none'}) — nothing pushed.")
    ref = f"refs/heads/{branch}"
    try:   # an explicit refspec without a leading +: never a forced update, whatever remote.<name>.push says
        r = subprocess.run(["git", "-C", str(project), "push", "-u", remote, f"{ref}:{ref}"], capture_output=True,
                           text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        return fail(f"git push did not finish ({e}) — check the network and the credentials, then repeat.")
    if r.returncode != 0:
        return fail(f"git push was rejected — nothing forced. Pull and integrate the remote changes, or ask the human:\n"
                    f"{(r.stdout + r.stderr).strip()}")
    sha = git_out(project, "rev-parse", "HEAD").stdout.strip()
    meta = load(run_dir) or meta
    meta["pushed"] = {"by": by, "at": now_iso(), "remote": remote, "branch": branch, "sha": sha}
    write_run(run_dir, meta)
    print(f"✓ pushed `{branch}` to `{remote}` ({sha[:12]}), upstream {remote}/{branch} — approved by {by}")
    print(f"Next: gh pr create --title \"<the approved title>\" --body-file {run_dir / 'pr-body.md'}")
    return 0


def refresh(project: Path) -> None:
    """Refreshing the preview after a state write; without computing the cost, without interrupting the run on an error."""
    try:
        build_dashboard(project, costs=False)
    except Exception:  # noqa: BLE001 — the preview never breaks the run
        pass


def _script(project: Path, *parts: str) -> Path:
    """A sibling skill's script next to this one (.claude/skills/… or the plugin's skills/)."""
    return Path(__file__).resolve().parents[2].joinpath(*parts)


def _sub(project: Path, path: Path, *args: str) -> int:
    r = subprocess.run([sys.executable, str(path), *args], cwd=project, capture_output=True, text=True, timeout=600)
    out = (r.stdout + r.stderr).strip()
    if out:
        print(out)
    return r.returncode


def cmd_plan(run_dir: Path, project: Path, weight: str | None, rationale: str, fields: dict, by: str | None,
             flag: str | None, flag_reason: str, remove_by: str | None, parks: list[str], base: str | None,
             auto: bool, plan_mode: bool, visual: str | None = None) -> int:
    """§1–§2 bookkeeping in one call (tf stress: ~6 model turns → 1): the approach, the spec check (not for the light
    and quick weights), the feature-flag decision, the parked items, whether a visual check is worth it, the plan stage
    and — without --auto — the wait for the human's consent. It stops at the first refusal and says which step."""
    steps = [("approach", lambda: cmd_approach(run_dir, project, weight, rationale, fields, by))]
    if (weight or "") not in ("light", "quick"):
        steps.append(("spec check", lambda: cmd_spec(run_dir, project)))
    if flag == "none":
        steps.append(("flag", lambda: cmd_flag(run_dir, "none", None, None, flag_reason or "", project)))
    elif flag:
        steps.append(("flag", lambda: cmd_flag(run_dir, "set", flag, remove_by, "", project)))
    else:
        steps.append(("flag mode", lambda: cmd_flag(run_dir, "mode", None, None, "", project)))
    for item in parks or []:
        steps.append(("park", lambda item=item: cmd_park(run_dir, item, project)))
    steps.append(("plan.md", lambda: plan_file_refusal(run_dir, project)))
    steps.append(("shared files", lambda: overlap_gate(run_dir, project, auto)))
    steps.append(("extra steps", lambda: extra_gate(run_dir, project, "plan", base)))
    steps.append(("stage plan", lambda: cmd_stage(run_dir, "plan", None, None, None, auto, None, project,
                                                   plan_mode=plan_mode, visual=visual)))
    if not auto:
        steps.append(("wait for consent", lambda: cmd_stage(run_dir, "needs", "plan", None, None, False, None, project)))
    for name, fn in steps:
        rc = fn()
        if rc not in (0, None):
            print(f"✗ plan: stopped at «{name}» (exit {rc}) — fix it and run `run_state.py plan` again "
                  "(the steps before it are recorded)")
            return rc
        if name == "stage plan":
            worth = _script(project, "tf", "scripts", "ui_snap.py")
            if worth.is_file():
                _sub(project, worth, "worth", str(run_dir), *(["--base", base] if base else []))
    hint = implementer_hint(project, task_weight(run_dir, load(run_dir) or {}) or weight)
    if hint:
        print(hint)
    if review_mode(project) == "final":
        print(f"Scope review: loop.review final — do not ask scope-reviewer after a slice: `finish-slice` defers its review "
              f"by itself (= `--review final`); before stage pr one scope-reviewer review of the whole branch against plan.md, then "
              f"run_state.py review-final {run_dir} pass")
    key = (load(run_dir) or {}).get("key")
    plan_md = checkpoint.read(run_report.docs_dir(run_dir, load(run_dir) or {}) / "plan.md")
    plan_files = plan_slice_files(plan_md)
    rg = run_report.engine(project, "risk_triage.py", "--rigor", ",".join(plan_files)) if plan_files else None
    if rg is not None and rg.returncode == 0 and rg.stdout.strip():
        print(rg.stdout.strip())
    pt = run_report.engine(project, "patterns.py", "hint", "--files", ",".join(plan_files)) if plan_files else None
    if pt is not None and pt.returncode == 0 and pt.stdout.strip():
        print(pt.stdout.strip())
    ms = run_report.engine(project, "module_spec.py", "hint", key) if key else None
    if ms is not None and ms.returncode == 0 and ms.stdout.strip():
        print(ms.stdout.strip())
    meta = load(run_dir) or {}
    if not auto and meta.get("key") and checkpoint.gate_of(meta) == "plan":
        lines = brief_lines(run_dir, project, meta)
        print("\n".join(lines))
        suite_checkpoint(project, meta, lines)
    return 0


def extra_gate(run_dir: Path, project: Path, gate: str, base: str | None) -> int:
    """The configured extra steps before `gate`; 2 when a required one fails or waits for a verdict."""
    ok, lines = run_extra_steps(project, run_dir, load(run_dir) or {}, gate, base)
    if lines:
        print("\n".join(lines))
    return 0 if ok else 2


IMPLEMENTER = re.compile(r"[A-Za-z][A-Za-z0-9.\[\]_-]{1,63}")


def implementer_hint(project: Path, weight: str | None) -> str | None:
    """`loop.implementer` (e.g. sonnet): the session plans and reviews, a cheaper model writes each slice's test and code.
    Not for the full weight — a sensitive change stays with the session's model."""
    value = str(loop_value(project, "implementer") or "").strip()
    if not value or not IMPLEMENTER.fullmatch(value) or weight == "full":
        return None
    return (f"Implementer: {value} (loop.implementer) — per slice, steps 1–2 (the red test, then the code) go to one "
            f"Agent call (subagent_type general-purpose, model {value}) with the slice's line from plan.md, its AC-n "
            "from spec.md, the files and the verify command: it writes the test, runs it red, writes the smallest code, "
            "runs it green and reports the files. You read `git diff`, then the scope review and finish-slice as usual.")


def commit_task_files(run_dir: Path, project: Path) -> int:
    """The task's files in one commit `docs(task): record <KEY>` (§4.4): what `finish` asks for, done here."""
    meta = load(run_dir) or {}
    if not (meta.get("task_dir") and meta.get("key")):
        return 0
    paths = [meta["task_dir"]]
    if meta.get("change") and meta.get("task"):
        paths.append(f"{run_report.CHANGES}/{meta['change']}/runs/{meta['task']}.md")
    elif (project / run_report.CHANGES / "INDEX.md").is_file():
        paths.append(f"{run_report.CHANGES}/INDEX.md")
    paths.append("docs/project/specs")          # module specs composed by close (the pilot), when there are any
    paths = [x for x in paths if (project / x).exists()]
    git = lambda *a: subprocess.run(["git", "-C", str(project), *a], capture_output=True, text=True, timeout=60)
    add = git("add", "--", *paths)
    if add.returncode != 0:
        print(f"✗ git add of the task files: {(add.stdout + add.stderr).strip()[-300:]}")
        return 2
    if git("diff", "--cached", "--quiet").returncode == 0:
        print("✓ the task files are already committed")
        return 0
    msg = ["-m", f"docs(task): record {meta['key']}"] + (["-m", f"Change: {meta['task']}"] if meta.get("task") else [])
    c = git("commit", *msg)
    if c.returncode != 0:
        print(f"✗ the commit of the task files: {(c.stdout + c.stderr).strip()[-300:]}")
        return 2
    print(f"✓ task files committed: docs(task): record {meta['key']} ({git('rev-parse', '--short', 'HEAD').stdout.strip()})")
    return 0


def run_full_suite(run_dir: Path, project: Path) -> None:
    """The whole suite once before the PR, when the slices ran only their related tests (the gate's `related`) — the SKILL
    said "`--full` once before the PR" and the model guessed the call (tf stress r12: `verify <dir> --full` without a
    slice in 5 of 10 runs). The project's own gate command, through the test lock; the result goes to the PR
    description. It does not block: a suite that was red on the base already is the human's to judge."""
    meta = load(run_dir) or {}
    api = task_api(project)
    try:
        gate = json.loads((project / ".claude" / "quality-gate.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not (api and isinstance(gate, dict) and gate.get("related") and gate.get("command")):
        return                                     # without `related` every verify already ran the whole command
    command, _ = api.gate_command(project, [], True)
    if not command:
        return
    import time
    t0 = time.monotonic()
    code, out = api.run_command(project, command, 1800)
    secs = round(time.monotonic() - t0, 1)
    tail = scrub("\n".join(out.strip().splitlines()[-8:]))[-800:]
    target = run_report.docs_dir(run_dir, meta) / "evidence" / FULL_SUITE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((json.dumps({"command": scrub(command)[:400], "exit_code": code, "seconds": secs, "output": tail,
                                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                                   ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    if code == 0:
        print(f"✓ the whole suite before the PR: `{command}` green ({secs} s)")
    else:
        print(f"✗ the whole suite before the PR: `{command}` exit code {code} ({secs} s) — the slices' related tests "
              f"were green. A failure in what this task changed → a red test and the fix (a new round); a failure that was "
              f"red on the base already → say so in the PR. The tail:\n{tail}")


def full_suite_section(docs: Path) -> list[str]:
    try:
        r = json.loads((docs / "evidence" / FULL_SUITE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(r, dict):
        return []
    state = "green" if r.get("exit_code") == 0 else f"red (exit code {r.get('exit_code')})"
    return ["", "## The whole suite", "", f"- {code_span(str(r.get('command', ''))[:200])}: {state}, "
            f"{r.get('seconds', '?')} s, before the PR (the slices ran their related tests)",
            "  ```", *[f"  {ln}" for ln in str(r.get("output", "")).splitlines()[-8:]], "  ```"]


def report_digest(out: str, commits: bool) -> str:
    """What the model needs from the run report at close: its summary lines (time, cost, tokens, plan) and the notes
    after it — not the whole report.md (tf stress r11: ~4,000 characters at every close; the human reads the file)."""
    lines, keep, in_report, head = out.strip().splitlines(), [], False, True
    for ln in lines:
        if ln.startswith("# Run report"):
            in_report = True
            continue
        if in_report:
            if ln.startswith("## "):
                head = False                    # the summary is the bullet list before the first section
            if head and ln.startswith("- ") and not ln.startswith("- Transcripts"):
                keep.append(ln)
            elif ln.startswith("## ") or ln.startswith("|") or not ln.strip():
                continue
            elif ln.startswith(("Task files:", "After the merge", "✓", "✗", "⚠")):
                in_report = False
            else:
                continue
        if not in_report:
            if commits and ln.startswith("Task files:"):   # close commits them right after — no instruction to do it
                continue
            keep.append(ln)
    return "\n".join(keep)


def plan_file_refusal(run_dir: Path, project: Path) -> int:
    """The plan stage needs slices in the task's plan.md (docs/project/changes/<KEY>/plan.md, in git). tf stress r11
    EDGE-009: the model wrote the plan into the run directory, `plan` passed, and finish-slice failed at the end with
    "plan.md has no slice S1" — one wasted slice round. Caught here, with the right path."""
    meta = load(run_dir) or {}
    if not meta.get("key"):
        return 0
    want = run_report.docs_dir(run_dir, meta) / "plan.md"
    try:
        text = want.read_text(encoding="utf-8")
    except OSError:
        text = ""
    if plan_with_deps(text):
        return 0
    rel = want.relative_to(project).as_posix() if want.is_relative_to(project) else str(want)
    stray = next((f for f in (run_dir / "plan.md", project / "plan.md") if f.is_file() and plan_with_deps(
        f.read_text(encoding="utf-8", errors="replace"))), None)
    return fail(f"{rel} has no slice line (`- [ ] S1 — <value> · criteria: … · files: …`)"
                + (f" — the plan is in {stray.relative_to(project).as_posix() if stray.is_relative_to(project) else stray}"
                   f"; move it to {rel} (the task's plan lives in git, next to spec.md)" if stray else ""))


FIX_TITLE = re.compile(r"^fix(\([^)]*\))?!?:", re.I)
REGRESSION = "regression.json"


REPRO_TIMEOUT = 180   # seconds for the tests without the fix: under the 300 s a Bash call gets, so a hang never outlives it
SWAP = "tf-regression-swap.json"   # in the git directory: the fix's files while the proof has them taken out


def swap_path(project: Path) -> Path | None:
    r = subprocess.run(["git", "-C", str(project), "rev-parse", "--git-path", SWAP], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    path = Path(r.stdout.strip())
    return path if path.is_absolute() else project / path


def restore_swap(project: Path) -> list[str]:
    """A regression proof killed mid-run (SIGKILL) left the fix's code taken out: put it back byte for byte."""
    path = swap_path(project) if (project / ".git").exists() else None
    if path is None or not path.is_file():
        return []
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    for f, data in saved.items():
        target = project / f
        if data is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(base64.b64decode(data))
    path.unlink(missing_ok=True)
    return sorted(saved)


def stop_on_term(*_):
    raise SystemExit(143)   # SIGTERM (the agent stops a hanging close): `finally` puts the fix's code back


def prove_fixes(project: Path, key: str, base: str) -> list[dict]:
    """A fix slice's test is proven to catch the bug: its code files go back to before the slice's commit, the slice's
    tests run with the project's gate command (never a command from the evidence) and must FAIL; then the files come back
    byte for byte (superpowers verification-before-completion). A slice is a fix by its commit title (`fix…:`). Files with
    uncommitted changes are never touched — the slice is skipped. proven: True (red without the fix), False (still green
    — the test does not catch the bug), None (not checked, see note)."""
    api, rows = task_api(project), []
    for sid, commit in sorted(slice_commits(project, base).items()):
        sha, _, title = commit.partition(" ")
        if not FIX_TITLE.match(title):
            continue
        files = slice_files(project, key, sid)
        code = [f for f in files if not TEST_FILE.search(f)]
        row = {"slice": sid, "commit": sha, "proven": None, "note": ""}
        rows.append(row)
        dirty = subprocess.run(["git", "-C", str(project), "status", "--porcelain", "--", *code],
                               capture_output=True, text=True).stdout.strip() if code else ""
        tests = len(files) - len(code)
        command = api.gate_command(project, files, False)[0] if api and code and tests else None
        if dirty or not command:
            row["note"] = ("uncommitted changes in its files" if dirty else "no evidence of the slice" if not files else
                           "no test file in the slice" if not tests else "no code file in the slice" if not code else
                           "no gate command (.claude/quality-gate.json)")
            continue
        saved: dict[str, bytes | None] = {f: (project / f).read_bytes() if (project / f).is_file() else None for f in code}
        backup = swap_path(project)
        if backup is not None:
            backup.write_bytes(json.dumps({f: base64.b64encode(d).decode() if d is not None else None
                                           for f, d in saved.items()}).encode("utf-8"))
        try:
            old_term = signal.signal(signal.SIGTERM, stop_on_term)
        except (ValueError, AttributeError):   # not the main thread: the backup file still covers a kill
            old_term = None
        try:
            for f in code:
                target = project / f
                old = subprocess.run(["git", "-C", str(project), "show", f"{sha}^:{f}"], capture_output=True)
                if old.returncode == 0:
                    target.write_bytes(old.stdout)
                elif target.is_file():
                    target.unlink()                     # new in the fix: without the fix it is not there
            rc, out = api.run_command(project, command, REPRO_TIMEOUT)
        finally:
            for f, data in saved.items():
                target = project / f
                if data is None:
                    target.unlink(missing_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
            if backup is not None:
                backup.unlink(missing_ok=True)
            if old_term is not None:
                signal.signal(signal.SIGTERM, old_term)
        if rc == 124:
            row.update(command=scrub(command)[:400], exit_code=rc,
                       note=f"the tests hang without the fix (no exit within {REPRO_TIMEOUT:g} s): an open handle (a "
                            f"server, a timer, a connection) keeps them alive after a failed assertion — close it in "
                            f"after/finally, then `close` again")
            continue
        row.update(proven=rc != 0, command=scrub(command)[:400], exit_code=rc,
                   output=scrub("\n".join(out.strip().splitlines()[-6:]))[-600:])
    return rows


def record_fix_proof(run_dir: Path, project: Path, base: str | None) -> None:
    """close: prove_fixes → evidence/regression.json and one line per fix slice. It does not block: a test that passes
    without the fix is the model's to strengthen (a test that reproduces the bug) and the PR description says so."""
    meta = load(run_dir) or {}
    if not meta.get("key"):
        return
    b = pick_base(project, base)
    rows = prove_fixes(project, meta["key"], b) if b else []
    if not rows:
        return
    target = run_report.docs_dir(run_dir, meta) / "evidence" / REGRESSION
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((json.dumps(rows, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    for r in rows:
        if r["proven"]:
            print(f"✓ {r['slice']}: the regression test fails without the fix (exit {r['exit_code']}) — it catches the bug")
        elif r["proven"] is False:
            print(f"⚠ {r['slice']}: the tests still pass with the fix taken out — they do not catch the bug; write a test "
                  f"that reproduces it (red without the fix), then `close` again")
        else:
            print(f"⚠ {r['slice']}: regression proof skipped — {r['note']}")


def regression_section(docs: Path) -> list[str]:
    try:
        rows = json.loads((docs / "evidence" / REGRESSION).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = ["", "## Regression proof", "", "The fix's code taken out (the files before the slice's commit), the slice's "
           "tests run, the code put back:"]
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        state = ("red without the fix — the test catches the bug" if r.get("proven") else
                 "**still green without the fix — the test does not catch the bug**" if r.get("proven") is False else
                 f"not checked: {r.get('note', '')}")
        out.append(f"- {r.get('slice', '?')} ({code_span(str(r.get('commit', '')))}): {state}")
    return out


def refresh_stale_slices(run_dir: Path, project: Path) -> None:
    """A slice whose files changed after its evidence (a later slice added tests to the same file — tf stress r9: 4 runs
    refused at the pr stage, then the model re-ran verify by hand): `tf task verify` runs again on the final tree with the
    project's own gate command (`.claude/quality-gate.json`, as verify does without --command). The evidence file is in git
    and may come from someone else's branch, so nothing it says is run — only its file list chooses the slice's files,
    and verify keeps them inside the project. Green: fresh evidence; red: it stays red and the pr stage says so."""
    meta = load(run_dir) or {}
    api, key = task_api(project), meta.get("key")
    task = api.load(project, key) if api and key else None
    for sid, sl in sorted(((task or {}).get("slices") or {}).items()):
        state, why = api.slice_state(project, key, sl)
        ev = api.evidence_of(project, key, sl) if state == "unverified" and why.startswith("files changed") else None
        names = (ev or {}).get("files")
        files = [f for f in names if isinstance(f, str) and (project / f).is_file()] if isinstance(names, dict) else []
        if not files:
            continue
        r = run_report.task_state(project, "verify", key, sid, "--files", ",".join(files))
        ok = r is not None and r.returncode == 0
        print(f"{'✓' if ok else '✗'} {sid}: evidence refreshed — its files changed after the evidence "
              f"({why.split(': ', 1)[-1]}); the gate's command ran again" + ("" if ok else f" and failed: "
              f"{((r.stdout if r else '') or '').strip()[-300:]}"))


def foreign_task_paths(run_dir: Path, project: Path, meta: dict, base: str | None) -> list[str]:
    """Paths under docs/project/changes/<other task>/ that the task branch changes against its base (B2, review
    2026-12-12): a forged task.json of another task (mode_by human, trusted authors) would make `tf work` take that task
    after the merge. plan_drift leaves docs/project/changes/ out, so close checks it here."""
    own = run_report.docs_dir(run_dir, meta).name
    ref = base or ((meta.get("base") or {}).get("sha") if isinstance(meta.get("base"), dict) else None) or "main"
    r = subprocess.run(["git", "-C", str(project), "diff", "--name-only", "-z", f"{ref}...HEAD", "--",
                        "docs/project/changes"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return []
    out = []
    for path in r.stdout.split("\0"):
        parts = path.split("/")
        if len(parts) > 4 and parts[3] != own and parts[3] not in out:
            out.append(parts[3])
    return [f"docs/project/changes/{k}/" for k in out]


def gated_areas(project: Path, meta: dict, base: str | None) -> list[dict]:
    """Files of the gated areas (`autonomy.triage.owner_gate`: schema, auth by default) that the task branch changes,
    with their owners from CODEOWNERS (`tf risk`); empty without the engine's triage or when it fails."""
    ref = base or ((meta.get("base") or {}).get("sha") if isinstance(meta.get("base"), dict) else None) or "main"
    r = run_report.engine(project, "risk_triage.py", "--json", "--base", ref)
    if r is None or r.returncode != 0:
        return []
    try:
        return list(json.loads(r.stdout).get("owners") or [])
    except (ValueError, AttributeError):
        return []


def area_fingerprint(areas: list[dict]) -> str:
    return hashlib.sha256("\n".join(sorted(a["file"] for a in areas)).encode("utf-8")).hexdigest()


def area_consent(meta: dict, areas: list[dict]) -> dict | None:
    fp = area_fingerprint(areas)
    return next((a for a in meta.get("area_approvals") or [] if isinstance(a, dict) and a.get("fingerprint") == fp), None)


def _covers(a: str, b: str) -> bool:
    """The same path, or one is a directory holding the other (`src/` covers `src/a.py`)."""
    a, b = a.strip().strip("/"), b.strip().strip("/")
    return bool(a and b) and (a == b or b.startswith(a + "/") or a.startswith(b + "/"))


def other_plans(project: Path, own_key: str | None) -> list[dict]:
    """The plans of the tasks in progress in the repository's other worktrees (`git worktree list`): a run that is not
    done and its plan.md's files. The main checkout counts too; this worktree does not."""
    r = subprocess.run(["git", "-C", str(project), "worktree", "list", "--porcelain"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    if r.returncode != 0:
        return []
    here = project.resolve()
    out = []
    for ln in r.stdout.splitlines():
        if not ln.startswith("worktree "):
            continue
        w = Path(ln[len("worktree "):].strip())
        try:
            if w.resolve() == here:
                continue
        except OSError:
            continue
        for f in sorted((w / ".tf" / "runs").glob("*/run.json")):
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(m, dict) or not m.get("key") or m["key"] == own_key or m.get("stage") == "done" \
                    or m.get("takeover"):
                continue
            files = plan_slice_files(checkpoint.read(w / str(m.get("task_dir") or "") / "plan.md"))
            if files:
                out.append({"key": m["key"], "worktree": w.as_posix(), "files": files})
    return out


def plan_overlaps(project: Path, meta: dict, run_dir: Path) -> list[dict]:
    """The files this run's plan shares with the plans of other tasks in progress: [{file, key, other, worktree}]."""
    mine = plan_slice_files(checkpoint.read(run_report.docs_dir(run_dir, meta) / "plan.md"))
    out = []
    for o in other_plans(project, meta.get("key")) if mine else []:
        for f in mine:
            hit = next((g for g in o["files"] if _covers(f, g)), None)
            if hit:
                out.append({"file": f, "key": o["key"], "other": hit, "worktree": o["worktree"]})
    return out


def overlap_fingerprint(hits: list[dict]) -> str:
    return hashlib.sha256("\n".join(sorted(f"{h['key']}:{h['file']}" for h in hits)).encode("utf-8")).hexdigest()


def overlap_gate(run_dir: Path, project: Path, auto: bool) -> int:
    """At the plan: the files shared with other tasks in progress. In Auto a STOP `overlap` until a human decides the order
    or records `overlap-approve` for exactly these files; without Auto a warning before the plan consent."""
    meta = load(run_dir) or {}
    hits = plan_overlaps(project, meta, run_dir)
    if not hits:
        return 0
    listing = "; ".join(f"{h['file']} ↔ {h['key']} ({h['other']})" for h in hits)
    fp = overlap_fingerprint(hits)
    if any(isinstance(a, dict) and a.get("fingerprint") == fp for a in meta.get("overlap_approvals") or []):
        print(f"ℹ files shared with other tasks in progress, the human agreed to parallel work: {listing}")
        return 0
    if not auto:
        print(f"⚠ files shared with other tasks in progress: {listing} — merging both PRs will conflict; decide the order "
              "at the plan consent (wait for the other task, or go on in parallel)")
        return 0
    why = (f"the plan shares files with other tasks in progress: {listing} — merging both would conflict. The human "
           f"decides the order; to go on in parallel: run_state.py overlap-approve {run_dir.as_posix()} --by human:<id>")
    cmd_stage(run_dir, "needs", "stop", why, None, False, None, project, code="overlap")
    print(f"✗ plan: {why}\nSTOP — overlap")
    return 2


def cmd_overlap_approve(run_dir: Path, project: Path, by: str | None) -> int:
    """The human's consent to parallel work on files another task in progress plans too: bound to these files and tasks
    — a new shared file needs a new consent. An `ask` rule in the settings."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not (by and HUMAN.fullmatch(by)):
        return fail("the order of parallel tasks is the human's decision: --by human:<id>")
    hits = plan_overlaps(project, meta, run_dir)
    if not hits:
        print("ℹ the plan shares no file with another task in progress — nothing to approve")
        return 0
    meta.setdefault("overlap_approvals", []).append({"fingerprint": overlap_fingerprint(hits), "by": by, "at": now_iso(),
                                                     "files": sorted({f"{h['key']}:{h['file']}" for h in hits})})
    write_run(run_dir, meta)
    print(f"✓ parallel work on shared files recorded ({by}): " + ", ".join(sorted({f"{h['file']} ↔ {h['key']}" for h in hits})))
    return 0


def cmd_area_approve(run_dir: Path, project: Path, by: str | None, base: str | None) -> int:
    """The human's consent to the gated areas the task branch changes (a migration, permissions): recorded with the list
    of files — a new file in the area needs a new consent. An `ask` rule in the settings: a human approves the call."""
    meta = load(run_dir)
    if meta is None:
        return fail(f"missing or invalid {run_dir / 'run.json'} — `run_report.py start` creates the run.")
    if not (by and HUMAN.fullmatch(by)):
        return fail("the consent to a gated area is a human's: --by human:<id> (the area's owner or someone they named)")
    areas = gated_areas(project, meta, base)
    if not areas:
        print("ℹ the task branch changes no gated area (tf risk: owner_gate) — nothing to approve")
        return 0
    meta.setdefault("area_approvals", []).append({"fingerprint": area_fingerprint(areas), "by": by,
                                                  "at": now_iso(), "files": sorted(a["file"] for a in areas)})
    write_run(run_dir, meta)
    print(f"✓ consent to the gated areas recorded ({by}): " + ", ".join(sorted(a["file"] for a in areas)))
    return 0


def cmd_close(run_dir: Path, project: Path, base: str | None, commit: bool = False) -> int:
    """§4 in one call (tf stress: ~7 model turns → 1): agreement with the plan, the artifact budget, the criteria trace,
    the pr stage, the PR description, a STOP when there is no remote, and the run report. A trace error stops it: fix the
    test, then run `close` again. Push and the PR itself stay with the loop (the human's consent)."""
    b = ["--base", base] if base else []
    drift = _sub(project, Path(__file__).with_name("plan_drift.py"), str(run_dir), *b)
    budget = _script(project, "core-delivery-lifecycle", "scripts", "pr_budget.py")
    if budget.is_file():
        _sub(project, budget, *b)
    meta0 = load(run_dir) or {}
    if task_weight(run_dir, meta0) in ("normal", "full") and \
            not (run_report.docs_dir(run_dir, meta0) / "evidence" / MANUAL).is_file():
        print("⚠ close: the change was not tried as a user would (`run_state.py try`) — the PR description says so")
    behind = base_moved(project, base)
    if behind:
        print(f"ℹ {behind} — to bring the task branch up to date before the PR: run_state.py update-branch {run_dir}"
              " (a merge; a conflict is the human's)")
    refresh_stale_slices(run_dir, project)
    run_full_suite(run_dir, project)
    record_fix_proof(run_dir, project, base)
    rc = cmd_trace(run_dir, base, project)
    if rc not in (0, None):
        print("✗ close: the criteria trace has an error — fix the test (a criterion without a test or a foreign AC-n), "
              "then run `run_state.py close` again")
        return rc
    if meta0.get("key"):      # the module-spec pilot (specs.modules): the task's criteria into docs/project/specs/
        ms = run_report.engine(project, "module_spec.py", "compose", meta0["key"], *b)
        out = (ms.stdout + ms.stderr).strip() if ms is not None else ""
        if out and not out.startswith("• module specs: off"):
            print(out)
    foreign = foreign_task_paths(run_dir, project, meta0, base)
    if foreign:
        why = (f"the task branch changes the files of another task ({', '.join(foreign[:5])}) — the loop writes only its "
               "own task folder; the human checks these changes and removes them from the branch")
        cmd_stage(run_dir, "needs", "stop", why, None, False, None, project, code="permissions")
        print(f"✗ close: {why}\nSTOP — PR")
        return 2
    areas = gated_areas(project, meta0, base)
    if areas and task_field(run_dir, meta0, "mode") == "auto" and not area_consent(meta0, areas):
        listing = "; ".join(f"{a['file']} ({a['category']}: {' '.join(a['owners']) or 'no owner in CODEOWNERS'})"
                            for a in areas)
        why = (f"the change touches gated areas and needs the owner's consent before the PR: {listing} — after the "
               f"owner's review: run_state.py area-approve {run_dir.as_posix()} --by human:<id>")
        cmd_stage(run_dir, "needs", "stop", why, None, False, None, project, code="permissions")
        print(f"✗ close: {why}\nSTOP — PR")
        return 2
    if areas:
        print("ℹ gated areas (the owner reviews the PR): " + "; ".join(
            f"{a['file']} → {' '.join(a['owners']) or 'no owner in CODEOWNERS'}" for a in areas))
    if extra_gate(run_dir, project, "pr", base) != 0:
        print("✗ close: an extra step before the PR gate (loop.extra_steps) did not pass — fix it, then run `run_state.py "
              "close` again")
        return 2
    for name, fn in (("stage pr", lambda: cmd_stage(run_dir, "pr", None, None, None, False, None, project)),
                     ("plan_drift", lambda: cmd_step(run_dir, "PR", ["plan_drift", "pass" if drift == 0 else "fail"],
                                                     project)),
                     ("pr-body", lambda: cmd_pr_body(run_dir, base, project))):
        rc = fn()
        if rc not in (0, None):
            print(f"✗ close: stopped at «{name}» (exit {rc})")
            return rc
    remote = subprocess.run(["git", "-C", str(project), "remote"], capture_output=True, text=True).stdout.strip()
    stopped = ""
    if not remote:
        cmd_stage(run_dir, "needs", "stop", "the repository has no remote (git remote): the branch cannot be pushed "
                  "and no PR opened — the human adds a remote, pushes and opens the PR with pr-body.md", None, False,
                  None, project, code="environment")
        stopped = "no remote"
    else:
        # the push is decided here, not by a refused `push` call (tf stress r11 EDGE-004: close said "push follows the
        # policy", the model called it, and it was refused): Auto with `git_push: confirm`, or `deny` → the STOP now
        level = push_policy(project)[0]
        if level == "deny" or (level != "allow" and task_field(run_dir, meta0, "mode") == "auto"):
            cmd_stage(run_dir, "needs", "stop", f"the push of the task branch waits for the human (git_push: {level}"
                      + (", Auto mode: nobody to ask" if level != "deny" else "") + ") — the human pushes and opens the "
                      "PR with pr-body.md", None, False, None, project, code="permissions")
            stopped = f"the push waits for the human (git_push: {level})"
    meta = load(run_dir) or {}
    commits = commit or task_field(run_dir, meta, "mode") == "auto"   # Auto: the commit without asking (git-questions)
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("run_report.py")), "finish", str(run_dir)],
                       cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    print(report_digest(r.stdout + r.stderr, commits))
    print(f"✓ report.md written ({(run_report.docs_dir(run_dir, meta) / 'report.md').relative_to(project).as_posix() if run_report.docs_dir(run_dir, meta).is_relative_to(project) else 'report.md'}"
          "; run_report.py finish is done — do not run it again)")
    if commits:
        commit_task_files(run_dir, project)
    if stopped:
        print(f"STOP — PR\nReason: {stopped} · Resume: from PR (push + gh pr create --body-file "
              f"{run_dir.as_posix()}/pr-body.md) — do not call `run_state.py push`")
        return 3
    meta = load(run_dir) or meta
    if meta.get("key"):
        lines = brief_lines(run_dir, project, meta)
        print("\n".join(lines))
        suite_checkpoint(project, meta, lines)
        ready = candidate_lines(project)
        if ready:
            print(f"Standard candidates seen in {checkpoint.CANDIDATE_TASKS}+ tasks (name them to the human after the PR "
                  "question; they decide):")
            print("\n".join(ready))
    print("Next: the push and the PR (git-questions: the human's consent; in Auto `run_state.py push` follows the "
          "policy), then `run_state.py stage <directory> done --pr <number>`")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage")
    s.add_argument("run_dir")
    s.add_argument("stage")
    s.add_argument("--needs", default=None)
    s.add_argument("--reason", default=None)
    s.add_argument("--pr", type=int, default=None)
    s.add_argument("--auto", action="store_true")
    s.add_argument("--plan", dest="plan_mode", action="store_true")
    s.add_argument("--visual", dest="visual", action="store_const", const="on", default=None,
                   help="force the visual check (screenshots before/after), recorded in run.json")
    s.add_argument("--no-visual", dest="visual", action="store_const", const="off",
                   help="no visual check, even for a UI change")
    s.add_argument("--code", default=None)
    s.add_argument("--task", dest="whole_task", action="store_true",
                   help="the question concerns the whole task, not one slice (with the loop.blocked_slices switch)")
    s.add_argument("--effort", default=None, choices=["low", "medium", "high", "xhigh", "max"])
    t = sub.add_parser("step")
    t.add_argument("run_dir")
    t.add_argument("target")
    t.add_argument("rest", nargs="*")
    t.add_argument("--cause", default=None, help="with fail: why the round failed (one sentence)")
    t.add_argument("--dont-repeat", default=None, help="with fail: what not to try again")
    t.add_argument("--next", default=None, help="with fail: the next hypothesis")
    sp = sub.add_parser("spec")
    sp.add_argument("run_dir")
    sp.add_argument("action", nargs="?", choices=["new"])
    fg = sub.add_parser("flag")
    fg.add_argument("run_dir")
    fg.add_argument("action", choices=["mode", "set", "none"])      # consent to another environment is recorded by the human: tf task flag … allow
    fg.add_argument("value", nargs="?")
    fg.add_argument("--remove-by", default=None)
    fg.add_argument("--reason", default="")
    ms = sub.add_parser("message")
    ms.add_argument("code")
    ms.add_argument("--json", action="store_true")
    mo = sub.add_parser("mode")
    mo.add_argument("run_dir")
    mo.add_argument("new", nargs="?")
    apv = sub.add_parser("approve")
    apv.add_argument("run_dir")
    wg = sub.add_parser("weight")
    wg.add_argument("run_dir")
    wg.add_argument("--set", dest="new", default=None)      # lowering is recorded by the human: tf task weight … --by human:<id>
    tr = sub.add_parser("trace")
    tr.add_argument("run_dir")
    tr.add_argument("--base", default=None)
    v = sub.add_parser("verify")
    v.add_argument("run_dir")
    v.add_argument("slice_id", nargs="?", default=None)
    v.add_argument("--files", default="")
    v.add_argument("--command", default=None)
    v.add_argument("--timeout", type=float, default=None)
    v.add_argument("--full", action="store_true")
    v.add_argument("--force", action="store_true")
    dn = sub.add_parser("done")
    dn.add_argument("run_dir")
    dn.add_argument("slice_id")
    dn.add_argument("--message", required=True)
    dn.add_argument("--review", default=None, choices=["pass", "incomplete", "final"])
    rf = sub.add_parser("review-final", help="loop.review: final — the result of one scope review of the whole branch")
    rf.add_argument("run_dir")
    rf.add_argument("result")
    gr = sub.add_parser("gate-related")
    gr.add_argument("run_dir")
    gr.add_argument("--command", default=None)
    gr.add_argument("--not-found", action="store_true")
    gr.add_argument("--rationale", default="")
    ap_ = sub.add_parser("approach")
    ap_.add_argument("run_dir")
    ap_.add_argument("--weight", default=None)
    ap_.add_argument("--rationale", default="")
    ap_.add_argument("--slices", default=None)
    ap_.add_argument("--test-strategy", default=None)
    ap_.add_argument("--verify-scope", default=None)
    ap_.add_argument("--review", default=None)
    ap_.add_argument("--by", default=None)
    fs = sub.add_parser("finish-slice")
    fs.add_argument("run_dir")
    fs.add_argument("slice_id")
    fs.add_argument("--files", default="")
    fs.add_argument("--message", required=True)
    fs.add_argument("--command", default=None)
    fs.add_argument("--timeout", type=float, default=None)
    fs.add_argument("--full", action="store_true")
    fs.add_argument("--force", action="store_true")
    fs.add_argument("--review", default=None, choices=["pass", "incomplete", "final"])
    fs.add_argument("--no-repro", default=None, help="a fix slice: why the bug cannot be reproduced by a test")
    k = sub.add_parser("tick")
    k.add_argument("run_dir")
    k.add_argument("slice_id")
    p = sub.add_parser("park")
    p.add_argument("run_dir")
    p.add_argument("item")
    fe = sub.add_parser("fetch")
    fe.add_argument("run_dir")
    fe.add_argument("action", choices=["begin", "end"])
    fe.add_argument("--what", default="intake")
    bl = sub.add_parser("block")
    bl.add_argument("run_dir")
    bl.add_argument("slice_id")
    bl.add_argument("--question", required=True)
    an = sub.add_parser("answer")
    an.add_argument("run_dir")
    an.add_argument("slice_id")
    an.add_argument("text")
    an.add_argument("--by", default=None)
    qa = sub.add_parser("qa")
    qa.add_argument("run_dir")
    qa.add_argument("question")
    qa.add_argument("answer")
    qa.add_argument("--by", default=None)
    nx = sub.add_parser("next")
    nx.add_argument("run_dir")
    cv = sub.add_parser("convention", help="record a standard candidate: a convention the code follows, with evidence")
    cv.add_argument("run_dir")
    cv.add_argument("rule")
    cv.add_argument("--evidence", default="")
    cvs = sub.add_parser("conventions", help="standard candidates seen in several tasks")
    cvs.add_argument("--all", action="store_true")
    ub = sub.add_parser("update-branch", help="merge the default branch into the task branch (never a rebase)")
    ub.add_argument("run_dir")
    ub.add_argument("--base", default=None)
    ex = sub.add_parser("extra", help="record an agent's verdict for an extra step before a gate (loop.extra_steps)")
    ex.add_argument("run_dir")
    ex.add_argument("step")
    ex.add_argument("verdict")
    ex.add_argument("--note", default="")
    sub.add_parser("profile", help="the project profile for reviewers (the `project` configuration key)")
    bf = sub.add_parser("brief", help="the checkpoint for the human, composed from the task's files")
    bf.add_argument("run_dir")
    rvs = sub.add_parser("revise", help="the human's note at the plan gate: back to the step that wrote spec.md or plan.md")
    rvs.add_argument("run_dir")
    rvs.add_argument("target", choices=checkpoint.REVISE_TARGETS)
    rvs.add_argument("--note", default="")
    rvs.add_argument("--by", default=None)
    pc = sub.add_parser("proceed")
    pc.add_argument("run_dir")
    pn = sub.add_parser("panel")
    pn.add_argument("run_dir")
    pn.add_argument("--record", nargs=2, metavar=("REVIEWER", "VERDICT"), default=None)
    pn.add_argument("--note", default="")
    pn.add_argument("--base", default=None)
    fd = sub.add_parser("finding")
    fd.add_argument("run_dir")
    fd.add_argument("slice_id")
    fd.add_argument("text")
    fd.add_argument("--round", type=int, default=None)
    pu = sub.add_parser("push")
    pu.add_argument("run_dir")
    pu.add_argument("--by", default=None)
    pu.add_argument("--remote", default=None)
    tk = sub.add_parser("takeover")
    tk.add_argument("run_dir")
    tk.add_argument("--by", default=None)
    tk.add_argument("--reason", default="")
    rv = sub.add_parser("revert")
    rv.add_argument("run_dir")
    rv.add_argument("--by", default=None)
    tr = sub.add_parser("try", help="try the change the way a user would; the output becomes PR evidence",
                        usage='run_state.py try <directory> "AC-n: <what you check>" -- <command> [args…]')
    tr.add_argument("run_dir")
    tr.add_argument("what", nargs="?", default="")
    tr.add_argument("--timeout", type=float, default=120.0)
    tr.add_argument("--serve", default=None, help="start the application for the try, stop it after: \"PORT=3000 node app.js\"")
    tr.add_argument("--wait-url", default=None, help="the URL that answers once it is up (default: the try's local URL)")
    tr.add_argument("command", nargs=argparse.REMAINDER)
    pb = sub.add_parser("pr-body")
    pb.add_argument("run_dir")
    pb.add_argument("--base", default=None)
    pl = sub.add_parser("plan", help="approach + spec check + flag + parked + stage plan (+ the wait) in one call")
    pl.add_argument("run_dir")
    pl.add_argument("--weight", default=None)
    pl.add_argument("--rationale", default="")
    pl.add_argument("--slices", default=None)
    pl.add_argument("--test-strategy", default=None)
    pl.add_argument("--verify-scope", default=None)
    pl.add_argument("--review", default=None)
    pl.add_argument("--by", default=None)
    pl.add_argument("--flag", default=None, help="the feature flag key, or `none` (then --flag-reason)")
    pl.add_argument("--flag-reason", default="")
    pl.add_argument("--remove-by", default=None)
    pl.add_argument("--park", action="append", default=[], help="a parked item (repeat for several)")
    pl.add_argument("--base", default=None)
    pl.add_argument("--auto", action="store_true")
    pl.add_argument("--plan", dest="plan_mode", action="store_true")
    pl.add_argument("--visual", dest="visual", action="store_const", const="on", default=None,
                    help="the human's --visual: force the visual check (as stage takes it)")
    pl.add_argument("--no-visual", dest="visual", action="store_const", const="off",
                    help="the human's --no-visual: no visual check")
    oa = sub.add_parser("overlap-approve", help="a human's consent to parallel work on files another task in progress plans")
    oa.add_argument("run_dir")
    oa.add_argument("--by", default=None)
    aa = sub.add_parser("area-approve", help="a human's consent to the gated areas the branch changes (a migration, permissions)")
    aa.add_argument("run_dir")
    aa.add_argument("--by", default=None)
    aa.add_argument("--base", default=None)
    cl = sub.add_parser("close", help="plan_drift + pr_budget + trace + stage pr + pr-body + finish in one call")
    cl.add_argument("run_dir")
    cl.add_argument("--base", default=None)
    cl.add_argument("--commit", action="store_true", help="commit the task files (the default in the Auto mode)")
    d = sub.add_parser("dashboard")
    d.add_argument("--no-cost", action="store_true")
    d.add_argument("--out", default=None)
    d.add_argument("--open", action="store_true", help="open the file in a browser")
    d.add_argument("--live", action="store_true", help="start the live server if needed and print its address")
    d.add_argument("--stop", action="store_true", help="with --live: stop the live server")
    args = ap.parse_args(argv[1:])
    project = Path.cwd()
    back = restore_swap(project)
    if back:
        print(f"✓ restored the fix's code an interrupted regression proof had taken out: {', '.join(back)}")
    if args.cmd == "stage":
        return cmd_stage(Path(args.run_dir), args.stage, args.needs, args.reason, args.pr, args.auto, args.effort,
                         project, plan_mode=args.plan_mode, code=args.code, whole_task=args.whole_task, visual=args.visual)
    if args.cmd == "step":
        return cmd_step(Path(args.run_dir), args.target, args.rest, project,
                        {"cause": args.cause, "dont_repeat": args.dont_repeat, "next": args.next})
    if args.cmd == "flag":
        return cmd_flag(Path(args.run_dir), args.action, args.value, args.remove_by, args.reason, project)
    if args.cmd == "weight":
        return cmd_weight(Path(args.run_dir), args.new, project)
    if args.cmd == "message":
        return cmd_message(args.code, args.json)
    if args.cmd == "mode":
        return cmd_mode(Path(args.run_dir), args.new, project)
    if args.cmd == "approve":
        return cmd_approve(Path(args.run_dir), project)
    if args.cmd == "trace":
        return cmd_trace(Path(args.run_dir), args.base, project)
    if args.cmd == "spec":
        return cmd_spec(Path(args.run_dir), project, new=args.action == "new")
    if args.cmd == "verify":
        if not args.slice_id:   # tf stress r12: `verify <dir> --full` for the whole suite before the PR
            return fail("verify checks one slice: verify <directory> S<n> --files <the slice's files> [--full]; the whole "
                        "suite once before the PR is run by `run_state.py close` itself")
        return cmd_verify(Path(args.run_dir), args.slice_id, args.files, args.command, args.timeout, project, args.full,
                          args.force)
    if args.cmd == "done":
        return cmd_done(Path(args.run_dir), args.slice_id, args.message, project, review=args.review)
    if args.cmd == "review-final":
        return cmd_review_final(Path(args.run_dir), args.result, project)
    if args.cmd == "gate-related":
        return cmd_gate_related(Path(args.run_dir), project, args.command, args.rationale, args.not_found)
    if args.cmd == "approach":
        return cmd_approach(Path(args.run_dir), project, args.weight, args.rationale,
                            {"slices": args.slices, "test_strategy": args.test_strategy,
                             "verify_scope": args.verify_scope, "review": args.review}, args.by)
    if args.cmd == "finish-slice":
        return cmd_finish_slice(Path(args.run_dir), args.slice_id, args.files, args.message, project, args.command,
                                args.timeout, args.full, args.force, args.review, args.no_repro)
    if args.cmd == "tick":
        return cmd_tick(Path(args.run_dir), args.slice_id, project)
    if args.cmd == "park":
        return cmd_park(Path(args.run_dir), args.item, project)
    if args.cmd == "fetch":
        return cmd_fetch(Path(args.run_dir), args.action, args.what)
    if args.cmd == "block":
        return cmd_block(Path(args.run_dir), args.slice_id, args.question, project)
    if args.cmd == "answer":
        return cmd_answer(Path(args.run_dir), args.slice_id, args.text, args.by, project)
    if args.cmd == "qa":
        return cmd_qa(Path(args.run_dir), args.question, args.answer, args.by, project)
    if args.cmd == "next":
        return cmd_next(Path(args.run_dir), project)
    if args.cmd == "convention":
        return cmd_convention(Path(args.run_dir), args.rule, args.evidence, project)
    if args.cmd == "conventions":
        return cmd_conventions(project, args.all)
    if args.cmd == "update-branch":
        return cmd_update_branch(Path(args.run_dir), args.base, project)
    if args.cmd == "extra":
        return cmd_extra(Path(args.run_dir), args.step, args.verdict, args.note, project)
    if args.cmd == "profile":
        return cmd_profile(project)
    if args.cmd == "brief":
        return cmd_brief(Path(args.run_dir), project)
    if args.cmd == "revise":
        return cmd_revise(Path(args.run_dir), args.target, args.note, args.by, project)
    if args.cmd == "proceed":
        return cmd_proceed(Path(args.run_dir), project)
    if args.cmd == "panel":
        return cmd_panel(Path(args.run_dir), args.record, args.note, args.base, project)
    if args.cmd == "finding":
        return cmd_finding(Path(args.run_dir), args.slice_id, args.text, args.round, project)
    if args.cmd == "push":
        return cmd_push(Path(args.run_dir), args.by, args.remote, project)
    if args.cmd == "takeover":
        return cmd_takeover(Path(args.run_dir), args.by, args.reason, project)
    if args.cmd == "revert":
        return cmd_revert(Path(args.run_dir), args.by, project)
    if args.cmd == "try":
        # REMAINDER takes every word after the first positional, options too: the words before `--` are read here
        # (--serve, --wait-url, --timeout and the description, in any order); after `--` is the command
        words, what, opts = list(args.command), args.what, {"serve": args.serve, "wait_url": args.wait_url,
                                                            "timeout": args.timeout}
        head, rest = (words[:words.index("--")], words[words.index("--") + 1:]) if "--" in words else ([], words)
        i = 0
        while i < len(head):
            key = {"--serve": "serve", "--wait-url": "wait_url", "--timeout": "timeout"}.get(head[i])
            if key and i + 1 < len(head):
                opts[key] = float(head[i + 1]) if key == "timeout" else head[i + 1]
                i += 2
                continue
            if not what:
                what = head[i]
            else:
                rest = head[i:] + rest            # an unknown word before `--`: part of the command, as before
                break
            i += 1
        return cmd_try(Path(args.run_dir), project, what, rest, opts["timeout"], opts["serve"], opts["wait_url"])
    if args.cmd == "pr-body":
        return cmd_pr_body(Path(args.run_dir), args.base, project)
    if args.cmd == "plan":
        return cmd_plan(Path(args.run_dir), project, args.weight, args.rationale,
                        {"slices": args.slices, "test_strategy": args.test_strategy, "verify_scope": args.verify_scope,
                         "review": args.review}, args.by, args.flag, args.flag_reason, args.remove_by, args.park,
                        args.base, args.auto, args.plan_mode, args.visual)
    if args.cmd == "overlap-approve":
        return cmd_overlap_approve(Path(args.run_dir), project, args.by)
    if args.cmd == "area-approve":
        return cmd_area_approve(Path(args.run_dir), project, args.by, args.base)
    if args.cmd == "close":
        return cmd_close(Path(args.run_dir), project, args.base, args.commit)
    if args.live and args.stop:
        import dashboard_live
        print("✓ The live dashboard stopped." if dashboard_live.stop(project) else "ℹ No live dashboard is running.")
        return 0
    path = build_dashboard(project, Path(args.out) if args.out else None, costs=not args.no_cost)
    target = path.resolve().as_uri()
    if args.live:
        opts = options(project)
        url, why = live_url(project, start=True) if opts["dashboard_live"] else (None, (
            "the CI variable is set" if os.environ.get("CI") else
            "turned off: dashboard_live/dashboard in .claude/tf.json or TF_DASHBOARD_LIVE=0 / TF_DASHBOARD=0"))
        if url:
            target = url
        else:
            print(f"⚠ The live dashboard did not start ({why}) — the file instead.", file=sys.stderr)
    print(target)
    if args.open:
        why = open_file(target if target.startswith("http") else path)
        if why:
            print(f"⚠ Not opened ({why}) — open the address above in a browser.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

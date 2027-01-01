# pdi — decisions in one source

The `mode-pdi` mode adds to the factory decision recording consistent with the pdi register. Without it the factory works as before.
Install: `tf add mode-pdi`, remove: `tf remove mode-pdi`.

## What it gives
- **Change log:** `python3 .claude/skills/pdi-decisions/scripts/decision_record.py change new CHG-12 --source PRB-34`
  creates `docs/project/changes/CHG-12/` with `intent.md`, `plan.md` and `decisions.md`; the headers follow pdi contract
  0.3.0 (`contract/change.schema.json`). `decision_record.py check` checks the headers and warns when a proposed or
  accepted `plan.md` does not trace the change's decisions in its `## Decisions` section (decision → cuts → requirement
  → how, or "n/a — reason"): a missing row, a row without content, a superseded decision cited. Decisions carry
  `reversibility` and `verify` (sent to pdi as `reversibility` and `confirmation`); `broad` and `one_way` need `verify`.
- **Decisions:** the `pdi-decisions` skill (shared by all personas), after a human approves the draft, records
  the decision about a change in `decisions.md` (`decision add`) and — when the pdi MCP server is connected — in the pdi register:
  a draft (`present_decision_draft`) that a human approves in the pdi console, then `record_decision`, which assigns the
  number `DEC-n` (`decision mark`). Gates, inbox items and triage are decided only with buttons in the pdi console. Unsent: `decision pending`; all
  in JSON: `decision export`.

- **Phases run by pdi (F4):** after a decision at a gate the pdi inbox calls the `sdlc-phase.yml` workflow in the repo
  (`python3 .claude/skills/pdi-decisions/scripts/phase_run.py workflow install`). The workflow records the decision in
  `decisions.md` (`decision_record.py decision gate`), runs the phase persona without interaction (`phase_run.py run`:
  `intent` — maja, `requirements` — ewa, `architecture` — tomasz, `design` — natalia, `delivery` — tf (the factory loop); another
  persona in `.claude/pdi-phases.json`), opens the phase PR on the branch `pdi/CHG-n-<phase>` and sends pdi a request for the
  next gate (`phase_run.py gate request`, a signed `gate.requested` to `PDI_EVENTS_URL/events/tf`).
  Needed: the secrets `ANTHROPIC_API_KEY` and `PDI_TF_SIGNING_SECRET` (the same in the pdi receiver), the variable
  `PDI_EVENTS_URL`; in pdi `PDI_DISPATCH_REPO` points to this repo. When approving a gate, merge the phase PR too — the next
  phase starts from the default branch. Every run costs money (the model); the phase limit is `PDI_PHASE_BUDGET_USD` in pdi.
  Accepting a report in pdi (F3) runs the `intent` phase with the inputs `source` (PRB) and `problem` (the report's content):
  the workflow creates `docs/project/changes/CHG-n/` with the source and the report date (`source_reported_at`, from which
  ShipScope counts lead time from the report), and the persona writes `intent.md` from the reporter's problem.
  The change templates are in English (`## Gate questions`, the plan columns `Slice | Kind | Release | Flag | …`,
  `## Options considered`, `## Change targets`); the readers still accept the Polish forms of older changes.

- **The organization's kill switch (AN6):** a person can pause every agent of the organization in pdi (console,
  Inbox → Agents, or `pdi-records agents pause`). `phase_run.py run` then refuses to start a phase, and the hook
  `agents_pause.py` (PreToolUse) blocks the next tool of a running session with who paused it and why, so the agent
  saves its state and stops; a change pdi has paused (OM1 §5) stops its own phase run the same way. The hook asks pdi
  (`GET /agents/status`, signed with `PDI_TF_SIGNING_SECRET`) at most once a minute, only when `PDI_EVENTS_URL` and the
  secret are set; `TF_AGENTS_PAUSE=0` turns it off. An unreachable pdi never blocks work.
- **Runs on the DI Team board (contract 0.15.0):** the hook `run_report.py` reports every Claude Code session to pdi as
  one agent run: `run.started` at start (who: `git config user.name`; how: `manual`, or `pdi` for a phase run, which
  also carries the change and phase), `run.progress` after each turn (the goal of the active `.tf/wip/` checkpoint as
  the activity) and `run.finished` at the end (with the duration). It sends only when `PDI_EVENTS_URL` and
  `PDI_TF_SIGNING_SECRET` are set in the session's environment (the same as for phases); `TF_RUN_REPORT=0` turns it off.
  No prompt, code or file content leaves the machine; a refused or unreachable pdi never blocks the session (the error
  goes to `.tf/logs/hook-errors.jsonl`). pdi keeps the runs in `agent-runs/`.
- **The agents' audit log (AN15, contract 0.39.0):** the hook `audit_report.py` writes one `agent-audit-event` record
  per action to `.tf/logs/agent-audit.jsonl`: a file edit or write (`propose`, with its path in the project), a shell
  command or an MCP call that is not a read (`execute`), with the outcome (`done`/`failed`), the agent (a subagent's
  type, else `TF_AGENT_NAME`, else `claude-code`), its owner (the person signed in with `tf login`, else
  `git config user.name`), the model the transcript names, the change (`TF_RUN_CHANGE`), the run (the same id as
  `run_report.py`) and the AI inventory entry (`TF_AI_SYSTEM`). Never a command, file content, prompt or answer, and no
  path outside the project. With `PDI_EVENTS_URL` and `PDI_TF_SIGNING_SECRET` it also queues them and sends the queue at
  each turn's end to pdi's `POST /audit/tf` in signed batches of at most 200; pdi keeps them in `agent-audit/` and shows
  them with `pdi-records audit show`. On only with `PDI_SUITE_ORGANIZATION` (the organization's alias, as pdi has it);
  `TF_AUDIT_REPORT=0` turns it off. A batch pdi refuses is dropped and logged, an unreachable pdi keeps the queue.
  A command guard_bash counts as touching production (`prod_command`, `infra_change`, `destructive_sql`) is recorded
  in the system `prod` (AN16); `agent_action.py` classifies, the same as for the permissions below.
- **The organization's agent permissions (AN16, contract 0.45.0):** an admin of the organization sets in DI Identity's
  Admin Console (Agents) what each agent may do in each system (`none` < `read` < `propose` < `execute`, a `*` row for
  every other agent). `tf permissions pull` (and `tf update`, when a person is signed in with `tf login` and the
  organization is known: `--organization`, `PDI_SUITE_ORGANIZATION` or the copy) writes a copy to
  `.tf/config/permissions.yaml`; `tf permissions show` lists it. The hook `permissions_guard.py` (PreToolUse, after
  `agents_pause.py`) blocks a tool call above the agent's level: its own row, else `*`, else `read`; the message names
  the row. It only tightens: `execute` in the matrix removes no question of guard_bash or `autonomy.operations`.
  Note that a shell command is `execute` in `repo`, so `repo: propose` lets an agent edit files but not run commands.
  Without a copy nothing changes; a copy changed by hand counts as `read` everywhere until it is pulled again, and
  guard_paths asks a person before an agent edits it.
- **Decisions in the suite index (D3, contract 0.17.0):** the hook `decision_publish.py` (session start and end) sends
  the project's decisions to pdi as `decision.recorded`: accepted rows of `docs/project/decisions.md` (D-NNN) and
  accepted ADRs in `04-architecture/adr/`. Each carries its origin (app `tf`, the repo, `D-012` / `ADR-0003`, the file,
  its last commit, a GitHub link), so pdi shows it next to the decisions of other apps and links back here; the files in
  the repo do not change. Proposals, rejected and superseded rows are not sent; decisions of a change keep
  `decision pending`. Same switches as above (`PDI_EVENTS_URL`, `PDI_TF_SIGNING_SECRET`; `TF_DECISION_PUBLISH=0` turns
  it off). Resending is idempotent; what pdi accepted is kept in `.tf/cache/decision-publish/sent.json`, an unreachable
  pdi is retried next session. `python3 .claude/hooks/decision_publish.py --dry-run` prints what would be sent.
- **A local copy of the suite decisions (D8):** at session start the hook `decision_cache.py` refreshes a read-only
  copy of the pdi index in `.tf/cache/suite-decisions/` (outside git) with `pdi-records changes` — set
  `TF_DECISION_CACHE_CMD` (e.g. `uv run --directory ~/pdi pdi-records`) or `PDI_REGISTRY_PATH`; `TF_DECISION_CACHE=0`
  turns it off. It adds one line to the session context: how many decisions are binding, how many superseded, how old
  the copy is. `decision_cache.py search <words>` searches the copy and the project's own decisions together. Decisions
  of this repo published by the factory are not copied (they are here); a copy edited by hand is fetched again; without
  pdi the last copy stays and is marked stale.
- **What waits in the pdi inbox, and gate decisions back in the repo (L3 + L10):** at session start the hook
  `inbox_sync.py` asks `pdi-records inbox` (same command and switches as the copy above; `TF_INBOX_SYNC=0` turns it
  off) about the changes this repo has in `docs/project/changes/`. One line says what waits for a human (gate, stage of
  its deadline, who decides by pdi's operating model); each decision that came back since the last session is written
  to the change's `decisions.md` (`decision gate` for a gate, `decision import` otherwise; a number already there is
  skipped) and named in a second line — commit it with the rest of the change. `inbox_sync.py status` shows the last
  result without asking pdi. Needs pdi with `pdi-records inbox`; an older pdi or no pdi leaves the last state, marked
  stale.
- **Signals waiting for the pdi assumption guardian (pdi DM8):** at session start the hook `guardian_check.py` asks
  `pdi-records guardian pending` (same command and switches as above; `TF_GUARDIAN=0` turns it off). When signals wait —
  a breached metric, failed tests or a new problem that may undercut an assumption of a decision — one line names how
  many, the oldest day and a few ids, and says to judge them with `/guardian` (the pdi MCP tools do the judging; the
  hook changes nothing). A guardian that stopped itself on its measures (pdi DM9, log-only mode) is said with pdi's
  reason and how to resume it. An empty queue and no pdi print nothing; `guardian_check.py check` asks by hand.
- **What pdi already decided, or is deciding, in the area of a prompt (pdi P2):** on every prompt the hook
  `decision_hint.py` sends its words to pdi (`pdi-records hints` on stdin or `POST /api/v1/hints`, never in a URL or the
  command line; same command and switches as above; `TF_DECISION_HINTS=0` turns it off). pdi matches without a model —
  this repo's project and general decisions, drafts waiting for approval and open inbox items — and answers with up to
  three lines: "decided" (review; a change of course only by superseding) or "in progress" (add to it rather than start
  a new one), with ids and console links. The model tells the person before it answers. Nothing matches, a prompt of
  one word or no pdi: nothing is printed. pdi keeps no prompt text, only how many hints it showed and their ids.
  `echo "words" | decision_hint.py check` asks by hand.
- **pdi as a service instead of the local command (DA4):** with `PDI_URL` (the remote pdi MCP address, e.g.
  `https://mcp.example.com`) and a suite access token for DI Decision the hooks above read pdi's HTTP API
  (`/api/v1/inbox`, `/api/v1/decisions/changes`, `/api/v1/guardian/pending`, `POST /api/v1/hints`, shared code in
  `pdi_api.py`) instead of `pdi-records`; the token command runs once per session start (per prompt for the hints),
  so a short-lived token is fresh. The token: a person signs
  in once with `tf login` (a code typed in the browser, the suite's client `di-agent-factory-cli`; session in `~/.tf/credentials/suite.json`, mode 0600,
  ending after 24 h without use and after 14 days at most; `tf whoami`, `tf logout`); an agent or a script sets
  `TF_PDI_TOKEN_CMD` (a command that prints a token, e.g. a client-credentials script), which wins over the session.
  https only (http for localhost). When pdi refuses the token (401/403) or the session has ended a line gives the
  reason and says to run `tf login` again; the token itself never appears in output or logs. Without `PDI_URL` and a
  token nothing changes.
- **The approval is pinned to the artifact version (contract 0.21.0):** `gate request` sends the artifact's SHA-256
  (`artifact_sha256`, the file's bytes) and the commit (`artifact_commit`); pdi refuses an approval when the artifact
  changed after the request, and its `gate.decided` carries the approved hash back. The phase workflow writes it into
  the gate entry (`decision gate --artifact-sha256`, input `artifact_sha256`), and `phase_run.py run` does not start
  the next phase when its input artifact (e.g. `plan.md` for delivery, approved at B3) changed since the approval.
- **Change risk at the gate (DV2, contract 0.20.0):** `phase_run.py gate request` adds `risk` to `gate.requested`
  — the same deterministic score as `tf risk` in the PR description (`level`, the items with file and reason), counted
  without the change artifacts in `docs/project/`; a gate whose branch changed only artifacts goes without it. On its
  own it is advisory; pdi's gate policy (below) may act on it.
- **A gate passed by a gate policy rule (DV2 part 2, contract 0.48.0):** in pdi an active rule of the gate policy a
  human adopted may pass B1, B2 or design-review for a change of low risk once the veto window ends without a veto
  (never B3, approve-for-implementation, B4 or B5). Its `gate.decided` carries `policy {rule, version, veto_until}`;
  the phase workflow (input `policy`) and `inbox_sync.py` (`authority: policy` with `automation`) write it into the
  gate entry with `decision gate --policy`: `authority: policy`, `policy_rule`, `policy_version` (SHA-256 of
  `gate-policy.yaml`) and `veto_until`. `decision_record.py check` accepts these fields only on an approved gate
  entry at those gates; a veto is an ordinary decision of a person, recorded without them.
- **An open gate question does not stop the whole delivery (N4, contract 0.19.0):** a question in `## Gate questions`
  may end with markers `[local|broad|one_way; default: <option>; blocks: TSK-n, …]`. Before delivery, an unanswered
  question that is easy to undo (`local`, `broad`) and has a `default` becomes a provisional decision — the loop builds
  with that option and writes `Tymczasowo: …` in the cut's PR, the question stays open in pdi; one with `blocks` stops
  only those cuts; any other unanswered question stops delivery as before. The phase result lists `provisional` and
  `skipped_tasks`; `gate.requested` carries `reversibility` (the strictest) when every question is marked.

- **Security scan on every PR (Z8c-2):** `phase_run.py workflow install --workflow change-check` installs
  `change-check.yml`: the same scan as in the factory's piece loop (`security_scan.py scan` from the tf skill — semgrep
  with the OWASP Top 10 rules and the product's `.semgrep.yml` on the files changed since the PR base, `npm audit` / `pip-audit` when
  a manifest or lockfile changes), and ci_for_sdlc checks the SARIF from `reports/security` (`--sarif`, SEC-001…003) together
  with the change definitions. A scan error (no scanner, an audit that did not run) turns the PR red. In the `delivery` phase
  `sdlc-phase.yml` installs semgrep and pip-audit before the persona, so the factory loop can scan the pieces. The
  `p/owasp-top-ten` rules are fetched from `semgrep.dev` — in the persona's sandbox the host is on the allowlist (Z8a,
  `sandbox_settings.py`) and it works without logging in (a narrower set than after `semgrep login` — the product's own patterns
  in `.semgrep.yml`); in CI without network set the repository variable `TF_SEMGREP_CONFIG` to a rules file in the repo.
  The scan is part of the factory core (the tf skill).

- **Second review before gates B2 and B3 (N1, DZ12):** `second_review.py artifact --change CHG-n --phase P`
  after the `requirements`/`architecture` phase and before the gate request reads the artifact together with the change's decisions and
  (for architecture) `requirements.md` and lists gaps (missing error states, criteria without an example, contradictions
  with a decision, cuts without proof of verifiability, places where an implementer would have to guess) as JSON with a schema and a "Second-model review" section
  in the artifact. Provider: `PDI_SECOND_MODEL` (`openai:<model>` → `OPENAI_API_KEY`, `claude:<model>` →
  `ANTHROPIC_API_KEY`); without `PDI_SECOND_MODEL` or without the provider's key — the fallback
  `claude:claude-sonnet-5-5` marked as a same-vendor review (`same_vendor: true`). The organization's model comes
  first (AN14, contract 0.40.1, decision DS5): with `PDI_EVENTS_URL` and `PDI_TF_SIGNING_SECRET` the script asks the pdi
  receiver `GET /model` and sends the review to the organization's gateway (its default model, or
  `PDI_SECOND_MODEL=gateway:<model>`; the suite token from pdi, or `PDI_AI_GATEWAY_KEY` for `app_key`; `provider:
  gateway`, `same_vendor` guessed from the model name). pdi's 404 → the variables above; a connection pdi cannot read
  → `status: unavailable` (`model_connection_unavailable: <reason>`), never the run's own key instead.
  `phase_run.py gate request` adds the blocking findings (`blocker` and `major`) to the gate questions with the prefix
  `[second review]` (a place to guess: `[would have to guess]`, the question itself), and lists contradictions with decisions with a reference `[contradicts <ref>]`. The second model being
  unavailable shows in the gate request as `second_review: {status: unavailable, reason: …}`. In Actions
  only this step gets `OPENAI_API_KEY` (the key does not reach the persona's container — Z8g). The cost recorded
  in the sidecar (`docs/project/changes/CHG-n/.review/<phase>.json`) counts towards the phase budget (`PDI_PHASE_BUDGET_USD`)
  next to the persona's cost. The second subcommand `comments` checks the reviewer's comments from a PR (N2, A5).

- **PR loop (N2):** after the `delivery` phase in local mode pdi takes every cut PR through rounds:
  an AI review by the product's `REVIEW.md` (`pr_loop.py review`, in the phase container; without the file — the tf template, and
  `pr_loop.py scaffold` adds it to the product) → validation of the comments by the second model (`second_review.py comments`, N1) →
  the `tf` agent fixes only confirmed `critical`/`important` comments and red checks (`pr_loop.py fix`, the CI log as
  quoted data) → a re-review; at most 2 rounds (as DZ6). Unconfirmed comments, those with the second model
  unavailable and those contradicting a change decision go to the human as questions; minor ones (`minor`) — as a list in the PR. **Green**
  = at least one CI check on the PR head and all `pass`/`skipping`; that is why `change-check.yml` has a mandatory
  product verification step (N3, `./verify.sh`). A PR without checks is not green: pdi then runs
  `pr_loop.py verify` in the container and ends with the reason `no_ci_checks`. The PR description gets a completion guide
  section (what is done, what remains, decisions outside the plan, risks), updated after every round. In Actions
  (`sdlc-phase.yml`) there is no loop: a push with the `github.token` token does not run CI on the cut branches.

- **Control bands from ShipScope (F5):** `metric_watch.py check` reads the daily PROD series from the ShipScope service API
  (rollbacks, failed deployments, lead time, number of deployments), computes the `control_band.py` bands and on a point outside 3σ
  in the last days sends pdi `metric.breached` (`--send`). Daily: `metric_watch.py workflow install`
  (`metric-watch.yml`). Needed: the secrets `SHIPSCOPE_TOKEN` (a service token from ShipScope) and `PDI_TF_SIGNING_SECRET`,
  the variables `SHIPSCOPE_URL` and `PDI_EVENTS_URL`; metrics and the baseline in `.claude/pdi-metrics.json`. No model, no
  cost. pdi must accept `metric.breached` from tf (reports, F3) — before that it answers 400.

## Requirement: the pdi MCP server
Recording to the register works only when the session has the `pdi` MCP server (the tools `present_decision_draft`,
`record_decision`, `find_decisions`, `get_decision`) and a human approves each draft in the pdi console (pdi 2026-11-27:
dbqm45/pdi#235, #236; a draft with `supersedes` replaces an earlier decision). The pdi repo describes the installation
(`integrations/claude-code/README.md`; registration `claude mcp add --scope user pdi …`). Without it decisions stay in `decisions.md` with an empty `id` and `sent: no` — nothing is lost.

## What it does not change
The factory core, the project's phase log (`docs/project/0N-*`), other packs and settings — unchanged. A project without
the `docs/project/changes/` directory sees no difference.

## Commands
`decision_record.py change new|check`, `decision add|pending|mark|export|gate`, `phase_run.py prompt|run|gate
request|workflow install`, `metric_watch.py check|workflow install` — full description: the scripts' `--help`.

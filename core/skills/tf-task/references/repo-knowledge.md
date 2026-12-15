# The repository knowledge in the /tf-task loop

`tf init` learns the repository by script and keeps one copy in `.claude/`: the index `.claude/rules/repo/index.md`
(loaded in every session), the skills `repo-stack` (versions, + `docs-index.md`), `repo-recipes` (exemplar files per
kind of change), `repo-ui` (building blocks, tokens), `repo-standards` (the agreed rules and where the standards are)
and the facts in `.claude/repo/` (`knowledge.json`, `code.json`). The session start refreshes it in the background.

## Taking in the story and the plan
- `scout` reads the matching `repo-*` skills together with the story and returns the exemplar file for the kind of
  change (an existing, recent, similar place in the code), the building blocks to use (components, tokens, services,
  helpers) and the agreed rules that apply to the slice's paths.
- The plan names, per slice, the exemplar and the building blocks it follows (in the slice's value text, e.g.
  `… (exemplar: src/invoices/InvoiceList.tsx; blocks: Stack, Table, apiClient)`). The plan line format stays as in
  SKILL.md.
- **A baseline pattern** chosen by the project (`patterns` in `.tf/config/config.yaml`; `stage plan` prints
  `Baseline pattern for <concern>: follow <file>` when the plan's files match) wins over an exemplar the scout found:
  the slice names it as its exemplar. A pattern that does not fit the slice → say why in the plan, do not drop it quietly.
- **A new operation does what its siblings do.** Before the code of a new operation (a domain function, an endpoint,
  a command), read the sibling operations in the same module and list what every one of them does beyond its own
  logic: an audit record (`record(db, …)`), the shared validation helper, the error shape, a transaction, a permission
  check. The new one does the same, even when the story does not say so — it is the repo's contract, not an extra.
  A sibling operation that does it only sometimes is no contract; one the plan deliberately skips → say why in the plan.
  A new file does the same: where its siblings are listed by name (a script in `package.json` that names every
  `src` file, a Makefile target, an index's exports, a build list), the new file joins them in the same slice.
  `run_state.py verify` warns when such a list names the siblings but not the new file.
- **A rule lives in a module; the route only calls it.** When the repo splits a routing layer (`routes`, `router`,
  `handlers`, `controllers`) from modules that hold its rules (a store, a service, a domain module — where the existing
  validation lives), a new rule goes to a module: a filter and its validation beside the existing validation, a format
  (CSV, a report) in a module of its own or beside its siblings. The route only reads the parameters, calls the module
  and sends the answer (status, content type). The criterion's test covers the module directly and the route through
  the public entry (`references/test-depth.md`). `run_state.py verify` prints a hint when the route grew and no module
  beside it changed. A repo that keeps its logic in the routes has no such split — follow the repo.
  (2026-12-14 tf rerun 2: one `LOOP-011` run issued corrections without the audit record every other state change writes.)
- The versions in `repo-stack` beat the model's memory: use the API of the version listed (`tf docs <tech> "<topic>"`).
- **A standard candidate:** a convention the code clearly follows (seen in the exemplar and the files you read) that no
  standard or agreed rule names → `run_state.py convention <katalog> "<the rule in one sentence>" --evidence <file:line>`.
  You do not write it into the standards and do not enforce it beyond the exemplar. The factory counts candidates across
  tasks (`run_state.py conventions`); one seen in 2 tasks is listed by `close` for the human to accept or reject.

## Module specs (a pilot, only with `specs.modules` configured)
A mapped module has `docs/project/specs/<module>.md`: an index of the requirements earlier tasks left there
(`<KEY> AC-n`, the criterion in one sentence, the test that holds it). `run_state.py plan` names the module specs the
plan's files touch. Read the file and write the spec against it: what this task must keep goes to "Unchanged" by id
(`- EBO-12 AC-1: the daily cap stays 45`); a criterion that changes a requirement carries `[replaces EBO-12 AC-1]`; a
requirement the task drops goes to `## Removed` as `- EBO-12 AC-3: <why>` (`tf spec check`, SPEC-012). You do not edit
the module file: `close` composes it after a green trace (a criterion without a test does not enter) and commits it
with the task files, so it is reviewed in the same PR.

## Domain examples in the spec
When the domain docs (`domain*.md`, `domena*.md`) hold numeric examples (`1,035 → 1,04`), `run_state.py spec <katalog> new`
lists them under `## Domain examples`. Before "Unchanged", run each relevant one on the current code (a test through
the public entry) and write `- docs/domena.md:9 1,035 → 1,04 — holds|breaks: `<test>``. A documented rule the code
breaks is a bug: fix it (an AC-n, or `[assumption]` fix in this task) or ask (`question`), never "Unchanged"; an
unrelated example → remove it, or "none, because …" (SPEC-013–015). Found only during a slice → back to the spec.
A `breaks` example goes into the criterion's test whole: every value of the example (`1,035 → 1,04` and
`−1,035 → −1,04`), not only the one the bug shows — a fix made for one value can leave the other wrong (binary
fractions: `1.035 * 100` is `103.4999…`). `run_state.py verify` warns when the test holds some values of the example
but not every value of the example.
"Unchanged" never keeps what a `breaks` example says is wrong: an "Unchanged" item on its subject ("rounding of
positive amounts unchanged" next to `1,035 → 1,04 — breaks`) contradicts the spec — `spec check` reports SPEC-016;
drop or narrow the item. The documented rule wins over the old code, not the code: never edit the domain docs to fit
the code; a rule you think is wrong → a question.

## Agreed rules win over the code's conventions
`repo-standards` states what the code must be (lint restrictions, rules quoted from the confirmed standards pages,
review candidates a human accepted); `repo-recipes` and `repo-ui` state what the code is. A `hard` rule holds always
(in changed lines of an existing file too); a `soft` one holds in new files and gives way to the style of the
surrounding code in an existing file; with no rule, follow the exemplar. Code outside the task's scope you do not
adapt; you note it in the PR description. Candidates from PR reviews that nobody accepted are not rules.

## Work only a session can do
When `index.md` or the session start says work waits for `/tf-init` (standards pages, PR reviews, the cheapest model),
the loop does not do it: say so in one sentence and plan with what `repo-standards` already has. The human runs
`/tf-init` when they choose.

## The gate (stage 3, after green tests)
`python3 .tf/factory/repo_init.py --check --base <gałąź domyślna> --json` checks the change against what `tf init`
learned (UI building blocks, tokens, exemplars, the agreed rules); exit 1 → the gate's FAIL, and its report is the input
of the next attempt (the same two rounds as for the scan). No `knowledge.json` yet → nothing to check.

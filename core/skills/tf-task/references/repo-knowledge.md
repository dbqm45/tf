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
- The versions in `repo-stack` beat the model's memory: use the API of the version listed (`tf docs <tech> "<topic>"`).
- **A standard candidate:** a convention the code clearly follows (seen in the exemplar and the files you read) that no
  standard or agreed rule names → `run_state.py convention <katalog> "<the rule in one sentence>" --evidence <file:line>`.
  You do not write it into the standards and do not enforce it beyond the exemplar. The factory counts candidates across
  tasks (`run_state.py conventions`); one seen in 2 tasks is listed by `close` for the human to accept or reject.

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

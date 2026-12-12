# The code mode: does new code follow the baseline patterns?

You read this when the scan lists `off-pattern` candidates. They exist only when the project names baseline patterns
(`patterns` in `.tf/config/config.yaml`: a concern, the file to follow, `when_paths`, a note) — without them there is
no code mode, and you do not invent a baseline.

## What the scan gives
Per candidate: a file changed since the last sweep report (`since`; without a report, `--since-months`) whose path
matches a concern's `when_paths`, the concern, the baseline file and the last commit. The script judges nothing: a file
in the paths may follow the pattern perfectly.

## Phase 2 — evidence (cheap)
One cheap `Explore` brief (`model: haiku`, `Class: reading`) per concern, with its baseline and its candidates. For each
candidate it reads the baseline first, then the candidate, and returns the places where the candidate does **the same
job differently** — with `file:line` on both sides: e.g. a raw query in a handler where the baseline keeps queries in
a repository, a bare `throw new Error` where the baseline throws a typed error, a test that mocks what the baseline
test runs for real. Style, naming and formatting are not a pattern (the linter's job). No such place → the candidate
is not reported.

## Phase 3 — independent check
As for notes: a fresh `Explore` (`model: haiku`, `Class: review`) gets only the claim and both pointers — "Does
`src/billing/db/raw_sql.ts:12` handle data access differently from `src/db/OrderRepo.ts:8-20`?" — not your verdict.
Only `confirmed` with evidence goes into the report.

## Phase 4 — the report
A confirmed difference goes under **## Conflicts**: the baseline says X, this code does Y. The human decides — the
new code may be the better way (then the baseline changes in `patterns`), or the code should follow it (a task).
You change no code and no `patterns` entry; `apply` lists these candidates as "make it by hand".

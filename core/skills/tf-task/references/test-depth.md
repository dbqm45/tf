# How deep a criterion's test goes

Step 1 of the slice loop. One test per criterion stays the rule (KISS); these say what that test must cover so that
it proves the criterion, not one lucky input. Measured: in the 2026-12-14 tf rerun a blind grade preferred the other
flow on `LOOP-005` because its tests covered several invalid values and the store, while tf's checked one value
through HTTP only (`docs/evals/2026-12-14-powtorka-tf.md`).

## A refusal criterion ("then 400", "is rejected", "is not saved")
- **One value per class of invalid input** the code must refuse, in one parametrized test: a wrong value
  (`"urgent"`), a wrong type (`5`, `null`), empty (`""`, whitespace), missing (no field). Only the classes the input
  can take — a boolean query parameter has no "wrong type" beyond an unknown string.
- **The state is unchanged after the refusal:** nothing was stored, no number was used, the record is as before
  (read it back through the same entry).
- A valid boundary value next to the invalid ones (`"HIGH"` accepted when `"urgent"` is refused) when the criterion
  names normalisation or a limit.

## Where the rule lives
- The test goes through the public entry the criterion speaks of (an endpoint, a command, a component) — that stays.
- When the rule itself lives in an **exported module** function (a store, a domain or money module) that other code
  calls too, add a test there as well: a later caller gets the rule without going through the endpoint. A private
  helper gets no test of its own.

## A UI criterion ("the button sends …", "the list shows …")
- Run the code: load the page script on a minimal stub DOM (or the project's UI test tool), click the control and check
  what it sends (the request's method, path and body) or what it shows. A test that reads the script's **source text**
  and looks for a string or a regex proves the text is there, not that the button works — `verify` warns about it.
- Reading the source to run it (Node's `vm`, the runner's import) is fine: the check is on the behaviour.

## The criterion id and the test name
- The id goes in a comment above the test (`// AC-1`, `# AC-1`); the test name says the behaviour in the repo's words
  ("accepts a priority in any case"). The trace finds the id in the comment. An `AC-1:` prefix in the name reads as
  ticket jargon to a reviewer — use it only where the repo's tests already name criteria that way. `verify` warns.

## What it is not
- Not every edge case: cases the criteria do not name go to `parked.md` (KISS).
- Not a test per class: one parametrized test per criterion, the classes as its rows.

# Trying the change as a user would

Passing tests do not prove the feature works as intended (a route not wired, a wrong response shape, a template that
does not render). Before the PR, at normal and full weight, try the change through its real entry — the way a user or a
caller would — and keep the result as evidence.

1. Pick the acceptance criteria a user can see and take their example values.
2. Reach the real entry:
   - an HTTP API → let `try` start it: `run_state.py try <katalog> --serve "PORT=3917 node src/server.js" "AC-n: …" --
     curl -s http://localhost:3917/api/…` — it starts the application in the background, waits until the URL answers,
     runs the try and stops the application (not `PORT=… node …` by hand: in the foreground it never ends and an
     unattended run refuses it);
   - a command-line tool → run it with the example input;
   - a library → a few lines that call the public entry (`node`, `python3`);
   - a screen → the visual check (`references/visual-check.md`) covers it.
3. Record each try: `run_state.py try <katalog> "AC-n: <what you check>" -- <command> [args…]` — it runs the command
   (programs for trying a change only, and the `guard_bash` hook decides as on Bash), keeps the exit code and the tail
   of the output in `evidence/manual.json` (secret-like values masked), and the PR description shows it under
   "Tried as a user".
4. Wrong behaviour when tried → it is a missing test: first a red test for it (the next round), then the fix.
5. Stop what you started by hand (`--serve` stops its application itself).

Without a way to run the application here (no start script, a missing service): say so in the report; the PR description
shows "not recorded", and `close` warns.

Source: S. Willison, "Agentic manual testing", Agentic Engineering Patterns (simonwillison.net, read 2026-11-29);
M. Pocock, the `/pr` skill — "Evidence that it works" (aihero.dev, read 2026-11-29).

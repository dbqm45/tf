# The checkpoint and a revision

`run_state.py plan` (without `--auto`) and `close` end with a `Checkpoint` block composed by `checkpoint.py` from the
task's files, not from the conversation: Done, Next, Review (the files to read), Open risks (parked.md, the spec's open
questions, `[assumption]` lines, slices without green evidence, a red whole suite, a factory changed under the run),
Fixed by the run (important review findings), Decided by the run (each decision with who made it: the run or the
human), then the question with the recommended answer first. Again at any time: `run_state.py brief <katalog>`.

- **Show it as it is.** Do not retell it; the human reads the files named under Review.
- **The plan gate question:** the options in the order the block gives them (AskUserQuestion, the first one
  "(Recommended)"). The suggested notes come from parked.md and the open questions; the human picks one or writes their own.
- **Consent** → `run_state.py approve <katalog>`.
- **A revision** → `run_state.py revise <katalog> spec|plan --note "<the human's words, verbatim>" --by human:<id>`:
  the note goes to `events.jsonl` and `run.json` (`revisions`), the run goes back to the step that wrote the document.
  Rewrite only what the note asks (a spec revision: then plan.md where the criteria changed, `run_state.py spec
  <katalog>` until `✓`), then `run_state.py plan …` again: it checks the documents and asks the question again.
- **At most 3 revisions per run.** Then the block offers no revision: the task is unclear or too big — a STOP with the
  code `split` or `question`.
- **A changed factory** (`the factory changed since this run started` among the risks or in the resume `Next`): an
  update changed the /tf-task process under the run; go on under the installed rules and tell the human in one sentence.

# Copy: the suite contract's comment noise set

A byte-for-byte copy of `contract/fixtures/comment-noise/` (`rules.json`, `cases.json`) from the tag
`contract-v<VERSION>` of dbqm45/di-contract (AN12, decision 1). The rules and cases are described in that folder's
README. `test_comment_noise.py` checks that `intake.py comments` uses these rules and gives every case's result. DI
Definition filters by the same set.

Never edit the copy by hand: `rules.json`, `cases.json` and `VERSION` are written by `python3 tools/sync_contract.py
sync` from the pin `tools/pdi-contract.json`, and `sync_contract.py check` (CI) compares them with the tag. A mismatch
in `test_comment_noise.py` is a bug in `intake.py`, or a contract change: a new version in the pin, then `sync`.

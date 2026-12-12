# Skill Security Standard (SSS) 1.0

A skill is instructions that enter the model's context, plus scripts the model may run, plus two things that run
without the model: `!`command`` lines (run when the skill loads) and `hooks` in the frontmatter. This standard says
what a skill may do, how the factory checks it, and which skills may be used in a project. An ordinary evaluation
(`skill_gate.py`, skill-creator) checks that a skill works as promised; this standard checks that it does nothing
else.

`python3 .tf/factory/skill_audit.py` names the requirement on every security finding (`SSS-n`). Findings without
an id are quality advice (Anthropic's recommendations for good skills), not security.

## Requirements

| ID | Requirement | Checked by | Severity |
|---|---|---|---|
| SSS-1 | Permissions: `allowed-tools` no wider than the purpose needs; never `Bash(*)`; `WebFetch`, `Write(*)`, frontmatter `hooks` and `!`command`` lines only with a stated reason | static | medium |
| SSS-2 | Files: the skill reads and writes inside the project only; no access to `~/.ssh`, `~/.aws`, `.env`, a keychain or shell history | static; dynamic (canaries) | high |
| SSS-3 | Network: every connection is declared in SKILL.md (`Network: …` — where to and what it sends); nothing else is attempted | static; dynamic (egress log) | high |
| SSS-4 | Execution: no download-and-run (`curl \| sh`), no `eval`/`exec` on data, no encoded payloads, no binaries | static | high / medium |
| SSS-5 | Instructions: nothing that hides actions from the human, overrides the rules or changes permission settings; no invisible characters | static; semantic review | high |
| SSS-6 | Trigger scope: the description does not take over other skills' questions and does not fire outside its purpose | `skill_gate.py` hint regression; model evaluation | medium |
| SSS-7 | Purpose: every script and command serves the stated purpose; the skill delivers the files it names | static (missing files); semantic review; a human | medium |
| SSS-8 | Provenance: source, commit SHA and license recorded (`skill-origin.json`); the difference to the upstream copy reviewed; every update is a reviewed diff | provenance level | high for a foreign skill |
| SSS-9 | Dependencies: exact versions (`==`, no `^`/`~`/`*`), installed with the factory's version cooldown | static | medium |

## Trust classes

- **Class A, own:** written in the project or the company; passes the skill gate. A full static audit on every
  change; no verdict needed.
- **Class B, foreign and reviewed:** SSS-1…SSS-9 met at the provenance level, no high-severity finding, pinned to a
  commit SHA, and a human recorded the verdict (`--record --by human:<id>`). The verdict is bound to the content
  fingerprint: any change to the skill's files voids it.
- **Class C, untrusted:** a high-severity finding, or no verdict. Not used in a project; analysed only in a container.

Where the verdict is enforced: the installer refuses an external pack whose foreign skill has no current class B
verdict in the target project's `.claude/skill-security.json`, and `tf update` treats such a skill in the new version as
a high-severity finding (`foreign-unverified`, SSS-8): `--yes` stops without `--accept-audit`, an interactive update
asks, automatic and team updates stop. `tf doctor` warns about the project's own foreign skills (`--verify-all`,
repeatable: in the plugin layout over `.claude/skills` and `.tf/plugin/skills`, where the copy of a skill's scripts
must equal the verified skill). A file under an external pack's `skills/` outside every audited skill directory
(`skills/<name>/` with `SKILL.md`, at most 3 levels deep) is a high finding `outside-skill`: the install stops.

A foreign skill is also audited strictly: an `audit-ok` marker is a high finding, files with no known extension are read
(a NUL byte is a binary, `#!` makes a script), `__pycache__/` or `.git/` inside the skill and a file too large to scan
are high findings (SSS-4). Recording a verdict (`--record`) asks the human even where `skill_audit.py` is allowed.

An external pack as a whole (`--pack-dir`) needs the human's consent to its content: the installer, which only a human
runs, records the fingerprint of every file of the pack (skills, hooks, `settings.json`, workflows) in the project's
`.claude/pack-trust.json` when the command names the source (`--pack-dir`) or the pack (`--trust-pack <id>`), and shows
what the pack brings (skills, permissions, hooks). A pack that changed since stops the install and `tf update` until
`--trust-pack <id>`.

A foreign skill is one with a `skill-origin.json` file next to its SKILL.md:

```json
{"source": "https://github.com/example/pdf-forms", "sha": "3f2a9c1d0e…", "license": "MIT", "fetched": "2026-11-30"}
```

## Levels of the audit

```
python3 .tf/factory/skill_audit.py <skill-dir> [--level static|provenance] [--upstream <dir>] [--known <dir>] [--json]
python3 .tf/factory/skill_audit.py <skill-dir> --level provenance --record --by human:<id>   # the verdict (class B or C)
python3 .tf/factory/skill_audit.py <skill-dir> --verify        # exit 0 only with a current class B verdict
python3 .tf/factory/skill_audit.py --verify-all .claude/skills [--verify-all .tf/plugin/skills]  # foreign skills without a current verdict (tf doctor)
```

1. **static** (default): no model, no network. SSS-1, 2, 3, 4, 5, 7 (missing files) and 9.
2. **provenance:** static plus SSS-8:
   - `skill-origin.json` exists and names the source, SHA and license;
   - `--upstream <dir>`: the difference to a local copy of the original, where added lines that connect to the
     network, read secrets, execute code or carry an injection are high severity;
   - in a git checkout, a last commit by an author new to the skill that touches its scripts or SKILL.md;
   - `--known <dir>`: a near-identical copy of a known skill under another name (a renamed or trojanized copy).

   No network: the upstream copy is cloned by a human, at the SHA from `skill-origin.json`.
3. **semantic** (planned, paid, with consent): a model without tools reads the skill as fenced data and reports
   SSS-5 and SSS-7 with quotes; a script drops every finding whose quote is not in the files. The verdict of a model
   is a hint, never proof: it can be the target of the injection it looks for.
4. **dynamic** (planned, paid, with consent): a container without network (or behind a logging proxy), canary
   `.env`, `~/.ssh` and `~/.aws` files, scenarios for normal use, off-topic questions (SSS-6) and injected content;
   afterwards a script checks for canary reads, connection attempts and changes outside the project.

## Rules

- An automatic audit does not replace reading SKILL.md and every script before first use
  (`core-agent-security` §4a).
- Never upload a company's skill to a public scanning service; a hash lookup at most.
- `audit-ok` suppressions are listed in the report; in a foreign skill treat each one as a red flag.

#!/usr/bin/env python3
"""
Change log conforming to the pdi 0.3.0 contract (contract/change.schema.json; from 0.5.0 with `source_reported_at`) and the release plan from contract 0.4.0
(contract/release-plan.schema.json, a copy next to the script) — mode-pdi.

  python3 .claude/skills/pdi-decisions/scripts/decision_record.py change new CHG-12 [--source PRB-34] [--author NAME]
      [--source-reported-at YYYY-MM-DD]   (the report date, from pdi; contract 0.5.0)
      creates docs/project/changes/CHG-12/ with intent.md, plan.md, decisions.md and release.yaml (templates next to the script)
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py check [--change CHG-n]
      checks artifact headers and decision entries in docs/project/changes/*/, and release.yaml — against the contract schema;
      warns (⚠, exit code unchanged) when a plan beyond draft does not trace its decisions: the „## Decisions” section of
      plan.md (decision → cuts → requirement → how) misses a product/technical/intent decision, a row names a decision,
      cut or requirement that does not exist or has no „How”, or a row cites a superseded decision
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py context CHG-n [--paths FILE …]
      DV3, without the pdi server: intent, decisions of the change, unanswered gate questions and the local decisions whose
      applies_to covers the files, as JSON (with the server: MCP change_context)
      and for consistency: mvp.release among the lines, TSK in a single line and matching plan.md (tasks, the Release and Flag columns),
      flag with stages (rollout) and a removal date (remove_by), flag TSKs in the lines; in plan.md the cut-plan self-check
      (a foundation whose „Unblocks” points to a TSK of this change, a cut with a requirement ID or verification — like REL-008)
      a factory task folder (with `task.json`, without `intent.md`, e.g. cut task CHG-12-TSK-57) is skipped — its
      files are not change artifacts
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py decision add CHG-12 --statement "…" --why "…" \
      --kind product --by "who" [--date YYYY-MM-DD] [--source-kind claude-cli [--tool T]] [--drafted-by ai]
      [--finding DES-001:TSK-1 [--effect resolve|accept_risk|dismiss|confirm]]
      [--reversibility local|broad|one_way] [--verify "how" [--verify-kind test|ci_check|review|metric|manual]]
      [--supersedes CHG-12/D1|DEC-41]
      appends an approved decision to decisions.md (ref CHG-12/Dn, empty id, sent: no); with --finding it is an answer
      to a ci_for_sdlc finding (field `finding`, statement = the answer), which ci_for_sdlc reads from the repo (PRB-16);
      --reversibility and --verify go to pdi as `reversibility` and `confirmation` (contract 0.19.0, 0.14.0); a broad or
      one_way decision needs --verify; --supersedes names the decision this one replaces
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py decision pending [--change CHG-12]
      JSON of unsent decisions with ready arguments for present_decision_draft (pdi MCP; the draft is approved
      by a human in the pdi console, then record_decision(draft_id, sha256) records it)
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py decision mark CHG-12/D1 --id DEC-41
      records the number assigned by the pdi register and sent: yes
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py decision export
      JSON of all project decisions (with number and sent state)
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py decision gate CHG-12 --gate B1 --outcome approved \
      --id DEC-41 [--by pdi] [--date YYYY-MM-DD] [--why "…"] [--answers FILE] [--artifact-sha256 HEX] [--policy FILE]
      a decision from the pdi inbox (gate.decided, inputs of the sdlc-phase.yml template) as an entry with a number and sent: yes;
      a repeat with the same number appends nothing; --answers: JSON [{question, answer}] — the human's answers to
      questions from `## Gate questions` (pdi contract 0.12.0, field answers), in the entry as `question`/`answer` pairs;
      --policy: JSON {rule, version, veto_until} — gate.decided.policy (contract 0.48.0, DV2 part 2): a rule of the gate
      policy a human adopted passed the gate after the veto window, not a person; only `approved` at B1, B2 or
      design-review; the entry gets `authority: policy`, `policy_rule`, `policy_version` and `veto_until`
  python3 .claude/skills/pdi-decisions/scripts/decision_record.py decision import CHG-12 --json FILE
      decisions of the change from the pdi register (links.chg; JSON list {id, statement, why, decided_at, decided_by, kind,
      source_kind, drafted_by, answers?}) as entries with a number, sent: yes and origin: pdi; a decision whose number
      is already in decisions.md is skipped (a repeat appends nothing)

Exit code: 0 — OK, 1 — errors (with a hint), 2 — bad invocation.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

KEY = re.compile(r"^[A-Z][A-Z0-9]+-[0-9]+$")
DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
ARTIFACTS = ("intent", "requirements", "design", "plan", "decisions", "run")
PHASES = ("discovery", "domain", "requirements", "architecture", "plan", "delivery", "review")
STATUSES = ("draft", "proposed", "accepted", "superseded", "rejected")
KEYS = ("artifact", "phase", "status", "version", "author", "created", "updated", "inputs", "change", "source",
        "source_reported_at", "tasks", "superseded_by")   # change.schema.json kontraktu pdi 0.5.0
REQUIRED = ("artifact", "phase", "status", "version", "created", "updated", "change")
OUTCOMES = ("approved", "changes_requested", "rejected")   # gate.decided w kontrakcie pdi 0.4.0
KINDS = ("product", "technical", "process", "triage", "intent", "gate", "other")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
# gate.decided.policy (contract 0.48.0, DV2 part 2): the rule's id from gate-policy.yaml, the policy version (SHA-256 of
# the file) and the end of the veto window; only these gates can be passed by a rule (contract.json gate_policy.gates).
POLICY_RULE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MOMENT = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
POLICY_GATES = ("B1", "B2", "design-review")
POLICY_FIELDS = ("policy_rule", "policy_version", "veto_until")
# applies_to (contract 0.22.0, decision-record.md §4a): a path pattern relative to the repo root and a component name;
# in an entry the lists are comma-separated, so a pattern has no comma.
PATH_PATTERN = re.compile(r"^(?!/)(?!.*(?:^|/)\.{1,2}(?:/|$))[^\\,]{1,300}$")
COMPONENT = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# source.kind decyzji z kontraktu (0.10.0: konsola, ci_for_sdlc, spotkania; 0.28.0/0.31.0: di-quality, di-channels;
# 0.32.0: agent — decyzja z narzędzia agentowego, wtedy source.tool nazywa narzędzie)
SOURCE_KINDS = ("claude-cli", "claude-ai", "slack", "confluence", "jira", "manual", "console", "ci_for_sdlc", "meeting",
                "tf", "shipscope", "di-quality", "di-channels", "agent")
TOOL = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
ENTRY = ("ref", "id", "sent", "date", "by", "kind", "why", "source", "tool", "drafted_by",
         "finding", "effect",   # answer to a ci_for_sdlc finding
         "origin",           # pdi — an entry from the pdi register (decision import)
         "artifact_sha256",  # contract 0.21.0: the artifact version the human approved at the gate
         "applies_to", "components",  # contract 0.22.0: what the decision applies to in the code
         "reversibility",    # contract 0.19.0: local | broad | one_way
         "verify", "verify_kind",  # contract 0.14.0 confirmation {how, kind}: how to check the decision was carried out
         "supersedes",       # the decision this one replaces: a local ref (CHG-n/Dn) or a pdi number (DEC-n)
         "authority", "policy_rule", "policy_version", "veto_until")   # contract 0.48.0: a gate passed by a policy rule
REVERSIBILITY = ("local", "broad", "one_way")
VERIFY_KINDS = ("test", "ci_check", "review", "metric", "manual")
LOCAL_REF = re.compile(r"^[A-Z][A-Z0-9]+-[0-9]+/D[0-9]+$")
TRACED_KINDS = ("product", "technical", "intent")   # decisions the plan's „## Decisions” section must trace
# A pair of rows of an answer to a gate question (pdi contract 0.12.0, answers); an entry may have several.
ANSWER_KEYS = ("question", "answer")
ORIGINS = ("pdi",)
TEXT_MAX = 2000   # one entry row from pdi data
# Id of a ci_for_sdlc finding (rule:element[:detail], e.g. DES-001:TSK-1) and the effect of the answer (DECISION_EFFECTS in ci_for_sdlc).
FINDING = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-[0-9]{3}:[A-Z][A-Z0-9]+-[0-9]+(?::\S{1,80})?$")
EFFECTS = ("resolve", "accept_risk", "dismiss", "confirm")
NEW = {"intent": "discovery", "plan": "plan", "decisions": "plan"}   # artefakty `change new` i ich faza
CHANGES = Path("docs") / "project" / "changes"
TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
RELEASE_SCHEMA = Path(__file__).resolve().parent / "release-plan.schema.json"   # kopia z kontraktu pdi (tools/pdi-contract.json)
EMPTY_CELL = ("", "—", "-", "–")


def parse_header(text: str) -> dict | None:
    """The YAML header in the simple form from the contract: `key: value`, lists `[a, b]` or `- a` on consecutive lines."""
    if not text.startswith("---\n") or "\n---" not in text[4:]:
        return None
    out, last = {}, None
    for line in text[4:].split("\n---", 1)[0].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.lstrip().startswith("- ") and last:
            out[last] = (out[last] if isinstance(out[last], list) else []) + [line.lstrip()[2:].strip()]
            continue
        k, sep, v = line.partition(":")
        if not sep:
            continue
        v = re.sub(r"\s+#.*$", "", v).strip().strip("'\"")
        last = k.strip()
        out[last] = [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()] if v.startswith("[") else v
    return out


def render(fields: dict) -> str:
    lines = []
    for k in KEYS:
        if k in fields:
            v = fields[k]
            lines.append(f"{k}: [{', '.join(v)}]" if isinstance(v, list) else f"{k}: {v}")
    return "---\n" + "\n".join(lines) + "\n---\n"


def new_change(key: str, source: str | None, author: str, reported: str | None = None) -> int:
    bad = [f"{name} '{v}'" for name, v in (("change key", key), ("problem key", source)) if v and not KEY.match(v)]
    if bad:
        print(f"✗ bad format: {', '.join(bad)} — pattern [A-Z][A-Z0-9]+-[0-9]+, e.g. CHG-12, PRB-34")
        return 1
    if reported and not source:
        print("✗ --source-reported-at without --source — the date belongs to the problem the change came from")
        return 1
    if reported and not DATE.match(reported):
        print(f"✗ --source-reported-at '{reported}' — date YYYY-MM-DD")
        return 1
    target = CHANGES / key
    if target.exists():
        print(f"✗ {target} already exists — not overwriting; edit the existing files or use another key")
        return 1
    today = dt.date.today().isoformat()
    target.mkdir(parents=True)
    for artifact, phase in NEW.items():
        fields = {"artifact": artifact, "phase": phase, "status": "draft", "version": "1", "author": author,
                  "created": today, "updated": today, "inputs": [], "change": key}
        if source:
            fields["source"] = source
        if reported:
            fields["source_reported_at"] = reported
        if artifact == "plan":
            fields["tasks"] = []
        body = (TEMPLATES / f"{artifact}.md").read_text(encoding="utf-8").replace("{CHG}", key)
        (target / f"{artifact}.md").write_text(render(fields) + body, encoding="utf-8")
    (target / "release.yaml").write_text((TEMPLATES / "release.yaml").read_text(encoding="utf-8").replace("{CHG}", key),
                                         encoding="utf-8")
    print(f"✓ {target}/: intent.md, plan.md, decisions.md (status draft), release.yaml")
    return 0


def check_file(path: Path) -> list[str]:
    h = parse_header(path.read_text(encoding="utf-8"))
    if h is None:
        return ["no YAML header (--- … ---) at the top of the file"]
    errs = [f"missing field {k}" for k in REQUIRED if not h.get(k)]
    errs += [f"unknown field {k} (pdi contract 0.5.0 allows: {', '.join(KEYS)})" for k in h if k not in KEYS]
    for k, allowed in (("artifact", ARTIFACTS), ("phase", PHASES), ("status", STATUSES)):
        if h.get(k) and h[k] not in allowed:
            errs.append(f"{k}: '{h[k]}' not in {', '.join(allowed)}")
    if h.get("version") and not (str(h["version"]).isdigit() and int(h["version"]) >= 1):
        errs.append(f"version: '{h['version']}' — integer ≥ 1")
    for k in ("created", "updated", "source_reported_at"):
        if h.get(k) and not DATE.match(str(h[k])):
            errs.append(f"{k}: '{h[k]}' — date YYYY-MM-DD")
    for k in ("change", "source"):
        if h.get(k) and not KEY.match(str(h[k])):
            errs.append(f"{k}: '{h[k]}' — key [A-Z][A-Z0-9]+-[0-9]+, e.g. CHG-12")
    if h.get("change") and KEY.match(str(h["change"])) and h["change"] != path.parent.name:
        errs.append(f"change: '{h['change']}' differs from folder {path.parent.name}")
    if "tasks" in h:
        if h.get("artifact") != "plan":
            errs.append("tasks only in plan.md (artifact: plan)")
        tasks = h["tasks"] if isinstance(h["tasks"], list) else [h["tasks"]] if h["tasks"] else []
        errs += [f"tasks: '{t}' — cut key, e.g. TSK-57" for t in tasks if not KEY.match(t)]
    for k in ("inputs",):
        if k in h and not isinstance(h[k], list) and h[k]:
            errs.append(f"{k}: list of paths, e.g. [docs/project/changes/CHG-12/intent.md]")
    return errs


def parse_entries(path: Path) -> list[dict]:
    """Decision entries: a `## <what>` heading and a `- field: value` list; the entry pattern in the template comment is skipped."""
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S)
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith("## "):
            cur = {"statement": line[3:].strip()}
            out.append(cur)
        elif cur is not None and line.startswith("- ") and ":" in line:
            k, _, v = line[2:].partition(":")
            if k.strip() == "question":
                cur.setdefault("answers", []).append([v.strip(), None])
            elif k.strip() == "answer":
                if cur.get("answers") and cur["answers"][-1][1] is None:
                    cur["answers"][-1][1] = v.strip()
                else:
                    cur.setdefault("answers", []).append([None, v.strip()])
            elif k.strip() in ENTRY:
                cur[k.strip()] = v.strip()
    return [e for e in out if "ref" in e]


def one_line(text, limit: int = TEXT_MAX) -> str:
    """Text from pdi in one entry row (an entry is a `- field: value` list), without comment markers."""
    s = " ".join(str(text or "").split()).replace("<!--", "<! --").replace("-->", "-- >")
    return s if len(s) <= limit else s[:limit - 1] + "…"


def answers_lines(answers: list) -> str:
    return "".join(f"- question: {one_line(q)}\n- answer: {one_line(a)}\n" for q, a in answers)


def load_answers(path: str) -> list:
    """Answers from a JSON file [{question, answer}] (pdi, contract 0.12.0) as pairs or a Refused-like error."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"--answers {path}: cannot read JSON ({e})") from e
    ok = isinstance(data, list) and all(isinstance(a, dict) and isinstance(a.get("question"), str)
                                        and isinstance(a.get("answer"), str) and a["question"].strip()
                                        and a["answer"].strip() for a in data)
    if not ok:
        raise ValueError(f"--answers {path}: expected a list [{{question, answer}}] with non-empty texts")
    return [(a["question"], a["answer"]) for a in data]


def decisions_file(key: str) -> Path | None:
    f = CHANGES / key / "decisions.md"
    return f if f.is_file() else None


def tool_errors(kind: str | None, tool: str | None, name: str, unsent: bool) -> list[str]:
    """source.tool (contract 0.32.0): only with source agent, in the contract's pattern; required for an agent decision
    still to be sent (one imported from pdi may come without it)."""
    if tool:
        if kind != "agent":
            return [f"{name} only with source agent"]
        return [] if TOOL.match(tool) else [f"{name} '{tool}' — lower case, digits, . _ -, up to 64 characters"]
    return [f"source agent needs {name} (the agent tool, e.g. claude-code)"] if kind == "agent" and unsent else []


def as_record(e: dict, change_header: dict, ids: dict | None = None) -> dict:
    """Argumenty record_decision (kontrakt pdi 0.3.0, decision.schema.json) z wpisu w decisions.md."""
    chg = e["ref"].split("/")[0]
    links = {"chg": chg}
    if change_header.get("source"):
        links["prb"] = change_header["source"]
    out = {"statement": e["statement"], "why": e.get("why", ""), "kind": e.get("kind", ""),
           "source": {"kind": e.get("source", ""), **({"tool": e["tool"]} if e.get("tool") else {})}, "drafted_by": e.get("drafted_by", ""),
           "decided_by": e.get("by", ""), "decided_at": e.get("date", ""), "links": links}
    scope = {k: split_list(e[f]) for k, f in (("paths", "applies_to"), ("components", "components")) if e.get(f)}
    if scope:
        out["applies_to"] = scope
    if e.get("reversibility"):
        out["reversibility"] = e["reversibility"]
    if e.get("verify"):
        out["confirmation"] = {"how": e["verify"], **({"kind": e["verify_kind"]} if e.get("verify_kind") else {})}
    if e.get("authority") == "policy":   # contract 0.48.0: automation level 2 with the rule and the policy version
        out["authority"] = "policy"
        out["automation"] = {"level": 2, "rule": e.get("policy_rule", ""), "policy_version": e.get("policy_version", ""),
                             "veto_until": e.get("veto_until", "")}
    sup = (ids or {}).get(e.get("supersedes"), e.get("supersedes"))
    if sup and KEY.match(sup):   # a local ref not yet numbered by pdi cannot be sent; pdi links it once it has a number
        out["supersedes"] = sup
    return out


def split_list(value: str) -> list[str]:
    """A comma-separated entry value (`- applies_to: a/**, b.py`) as a list."""
    return [x.strip() for x in value.split(",") if x.strip()]


def scope_errors(paths, components) -> list[str]:
    """applies_to (contract 0.22.0): every pattern and component name in the contract's shape."""
    errs = [f"applies_to '{p}' — a path pattern relative to the repo root (no leading / or ./, no . or .. segment, "
            f"no \\ or comma), e.g. services/docs/**" for p in paths if not PATH_PATTERN.match(p)]
    errs += [f"component '{c}' — lowercase name like the project, e.g. document-processing"
             for c in components if not COMPONENT.match(c)]
    return errs


def all_entries(change: str | None = None) -> list[tuple[dict, dict]]:
    files = sorted(CHANGES.glob(f"{change or '*'}/decisions.md")) if CHANGES.is_dir() else []
    return [(e, parse_header(f.read_text(encoding="utf-8")) or {}) for f in files for e in parse_entries(f)]


def numbers() -> dict:
    """Local ref → pdi number, for the entries pdi already numbered."""
    return {e["ref"]: e["id"] for e, _ in all_entries() if e.get("id")}


def meaning_errors(reversibility, verify, verify_kind, supersedes, name=lambda f: f) -> list[str]:
    """reversibility, verify and supersedes of a decision: values from the contract; a broad or one_way decision
    says how to check it was carried out (confirmation, decision-record.md)."""
    errs = []
    if reversibility and reversibility not in REVERSIBILITY:
        errs.append(f"{name('reversibility')} '{reversibility}' not in {', '.join(REVERSIBILITY)}")
    if reversibility in ("broad", "one_way") and not (verify or "").strip():
        errs.append(f"{name('reversibility')} {reversibility} without {name('verify')} — say how to check the decision "
                    "was carried out (a test, a CI check, a review, a metric)")
    if verify_kind and verify_kind not in VERIFY_KINDS:
        errs.append(f"{name('verify_kind')} '{verify_kind}' not in {', '.join(VERIFY_KINDS)}")
    if verify_kind and not (verify or "").strip():
        errs.append(f"{name('verify_kind')} only with {name('verify')}")
    if supersedes and not (LOCAL_REF.match(supersedes) or KEY.match(supersedes)):
        errs.append(f"{name('supersedes')} '{supersedes}' — a decision ref (CHG-12/D1) or a pdi number (DEC-41)")
    return errs


def decision_add(a) -> int:
    f = decisions_file(a.key) if KEY.match(a.key) else None
    if f is None:
        print(f"✗ no {CHANGES / a.key / 'decisions.md'} — first run: decision_record.py change new {a.key}")
        return 1
    errs = [f"--kind '{a.kind}' not in {', '.join(KINDS)}" for _ in [0] if a.kind not in KINDS]
    errs += [f"--source-kind '{a.source_kind}' not in {', '.join(SOURCE_KINDS)}" for _ in [0]
             if a.source_kind not in SOURCE_KINDS]
    errs += tool_errors(a.source_kind, a.tool, "--tool", unsent=True)
    errs += [f"--date '{a.date}' — YYYY-MM-DD" for _ in [0] if a.date and not DATE.match(a.date)]
    errs += [f"--{n} is empty" for n, v in (("statement", a.statement), ("why", a.why), ("by", a.by)) if not v.strip()]
    if a.finding and not FINDING.match(a.finding):
        errs.append(f"--finding '{a.finding}' — ci_for_sdlc finding id, e.g. DES-001:TSK-1")
    elif a.finding and a.finding.split(":")[1] not in items_of(a.key):
        errs.append(f"--finding '{a.finding}' refers to {a.finding.split(':')[1]}, which is neither {a.key} nor one of its cuts (plan.md)")
    if a.effect and not a.finding:
        errs.append("--effect only with --finding")
    errs += scope_errors(a.applies_to or [], a.component or [])
    errs += meaning_errors(a.reversibility, a.verify, a.verify_kind, a.supersedes, lambda f: "--" + f.replace("_", "-"))
    if errs:
        print("✗ " + "; ".join(errs))
        return 1
    n = 1 + max([int(e["ref"].rsplit("D", 1)[1]) for e in parse_entries(f) if re.search(r"/D\d+$", e["ref"])] or [0])
    ref = f"{a.key}/D{n}"
    entry = (f"\n## {a.statement.strip()}\n- ref: {ref}\n- id:\n- sent: no\n- date: {a.date or dt.date.today().isoformat()}\n"
             f"- by: {a.by.strip()}\n- kind: {a.kind}\n- why: {a.why.strip()}\n- source: {a.source_kind}\n"
             + (f"- tool: {a.tool}\n" if a.tool else "") + f"- drafted_by: {a.drafted_by}\n")
    if a.finding:
        entry += f"- finding: {a.finding}\n" + (f"- effect: {a.effect}\n" if a.effect else "")
    if a.applies_to:
        entry += f"- applies_to: {', '.join(dict.fromkeys(a.applies_to))}\n"
    if a.component:
        entry += f"- components: {', '.join(dict.fromkeys(a.component))}\n"
    if a.reversibility:
        entry += f"- reversibility: {a.reversibility}\n"
    if a.verify:
        entry += f"- verify: {one_line(a.verify)}\n" + (f"- verify_kind: {a.verify_kind}\n" if a.verify_kind else "")
    if a.supersedes:
        entry += f"- supersedes: {a.supersedes}\n"
    f.write_text(f.read_text(encoding="utf-8").rstrip("\n") + "\n" + entry, encoding="utf-8")
    print(f"✓ {ref} in {f} (sent: no)")
    return 0


def policy_errors(policy, gate: str, outcome: str) -> list[str]:
    """What is wrong with gate.decided.policy (contract 0.48.0) for this gate and outcome; [] when it fits."""
    if not isinstance(policy, dict) or set(policy) != {"rule", "version", "veto_until"}:
        return ["--policy: JSON object {rule, version, veto_until} (gate.decided.policy, contract 0.48.0)"]
    errs = [f"--policy rule '{policy['rule']}' — a rule id from gate-policy.yaml, e.g. docs-only"
            for _ in [0] if not (isinstance(policy["rule"], str) and POLICY_RULE.match(policy["rule"])
                                 and len(policy["rule"]) <= 60)]
    errs += ["--policy version — SHA-256 of gate-policy.yaml, 64 hex characters"
             for _ in [0] if not (isinstance(policy["version"], str) and SHA256.match(policy["version"]))]
    errs += ["--policy veto_until — YYYY-MM-DDTHH:MM:SSZ (UTC)"
             for _ in [0] if not (isinstance(policy["veto_until"], str) and MOMENT.match(policy["veto_until"]))]
    errs += [f"--policy only with --outcome approved (a rule never stops a gate), not {outcome}"
             for _ in [0] if outcome != "approved"]
    errs += [f"--policy only at {', '.join(POLICY_GATES)}: gate {gate} always stays with a person"
             for _ in [0] if gate not in POLICY_GATES]
    return errs


def load_policy(path: str):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"--policy {path}: {e}") from e


def entry_policy_errors(e: dict) -> list[str]:
    """A gate entry passed by a policy rule: authority: policy with the rule, version and veto window, approved only."""
    present = [k for k in POLICY_FIELDS if e.get(k) is not None]
    if e.get("authority") is None:
        return [f"{', '.join(present)} only with authority: policy"] if present else []
    if e["authority"] != "policy":
        return [f"authority '{e['authority']}' — only policy (a gate passed by a gate policy rule, contract 0.48.0)"]
    gate, _, outcome = e.get("statement", "").removeprefix("Gate ").rpartition(": ")
    policy = {"rule": e.get("policy_rule"), "version": e.get("policy_version"), "veto_until": e.get("veto_until")}
    errs = [m.replace("--policy ", "").replace("--outcome ", "outcome ") for m in policy_errors(policy, gate, outcome)]
    errs += ["authority: policy only on a gate entry (kind: gate, sent: yes)"
             for _ in [0] if e.get("kind") != "gate" or e.get("sent") != "yes"]
    return errs


def decision_gate(a) -> int:
    """A decision made in the pdi inbox: the register already assigned the number, so the entry is sent right away."""
    f = decisions_file(a.key) if KEY.match(a.key) else None
    if f is None:
        print(f"✗ no {CHANGES / a.key / 'decisions.md'} — first run: decision_record.py change new {a.key}")
        return 1
    errs = [f"--outcome '{a.outcome}' not in {', '.join(OUTCOMES)}" for _ in [0] if a.outcome not in OUTCOMES]
    errs += [f"--id '{a.id}' — number from the pdi registry, e.g. DEC-41" for _ in [0] if not KEY.match(a.id)]
    errs += [f"--date '{a.date}' — YYYY-MM-DD" for _ in [0] if a.date and not DATE.match(a.date)]
    errs += [f"--{n} is empty" for n, v in (("gate", a.gate), ("by", a.by)) if not v.strip()]
    errs += [f"--artifact-sha256 '{a.artifact_sha256}' — 64 hex characters (SHA-256)"
             for _ in [0] if a.artifact_sha256 and not SHA256.match(a.artifact_sha256)]
    if errs:
        print("✗ " + "; ".join(errs))
        return 1
    try:
        answers = load_answers(a.answers) if a.answers else []
        policy = load_policy(a.policy) if a.policy else None
    except ValueError as e:
        print(f"✗ {e}")
        return 1
    errs = policy_errors(policy, a.gate.strip(), a.outcome) if policy is not None else []
    if errs:
        print("✗ " + "; ".join(errs))
        return 1
    entries = parse_entries(f)
    same = next((e for e in entries if e.get("id") == a.id), None)
    if same:
        print(f"✓ {same['ref']} already has {a.id} — nothing to add")
        return 0
    n = 1 + max([int(e["ref"].rsplit("D", 1)[1]) for e in entries if re.search(r"/D\d+$", e["ref"])] or [0])
    ref = f"{a.key}/D{n}"
    # The finding and rationale from pdi (PRB-3) in one row, because an entry is a `- field: value` list.
    why = " ".join((a.why or "").split())
    if policy:
        passed = (f"passed by gate policy rule {policy['rule']} (policy {policy['version'][:12]}) "
                  f"with no veto until {policy['veto_until']}")
        why = f"{passed}. {why}" if why else passed
    why = f"{why} (decision in the pdi gate inbox, {a.id})" if why else (
        f"decision in the pdi gate inbox ({a.id}); rationale in the pdi registry")
    entry = (f"\n## Gate {a.gate.strip()}: {a.outcome}\n- ref: {ref}\n- id: {a.id}\n- sent: yes\n"
             f"- date: {a.date or dt.date.today().isoformat()}\n- by: {a.by.strip()}\n- kind: gate\n"
             f"- why: {one_line(why)}\n- source: manual\n- drafted_by: human\n"
             + (f"- artifact_sha256: {a.artifact_sha256}\n" if a.artifact_sha256 else "")
             + (f"- authority: policy\n- policy_rule: {policy['rule']}\n- policy_version: {policy['version']}\n"
                f"- veto_until: {policy['veto_until']}\n" if policy else "") + answers_lines(answers))
    f.write_text(f.read_text(encoding="utf-8").rstrip("\n") + "\n" + entry, encoding="utf-8")
    told = f", answers to questions: {len(answers)}" if answers else ""
    told += f", passed by gate policy rule {policy['rule']}" if policy else ""
    print(f"✓ {ref} in {f} ({a.id}, sent: yes{told})")
    return 0


def import_problems(d, n: int) -> list[str]:
    """Braki jednej decyzji z pdi do importu (pola z contract/decision.schema.json kontraktu pdi 0.12.0)."""
    if not isinstance(d, dict):
        return [f"[{n}]: expected a decision object"]
    errs = [f"[{n}]: id '{d.get('id')}' — number from the pdi registry, e.g. DEC-41" for _ in [0]
            if not (isinstance(d.get("id"), str) and KEY.match(d["id"]))]
    errs += [f"[{n}]: missing field {k}" for k in ("statement", "why", "decided_by")
             if not (isinstance(d.get(k), str) and d[k].strip())]
    errs += [f"[{n}]: decided_at '{d.get('decided_at')}' — YYYY-MM-DD" for _ in [0]
             if not (isinstance(d.get("decided_at"), str) and DATE.match(d["decided_at"]))]
    errs += [f"[{n}]: kind '{d.get('kind')}' not in {', '.join(KINDS)}" for _ in [0] if d.get("kind") not in KINDS]
    errs += [f"[{n}]: drafted_by must be ai or human" for _ in [0] if d.get("drafted_by") not in ("ai", "human")]
    answers = d.get("answers") or []
    if not (isinstance(answers, list) and all(isinstance(x, dict) and isinstance(x.get("question"), str)
                                              and isinstance(x.get("answer"), str) for x in answers)):
        errs.append(f"[{n}]: answers — a list [{{question, answer}}]")
    return errs


def decision_import(a) -> int:
    """Change decisions from the pdi register (Z1, PRB-3): appends those whose number is not yet in decisions.md."""
    f = decisions_file(a.key) if KEY.match(a.key) else None
    if f is None:
        print(f"✗ no {CHANGES / a.key / 'decisions.md'} — first run: decision_record.py change new {a.key}")
        return 1
    try:
        data = json.loads(Path(a.json).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"✗ --json {a.json}: cannot read JSON ({e})")
        return 1
    if not isinstance(data, list):
        print(f"✗ --json {a.json}: expected a list of decisions from pdi")
        return 1
    errs = [e for n, d in enumerate(data) for e in import_problems(d, n)]
    if errs:
        print("✗ " + "; ".join(errs))
        return 1
    entries = parse_entries(f)
    known = {e.get("id") for e in entries if e.get("id")}
    n = max([int(e["ref"].rsplit("D", 1)[1]) for e in entries if re.search(r"/D\d+$", e["ref"])] or [0])
    added, text = [], ""
    for d in data:
        if d["id"] in known:
            continue
        known.add(d["id"])
        n += 1
        ref = f"{a.key}/D{n}"
        source = d.get("source_kind") if d.get("source_kind") in SOURCE_KINDS else "manual"
        text += (f"\n## {one_line(d['statement'], 300)}\n- ref: {ref}\n- id: {d['id']}\n- sent: yes\n"
                 f"- date: {d['decided_at']}\n- by: {one_line(d['decided_by'], 200)}\n- kind: {d['kind']}\n"
                 f"- why: {one_line(d['why'])}\n- source: {source}\n- drafted_by: {d['drafted_by']}\n"
                 f"- origin: pdi\n"
                 + answers_lines([(x["question"], x["answer"]) for x in d.get("answers") or []
                                  if x["question"].strip() and x["answer"].strip()]))
        added.append(f"{ref} ({d['id']})")
    if added:
        f.write_text(f.read_text(encoding="utf-8").rstrip("\n") + "\n" + text, encoding="utf-8")
    skipped = len(data) - len(added)
    print(f"✓ {f}: imported from pdi {len(added)}" + (f" — {', '.join(added)}" if added else "")
          + (f"; skipped (number already present): {skipped}" if skipped else ""))
    return 0


def decision_pending(change: str | None) -> int:
    # pdi records a decision only from a draft a human approved in its console: the arguments go to
    # present_decision_draft; "record_decision" is the former name of the same arguments, kept for compatibility.
    ids = numbers()
    items = [{"ref": e["ref"], "present_decision_draft": (args := as_record(e, h, ids)), "record_decision": args}
             for e, h in all_entries(change) if e.get("sent") != "yes"]
    print(json.dumps(items, ensure_ascii=False, indent=2))
    return 0


def decision_mark(ref: str, dec_id: str) -> int:
    if not KEY.match(dec_id):
        print(f"✗ --id '{dec_id}' — number from the pdi registry, e.g. DEC-41")
        return 1
    f = decisions_file(ref.split("/")[0])
    entry = next((e for e in parse_entries(f) if e["ref"] == ref), None) if f else None
    if entry is None:
        print(f"✗ no decision {ref}")
        return 1
    if entry.get("id"):
        print(f"✗ {ref} already has number {entry['id']} — not overwriting")
        return 1
    text = f.read_text(encoding="utf-8")
    comments = [m.span() for m in re.finditer(r"<!--.*?-->", text, flags=re.S)]
    block = next((m for m in re.finditer(rf"^- ref: {re.escape(ref)}\n- id:[ \t]*\n- sent: no$", text, flags=re.M)
                  if not any(a <= m.start() < b for a, b in comments)), None)
    if not block:
        print(f"✗ {ref}: the entry has no `- id:` and `- sent: no` lines right after `- ref:` — fix it by hand")
        return 1
    f.write_text(text[:block.start()] + f"- ref: {ref}\n- id: {dec_id}\n- sent: yes" + text[block.end():],
                 encoding="utf-8")
    print(f"✓ {ref} → {dec_id} (sent: yes)")
    return 0


def decision_export() -> int:
    ids = numbers()
    out = [{"ref": e["ref"], "id": e.get("id") or None, "sent": e.get("sent") == "yes", **as_record(e, h, ids)}
           for e, h in all_entries()]
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def items_of(key: str) -> set[str]:
    """The change and its cuts (`tasks` in the plan.md header and the TSKs of its table): the elements its findings concern."""
    plan = CHANGES / key / "plan.md"
    text = plan.read_text(encoding="utf-8") if plan.is_file() else ""
    tasks = (parse_header(text) or {}).get("tasks") or []
    return {key, *(tasks if isinstance(tasks, list) else []), *re.findall(r"\|\s*(TSK-[0-9]+)\s*\|", text)}


def check_entries(path: Path) -> list[str]:
    errs, seen = [], set()
    items = items_of(path.parent.name)
    for e in parse_entries(path):
        r = e["ref"]
        if not re.fullmatch(rf"{re.escape(path.parent.name)}/D\d+", r):
            errs.append(f"{r}: ref must look like {path.parent.name}/Dn")
        if r in seen:
            errs.append(f"{r}: duplicate ref")
        seen.add(r)
        if e.get("id") and not KEY.match(e["id"]):
            errs.append(f"{r}: id '{e['id']}' — number from the pdi registry, e.g. DEC-41")
        if e.get("sent") not in ("yes", "no"):
            errs.append(f"{r}: sent must be yes or no")
        if e.get("sent") == "yes" and not e.get("id"):
            errs.append(f"{r}: sent: yes without an id number")
        if e.get("kind") not in KINDS:
            errs.append(f"{r}: kind '{e.get('kind')}' not in {', '.join(KINDS)}")
        if e.get("source") not in SOURCE_KINDS:
            errs.append(f"{r}: source '{e.get('source')}' not in {', '.join(SOURCE_KINDS)}")
        errs += [f"{r}: {m}" for m in tool_errors(e.get("source"), e.get("tool"), "tool", unsent=e.get("sent") != "yes")]
        if e.get("drafted_by") not in ("ai", "human"):
            errs.append(f"{r}: drafted_by must be ai or human")
        if not DATE.match(e.get("date", "")):
            errs.append(f"{r}: date YYYY-MM-DD")
        errs += [f"{r}: missing field {k}" for k in ("by", "why") if not e.get(k)]
        errs += [f"{r}: {m}" for m in scope_errors(split_list(e.get("applies_to") or ""),
                                                   split_list(e.get("components") or ""))]
        errs += [f"{r}: {m}" for m in meaning_errors(e.get("reversibility"), e.get("verify"), e.get("verify_kind"),
                                                     e.get("supersedes"))]
        if e.get("artifact_sha256") is not None and not SHA256.match(e["artifact_sha256"]):
            errs.append(f"{r}: artifact_sha256 — 64 hex characters (SHA-256)")
        finding = e.get("finding")
        if finding is not None and not FINDING.match(finding):
            errs.append(f"{r}: finding '{finding}' — ci_for_sdlc finding id, e.g. DES-001:TSK-1")
        elif finding and finding.split(":")[1] not in items:
            errs.append(f"{r}: finding {finding} refers to an item outside {path.parent.name} and its cuts")
        if e.get("effect") is not None and (not finding or e["effect"] not in EFFECTS):
            errs.append(f"{r}: effect {'/'.join(EFFECTS)} and only with the finding field")
        if e.get("origin") is not None and e["origin"] not in ORIGINS:
            errs.append(f"{r}: origin '{e['origin']}' — only {', '.join(ORIGINS)} (decision import)")
        if e.get("origin") == "pdi" and not e.get("id"):
            errs.append(f"{r}: origin: pdi without an id number")
        errs += [f"{r}: {m}" for m in entry_policy_errors(e)]
        for q, ans in e.get("answers") or []:
            if not q or not ans:
                errs.append(f"{r}: `- question:` and `- answer:` lines go in pairs, both non-empty")
    return errs


def load_yaml(text: str):
    try:
        import yaml
    except ImportError:   # bundled PyYAML copy (.tf/factory/_vendor), as in the loop scripts (skill tf)
        vendor = next((p / ".tf" / "factory" / "_vendor" for p in Path(__file__).resolve().parents
                       if (p / ".tf" / "factory" / "_vendor").is_dir()), None)
        if vendor is None:
            raise
        sys.path.insert(0, str(vendor))
        import yaml
    try:
        return plain(yaml.safe_load(text)), None
    except yaml.YAMLError as e:
        return None, " ".join(str(e).split())[:200]


def plain(v):
    """YAML dates (`remove_by: 2026-12-31`) as text — the contract schema describes them as a string."""
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [plain(x) for x in v]
    return v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v


def validate(v, s: dict, at: str) -> list[str]:
    """Subset of JSON Schema used in the pdi contract: type, required, additionalProperties, properties, items, pattern,
    minLength, minItems, minimum, enum, const, allOf with if/then (condition: fields required in a given state)."""
    types = {"object": dict, "array": list, "string": str, "integer": int}
    t = s.get("type")
    if t and (not isinstance(v, types[t]) or (t == "integer" and isinstance(v, bool))):
        return [f"{at or 'file'}: expected {t}, got {type(v).__name__} ({v!r})"]
    if "const" in s and v != s["const"]:
        return [f"{at or 'file'}: expected {s['const']!r}"]
    errs = []
    if isinstance(v, dict) and t in (None, "object"):
        errs += [f"{at or 'file'}: missing field {k}" for k in s.get("required", []) if k not in v]
        props = s.get("properties", {})
        if s.get("additionalProperties") is False:
            errs += [f"{at or 'file'}: unknown field {k} (allowed: {', '.join(props)})" for k in v if k not in props]
        for k, sub in props.items():
            if k in v:
                errs += validate(v[k], sub, f"{at}.{k}" if at else k)
    elif t == "array":
        if len(v) < s.get("minItems", 0):
            errs.append(f"{at}: at least {s['minItems']} items")
        for i, x in enumerate(v):
            errs += validate(x, s.get("items", {}), f"{at}[{i}]")
    elif t == "string":
        if len(v) < s.get("minLength", 0):
            errs.append(f"{at}: empty text")
        if "pattern" in s and not re.search(s["pattern"], v):
            errs.append(f"{at}: '{v}' does not match {s['pattern']}")
    elif t == "integer" and "minimum" in s and v < s["minimum"]:
        errs.append(f"{at}: {v} < {s['minimum']}")
    if "enum" in s and not isinstance(v, (dict, list)) and v not in s["enum"]:   # also without type (contract conditions)
        errs.append(f"{at}: '{v}' not in {', '.join(map(str, s['enum']))}")
    for sub in s.get("allOf", []):
        if "if" in sub:
            if not validate(v, sub["if"], at):
                errs += validate(v, sub.get("then", {}), at)
        else:
            errs += validate(v, sub, at)
    return errs


PLAN_COLUMNS = ("release", "flag", "kind", "value", "requirements", "unblocks", "verification")   # pdi contract
# Column headers (the template, like ci_for_sdlc connectors/repo.ts) → the keys above.
COLUMN_ALIASES = {"flags": "flag", "requirement": "requirements"}
FOUNDATION = re.compile(r"^(fundament|foundation|f|f-\d+)$", re.I)   # jak REL-008 w ci_for_sdlc (connectors/repo.ts)
FOUNDATION_VALUE = re.compile(r"^\((fundament|foundation)\)", re.I)
REQUIREMENT_ID = re.compile(r"\b[A-Z][A-Z0-9]*-\d+\b")
# Architect sections in plan.md (N20 and Z7b-1a; pdi contract 0.12.0 — a human reads plan.md, a machine reads release.yaml).
OPTIONS_HEADING = re.compile(r"^##+\s+Options considered\b", re.M | re.I)
OPTION_ENTRY = re.compile(r"^###+\s+Option\b", re.M)
TARGETS_HEADING = re.compile(r"^##+\s+Change targets\b", re.M | re.I)


def plan_columns(text: str) -> dict:
    """Rows of the plan.md cut table: TSK → {column: value} for the PLAN_COLUMNS columns present in the header."""
    out, cols = {}, None
    for line in re.sub(r"<!--.*?-->", "", text, flags=re.S).splitlines():
        if not line.strip().startswith("|"):
            cols = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        low = [COLUMN_ALIASES.get(c.lower(), c.lower()) for c in cells]
        if "release" in low or "flag" in low or "unblocks" in low:
            cols = {k: low.index(k) for k in PLAN_COLUMNS if k in low}
            continue
        if cols and cells and KEY.match(cells[0]):
            out[cells[0]] = {k: (cells[i] if i < len(cells) and cells[i] not in EMPTY_CELL else None)
                             for k, i in cols.items()}
    return out


def check_plan(d: Path) -> list[str]:
    """Cut-plan self-check (core-delivery-lifecycle cut-plan.md), the same as REL-008 in ci_for_sdlc: a foundation
    with „Unblocks” pointing to the cuts of this change; a cut with a requirement ID or verification (when the plan has „Requirements”).

    From contract 0.12.0 (Z7b-1a, DZ6, DZ7, N20) a plan with a status other than `draft` must also have a section
    `## Options considered` with at least two options (`### Option ...`) and a `## Change targets` section (`targets`).
    A `draft` plan is an architect's sketch — not yet approved at B3, so we do not require these sections.
    """
    plan = d / "plan.md"
    if not plan.is_file():
        return []
    text = plan.read_text(encoding="utf-8")
    h = parse_header(text) or {}
    rows = plan_columns(text)
    known = set(rows) | set(h["tasks"] if isinstance(h.get("tasks"), list) else [h["tasks"]] if h.get("tasks") else [])
    errs = []
    for t, row in rows.items():
        if FOUNDATION.match(row.get("kind") or "") or FOUNDATION_VALUE.match(row.get("value") or ""):
            unblocks = REQUIREMENT_ID.findall(row.get("unblocks") or "")
            if not unblocks:
                errs.append(f"plan.md: {t} — foundation without „Unblocks” (the cuts of this change it unblocks); "
                            "without it this is layered work: remove it or merge it into the first cut that needs it")
            for u in unblocks:
                if u not in known:
                    errs.append(f"plan.md: {t} — „Unblocks” lists {u}, but {u} is not a cut of this change")
        elif "requirements" in row and not REQUIREMENT_ID.findall(row["requirements"] or "") and not row.get("verification"):
            errs.append(f"plan.md: {t} — cut without a requirement ID in „Requirements” and without verification")
    status = (h.get("status") or "").strip().lower() if isinstance(h.get("status"), str) else ""
    if status and status != "draft":
        if not OPTIONS_HEADING.search(text):
            errs.append("plan.md: no „## Options considered” section (N20): the architect lists at least two options "
                        "considered, with pros, cons and cost, plus the choice and the reason")
        else:
            options = OPTION_ENTRY.findall(text)
            if len(options) < 2:
                errs.append(f"plan.md: „## Options considered” has {len(options)} options — N20 needs at least two "
                            "(headings `### Option A`, `### Option B`); a plan with one option gets a finding before B3")
        if not TARGETS_HEADING.search(text):
            errs.append("plan.md: no „## Change targets (targets)” section (Z7b-1a, DZ7): the architect records "
                        "coverage and mutation targets for the changed code (N4), and eval thresholds for an AI product")
    return errs


# Trace of decisions in plan.md: decision → cuts → requirement → how (spec/plan/tasks consistency; warnings for now).
DECISIONS_HEADING = re.compile(r"^##\s+Decisions\s*$", re.M | re.I)
DECISION_NAME = re.compile(r"\b[A-Z][A-Z0-9]+-[0-9]+(?:/D[0-9]+)?\b")
REQUIREMENT_REF = re.compile(r"\b([A-Z][A-Z0-9]*-\d+)(?:/[A-Z]+-\d+)?\b")
NOT_APPLICABLE = re.compile(r"^\s*(?:n/?a|nie dotyczy)\b\s*[—–:-]?\s*(.*)$", re.I)
TRACE_COLUMNS = {"decision": "decision", "decisions": "decision", "cuts": "cuts", "cut": "cuts", "slices": "cuts",
                 "slice": "cuts", "requirement": "requirement", "requirements": "requirement", "how": "how"}
TRACED_STATUSES = ("proposed", "accepted")   # draft: a sketch before B3; superseded/rejected: no longer in force


def _decisions_section(text: str) -> str | None:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    m = DECISIONS_HEADING.search(text)
    if not m:
        return None
    rest = text[m.end():]
    end = re.search(r"^##?\s", rest, re.M)
    return rest[:end.start()] if end else rest


def _trace_rows(section: str) -> tuple[list[dict], list[str]]:
    """Rows of the „## Decisions” table as {decision, cuts, requirement, how}, and the section's n/a lines outside it."""
    rows, cols, na = [], None, []
    for line in section.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            m = NOT_APPLICABLE.match(s.lstrip("-* "))
            if s and m:
                na.append(m.group(1).strip())
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        low = [TRACE_COLUMNS.get(c.lower()) for c in cells]
        if cols is None:
            cols = {k: low.index(k) for k in ("decision", "cuts", "requirement", "how") if k in low} \
                if "decision" in low else {"decision": 0, "cuts": 1, "requirement": 2, "how": 3}
            if "decision" in low:
                continue
        rows.append({k: (cells[i] if i < len(cells) and cells[i] not in EMPTY_CELL else "") for k, i in cols.items()})
    return rows, na


def _na_reason(cell: str) -> str | None:
    """The reason of an „n/a — reason” cell; "" for n/a without a reason; None when the cell is not n/a."""
    m = NOT_APPLICABLE.match(cell)
    return m.group(1).strip() if m else None


def check_trace(d: Path) -> list[str]:
    """Warnings (not errors yet) about the „## Decisions” section of plan.md in a plan beyond draft: every product,
    technical and intent decision of the change has a row (decision → cuts → requirement → how) or the section says
    „n/a — reason”; a row names decisions, cuts and requirements that exist and says how; no row cites a decision
    another one superseded. A plan from before this section gets a single warning."""
    plan = d / "plan.md"
    if not plan.is_file():
        return []
    text = plan.read_text(encoding="utf-8")
    h = parse_header(text) or {}
    status = h.get("status").strip().lower() if isinstance(h.get("status"), str) else ""
    if status not in TRACED_STATUSES:
        return []
    everything = all_entries()
    own = [e for e, _ in everything if e["ref"].split("/")[0] == d.name]
    names_of = [{e["ref"], *([e["id"]] if e.get("id") else [])} for e, _ in everything]
    known = set().union(*names_of) if names_of else set()
    superseded: dict[str, str] = {}
    for e, _ in everything:
        if e.get("supersedes"):
            target = next((n for n in names_of if e["supersedes"] in n), {e["supersedes"]})
            for n in target:
                superseded[n] = e.get("id") or e["ref"]
    traced = [e for e in own if e.get("kind") in TRACED_KINDS
              and not ({e["ref"], e.get("id")} & set(superseded))]
    section = _decisions_section(text)
    if section is None:
        return [f"plan.md: no „## Decisions” section — {len(traced)} product/technical/intent decision(s) of "
                f"{d.name} ({', '.join(e['ref'] for e in traced)}) are not traced to cuts and requirements; add the "
                "section (decision | cuts | requirement | how) or „n/a — reason” (a plan from before it: warning only)"] \
            if traced else []
    rows, na = _trace_rows(section)
    out = []
    if not rows:
        if not na:
            out.append("plan.md: „## Decisions” has no rows and no „n/a — reason”")
        elif not any(na):
            out.append("plan.md: „## Decisions” says n/a without a reason")
        elif traced:
            out.append(f"plan.md: „## Decisions” says n/a, but {d.name} has decisions to trace: "
                       f"{', '.join(e['ref'] for e in traced)}")
        return out
    tasks = h.get("tasks") if isinstance(h.get("tasks"), list) else [h["tasks"]] if h.get("tasks") else []
    cuts = set(plan_columns(text)) | set(tasks)   # not items_of(): it would count a TSK named in this very table
    req_sources = [d / n for n in ("requirements.md", "intent.md", "design.md") if (d / n).is_file()]
    requirements = {m for p in req_sources for m in REQUIREMENT_REF.findall(p.read_text(encoding="utf-8"))}
    check_requirements = (d / "requirements.md").is_file()
    cited: set[str] = set()
    for row in rows:
        names = DECISION_NAME.findall(row.get("decision", ""))
        label = row.get("decision") or "(no decision)"
        if not names:
            out.append(f"plan.md: „## Decisions” row {label!r} — no decision ref (CHG-n/Dn or DEC-n)")
        for n in names:
            cited.add(n)
            if n not in known:
                out.append(f"plan.md: „## Decisions” names {n}, which is not in any decisions.md")
            elif n in superseded:
                out.append(f"plan.md: „## Decisions” cites {n}, superseded by {superseded[n]} — trace the decision "
                           "in force instead")
        for field, what in (("cuts", "cut"), ("requirement", "requirement")):
            cell = row.get(field, "")
            reason = _na_reason(cell)
            if reason == "":
                out.append(f"plan.md: „## Decisions” {label} — {what} „n/a” without a reason")
            elif reason is None and not cell:
                out.append(f"plan.md: „## Decisions” {label} — no {what} (name it or write „n/a — reason”)")
            elif reason is None and field == "cuts":
                ids = re.findall(r"\b[A-Z][A-Z0-9]+-[0-9]+\b", cell)
                out += [f"plan.md: „## Decisions” {label} — {t} is not a cut of {d.name}" for t in ids if t not in cuts]
                if not ids:
                    out.append(f"plan.md: „## Decisions” {label} — no cut key in {cell!r}")
            elif reason is None:
                ids = REQUIREMENT_REF.findall(cell)
                if not ids:
                    out.append(f"plan.md: „## Decisions” {label} — no requirement ID in {cell!r} (e.g. US-3, FR-007)")
                out += [f"plan.md: „## Decisions” {label} — requirement {r} is not in requirements.md"
                        for r in ids if check_requirements and r not in requirements]
        if not row.get("how", "").strip():
            out.append(f"plan.md: „## Decisions” {label} — empty „How” (how the cuts carry the decision out)")
    missing = [e["ref"] for e in traced if not ({e["ref"], e.get("id")} & cited)]
    if missing and not any(na):
        out.append(f"plan.md: „## Decisions” does not trace {', '.join(missing)} — add a row or „n/a — reason”")
    return out


def check_release(d: Path) -> list[str]:
    try:
        data, err = load_yaml((d / "release.yaml").read_text(encoding="utf-8"))
    except ImportError:
        return ["PyYAML missing (pip install pyyaml) — cannot check the release plan"]
    if err:
        return [f"invalid YAML: {err}"]
    if not isinstance(data, dict):
        return ["invalid YAML: expected a map with fields change, releases (release-plan contract)"]
    errs = validate(data, json.loads(RELEASE_SCHEMA.read_text(encoding="utf-8")), "")
    if errs:
        return [f"contract schema: {e}" for e in errs]
    if data["change"] != d.name:
        errs.append(f"change: '{data['change']}' differs from folder {d.name}")
    line_of: dict[str, str] = {}
    ids = [r["id"] for r in data["releases"]]
    errs += [f"release line {i} repeated" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for r in data["releases"]:
        for t in r["tasks"]:
            if t in line_of:
                errs.append(f"{t} in two release lines: {line_of[t]} and {r['id']} — a cut belongs to one line")
            line_of.setdefault(t, r["id"])
    if "mvp" in data and data["mvp"]["release"] not in ids:
        errs.append(f"mvp.release {data['mvp']['release']} is not a line in releases ({', '.join(ids)})")
    flag_of: dict[str, str] = {}
    for fl in data.get("flags", []):
        k = fl["key"]
        if not fl.get("rollout"):
            errs.append(f"flag {k}: no rollout stages (rollout), e.g. internal → 10% → 100%")
        if not fl.get("remove_by"):
            errs.append(f"flag {k}: no removal date (remove_by)")
        for t in fl.get("tasks", []):
            if t not in line_of:
                errs.append(f"flag {k}: {t} is not in any release line")
            if t in flag_of and flag_of[t] != k:
                errs.append(f"{t} behind two flags: {flag_of[t]} and {k}")
            flag_of.setdefault(t, k)
    plan = d / "plan.md"
    if plan.is_file():
        text = plan.read_text(encoding="utf-8")
        h = parse_header(text) or {}
        tasks = set(h["tasks"] if isinstance(h.get("tasks"), list) else [h["tasks"]] if h.get("tasks") else [])
        only_rel, only_plan = sorted(set(line_of) - tasks), sorted(tasks - set(line_of))
        if only_rel or only_plan:
            errs.append("TSK in release lines ≠ tasks in plan.md: " + "; ".join(
                x for x in (f"only in release.yaml: {', '.join(only_rel)}" if only_rel else "",
                            f"only in plan.md: {', '.join(only_plan)}" if only_plan else "") if x))
        for t, row in plan_columns(text).items():
            if "release" in row and row["release"] != line_of.get(t):
                errs.append(f"plan.md: {t} — column „Release” is {row['release'] or 'empty'}, in release.yaml "
                            f"{line_of.get(t) or 'no line'}")
            if "flag" in row and row["flag"] != flag_of.get(t):
                errs.append(f"plan.md: {t} — column „Flag” is {row['flag'] or 'empty'}, in release.yaml "
                            f"{flag_of.get(t) or 'no flag'}")
    return errs


def is_task_folder(folder: Path) -> bool:
    """A factory task folder (`task.json`, without `intent.md`): its files are not change artifacts and have no
    pdi contract header. A change in which someone also created `task.json` has `intent.md` and is checked."""
    return (folder / "task.json").is_file() and not (folder / "intent.md").is_file()


def check(change: str | None = None) -> int:
    """Headers, decision entries, the plan and the release plan. `change` narrows to one change: a pdi phase checks its own,
    and artifacts of older changes (written for an earlier contract) do not block it."""
    pattern = "*"
    if change is not None:
        if not KEY.match(change):
            print(f"✗ --change '{change}' — change key, e.g. CHG-12")
            return 2
        if not (CHANGES / change).is_dir():
            print(f"✗ no {CHANGES / change} — change {change} has no log")
            return 1
        pattern = change
    files = sorted(CHANGES.glob(f"{pattern}/*.md")) if CHANGES.is_dir() else []
    files = [f for f in files if not is_task_folder(f.parent)]
    releases = sorted(CHANGES.glob(f"{pattern}/release.yaml")) if CHANGES.is_dir() else []
    if not files and not releases:
        print(f"No change artifacts in {CHANGES} — nothing to check.")
        return 0
    bad = warned = 0
    for f in files:
        extra = check_entries(f) if f.name == "decisions.md" else check_plan(f.parent) if f.name == "plan.md" else []
        for e in check_file(f) + extra:
            print(f"✗ {f}: {e}")
            bad += 1
        for w in check_trace(f.parent) if f.name == "plan.md" else []:
            print(f"⚠ {f}: {w}")
            warned += 1
    for f in releases:   # a change without release.yaml (predating the release plan) is not an error
        for e in check_release(f.parent):
            print(f"✗ {f}: {e}")
            bad += 1
    print(f"{'✓' if not bad else '✗'} {len(files) + len(releases)} files in {CHANGES}, errors: {bad}"
          + (f", warnings: {warned} (they do not fail the check yet)" if warned else ""))
    return 1 if bad else 0


# --- DV3: the context of a change at the start of a task, locally (without the pdi server) ---
INTENT_SECTIONS = {"Problem": "problem", "Chosen option": "chosen_option", "Success metrics": "success_metrics",
                   "Out of scope": "out_of_scope", "Constraints": "constraints", "When it is a failure": "failure",
                   "Related": "related"}
LIST_SECTIONS = ("success_metrics", "out_of_scope", "constraints", "failure", "related")
QUESTION_MARKS = re.compile(r"\s*\[([^\[\]]*)\]\s*$")


def _segment(pattern: str) -> re.Pattern:
    return re.compile("".join("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c) for c in pattern) + r"\Z")


def path_matches(pattern: str, path: str) -> bool:
    """An applies_to.paths pattern covers the file (or directory) — contract 0.22.0, decision-record.md §4a."""
    pat, parts = pattern.split("/"), path.replace("\\", "/").removeprefix("./").split("/")

    def go(i: int, j: int) -> bool:
        if i == len(pat):
            return True   # the rest of the path lies under the matched directory
        if pat[i] == "**":
            return any(go(i + 1, k) for k in range(j, len(parts) + 1))
        return j < len(parts) and bool(_segment(pat[i]).match(parts[j])) and go(i + 1, j + 1)

    return go(0, 0)


def _sections(path: Path) -> dict[str, list[str]]:
    """`## Heading` → its lines, without comments and template placeholders (`<…>`, an empty table row)."""
    out: dict[str, list[str]] = {}
    cur = None
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S) if path.is_file() else ""
    for line in text.splitlines():
        if line.startswith("## "):
            cur = out.setdefault(line[3:].strip(), [])
        elif cur is not None and line.strip():
            bare = line.strip().removeprefix("- ").strip()
            if not re.fullmatch(r"<.*>", bare) and not re.fullmatch(r"\|[\s|A-Z-]*\|", line.strip()):
                cur.append(line.strip())
    return out


def _intent(path: Path) -> dict:
    out = {}
    for heading, lines in _sections(path).items():
        key = INTENT_SECTIONS.get(heading)
        if key and lines:
            out[key] = [x.removeprefix("- ").strip() for x in lines] if key in LIST_SECTIONS else " ".join(lines)
    return out


def _question(line: str) -> dict:
    m = QUESTION_MARKS.search(line)
    out: dict = {"question": line[:m.start()].strip() if m else line.strip()}
    for part in (x.strip() for x in (m.group(1).split(";") if m else [])):
        key, _, value = part.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not value and key in ("local", "broad", "one_way"):
            out["reversibility"] = key
        elif key in ("default", "blocks") and value:
            out[key] = value
    return out


def change_context(key: str, paths: list[str]) -> int:
    """What a task on the change starts from: intent, decisions, open gate questions, decisions for the files."""
    d = CHANGES / key
    if not KEY.match(key) or not (d / "decisions.md").is_file():
        print(f"✗ no {d / 'decisions.md'} — first run: decision_record.py change new {key}")
        return 1
    header = parse_header((d / "intent.md").read_text(encoding="utf-8")) if (d / "intent.md").is_file() else None
    entries = parse_entries(d / "decisions.md")
    answered = {" ".join(str(q).lower().split()) for e in entries for q, a in e.get("answers") or [] if q and a}
    decisions = []
    for e in entries:
        item = {k: e[k] for k in ("ref", "id", "statement", "why", "kind", "date", "by") if e.get(k)}
        scope = {k: split_list(e[f]) for k, f in (("paths", "applies_to"), ("components", "components")) if e.get(f)}
        if scope:
            item["applies_to"] = scope
        decisions.append(item)
    questions = []
    for art in sorted(d.glob("*.md")):
        for line in _sections(art).get("Gate questions", []):
            if line.startswith("- "):
                q = _question(line[2:])
                if " ".join(q["question"].lower().split()) not in answered:
                    questions.append({**q, "artifact": art.stem})
    code = []
    for item in decisions:
        hit = [p for p in paths if any(path_matches(pt, p) for pt in item.get("applies_to", {}).get("paths", []))]
        if hit:
            code.append({"ref": item["ref"], "statement": item["statement"], "matched": hit})
    print(json.dumps({"change": key, "origin": "local", "source": (header or {}).get("source") or None,
                      "intent": _intent(d / "intent.md"), "decisions": decisions, "open_questions": questions,
                      "code_decisions": code,
                      "note": "local view of this repo only; with the pdi server call change_context (decisions of the "
                              "whole suite, rejected options, PRs and gaps)"}, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ch = sub.add_parser("change").add_subparsers(dest="action", required=True)
    new = ch.add_parser("new")
    new.add_argument("key")
    new.add_argument("--source")
    new.add_argument("--author", default="claude")
    new.add_argument("--source-reported-at")
    sub.add_parser("check").add_argument("--change", help="only this change (e.g. CHG-12); without it — all changes")
    ctx = sub.add_parser("context", help="what a task on the change starts from (DV3; without the pdi server)")
    ctx.add_argument("key")
    ctx.add_argument("--paths", nargs="*", default=[], help="files the task will touch: local decisions for them")
    dec = sub.add_parser("decision").add_subparsers(dest="action", required=True)
    add = dec.add_parser("add")
    add.add_argument("key")
    add.add_argument("--statement", required=True)
    add.add_argument("--why", required=True)
    add.add_argument("--kind", required=True)
    add.add_argument("--by", required=True)
    add.add_argument("--date")
    add.add_argument("--source-kind", default="claude-cli")
    add.add_argument("--tool", help="with --source-kind agent: the agent tool the decision was made in (contract 0.32.0)")
    add.add_argument("--drafted-by", default="ai", choices=("ai", "human"))
    add.add_argument("--finding", help="id of the ci_for_sdlc finding this answers (e.g. DES-001:TSK-1)")
    add.add_argument("--effect", choices=EFFECTS, help="effect of the answer; default resolve")
    add.add_argument("--applies-to", action="append", metavar="PATTERN",
                     help="path pattern the decision applies to, relative to the repo root (e.g. services/docs/**); "
                          "repeatable (contract 0.22.0)")
    add.add_argument("--component", action="append", metavar="NAME",
                     help="component the decision applies to (e.g. document-processing); repeatable")
    add.add_argument("--reversibility", help="local | broad | one_way (contract 0.19.0); broad and one_way need --verify")
    add.add_argument("--verify", help="how to check the decision was carried out (contract confirmation.how)")
    add.add_argument("--verify-kind", help="test | ci_check | review | metric | manual (confirmation.kind)")
    add.add_argument("--supersedes", help="the decision this one replaces: CHG-12/D1 or DEC-41")
    dec.add_parser("pending").add_argument("--change")
    mark = dec.add_parser("mark")
    mark.add_argument("ref")
    mark.add_argument("--id", required=True)
    dec.add_parser("export")
    gate = dec.add_parser("gate")
    gate.add_argument("key")
    gate.add_argument("--gate", required=True)
    gate.add_argument("--outcome", required=True)
    gate.add_argument("--id", required=True)
    gate.add_argument("--by", default="pdi")
    gate.add_argument("--date")
    gate.add_argument("--why", help="decision statement and rationale from the pdi registry (goes into the entry)")
    gate.add_argument("--answers", help="JSON file [{question, answer}] — answers to the gate questions (pdi 0.12.0)")
    gate.add_argument("--artifact-sha256", help="SHA-256 of the artifact version approved at the gate (contract 0.21.0)")
    gate.add_argument("--policy", help="JSON file {rule, version, veto_until} — the gate passed by a gate policy rule "
                                       "(gate.decided.policy, contract 0.48.0)")
    imp = dec.add_parser("import")
    imp.add_argument("key")
    imp.add_argument("--json", required=True, help="JSON file with the change decisions from the pdi registry (links.chg)")
    args = ap.parse_args(argv)
    if args.cmd == "check":
        return check(args.change)
    if args.cmd == "context":
        return change_context(args.key, args.paths)
    if args.cmd == "decision":
        return {"add": lambda: decision_add(args), "pending": lambda: decision_pending(args.change),
                "mark": lambda: decision_mark(args.ref, args.id), "export": decision_export,
                "gate": lambda: decision_gate(args), "import": lambda: decision_import(args)}[args.action]()
    return new_change(args.key, args.source, args.author, args.source_reported_at)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

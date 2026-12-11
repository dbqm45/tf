#!/usr/bin/env python3
"""
Inventory of the generated agents against the four reasons to keep a separate subagent (plan
docs/plans/2026-12-09-wiszenie-wiedza-repo-persony.md, part 3): delegated work in its own context, isolation of a
large or independent result, a different model tier, different tools or permissions. An agent that differs from the
others only by its prompt text (the role's identity and skill list) is a candidate for a role skill used by a shared
executor.

  python3 tools/agent_inventory.py [--agents DIR] [--json] [--md FILE]

DIR: the generated agents of an assembled workspace (default .work/all/.claude/agents/_generated; build it with
`python3 tools/workspace.py assemble --packs all`). Reads only the frontmatter (name, tools, model) and the GENERATED
source comment; changes nothing. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the cp1250 code page lacks "→", "×" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / ".work" / "all" / ".claude" / "agents" / "_generated"
SESSION_MODEL = "sonnet"                      # the default session model of the balanced profile
WRITE_TOOLS = {"Edit", "Write"}
FULL_EXECUTOR = {"Read", "Grep", "Glob", "Edit", "Write", "Bash", "Skill"}   # + Agent: the usual role executor
ISOLATION = ("reviewer", "critic", "blind", "scout", "mcp-runner", "researcher", "explore", "consult", "architect",
             "specialist")
SOURCE = re.compile(r"Source: (\S+?\.yaml)(?: \+ (\S+?\.yaml))?")


def frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    out = {}
    for line in text.split("\n---", 1)[0].splitlines()[1:]:
        key, _, value = line.partition(":")
        if key.strip() and value:
            out[key.strip()] = value.strip().strip('"')
    return out


def tool_set(raw: str) -> tuple[set[str], list[str]]:
    """({tool names}, [agents named in Agent(...)])."""
    delegates = []
    m = re.search(r"Agent\(([^)]*)\)", raw or "")
    if m:
        delegates = [x.strip() for x in m.group(1).split(",") if x.strip()]
    plain = re.sub(r"Agent\([^)]*\)", "Agent", raw or "")
    return {x.strip() for x in plain.split(",") if x.strip()}, delegates


def load(agents_dir: Path) -> list[dict]:
    rows = []
    for f in sorted(agents_dir.rglob("*.md")):
        text = f.read_text(encoding="utf-8", errors="replace")
        fm = frontmatter(text)
        if not fm.get("name"):
            continue
        tools, delegates = tool_set(fm.get("tools", ""))
        src = SOURCE.search(text)
        persona_src = role_src = None
        if src:
            first, second = src.group(1), src.group(2)
            if "/roles/" in first:
                role_src = first
            elif "/personas/" in first:
                persona_src = first
            if second and "/roles/" in second:
                role_src = second
        rows.append({"name": fm["name"], "group": f.parent.name, "model": fm.get("model", SESSION_MODEL),
                     "tools": sorted(tools), "delegates": delegates, "lines": text.count("\n"),
                     "role": Path(role_src).stem if role_src else None,
                     "persona": Path(persona_src).stem if persona_src else None})
    return rows


def classify(row: dict) -> tuple[str, list[str]]:
    """(kind, reasons). Kinds: persona, keep, role-own, role-prompt-only."""
    tools, reasons = set(row["tools"]), []
    if not tools & WRITE_TOOLS:
        reasons.append("read-only")
    elif tools - {"Agent"} != FULL_EXECUTOR and row["role"]:
        reasons.append("own tools: " + ", ".join(sorted((tools - {"Agent"}) ^ FULL_EXECUTOR)))
    if row["model"] != SESSION_MODEL:
        reasons.append(f"model {row['model']}")
    if not row["role"] and any(k in row["name"].lower() for k in ISOLATION):   # a role executor writes: not an isolation
        reasons.append("isolation")
    if row["group"] == row["name"] and not row["role"]:   # <persona>/<persona>.md: the persona's session agent
        return "persona", reasons
    if row["role"]:
        return ("role-own" if reasons else "role-prompt-only"), reasons
    return "keep", reasons or ["delegation"]


def report(rows: list[dict]) -> dict:
    for r in rows:
        r["kind"], r["reasons"] = classify(r)
    by_role = defaultdict(list)
    for r in rows:
        if r["role"]:
            by_role[r["role"]].append(r)
    # after the change: one agent per distinct (role tools, model) among the roles that have their own reason,
    # and shared executors per model tier for the prompt-only roles
    own = {(r["role"], tuple(r["tools"]), r["model"]) for r in rows if r["kind"] == "role-own"}
    tiers = {r["model"] for r in rows if r["kind"] == "role-prompt-only"}
    counts = defaultdict(int)
    for r in rows:
        counts[r["kind"]] += 1
    after = counts["keep"] + len(own) + len(tiers)   # personas become presets (style + preferred skills), not agents
    return {"total": len(rows), "counts": dict(counts), "after": after, "role_agents_after": len(own),
            "executors_after": sorted(tiers),
            "roles": {k: sorted(x["name"] for x in v) for k, v in sorted(by_role.items())},
            "duplicated_lines": sum(r["lines"] for r in rows if r["role"]) - sum(
                max(x["lines"] for x in v) for v in by_role.values()),
            "agents": rows}


def markdown(rep: dict) -> str:
    c = rep["counts"]
    out = [f"Agents: {rep['total']} — personas {c.get('persona', 0)}, shared and consultants {c.get('keep', 0)}, "
           f"role executors {c.get('role-own', 0) + c.get('role-prompt-only', 0)} "
           f"(own reason {c.get('role-own', 0)}, prompt only {c.get('role-prompt-only', 0)}).",
           f"After merging: about {rep['after']} agents — personas become presets, not agents (role agents with their own reason: {rep['role_agents_after']}, "
           f"shared executors per tier: {', '.join(rep['executors_after']) or 'none'}); "
           f"about {rep['duplicated_lines']} prompt lines repeated across personas go away.", "",
           "| Agent | Group | Model | Kind | Reasons |", "|---|---|---|---|---|"]
    order = {"persona": 0, "keep": 1, "role-own": 2, "role-prompt-only": 3}
    for r in sorted(rep["agents"], key=lambda r: (order[r["kind"]], r["role"] or "", r["name"])):
        out.append(f"| `{r['name']}` | {r['group']} | {r['model']} | {r['kind']} | {'; '.join(r['reasons']) or '—'} |")
    out += ["", "| Role | Executors (one per persona) |", "|---|---|"]
    out += [f"| {role} ×{len(names)} | {', '.join(f'`{n}`' for n in names)} |" for role, names in rep["roles"].items()]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--agents", type=Path, default=DEFAULT)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    if not a.agents.is_dir():
        print(f"no agents in {a.agents} — run: python3 tools/workspace.py assemble --packs all", file=sys.stderr)
        return 2
    rep = report(load(a.agents))
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0
    text = markdown(rep)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

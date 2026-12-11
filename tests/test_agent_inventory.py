#!/usr/bin/env python3
"""tools/agent_inventory.py on a small set of generated agents: a persona's session agent is a persona (it becomes a
preset), a read-only or cheaper agent is kept, a role executor that differs only by its prompt merges into a shared
executor, a role with its own tools or model keeps one agent for all personas, duplicated roles are grouped.
python3 tests/test_agent_inventory.py"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "core" / "factory").is_dir())
TOOL = ROOT / "tools" / "agent_inventory.py"
FULL = "Read, Grep, Glob, Edit, Write, Bash, Skill, Agent"


def agent(base: Path, group: str, name: str, tools: str, model: str, source: str = "", body: int = 5) -> None:
    f = base / group / f"{name}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    src = f"<!-- GENERATED — Source: {source} -->\n" if source else ""
    f.write_text(f"---\nname: {name}\ndescription: x\ntools: {tools}\nmodel: {model}\n---\n{src}" + "line\n" * body,
                 encoding="utf-8")


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        agent(d, "kuba", "kuba", "Read, Grep, Glob, Edit, Write, Bash, Skill, AskUserQuestion, Agent(kuba-backend)",
              "sonnet", "packs/pack-it/personas/kuba.yaml")
        for p in ("kuba", "ola"):
            agent(d, p, f"{p}-backend", FULL, "sonnet",
                  f"packs/pack-it/personas/{p}.yaml + packs/pack-it/roles/backend.yaml", body=10)
            agent(d, p, f"{p}-tech-writer", "Read, Grep, Glob, Edit, Write, Skill, Agent", "haiku",
                  f"packs/pack-it/personas/{p}.yaml + packs/pack-it/roles/tech-writer.yaml")
        agent(d, "shared", "scout", "Read, Grep, Glob", "haiku")
        agent(d, "shared", "tf-task", "Read, Edit, Write, Bash, Agent(scout)", "sonnet")
        r = subprocess.run([sys.executable, str(TOOL), "--agents", str(d), "--json"], capture_output=True, text=True,
                           encoding="utf-8")
        check(r.returncode == 0, f"A-0: exit 0 ({r.stderr[-300:]})")
        rep = json.loads(r.stdout or "{}")
        kind = {a["name"]: a["kind"] for a in rep.get("agents", [])}
        check(kind.get("kuba") == "persona", f"A-1: the persona's session agent is a persona ({kind.get('kuba')})")
        check(kind.get("scout") == "keep" and kind.get("tf-task") == "keep",
              f"A-2: a read-only agent and a delegating one are kept ({kind.get('scout')}, {kind.get('tf-task')})")
        check(kind.get("kuba-backend") == "role-prompt-only" == kind.get("ola-backend"),
              f"A-3: backend differs only by its prompt ({kind.get('kuba-backend')})")
        check(kind.get("kuba-tech-writer") == "role-own",
              f"A-4: tech-writer has its own tools and model ({kind.get('kuba-tech-writer')})")
        check(rep.get("roles", {}).get("backend") == ["kuba-backend", "ola-backend"], "A-5: backend grouped ×2")
        # after: scout + tf-task + one tech-writer + one sonnet executor; the persona becomes a preset
        check(rep.get("after") == 4, f"A-6: 4 agents after merging ({rep.get('after')})")
        check(rep.get("duplicated_lines") == (7 + 10) + (7 + 5),   # the second copy of each role (frontmatter + source + body)
              f"A-7: the repeated prompt lines counted ({rep.get('duplicated_lines')})")
        md = d / "out.md"
        r = subprocess.run([sys.executable, str(TOOL), "--agents", str(d), "--md", str(md)], capture_output=True,
                           text=True, encoding="utf-8")
        check(r.returncode == 0 and "backend ×2" in md.read_text(encoding="utf-8"), "A-8: the markdown report")
        r = subprocess.run([sys.executable, str(TOOL), "--agents", str(d / "none")], capture_output=True, text=True)
        check(r.returncode == 2 and "assemble" in r.stderr, "A-9: no workspace → exit 2 with the assemble command")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} agent inventory: {total - len(fails)}/{total}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

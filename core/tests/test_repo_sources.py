#!/usr/bin/env python3
"""`tf init` — where the project's standards are (.tf/factory/knowledge/sources.py): found by a script in seconds
(tool configs, ADRs, standards documents, standards skills, other agents' rule files, wiki links inside them),
asked once (`.claude/repo/sources.yaml`) and written as an index in the skill `repo-standards` — titles and paths,
never the pages' content. python3 tests/test_repo_sources.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
os.environ["TF_NO_PLUGIN_REGISTER"] = "1"
os.environ["TF_INIT_OFFLINE"] = "1"      # tf init never fetches documentation in tests

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
ENGINE = ROOT / ".tf" / "factory"

WIKI = "https://acme.atlassian.net/wiki/spaces/ENG/pages/123/Frontend+Standards"
FILES = {
    "package.json": {"name": "app", "scripts": {"test": "vitest run"}},
    ".claude/factory-manifest.json": {"version": "1.0.0", "mode": "private",
                                      "files": [".claude/skills/core-grounding/SKILL.md"]},
    ".eslintrc.json": {"rules": {"no-console": "error"}},
    ".prettierrc": {"singleQuote": True},
    ".editorconfig": "root = true\n\n[*]\nindent_style = space\nindent_size = 2\n",
    "tsconfig.json": {"compilerOptions": {"strict": True}},
    "docs/adr/0001-use-postgres.md": "# 1. Use PostgreSQL\n\nStatus: Accepted\n\nWe use PostgreSQL.\n",
    "docs/adr/0002-drop-redux.md": "# 2. Drop Redux\n\n## Status\n\nSuperseded\n",
    "CONTRIBUTING.md": f"# Contributing\n\nRead the [Frontend standards]({WIKI}) first.\n",
    "docs/guides/api-guidelines.md": "# API guidelines\n\nUse plural nouns.\n",
    "docs/guides/setup.md": "# Setup\n",
    "AGENTS.md": "# Agent rules\n\nSee https://www.notion.so/acme/Backend-rules-abc123\n",
    ".claude/skills/team-standards/SKILL.md": "---\nname: team-standards\ndescription: Our coding standards.\n---\n"
                                              "Details: https://docs.google.com/document/d/xyz/edit\n",
    ".claude/skills/deploy-helper/SKILL.md": "---\nname: deploy-helper\ndescription: How we deploy.\n---\n",
    ".claude/skills/core-grounding/SKILL.md": "---\nname: core-grounding\ndescription: Factory skill about rules.\n---\n",
    "node_modules/lib/CONTRIBUTING.md": "# not ours\n",
    "src/app.ts": "// see https://acme.atlassian.net/wiki/spaces/X/pages/9 — code comments are not scanned\n",
}


def make(base: Path, name: str, files: dict) -> Path:
    p = base / name
    for rel, body in files.items():
        f = p / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    shutil.copytree(ENGINE, p / ".tf" / "factory", ignore=shutil.ignore_patterns("__pycache__"))
    return p


def run(project: Path, *args: str, answer: str | None = None):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    if answer is not None:
        env["TF_INIT_ASK"] = "1"      # ask the question as in a terminal, the answer comes from stdin
    return subprocess.run([sys.executable, str(project / ".tf" / "factory" / "repo_init.py"), *args], cwd=project,
                          capture_output=True, text=True, timeout=120, env=env,
                          input=answer if answer is not None else "", )


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    if not (ENGINE / "knowledge" / "sources.py").is_file():
        print(f"✗ missing {ENGINE / 'knowledge' / 'sources.py'}")
        return 1
    with tempfile.TemporaryDirectory() as t:
        base = Path(t)

        # S-1 discovery: a script, no model; what the project has, nothing from node_modules, code or factory skills
        p = make(base, "found", FILES)
        r = run(p, "--json")
        k = json.loads(r.stdout or "{}")
        refs = {s["ref"]: s for s in k.get("sources", [])}
        for ref, kind in ((".eslintrc.json", "config"), (".prettierrc", "config"), (".editorconfig", "config"),
                          ("tsconfig.json", "config"), ("docs/adr/0001-use-postgres.md", "adr"),
                          ("CONTRIBUTING.md", "doc"), ("docs/guides/api-guidelines.md", "doc"),
                          ("AGENTS.md", "agent-rules"), ("team-standards", "skill"), (WIKI, "page"),
                          ("https://www.notion.so/acme/Backend-rules-abc123", "page"),
                          ("https://docs.google.com/document/d/xyz/edit", "page")):
            check(refs.get(ref, {}).get("kind") == kind, f"S-1: {ref} found as {kind}: {refs.get(ref)}")
        check(not [r_ for r_ in refs if "node_modules" in r_ or r_ in ("docs/guides/setup.md", "deploy-helper",
                                                                         "core-grounding")]
              and not [r_ for r_ in refs if "pages/9" in r_],
              f"S-1: not a source: node_modules, unrelated docs and skills, factory skills, links in code: {sorted(refs)}")
        check(refs.get("docs/adr/0001-use-postgres.md", {}).get("title") == "1. Use PostgreSQL"
              and refs["docs/adr/0001-use-postgres.md"].get("detail") == "Accepted"
              and refs.get("docs/adr/0002-drop-redux.md", {}).get("detail") == "Superseded",
              f"S-1: an ADR's title and status: {refs.get('docs/adr/0001-use-postgres.md')}")
        check(refs.get(WIKI, {}).get("title") == "Frontend standards" and refs[WIKI].get("via") == "CONTRIBUTING.md",
              f"S-1: a page's title from the link text and where it was found: {refs.get(WIKI)}")
        check("indent_size = 2" in refs.get(".editorconfig", {}).get("detail", "")
              and "strict" in refs.get("tsconfig.json", {}).get("detail", ""),
              f"S-1: configs are read directly: {refs.get('.editorconfig')} {refs.get('tsconfig.json')}")
        check("Finding standards sources" in r.stderr, f"S-1: the step is announced: {r.stderr}")

        # S-2 the index: repo-standards lists the sources grouped, says to read only what the task touches; no page content
        r = run(p, "--yes")
        skill = read(p / ".claude" / "skills" / "repo-standards" / "SKILL.md")
        check(skill.startswith("---\nname: repo-standards\ndescription: "), f"S-2: repo-standards is a skill: {skill[:200]}")
        for needle in ("1. Use PostgreSQL", "Accepted", "docs/adr/0001-use-postgres.md", "Frontend standards", WIKI,
                       "team-standards", "eslint", "prettier", "API guidelines"):
            check(needle in skill, f"S-2: the index names {needle!r}")
        check("We use PostgreSQL" not in skill and "Use plural nouns" not in skill,
              "S-2: an index, not the content: the documents are read when a task touches them")
        check("repo-standards" in read(p / ".claude/rules/repo/index.md"), "S-2: index.md lists repo-standards")
        check(not (p / ".claude" / "repo" / "sources.yaml").exists(), "S-2: --yes asks nothing and records no answer")

        # S-3 the question: once, with the found list; the answer adds and drops; the next run does not ask
        p = make(base, "ask", FILES)
        r = run(p, answer="-1, docs/team/handbook.md, https://wiki.acme.dev/display/ENG/Rules\ny\n")
        check("Where are this project's standards?" in r.stdout, f"S-3: the question is asked: {r.stdout[-1500:]}")
        y = read(p / ".claude" / "repo" / "sources.yaml")
        check("docs/team/handbook.md" in y and "https://wiki.acme.dev/display/ENG/Rules" in y and "drop:" in y,
              f"S-3: the answer is kept in sources.yaml: {y}")
        skill = read(p / ".claude" / "skills" / "repo-standards" / "SKILL.md")
        check("https://wiki.acme.dev/display/ENG/Rules" in skill and "docs/team/handbook.md" in skill,
              f"S-3: added sources in the index: {skill}")
        first = r.stdout.split("Where are this project's standards?")[1].splitlines()[1] if "Where are" in r.stdout else ""
        dropped = first.split("]", 1)[-1].strip().split(" ")[0] if first else "?"
        check(dropped and dropped not in skill, f"S-3: the dropped source ({dropped}) is not in the index")
        r = run(p, answer="y\n")
        check("Where are this project's standards?" not in r.stdout, "S-3: answered once → not asked again")
        r = run(p, "--sources", answer="\ny\n")
        check("Where are this project's standards?" in r.stdout, f"S-3: --sources asks again: {r.stdout[-400:]}")

        # S-4 nothing found: one line in the index, still a question in a terminal
        p = make(base, "none", {"package.json": FILES["package.json"],
                                ".claude/factory-manifest.json": FILES[".claude/factory-manifest.json"]})
        r = run(p, "--yes")
        check(not (p / ".claude/skills/repo-standards").exists() and "Standards: none found" in read(p / ".claude/rules/repo/index.md"),
              f"S-4: no sources → no skill, index.md says so: {read(p / '.claude/rules/repo/index.md')}")

        # S-5 a new file appears later: --refresh finds it without asking (discovery runs every time)
        p = make(base, "later", FILES)
        run(p, "--yes")
        (p / "docs/adr/0003-use-vite.md").write_text("# 3. Use Vite\n\nStatus: Proposed\n", encoding="utf-8")
        run(p, "--refresh")
        check("3. Use Vite" in read(p / ".claude/skills/repo-standards/SKILL.md"), "S-5: --refresh picks up a new ADR")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} standards sources tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

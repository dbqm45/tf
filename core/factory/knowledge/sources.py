"""Where the project's standards are — found by a script in seconds, asked once, written as an index.

Found (no model, no network): tool configurations that already are rules (lint, formatter, `.editorconfig`, strict
compiler settings), architecture decision records, standards documents (CONTRIBUTING, style guides, `docs/**` named
after standards, conventions or guidelines), standards skills in `.claude/skills/` (not the factory's, not `repo-*`),
other agents' rule files (AGENTS.md, Cursor, Copilot), and the wiki links (Confluence, Notion, Google Docs…)
inside all of those. Code is not scanned for links and pages are never fetched: the index carries title, status and
path or URL, and the agent reads an entry when its task touches that area.

The human's answer to "Where are this project's standards?" lives in `.claude/repo/sources.yaml` (`add`, `drop`,
`asked`): discovery runs on every `tf init`, the answer is applied on top, so a new ADR shows up without a question.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

SELECTION = ".claude/repo/sources.yaml"
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "coverage", ".venv", "venv", "vendor", "target", ".tf",
             "__pycache__", ".next", ".work"}
KINDS = ("config", "adr", "doc", "skill", "agent-rules", "page")
TITLES = {"config": "Enforced by tools — read the config, do not guess the style",
          "adr": "Decisions (ADR)", "doc": "Documents", "skill": "Team skills with standards",
          "agent-rules": "Other agents' rule files", "page": "External pages — read one when your task touches its area"}
CONFIGS = [   # (tool, file names or globs)
    ("eslint", [".eslintrc", ".eslintrc.json", ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.yml", ".eslintrc.yaml",
                "eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", "eslint.config.ts"]),
    ("prettier", [".prettierrc", ".prettierrc.json", ".prettierrc.yml", ".prettierrc.yaml", ".prettierrc.js",
                  "prettier.config.js", "prettier.config.mjs", ".prettierrc.cjs"]),
    ("biome", ["biome.json", "biome.jsonc"]),
    ("stylelint", [".stylelintrc", ".stylelintrc.json", ".stylelintrc.yml", "stylelint.config.js"]),
    ("editorconfig", [".editorconfig"]),
    ("typescript", ["tsconfig.json"]),
    ("ruff", ["ruff.toml", ".ruff.toml"]),
    ("flake8", [".flake8"]),
    ("mypy", ["mypy.ini", ".mypy.ini"]),
    ("golangci-lint", [".golangci.yml", ".golangci.yaml", ".golangci.toml"]),
    ("checkstyle", ["checkstyle.xml", "config/checkstyle/checkstyle.xml"]),
    ("rubocop", [".rubocop.yml"]),
    ("rustfmt", ["rustfmt.toml", ".rustfmt.toml"]),
    ("clippy", ["clippy.toml", ".clippy.toml"]),
    ("swiftlint", [".swiftlint.yml"]),
    ("detekt", ["detekt.yml", "config/detekt/detekt.yml"]),
]
PYPROJECT_TOOLS = ("ruff", "black", "isort", "mypy", "pylint", "flake8")
ADR_DIRS = ("docs/adr", "docs/adrs", "docs/decisions", "docs/architecture/decisions", "adr", "doc/adr", "decisions")
DOC_FILES = ("CONTRIBUTING.md", "CONTRIBUTING", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md", "STYLEGUIDE.md",
             "STYLE_GUIDE.md", "CODING_STANDARDS.md", "CONVENTIONS.md")
DOC_NAME = re.compile(r"(standard|convention|guideline|style|coding|contribut|best[-_ ]?practice|rules)", re.I)
SKILL_WORDS = re.compile(r"\b(standards?|conventions?|guidelines?|style ?guide|coding rules|policy|policies)\b", re.I)
AGENT_RULES = ("AGENTS.md", ".cursorrules", ".github/copilot-instructions.md", ".windsurfrules")
AGENT_GLOBS = (".cursor/rules/*.mdc", ".github/instructions/*.instructions.md")
WIKI_HOST = re.compile(r"(atlassian\.net|confluence|/wiki/|notion\.so|notion\.site|docs\.google\.com|sharepoint\.com|"
                       r"gitbook\.io|coda\.io|slab\.com|nuclino\.com|outline\.)", re.I)
MD_LINK = re.compile(r"\[([^\]\n]{2,120})\]\((https?://[^)\s]+)\)")
URL = re.compile(r"https?://[^\s)>\]\"'`]+")
HEADING = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.M)
STATUS_LINE = re.compile(r"^\s*\**status\**\s*[:—–-]\s*\**([A-Za-z][\w -]{1,30})", re.I | re.M)
STATUS_SECTION = re.compile(r"^#{2,3}\s*status\s*$\s*^\s*([A-Za-z][\w -]{1,30})", re.I | re.M)
FRONT = re.compile(r"\A---\s*\n(.*?)\n---", re.S)
LIMIT = 40                      # entries per kind in the index; the rest stay in knowledge.json


def _read(p: Path, limit: int = 200_000) -> str:
    try:
        with p.open("r", encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def _title(text: str, fallback: str) -> str:
    m = HEADING.search(text)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else fallback


def _front(text: str, key: str) -> str:
    m = FRONT.match(text)
    if not m:
        return ""
    k = re.search(rf"^{key}:\s*(.+)$", m.group(1), re.M)
    return k.group(1).strip().strip("'\"") if k else ""


def _rel(root: Path, p: Path) -> str:
    return p.relative_to(root).as_posix()


def _walk_md(root: Path, top: str, depth: int = 4) -> list[Path]:
    base = root / top
    if not base.is_dir():
        return []
    out = []
    for dirpath, dirs, files in os.walk(base):
        rel_depth = len(Path(dirpath).relative_to(base).parts)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".") and rel_depth < depth)
        out += [Path(dirpath) / f for f in sorted(files) if f.lower().endswith((".md", ".mdx", ".adoc", ".rst"))]
    return out


def _factory_skills(root: Path) -> set[str]:
    try:
        files = json.loads((root / ".claude" / "factory-manifest.json").read_text(encoding="utf-8")).get("files") or []
    except (OSError, ValueError):
        files = []
    return {f.split("/")[2] for f in files if isinstance(f, str) and f.startswith(".claude/skills/") and f.count("/") >= 3}


# ───────────── discovery ─────────────

def configs(root: Path) -> list[dict]:
    out = []
    for tool, names in CONFIGS:
        for name in names:
            p = root / name
            if p.is_file():
                out.append({"kind": "config", "ref": name, "title": tool, "detail": _config_detail(tool, p)})
                break
    pyproject = _read(root / "pyproject.toml")
    for tool in PYPROJECT_TOOLS:
        if re.search(rf"^\[tool\.{tool}(\.|\])", pyproject, re.M):
            out.append({"kind": "config", "ref": f"pyproject.toml [tool.{tool}]", "title": tool, "detail": ""})
    pkg = root / "package.json"
    if not any(c["title"] == "eslint" for c in out) and '"eslintConfig"' in _read(pkg):
        out.append({"kind": "config", "ref": "package.json (eslintConfig)", "title": "eslint", "detail": ""})
    if not any(c["title"] == "prettier" for c in out) and '"prettier"' in _read(pkg):
        out.append({"kind": "config", "ref": "package.json (prettier)", "title": "prettier", "detail": ""})
    return out


def _config_detail(tool: str, p: Path) -> str:
    text = _read(p, 20_000)
    if tool == "editorconfig":
        keys = ("indent_style", "indent_size", "end_of_line", "max_line_length", "charset")
        found = [m.group(0).strip() for k in keys for m in [re.search(rf"^\s*{k}\s*=\s*\S+", text, re.M)] if m]
        return ", ".join(re.sub(r"\s*=\s*", " = ", f) for f in found)
    if tool == "typescript":
        return "strict mode" if re.search(r'"strict"\s*:\s*true', text) else ""
    return ""


def adrs(root: Path) -> list[dict]:
    out = []
    for d in ADR_DIRS:
        for p in _walk_md(root, d, depth=2):
            if p.name.lower() in ("readme.md", "index.md", "template.md") or p.stem.lower().startswith("template"):
                continue
            text = _read(p, 20_000)
            m = STATUS_LINE.search(text) or STATUS_SECTION.search(text)
            out.append({"kind": "adr", "ref": _rel(root, p), "title": _title(text, p.stem),
                        "detail": m.group(1).strip().title() if m else ""})
    return out


def docs(root: Path) -> list[dict]:
    seen, out = set(), []
    adr_dirs = tuple(f"{d}/" for d in ADR_DIRS)
    candidates = [root / f for f in DOC_FILES if (root / f).is_file()]
    candidates += [p for p in _walk_md(root, "docs") if DOC_NAME.search(p.stem)]
    for p in candidates:
        rel = _rel(root, p)
        if rel.lower() in seen or rel.startswith(adr_dirs):
            continue
        seen.add(rel.lower())
        out.append({"kind": "doc", "ref": rel, "title": _title(_read(p, 20_000), p.stem), "detail": ""})
    return out


def skills(root: Path) -> list[dict]:
    base, factory, out = root / ".claude" / "skills", _factory_skills(root), []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        md = d / "SKILL.md"
        if not md.is_file() or d.name.startswith("repo-") or d.name in factory:
            continue
        text = _read(md, 20_000)
        desc = _front(text, "description")
        if SKILL_WORDS.search(d.name.replace("-", " ")) or SKILL_WORDS.search(desc):
            out.append({"kind": "skill", "ref": d.name, "title": d.name, "detail": desc[:160]})
    return out


def agent_rules(root: Path) -> list[dict]:
    files = [root / f for f in AGENT_RULES if (root / f).is_file()]
    for g in AGENT_GLOBS:
        files += sorted(root.glob(g))
    return [{"kind": "agent-rules", "ref": _rel(root, p), "title": _title(_read(p, 20_000), p.name), "detail": ""}
            for p in files]


def pages(root: Path, found: list[dict]) -> list[dict]:
    """Wiki links inside the found documents, ADRs, agent rule files and standards skills (with their references/)."""
    files = [root / s["ref"] for s in found if s["kind"] in ("doc", "adr", "agent-rules")]
    for s in found:
        if s["kind"] == "skill":
            d = root / ".claude" / "skills" / s["ref"]
            files += [d / "SKILL.md", *sorted((d / "references").glob("*.md"))]
    out, seen = [], set()
    for f in files:
        text = _read(f)
        if not text:
            continue
        via = _rel(root, f) if not f.is_relative_to(root / ".claude" / "skills") else \
            f"skill {f.relative_to(root / '.claude' / 'skills').parts[0]}"
        named = {url.rstrip(".,;"): label.strip() for label, url in MD_LINK.findall(text)}
        for url in URL.findall(text):
            url = url.rstrip(".,;")
            if url in seen or not WIKI_HOST.search(url):
                continue
            seen.add(url)
            out.append({"kind": "page", "ref": url, "title": named.get(url) or _page_title(url), "detail": "",
                        "via": via})
    return out


def _page_title(url: str) -> str:
    last = [p for p in re.split(r"[/?#]", url.split("://", 1)[-1]) if p][-1:] or [url]
    words = re.sub(r"[+_-]+", " ", last[0]).strip()
    return words if re.search(r"[A-Za-z]{3}", words) and not re.fullmatch(r"[\w]{20,}", words) else url


def discover(root: Path) -> list[dict]:
    found = configs(root) + adrs(root) + docs(root) + skills(root) + agent_rules(root)
    return found + pages(root, found)


# ───────────── the human's answer ─────────────

def _yaml():
    try:
        import yaml
        return yaml
    except ImportError:
        return None


def load(root: Path) -> dict | None:
    p = root / SELECTION
    if not p.is_file():
        return None
    y = _yaml()
    try:
        data = y.safe_load(p.read_text(encoding="utf-8")) if y else json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a broken file: treated as no answer, the question comes back
        return None
    return data if isinstance(data, dict) else None


def save(root: Path, add: list[str], drop: list[str]) -> None:
    p = root / SELECTION
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Where this project's standards are — your answer to tf init (tf init --sources asks again).",
             "# add: sources tf init cannot find by itself (paths, URLs, skill names); drop: found ones to ignore.",
             f"asked: {dt.date.today().isoformat()}", "add:"] + [f"  - {json.dumps(a)}" for a in add] + \
            ["drop:"] + [f"  - {json.dumps(d)}" for d in drop]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def classify(root: Path, ref: str) -> dict:
    ref = ref.strip()
    if re.match(r"https?://", ref):
        return {"kind": "page", "ref": ref, "title": _page_title(ref), "detail": "", "via": "your answer"}
    if (root / ".claude" / "skills" / ref / "SKILL.md").is_file():
        desc = _front(_read(root / ".claude" / "skills" / ref / "SKILL.md", 20_000), "description")
        return {"kind": "skill", "ref": ref, "title": ref, "detail": desc[:160]}
    p = root / ref
    if p.is_dir():
        return {"kind": "doc", "ref": ref.rstrip("/") + "/", "title": f"{ref.rstrip('/')}/ (directory)", "detail": ""}
    title = _title(_read(p, 20_000), Path(ref).stem) if p.is_file() else Path(ref).name
    return {"kind": "doc", "ref": ref, "title": title, "detail": "" if p.is_file() else "not found in the repository"}


def resolve(root: Path, found: list[dict], answer: dict | None) -> list[dict]:
    if not answer:
        return found
    drop = {str(d) for d in answer.get("drop") or []}
    out = [s for s in found if s["ref"] not in drop]
    have = {s["ref"] for s in out}
    for ref in answer.get("add") or []:
        ref = str(ref).strip()
        if ref and ref not in have:
            out.append(classify(root, ref))
            have.add(ref)
    return out


def parse_answer(text: str, found: list[dict]) -> tuple[list[str], list[str]]:
    """`-N` drops item N; anything else is a source to add (paths, URLs, skill names; commas or spaces)."""
    add, drop = [], []
    for token in re.split(r"[,\s]+", text.strip()):
        if not token:
            continue
        m = re.fullmatch(r"-(\d+)", token)
        if m and 1 <= int(m.group(1)) <= len(found):
            drop.append(found[int(m.group(1)) - 1]["ref"])
        elif not m:
            add.append(token)
    return add, drop


def listing(found: list[dict]) -> list[str]:
    return [f"  [{i}] {s['ref']}" + (f" — {s['title']}" if s["title"] != s["ref"] else "") + f" ({s['kind']})"
            for i, s in enumerate(found, 1)]


# ───────────── the index ─────────────

def render(sources: list[dict]) -> list[str]:
    body = ["# Where this repository's standards are (tf init)", "",
            "An index, not the content: open only the entries your task touches, before you write the code. A rule "
            "found there wins over a general habit; when it conflicts with the code, tell the human.", ""]
    for kind in KINDS:
        group = [s for s in sources if s["kind"] == kind]
        if not group:
            continue
        body += [f"## {TITLES[kind]}", ""]
        for s in group[:LIMIT]:
            if kind == "config":
                line = f"- {s['title']}: `{s['ref']}`"
            elif kind == "page":
                line = f"- [{s['title']}]({s['ref']})" + (f" — linked from {s['via']}" if s.get("via") else "")
            elif kind == "skill":
                line = f"- skill `{s['ref']}`"
            else:
                line = f"- {s['title']} — `{s['ref']}`"
            if s.get("detail"):
                line += f" ({s['detail']})" if kind != "skill" else f": {s['detail']}"
            body.append(line)
        if len(group) > LIMIT:
            body.append(f"- … and {len(group) - LIMIT} more in `.claude/repo/knowledge.json` (`sources`)")
        body.append("")
    body += ["External pages: read them with the tool connected in the session (Confluence and similar through MCP, "
             "a large read through the `mcp-runner` agent); `tf init` never fetches them — `/tf-init` reads the listed ones "
             "once and keeps their rules, quoted (Agreed rules below).",
             "The list: `tf init --sources` asks again; your answer is in `.claude/repo/sources.yaml`."]
    return body


def summary(sources: list[dict]) -> str:
    counts = {k: sum(1 for s in sources if s["kind"] == k) for k in KINDS}
    parts = [f"{n} {k if n == 1 else (k + 's' if not k.endswith('s') else k)}" for k, n in counts.items() if n]
    return ", ".join(parts)

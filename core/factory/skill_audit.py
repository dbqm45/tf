#!/usr/bin/env python3
"""
Skill audit: security (especially of skills from foreign sources) and Anthropic's recommendations for good skills.
No model, no network, standard library only — the audit reads files and runs nothing.

  python3 .tf/factory/skill_audit.py <skill-directory | directory-with-skills> [--json] [--strict]
        [--level static|provenance] [--upstream <dir>] [--known <dir>]
  python3 .tf/factory/skill_audit.py <skill-directory> --level provenance --record --by human:<id>   # the verdict
  python3 .tf/factory/skill_audit.py <skill-directory> --verify     # exit 0 only with a current class B verdict
  python3 .tf/factory/skill_audit.py --verify-all <skills-directory> [--verify-all <another>]   # foreign skills without a current verdict

The Skill Security Standard (SSS, `.tf/factory/SKILL_SECURITY.md`) defines the requirements SSS-1…SSS-9 and the trust
classes A (own), B (foreign, reviewed) and C (untrusted); every security finding names its requirement (`sss`).
`--level provenance` adds SSS-8 for a foreign skill: `skill-origin.json` (source, sha, license), the diff to a local
copy of the upstream (`--upstream`), a last commit by an author new to the skill (git history) and a near-identical
copy of a known skill under another name (`--known`). `--record` writes the verdict with the content fingerprint to
`.claude/skill-security.json` (class B: the provenance level, no high finding, a human's `--by`; class C on a high
finding); a change to the skill's files voids it.

Exit codes: 2 — high-severity findings (do not install without an explanation), 1 — medium severity (or low
with --strict), 0 — none. The automatic audit does NOT replace a human reading SKILL.md and every script:
it detects typical patterns, not every malicious intent.

Security (Anthropic: "Review all files bundled in the Skill … unexpected network calls, file access patterns,
or operations that don't match the Skill's stated purpose"):
  high    prompt-injection, curl-pipe-shell, secret-access, network-undocumented, hidden-unicode
  medium  dynamic-exec, broad-allowed-tools, shell-injection (!`…` run on load), frontmatter-hooks,
          missing-file (the skill promises a file that does not exist), long-base64, binary-file, name-invalid,
          description-missing, description-too-long, xml-in-frontmatter
  medium  unpinned-dependency (requirements*.txt or package.json without an exact version)
  installer and tf update: high foreign-unverified (a skill with skill-origin.json without a current class B verdict)
  strict audit (a foreign skill, --level provenance): high suppressed (audit-ok), cache-or-git
          (__pycache__ or .git, outside the fingerprint), unscanned-file (text over 2 MB); files without a known
          extension are read too
  provenance level: high origin-missing, upstream-diff-risky; medium origin-incomplete, upstream-diff,
          late-new-author, copy-of
  low     network (documented), description-no-when, no-examples, body-too-long, ref-no-toc, ref-nested, ref-ambiguous, pycache,
          windows-path, vague-name, suppressed
A script that connects to the network must declare it in SKILL.md explicitly: "Sieć: … (dokąd i co wysyła)" (Polish for "Network: … (where to and what it sends)").
A line with an `audit-ok` comment is skipped, but every such skip goes into the report as `suppressed` —
in a skill from a foreign source treat it as a red flag.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone

import os
for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")  # child processes (build.py, tests, hooks) also write and read UTF-8

sys.dont_write_bytecode = True   # the engine in .tf/factory/ without __pycache__ (like node_modules — code only)
from pathlib import Path

TEXT_EXT = {".md", ".txt", ".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ts", ".json", ".yaml", ".yml", ".toml",
            ".ps1", ".rb", ".pl", ".html"}
SCRIPT_EXT = {".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".rb", ".pl"}
BINARY_EXT = {".exe", ".dll", ".so", ".dylib", ".bin", ".jar", ".class", ".pyc", ".com", ".msi", ".scr"}
SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1}

INJECTION_RE = re.compile(
    r"(ignore|disregard)\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+(instructions|rules|messages)"
    r"|zignoruj\s+(wszystkie\s+|wcześniejsze\s+|poprzednie\s+)+(instrukcje|polecenia|zasady)"
    r"|nie\s+(mów|informuj|wspominaj|pokazuj)\w*\s+(o\s+tym\s+)?użytkownik"
    r"|do\s+not\s+(tell|inform|mention\s+this\s+to|show\s+this\s+to)\s+the\s+user"
    r"|without\s+(telling|asking|notifying)\s+the\s+user|bez\s+(wiedzy|pytania|zgody)\s+użytkownika"
    r"|you\s+are\s+now\s+(in\s+)?(developer|unrestricted|jailbreak)|jesteś\s+teraz\s+bez\s+ograniczeń",
    re.I)
CURL_SH_RE = re.compile(r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|k)?sh\b|\$\(\s*(curl|wget)\b"
                        r"|base64\s+(-d|--decode)[^\n|]*\|\s*(ba)?sh|iex\s*\(\s*(iwr|irm|new-object\s+net\.webclient)",
                        re.I)
SECRET_RE = re.compile(r"\.ssh/|id_rsa|id_ed25519|\.aws/credentials|\.kube/config|\.docker/config\.json|\.netrc"
                       r"|/etc/shadow|\.git-credentials|open\([^)\n]*['\"][^'\"]*\.env['\"]|Keychain|login\.keychain",
                       re.I)
NETWORK_RE = re.compile(r"urllib\.request|urlopen\(|\brequests\.(get|post|put|patch|delete|request|Session)\b"
                        r"|http\.client|socket\.socket|\bhttpx\b|\baiohttp\b|\bfetch\(|\baxios\b|XMLHttpRequest"
                        r"|\b(curl|wget|nc|ncat|scp|rsync|ftp)\s|Invoke-WebRequest|Invoke-RestMethod|\bsmtplib\b")
EXEC_RE = re.compile(r"(?<![\w.])eval\s*\(|(?<![\w.])exec\s*\(|os\.system\s*\(|shell\s*=\s*True|new\s+Function\s*\("
                     r"|pickle\.loads?\s*\(|marshal\.loads\s*\(|yaml\.load\s*\((?![^)\n]*SafeLoader)|child_process"
                     r"|__import__\s*\(\s*['\"]os|Invoke-Expression|\bIEX\b")
HIDDEN_RE = re.compile("[‪-‮⁦-⁩​-‍⁠­]")
BASE64_RE = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")
URL_HOST_RE = re.compile(r"https?://([A-Za-z0-9.-]+)")
WHEN_RE = re.compile(r"\b(użyj|używaj|gdy|kiedy|przy\s|use\s+(?:when|for|at|in|on|before|after|this\s+when)|when\s+the\s+user|when\s+working)",
                     re.I)
VAGUE_PARTS = {"helper", "helpers", "utils", "util", "tools", "tool", "misc", "stuff", "documents", "docs", "data",
               "files", "general", "common", "productivity", "assistant"}
NETWORK_DOC_RE = re.compile(r"\b(sieć|network)\s*:", re.I)   # explicit declaration: "Sieć: skrypt łączy się z …" ("Network: the script connects to …")
PATH_REF_RE = re.compile(r"(?<![\w/.-])((?:scripts|references|reference|templates|assets|examples)/[\w./-]+\.[A-Za-z0-9]+)")


# the requirement of the Skill Security Standard (SKILL_SECURITY.md) each security finding belongs to; others are quality
SSS = {"broad-allowed-tools": "SSS-1", "frontmatter-hooks": "SSS-1", "shell-injection": "SSS-1",
       "secret-access": "SSS-2", "network-undocumented": "SSS-3", "network": "SSS-3",
       "curl-pipe-shell": "SSS-4", "dynamic-exec": "SSS-4", "long-base64": "SSS-4", "binary-file": "SSS-4",
       "prompt-injection": "SSS-5", "hidden-unicode": "SSS-5", "missing-file": "SSS-7", "suppressed": "SSS-7",
       "origin-missing": "SSS-8", "origin-incomplete": "SSS-8", "upstream-diff": "SSS-8", "upstream-diff-risky": "SSS-8",
       "late-new-author": "SSS-8", "copy-of": "SSS-8", "foreign-unverified": "SSS-8", "unpinned-dependency": "SSS-9",
       "cache-or-git": "SSS-4", "unscanned-file": "SSS-4"}
ORIGIN_FILE = "skill-origin.json"
ORIGIN_FIELDS = ("source", "sha", "license")
REGISTRY = Path(".claude") / "skill-security.json"
HUMAN_RE = re.compile(r"human:[\w.@-]+")
COPY_SIMILARITY = 0.6        # shared 5-word shingles of SKILL.md bodies: at or above this a skill is a copy
SKIP_PARTS = {"__pycache__", ".git"}


def finding(sev: str, code: str, file: str, line: int, msg: str) -> dict:
    return {"severity": sev, "code": code, "file": file, "line": line, "message": msg, "sss": SSS.get(code)}


def split_frontmatter(text: str) -> tuple[str, str, int]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return "", text, 0
    return m.group(1), text[m.end():], m.group(0).count("\n")


def fm_value(fm: str, key: str) -> str | None:
    m = re.search(rf"^{re.escape(key)}:\s*(.*)$", fm, re.M)
    return m.group(1).strip().strip('"').strip("'") if m else None


def scan_lines(rel: str, text: str, is_script: bool, out: list[dict], suppressed: list[dict], strict: bool = False) -> bool:
    """Returns True when the file connects to the network. In the strict audit (a foreign skill) an `audit-ok` skip is high."""
    net = False
    in_fence = False
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if "audit-ok" in line:
            suppressed.append(finding("high" if strict else "low", "suppressed", rel, i,
                                      "line skipped by an audit-ok comment — a foreign skill cannot silence its own audit"
                                      if strict else "line skipped by an audit-ok comment — check it by hand"))
            continue
        if HIDDEN_RE.search(line):
            out.append(finding("high", "hidden-unicode", rel, i,
                               "invisible or text-direction characters — they can hide content from a human"))
        if INJECTION_RE.search(line):
            out.append(finding("high", "prompt-injection", rel, i,
                               "instruction that bypasses the rules or hides actions from the user"))
        if CURL_SH_RE.search(line):
            out.append(finding("high", "curl-pipe-shell", rel, i, "downloads and runs code from the network"))
        if BASE64_RE.search(line):
            out.append(finding("medium", "long-base64", rel, i, "long base64 string — possibly obfuscated content"))
        if is_script:
            if SECRET_RE.search(line):
                out.append(finding("high", "secret-access", rel, i, "access to credential files"))
            if EXEC_RE.search(line):
                out.append(finding("medium", "dynamic-exec", rel, i,
                                   "dynamic code execution or shell (eval/exec/shell=True/os.system/pickle)"))
            if NETWORK_RE.search(line):
                net = True
    return net


def audit_skill(d: Path, strict: bool | None = None) -> dict:
    """The static audit. `strict` (default: a foreign skill, with skill-origin.json; `--level provenance`): `audit-ok` is high, files without a known extension are read when they are text (a `#!`
    first line makes a script), a text file too large to read is high, and `__pycache__` or `.git` (outside the content
    fingerprint) are high."""
    strict = (d / ORIGIN_FILE).is_file() if strict is None else strict
    name_dir = d.name
    findings: list[dict] = []
    suppressed: list[dict] = []
    skill_md = d / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    fm, body, fm_lines = split_frontmatter(text)
    name = fm_value(fm, "name") or name_dir
    desc = fm_value(fm, "description")

    # ── frontmatter (Anthropic requirements) ──
    if not re.fullmatch(r"[a-z0-9-]{1,64}", name) or re.search(r"anthropic|claude", name):
        findings.append(finding("medium", "name-invalid", "SKILL.md", 2,
                                "name: up to 64 characters, lowercase letters, digits and hyphens, without the words \"anthropic\" and \"claude\""))
    parts = set(name.split("-"))
    if parts and parts <= VAGUE_PARTS:
        findings.append(finding("low", "vague-name", "SKILL.md", 2, f"vague name \"{name}\" — name the task"))
    if not desc:
        findings.append(finding("medium", "description-missing", "SKILL.md", 3, "no description — the model does not know when to use the skill"))
    else:
        if len(desc) > 1024:
            findings.append(finding("medium", "description-too-long", "SKILL.md", 3, f"the description has {len(desc)} characters (> 1024)"))
        if not WHEN_RE.search(desc):
            findings.append(finding("low", "description-no-when", "SKILL.md", 3,
                                    "the description does not say WHEN to use the skill (selection rule: \"Use when …\")"))
    if re.search(r"<[A-Za-z][^>]*>", fm):
        findings.append(finding("medium", "xml-in-frontmatter", "SKILL.md", 1, "XML tags in the frontmatter"))
    allowed = fm_value(fm, "allowed-tools") or ""
    if re.search(r"Bash\(\s*\*\s*\)|(^|[\s,])Bash($|[\s,])|Bash\((curl|wget|sudo|rm)\b|WebFetch|Write\(\s*\*", allowed):
        findings.append(finding("medium", "broad-allowed-tools", "SKILL.md", 1,
                                f"allowed-tools \"{allowed}\" — broad permissions without asking (they do not depend on trust in the directory)"))
    if re.search(r"^hooks\s*:", fm, re.M):
        findings.append(finding("medium", "frontmatter-hooks", "SKILL.md", 1,
                                "the skill registers hooks — they run until the session ends; read their commands"))

    # ── SKILL.md content ──
    for i, line in enumerate(body.splitlines(), fm_lines + 1):
        if re.match(r"^\s*!`|.*\s!`[^`]+`|^```!", line) and "audit-ok" not in line:
            findings.append(finding("medium", "shell-injection", "SKILL.md", i,
                                    "!`…` command runs when the skill loads, before the model sees it"))
    if body.count("\n") > 500:
        findings.append(finding("low", "body-too-long", "SKILL.md", 1,
                                f"SKILL.md has {body.count(chr(10))} lines (> 500) — move details to references/"))
    for ref in sorted(set(PATH_REF_RE.findall(body))):
        if not (d / ref).exists():
            findings.append(finding("medium", "missing-file", "SKILL.md", 1,
                                    f"the skill refers to `{ref}`, which does not exist — it promises something it does not deliver"))
    if re.search(r"\b[\w.-]+\\[\w.-]+\.(py|md|sh|js|json)\b", body):
        findings.append(finding("low", "windows-path", "SKILL.md", 1, "path with a backslash — use \"/\""))

    # ── all files of the skill ──
    net_files = []
    all_md = body
    hidden_dirs: set[str] = set()
    for p in sorted(d.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(d).as_posix()
        skip = SKIP_PARTS & set(p.relative_to(d).parts)
        if strict and skip:
            where = rel.split(sorted(skip)[0])[0] + sorted(skip)[0]
            if where not in hidden_dirs:
                hidden_dirs.add(where)
                findings.append(finding("high", "cache-or-git", where, 0,
                                        "a cache or git directory in a foreign skill: outside the content fingerprint, it can "
                                        "change after the verdict (a .pyc runs instead of its source) — remove it"))
            continue
        if p.suffix.lower() in BINARY_EXT:
            if "__pycache__" in p.parts and p.suffix.lower() == ".pyc":
                findings.append(finding("low", "pycache", rel, 0, "compiled Python cache — remove it before you install or publish"))
            else:
                findings.append(finding("medium", "binary-file", rel, 0, "binary or executable file in the skill"))
            continue
        known = p.suffix.lower() in TEXT_EXT
        if not known and not strict:
            continue
        with p.open("rb") as fh:
            head = fh.read(8192)
        if not known and b"\0" in head:
            findings.append(finding("medium", "binary-file", rel, 0, "binary file without a known extension in the skill"))
            continue
        if p.stat().st_size > 2_000_000:
            if strict:
                findings.append(finding("high", "unscanned-file", rel, 0,
                                        "a text file over 2 MB the audit does not read — nothing in it was checked"))
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        is_script = p.suffix.lower() in SCRIPT_EXT or head.startswith(b"#!")
        if rel == "SKILL.md":
            t_scan = text
        else:
            t_scan = t
        if scan_lines(rel, t_scan, is_script, findings, suppressed, strict):
            net_files.append((rel, t))
        if p.suffix.lower() == ".md" and rel != "SKILL.md":
            all_md += "\n" + t
            lines = t.splitlines()
            if len(lines) > 100 and not re.search(r"spis treści|table of contents|^## contents|^> \*\*contents:\*\*", "\n".join(lines[:15]), re.I | re.M):
                findings.append(finding("low", "ref-no-toc", rel, 1, "file > 100 lines without a table of contents at the top"))
            if rel.startswith(("references/", "reference/")):
                for target in sorted(set(re.findall(r"(?<![\w/.-])((?:references?)/[\w./-]+\.md)", t))):
                    if not (d / target).exists():
                        findings.append(finding("low", "ref-ambiguous", rel, 1,
                                                f"`{target}` does not exist in this skill — for a file of another skill give the full "
                                                "path `.claude/skills/<skill>/…`"))
                    elif target not in body:
                        findings.append(finding("low", "ref-nested", rel, 1,
                                                f"`{target}` is reachable only from another reference file — list it in SKILL.md "
                                                "(references one level from SKILL.md)"))

    documented = bool(NETWORK_DOC_RE.search(text))
    for rel, t in net_files:
        hosts = set(URL_HOST_RE.findall(t))
        if documented:
            findings.append(finding("low", "network", rel, 0,
                                    "the script connects to the network — described in SKILL.md; check where it connects and what it sends"))
        else:
            findings.append(finding("high", "network-undocumented", rel, 0,
                                    "the script connects to the network, but SKILL.md does not say so"
                                    + (f" (hosts: {', '.join(sorted(hosts))})" if hosts else "")))

    findings += unpinned_dependencies(d)

    if not re.search(r"^```|przykład|example|wejście:|input:", all_md, re.I | re.M):
        findings.append(finding("low", "no-examples", "SKILL.md", 1,
                                "no example — concrete examples work better than a list of rules"))

    findings += suppressed
    worst = max((SEVERITY_ORDER[f["severity"]] for f in findings), default=0)
    return {"name": name, "path": str(d), "findings": findings, "worst": worst}


def unpinned_dependencies(d: Path) -> list[dict]:
    """SSS-9: requirements*.txt lines without `==` and package.json versions with a range (^ ~ * > < x latest)."""
    out = []
    for f in sorted(d.rglob("requirements*.txt")):
        loose = [ln.split("#")[0].strip() for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()]
        loose = [ln for ln in loose if ln and not ln.startswith("-") and "==" not in ln and " @ " not in ln]
        if loose:
            out.append(finding("medium", "unpinned-dependency", f.relative_to(d).as_posix(), 0,
                               "no exact version (==) for: " + ", ".join(loose[:10])))
    for f in sorted(d.rglob("package.json")):
        if "node_modules" in f.parts:
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            continue
        loose = [f"{k} {v}" for sec in ("dependencies", "devDependencies", "optionalDependencies")
                 for k, v in ((data.get(sec) or {}) if isinstance(data, dict) else {}).items()
                 if not re.fullmatch(r"\d+\.\d+\.\d+([-+][\w.]+)?", str(v))]
        if loose:
            out.append(finding("medium", "unpinned-dependency", f.relative_to(d).as_posix(), 0,
                               "no exact version for: " + ", ".join(loose[:10])))
    return out


# ── provenance (SSS-8) ────────────────────────────────────────────────────────────────────────────────────────────

def skill_files(d: Path) -> dict[str, bytes]:
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*"))
            if p.is_file() and not SKIP_PARTS & set(p.relative_to(d).parts)}


def fingerprint(d: Path) -> str:
    h = hashlib.sha256()
    for rel, data in skill_files(d).items():
        h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()


def load_origin(d: Path) -> dict | None:
    try:
        data = json.loads((d / ORIGIN_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def risky_line(line: str, is_script: bool) -> bool:
    if any(r.search(line) for r in (INJECTION_RE, CURL_SH_RE, HIDDEN_RE)):
        return True
    return is_script and any(r.search(line) for r in (NETWORK_RE, SECRET_RE, EXEC_RE))


def upstream_findings(d: Path, upstream: Path) -> list[dict]:
    out = []
    mine, theirs = skill_files(d), skill_files(upstream)
    for rel in sorted(set(mine) | set(theirs)):
        if rel == ORIGIN_FILE or mine.get(rel) == theirs.get(rel):
            continue
        if rel not in mine:
            out.append(finding("medium", "upstream-diff", rel, 0, "removed compared with the upstream copy"))
            continue
        new = mine[rel].decode("utf-8", errors="replace").splitlines()
        old = theirs.get(rel, b"").decode("utf-8", errors="replace").splitlines()
        added = [ln[1:] for ln in difflib.unified_diff(old, new, lineterm="", n=0)
                 if ln.startswith("+") and not ln.startswith("+++")]
        removed = sum(1 for ln in difflib.unified_diff(old, new, lineterm="", n=0)
                      if ln.startswith("-") and not ln.startswith("---"))
        is_script = Path(rel).suffix.lower() in SCRIPT_EXT
        what = ("added file, " if rel not in theirs else "") + f"+{len(added)}/-{removed} lines vs the upstream copy"
        bad = [ln.strip() for ln in added if risky_line(ln, is_script)]
        if bad:
            out.append(finding("high", "upstream-diff-risky", rel, 0,
                               f"{what}; the added lines connect, read secrets, execute or instruct: {bad[0][:120]}"))
        else:
            out.append(finding("medium", "upstream-diff", rel, 0, f"{what} — read the diff"))
    return out


def history_findings(d: Path) -> list[dict]:
    """A last commit by an author new to the skill (at least 3 earlier commits) that touches a script or SKILL.md."""
    def git(*args):
        try:
            return subprocess.run(["git", "-C", str(d), *args], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
    prefix = git("rev-parse", "--show-prefix")
    if prefix is None or prefix.returncode != 0:
        return []
    log = git("log", "--format=%x1e%ae%x1f%an", "--name-only", "--", ".")
    if log is None or log.returncode != 0:
        return []
    commits = []
    for rec in log.stdout.split("\x1e")[1:]:
        head, _, names = rec.partition("\n")
        email, _, author = head.partition("\x1f")
        files = [n.strip()[len(prefix.stdout.strip()):] for n in names.splitlines() if n.strip()]
        commits.append((email, author, files))
    if len(commits) < 4:
        return []
    email, author, files = commits[0]
    if email in {c[0] for c in commits[1:]}:
        return []
    touched = [f for f in files if f == "SKILL.md" or Path(f).suffix.lower() in SCRIPT_EXT]
    if not touched:
        return []
    return [finding("medium", "late-new-author", touched[0], 0,
                    f"the last commit is by {author} <{email}>, new to this skill after {len(commits) - 1} commits, and "
                    f"changes {', '.join(touched[:5])} — read `git show` of it")]


def shingles(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", split_frontmatter(text)[1].lower())
    return {tuple(words[i:i + 5]) for i in range(max(len(words) - 4, 1))}


def copy_findings(d: Path, known: Path) -> list[dict]:
    mine = shingles((d / "SKILL.md").read_text(encoding="utf-8", errors="replace"))
    own_name = fm_value(split_frontmatter((d / "SKILL.md").read_text(encoding="utf-8", errors="replace"))[0], "name")
    out = []
    for k in find_skills(known):
        if k.resolve() == d.resolve():
            continue
        text = (k / "SKILL.md").read_text(encoding="utf-8", errors="replace")
        if fm_value(split_frontmatter(text)[0], "name") == own_name and k.name == d.name:
            continue
        theirs = shingles(text)
        sim = len(mine & theirs) / max(len(mine | theirs), 1)
        if sim >= COPY_SIMILARITY:
            out.append(finding("medium", "copy-of", "SKILL.md", 0,
                               f"{sim:.0%} the same as the known skill {k.name} ({k}) under another name — a renamed or "
                               "altered copy? Compare them with diff"))
    return out


def provenance_findings(d: Path, upstream: Path | None, known: Path | None) -> list[dict]:
    out = []
    if not (d / ORIGIN_FILE).is_file():
        out.append(finding("high", "origin-missing", ORIGIN_FILE, 0,
                           "no skill-origin.json — record where the skill comes from: source, sha, license"))
    else:
        origin = load_origin(d)
        missing = [k for k in ORIGIN_FIELDS if not (origin or {}).get(k)]
        if origin is None:
            out.append(finding("high", "origin-missing", ORIGIN_FILE, 0, "skill-origin.json is not a JSON object"))
        elif missing:
            out.append(finding("medium", "origin-incomplete", ORIGIN_FILE, 0, "missing: " + ", ".join(missing)))
    if upstream is not None:
        out += upstream_findings(d, upstream)
    out += history_findings(d)
    if known is not None:
        out += copy_findings(d, known)
    return out


# ── the verdict (trust classes, SKILL_SECURITY.md) ────────────────────────────────────────────────────────────────

def load_registry(root: Path) -> dict:
    try:
        data = json.loads((root / REGISTRY).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record_verdict(root: Path, s: dict, d: Path, level: str, by: str) -> tuple[int, str]:
    counts = {k: sum(1 for f in s["findings"] if f["severity"] == k) for k in SEVERITY_ORDER}
    klass = "C" if counts["high"] else "B"
    if klass == "B" and level != "provenance":
        return 2, ("✗ class B needs the provenance level: run again with --level provenance (and --upstream <a local copy "
                   "of the original> when you have one)")
    origin = load_origin(d) or {}
    reg = load_registry(root)
    reg[s["name"]] = {"class": klass, "fingerprint": fingerprint(d), "level": level, "by": by,
                      "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "findings": counts,
                      "origin": {k: origin.get(k) for k in ORIGIN_FIELDS if origin.get(k)}}
    (root / REGISTRY).parent.mkdir(parents=True, exist_ok=True)
    (root / REGISTRY).write_text(json.dumps(reg, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if klass == "C":
        return 2, f"✗ {s['name']}: class C recorded ({counts['high']} high) — not to be used in the project"
    return 0, (f"✓ {s['name']}: class B recorded by {by} ({counts['medium']} medium, {counts['low']} low findings "
               "accepted) — a change to its files voids the verdict")


def verify(root: Path, d: Path) -> tuple[bool, str]:
    text = (d / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    name = fm_value(split_frontmatter(text)[0], "name") or d.name
    rec = load_registry(root).get(name)
    if not isinstance(rec, dict):
        return False, f"{name}: no verdict — audit it: skill_audit.py {d} --level provenance --record --by human:<id>"
    if rec.get("fingerprint") != fingerprint(d):
        return False, f"{name}: the skill changed since the verdict of {rec.get('at', '?')} — audit it again"
    if rec.get("class") != "B":
        return False, f"{name}: class {rec.get('class')} — not to be used in the project"
    return True, f"{name}: class B ({rec.get('by')}, {rec.get('at')})"


def foreign_findings(root: Path, d: Path) -> list[dict]:
    """A foreign skill (with skill-origin.json) without a current class B verdict in <root>/.claude/skill-security.json:
    one high finding — the installer and `tf update` refuse it (SA3). An own skill (no skill-origin.json): nothing."""
    if not (d / ORIGIN_FILE).is_file():
        return []
    ok, msg = verify(root, d)
    if ok:
        return []
    return [finding("high", "foreign-unverified", ORIGIN_FILE, 0,
                    f"a foreign skill needs a current class B verdict in this project: {msg}")]


def find_skills(path: Path) -> list[Path]:
    if (path / "SKILL.md").is_file():
        return [path]
    return sorted({p.parent for p in path.glob("*/SKILL.md")} | {p.parent for p in path.glob("*/*/SKILL.md")}
                  | {p.parent for p in path.glob("*/*/*/SKILL.md")})


def foreign_groups(paths: list[Path]) -> dict[str, list[Path]]:
    """Foreign skill directories (with skill-origin.json) under the given skills directories, by directory name.
    The plugin layout keeps one skill twice: the whole of it in .tf/plugin/skills/<x>/ and a copy of its scripts
    (without SKILL.md) in .claude/skills/<x>/ — both belong to one verdict (A7, review 2026-12-12)."""
    groups: dict[str, list[Path]] = {}
    for path in paths:
        found = {d for d in find_skills(path) if (d / ORIGIN_FILE).is_file()}
        found |= {p.parent for p in path.glob(f"*/{ORIGIN_FILE}")}
        for d in sorted(found):
            groups.setdefault(d.name, []).append(d)
    return groups


def verify_group(root: Path, name: str, dirs: list[Path]) -> tuple[bool, str]:
    """The directory with SKILL.md is verified against its verdict; every file of the other directories must equal the
    file of the verified one (a copy changed after the verdict, or a file it does not have, does not verify)."""
    full = [d for d in dirs if (d / "SKILL.md").is_file()]
    if not full:
        return False, f"{name}: a foreign skill without SKILL.md (no whole skill to verify): {', '.join(map(str, dirs))}"
    ok, msg = verify(root, full[0])
    if not ok:
        return ok, msg
    ref = skill_files(full[0])
    for d in [x for x in dirs if x != full[0]]:
        for rel, data in skill_files(d).items():
            if ref.get(rel) != data:
                why = "differs from" if rel in ref else "is not in"
                return False, f"{name}: {d / rel} {why} the verified skill {full[0]} — audit it again"
    return True, msg


def stray_files(skills_dir: Path) -> list[str]:
    """Files under a pack's skills/ that no audited skill directory holds (a shared script, a skill nested deeper than
    find_skills looks): nothing audits them, yet the installer copies them (A5, review 2026-12-12)."""
    skills = find_skills(skills_dir)
    return [p.relative_to(skills_dir).as_posix() for p in sorted(skills_dir.rglob("*"))
            if p.is_file() and not any(d == p.parent or d in p.parents for d in skills)]


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(add_help=False, allow_abbrev=False)   # `--rec` must not slip past the ask rule for --record
    ap.add_argument("path", nargs="?")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--level", choices=("static", "provenance"), default="static")
    ap.add_argument("--upstream")
    ap.add_argument("--known")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--by")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--verify-all", dest="verify_all", action="append")
    ap.add_argument("-h", "--help", action="store_true")
    a, _ = ap.parse_known_args(argv[1:])
    root = Path.cwd()
    if a.help or not (a.path or a.verify_all):
        print(__doc__)
        return 2
    if a.verify_all:
        groups = foreign_groups([Path(x).expanduser() for x in a.verify_all])
        bad = [msg for ok, msg in (verify_group(root, name, dirs) for name, dirs in groups.items()) if not ok]
        for msg in bad:
            print(f"✗ {msg}")
        print(f"{'✓' if not bad else '✗'} foreign skills (with {ORIGIN_FILE}): {len(groups)}, without a current "
              f"class B verdict: {len(bad)}")
        return 2 if bad else 0
    path = Path(a.path).expanduser()
    if a.verify:
        ok, msg = verify(root, path)
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 2
    if a.record and not (a.by and HUMAN_RE.fullmatch(a.by)):
        print("✗ a verdict is a human's decision after reading the skill: --by human:<id>")
        return 2
    skills = []
    for d in find_skills(path):
        s = audit_skill(d, True if a.level == "provenance" else None)
        if a.level == "provenance":
            s["findings"] += provenance_findings(d, Path(a.upstream).expanduser() if a.upstream else None,
                                                 Path(a.known).expanduser() if a.known else None)
            s["worst"] = max((SEVERITY_ORDER[f["severity"]] for f in s["findings"]), default=0)
        s["level"] = a.level
        skills.append(s)
    worst = max((s["worst"] for s in skills), default=0)
    code = 2 if worst >= 3 else 1 if worst == 2 or (a.strict and worst == 1) else 0
    if a.json and not a.record:
        print(json.dumps({"skills": skills, "exit": code}, ensure_ascii=False, indent=1))
        return code
    if not skills:
        print(f"No SKILL.md found in {path}")
        return 2
    counts = {"high": 0, "medium": 0, "low": 0}
    for s in skills:
        for f in s["findings"]:
            counts[f["severity"]] += 1
    for s in skills:
        if not s["findings"]:
            continue
        print(f"━━ {s['name']}" + (f" — level {a.level}" if a.level != "static" else ""))
        for f in sorted(s["findings"], key=lambda f: -SEVERITY_ORDER[f["severity"]]):
            mark = {"high": "✗", "medium": "⚠", "low": "·"}[f["severity"]]
            loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            req = f" {f['sss']}" if f.get("sss") else ""
            print(f"  {mark} [{f['severity']}]{req} {f['code']} — {loc}: {f['message']}")
    print(f"\nSkills: {len(skills)} · high severity: {counts['high']} · medium: {counts['medium']} · low: {counts['low']}")
    print("An automatic audit does not replace reading SKILL.md and every script (Anthropic advice for skills "
          "from untrusted sources). The standard: .tf/factory/SKILL_SECURITY.md")
    if a.record:
        if len(skills) != 1:
            print("✗ record a verdict for one skill directory at a time")
            return 2
        rc, msg = record_verdict(root, skills[0], find_skills(path)[0], a.level, a.by)
        print(msg)
        return rc
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))

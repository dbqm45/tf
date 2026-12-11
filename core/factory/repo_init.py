#!/usr/bin/env python3
"""
tf init — learn the project once and write what was learned into `.claude/`, in one copy (no mirrors elsewhere).

  tf init                    # recognize, show the proposal, ask (without a terminal: the proposal only)
  tf init --yes              # write without asking
  tf init --yes --verify     # after writing, run the verification once
  tf init --dry-run          # proposal only, writes nothing
  tf init --json             # what was recognized, for scripts; writes nothing
  tf init --sources          # ask again where the standards are (in a terminal)
  tf init --refresh          # only the repository knowledge, no question, no onboarding files (session start, tf learn)

One pass: the `.tf/` skeleton (analyze.py), the project's commands and readiness (onboard.py), the stack and versions
(the detect_stack hook), the output of installed add-ons that declare `provides.knowledge` (their `learn` runs first).
What it writes — the repository knowledge, which a factory update never removes (not in the install manifest):

  .claude/rules/repo/index.md        ≤ 15 lines without `paths`: Claude Code loads it in every session, like CLAUDE.md
  .claude/skills/repo-stack/SKILL.md  versions of the languages and frameworks (+ documentation: knowledge.docs)
  .claude/skills/repo-recipes/…       from an add-on (knowledge.recipes): exemplar files and tests
  .claude/skills/repo-ui/…            from an add-on (knowledge.ui): UI building blocks and styles
  .claude/skills/repo-standards/…     where the standards are: configs, ADR, documents, skills, wiki pages
                                      (an index — asked once "Where are this project's standards?",
                                      the answer in .claude/repo/sources.yaml; pages are never fetched)
  .claude/repo/knowledge.json         the facts, and the checksum of every file written above
  .claude/repo/readiness.md           the readiness report

and, as `tf onboard` did (now its alias), with consent: verify.sh, .claude/quality-gate.json, the operations card, the
version cooldown and the commands in the instructions file. A file of the repository knowledge the human changed since
`tf init` wrote it is kept, and the run says so; a file no longer produced is removed when unchanged. The prefix `repo-`
belongs to the project: the factory ships no skill with it. Git: a private install keeps the knowledge local
(.git/info/exclude), a shared one commits it. Standard library + PyYAML (through the add-ons); no network of its own.
Exit code (as tf onboard): 0 — a test command exists; 1 — none (the factory cannot check changes) or --verify is red;
2 — invocation error; --refresh: always 0. Each step is announced on stderr ("→ Collecting stack and versions…").
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import onboard  # noqa: E402
from knowledge import sources as std  # noqa: E402

CONTRACT = 1
INDEX = ".claude/rules/repo/index.md"
KNOWLEDGE = ".claude/repo/knowledge.json"
READINESS = ".claude/repo/readiness.md"
EXCLUDE = (".claude/skills/repo-*/", ".claude/rules/repo/", ".claude/repo/")
PREFIX = "repo-"
INDEX_LINES = 15
FLAGS = {"--yes", "--dry-run", "--json", "--verify", "--refresh", "--sources", "-h", "--help"}

KNOWLEDGE_KINDS = ("docs", "recipes", "ui")   # `provides.knowledge` kinds an add-on may feed (contract 1)


# ───────────── recognition ─────────────

def step(text: str) -> None:
    """What tf init is doing now, for the human watching (stderr: stdout stays the proposal or the JSON)."""
    print(f"→ {text}…", file=sys.stderr, flush=True)


def _module(path: Path, name: str):
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(mod)
    except Exception:  # noqa: BLE001 — a broken hook does not stop init; the stack is then simply unknown
        return None
    return mod


def stack(root: Path) -> list[dict]:
    """Technologies and versions from the detect_stack hook installed next to this engine (the same registry)."""
    hooks = HERE.parents[1] / ".claude" / "hooks"
    mod = _module(hooks / "detect_stack.py", "tf_detect_stack") \
        or _module(HERE.parent / "plugin" / "hooks" / "detect_stack.py", "tf_detect_stack")
    if mod is None:
        return []
    try:
        found = mod.analyze(root).get("technologies") or []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for f in found:
        v = mod.parse_version(f.get("project_version"))
        out.append({"technology": f["technology"], "version": mod.fmt(v) if v else None,
                    "spec": f.get("project_version"), "source": f.get("source", ""), "skill": f.get("skill")})
    return out


def addon_outputs(root: Path) -> dict:
    """Kind → file, from each installed add-on's `provides.knowledge` (the core knows no add-on by name); first wins."""
    try:
        import addons
    except Exception:  # noqa: BLE001 — no PyYAML: no add-on output
        return {}
    out = {}
    for a in addons.installed(root):
        given = (a["meta"].get("provides") or {}).get("knowledge") if a.get("ok") else None
        for kind, rel in (given.items() if isinstance(given, dict) else []):
            path = (a["dir"] / str(rel)).resolve()
            if kind in KNOWLEDGE_KINDS and kind not in out and path.is_file() and path.is_relative_to(a["dir"].resolve()):
                out[kind] = path.relative_to(root.resolve()).as_posix()
    return out


def recognize(root: Path, quiet: bool = False) -> dict:
    say = (lambda _t: None) if quiet else step
    say("Collecting commands and readiness (test, lint, types, build, CI, lockfile)")
    det = onboard.detect(root)
    verify = onboard.uses_verify(root, det)
    say("Collecting stack and versions")
    found = stack(root)
    say("Finding standards sources (tool configs, ADR, documents, skills, wiki links)")
    found_sources = std.resolve(root, std.discover(root), std.load(root))
    say("Checking installed add-ons for project knowledge")
    given = addon_outputs(root)
    return {"contract": CONTRACT, "generated": dt.date.today().isoformat(), "families": det["families"],
            "commands": det["commands"], "verification": onboard.VERIFY if verify else None,
            "facts": det["facts"], "missing": det["missing"], "verdict": det["verdict"],
            "stack": found, "sources": found_sources, "addons": given, "_det": det, "_verify": verify}


# ───────────── rendering ─────────────

def _skill(name: str, description: str, body: list[str]) -> str:
    return "\n".join(["---", f"name: {name}", f"description: {description}", "---", "", *body, ""])


def _stack_line(k: dict) -> str:
    return ", ".join(f"{s['technology']} {s['version']}" if s["version"] else s["technology"] for s in k["stack"])


def skills(k: dict) -> dict[str, str]:
    """Skill name → SKILL.md. Each says where its facts come from; only what was recognized gets a skill."""
    out = {}
    rows = [f"| {s['technology']} | {s['version'] or '?'} | {s['source']} |" for s in k["stack"]]
    families = ", ".join(k["families"]) or "not recognized"
    body = [f"# Stack of this repository (tf init, {k['generated']})", "",
            "Use the versions below, not the latest you know: API, configuration and syntax differ between versions.", "",
            f"Ecosystems: {families}.", ""]
    body += (["| Technology | Version | From |", "|---|---|---|", *rows, ""] if rows
             else ["No technology from the factory's registry was recognized (python3 .claude/hooks/detect_stack.py).", ""])
    if "docs" in k["addons"]:
        body += [f"Documentation of these versions: `{k['addons']['docs']}` — read the entry before you use an API "
                 "from memory.", ""]
    body += ["Refresh: `tf init --refresh` (also at session start). The facts: `.claude/repo/knowledge.json`."]
    out["repo-stack"] = _skill("repo-stack",
                               "Use when you need the exact versions of this repository's languages, frameworks and "
                               "packages, or their documentation — before writing code against an API or configuration "
                               "whose shape depends on the version. Not for general language questions.", body)
    if "recipes" in k["addons"]:
        out["repo-recipes"] = _skill(
            "repo-recipes",
            "Use before adding or changing a module, endpoint, component or test in this repository: how such changes "
            "are made here, with the exemplar file and test to follow. Not for code outside this repository.",
            ["# How changes are made in this repository", "",
             f"Read `{k['addons']['recipes']}`: for each kind of change the exemplar file and its test. Follow the "
             "exemplar's structure, naming and test style instead of a generic pattern.", "",
             "Generated by `tf init` from an add-on's output (`provides.knowledge.recipes`)."])
    if "ui" in k["addons"]:
        out["repo-ui"] = _skill(
            "repo-ui",
            "Use when building or changing user interface in this repository: the existing components, design tokens "
            "and styling approach to reuse before creating new ones. Not for back-end work.",
            ["# UI building blocks of this repository", "",
             f"Read `{k['addons']['ui']}` before you create a component or a style: reuse what is listed there; "
             "a new building block only when nothing there fits.", "",
             "Generated by `tf init` from an add-on's output (`provides.knowledge.ui`)."])
    if k["sources"]:
        out["repo-standards"] = _skill(
            "repo-standards",
            "Use before writing or reviewing code in this repository: where its standards are — tool configs, "
            "architecture decisions, documents, team skills and wiki pages — so you open the one your change touches. "
            "Not for rules every repository shares.", std.render(k["sources"]))
    return out


def index(k: dict, names: list[str]) -> str:
    """The always-loaded summary: ≤ 15 lines, no frontmatter (a rule without `paths` is loaded in every session)."""
    lines = [f"# This repository (tf init, {k['generated']})", ""]
    if k["stack"]:
        lines.append(f"- Stack: {_stack_line(k)}.")
    elif k["families"]:
        lines.append(f"- Ecosystems: {', '.join(k['families'])}.")
    if k["verification"]:
        lines.append(f"- Verification: `{k['verification']}`.")
    cmds = [f"{onboard.LABELS[c]} `{k['commands'][c]['command']}`" for c in onboard.KINDS if c in k["commands"]]
    if cmds:
        lines.append("- Commands: " + " · ".join(cmds) + ".")
    else:
        lines.append("- No test command recognized: the factory cannot check changes (see `.claude/repo/readiness.md`).")
    if k["verdict"] != "ready":
        lines.append(f"- Readiness: {k['verdict']} — `.claude/repo/readiness.md`.")
    lines.append(f"- Standards: {std.summary(k['sources'])} — skill `repo-standards`; open only what your task touches."
                 if k["sources"] else "- Standards: none found — point to them with `tf init --sources`.")
    lines.append("- Skills about this repository: " + ", ".join(f"`{n}`" for n in names) + ".")
    lines.append("- Refresh: `tf init --refresh`; a file you change here is kept on the next run.")
    return "\n".join(lines[:INDEX_LINES]) + "\n"


def render(k: dict) -> dict[str, str]:
    """Relative path → content of every repository-knowledge file except knowledge.json."""
    sk = skills(k)
    files = {f".claude/skills/{n}/SKILL.md": text for n, text in sk.items()}
    files[INDEX] = index(k, sorted(sk))
    files[READINESS] = onboard.report(k["_det"], k["_verify"])
    return files


# ───────────── writing ─────────────

def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _previous(root: Path) -> dict:
    try:
        return json.loads((root / KNOWLEDGE).read_text(encoding="utf-8")).get("files") or {}
    except (OSError, ValueError):
        return {}


def plan(root: Path, files: dict[str, str]) -> dict:
    """What to write, keep (changed by the human) and remove (no longer produced, unchanged)."""
    prev = _previous(root)
    write, kept, remove = {}, [], []
    for rel, text in files.items():
        p = root / rel
        same = p.is_file() and p.read_bytes() == text.encode("utf-8")
        if p.is_file() and not same and _sha(p.read_bytes()) != prev.get(rel):
            kept.append(rel)             # changed by hand (or written by hand before the first tf init)
        elif not same:
            write[rel] = text
    for rel, digest in prev.items():
        p = root / rel
        if rel not in files and p.is_file():
            (remove if _sha(p.read_bytes()) == digest else kept).append(rel)
    return {"write": write, "kept": kept, "remove": remove, "prev": prev}


def apply(root: Path, k: dict, files: dict[str, str], p: dict) -> None:
    for rel, text in p["write"].items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text.encode("utf-8"))
    for rel in p["remove"]:
        f = root / rel
        f.unlink(missing_ok=True)
        if f.parent.name.startswith(PREFIX) and f.parent.is_dir() and not any(f.parent.iterdir()):
            f.parent.rmdir()
    sums = {}
    for rel in files:
        if rel in p["kept"]:
            if rel in p["prev"]:         # still the checksum tf init wrote: a later run keeps seeing the change
                sums[rel] = p["prev"][rel]
        elif (root / rel).is_file():
            sums[rel] = _sha((root / rel).read_bytes())
    sums.update({rel: p["prev"][rel] for rel in p["kept"] if rel not in files and rel in p["prev"]})
    data = {key: v for key, v in k.items() if not key.startswith("_")}
    data["files"] = dict(sorted(sums.items()))
    (root / KNOWLEDGE).parent.mkdir(parents=True, exist_ok=True)
    (root / KNOWLEDGE).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def exclude(root: Path) -> None:
    """A private install keeps the repository knowledge local, like the rest of the factory; a shared one commits it."""
    if onboard._json(root / ".claude" / "factory-manifest.json").get("mode", "private") != "private":
        return
    code, path = onboard._git(root, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude")
    if code != 0 or not path:
        return
    target = Path(path)
    have = onboard._read(target).splitlines()
    new = [ln for ln in EXCLUDE if ln not in have]
    if new:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:
            f.write(("" if not have or have[-1] == "" else "\n") + "\n".join(new) + "\n")


def describe(p: dict) -> list[str]:
    say = [f"• {rel}" + (" (update)" if rel in p["prev"] else "") for rel in sorted(p["write"])]
    say += [f"• {rel} — kept: changed by hand (to regenerate it: delete it)" for rel in p["kept"]]
    say += [f"• {rel} — removed: no longer recognized" for rel in p["remove"]]
    return say


def learn_addons(root: Path) -> None:
    """The installed add-ons' `learn`: their output (`provides.knowledge`) feeds the repo-* skills."""
    try:
        import addons
    except Exception:  # noqa: BLE001 — no PyYAML or a broken engine file: init goes on without the add-ons
        return
    names = [a["name"] for a in addons.installed(root) if a.get("ok") and (a["meta"].get("provides") or {}).get("learn")]
    if names:
        step(f"Learning with add-ons: {', '.join(names)} (may read the network or leave work for the session)")
        addons.learn(root, None)
        addons.sync(root, quiet=True)


def skeleton(root: Path) -> None:
    try:
        import analyze
    except Exception:  # noqa: BLE001
        return
    step("Preparing .tf/ for the factory's results")
    with contextlib.redirect_stdout(io.StringIO()):   # the listing of .tf/ would bury the proposal
        analyze.cmd_init(root)


# ───────────── command ─────────────

def ask_sources(root: Path, k: dict) -> dict:
    """One question, with what the script found; the answer is kept, so the next tf init does not ask."""
    found = std.resolve(root, std.discover(root), None)
    print("\nWhere are this project's standards? Found:")
    print("\n".join(std.listing(found)) or "  (nothing found)")
    print("Add more (paths, URLs, skill names), -N to drop item N, Enter to accept:")
    try:
        answer = input("> ")
    except EOFError:
        answer = ""
    add, drop = std.parse_answer(answer, found)
    std.save(root, add, drop)
    return {**k, "sources": std.resolve(root, found, std.load(root))}


def refresh(root: Path) -> int:
    k = recognize(root)
    files = render(k)
    p = plan(root, files)
    step("Writing repository knowledge (.claude/rules/repo/, .claude/skills/repo-*, .claude/repo/)")
    apply(root, k, files, p)
    exclude(root)
    changed = len(p["write"]) + len(p["remove"])
    print(f"✓ repository knowledge: {changed} file(s) changed" + (f", {len(p['kept'])} kept" if p["kept"] else ""))
    for line in describe({**p, "write": {}}):
        print("  " + line)
    return 0


def main(argv: list[str]) -> int:
    flags = set(argv[1:])
    unknown = flags - FLAGS
    if unknown or flags & {"-h", "--help"}:
        print(__doc__)
        return 2 if unknown else 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    if "--refresh" in flags:
        return refresh(root)
    k = recognize(root)
    code = 1 if k["verdict"] == "no-tests" else 0
    if not flags & {"--json", "--dry-run"}:
        skeleton(root)                     # as tf init always did: the .tf/ skeleton needs no question
    if "--json" in flags:
        print(json.dumps({key: v for key, v in k.items() if not key.startswith("_")}, ensure_ascii=False, indent=2))
        return code
    print(onboard.report(k["_det"], k["_verify"]))
    interactive = os.environ.get("TF_INIT_ASK") == "1" or sys.stdin.isatty()
    if interactive and not flags & {"--yes", "--dry-run"} and ("--sources" in flags or std.load(root) is None):
        k = ask_sources(root, k)
    say, onboard_files = onboard.proposal(root, k["_det"])
    onboard_files.pop(root / ".tf" / "reports" / "readiness.md", None)
    say = [s for s in say if "readiness.md" not in s]
    files = render(k)
    p = plan(root, files)
    print("To write — the project's setup:\n" + "\n".join(say))
    print("To write — what was learned about the repository (kept by factory updates):\n"
          + "\n".join(describe(p) + [f"• {KNOWLEDGE}"]))
    if "--dry-run" in flags:
        print("\n--dry-run: nothing was written.")
        return code
    if "--yes" not in flags:
        if not interactive:
            print("\nNothing was written. To write without asking: tf init --yes")
            return code
        if input("\nWrite? [Y/n] ").strip().lower() in ("n", "nie", "no"):
            print("Nothing was written.")
            return code
    step("Writing project setup (verify.sh, quality gate, operations card, version cooldown)")
    for path, text in onboard_files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        if path.name == "verify.sh":
            path.chmod(0o755)
    cooldown = onboard.cooldown_fix(root)
    if cooldown:
        print("✓ The package manager's version cooldown (7 days, N10): " + "; ".join(cooldown))
    learn_addons(root)
    k = recognize(root, quiet=True)        # again: the add-ons' learn may have produced new output
    files = render(k)
    p = plan(root, files)
    step("Writing repository knowledge (.claude/rules/repo/, .claude/skills/repo-*, .claude/repo/)")
    apply(root, k, files, p)
    exclude(root)
    print("\n✓ Written. Check the state: tf doctor")
    for line in describe({**p, "write": {}}):
        print("  " + line)
    note = onboard.settle_files(root)
    if note:
        print(note)
    if "--verify" in flags:
        command = onboard._json(root / ".claude" / "quality-gate.json").get("command")
        if not command:
            print("⚠ Nothing to run: the quality gate has no command.")
            return 1
        command = command if isinstance(command, str) else " ".join(map(str, command))
        step(f"Running the verification once: {command}")
        ok, tail = onboard.run_verify(root, command)
        print(f"✓ Verification passes: `{command}`." if ok
              else f"✗ Verification does not pass: `{command}`. Fix it before the first task.\n--- output ---\n{tail}")
        return code if ok else 1
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

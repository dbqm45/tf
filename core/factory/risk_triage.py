#!/usr/bin/env python3
"""Change risk triage (B1b): what in this branch a human must see.

  python3 .tf/factory/risk_triage.py                 # diff against origin/main (or main/master)
  python3 .tf/factory/risk_triage.py --base develop
  python3 .tf/factory/risk_triage.py --md            # section for the PR description
  python3 .tf/factory/risk_triage.py --json
  tf risk [options]

Deterministic, no model: changed files and lines of the `base...HEAD` diff → a level and a list with the file and reason.
- high: authentication and permissions, payments and billing, database schema and migrations, deployment and secrets
  (CI, IaC, Dockerfile, .env), weakened tests (removed assertions, `skip`, removed test files), changed
  specifications and acceptance criteria;
- low: documentation only or dependency manifests and lockfiles only;
- medium: the rest — green tests and an independent reviewer's review; the list also shows missing evidence
  (a new module without an ADR).
How to read (`guide`): the changed files in reading order (contract and specification, tests, code, configuration,
documentation; in a group the largest change first) and 2-3 places to look at closely (high risk items, then the
largest code changes).
`--rigor <files>` (run_state.py plan, plan point 15): the plan's files in auth, payments, schema or a service contract
(`.proto`, `openapi*`, `contracts/`, `schemas/`) → a proposal of one property test for an invariant, with the
property-test library found in the manifests (Hypothesis, fast-check, jqwik, proptest, rapid…) or, without one, edge cases.
The result is advisory (does not block the merge) — it says what a human must review. Files of the categories in
`owner_gate` (default: schema, auth) list their owners from CODEOWNERS (`owners`; an empty list: no owner); in Auto
`run_state.py close` stops before the PR until a human records the consent (`run_state.py area-approve`). Rules: `autonomy.triage`
in `.tf/factory/config.yaml`, overrides and new categories in `.tf/config/config.yaml`.
"""
from __future__ import annotations

import os
import sys

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")  # child processes (build.py, tests, hooks) also write and read UTF-8

sys.dont_write_bytecode = True   # the engine in .tf/factory/ without __pycache__ (like node_modules — code only)
import argparse
import copy
import importlib.util
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent

DEFAULT_RULES: dict = {
    "high": {
        "auth": [r"(^|[/_.-])(auth\w*|login|logout|permissions?|rbac|abac|acl|oauth\w*|jwt|passwords?|credentials?|"
                 r"security)([/_.-]|$)"],
        "payments": [r"(^|[/_.-])(payments?|billing|invoices?|refunds?|checkout|stripe|ledger|wallets?|payouts?)"
                     r"([/_.-]|$)"],
        "schema": [r"(^|/)(migrations?|alembic|flyway|liquibase|db/migrate)/", r"\.sql$",
                   r"(^|/)schema\.(prisma|graphql|sql|rb)$"],
        "deploy": [r"^\.github/workflows/", r"(^|/)\.gitlab-ci\.ya?ml$", r"(^|/)Jenkinsfile$", r"(^|/)Dockerfile",
                   r"(^|/)docker-compose[^/]*\.ya?ml$", r"\.tf$", r"(^|/)(terraform|helm|k8s|kubernetes|infra)/",
                   r"(^|/)\.env($|\.)", r"(^|/)secrets?/"],
        "spec": [r"\.feature$", r"(^|/)(acceptance|requirements?|wymagania|kryteria)[^/]*", r"(^|/)SPEC\.md$"],
    },
    "low_docs": [r"\.(md|txt|rst|adoc)$", r"^docs/", r"(^|/)LICENSE[^/]*$"],
    "low_deps": [r"(^|/)(package\.json|package-lock\.json|pnpm-lock\.yaml|yarn\.lock|requirements[^/]*\.txt|"
                 r"poetry\.lock|pyproject\.toml|Pipfile(\.lock)?|uv\.lock|go\.(mod|sum)|Cargo\.(toml|lock)|"
                 r"pom\.xml|build\.gradle(\.kts)?|gradle\.lockfile|Gemfile(\.lock)?|composer\.(json|lock))$"],
    "test_files": [r"(^|/)(tests?|__tests__|spec)/", r"(^|/)test_[^/]*\.py$", r"_test\.(py|go)$",
                   r"\.(test|spec)\.[cm]?[jt]sx?$", r"Tests?\.(java|kt|cs)$"],
    "assert_lines": r"\b(assert\w*|expect\s*\(|should\b|verify\s*\()",
    # a marker at the start of a code line (decorator, call) — not a string with such text in test data
    "skip_lines": r"^\s*(@pytest\.mark\.(skip|xfail)|pytest\.skip\(|@unittest\.skip|@Disabled|@Ignore|\[Fact\(Skip|"
                  r"t\.Skip\(|(it|describe|test)\.skip\(|x(it|describe|test)\()",
    "adr": [r"(^|/)(adr|ADR|decisions)/", r"(^|/)ADR-?\d+"],
    "new_module_skip": [r"^\.", r"^(docs|tests?|__tests__|migrations?|scripts)/"],
    # the area gate (plan 2026-12-12): files of these categories need their owner's consent before the PR in Auto
    # (`run_state.py close`); the owners come from CODEOWNERS
    "owner_gate": ["schema", "auth"],
}
CODEOWNERS_FILES = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")

LABELS = {"auth": "authentication or permissions", "payments": "payments or billing",
          "schema": "the database schema or a migration", "deploy": "deployment, CI, infrastructure or secrets",
          "spec": "the specification or acceptance criteria", "tests-weakened": "weakened tests",
          "evidence-adr": "a new module without an ADR"}
LEVEL_EN = {"high": "high", "medium": "medium", "low": "low"}


def _packs():
    spec = importlib.util.spec_from_file_location("tf_packs_risk", HERE / "packs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_rules(repo: Path) -> dict:
    """Default rules + `autonomy.triage` from the engine, the company pack (`org_defaults`), the team (`team_defaults`) and the project."""
    rules = copy.deepcopy(DEFAULT_RULES)
    try:
        layers = _packs().config_layers(repo)   # engine ← company ← team ← project ← person
    except Exception:   # without packs.py (e.g. the script alone) — default rules only
        return rules
    for _label, data in layers:
        over = ((data or {}).get("autonomy") or {}).get("triage") or {}
        rules = _merge(rules, over)
    return rules


def _git(repo: Path, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"git {' '.join(args)}: exit code {r.returncode}")
    return r.stdout


def default_base(repo: Path) -> str:
    for ref in ("origin/main", "origin/master", "main", "master"):
        if subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", ref], capture_output=True).returncode == 0:
            return ref
    return "HEAD~1"


def _any(patterns, path: str) -> bool:
    return any(re.search(p, path) for p in patterns)


def _changed(repo: Path, base: str) -> list[tuple[str, str]]:
    out = []
    for line in _git(repo, "diff", "--name-status", "-M", f"{base}...HEAD").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            out.append((parts[0][0], parts[-1]))
    return out


def _lines(repo: Path, base: str, path: str) -> tuple[list[str], list[str]]:
    added, removed = [], []
    for line in _git(repo, "diff", "-U0", f"{base}...HEAD", "--", path).splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:])
    return added, removed


def _owner_pattern(pat: str) -> re.Pattern:
    """A CODEOWNERS pattern (gitignore-like) → a regular expression over a repository path."""
    anchored = pat.startswith("/") or "/" in pat.rstrip("/")
    body = pat.strip("/")
    rx = ""
    i = 0
    while i < len(body):
        if body.startswith("**/", i):
            rx += "(?:.*/)?"
            i += 3
        elif body.startswith("**", i):
            rx += ".*"
            i += 2
        elif body[i] == "*":
            rx += "[^/]*"
            i += 1
        elif body[i] == "?":
            rx += "[^/]"
            i += 1
        else:
            rx += re.escape(body[i])
            i += 1
    return re.compile(("^" if anchored else "^(?:.*/)?") + rx + "(?:/.*)?$")


def codeowners(repo: Path) -> list[tuple[re.Pattern, list[str]]]:
    """The rules of the first CODEOWNERS file found (GitHub's order); empty without one."""
    for name in CODEOWNERS_FILES:
        f = repo / name
        if f.is_file():
            out = []
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split("#", 1)[0].split()
                if parts:
                    out.append((_owner_pattern(parts[0]), parts[1:]))
            return out
    return []


def owners_of(rules_co: list[tuple[re.Pattern, list[str]]], path: str) -> list[str]:
    """The owners of a path: the last matching CODEOWNERS line wins (an empty list: no owner)."""
    found: list[str] = []
    for rx, who in rules_co:
        if rx.match(path):
            found = who
    return list(found)


def triage(repo: Path, base: str | None = None, rules: dict | None = None) -> dict:
    rules = rules or DEFAULT_RULES
    base = base or default_base(repo)
    changed = _changed(repo, base)
    items: list[dict] = []
    for status, path in changed:
        for cat, pats in (rules.get("high") or {}).items():
            if _any(pats, path):
                items.append({"level": "high", "category": cat, "file": path,
                              "reason": LABELS.get(cat, cat) + (" (deleted)" if status == "D" else "")})
        if _any(rules["test_files"], path):
            if status == "D":
                items.append({"level": "high", "category": "tests-weakened", "file": path,
                              "reason": "a deleted test file"})
                continue
            added, removed = _lines(repo, base, path)
            a_re, s_re = re.compile(rules["assert_lines"]), re.compile(rules["skip_lines"])
            lost = sum(bool(a_re.search(x)) for x in removed) - sum(bool(a_re.search(x)) for x in added)
            if lost > 0:
                items.append({"level": "high", "category": "tests-weakened", "file": path,
                              "reason": f"assertions lost: {lost}"})
            if any(s_re.search(x) for x in added):
                items.append({"level": "high", "category": "tests-weakened", "file": path,
                              "reason": "an added test skip"})
    # D3: evidence — a new directory in code (module) without an ADR in the same change
    base_dirs = {str(Path(p).parent) for p in _git(repo, "ls-tree", "-r", "--name-only", base).splitlines()}
    has_adr = any(_any(rules["adr"], p) for _, p in changed)
    if not has_adr:
        new_dirs = sorted({str(Path(p).parent) for s, p in changed if s == "A" and str(Path(p).parent) not in base_dirs
                           and str(Path(p).parent) != "." and not _any(rules["new_module_skip"], p)
                           and not _any(rules["low_docs"], p) and not _any(rules["test_files"], p)})
        for d in new_dirs:
            items.append({"level": "medium", "category": "evidence-adr", "file": d + "/",
                          "reason": "a new module without an ADR (is it an architecture decision?)"})
    files = [p for _, p in changed]
    if any(i["level"] == "high" for i in items):
        level = "high"
    elif files and not items and (all(_any(rules["low_docs"], p) for p in files)
                                  or all(_any(rules["low_deps"], p) for p in files)):
        level = "low"
    else:
        level = "medium"
    gate = set(rules.get("owner_gate") or [])
    co = codeowners(repo) if gate else []
    owners, seen = [], set()
    for i in items:
        if i["category"] in gate and i["file"] not in seen:
            seen.add(i["file"])
            owners.append({"file": i["file"], "category": i["category"], "owners": owners_of(co, i["file"])})
    return {"base": base, "level": level, "files": files, "items": items, "owners": owners,
            "guide": reading_guide(repo, base, files, items, rules)}


GROUPS = (("contract", "the specification and contracts"), ("tests", "tests"), ("code", "code"),
          ("config", "configuration, CI and dependencies"), ("docs", "documentation"))
FOCUS_MAX = 3


def _sizes(repo: Path, base: str) -> dict[str, int]:
    """Changed lines (added + removed) per file; binary files 0."""
    out: dict[str, int] = {}
    for line in _git(repo, "diff", "--numstat", "-M", f"{base}...HEAD").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            n = sum(int(x) for x in parts[:2] if x.isdigit())
            path = parts[-1]
            if " => " in path:   # a rename: `dir/{old => new}` or `old => new`
                path = re.sub(r"\{[^{}]* => ([^{}]*)\}", r"\1", path)
                path = path.split(" => ")[-1].replace("//", "/")
            out[path] = n
    return out


def _group(path: str, rules: dict) -> str:
    high = rules.get("high") or {}
    if _any(high.get("spec") or [], path) or _any(BOUNDARY, path):
        return "contract"
    if _any(rules.get("test_files") or [], path):
        return "tests"
    if _any(high.get("deploy") or [], path) or _any(rules.get("low_deps") or [], path):
        return "config"
    if _any(rules.get("low_docs") or [], path):
        return "docs"
    return "code"


def reading_guide(repo: Path, base: str, files: list[str], items: list[dict], rules: dict) -> dict:
    """How to read the PR: file groups in reading order (contract, tests, code, config, docs; in a group the largest
    change first) and 2-3 places to look at closely (high risk items first — the gated areas, weakened tests, the rest —
    then the largest code changes)."""
    try:
        sizes = _sizes(repo, base)
    except RuntimeError:
        sizes = {}
    order = []
    for key, label in GROUPS:
        fs = sorted((f for f in files if _group(f, rules) == key), key=lambda f: (-sizes.get(f, 0), f))
        if fs:
            order.append({"group": key, "label": label, "files": fs})
    gate = set(rules.get("owner_gate") or [])
    rank = lambda i: 0 if i["category"] in gate else 1 if i["category"] == "tests-weakened" else 2
    focus, seen = [], set()
    for i in sorted((i for i in items if i["level"] == "high"), key=rank):
        if i["file"] not in seen and len(focus) < FOCUS_MAX:
            seen.add(i["file"])
            focus.append({"file": i["file"], "reason": i["reason"]})
    code = sorted((f for f in files if _group(f, rules) == "code" and f not in seen and sizes.get(f, 0) > 0),
                  key=lambda f: (-sizes[f], f))
    want = min(FOCUS_MAX, max(2, len(focus)))
    for f in code:
        if len(focus) >= want:
            break
        focus.append({"file": f, "reason": f"the largest code change: {sizes[f]} lines"})
    return {"order": order, "focus": focus}


RIGOR_AREAS = ("auth", "payments", "schema")      # high-consequence areas where one property test pays (plan point 15)
BOUNDARY = [r"\.proto$", r"(^|/)openapi[^/]*\.(ya?ml|json)$", r"(^|/)(contracts?|schemas?)/"]
PROPERTY_LIBS = (("hypothesis", ("pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.cfg", "Pipfile")),
                 ("fast-check", ("package.json",)), ("jqwik", ("pom.xml", "build.gradle", "build.gradle.kts")),
                 ("proptest", ("Cargo.toml",)), ("quickcheck", ("Cargo.toml",)), ("rapid", ("go.mod",)),
                 ("gopter", ("go.mod",)), ("fscheck", ("Directory.Packages.props",)))


def rigor(repo: Path, files: list[str], rules: dict | None = None) -> dict:
    """The plan's files in high-consequence areas (auth, payments, schema, a service contract) — where a property test
    for an invariant pays — and the property-test libraries found in the project's manifests."""
    rules = rules or DEFAULT_RULES
    areas: dict[str, list[str]] = {}
    for f in files:
        f = f.strip().strip("`")
        if not f or _any(rules.get("test_files") or [], f) or _any(rules.get("low_docs") or [], f):
            continue
        for cat in RIGOR_AREAS:
            if _any((rules.get("high") or {}).get(cat) or [], f):
                areas.setdefault(cat, []).append(f)
        if _any(BOUNDARY, f):
            areas.setdefault("boundary", []).append(f)
    libs = []
    for lib, manifests in PROPERTY_LIBS:
        for name in manifests:
            try:
                text = (repo / name).read_text(encoding="utf-8", errors="replace").lower()
            except OSError:
                continue
            if re.search(rf"(^|[^a-z0-9_-]){re.escape(lib)}([^a-z0-9_-]|$)", text) and lib not in libs:
                libs.append(lib)
    return {"areas": areas, "libraries": libs}


def rigor_text(res: dict) -> str:
    if not res["areas"]:
        return ""
    where = "; ".join(f"{cat}: {', '.join(fs[:3])}" for cat, fs in sorted(res["areas"].items()))
    how = (f"with {res['libraries'][0]} (in the dependencies)" if res["libraries"] else
           "no property-test library in the dependencies — a test with several edge cases instead, and a note in the "
           "plan (adding a library is a new dependency: the human's decision)")
    return (f"High-consequence area ({where}): plan one property test for an invariant of that slice (a rule that holds "
            f"for every input — e.g. a total never negative, a refund never above the payment, no access without the "
            f"right) {how}. Other slices: ordinary tests.")


def to_markdown(res: dict) -> str:
    lines = [f"## Change risk: {LEVEL_EN[res['level']]}", "",
             "An advisory triage (`tf risk`): it does not block the merge, it says what a human must review."]
    if res["level"] == "high":
        lines.append("The change touches high-risk areas — it needs a human's approval after reviewing the items below.")
    elif res["level"] == "medium":
        lines.append("Required: green tests and a review by an independent reviewer.")
    else:
        lines.append("Only documentation or dependencies — with green tests a quick review is enough.")
    if res["items"]:
        lines += ["", "| Level | File | Reason |", "|---|---|---|"]
        lines += [f"| {LEVEL_EN[i['level']]} | `{i['file']}` | {i['reason']} |" for i in res["items"]]
    if res.get("owners"):
        lines += ["", "### Area owners", "",
                  "These areas need their owner's review (CODEOWNERS; in Auto the loop stops for a recorded consent).", "",
                  "| File | Area | Owners |", "|---|---|---|"]
        lines += [f"| `{o['file']}` | {LABELS.get(o['category'], o['category'])} | "
                  f"{' '.join(o['owners']) if o['owners'] else 'no owner in CODEOWNERS'} |" for o in res["owners"]]
    guide = res.get("guide") or {}
    if guide.get("order"):
        lines += ["", "### How to read", ""]
        for n, o in enumerate(guide["order"], 1):
            shown = ", ".join(f"`{f}`" for f in o["files"][:5])
            more = f" +{len(o['files']) - 5} more" if len(o["files"]) > 5 else ""
            lines.append(f"{n}. {o['label'].capitalize()}: {shown}{more}")
        if guide.get("focus"):
            lines += ["", "Look closely at:"]
            lines += [f"- `{f['file']}` — {f['reason']}" for f in guide["focus"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=None, help="base branch (default: origin/main, main or master)")
    ap.add_argument("--json", action="store_true", help="result as JSON")
    ap.add_argument("--md", action="store_true", help="section for the PR description (Markdown)")
    ap.add_argument("--rigor", default=None, metavar="FILES",
                    help="the plan's files (comma-separated): propose a property test in high-consequence areas")
    args = ap.parse_args(argv)
    repo = Path.cwd()
    if args.rigor is not None:
        res = rigor(repo, [f for f in args.rigor.split(",") if f.strip()], load_rules(repo))
        print(json.dumps(res, ensure_ascii=False) if args.json else rigor_text(res))
        return 0
    try:
        res = triage(repo, base=args.base, rules=load_rules(repo))
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        print(f"✗ Triage not possible: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(to_markdown(res))
    return 0   # advisory: exit code 0 even for high


if __name__ == "__main__":
    sys.exit(main())

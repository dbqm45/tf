"""The project's agreed rules as tf init knows them: what a script can read for sure, and what the cheapest model read
in the session (/tf-init) with a quote this module checks. Not the content of every standards document — those stay an
index in the skill repo-standards (knowledge/sources.py), opened by the agent when a task touches them.

Sources, by how sure they are:
  lint    the lint config's restricted imports (`no-restricted-imports` with a message) — a script, applied;
  page    a wiki page the human confirmed as a standards source (knowledge/pages.py) — the model's rule with a quote
          found in the page copy, applied;
  review  a request reviewers repeat in merged pull requests (knowledge/reviews.py) — inferred, so a candidate until
          a written source states the same (`same_as`) or a human confirms its id in `init.standards.accept`.

A decision: {id, kind: decision, title, scope.paths, status (auto-accepted | accepted | candidate), acceptance,
strength (hard | soft), data {topic, sources, rank, forbidden_import, quote, quotes}, evidence}. The applied ones steer
the exemplar files and `tf init --check` (data.forbidden_import).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from . import pages, reviews

RANK = {"lint": 1, "page": 2, "review": 5}
INFERRED = {"review"}
ESLINT = (".eslintrc.json", ".eslintrc", "eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", ".eslintrc.js",
          ".eslintrc.cjs")
RESTRICTED = re.compile(r"""name\s*['"]?\s*:\s*['"]([^'"]+)['"][^}]*?message\s*['"]?\s*:\s*['"]([^'"]+)['"]""", re.S)


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"`([^`]*)`", r"\1", s)).strip(" .;")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9ąćęłńóśźż ]+", "", _clean(s).lower()).strip()


def candidate_id(text: str) -> str:
    return "D-" + hashlib.sha256(norm(text).encode()).hexdigest()[:8]


def lint(root: Path, coverage: dict) -> list[dict]:
    """Restricted imports with a message, from the eslint config: a rule the tools already enforce."""
    out = []
    for name in ESLINT:
        text = _read(root / name)
        if not text:
            continue
        coverage["read"].append(name)
        at = text.find("no-restricted-imports")
        block = text[at:at + 20000] if at >= 0 else ""
        for m in RESTRICTED.finditer(block):
            line = text.count("\n", 0, at + m.start()) + 1
            out.append({"text": f"Do not import {m.group(1)}: {_clean(m.group(2))}", "kind": "lint",
                        "forbidden_import": m.group(1), "strength": "hard", "paths": ["**"],
                        "evidence": f"{name}:{line}"})
    return out


def decide(candidates: list[dict], accept: set[str] | None = None) -> list[dict]:
    """One decision per normalised text. Applied (auto-accepted) when a written source states it (lint, page);
    accepted when a human listed its id; otherwise a candidate — listed, not applied."""
    groups: dict[str, list[dict]] = {}
    for c in candidates:
        groups.setdefault(norm(c["text"]), []).append(c)
    out = []
    for cs in groups.values():
        cs = sorted(cs, key=lambda c: c["kind"] in INFERRED)          # the written source's wording first
        kinds = sorted({c["kind"] for c in cs}, key=lambda k: RANK.get(k, 9))
        best = cs[0]
        did = candidate_id(best["text"])
        written = [k for k in kinds if k not in INFERRED]
        if written:
            status, acceptance = "auto-accepted", f"source: {written[0]}" + (
                " (cheapest model, quote checked)" if written[0] == "page" else "")
        elif did in (accept or set()):
            status, acceptance = "accepted", "confirmed by a human (init.standards.accept)"
        else:
            status, acceptance = "candidate", "inferred only (" + ", ".join(kinds) + "): needs a written source " \
                                                                                   "or init.standards.accept"
        paths = sorted({p for c in cs for p in c["paths"]})
        out.append({
            "id": did, "kind": "decision", "title": best["text"][:240],
            "scope": {"paths": ["**"] if "**" in paths else paths}, "status": status, "acceptance": acceptance,
            "strength": "hard" if any(c["strength"] == "hard" for c in cs) else "soft",
            "data": {"topic": "decision", "sources": kinds, "rank": RANK.get(kinds[0], 9),
                     "forbidden_import": next((c["forbidden_import"] for c in cs if c.get("forbidden_import")), None),
                     "quote": next((c["quote"] for c in cs if c.get("quote") and c["kind"] != "review"), None),
                     "quotes": [{"text": c["quote"], "reviewer": c["reviewer"], "evidence": c["evidence"]}
                                for c in cs if c["kind"] == "review"][:4]},
            "evidence": list(dict.fromkeys(c["evidence"] for c in cs))[:6],
        })
    return sorted(out, key=lambda d: (d["status"] == "candidate", d["data"]["rank"], d["strength"] != "hard", d["id"]))


def applied(decisions: list[dict]) -> list[dict]:
    return [d for d in decisions if d.get("status") in ("accepted", "auto-accepted")]


def build(root: Path, sources: list[dict], cache: Path, config: dict, today: str) -> dict:
    """{items: decisions, coverage: {read, skipped}, pending: [work for the session]}."""
    coverage: dict = {"read": [], "skipped": []}
    found = lint(root, coverage)
    found += pages.collect([s for s in sources if s.get("kind") == "page"], config, cache, today, coverage)
    known = [{"id": d["id"], "title": d["title"], "scope": d["scope"]} for d in decide(found)]
    found += reviews.collect(root, config, cache, today, known, coverage)   # same_as → the written rule's words
    accept = {str(x) for x in ((config.get("standards") or {}).get("accept") or []) if isinstance(x, str)}
    pending = coverage.pop("pending", [])
    return {"items": decide(found, accept), "coverage": coverage, "pending": pending}

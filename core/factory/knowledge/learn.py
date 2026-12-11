"""The code facts `tf init` learns by script (formerly the dna add-on): stack with exact versions from lockfiles, UI
building blocks and styling, exemplar files with their tests, the official documentation of those versions (network,
unless offline), and the code conventions the cheapest model may infer in the session (step 4: pending items).

  build(root, cache, online)            → knowledge {contract, generator, generated, commit, fingerprint, items,
                                          coverage, pending, layers}
  fingerprint(root, cache)              → what build depends on; the same value means nothing to learn again
  write(k, out, root) / cmd_learn(root, out)  → knowledge.json and the Markdown views in a directory, checked by verify
  docs_query(cache, k, tech, topic)     → a fragment of the official documentation of the project's version
  run_check(root, k, base)              → findings of a change against the learned UI and exemplars (exit 1: blocks)

Settings: `.tf/config/config.yaml` key `init` (`conventions: false`, `design_system.packages: [...]`);
TF_INIT_CONFIG points to another YAML file (tests). Network: only `build(online=True)`, only to package registries
and the hosts in registry/docs-sources.yaml (see docs.py). Standard library and PyYAML.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
_vendor = HERE.parent / "_vendor"
if _vendor.is_dir() and str(_vendor) not in sys.path:   # the engine's PyYAML, when there is no system one
    sys.path.append(str(_vendor))
import yaml  # noqa: E402

from . import check, code, conventions, detect, docs, emit, exemplars, verify  # noqa: E402

GENERATOR = "tf init 1"
REGISTRY = HERE / "registry"
FACTORY_BLOCK = re.compile(r"<!-- (team-factory|tf-addons):begin.*?<!-- \1:end -->", re.S)


def config_path(root: Path) -> Path:
    return Path(os.environ.get("TF_INIT_CONFIG") or root / ".tf" / "config" / "config.yaml")


def load_config(root: Path) -> dict:
    """The `init` key of the factory's configuration, merged over its layers (engine ← company pack ← team pack ←
    project .tf/config/config.yaml); TF_INIT_CONFIG: a whole file of those settings, for tests."""
    if os.environ.get("TF_INIT_CONFIG"):
        p = config_path(root)
        try:
            data = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}
        except (OSError, yaml.YAMLError):
            return {}
        return data if isinstance(data, dict) else {}
    cfg = factory_config(root)
    init = cfg.get("init")
    return init if isinstance(init, dict) else {}


def factory_config(root: Path) -> dict:
    """The whole layered configuration (packs.py of this engine); the project file alone when it cannot load."""
    try:
        import packs   # the engine directory is on sys.path (repo_init.py, the tests)
        return packs.load_config(root) or {}
    except Exception:  # noqa: BLE001 — the configuration is optional; tf init works without it
        p = root / ".tf" / "config" / "config.yaml"
        try:
            data = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else {}
        except (OSError, yaml.YAMLError):
            return {}
        return data if isinstance(data, dict) else {}


def _commit(root: Path) -> str | None:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def decision_files(root: Path) -> list[Path]:
    """Agreed rules of installed add-ons (`provides.decisions` in addon.yaml) or TF_ADDON_DECISIONS: the exemplars and
    the check follow them (a `hard` one always, a `soft` one in new files)."""
    out = [Path(p) for p in (os.environ.get("TF_ADDON_DECISIONS") or "").split(os.pathsep) if p]
    for meta in sorted((root / ".tf" / "addons").glob("*/addon.yaml")):
        try:
            rel = ((yaml.safe_load(meta.read_text(encoding="utf-8")) or {}).get("provides") or {}).get("decisions")
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(rel, str):
            out.append(meta.parent / rel)
    return [p for p in out if p.is_file()]


def load_decisions(root: Path) -> list[dict]:
    out = []
    for p in decision_files(root):
        try:
            out += json.loads(p.read_text(encoding="utf-8")).get("decisions") or []
        except (OSError, ValueError):
            pass
    return out


def build(root: Path, cache: Path | None = None, online: bool = False, today: str | None = None,
          docs_opts: dict | None = None, decisions: list[dict] | None = None) -> dict:
    cache = cache or root / ".tf" / "cache" / "init"
    today = today or dt.date.today().isoformat()
    found = detect.detect(root, REGISTRY)
    items, coverage = found["items"], found["coverage"]
    config = load_config(root)
    blocks, cov = code.ui(root, items, config)
    items += blocks
    coverage["read"] += cov["read"]
    coverage["skipped"] += cov["skipped"]
    examples, cov = exemplars.exemplars(root, items, load_decisions(root) + list(decisions or []))
    items += examples
    coverage["read"] += cov["read"]
    facts, cov = docs.build(root, items, REGISTRY, cache, online, today, docs_opts)
    items += facts
    coverage["read"] += [s for s in cov["read"] if s not in coverage["read"]]
    coverage["skipped"] += cov["skipped"]
    conv, cov, pending = conventions.conventions(root, items, cache, enabled=config.get("conventions", True) is not False)
    items += conv
    coverage["read"] += cov["read"]
    coverage["skipped"] += cov["skipped"]
    return {"contract": 1, "generator": GENERATOR, "generated": today, "commit": _commit(root),
            "fingerprint": fingerprint(root, cache), "items": items, "coverage": coverage, "pending": pending,
            "layers": {"stack": True, "ui": bool(blocks), "exemplars": bool(examples), "docs": bool(facts),
                       "conventions": bool(conv)}}


SKIP_DIRS = {".git", "node_modules", "dist", "build", "coverage", ".venv", "venv", "__pycache__", "target", ".tf",
             ".claude"}


def _walk(root: Path, cap: int = 5000) -> list[str]:
    out = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            out.append(os.path.relpath(os.path.join(dirpath, f), root).replace(os.sep, "/"))
            if len(out) >= cap:
                return out
    return out


def fingerprint(root: Path, cache: Path) -> str:
    """HEAD, the changed and untracked files (path, size, mtime), the settings and the model's saved answers."""
    h = hashlib.sha256(GENERATOR.encode())
    h.update((_commit(root) or "").encode())
    try:
        r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=20)
        changed = [ln[3:].strip().strip('"') for ln in r.stdout.splitlines()] if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        changed = None
    if changed is None:   # not a git repository: every file counts (capped), else a change would go unseen
        changed = _walk(root)
    extra = [*sorted(cache.glob("model/conventions-*.json")), *decision_files(root)]   # session answers, agreed rules
    own = (".tf/", ".claude/", "verify.sh")                   # written by the factory and tf init
    for p in sorted({*(root / c for c in changed if not c.startswith(own)), *extra, config_path(root)}):
        try:
            if p.name in ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md"):   # a source, but the factory writes blocks in it
                text = FACTORY_BLOCK.sub("", p.read_text(encoding="utf-8", errors="replace"))
                if text.strip():
                    h.update(f"{p.name}|{hashlib.sha256(text.encode()).hexdigest()}".encode())
                continue
            st = p.stat()
            h.update(f"{p.relative_to(root) if root in p.parents else p}|{st.st_size}|{st.st_mtime_ns}".encode())
        except OSError:
            h.update(str(p).encode())
    return h.hexdigest()[:16]


def write(k: dict, out: Path, root: Path) -> list[str]:
    """knowledge.json and its Markdown views in `out`, replaced only when the new output passes verify."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".knowledge-new-", dir=out.parent))
    try:
        emit.write(k, tmp)
        problems = verify.check_out(tmp, root)
        if problems:
            return problems
        old = out.with_name(out.name + ".old")
        if old.exists():
            shutil.rmtree(old)
        if out.exists():
            out.rename(old)
        tmp.rename(out)
        if old.exists():
            shutil.rmtree(old)
        return []
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


def cmd_learn(root: Path, out: Path, online: bool = True, cache: Path | None = None) -> int:
    cache = cache or out.parent / "cache"
    k = build(root, cache, online=online)
    write_pending(cache, k.pop("pending"), k["generated"])
    problems = write(k, out, root)
    if problems:
        print("✗ tf init: the new code facts fail the check; the previous ones are kept:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    return 0


def cmd_refresh(root: Path, out: Path, online: bool, cache: Path, quiet: bool = True) -> int:
    try:
        old = json.loads((out / "knowledge.json").read_text(encoding="utf-8")).get("fingerprint")
    except (OSError, ValueError):
        old = None
    if old and old == fingerprint(root, cache):
        return 0
    return cmd_learn(root, out, online=online, cache=cache)


def write_pending(cache: Path, pending: list[dict], today: str) -> None:
    """The session's work (knowledge/model.py), without a limit from the configuration."""
    from . import model
    model.write(cache, model.plan(pending, {}, None), today)


def docs_query(cache: Path, k: dict, tech: str, topic: str, version: str | None = None,
               max_chars: int = 6000) -> tuple[int, dict | str]:
    """(exit code, result or error): 0 the project's version, 2 no index, 3 another version than the project's."""
    project = sorted({i["data"]["version"] for i in k.get("items", []) if i.get("data", {}).get("topic") == "docs"
                      and i["data"]["tech"] == tech})
    if not version:
        if len(project) != 1:
            return 2, (f"{tech}: several versions in the project {project} — add --version" if project
                       else f"{tech}: no documentation index — run: tf init")
        version = project[0]
    res = docs.query(cache, tech, version, topic, max_chars)
    if res.get("code") == 2:
        return 2, f"{res['error']} — run: tf init"
    return (0 if version in project else 3), res


def run_check(root: Path, k: dict, base: str, decisions: list[dict] | None = None) -> dict:
    return check.check(root, k, base, load_decisions(root) + list(decisions or []))

#!/usr/bin/env python3
"""Baseline patterns chosen by the project: the exemplar a change should follow for a concern (data access, error
handling, a good test, a UI component…), named by a human in the configuration, not guessed from the code.

  python3 .tf/factory/patterns.py hint --files <file,file>   # the patterns whose when_paths match the plan's files
  python3 .tf/factory/patterns.py check                     # entries whose file is gone or that are broken (exit 1)
  … [--json]

Configuration (layers as elsewhere; usually `.tf/config/config.yaml`):
  patterns:
    data-access: {file: src/db/OrderRepo.ts, when_paths: ["src/**/db/**", "**/*Repo.ts"], note: "one query per method"}
`run_state.py plan` prints the matched patterns (the plan follows them before an exemplar found by `tf init`),
`tf init` opens `repo-recipes` with them and `tf doctor` warns about a missing file. No network and no model.
"""
from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓", "⚠" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")  # child processes also write and read UTF-8
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def _packs():
    spec = importlib.util.spec_from_file_location("tf_packs_patterns", HERE / "packs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _raw(root: Path):
    """The composed `patterns` value; the project file alone when the layers cannot be composed."""
    try:
        packs = _packs()
    except Exception:  # noqa: BLE001 — without packs.py: no patterns
        return {}
    try:
        return packs.load_config(root).get("patterns") or {}
    except Exception:  # noqa: BLE001 — a broken layer: the project's own file still counts
        try:
            return packs.load_yaml(root / ".tf" / "config" / "config.yaml").get("patterns") or {}
        except Exception:  # noqa: BLE001
            return {}


def load(root: Path) -> tuple[list[dict], list[str]]:
    """(valid entries in the configuration's order, errors); a broken entry is reported and skipped."""
    raw = _raw(root)
    if not isinstance(raw, dict):
        return [], ["`patterns` must be a mapping of concern → {file, when_paths, note}"]
    out, errors = [], []
    for concern, spec in raw.items():
        concern = str(concern)
        if not NAME.fullmatch(concern):
            errors.append(f"{concern}: a concern name is lower-case letters, digits and '-'")
            continue
        if not isinstance(spec, dict) or not isinstance(spec.get("file"), str) or not spec["file"].strip():
            errors.append(f"{concern}: no `file` (the path of the pattern to follow)")
            continue
        paths = spec.get("when_paths") or []
        paths = [paths] if isinstance(paths, str) else paths
        if not isinstance(paths, list):
            errors.append(f"{concern}: `when_paths` must be a list of globs")
            continue
        out.append({"concern": concern, "file": spec["file"].strip().removeprefix("./"),
                    "when_paths": [str(p) for p in paths if str(p).strip()], "note": str(spec.get("note") or "").strip()})
    return out, errors


def _matches(glob: str, path: str) -> bool:
    path = path.strip().strip("`").removeprefix("./")
    return fnmatch.fnmatchcase(path, glob) or (glob.startswith("**/") and fnmatch.fnmatchcase(path, glob[3:]))


def matched(entries: list[dict], files: list[str]) -> list[dict]:
    return [e for e in entries if any(_matches(g, f) for g in e["when_paths"] for f in files if f.strip())]


def line(e: dict) -> str:
    note = f" ({e['note']})" if e["note"] else ""
    return f"Baseline pattern for {e['concern']}: follow `{e['file']}`{note} — chosen by the project (`patterns`)."


def problems(root: Path) -> list[str]:
    entries, errors = load(root)
    out = [f"⚠ patterns: {e}" for e in errors]
    out += [f"⚠ patterns: {e['concern']}: `{e['file']}` does not exist — fix the path in `patterns` "
            f"(.tf/config/config.yaml)" for e in entries if not (root / e["file"]).is_file()]
    return out


def recipes_lines(root: Path) -> list[str]:
    """The opening section of `repo-recipes`; empty without patterns."""
    entries, _ = load(root)
    if not entries:
        return []
    lines = ["## Baseline patterns (chosen by the project)", "",
             "Follow these before any exemplar below when your change touches the concern (`patterns` in "
             ".tf/config/config.yaml):", ""]
    for e in entries:
        where = f" — for {', '.join(f'`{g}`' for g in e['when_paths'])}" if e["when_paths"] else ""
        lines.append(f"- **{e['concern']}**: `{e['file']}`{where}" + (f". {e['note']}" if e["note"] else ""))
    return lines + [""]


def main(argv: list[str]) -> int:
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    cmd, args = (argv[1] if len(argv) > 1 else ""), argv[2:]
    as_json = "--json" in args
    if cmd == "hint":
        files = args[args.index("--files") + 1].split(",") if "--files" in args and args.index("--files") + 1 < len(args) else []
        found = matched(load(root)[0], files)
        if as_json:
            print(json.dumps(found, ensure_ascii=False))
        elif found:
            print("\n".join(line(e) for e in found))
        return 0
    if cmd == "check":
        found = problems(root)
        if as_json:
            print(json.dumps(found, ensure_ascii=False))
        elif found:
            print("\n".join(found))
        return 1 if found else 0
    print("Usage: patterns.py hint --files <file,file> [--json] | check [--json]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

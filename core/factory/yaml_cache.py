"""YAML parsing with a cache keyed by the text itself (tf stress: the pure-Python parser took ~2/3 of a no-op update).

`safe_load(text)` returns what `yaml.safe_load(text)` would, from `.tf/cache/yaml.json` of the current project when the same
text was parsed before. The key is the SHA-256 of the text, so a changed file is always parsed again; a value JSON cannot
hold as it is (a date, a set, a non-string key) is not cached. A missing or broken cache only means parsing again."""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # the bundled copy, as packs.py does
    sys.path.insert(0, str(Path(__file__).resolve().parent / "_vendor"))
    import yaml

LIMIT = 4000                     # entries kept: more than every SKILL.md and config of a large installation
_store: dict | None = None
_file: Path | None = None
_dirty = False


def _load() -> dict:
    global _store, _file
    if _store is None:
        _store = {}
        base = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
        # only in a project with the installed engine: its installer keeps .tf/cache out of git (a bare .tf/runs
        # directory of a test or a foreign layout would get an untracked file)
        if (base / ".tf" / "factory").is_dir() and os.environ.get("TF_YAML_CACHE", "1") != "0":
            _file = base / ".tf" / "cache" / "yaml.json"
            try:
                data = json.loads(_file.read_text(encoding="utf-8"))
                _store = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                _store = {}
            atexit.register(_save)
    return _store


def _save() -> None:
    if not (_dirty and _file and _store is not None):
        return
    try:
        _file.parent.mkdir(parents=True, exist_ok=True)
        items = list(_store.items())[-LIMIT:]
        tmp = _file.with_name(f"{_file.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(dict(items), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _file)
    except OSError:
        pass                     # a read-only project: the cache is an optimisation only


def safe_load(text: str):
    global _dirty
    store = _load()
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    hit = store.get(key)
    if hit is not None:
        return json.loads(hit)
    value = yaml.safe_load(text)
    try:
        dumped = json.dumps(value, ensure_ascii=False, allow_nan=False)
        if json.loads(dumped) == value:          # only what JSON gives back unchanged
            store[key] = dumped
            _dirty = True
    except (TypeError, ValueError):
        pass
    return value


def load_file(path: Path):
    return safe_load(Path(path).read_text(encoding="utf-8"))

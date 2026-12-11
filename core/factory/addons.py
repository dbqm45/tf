#!/usr/bin/env python3
"""
tf addon — add-ons: independent packages of the project in one directory each (`.tf/addons/<name>/`), which the
factory uses through a fixed contract (`addon.yaml`, contract 1). The core does not know any add-on by name.

  tf addon list [--json]                 # installed add-ons, contract compatibility, output state
  tf addon add <path | git URL | name>   # copy an add-on into .tf/addons/<name>/ (a bare name: from the factory source)
  tf addon remove <name>                 # remove the directory and everything sync wired in
  tf addon sync                          # wire the output into the project (also run by build.py)
  tf addon check [--base <ref>] [--json] # each add-on's `check` on the current change; exit 1 when one blocks
  tf addon run <name> <provides-key> [args…]
  tf learn [<name>]                      # each add-on's `learn`, then sync
  tf addon report [--all] [--json]       # what the last learn cost: script time per add-on, and the session work it
                                         # left (subagents briefed "Class: addon"): tokens, cost; --all: every run
  tf addon refresh                       # each add-on's `refresh` (cheap when nothing changed), then sync;
                                         # the SessionStart hook addons_refresh.py runs it in the background

Contract 1 (`provides` in addon.yaml; every key optional):
  context  — a file read in every session: sync puts one import line `@<path>` in the factory's add-on block of the
             instructions file (CLAUDE.md in a team install, CLAUDE.local.md in a private one);
  context_extra — more such files;
  rules    — a directory of rule files with `paths`: sync copies them to .claude/rules/addon-<name>-<file>.md;
  skill_overrides — a JSON file {skill: "name-only" | "off" | …}: merged into .claude/settings.local.json
             `skillOverrides`; removed again on `remove` when the value is still the one the add-on set;
  plan     — a file the task's scout and plan read (listed by `tf addon list --json`);
  decisions — a JSON file {"contract": 1, "decisions": [...]} of agreed rules; an add-on that lists
             `consumes: [decisions]` gets the paths of the other add-ons' files in TF_ADDON_DECISIONS (os.pathsep);
  pending  — a JSON file {"instructions": "...", "items": [{"tool", "save_to", "reason", …}]}: work only the
             session can do — `tool` names a tool connected through MCP (e.g. confluence: `url`) or `model` (the
             cheapest model as a subagent: `prompt` and `input` files, tier `fast`); listed by `tf addon list`,
             announced at session start;
  knowledge — a mapping {docs|recipes|ui|standards: file}: `tf init` writes the skill repo-<kind> (docs: into
             repo-stack) that points the agent to the file;
  learn, check, refresh, … — commands: the first word is a script in the add-on directory, run with the current
             Python from the project root; `{base}` is replaced by the base ref.
Settings from the factory's configuration layers (engine ← company pack `org_defaults.config` ← team pack
`team_defaults.config` ← project `.tf/config/config.yaml` ← person), key `addons.<name>`: the core merges them and
passes the result to the add-on in TF_ADDON_SETTINGS (JSON). Dictionaries merge across layers (keyed entries add
up; a lower layer overrides a key), lists are replaced. `addons.<name>.install: true` makes `tf learn` install the
add-on from the factory source when it is missing — a company pack can roll an add-on out to all its projects.
`keep` (list) in addon.yaml: paths in the add-on directory that `add` over an existing copy keeps (default: out,
cache). An add-on with another contract, a broken addon.yaml or a failing command never stops the factory: it is
reported (`tf addon list`, `tf doctor`) and skipped. Standard library + PyYAML.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

os.environ.setdefault("PYTHONUTF8", "1")  # child processes read and write UTF-8 too
sys.dont_write_bytecode = True
_HERE = Path(__file__).resolve().parent
if str(_HERE / "_vendor") not in sys.path and (_HERE / "_vendor").is_dir():
    sys.path.append(str(_HERE / "_vendor"))
import yaml  # noqa: E402

CONTRACT = 1
ADDONS = Path(".tf") / "addons"
STATE = ADDONS / ".applied.json"
BEGIN, END = "<!-- tf-addons:begin (tf addon sync — do not edit by hand) -->", "<!-- tf-addons:end -->"
NAME = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
DEFAULT_KEEP = ("out", "cache")
SKIP_COPY = {"__pycache__", ".git", "out", "cache", "tests", "fixtures"}
TIMEOUT = int(os.environ.get("TF_ADDON_TIMEOUT", "900"))


# ---------------------------------------------------------------- discovery

def load(d: Path) -> dict:
    """{name, dir, meta, ok, problem}. Never raises."""
    info = {"name": d.name, "dir": d, "meta": {}, "ok": False, "problem": None}
    try:
        meta = yaml.safe_load((d / "addon.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, yaml.YAMLError) as e:   # ValueError: not UTF-8
        info["problem"] = f"addon.yaml unreadable: {e} — fix it, or add the add-on again: tf addon add <source>"
        return info
    if not isinstance(meta, dict) or not isinstance(meta.get("provides") or {}, dict):
        info["problem"] = ("addon.yaml is not a mapping with `name`, `contract` and a `provides` mapping — fix it, or "
                           "add the add-on again: tf addon add <source>")
        return info
    info["meta"] = meta
    if meta.get("contract") != CONTRACT:
        info["problem"] = f"contract {meta.get('contract')!r}, this factory supports {CONTRACT}"
    elif meta.get("name") != d.name:
        info["problem"] = f"name {meta.get('name')!r} differs from the directory {d.name!r}"
    else:
        lost = sorted({str(c[0]) for c in (_script_of(meta, k) for k in (meta.get("provides") or {}))
                       if c and not (d / c[0]).is_file()})
        if lost:   # only addon.yaml left, e.g. the scripts are not on the checked-out branch
            info["problem"] = f"incomplete: {', '.join(lost)} missing — tf learn reinstalls it (or: tf addon add {d.name})"
            info["incomplete"] = True
        info["ok"] = True   # still loaded (check reports the failing command); learn repairs it
    return info


def _script_of(meta: dict, key: str) -> tuple[str] | None:
    """The script a `provides` command runs (`x.py …` → ("x.py",)); None for data entries (paths, dicts)."""
    spec = (meta.get("provides") or {}).get(key)
    if not isinstance(spec, str) or " " not in spec.strip() and not spec.strip().endswith(".py"):
        return None
    first = shlex.split(spec.replace("{base}", "HEAD"))[0] if spec.strip() else ""
    return (first,) if first.endswith(".py") else None


def installed(root: Path) -> list[dict]:
    base = root / ADDONS
    if not base.is_dir():
        return []
    return [load(d) for d in sorted(base.iterdir()) if d.is_dir() and (d / "addon.yaml").is_file()]


def _provides(a: dict) -> dict:
    return a["meta"].get("provides") or {}


# ---------------------------------------------------------------- state and git

def _state(root: Path) -> dict:
    try:
        return json.loads((root / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(root: Path, state: dict):
    path = root / STATE
    if not state:
        if path.exists():
            path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _mode(root: Path) -> str:
    try:
        return json.loads((root / ".claude" / "factory-manifest.json").read_text(encoding="utf-8")).get("mode") \
            or "private"
    except (OSError, ValueError):
        return "private"


def _instructions(root: Path) -> Path:
    return root / ("CLAUDE.md" if _mode(root) == "shared" else "CLAUDE.local.md")


def _ignore(root: Path, lines: list[str]):
    """Private install: .git/info/exclude (nothing visible in the repo); team install: .gitignore."""
    if _mode(root) == "shared":
        target = root / ".gitignore"
    else:
        try:
            r = subprocess.run(["git", "rev-parse", "--git-path", "info/exclude"], cwd=root, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=10)
        except (OSError, subprocess.SubprocessError):
            return
        if r.returncode != 0:
            return
        target = (root / r.stdout.strip()).resolve()
    have = set(target.read_text(encoding="utf-8").splitlines()) if target.exists() else set()
    new = [ln for ln in lines if ln not in have]
    if new:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:
            f.write(("" if not have or target.read_text(encoding="utf-8").endswith("\n") else "\n")
                    + "\n".join(new) + "\n")


# ---------------------------------------------------------------- sync

def _block(text: str, body: str) -> str:
    pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", re.S)
    if not body:   # remove the block and the blank line sync put before it
        new = re.sub(r"\n*" + re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", "\n", text, flags=re.S)
        return new.rstrip("\n") + "\n" if new.strip() else ""
    block = f"{BEGIN}\n{body}\n{END}\n"
    if pattern.search(text):
        return pattern.sub(lambda m: block, text)
    return text + ("" if not text or text.endswith("\n") else "\n") + ("\n" if text else "") + block


def _write_keeping_eol(path: Path, text: str):
    """The instructions file keeps its line ending (a committed CRLF CLAUDE.md stays CRLF, an LF one stays LF on
    Windows); text-mode writes would rewrite every line."""
    try:
        crlf = b"\r\n" in path.read_bytes()
    except OSError:
        crlf = False
    path.write_bytes((text.replace("\r\n", "\n").replace("\n", "\r\n") if crlf else text).encode("utf-8"))


def sync(root: Path, quiet: bool = False) -> list[str]:
    """Wire every compatible add-on's output into the project; remove what an add-on no longer provides.
    With no add-ons and nothing wired before, nothing is written. Returns notes for the human."""
    notes = []
    addons = [a for a in installed(root) if a["ok"]]
    state = _state(root)
    # 1. instructions file: one import line per context file that exists
    lines = []
    for a in addons:
        p = _provides(a)
        for rel in [p.get("context"), *(p.get("context_extra") or [])]:
            if rel and (a["dir"] / rel).is_file():
                lines.append(f"@{(ADDONS / a['name'] / rel).as_posix()}")
    instr = _instructions(root)
    if lines or (instr.exists() and BEGIN in instr.read_text(encoding="utf-8")):
        body = ("Add-on guidelines (generated from the project; follow them when writing code):\n" + "\n".join(lines)) \
            if lines else ""
        old = instr.read_text(encoding="utf-8") if instr.exists() else ""
        new = _block(old, body)
        if new != old:
            _write_keeping_eol(instr, new)
    # 2. rules: copies, not links (Windows)
    rules_dir = root / ".claude" / "rules"
    wanted = {}
    for a in addons:
        src = _provides(a).get("rules")
        if src and (a["dir"] / src).is_dir():
            for f in sorted((a["dir"] / src).glob("*.md")):
                wanted[f"addon-{a['name']}-{f.name}"] = f.read_text(encoding="utf-8")
    existing = sorted(rules_dir.glob("addon-*.md")) if rules_dir.is_dir() else []
    for f in existing:
        if f.name not in wanted:
            f.unlink()
    if wanted:
        rules_dir.mkdir(parents=True, exist_ok=True)
        for name, text in wanted.items():
            target = rules_dir / name
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                target.write_text(text, encoding="utf-8")
    # 3. skill overrides in the personal settings
    desired: dict[str, str] = {}
    for a in addons:
        src = _provides(a).get("skill_overrides")
        if src and (a["dir"] / src).is_file():
            try:
                for skill, value in (json.loads((a["dir"] / src).read_text(encoding="utf-8")) or {}).items():
                    desired.setdefault(skill, value)
            except ValueError:
                notes.append(f"{a['name']}: {src} is not valid JSON — skipped")
    applied = state.get("skillOverrides") or {}
    if desired or applied:
        sp = root / ".claude" / "settings.local.json"
        try:
            settings = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
        except ValueError:
            settings = None
            notes.append(".claude/settings.local.json is not valid JSON — skill overrides not applied")
        if settings is not None:
            so = dict(settings.get("skillOverrides") or {})
            for skill, value in applied.items():
                if skill not in desired and so.get(skill) == value:
                    so.pop(skill)
            for skill, value in desired.items():
                if skill not in so or so[skill] == applied.get(skill):
                    so[skill] = value
                elif so[skill] != value:
                    notes.append(f"skillOverrides.{skill}: your value {so[skill]!r} kept (add-on wants {value!r})")
            if so:
                settings["skillOverrides"] = so
            else:
                settings.pop("skillOverrides", None)
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            state["skillOverrides"] = {k: v for k, v in desired.items() if so.get(k) == v}
            if not state["skillOverrides"]:
                state.pop("skillOverrides")
    _save_state(root, state)
    if addons:
        ignore = [f"{ADDONS.as_posix()}/*/cache/"]
        if _mode(root) != "shared":
            ignore += [f"{ADDONS.as_posix()}/", ".claude/rules/addon-*.md"]
        _ignore(root, ignore)
    for a in installed(root):
        if not a["ok"]:
            notes.append(f"{a['name']}: skipped — {a['problem']}")
    if not quiet:
        for n in notes:
            print(f"⚠ {n}")
    return notes


# ---------------------------------------------------------------- commands

def _command(a: dict, key: str, base: str | None = None) -> list[str] | None:
    spec = _provides(a).get(key)
    if not spec:
        return None
    parts = shlex.split(str(spec).replace("{base}", base or "HEAD"))
    script = a["dir"] / parts[0]
    if parts[0].endswith(".py"):
        return [sys.executable, str(script), *parts[1:]]
    return [str(script), *parts[1:]]


def config(root: Path) -> dict:
    """The factory's configuration merged over its layers (packs.py next to this file); {} when it cannot load."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("tf_packs_for_addons", Path(__file__).resolve().parent / "packs.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.load_config(root) or {}
    except Exception:  # noqa: BLE001 — settings are optional; an add-on works without them
        return {}


def settings(root: Path, name: str) -> dict:
    """`addons.<name>` merged across the factory's configuration layers."""
    return ((config(root).get("addons") or {}).get(name)) or {}


def declared(root: Path) -> list[str]:
    """Add-ons the configuration asks for (`addons.<name>.install: true`)."""
    return sorted(n for n, v in (config(root).get("addons") or {}).items()
                  if isinstance(v, dict) and v.get("install") is True and NAME.match(n))


def _env_for(root: Path, a: dict) -> dict:
    env = dict(os.environ)
    vendor = Path(__file__).resolve().parent / "_vendor"   # PyYAML shipped with the engine: add-ons need not install it
    if vendor.is_dir():
        env["PYTHONPATH"] = os.pathsep.join(x for x in (str(vendor), env.get("PYTHONPATH", "")) if x)
    env["TF_ADDON_SETTINGS"] = json.dumps(settings(root, a["name"]), ensure_ascii=False)
    if "decisions" in (a["meta"].get("consumes") or []):
        files = [str(o["dir"] / _provides(o)["decisions"]) for o in installed(root)
                 if o["ok"] and o["name"] != a["name"] and _provides(o).get("decisions")
                 and (o["dir"] / _provides(o)["decisions"]).is_file()]
        env["TF_ADDON_DECISIONS"] = os.pathsep.join(files)
    return env


def pending(root: Path) -> list[dict]:
    """Reads the add-ons wait for (MCP tools of the session): [{addon, instructions, items}]."""
    out = []
    for a in installed(root):
        rel = _provides(a).get("pending") if a["ok"] else None
        if not rel or not (a["dir"] / rel).is_file():
            continue
        try:
            data = json.loads((a["dir"] / rel).read_text(encoding="utf-8"))
        except ValueError:
            continue
        if data.get("items"):
            out.append({"addon": a["name"], "file": (ADDONS / a["name"] / rel).as_posix(),
                        "instructions": data.get("instructions", ""), "items": data["items"]})
    return out


def run(root: Path, a: dict, key: str, extra: list[str] | None = None, base: str | None = None,
        capture: bool = False) -> subprocess.CompletedProcess | None:
    cmd = _command(a, key, base)
    if cmd is None:
        return None
    if key == "learn" and "--root" not in cmd:
        cmd += ["--root", str(root)]
    try:
        return subprocess.run(cmd + list(extra or []), cwd=root, capture_output=capture, text=True,
                              encoding="utf-8", errors="replace", timeout=TIMEOUT, env=_env_for(root, a))
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 124, "", str(e))


def _clone(source: str, dest: Path) -> subprocess.CompletedProcess:
    """A shallow clone of `url` or `url#branch-or-tag` (the form `tf install --repo <url>#<ref>` stores in the
    manifest); git gets the URL and `--branch`, never the `#…` suffix."""
    url, _, ref = source.partition("#")
    return subprocess.run(["git", "clone", "--depth", "1", *(["--branch", ref] if ref else []), url, str(dest)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _resolve_source(root: Path, spec: str) -> tuple[Path, Path | None]:
    """(directory with addon.yaml, temporary directory to delete or None)."""
    p = Path(spec).expanduser()
    if p.is_dir():
        return p.resolve(), None
    if re.match(r"^(https://|git@|ssh://)", spec):
        tmp = Path(tempfile.mkdtemp(prefix="tf-addon-"))
        r = _clone(spec, tmp / "src")
        if r.returncode != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            raise SystemExit(f"✗ git clone failed: {r.stderr.strip()[-300:]}")
        src = tmp / "src"
        return (src if (src / "addon.yaml").is_file() else src / "addons" / Path(spec.partition("#")[0]).stem), tmp
    if NAME.match(spec):
        try:
            source = json.loads((root / ".claude" / "factory-manifest.json").read_text(encoding="utf-8")).get(
                "source") or ""
        except (OSError, ValueError):
            source = ""
        if source and Path(source).is_dir():
            return (Path(source) / "addons" / spec).resolve(), None
        if source:
            tmp = Path(tempfile.mkdtemp(prefix="tf-addon-"))
            r = _clone(source, tmp / "src")
            if r.returncode != 0:
                shutil.rmtree(tmp, ignore_errors=True)
                raise SystemExit(f"✗ git clone of the factory source failed: {r.stderr.strip()[-300:]}")
            return tmp / "src" / "addons" / spec, tmp
    raise SystemExit(f"✗ Not an add-on directory, git URL or add-on name: {spec}")


def add(root: Path, spec: str) -> int:
    src, tmp = _resolve_source(root, spec)
    try:
        info = load(src) if (src / "addon.yaml").is_file() else None
        if info is None:
            print(f"✗ No addon.yaml in {src}")
            return 2
        if not info["meta"]:   # unreadable or not a mapping
            print(f"✗ {src}: {info['problem']}")
            return 2
        name = info["meta"].get("name") or src.name
        if not NAME.match(str(name)):
            print(f"✗ Bad add-on name {name!r}")
            return 2
        if info["meta"].get("contract") != CONTRACT:
            print(f"✗ {name}: contract {info['meta'].get('contract')!r}, this factory supports {CONTRACT}")
            return 2
        dst = root / ADDONS / name
        keep = list(info["meta"].get("keep") or []) + list(DEFAULT_KEEP)
        saved = Path(tempfile.mkdtemp(prefix="tf-addon-keep-"))
        try:
            for k in keep:
                if (dst / k).exists():
                    shutil.move(str(dst / k), str(saved / k))
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=lambda d, names: [n for n in names if n in SKIP_COPY])
            for k in keep:
                if (saved / k).exists():
                    if (dst / k).exists():
                        shutil.rmtree(dst / k) if (dst / k).is_dir() else (dst / k).unlink()
                    shutil.move(str(saved / k), str(dst / k))
        finally:
            shutil.rmtree(saved, ignore_errors=True)
        print(f"✓ Add-on {name} {info['meta'].get('version', '?')} in {dst.relative_to(root)}")
        sync(root)
        if _provides(info).get("learn"):
            print("  Next: tf learn   (builds the add-on's guidelines from this repository)")
        return 0
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def remove(root: Path, name: str) -> int:
    dst = root / ADDONS / name
    if not NAME.match(name) or not dst.is_dir():
        names = ", ".join(a["name"] for a in installed(root)) or "none"
        print(f"✗ No add-on {name!r} in {ADDONS.as_posix()} (installed: {names}) — see: tf addon list")
        return 2
    shutil.rmtree(dst)
    sync(root)
    print(f"✓ Removed add-on {name} and its wiring")
    return 0


def _order(addons: list[dict]) -> list[dict]:
    """Producers of decisions before their consumers."""
    return sorted(addons, key=lambda a: "decisions" in (a["meta"].get("consumes") or []))


LOG = Path(".tf") / "logs" / "addons.jsonl"


def _log(root: Path, record: dict):
    path = root / LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _timed(root: Path, addons: list[dict], key: str, event: str) -> tuple[int, list[dict]]:
    """Run `key` of each add-on, timing it; log one record to .tf/logs/addons.jsonl."""
    import time
    from datetime import datetime, timezone
    rows, rc, t0 = [], 0, time.monotonic()
    for a in addons:
        start = time.monotonic()
        r = run(root, a, key, capture=(key == "refresh"))
        rows.append({"name": a["name"], "seconds": round(time.monotonic() - start, 2),
                     "exit": getattr(r, "returncode", None)})
        if r is None or r.returncode != 0:
            rc = 1
            if key == "refresh":
                print(f"⚠ {a['name']}: refresh failed (exit {getattr(r, 'returncode', '?')}): "
                      f"{(getattr(r, 'stderr', '') or '').strip()[-300:]}")
            else:
                print(f"⚠ {a['name']}: {key} failed (exit {getattr(r, 'returncode', '?')})")
    sync(root, quiet=True)
    waiting = {w["addon"]: len(w["items"]) for w in pending(root)}
    for row in rows:
        row["pending"] = waiting.get(row["name"], 0)
    _log(root, {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event,
                "seconds": round(time.monotonic() - t0, 2), "tokens": 0, "addons": rows})
    return rc, rows


def learn(root: Path, only: str | None) -> int:
    for a in installed(root):   # scripts gone, addon.yaml left: copy it again from the factory source, data kept
        if a.get("incomplete") and (not only or a["name"] == only):
            print(f"→ {a['name']}: {a['problem'].split(' — ')[0]} — reinstalling from the factory source")
            if add(root, a["name"]) != 0:
                print(f"⚠ {a['name']}: could not be reinstalled — restore .tf/addons/{a['name']}/ from git, or tf addon add <path>")
    have = {a["name"] for a in installed(root)}
    for name in declared(root):   # rolled out by the company/team/project configuration
        if name not in have and (not only or name == only):
            print(f"→ {name}: install (addons.{name}.install in the configuration)")
            try:
                code = add(root, name)
            except SystemExit as e:   # no network, no factory source: the other add-ons still learn
                if isinstance(e.code, str):
                    print(e.code)
                code = 2
            if code != 0:
                print(f"⚠ {name}: could not be installed from the factory source — check the network and the "
                      f"`source` in .claude/factory-manifest.json, then run tf learn again (or: tf addon add <path>)")
    targets = _order([a for a in installed(root) if a["ok"] and _provides(a).get("learn")
                      and (not only or a["name"] == only)])
    if not targets:
        print("ℹ No installed add-on provides `learn`" + (f" named {only}" if only else "") + " — tf addon list")
        return 2 if only else 0
    for a in targets:
        print(f"→ {a['name']}: learn")
    rc, rows = _timed(root, targets, "learn", "learn")
    total = sum(r["seconds"] for r in rows)
    waiting = sum(r["pending"] for r in rows)
    parts = ", ".join(f"{r['name']} {r['seconds']:.1f} s" for r in rows)
    if waiting:
        print(f"learn, part 1 of 2 — scripts: {total:.1f} s ({parts}), no model calls. Part 2: {waiting} items for an "
              "agent in the session (Confluence through MCP, the cheap model) — that part costs tokens; the full cost "
              "of this learn after it is done: tf addon report")
    else:
        print(f"learn: {total:.1f} s ({parts}), no model calls — nothing left for an agent, so this was the whole cost")
    return rc


def refresh(root: Path) -> int:
    targets = [a for a in _order(installed(root)) if a["ok"] and _provides(a).get("refresh")]
    return _timed(root, targets, "refresh", "refresh")[0] if targets else 0


def report(root: Path, every: bool, as_json: bool) -> int:
    """The last learn (or every run with --all): script time per add-on, and the session work after it — subagents
    whose brief has the line "Class: addon" (logged by the factory's log_usage hook) — with tokens and cost."""
    import importlib.util
    from datetime import datetime
    runs = []
    for line in (root / LOG).read_text(encoding="utf-8").splitlines() if (root / LOG).is_file() else []:
        try:
            runs.append(json.loads(line))
        except ValueError:
            continue
    learns = [r for r in runs if r.get("event") == "learn"]
    if not learns:
        print("ℹ No learn recorded yet (.tf/logs/addons.jsonl) — run: tf learn")
        return 0
    spec = importlib.util.spec_from_file_location("tf_cost_report", Path(__file__).resolve().parent / "cost_report.py")
    cr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cr)
    prices = config(root).get("prices_usd_per_mtok") or {}
    logs = root / ".tf" / "logs"
    deleg = [d for d in cr.read_jsonl(logs / "delegation.jsonl", None) if (d.get("klass") or "").lower() == "addon"]
    usage = {u["agent_id"]: u for u in cr.read_jsonl(logs / "usage.jsonl", None)
             if u.get("event") == "SubagentStop" and u.get("agent_id")}
    out = []
    for i, lr in enumerate(learns if every else learns[-1:]):
        idx = learns.index(lr)
        start = datetime.fromisoformat(lr["ts"])
        end = datetime.fromisoformat(learns[idx + 1]["ts"]) if idx + 1 < len(learns) else None
        later = [r for r in runs if r.get("event") == "refresh" and start < datetime.fromisoformat(r["ts"])
                 and (end is None or datetime.fromisoformat(r["ts"]) < end)]
        work = [d for d in deleg if d.get("ts") and start <= datetime.fromisoformat(d["ts"])
                and (end is None or datetime.fromisoformat(d["ts"]) < end)]
        used = [usage[d["agent_id"]] for d in work if d.get("agent_id") in usage]
        tok = {k: sum(u.get(k) or 0 for u in used) for k in ("input", "output", "cache_read", "cache_write")}
        costs = [cr.record_cost(u, prices) for u in used]
        cost = sum(c for c in costs if c is not None) if used and all(c is not None for c in costs) else None
        secs = [d.get("duration_ms") for d in work if d.get("duration_ms")]
        out.append({"learn_at": lr["ts"], "script_seconds": lr["seconds"],
                    "addons": {a["name"]: a["seconds"] for a in lr.get("addons", [])},
                    "pending_after_learn": sum(a.get("pending", 0) for a in lr.get("addons", [])),
                    "refresh_runs": len(later), "refresh_seconds": round(sum(r["seconds"] for r in later), 2),
                    "session_agents": len(work), "session_agents_measured": len(used),
                    "session_seconds": round(sum(secs) / 1000, 1) if secs else None,
                    "tokens": tok, "tokens_total": sum(tok.values()), "cost_usd": cost,
                    "prices": bool(prices)})
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    for r in out:
        print(f"learn {r['learn_at']}")
        print(f"  1. scripts: {r['script_seconds']:.1f} s (" + ", ".join(f"{n} {s:.1f} s" for n, s in r["addons"].items())
              + f"), no model calls; later refresh: {r['refresh_runs']}× {r['refresh_seconds']:.1f} s")
        if r["session_agents"]:
            t = r["tokens"]
            print(f"  2. agent work (subagents \"Class: addon\"): {r['session_agents']} "
                  f"({r['session_agents_measured']} measured)"
                  + (f", {r['session_seconds']} s" if r["session_seconds"] else "")
                  + f"; tokens {r['tokens_total']:,} (in {t['input']:,}, out {t['output']:,}, cache read "
                  f"{t['cache_read']:,}, cache write {t['cache_write']:,})")
            total_s = r["script_seconds"] + r["refresh_seconds"] + (r["session_seconds"] or 0)
            print(f"  total: {total_s:.1f} s, {r['tokens_total']:,} tokens"
                  + (f", ${r['cost_usd']:.4f}" if r["cost_usd"] is not None else
                     ", cost: set prices_usd_per_mtok in .tf/config/config.yaml" if not r["prices"] else ""))
        elif r["pending_after_learn"]:
            print(f"  2. agent work: not done yet ({r['pending_after_learn']} items wait) — the cost so far is part 1 only")
        else:
            print("  2. agent work: none needed — total: part 1, no tokens")
    return 0


def check(root: Path, base: str | None, as_json: bool) -> int:
    results = []
    for a in installed(root):
        if not a["ok"] or not _provides(a).get("check"):
            continue
        r = run(root, a, "check", base=base, capture=True)
        entry = {"addon": a["name"], "exit": r.returncode, "blocking": r.returncode == 1}
        try:
            entry["report"] = json.loads(r.stdout) if r.stdout.strip() else None
        except ValueError:
            entry["report"] = r.stdout[-4000:]
        if r.returncode not in (0, 1):
            entry["error"] = (r.stderr or "")[-1000:]
        results.append(entry)
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for e in results:
            mark = "✗" if e["blocking"] else ("⚠" if e.get("error") else "✓")
            print(f"{mark} {e['addon']}: check exit {e['exit']}" + (f" — {e['error'].strip()}" if e.get("error") else ""))
        if not results:
            print("ℹ No installed add-on provides `check`")
    return 1 if any(e["blocking"] for e in results) else 0


def status(root: Path) -> list[str]:
    """Problems for tf doctor (empty: all fine or no add-ons)."""
    return [f"add-on {a['name']}: {a['problem']}" for a in installed(root) if not a["ok"] or a.get("incomplete")]


def cmd_list(root: Path, as_json: bool) -> int:
    rows = []
    for a in installed(root):
        p = _provides(a)
        plan = p.get("plan")
        waiting = next((len(x["items"]) for x in pending(root) if x["addon"] == a["name"]), 0)
        rows.append({"name": a["name"], "version": a["meta"].get("version"), "ok": a["ok"], "problem": a["problem"],
                     "dir": (ADDONS / a["name"]).as_posix(), "provides": sorted(p),
                     "plan": (ADDONS / a["name"] / plan).as_posix() if plan and (a["dir"] / plan).exists() else None,
                     "pending": waiting,
                     "pending_file": (ADDONS / a["name"] / p["pending"]).as_posix() if waiting else None})
    if as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("ℹ No add-ons. Add one: tf addon add <name | path | git URL>")
    for r in rows:
        state = "✓" if r["ok"] and not r["problem"] else f"⚠ {r['problem']}"
        print(f"{state} {r['name']} {r['version'] or '?'} — provides: {', '.join(r['provides']) or 'nothing'}"
              + ("" if r["plan"] or not r["ok"] else "  (no output yet: tf learn)")
              + (f"  — {r['pending']} items wait for the session (MCP tool or cheap model): {r['pending_file']}"
                 if r["pending"] else ""))
    return 0


def main(argv: list[str]) -> int:
    root = Path.cwd()
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "list":
        return cmd_list(root, "--json" in rest)
    if cmd == "add" and len(rest) == 1:
        return add(root, rest[0])
    if cmd == "remove" and len(rest) == 1:
        return remove(root, rest[0])
    if cmd == "sync":
        sync(root)
        return 0
    if cmd == "learn":
        return learn(root, rest[0] if rest else None)
    if cmd == "refresh":
        return refresh(root)
    if cmd == "report":
        return report(root, "--all" in rest, "--json" in rest)
    if cmd == "check":
        base = rest[rest.index("--base") + 1] if "--base" in rest and rest.index("--base") + 1 < len(rest) else None
        return check(root, base, "--json" in rest)
    if cmd == "run" and len(rest) >= 2:
        a = next((x for x in installed(root) if x["name"] == rest[0]), None)
        if not a or not a["ok"]:
            print(f"✗ No usable add-on {rest[0]!r}")
            return 2
        r = run(root, a, rest[1], rest[2:])
        if r is None:
            print(f"✗ {rest[0]} does not provide {rest[1]!r}")
            return 2
        return r.returncode
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""
Updates the team factory in this project, like a software update (standard library only).

  python3 .tf/factory/update.py --check                      # is there a new version and what changed (changes nothing)
  python3 .tf/factory/update.py                              # show the plan, ask, update
  python3 .tf/factory/update.py --yes                        # no question (e.g. in a script)
  python3 .tf/factory/update.py --source <source>            # set the source (remembered in the manifest)
  python3 .tf/factory/update.py --yes --accept-audit         # apply despite high-severity skill audit findings
  python3 .tf/factory/update.py --full-check                 # all factory tests here, in parallel (also after an update)
  python3 .tf/factory/update.py --rollback                   # go back to the state before the last update (copy in .tf/backup/)
  python3 .tf/factory/update.py --auto on|off                # automatic PATCH/MINOR releases (session start hook or a PR workflow)
  python3 .tf/factory/update.py --auto-run                   # one automatic run (the session start hook runs it in the background)
  python3 .tf/factory/update.py --ci --source <git URL>      # CI run (the team-factory-update workflow opens a PR from it)
  python3 .tf/factory/update.py --packs a,b|all|none         # change packs (also --add x, --remove y); same version is re-applied
  python3 .tf/factory/update.py --pack-dir <dir|git URL> --add <pack>   # a pack from outside the factory (remembered)
  python3 .tf/factory/update.py --trust-pack <pack>         # consent to an external pack's changed content
  python3 .tf/factory/update.py --layout default|plugin      # classic layout (.claude/, every session and the Desktop
                                                             # app load it) or the opt-in plugin layout (only `tf code`)
Before updating, the skills of the new version are audited (`skill_audit.py` from the INSTALLED version, not the
downloaded one): high-severity findings stop an update with `--yes` and need explicit confirmation interactively.
A foreign skill (with `skill-origin.json`) without a current class B verdict in `.claude/skill-security.json` is one.

Source of the new version (first available): `--source`, environment variable `TEAM_FACTORY`, the `source` entry
in `.claude/factory-manifest.json`. Relative paths are resolved from the current directory. It can be:
  - the factory directory (e.g. ~/tools/team-factory, kept current with `git pull`),
  - a .zip file with the factory (e.g. ~/Downloads/team-factory.zip),
  - a git repository URL (https://… or git@…): without a suffix the latest release (highest `vX.Y.Z` tag),
    with `#branch-or-tag` exactly that state (e.g. `#main` — unreleased changes, `#v2.7.0` — a pinned version).
The update runs the installer of the NEW version (`core/factory/install.py` in the source) — use only a source you trust.

What an update does: see `python3 <source>/core/factory/install.py --help` (manifest description). Your own skills,
personas, roles and traits stay; factory files changed in the project are overwritten (like node_modules — make
changes in the factory repository); your settings in `.tf/config/config.yaml` stay and new keys are appended.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

for _stream in (sys.stdout, sys.stderr):  # Windows: the cp1250 code page lacks “✓”, “⚠” — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")  # child processes (build.py, tests, hooks) also write and read UTF-8

sys.dont_write_bytecode = True   # engine in .tf/factory/ without __pycache__ (like node_modules — code only)
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # project directory (.tf/factory/ lives inside the project)
MANIFEST = ROOT / ".claude" / "factory-manifest.json"


def _semver():
    """The SemVer module from the core-semver skill (precedence per semver.org, including prerelease versions)."""
    import importlib.util
    p = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "core-semver" / "scripts" / "semver.py"
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location("ctf_semver", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def newer_than(a: str, b: str) -> int:
    """1 when a > b; -1 when a < b; 0 when equal — per SemVer 2.0.0 (fallback: plain X.Y.Z numbers)."""
    sv = _semver()
    try:
        if sv:
            return sv.compare(a.strip().lstrip("v"), b.strip().lstrip("v"))
    except ValueError:
        pass
    x, y = vtuple(a), vtuple(b)
    return (x > y) - (x < y)


def is_git(src: str) -> bool:
    """A git address, as install.py takes it for --pack-dir (file:// included: a local repository by URL)."""
    return src.startswith(("https://", "http://", "git@", "ssh://", "file://")) or src.split("#")[0].endswith(".git")


def missing_factory(root: Path) -> list[str]:
    """Factory files of the manifest that are gone but the factory needs (deleted, blocked by antivirus, a broken copy).
    The rules come from the engine's installer (install.missing_required); without it: the engine and the hooks."""
    files = (read_manifest(root / ".claude" / "factory-manifest.json") or {}).get("files") or {}
    try:
        spec = importlib.util.spec_from_file_location("tf_install_rules", root / ".tf" / "factory" / "install.py")
        inst = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inst)
        return inst.missing_required(root, files)
    except Exception:  # noqa: BLE001 — an engine without missing_required (older) or a broken installer
        return sorted(r for r in files if isinstance(r, str) and r.startswith((".tf/factory/", ".claude/hooks/"))
                      and not (root / r).exists())


def read_manifest(path: Path) -> dict | None:
    """The manifest as a dict; None when it is missing or unreadable (cut off by an interrupted run, edited by hand)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def normalize(src: str) -> str:
    """Turns a local path into an absolute one (counted from the current directory), leaves a git address unchanged."""
    return src if is_git(src) else str(Path(src).expanduser().resolve())


def release_tags(url: str, timeout: float | None = None) -> list[str] | None:
    """Release tags `vX.Y.Z` in the repository (without prereleases); None on error."""
    try:
        r = subprocess.run(["git", "ls-remote", "--tags", "--refs", url, "v*"], capture_output=True, text=True,
                           timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return [m.group(1) for m in re.finditer(r"refs/tags/(v\d+\.\d+\.\d+)$", r.stdout, re.M)]


def latest_tag(url: str, timeout: float | None = None) -> str | None:
    """The highest release tag `vX.Y.Z` in the repository; None when there are no tags or on error."""
    tags = release_tags(url, timeout)
    if not tags:
        return None
    from functools import cmp_to_key
    return max(tags, key=cmp_to_key(newer_than))


def version_pin(root: Path = ROOT) -> str | None:
    """`update.pin` from the configuration layers (the company pins the factory version, decision 5 of the Suite plan):
    X.Y.Z, or None when empty or not a version."""
    try:
        spec = importlib.util.spec_from_file_location("tf_packs_pin", Path(__file__).resolve().parent / "packs.py")
        packs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(packs)
        value = str((packs.load_config(root).get("update") or {}).get("pin") or "").strip()
    except Exception:  # noqa: BLE001 — an unreadable configuration means: no pin
        return None
    return value.lstrip("v") if re.fullmatch(r"v?\d+\.\d+\.\d+", value) else None


def release_ref(url: str, timeout: float | None = None, quiet: bool = False) -> str | None:
    """The release tag to fetch: the pinned version (`update.pin`) or the highest release."""
    pin = version_pin()
    if pin:
        if not quiet:
            print(f"ℹ Pinned release: v{pin} (update.pin).")
        return f"v{pin}"
    return latest_tag(url, timeout)


def auto_target(tags: list[str], current: str, skip=(), pin: str | None = None) -> tuple[str | None, str | None]:
    """(the auto-update target, the highest newer MAJOR release): the target is the highest PATCH/MINOR release newer than `current`
    within the same major version, skipping versions from `skip`; the auto-updater only reports MAJOR. With `pin`
    (`update.pin`) nothing above the pinned version is a target or reported."""
    from functools import cmp_to_key
    key = cmp_to_key(newer_than)
    versions = [t[1:] for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    if pin:
        versions = [v for v in versions if newer_than(v, pin) <= 0]
    newer = [v for v in versions if newer_than(v, current) > 0]
    same = [v for v in newer if vtuple(v)[0] == vtuple(current)[0] and v not in skip]
    major = [v for v in newer if vtuple(v)[0] > vtuple(current)[0]]
    return (max(same, key=key) if same else None), (max(major, key=key) if major else None)


def installer_of(new: Path) -> Path:
    """The installer in the downloaded factory version (core/factory/install.py)."""
    return new / "core" / "factory" / "install.py"


META_PATHS = ("/core/factory/VERSION", "/core/factory/CHANGELOG.md", "/core/factory/install.py")


def _sparse_clone(url: str, ref: str, dest: Path) -> bool:
    """Only the META_PATHS files (version and changelog for --check): without downloading the whole repository."""
    cmd = ["git", "clone", "--depth", "1", "--quiet", "--filter=blob:none", "--no-checkout"] + \
        (["--branch", ref] if ref else []) + [url, str(dest)]
    if subprocess.run(cmd, capture_output=True, text=True).returncode != 0:
        return False
    for step in (["sparse-checkout", "set", "--no-cone", *META_PATHS], ["checkout", "--quiet"]):
        if subprocess.run(["git", "-C", str(dest), *step], capture_output=True, text=True).returncode != 0:
            return False
    return (dest / "core" / "factory" / "VERSION").is_file()


def fetch(src: str, tmp: Path, meta_only: bool = False) -> Path:
    """Returns the root directory of the new factory version (containing core/factory/install.py).

    From a git repository without `#ref` it fetches the latest release (tag vX.Y.Z), and without tags — the default branch.
    `meta_only` (for --check): only the version, changelog and installer — the rest of the repository is not fetched; when git
    does not support partial fetch, it fetches everything as before."""
    if is_git(src):
        url, _, ref = src.partition("#")
        if not ref:
            pinned = version_pin()
            ref = release_ref(url) or ""
            if not pinned:
                print(f"ℹ Latest release: {ref} (unreleased changes: {url}#main)." if ref
                      else "ℹ The repository has no vX.Y.Z release tags — fetching the default branch.")
        if meta_only and _sparse_clone(url, ref, tmp / "meta"):
            base = tmp / "meta"
        else:
            cmd = ["git", "clone", "--depth", "1", "--quiet"] + (["--branch", ref] if ref else []) + [url, str(tmp / "repo")]
            for attempt in range(3):   # a dropped connection (RPC failed, early EOF — schannel on Windows) is retried
                r = subprocess.run(cmd, capture_output=True, text=True)
                if r.returncode == 0:
                    break
                shutil.rmtree(tmp / "repo", ignore_errors=True)
                if attempt < 2:
                    print(f"ℹ Download interrupted, retrying ({attempt + 2}/3)")
                    time.sleep(3 * (attempt + 1))
            if r.returncode != 0:
                sys.exit(f"✗ Could not fetch {src}:\n{r.stderr.strip()}\n  'RPC failed' or 'early EOF': the connection "
                         "dropped — run it again (on Windows also: git config --global http.sslBackend openssl).")
            base = tmp / "repo"
    else:
        p = Path(src).expanduser().resolve()
        if p.is_file() and p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                for name in z.namelist():                      # protection against paths outside the directory (zip slip)
                    if name.startswith("/") or ".." in Path(name).parts:
                        sys.exit(f"✗ Suspicious path in the archive: {name}")
                z.extractall(tmp / "zip")
            base = tmp / "zip"
        elif p.is_dir():
            base = p
        else:
            sys.exit(f"✗ Source not found: {src}")
    found = [d.parent.parent.parent for d in base.rglob("core/factory/install.py") if "node_modules" not in d.parts]
    if not found:
        sys.exit(f"✗ No factory in {src} (core/factory/install.py is missing).")
    new = min(found, key=lambda d: len(d.parts))
    if new.resolve() == ROOT:
        sys.exit("✗ The source points at this project — give the factory directory, archive or repository.")
    return new


CHECK_EVERY = 86400            # notice: the source is queried at most once a day
RETRY_FAILED = 3600            # after a failed query (no network) — again after an hour


def available_version(src: str, timeout: float = 5) -> str | None:
    """The version available in the source without downloading the whole factory; None when unknown or the source is pinned to `#ref`."""
    if is_git(src):
        url, _, ref = src.partition("#")
        if ref:
            return None
        tag = release_ref(url, timeout=timeout, quiet=True)
        return tag.lstrip("v") if tag else None
    p = Path(src).expanduser()
    try:
        if p.is_file() and p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                names = sorted((n for n in z.namelist() if n == "core/factory/VERSION" or n.endswith("/core/factory/VERSION")),
                               key=lambda n: n.count("/"))
                return z.read(names[0]).decode("utf-8").strip() if names else None
        v = p / "core" / "factory" / "VERSION"
        return v.read_text(encoding="utf-8").strip() if v.is_file() else None
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError):
        return None


def notice(root: Path, env: dict | None = None, cache_dir: Path | None = None, now: float | None = None,
           timeout: float = 5) -> str | None:
    """A message about a newer factory release for project `root`, or None (SessionStart hook: update_notice.py).

    The source as for an update (TEAM_FACTORY, then `source` from the manifest); the query result is remembered for a day
    in the user's cache directory, shared across projects. CTF_UPDATE_CHECK=0 disables it. Never raises an exception."""
    import time
    env = os.environ if env is None else env
    try:
        if env.get("CTF_UPDATE_CHECK", "1").strip().lower() in ("0", "false", "nie", "no", "off"):
            return None
        man_p = root / ".claude" / "factory-manifest.json"
        if not man_p.is_file():
            return None
        manifest = json.loads(man_p.read_text(encoding="utf-8"))
        current = manifest.get("version", "0.0.0")
        src = env.get("TEAM_FACTORY") or manifest.get("source")
        if not src:
            return None
        src = src if is_git(src) else str(Path(src).expanduser().resolve())
        now = time.time() if now is None else now
        if cache_dir is None:
            base = env.get("XDG_CACHE_HOME") or str(Path(env.get("HOME") or Path.home()) / ".cache")
            cache_dir = Path(base) / "team-factory"
        cache_p = cache_dir / "update-check.json"
        try:
            cache = json.loads(cache_p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        rec = cache.get(src) or {}
        age = now - rec.get("checked", -1e18)
        if 0 <= age < (CHECK_EVERY if rec.get("latest") else RETRY_FAILED):
            latest = rec.get("latest")
        else:
            latest = available_version(src, timeout=timeout)
            cache[src] = {"checked": now, "latest": latest}
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache_p.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass
        if not latest or newer_than(latest, current) <= 0:
            return None
        major = " — a MAJOR release (backward-incompatible changes, read „Breaking”)" \
            if vtuple(latest)[0] > vtuple(current)[0] else ""
        return (f"New team factory version available: {latest} (installed {current}){major}. "
                "What changed: python3 .tf/factory/update.py --check · update: python3 .tf/factory/update.py "
                "(or /core-factory-update).")
    except Exception:  # the message is an extra — it never breaks the session start
        return None


def changelog_since(new: Path, current: str) -> str:
    p = new / "core" / "factory" / "CHANGELOG.md"
    if not p.exists():
        return ""
    out, keep = [], False
    for line in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## \[?(\d+\.\d+\.\d+[0-9A-Za-z.+-]*)", line)
        if m:
            keep = newer_than(m.group(1), current) > 0
        if keep:
            out.append(line)
    return "\n".join(out).strip()


def audit_new(new_root: Path, root: Path | None = None) -> tuple[int, list[str]]:
    """Audit of the downloaded version's skills with the tool from the installed version (the downloaded tool could lie).
    A foreign skill (skill-origin.json) also needs a current class B verdict in the project's
    .claude/skill-security.json (SA3; an older installed tool without that check: the static audit only)."""
    import importlib.util
    tool = Path(__file__).resolve().parent / "skill_audit.py"
    skill_dirs = [d for d in [new_root / "core" / "skills", *sorted((new_root / "packs").glob("*/skills")),
                  *sorted((new_root / "modes").glob("*/skills"))] if d.is_dir()]
    if not tool.exists() or not skill_dirs:
        return 0, []
    spec = importlib.util.spec_from_file_location("skill_audit_installed", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    high, lines = 0, []
    foreign = getattr(mod, "foreign_findings", lambda _root, _d: [])
    for d in [x for sd in skill_dirs for x in mod.find_skills(sd)]:
        for f in mod.audit_skill(d)["findings"] + foreign(root or Path.cwd(), d):
            if f["severity"] in ("high", "medium"):
                high += f["severity"] == "high"
                lines.append(f"  {'✗' if f['severity'] == 'high' else '⚠'} {d.name}: {f['code']} — {f['file']}:{f['line']} "
                             f"{f['message']}")
    return high, lines


BACKUP_DIR = Path(".tf") / "backup"
BACKUP_KEEP = 3
BACKUP_EXTRA = (".claude/settings.json", ".claude/settings.local.json", "CLAUDE.md", "CLAUDE.local.md", ".gitignore",
                ".claude/factory-manifest.json")


def _sha(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _factory_new(root: Path, rels) -> list[str]:
    return sorted(r + ".factory-new" for r in rels if (root / (r + ".factory-new")).is_file())


def backup(root: Path, now: float | None = None) -> Path:
    """A full copy before the update: files from the manifest, settings, CLAUDE.md, .gitignore and the manifest, into
    `.tf/backup/<date>-v<version>/` with a `backup.json` marker. The last 3 such copies are kept
    (directories without the marker — files removed by the installer — are not touched)."""
    import shutil
    import time
    manifest = read_manifest(root / ".claude" / "factory-manifest.json") or {}   # unreadable: settings and the file itself
    version = manifest.get("version", "0.0.0")
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() if now is None else now))
    base = root / BACKUP_DIR
    dest, n = base / f"{stamp}-v{version}", 1
    while dest.exists():
        n += 1
        dest = base / f"{stamp}-v{version}-{n}"
    files = [r for r in [*manifest.get("files", {}), *BACKUP_EXTRA] if (root / r).is_file()]
    for rel in files:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, dest / rel)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "backup.json").write_text(json.dumps({
        "version": version, "files": files, "factory_new": _factory_new(root, manifest.get("files", {})),
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for old in sorted(d for d in base.iterdir() if (d / "backup.json").is_file())[:-BACKUP_KEEP]:
        shutil.rmtree(old, ignore_errors=True)
    return dest


PREFLIGHT_DIRS = (".claude", ".claude/skills", ".claude/hooks", ".claude/agents/_generated", ".claude/tests", ".tf/factory")
PREFLIGHT_FILES = (".claude/settings.json", ".claude/factory-manifest.json", "CLAUDE.md", ".git/info/exclude")


def unwritable(root: Path) -> list[str]:
    """Existing paths the update writes to where writing fails (e.g. the agent's Bash sandbox).
    Checks with a temporary trial file in the directory and by opening the file for append — without changing content."""
    bad = []
    for rel in PREFLIGHT_DIRS:
        d = root / rel
        if not d.exists():
            continue
        try:
            fd, tmp = tempfile.mkstemp(prefix=".ctf-probe-", dir=d)
            os.close(fd)
            os.unlink(tmp)
        except OSError:
            bad.append(rel + "/")
    for rel in PREFLIGHT_FILES:
        p = root / rel
        if not p.exists():
            continue
        try:
            open(p, "a").close()
        except OSError:
            bad.append(rel)
    return bad


def preflight(root: Path, command: str) -> tuple[int, str]:
    """Before the first write: when something cannot be written, abort instead of leaving the installation half-done."""
    bad = unwritable(root)
    if not bad:
        return 0, ""
    return 2, ("✗ Cannot write: " + ", ".join(bad) + " — nothing was changed.\n"
               "The update changes skills, hooks and settings, and the agent's Bash sandbox blocks that on purpose.\n"
               f"Run the command yourself in a terminal (outside Claude Code): {command}")


def rollback(root: Path) -> tuple[int, str]:
    """`--rollback`: returns to the state from the last copy. It removes files added by the update only when you did not
    change them; it also removes the `.factory-new` files created during the update."""
    import shutil
    base = root / BACKUP_DIR
    copies = sorted(d for d in base.iterdir() if (d / "backup.json").is_file()) if base.is_dir() else []
    if not copies:
        return 2, f"✗ No backup in {BACKUP_DIR.as_posix()} — nothing to roll back to."
    src = copies[-1]
    try:
        meta = json.loads((src / "backup.json").read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as e:
        return 2, (f"✗ The last backup {src.relative_to(root).as_posix()} is damaged (backup.json: {e}) — nothing was "
                   "changed. Copy the files you need from it by hand, or move it out of "
                   f"{BACKUP_DIR.as_posix()}/ to roll back to the backup before it.")
    absent = [rel for rel in meta.get("files", []) if not (src / rel).is_file()]
    if absent:
        return 2, (f"✗ The last backup {src.relative_to(root).as_posix()} is incomplete ({len(absent)} files missing, "
                   f"e.g. {absent[0]}) — nothing was changed. Copy the files you need from it by hand, or move it out "
                   f"of {BACKUP_DIR.as_posix()}/ to roll back to the backup before it.")
    man_p = root / ".claude" / "factory-manifest.json"
    current = read_manifest(man_p) or {}
    cur_files = current.get("files", {})
    kept = set(meta.get("files", []))
    for rel in _factory_new(root, cur_files):
        if rel not in meta.get("factory_new", []):
            (root / rel).unlink()
    left = []
    for rel, h in cur_files.items():
        p = root / rel
        if rel in kept or not p.is_file():
            continue
        if _sha(p) == h:
            p.unlink()
        else:
            left.append(rel)
    for rel in meta.get("files", []):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, root / rel)
    if current.get("layout") == "plugin" and man_p.is_file():
        try:                               # back from the factory mode: the old layout stays on the next update
            restored = json.loads(man_p.read_text(encoding="utf-8"))
            if "layout" not in restored:
                restored["layout"] = "default"
                man_p.write_text(json.dumps(restored, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        except (OSError, ValueError):
            pass
    build = root / ".tf" / "factory" / "build.py"
    if build.is_file():                    # agents are generated, not copied: rebuild them for the restored layout
        subprocess.run([sys.executable, str(build)], cwd=root, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300)
    msg = (f"✓ Restored version {meta.get('version')} (was {current.get('version', '?')}) from "
           f"{src.relative_to(root).as_posix()}. Restart Claude Code.")
    if left:
        msg += "\nKeeping files added by the update that you changed: " + ", ".join(sorted(left))
    return 0, msg


WORKFLOW = Path(".github") / "workflows" / "team-factory-update.yml"
WORKFLOW_TEMPLATE = (Path(".tf") / "factory") / "templates" / "team-factory-update.yml"


def set_auto(root: Path, on: bool, env: dict | None = None) -> tuple[int, str]:
    """`--auto on|off`: private mode — the `auto_update` flag in the manifest (installs the session-start hook); team mode —
    the `.github/workflows/team-factory-update.yml` workflow (a weekly PR) and the same flag. The source must be a
    git repository without `#ref` — the auto-updater installs releases only (tags vX.Y.Z)."""
    env = os.environ if env is None else env
    man_p = root / ".claude" / "factory-manifest.json"
    if not man_p.is_file():
        return 2, "✗ No .claude/factory-manifest.json — the factory is not installed in this project."
    manifest = json.loads(man_p.read_text(encoding="utf-8"))
    shared = manifest.get("mode") == "shared"
    wf = root / WORKFLOW
    lines = []
    if on:
        src = env.get("TEAM_FACTORY") or manifest.get("source") or ""
        if not is_git(src) or "#" in src:
            return 2, ("✗ Automatic updates need a git repository source with vX.Y.Z release tags "
                       f"(no #branch), but it is: {src or 'none'}. Set it: python3 .tf/factory/update.py --source <git URL>")
        if shared:
            tpl = root / WORKFLOW_TEMPLATE
            if not tpl.is_file():
                return 2, f"✗ Template {WORKFLOW_TEMPLATE} is missing — update the factory."
            wf.parent.mkdir(parents=True, exist_ok=True)
            wf.write_text(tpl.read_text(encoding="utf-8").replace("__CTF_SOURCE__", src), encoding="utf-8")
            lines += [f"Added {WORKFLOW.as_posix()} — commit it. Once a week it opens a PR with a new PATCH/MINOR "
                      "release when the tests and `build.py check` pass (MAJOR is only reported).",
                      "Enable in the repository: Settings → Actions → General → Workflow permissions → "
                      "„Allow GitHub Actions to create and approve pull requests”."]
        else:
            lines.append("New PATCH/MINOR releases install at session start (in the background, active from the next "
                         "session); MAJOR is only reported. History: .tf/logs/update.jsonl.")
    elif shared and wf.exists():
        wf.unlink()
        lines.append(f"Removed {WORKFLOW.as_posix()} — commit the change.")
    manifest["auto_update"] = on
    man_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    head = "✓ Automatic factory updates enabled." if on else "✓ Automatic factory updates disabled."
    return 0, "\n".join([head] + lines)


LOG = Path(".tf") / "logs" / "update.jsonl"
SEEN = Path(".tf") / "logs" / "update.seen"
LOCK = Path(".tf") / "logs" / "update.lock"
LOCK_STALE = 3600              # a lock older than an hour is a trace of an interrupted run
SKIP_STATUSES = ("tests_failed", "install_failed", "audit_blocked")


def _log(root: Path) -> list[dict]:
    p = root / LOG
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _append_log(root: Path, entry: dict) -> None:
    p = root / LOG
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _lock(root: Path, now: float) -> bool:
    p = root / LOCK
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        if p.exists() and now - p.stat().st_mtime > LOCK_STALE:
            p.unlink()
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError:
        return False
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return True


def auto_run(root: Path, env: dict | None = None, now: float | None = None, timeout: float = 20) -> dict:
    """One auto-update run (private mode, in the background from session start): the highest PATCH/MINOR release → skill audit →
    copy → installer → factory tests; red tests or an installer error → return to the copy and skip the version.
    The result (other than “nothing new”) goes to `.tf/logs/update.jsonl`; `pending_messages` shows it."""
    import time
    env = os.environ if env is None else env
    now = time.time() if now is None else now
    man_p = root / ".claude" / "factory-manifest.json"
    manifest = json.loads(man_p.read_text(encoding="utf-8")) if man_p.is_file() else {}
    if manifest.get("auto_update") is not True:
        return {"status": "off"}
    if not _lock(root, now):
        return {"status": "locked"}
    try:
        return _auto_run(root, manifest, env, now, timeout)
    finally:
        (root / LOCK).unlink(missing_ok=True)


def _auto_run(root: Path, manifest: dict, env, now: float, timeout: float) -> dict:
    src = env.get("TEAM_FACTORY") or manifest.get("source") or ""
    if not is_git(src) or "#" in src:
        return {"status": "no_source"}
    tags = release_tags(src, timeout)
    if tags is None:
        return {"status": "offline"}
    current = manifest.get("version", "0.0.0")
    skip = [e.get("to") for e in _log(root) if e.get("status") in SKIP_STATUSES]
    target, major = auto_target(tags, current, skip, pin=version_pin())
    if not target:
        return {"status": "none", "major": major}
    entry = {"ts": int(now), "from": current, "to": target, "major": major}

    def done(status: str, **extra) -> dict:
        entry.update(status=status, **extra)
        _append_log(root, entry)
        return entry

    with tempfile.TemporaryDirectory(prefix="tf-auto-") as t:
        try:
            new = fetch(f"{src}#v{target}", Path(t))
        except SystemExit as e:
            return done("install_failed", error=str(e.code))
        high, findings = audit_new(new, root)
        if high:
            return done("audit_blocked", findings=findings)
        backup(root, now)
        r = subprocess.run([sys.executable, str(installer_of(new)), str(root), "--update", "--source", src],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            rollback(root)
            return done("install_failed", error=(r.stderr or r.stdout).strip()[-500:])
        notes = changelog_since(new, current)
    failed = _run_tests(root)
    if failed:
        rollback(root)
        return done("tests_failed", failed=failed)
    man = json.loads((root / ".claude" / "factory-manifest.json").read_text(encoding="utf-8"))
    return done("installed", notes=notes, factory_new=_factory_new(root, man.get("files", {})))


def _one_test(root: Path, test: Path) -> tuple[str, bool, str]:
    try:
        res = subprocess.run([sys.executable, str(test)], cwd=root, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=600)
        return test.name, res.returncode == 0, (res.stdout.strip().splitlines() or ["?"])[-1]
    except subprocess.TimeoutExpired:
        return test.name, False, "przekroczono 600 s"


def run_tests(root: Path, workers: int | None = None, report=None) -> list[str]:
    """Factory tests in the project (`.claude/tests/test_*.py`) in parallel (each runs in a separate temporary directory);
    returns the names of the red ones. Measurement 2026-11-16: 99 tests in sequence 518 s, in 8 threads 177 s."""
    import concurrent.futures as cf
    tests = sorted((root / ".claude" / "tests").glob("test_*.py"))
    workers = workers or max(2, min(8, (os.cpu_count() or 2) * 2))
    with cf.ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(lambda t: _one_test(root, t), tests))
    for name, ok, last in results:
        if report:
            report(name, ok, last)
    return [name for name, ok, _ in results if not ok]


_run_tests = run_tests


def quick_check(root: Path) -> list[str]:
    """A quick check after an update (a few seconds instead of the full factory tests, which passed in the release CI):
    the engine scripts and hooks compile, `build.py check` passes. Returns problems."""
    problems = []
    for d in (root / ".tf" / "factory", root / ".claude" / "hooks"):
        for f in sorted(d.rglob("*.py")) if d.is_dir() else []:
            if "_vendor" in f.parts:
                continue
            try:
                compile(f.read_text(encoding="utf-8"), str(f), "exec")   # without writing .pyc
            except (SyntaxError, ValueError, OSError) as e:
                problems.append(f"{f.relative_to(root).as_posix()}: {e}")
    build = root / ".tf" / "factory" / "build.py"
    if build.is_file():
        r = subprocess.run([sys.executable, str(build), "check"], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600)
        if r.returncode != 0:
            tail = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()][-3:]
            problems.append("build.py check: " + " | ".join(tail))
    return problems


PR_BODY = Path(".tf") / "logs" / "update-pr.md"
WORKFLOWS = Path(".github") / "workflows"


FACTORY_LOCK = Path(".claude") / "factory-lock.json"


def lock_manifest(root: Path) -> dict | None:
    """Update base from the committed `.claude/factory-lock.json` (team installation, version ≥ 5.58.3): the version,
    overlays and factory file hashes as they are in the repository. None when there is no lock or it is unreadable."""
    try:
        lock = json.loads((root / FACTORY_LOCK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(lock, dict) or not isinstance(lock.get("files"), dict) or not lock.get("version"):
        return None
    return {"version": lock["version"], "mode": "shared", "packs": {p: "0.0.0" for p in lock.get("packs") or []},
            "offered": lock.get("offered") or [], "files": lock["files"]}


def _ci_manifest(root: Path, src: str) -> dict:
    """The manifest for CI. In team mode it is in .gitignore, so it is absent after checkout. The base is then the committed
    `.claude/factory-lock.json` (file hashes as they are in the repository — including those the previous update
    skipped). Without the lock (installations from before 5.58.3) the manifest is recreated by the installer of the version from `.tf/factory/VERSION`
    (tag v<version>) run on an empty directory — this assumes the project files have exactly that version."""
    man_p = root / ".claude" / "factory-manifest.json"
    if man_p.is_file():
        return json.loads(man_p.read_text(encoding="utf-8"))
    manifest = lock_manifest(root)
    if manifest:
        print(f"ℹ No local manifest — using {FACTORY_LOCK.as_posix()} (version {manifest['version']}) as the update base.")
        manifest.update(source=src, auto_update=True)
        man_p.parent.mkdir(parents=True, exist_ok=True)
        man_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return manifest
    current = (root / ".tf" / "factory" / "VERSION").read_text(encoding="utf-8").strip()
    with tempfile.TemporaryDirectory(prefix="tf-ci-") as t:
        old = fetch(f"{src}#v{current}", Path(t))
        scratch = Path(t) / "scratch"
        scratch.mkdir()
        packs = sorted(p.parent.name for p in (root / ".tf" / "factory" / "packs").glob("*/pack.yaml"))
        settings = {}
        try:
            settings = json.loads((root / ".claude" / "factory-settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        lang = [a for k in ("language", "commit_language") if settings.get(k)
                for a in (f"--{k.replace('_', '-')}", settings[k])]
        r = subprocess.run([sys.executable, str(installer_of(old)), str(scratch), "--shared", "--yes",
                            "--packs", ",".join(packs) or "none", *lang, "--source", src], capture_output=True, text=True, encoding="utf-8", errors="replace")
        rebuilt = scratch / ".claude" / "factory-manifest.json"
        if r.returncode != 0 or not rebuilt.is_file():
            sys.exit(f"✗ Could not rebuild the manifest of version {current}:\n{(r.stderr or r.stdout).strip()[-500:]}")
        manifest = json.loads(rebuilt.read_text(encoding="utf-8"))
    manifest.update(mode="shared", source=src, auto_update=True)
    man_p.parent.mkdir(parents=True, exist_ok=True)
    man_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifest


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)


def ci_run(root: Path, src: str, env: dict | None = None) -> int:
    """Team mode in CI (the team-factory-update workflow): the highest PATCH/MINOR release → skill audit → installer
    → factory tests and `.tf/factory/build.py check`. Green → PR description in `.tf/logs/update-pr.md` and `version=X`
    in `$GITHUB_OUTPUT` (the workflow opens the PR); red → exit code 1 (a red job is the notification), no PR."""
    env = os.environ if env is None else env
    if not is_git(src) or "#" in src:
        print("✗ --ci needs the git URL of the factory repository without #ref (releases are vX.Y.Z tags).")
        return 2
    manifest = _ci_manifest(root, src)
    current = manifest.get("version", "0.0.0")
    tags = release_tags(src, 60)
    if tags is None:
        print(f"✗ Could not read releases from {src}.")
        return 1
    target, major = auto_target(tags, current, pin=version_pin())
    if major:
        print(f"⚠ MAJOR release {major} available — not installed automatically (run python3 .tf/factory/update.py locally).")
    if not target:
        print(f"✓ No new PATCH/MINOR release (installed {current}).")
        return 0
    print(f"Updating the team factory {current} → {target}")
    with tempfile.TemporaryDirectory(prefix="tf-ci-") as t:
        new = fetch(f"{src}#v{target}", Path(t))
        high, findings = audit_new(new, root)
        if high:
            print(f"✗ Skill audit of version {target}: high-severity findings — update stopped:")
            print("\n".join(findings[:30]))
            return 1
        r = subprocess.run([sys.executable, str(installer_of(new)), str(root), "--update", "--source", src],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print(f"✗ The installer of version {target} failed:\n{(r.stderr or r.stdout).strip()[-1500:]}")
            return 1
        notes = changelog_since(new, current)
    failed = _run_tests(root)
    build = root / ".tf" / "factory" / "build.py"
    if build.is_file():
        b = subprocess.run([sys.executable, str(build), "check"], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if b.returncode != 0:
            failed.append(".tf/factory/build.py check")
            print((b.stdout + b.stderr).strip()[-1500:])
    if failed:
        print(f"✗ Failing after installing {target}: {', '.join(failed)} — no PR. Check locally: "
              f"python3 .tf/factory/update.py --source {src}#v{target}")
        return 1
    st = _git(root, "status", "--porcelain", "-uall", "--", WORKFLOWS.as_posix())
    workflows = sorted({ln[3:].strip() for ln in st.stdout.splitlines() if ln.strip()})
    if workflows:
        _git(root, "checkout", "HEAD", "--", WORKFLOWS.as_posix())
        _git(root, "clean", "-fdq", "--", WORKFLOWS.as_posix())
    man = json.loads((root / ".claude" / "factory-manifest.json").read_text(encoding="utf-8"))
    lines = [f"Team factory update {current} → {target} (PATCH/MINOR release; factory tests and "
             "`.tf/factory/build.py check` green).", ""]
    if notes:
        lines += ["## What's new", "", notes, ""]
    if major:
        lines += [f"⚠ MAJOR release {major} is also available — not installed automatically; update locally "
                  "(`python3 .tf/factory/update.py`) after reading the „Breaking” section.", ""]
    fresh = _factory_new(root, man.get("files", {}))
    if fresh:
        lines += ["## Leftover `*.factory-new` files", "",
                  "Earlier factory versions left a new version next to files changed in the project. Updates now "
                  "overwrite factory files (like node_modules), so these copies can be deleted:", ""]
        lines += [f"- `{f[:-len('.factory-new')]}`" for f in fresh] + [""]
    if workflows:
        lines += ["## Workflows to carry over by hand", "",
                  "GITHUB_TOKEN cannot push changes in `.github/workflows/`, so they are not in this PR. Carry them "
                  "over by hand (e.g. `python3 .tf/factory/update.py` locally):", ""]
        lines += [f"- `{w}`" for w in workflows] + [""]
    body = root / PR_BODY
    body.parent.mkdir(parents=True, exist_ok=True)
    body.write_text("\n".join(lines), encoding="utf-8")
    out = env.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"version={target}\n")
    print(f"✓ Installed {target}; PR description: {PR_BODY.as_posix()}")
    return 0


def _spawn(cmd: list[str], cwd: Path) -> None:
    """A process detached from the session: it survives the end of the hook (the hook's time limit is a dozen or so seconds)."""
    kw = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
    subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def start_auto(root: Path, env: dict | None = None, cache_dir: Path | None = None, now: float | None = None,
               timeout: float = 5, spawn=None) -> str | None:
    """Session-start hook (private mode with `--auto on`): checks releases at most once a day and, when there is a new
    PATCH/MINOR, runs `update.py --auto-run` in the background. Returns a message for the human or None. Never raises."""
    import time
    env = os.environ if env is None else env
    try:
        if env.get("CTF_UPDATE_CHECK", "1").strip().lower() in ("0", "false", "nie", "no", "off"):
            return None
        man_p = root / ".claude" / "factory-manifest.json"
        manifest = json.loads(man_p.read_text(encoding="utf-8")) if man_p.is_file() else {}
        if manifest.get("auto_update") is not True or manifest.get("mode") == "shared":
            return None
        src = env.get("TEAM_FACTORY") or manifest.get("source") or ""
        if not is_git(src) or "#" in src:
            return None
        now = time.time() if now is None else now
        lock = root / LOCK
        if lock.exists() and now - lock.stat().st_mtime <= LOCK_STALE:
            return None
        if cache_dir is None:
            base = env.get("XDG_CACHE_HOME") or str(Path(env.get("HOME") or Path.home()) / ".cache")
            cache_dir = Path(base) / "team-factory"
        cache_p, key = cache_dir / "update-check.json", f"auto:{root.resolve()}"
        try:
            cache = json.loads(cache_p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        rec = cache.get(key) or {}
        if 0 <= now - rec.get("checked", -1e18) < (CHECK_EVERY if rec.get("ok") else RETRY_FAILED):
            return None
        tags = release_tags(src, timeout)
        cache[key] = {"checked": now, "ok": tags is not None}
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_p.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        current = manifest.get("version", "0.0.0")
        skip = [e.get("to") for e in _log(root) if e.get("status") in SKIP_STATUSES]
        target, _ = auto_target(tags or [], current, skip, pin=version_pin())
        if not target:
            return None
        (spawn or _spawn)([sys.executable, str(root / ".tf" / "factory" / "update.py"), "--auto-run"], root)
        return (f"Installing the team factory update {current} → {target} in the background (PATCH/MINOR, backup "
                "and tests); it takes effect in the next session, where the result is shown. To turn off: "
                "python3 .tf/factory/update.py --auto off")
    except Exception:  # the auto-updater is an extra — it never breaks the session start
        return None


def pending_messages(root: Path) -> list[str]:
    """Messages about auto-update runs the human has not seen yet (shown once, at session start)."""
    entries = _log(root)
    seen_p = root / SEEN
    try:
        seen = int(seen_p.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        seen = 0
    new = entries[seen:] if seen <= len(entries) else entries
    if not new:
        return []
    seen_p.write_text(str(len(entries)), encoding="utf-8")
    out = []
    for e in new:
        a, b, st = e.get("from"), e.get("to"), e.get("status")
        if st == "installed":
            lines = [f"✓ Factory updated automatically: {a} → {b} (undo: python3 .tf/factory/update.py --rollback)."]
            notes = (e.get("notes") or "").splitlines()
            if notes:
                lines += ["What's new:"] + notes[:15] + (["…"] if len(notes) > 15 else [])
            if e.get("factory_new"):
                lines.append("New versions of files you changed (compare and merge): " + ", ".join(e["factory_new"]))
        elif st == "tests_failed":
            lines = [f"✗ Automatic update {a} → {b} rolled back: tests failed after installing "
                     f"({', '.join(e.get('failed', []))}). Version {b} skipped — check by hand: "
                     "python3 .tf/factory/update.py"]
        elif st == "audit_blocked":
            lines = [f"✗ Automatic update {a} → {b} stopped: the skill audit found high-severity findings. "
                     f"Version {b} skipped — read them and decide: python3 .tf/factory/update.py"]
            lines += e.get("findings", [])[:10]
        elif st == "install_failed":
            lines = [f"✗ Automatic update {a} → {b} failed (installer) and was rolled back. "
                     f"Version {b} skipped: {e.get('error', '')}".rstrip(": ")]
        else:
            continue
        if e.get("major"):
            lines.append(f"⚠ MAJOR release {e['major']} available — not installed automatically (backward-incompatible "
                         "changes). See: python3 .tf/factory/update.py --check")
        out.append("\n".join(lines))
    return out


PASS_THROUGH = ("--packs", "--add", "--remove",   # → the new version's installer
                "--pack-dir", "--drop-pack-dir", "--trust-pack", "--layout")


def organization_permissions(root: Path) -> str | None:
    """AN16: the organization's agent permissions from DI Identity into .tf/config/permissions.yaml, when a person is
    signed in with `tf login` and the organization is known (agent_permissions.py of the version just installed).
    One line, or None; never fails the update."""
    engine = root / ".tf" / "factory" / "agent_permissions.py"
    if not engine.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("tf_update_agent_permissions", engine)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.after_update(root)
    except Exception as e:  # noqa: BLE001 — the update itself is done
        return f"⚠ tf permissions: {type(e).__name__}: {e}"


def main(argv: list[str]) -> int:
    opts, it, passthrough = {}, iter(argv[1:]), []
    for a in it:
        if a == "--source":
            opts["source"] = next(it, "")
        elif a in PASS_THROUGH:
            passthrough += [a, next(it, "")]
        elif a == "--auto":
            val = next(it, "")
            if val not in ("on", "off"):
                print("✗ Usage: python3 .tf/factory/update.py --auto on|off")
                return 2
            code, msg = set_auto(ROOT, val == "on")
            print(msg)
            return code
        elif a == "--rollback":
            code, msg = preflight(ROOT, "python3 .tf/factory/update.py --rollback")
            if not code:
                code, msg = rollback(ROOT)
            print(msg)
            return code
        elif a == "--ci":
            opts["--ci"] = True
        elif a == "--auto-run":
            print(json.dumps(auto_run(ROOT), ensure_ascii=False))
            return 0
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            opts[a] = True
    manifest = read_manifest(MANIFEST)
    if manifest is None and MANIFEST.exists():
        print(f"⚠ {MANIFEST.relative_to(ROOT).as_posix()} is unreadable (cut off by an interrupted update, or edited "
              "by hand) — the installer rebuilds the update base from what is on disk. To go back to the state "
              "before the last update instead: python3 .tf/factory/update.py --rollback")
    manifest = manifest if manifest is not None else (lock_manifest(ROOT) or {})
    if opts.get("--ci"):
        src = opts.get("source") or os.environ.get("TEAM_FACTORY") or manifest.get("source") or ""
        return ci_run(ROOT, normalize(src) if src else src)
    current = manifest.get("version", "0.0.0")
    env = os.environ.get("TEAM_FACTORY")
    saved = manifest.get("source")
    if saved and not is_git(saved) and not Path(saved).exists() and not opts.get("source") and not env:
        print(f"✗ The saved source {saved} no longer exists (factory moved?). Give a new one:\n"
              "  python3 .tf/factory/update.py --source <directory|file.zip|git URL>\n"
              "  or set it once in your shell profile: export TEAM_FACTORY=<factory directory>")
        return 2
    src = opts.get("source") or env or saved
    if not src:
        print("✗ No source to fetch the new version from. Give one, e.g.:\n"
              "  python3 .tf/factory/update.py --source ~/Downloads/team-factory.zip\n"
              "  python3 .tf/factory/update.py --source https://github.com/<you>/team-factory.git\n"
              "  or set it once in your shell profile: export TEAM_FACTORY=<factory directory>")
        return 2
    src = normalize(src)

    with tempfile.TemporaryDirectory(prefix="tf-update-") as t:
        new = fetch(src, Path(t), meta_only=bool(opts.get("--check")))
        new_version = (new / "core" / "factory" / "VERSION").read_text(encoding="utf-8").strip() \
            if (new / "core" / "factory" / "VERSION").exists() else "0.0.0"
        print(f"Installed version: {current}   available: {new_version}   (source: {src})")
        newer = newer_than(new_version, current) > 0
        if passthrough:                       # pack or layout change — the same version is also applied
            print("ℹ Changing the install: " + " ".join(passthrough))
        lost = missing_factory(ROOT) if not newer and not passthrough else []
        if lost and newer_than(new_version, current) == 0 and not opts.get("--force"):
            print(f"⚠ {len(lost)} factory file(s) missing (e.g. {lost[0]}) — deleted, blocked by antivirus or a broken "
                  f"copy; " + ("an update restores them: python3 .tf/factory/update.py" if opts.get("--check")
                               else f"re-applying version {current} restores them."))
            opts["--force"] = True
        if not newer and not opts.get("--force") and not passthrough:
            if newer_than(new_version, current) < 0:
                print("ℹ The source has an older version than the installed one — doing nothing (force: --force).")
            else:
                print("✓ You are up to date. (To re-apply the same version: --force.)")
            if opts.get("--full-check"):
                print("\nFactory tests in this project:")
                failed = run_tests(ROOT, report=lambda name, ok, last: print(
                    f"  {last}" if ok else f"  ✗ {name} — run `python3 .claude/tests/{name}` to see the details"))
                return 1 if failed else 0
            return 0
        notes = changelog_since(new, current)
        if notes:
            print("\nWhat's new:\n" + notes + "\n")
        if vtuple(new_version)[0] > vtuple(current)[0]:
            print(f"⚠ This is a MAJOR release ({current} → {new_version}) with backward-incompatible changes. Read the "
                  "„Breaking” sections above (in older entries: „Niezgodne”) — they say what to do after the update "
                  "(SemVer, .tf/factory/PUBLIC_API.md).\n")
        if opts.get("--check"):
            return 0

        high, findings = audit_new(new, ROOT)
        if findings:
            print(f"Skill audit of the new version ({len(findings)} findings, high severity: {high}):")
            print("\n".join(findings[:30]) + ("\n  …" if len(findings) > 30 else "") + "\n")
        else:
            print("Skill audit of the new version: no high or medium severity findings.\n")
        installer = [sys.executable, str(installer_of(new)), str(ROOT), "--update", "--yes", "--source", src, *passthrough]
        print("Update plan:")
        planned = subprocess.run(installer + ["--dry-run"], check=False)
        if planned.returncode != 0:   # the installer refused (unknown pack, missing pack source…): before any write
            print(f"✗ The update plan stopped (exit {planned.returncode}, the reason is above) — nothing was changed.")
            return planned.returncode
        if opts.get("--dry-run"):
            return 0
        if high and opts.get("--yes") and not opts.get("--accept-audit"):
            print("✗ The audit found high-severity findings — update stopped. Read the listed files; if you accept "
                  "the risk, run again with --accept-audit.")
            return 1
        if high and not opts.get("--yes"):
            print("⚠ The audit found high-severity findings. Read the listed files before you confirm.")
        if not opts.get("--yes"):
            if not sys.stdin.isatty():
                print("\nRun again with --yes to apply (no terminal to confirm in).")
                return 1
            if input("\nApply the update? [y/N] ").strip().lower() not in ("y", "yes"):
                print("Aborted — nothing was changed.")
                return 1
        code, msg = preflight(ROOT, "python3 .tf/factory/update.py --yes")
        if code:
            print(msg)
            return code
        if MANIFEST.exists():
            print(f"Backup before the update: {backup(ROOT).relative_to(ROOT).as_posix()} "
                  "(undo: python3 .tf/factory/update.py --rollback)")
        try:
            r = subprocess.run(installer, check=False)
        except KeyboardInterrupt:
            print("\n✗ Update interrupted — the install may be half-done. Run the update again, or go back to the state "
                  "before it: python3 .tf/factory/update.py --rollback")
            return 130
        if r.returncode != 0:
            print(f"✗ The installer of version {new_version} stopped (exit {r.returncode}) — the install may be "
                  "half-done. Fix what it reported and run the update again, or go back to the state before it: "
                  "python3 .tf/factory/update.py --rollback")
            return r.returncode
    print("\nCheck after the update:")
    if opts.get("--full-check"):
        run_tests(ROOT, report=lambda name, ok, last: print(
            f"  {last}" if ok else f"  ✗ {name} — run `python3 .claude/tests/{name}` to see the details"))
    else:
        problems = quick_check(ROOT)
        for p in problems:
            print(f"  ✗ {p}")
        print("  ✓ engine scripts and hooks compile, build.py check passes" if not problems else
              "  ✗ the installation needs attention — undo: python3 .tf/factory/update.py --rollback")
        print("  (factory tests passed in the release CI; run them here: python3 .tf/factory/update.py --full-check)")
    permissions = organization_permissions(ROOT)
    if permissions:
        print(permissions)
    print("Done. If Claude Code is open, restart it so it loads the new skills and agents.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

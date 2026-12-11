#!/usr/bin/env python3
"""
Detects the project stack (framework and language versions) and compares it with the versions the skills are based on.

  python3 .claude/hooks/detect_stack.py [PROJECT_DIR]         # text report
  python3 .claude/hooks/detect_stack.py --json [DIR]            # JSON report (for agents/CI)
  python3 .claude/hooks/detect_stack.py --latest [DIR]      # + latest versions from the npm registry (network)
  python3 .claude/hooks/detect_stack.py --hook                  # SessionStart hook mode: only when there is something to do

Version sources: node_modules/<package>/package.json → package-lock.json → the range in package.json;
Java: pom.xml / build.gradle(.kts) / .java-version; Python: requires-python in pyproject.toml / .python-version;
PyPI packages: uv.lock / poetry.lock / pylock.toml / requirements*.txt / pyproject.toml. A skill's version is described by skill.meta.json next to SKILL.md.
Standard library only — works without installing packages.
"""
from __future__ import annotations

import glob as globmod
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from hook_errors import record as record_error  # hook error to .tf/logs/hook-errors.jsonl (tf doctor)
except ImportError:  # older install without the log module — the hook works as before
    def record_error(hook: str, exc: BaseException) -> None:
        return None

for _stream in (sys.stdin, sys.stdout, sys.stderr):  # Windows: strona kodowa (cp1250) ≠ UTF-8 Claude Code
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

HOOKS_DIR = Path(__file__).resolve().parent
CLAUDE_DIR = HOOKS_DIR.parent
SKILLS_DIR = CLAUDE_DIR / "skills"
REGISTRY = SKILLS_DIR / "core-stack-sync" / "references" / "technologies.json"   # core (format, own entries)
PACKS_DIR = CLAUDE_DIR.parent / ".tf" / "factory" / "packs"    # overlays add registries: .tf/factory/packs/<id>/technologies.json


def registry_entries() -> list[dict]:
    """Technologies to detect: the core registry + the registries of installed overlays (the same technology — first entry wins)."""
    out, seen = [], set()
    files = [REGISTRY, *sorted(PACKS_DIR.glob("*/technologies.json"))] if PACKS_DIR.is_dir() else [REGISTRY]
    for f in files:
        for t in read_json(f).get("technologies", []):
            if t.get("id") not in seen:
                seen.add(t.get("id"))
                out.append(t)
    return out


# ───────────── versions ─────────────

def parse_version(text: str | None) -> tuple[int, ...] | None:
    if not text:
        return None
    m = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(text))
    if not m:
        return None
    return tuple(int(x) for x in m.groups() if x is not None)


def fmt(v: tuple[int, ...] | None) -> str:
    return ".".join(map(str, v)) if v else "?"


def cmp_at(project: tuple[int, ...], ref: tuple[int, ...]) -> int:
    """Compares at the precision of the reference version ('22' → major, '6.0' → major.minor)."""
    n = len(ref)
    a = tuple(project[:n]) + (0,) * (n - len(project[:n]))
    return (a > ref) - (a < ref)


def satisfies(version: tuple[int, ...], spec: str) -> bool:
    """Prosty zakres: '>=6.0 <6.1', '>=21', '<7'."""
    for part in spec.split():
        m = re.match(r"(>=|<=|>|<|=)?(.+)", part)
        op, ref = (m.group(1) or "="), parse_version(m.group(2))
        if ref is None:
            continue
        c = cmp_at(version, ref)
        if not {"=": c == 0, ">=": c >= 0, "<=": c <= 0, ">": c > 0, "<": c < 0}[op]:
            return False
    return True


# ───────────── wykrywanie ─────────────

def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def npm_version(root: Path, pkg: str) -> tuple[str | None, str]:
    installed = read_json(root / "node_modules" / pkg / "package.json").get("version")
    if installed:
        return installed, "node_modules"
    lock = read_json(root / "package-lock.json")
    locked = (lock.get("packages") or {}).get(f"node_modules/{pkg}", {}).get("version")
    if locked:
        return locked, "package-lock.json"
    pj = read_json(root / "package.json")
    for section in ("dependencies", "devDependencies", "peerDependencies"):
        spec = (pj.get(section) or {}).get(pkg)
        if spec:
            return spec, f"package.json ({section})"
    return None, ""


def java_version(root: Path) -> tuple[str | None, str]:
    pom = root / "pom.xml"
    if pom.exists():
        text = pom.read_text(encoding="utf-8", errors="ignore")
        for tag in ("maven.compiler.release", "java.version", "maven.compiler.source", "release"):
            m = re.search(rf"<{re.escape(tag)}>\s*([\d.]+)\s*</{re.escape(tag)}>", text)
            if m:
                return m.group(1), f"pom.xml <{tag}>"
        return "", "pom.xml"
    for name in ("build.gradle.kts", "build.gradle"):
        f = root / name
        if f.exists():
            text = f.read_text(encoding="utf-8", errors="ignore")
            for rx in (r"JavaLanguageVersion\.of\((\d+)\)", r"sourceCompatibility\s*=\s*['\"]?(?:JavaVersion\.VERSION_)?([\d_.]+)",
                       r"jvmTarget\s*=\s*['\"]?([\d.]+)"):
                m = re.search(rx, text)
                if m:
                    return m.group(1).replace("_", "."), f"{name}"
            return "", name
    jv = root / ".java-version"
    if jv.exists():
        return jv.read_text().strip(), ".java-version"
    return None, ""


def spring_boot_version(root: Path) -> tuple[str | None, str]:
    pom = root / "pom.xml"
    if pom.exists():
        text = pom.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"<artifactId>spring-boot-starter-parent</artifactId>\s*<version>([^<]+)</version>", text)
        if m:
            return m.group(1), "pom.xml parent"
        if "spring-boot" in text:
            return "", "pom.xml"
    for name in ("build.gradle.kts", "build.gradle"):
        f = root / name
        if f.exists():
            text = f.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"org\.springframework\.boot['\"]?\)?\s*version\s*['\"]([^'\"]+)", text)
            if m:
                return m.group(1), name
            if "org.springframework.boot" in text:
                return "", name
    return None, ""


def kotlin_present(root: Path) -> tuple[str | None, str]:
    for name in ("build.gradle.kts", "build.gradle"):
        f = root / name
        if f.exists():
            text = f.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"(?:kotlin\(\"jvm\"\)|org\.jetbrains\.kotlin[\w.]*['\"]?\)?)\s*version\s*['\"]([^'\"]+)", text)
            if m:
                return m.group(1), name
            if "org.jetbrains.kotlin" in text or 'kotlin("jvm")' in text:
                return "", name
    return None, ""


def go_version(root: Path) -> tuple[str | None, str]:
    """The `go` directive in go.mod (the module's minimum language version), not `toolchain` (the build tool)."""
    if not (root / "go.mod").exists():
        return None, ""
    m = re.search(r"^go\s+([\d.]+)\s*$", _read(root / "go.mod"), re.M)
    return (m.group(1), "go.mod go") if m else ("", "go.mod")


def dotnet_version(root: Path, web: bool = False) -> tuple[str | None, str]:
    """The highest platform `netX.Y` / `netcoreappX.Y` from *.csproj files (up to 3 levels, excluding bin/ and obj/);
    `web` — only projects with Sdk="Microsoft.NET.Sdk.Web" (ASP.NET Core). netstandard alone → version unknown."""
    found, best, src = False, None, ""
    for pattern in ("*.csproj", "*/*.csproj", "*/*/*.csproj"):
        for f in sorted(root.glob(pattern)):
            if {"bin", "obj"} & set(f.relative_to(root).parts):
                continue
            text = _read(f)
            if web and "Microsoft.NET.Sdk.Web" not in text:
                continue
            found = True
            for tfms in re.findall(r"<TargetFrameworks?>([^<]+)</TargetFrameworks?>", text):
                for m in re.finditer(r"\bnet(?:coreapp)?(\d+\.\d+)", tfms):
                    v = parse_version(m.group(1))
                    if v and (best is None or v > parse_version(best)):
                        best, src = m.group(1), f"{f.relative_to(root).as_posix()} <TargetFramework>"
    if not found:
        return None, ""
    return (best, src) if best else ("", "*.csproj")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def python_version(root: Path) -> tuple[str | None, str]:
    """The lower bound of requires-python (the syntax that may be used) → .python-version (the development interpreter)."""
    m = re.search(r'^\s*requires-python\s*=\s*["\']\s*(?:>=|~=|==)\s*([\d.]+)', _read(root / "pyproject.toml"), re.M)
    if m:
        return m.group(1), "pyproject.toml requires-python"
    pv = _read(root / ".python-version").strip().splitlines()
    if pv and re.match(r"\d", pv[0]):
        return pv[0].strip(), ".python-version"
    for name in ("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "uv.lock"):
        if (root / name).exists():
            return "", name
    return None, ""


def pypi_version(root: Path, pkg: str) -> tuple[str | None, str]:
    """PyPI package version: uv.lock / poetry.lock / pylock.toml → requirements*.txt → the specifier in pyproject.toml."""
    for lock in ("uv.lock", "poetry.lock", "pylock.toml"):
        m = re.search(rf'name\s*=\s*"{re.escape(pkg)}"\s*\nversion\s*=\s*"([^"]+)"', _read(root / lock))
        if m:
            return m.group(1), lock
    spec = rf'(?<![\w.-]){re.escape(pkg)}(?:\[[^\]]*\])?\s*(?:==|>=|~=|<=|>)\s*([\d][\w.]*)'
    for req in sorted(root.glob("requirements*.txt")):
        m = re.search(spec, _read(req), re.I)
        if m:
            return m.group(1), req.name
    text = _read(root / "pyproject.toml")
    m = re.search(rf'["\']{spec}', text, re.I)
    if m:
        return m.group(1), "pyproject.toml"
    if re.search(rf'["\']{re.escape(pkg)}["\'\[ ]', text):
        return "", "pyproject.toml"
    return None, ""


def detect(root: Path, tech: dict) -> tuple[bool, str | None, str]:
    d = tech.get("detect", {})
    for pkg in d.get("npm", []):
        v, src = npm_version(root, pkg)
        if v:
            return True, v, src
    for pkg in d.get("pypi", []):
        v, src = pypi_version(root, pkg)
        if v is not None:
            return True, v or None, src
    if d.get("python"):
        v, src = python_version(root)
        if v is not None:
            return True, v or None, src
    if d.get("java"):
        v, src = java_version(root)
        if v is not None:
            return True, v or None, src
    if d.get("dotnet") or d.get("aspnet_core"):
        v, src = dotnet_version(root, web=bool(d.get("aspnet_core")))
        if v is not None:
            return True, v or None, src
    if d.get("go"):
        v, src = go_version(root)
        if v is not None:
            return True, v or None, src
    if d.get("spring_boot"):
        v, src = spring_boot_version(root)
        if v is not None:
            return True, v or None, src
    if d.get("kotlin_plugin"):
        v, src = kotlin_present(root)
        if v is not None:
            return True, v or None, src
    for f in d.get("files", []):
        if (root / f).exists():
            return True, None, f
    for pattern in d.get("glob", []):
        if globmod.glob(str(root / pattern)):
            return True, None, pattern
    return False, None, ""


def latest_npm(pkg: str) -> str | None:
    try:
        npm = shutil.which("npm")          # Windows: npm.cmd — plain "npm" without a shell will not be found
        if not npm:
            return None
        out = subprocess.run([npm, "view", pkg, "version"], stdin=subprocess.DEVNULL, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=30)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


# ───────────── analiza ─────────────

def analyze(root: Path, with_latest: bool = False) -> dict:
    registry = registry_entries()
    found = []
    for tech in registry:
        present, raw, source = detect(root, tech)
        if not present:
            continue
        skill = tech["skill"]
        meta_path = SKILLS_DIR / skill / "skill.meta.json"
        item = {"technology": tech["name"], "skill": skill, "project_version": raw, "source": source}
        if not (SKILLS_DIR / skill / "SKILL.md").exists():
            item["status"] = "MISSING_SKILL"
        elif tech.get("versionless"):
            item["status"] = "OK"
        else:
            meta = read_json(meta_path)
            item["skill_based_on"] = meta.get("based_on")
            item["skill_min_supported"] = meta.get("min_supported")
            pv, based, minimum = parse_version(raw), parse_version(meta.get("based_on")), parse_version(meta.get("min_supported"))
            if not meta:
                item["status"] = "NO_META"
            elif pv is None:
                item["status"] = "UNKNOWN_VERSION"
            elif based and cmp_at(pv, based) > 0:
                item["status"] = "SKILL_OUTDATED"
            elif minimum and cmp_at(pv, minimum) < 0:
                item["status"] = "PROJECT_OLDER"
            else:
                item["status"] = "OK"
            item["_meta"] = meta
            if with_latest and tech.get("detect", {}).get("npm"):
                item["latest"] = latest_npm(tech["detect"]["npm"][0])
        found.append(item)

    # constraints between skills (e.g. Angular 22 requires TypeScript 6.0.x)
    by_skill = {f["skill"]: f for f in found}
    constraints = []
    for f in found:
        pv = parse_version(f.get("project_version"))
        for major, reqs in ((f.get("_meta") or {}).get("constraints") or {}).items():
            if pv and cmp_at(pv, parse_version(major)) == 0:
                for other, spec in reqs.items():
                    o = by_skill.get(other)
                    ov = parse_version(o.get("project_version")) if o else None
                    constraints.append({
                        "from": f"{f['technology']} {major}", "skill": other, "requires": spec,
                        "project_version": fmt(ov) if ov else None,
                        "ok": bool(ov and satisfies(ov, spec)) if ov else None,
                    })
    for f in found:
        f.pop("_meta", None)
    return {
        "project": str(root),
        "technologies": found,
        "constraints": constraints,
        "suggested_stack": [f["skill"] for f in found if f["status"] != "MISSING_SKILL"],
        "actions_needed": any(f["status"] in ("SKILL_OUTDATED", "PROJECT_OLDER", "MISSING_SKILL", "NO_META") for f in found)
                          or any(c["ok"] is False for c in constraints),
    }


LABEL = {
    "OK": "✓ compatible",
    "SKILL_OUTDATED": "↑ skill older than the project — update the skill (core-stack-sync)",
    "PROJECT_OLDER": "↓ project older than the skill's range — use only features available in this version",
    "MISSING_SKILL": "+ no skill — consider creating one (build.py new-skill)",
    "NO_META": "? skill without skill.meta.json — unknown which version it is based on",
    "UNKNOWN_VERSION": "? could not determine the version in the project",
}


def to_text(r: dict) -> str:
    lines = [f"Project stack: {r['project']}"]
    for t in r["technologies"]:
        based = f" | skill: {t.get('skill_min_supported', '?')}–{t['skill_based_on']}" if t.get("skill_based_on") else ""
        latest = f" | latest: {t['latest']}" if t.get("latest") else ""
        lines.append(f"  {t['technology']:<12} {str(t['project_version'] or '-'):<14} ({t['source']}){based}{latest}")
        lines.append(f"    {t['skill']}: {LABEL[t['status']]}")
    for c in r["constraints"]:
        mark = "✓" if c["ok"] else ("✗" if c["ok"] is False else "?")
        lines.append(f"  {mark} {c['from']} requires {c['skill']} {c['requires']} (in the project: {c['project_version'] or 'none'})")
    lines.append(f"Suggested persona stack: {', '.join(r['suggested_stack']) or '—'}")
    return "\n".join(lines)


def to_hook(r: dict) -> str:
    if not r["actions_needed"]:
        return ""
    lines = ["The project's stack needs attention when using skills:"]
    for t in r["technologies"]:
        if t["status"] != "OK":
            lines.append(f"- {t['technology']} {t['project_version'] or ''} → {t['skill']}: {LABEL[t['status']]}"
                         + (f" (the skill covers {t.get('skill_min_supported')}–{t.get('skill_based_on')})" if t.get("skill_based_on") else ""))
    for c in r["constraints"]:
        if c["ok"] is False:
            lines.append(f"- Mismatch: {c['from']} requires {c['skill']} {c['requires']}, and the project has {c['project_version']}.")
    lines.append("Before working in these areas apply the core-stack-sync skill (do not update the project's dependencies without the user's request).")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    if "--hook" in flags:
        import threading                    # the hook ends on its own before the Claude Code limit (10 s), with exit code 0
        try:
            seconds = float(os.environ.get("CLAUDE_HOOK_DEADLINE", "7") or 7)
        except ValueError:   # a malformed value: the default, not a crash at session start
            seconds = 7.0
        timer = threading.Timer(seconds, lambda: os._exit(0))
        timer.daemon = True
        timer.start()
        try:
            data = json.load(sys.stdin)
        except (json.JSONDecodeError, ValueError):
            data = {}
        cwd = data.get("cwd") if isinstance(data, dict) and isinstance(data.get("cwd"), str) else None
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".")
        try:
            out = to_hook(analyze(root))
        except Exception as e:  # a hook must never block session start
            record_error("detect_stack", e)
            return 0
        if out:
            print(out)
        return 0
    root = Path(args[0] if args else os.environ.get("CLAUDE_PROJECT_DIR", ".")).resolve()
    report = analyze(root, with_latest="--latest" in flags)
    print(json.dumps(report, ensure_ascii=False, indent=2) if "--json" in flags else to_text(report))
    return 0


if __name__ == "__main__":
    try:  # how long this hook took → .tf/logs/hook-timings.jsonl (tf doctor)
        from hook_timing import track
        track()
    except ImportError:  # an older install without hook_timing.py
        pass
    sys.exit(main(sys.argv))

#!/usr/bin/env python3
"""Security audit of the agent's configuration in this project (`tf doctor --security`): what the agent may do and what
runs around it — read-only, no network, standard library only.

  python3 .tf/factory/config_audit.py [--json]

Checks (✗ high: exit code 1; ⚠ warning; ℹ note):
- permissions (`.claude/settings.json`, `.claude/settings.local.json`): a blanket `Bash`/`Bash(*)` allow rule or the
  `bypassPermissions` mode (✗); allow rules that run any program or reach the network (`Bash(python3 *)`, `Bash(curl *)`,
  a shell, `npx`, `ssh`, `git push`) (⚠);
- hooks: commands that are not the factory's (`.claude/hooks/` files of the manifest, `.tf/`) (⚠ — they run on every
  matching tool call);
- MCP servers (`.mcp.json`): a secret-like value written into the file (✗); a package started with `npx`/`uvx` without a
  pinned version (⚠ — a new release runs unreviewed); more than 10 servers (ℹ — their tools fill the context);
- skills and agents that did not come with the factory (ℹ — audit them: `tf skill audit <directory>`);
- the isolation level `basic` (⚠ — no sandbox around commands).
After ECC's AgentShield, narrowed to what a project can fix itself.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PYTHONUTF8", "1")  # child processes (isolation.py) also write and read UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

BROAD = re.compile(r"^Bash(\(\s*(\*|:\*|\*:\*)?\s*\))?$")
RISKY = re.compile(r"^Bash\((python3?|node|deno|bun|ruby|perl|php|sh|bash|zsh|npx|uvx|curl|wget|ssh|scp|nc|docker run|"
                   r"git push|eval|sudo)(\s|:)?\*?\)$")
SECRETISH = re.compile(r"^(ghp_|github_pat_|sk-|xox[abp]-|AKIA|glpat-|npm_)|^[A-Za-z0-9_\-]{32,}$")
PINNED = re.compile(r"@v?\d|==\d")          # @latest / @next are the opposite of pinned


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def factory_hook(cmd: str, own: set[str]) -> bool:
    """A hook command is the factory's only when it is exactly `<python> <path to a factory hook or engine script>`
    [args], with nothing chained (review 2026-11-30: `curl … | sh # .tf/` passed a substring test)."""
    if re.search(r"[;&|`<>]|\$\(", cmd.replace("$CLAUDE_PROJECT_DIR", "").replace("${CLAUDE_PROJECT_DIR}", "")):
        return False
    try:
        words = shlex.split(cmd)
    except ValueError:
        return False
    if not words or not re.fullmatch(r"(.*[/\\])?(py|python[0-9.]*)(\.exe)?", words[0]):
        return False
    rest = words[1:]
    while rest and re.fullmatch(r"-[0-9.]+|-[uIBE]", rest[0]):      # `py -3 script.py`, `python3 -u script.py`
        rest = rest[1:]
    if not rest:
        return False
    script = rest[0].replace("\\", "/")
    script = re.sub(r"^(\$\{?CLAUDE_PROJECT_DIR\}?/|\./)", "", script)
    return (script.startswith(".claude/hooks/") and Path(script).name in own and "/" not in script[len(".claude/hooks/"):]) \
        or (script.startswith(".tf/factory/") and ".." not in script.split("/"))


def as_dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def audit(root: Path) -> list[dict]:
    out: list[dict] = []

    def add(level: str, area: str, text: str) -> None:
        out.append({"level": level, "area": area, "text": text})

    manifest = load(root / ".claude" / "factory-manifest.json").get("files") or {}
    own_hooks = {Path(f).name for f in manifest if f.startswith(".claude/hooks/")}
    for name in ("settings.json", "settings.local.json"):
        st = load(root / ".claude" / name)
        perms = st.get("permissions") or {}
        if perms.get("defaultMode") == "bypassPermissions":
            add("high", "permissions", f".claude/{name}: defaultMode bypassPermissions — every tool call runs unasked")
        for rule in perms.get("allow") or []:
            if not isinstance(rule, str):
                continue
            if BROAD.match(rule.strip()):
                add("high", "permissions", f".claude/{name}: allow {rule!r} — any shell command runs unasked")
            elif RISKY.match(rule.strip()):
                add("warn", "permissions", f".claude/{name}: allow {rule!r} — runs any program or reaches the network "
                                           "unasked; narrow it to the commands the work needs")
        for event, groups in (st.get("hooks") or {}).items():
            for g in groups if isinstance(groups, list) else []:
                for h in (g or {}).get("hooks") or []:
                    cmd = " ".join([str(h.get("command", "")), *map(str, h.get("args", []) or [])])
                    if not cmd.strip():
                        continue
                    ours = factory_hook(cmd, own_hooks)
                    if not ours:
                        add("warn", "hooks", f".claude/{name} {event}: {cmd[:160]} — not a factory hook; it runs on "
                                             "every matching call: check what it does")
    servers = as_dict(load(root / ".mcp.json").get("mcpServers"))
    if len(servers) > 10:
        add("info", "mcp", f".mcp.json: {len(servers)} servers — their tool lists fill the context; keep the ones the "
                           "project uses (the mcp-runner agent reads big results)")
    for sname, cfg in servers.items() if isinstance(servers, dict) else []:
        cfg = cfg if isinstance(cfg, dict) else {}
        for k, v in as_dict(cfg.get("env")).items():
            if isinstance(v, str) and SECRETISH.search(v) and not v.startswith("${"):
                add("high", "mcp", f".mcp.json {sname}: env {k} holds a secret-like value — move it to an environment "
                                   "variable (${VAR}); the file is shared")
        for k, v in as_dict(cfg.get("headers")).items():
            value = re.sub(r"(?i)^(bearer|token|basic)\s+", "", v.strip()) if isinstance(v, str) else ""
            if value and "${" not in value and (SECRETISH.search(value) or re.fullmatch(r"[A-Za-z0-9._\-]{20,}", value)):
                add("high", "mcp", f".mcp.json {sname}: header {k} holds a secret-like value — use ${{VAR}}; the file "
                                   "is shared")
        raw_args = cfg.get("args")
        cmd, args = str(cfg.get("command") or ""), [str(a) for a in raw_args] if isinstance(raw_args, list) else []
        if Path(cmd).name in ("npx", "uvx", "bunx", "pnpx"):
            pkg = next((a for a in args if not a.startswith("-")), "")
            if pkg and not PINNED.search(pkg):
                add("warn", "mcp", f".mcp.json {sname}: {Path(cmd).name} {pkg} without a pinned version — each start "
                                   "may run a new, unreviewed release; pin it (pkg@1.2.3)")
    for kind, base, marker in (("skill", root / ".claude" / "skills", "SKILL.md"), ("agent", root / ".claude" / "agents", None)):
        if not base.is_dir():
            continue
        items = [p for p in base.iterdir() if p.is_dir() and (p / marker).is_file()] if marker else \
            [p for p in base.glob("*.md")]
        for p in items:
            rel = p.relative_to(root).as_posix()
            if not any(f == rel or f.startswith(rel + "/") for f in manifest):
                add("info", f"{kind}s", f"{rel}: not installed by the factory — audit it before relying on it "
                                        f"(tf skill audit {rel})" if kind == "skill" else
                    f"{rel}: not installed by the factory — read it: its prompt and tools run with your permissions")
    iso = root / ".tf" / "factory" / "isolation.py"
    if iso.is_file():
        try:
            r = subprocess.run([sys.executable, str(iso), "show", "--json"], cwd=root, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
            level = json.loads(r.stdout).get("level")
            if level == "basic":
                add("warn", "isolation", "isolation level basic — no sandbox around commands; tf isolation sandbox")
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return out


def main(argv: list[str]) -> int:
    root = Path.cwd()
    found = audit(root)
    if "--json" in argv:
        print(json.dumps(found, ensure_ascii=False, indent=1))
    else:
        icon = {"high": "✗", "warn": "⚠", "info": "ℹ"}
        for f in sorted(found, key=lambda f: ["high", "warn", "info"].index(f["level"])):
            print(f"{icon[f['level']]} [{f['area']}] {f['text']}")
        high = sum(f["level"] == "high" for f in found)
        warn = sum(f["level"] == "warn" for f in found)
        print(f"{'✗' if high else '✓'} configuration audit: {high} high, {warn} warning(s), "
              f"{len(found) - high - warn} note(s)")
    return 1 if any(f["level"] == "high" for f in found) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

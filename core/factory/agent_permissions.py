#!/usr/bin/env python3
"""
tf permissions — the organization's agent permissions from DI Identity (AN16, plan in dbqm45/pdi
docs/plan-an16-uprawnienia-agentow.md, decisions 4–7).

  tf permissions pull [--organization <alias>]   # fetch the matrix and write .tf/config/permissions.yaml
  tf permissions show                            # what the copy says: organization, when it was fetched, the rows

The matrix says what an agent may do in each system of the organization: agent → system → level, the levels rising
`none` < `read` < `propose` < `execute` (contract `agent-permissions` 0.45.0). An admin of the organization changes it
in DI Identity's Admin Console (Agents); the factory only reads it. `pull` asks DI Identity
(`<issuer origin>/api/suite/agent-permissions?organization=<alias>`) with the token of the person signed in with
`tf login`; the organization comes from `--organization`, else PDI_SUITE_ORGANIZATION, else the copy already here.
`tf update` runs the same after an update when a person is signed in and the organization is known.

The copy, `.tf/config/permissions.yaml`: a comment header and one JSON object (JSON is YAML) with `fetched_at`,
`source`, `sha256` and `matrix`, the matrix exactly as DI Identity gave it; `sha256` is over its canonical JSON, so a
copy changed by hand is noticed. No matrix in DI Identity (404) removes the copy. Without a session or a network the
previous copy stays; without a copy everything works as before AN16.

The matrix is enforced by mode-pdi's PreToolUse hook `permissions_guard.py`, which calls `check()` here: the agent's
level in a system is its own row's entry, else the `*` row's, else `read`; an action above it is blocked. It only
tightens: it never allows what the project's `autonomy.operations`, guard_bash or the core hooks ask about or block.

Exit codes: 0 ok (no matrix too); 1 a failure (network, DI Identity's answer), the previous copy stays; 2 usage; 3 not
signed in: `tf login`. Standard library only; never prints a token.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

os.environ.setdefault("PYTHONUTF8", "1")

CONTRACT = "0.45.0"
LEVELS = ("none", "read", "propose", "execute")
RANK = {level: i for i, level in enumerate(LEVELS)}
ORGANIZATION = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
AGENT = re.compile(r"^(\*|[a-z0-9][a-z0-9._:-]{0,119})$")
SYSTEM = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
STAMP = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
MAX_AGENTS = 500
MAX_SYSTEMS = 100
TIMEOUT_S = 10
MAX_ANSWER = 2_000_000
COPY = Path(".tf") / "config" / "permissions.yaml"
PATH = "/api/suite/agent-permissions"
HEADER = ("# The organization's agent permissions (AN16), a copy from DI Identity written by `tf permissions pull`.\n"
          "# Do not edit: an admin changes the matrix in DI Identity's Admin Console (Agents), then pull it again.\n")

Get = Callable[[str, str], "tuple[int, dict[str, Any]]"]


class PullError(Exception):
    """Fetching the matrix failed; the message says why (never a token)."""


# --- the matrix ---

def _person_problems(value: object, at: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{at}: not an object"]
    out = [f"{at}.{k}: not allowed" for k in value if k not in ("name", "id")]
    name = value.get("name")
    if not isinstance(name, str) or not 1 <= len(name) <= 120:
        out.append(f"{at}.name: 1–120 characters")
    if "id" in value and (not isinstance(value["id"], str) or not 1 <= len(value["id"]) <= 255):
        out.append(f"{at}.id: 1–255 characters")
    return out


def matrix_problems(matrix: object, organization: str | None = None) -> list[str]:
    """What breaks the contract's `agent-permissions` (and, when given, which organization it must be); [] when fine."""
    if not isinstance(matrix, dict):
        return ["the matrix is not an object"]
    out = [f"{k}: not allowed" for k in matrix if k not in ("contract_version", "organization", "updated_at",
                                                            "updated_by", "agents")]
    if not isinstance(matrix.get("contract_version"), str) or not VERSION.match(matrix["contract_version"]):
        out.append("contract_version: not X.Y.Z")
    org = matrix.get("organization")
    if not isinstance(org, str) or not ORGANIZATION.match(org):
        out.append("organization: not an organization alias")
    elif organization is not None and org != organization:
        out.append(f"organization: {org}, not {organization}")
    if not isinstance(matrix.get("updated_at"), str) or not STAMP.match(matrix["updated_at"]):
        out.append("updated_at: not YYYY-MM-DDTHH:MM:SSZ")
    out += _person_problems(matrix.get("updated_by"), "updated_by")
    agents = matrix.get("agents")
    if not isinstance(agents, list) or len(agents) > MAX_AGENTS:
        return out + [f"agents: not a list of at most {MAX_AGENTS} rows"]
    seen: set[str] = set()
    for i, row in enumerate(agents):
        at = f"agents[{i}]"
        if not isinstance(row, dict):
            out.append(f"{at}: not an object")
            continue
        out += [f"{at}.{k}: not allowed" for k in row if k not in ("agent", "owner", "systems", "note")]
        name = row.get("agent")
        if not isinstance(name, str) or not AGENT.match(name):
            out.append(f"{at}.agent: not an agent name or *")
        elif name.lower() in seen:
            out.append(f"{at}.agent: {name} twice")
        else:
            seen.add(name.lower())
        if "owner" in row:
            out += [f"{at}.owner: not on the * row"] if name == "*" else _person_problems(row["owner"], f"{at}.owner")
        if "note" in row and (not isinstance(row["note"], str) or len(row["note"]) > 300):
            out.append(f"{at}.note: at most 300 characters")
        systems = row.get("systems")
        if not isinstance(systems, dict) or len(systems) > MAX_SYSTEMS:
            out.append(f"{at}.systems: not a map of at most {MAX_SYSTEMS} systems")
            continue
        for system, level in systems.items():
            if not SYSTEM.match(system):
                out.append(f"{at}.systems: {system!r} is not a system name")
            if level not in RANK:
                out.append(f"{at}.systems.{system}: {level!r} is not one of {', '.join(LEVELS)}")
    return out


def decide(matrix: dict, agent: str, system: str) -> tuple[str, str | None]:
    """The agent's level in the system and the row that gave it (the agent's name, `*`, or None for the default `read`).
    Names are compared without case, as DI Identity's `levelFor`."""
    name, system = agent.strip().lower(), system.strip().lower()
    rows = [r for r in matrix.get("agents") or [] if isinstance(r, dict)]
    own = next((r for r in rows if r.get("agent") != "*" and str(r.get("agent", "")).lower() == name), None)
    star = next((r for r in rows if r.get("agent") == "*"), None)
    for row in (own, star):
        level = ((row or {}).get("systems") or {}).get(system)
        if level in RANK:
            return level, str(row["agent"])
    return "read", None


def level_for(matrix: dict, agent: str, system: str) -> str:
    return decide(matrix, agent, system)[0]


def digest(matrix: dict) -> str:
    return hashlib.sha256(json.dumps(matrix, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode()).hexdigest()


# --- the copy ---

def copy_path(root: Path) -> Path:
    return Path(root) / COPY


def write_copy(root: Path, matrix: dict, source: str, now: float | None = None) -> Path:
    """Write the copy atomically: the header, then one JSON object with the matrix unchanged."""
    path = copy_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now if now is not None else time.time()))
    body = {"fetched_at": stamp, "source": source, "sha256": digest(matrix), "matrix": matrix}
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".permissions-", suffix=".yaml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(HEADER + json.dumps(body, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def read_copy(root: Path) -> tuple[dict | None, str | None]:
    """(the copy, None); (None, None) without a copy; (None, why) for a copy that cannot be trusted."""
    path = copy_path(root)
    if not path.is_file():
        return None, None
    try:
        text = path.read_text(encoding="utf-8")
        body = json.loads("".join(line for line in text.splitlines(keepends=True) if not line.lstrip().startswith("#")))
    except (OSError, ValueError) as e:
        return None, f"{COPY.as_posix()} cannot be read ({type(e).__name__})"
    if not isinstance(body, dict) or not isinstance(body.get("matrix"), dict):
        return None, f"{COPY.as_posix()} has no matrix"
    if body.get("sha256") != digest(body["matrix"]):
        return None, f"{COPY.as_posix()} was changed after it was fetched"
    problems = matrix_problems(body["matrix"])
    if problems:
        return None, f"{COPY.as_posix()} does not follow the contract ({problems[0]})"
    return body, None


def check(root: Path, agent: str, system: str, kind: str) -> str | None:
    """Why the agent may not do this (`kind` read/propose/execute in `system`), or None. Without a copy: None, as
    before AN16. A copy that cannot be trusted counts as `read` everywhere until it is pulled again."""
    if kind not in RANK:
        return None
    body, broken = read_copy(root)
    if broken:
        if RANK[kind] <= RANK["read"]:
            return None
        return (f"Blocked: {broken}, so every agent only reads until a person runs `tf permissions pull` "
                f"({kind} in {system} needs more than read).")
    if body is None:
        return None
    matrix = body["matrix"]
    level, row = decide(matrix, agent, system)
    if RANK[level] >= RANK[kind]:
        return None
    where = (f"the row `{row}`" if row and row != "*" else "the `*` row" if row == "*"
             else "no row names it, so the default `read`")
    return (f"Blocked by the agent permissions of {matrix.get('organization')} (AN16): {agent} has `{level}` in "
            f"`{system}` ({where}), and this is `{kind}`. Do something within that level, or ask a person: an admin "
            "changes the matrix in DI Identity's Admin Console (Agents), then `tf permissions pull`.")


# --- fetching ---

def _get(url: str, token: str) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, headers={"accept": "application/json", "authorization": f"Bearer {token}",
                                               "user-agent": "tf-permissions"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 — the issuer is https (suite_login)
            status, body = resp.status, resp.read(MAX_ANSWER)
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read(MAX_ANSWER)
    except (urllib.error.URLError, OSError) as e:
        raise PullError(f"DI Identity did not answer ({getattr(e, 'reason', e)})") from None
    try:
        answer = json.loads(body)
    except ValueError:
        answer = {}
    return status, answer if isinstance(answer, dict) else {}


def api_url(issuer: str, organization: str) -> str:
    """DI Identity's address: the issuer's origin (the realm lives under /realms/…, the service's API beside it)."""
    parts = urllib.parse.urlsplit(issuer)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, PATH, urllib.parse.urlencode(
        {"organization": organization}), ""))


def _login():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import suite_login   # noqa: PLC0415 — the engine's own module, next to this one
    return suite_login


def organization_of(root: Path, env: dict[str, str], given: str | None = None) -> str | None:
    if given:
        return given.strip()
    if (env.get("PDI_SUITE_ORGANIZATION") or "").strip():
        return env["PDI_SUITE_ORGANIZATION"].strip()
    body, _ = read_copy(root)
    return str(body["matrix"]["organization"]) if body else None


def pull(root: Path, env: dict[str, str], organization: str | None = None, get: Get = _get,
         now: float | None = None) -> tuple[int, str]:
    """(exit code, one line for the person). Never raises for a network or service failure."""
    org = organization_of(root, env, organization)
    if not org:
        return 2, ("✗ Which organization? tf permissions pull --organization <alias> (or PDI_SUITE_ORGANIZATION)")
    if not ORGANIZATION.match(org):
        return 2, f"✗ {org!r} is not an organization alias (lowercase letters, digits and hyphens)"
    sl = _login()
    kept = " (the previous copy stays)" if copy_path(root).is_file() else ""
    try:
        session = sl.load(env)
        if session is None:
            raise sl.NotSignedIn("not signed in to DI Suite: run tf login")
        token = sl.access_token(env)
        url = api_url(session.issuer, org)
        status, answer = get(url, token)
    except sl.NotSignedIn as e:
        return 3, f"✗ tf permissions: {e}{kept}"
    except (sl.LoginError, PullError) as e:
        return 1, f"✗ tf permissions: {e}{kept}"
    if status == 404:
        removed = copy_path(root).is_file()
        copy_path(root).unlink(missing_ok=True)
        return 0, (f"No agent permissions in {org}: every agent works as before AN16"
                   + (f" ({COPY.as_posix()} removed)." if removed else "."))
    if status == 401:
        return 1, ("✗ tf permissions: DI Identity did not accept the tf login token (HTTP 401); the client "
                   "di-agent-factory-cli needs DI Identity as an audience (di-identity 0.1.62+, `configure` on the "
                   f"server), then tf login again{kept}")
    if status == 403:
        return 1, f"✗ tf permissions: you are not a member of {org} (HTTP 403){kept}"
    if status != 200:
        return 1, f"✗ tf permissions: DI Identity answered HTTP {status}{kept}"
    problems = matrix_problems(answer, org)
    if problems:
        return 1, f"✗ tf permissions: the matrix from DI Identity does not follow the contract: {problems[0]}{kept}"
    write_copy(root, answer, url, now)
    grants = [f"{r['agent']}@{s}" for r in answer["agents"] for s, lv in r["systems"].items() if lv == "execute"]
    return 0, (f"✓ Agent permissions of {org}: {len(answer['agents'])} row(s), changed {answer['updated_at']} by "
               f"{answer['updated_by']['name']}; written to {COPY.as_posix()}"
               + (f". Acting without consent (execute): {', '.join(grants)}" if grants else ""))


def after_update(root: Path, env: dict[str, str] | None = None) -> str | None:
    """`tf update`'s step: pull when a person is signed in and the organization is known; else None (nothing said).
    Never raises and never fails the update."""
    env = dict(os.environ) if env is None else env
    try:
        sl = _login()
        if not sl.session_path(env).is_file() or not organization_of(root, env):
            return None
        return pull(root, env)[1]
    except Exception as e:  # noqa: BLE001 — an update never fails on the permissions
        return f"⚠ tf permissions: {type(e).__name__}: {e}"


def show(root: Path) -> tuple[int, str]:
    body, broken = read_copy(root)
    if broken:
        return 1, f"✗ {broken}: every agent only reads until `tf permissions pull`"
    if body is None:
        return 0, f"No copy of the agent permissions ({COPY.as_posix()}): every agent works as before AN16."
    m = body["matrix"]
    lines = [f"Agent permissions of {m['organization']}, fetched {body.get('fetched_at')} (changed {m['updated_at']} "
             f"by {m['updated_by']['name']}). Without an entry: the `*` row, else read."]
    for row in m["agents"]:
        systems = ", ".join(f"{s}={lv}" for s, lv in row["systems"].items()) or "(no entries)"
        lines.append(f"  {row['agent']}: {systems}")
    return 0, "\n".join(lines)


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    root, env = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()), dict(os.environ)
    if argv[:1] == ["pull"] and (len(argv) == 1 or (len(argv) == 3 and argv[1] == "--organization")):
        code, line = pull(root, env, argv[2] if len(argv) == 3 else None)
    elif argv == ["show"]:
        code, line = show(root)
    else:
        print("✗ Usage: tf permissions pull [--organization <alias>] | tf permissions show", file=sys.stderr)
        return 2
    print(line, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

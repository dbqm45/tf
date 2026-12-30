#!/usr/bin/env python3
"""
The issue's comment findings a person accepted in DI Definition (AN12 step 6, plan in dbqm45/pdi
docs/plan-an12-ustalenia-z-komentarzy.md, decision 5).

  python3 .tf/factory/story_findings.py pull <KEY> [--organization <alias>] [--workspace <id>]
  (from a task: python3 .claude/skills/tf/scripts/intake.py definition <KEY> …)

DI Definition reads a story's Jira comments, a model proposes what they decided against (a rejected variant, what the
story does not do, a decision on how to do it) with a quote, and a person accepts or strikes each proposal on the
story's screen. `pull` asks DI Definition (`<TF_DEFINITION_URL>/api/suite/stories/<KEY>`) with the token of the person
signed in with `tf login`: only accepted findings come back, in the shape of contract 0.46.0 (`story.schema.json`
`$defs/finding`); never a proposal, a struck one or a comment's text. The organization comes from `--organization`, else
PDI_SUITE_ORGANIZATION, else the token's only organization (DI Definition decides); the workspace from `--workspace`,
else TF_DEFINITION_WORKSPACE, else DI Definition's default.

What it writes, in the task's folder `docs/project/changes/<KEY>/`:
- `definition.json`: `fetched_at`, `source` (the address, no token) and `story`, the answer as DI Definition gave it;
- `spec.md`, when it exists: each finding once, as `- <text> [DI Definition, comment #N, <author>, <YYYY-MM-DD>:
  "<quote>"]` — `rejected` under „Rejected”, `non_goal` under „Out of scope”, `decision` under „Decisions” (a missing
  section is added before „Open questions”). Without spec.md, `tf spec new` adds them to the template.
`tf spec check` compares each marker with definition.json (SPEC-011) and refuses one in a criterion (SPEC-010); the plan
Checkpoint lists them for the human to keep or strike.

The address comes only from TF_DEFINITION_URL (https; http only for localhost), never from a file in the repository,
which someone else's pull request could change: the token goes nowhere else, and a redirect is refused. Without the
address or a session nothing changes: the issue's comments are read as before (`intake.py comments`, `--comments`).

Exit codes: 0 ok; 1 a failure (network, DI Definition's answer) — nothing written, the previous definition.json stays;
2 usage (no address, no task); 3 not signed in: `tf login`. Standard library only; never prints a token.
"""
from __future__ import annotations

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

for _stream in (sys.stdout, sys.stderr):  # Windows: the code page (cp1250) does not know "✓" — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
os.environ.setdefault("PYTHONUTF8", "1")

CONTRACT = "0.46.0"
PATH = "/api/suite/stories/"
CHANGES = Path("docs") / "project" / "changes"
FILE = "definition.json"
KEY = re.compile(r"^[A-Z][A-Z0-9]+-[0-9]+$")
ORGANIZATION = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
WORKSPACE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
KINDS = ("rejected", "non_goal", "decision")
SECTION = {"rejected": "Rejected", "non_goal": "Out of scope", "decision": "Decisions"}
REF = re.compile(r"^#[1-9][0-9]*$")
DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
STAMP = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
MAX_FINDINGS = 100
TIMEOUT_S = 15
MAX_ANSWER = 2_000_000
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
MARKER = "[DI Definition, comment #"

Get = Callable[[str, str], "tuple[int, dict[str, Any]]"]


class PullError(Exception):
    """Fetching the story failed; the message says why (never a token)."""


# --- the contract's shape (story.schema.json 0.46.0, $defs/finding) ---

def _text(value: object, low: int, high: int) -> bool:
    return isinstance(value, str) and low <= len(value) <= high


def finding_problems(f: object, at: str) -> list[str]:
    if not isinstance(f, dict):
        return [f"{at}: not an object"]
    out = [f"{at}.{k}: not allowed" for k in f if k not in ("kind", "text", "source", "accepted_by", "accepted_at")]
    out += [f"{at}.{k}: missing" for k in ("kind", "text", "source", "accepted_by", "accepted_at") if k not in f]
    if "kind" in f and f["kind"] not in KINDS:
        out.append(f"{at}.kind: {f['kind']!r} is not one of {', '.join(KINDS)}")
    if "text" in f and not _text(f["text"], 1, 500):
        out.append(f"{at}.text: 1–500 characters")
    if "accepted_at" in f and not (isinstance(f["accepted_at"], str) and STAMP.match(f["accepted_at"])):
        out.append(f"{at}.accepted_at: YYYY-MM-DDTHH:MM:SSZ")
    by = f.get("accepted_by")
    if "accepted_by" in f:
        if not isinstance(by, dict) or any(k not in ("name", "id") for k in by) or not _text(by.get("name"), 1, 120) \
                or ("id" in by and not _text(by["id"], 1, 255)):
            out.append(f"{at}.accepted_by: {{name (1–120), id?}}")
    src = f.get("source")
    if "source" in f:
        if not isinstance(src, dict):
            return out + [f"{at}.source: not an object"]
        out += [f"{at}.source.{k}: not allowed" for k in src if k not in ("kind", "ref", "author", "at", "quote")]
        if src.get("kind") != "comment":
            out.append(f"{at}.source.kind: comment")
        if not (isinstance(src.get("ref"), str) and REF.match(src["ref"])):
            out.append(f"{at}.source.ref: #N")
        if not _text(src.get("author"), 1, 60) or "@" in str(src.get("author")):
            out.append(f"{at}.source.author: a name of 1–60 characters, never an e-mail")
        if not (isinstance(src.get("at"), str) and DAY.match(src["at"])):
            out.append(f"{at}.source.at: YYYY-MM-DD")
        if not _text(src.get("quote"), 1, 300):
            out.append(f"{at}.source.quote: 1–300 characters")
    return out


def findings_problems(findings: object) -> list[str]:
    if not isinstance(findings, list):
        return ["findings: not a list"]
    if len(findings) > MAX_FINDINGS:
        return [f"findings: more than {MAX_FINDINGS}"]
    return [p for i, f in enumerate(findings) for p in finding_problems(f, f"findings[{i}]")]


def answer_problems(answer: object, key: str) -> list[str]:
    if not isinstance(answer, dict):
        return ["the answer is not an object"]
    out = [] if answer.get("key") == key else [f"key: {answer.get('key')}, not {key}"]
    return out + findings_problems(answer.get("findings", []))


def accepted(story: dict) -> list[dict]:
    """The story's findings (DI Definition sends only accepted ones)."""
    return list(story.get("findings") or [])


# --- the marker in spec.md ---

def safe_author(value: str) -> str:
    """The author as the marker holds it: no comma or bracket, which end the marker's fields."""
    return " ".join(str(value).replace(",", " ").replace("]", ")").replace("[", "(").split())


def safe_quote(value: str) -> str:
    """The quote as the marker holds it: double quotes become single ones, brackets round ones, one line."""
    out = str(value)
    for q in ('"', "”", "„", "“"):
        out = out.replace(q, "'")
    return " ".join(out.replace("]", ")").replace("[", "(").split())


def marker(f: dict) -> str:
    s = f["source"]
    return f'{MARKER}{s["ref"][1:]}, {safe_author(s["author"])}, {s["at"]}: "{safe_quote(s["quote"])}"]'


def section_of(kind: str) -> str:
    return SECTION[kind]


def item_line(f: dict) -> str:
    """One spec.md item: the finding's own words (one line, no brackets that could forge a marker) and its marker."""
    text = " ".join(str(f["text"]).replace("[", "(").replace("]", ")").split())
    return f"- {text} {marker(f)}"


def merge_into_spec(text: str, findings: list[dict]) -> tuple[str, int]:
    """spec.md with every finding whose marker it does not hold yet, at the end of its section; (text, added)."""
    lines = text.split("\n")
    added = 0
    for f in findings:
        if marker(f) in "\n".join(lines):
            continue
        title = section_of(f["kind"])
        heads = [i for i, ln in enumerate(lines) if re.match(rf"^##\s+{re.escape(title)}\s*#*\s*$", ln, re.I)]
        if heads:
            end = next((i for i in range(heads[0] + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
            while end > heads[0] + 1 and not lines[end - 1].strip():
                end -= 1
            lines.insert(end, item_line(f))
        else:
            at = next((i for i, ln in enumerate(lines) if re.match(r"^##\s+open questions\s*#*\s*$", ln, re.I)), None)
            block = [f"## {title}", "", item_line(f), ""]
            if at is None:
                while lines and not lines[-1].strip():
                    lines.pop()
                lines += ["", *block]
            else:
                lines[at:at] = block
        added += 1
    out = "\n".join(lines)
    return (out if out.endswith("\n") else out + "\n") if added else text, added


# --- definition.json ---

def task_dir(root: Path, key: str) -> Path:
    return root / CHANGES / key


def read_definition(folder: Path) -> tuple[list[dict] | None, str | None]:
    """(the accepted findings, None) from the task's definition.json; (None, why) when it is absent or broken."""
    path = folder / FILE
    if not path.is_file():
        return None, f"no {FILE}"
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
        story = body["story"]
    except (OSError, ValueError, KeyError, TypeError):
        return None, f"{FILE} is not a story from DI Definition"
    problems = findings_problems(story.get("findings", []) if isinstance(story, dict) else None)
    if problems:
        return None, f"{FILE} does not follow the contract: {problems[0]}"
    return accepted(story), None


def write_definition(folder: Path, story: dict, source: str, now: float | None = None) -> Path:
    path = folder / FILE
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if now is None else now))
    data = json.dumps({"fetched_at": stamp, "source": source, "contract": CONTRACT, "story": story},
                      ensure_ascii=False, indent=1) + "\n"
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".definition-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return path


# --- fetching ---

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the token elsewhere: it is refused, and the 3xx answer is what we get."""

    def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return None


def base_url(env: dict[str, str]) -> str:
    """DI Definition's address from TF_DEFINITION_URL; PullError when absent or not https (http only on localhost)."""
    raw = (env.get("TF_DEFINITION_URL") or "").strip().rstrip("/")
    if not raw:
        raise PullError("no TF_DEFINITION_URL: set it to DI Definition's address (e.g. https://definition.example.com) "
                        "— without it the issue's comments are read as before (/tf-task <KEY> --comments)")
    parts = urllib.parse.urlsplit(raw)
    local = (parts.hostname or "").lower() in LOCAL_HOSTS
    if parts.scheme != "https" and not (parts.scheme == "http" and local) or not parts.netloc or parts.query \
            or parts.fragment or parts.username or parts.password:
        raise PullError("TF_DEFINITION_URL must be an https:// address without a query (http only for localhost): "
                        "the tf login token goes nowhere unencrypted")
    return raw


def api_url(base: str, key: str, organization: str | None, workspace: str | None) -> str:
    query = urllib.parse.urlencode({k: v for k, v in (("organization", organization), ("workspace", workspace)) if v})
    return f"{base}{PATH}{urllib.parse.quote(key)}" + (f"?{query}" if query else "")


def _get(url: str, token: str) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, headers={"accept": "application/json", "authorization": f"Bearer {token}",
                                               "user-agent": "tf-story-findings"})
    local = (urllib.parse.urlsplit(url).hostname or "").lower() in LOCAL_HOSTS
    opener = urllib.request.build_opener(_NoRedirect, *([urllib.request.ProxyHandler({})] if local else []))
    try:
        with opener.open(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 — https checked in base_url
            status, body = resp.status, resp.read(MAX_ANSWER)
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read(MAX_ANSWER)
    except (urllib.error.URLError, OSError) as e:
        raise PullError(f"DI Definition did not answer ({getattr(e, 'reason', e)})") from None
    try:
        answer = json.loads(body)
    except ValueError:
        answer = {}
    return status, answer if isinstance(answer, dict) else {}


def _login():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import suite_login   # noqa: PLC0415 — the engine's own module, next to this one
    return suite_login


def pull(root: Path, env: dict[str, str], key: str, organization: str | None = None, workspace: str | None = None,
         get: Get = _get, now: float | None = None) -> tuple[int, str]:
    """(exit code, one line for the person). Never raises for a network or service failure."""
    if not KEY.match(key):
        return 2, f"✗ {key!r} is not a story key such as PAY-141"
    folder = task_dir(root, key)
    if not folder.is_dir():
        return 2, f"✗ there is no task {key} ({(CHANGES / key).as_posix()}) — start the task first"
    org = (organization or env.get("PDI_SUITE_ORGANIZATION") or "").strip() or None
    space = (workspace or env.get("TF_DEFINITION_WORKSPACE") or "").strip() or None
    if org and not ORGANIZATION.match(org):
        return 2, f"✗ {org!r} is not an organization alias (lowercase letters, digits and hyphens)"
    if space and not WORKSPACE.match(space):
        return 2, f"✗ {space!r} is not a DI Definition workspace id"
    try:
        base = base_url(env)
    except PullError as e:
        return 2, f"✗ {e}"
    sl = _login()
    try:
        if sl.load(env) is None:
            raise sl.NotSignedIn("not signed in to DI Suite: run tf login")
        token = sl.access_token(env)
        url = api_url(base, key, org, space)
        status, answer = get(url, token)
    except sl.NotSignedIn as e:
        return 3, f"✗ DI Definition: {e}"
    except (sl.LoginError, PullError) as e:
        return 1, f"✗ DI Definition: {e}"
    kept = " (the previous definition.json stays)" if (folder / FILE).is_file() else ""
    where = f"{org or 'the token’s organization'}{f'/{space}' if space else ''}"
    if status == 401:
        return 1, ("✗ DI Definition did not accept the tf login token (HTTP 401): it needs DI Definition 0.5.7+ and "
                   f"DI Identity 0.1.63+ (`configure` on the server), then tf login again{kept}")
    if status == 403:
        return 1, f"✗ DI Definition: you are not a member of {where}, or this token may not read stories (HTTP 403){kept}"
    if status == 400:
        return 1, ("✗ DI Definition: name the organization (--organization <alias> or PDI_SUITE_ORGANIZATION) — the token "
                   f"names several (HTTP 400){kept}")
    if status == 404:
        return 1, (f"✗ DI Definition has no story {key} in {where} (HTTP 404); nothing written — the issue's comments: "
                   f"/tf-task {key} --comments{kept}")
    if status != 200:
        return 1, f"✗ DI Definition answered HTTP {status}{kept}"
    problems = answer_problems(answer, key)
    if problems:
        return 1, f"✗ DI Definition's answer does not follow contract {CONTRACT}: {problems[0]}{kept}"
    write_definition(folder, answer, url, now)
    found = accepted(answer)
    spec = folder / "spec.md"
    if spec.is_file():
        text, added = merge_into_spec(spec.read_text(encoding="utf-8"), found)
        if added:
            spec.write_bytes(text.encode("utf-8"))
        tail = f"; {added} added to {(CHANGES / key / 'spec.md').as_posix()}"
    else:
        tail = f"; `tf spec new {key}` puts them into the template" if found else ""
    return 0, (f"✓ {key} from DI Definition ({answer.get('organization', where)}): {len(found)} accepted finding(s) from "
               f"the issue's comments → {(CHANGES / key / FILE).as_posix()}{tail}")


def main(argv: list[str]) -> int:
    args = argv[1:]
    if not args or args[0] != "pull" or len(args) < 2 or args[1].startswith("-"):
        print("Usage: story_findings.py pull <KEY> [--organization <alias>] [--workspace <id>]", file=sys.stderr)
        return 2
    key, rest, opts = args[1], args[2:], {"--organization": None, "--workspace": None}
    while rest:
        if rest[0] not in opts or len(rest) < 2:
            print(f"✗ unknown option {rest[0]}", file=sys.stderr)
            return 2
        opts[rest[0]], rest = rest[1], rest[2:]
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    code, line = pull(root, dict(os.environ), key, opts["--organization"], opts["--workspace"])
    print(line, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

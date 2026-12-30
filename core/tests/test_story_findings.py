#!/usr/bin/env python3
"""The issue's comment findings a person accepted in DI Definition (AN12 step 6, .tf/factory/story_findings.py) against a
fake DI Definition and identity service on localhost: the story fetched with the tf login token, the contract 0.46.0
shape checked, definition.json written, the items added to spec.md with the `[DI Definition, comment #N, …]` marker
(once), refusals that write nothing, and the same check in `tf spec check` (SPEC-010/011) and the plan Checkpoint.
python3 .claude/tests/test_story_findings.py"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / ".tf" / "factory" / "story_findings.py").is_file()
            or (p / "core" / "factory" / "story_findings.py").is_file())
FACTORY = (ROOT / ".tf" / "factory") if (ROOT / ".tf" / "factory" / "story_findings.py").is_file() else ROOT / "core" / "factory"
ENGINE = FACTORY / "story_findings.py"
SCRIPTS = next(d for d in (ROOT / ".claude" / "skills" / "tf" / "scripts", ROOT / "core" / "skills" / "tf" / "scripts")
               if (d / "intake.py").is_file())
sys.path.insert(0, str(FACTORY))
sys.path.insert(0, str(SCRIPTS))
import checkpoint  # noqa: E402
import spec_check  # noqa: E402
import story_findings as sf  # noqa: E402
import suite_login as sl  # noqa: E402

ACCESS = "access-token-secret"
REFRESH = "refresh-secret"
KEY = "PAY-141"
CHANGES = Path("docs") / "project" / "changes"


def finding(kind: str, ref: str, author: str, quote: str, text: str) -> dict:
    return {"kind": kind, "text": text,
            "source": {"kind": "comment", "ref": ref, "author": author, "at": "2026-12-14", "quote": quote},
            "accepted_by": {"name": "Marek Wiśniewski", "id": "sub-marek"}, "accepted_at": "2026-12-15T09:12:00Z"}


# as DI Definition 0.5.7 answers (contract 0.46.0 `$defs/finding`, the example of story.json)
STORY = {
    "organization": "acme", "workspace": "default", "key": KEY, "type": "story", "title": "Klient dodaje kartę",
    "url": "https://definition.example/#/item/PAY-141",
    "scenarios": [{"id": "AC-1", "format": "gwt", "when": "doda kartę", "then": ["widzi ją na liście"]}],
    "findings": [
        finding("rejected", "#2", "Anna Nowak", "Skanowanie karty aparatem odrzuciliśmy",
                "Karty nie skanujemy aparatem telefonu; klient wpisuje numer."),
        finding("non_goal", "#5", "Piotr Zieliński", "karty firmowe dopiero w R2", "W R1 nie ma kart firmowych."),
        finding("decision", "#6", "Ola, QA", 'numer w "sejfie" [vault]', "Numer karty trzymamy tylko w sejfie."),
    ],
    "comments_read_at": "2026-12-15T08:59:00Z",
}


class Definition(BaseHTTPRequestHandler):
    """The identity service's discovery and token endpoints and DI Definition's story route; `status` picks the answer."""
    base = ""
    status = 200
    body: object = STORY
    seen: list = []

    def log_message(self, *args) -> None:  # noqa: ANN002
        return None

    def _send(self, status: int, body: object, headers: dict | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/realms/suite/.well-known/openid-configuration":
            b = f"{Definition.base}/realms/suite"
            return self._send(200, {"issuer": b, "token_endpoint": f"{b}/protocol/openid-connect/token",
                                    "device_authorization_endpoint": f"{b}/protocol/openid-connect/auth/device"})
        if self.path.startswith(sf.PATH):
            Definition.seen.append((self.path, self.headers.get("authorization")))
            if Definition.status == 302:
                return self._send(302, {}, {"location": "http://127.0.0.1:9/steal"})
            return self._send(Definition.status, Definition.body if Definition.status == 200 else {"error": "x"})
        return self._send(404, {})

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers["content-length"]))
        return self._send(200, {"access_token": ACCESS, "refresh_token": REFRESH})


SPEC = """# Spec: Klient dodaje kartę

## Acceptance criteria

- AC-1: Given a customer without cards, when they add a valid card, then the list shows "•••• 4242".
- AC-2: Given the card form, when the expiry date is in the past, then the form refuses it with "Card expired".

## Unchanged

- Paying with a saved card works as before, because the payment flow is not touched.

## Out of scope

- Company cards, because the story is about a customer's own card.

## Open questions

- none
"""


def main() -> int:
    fails: list[str] = []
    total = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    # SF-1: the contract's shape: the three kinds are valid; a proposal's fields, an e-mail, a bad ref or time are not
    check(sf.findings_problems(STORY["findings"]) == [], f"SF-1: valid: {sf.findings_problems(STORY['findings'])}")
    bad = [{**STORY["findings"][0], "status": "proposed"},
           {**STORY["findings"][0], "kind": "idea"},
           {**STORY["findings"][0], "source": {**STORY["findings"][0]["source"], "author": "anna@acme.example"}},
           {**STORY["findings"][0], "source": {**STORY["findings"][0]["source"], "ref": "2"}},
           {**STORY["findings"][0], "accepted_at": "2026-12-15T09:12:00.123Z"},
           {k: v for k, v in STORY["findings"][0].items() if k != "accepted_by"}]
    text = " | ".join(sf.findings_problems(bad))
    for needle in ("findings[0].status", "findings[1].kind", "findings[2].source.author", "findings[3].source.ref",
                   "findings[4].accepted_at", "findings[5].accepted_by"):
        check(needle in text, f"SF-1: {needle} not in {text}")
    check(sf.answer_problems({**STORY, "key": "PAY-1"}, KEY) == ["key: PAY-1, not PAY-141"], "SF-1: another story")

    # SF-2: the marker and the line: author and quote made safe for the marker's own brackets and quotes
    m = sf.marker(STORY["findings"][2])
    check(m == "[DI Definition, comment #6, Ola QA, 2026-12-14: \"numer w 'sejfie' (vault)\"]", f"SF-2: marker {m}")
    check(sf.section_of("rejected") == "Rejected" and sf.section_of("non_goal") == "Out of scope"
          and sf.section_of("decision") == "Decisions", "SF-2: sections")
    line = sf.item_line({**STORY["findings"][0], "text": "Nie [comment #1, X, 2026-01-01: \"y\"]\nskanujemy"})
    check(line.startswith("- Nie (comment #1") and "\n" not in line and line.endswith(sf.marker(STORY["findings"][0])),
          f"SF-2: a line cannot forge a marker: {line}")

    # SF-3: merging into spec.md: each item once, in its section; a missing section is made before „Open questions”
    merged, added = sf.merge_into_spec(SPEC, STORY["findings"])
    check(added == 3, f"SF-3: added {added}")
    again, added2 = sf.merge_into_spec(merged, STORY["findings"])
    check(added2 == 0 and again == merged, "SF-3: a second merge adds nothing")
    sections = spec_check.parse(merged)["sections"]
    out = " ".join(t for _, t in sections.get("out", []))
    check("W R1 nie ma kart firmowych." in out and "Company cards" in out, f"SF-3: out of scope {out}")
    check("## Rejected" in merged and merged.index("## Rejected") < merged.index("## Open questions")
          and merged.index("## Decisions") < merged.index("## Open questions"), f"SF-3: new sections\n{merged}")

    # SF-4: spec check — with definition.json the markers match; a changed quote, author or number, a struck item, a
    # missing definition.json or a criterion with the marker are errors
    defs = sf.accepted(STORY)
    r = spec_check.check_text(merged, definition=defs)
    check(r["ok"], f"SF-4: merged spec ok: {r['errors']}")
    for old, new, rule, needle in (
            ("karty firmowe dopiero w R2", "karty firmowe od razu", "SPEC-011", "quote"),
            ("#5, Piotr Zieliński", "#5, Piotr Z", "SPEC-011", "Piotr Zieliński"),
            ("comment #5,", "comment #9,", "SPEC-011", "#9")):
        r = spec_check.check_text(merged.replace(old, new), definition=defs)
        check(any(e["rule"] == rule and needle in e["message"] for e in r["errors"]), f"SF-4: {new}: {r['errors']}")
    r = spec_check.check_text(merged, definition=None)
    check(any(e["rule"] == "SPEC-011" and "definition.json" in e["message"] for e in r["errors"]),
          f"SF-4: no definition.json: {r['errors']}")
    r = spec_check.check_text(merged.replace("- AC-2:", f"- AC-2: {sf.marker(STORY['findings'][0])}"), definition=defs)
    check(any(e["rule"] == "SPEC-010" for e in r["errors"]), f"SF-4: a criterion from a comment: {r['errors']}")
    r = spec_check.check_text(merged.replace("[DI Definition, comment #2, Anna Nowak,", "[DI Definition, comment #2,"),
                              definition=defs)
    check(any(e["rule"] == "SPEC-011" and "form" in e["message"] for e in r["errors"]), f"SF-4: bad form {r['errors']}")
    check(spec_check.check_text(SPEC, definition=None)["ok"], "SF-4: a spec without markers needs no definition.json")

    # SF-5: the plan Checkpoint shows these items apart, with DI Definition as their source
    meta = {"key": KEY, "stage": "needs", "needs": "plan"}
    brief = "\n".join(checkpoint.compose(run_dir=f".tf/runs/{KEY}", meta=meta, task={"weight": "normal"}, spec_md=merged,
                                          plan_md="", parked_md="", events_list=[], review=[]))
    check("Accepted in DI Definition from the issue's comments" in brief and "W R1 nie ma kart firmowych." in brief
          and "From the issue's comments (keep" not in brief, f"SF-5: brief {brief}")
    items = checkpoint.definition_items(merged)
    check(len(items) == 3 and all("[DI Definition, comment #" in i for i in items), f"SF-5: items {items}")
    check(checkpoint.definition_items(SPEC) == [], "SF-5: none without markers")

    with tempfile.TemporaryDirectory() as tmp:
        project, home = Path(tmp) / "project", Path(tmp) / "home"
        task = project / CHANGES / KEY
        task.mkdir(parents=True)
        (task / "task.json").write_text(json.dumps({"key": KEY, "title": "Klient dodaje kartę"}), encoding="utf-8")

        server = ThreadingHTTPServer(("127.0.0.1", 0), Definition)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        Definition.base = f"http://127.0.0.1:{server.server_address[1]}"
        issuer = f"{Definition.base}/realms/suite"
        try:
            def cli(*args: str, **extra: str) -> subprocess.CompletedProcess:
                env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "CLAUDE_PROJECT_DIR": str(project), **extra}
                return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, env=env,
                                      timeout=60)

            url = {"TF_DEFINITION_URL": Definition.base}
            out = task / "definition.json"
            # SF-6: usage, no DI Definition address, a non-https one, no task, not signed in (exit 3); nothing written
            check(cli("pull").returncode == 2 and cli().returncode == 2, "SF-6: usage")
            r = cli("pull", KEY)
            check(r.returncode == 2 and "TF_DEFINITION_URL" in r.stderr and "--comments" in r.stderr,
                  f"SF-6: no address: {r.stderr}")
            check(cli("pull", KEY, TF_DEFINITION_URL="http://definition.example").returncode == 2, "SF-6: http")
            check(cli("pull", "PAY-9", **url).returncode == 2, "SF-6: no such task")
            r = cli("pull", KEY, **url)
            check(r.returncode == 3 and "tf login" in r.stderr and not out.exists(), f"SF-6: not signed in {r.stderr}")

            sl.save(sl.Session(issuer, "di-agent-factory-cli", "person-ola", "Ola", REFRESH), {"HOME": str(home)})

            # SF-7: pull before spec.md: the token as a bearer, the organization and workspace in the query; only the
            # accepted findings written; the token never printed or written
            r = cli("pull", KEY, "--organization", "acme", "--workspace", "default", **url)
            check(r.returncode == 0 and "3 accepted" in r.stdout and "tf spec new" in r.stdout,
                  f"SF-7: pull {r.returncode} {r.stdout} {r.stderr}")
            p, auth = Definition.seen[-1]
            split = urllib.parse.urlsplit(p)
            check(split.path == f"{sf.PATH}{KEY}" and urllib.parse.parse_qs(split.query)
                  == {"organization": ["acme"], "workspace": ["default"]} and auth == f"Bearer {ACCESS}",
                  f"SF-7: request {Definition.seen[-1]}")
            saved = json.loads(out.read_text(encoding="utf-8"))
            check(saved["story"]["findings"] == STORY["findings"] and saved["source"].startswith(Definition.base),
                  "SF-7: definition.json")
            check(ACCESS not in r.stdout + r.stderr and ACCESS not in out.read_text(encoding="utf-8")
                  and REFRESH not in out.read_text(encoding="utf-8"), "SF-7: no token printed or written")
            check(sf.read_definition(task)[0] == sf.accepted(STORY), "SF-7: read back")

            # SF-8: tf spec new puts them into the template; spec check passes them against definition.json
            r = subprocess.run([sys.executable, str(FACTORY / "spec_check.py"), "new", KEY], capture_output=True,
                               text=True, env={"PATH": os.environ.get("PATH", ""), "CLAUDE_PROJECT_DIR": str(project)},
                               timeout=60)
            spec = (task / "spec.md").read_text(encoding="utf-8")
            check(r.returncode == 0 and spec.count("[DI Definition, comment #") == 3 and "## Rejected" in spec,
                  f"SF-8: template {r.stdout} {spec}")
            (task / "spec.md").write_text(SPEC, encoding="utf-8")

            # SF-9: pull with spec.md adds the items once; without the query the organization comes from the token
            r = cli("pull", KEY, **url)
            spec = (task / "spec.md").read_text(encoding="utf-8")
            check(r.returncode == 0 and "3 added to" in r.stdout and spec.count("[DI Definition, comment #") == 3,
                  f"SF-9: {r.stdout} {spec}")
            check(urllib.parse.urlsplit(Definition.seen[-1][0]).query == "", f"SF-9: no query {Definition.seen[-1]}")
            r = cli("pull", KEY, **url)
            check(r.returncode == 0 and "0 added" in r.stdout and (task / "spec.md").read_text(encoding="utf-8") == spec,
                  f"SF-9: again {r.stdout}")
            check(spec_check.check_task(project, KEY)["ok"], f"SF-9: check {spec_check.check_task(project, KEY)}")

            # SF-10: refusals, a redirect and a bad answer write nothing and keep the previous definition.json
            before = out.read_text(encoding="utf-8")
            for status, needle in ((401, "tf login"), (403, "member"), (404, "no story"), (400, "--organization"),
                                   (500, "HTTP 500"), (302, "HTTP 302")):
                Definition.status = status
                r = cli("pull", KEY, **url)
                check(r.returncode == 1 and needle in r.stderr and out.read_text(encoding="utf-8") == before,
                      f"SF-10: {status}: {r.returncode} {r.stderr}")
            Definition.status, Definition.body = 200, {**STORY, "findings": [{**STORY["findings"][0], "status": "x"}]}
            r = cli("pull", KEY, **url)
            check(r.returncode == 1 and "contract" in r.stderr and out.read_text(encoding="utf-8") == before,
                  f"SF-10: bad answer {r.stderr}")
            Definition.body = STORY

            # SF-11: a struck item — no longer accepted — fails spec check until the human removes it from spec.md
            Definition.body = {**STORY, "findings": STORY["findings"][:2]}
            check(cli("pull", KEY, **url).returncode == 0, "SF-11: pull")
            r = spec_check.check_task(project, KEY)
            check(not r["ok"] and any("#6" in e["message"] for e in r["errors"]), f"SF-11: {r['errors']}")
            Definition.body = STORY

            # SF-12: `intake.py definition` runs the engine's pull with its arguments and passes its exit code on
            r = subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "definition", KEY, "--organization", "acme"],
                               capture_output=True, text=True, timeout=60,
                               env={"PATH": os.environ.get("PATH", ""), "HOME": str(home),
                                    "CLAUDE_PROJECT_DIR": str(project), **url})
            check(r.returncode == 0 and "3 accepted" in r.stdout
                  and urllib.parse.urlsplit(Definition.seen[-1][0]).query == "organization=acme",
                  f"SF-12: intake.py definition {r.returncode} {r.stdout} {r.stderr}")
            r = subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "definition", KEY], capture_output=True,
                               text=True, timeout=60, env={"PATH": os.environ.get("PATH", ""), "HOME": str(home),
                                                           "CLAUDE_PROJECT_DIR": str(project)})
            check(r.returncode == 2 and "TF_DEFINITION_URL" in r.stderr, f"SF-12: no address {r.stderr}")
        finally:
            server.shutdown()

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} DI Definition findings checks")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

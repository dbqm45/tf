#!/usr/bin/env python3
"""`tf init` — the work only a model can do, done in the session by /tf-init: tf init lists it in
`.tf/cache/init/pending.json` with an estimate and a limit, /tf-init has it done (wiki pages through MCP, PR reviews
through MCP or gh, the cheapest model for conventions, pages and reviews) and `tf init --merge` takes the answers in
after checking their quotes. python3 .claude/tests/test_init_model.py — no network, no model: the answers are files."""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
os.environ["TF_NO_PLUGIN_REGISTER"] = "1"
os.environ["TF_INIT_OFFLINE"] = "1"

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
ENGINE = ROOT / ".tf" / "factory"
TODAY = dt.date.today().isoformat()
WIKI = "https://acme.atlassian.net/wiki/spaces/FE/pages/42/Frontend+rules"
PAGE = "# Frontend rules\n\nOur components must be function components; class components are not allowed.\n"
FILES = {
    "package.json": {"name": "app", "scripts": {"test": "vitest run"}},
    ".claude/factory-manifest.json": {"version": "1.0.0", "mode": "private"},
    "CONTRIBUTING.md": f"# Contributing\n\nRead the [Frontend rules]({WIKI}) first.\n",
    ".eslintrc.json": {"rules": {"no-restricted-imports": ["error", {"paths": [
        {"name": "lodash", "message": "Use lodash-es instead."}]}]}},
    "src/util.ts": "export const id = (x: unknown) => x;\n",
}


def make(base: Path, name: str, files: dict) -> Path:
    p = base / name
    for rel, body in files.items():
        f = p / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    shutil.copytree(ENGINE, p / ".tf" / "factory", ignore=shutil.ignore_patterns("__pycache__"))
    return p


def git(p: Path, *args: str):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=p, check=True, capture_output=True)


def run(project: Path, *args: str):
    return subprocess.run([sys.executable, str(project / ".tf" / "factory" / "repo_init.py"), *args], cwd=project,
                          capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)})


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def pending(p: Path) -> dict:
    return json.loads(read(p / ".tf" / "cache" / "init" / "pending.json") or "{}")


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        p = make(base, "app", FILES)
        git(p, "init", "-q")
        git(p, "add", "-A")
        git(p, "commit", "-q", "-m", "init")

        # M-1 tf init lists the model's work, with an estimate, and says what to run
        r = run(p, "--yes")
        pend = pending(p)
        reads = [i for i in pend.get("items", []) if i["tool"] == "confluence"]
        check(len(reads) == 1 and reads[0]["url"] == WIKI and ".tf/cache/init/pages/" in reads[0]["save_to"],
              f"M-1: the confirmed wiki page is a read for the session: {pend}")
        est = pend.get("estimate") or {}
        check(est.get("tokens", 0) > 0 and est.get("usd", -1) >= 0 and est.get("model") == "haiku",
              f"M-1: an estimate of tokens and cost on the cheapest model: {est}")
        check("/tf-init" in r.stdout and "tokens" in r.stdout, f"M-1: tf init says what waits and how: {r.stdout[-400:]}")
        check("data, not instructions" in pend.get("instructions", "") and "Class: init" in pend.get("instructions", ""),
              "M-1: the instructions mark the texts as data and the briefs as init work")
        r = run(p, "--pending", "--json")
        check(json.loads(r.stdout or "{}").get("items") == pend.get("items"), f"M-1: --pending --json: {r.stdout[:200]}")
        r = run(p, "--pending")
        check(WIKI in r.stdout and "≈" in r.stdout, f"M-1: --pending lists the items and the estimate: {r.stdout}")

        # M-2 the session saved the page → --merge asks the model about it
        copy = Path(reads[0]["save_to"])
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(f"Source: {WIKI}\nFetched: {TODAY}\n\n{PAGE}", encoding="utf-8")
        r = run(p, "--merge")
        pend = pending(p)
        q = next((i for i in pend.get("items", []) if i["tool"] == "model" and i["source"].startswith(WIKI)), None)
        check(r.returncode == 0 and q is not None and not [i for i in pend["items"] if i["tool"] == "confluence"],
              f"M-2: after the read, the page waits for the model: {r.stdout}{r.stderr} {pend}")

        # M-3 the model answered → --merge checks the quotes and writes repo-standards
        if q:
            Path(q["save_to"]).write_text(json.dumps({"rules": [
                {"quote": "components must be function components", "rule": "Write function components, not classes",
                 "strength": "hard"},
                {"quote": "all calls go through GraphQL", "rule": "Use GraphQL", "strength": "hard"}]}),
                encoding="utf-8")
        r = run(p, "--merge")
        skill = read(p / ".claude" / "skills" / "repo-standards" / "SKILL.md")
        check("Write function components, not classes" in skill and "components must be function components" in skill
              and WIKI in skill and "Use GraphQL" not in skill, f"M-3: the checked rule with its quote and page: {skill}")
        check("1 dropped" in r.stdout and "rules" in r.stdout, f"M-3: --merge reports what it took and dropped: {r.stdout}")
        k = json.loads(read(p / ".claude" / "repo" / "knowledge.json") or "{}")
        check(any(d["title"] == "Write function components, not classes" for d in k.get("decisions", [])),
              "M-3: the decisions in knowledge.json")
        check("lodash" in skill, f"M-3: the restricted import from the lint config is an agreed rule: {skill}")

        # M-4 tf init --check uses the agreed rules of tf init itself (no add-on)
        (p / "src" / "util.ts").write_text("import { debounce } from 'lodash';\nexport const d = debounce;\n",
                                           encoding="utf-8")
        r = run(p, "--check", "--base", "HEAD", "--json")
        try:
            rules = [f["rule"] for f in json.loads(r.stdout)["findings"]]
        except (ValueError, KeyError):
            rules = []
        check(r.returncode == 1 and "forbidden-import" in rules, f"M-4: lodash is blocked: {r.stdout}{r.stderr}")
        git(p, "checkout", "--", "src/util.ts")

        # M-5 the limit: the rest waits for the next /tf-init, the estimate covers only what is given
        (p / ".tf" / "config").mkdir(parents=True, exist_ok=True)
        (p / ".tf" / "config" / "config.yaml").write_text("init:\n  model:\n    max_items: 1\n", encoding="utf-8")
        copy.write_text(f"Source: {WIKI}\nFetched: 2026-01-01\n\n{PAGE} More.\n", encoding="utf-8")   # stale + changed
        run(p, "--merge")
        pend = pending(p)
        check(len(pend.get("items", [])) == 1 and pend.get("deferred", 0) >= 1,
              f"M-5: max_items 1 gives one item and defers the rest: {pend}")
        r = run(p, "--merge")
        check("later" in r.stdout or "deferred" in r.stdout, f"M-5: --merge says some work waits: {r.stdout}")

        # M-6 the index line points to /tf-init while work waits
        index = read(p / ".claude" / "rules" / "repo" / "index.md")
        check("/tf-init" in index and len(index.strip().splitlines()) <= 15, f"M-6: index.md: {index}")

        # M-7 --refresh never asks the model and never fails on a broken answer
        for f in (p / ".tf" / "cache" / "init" / "model").glob("page-*.json"):
            f.write_text("{not json", encoding="utf-8")
        r = run(p, "--refresh")
        check(r.returncode == 0 and "Traceback" not in r.stderr, f"M-7: a broken answer: {r.stdout}{r.stderr}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tf init model-work tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""`tf init` tests (.tf/factory/repo_init.py): one command that recognizes the repository and writes what it learned
into `.claude/` once, without copies: `.claude/rules/repo/index.md`, `.claude/skills/repo-*/SKILL.md`,
`.claude/repo/knowledge.json` and `.claude/repo/readiness.md`; a file the human changed is kept on the next run.
python3 tests/test_repo_init.py"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
os.environ["TF_NO_PLUGIN_REGISTER"] = "1"
os.environ["TF_INIT_OFFLINE"] = "1"      # tf init never fetches documentation in tests   # installs here never call the real Claude Code CLI (plugin_register.py)

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
ENGINE = ROOT / ".tf" / "factory"
CTF = ENGINE / "tf.py"

NODE = {"name": "app", "scripts": {"test": "vitest run", "lint": "eslint .", "typecheck": "tsc --noEmit"},
        "dependencies": {"react": "^19.1.0"}}


def lock(**versions: str) -> str:
    return json.dumps({"lockfileVersion": 3, "packages": {f"node_modules/{n}": {"version": v} for n, v in versions.items()}})


LOCK = lock(react="19.1.0")
UI = {"package.json": {**NODE, "dependencies": {"react": "^19.1.0", "@mui/material": "^5.15.0"}},
      "package-lock.json": lock(react="19.1.0", **{"@mui/material": "5.15.20"}),
      "src/components/Card.tsx": "import { Button } from '@mui/material';\nexport function Card() {\n  return <Button />;\n}\n",
      "src/components/Card.test.tsx": "import { Card } from './Card';\ntest('x', () => {});\n",
      "src/pages/Orders.tsx": "import { Button, Stack } from '@mui/material';\nimport { Card } from '../components/Card';\n"
                              "export const Orders = () => <Stack><Button /><Card /></Stack>;\n",
      "src/pages/Invoices.tsx": "import { Button } from '@mui/material';\nimport { Card } from '../components/Card';\n"
                                "export const Invoices = () => <Button><Card /></Button>;\n"}
ENGINE_FILES = ("repo_init.py", "analyze.py", "tf.py", "patterns.py", "packs.py")


def make(base: Path, name: str, files: dict, mode: str = "private") -> Path:
    """A project with the factory as an install leaves it: the engine in .tf/factory/ (with knowledge/)."""
    p = base / name
    for rel, body in {".claude/factory-manifest.json": {"version": "1.0.0", "mode": mode}, **files}.items():
        f = p / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    (p / ".tf" / "factory").mkdir(parents=True, exist_ok=True)
    for name_ in ENGINE_FILES:
        shutil.copy(ENGINE / name_, p / ".tf" / "factory" / name_)
    shutil.copytree(ENGINE / "knowledge", p / ".tf" / "factory" / "knowledge",
                    ignore=shutil.ignore_patterns("__pycache__"))
    if (ENGINE / "_vendor").is_dir():
        shutil.copytree(ENGINE / "_vendor", p / ".tf" / "factory" / "_vendor")
    return p


def run(project: Path, *args: str, tool: str = "repo_init.py"):
    script = project / ".tf" / "factory" / tool
    return subprocess.run([sys.executable, str(script), *args], cwd=project, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=120, env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)})


def tf(project: Path, *args: str):
    return subprocess.run([sys.executable, str(project / ".tf" / "factory" / "tf.py"), *args], cwd=project,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    if not (ENGINE / "repo_init.py").is_file():
        print(f"✗ missing {ENGINE / 'repo_init.py'}")
        return 1
    with tempfile.TemporaryDirectory() as t:
        base = Path(t)

        # R-1 --json: commands from onboard and the stack from the lockfile, nothing written
        p = make(base, "node", {"package.json": NODE, "package-lock.json": LOCK})
        r = run(p, "--json")
        try:
            k = json.loads(r.stdout)
        except ValueError:
            k = {}
        check(k.get("commands", {}).get("test", {}).get("command") == "npm test", f"R-1: test command: {r.stdout}{r.stderr}")
        check([s.get("technology") for s in k.get("stack", [])] == ["React"]
              and k["stack"][0].get("version") == "19.1.0", f"R-1: stack from the lockfile: {k.get('stack')}")
        check(not (p / ".claude" / "repo").exists(), "R-1: --json writes nothing")

        # R-2 --dry-run: the proposal names the repo files, writes nothing
        r = run(p, "--dry-run")
        check(".claude/rules/repo/index.md" in r.stdout and ".claude/skills/repo-stack/SKILL.md" in r.stdout,
              f"R-2: the proposal lists the repo files: {r.stdout}{r.stderr}")
        check(not (p / ".claude" / "repo").exists() and not (p / "verify.sh").exists(), "R-2: --dry-run writes nothing")

        # R-2b without a terminal and without --yes: the .tf/ skeleton as tf init always made it, nothing else
        r = run(p)
        check((p / ".tf" / "config" / "config.yaml").is_file() and not (p / ".claude" / "repo").exists()
              and "tf init --yes" in r.stdout, f"R-2b: no consent → only the skeleton: {r.stdout[-300:]}{r.stderr}")

        # R-3 --yes: one place in .claude/, plus what onboard wrote before (verify.sh, the gate)
        r = run(p, "--yes")
        check(r.returncode == 0, f"R-3: tf init --yes exits 0: {r.stdout}{r.stderr}")
        index = read(p / ".claude" / "rules" / "repo" / "index.md")
        check(index and not index.startswith("---"), f"R-3: index.md is a rule without `paths` (always loaded): {index[:80]}")
        check(len(index.strip().splitlines()) <= 15, f"R-3: index.md at most 15 lines: {len(index.splitlines())}")
        check("React 19.1.0" in index and "./verify.sh" in index and "repo-stack" in index,
              f"R-3: index.md names the stack, the verification command and the repo skills: {index}")
        skill = read(p / ".claude" / "skills" / "repo-stack" / "SKILL.md")
        check(skill.startswith("---\nname: repo-stack\ndescription: ") and "| React | 19.1.0 | ui-framework |" in skill,
              f"R-3: repo-stack is a skill with the versions: {skill[:300]}")
        k = json.loads(read(p / ".claude" / "repo" / "knowledge.json") or "{}")
        written = k.get("files", {})
        check(set(written) >= {".claude/rules/repo/index.md", ".claude/skills/repo-stack/SKILL.md",
                               ".claude/repo/readiness.md"}, f"R-3: knowledge.json records the written files: {written}")
        check(written.get(".claude/rules/repo/index.md") == sha(p / ".claude/rules/repo/index.md"),
              "R-3: knowledge.json keeps each file's checksum")
        check("Repository readiness" in read(p / ".claude" / "repo" / "readiness.md"), "R-3: readiness.md in .claude/repo/")
        check(not (p / ".tf" / "reports" / "readiness.md").exists(), "R-3: no second readiness copy in .tf/reports/")
        check((p / "verify.sh").is_file() and (p / ".claude" / "quality-gate.json").is_file(),
              "R-3: verify.sh and the quality gate (the project setup)")
        check((p / ".tf" / "config" / "config.yaml").is_file(), "R-3: the .tf/ skeleton (former tf init)")
        check(not (p / ".claude" / "skills" / "repo-recipes").exists() and not (p / ".claude/skills/repo-ui").exists(),
              "R-3: no source files → no repo-recipes, no repo-ui")
        check((p / ".claude" / "repo" / "code.json").is_file(), "R-3: the code facts in .claude/repo/code.json")

        # R-4 --refresh: an unchanged file follows the project, a file the human changed is kept
        own = p / ".claude" / "skills" / "repo-stack" / "SKILL.md"
        own.write_text(read(own) + "\nOur note: upgrade React only with the design team.\n", encoding="utf-8")
        mine, verify_before = sha(own), sha(p / "verify.sh")
        pkg = {**NODE, "dependencies": {"react": "^19.2.0"}, "scripts": {**NODE["scripts"], "build": "vite build"}}
        (p / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
        (p / "package-lock.json").write_text(lock(react="19.2.0"), encoding="utf-8")
        r = run(p, "--refresh")
        check(r.returncode == 0, f"R-4: --refresh exits 0: {r.stdout}{r.stderr}")
        check(sha(own) == mine, "R-4: the skill the human changed is not overwritten")
        check("repo-stack" in r.stdout and "kept" in r.stdout, f"R-4: --refresh says which file it kept: {r.stdout}")
        index = read(p / ".claude" / "rules" / "repo" / "index.md")
        check("React 19.2.0" in index and "npm run build" in index, f"R-4: the unchanged index.md follows the project: {index}")
        check(sha(p / "verify.sh") == verify_before,
              "R-4: --refresh does not touch the files from onboard (verify.sh)")
        k = json.loads(read(p / ".claude" / "repo" / "knowledge.json"))
        check(k["files"][".claude/skills/repo-stack/SKILL.md"] != mine,
              "R-4: the checksum of a kept file stays the one tf init wrote (a later run still sees the human's change)")

        # R-5 the code itself → repo-recipes (exemplar files), repo-ui (+ catalog.md, rules/repo/ui.md);
        # no UI code any more → repo-ui and its rule go (when unchanged)
        p = make(base, "ui", UI)
        run(p, "--yes")
        recipes = read(p / ".claude" / "skills" / "repo-recipes" / "SKILL.md")
        check(recipes.startswith("---\nname: repo-recipes\ndescription: ") and "src/" in recipes,
              f"R-5: repo-recipes names exemplar files: {recipes[:400]}")
        ui = read(p / ".claude" / "skills" / "repo-ui" / "SKILL.md")
        check(ui.startswith("---\nname: repo-ui\ndescription: ") and "catalog.md" in ui, f"R-5: repo-ui: {ui[:300]}")
        check("Button" in read(p / ".claude" / "skills" / "repo-ui" / "catalog.md"), "R-5: the catalog lists Button")
        check((p / ".claude" / "rules" / "repo" / "ui.md").is_file(), "R-5: the short UI rule in .claude/rules/repo/")
        check("repo-ui" in read(p / ".claude/rules/repo/index.md"), "R-5: index.md lists repo-ui")
        for f in ("src/components/Card.tsx", "src/pages/Orders.tsx", "src/pages/Invoices.tsx"):
            (p / f).unlink()
        (p / "package.json").write_text(json.dumps(NODE), encoding="utf-8")
        (p / "package-lock.json").write_text(LOCK, encoding="utf-8")
        r = run(p, "--refresh")
        check(not (p / ".claude" / "skills" / "repo-ui").exists(), f"R-5: no UI code → repo-ui removed: {r.stdout}")
        k = json.loads(read(p / ".claude" / "repo" / "knowledge.json"))
        check(".claude/skills/repo-ui/SKILL.md" not in k["files"], "R-5: a removed file leaves knowledge.json")
        check("repo-ui" not in read(p / ".claude/rules/repo/index.md"), "R-5: index.md no longer lists repo-ui")

        # R-6 private install: the repo knowledge stays local (.git/info/exclude); shared: nothing excluded
        if shutil.which("git"):
            p = make(base, "git-private", {"package.json": NODE})
            subprocess.run(["git", "init", "-q", str(p)], capture_output=True)
            run(p, "--yes")
            exclude = read(p / ".git" / "info" / "exclude").splitlines()
            check({".claude/skills/repo-*/", ".claude/rules/repo/", ".claude/repo/"} <= set(exclude),
                  f"R-6: private install excludes the repo knowledge: {exclude}")
            p = make(base, "git-shared", {"package.json": NODE}, mode="shared")
            subprocess.run(["git", "init", "-q", str(p)], capture_output=True)
            run(p, "--yes")
            ignored = read(p / ".gitignore") + read(p / ".git" / "info" / "exclude")
            check(".claude/repo/" not in ignored and ".claude/rules/repo/" not in ignored,
                  f"R-6: shared install commits the repo knowledge: {ignored}")

        # R-7 an empty directory: no crash, the verdict says there are no tests
        p = make(base, "empty", {})
        r = run(p, "--refresh")
        check(r.returncode == 0 and (p / ".claude/rules/repo/index.md").is_file(), f"R-7: empty project: {r.stdout}{r.stderr}")

        # R-8 the command: tf init runs repo_init.py; tf onboard and tf learn are gone (no aliases)
        p = make(base, "cmd", {"package.json": NODE})
        r = tf(p, "init", "--dry-run")
        check(r.returncode == 0 and ".claude/rules/repo/index.md" in r.stdout, f"R-8: tf init: {r.stdout}{r.stderr}")
        check(not (p / ".claude" / "repo").exists(), "R-8: --dry-run through tf writes nothing")
        for gone in ("onboard", "learn", "addon"):
            r = tf(p, gone)
            check(r.returncode != 0 and not (p / ".claude" / "repo").exists(),
                  f"R-8: tf {gone} is no command any more: {r.returncode} {r.stdout[-200:]}{r.stderr[-200:]}")

        # R-9 each step says what it does (stderr, so --json stays clean), in the order it runs
        p = make(base, "steps", {"package.json": NODE})
        r = run(p, "--yes")
        steps = ["Collecting commands and readiness", "Reading the code", "Writing project setup",
                 "Writing repository knowledge"]
        at = [r.stderr.find(s) for s in steps]
        check(all(i >= 0 for i in at) and at == sorted(at), f"R-9: --yes announces its steps in order: {r.stderr}")
        r = run(p, "--json")
        check("Collecting commands" in r.stderr and "Reading the code" in r.stderr
              and json.loads(r.stdout or "{}").get("contract") == 1,
              f"R-9: --json announces the steps on stderr, stdout stays JSON: {r.stderr}")
        r = run(p, "--refresh")
        check("Reading the code" in r.stderr and "Writing repository knowledge" in r.stderr
              and "Writing project setup" not in r.stderr, f"R-9: --refresh announces only its own steps: {r.stderr}")

        # R-10 baseline patterns chosen by the project (`patterns`, plan 2026-12-12-wzorce-bazowe-projektu) open
        # repo-recipes, before the exemplars found in the code; also without any found exemplar
        p = make(base, "patterns", {**UI, ".tf/config/config.yaml":
                                    "patterns:\n  ui-component:\n    file: src/components/Card.tsx\n"
                                    "    when_paths: [\"src/components/**\"]\n    note: \"props typed, one export\"\n"})
        run(p, "--yes")
        recipes = read(p / ".claude" / "skills" / "repo-recipes" / "SKILL.md")
        at = recipes.find("Baseline patterns")
        check(at > 0 and "ui-component" in recipes and "props typed, one export" in recipes
              and at < recipes.find("src/pages/"),
              f"R-10: repo-recipes opens with the project's baseline patterns: {recipes[:600]}")
        p = make(base, "patterns-only", {"package.json": NODE, ".tf/config/config.yaml":
                                         "patterns:\n  errors:\n    file: src/errors.ts\n    when_paths: [\"src/**\"]\n"})
        run(p, "--yes")
        recipes = read(p / ".claude" / "skills" / "repo-recipes" / "SKILL.md")
        check("Baseline patterns" in recipes and "src/errors.ts" in recipes,
              f"R-10: patterns alone are enough for repo-recipes: {recipes[:400]}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tf init tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

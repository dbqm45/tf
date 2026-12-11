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
os.environ["TF_NO_PLUGIN_REGISTER"] = "1"   # installs here never call the real Claude Code CLI (plugin_register.py)

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
ENGINE = ROOT / ".tf" / "factory"
HOOKS = ROOT / ".claude" / "hooks"
CTF = ENGINE / "tf.py"

NODE = {"name": "app", "scripts": {"test": "vitest run", "lint": "eslint .", "typecheck": "tsc --noEmit"},
        "dependencies": {"react": "^19.1.0"}}
REGISTRY = {"technologies": [{"id": "react", "name": "React", "skill": "fw-react", "detect": {"npm": ["react"]}}]}
ENGINE_FILES = ("repo_init.py", "onboard.py", "analyze.py", "addons.py", "tf.py")


def make(base: Path, name: str, files: dict, mode: str = "private") -> Path:
    """A project with the factory as an install leaves it: the engine in .tf/factory/, detect_stack in .claude/hooks/."""
    p = base / name
    for rel, body in {".claude/factory-manifest.json": {"version": "1.0.0", "mode": mode},
                      ".claude/skills/core-stack-sync/references/technologies.json": REGISTRY, **files}.items():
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
    (p / ".claude" / "hooks").mkdir(parents=True, exist_ok=True)
    for name_ in ("detect_stack.py", "hook_errors.py"):
        if (HOOKS / name_).is_file():
            shutil.copy(HOOKS / name_, p / ".claude" / "hooks" / name_)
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

        # R-1 --json: commands from onboard and the stack from detect_stack, nothing written
        p = make(base, "node", {"package.json": NODE, "package-lock.json": "{}"})
        r = run(p, "--json")
        try:
            k = json.loads(r.stdout)
        except ValueError:
            k = {}
        check(k.get("commands", {}).get("test", {}).get("command") == "npm test", f"R-1: test command: {r.stdout}{r.stderr}")
        check([s.get("technology") for s in k.get("stack", [])] == ["React"]
              and k["stack"][0].get("version") == "19.1.0", f"R-1: stack from detect_stack: {k.get('stack')}")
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
        check(skill.startswith("---\nname: repo-stack\ndescription: ") and "| React | 19.1.0 |" in skill,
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
              "R-3: verify.sh and the quality gate as tf onboard wrote them")
        check((p / ".tf" / "config" / "config.yaml").is_file(), "R-3: the .tf/ skeleton (former tf init)")
        check(not (p / ".claude" / "skills" / "repo-recipes").exists(), "R-3: no dna output → no repo-recipes")

        # R-4 --refresh: an unchanged file follows the project, a file the human changed is kept
        own = p / ".claude" / "skills" / "repo-stack" / "SKILL.md"
        own.write_text(read(own) + "\nOur note: upgrade React only with the design team.\n", encoding="utf-8")
        mine, verify_before = sha(own), sha(p / "verify.sh")
        pkg = {**NODE, "dependencies": {"react": "^19.2.0"}, "scripts": {**NODE["scripts"], "build": "vite build"}}
        (p / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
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

        # R-5 the add-ons' output (`provides.knowledge` in addon.yaml) → repo-recipes, repo-ui;
        # gone output → the skill goes (if unchanged). The core knows no add-on by name: two made-up ones here.
        know = {"name": "know", "version": "1.0.0", "contract": 1, "provides": {"knowledge": {
            "docs": "out/docs.md", "recipes": "out/exemplars.md", "ui": "out/ui.md", "escape": "../../../x.md"}}}
        agreed = {"name": "agreed", "version": "1.0.0", "contract": 1,
                  "provides": {"knowledge": {"ui": "out/other-ui.md"}}}
        p = make(base, "addons", {"package.json": NODE, ".tf/addons/know/addon.yaml": know,
                                  ".tf/addons/know/out/exemplars.md": "# Exemplars\n", ".tf/addons/know/out/ui.md": "# UI\n",
                                  ".tf/addons/know/out/docs.md": "# Docs\n", ".tf/addons/agreed/addon.yaml": agreed,
                                  ".tf/addons/agreed/out/INDEX.md": "# Standards\n",
                                  ".tf/addons/agreed/out/other-ui.md": "# Other\n"})
        run(p, "--yes")
        for name, path in (("repo-recipes", ".tf/addons/know/out/exemplars.md"),
                           ("repo-ui", ".tf/addons/agreed/out/other-ui.md")):
            text = read(p / ".claude" / "skills" / name / "SKILL.md")
            check(text.startswith(f"---\nname: {name}\ndescription: ") and path in text,
                  f"R-5: {name} points to {path}: {text[:200]}")
        check(".tf/addons/know/out/docs.md" in read(p / ".claude/skills/repo-stack/SKILL.md"),
              "R-5: repo-stack points to the documentation of these versions")
        check(not (p / ".claude" / "skills" / "repo-escape").exists(), "R-5: an unknown kind gets no skill")
        (p / ".tf/addons/agreed/out/other-ui.md").unlink()
        (p / ".tf/addons/know/out/ui.md").unlink()
        r = run(p, "--refresh")
        check(not (p / ".claude" / "skills" / "repo-ui").exists(), f"R-5: no UI output → repo-ui removed: {r.stdout}")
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

        # R-8 the command: tf init runs repo_init.py; tf onboard is an alias with a note
        p = make(base, "cmd", {"package.json": NODE})
        r = tf(p, "init", "--dry-run")
        check(r.returncode == 0 and ".claude/rules/repo/index.md" in r.stdout, f"R-8: tf init: {r.stdout}{r.stderr}")
        r = tf(p, "onboard", "--dry-run")
        check(r.returncode == 0 and "tf init" in r.stderr and ".claude/rules/repo/index.md" in r.stdout,
              f"R-8: tf onboard is an alias of tf init: {r.stdout}{r.stderr}")
        check(not (p / ".claude" / "repo").exists(), "R-8: --dry-run through tf writes nothing")
        r = tf(p, "learn")
        check(r.returncode == 0 and (p / ".claude/rules/repo/index.md").is_file() and not (p / "verify.sh").exists(),
              f"R-8: tf learn refreshes the repo knowledge without the onboard files: {r.stdout}{r.stderr}")

        # R-9 each step says what it does (stderr, so --json stays clean), in the order it runs
        p = make(base, "steps", {"package.json": NODE})
        r = run(p, "--yes")
        steps = ["Collecting commands and readiness", "Collecting stack and versions", "Writing project setup",
                 "Writing repository knowledge"]
        at = [r.stderr.find(s) for s in steps]
        check(all(i >= 0 for i in at) and at == sorted(at), f"R-9: --yes announces its steps in order: {r.stderr}")
        r = run(p, "--json")
        check(r.stderr.count("Collecting") >= 2 and json.loads(r.stdout or "{}").get("contract") == 1,
              f"R-9: --json announces the steps on stderr, stdout stays JSON: {r.stderr}")
        r = run(p, "--refresh")
        check("Collecting stack and versions" in r.stderr and "Writing repository knowledge" in r.stderr
              and "Writing project setup" not in r.stderr, f"R-9: --refresh announces only its own steps: {r.stderr}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tf init tests")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""The project setup of `tf init` (.tf/factory/repo_init.py with knowledge/project.py): detecting the project's commands
from files, a readiness report in plain language, writing `.claude/quality-gate.json` — without running anything in the
project. python3 .claude/tests/test_project_setup.py"""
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
INIT = ROOT / ".tf" / "factory" / "repo_init.py"
CTF = ROOT / ".tf" / "factory" / "tf.py"

NODE = {"name": "app", "scripts": {"test": "vitest run", "lint": "eslint .", "typecheck": "tsc --noEmit",
                                   "build": "vite build"}}


def make(base: Path, name: str, files: dict) -> Path:
    p = base / name
    for rel, body in files.items():
        f = p / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    p.mkdir(parents=True, exist_ok=True)
    return p


def run(project: Path, *args: str):
    return subprocess.run([sys.executable, str(INIT), *args], cwd=project, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60, env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)})


def detected(project: Path) -> dict:
    r = run(project, "--json")
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": r.stdout + r.stderr}


def cmds(d: dict) -> dict:
    return {k: v.get("command") for k, v in (d.get("commands") or {}).items()}


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    if not INIT.is_file():
        print(f"✗ missing {INIT}")
        return 1
    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        p = make(base, "npm", {"package.json": NODE, "package-lock.json": "{}", ".gitignore": "node_modules\n",
                               ".github/workflows/ci.yml": "on: push\n"})
        d = detected(p)
        check(cmds(d) == {"test": "npm test", "lint": "npm run lint", "typecheck": "npm run typecheck",
                          "build": "npm run build"}, f"O-1: package.json scripts -> npm commands: {d}")
        check(d.get("verdict") == "ready" and not (p / ".claude").exists() and not (p / ".tf").exists(),
              f"O-2: complete -> the 'ready' verdict; --json writes nothing: {d.get('verdict')}")

        # O-44..47 (plan 2026-12-12-granice-architektury-przy-init): are module boundaries enforced by a tool
        b = make(base, "b-cruiser", {"package.json": {**NODE, "devDependencies": {"dependency-cruiser": "^16"}},
                                     ".dependency-cruiser.cjs": "module.exports = {forbidden: []};\n"})
        bd = detected(b).get("boundaries") or {}
        check(bd.get("enforced") is True and bd.get("tool") == "dependency-cruiser"
              and bd.get("source") == ".dependency-cruiser.cjs",
              f"O-44: a dependency-cruiser configuration -> boundaries enforced, with the source file: {bd}")
        b = make(base, "b-importlinter", {"pyproject.toml": '[project]\nname = "x"\n[tool.pytest.ini_options]\n'
                                                            '[tool.importlinter]\nroot_package = "x"\n'})
        bd = detected(b).get("boundaries") or {}
        check(bd.get("enforced") is True and bd.get("tool") == "import-linter" and bd.get("source") == "pyproject.toml",
              f"O-45: [tool.importlinter] in pyproject.toml -> import-linter: {bd}")
        b = make(base, "b-none", {"package.json": NODE, "package-lock.json": "{}"})
        bd = detected(b).get("boundaries") or {}
        r = run(b, "--yes")
        rep = (b / ".claude" / "repo" / "readiness.md")
        rtext = rep.read_text(encoding="utf-8") if rep.is_file() else ""
        sect = rtext.split("## Module boundaries", 1)[-1].split("\n## ", 1)[0] if "## Module boundaries" in rtext else ""
        check(bd.get("enforced") is False and "dependency-cruiser" in (bd.get("proposal") or "")
              and "enforced: no" in sect and "dependency-cruiser" in sect and "linter" in sect,
              f"O-46: no tool -> not enforced, a proposal for the stack and a section in the report: {bd} {sect!r}")
        b = make(base, "b-nx", {"package.json": NODE, "package-lock.json": "{}", ".gitignore": "x\n",
                                ".github/workflows/ci.yml": "on: push\n", "nx.json": "{}",
                                "eslint.config.mjs": "export default [{rules: {'@nx/enforce-module-boundaries': 'error'}}];\n"})
        d = detected(b)
        bd = d.get("boundaries") or {}
        check(bd.get("enforced") is True and bd.get("tool") == "Nx enforce-module-boundaries"
              and bd.get("source") == "eslint.config.mjs" and d.get("verdict") == "ready",
              f"O-47: the Nx rule in the ESLint configuration -> enforced; the verdict does not change: {bd} {d.get('verdict')}")

        p = make(base, "notest", {"package.json": {"scripts": {"test": 'echo "Error: no test specified" && exit 1'}}})
        r = run(p, "--json")
        d = json.loads(r.stdout)
        check("test" not in cmds(d) and d.get("verdict") == "no-tests" and r.returncode == 1,
              f"O-3: the default npm script is not tests -> the no-tests verdict, code 1: {r.returncode} {d}")

        p = make(base, "pnpm", {"package.json": NODE, "pnpm-lock.yaml": ""})
        check(cmds(detected(p)).get("test") == "pnpm test" and cmds(detected(p)).get("lint") == "pnpm run lint",
              f"O-4: pnpm-lock.yaml -> pnpm: {cmds(detected(p))}")

        p = make(base, "py", {"pyproject.toml": '[project]\nname = "x"\n[tool.pytest.ini_options]\n[tool.ruff]\n'
                                                '[tool.mypy]\n', "uv.lock": "", "tests/test_a.py": "def test_a(): pass\n"})
        check(cmds(detected(p)) == {"test": "uv run pytest", "lint": "uv run ruff check .", "typecheck": "uv run mypy ."},
              f"O-5: pyproject with pytest, ruff, mypy and uv.lock: {cmds(detected(p))}")

        # dogfood 2026-12-12: unittest without a manifest; `python3 -m unittest` finds nothing in tests/ without __init__.py
        p = make(base, "py-plain", {"src/m.py": "x = 1\n", "tests/test_m.py": "import unittest\n"})
        check(cmds(detected(p)) == {"test": "python3 -m unittest discover -s tests"},
              f"O-5b: tests/test_*.py without a manifest or __init__.py -> unittest discover: {cmds(detected(p))}")
        src = (detected(p).get("commands") or {}).get("test", {}).get("source")
        check(src == "tests/test*.py", f"O-5e: the source names the files it came from, not a missing pyproject.toml: {src}")
        p = make(base, "py-pkg", {"pyproject.toml": '[project]\nname = "x"\n', "tests/__init__.py": "",
                                  "tests/test_m.py": "import unittest\n"})
        check(cmds(detected(p)) == {"test": "python3 -m unittest"},
              f"O-5c: a tests package -> python3 -m unittest: {cmds(detected(p))}")
        p = make(base, "py-none", {"tests/fixtures.json": "{}", "README.md": "# x\n"})
        check("test" not in cmds(detected(p)), f"O-5d: tests/ without test*.py is not Python tests: {cmds(detected(p))}")

        p = make(base, "go", {"go.mod": "module x\n\ngo 1.23\n", "go.sum": ""})
        check(cmds(detected(p)) == {"test": "go test ./...", "lint": "go vet ./...", "build": "go build ./..."},
              f"O-6: go.mod: {cmds(detected(p))}")

        p = make(base, "mvn", {"pom.xml": "<project/>", "mvnw": "#!/bin/sh\n"})
        check(cmds(detected(p)).get("test") == "./mvnw -q test", f"O-7: pom.xml z mvnw: {cmds(detected(p))}")

        p = make(base, "make", {"Makefile": "test:\n\tpytest\nlint:\n\truff check .\n.PHONY: test lint\n"})
        check(cmds(detected(p)) == {"test": "make test", "lint": "make lint"}, f"O-8: a Makefile as a fallback: {cmds(detected(p))}")

        p = make(base, "empty", {"README.md": "# x\n"})
        r = run(p, "--json")
        check(r.returncode == 1 and json.loads(r.stdout).get("verdict") == "no-tests",
              f"O-9: nothing detected -> no-tests, no exception: {r.stdout}{r.stderr}")

        # writing: only with --yes; an existing gate configuration is not overwritten
        p = make(base, "write", {"package.json": NODE, "package-lock.json": "{}"})
        r = run(p)
        check(r.returncode == 0 and not (p / ".claude" / "quality-gate.json").exists() and "--yes" in r.stdout
              and "npm test" in r.stdout, f"O-10: without --yes and without a terminal only a proposal: {r.stdout}{r.stderr}")
        r = run(p, "--yes")
        gate = p / ".claude" / "quality-gate.json"
        report = p / ".claude" / "repo" / "readiness.md"
        want = "npm test" if os.name == "nt" else "./verify.sh"
        check(r.returncode == 0 and gate.is_file() and json.loads(gate.read_text()).get("command") == want,
              f"O-11: --yes writes the verification command to the gate ({want}): {r.stdout}{r.stderr}")
        npmrc = (p / ".npmrc").read_text(encoding="utf-8") if (p / ".npmrc").is_file() else ""
        check("min-release-age=7" in npmrc and "version cooldown" in r.stdout,
              f"O-11b: --yes also writes the package manager's version cooldown (N10): {npmrc!r} {r.stdout}")
        text = report.read_text(encoding="utf-8") if report.is_file() else ""
        check(all(h in text for h in ("## What is there", "## What is missing", "## What the factory blocks", "## When a human should look")),
              f"O-12: the readiness report has fixed sections: {text[:300]}")
        blocking = text.split("## What the factory blocks", 1)[-1].split("## ", 1)[0]
        n = sum(1 for ln in blocking.splitlines() if ln.startswith("- "))
        check(1 <= n <= 5, f"O-13: at most five blocking checks ({n}): {blocking}")
        check(not any(w in text.lower() for w in ("hook", "tier", "harness", "triaż")),
              "O-14: a human-facing report without factory-internals vocabulary")
        gate.write_text(json.dumps({"command": "npm run test:ci", "watch": ["src/"]}))
        r = run(p, "--yes")
        check(json.loads(gate.read_text()).get("command") == "npm run test:ci" and "stays unchanged" in r.stdout,
              f"O-15: an existing gate configuration stays, with a note: {r.stdout}")
        r = run(p, "--dry-run", "--yes")
        check(r.returncode == 0 and "npm test" in r.stdout, f"O-16: --dry-run shows the proposal: {r.stdout}{r.stderr}")

        # `related` is not guessed from a technology table: the gate stays with `command`, the /tf-task loop proposes one
        p = make(base, "nx", {"package.json": {**NODE, "devDependencies": {"jest": "^29.7.0"}}, "package-lock.json": "{}",
                              "nx.json": "{}"})
        r = run(p, "--yes")
        cfg = json.loads((p / ".claude" / "quality-gate.json").read_text()) if (p / ".claude" / "quality-gate.json").is_file() else {}
        check(cfg.get("command") and "related" not in cfg and "related" in r.stdout and "/tf" in r.stdout,
              f"O-16a: no technology table — a gate with command only, a hint that /tf proposes related: {cfg} {r.stdout}")
        p = make(base, "gate-old", {"package.json": NODE, ".claude/quality-gate.json": {"command": "npm test"}})
        r = run(p, "--yes")
        check(json.loads((p / ".claude" / "quality-gate.json").read_text()) == {"command": "npm test"} and "related" in r.stdout,
              f"O-16b: an existing gate without related stays unchanged, with the hint: {r.stdout}")
        p = make(base, "gate-rel", {"package.json": NODE,
                                    ".claude/quality-gate.json": {"command": "npm test", "related": "x {files}"}})
        r = run(p, "--yes")
        check("Speed:" not in r.stdout, f"O-16c: a gate with related — no hint: {r.stdout}")

        p = make(base, "dry", {"package.json": NODE})
        r = run(p, "--dry-run", "--yes")
        check(not (p / ".claude").exists() and not (p / ".tf").exists(), "O-17: --dry-run writes nothing")
        check("lockfile" not in r.stdout.lower() or "no dependency lockfile" in r.stdout.lower(), f"O-18: a missing version lock file is named: {r.stdout}")

        # part 2: one verification command (lint, types, tests), commands in the repo index, a trial run on request
        if os.name != "nt":
            p = make(base, "verify", {"package.json": NODE, "package-lock.json": "{}"})
            run(p, "--yes")
            v = p / "verify.sh"
            body = v.read_text(encoding="utf-8") if v.is_file() else ""
            order = [body.find(c) for c in ("npm run lint", "npm run typecheck", "npm test")]
            check(v.is_file() and os.access(v, os.X_OK) and -1 not in order and order == sorted(order)
                  and "set -e" in body and "npm run build" not in body,
                  f"O-21: verify.sh executable, in the order lint -> types -> tests, without build: {body}")
            text = (p / ".claude" / "repo" / "readiness.md").read_text(encoding="utf-8")
            blocking = text.split("## What the factory blocks", 1)[-1].split("## ", 1)[0]
            n = sum(1 for ln in blocking.splitlines() if ln.startswith("- "))
            check(n == 5 and "npm run lint" in blocking and "npm run typecheck" in blocking and "Only warns" in text
                  and "npm run build" in text.split("Only warns", 1)[-1],
                  f"O-22: lint and types block (five checks in all), build only warns: {blocking}")

            p = make(base, "own-verify", {"package.json": NODE, "verify.sh": "#!/bin/sh\necho moje\n"})
            r = run(p, "--yes")
            check((p / "verify.sh").read_text() == "#!/bin/sh\necho moje\n" and "stays unchanged" in r.stdout
                  and json.loads((p / ".claude" / "quality-gate.json").read_text()).get("command") == "./verify.sh",
                  f"O-23: an existing verify.sh stays and is the gate command: {r.stdout}")

            p = make(base, "run", {"Makefile": "test:\n\t@echo testy-ok\nlint:\n\t@echo lint-ok\n"})
            if shutil.which("make"):
                r = run(p, "--yes", "--verify")
                check(r.returncode == 0 and "Verification passes" in r.stdout, f"O-24: --verify runs the verification once, green: {r.stdout}{r.stderr}")
                (p / "Makefile").write_text("test:\n\t@echo FAILED test_x; exit 1\nlint:\n\t@echo lint-ok\n")
                r = run(p, "--yes", "--verify")
                check(r.returncode == 1 and "does not pass" in r.stdout and "FAILED test_x" in r.stdout,
                      f"O-25: --verify with red tests -> code 1 and the end of the output: {r.stdout}{r.stderr}")
                (p / "gen.py").write_text("import sys\nprint('PIERWSZY-BLAD')\nfor i in range(300):\n"
                                          "    print(f'linia-{i}-' + 'x' * 20)\nprint('PODSUMOWANIE-1-failed')\nsys.exit(1)\n")
                (p / "Makefile").write_text(f"test:\n\t@{sys.executable} gen.py\nlint:\n\t@echo lint-ok\n")
                r = run(p, "--yes", "--verify")
                saved = p / ".tf" / "logs" / "verify-output.txt"
                check(r.returncode == 1 and "PIERWSZY-BLAD" in r.stdout and "PODSUMOWANIE-1-failed" in r.stdout
                      and "linia-150-" not in r.stdout and "skipped" in r.stdout and ".tf/logs/verify-output.txt" in r.stdout
                      and saved.is_file() and "linia-150-" in saved.read_text(encoding="utf-8"),
                      f"O-34: long --verify output -> the beginning and the end on screen, all of it in a file: {r.stdout[-400:]}")

        block = ("moje zasady\n\n<!-- team-factory:begin -->\n## Agent team (team factory)\n\n### Commands\n"
                 "- Test: `npm test` (adapt to your project)\n\n### Stack\n- x\n"
                 "<!-- team-factory:end -->\nna końcu\n")
        p = make(base, "md", {"pyproject.toml": "[tool.pytest.ini_options]\n[tool.ruff]\n", "uv.lock": "",
                              "CLAUDE.local.md": block})
        r = run(p, "--yes")
        index = p / ".claude" / "rules" / "repo" / "index.md"
        idx = index.read_text(encoding="utf-8") if index.is_file() else ""
        check((p / "CLAUDE.local.md").read_text(encoding="utf-8") == block and "Test `uv run pytest`" in idx
              and "Lint `uv run ruff check .`" in idx,
              f"O-26: the project's commands go to the repo index, the instructions file stays untouched: {idx}")
        p = make(base, "nomd", {"pyproject.toml": "[tool.pytest.ini_options]\n", "CLAUDE.md": "# moje\n"})
        run(p, "--yes")
        check((p / "CLAUDE.md").read_text() == "# moje\n" and not (p / "CLAUDE.local.md").exists(),
              "O-27: an instructions file stays untouched; no new one is created")

        # private installation: the files from tf init stay local, the working tree clean (the /tf-task loop requires it)
        if shutil.which("git") and os.name != "nt":
            def git(repo, *a):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo,
                                      capture_output=True, text=True)
            for mode in ("private", "shared"):
                p = make(base, f"git-{mode}", {"package.json": NODE, "package-lock.json": "{}"})
                git(p, "init", "-q", "-b", "main")
                git(p, "add", "-A")
                git(p, "commit", "-qm", "init")
                (p / ".claude").mkdir()
                (p / ".claude" / "factory-manifest.json").write_text(json.dumps({"mode": mode}))
                (p / ".git" / "info").mkdir(exist_ok=True)
                with (p / ".git" / "info" / "exclude").open("a") as f:
                    f.write(".claude/factory-manifest.json\n.tf/\n")
                r = run(p, "--yes")
                run(p, "--yes")
                dirty = git(p, "status", "--porcelain", "-uall").stdout.strip()   # -uall: files, not collapsed directories
                excl = (p / ".git" / "info" / "exclude").read_text()
                if mode == "private":
                    check(dirty == "" and excl.count("verify.sh") == 1 and excl.count(".claude/quality-gate.json") == 1
                          and "stay local" in r.stdout,
                          f"O-31: private installation -> a clean tree, entries in .git/info/exclude once: {dirty!r} {r.stdout[-300:]}")
                else:
                    check("verify.sh" in dirty and "quality-gate.json" in dirty and "verify.sh" not in excl
                          and "To commit" in r.stdout,
                          f"O-32: team installation -> files to commit, no ignore entries: {dirty!r} {r.stdout[-300:]}")
            p = make(base, "git-tracked", {"package.json": NODE, "verify.sh": "#!/bin/sh\n"})
            git(p, "init", "-q", "-b", "main")
            git(p, "add", "-A")
            git(p, "commit", "-qm", "init")
            (p / ".claude").mkdir()
            (p / ".claude" / "factory-manifest.json").write_text(json.dumps({"mode": "private"}))
            run(p, "--yes")
            excl = (p / ".git" / "info" / "exclude").read_text() if (p / ".git" / "info" / "exclude").exists() else ""
            check("verify.sh" not in excl and ".claude/quality-gate.json" in excl,
                  f"O-33: a file already tracked by git does not go into the ignore entries: {excl}")

        # the operations card gets a `preview` entry (for the visual check) only for a web frontend
        for name, pkg, url, start in (
                ("vite", {"scripts": {"dev": "vite", "test": "vitest run"}, "devDependencies": {"vite": "^5"}},
                 "http://localhost:5173", "npm run dev"),
                ("ng", {"scripts": {"start": "ng serve", "test": "ng test"}, "dependencies": {"@angular/core": "^17"}},
                 "http://localhost:4200", "npm start")):
            p = make(base, f"web-{name}", {"package.json": pkg})
            r = run(p, "--yes")
            try:
                prev = json.loads((p / ".tf" / "config" / "operations.json").read_text(encoding="utf-8")).get("preview")
            except (OSError, ValueError):
                prev = None
            check(prev == {"url": url, "start": start, "routes": ["/"]}, f"O-40: preview entry for {name}: {prev} {r.stdout[-200:]}")
        p = make(base, "web-card", {"package.json": {"scripts": {"dev": "vite"}, "devDependencies": {"vite": "^5"}},
                                    ".tf/config/operations.json": {"flags": {"file": None}, "deploy": {"smoke": "x"},
                                                                   "tracker": {"type": "jira"}}})
        run(p, "--yes")
        card = json.loads((p / ".tf" / "config" / "operations.json").read_text(encoding="utf-8"))
        check(card.get("tracker") == {"type": "jira"} and card.get("deploy") == {"smoke": "x"} and "preview" in card,
              f"O-41: an existing card keeps its keys and gets the missing preview: {card}")
        card["preview"]["url"] = "http://localhost:9999"
        (p / ".tf" / "config" / "operations.json").write_text(json.dumps(card), encoding="utf-8")
        run(p, "--yes")
        card = json.loads((p / ".tf" / "config" / "operations.json").read_text(encoding="utf-8"))
        check(card["preview"]["url"] == "http://localhost:9999", f"O-42: an existing preview entry is not overwritten: {card}")
        p = make(base, "not-web", {"package.json": NODE})
        run(p, "--yes")
        card = json.loads((p / ".tf" / "config" / "operations.json").read_text(encoding="utf-8"))
        check("preview" not in card, f"O-43: a project that is not a web frontend gets no preview entry: {card}")

        # tf init passes its arguments to the script in the project
        p = make(base, "tf", {"package.json": NODE, "package-lock.json": "{}",
                              ".claude/factory-manifest.json": {"version": "1.0.0"}})
        (p / ".tf" / "factory").mkdir(parents=True)
        shutil.copy(INIT, p / ".tf" / "factory" / "repo_init.py")
        shutil.copytree(INIT.parent / "knowledge", p / ".tf" / "factory" / "knowledge",
                        ignore=shutil.ignore_patterns("__pycache__"))
        if (INIT.parent / "_vendor").is_dir():   # the vendored PyYAML, as an install has it (CI has no system yaml)
            shutil.copytree(INIT.parent / "_vendor", p / ".tf" / "factory" / "_vendor",
                            ignore=shutil.ignore_patterns("__pycache__"))
        r = subprocess.run([sys.executable, str(CTF), "init", "--json"], cwd=p, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=60)
        try:
            ok = cmds(json.loads(r.stdout)).get("test") == "npm test"
        except ValueError:
            ok = False
        check(ok, f"O-19: tf init passes its arguments: {r.stdout}{r.stderr}")
        r = subprocess.run([sys.executable, str(CTF), "init"], cwd=base / "empty", capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=60)
        check(r.returncode == 2 and "tf install" in r.stdout, f"O-20: without the factory in the directory -> an install hint: {r.stdout}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} tf init project setup tests")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

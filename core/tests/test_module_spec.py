#!/usr/bin/env python3
"""One current specification per module, composed from the tasks (plan point 8, pilot): `module_spec.py` writes
`docs/project/specs/<module>.md` — an index of criterion → test — from a task's spec.md, plan.md and its trace, for the
modules mapped in `specs.modules`; `check` verifies the tests still exist and `drift` finds main-line commits that change
a module without a task. No network and no model.
python3 .claude/tests/test_module_spec.py"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "tf.py").is_file())
ENGINE = ROOT / ".tf" / "factory"
CHANGES = Path("docs") / "project" / "changes"
SPECS = Path("docs") / "project" / "specs"
MODULES = {"billing": ["src/billing/"], "auth": ["src/auth/"]}
TODAY = "2026-12-11"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"tf_{name}", ENGINE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def spec_md(criteria: list[str], removed: list[str] | None = None) -> str:
    out = "# Spec: t\n\n## Acceptance criteria\n\n" + "".join(f"- {c}\n" for c in criteria)
    out += "\n## Unchanged\n\n- none, because new\n\n## Out of scope\n\n- none, because small\n"
    if removed is not None:
        out += "\n## Removed\n\n" + "".join(f"- {r}\n" for r in removed)
    return out


def task(root: Path, key: str, criteria: list[str], plan_rows: list[str], removed: list[str] | None = None) -> None:
    d = root / CHANGES / key
    d.mkdir(parents=True, exist_ok=True)
    (d / "spec.md").write_text(spec_md(criteria, removed), encoding="utf-8")
    (d / "plan.md").write_text("# Plan\n\n" + "".join(f"{r}\n" for r in plan_rows), encoding="utf-8")


def git(root: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", "-C", str(root), *args], env=env, capture_output=True, text=True, check=True).stdout


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    ms = load("module_spec")
    sc = load("spec_check")
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        (root / "tests").mkdir()
        (root / "tests" / "test_billing.py").write_text(
            "import x\n\n\ndef test_ac1_daily_cap():  # AC-1\n    assert x.cap() == 45\n", encoding="utf-8")
        (root / "tests" / "test_auth.py").write_text("def test_login():\n    # AC-2: the session expires\n    pass\n",
                                                    encoding="utf-8")
        # MS-1: criteria go to the modules of their slices' files; the test comes from the trace, with its name
        task(root, "EBO-1", ["AC-1: Given a 12 h stay, when the driver pays, then the fee is 45.",
                             "AC-2: Given a session, when 30 min pass, then it expires."],
             ["- [x] S1 — cap · criteria: AC-1 · files: src/billing/fee.py, tests/test_billing.py",
              "- [x] S2 — expiry · criteria: AC-2 · files: src/auth/session.py, tests/test_auth.py"])
        rows = [{"criterion": "AC-1", "tests": ["tests/test_billing.py:4"]},
                {"criterion": "AC-2", "tests": ["tests/test_auth.py:2"]}]
        res = ms.compose(root, "EBO-1", rows, MODULES, TODAY)
        billing = (root / SPECS / "billing.md").read_text(encoding="utf-8") if (root / SPECS / "billing.md").exists() else ""
        auth = (root / SPECS / "auth.md").read_text(encoding="utf-8") if (root / SPECS / "auth.md").exists() else ""
        check("| EBO-1 AC-1 |" in billing and "tests/test_billing.py::test_ac1_daily_cap" in billing
              and "EBO-1 AC-2" not in billing, f"MS-1a: billing holds AC-1 with its test name: {billing}")
        check("| EBO-1 AC-2 |" in auth and "tests/test_auth.py::test_login" in auth,
              f"MS-1b: auth holds AC-2 (the test name above the AC comment): {auth}")
        check(res.get("billing", {}).get("added") == ["EBO-1 AC-1"], f"MS-1c: the result per module: {res}")
        check("Given a 12 h stay" in billing and "tests are the specification" in billing.lower(),
              f"MS-1d: the criterion in one sentence and the header: {billing}")
        # MS-2: idempotent — composing the same task again changes nothing
        ms.compose(root, "EBO-1", rows, MODULES, TODAY)
        check((root / SPECS / "billing.md").read_text(encoding="utf-8") == billing, "MS-2: a second compose is idempotent")

        # MS-3: MODIFIED and REMOVED; a criterion without a test does not enter
        (root / "tests" / "test_billing.py").write_text(
            "def test_ac1_weekly_cap():  # AC-1\n    pass\n", encoding="utf-8")
        task(root, "EBO-2", ["AC-1: Given a 7 day stay, when the driver pays, then the fee is 200. [replaces EBO-1 AC-1]",
                             "AC-2: Given a receipt, when it is printed, then it shows the cap."],
             ["- [x] S1 — weekly · criteria: AC-1, AC-2 · files: src/billing/fee.py, tests/test_billing.py"],
             removed=["EBO-1 AC-2: the session moved to SSO"])
        res = ms.compose(root, "EBO-2", [{"criterion": "AC-1", "tests": ["tests/test_billing.py:1"]},
                                         {"criterion": "AC-2", "tests": []}], MODULES, TODAY)
        billing = (root / SPECS / "billing.md").read_text(encoding="utf-8")
        auth = (root / SPECS / "auth.md").read_text(encoding="utf-8")
        check("| EBO-1 AC-1 |" not in billing and "| EBO-2 AC-1 |" in billing and "test_ac1_weekly_cap" in billing,
              f"MS-3a: AC-1 replaced: {billing}")
        check("EBO-2 AC-1 replaces EBO-1 AC-1" in billing and "previously: Given a 12 h stay" in billing,
              f"MS-3b: the history keeps the previous criterion: {billing}")
        check("| EBO-2 AC-2 |" not in billing and "EBO-2 AC-2" in " ".join(res.get("billing", {}).get("skipped", [])),
              f"MS-3c: a criterion without a test is not added and is reported: {res}")
        check("| EBO-1 AC-2 |" not in auth and "EBO-2 removed EBO-1 AC-2: the session moved to SSO" in auth,
              f"MS-3d: a removed requirement leaves with its reason: {auth}")
        again = ms.compose(root, "EBO-2", [{"criterion": "AC-1", "tests": ["tests/test_billing.py:1"]},
                                           {"criterion": "AC-2", "tests": []}], MODULES, TODAY)
        check((root / SPECS / "billing.md").read_text(encoding="utf-8") == billing
              and (root / SPECS / "auth.md").read_text(encoding="utf-8") == auth,
              f"MS-3e: composing EBO-2 again keeps the history once: {again}")

        # MS-4: no spec.md, or no mapped module, or no modules configured → nothing is written
        (root / CHANGES / "EBO-3").mkdir(parents=True)
        check(ms.compose(root, "EBO-3", [], MODULES, TODAY) == {}, "MS-4a: a task without spec.md writes nothing")
        task(root, "EBO-4", ["AC-1: Given a, when b, then c is 1."],
             ["- [x] S1 — other · criteria: AC-1 · files: src/other/x.py, tests/test_other.py"])
        before = sorted(p.name for p in (root / SPECS).iterdir())
        check(ms.compose(root, "EBO-4", [{"criterion": "AC-1", "tests": ["tests/test_other.py:1"]}], MODULES, TODAY) == {}
              and sorted(p.name for p in (root / SPECS).iterdir()) == before, "MS-4b: files outside the map → nothing")
        check(ms.compose(root, "EBO-1", rows, {}, TODAY) == {}, "MS-4c: no modules configured (the pilot is off) → nothing")

        # MS-5: check — every requirement's test still exists (the file and, when named, the test in it)
        check(ms.check(root, MODULES) == [], f"MS-5a: all tests exist: {ms.check(root, MODULES)}")
        (root / "tests" / "test_billing.py").write_text("def test_other():\n    pass\n", encoding="utf-8")
        probs = ms.check(root, MODULES)
        check(len(probs) == 1 and "EBO-2 AC-1" in probs[0] and "test_ac1_weekly_cap" in probs[0],
              f"MS-5b: a renamed test is reported: {probs}")

        # MS-6: configuration — specs.modules from .tf/config/config.yaml; nothing configured → {}
        check(ms.modules(root) == {}, f"MS-6a: no configuration → no modules: {ms.modules(root)}")
        (root / ".tf" / "config").mkdir(parents=True)
        (root / ".tf" / "config" / "config.yaml").write_text(
            "specs:\n  modules:\n    billing: [src/billing/]\n    auth: [src/auth/, lib/auth/]\n", encoding="utf-8")
        check(ms.modules(root) == {"billing": ["src/billing/"], "auth": ["src/auth/", "lib/auth/"]},
              f"MS-6b: the map from the configuration: {ms.modules(root)}")

    # MS-7: drift — main-line commits after the module file appeared that change the module without task files
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        git(root, "init", "-q", "-b", "main")
        (root / "src" / "billing").mkdir(parents=True)
        (root / "src" / "billing" / "fee.py").write_text("x = 1\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "feat: start")
        (root / "src" / "billing" / "fee.py").write_text("x = 2\n", encoding="utf-8")
        git(root, "commit", "-qam", "fix: before the pilot")                        # before the module file: not drift
        (root / SPECS).mkdir(parents=True)
        (root / SPECS / "billing.md").write_text("# Module spec: billing\n", encoding="utf-8")
        (root / CHANGES / "EBO-1").mkdir(parents=True)
        (root / CHANGES / "EBO-1" / "task.json").write_text("{}", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "feat: EBO-1 (#1)")
        (root / "src" / "billing" / "fee.py").write_text("x = 3\n", encoding="utf-8")
        git(root, "commit", "-qam", "fix: hotfix without a task")                   # drift
        (root / "src" / "billing" / "fee.py").write_text("x = 4\n", encoding="utf-8")
        (root / CHANGES / "EBO-2").mkdir(parents=True)
        (root / CHANGES / "EBO-2" / "task.json").write_text("{}", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "feat: EBO-2 (#2)")                         # with task files: not drift
        (root / "src" / "billing" / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "chore(release): 1.0.0")                    # a release: not drift
        d = ms.drift(root, MODULES)
        check(list(d) == ["billing"] and [c["subject"] for c in d["billing"]] == ["fix: hotfix without a task"],
              f"MS-7a: one commit changed the module without a task: {d}")
        lines = ms.status_lines(root, MODULES)
        check(any("billing" in ln and "fix: hotfix without a task" in ln for ln in lines),
              f"MS-7b: the status lines name the module and the commit: {lines}")
        # MS-7c: `tf status` (task_state list) shows the warning when the map is configured
        (root / ".tf" / "config").mkdir(parents=True)
        (root / ".tf" / "config" / "config.yaml").write_text("specs:\n  modules:\n    billing: [src/billing/]\n",
                                                             encoding="utf-8")
        r = subprocess.run([sys.executable, str(ENGINE / "task_state.py"), "list"], cwd=root, capture_output=True,
                           text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)}, timeout=60)
        check("fix: hotfix without a task" in r.stdout and "module" in r.stdout.lower(),
              f"MS-7c: tf status warns about the drift: {r.stdout}{r.stderr}")

    # MS-9: at the plan — the modules the plan's files touch, how many requirements, and whether Unchanged names any
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        (root / "tests").mkdir()
        (root / "tests" / "test_billing.py").write_text("def test_ac1_cap():  # AC-1\n    pass\n", encoding="utf-8")
        task(root, "EBO-1", ["AC-1: Given a 12 h stay, when the driver pays, then the fee is 45."],
             ["- [x] S1 — cap · criteria: AC-1 · files: src/billing/fee.py, tests/test_billing.py"])
        ms.compose(root, "EBO-1", [{"criterion": "AC-1", "tests": ["tests/test_billing.py:1"]}], MODULES, TODAY)
        task(root, "EBO-5", ["AC-1: Given a receipt, when it prints, then it shows 45."],
             ["- [ ] S1 — receipt · criteria: AC-1 · files: src/billing/receipt.py, tests/test_receipt.py"])
        hint = " ".join(ms.hint(root, "EBO-5", MODULES))
        check("docs/project/specs/billing.md" in hint and "1 requirement" in hint and "Unchanged" in hint,
              f"MS-9a: the plan touches billing, whose spec holds 1 requirement; Unchanged names none: {hint}")
        spec = (root / CHANGES / "EBO-5" / "spec.md").read_text(encoding="utf-8")
        (root / CHANGES / "EBO-5" / "spec.md").write_text(
            spec.replace("- none, because new", "- EBO-1 AC-1: the daily cap stays 45"), encoding="utf-8")
        hint = " ".join(ms.hint(root, "EBO-5", MODULES))
        check("docs/project/specs/billing.md" in hint and "Unchanged names none" not in hint,
              f"MS-9b: Unchanged names a requirement → no note, only the pointer: {hint}")
        check(ms.hint(root, "EBO-5", {}) == [], "MS-9c: the pilot off → no hint")

    # MS-10: `module_spec.py compose <KEY>` takes the tests from the task's trace (a branch against main)
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        git(root, "init", "-q", "-b", "main")
        (root / "README.md").write_text("x\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "init")
        git(root, "checkout", "-q", "-b", "story/ebo-9")
        (root / "src" / "billing").mkdir(parents=True)
        (root / "src" / "billing" / "fee.py").write_text("def fee():\n    return 45\n", encoding="utf-8")
        (root / "tests").mkdir()
        (root / "tests" / "test_fee.py").write_text("def test_fee_cap():\n    # AC-1\n    assert True\n", encoding="utf-8")
        task(root, "EBO-9", ["AC-1: Given a 12 h stay, when the driver pays, then the fee is 45."],
             ["- [x] S1 — cap · criteria: AC-1 · files: src/billing/fee.py, tests/test_fee.py"])
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "feat: fee")
        (root / ".tf" / "config").mkdir(parents=True)
        (root / ".tf" / "config" / "config.yaml").write_text("specs:\n  modules:\n    billing: [src/billing/]\n",
                                                             encoding="utf-8")
        r = subprocess.run([sys.executable, str(ENGINE / "module_spec.py"), "compose", "EBO-9"], cwd=root,
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)}, timeout=60)
        md = (root / SPECS / "billing.md").read_text(encoding="utf-8") if (root / SPECS / "billing.md").exists() else ""
        check(r.returncode == 0 and "| EBO-9 AC-1 |" in md and "tests/test_fee.py::test_fee_cap" in md
              and "+1" in r.stdout, f"MS-10: compose from the CLI with the trace: {r.stdout}{r.stderr} {md}")

    # MS-8: spec_check — `[replaces <KEY> AC-n]` and the `## Removed` items in a fixed form (SPEC-012)
    good = spec_md(["AC-1: Given a, when b, then c is 1. [replaces EBO-1 AC-1]"], ["EBO-1 AC-2: no longer needed"])
    check(sc.check_text(good)["ok"], f"MS-8a: the forms pass: {sc.check_text(good)['errors']}")
    for label, text in (("a bad replaces", good.replace("[replaces EBO-1 AC-1]", "[replaces AC-1]")),
                        ("a removed item without a key", good.replace("EBO-1 AC-2: no longer needed", "the old export")),
                        ("a removed item without a reason", good.replace("EBO-1 AC-2: no longer needed", "EBO-1 AC-2"))):
        rules = [e["rule"] for e in sc.check_text(text)["errors"]]
        check("SPEC-012" in rules, f"MS-8b: {label} → SPEC-012: {rules}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} module specs: {'all passed' if not fails else f'{len(fails)} failed'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

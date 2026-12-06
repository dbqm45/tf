#!/usr/bin/env python3
"""The `di-start-prompt` skill's fact gatherer (.claude/skills/di-start-prompt/scripts/gather_state.py): reads local
clones and reports facts without guessing. Self-contained: builds throwaway git repositories, needs no network.
python3 tests/test_di_start_prompt.py"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "core" / "factory").is_dir())
SCRIPT = ROOT / ".claude" / "skills" / "di-start-prompt" / "scripts" / "gather_state.py"
spec = importlib.util.spec_from_file_location("gather_state", SCRIPT)
gs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gs)

CI = """name: ci
jobs:
  test:
    steps:
      - run: uv sync --locked
      - run: uv run pytest
      - run: echo "noise"
      - run: docker build --tag x .
      - name: multi
        run: |
          make a
          make b
      - run: uv run pytest
"""


def make_repo(base: Path, name: str, files: dict[str, str]) -> Path:
    repo = base / name
    for rel, text in files.items():
        f = repo / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
    repo.mkdir(exist_ok=True)
    run("init", "-q")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "t")
    run("add", ".")
    run("commit", "-q", "-m", "feat: first")
    return repo


class GatherState(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_gates_are_single_line_run_commands_deduplicated(self):
        repo = make_repo(self.base, "pdi", {".github/workflows/ci.yml": CI})
        cmds = [g["command"] for g in gs.ci_gates(repo)]
        self.assertEqual(cmds, ["uv sync --locked", "uv run pytest"])  # no echo/docker/multi-line, no duplicate

    def test_rules_pin_and_plans_and_start_row(self):
        repo = make_repo(self.base, "pdi", {
            "CLAUDE.md": "# x\n- Commits: Conventional Commits in English.\n- unrelated line\n",
            "tools/contract-pin.json": json.dumps({"version": "0.28.0"}),
            "docs/plan-z2a-discovery.md": "# plan\nStep Z2a.\n",
            "docs/plan-other.md": "# other\nmentions Z2ab only\n",
            "docs/polecenia-startowe-test.md": "| Krok | Stan |\n|---|---|\n| [Z2a](#z2a) | do zrobienia |\n",
        })
        state = gs.repo_state(repo, "Z2a")
        self.assertEqual(state["contract_pin"], {"file": "tools/contract-pin.json", "version": "0.28.0"})
        self.assertEqual(state["rules"], ["- Commits: Conventional Commits in English."])
        self.assertEqual(state["plans_mentioning_step"], ["docs/plan-z2a-discovery.md"])  # Z2ab is not Z2a
        self.assertIn("do zrobienia", state["start_row"])
        self.assertFalse(state["shallow"])
        self.assertEqual(state["head"]["subject"], "feat: first")

    def test_missing_sources_are_null_not_guessed(self):
        repo = make_repo(self.base, "bare", {"README.md": "x\n"})
        state = gs.repo_state(repo, "Z9")
        self.assertIsNone(state["contract_pin"])
        self.assertIsNone(state["start_row"])
        self.assertEqual(state["gates_from_ci"], [])
        self.assertEqual(state["plans_mentioning_step"], [])
        self.assertIsNone(state["latest_tag"])

    SUITE_YAML = ("suite:\n  release: '2026.11'\n  date: 2026-12-01\n  contract: 0.29.0\n"
                  "products:\n  - name: DI Decision\n    repo: dbqm45/pdi\n    version: 0.10.0\n    contract: 0.28.0\n")

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML not installed (the CI job has none)")
    def test_suite_manifest_from_sibling_di_contract(self):
        make_repo(self.base, "di-contract", {"suite.yaml": self.SUITE_YAML})
        pdi = make_repo(self.base, "pdi", {"README.md": "x\n"})
        suite = gs.suite_manifest([pdi])
        self.assertEqual((suite["release"], suite["contract"]), ("2026.11", "0.29.0"))
        self.assertEqual(suite["products"][0]["repo"], "dbqm45/pdi")

    def test_suite_manifest_without_pyyaml_reports_an_error_instead_of_guessing(self):
        make_repo(self.base, "di-contract", {"suite.yaml": self.SUITE_YAML})
        pdi = make_repo(self.base, "pdi", {"README.md": "x\n"})
        with mock.patch.dict(sys.modules, {"yaml": None}):  # `import yaml` raises ImportError
            suite = gs.suite_manifest([pdi])
        self.assertIn("error", suite)
        self.assertNotIn("release", suite)

    def test_cli_prints_json_and_rejects_missing_paths(self):
        repo = make_repo(self.base, "pdi", {"README.md": "x\n"})
        ok = subprocess.run([sys.executable, str(SCRIPT), "--repos", str(repo), "--step", "Z1"],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0)
        self.assertEqual(json.loads(ok.stdout)["repos"][0]["name"], "pdi")
        bad = subprocess.run([sys.executable, str(SCRIPT), "--repos", str(self.base / "nope")],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()

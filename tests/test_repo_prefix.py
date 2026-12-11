#!/usr/bin/env python3
"""The prefix `repo-` belongs to the project: `tf init` writes `.claude/skills/repo-*/` and `.claude/rules/repo/` there,
and a factory update must never ship (and then remove) a file with that name. No layer of the factory (core, packs,
modes, add-ons) has a skill, rule or facet with it. python3 tests/test_repo_prefix.py"""
import sys
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "core" / "factory").is_dir())
sys.path.append(str(ROOT / "core" / "factory" / "_vendor"))   # the engine's vendored PyYAML (CI has no system one)
import yaml  # noqa: E402
LAYERS = [ROOT / "core", *sorted((ROOT / "packs").glob("*")), *sorted((ROOT / "modes").glob("*")),
          *sorted((ROOT / "addons").glob("*"))]


def main() -> int:
    fails = []
    for layer in LAYERS:
        for d in sorted(layer.glob("skills/repo-*")):
            fails.append(f"RP-1: a factory skill with the project's prefix: {d.relative_to(ROOT)}")
        for d in sorted(layer.glob("rules/repo")):
            fails.append(f"RP-2: factory rules in the project's directory: {d.relative_to(ROOT)}")
        for f in sorted(layer.glob("**/*.yaml")):
            if f.name not in ("config.yaml", "pack.yaml"):
                continue
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            for facet in data.get("facets") or [] if isinstance(data, dict) else []:
                if isinstance(facet, dict) and str(facet.get("prefix", "")).startswith("repo"):
                    fails.append(f"RP-3: a facet with the project's prefix in {f.relative_to(ROOT)}: {facet}")
    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} repo- prefix reserved for the project ({len(LAYERS)} layers checked)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

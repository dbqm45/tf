#!/usr/bin/env python3
"""The YAML parse cache (.tf/factory/yaml_cache.py, tf stress: ~2/3 of a no-op update was the pure-Python parser): the
same value as yaml.safe_load, a changed text parsed again, values JSON cannot hold not cached, a fresh copy per call,
and a broken cache file only means parsing again. python3 .claude/tests/test_yaml_cache.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".tf" / "factory" / "yaml_cache.py").is_file())
ENGINE = ROOT / ".tf" / "factory"

PROBE = """
import json, sys
sys.path.insert(0, {engine!r})
import yaml_cache
texts = json.loads(sys.argv[1])
print(json.dumps([repr(yaml_cache.safe_load(t)) for t in texts]))
v = yaml_cache.safe_load(texts[0]); v["a"] = "changed"
print(json.dumps(repr(yaml_cache.safe_load(texts[0]))))
"""


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    texts = ["a: 1\nb: [x, y]\n", "a: 2\nb: [x, y]\n", "when: 2026-11-28\n", "name: tf\n"]
    with tempfile.TemporaryDirectory() as t:
        proj = Path(t)
        (proj / ".tf" / "factory").mkdir(parents=True)

        def run(env_extra=None):
            env = {**os.environ, "CLAUDE_PROJECT_DIR": str(proj), **(env_extra or {})}
            return subprocess.run([sys.executable, "-c", PROBE.format(engine=str(ENGINE)), json.dumps(texts)],
                                  capture_output=True, text=True, env=env, timeout=60)

        r1 = run()
        out1 = r1.stdout.splitlines()
        cache = proj / ".tf" / "cache" / "yaml.json"
        stored = json.loads(cache.read_text()) if cache.is_file() else {}
        check(r1.returncode == 0 and len(stored) == 3,
              f"YC-1: the first run parses and stores the JSON-safe values (a date is not stored): {r1.stderr} {len(stored)}")
        r2 = run()
        check(r2.stdout == r1.stdout, f"YC-2: a cached value equals the parsed one: {r1.stdout} / {r2.stdout}")
        check(json.loads(out1[0])[0] != json.loads(out1[0])[1], "YC-3: a changed text is parsed again (key = the text)")
        check("changed" not in out1[1], f"YC-4: a caller changing the value does not change the cache: {out1[1]}")
        check("datetime.date(2026, 11, 28)" in json.loads(out1[0])[2], f"YC-5: a date still comes back as a date: {out1[0]}")
        cache.write_text("{broken")
        r3 = run()
        check(r3.returncode == 0 and r3.stdout == r1.stdout, f"YC-6: a broken cache file means parsing again: {r3.stderr}")
        cache.unlink()
        r4 = run({"TF_YAML_CACHE": "0"})
        check(r4.stdout == r1.stdout and not cache.exists(), "YC-7: TF_YAML_CACHE=0 parses without a cache file")
        (proj / ".tf" / "factory").rmdir()
        r5 = run()
        check(r5.stdout == r1.stdout and not cache.exists(),
              "YC-8: no cache file in a project without the installed engine (it would be an untracked file)")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} {total - len(fails)}/{total} YAML cache tests")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

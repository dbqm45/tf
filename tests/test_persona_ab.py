#!/usr/bin/env python3
"""tools/bench/persona_ab.py without a model: the variants built in a bench project with pack-it (A unchanged; B the
persona with `executor` + `role-*` instead of its executors; C no persona at all), the subagents read from a
transcript, the report from metrics files, and a fake run end to end.
python3 tests/test_persona_ab.py"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "core" / "factory").is_dir())
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "bench"))
import bench  # noqa: E402
import persona_ab  # noqa: E402


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        projects = {}
        for v in ("A", "B", "C"):
            p = bench.prepare_project(t / v / "p")
            check(bench.install_factory(bench.ROOT, p, "pack-it", "default")["ok"], f"P-0: pack-it installs ({v})")
            info = persona_ab.apply_variant(p, v, "kuba")
            projects[v] = (p, info)
        gen = lambda v: projects[v][0] / persona_ab.GEN  # noqa: E731
        check((gen("A") / "kuba" / "kuba-backend.md").is_file() and not (gen("A") / "shared" / "executor.md").exists(),
              "P-1: A is the installed factory as it is")
        check(projects["B"][1]["roles"] == ["backend", "frontend"], f"P-2: kuba's roles ({projects['B'][1]['roles']})")
        for v in ("B", "C"):
            skill = projects[v][0] / ".claude" / "skills" / "role-backend" / "SKILL.md"
            text = skill.read_text(encoding="utf-8") if skill.is_file() else ""
            check("name: role-backend" in text and "## Verification" in text and "be-api-design" in text
                  and "team" not in text.split("\n---\n", 1)[-1].splitlines()[0],
                  f"P-3: role-backend skill with its skills and verification ({v})")
            ex = (gen(v) / "shared" / "executor.md").read_text(encoding="utf-8")
            check("name: executor" in ex and "role-<name>" in ex and "## Traits" in ex and "## Verification" not in ex,
                  f"P-4: one executor with the common part, without a role's verification ({v})")
            check(not [f for f in gen(v).rglob("*-backend.md") if f.parent.name != "consult"] and not (gen(v) / "ola").exists(),
                  f"P-5: no persona executors left ({v})")
            check((gen(v) / "shared" / "scout.md").is_file() and (gen(v) / "consult").is_dir(),
                  f"P-6: the shared agents and consultants stay ({v})")
        kb = (gen("B") / "kuba" / "kuba.md").read_text(encoding="utf-8")
        fm = kb.split("---\n")[1]
        check("Agent(executor," in fm and "kuba-backend" not in kb and "kuba-<rola>" not in kb,
              "P-7: B's persona delegates to executor, its executors gone from tools and text")
        check(kb.count("| `executor` |") == 1 and "`role-frontend`" in kb, "P-8: one executor row in the team table")
        check(not (gen("C") / "kuba").exists(), "P-9: C has no persona agent")

        tr = t / "s.jsonl"
        tr.write_text("\n".join(json.dumps(e) for e in [
            {"message": {"content": [{"type": "tool_use", "name": "Agent", "input": {"subagent_type": "executor"}}]}},
            {"message": {"content": [{"type": "tool_use", "name": "Task", "input": {"subagent_type": "scout"}},
                                     {"type": "tool_use", "name": "Skill", "input": {"skill": "role-backend"}}]}},
            {"message": {"content": "text"}}, "not json"]), encoding="utf-8")
        check(persona_ab.delegations(tr) == ["executor", "scout"], f"P-10: subagents ({persona_ab.delegations(tr)})")
        check(persona_ab.skills_used(tr) == ["role-backend"], f"P-11: skills ({persona_ab.skills_used(tr)})")

        txt = persona_ab.task_text("trio-team")
        check(txt.startswith("3 independent changes") and "Orders API" in txt and "Accessible checkout form" in txt
              and "Volume discount" in txt and "Work as a team" in txt and "Work as a team" not in persona_ab.task_text("trio"),
              "P-15: trio / trio-team: api + form + medium, the team request only in trio-team")
        check(persona_ab.check_file("api").parent.parent.name == "persona_tasks"
              and persona_ab.check_file("medium").parent == bench.CHECKS, "P-16: checks of both task directories")
        # the hidden checks reject the untouched fixture
        for name in ("api", "form"):
            r = subprocess.run([sys.executable, "-I", str(persona_ab.check_file(name)), str(bench.FIXTURE)],
                               capture_output=True, text=True)
            check(r.returncode != 0, f"P-17: the {name} check rejects the fixture as it is")
        main = t / "sess" / "abc.jsonl"
        (main.parent / "abc" / "subagents").mkdir(parents=True)
        main.write_text("", encoding="utf-8")
        (main.parent / "abc" / "subagents" / "agent-1.jsonl").write_text(json.dumps(
            {"message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "role-api"}}]}}),
            encoding="utf-8")
        subs = persona_ab.sub_transcripts(main)
        check(len(subs) == 1 and persona_ab.skills_used(subs[0]) == ["role-api"], f"P-18: subagent transcripts ({subs})")

        out = t / "out"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "bench" / "persona_ab.py"), "run", "--task", "simple",
                            "--variants", "A,C", "--runs", "1", "--jobs", "2", "--out", str(out), "--fake-claude",
                            str(ROOT / "tools" / "bench" / "fake_claude.py")], capture_output=True, text=True,
                           encoding="utf-8", timeout=600)
        check(r.returncode == 0 and (out / "simple" / "A-r1" / "metrics.json").is_file()
              and (out / "simple" / "C-r1" / "change.diff").is_file(), f"P-12: a fake run ({r.stderr[-300:]})")
        check(not (out / "work").exists() or not any((out / "work").iterdir()), "P-13: the work projects are removed")
        for v, acc, cost in (("A", True, 1.5), ("C", False, 0.5)):
            d = out / "simple" / f"{v}-r1"
            m = json.loads((d / "metrics.json").read_text(encoding="utf-8"))
            m.update(accepted=acc, cost_usd=cost, delegations=["executor"] if v == "C" else [])
            (d / "metrics.json").write_text(json.dumps(m), encoding="utf-8")
        lim = out / "simple" / "B-r1"
        lim.mkdir(parents=True)
        (lim / "metrics.json").write_text(json.dumps({"task": "simple", "variant": "B", "cost_usd": 0.5, "result_text":
                                                       "You've hit your 5-hour limit · resets 11:20pm (UTC)"}), encoding="utf-8")
        check(not persona_ab.valid(lim) and persona_ab.valid(out / "simple" / "A-r1"),
              "P-19: a run cut short by the usage limit is not valid")
        rep = persona_ab.report(out)
        check("| simple | B |" not in rep, "P-20: the report leaves the cut-short run out")
        check("| simple | A | 1 | 1/1 |" in rep and "| C | 1 | 0/1 | 0.50 |" in rep and "executor×1" in rep,
              f"P-14: the report\n{rep}")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} persona A/B: {total - len(fails)}/{total}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests of the judge check on human labels (plan point 3): python3 tests/test_judge_check.py — no network, a claude stub."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


jc = load("judge_check")
ev = load("run_skill_evals")

fails: list[str] = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


# The judge stub: a requirement is met when its text names a word the answer has ("zwrot", "limit").
FAKE = """#!/usr/bin/env python3
import json, re, sys
prompt = sys.argv[sys.argv.index("-p") + 1]
answer = prompt.split("<odpowiedz>")[1].split("</odpowiedz>")[0]
reqs = re.findall(r"^\\[\\d+\\][^:]*: (.*)$", prompt, re.M)
out = {"verdicts": [{"reason": f"judge on {r!r}", "met": any(w in answer and w in r for w in ("zwrot", "limit"))}
                    for r in reqs]}
print(json.dumps({"type": "result", "structured_output": out, "total_cost_usd": 0.01}))
"""


def rec(skill, sid, answer, passed, model="haiku"):
    return {"skill": skill, "id": sid, "expect": "trigger", "model": model, "judged": True, "judged_by": "sonnet",
            "passed": passed, "answer": answer, "baseline": False}


def main() -> int:
    # W-1: Wilson 95% intervals (the plan's examples: 9/10 → 60–98%, 18/20 → 70–97%)
    lo, hi = jc.wilson(9, 10)
    check(abs(lo - 0.596) < 0.005 and abs(hi - 0.982) < 0.005, f"W-1: wilson 9/10 = {lo, hi}")
    lo, hi = jc.wilson(18, 20)
    check(abs(lo - 0.699) < 0.005 and abs(hi - 0.972) < 0.005, f"W-1: wilson 18/20 = {lo, hi}")
    check(jc.wilson(0, 0) == (None, None), "W-1: wilson with n=0 has no interval")

    scenarios = {
        ("s", "refund"): {"skill": "s", "id": "refund", "prompt": "Jak zwrócić?",
                          "checks": {"all": [["zwrot\\w* pieniędzy"], ["\\bfaktur"]]},
                          "rubric": ["zwrot pieniędzy", "faktura korygująca"]},
        ("s", "limit"): {"skill": "s", "id": "limit", "prompt": "Jaki limit?",
                         "checks": {"all": [["limit dobowy"], ["45 zł"]]}},
    }
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        evals = root / "docs" / "evals"
        evals.mkdir(parents=True)
        rows = []
        for i in range(12):   # 12 distinct answers to "refund": 4 passed by the judge, 8 failed
            rows.append(rec("s", "refund", f"Odpowiedź {i}: zwrot jest możliwy, korekta dokumentu", passed=i < 4))
        rows.append(rec("s", "refund", "Odpowiedź 0: zwrot jest możliwy, korekta dokumentu", passed=True))  # a repeat
        rows.append(rec("s", "gone", "scenario no longer exists", passed=True))
        rows.append({**rec("s", "limit", "limit dobowy to 45 zł", passed=True)})   # every expression hits: not the judge's
        rows.append({**rec("s", "limit", "nie judged", passed=False), "judged": False})
        rows.append(rec("s", "limit", "Twój limit dobowy jest inny", passed=False))
        (evals / "a.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\nnot json\n",
                                       encoding="utf-8")
        records = jc.load_records(root, [evals / "a.jsonl"])
        check(len(records) == 17, f"S-0: records with an answer: {len(records)}")

        # S-1: the sample — only judged answers of existing scenarios, only requirements whose expression misses
        items = jc.sample(records, scenarios, n=6, seed=1)
        keys = [(it["skill"], it["id"]) for it in items]
        check(len(items) == 6, f"S-1: sample size {len(items)}")
        check(("s", "gone") not in keys, "S-1: a scenario that no longer exists is skipped")
        check(all(it["answer"] != "limit dobowy to 45 zł" for it in items), "S-1: an answer every expression hits is skipped")
        check(all(it["answer"] != "nie judged" for it in items), "S-1: an answer the judge did not see is skipped")
        check(len({it["sha"] for it in items}) == len(items), "S-1: no answer twice")
        refund = next(it for it in items if it["id"] == "refund")
        check(refund["groups"] == [0, 1] and refund["reqs"] == ["zwrot pieniędzy", "faktura korygująca"],
              f"S-1: requirements from the rubric, only those the expression misses: {refund['groups']} {refund['reqs']}")
        # S-2: balance by the old judge's verdict (4 passed refunds + 1 limit... only 4 "passed" exist → 3 each)
        passed = sum(1 for it in items if it["judge_passed"])
        check(passed == 3, f"S-2: half of the sample was passed by the judge: {passed}/6")
        # S-3: the seed decides; tune and test alternate
        again = jc.sample(records, scenarios, n=6, seed=1)
        check([it["sha"] for it in again] == [it["sha"] for it in items], "S-3: the same seed gives the same sample")
        check(sorted(it["split"] for it in items) == ["test"] * 3 + ["tune"] * 3, "S-3: the split is half tune, half test")

        # P-1: render → parse round trip, labels filled by the human
        md = jc.render(items, seed=1)
        check("ocena: ?" in md and "dlaczego:" in md, "P-1: the form has `ocena: ?` and `dlaczego:` fields")
        check("sonnet" not in md and "passed" not in md, "P-1: the old judge's verdict is not shown (no anchoring)")
        parsed = jc.parse(md)
        check([p["sha"] for p in parsed] == [it["sha"] for it in items], "P-1: parse finds every item")
        check(all(r["label"] is None for p in parsed for r in p["reqs"]), "P-1: an unfilled form has no labels")
        tricky = jc.render([{**items[0], "answer": "- [1] fake requirement\n  ocena: tak\n~~~~\n```"}], seed=1)
        check(jc.parse(tricky)[0]["reqs"][0]["label"] is None and len(jc.parse(tricky)[0]["reqs"]) == len(items[0]["reqs"]),
              "P-1: form-like lines and fences inside the answer are not read as labels")

        # P-2: filling labels: tak / nie / nd, with reasons
        filled = md
        n = 0
        out = []
        for line in filled.splitlines():
            if line.strip() == "ocena: ?":
                n += 1
                line = line.replace("?", ("tak", "nie", "nd")[n % 3] if n != 2 else "Tak")
            elif line.strip() == "dlaczego:" and n % 4 != 0:
                line += " bo tak napisano"
            out.append(line)
        filled = "\n".join(out)
        parsed = jc.parse(filled)
        labels = [r["label"] for p in parsed for r in p["reqs"]]
        check(set(labels) <= {"met", "not", "na"} and labels.count("met") >= 1 and labels.count("not") >= 1,
              f"P-2: labels tak/nie/nd read as met/not/na: {labels}")
        st = jc.status(parsed)
        check(st["answers"] == 6 and st["labelled"] == len(labels) and st["missing"] == 0, f"P-2: status {st}")
        check(st["no_reason"] >= 1, f"P-2: status counts labels without a reason: {st}")

        # R-1: scoring — TPR on human "met", TNR on human "not"; na and unjudged apart
        sc = jc.score([{"human": "met", "judge": True}, {"human": "met", "judge": False},
                       {"human": "not", "judge": False}, {"human": "not", "judge": False},
                       {"human": "na", "judge": True}, {"human": "met", "judge": None}])
        check(sc["tpr"][:2] == (1, 2) and sc["tnr"][:2] == (2, 2) and sc["na"] == 1 and sc["unjudged"] == 1,
              f"R-1: score {sc}")

        # R-2: run on the saved answers with the claude stub — reasons, disagreements, judge version, the split
        labels_md = root / "labels.md"
        out = []
        for line in jc.render(items, seed=1).splitlines():
            if line.strip() == "ocena: ?":
                line = line.replace("?", "tak")      # the human says every requirement is met
            elif line.strip() == "dlaczego:":
                line += " jest w odpowiedzi"
            out.append(line)
        labels_md.write_text("\n".join(out) + "\n", encoding="utf-8")
        fake = root / "claude"
        fake.write_text(FAKE, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        env = {**os.environ, "CLAUDE_BIN": str(fake), "TF_JUDGE_CHECK_ROOT": str(root)}
        rep = root / "rep.md"
        r = subprocess.run([sys.executable, str(HERE / "judge_check.py"), "run", str(labels_md), "--split", "all",
                            "--judge", "sonnet", "--out", str(rep)], capture_output=True, text=True, env=env,
                           stdin=subprocess.DEVNULL)
        check(r.returncode == 2 and "--yes" in r.stdout + r.stderr and not rep.exists(),
              f"R-2: without --yes and without a terminal the paid run is refused: {r.returncode} {r.stdout} {r.stderr}")
        r = subprocess.run([sys.executable, str(HERE / "judge_check.py"), "run", str(labels_md), "--split", "all",
                            "--judge", "sonnet", "--out", str(rep), "--yes"], capture_output=True, text=True, env=env)
        check(r.returncode == 0, f"R-2: run: {r.returncode} {r.stdout[-600:]} {r.stderr[-600:]}")
        data = json.loads(rep.with_suffix(".json").read_text(encoding="utf-8")) if rep.with_suffix(".json").exists() else {}
        check(data.get("judge_version") == ev.JUDGE_VERSION and data.get("judge") == "sonnet",
              f"R-2: the report records the judge and its prompt version: {data.get('judge')} {data.get('judge_version')}")
        dis = data.get("disagreements") or []
        # "faktura korygująca" (refund) and "45 zł" (limit) have no word the stub knows → judge says no, human says yes
        check(dis and all(x["human"] == "met" and x["judge"] is False for x in dis), f"R-2: disagreements {dis[:2]}")
        check(all(x.get("judge_reason", "").startswith("judge on") and x.get("why") == "jest w odpowiedzi" for x in dis),
              f"R-2: a disagreement shows both reasons: {dis[:1]}")
        text = rep.read_text(encoding="utf-8") if rep.exists() else ""
        check("TPR" in text and "TNR" in text and "95%" in text, "R-2: the report shows TPR, TNR and the interval")
        check("no human \"nie\" labels" in text or "TNR: —" in text, "R-2: TNR without any human 'nie' is shown as unknown")
        r = subprocess.run([sys.executable, str(HERE / "judge_check.py"), "run", str(labels_md), "--split", "test",
                            "--judge", "sonnet", "--out", str(rep), "--yes"], capture_output=True, text=True, env=env)
        data2 = json.loads(rep.with_suffix(".json").read_text(encoding="utf-8"))
        check(data2.get("split") == "test" and data2.get("answers") == 3, f"R-2: --split test uses only the test half: {data2.get('answers')}")

        # R-3: an answer changed in its source is skipped (the hash), not judged
        bad = labels_md.read_text(encoding="utf-8").replace(items[0]["sha"], "000000000000", 1)
        (root / "bad.md").write_text(bad, encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE / "judge_check.py"), "run", str(root / "bad.md"), "--split", "all",
                            "--judge", "sonnet", "--out", str(rep), "--yes"], capture_output=True, text=True, env=env)
        data3 = json.loads(rep.with_suffix(".json").read_text(encoding="utf-8"))
        check(data3.get("skipped") == 1 and data3.get("answers") == 5, f"R-3: changed answer skipped: {data3.get('skipped')}")

    # V-1: judge version — the prompt's hash, stored in each judged result; contribution refuses mixed versions
    check(isinstance(ev.JUDGE_VERSION, str) and len(ev.JUDGE_VERSION) == 8, f"V-1: JUDGE_VERSION {ev.JUDGE_VERSION!r}")
    base = {"skill": "s", "expect": "trigger", "model": "haiku", "triggered": True, "checks_ok": True}
    same = [{**base, "id": "a", "baseline": False, "judged": True, "judged_by": "sonnet", "judge_version": "v1"},
            {**base, "id": "a", "baseline": True, "judged": True, "judged_by": "sonnet", "judge_version": "v1"},
            {**base, "id": "b", "baseline": True, "judged": False}]
    check(ev.judge_mix(same) == [], f"V-1: one judge version is not a mix: {ev.judge_mix(same)}")
    mixed = same + [{**base, "id": "b", "baseline": False, "judged": True, "judged_by": "sonnet"}]
    check(ev.judge_mix(mixed) and "s" in ev.judge_mix(mixed)[0], f"V-1: v1 and an unknown version are a mix: {ev.judge_mix(mixed)}")
    jev_mix = [{**base, "id": "a", "judged": True, "judged_by": "jev", "judge_version": "v1"},
               {**base, "id": "b", "judged": True, "judged_by": "jev→haiku", "judge_version": "v1"}]
    check(ev.judge_mix(jev_mix) == [], "V-1: the jev cascade is one judge")

    # V-2: the `source` field of a regression scenario (only the source errors: the skill need not be installed here)
    with tempfile.TemporaryDirectory() as d:
        sc = lambda i, **kw: {"id": i, "expect": "trigger", "prompt": "a long enough question here", "checks": {"all": [["x"]]}, **kw}
        f = Path(d) / "s.json"
        f.write_text(json.dumps({"skill": "s", "scenarios": [sc("a", source="docs/evals/x.jsonl:12"), sc("b"),
                                                             sc("c", source=""), sc("d", source=7)]}), encoding="utf-8")
        errs = [e for e in ev.validate_file(f) if "source" in e]
        check(len(errs) == 2 and any("#c" in e for e in errs) and any("#d" in e for e in errs),
              f"V-2: source must be a non-empty string: {errs}")

    for f in fails:
        print(f"✗ {f}")
    print("✓ judge check: all passed" if not fails else f"✗ judge check: {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())

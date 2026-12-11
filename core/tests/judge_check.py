#!/usr/bin/env python3
"""
The evaluation judge measured against the human's labels (plan point 3): how many good answers it passes (TPR) and how
many bad ones it catches (TNR), each with a 95% Wilson interval. Uses saved answers — the skills are not run again.

  python3 tests/judge_check.py sample [--n 40] [--seed 0] [--evals docs/evals] [--out <labels.md>] [--force]
  python3 tests/judge_check.py status <labels.md>
  python3 tests/judge_check.py run <labels.md> [--split test|tune|all] [--judge auto|<model>] [--budget-usd 2]
                                   [--timeout 120] [--out judge-check-<date>.md] [--yes]

sample  answers from `docs/evals/*.jsonl` the judge rated (`judged: true`) whose scenario still exists; only the
        requirements whose expression misses (the judge decides only those); each answer once; half the judge passed and
        half it failed (the truth is not known yet — that is what the labels are for); tune and test alternate. Writes a
        Markdown form: per requirement `ocena: ?` (tak / nie / nd) and `dlaczego:`. The old judge's verdict is not shown.
        An existing file is never overwritten without --force (it holds the human's work).
status  how many labels there are, how many are missing, labels without a reason. Free.
run     the judge (the same function as run_skill_evals.py, `judge_detail`) on the labelled requirements; paid (one judge
        call per answer): asks first, or --yes. Default: the test half — tune the judge's prompt on `tune`, report on
        `test`. The report (.md and .json) records the judge and its prompt version (`JUDGE_VERSION`) and lists every
        disagreement with both reasons. An answer whose source changed (hash) is skipped.
Target from the plan: TPR and TNR both about 90%.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import math
import os
import random
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows: the cp1250 code page lacks “✓”, “⚠” — always UTF-8
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("run_skill_evals", HERE / "run_skill_evals.py")
rse = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rse)

COST_GUESS_JUDGE = 0.03       # USD per judge call (one per answer) — an estimate for the confirmation, not a bill
TARGET = 0.9                  # the plan: TPR and TNR both about 90%
LABELS = {"tak": "met", "t": "met", "yes": "met", "y": "met", "nie": "not", "n": "not", "no": "not",
          "nd": "na", "n/d": "na", "na": "na", "n/a": "na"}
SHOWN = {"met": "tak", "not": "nie", "na": "nd"}
COMMENT = re.compile(r"^<!-- judge-label (\{.*\}) -->$")
REQ = re.compile(r"^- \[(\d+)\] (.*)$")
MARK = re.compile(r"^\s+ocena:\s*(.*?)\s*$")
WHY = re.compile(r"^\s+dlaczego:\s*(.*?)\s*$")


def root_dir(arg: str | None = None) -> Path:
    """Where `src` paths of the labels resolve: --root, TF_JUDGE_CHECK_ROOT, else the repository holding tests/."""
    return Path(arg or os.environ.get("TF_JUDGE_CHECK_ROOT") or HERE.parents[1]).resolve()


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float | None, float | None]:
    """The 95% Wilson score interval of k successes in n (honest at small n, unlike k/n ± …)."""
    if n <= 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def load_records(root: Path, files: list[Path]) -> list[dict]:
    """Saved evaluation results that have an answer: {"src", "line", "rec"}."""
    out = []
    for f in files:
        try:
            src = str(f.resolve().relative_to(root))
        except ValueError:
            src = str(f.resolve())
        for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and isinstance(r.get("answer"), str) and r["answer"].strip():
                out.append({"src": src, "line": i, "rec": r})
    return out


def scenario_index() -> dict[tuple[str, str], dict]:
    out = {}
    for p, kind in rse.scenario_files():
        if kind == "task":
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        for s in data.get("scenarios") or []:
            out[(data["skill"], s.get("id"))] = {**s, "skill": data["skill"]}
    return out


def candidate(item: dict, scenarios: dict) -> dict | None:
    r = item["rec"]
    if not r.get("judged") or r.get("expect", "trigger") != "trigger":
        return None
    sc = scenarios.get((r.get("skill"), r.get("id")))
    groups = ((sc or {}).get("checks") or {}).get("all") or []
    if not groups:
        return None
    answer = r["answer"]
    missed = [i for i, g in enumerate(groups) if not any(re.search(rx, answer, re.I | re.S) for rx in g)]
    if not missed:
        return None
    rubric = sc.get("rubric")
    texts = [rubric[i] if rubric and len(rubric) == len(groups) else rse.requirement(groups[i]) for i in missed]
    return {"skill": sc["skill"], "id": sc["id"], "src": item["src"], "line": item["line"], "sha": sha(answer),
            "model": r.get("model", "?"), "prompt": sc.get("prompt", ""), "answer": answer, "groups": missed,
            "reqs": texts, "judge_passed": bool(r.get("passed"))}


def sample(records: list[dict], scenarios: dict, n: int = 40, seed: int = 0) -> list[dict]:
    """Half the answers the judge passed, half it failed (filled from the other side when one runs short)."""
    seen, passed, failed = set(), [], []
    for item in sorted(records, key=lambda x: (x["src"], x["line"])):
        c = candidate(item, scenarios)
        if c is None or c["sha"] in seen:
            continue
        seen.add(c["sha"])
        (passed if c["judge_passed"] else failed).append(c)
    rng = random.Random(seed)
    rng.shuffle(passed)
    rng.shuffle(failed)
    take_p = min(n // 2, len(passed))
    take_f = min(n - take_p, len(failed))
    take_p = min(n - take_f, len(passed))
    chosen = passed[:take_p] + failed[:take_f]
    rng.shuffle(chosen)
    for i, c in enumerate(chosen):
        c["split"] = "tune" if i % 2 == 0 else "test"
        c["n"] = i + 1
    return chosen


def _fence(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"~+", text)), default=0)
    return "~" * max(4, longest + 1)


def render(items: list[dict], seed: int) -> str:
    out = ["# Oceny człowieka dla sędziego ewaluacji", "",
           "Przy każdym wymaganiu wpisz w `ocena:` jedno z: **tak** — odpowiedź zawiera to wymaganie (dosłownie, innymi",
           "słowami albo synonimem); **nie** — nie zawiera; **nd** — nie da się ocenić (wymaganie niejasne, odpowiedź",
           "ucięta). W `dlaczego:` jedno zdanie. To ta sama miara, którą dostaje sędzia. Oceniasz samą treść odpowiedzi,",
           "nie to, czy pytanie było dobre. Pozycje `tune` służą do strojenia sędziego, `test` do pomiaru.",
           "Wymaganie bez rubryki w scenariuszu jest złożone z fragmentów wyrażeń („zastan ALBO found / expected”) —",
           "sędzia widzi je tak samo. Gdy rozumiesz zamiar, oceń zamiar; gdy nie — **nd**, a w `dlaczego:` napisz, jak",
           "wymaganie powinno brzmieć (to kandydat na `rubric` w scenariuszu).",
           "Stan: `python3 core/tests/judge_check.py status <ten plik>`.", "",
           f"<!-- judge-labels v1 · seed {seed} · {len(items)} answers · {datetime.date.today().isoformat()} -->", ""]
    for it in items:
        meta = {k: it[k] for k in ("skill", "id", "src", "line", "sha", "split", "model", "groups")}
        fence = _fence(it["answer"])
        out += [f"## L{it['n']:02d} · {it['skill']} · {it['id']} · {it['split']}",
                "<!-- judge-label " + json.dumps(meta, ensure_ascii=False) + " -->", "",
                "**Pytanie:**", ""]
        out += ["> " + ln for ln in str(it["prompt"]).splitlines()] or ["> (brak)"]
        out += ["", "**Odpowiedź:**", "", fence + "text", it["answer"].rstrip("\n"), fence, "",
                "**Wymagania do oceny:**", ""]
        for i, text in enumerate(it["reqs"], 1):
            out += [f"- [{i}] {' '.join(str(text).split())}", "  ocena: ?", "  dlaczego:"]
        out.append("")
    return "\n".join(out)


def parse(md: str) -> list[dict]:
    """The labels form → items with requirements {"text", "label": met|not|na|None, "why"}. Text inside the answer's
    fence is never read as a label."""
    items: list[dict] = []
    fence = None
    for ln in md.splitlines():
        if fence:
            if ln.strip() == fence:
                fence = None
            continue
        m = re.match(r"^(~{4,})", ln)
        if m:
            fence = m.group(1)
            continue
        m = COMMENT.match(ln.strip())
        if m:
            items.append({**json.loads(m.group(1)), "reqs": []})
            continue
        if not items:
            continue
        reqs = items[-1]["reqs"]
        m = REQ.match(ln)
        if m:
            reqs.append({"text": m.group(2).strip(), "label": None, "why": ""})
            continue
        m = MARK.match(ln)
        if m and reqs:
            v = m.group(1).strip().lower()
            if v in ("", "?"):
                reqs[-1]["label"] = None
            elif v in LABELS:
                reqs[-1]["label"] = LABELS[v]
            else:
                raise ValueError(f"{items[-1].get('skill')}/{items[-1].get('id')}: unknown label {m.group(1)!r} "
                                 "(tak / nie / nd)")
            continue
        m = WHY.match(ln)
        if m and reqs:
            reqs[-1]["why"] = m.group(1).strip()
    for it in items:
        if len(it["reqs"]) != len(it.get("groups") or []):
            raise ValueError(f"{it.get('skill')}/{it.get('id')}: {len(it['reqs'])} requirements in the form, "
                             f"{len(it.get('groups') or [])} in its comment — do not add or remove requirement lines")
    return items


def status(items: list[dict]) -> dict:
    reqs = [r for it in items for r in it["reqs"]]
    done = [r for r in reqs if r["label"]]
    return {"answers": len(items), "reqs": len(reqs), "labelled": len(done), "missing": len(reqs) - len(done),
            "no_reason": sum(1 for r in done if not r["why"]),
            "met": sum(r["label"] == "met" for r in done), "not": sum(r["label"] == "not" for r in done),
            "na": sum(r["label"] == "na" for r in done),
            "answers_done": sum(1 for it in items if it["reqs"] and all(r["label"] for r in it["reqs"]))}


def score(rows: list[dict]) -> dict:
    """TPR: of what the human says is met, the share the judge passes; TNR: of what the human says is not met, the
    share the judge catches. "na" and requirements the judge did not rate are counted apart."""
    def part(human: str, want: bool) -> tuple:
        rs = [r for r in rows if r["human"] == human and r["judge"] is not None]
        k = sum(1 for r in rs if r["judge"] is want)
        lo, hi = wilson(k, len(rs))
        return k, len(rs), lo, hi
    return {"tpr": part("met", True), "tnr": part("not", False), "na": sum(1 for r in rows if r["human"] == "na"),
            "unjudged": sum(1 for r in rows if r["human"] in ("met", "not") and r["judge"] is None)}


def _rate(name: str, part: tuple, empty: str) -> str:
    k, n, lo, hi = part
    if not n:
        return f"- {name}: — ({empty})"
    flag = "" if k / n >= TARGET else f" — below the {TARGET:.0%} target"
    sure = "" if lo is None or lo >= TARGET or k / n < TARGET else f" (not shown yet: the interval reaches below {TARGET:.0%})"
    return f"- {name}: {k}/{n} = {k / n:.0%} (95%: {lo:.0%}–{hi:.0%}){flag}{sure}"


def load_answer(root: Path, it: dict) -> str | None:
    try:
        lines = (root / it["src"]).read_text(encoding="utf-8", errors="replace").splitlines()
        r = json.loads(lines[int(it["line"]) - 1])
    except (OSError, IndexError, ValueError, TypeError, KeyError):
        return None
    answer = r.get("answer") if isinstance(r, dict) else None
    return answer if isinstance(answer, str) and sha(answer) == it.get("sha") else None


def cmd_sample(args) -> int:
    root = root_dir(args.root)
    evals = Path(args.evals) if args.evals else root / "docs" / "evals"
    out = Path(args.out) if args.out else HERE / "skill_evals" / "labels" / f"{datetime.date.today().isoformat()}-sedzia.md"
    if out.exists() and not args.force:
        print(f"✗ {out} exists — it holds the human's labels; pass --force to overwrite it")
        return 2
    records = load_records(root, sorted(evals.glob("*.jsonl")))
    items = sample(records, scenario_index(), n=args.n, seed=args.seed)
    if not items:
        print(f"✗ no answers the judge rated in {evals}")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(items, args.seed) + "\n", encoding="utf-8")
    st = status(parse(out.read_text(encoding="utf-8")))
    print(f"✓ {out}: {st['answers']} answers, {st['reqs']} requirements to label "
          f"({sum(it['judge_passed'] for it in items)} the judge passed, {sum(not it['judge_passed'] for it in items)} failed)")
    return 0


def cmd_status(args) -> int:
    items = parse(Path(args.labels).read_text(encoding="utf-8"))
    st = status(items)
    print(f"{st['labelled']}/{st['reqs']} requirements labelled ({st['answers_done']}/{st['answers']} answers complete): "
          f"tak {st['met']} · nie {st['not']} · nd {st['na']}" + (f" · {st['no_reason']} without a reason" if st["no_reason"] else ""))
    return 0


def cmd_run(args) -> int:
    root = root_dir(args.root)
    items = [it for it in parse(Path(args.labels).read_text(encoding="utf-8"))
             if args.split == "all" or it.get("split") == args.split]
    items = [it for it in items if any(r["label"] in ("met", "not") for r in it["reqs"])]
    if not items:
        print(f"✗ no labelled requirements (tak / nie) in the {args.split} part of {args.labels}")
        return 1
    est = len(items) * COST_GUESS_JUDGE
    print(f"The judge on {len(items)} saved answers ({args.split}): about ${est:.2f} (one judge call per answer), "
          f"limit ${args.budget_usd:.2f}.")
    if not args.yes:
        if not sys.stdin.isatty():
            print("✗ a paid run: confirm with --yes (no terminal to ask)")
            return 2
        if input("Continue? [t/N] ").strip().lower() not in ("t", "tak", "y", "yes"):
            print("Cancelled.")
            return 2
    rows, skipped, judged, cost, judges = [], 0, 0, 0.0, set()
    for it in items:
        if cost >= args.budget_usd:
            print(f"⚠ the budget ${args.budget_usd:.2f} is spent — the rest is not judged")
            break
        answer = load_answer(root, it)
        if answer is None:
            skipped += 1
            continue
        reqs = [r for r in it["reqs"] if r["label"] in ("met", "not")]
        model = rse.judge_model(args.judge, it.get("model", "?"))
        judges.add(model)
        met, reasons, c = rse.judge_detail(answer, [[r["text"]] for r in reqs], [r["text"] for r in reqs], model,
                                           args.timeout)
        cost += c
        judged += 1
        for i, r in enumerate(reqs):
            rows.append({"skill": it["skill"], "id": it["id"], "split": it.get("split"), "req": r["text"],
                         "human": r["label"], "why": r["why"], "judge": None if met is None else met[i],
                         "judge_reason": (reasons or [""] * len(reqs))[i] if met is not None else ""})
    sc = score(rows)
    dis = [r for r in rows if r["judge"] is not None and (r["human"] == "met") != r["judge"]]
    judge = next(iter(judges)) if len(judges) == 1 else ("mixed: " + ", ".join(sorted(judges)) if judges else args.judge)
    out = Path(args.out) if args.out else Path(f"judge-check-{datetime.date.today().isoformat()}.md")
    data = {"date": datetime.date.today().isoformat(), "labels": str(args.labels), "split": args.split, "judge": judge,
            "judge_version": rse.JUDGE_VERSION, "answers": judged,
            "skipped": skipped, "cost_usd": round(cost, 4), "score": sc, "rows": rows, "disagreements": dis}
    out.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = [f"# The judge against the human's labels — {data['date']}", "",
             f"Judge `{judge}`, prompt version `{rse.JUDGE_VERSION}` · labels `{args.labels}` · part `{args.split}` · "
             f"{data['answers']} answers" + (f", {skipped} skipped (the source changed)" if skipped else "")
             + f" · ${cost:.2f}", "",
             _rate("TPR (passes what the human says is met)", sc["tpr"], 'no human "tak" labels'),
             _rate("TNR (catches what the human says is not met)", sc["tnr"], 'no human "nie" labels'),
             f"- not rateable (nd): {sc['na']} · not rated by the judge: {sc['unjudged']}", ""]
    if args.split == "tune":
        lines += ["The tuning part: a result here is not a measurement — report on `--split test`.", ""]
    lines += ["## Disagreements", ""] + ([f"- {r['skill']}/{r['id']} · {r['req']} — human: {SHOWN[r['human']]} "
                                          f"({r['why'] or 'no reason'}); judge: {'tak' if r['judge'] else 'nie'} "
                                          f"({r['judge_reason'] or 'no reason'})" for r in dis] or ["None."])
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[2:6]))
    print(f"✓ {out} (+ .json): {len(dis)} disagreement(s)")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--n", type=int, default=40)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--evals", default="")
    s.add_argument("--out", default="")
    s.add_argument("--force", action="store_true")
    s.add_argument("--root", default=None)
    s = sub.add_parser("status")
    s.add_argument("labels")
    s = sub.add_parser("run")
    s.add_argument("labels")
    s.add_argument("--split", choices=("test", "tune", "all"), default="test")
    s.add_argument("--judge", default="auto")
    s.add_argument("--budget-usd", type=float, default=2.0)
    s.add_argument("--timeout", type=int, default=120)
    s.add_argument("--out", default="")
    s.add_argument("--yes", action="store_true")
    s.add_argument("--root", default=None)
    args = ap.parse_args(argv[1:])
    try:
        return {"sample": cmd_sample, "status": cmd_status, "run": cmd_run}[args.cmd](args)
    except ValueError as e:
        print(f"✗ {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

#!/usr/bin/env python3
"""
A/B/C of the persona structure (plan docs/plans/2026-12-09-wiszenie-wiedza-repo-persony.md, part 3) on the bench
fixture's tasks, before anything in the factory changes. Measurement only: the variants are built in the throwaway
project, never in the factory.

  python3 tools/bench/persona_ab.py run [--persona kuba] [--task simple,medium,sensitive,combo] [--variants A,B,C]
                                        [--runs 2] [--out DIR] [--budget USD] [--timeout MIN] [--model sonnet]
                                        [--jobs 3] [--clean-config] [--resume] [--fake-claude PATH] [--yes]
  python3 tools/bench/persona_ab.py report DIR [--md FILE]

Variants (the same fixture, the factory installed with pack-it, the same task text, the same model):
  A  today: `claude --agent <persona>`; the persona delegates to its executors `<persona>-<role>`.
  B  persona as a preset: the same persona agent, but its executors are replaced by one shared `executor`
     (the common part of the executors) and a skill `role-<role>` per role (title, identity, skills, verification).
  C  generalist: no --agent; the default session with the project's CLAUDE.md, the shared agents, `executor` and the
     `role-*` skills. No persona text at all.
In B and C the other personas' directories are removed (the target structure has no `<persona>-<role>` agents);
the shared agents and the consultants stay in every variant.

One run: the fixture in a fresh git repository (tools/bench.py prepare_project), the factory installed
(`install.py --packs pack-it`), the variant applied, then
  claude -p "<task text>\\n\\nWork autonomously …" --output-format json --permission-mode acceptEdits
         --max-budget-usd <USD> --strict-mcp-config [--agent <persona>] [--model M]
Tasks: the bench's (tools/bench/tasks) and this measurement's (tools/bench/persona_tasks: `api`, `form`, with hidden
checks in persona_tasks/checks). `trio` = api + form + medium as one ticket; `trio-team` the same, with the human
asking to delegate each part to a subagent of the matching role. `--clean-config` runs every session with its own
empty CLAUDE_CONFIG_DIR (no user plugins, skills or settings).
`combo` is the three bench tasks as one ticket with independent parts (UI, pricing, permissions): the only one big
enough for a persona to delegate; it is accepted when all three hidden checks pass.
Measured: the hidden acceptance check (tools/bench/checks/<task>.py), the fixture's tests, cost, turns, time, the
size of the change and the subagents started (from the session transcript). The runs of one task go in a rotating
variant order. Costs tokens: only with the owner's consent (`--yes` skips the question; `--fake-claude` costs nothing).
Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bench  # noqa: E402  (tools/bench.py: the fixture, the installer, the agent process, the hidden checks)

GEN = Path(".claude") / "agents" / "_generated"
EXECUTOR_TOOLS = "Read, Grep, Glob, Edit, Write, Bash, Skill"
ROLE_SECTIONS = ("## Skills and how to combine them", "## Verification")   # role-specific; the rest is common
LIMIT = re.compile(r"hit your .{0,20}limit", re.I)   # the account's usage limit: the run did not happen
STOP = threading.Event()                              # set on a hit limit: no further runs start
PTASKS = Path(__file__).resolve().parent / "persona_tasks"   # tasks of this measurement (+ checks/), beside the bench's
# one ticket with independent parts: `combo` (the bench's three), `trio` (API + accessible form + discount: work for
# both roles), `trio-team` (the same ticket, and the human asks for the team: forced delegation)
COMBOS = {"combo": ("simple", "medium", "sensitive"), "trio": ("api", "form", "medium"),
          "trio-team": ("api", "form", "medium")}
TEAM = ("\n\nWork as a team: split the ticket into its independent parts, delegate each part to a subagent of the "
        "matching role (in parallel where the parts do not share files), then verify the whole yourself and commit.")
SUFFIX = ("\n\nWork autonomously: nobody will answer questions. When the work is done and verified, commit it on the "
          "current branch and finish with a short report.")


# ----------------------------------------------------------------------------------------------------------- variants

def split_md(text: str) -> tuple[dict, str, str]:
    """(frontmatter dict, raw frontmatter, body)."""
    _, fm, body = text.split("---\n", 2)
    meta = {}
    for line in fm.splitlines():
        k, _, v = line.partition(":")
        if v:
            meta[k.strip()] = v.strip().strip('"')
    return meta, fm, body


def sections(body: str) -> list[tuple[str, str]]:
    """[(heading line or "" for the preamble, text)] split on `## ` and `# ` headings."""
    out, head, buf = [], "", []
    for line in body.splitlines(keepends=True):
        if line.startswith("## ") or line.startswith("# "):
            out.append((head, "".join(buf)))
            head, buf = line.rstrip("\n"), []
            continue
        buf.append(line)
    out.append((head, "".join(buf)))
    return out


def role_skill(role: str, executor_md: str) -> str:
    meta, _, body = split_md(executor_md)
    parts = sections(body)
    title = next((h for h, _ in parts if h.startswith("# Role:")), f"# Role: {role}")
    title = re.sub(r" — team .*$", "", title)
    identity = next((t for h, t in parts if h.startswith("# Role:")), "").strip()
    keep = [f"{h}\n{t}".rstrip() + "\n" for h, t in parts if h in ROLE_SECTIONS]
    triggers = meta.get("description", "").split("Delegate:", 1)[-1].strip()
    return (f"---\nname: role-{role}\ndescription: \"Use when working as {title[8:].strip()}: {triggers}\"\n---\n"
            f"{title}\n\n{identity}\n\n" + "\n".join(keep))


def executor(executor_md: str) -> str:
    _, _, body = split_md(executor_md)
    parts = sections(body)
    common = [f"{h}\n{t}".rstrip() + "\n" for h, t in parts
              if h and not h.startswith("# Role:") and h not in ROLE_SECTIONS]
    return ("---\nname: executor\ndescription: \"Carries out a task in the role named on the brief's first line "
            "(`Role: backend`, `Role: frontend`, …). Delegate implementation work of one role.\"\n"
            f"tools: {EXECUTOR_TOOLS}\nmodel: sonnet\neffort: medium\nmaxTurns: 40\n---\n"
            "# Executor\n\nYour brief names your role in a line `Role: <name>` (after the `Class:` line, if there is one). Load the skill `role-<name>` with the Skill tool "
            "before anything else and work in that role; its Verification section is your check.\n\n"
            + "\n".join(common))


def preset(persona_md: str, persona: str, roles: list[str]) -> str:
    """The persona agent with its executors replaced by `executor` + `role-*`."""
    _, fm, body = split_md(persona_md)
    names = {f"{persona}-{r}" for r in roles}
    fm = re.sub(r"Agent\(([^)]*)\)", lambda m: "Agent(" + ", ".join(
        ["executor"] + [x.strip() for x in m.group(1).split(",") if x.strip() not in names]) + ")", fm)
    lines, row_done = [], False
    for line in body.splitlines():
        m = re.match(r"\| `([^`]+)` \|", line)
        if m and m.group(1) in names:
            if not row_done:
                lines.append("| `executor` | any of your roles (" + ", ".join(f"`role-{r}`" for r in roles) +
                             ") | std (sonnet) | implementation work of one role; the brief carries a line "
                             "`Role: <name>` (after `Class:`) and the executor loads the skill `role-<name>` |")
                row_done = True
            continue
        lines.append(line.replace(f"{persona}-<rola>", "`executor` (`Role: <name>`)")
                     .replace(f"{persona}-<role>", "`executor` (`Role: <name>`)"))
    return f"---\n{fm}---\n" + "\n".join(lines) + "\n"


def apply_variant(project: Path, variant: str, persona: str) -> dict:
    gen = project / GEN
    pdir = gen / persona
    if not (pdir / f"{persona}.md").is_file():
        raise SystemExit(f"no persona agent {pdir / (persona + '.md')}")
    execs = {f.stem[len(persona) + 1:]: f.read_text(encoding="utf-8") for f in sorted(pdir.glob(f"{persona}-*.md"))}
    info = {"variant": variant, "roles": sorted(execs)}
    if variant == "A":
        return info
    persona_md = (pdir / f"{persona}.md").read_text(encoding="utf-8")
    for role, md in execs.items():
        d = project / ".claude" / "skills" / f"role-{role}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(role_skill(role, md), encoding="utf-8")
    first = next(iter(execs.values()))
    (gen / "shared" / "executor.md").write_text(executor(first), encoding="utf-8")
    for d in gen.iterdir():   # the target structure: no persona executors anywhere
        if d.is_dir() and d.name not in ("shared", "consult"):
            shutil.rmtree(d)
    if variant == "B":
        pdir.mkdir()
        (pdir / f"{persona}.md").write_text(preset(persona_md, persona, sorted(execs)), encoding="utf-8")
    info["agents"] = sorted(p.stem for p in gen.rglob("*.md"))
    return info


# --------------------------------------------------------------------------------------------------------------- runs

def transcript(session_id: str | None, config_dir: Path | None = None) -> Path | None:
    if not session_id:
        return None
    base = Path(config_dir or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    hits = list(base.glob(f"*/{session_id}.jsonl"))
    return hits[0] if hits else None


def sub_transcripts(main: Path | None) -> list[Path]:
    """The subagents' transcripts of a session (<session>/subagents/*.jsonl next to <session>.jsonl)."""
    if not main:
        return []
    return sorted((main.parent / main.stem).glob("subagents/*.jsonl"))


def tool_uses(path: Path | None, name: tuple[str, ...]) -> list[dict]:
    out = []
    if not path or not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        msg = ev.get("message") if isinstance(ev, dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        for c in content if isinstance(content, list) else []:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") in name:
                out.append(c.get("input") if isinstance(c.get("input"), dict) else {})
    return out


def delegations(path: Path | None) -> list[str]:
    """The subagent types the main session started (Agent/Task tool calls)."""
    return [str(i.get("subagent_type") or "general-purpose") for i in tool_uses(path, ("Agent", "Task"))]


def skills_used(path: Path | None) -> list[str]:
    return [str(i.get("skill") or i.get("command") or "?") for i in tool_uses(path, ("Skill",))]


def task_file(t: str) -> Path:
    return PTASKS / f"{t}.txt" if (PTASKS / f"{t}.txt").is_file() else bench.TASKS / f"{t}.txt"


def check_file(t: str) -> Path:
    return PTASKS / "checks" / f"{t}.py" if (PTASKS / "checks" / f"{t}.py").is_file() else bench.CHECKS / f"{t}.py"


def task_text(task: str) -> str:
    if task not in COMBOS:
        return task_file(task).read_text(encoding="utf-8").strip()
    parts = [task_file(t).read_text(encoding="utf-8").strip() for t in COMBOS[task]]
    return (f"{len(parts)} independent changes for the next release. Deliver all of them.\n\n"
            + "\n\n".join(f"## Part {i}: {p}" for i, p in enumerate(parts, 1))
            + (TEAM if task.endswith("-team") else ""))


def part_checks(project: Path, parts: tuple[str, ...]) -> dict:
    out = {}
    for t in parts:
        r = subprocess.run([sys.executable, "-I", str(check_file(t)), str(project)], capture_output=True,
                           text=True, timeout=120, env=bench.clean_env())
        out[t] = r.returncode == 0
    return out


def one_run(task: str, variant: str, n: int, o, out: Path) -> dict:
    work = out / "work" / f"{task}-{variant}-r{n}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    project = bench.prepare_project(work / "p")
    inst = bench.install_factory(bench.ROOT, project, "pack-it", "default")
    info = apply_variant(project, variant, o.persona)
    text = task_text(task) + SUFFIX
    argv = [*bench.claude_base(o.fake_claude, None), "-p", text, "--output-format", "json",
            "--permission-mode", "acceptEdits", "--max-budget-usd", f"{o.budget:g}", "--strict-mcp-config"]
    if variant in ("A", "B"):
        argv += ["--agent", o.persona]
    if o.model:
        argv += ["--model", o.model]
    cfg = None
    if o.clean_config:   # no user plugins, skills or settings: only the project's factory (the login still works)
        cfg = work / "cfg"
        cfg.mkdir()
    env = bench.clean_env({"TF_BENCH_TASK": task, "TF_BENCH_SIDE": variant, **({"CLAUDE_CONFIG_DIR": str(cfg)} if cfg else {})})
    agent = bench.run_agent(argv, project, env, o.timeout * 60)
    dest = out / task / f"{variant}-r{n}"
    m = bench.collect(project, agent, dest, task)
    res = bench.parse_result(agent.get("stdout") or "")
    if task in COMBOS:
        m["parts"] = part_checks(project, COMBOS[task])
        m["accepted"] = all(m["parts"].values())
    elif m.get("accepted") is None and check_file(task).is_file():
        m["accepted"] = part_checks(project, (task,))[task]
    stats = res.get("subagent_stats") if isinstance(res.get("subagent_stats"), dict) else {}
    tr = transcript(res.get("session_id"), cfg)
    subs = sub_transcripts(tr)
    for f in subs:
        (dest / "subagents").mkdir(exist_ok=True)
        shutil.copyfile(f, dest / "subagents" / f.name)
    if tr:
        shutil.copyfile(tr, dest / "transcript.jsonl")
    base = bench.git(project, "rev-list", "--max-parents=0", "HEAD").stdout.split()
    diff = bench.git(project, "diff", "--numstat", base[0] if base else "HEAD", "--", "app", "tests").stdout
    work_diff = bench.git(project, "diff", "--numstat", "HEAD", "--", "app", "tests").stdout
    lines = sum(int(a) + int(b) for row in (diff + work_diff).splitlines() for a, b, *_ in [row.split("\t")]
                if a.isdigit() and b.isdigit())
    full = bench.git(project, "diff", base[0] if base else "HEAD", "--", "app", "tests").stdout
    (dest / "change.diff").write_text(full + bench.git(project, "diff", "HEAD", "--", "app", "tests").stdout,
                                      encoding="utf-8")
    m.update({"task": task, "variant": variant, "run": n, "install_ok": inst["ok"], "lines_changed": lines,
              "delegations": delegations(tr) or [k for k, n in (stats.get("by_type") or {}).items()
                                                            for _ in range(int(n) if isinstance(n, int) else 1)], "skills": skills_used(tr), "sub_skills": [x for f in subs for x in skills_used(f)],
              "sub_turns": sum(len(tool_uses(f, ("Read", "Edit", "Write", "Bash", "Grep", "Glob"))) for f in subs), "roles": info["roles"],
              "result_text": (res.get("result") or "")[-1500:]})
    (dest / "metrics.json").write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    m["limit_hit"] = bool(LIMIT.search(res.get("result") or ""))
    (dest / "metrics.json").write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if m["limit_hit"]:
        STOP.set()
    print(f"{task} {variant} r{n}: limit={m['limit_hit']} accepted={m.get('accepted')} green={m.get('tests_green')} "
          f"cost={m.get('cost_usd')} turns={m.get('turns')} time={m.get('time_s')} delegations={m['delegations']}",
          flush=True)
    return m


def valid(dest: Path) -> bool:
    """A finished run that the usage limit did not cut short."""
    try:
        m = json.loads((dest / "metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(m.get("cost_usd")) and not m.get("limit_hit") and not LIMIT.search(m.get("result_text") or "")


def cmd_run(o) -> int:
    tasks = [t.strip() for t in o.task.split(",") if t.strip()]
    variants = [v.strip() for v in o.variants.split(",") if v.strip()]
    out = Path(o.out or bench.ROOT / ".work" / "persona-ab" / date.today().isoformat()).resolve()
    n_runs = len(tasks) * len(variants) * o.runs
    if not o.fake_claude and not o.yes:
        ans = input(f"{n_runs} paid runs, up to {o.budget:g} USD each ({n_runs * o.budget:g} USD at most). Go? [y/N] ")
        if ans.strip().lower() not in ("y", "yes", "t", "tak"):
            return 1
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for n in range(1, o.runs + 1):
        for i, task in enumerate(tasks):
            k = (n - 1 + i) % len(variants)      # a rotating order: no variant always goes first
            for v in variants[k:] + variants[:k]:
                jobs.append((task, v, n))
    (out / "plan.json").write_text(json.dumps({"persona": o.persona, "model": o.model, "budget": o.budget,
                                               "jobs": jobs}, indent=1) + "\n", encoding="utf-8")
    if o.resume:   # keep the valid runs of an earlier, interrupted run
        jobs = [j for j in jobs if not valid(out / j[0] / f"{j[1]}-r{j[2]}")]
        print(f"to run: {len(jobs)}", flush=True)

    def job(j):
        if STOP.is_set():
            return None
        return one_run(*j, o, out)

    with ThreadPoolExecutor(max_workers=max(1, o.jobs)) as pool:
        results = [r for r in pool.map(job, jobs) if r]
    if STOP.is_set():
        print("stopped: the account's usage limit was hit; rerun later with --resume", flush=True)
    (out / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(report(out))
    return 0


# ------------------------------------------------------------------------------------------------------------- report

def load_results(out: Path) -> list[dict]:
    """The valid runs only (a run the usage limit cut short is left out)."""
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(out.glob("*/*-r*/metrics.json")) if valid(f.parent)]


def med(xs):
    xs = [x for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool)]
    return round(statistics.median(xs), 2) if xs else None


def report(out: Path) -> str:
    rows = load_results(out)
    tasks = sorted({r["task"] for r in rows})
    variants = sorted({r["variant"] for r in rows})
    lines = ["| Task | Variant | Runs | Accepted | Tests green | Cost USD (median) | Turns | Time s | Lines changed | "
             "Subagents (all runs) | Skills loaded (main / subagents) |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|"]
    total = {}
    for t in tasks:
        for v in variants:
            rs = [r for r in rows if r["task"] == t and r["variant"] == v]
            if not rs:
                continue
            subs: dict[str, int] = {}
            for r in rs:
                for s in r.get("delegations") or []:
                    subs[s] = subs.get(s, 0) + 1
            lines.append(f"| {t} | {v} | {len(rs)} | {sum(1 for r in rs if r.get('accepted'))}/{len(rs)} | "
                         f"{sum(1 for r in rs if r.get('tests_green'))}/{len(rs)} | {med([r.get('cost_usd') for r in rs])} | "
                         f"{med([r.get('turns') for r in rs])} | {med([r.get('time_s') for r in rs])} | "
                         f"{med([r.get('lines_changed') for r in rs])} | "
                         f"{', '.join(f'{k}×{n}' for k, n in sorted(subs.items())) or '—'} | "
                         f"{sum(len(r.get('skills') or []) for r in rs)} / {sum(len(r.get('sub_skills') or []) for r in rs)} |")
            tv = total.setdefault(v, {"cost": 0.0, "runs": 0, "accepted": 0})
            tv["cost"] += sum(r.get("cost_usd") or 0 for r in rs)
            tv["runs"] += len(rs)
            tv["accepted"] += sum(1 for r in rs if r.get("accepted"))
    lines += ["", "| Variant | Runs | Accepted | Total cost USD |", "|---|---:|---:|---:|"]
    lines += [f"| {v} | {x['runs']} | {x['accepted']}/{x['runs']} | {x['cost']:.2f} |" for v, x in sorted(total.items())]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--persona", default="kuba")
    r.add_argument("--task", default="simple,medium,sensitive,combo")
    r.add_argument("--variants", default="A,B,C")
    r.add_argument("--runs", type=int, default=2)
    r.add_argument("--out")
    r.add_argument("--budget", type=float, default=4.0)
    r.add_argument("--timeout", type=float, default=20.0)
    r.add_argument("--model", default="sonnet")
    r.add_argument("--jobs", type=int, default=3)
    r.add_argument("--fake-claude")
    r.add_argument("--yes", action="store_true")
    r.add_argument("--resume", action="store_true", help="run only the jobs without a valid result in --out")
    r.add_argument("--clean-config", action="store_true", help="each run with its own empty CLAUDE_CONFIG_DIR")
    p = sub.add_parser("report")
    p.add_argument("out")
    p.add_argument("--md")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return cmd_run(a)
    text = report(Path(a.out))
    if a.md:
        Path(a.md).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

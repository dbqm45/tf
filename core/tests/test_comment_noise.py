#!/usr/bin/env python3
"""The suite contract's comment noise set (fixtures/contract-comment-noise/, a copy from di-contract, AN12) against the
filter of `intake.py comments`: its constants are the rules of rules.json, and filter_comments() gives every case of
cases.json (kept comments with their number at the source, dropped ones by reason). DI Definition filters by the same
set, so the two never drift. A mismatch is an intake bug or a contract change — not a fix of the copy.
python3 .claude/tests/test_comment_noise.py"""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".claude" / "skills").is_dir())
INTAKE = ROOT / ".claude" / "skills" / "tf" / "scripts" / "intake.py"
FIX = Path(__file__).resolve().parent / "fixtures" / "contract-comment-noise"


def load_intake():
    spec = importlib.util.spec_from_file_location("intake_under_test", INTAKE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    fails, total = [], 0

    def check(cond, msg):
        nonlocal total
        total += 1
        if not cond:
            fails.append(msg)

    rules = json.loads((FIX / "rules.json").read_text(encoding="utf-8"))
    cases = json.loads((FIX / "cases.json").read_text(encoding="utf-8"))["cases"]
    version = (FIX / "VERSION").read_text(encoding="utf-8").strip()
    m = load_intake()

    check(re.fullmatch(r"\d+\.\d+\.\d+", version) is not None, f"CN-1: VERSION is a contract version: {version!r}")
    check(rules["case_insensitive"] is True, "CN-2: the contract's patterns are case-insensitive")
    for name, rx in (("bot_author", m.BOT_AUTHOR), ("status_line", m.STATUS_LINE), ("signature", m.SIGNATURE)):
        check(rx.pattern == "(?i)" + rules[name], f"CN-3: intake's {name} is the contract's: {rx.pattern!r}")
    check(m.ACK_WORDS == set(rules["ack_words"]), f"CN-4: ack words differ: {sorted(m.ACK_WORDS ^ set(rules['ack_words']))}")
    check((m.MAX_COMMENTS, m.MAX_COMMENT) == (rules["max_comments"], rules["max_comment_chars"]),
          f"CN-5: intake's limits {(m.MAX_COMMENTS, m.MAX_COMMENT)}, the contract's "
          f"{(rules['max_comments'], rules['max_comment_chars'])}")
    # The rest of the rules sit inline in intake.py (a change there would void the tf skill's gate), so they are
    # checked by behaviour at their edges.
    ack = sorted(rules["ack_words"])[: rules["ack_max_words"]]
    check(m.noise_reason("Ola", False, " ".join(ack)) == "ack" and
          m.noise_reason("Ola", False, " ".join(ack + [ack[0]])) is None,
          f"CN-5b: at most {rules['ack_max_words']} acknowledgement words are noise, one more is not")
    status = "Status changed " + "x" * (rules["status_max_chars"] - len("Status changed "))
    check(m.noise_reason("Ola", False, status) == "status" and m.noise_reason("Ola", False, status + "x") is None,
          f"CN-5c: a status line is noise up to {rules['status_max_chars']} characters")
    long_author = "A" * (rules["author_max_chars"] + 5)
    kept, _ = m.filter_comments([{"author": long_author, "date": "2026-12-14", "body": "Wariant B odrzucony."}])
    check(kept and kept[0]["author"] == long_author[: rules["author_max_chars"]],
          f"CN-5d: the author is cut to {rules['author_max_chars']} characters: {kept}")
    saved = m.MAX_COMMENT
    m.MAX_COMMENT = 5
    try:
        kept, _ = m.filter_comments([{"author": "Ola", "date": "2026-12-14", "body": "Eksport CSV odrzucony."}])
    finally:
        m.MAX_COMMENT = saved
    check(kept and kept[0]["body"] == "Ekspo" + rules["cut_marker"].replace("{max}", "5"),
          f"CN-5e: the cut marker is the contract's: {kept}")
    check(rules["quote_prefix"] == ">", "CN-6: a quoted line starts with >")

    defaults = (m.MAX_COMMENTS, m.MAX_COMMENT)
    for case in cases:
        over = case.get("rules", {})
        m.MAX_COMMENTS, m.MAX_COMMENT = over.get("max_comments", defaults[0]), over.get("max_comment_chars", defaults[1])
        try:
            kept, dropped = m.filter_comments(case["comments"])
        finally:
            m.MAX_COMMENTS, m.MAX_COMMENT = defaults
        check(kept == case["kept"], f"CN-7 {case['name']}: kept {kept}, expected {case['kept']}")
        check(dropped == case["dropped"], f"CN-8 {case['name']}: dropped {dropped}, expected {case['dropped']}")
    check(len(cases) >= 9, f"CN-9: the set has its cases ({len(cases)})")

    for f in fails:
        print(f"✗ {f}")
    print(f"{'✓' if not fails else '✗'} comment noise (contract {version}): {total - len(fails)}/{total}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

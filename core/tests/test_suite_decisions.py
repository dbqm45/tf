#!/usr/bin/env python3
"""The owner's decisions 1–6 for DI Suite stage 1 (docs/plans/2026-12-01-suite-etap-1.md), on the factory side:
1 the contract is published for the Suite team (`suite_events.py contract`); 2 sending defaults to metadata once a Suite
address is set; 4 one signing helper for the Suite and pdi channels, the pdi address as a fallback; 5 the factory
version pinned by the company (`update.pin`); 6 the model's name only, on the finished event.
python3 .claude/tests/test_suite_decisions.py"""
import hashlib
import hmac
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["TF_NO_PLUGIN_REGISTER"] = "1"
ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".claude" / "hooks").is_dir())
FACTORY = ROOT / ".tf" / "factory"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_cfg(p: Path, text: str) -> None:
    (p / ".tf" / "config").mkdir(parents=True, exist_ok=True)
    (p / ".tf" / "config" / "config.yaml").write_text(text, encoding="utf-8")


def main() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    se = load("tf_suite_events_d", FACTORY / "suite_events.py")
    ep = load("tf_event_post_d", FACTORY / "event_post.py")

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        saved = {k: os.environ.pop(k, None) for k in ("TF_SUITE_URL", "TF_SUITE_SECRET", "PDI_EVENTS_URL",
                                                       "PDI_TF_SIGNING_SECRET")}
        try:
            # D2: no address → off; a Suite address → metadata; an explicit level wins; the pdi address alone does not turn it on
            p = t / "p"
            p.mkdir()
            check(se.level(p) == "off", "D2a: nothing configured → off")
            write_cfg(p, "suite:\n  url: https://suite.example\n")
            check(se.level(p) == "metadata", f"D2b: a Suite address → metadata by default: {se.level(p)}")
            write_cfg(p, "suite:\n  url: https://suite.example\n  level: off\n")
            check(se.level(p) == "off", "D2c: an explicit off stays off")
            write_cfg(p, "suite:\n  level: summary\n")
            check(se.level(p) == "summary", "D2d: an explicit level is kept")
            write_cfg(p, "")
            os.environ["TF_SUITE_URL"] = "https://suite.example"
            check(se.level(p) == "metadata", "D2e: TF_SUITE_URL counts as an address")
            del os.environ["TF_SUITE_URL"]
            os.environ["PDI_EVENTS_URL"] = "https://pdi.example"
            check(se.level(p) == "off", "D2f: the pdi address alone does not start sending")

            # D4: one channel — the pdi address and secret are the fallback; one signing helper
            os.environ["PDI_TF_SIGNING_SECRET"] = "pdi-secret"
            url, secret = se.channel(p, dict(os.environ))
            check(url == "https://pdi.example" and secret == "pdi-secret", f"D4a: the pdi channel as the fallback: {url}")
            os.environ["TF_SUITE_URL"], os.environ["TF_SUITE_SECRET"] = "https://suite.example", "suite-secret"
            check(se.channel(p, dict(os.environ)) == ("https://suite.example", "suite-secret"), "D4b: the Suite channel wins")
            h = ep.headers(b'{"a":1}', "s", "tf", "task.stage", ts="1700000000")
            want = "v1=" + hmac.new(b"s", b'1700000000.{"a":1}', hashlib.sha256).hexdigest()
            check(h["x-tf-signature"] == want and h["x-tf-timestamp"] == "1700000000" and h["x-tf-event"] == "task.stage",
                  f"D4c: HMAC-SHA256 of '<ts>.<body>' with the prefix: {h}")
            check(ep.headers(b"{}", "s", "pdi", "run.started", ts="1")["x-pdi-signature"].startswith("v1="),
                  "D4d: the same helper signs the pdi channel")
            for bad in ("http://example.org", "ftp://example.org"):
                try:
                    ep.check_url(bad)
                    fails.append(f"D4e: {bad} must be refused")
                except ValueError:
                    pass
            ep.check_url("http://127.0.0.1:8080")
            pdi_hook = (ROOT / ".claude" / "hooks" / "run_report.py")
            if pdi_hook.is_file():
                check("event_post" in pdi_hook.read_text(encoding="utf-8"),
                      "D4f: the mode-pdi run report signs with the shared helper")
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v

        # D1: the contract for the Suite team, from the code
        r = subprocess.run([sys.executable, str(FACTORY / "suite_events.py"), "contract"], capture_output=True, text=True,
                           encoding="utf-8")
        c = json.loads(r.stdout) if r.returncode == 0 else {}
        check(c.get("contract") == "suite-run/1.0" and set(c.get("types", [])) == set(se.TYPES)
              and c.get("fields", {}).get("title", {}).get("level") == "summary"
              and c.get("fields", {}).get("key", {}).get("type") == "string"
              and c.get("endpoint", "").endswith("/events/tf-runs") and "x-tf-signature" in json.dumps(c),
              f"D1: the contract as JSON: {r.stdout[:300]}")

        # D6: the model's name (the costliest of the run) and the duration on task.finished, no provider or gateway
        check("model" in se.FIELDS and se.FIELDS["model"][0] == "metadata" and "provider" not in se.FIELDS
              and "gateway" not in se.FIELDS, "D6a: a model name only")
        rs = (ROOT / ".claude" / "skills" / "tf" / "scripts" / "run_state.py").read_text(encoding="utf-8")
        check("main_model" in rs and "duration_s" in rs, "D6b: the finished event carries the main model and the duration")

        # D5: the company pins the factory version; update fetches that tag and auto-update never goes above it
        up = load("tf_update_d", FACTORY / "update.py")
        tags = ["v24.30.0", "v24.31.0", "v24.32.0", "v25.0.0"]
        check(up.auto_target(tags, "24.30.0", pin="24.31.0") == ("24.31.0", None),
              f"D5a: auto-update stops at the pin: {up.auto_target(tags, '24.30.0', pin='24.31.0')}")
        check(up.auto_target(tags, "24.31.0", pin="24.31.0") == (None, None), "D5b: at the pin nothing newer")
        check(up.auto_target(tags, "24.30.0") == ("24.32.0", "25.0.0"), "D5c: without a pin as before")
        q = t / "q"
        q.mkdir()
        write_cfg(q, "update:\n  pin: v24.31.0\n")
        check(up.version_pin(q) == "24.31.0", f"D5d: the pin from the configuration: {up.version_pin(q)}")
        write_cfg(q, "update:\n  pin: latest\n")
        check(up.version_pin(q) is None, "D5e: a pin that is not X.Y.Z is ignored")

    if fails:
        print("\n".join(f"✗ {f}" for f in fails))
        return 1
    print("✓ Suite decisions tests: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

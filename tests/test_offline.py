"""The "air-gapped" claim, checked as far as code can check it: no source file names an address outside this machine, and the UI framework's
telemetry is off. (The run-time proof is /health `network_isolated` and unplugging the cable.)"""
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
LOCAL = re.compile(r"https?://(127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])")


def test_no_source_file_talks_to_an_address_outside_this_machine():
    bad = []
    for sub in ("src", "ui"):
        for f in (ROOT / sub).rglob("*.py"):
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                for m in re.finditer(r"https?://[^\s\"')>]+", line):
                    if not LOCAL.match(m.group(0)) and "cert" not in f.name:
                        bad.append(f"{f.relative_to(ROOT)}:{n} {m.group(0)}")
    assert not bad, bad


def test_the_ui_sends_no_usage_statistics_and_has_no_deploy_menu():
    cfg = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert re.search(r"gatherUsageStats\s*=\s*false", cfg) and re.search(r'toolbarMode\s*=\s*"minimal"', cfg)

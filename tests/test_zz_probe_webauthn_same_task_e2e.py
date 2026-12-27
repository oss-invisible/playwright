"""Probe, never merged: the second request of the same task as the abort, with and without the security-key road.

``platform`` asks for a platform authenticator, for which the service starts nothing but the held request. The log of the
security-key crate is printed with its times. The test always fails, so that its lines are in the job log.
"""
from __future__ import annotations

import glob

import pytest
from test_webauthn_capabilities_are_the_windows_ones_e2e import ABORT_AND_ASK_AGAIN, PAGE

pytestmark = pytest.mark.e2e


def test_probe_webauthn_same_task(firefox_binary, fixture_server, tmp_path, monkeypatch):
    from invisible_playwright import InvisiblePlaywright

    script = ABORT_AND_ASK_AGAIN.replace(
        'rp: {name: "test", id: location.hostname},',
        'rp: {name: "test", id: location.hostname}, authenticatorSelection: window.probe === "platform" ? {authenticatorAttachment: "platform"} : {},')
    assert script != ABORT_AND_ASK_AGAIN, "the probe did not change the script"
    summary = []
    for probe in ("as-is", "platform"):
        log_base = str(tmp_path / probe)
        monkeypatch.setenv("MOZ_LOG", "timestamp,authenticator::*:5,authrs_bridge::*:5")
        monkeypatch.setenv("MOZ_LOG_FILE", log_base)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
            page = browser.new_page()
            page.goto(fixture_server.replace("127.0.0.1", "localhost") + PAGE, timeout=60_000)
            page.evaluate("probe => { window.probe = probe }", probe)
            read = page.evaluate(ABORT_AND_ASK_AGAIN if probe == "as-is" else script, {"kind": "create", "sameTask": True})
        summary.append("PROBELINE %s %s" % (probe, ",".join(second for _, second in read)))
        lines = []
        for path in sorted(glob.glob(log_base + "*")):
            with open(path, errors="replace") as handle:
                lines += [line.rstrip()[:200] for line in handle if "Parent " in line]
        summary.append("PROBELINE %s log lines %d" % (probe, len(lines)))
        summary += ["PROBELOG %s %s" % (probe, line) for line in lines[:120]]
    pytest.fail("\n".join(summary))

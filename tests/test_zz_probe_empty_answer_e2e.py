"""PROBE, not a test to keep: what the engine and the wire say of a 404 with no body, by goto and by click.

Every case ends red on purpose, so that the evidence (wire log and engine trace) is kept and uploaded.
"""
from __future__ import annotations

import json
import threading

import http.server
import pytest

from _bfcache_evidence import record_protocol_events
from _evidence_on_failure import FailureEvidence
from test_goto_answers_an_error_status_with_no_body_e2e import WAIT, _Handler

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def base():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1]
    finally:
        server.shutdown()


@pytest.mark.parametrize("how", ["goto-from-start", "goto-from-blank", "goto-from-plain", "click"])
def test_probe(firefox_binary, base, monkeypatch, how):
    events = record_protocol_events(monkeypatch)
    said = []
    with FailureEvidence("probe-empty-" + how) as evidence:
        evidence.arm()
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            if how in ("goto-from-start", "click"):
                page.goto(base + "start", wait_until="load", timeout=WAIT)
            elif how == "goto-from-plain":
                page.goto(base + "inner", wait_until="load", timeout=WAIT)
            for name in ("request", "response", "requestfinished", "requestfailed", "domcontentloaded", "load"):
                page.on(name, lambda _, name=name: said.append(name))
            page.on("framenavigated", lambda frame: said.append("framenavigated " + frame.url[-9:]))
            del events[:]
            try:
                if how == "click":
                    with page.expect_navigation(timeout=WAIT) as navigation:
                        page.click("#go")
                    answered = navigation.value
                else:
                    answered = page.goto(base + "empty/404", wait_until="load", timeout=WAIT)
                said.append("returned %s" % (answered.status if answered else None))
                page.wait_for_load_state("load", timeout=WAIT)
                page.evaluate("1")
            except Exception as problem:
                said.append("raised %s" % str(problem)[:200])
        lines = []
        for method, params in events:
            if not method.startswith("Page."):
                continue
            keep = {k: str(params.get(k))[-28:] for k in ("frameId", "navigationId", "url", "name", "errorText", "documentId") if k in params}
            lines.append("%s %s" % (method[5:], json.dumps(keep)))
        print("SAID", how, said)
        for line in lines:
            print("WIRE", how, line)
        raise AssertionError("probe %s: %s" % (how, said))

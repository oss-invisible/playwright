"""What ``test_a_proxy_that_asks_for_a_password_serves_the_page_as_with_a_saved_login_on_retail_e2e.py`` takes as its control from retail (no browser, no lab).

The test itself is run with the records of a proxy in place of the two browsers. Retail is a control when the proxy asked a request for the credentials before the tunnel of the page, whichever request
it was: in run 51876814581 a request of the background took that demand and the CONNECT of the page left with the credentials, and the test ended BROKEN CONTROL.
"""
from __future__ import annotations

import types

import pytest

import test_a_proxy_that_asks_for_a_password_serves_the_page_as_with_a_saved_login_on_retail_e2e as e2e
from _stock_twin import BrokenControl

pytestmark = pytest.mark.unit

PORT = 35201
PAGE = "n1e0a4ee71131.dns-timing.test"
BACKGROUND = "content-signature-2.cdn.mozilla.net"


def connect(seq: int, target: str, port: int, outcome: str) -> dict:
    return {"seq": seq, "command": "CONNECT", "target": target, "port": port, "outcome": outcome}


#: The page asks first and learns the demand itself.
OWN_DEMAND = [connect(1, PAGE, PORT, "auth_failed"), connect(2, PAGE, PORT, "ok")]


def is_a_control(monkeypatch, tmp_path, records: list) -> bool:
    """Whether the test takes ``records`` of retail as its control and goes on to judge ours (here a run that is right)."""
    answers = e2e._exchange(types.SimpleNamespace(records=records), PORT)
    monkeypatch.setattr(e2e, "_retail", lambda lab, url, port: (e2e.LOADED, answers, records))
    monkeypatch.setattr(e2e, "_ours", lambda lab, url, port, profile: (e2e.LOADED, ["407", "tunnel"], OWN_DEMAND))
    lab = types.SimpleNamespace(h2_site=types.SimpleNamespace(port=PORT), new_url=lambda port: "https://%s:%d/" % (PAGE, port))
    try:
        e2e.test_a_proxy_that_asks_for_a_password_serves_the_page_as_on_retail_with_a_saved_login(lab, tmp_path)
    except BrokenControl:
        return False
    return True


def test_a_demand_a_background_request_took_leaves_retail_a_control(monkeypatch, tmp_path):
    records = [connect(1, BACKGROUND, 443, "auth_failed"), connect(2, BACKGROUND, 443, "no_address"), connect(3, PAGE, PORT, "ok")]
    assert is_a_control(monkeypatch, tmp_path, records)


def test_a_demand_the_page_learned_itself_leaves_retail_a_control(monkeypatch, tmp_path):
    assert is_a_control(monkeypatch, tmp_path, OWN_DEMAND)


@pytest.mark.parametrize("records", [
    [connect(1, BACKGROUND, 443, "no_address"), connect(2, PAGE, PORT, "ok")],
    [connect(1, PAGE, PORT, "ok"), connect(2, BACKGROUND, 443, "auth_failed"), connect(3, BACKGROUND, 443, "no_address")],
    [connect(1, PAGE, PORT, "auth_failed"), connect(2, PAGE, PORT, "auth_failed"), connect(3, PAGE, PORT, "ok")],
], ids=["no demand at all", "a demand only after the tunnel of the page", "two requests of the page without credentials"])
def test_a_retail_that_proves_nothing_is_no_control(monkeypatch, tmp_path, records):
    assert not is_a_control(monkeypatch, tmp_path, records)

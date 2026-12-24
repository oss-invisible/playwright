"""The cell of the captive portal 407 (``test_the_proxy_sees_one_request_without_credentials_for_the_captive_portal_e2e.py``) finds the CONNECT for the first page of ours at the ADDRESS of the page.

Behind an HTTP or HTTPS proxy ours sends the CONNECT for a page to the address the name resolves to, not to the name (the road "address": netwerk/base/StealthRoute.cpp:308-310, StealthConnectTarget.cpp:1053-1066), and the lab proxy
writes that address as the ``target`` of the record (``_dualstack_proxies.py`` ``_record``, ``_record_dial``); ``test_dualstack_matrix_verdict.py`` (``check_connect_target``) already expects a literal for ours. The cell filtered the
records of the site by the NAME of the page, so for ours it never found the CONNECT and failed as a LAB FAILURE ("the proxy recorded no CONNECT for the page ...dns-timing.test", runs of the candidate 8 and of the branch rounds), before
it could judge anything. Data only: records written by hand, the lab's own ``Lab.resolve`` for the names, no browser and no proxy.

* a record whose target is the address ``Lab.resolve`` gives the name, on the port of the site, is a record of the page;
* a record for the address of another name, or for the name of another page, or on the port of the DoH tunnel, is not;
* retail sends the name: the filter of retail takes the name and not the address, as before;
* the cell still judges: a CONNECT for the page at the address with no credentials is red, the model is not loosened;
* the LAB FAILUREs of the cell carry the records of the proxy (command, target, kind of the target, port), so a red of the lab is read from the round.

Limit: ``Lab.resolve`` (``_proxy_lab.py``) answers 127.0.0.1 for EVERY name of the zone of the lab, so for ours the filter of the cell tells the CONNECT of the page from another one by the port and the command, not by the name. The cases of
"another name" here use ``ANOTHER_LITERAL`` (192.0.2.77), an address the lab never produces (a probe of a resolve), not the address of another name of the lab.
"""
from __future__ import annotations

import types
from typing import Any, Dict, List

import pytest

import _proxy_lab
import test_the_proxy_sees_one_request_without_credentials_for_the_captive_portal_e2e as cell

pytestmark = pytest.mark.unit

SITE_PORT, PAGE_PORT, DOH_PORT = 8443, 8080, 5353
PAGE_NAME = "n0123456789ab." + _proxy_lab.ZONE
OTHER_NAME = "n0000000000ff." + _proxy_lab.ZONE
OUTSIDE_NAME = "t0123456789ab.example"
LITERAL = "127.0.0.1"
ANOTHER_LITERAL = "192.0.2.77"


def a_lab() -> Any:
    """A stand-in of ``Lab`` that holds what ``Lab.resolve`` reads and answers with the real ``Lab.resolve``."""
    made = types.SimpleNamespace(site_port=SITE_PORT, page_port=PAGE_PORT, _top_level=set())
    made.resolve = lambda name: _proxy_lab.Lab.resolve(made, name)
    return made


def a_record(command: str, target: Any, port: int, outcome: str = cell.SERVED, seq: int = 1) -> Dict[str, Any]:
    kind = "name" if isinstance(target, str) and not target.replace(".", "").isdigit() else "lit4"
    return {"seq": seq, "command": command, "target": target, "target_kind": kind, "port": port, "outcome": outcome, "form": "connect" if command == "CONNECT" else "absolute"}


def a_proxy(*records: Dict[str, Any]) -> Any:
    return types.SimpleNamespace(records=list(records))


def the_page_records(proxy: Any, host: str, address_road: bool, lab: Any = None) -> List[Dict[str, Any]]:
    """What the cell takes as the CONNECTs for the page: its own call, with the literals only for ours."""
    lab = lab or a_lab()
    return cell._destination(proxy, host, SITE_PORT, "CONNECT", cell.literals_of(lab, host) if address_road else ())


# ---------------------------------------------------------------------------------------------------------------- the filter
def test_the_lab_resolves_the_name_of_the_page_to_an_address_and_the_cell_asks_the_lab():
    assert cell.literals_of(a_lab(), PAGE_NAME) == [LITERAL]
    assert cell.literals_of(a_lab(), OUTSIDE_NAME) == []


def test_a_connect_to_the_address_the_lab_gives_the_name_is_a_record_of_the_page_for_ours():
    record = a_record("CONNECT", LITERAL, SITE_PORT, cell.AUTH_FAILED)
    assert the_page_records(a_proxy(record), PAGE_NAME, address_road=True) == [record]


def test_a_connect_to_the_name_is_a_record_of_the_page_for_ours_and_for_retail():
    record = a_record("CONNECT", PAGE_NAME, SITE_PORT)
    assert the_page_records(a_proxy(record), PAGE_NAME, address_road=True) == [record]
    assert the_page_records(a_proxy(record), PAGE_NAME, address_road=False) == [record]


def test_a_connect_to_the_address_of_another_name_is_not_a_record_of_the_page():
    assert the_page_records(a_proxy(a_record("CONNECT", ANOTHER_LITERAL, SITE_PORT)), PAGE_NAME, address_road=True) == []
    # a page of a name the lab does not resolve has no address: the address of the lab is nobody's record there
    assert the_page_records(a_proxy(a_record("CONNECT", LITERAL, SITE_PORT)), OUTSIDE_NAME, address_road=True) == []
    # the name of another page is not this page
    assert the_page_records(a_proxy(a_record("CONNECT", OTHER_NAME, SITE_PORT)), PAGE_NAME, address_road=True) == []


def test_a_connect_to_the_port_of_the_doh_tunnel_is_not_a_record_of_the_page_whatever_its_target():
    records = [a_record("CONNECT", LITERAL, DOH_PORT), a_record("CONNECT", PAGE_NAME, DOH_PORT)]
    assert the_page_records(a_proxy(*records), PAGE_NAME, address_road=True) == []


def test_a_request_that_is_not_a_connect_is_not_a_record_of_the_page():
    assert the_page_records(a_proxy(a_record("GET", LITERAL, SITE_PORT)), PAGE_NAME, address_road=True) == []


def test_retail_sends_the_name_so_the_address_is_not_a_record_of_the_page_of_retail():
    assert the_page_records(a_proxy(a_record("CONNECT", LITERAL, SITE_PORT)), PAGE_NAME, address_road=False) == []


def test_an_address_is_compared_by_its_canonical_text_and_a_record_with_no_target_is_not_a_record_of_the_page():
    lab = a_lab()
    lab.resolve = lambda name: [(6, "2001:db8::1")] if name == PAGE_NAME else []
    bracketed = a_record("CONNECT", "[2001:DB8:0:0:0:0:0:1]", SITE_PORT)
    assert the_page_records(a_proxy(bracketed), PAGE_NAME, address_road=True, lab=lab) == [bracketed]
    assert the_page_records(a_proxy(a_record("CONNECT", None, SITE_PORT)), PAGE_NAME, address_road=True) == []


# ---------------------------------------------------------------------------------------------------------------- the phases
def a_state(url: str) -> Dict[str, Any]:
    """What ``STATE_JS`` reads back from a browser that has every pref the cell gave it and has settled."""
    return {"portalEnabled": True, "connectivityEnabled": True, "url": url, "content": cell.PORTAL_CONTENT, "state": 1, "notCaptive": True, "dnsv4": 0, "ipv4": 0, "connectivityOk": 2}


def run_phases(proxy: Any, address_road: bool, state_of=a_state) -> Dict[str, Any]:
    lab = a_lab()
    portal_url, site_url = "http://%s:%d%s" % (OTHER_NAME, PAGE_PORT, cell.PORTAL_PATH), "https://%s:%d/x" % (PAGE_NAME, SITE_PORT)
    return cell._phases(lab, proxy, portal_url, site_url, lambda: None, lambda: state_of(portal_url), lambda url: None, "ours", address_road=address_road)


def the_portal_records(unsigned: int = 1) -> List[Dict[str, Any]]:
    return [a_record("GET", OTHER_NAME, PAGE_PORT, cell.AUTH_FAILED, seq=1)] * unsigned + [a_record("GET", OTHER_NAME, PAGE_PORT, cell.SERVED, seq=2)]


def test_the_cell_of_ours_reaches_its_judgement_when_the_connect_for_the_page_is_at_the_address():
    page = a_record("CONNECT", LITERAL, SITE_PORT, cell.SERVED, seq=3)
    arm = run_phases(a_proxy(*the_portal_records(), a_record("CONNECT", LITERAL, DOH_PORT, seq=0), page), address_road=True)
    assert arm["site"] == [page]
    assert cell.judge(arm, exactly_one=True) == []


def test_the_judgement_is_not_loosened_a_connect_for_the_page_with_no_credentials_is_red_and_two_for_the_portal_are_red():
    page = a_record("CONNECT", LITERAL, SITE_PORT, cell.AUTH_FAILED, seq=3)
    arm = run_phases(a_proxy(*the_portal_records(), page), address_road=True)
    assert any("without credentials for the first page" in problem for problem in cell.judge(arm, exactly_one=True))
    arm = run_phases(a_proxy(*the_portal_records(unsigned=2), a_record("CONNECT", LITERAL, SITE_PORT, seq=3)), address_road=True)
    assert any("2 request(s) without credentials for the portal" in problem for problem in cell.judge(arm, exactly_one=True))


def test_ours_has_one_request_without_credentials_in_all_and_it_is_the_first_record():
    page = a_record("CONNECT", LITERAL, SITE_PORT, cell.SERVED, seq=3)
    portal = a_record("GET", OTHER_NAME, PAGE_PORT, cell.SERVED, seq=2)
    refused = a_record("CONNECT", LITERAL, DOH_PORT, cell.AUTH_FAILED, seq=1)
    tunnel = a_record("CONNECT", LITERAL, DOH_PORT, cell.SERVED, seq=4)
    assert cell.judge(run_phases(a_proxy(refused, portal, tunnel, page), address_road=True), exactly_one=True) == []
    for records in ([portal, refused, page], [refused, refused, portal, page], [portal, page]):
        problems = cell.judge(run_phases(a_proxy(*records), address_road=True), exactly_one=True)
        assert any("in all the records of the proxy" in problem for problem in problems), records


def test_the_lab_failure_of_a_page_with_no_connect_prints_the_records_of_the_proxy():
    proxy = a_proxy(*the_portal_records(), a_record("CONNECT", ANOTHER_LITERAL, SITE_PORT, seq=3), a_record("CONNECT", LITERAL, DOH_PORT, seq=4))
    with pytest.raises(pytest.fail.Exception) as red:
        run_phases(proxy, address_road=True)
    text = str(red.value)
    assert "LAB FAILURE" in text and "no CONNECT for the page %s" % PAGE_NAME in text
    assert "4 record(s) of the proxy" in text
    assert "CONNECT target='%s' (lit4) port=%d" % (ANOTHER_LITERAL, SITE_PORT) in text and "CONNECT target='%s' (lit4) port=%d" % (LITERAL, DOH_PORT) in text
    assert "GET target='%s' (name) port=%d" % (OTHER_NAME, PAGE_PORT) in text


def test_the_lab_failure_of_a_portal_never_asked_and_that_of_a_pref_that_did_not_arrive_print_the_records_of_the_proxy(monkeypatch):
    monkeypatch.setattr(cell, "GUARD_S", 0)
    proxy = a_proxy(a_record("CONNECT", LITERAL, DOH_PORT))
    with pytest.raises(pytest.fail.Exception) as red:
        run_phases(proxy, address_road=True)
    assert "the proxy recorded no request for the portal" in str(red.value) and "1 record(s) of the proxy: [#1 CONNECT target='%s' (lit4) port=%d" % (LITERAL, DOH_PORT) in str(red.value)
    with pytest.raises(pytest.fail.Exception) as red:
        run_phases(proxy, address_road=True, state_of=lambda url: dict(a_state(url), portalEnabled=False))
    assert "did not arrive in the browser" in str(red.value) and "1 record(s) of the proxy" in str(red.value)


def test_retail_with_a_connect_at_the_address_only_is_still_a_lab_failure_of_the_page_it_did_not_ask():
    with pytest.raises(pytest.fail.Exception) as red:
        run_phases(a_proxy(*the_portal_records(), a_record("CONNECT", LITERAL, SITE_PORT, seq=3)), address_road=False)
    assert "no CONNECT for the page %s" % PAGE_NAME in str(red.value)

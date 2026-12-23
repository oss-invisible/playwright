"""A DoH tunnel is the navigation's by the question it carried, never by the time it was recorded.

``test_a_new_context_behind_a_proxy_finds_its_doh_connection_open_e2e`` judges the first navigation of a context from the tunnels its proxy recorded. A browser that starts may open two tunnels a few milliseconds apart while the cell waits for the first, so the second can be
recorded after the navigation began without the navigation having opened it. These cases run that judgement with a double of the lab and of the proxy, no browser: the navigation appends the records and the questions of the case.
"""
from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import pytest

import _proxy_lab as lab_of
import test_a_new_context_behind_a_proxy_finds_its_doh_connection_open_e2e as cell

HOST = "page.zone.test"
DOH_PORT = 8443


def _record(upstream_port: int) -> Dict[str, Any]:
    return {"command": "CONNECT", "target": "doh.test", "port": DOH_PORT, "outcome": "ok", "upstream_port": upstream_port, "at": time.perf_counter()}


def _judge(before: List[int], opened: List[int], questions: List[Tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> Optional[str]:
    """The verdict of the cell when the proxy recorded the tunnels ``before`` (by their upstream port) before the navigation and ``opened`` during it, and the FakeDoh received ``questions`` (name, port of the tunnel that carried it) during it. None: WARM."""
    monkeypatch.setattr(lab_of, "host_of", lambda url: HOST)
    proxy = SimpleNamespace(records=[_record(port) for port in before])
    doh = SimpleNamespace(port=DOH_PORT, direct_questions=[], queries_for=lambda name: [q for q in doh.direct_questions if q[0] == name])
    lab = SimpleNamespace(doh=doh, new_url=lambda: "https://%s/" % HOST)

    def goto(url: str) -> None:
        proxy.records.extend(_record(port) for port in opened)
        doh.direct_questions.extend((name, 1, port) for name, port in questions)

    try:
        cell._navigate_and_judge(lab, proxy, 0.0, goto, "a browser", "http", ask_the_lookup=False, warmed=True)
    except AssertionError as failure:
        return str(failure)
    return None


def test_a_second_tunnel_of_the_start_recorded_after_the_navigation_began_is_not_the_navigations(monkeypatch):
    """Two tunnels of the start on either side of the beginning of the navigation, no question for the page: WARM."""
    assert _judge([50001], [50002], [("other.zone.test", 50001)], monkeypatch) is None


def test_a_first_tunnel_opened_by_the_navigation_to_ask_for_the_page_is_cold(monkeypatch):
    found = _judge([], [50002], [(HOST, 50002)], monkeypatch)
    assert found is not None and "the outcome is COLD" in found, found


def test_a_new_tunnel_that_carries_the_question_of_the_page_is_the_navigations_although_one_was_open(monkeypatch):
    found = _judge([50001], [50002], [("_443._https." + HOST, 50002)], monkeypatch)
    assert found is not None and "the outcome is OTHER" in found, found


def test_a_question_of_the_page_on_the_open_tunnel_leaves_the_navigation_warm(monkeypatch):
    assert _judge([50001], [], [(HOST, 50001)], monkeypatch) is None


def test_a_question_of_the_page_on_no_recorded_tunnel_is_a_lab_failure_not_a_warm_navigation(monkeypatch):
    with pytest.raises(pytest.fail.Exception, match="LAB FAILURE"):
        _judge([50001], [], [(HOST, 59999)], monkeypatch)

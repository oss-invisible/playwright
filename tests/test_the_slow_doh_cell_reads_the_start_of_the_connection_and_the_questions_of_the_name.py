"""The tools the slow-DoH cell of the user at home reads with (``test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_as_retail_in_trr_mode_3_e2e.py``) do what the cell relies on, tested without a browser.

The cell reads ``connectStart - domainLookupEnd`` of ours against the user at home in the same run, and it records the instants at which each question of the page's name reached the FakeDoh. What can be proven
without an engine is that the instants the FakeDoh gives are the ones of the questions as they arrived (per type, per name, in order, on the clock of the lab), that the window of the reading is made of what home read
and of no number written by hand, and that the cases of the cell are the four the registry row names.
"""
from __future__ import annotations

import ast
import time
from pathlib import Path

import pytest

import _dualstack_proxies as dsp
import _proxy_lab as lab_of
from _doh_servers import FakeDoh, QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS, encode_query
from test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_as_retail_in_trr_mode_3_e2e import CLAMP_MS, ROADS, _window
from test_the_fake_doh_answers import _get_target, _h1_request, _tls

pytestmark = pytest.mark.unit

CELL_FILE = Path(__file__).resolve().parent / "test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_as_retail_in_trr_mode_3_e2e.py"


def test_the_fakedoh_gives_the_instant_each_question_arrived_per_name_and_type_in_the_order_it_arrived():
    names = {"page-a.test": "127.0.0.1"}
    https_name = "_443._https.page-a.test"
    with FakeDoh(names, h2=False) as doh:
        tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
        try:
            before = time.perf_counter()
            for ident, (name, qtype) in enumerate([("page-a.test", QTYPE_A), ("page-a.test", QTYPE_AAAA), (https_name, QTYPE_HTTPS), ("page-a.test", QTYPE_A)]):
                status, _headers, _body = _h1_request(tls, "GET", _get_target(encode_query(name, qtype, ident=ident)))
                assert status == 200
            after = time.perf_counter()
        finally:
            tls.close()
        first_a, second_a = doh.arrived_at("page-a.test", QTYPE_A)
        assert before <= first_a <= second_a <= after, (before, first_a, second_a, after)
        assert len(doh.arrived_at("Page-A.test.", QTYPE_AAAA)) == 1 and len(doh.arrived_at(https_name, QTYPE_HTTPS)) == 1
        assert doh.arrived_at("page-a.test", QTYPE_HTTPS) == [] and doh.arrived_at("other.test", QTYPE_A) == []
        assert doh.arrived_at("page-a.test") == sorted(doh.arrived_at("page-a.test")) and len(doh.arrived_at("page-a.test")) == 3, "no type given: every question of the name, in order"
        assert [at for _name, _type, at in doh.arrivals] == sorted(at for _name, _type, at in doh.arrivals) and len(doh.arrivals) == len(doh.queries) == 4


def test_the_window_of_the_start_of_the_connection_is_made_of_what_home_read_and_of_the_clamp_only():
    low, high = _window([3.0, 5.0, 4.0])
    assert (low, high) == (3.0 - CLAMP_MS, 5.0 + (5.0 - 3.0) + CLAMP_MS)
    assert not low <= 0.0 <= high, "a connection that starts at the very instant the lookup ended is outside the window of a home that read 3 to 5 ms"
    assert low <= 4.0 <= high
    assert _window([10.0, 10.0, 10.0]) == (10.0 - CLAMP_MS, 10.0 + CLAMP_MS), "the window moves with the readings of home: no constant of its own"
    assert _window([0.0, 0.0, 0.0]) == (-CLAMP_MS, CLAMP_MS), "a home that reads no delay gives a window that holds none"


def test_the_cell_has_the_four_cases_of_its_row_and_the_two_it_had_are_the_same():
    assert sorted(ROADS) == ["address", "http", "https", "name"]
    assert ROADS["address"] == ("socks5", lab_of.EXIT, (dsp.ATYP_V4, dsp.ATYP_V6), "address")
    assert ROADS["name"] == ("socks5", None, (dsp.ATYP_NAME,), "name")
    for case in ("http", "https"):
        kind, exit_ip, atyps, road = ROADS[case]
        assert (kind, exit_ip, atyps, road) == (case, lab_of.EXIT, None, "address") and kind in lab_of.KINDS


def test_the_message_of_the_cell_says_what_was_measured_and_names_no_cause_of_the_first_byte():
    tree = ast.parse(CELL_FILE.read_text(encoding="utf-8"))
    cell = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "test_a_slow_doh_reads_behind_a_proxy_as_at_home_in_trr_mode_3")
    text = " ".join(node.value for node in ast.walk(cell) if isinstance(node, ast.Constant) and isinstance(node.value, str) and node is not cell.body[0].value)
    assert "the first byte of ours came" in text and "of the first byte of home read in the same run" in text
    assert "waited for one after the other" not in text and "the HTTPS record and the A question" not in text

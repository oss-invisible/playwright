"""The judge of the requests ours sends a proxy beyond retail (``_proxy_requests_beyond_stock``) does what its docstring says, with synthetic records of a proxy: no browser, no lab, no network, no clock.

What is held:

* THE DIFFERENCE: a request of ours that retail through the same proxy did not send is beyond stock; one retail also sent is not, whatever the ATYP, the family or the outcome of its record and however many times it was sent; the datagrams that come
  back and the end of an association are not requests; an IPv6 literal is one request in whatever form the proxy wrote it;
* THE VERDICT: an undeclared request fails and the sentence names the run, the request (command, form, kind, target, port), retail, the file, the way to fix it and the rule; the same request declared passes; the match is global (an entry declares its request in
  every cell, whatever cells it names); a request to a literal the lab does not hold (the proxy writes no target) is undeclared and says it is outside the lab; an association (``UDP_ASSOCIATE``) is declared whether the proxy accepted it (it writes the port) or refused
  it (it writes none); a retail run that was not measured is unmeasured and not a pass;
* THE TOKENS: a target or a port that starts with a dollar sign is a value ``lab_tokens`` reads at run time (the echoes and the STUN servers of the core by their question, the servers of the lab, the host of the launch counter from the binary); these tests give the tokens
  explicitly (synthetic hosts of the documentation ranges, no binary, no core, no network) and one test reads ``lab_tokens`` from a fake core; a token that the caller did not give is refused naming the entry and the token, a token that resolves to an empty value (an empty list, an empty text, None) is refused naming the entry and the token and saying to take the token out of the entry, a
  token a list stands for matches each of its values, the port the lab picks matches any port, and the tokens the INSTALLED core resolves (``lab_tokens()`` with no binary) are all non-empty for every token the real file uses (a core that gives nothing for one is a red);
* THE LIMIT (``at_most_at_birth``): the same destination sent twice in the measurement of the birth of ours (the records with ``seq`` lower than that of the first ``MARK birth`` record) fails whether or not retail sent it, and the sentence names the
  destination, the count and the rule; sent once there and once after the mark it passes (the checks of the exit that come later are declared and not limited); two requests to a destination that no entry limits pass; the boundary is the SMALLEST ``seq`` among the ``MARK birth`` records (a run may join the logs of several proxies), not the first one written; a ``MARK`` record is not a request (not
  beyond stock, not counted); a limited entry with no ``MARK birth`` record, or a request record with no whole ``seq``, is red and says that the double of ``tests/_dualstack_proxies.py`` must write them (no fallback on the order of the lines, and not a
  pass); entries that do not limit need no ``seq`` and no mark;
* THE AUTH (``auth`` of a request): through a proxy that answered ``auth_failed`` at least once in the run, an HTTP or HTTPS request that has an ``auth_failed`` record is ``challenged`` and one that has none is ``preemptive``; no ``auth_failed`` in the run, or a SOCKS
  request, gives None; the ``auth_failed`` records are not requests of their own (they fold into their key, an HTTP/2 one by its authority) and the limit of the birth does not count them; an entry that names ``auth`` covers only those and the file refuses a value that is none
  of ``preemptive``, ``challenged`` and null; with the real file the DoH tunnel preemptive is declared, and it is the only entry that names ``preemptive``, a page CONNECT that ours sent preemptive where retail sent it challenged is beyond stock and undeclared, and one that both sent
  preemptive (retail's cache of credentials) passes;
* THE ROW (``verify_requests_declared``): it appends one difference for a request that is undeclared and none for one that is declared, reads the tokens with the binary of ``INVPW_BINARY_PATH`` (given here by monkeypatch, with ``lab_tokens`` replaced: no binary is read) and raises naming the variable when it is absent;
* THE FILE (``tests/gates/proxy_requests_beyond_stock.json``): it loads; every entry has a ``decided_by`` that is a sentence (never null: the file has no undecided entry), a reason, a source and cells or tests (a named test that does not exist, or that no suite runs against the stock Firefox, is refused); an entry with no key ``decided_by``, with it null, empty or blank, with
  no cells, with a field the check does not read, with a token that ``lab_tokens`` does not define or with a source that is neither the core nor the series is refused naming the entry; every cell it names is a cell of the catalogue of the matrix; a field of ``what`` that is present and empty (an empty list, an empty text, a bare null; ``[null]`` is the way to say no form or no auth) is refused naming the entry and the field, and an absent one matches anything; every entry covers a
  request built from its own description (an entry that matches nothing is a mistake); with the real file a UDP datagram to a literal no token covers is undeclared, and one to a literal the lab does not hold (no target) is undeclared and says it is outside the lab; the exit probes of the core are limited to one at birth; the DoH tunnel of the engine and the launch counter are declared; no host of the internet is typed in the file.
"""
from __future__ import annotations

import contextlib
import copy
import json
import re
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_matrix as matrix
import _proxy_requests_beyond_stock as judge

pytestmark = pytest.mark.unit

CELL = "socks5-names-only"
OURS_RUN, RETAIL_RUN = "ours-" + CELL, "retail-clipx_socks5-names-only_dual-only"
#: The tokens of the declared file with synthetic values (names of the ``.test`` domain and addresses of the documentation ranges): what ``lab_tokens`` would read from a core and a binary, given here so that no test needs either.
TOKENS = {
    "$DOH_HOST": "doh.test", "$DOH_BOOTSTRAP": "198.51.100.54", "$STUN4": "198.51.100.131", "$STUN6": "2001:db8:651::131",
    "$ECHO_NAMES_V4": ["echo4-a.test", "echo4-b.test"], "$ECHO_NAMES_V6": ["echo6-a.test", "echo6-b.test"],
    "$ECHO_LITERALS_V4": ["192.0.2.1", "192.0.2.2"], "$ECHO_LITERALS_V6": ["2001:db8::1", "2001:db8::2"],
    "$CORE_STUN4": ["192.0.2.11", "192.0.2.12"], "$CORE_STUN6": ["2001:db8::11"], "$CORE_STUN_PORTS": [3478], "$COUNTER_HOST": "counter.test",
    "$FIREFOX_CODEC_AND_SETTINGS_HOSTS": ["codec-a.test", "settings-b.test"],
    "$FIREFOX_MEASURED_BACKGROUND_HOSTS": ["measured-a.test", "measured-b.test"], "$FIREFOX_PORTAL_DETECTION_HOST": "portal.test",
    "$VISITED_SITE_ADDRESSES": ["198.51.100.20"], "$VISITED_SITE_PORTS": [41001, 41002], "$TRACKING_HOST": "tracking.test",
}
#: A port the lab picks for its STUN in a run: any number matches ``$STUN_PORT``.
LAB_PORT = 41234


def record(command: str = "CONNECT", kind: Optional[str] = "name", target: Optional[str] = "undeclared.example", port: Optional[int] = 443, **extra: Any) -> Dict[str, Any]:
    """One record of a proxy, with the fields of ``_dualstack_proxies.Proxy._record``."""
    base = {"proxy": "names-only", "type": "socks5", "policy": "v4", "udp": "none", "command": command, "target_kind": kind, "target": target, "port": port, "atyp": 3, "family": 4, "outcome": "ok"}
    base.update(extra)
    return base


def mark(name: str = "birth", proxy: str = "names-only") -> Dict[str, Any]:
    """The record a proxy double writes for ``MARK <name>`` (without its ``seq``: ``run`` gives it)."""
    return {"proxy": proxy, "command": "MARK", "mark": name}


def run(birth: List[Dict[str, Any]], later: Optional[List[Dict[str, Any]]] = None, marks: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The record of a proxy of ours as the double writes it: ``birth`` (what arrived before the launch returned), the record ``MARK birth`` (``marks``: other records of the same kind after it, by default none) and ``later`` (what arrived after it),
    each with the next ``seq`` of one counter."""
    return [dict(item, seq=number) for number, item in enumerate(list(birth) + [mark()] + list(marks or []) + list(later or []))]


def entry(identifier: str = "an-entry", what: Optional[Dict[str, Any]] = None, cells: Optional[List[str]] = None, decided_by: Optional[str] = "a decision that allows it", at_most: Optional[int] = None) -> Dict[str, Any]:
    declared = {"id": identifier, "what": what if what is not None else {"command": ["CONNECT"], "target_kind": ["name"], "targets": ["undeclared.example"], "ports": [443]},
                "source": "core src/invisible_core/example.py:1-2", "why": "a reason", "decided_by": decided_by, "feeds": "a reading of a page", "without": "the product goes on", "cells": cells if cells is not None else [CELL]}
    if at_most is not None:
        declared["at_most_at_birth"] = at_most
    return declared


def check(ours: List[Dict[str, Any]], retail: Optional[List[Dict[str, Any]]], entries: List[Dict[str, Any]], cell_id: Optional[str] = CELL):
    return judge.check_requests_declared(ours, retail, entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=TOKENS)


def check_file(ours: List[Dict[str, Any]], retail: Optional[List[Dict[str, Any]]] = None, later: Optional[List[Dict[str, Any]]] = None):
    """The check with the real declared file and the synthetic tokens: ``ours`` is what arrived at the proxy during the birth (the real file limits entries, so the record has its ``seq`` and its ``MARK birth``), ``later`` what arrived after it."""
    return judge.check_requests_declared(run(ours, later), [] if retail is None else retail, None, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=CELL, tokens=TOKENS)


def write(tmp_path: Path, entries: List[Dict[str, Any]]) -> Path:
    path = tmp_path / "declared.json"
    path.write_text(json.dumps({"rule": "a rule", "entries": entries}), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------------------------------------------------------------------------- the difference

def test_a_request_of_ours_that_retail_through_the_same_proxy_did_not_send_is_beyond_stock():
    ours, retail = [record(), record(target="the-page.test")], [record(target="the-page.test")]
    assert [r["target"] for r in judge.beyond_stock(ours, retail)] == ["undeclared.example"]


def test_a_request_that_retail_also_sent_is_not_beyond_stock_whatever_its_atyp_family_outcome_and_count():
    ours = [record(atyp=3, family=4, outcome="ok"), record(atyp=3, family=4, outcome="ok")]
    retail = [record(atyp=1, family=6, outcome="family_not_allowed")]
    assert judge.beyond_stock(ours, retail) == []


def test_the_same_request_sent_twice_is_one_request():
    assert len(judge.beyond_stock([record(), record(), record()], [])) == 1


def test_the_port_and_the_form_make_another_request():
    retail = [record(port=443, form="connect")]
    assert len(judge.beyond_stock([record(port=80, form="connect")], retail)) == 1
    assert len(judge.beyond_stock([record(port=443, form="h2")], retail)) == 1
    assert judge.beyond_stock([record(port=443, form="connect")], retail) == []


def test_the_datagrams_that_come_back_and_the_end_of_an_association_are_not_requests():
    records = [record("UDP", "lit4", "192.0.2.1", 3478, direction="in", outcome="delivered"), record("UDP_ASSOCIATE", "lit4", None, 0, outcome="closed")]
    assert judge.requests_of(records) == []


def test_an_ipv6_literal_is_the_same_request_in_whatever_form_the_proxy_wrote_it():
    ours = [record("UDP", "lit6", "2001:db8:0:0:0:0:0:11", 3478, direction="out")]
    retail = [record("UDP", "lit6", "2001:db8::11", 3478, direction="out")]
    assert judge.beyond_stock(ours, retail) == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the verdict

def test_an_undeclared_request_of_ours_that_retail_did_not_send_fails_and_the_message_names_it():
    found = check([record(form="connect")], [record(target="the-page.test")], [])
    assert found is not None and found.column == judge.COLUMN and not found.unmeasured
    text = found.signature
    for wanted in (OURS_RUN, RETAIL_RUN, "CONNECT", "form connect", "kind name", "undeclared.example", "port 443", "did not send it", "tests/gates/proxy_requests_beyond_stock.json", "decided_by", "stop sending it"):
        assert wanted in text, "%r is not in the message: %s" % (wanted, text)
    assert "\u2014" not in text


def test_each_undeclared_request_has_a_sentence_of_its_own():
    found = check([record(target="first.example"), record(target="second.example", port=80)], [], [])
    assert found is not None and "first.example" in found.signature and "second.example" in found.signature and "ours=2 undeclared" in found.signature


def test_the_same_request_declared_passes():
    assert check([record(form="connect")], [], [entry()]) is None


def test_a_request_retail_also_sent_passes_with_nothing_declared():
    assert check([record()], [record()], []) is None


def test_a_declared_entry_covers_only_what_it_says_the_port_the_kind_and_the_command_included():
    declared = [entry()]
    for other in (record(port=80), record(kind="lit4", target="192.0.2.9"), record("GET", form="absolute"), record(target="another.example")):
        found = check([other], [], declared)
        assert found is not None, "an entry for undeclared.example:443 must not cover %s" % other


def test_an_entry_declares_its_request_in_every_cell_whatever_cells_it_names():
    declared = [entry(cells=["http-names-only"])]
    assert check([record()], [], declared, cell_id=CELL) is None
    assert check([record()], [], declared, cell_id="http-names-only") is None
    assert check([record()], [], declared, cell_id=None) is None


def test_the_cell_is_only_in_the_message():
    found = check([record()], [], [], cell_id=CELL)
    assert found is not None and "(cell %s)" % CELL in found.signature
    assert "(cell " not in check([record()], [], [], cell_id=None).signature


def test_a_form_list_with_null_covers_a_socks_request_that_has_no_form():
    declared = [entry(what={"command": ["CONNECT", "GET"], "form": [None, "connect", "absolute"], "targets": ["undeclared.example"], "ports": [443]})]
    assert check([record(form=None)], [], declared) is None
    assert check([record(form="h2")], [], declared) is not None


def test_a_token_in_a_target_is_each_of_its_values_and_a_port_the_lab_picks_is_any_port():
    declared = [entry(what={"command": ["UDP"], "target_kind": ["lit4"], "targets": ["$CORE_STUN4"], "ports": ["$STUN_PORT"]})]
    for stun in TOKENS["$CORE_STUN4"]:
        assert judge.undeclared(judge.requests_of([record("UDP", "lit4", stun, LAB_PORT, direction="out")]), declared, TOKENS) == [], stun
    assert judge.undeclared(judge.requests_of([record("UDP", "lit4", "192.0.2.77", LAB_PORT, direction="out")]), declared, TOKENS) != []


def test_a_token_that_stands_for_ports_matches_those_ports_and_no_other():
    declared = [entry(what={"command": ["UDP"], "target_kind": ["lit4"], "targets": ["$CORE_STUN4"], "ports": ["$CORE_STUN_PORTS"]})]
    stun = TOKENS["$CORE_STUN4"][0]
    assert judge.undeclared(judge.requests_of([record("UDP", "lit4", stun, 3478, direction="out")]), declared, TOKENS) == []
    assert judge.undeclared(judge.requests_of([record("UDP", "lit4", stun, LAB_PORT, direction="out")]), declared, TOKENS) != []


def test_a_token_the_caller_did_not_give_is_refused_naming_the_entry_and_the_token():
    declared = [entry("needs-a-token", what={"command": ["CONNECT"], "targets": ["$COUNTER_HOST"], "ports": [443]})]
    with pytest.raises(ValueError, match="needs-a-token") as refused:
        judge.undeclared(judge.requests_of([record()]), declared, {})
    assert "$COUNTER_HOST" in str(refused.value) and "lab_tokens" in str(refused.value) and "rule:" in str(refused.value)
    with pytest.raises(ValueError, match="needs-a-token"):
        judge.repeated([record()], declared, {})


@pytest.mark.parametrize("empty", [[], "", None], ids=lambda value: repr(value))
def test_a_token_that_resolves_to_an_empty_value_is_refused_naming_the_entry_and_the_token(empty):
    declared = [entry("empties", what={"command": ["CONNECT"], "target_kind": ["name"], "targets": ["$ECHO_NAMES_V6"], "ports": [443]})]
    tokens = dict(TOKENS, **{"$ECHO_NAMES_V6": empty})
    with pytest.raises(ValueError, match="empties") as refused:
        judge.undeclared(judge.requests_of([record()]), declared, tokens)
    text = str(refused.value)
    assert "$ECHO_NAMES_V6" in text and "empty" in text and "take the token $ECHO_NAMES_V6 out of the entry" in text and "rule:" in text, text
    with pytest.raises(ValueError, match="empties"):
        judge.repeated([record()], declared, tokens)
    with pytest.raises(ValueError, match="empties"):
        judge.check_requests_declared([record()], [], declared, tokens=tokens)


def test_a_token_with_an_empty_value_that_no_entry_uses_is_not_an_error():
    declared = [entry()]
    assert judge.undeclared(judge.requests_of([record()]), declared, dict(TOKENS, **{"$ECHO_NAMES_V6": []})) == []


def test_a_request_to_a_literal_the_lab_does_not_hold_is_undeclared_and_the_message_says_it_is_outside_the_lab():
    declared = [entry(what={"command": ["CONNECT"], "target_kind": ["lit4"], "targets": ["$ECHO_LITERALS_V4"], "ports": [443]})]
    outside = record("CONNECT", "lit4", None, 443, outcome="refused_outside_lab", form="connect")
    found = check([outside], [], declared)
    assert found is not None and "outside the lab" in found.signature and "lit4" in found.signature


def test_a_retail_run_that_was_not_measured_is_unmeasured_and_not_a_pass():
    found = check([record()], None, [entry()])
    assert found is not None and found.unmeasured and found.column == judge.COLUMN


# ---------------------------------------------------------------------------------------------------------------------------------------------- the limit at birth

PROBE = {"command": ["CONNECT"], "target_kind": ["name"], "targets": ["probe.example"], "ports": [443]}
ON_THE_DOUBLE = "double of tests/_dualstack_proxies.py"


def probe(**extra: Any) -> Dict[str, Any]:
    return record(target="probe.example", form="connect", **extra)


def test_two_connects_to_the_same_probe_destination_before_the_mark_fail_and_the_message_names_the_destination_the_count_and_the_rule():
    found = check(run([probe(), probe()]), [], [entry("a-probe", what=PROBE, at_most=1)])
    assert found is not None and found.column == judge.COLUMN and not found.unmeasured
    text = found.signature
    for wanted in (OURS_RUN, "CONNECT", "probe.example", "port 443", "2 times", "at most 1", "a-probe", "tests/gates/proxy_requests_beyond_stock.json", "measurement of its birth", "before the mark 'birth'",
                   "the core measures the exit once at the birth of the launch", "second address of the proxy's host name only when the TCP connect to the first one fails", "as Firefox does",
                   "the check of the exit at a new context comes after the mark and is not counted", "at_most_at_birth", "ours=1 repeated"):
        assert wanted in text, "%r is not in the message: %s" % (wanted, text)
    assert "ours=1 undeclared" not in text and "\u2014" not in text


def test_one_connect_to_a_probe_destination_before_the_mark_passes():
    assert check(run([probe()]), [], [entry("a-probe", what=PROBE, at_most=1)]) is None


def test_one_connect_before_the_mark_and_one_after_it_pass():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    assert check(run([probe()], later=[probe()]), [], declared) is None
    assert check(run([], later=[probe(), probe(), probe()]), [], declared) is None, "the checks of the exit that come later are declared and not limited"


def test_the_requests_after_the_mark_are_not_counted_and_the_ones_before_it_are():
    found = check(run([probe(), probe()], later=[probe()]), [], [entry("a-probe", what=PROBE, at_most=1)])
    assert found is not None and "2 times" in found.signature and "3 times" not in found.signature


def test_the_birth_ends_at_the_first_mark_birth_whatever_the_order_of_the_lines():
    """The boundary is the ``seq``, not the place in the list: a request that arrived before the mark but is written after it (another proxy's log) is at birth."""
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    records = run([probe(), probe()])
    assert check(list(reversed(records)), [], declared) is not None
    assert check(run([probe()], later=[probe()])[::-1], [], declared) is None


def test_the_birth_ends_at_the_smallest_seq_of_the_marks_birth_whatever_the_order_of_the_lines_and_the_proxy_that_wrote_them():
    """A run may join the logs of several proxies, each with its own ``MARK birth``: the one with the smallest ``seq`` ends the birth, even when it is written after the others."""
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    records = [dict(probe(), seq=0), dict(probe(), seq=1), dict(mark(proxy="late"), seq=5), dict(probe(), seq=3), dict(mark(proxy="early"), seq=2), dict(probe(), seq=4)]
    assert judge.birth_boundary(records) == 2 and judge.birth_boundary(records[::-1]) == 2
    found = check(records, [], declared)
    assert found is not None and "2 times" in found.signature and "3 times" not in found.signature and "4 times" not in found.signature
    assert check([dict(probe(), seq=0), dict(mark(proxy="late"), seq=5), dict(probe(), seq=3), dict(mark(proxy="early"), seq=2), dict(probe(), seq=4)], [], declared) is None


def test_another_mark_than_birth_does_not_end_the_birth():
    records = [dict(probe(), seq=0), dict(mark("warm"), seq=1), dict(probe(), seq=2)]
    found = check(records, [], [entry("a-probe", what=PROBE, at_most=1)])
    assert found is not None and "MARK" in found.signature and ON_THE_DOUBLE in found.signature


def test_the_limit_holds_whether_or_not_retail_sent_the_request():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    assert check(run([probe(), probe()]), [probe()], declared) is not None
    assert check(run([probe(), probe()]), [probe(), probe()], declared) is not None


def test_the_limit_needs_no_retail_run_and_a_run_within_it_with_no_retail_is_still_unmeasured():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    over = check(run([probe(), probe()]), None, declared)
    assert over is not None and not over.unmeasured and "2 times" in over.signature
    within = check(run([probe()]), None, declared)
    assert within is not None and within.unmeasured


def test_two_page_connects_to_a_destination_no_entry_limits_pass():
    page = [record(target="the-page.test", form="connect"), record(target="the-page.test", form="connect")]
    assert check(run(page), [record(target="the-page.test", form="connect")], [entry("a-probe", what=PROBE, at_most=1)]) is None
    assert check(run(page), [], [entry("declared-without-a-limit", what={"command": ["CONNECT"], "targets": ["the-page.test"], "ports": [443]})]) is None


def test_a_declared_request_with_no_limit_may_be_sent_twice():
    assert check(run([probe(), probe()]), [], [entry("a-probe", what=PROBE)]) is None


def test_the_limit_is_for_one_destination_and_not_for_the_entry():
    declared = [entry("a-probe", what={"command": ["CONNECT"], "target_kind": ["name"], "targets": ["probe.example", "other-probe.example"], "ports": [443, 80]}, at_most=1)]
    other = record(target="other-probe.example", form="connect")
    twin = record(target="probe.example", port=80, form="connect")
    assert check(run([probe(), other, twin]), [], declared) is None, "three destinations, one each"
    found = check(run([probe(), other, other, twin]), [], declared)
    assert found is not None and "other-probe.example" in found.signature and "ours=1 repeated" in found.signature


def test_each_destination_over_its_limit_has_a_sentence_of_its_own():
    declared = [entry("a-probe", what={"command": ["CONNECT"], "targets": ["probe.example", "other-probe.example"], "ports": [443]}, at_most=1)]
    other = record(target="other-probe.example", form="connect")
    found = check(run([probe(), probe(), probe(), other, other]), [], declared)
    assert found is not None and "3 times" in found.signature and "2 times" in found.signature and "ours=2 repeated" in found.signature


def test_the_smallest_limit_of_the_entries_that_match_is_the_limit():
    declared = [entry("loose", what=PROBE, at_most=3), entry("tight", what=PROBE, at_most=1)]
    found = check(run([probe(), probe()]), [], declared)
    assert found is not None and "at most 1" in found.signature and "loose, tight" in found.signature
    assert check(run([probe(), probe()]), [], [entry("loose", what=PROBE, at_most=3)]) is None


def test_the_datagrams_that_come_back_and_the_end_of_an_association_are_not_counted_against_a_limit():
    udp = {"command": ["UDP"], "target_kind": ["lit4"], "targets": ["192.0.2.1"], "ports": [3478]}
    out = record("UDP", "lit4", "192.0.2.1", 3478, direction="out")
    back = record("UDP", "lit4", "192.0.2.1", 3478, direction="in", outcome="delivered")
    assert check(run([out, back, back]), [], [entry("a-stun", what=udp, at_most=1)]) is None
    assert check(run([out, out]), [], [entry("a-stun", what=udp, at_most=1)]) is not None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the mark of the birth

def test_a_mark_is_not_a_request():
    one = dict(mark(), seq=3)
    assert judge.request_of(one) is None and judge.requests_of([one, dict(one)]) == []
    assert judge.beyond_stock([one], []) == [], "a mark is not beyond stock"
    assert check([one], [], []) is None and check([one], [one], []) is None


def test_a_mark_is_not_counted_against_a_limit_even_when_an_entry_matches_its_command():
    declared = [entry("a-probe", what=PROBE, at_most=1), entry("any-mark", what={"command": ["MARK"]}, at_most=1)]
    records = [dict(mark("warm"), seq=0), dict(mark("warm"), seq=1), dict(probe(), seq=2), dict(mark(), seq=3), dict(mark(), seq=4)]
    assert judge.repeated(records, declared, TOKENS) == []
    assert check(records, [], declared) is None


def test_the_marks_of_the_proxies_are_one_birth_when_each_proxy_writes_its_own_with_the_same_seq():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    first, second = probe(), dict(probe(), proxy="another")
    records = [dict(first, seq=0), dict(second, seq=1), dict(mark(proxy="names-only"), seq=2), dict(mark(proxy="another"), seq=2), dict(first, seq=3)]
    found = check(records, [], declared)
    assert found is not None and "2 times" in found.signature


def test_a_limited_entry_with_no_mark_birth_fails_and_the_message_names_the_double():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    unmarked = [dict(probe(), seq=0)]
    found = check(unmarked, [], declared)
    assert found is not None and found.column == judge.COLUMN and not found.unmeasured, "not a pass"
    text = found.signature
    for wanted in (OURS_RUN, "MARK", "birth", "seq", ON_THE_DOUBLE, "must write 'seq' at the arrival", "at_most_at_birth", "ours=1 birth_unmarked", "tests/gates/proxy_requests_beyond_stock.json"):
        assert wanted in text, "%r is not in the message: %s" % (wanted, text)
    assert "times" not in text and "\u2014" not in text
    assert check([], [], declared) is not None, "no record at all is no mark either"


def test_a_limited_entry_with_no_mark_birth_fails_with_no_retail_run_too_and_is_not_unmeasured():
    found = check([dict(probe(), seq=0)], None, [entry("a-probe", what=PROBE, at_most=1)])
    assert found is not None and not found.unmeasured and "birth_unmarked" in found.signature


def test_a_mark_birth_with_no_whole_seq_is_no_mark():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    for seq in (None, "3", 1.5, True):
        records = [dict(probe(), seq=0), dict(mark(), seq=seq), dict(probe(), seq=1)]
        found = check(records, [], declared)
        assert found is not None and ON_THE_DOUBLE in found.signature, seq


def test_a_request_with_no_whole_seq_fails_and_the_message_names_the_double():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    records = run([probe()])
    for seq in (None, "0", 0.5, True):
        broken = [dict(records[0], seq=seq)] + records[1:]
        found = check(broken, [], declared)
        assert found is not None and not found.unmeasured, seq
        assert ON_THE_DOUBLE in found.signature and "seq" in found.signature and "1 request record" in found.signature, found.signature
    lacking = [{key: value for key, value in records[0].items() if key != "seq"}] + records[1:]
    found = check(lacking, [], declared)
    assert found is not None and ON_THE_DOUBLE in found.signature and "birth_unmarked" in found.signature


def test_the_order_of_the_lines_is_no_fallback_for_a_birth_that_is_not_marked():
    """Two probes written one after the other with no ``seq`` and no mark: the lines say nothing about the birth, so the check does not guess."""
    found = check([probe(), probe()], [], [entry("a-probe", what=PROBE, at_most=1)])
    assert found is not None and ON_THE_DOUBLE in found.signature and "2 times" not in found.signature


def test_an_entry_that_does_not_limit_needs_no_seq_and_no_mark():
    assert check([probe(), probe()], [], [entry("a-probe", what=PROBE)]) is None
    assert check([probe()], [probe()], [entry("a-probe", what=PROBE)]) is None
    undeclared = check([probe()], [], [])
    assert undeclared is not None and "ours=1 undeclared" in undeclared.signature and "birth_unmarked" not in undeclared.signature


def test_an_undeclared_request_and_an_unmarked_birth_are_two_sentences_of_one_difference():
    found = check([dict(record(target="not-declared.example"), seq=0)], [], [entry("a-probe", what=PROBE, at_most=1)])
    assert found is not None and "ours=1 undeclared" in found.signature and "ours=1 birth_unmarked" in found.signature


# ---------------------------------------------------------------------------------------------------------------------------------------------- the row of the matrix

BINARY = "INVPW_BINARY_PATH"


def cell_and_runs(ours_log: List[Dict[str, Any]], retail_log: List[Dict[str, Any]]):
    cell = SimpleNamespace(id=CELL, ref_outcome=SimpleNamespace(id="clipx_socks5-names-only_dual-only"))
    return cell, SimpleNamespace(proxy_log=ours_log), SimpleNamespace(proxy_log=retail_log)


@pytest.fixture
def row_environment(monkeypatch):
    """The binary of ours is the one input the row reads; ``lab_tokens`` is replaced so that no binary and no core is read, and the binary it was asked with is kept."""
    asked: List[Any] = []
    monkeypatch.setenv(BINARY, "a-binary-nobody-opens")
    monkeypatch.setattr(judge, "lab_tokens", lambda firefox_binary=None, core=None: asked.append(firefox_binary) or TOKENS)
    return asked


def judged(ours_log: List[Dict[str, Any]], retail_log: List[Dict[str, Any]]) -> Any:
    cell, ours, outcome_run = cell_and_runs(ours_log, retail_log)
    result = SimpleNamespace(differences=[], reference_problems=[])
    assert judge.verify_requests_declared(cell, ours, outcome_run, None, result) is None
    return result


def test_the_row_appends_one_difference_for_an_undeclared_request(row_environment):
    result = judged(run([record("CONNECT", "name", "not-declared.example", 443)]), run([]))
    assert len(result.differences) == 1
    found = result.differences[0]
    assert found.column == judge.COLUMN and "not-declared.example" in found.signature
    assert "ours-" + CELL in found.signature and "retail-clipx_socks5-names-only_dual-only" in found.signature and "(cell %s)" % CELL in found.signature
    assert row_environment == ["a-binary-nobody-opens"], "the tokens are read with the binary of INVPW_BINARY_PATH"


def test_the_row_appends_nothing_for_a_declared_request(row_environment):
    doh = record("CONNECT", "name", TOKENS["$DOH_HOST"], 443, form="connect")
    assert judged(run([doh]), run([])).differences == []


def test_the_row_appends_nothing_for_what_retail_sent_too(row_environment):
    page = record("CONNECT", "name", "the-page.test", 443, form="connect")
    assert judged(run([page]), [page]).differences == []


def test_the_row_appends_the_difference_of_a_birth_that_is_not_marked(row_environment):
    result = judged([dict(record("CONNECT", "name", TOKENS["$DOH_HOST"], 443, form="connect"), seq=0)], [])
    assert len(result.differences) == 1 and "birth_unmarked" in result.differences[0].signature


@pytest.mark.parametrize("value", [None, ""])
def test_the_row_raises_naming_the_variable_when_the_binary_is_not_given(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(BINARY, raising=False)
    else:
        monkeypatch.setenv(BINARY, value)
    monkeypatch.setattr(judge, "lab_tokens", lambda *a, **k: pytest.fail("the tokens are not read without the binary"))
    cell, ours, outcome_run = cell_and_runs(run([]), [])
    with pytest.raises(RuntimeError, match=BINARY):
        judge.verify_requests_declared(cell, ours, outcome_run, None, SimpleNamespace(differences=[]))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the file

def test_the_declared_file_loads_and_every_entry_has_its_reason_its_source_its_cells_and_the_key_decided_by():
    entries = judge.load_declared()
    assert entries, "the file declares nothing"
    for declared in entries:
        assert "decided_by" in declared and (declared.get("cells") or declared.get("tests")) and declared["why"].strip() and declared["source"].strip(), declared["id"]


def test_an_entry_without_the_key_decided_by_is_refused_naming_the_entry(tmp_path):
    broken = entry("no-decision-key")
    del broken["decided_by"]
    with pytest.raises(ValueError, match="no-decision-key") as refused:
        judge.load_declared(write(tmp_path, [broken]))
    assert "decided_by" in str(refused.value)


def test_an_entry_with_no_cells_is_refused_naming_the_entry(tmp_path):
    with pytest.raises(ValueError, match="no-cells"):
        judge.load_declared(write(tmp_path, [entry("no-cells", cells=[])]))


def proven_by_tests(identifier: str, tests: List[str]) -> Dict[str, Any]:
    """An entry that ``tests`` prove instead of cells."""
    declared = entry(identifier)
    del declared["cells"]
    declared["tests"] = tests
    return declared


DIARY_E2E = "tests/test_the_diary_of_a_session_is_sent_after_it_closes_e2e.py"


def test_an_entry_proven_by_tests_loads(tmp_path):
    named = [DIARY_E2E + "::test_a_proxy_against_the_diary_costs_the_session_nothing_and_the_diary_waits[holds]",
             DIARY_E2E + "::test_the_diary_leaves_by_the_proxy_of_the_launch", "core tests/test_of_the_core.py::test_its_form_alone[a case]"]
    assert judge.load_declared(write(tmp_path, [proven_by_tests("by-tests", named)]))[0]["tests"] == named


@pytest.mark.parametrize("test", [DIARY_E2E + "::test_nobody_wrote", "tests/test_nobody_wrote_e2e.py::test_nobody_wrote",
                                  DIARY_E2E + "::test_a_proxy_against_the_diary_costs_the_session_nothing_and_the_diary_waits[never]",
                                  DIARY_E2E + "::test_the_diary_leaves_by_the_proxy_of_the_launch[holds]"])
def test_an_entry_that_names_a_test_that_does_not_exist_is_refused(tmp_path, test):
    with pytest.raises(ValueError, match="does not exist") as refused:
        judge.load_declared(write(tmp_path, [proven_by_tests("no-such-test", [test])]))
    assert "no-such-test" in str(refused.value)


def test_an_entry_that_names_a_test_no_suite_runs_against_stock_is_refused(tmp_path):
    here = "tests/test_proxy_requests_beyond_stock_judge.py::test_the_same_request_sent_twice_is_one_request"
    with pytest.raises(ValueError, match="stock_firefox") as refused:
        judge.load_declared(write(tmp_path, [proven_by_tests("no-stock", [here])]))
    assert "no-stock" in str(refused.value)


def test_an_entry_with_both_proofs_with_neither_or_with_a_name_of_no_form_is_refused(tmp_path):
    both = proven_by_tests("both-proofs", [DIARY_E2E + "::test_the_diary_leaves_by_the_proxy_of_the_launch"])
    both["cells"] = [CELL]
    neither = entry("neither-proof")
    del neither["cells"]
    for broken in (both, neither, proven_by_tests("no-form", ["core src/invisible_core/tracking.py"]), proven_by_tests("no-list", [])):
        with pytest.raises(ValueError, match=broken["id"]):
            judge.load_declared(write(tmp_path, [broken]))


def test_the_proof_of_the_diary_entry_is_red_when_the_server_is_reached_directly():
    """The entry of the diary is proven by an e2e whose red case no engine at hand produces (a diary sent without the proxy): the server of that test is reached directly by a real request, and the assertion of the e2e fails."""
    import urllib.request

    import test_the_diary_of_a_session_is_sent_after_it_closes_e2e as diary
    from _tracking_server import TrackingServer

    with TrackingServer() as server:
        diary.the_diary_did_not_come_direct(server)
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with contextlib.suppress(urllib.error.HTTPError):
            direct.open(urllib.request.Request(server.url + "/v1/diary", data=b"a diary", method="POST"), timeout=30).close()
        with pytest.raises(AssertionError, match="without the proxy"):
            diary.the_diary_did_not_come_direct(server)


def test_an_entry_with_a_field_the_check_does_not_read_is_refused_naming_the_entry(tmp_path):
    with pytest.raises(ValueError, match="misspelt"):
        judge.load_declared(write(tmp_path, [entry("misspelt", what={"comand": ["CONNECT"]})]))
    with pytest.raises(ValueError, match="bad-kind"):
        judge.load_declared(write(tmp_path, [entry("bad-kind", what={"target_kind": ["literal"]})]))


def test_two_entries_with_the_same_id_are_refused(tmp_path):
    with pytest.raises(ValueError, match="twice"):
        judge.load_declared(write(tmp_path, [entry("same-id"), entry("same-id")]))


def test_an_entry_that_is_not_kebab_case_is_refused(tmp_path):
    with pytest.raises(ValueError, match="Not_Kebab"):
        judge.load_declared(write(tmp_path, [entry("Not_Kebab")]))


@pytest.mark.parametrize("decision", [None, "", "   ", 3])
def test_an_entry_whose_decided_by_is_null_empty_or_not_a_sentence_is_refused_naming_the_entry(tmp_path, decision):
    undecided = entry("undecided")
    undecided["decided_by"] = decision
    with pytest.raises(ValueError, match="undecided") as refused:
        judge.load_declared(write(tmp_path, [undecided]))
    assert "decided_by" in str(refused.value) and "stop sending the request" in str(refused.value) and "rule:" in str(refused.value)


def test_an_entry_with_a_blank_feeds_or_without_is_refused_naming_the_entry(tmp_path):
    for key in ("feeds", "without"):
        broken = entry("blank-" + key)
        broken[key] = "  "
        with pytest.raises(ValueError, match="blank-" + key):
            judge.load_declared(write(tmp_path, [broken]))


def test_an_entry_needs_no_feeds_and_no_without(tmp_path):
    decided = entry("decided", decided_by="a document that allows it")
    del decided["feeds"], decided["without"]
    assert [e["id"] for e in judge.load_declared(write(tmp_path, [decided]))] == ["decided"]


@pytest.mark.parametrize("source", ["a path nobody can open", "wrapper tests/_dualstack_matrix.py:1-2", "src/invisible_core/_geo.py:1-2", ""])
def test_an_entry_whose_source_is_neither_the_core_nor_the_series_is_refused_naming_the_entry(tmp_path, source):
    broken = entry("elsewhere")
    broken["source"] = source
    with pytest.raises(ValueError, match="elsewhere"):
        judge.load_declared(write(tmp_path, [broken]))


@pytest.mark.parametrize("limit", [0, -1, 1.5, "1", True, None])
def test_an_entry_whose_limit_is_not_a_whole_number_of_at_least_one_is_refused_naming_the_entry(tmp_path, limit):
    broken = entry("bad-limit")
    broken["at_most_at_birth"] = limit
    with pytest.raises(ValueError, match="bad-limit"):
        judge.load_declared(write(tmp_path, [broken]))


def _fake_web_cells() -> set:
    """The cells of the fake web behind a double (``fakeweb-<profile>-<double>``), as the e2e names them in ``check_requests_declared``: the profiles and the doubles are the ones the e2e is parametrized with."""
    import test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e as fake_web

    marks = fake_web.test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double.pytestmark
    profiles = next(m.args[1] for m in marks if m.name == "parametrize" and m.args[0] == "profile")
    return {"fakeweb-%s-%s" % (profile, double[0]) for profile in profiles for double in fake_web.DOUBLES}


def test_every_cell_the_declared_file_names_is_a_cell_of_the_catalogue_of_the_matrix():
    """A cell the file names is a cell of the catalogue of the matrix or a cell of the fake web behind a double (``_fake_web_cells``). The cells of the fake web are judged against the CONTROL behind the same double (Playwright's Firefox with the
    resolver settings of ours), NOT against the retail: ``test_the_cells_of_the_fake_web_the_declared_file_names_are_judged_against_the_control_behind_the_same_double`` holds that."""
    catalogue = {c.id for c in matrix.cells_catalogue()} | _fake_web_cells()
    for declared in judge.load_declared():
        unknown = [c for c in declared.get("cells", []) if c not in catalogue]
        assert not unknown, "the entry %s names the cells %s, which are not cells of the catalogue" % (declared["id"], unknown)


def test_the_cells_the_declared_file_names_are_judged_against_retail_through_the_same_proxy():
    judged = {c.id for c in matrix.cells_catalogue() if c.ref_outcome is not None}
    for declared in judge.load_declared():
        in_the_matrix = set(declared.get("cells", [])) - _fake_web_cells()
        assert in_the_matrix <= judged, "the entry %s names cells that have no retail run through the same proxy: %s" % (declared["id"], sorted(in_the_matrix - judged))


def test_the_cells_of_the_fake_web_the_declared_file_names_are_judged_against_the_control_behind_the_same_double():
    """The cells ``fakeweb-<profile>-<double>`` are produced by the e2e of the fake web behind a double (profiles x ``DOUBLES``), and the e2e judges them against the CONTROL behind the same double (Playwright's Firefox with the resolver settings of
    ours: the DoH provider of the test and ``network.trr.mode`` 3), not against a retail run: the run it passes as the other side is named so."""
    import test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e as fake_web

    produced = _fake_web_cells()
    assert produced and all(cell_id.startswith("fakeweb-") for cell_id in produced)
    named = {c for declared in judge.load_declared() for c in declared.get("cells", []) if c.startswith("fakeweb-")}
    assert named, "the file names a cell of the fake web: the entries of the control's requests are proven there"
    assert named <= produced, "the cells of the fake web the file names are not produced by the e2e: %s" % sorted(named - produced)
    source = Path(fake_web.__file__).read_text(encoding="utf-8")
    assert 'cell_id="fakeweb-%s-%s" % (profile, double)' in source, "the e2e names the cell it judges as fakeweb-<profile>-<double>"
    assert "the control (Playwright's Firefox with the resolver settings of ours) behind the same" in source, "the e2e says the other side of the comparison is the control, not a retail run"
    assert "retail_run=\"retail" not in source


@pytest.mark.parametrize("field,empty", [(field, empty) for field in judge.WHAT_KEYS for empty in ([], None, "")], ids=lambda value: repr(value))
def test_an_entry_with_a_field_of_what_that_is_present_and_empty_is_refused_naming_the_entry_and_the_field(tmp_path, field, empty):
    what = {"command": ["CONNECT"], "targets": ["undeclared.example"]}
    what[field] = empty
    with pytest.raises(ValueError, match="empty-field") as refused:
        judge.load_declared(write(tmp_path, [entry("empty-field", what=what)]))
    text = str(refused.value)
    assert "'%s'" % field in text and "present and empty" in text and "take the key out" in text and "rule:" in text, text
    assert ("[null]" in text) is (field in ("form", "auth")), text


def test_a_field_of_what_that_is_present_and_empty_matches_nothing_and_an_absent_one_matches_anything():
    request = {"command": "CONNECT", "form": None, "target_kind": "name", "target": "undeclared.example", "port": 443, "auth": None}
    assert judge.matches({"command": ["CONNECT"]}, request, TOKENS) is True
    for field in judge.WHAT_KEYS:
        assert judge.matches({"command": ["CONNECT"], field: []}, request, TOKENS) is False, field


def test_an_entry_that_uses_a_token_lab_tokens_does_not_define_is_refused_naming_the_entry(tmp_path):
    with pytest.raises(ValueError, match="mistyped-token") as refused:
        judge.load_declared(write(tmp_path, [entry("mistyped-token", what={"command": ["CONNECT"], "targets": ["$ECHO_NAME_V4"], "ports": [443]})]))
    assert "$ECHO_NAME_V4" in str(refused.value) and "lab_tokens" in str(refused.value)
    with pytest.raises(ValueError, match="mistyped-port"):
        judge.load_declared(write(tmp_path, [entry("mistyped-port", what={"command": ["UDP"], "ports": ["$A_PORT"]})]))


def _first_of(value: Any) -> Any:
    return judge._as_list(value)[0]


def test_every_entry_of_the_declared_file_covers_a_request_built_from_its_own_description():
    for declared in judge.load_declared():
        what = copy.deepcopy(declared["what"])
        target = (what.get("targets") or [None])[0]
        port = next((TOKENS[p][0] if p in TOKENS else LAB_PORT if p in judge.LAB_PICKED_PORTS else p for p in what.get("ports") or []), 1)
        built = {"command": what["command"][0] if isinstance(what.get("command"), list) else what.get("command", "CONNECT"), "form": (what.get("form") or [None])[0], "target_kind": (what.get("target_kind") or ["name"])[0],
                 "target": judge._host(_first_of(TOKENS[target]) if isinstance(target, str) and target in TOKENS else target), "port": port}
        assert judge.undeclared([built], [declared], TOKENS, (declared.get("only_in_cells") or [None])[0]) == [], "the entry %s does not cover the request built from its own description: %s" % (declared["id"], built)


def _tokens_of_the_file() -> set:
    used = set()
    for declared in judge.load_declared():
        for item in judge._as_list(declared["what"].get("targets")) + judge._as_list(declared["what"].get("ports")):
            if isinstance(item, str) and item.startswith("$"):
                used.add(item)
    return used


def test_the_tokens_of_the_declared_file_are_the_tokens_lab_tokens_defines_and_the_test_gives():
    assert set(TOKENS) == set(judge.TOKEN_NAMES), "TOKENS of this test and TOKEN_NAMES of the judge must be the same list: %s" % sorted(set(TOKENS) ^ set(judge.TOKEN_NAMES))
    used = _tokens_of_the_file()
    assert used, "the file uses no token: the hosts it declares would be copies"
    assert used <= set(judge.TOKEN_NAMES) | set(judge.LAB_PICKED_PORTS), sorted(used - set(judge.TOKEN_NAMES) - set(judge.LAB_PICKED_PORTS))


def test_no_host_of_the_internet_is_typed_in_the_declared_file():
    for declared in judge.load_declared():
        for target in judge._as_list(declared["what"].get("targets")):
            assert target.startswith("$"), "the entry %s types the target %r: a target is a token that lab_tokens reads from its source" % (declared["id"], target)


class FakeCore:
    """What ``lab_tokens`` reads of a core: the echoes by question and the STUN servers (synthetic hosts, documentation addresses)."""
    _NAME_ECHOES = {"v4": ("https://echo4-a.test", "https://echo4-b.test"), "v6": ("https://echo6-a.test",)}
    _LITERAL_ECHOES = {"v4": ("https://192.0.2.1/cdn-cgi/trace",), "v6": ("https://[2001:db8::1]/cdn-cgi/trace",)}
    DEFAULT_STUN_SERVERS = ("192.0.2.11:3478", "[2001:db8::11]:3479")
    DEFAULT_SERVER = "https://tracking.test"


@pytest.fixture
def families_of_the_fake_core(monkeypatch):
    import _dualstack_services as services

    for host, families in (("echo4-a.test", (4,)), ("echo4-b.test", (4,)), ("echo6-a.test", (6,))):
        monkeypatch.setitem(services.ECHO_DNS_FAMILIES, host, families)


def test_lab_tokens_reads_the_echoes_and_the_stun_servers_of_the_core_by_their_question(families_of_the_fake_core):
    tokens = judge.lab_tokens(core=FakeCore)
    assert tokens["$ECHO_NAMES_V4"] == ["echo4-a.test", "echo4-b.test"] and tokens["$ECHO_NAMES_V6"] == ["echo6-a.test"]
    assert tokens["$ECHO_LITERALS_V4"] == ["192.0.2.1"] and tokens["$ECHO_LITERALS_V6"] == ["2001:db8::1"]
    assert tokens["$CORE_STUN4"] == ["192.0.2.11"] and tokens["$CORE_STUN6"] == ["2001:db8::11"] and tokens["$CORE_STUN_PORTS"] == [3478, 3479]
    assert tokens["$TRACKING_HOST"] == "tracking.test"
    assert set(tokens) == set(judge.TOKEN_NAMES) - BINARY_TOKENS - CELL_TOKENS, "without the binary the counter's host and the hosts of the background services of Mozilla are not tokens, and the tokens of the visit are the cell's"


#: The tokens that need the binary under test (``lab_tokens(firefox_binary)``): the installed core does not resolve them.
BINARY_TOKENS = {"$COUNTER_HOST", "$FIREFOX_CODEC_AND_SETTINGS_HOSTS", "$FIREFOX_MEASURED_BACKGROUND_HOSTS", "$FIREFOX_PORTAL_DETECTION_HOST"}
#: The tokens the CELL gives (``visit_tokens``): neither ``lab_tokens`` nor the installed core resolves them.
CELL_TOKENS = {"$VISITED_SITE_ADDRESSES", "$VISITED_SITE_PORTS"}


def test_the_tokens_the_installed_core_resolves_are_not_empty_for_any_token_the_real_file_uses():
    """``lab_tokens()`` with no binary reads the INSTALLED core; ``$COUNTER_HOST`` and the tokens of the hosts of the background services of Mozilla need the binary (not read here) and ``$STUN_PORT`` is a port the lab picks. A core that gives nothing for a token the file uses is a red: the entry would cover nothing. An
    absent module is a red too, never a skip."""
    tokens = judge.lab_tokens()
    used = _tokens_of_the_file() - BINARY_TOKENS - CELL_TOKENS - set(judge.LAB_PICKED_PORTS)
    assert used, "the file uses no token that the installed core resolves"
    for token in sorted(used):
        assert token in tokens, "the installed core gives no token %s that the file uses" % token
        assert not judge._empty(tokens[token]), "the installed core resolves %s to the empty value %r: take the token out of the entries of the file that use it (and the entry when it is its only target)" % (token, tokens[token])
    entries = [e for e in judge.load_declared() if not (BINARY_TOKENS | CELL_TOKENS) & set(judge._as_list(e["what"].get("targets")) + judge._as_list(e["what"].get("ports")))]
    assert judge.undeclared([], entries, tokens) == []


def test_lab_tokens_reads_the_host_of_the_launch_counter_from_the_binary_under_test(families_of_the_fake_core, monkeypatch):
    import _firefox_background_hosts as background
    import _launch_counter_address as counter

    monkeypatch.setattr(counter, "counter_address", lambda binary: "https://counter.test/a/release/asset.txt")
    monkeypatch.setattr(background, "codec_and_settings_hosts", lambda binary: ["settings.test"])      # the other tokens that need the binary: not read here
    monkeypatch.setattr(background, "measured_background_hosts", lambda binary: ["location.test"])
    monkeypatch.setattr(background, "portal_detection_hosts", lambda binary: ["portal.test"])
    assert judge.lab_tokens("a-binary", core=FakeCore)["$COUNTER_HOST"] == "counter.test"


def test_lab_tokens_reads_the_codec_and_settings_hosts_of_mozilla_from_the_binary_under_test(families_of_the_fake_core, monkeypatch):
    import _firefox_background_hosts as background
    import _launch_counter_address as counter

    asked = []
    monkeypatch.setattr(counter, "counter_address", lambda binary: "https://counter.test/a/release/asset.txt")
    monkeypatch.setattr(background, "codec_and_settings_hosts", lambda binary: asked.append(("codec", binary)) or ["settings.test", "codec.test"])
    monkeypatch.setattr(background, "measured_background_hosts", lambda binary: asked.append(("measured", binary)) or ["location.test", "ads.test"])
    monkeypatch.setattr(background, "portal_detection_hosts", lambda binary: asked.append(("portal", binary)) or ["portal.test"])
    tokens = judge.lab_tokens("a-binary", core=FakeCore)
    assert tokens["$FIREFOX_CODEC_AND_SETTINGS_HOSTS"] == ["settings.test", "codec.test"] and tokens["$FIREFOX_MEASURED_BACKGROUND_HOSTS"] == ["location.test", "ads.test"]
    assert tokens["$FIREFOX_PORTAL_DETECTION_HOST"] == "portal.test", "the host of the portal is one text, as the host of the counter is"
    assert asked == [("codec", "a-binary"), ("measured", "a-binary"), ("portal", "a-binary")]
    assert "$FIREFOX_BACKGROUND_HOSTS" not in judge.TOKEN_NAMES and "$FIREFOX_OTHER_BACKGROUND_HOSTS" not in judge.TOKEN_NAMES, "only the hosts a capture of retail shows are a token"
    assert {"$FIREFOX_CODEC_AND_SETTINGS_HOSTS", "$FIREFOX_MEASURED_BACKGROUND_HOSTS", "$FIREFOX_PORTAL_DETECTION_HOST"} <= set(judge.TOKEN_NAMES)


def test_lab_tokens_refuses_a_portal_pref_that_gives_more_than_one_host(families_of_the_fake_core, monkeypatch):
    import _firefox_background_hosts as background
    import _launch_counter_address as counter

    monkeypatch.setattr(counter, "counter_address", lambda binary: "https://counter.test/a")
    monkeypatch.setattr(background, "codec_and_settings_hosts", lambda binary: ["codec.test"])
    monkeypatch.setattr(background, "measured_background_hosts", lambda binary: ["location.test"])
    monkeypatch.setattr(background, "portal_detection_hosts", lambda binary: ["portal-a.test", "portal-b.test"])
    with pytest.raises(ValueError, match="not one"):
        judge.lab_tokens("a-binary", core=FakeCore)


def test_lab_tokens_refuses_an_echo_host_the_lab_has_no_family_for():
    import _dualstack_services as services

    with pytest.raises(services.UnknownEchoHost):
        judge.lab_tokens(core=FakeCore)


#: ``(token, command, kind, port, the extra fields of the record)``: the requests the file declares, one for each kind of thing it names.
DECLARED_REQUESTS = [
    ("$ECHO_LITERALS_V4", "CONNECT", "lit4", 443, {}),
    ("$ECHO_LITERALS_V6", "CONNECT", "lit6", 443, {}),
    ("$ECHO_NAMES_V4", "CONNECT", "name", 443, {}),
    ("$ECHO_NAMES_V6", "CONNECT", "name", 443, {}),
    ("$ECHO_NAMES_V4", "CONNECT", "name", 80, {"form": "connect"}),
    ("$ECHO_NAMES_V6", "GET", "name", 80, {"form": "absolute"}),
    ("$ECHO_LITERALS_V4", "CONNECT", "lit4", 80, {"form": "connect"}),
    ("$ECHO_LITERALS_V6", "GET", "lit6", 80, {"form": "absolute"}),
    ("$CORE_STUN4", "UDP", "lit4", 3478, {"direction": "out"}),
    ("$CORE_STUN6", "UDP", "lit6", 3478, {"direction": "out"}),
    ("$STUN4", "UDP", "lit4", LAB_PORT, {"direction": "out"}),
    ("$STUN6", "UDP", "lit6", LAB_PORT, {"direction": "out"}),
    ("$DOH_HOST", "CONNECT", "name", 443, {"form": "connect"}),
    ("$DOH_BOOTSTRAP", "CONNECT", "lit4", 443, {"form": "connect"}),
    ("$DOH_BOOTSTRAP", "CONNECT", "name", 443, {}),
    ("$COUNTER_HOST", "CONNECT", "name", 443, {"form": "connect"}),
    ("$FIREFOX_CODEC_AND_SETTINGS_HOSTS", "CONNECT", "name", 443, {"form": "connect"}),
    ("$FIREFOX_MEASURED_BACKGROUND_HOSTS", "CONNECT", "name", 443, {"form": "connect"}),
    ("$FIREFOX_PORTAL_DETECTION_HOST", "GET", "name", 80, {"form": "absolute"}),
    ("$FIREFOX_PORTAL_DETECTION_HOST", "CONNECT", "name", 80, {}),
]
#: The requests of the file that are the exit probes of the core (limited to one at birth).
PROBES = DECLARED_REQUESTS[:8]


def _ids(case) -> str:
    return "%s-%s-%s-%s" % (case[0], case[1], case[2], case[3])


@pytest.mark.parametrize("token,command,kind,port,extra", DECLARED_REQUESTS, ids=[_ids(c) for c in DECLARED_REQUESTS])
def test_the_exit_probes_of_the_core_and_the_requests_of_the_engine_are_declared_in_the_file(token, command, kind, port, extra):
    for target in judge._as_list(TOKENS[token]):
        found = check_file([record(command, kind, target, port, **extra)])
        assert found is None, found.signature if found is not None else ""


@pytest.mark.parametrize("outcome,port", [("ok", 0), ("udp_refused", None)])
def test_a_udp_association_is_declared_whether_the_proxy_accepted_it_or_refused_it(outcome, port):
    """The proxy writes the port of an association it accepted and none for one it refused (``_dualstack_proxies.Proxy._socks5_associate``)."""
    found = check_file([record("UDP_ASSOCIATE", "lit4", None, port, outcome=outcome, atyp=1)])
    assert found is None, found.signature if found is not None else ""


def test_a_request_the_file_does_not_declare_fails_with_the_real_file():
    found = check_file([record("CONNECT", "name", "not-declared.example", 443)])
    assert found is not None and "not-declared.example" in found.signature


def test_a_udp_datagram_to_a_literal_no_token_covers_is_undeclared_with_the_real_file():
    found = check_file([record("UDP", "lit4", "192.0.2.77", 3478, direction="out")])
    assert found is not None and not found.unmeasured and "ours=1 undeclared" in found.signature
    assert "UDP" in found.signature and "192.0.2.77" in found.signature and "port 3478" in found.signature, found.signature


def test_a_udp_datagram_to_a_literal_the_lab_does_not_hold_is_undeclared_and_outside_the_lab_with_the_real_file():
    found = check_file([record("UDP", "lit4", None, 3478, direction="out", outcome="refused_outside_lab")])
    assert found is not None and not found.unmeasured and "ours=1 undeclared" in found.signature
    assert "UDP" in found.signature and "outside the lab" in found.signature, found.signature


EXIT_PROBES = ("exit-probe-ipv4-by-address", "exit-probe-ipv4-by-name", "exit-probe-ipv6-by-address-and-by-name", "exit-probe-port-80-twins")


def test_the_exit_probes_of_the_core_are_limited_to_one_at_birth_and_nothing_else_is():
    limited = {e["id"]: e.get("at_most_at_birth") for e in judge.load_declared() if "at_most_at_birth" in e}
    assert limited == {identifier: 1 for identifier in EXIT_PROBES}, limited


@pytest.mark.parametrize("token,command,kind,port,extra", PROBES, ids=[_ids(c) for c in PROBES])
def test_a_probe_of_the_core_sent_twice_at_birth_fails_with_the_real_file_and_once_passes(token, command, kind, port, extra):
    for target in judge._as_list(TOKENS[token]):
        sent = record(command, kind, target, port, **extra)
        once = check_file([sent])
        twice = check_file([sent, sent], [sent])
        later = check_file([sent], [sent], later=[sent, sent])
        assert once is None, once.signature if once is not None else ""
        assert later is None, "the checks of the exit after the birth are declared and not limited: %s" % (later.signature if later is not None else "")
        assert twice is not None and "2 times" in twice.signature and target in twice.signature


def test_the_page_requests_the_engine_sends_may_repeat_with_the_real_file():
    doh = record("CONNECT", "name", TOKENS["$DOH_HOST"], 443, form="connect")
    counter = record("CONNECT", "name", TOKENS["$COUNTER_HOST"], 443, form="connect")
    assert check_file([doh, doh, counter, counter]) is None


def test_the_declared_file_has_no_entry_without_a_decision():
    entries = judge.load_declared()
    assert entries, "the file declares nothing"
    for declared in entries:
        assert isinstance(declared["decided_by"], str) and declared["decided_by"].strip(), "the entry %s has no decision: it is not declared, it is stopped" % declared["id"]


def test_the_launch_counter_is_declared_with_the_document_that_makes_it_mandatory_in_the_cells_of_names_only():
    counter = [e for e in judge.load_declared() if e["id"] == "launch-counter-get-tunnel"]
    assert len(counter) == 1 and counter[0]["decided_by"], "the launch counter is a request of every launch through the proxy of the user: it is declared, with its decision"
    assert counter[0]["what"] == {"command": ["CONNECT"], "target_kind": ["name"], "targets": ["$COUNTER_HOST"], "ports": [443]}
    assert set(counter[0]["cells"]) == {"socks5-names-only", "http-names-only", "names-only-literal"}


def test_every_source_of_the_declared_file_points_at_the_core_or_at_the_series():
    for declared in judge.load_declared():
        assert declared["source"].startswith(judge.SOURCE_PREFIXES), declared["id"]


def test_an_entry_that_names_the_wrapper_in_its_source_is_accepted_and_one_that_names_something_else_of_it_is_not(tmp_path):
    accepted = entry("from-the-wrapper")
    accepted["source"] = "invisible_playwright src/invisible_playwright/launcher.py:1-2"
    assert [e["id"] for e in judge.load_declared(write(tmp_path, [accepted]))] == ["from-the-wrapper"]
    refused = entry("from-its-tests")
    refused["source"] = "invisible_playwright tests/_dualstack_matrix.py:1-2"
    with pytest.raises(ValueError, match="from-its-tests"):
        judge.load_declared(write(tmp_path, [refused]))


def test_the_old_name_of_the_limit_is_a_key_the_check_does_not_read(tmp_path):
    old = entry("old-limit")
    old["at_most_per_run"] = 1
    with pytest.raises(ValueError, match="old-limit") as refused:
        judge.load_declared(write(tmp_path, [old]))
    assert "at_most_per_run" in str(refused.value)


def test_the_exit_probes_name_where_the_wrapper_repeats_them_and_the_twins_are_at_birth_only():
    by_id = {e["id"]: e for e in judge.load_declared()}
    for identifier in EXIT_PROBES:
        assert "at_most_at_birth" in by_id[identifier] and "at launch" in by_id[identifier]["why"], identifier
    for identifier in EXIT_PROBES[:3]:
        source = by_id[identifier]["source"]
        assert "invisible_playwright src/invisible_playwright/launcher.py:" in source and "_session.py:428-435" in source and "no twin, no UDP" in source, identifier
        assert "at the check of the exit" in by_id[identifier]["why"], identifier
    twins = by_id["exit-probe-port-80-twins"]
    assert "at birth only" in twins["source"] and "never at the check of the exit" in twins["why"] and "launcher.py" not in twins["source"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the auth of a request

def http(target: str = "the-page.test", outcome: str = "ok", **extra: Any) -> Dict[str, Any]:
    """A CONNECT of the form ``connect`` to ``target`` through a proxy of HTTP (``outcome`` ``auth_failed``: the proxy asked for credentials)."""
    return record("CONNECT", "name", target, 443, **dict({"outcome": outcome, "form": "connect", "type": "http"}, **extra))


def denied(target: str = "the-page.test", **extra: Any) -> Dict[str, Any]:
    return http(target, "auth_failed", **extra)


def auths(records: List[Dict[str, Any]]) -> Dict[str, Optional[str]]:
    return {r["target"]: r["auth"] for r in judge.requests_of(records)}


def test_a_request_the_proxy_answered_with_auth_failed_is_challenged_and_one_it_did_not_is_preemptive():
    assert auths([denied("a.test"), http("a.test"), http("b.test"), http("b.test")]) == {"a.test": "challenged", "b.test": "preemptive"}
    assert judge.key_of(judge.requests_of([denied("a.test")])[0])[-1] == "challenged", "auth is part of the key"
    assert judge.key_of(judge.requests_of([denied("a.test"), http("b.test")])[1])[-1] == "preemptive"


def test_a_run_where_the_proxy_asked_no_credentials_gives_no_auth():
    assert auths([http("a.test"), http("a.test"), http("b.test", form="h2")]) == {"a.test": None, "b.test": None}
    assert judge.key_of(judge.requests_of([http("a.test")])[0])[-1] is None


def test_a_socks_request_has_no_auth_whatever_the_run():
    socks = [record("CONNECT", "name", "s.test", 443), record("UDP_ASSOCIATE", "lit4", None, 0), record("AUTH", None, None, None, outcome="auth_failed")]
    found = judge.requests_of([denied("a.test"), http("b.test")] + socks)
    assert {r["command"]: r["auth"] for r in found if r["form"] is None} == {"CONNECT": None, "UDP_ASSOCIATE": None, "AUTH": None}
    assert {r["target"]: r["auth"] for r in found if r["form"] is not None} == {"a.test": "challenged", "b.test": "preemptive"}


def test_a_proxy_that_asked_no_credentials_gives_no_auth_when_another_proxy_of_the_run_did():
    other = http("b.test", proxy="another")
    assert auths([denied("a.test"), http("a.test"), other]) == {"a.test": "challenged", "b.test": None}


def test_the_auth_failed_records_are_not_requests_of_their_own_they_fold_into_the_auth_of_their_key():
    assert len(judge.requests_of([denied(), http(), http(), denied()])) == 1
    assert auths([denied("only-asked.test")]) == {"only-asked.test": "challenged"}, "a request the client never sent again is still a request"
    asked = dict(record("CONNECT", None, None, None, outcome="auth_failed", form="h2", authority="h2.test:443", status=407))
    served = record("CONNECT", "name", "h2.test", 443, form="h2")
    found = judge.requests_of([asked, served])
    assert len(found) == 1 and found[0]["target"] == "h2.test" and found[0]["port"] == 443 and found[0]["auth"] == "challenged", found


def test_the_auth_failed_attempts_are_not_counted_against_the_limit_of_the_birth():
    declared = [entry("a-probe", what=PROBE, at_most=1)]
    assert check(run([probe(outcome="auth_failed"), probe()]), [], declared) is None, "a client that is challenged sends the request again with its credentials"
    found = check(run([probe(outcome="auth_failed"), probe(), probe()]), [], declared)
    assert found is not None and "2 times" in found.signature


def test_an_entry_that_names_auth_covers_only_the_auth_it_names():
    what = {"command": ["CONNECT"], "targets": ["undeclared.example"], "ports": [443]}
    retail = [denied("the-page.test"), http("the-page.test")]
    sent_first = [denied("the-page.test"), http("the-page.test"), http("undeclared.example")]
    sent_again = [denied("the-page.test"), http("the-page.test"), denied("undeclared.example"), http("undeclared.example")]
    for named, covers_preemptive, covers_challenged in ((["preemptive"], True, False), ("challenged", False, True), (["preemptive", "challenged", None], True, True)):
        declared = [entry(what=dict(what, auth=named))]
        assert (check(sent_first, retail, declared) is None) is covers_preemptive, named
        assert (check(sent_again, retail, declared) is None) is covers_challenged, named
    assert check(sent_first, retail, [entry(what=dict(what))]) is None, "an entry that does not name auth covers any"
    assert check([record(form=None)], [], [entry(what=dict(what, auth=["preemptive", None]))]) is None, "a null in the list covers a request with no auth"


@pytest.mark.parametrize("bad", ["secret", ["preemptive", "nobody"], 3])
def test_an_entry_whose_auth_is_not_preemptive_challenged_or_null_is_refused_naming_the_entry(tmp_path, bad):
    with pytest.raises(ValueError, match="bad-auth") as refused:
        judge.load_declared(write(tmp_path, [entry("bad-auth", what={"command": ["CONNECT"], "auth": bad})]))
    assert "auth" in str(refused.value) and "preemptive" in str(refused.value)


def test_an_entry_whose_auth_is_a_value_or_a_list_of_preemptive_challenged_and_null_is_accepted(tmp_path):
    for index, good in enumerate(("preemptive", "challenged", [None], ["preemptive", "challenged", None])):
        assert [e["id"] for e in judge.load_declared(write(tmp_path, [entry("good-auth-%d" % index, what={"command": ["CONNECT"], "auth": good})]))] == ["good-auth-%d" % index]


def test_the_doh_tunnel_sent_preemptive_is_declared_with_the_real_file():
    doh = http(TOKENS["$DOH_HOST"])
    page = [denied("the-page.test"), http("the-page.test")]
    assert check_file(page + [doh], page) is None
    assert check_file(page + [doh, doh], page) is None


def test_only_the_doh_tunnel_names_preemptive_in_the_real_file():
    named = [e["id"] for e in judge.load_declared() if "preemptive" in judge._as_list(e["what"].get("auth"))]
    assert named == ["engine-doh-tunnel"], named
    by_id = {e["id"]: e for e in judge.load_declared()}
    assert "TRRServiceChannel.cpp:464-471" in by_id["engine-doh-tunnel"]["why"] and "SessionRoute.js:127-135 and 179" in by_id["engine-doh-tunnel"]["source"]


def test_a_page_connect_ours_sent_preemptive_where_retail_sent_it_challenged_fails_with_the_real_file():
    other = [denied("the-other-page.test"), http("the-other-page.test")]
    ours = other + [http("the-page.test")]
    retail = other + [denied("the-page.test"), http("the-page.test")]
    found = check_file(ours, retail)
    assert found is not None and not found.unmeasured and "ours=1 undeclared" in found.signature
    assert "the-page.test" in found.signature and "auth preemptive" in found.signature and "the-other-page.test" not in found.signature, found.signature


def test_a_page_connect_both_runs_sent_preemptive_passes_with_the_real_file():
    """The auth cache of retail makes its later requests preemptive too: the same key on both sides."""
    other = [denied("the-other-page.test"), http("the-other-page.test")]
    assert check_file(other + [http("the-page.test")], other + [http("the-page.test")]) is None


def _not_beyond_retail(functions: str) -> str:
    """The decision of an entry that is not a request beyond retail: it says so, that no decision is needed, what retail did and where the measurement and the hosts are written in the repository."""
    return ("not a request beyond retail, so no decision is needed: retail Firefox 159.0.1 sends it through a proxy by name (study capture of 2026-12-19); "
            "the measurement and the hosts are in tests/_firefox_background_hosts.py (%s)" % functions)


def test_the_codec_chain_and_remote_settings_the_control_turns_off_are_declared_as_a_class_read_from_the_binary():
    by_id = {e["id"]: e for e in judge.load_declared()}
    for gone in ("firefox-background-services-the-control-turns-off", "firefox-other-background-services-not-yet-proven"):
        assert gone not in by_id, "%s is not declared: a request no capture of retail shows stays undeclared, and the cell is red on it until it is measured" % gone
    cells = {"fakeweb-p2-socks5-names-only", "fakeweb-p2-http-names-only", "fakeweb-p4-socks5-names-only", "fakeweb-p4-http-names-only"}
    proven = by_id["firefox-codec-and-remote-settings-services-retail-sends"]
    assert proven["what"] == {"command": ["CONNECT"], "target_kind": ["name"], "targets": ["$FIREFOX_CODEC_AND_SETTINGS_HOSTS"], "ports": [443]}
    assert proven["source"].startswith("firefox ") and "_firefox_background_hosts" in proven["source"]
    assert proven["decided_by"] == _not_beyond_retail("codec_and_settings_hosts")
    assert set(proven["cells"]) == cells and cells <= _fake_web_cells()
    assert "measured on retail firefox 159 behind a socks5 proxy" in proven["why"].lower() and "2026-12-19" in proven["why"]
    assert "media.gmp-manager" in proven["source"] and "gmp-sources" in proven["source"] and "AppConstants" in proven["source"]
    assert not [c for c in ("C:\\", "C:/", "D:\\", "/home/") if c in " ".join(str(v) for v in proven.values())], "no path of a PC in a declaration"
    for host in judge._as_list(TOKENS["$FIREFOX_CODEC_AND_SETTINGS_HOSTS"]):
        assert check_file([record("CONNECT", "name", host, 443, form="connect")]) is None, host
        assert check_file([record("CONNECT", "name", host, 80, form="connect")]) is not None, "the codec and remote settings hosts are declared on the port 443 only"
    assert check_file([record("CONNECT", "name", "background-a.test", 443, form="connect")]) is not None, "a background host that no capture shows is not declared"
    assert check_file([record("CONNECT", "name", "not-a-background-host.test", 443, form="connect")]) is not None, "a host that the binary does not carry is not declared"


def test_a_source_of_mozillas_tree_starts_with_firefox_and_a_space_and_nothing_else_of_it_is_accepted(tmp_path):
    accepted = entry("from-mozillas-tree")
    accepted["source"] = "firefox modules/libpref/init/all.js"
    assert [e["id"] for e in judge.load_declared(write(tmp_path, [accepted]))] == ["from-mozillas-tree"]
    assert "firefox " in judge.SOURCE_PREFIXES
    refused = entry("from-a-firefox-like-name")
    refused["source"] = "firefox_other_tree modules/libpref/init/all.js"
    with pytest.raises(ValueError, match="from-a-firefox-like-name") as raised:
        judge.load_declared(write(tmp_path, [refused]))
    assert "firefox " in str(raised.value), "the message names the prefix"


def test_the_line_of_the_fake_web_cell_that_the_judge_cites_is_the_line_of_its_call_to_the_check():
    """``_proxy_requests_beyond_stock`` says where the cell of the fake web calls ``check_requests_declared``: the line it cites is the line of that call in the e2e."""
    import re

    import test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e as fake_web

    cited = re.findall(re.escape(Path(fake_web.__file__).name) + r":(\d+)", Path(judge.__file__).read_text(encoding="utf-8"))
    assert len(cited) == 1, cited
    lines = Path(fake_web.__file__).read_text(encoding="utf-8").splitlines()
    calls = [number for number, line in enumerate(lines, 1) if "beyond.check_requests_declared(" in line]
    assert calls == [int(cited[0])], "the judge cites line %s, the call is at %s" % (cited, calls)


def test_the_background_services_retail_sends_through_a_proxy_are_declared_with_their_ports_and_forms_and_the_portal_never_as_an_http_connect():
    by_id = {e["id"]: e for e in judge.load_declared()}
    cells = {"fakeweb-p2-socks5-names-only", "fakeweb-p2-http-names-only", "fakeweb-p4-socks5-names-only", "fakeweb-p4-http-names-only"}
    measured, portal = by_id["firefox-background-services-retail-sends-through-a-proxy"], by_id["firefox-captive-portal-detection-retail-sends-through-a-proxy"]
    assert measured["decided_by"] == _not_beyond_retail("measured_background_hosts, MEASURED_PREFS")
    assert portal["decided_by"] == _not_beyond_retail("portal_detection_hosts, PORTAL_DETECTION_PREF")
    assert measured["what"] == {"command": ["CONNECT"], "target_kind": ["name"], "targets": ["$FIREFOX_MEASURED_BACKGROUND_HOSTS"], "ports": [443]}
    assert portal["what"] == {"command": ["CONNECT", "GET"], "form": [None, "absolute"], "target_kind": ["name"], "targets": ["$FIREFOX_PORTAL_DETECTION_HOST"], "ports": [80]}
    for declared in (measured, portal):
        assert declared["source"].startswith("firefox ") and "_firefox_background_hosts" in declared["source"]
        assert set(declared["cells"]) == cells and cells <= _fake_web_cells()
        assert "Measured on retail Firefox 159.0.1 behind an HTTP proxy" in declared["why"] and "study capture of 2026-12-19" in declared["why"]
        assert not [c for c in ("C:\\", "C:/", "D:\\", "/home/") if c in " ".join(str(v) for v in declared.values())], "no path of a PC in a declaration"
    for pref in ("browser.region.network.url", "dom.push.serverURL", "toolkit.telemetry.server", "app.normandy.api_url", "extensions.getAddons.get.url"):
        assert pref in measured["source"], pref
    assert "captivedetect.canonicalURL" in portal["source"]
    assert "not declared" in portal["why"].lower() and "the cell stays red" in portal["why"] and "absolute form" in portal["why"]
    for host in judge._as_list(TOKENS["$FIREFOX_MEASURED_BACKGROUND_HOSTS"]):
        assert check_file([record("CONNECT", "name", host, 443, form="connect")]) is None, host
        assert check_file([record("CONNECT", "name", host, 80, form="connect")]) is not None, "the measured services are declared on the port 443 only"
    host = TOKENS["$FIREFOX_PORTAL_DETECTION_HOST"]
    assert check_file([record("GET", "name", host, 80, form="absolute")]) is None, "behind an HTTP proxy retail sends a GET in absolute form to the port 80"
    assert check_file([record("CONNECT", "name", host, 80)]) is None, "behind a SOCKS proxy the command that carries it is a CONNECT, which has no form"
    assert check_file([record("CONNECT", "name", host, 80, form="connect")]) is not None, "a CONNECT of the HTTP protocol to the port 80 is not declared: retail does not send it and the cell stays red"
    assert check_file([record("CONNECT", "name", host, 443, form="connect")]) is not None and check_file([record("GET", "name", host, 8080, form="absolute")]) is not None
    assert check_file([record("GET", "name", "portal-other.test", 80, form="absolute")]) is not None
    assert "connect" not in judge._as_list(portal["what"].get("form")), "the form connect is not in the entry of the portal"


PAGE_CELLS = ("connect-port-80-http-page", "rewrites-headers-page")
REFUSED_CELL = "e2-plain-http-connect-refused"


def _the_page_connect_to_port_80(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The entries that declare a CONNECT in the form connect to port 80 (the request of an http:// page that goes in a tunnel), found by what they say and not by their id."""
    return [e for e in entries if e["what"].get("command") == ["CONNECT"] and e["what"].get("form") == ["connect"] and e["what"].get("ports") == [80]]


def test_the_page_connect_to_port_80_is_declared_with_its_decision_in_the_two_cells_that_read_it_against_retail_and_nowhere_else():
    """The session sets the tunnel flag of an http:// page behind an http or https proxy only where the exit measurement of the core found that the proxy accepts a CONNECT to port 80 (``tunnelFlagFor`` in ``SessionRoute.js``), and sends the request
    in the absolute form, as retail does, anywhere else. The request is beyond retail and decided, so the file declares it, in the two cells that measure it against retail through the same double and no other; the measure of the difference is the known
    differences of those cells, which are red when ours stops sending the CONNECT. stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared."""
    found = _the_page_connect_to_port_80(judge.load_declared())
    assert len(found) == 1, "the file declares no CONNECT of the form connect to port 80 for the page of http:// (or declares it twice): %s" % [e["id"] for e in found]
    declared = found[0]
    assert declared["only_in_cells"] == list(PAGE_CELLS) and set(PAGE_CELLS) <= set(declared["cells"]) and REFUSED_CELL in declared["cells"], declared["cells"]
    assert "must_appear" not in declared, "the CONNECT to port 80 of the exit probes of the core is also beyond the control in these cells, so the page's own cannot be told from it: the known differences of the cells are the measure, stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared."
    assert declared["decided_by"].startswith("project decision of 2026-12-19") and "port 80" in declared["decided_by"] and "absolute" in declared["decided_by"], declared["decided_by"]
    assert declared["source"].startswith("firefox_antidetect_patch ") and "SessionRoute.js" in declared["source"] and "tunnelFlagFor" in declared["source"], declared["source"]
    for word in (REFUSED_CELL, "absolute form", "accepts", "Connection"):
        assert word in declared["why"], word
    assert not re.search(r"C:\\\\|C:/|D:/", " ".join(str(v) for v in declared.values())), "no path of a PC in a declaration"
    known = json.loads((Path(__file__).resolve().parent / "gates" / "dualstack_known_differences.json").read_text(encoding="utf-8"))["differences"]
    for cell_id in PAGE_CELLS:
        assert [k for k in known if k["cell"] == cell_id and k["signature"] == "request.form ours=connect retail=absolute"], "the cell %s measures the difference against retail and declares it (stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared)" % cell_id
    entries = judge.load_declared()
    tunnel, absolute = record("CONNECT", "name", "dual.test", 80, form="connect"), record("GET", "name", "dual.test", 80, form="absolute")
    for cell_id in PAGE_CELLS:
        assert judge.check_requests_declared(run([tunnel]), [absolute], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=TOKENS) is None, cell_id
    for cell_id in (REFUSED_CELL, CELL, None):
        found_red = judge.check_requests_declared(run([tunnel]), [absolute], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=TOKENS)
        assert found_red is not None and "dual.test" in found_red.signature, "the CONNECT to port 80 of a page stays undeclared in %r" % cell_id
    port_443 = judge.check_requests_declared(run([record("CONNECT", "name", "dual.test", 443, form="connect")]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=PAGE_CELLS[0], tokens=TOKENS)
    assert port_443 is not None, "only the port 80 is declared for the page"
    assert judge.check_requests_declared(run([absolute]), [absolute], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=REFUSED_CELL, tokens=TOKENS) is None, "the absolute form is what retail sends: nothing beyond it"


def test_the_row_of_the_captive_portal_does_not_say_that_a_connect_to_port_80_is_declared_nowhere_while_the_page_one_is_declared():
    """The row of the captive portal says what is true: it declares no CONNECT of the form connect (a cell of the fake web stays red if ours sends one to the host of the detection), and it names the entry that declares the CONNECT of a page, in
    its two cells, so that the two sentences of the file do not contradict each other."""
    by_id = {e["id"]: e for e in judge.load_declared()}
    portal = by_id["firefox-captive-portal-detection-retail-sends-through-a-proxy"]
    page = _the_page_connect_to_port_80(list(by_id.values()))
    assert len(page) == 1 and page[0]["id"] in portal["why"], "the row of the portal names the entry that declares the CONNECT to port 80 of a page"
    assert "A CONNECT in the form of the HTTP protocol to port 80 is NOT declared" not in portal["why"], portal["why"]
    assert "the cell stays red" in portal["why"] and "absolute form" in portal["why"]


def test_the_decision_of_an_entry_that_is_not_beyond_retail_says_so_and_where_the_hosts_are_written():
    """The entries of the requests that retail sends through a proxy by name need no decision: their ``decided_by`` says so, what retail did and where the measurement and the hosts are written in the repository (a file and the functions that read the hosts)."""
    import re

    ids = ("firefox-codec-and-remote-settings-services-retail-sends", "firefox-background-services-retail-sends-through-a-proxy", "firefox-captive-portal-detection-retail-sends-through-a-proxy")
    by_id = {e["id"]: e for e in judge.load_declared()}
    for entry_id in ids:
        text = by_id[entry_id]["decided_by"]
        assert text.startswith("not a request beyond retail, so no decision is needed: retail Firefox 159.0.1 sends it through a proxy by name (study capture of 2026-12-19); the measurement and the hosts are in "), text
        place = re.search(r"are in (\S+) \(([^)]*)\)$", text)
        assert place, text
        assert (Path(__file__).resolve().parent.parent / place.group(1)).is_file(), "the place the decision names is a file of the repository: %s" % place.group(1)
        source = (Path(__file__).resolve().parent.parent / place.group(1)).read_text(encoding="utf-8")
        for name in re.split(r", ", place.group(2)):
            assert re.search(r"^(?:def %s\(|%s = )" % (re.escape(name), re.escape(name)), source, re.MULTILINE), "%s is not defined in %s" % (name, place.group(1))


# ---------------------------------------------------------------------------------------------------------------------------------------------- only_in_cells, must_appear and the tokens of the visit

CELL_A, CELL_B, CELL_OTHER = "fakeweb-p2-socks5", "fakeweb-p4-socks5", "fakeweb-p2-http-names-only"
BY_ADDRESS = {"command": ["CONNECT"], "form": [None], "target_kind": ["lit4", "lit6"], "targets": ["$VISITED_SITE_ADDRESSES"], "ports": ["$VISITED_SITE_PORTS"]}


def by_address(port: int = 41001, target: str = "198.51.100.20") -> Dict[str, Any]:
    return record("CONNECT", "lit4", target, port)


def only_here(identifier: str = "only-here", must_appear: bool = False, cells: Optional[List[str]] = None, what: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    declared = entry(identifier, what=what if what is not None else BY_ADDRESS, cells=cells or [CELL_A, CELL_B])
    declared["only_in_cells"] = cells or [CELL_A, CELL_B]
    if must_appear:
        declared["must_appear"] = True
    return declared


def test_an_entry_with_only_in_cells_declares_its_request_in_its_cells_and_in_no_other_cell():
    entries = [only_here()]
    for cell_id in (CELL_A, CELL_B):
        assert check(run([by_address()]), [], entries, cell_id) is None, cell_id
    for cell_id in (CELL_OTHER, "socks5-names-only", None):
        found = check(run([by_address()]), [], entries, cell_id)
        assert found is not None and "198.51.100.20" in found.signature and "undeclared" in found.signature, "the same request in %r stays undeclared and red" % cell_id


def test_an_entry_without_only_in_cells_is_global_as_it_was():
    entries = [entry("global", what={"command": ["CONNECT"], "target_kind": ["name"], "targets": ["undeclared.example"], "ports": [443]})]
    for cell_id in (CELL_A, CELL_OTHER, CELL, None):
        assert check(run([record()]), [], entries, cell_id) is None, cell_id


def test_an_entry_of_another_cell_is_taken_out_before_its_tokens_are_resolved_and_in_its_own_cell_a_missing_token_raises_naming_it():
    without_the_visit = {name: value for name, value in TOKENS.items() if name not in CELL_TOKENS}
    entries = [only_here()]
    assert judge.check_requests_declared(run([]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=CELL_OTHER, tokens=without_the_visit) is None, "a check of another cell needs no token of the visit"
    assert judge.undeclared([], entries, without_the_visit, CELL_OTHER) == []
    for cell_id in (CELL_A, CELL_B):
        with pytest.raises(ValueError, match=r"\$VISITED_SITE_ADDRESSES") as raised:
            judge.check_requests_declared(run([by_address()]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=without_the_visit)
        assert "only-here" in str(raised.value) and "visit_tokens" in str(raised.value)


def test_an_entry_that_must_appear_makes_its_cell_red_when_no_request_beyond_the_control_matches_it():
    entries = [only_here(must_appear=True)]
    assert check(run([by_address(41001), by_address(41002)]), [], entries, CELL_A) is None, "the request is there for each site of the visit"
    gone = check(run([record()]), [], entries, CELL_A)
    assert gone is not None and "did not appear" in gone.signature and "only-here" in gone.signature and CELL_A in gone.signature and "the product changed" in gone.signature and "not_appeared" in gone.signature
    assert "undeclared" in gone.signature, "the other request is still undeclared in the same Difference"
    sent_by_the_control_too = check(run([by_address(41001), by_address(41002)]), [by_address(41001)], entries, CELL_A)
    assert sent_by_the_control_too is not None and "did not appear" in sent_by_the_control_too.signature and "41001" in sent_by_the_control_too.signature, "a request the control sends too is not beyond it: the difference is gone"
    assert check(run([]), [], entries, CELL_OTHER) is None, "a check of another cell does not judge must_appear"
    assert check(run([]), [], [only_here()], CELL_A) is None, "an entry that does not say must_appear may be absent"


def test_a_cell_with_no_control_run_is_unmeasured_and_the_difference_that_must_appear_is_not_judged():
    found = check(run([]), None, [only_here(must_appear=True)], CELL_A)
    assert found is not None and found.unmeasured and "did not appear" not in found.signature


@pytest.mark.parametrize("field,value,why", [("only_in_cells", [], "empty"), ("only_in_cells", "fakeweb-p2-socks5", "not a list"), ("only_in_cells", ["no-such-cell"], "unknown"),
                                             ("only_in_cells", [CELL_A, CELL_A], "twice"), ("only_in_cells", [""], "blank")])
def test_an_only_in_cells_that_is_empty_unknown_or_twice_is_refused_at_load_naming_the_entry_and_the_field(tmp_path, field, value, why):
    broken = only_here("bad-only")
    broken[field] = value
    with pytest.raises(ValueError, match="bad-only") as raised:
        judge.load_declared(write(tmp_path, [broken]))
    assert field in str(raised.value), why


@pytest.mark.parametrize("value", [False, "true", 1, None, [True]])
def test_a_must_appear_that_is_not_true_is_refused_at_load_naming_the_entry_and_the_field(tmp_path, value):
    broken = only_here("bad-appear")
    broken["must_appear"] = value
    with pytest.raises(ValueError, match="bad-appear") as raised:
        judge.load_declared(write(tmp_path, [broken]))
    assert "must_appear" in str(raised.value)


def test_a_must_appear_without_only_in_cells_is_refused_at_load_naming_the_entry_and_the_field(tmp_path):
    broken = entry("appear-everywhere")
    broken["must_appear"] = True
    with pytest.raises(ValueError, match="appear-everywhere") as raised:
        judge.load_declared(write(tmp_path, [broken]))
    assert "must_appear" in str(raised.value) and "only_in_cells" in str(raised.value)


def test_an_entry_with_only_in_cells_of_the_matrix_or_of_the_fake_web_is_accepted(tmp_path):
    accepted = entry("in-the-matrix")
    accepted["only_in_cells"] = [CELL, CELL_A]
    accepted["must_appear"] = True
    assert [e["id"] for e in judge.load_declared(write(tmp_path, [accepted]))] == ["in-the-matrix"]


def test_the_cells_of_the_fake_web_the_judge_knows_are_the_ones_the_e2e_produces():
    assert set(judge.fake_web_cells()) == _fake_web_cells()
    assert set(judge.fake_web_cells()) <= judge.known_cells() and {c.id for c in matrix.cells_catalogue()} <= judge.known_cells()


def test_the_tokens_of_the_visit_are_the_addresses_the_zone_gives_the_sites_and_the_ports_of_their_origins():
    zone = {"t1.test": "127.0.0.1", "t2.test": "127.0.0.1", "t3.test": "198.51.100.30"}
    tokens = judge.visit_tokens(["http://t1.test:41001", "http://t2.test:41002"], zone.get)
    assert tokens == {"$VISITED_SITE_ADDRESSES": ["127.0.0.1"], "$VISITED_SITE_PORTS": [41001, 41002], "visited_sites_by_port": {41001: "t1.test", 41002: "t2.test"}}
    assert judge.visit_tokens(["http://t3.test:41003", "http://t1.test:41001"], zone.get)["$VISITED_SITE_ADDRESSES"] == ["127.0.0.1", "198.51.100.30"]
    assert set(tokens) - {"visited_sites_by_port"} == CELL_TOKENS and CELL_TOKENS <= set(judge.TOKEN_NAMES), "the third key is no token"
    with pytest.raises(ValueError, match="t9.test"):
        judge.visit_tokens(["http://t9.test:41001"], zone.get)
    with pytest.raises(ValueError, match="no host or no port"):
        judge.visit_tokens(["http://t1.test"], zone.get)


def test_the_request_by_address_to_the_visited_sites_is_declared_in_the_real_file_for_its_two_cells_only_and_must_appear():
    declared = next(e for e in judge.load_declared() if e["id"] == "socks5-connect-by-address-to-the-visited-sites")
    assert declared["only_in_cells"] == [CELL_A, CELL_B] and declared["cells"] == [CELL_A, CELL_B] and declared["must_appear"] is True
    assert declared["what"] == BY_ADDRESS
    assert all(isinstance(t, str) and t.startswith("$") for t in declared["what"]["targets"] + declared["what"]["ports"]), "no literal address or port in the entry: tokens only"
    assert declared["source"].startswith("firefox_antidetect_patch network/route/src/netwerk/base/StealthRoute.cpp") and "StealthRouteFor" in declared["source"] and "mNameToProxy" in declared["source"]
    assert declared["decided_by"].startswith("project decision of 2026-12-18: ") and declared["decided_by"].endswith("; the behaviour is written in network/route/FEATURE.md of the series, section \"What it does\"")
    assert "never per destination" in declared["decided_by"] and "lines" not in declared["decided_by"], "the decision is told in a sentence and the file of the series is named by its section, with no line number"
    assert not re.search(r"C:\\\\|C:/", " ".join(str(v) for v in declared.values()), re.IGNORECASE)
    entries = judge.load_declared()
    for cell_id in (CELL_A, CELL_B):
        assert judge.check_requests_declared(run([by_address(41001), by_address(41002)]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=TOKENS) is None
        gone = judge.check_requests_declared(run([]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=TOKENS)
        assert gone is not None and "the request the entry socks5-connect-by-address-to-the-visited-sites declares did not appear" in gone.signature
    for cell_id in (CELL_OTHER, "fakeweb-p4-socks5-names-only", "socks5-names-only"):
        found = judge.check_requests_declared(run([by_address(41001)]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=TOKENS)
        assert found is not None and "198.51.100.20" in found.signature, "the same request in %s stays undeclared" % cell_id
    elsewhere = judge.check_requests_declared(run([by_address(41009)]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=CELL_A, tokens=TOKENS)
    assert elsewhere is not None and "41009" in elsewhere.signature, "a port that is not a port of the visit is not declared"
    assert judge.check_requests_declared(run([by_address(41001, "203.0.113.5")]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=CELL_A, tokens=TOKENS) is not None, "an address the zone does not give a site is not declared"


VISIT = dict(TOKENS, visited_sites_by_port={41001: "t1.test", 41002: "t2.test"})


def judged_visit(ours, cell_id: str = CELL_A, entries: Optional[List[Dict[str, Any]]] = None):
    return judge.check_requests_declared(run(ours), [], [only_here(must_appear=True)] if entries is None else entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=cell_id, tokens=VISIT)


def test_a_difference_that_must_appear_must_appear_for_each_site_of_the_visit():
    assert judged_visit([by_address(41001), by_address(41002)]) is None
    by_name_for_the_other = judged_visit([by_address(41001), record("CONNECT", "name", "t2.test", 41002)])
    assert by_name_for_the_other is not None and "did not appear" in by_name_for_the_other.signature, "one site by address and the other by name: the road changed for a destination"
    assert "port 41002 (the site t2.test)" in by_name_for_the_other.signature and "41001 (" not in by_name_for_the_other.signature.split("did not appear", 1)[1].split("(the run", 1)[0]
    nothing_for_the_other = judged_visit([by_address(41002)])
    assert nothing_for_the_other is not None and "port 41001 (the site t1.test)" in nothing_for_the_other.signature
    both_missing = judged_visit([])
    assert both_missing is not None and "ports 41001 (the site t1.test), 41002 (the site t2.test)" in both_missing.signature
    assert "the product changed" in both_missing.signature and CELL_A in both_missing.signature


def test_the_sentence_names_the_ports_without_the_sites_when_the_cell_gave_none():
    found = judge.check_requests_declared(run([by_address(41001)]), [], [only_here(must_appear=True)], run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=CELL_A, tokens=TOKENS)
    assert found is not None and "for the port 41002 (the run" in found.signature and "the site" not in found.signature.split("did not appear", 1)[1].split("(the run", 1)[0]


def test_a_request_by_address_to_the_address_of_a_site_at_the_port_of_the_other_is_the_limit_the_docstring_says():
    """Addresses and ports are two independent sets: with one address for the two sites a request for each port matches. The docstring says it, and says the tokens become pairs if the zone ever gives a site more than one address."""
    assert judged_visit([by_address(41001, "198.51.100.20"), by_address(41002, "198.51.100.20")]) is None
    text = " ".join(judge.__doc__.split())
    assert "the addresses and the ports of a visit are two independent sets" in text and "the tokens become pairs (address, port)" in text


def test_a_must_appear_with_a_port_the_lab_picks_is_satisfied_by_one_request_that_matches():
    picked = {"command": ["UDP"], "target_kind": ["lit4"], "targets": ["$STUN4"], "ports": ["$STUN_PORT"]}
    entries = [only_here("picked", must_appear=True, what=picked)]
    assert judge.check_requests_declared(run([record("UDP", "lit4", TOKENS["$STUN4"], LAB_PORT, direction="out")]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=CELL_A, tokens=VISIT) is None
    gone = judge.check_requests_declared(run([]), [], entries, run=OURS_RUN, retail_run=RETAIL_RUN, cell_id=CELL_A, tokens=VISIT)
    assert gone is not None and "did not appear in the cell %s (the run" % CELL_A in gone.signature


def test_a_must_appear_without_ports_in_what_is_refused_at_load_naming_the_entry_and_the_field(tmp_path):
    broken = only_here("no-ports", must_appear=True, what={"command": ["CONNECT"], "target_kind": ["lit4"], "targets": ["$VISITED_SITE_ADDRESSES"]})
    with pytest.raises(ValueError, match="no-ports") as raised:
        judge.load_declared(write(tmp_path, [broken]))
    assert "must_appear" in str(raised.value) and "ports" in str(raised.value)
    fine = only_here("with-ports", must_appear=True)
    assert [e["id"] for e in judge.load_declared(write(tmp_path, [fine]))] == ["with-ports"]

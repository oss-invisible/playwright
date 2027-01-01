"""The rule of each class of the lab's proxies is read in the log of its double (``rule_fired`` of the modules ``_proxy_class_*`` that have it), and the legs that do not send the request of the rule are declared.

A module of a class has ``rule_fired(cell, leg, records)``: None when the rule of the class fired in that leg (``ours`` or ``retail``), else the text of what is missing; and ``LEGS_WITHOUT_THE_REQUEST``, ``{cell id: {leg: reason}}``, for the
cells where a leg by construction does not send the request on which the rule fires. The records here are written by ``Proxy._record`` itself (the function of ``_dualstack_proxies``, with the configuration of a proxy of the road), so a
field of the record that the rule reads is a field the double writes. For each module: a case where the rule fired and one where it did not, for each leg the cell owes; for a declared leg, a case that shows the records of that leg
do not hold the request; and the coherence of the declarations (every key is a cell of the module, and every class of the module has a cell where the leg of ours is owed).

Nothing here runs a proxy, sleeps or reads a clock.
"""
from __future__ import annotations

import types
from typing import Any, Dict, List

import pytest

import _dualstack_proxies as px
import _proxy_class_exit_rotates as rotates
import _proxy_class_http454 as h454
import _proxy_class_no_v6_exit as nov6
import _proxy_class_port_80 as port80
import _proxy_class_several_addresses as several
import _proxy_class_udp_associate as udp
import _proxy_classes as pc

pytestmark = pytest.mark.unit

MODULES = [udp, rotates, nov6, several, h454, port80]
LEGS = ("ours", "retail")


def written(config: px.ProxyConfig, command: str, outcome: str, **fields: Any) -> Dict[str, Any]:
    """The record ``Proxy._record`` writes for ``command`` and ``outcome`` on a proxy with ``config``: the function of the proxy itself, called on a stand-in that has what it reads (the configuration and the log)."""
    out: List[Dict[str, Any]] = []
    px.Proxy._record(types.SimpleNamespace(log=out.append, config=config), command, outcome, **fields)
    return out[0]


def config(kind: str, klass: str, udp_mode: str = px.UDP_BOTH, names_only: bool = False) -> px.ProxyConfig:
    return px.ProxyConfig("lab-proxy", kind, "127.0.0.1", udp=udp_mode, klass=klass, names_only=names_only)


def cell_of(module: Any, cell_id: str) -> Any:
    found = [c for c in module.cells() if c.id == cell_id]
    assert len(found) == 1, "the module %s has one cell %s" % (module.__name__, cell_id)
    return found[0]


def missing(module: Any, cell_id: str, leg: str, records: List[Dict[str, Any]]) -> Any:
    return module.rule_fired(cell_of(module, cell_id), leg, records)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the coherence of the declarations

@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_every_declared_leg_is_a_cell_of_the_module_and_has_its_reason(module):
    ids = {c.id for c in module.cells()}
    for table in ("LEGS_WITHOUT_THE_REQUEST", "LEGS_NOT_OWED"):
        declared = getattr(module, table, {})
        assert set(declared) <= ids, "a key of %s that is no cell of cells(): %s" % (table, sorted(set(declared) - ids))
        for cell_id, legs in declared.items():
            assert legs and set(legs) <= set(LEGS), (cell_id, legs)
            for leg, reason in legs.items():
                assert isinstance(reason, str) and reason.strip(), "the leg %s of %s has no reason" % (leg, cell_id)


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_the_leg_of_ours_is_owed_on_a_cell_of_every_class_of_the_module(module):
    classes = pc.modules()[module.__name__]
    cells = module.cells()
    for klass in classes:
        owed = [c.id for c in cells if c.road.klass == klass and "ours" not in getattr(module, "LEGS_WITHOUT_THE_REQUEST", {}).get(c.id, {}) and "ours" not in getattr(module, "LEGS_NOT_OWED", {}).get(c.id, {})]
        assert owed, "no cell of %s where the leg of ours is owed (%s)" % (klass, module.__name__)


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_a_leg_that_is_not_ours_or_retail_is_refused(module):
    with pytest.raises(ValueError):
        module.rule_fired(module.cells()[0], "both", [])


# ---------------------------------------------------------------------------------------------------------------------------------------------- the UDP ASSOCIATE (two classes)

REFUSED_CELLS = (udp.CELL_IDS[udp.REFUSES], udp.NAMES_ONLY_CELL_IDS[udp.REFUSES])
SILENT_CELLS = (udp.CELL_IDS[udp.SILENT], udp.NAMES_ONLY_CELL_IDS[udp.SILENT])


@pytest.mark.parametrize("cell_id", REFUSED_CELLS)
def test_the_refusal_of_the_associate_is_read_from_the_reply_the_class_gave(cell_id):
    c = config(px.SOCKS5, udp.REFUSES, px.UDP_NONE)
    refused = written(c, "UDP_ASSOCIATE", px.UDP_REFUSED, kind=px.KIND_LIT4, atyp=px.ATYP_V4, code=udp.REFUSED_REPLY, seq=1)
    served = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, atyp=px.ATYP_NAME, family=4, seq=2)
    assert missing(udp, cell_id, "ours", [served, refused]) is None
    # the refusal of the mode ``none`` carries no code, and a refusal with another reply is not the class's
    by_mode = written(c, "UDP_ASSOCIATE", px.UDP_REFUSED, kind=px.KIND_LIT4, atyp=px.ATYP_V4, seq=1)
    other = written(c, "UDP_ASSOCIATE", px.UDP_REFUSED, kind=px.KIND_LIT4, atyp=px.ATYP_V4, code=7, seq=1)
    for records in ([served], [served, by_mode], [other]):
        assert "reply %d" % udp.REFUSED_REPLY in missing(udp, cell_id, "ours", records)


@pytest.mark.parametrize("cell_id", SILENT_CELLS)
def test_the_silence_of_the_relay_is_read_from_the_datagram_the_class_dropped(cell_id):
    c = config(px.SOCKS5, udp.SILENT, px.UDP_BOTH)
    accepted = written(c, "UDP_ASSOCIATE", px.OK, kind=px.KIND_LIT4, atyp=px.ATYP_V4, port=0, seq=1)
    dropped = written(c, "UDP", px.DROPPED_CLASS, kind=px.KIND_LIT4, target="198.51.100.9", port=3478, atyp=px.ATYP_V4, direction="out", size=20)
    forwarded = written(c, "UDP", px.FORWARDED, kind=px.KIND_LIT4, target="198.51.100.9", port=3478, atyp=px.ATYP_V4, family=4, direction="out", size=20)
    assert missing(udp, cell_id, "ours", [accepted, dropped]) is None
    for records in ([], [accepted], [accepted, forwarded]):
        assert px.DROPPED_CLASS in missing(udp, cell_id, "ours", records)


@pytest.mark.parametrize("cell_id", REFUSED_CELLS + SILENT_CELLS)
def test_retail_is_declared_without_the_associate_and_its_records_hold_none(cell_id):
    assert "retail" in udp.LEGS_WITHOUT_THE_REQUEST[cell_id] and "ours" not in udp.LEGS_WITHOUT_THE_REQUEST[cell_id]
    klass = cell_of(udp, cell_id).road.klass
    c = config(px.SOCKS5, klass, px.UDP_NONE if klass == udp.REFUSES else px.UDP_BOTH)
    page = [written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, atyp=px.ATYP_NAME, family=4, seq=1)]
    assert missing(udp, cell_id, "retail", page) is not None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the exit that changes (two classes)

EVERY_CELLS = ("exit-rotates-http", "exit-rotates-https", "exit-rotates-socks5")
INSIDE_CELLS = ("exit-changes-in-session-http", "exit-changes-in-session-socks5")


def opened(c: px.ProxyConfig, target: Any, port: int = 443, exit: Any = None) -> Dict[str, Any]:
    """The record of a connection the proxy opened, with the exit it was assigned (``exit``, the field ``rotates.EXIT_FIELD``) when the case gives one."""
    extra = {} if exit is None else {rotates.EXIT_FIELD: exit}
    return written(c, "CONNECT", px.OK, kind=px.KIND_NAME if target else px.KIND_LIT4, target=target, port=port, family=4, seq=1, **extra)


EXIT_A, EXIT_B = rotates.lab.PROXY_EXITS4[0], rotates.lab.PROXY_EXITS4[1]


@pytest.mark.parametrize("leg", LEGS)
@pytest.mark.parametrize("cell_id", EVERY_CELLS)
def test_the_rotation_of_the_exit_is_read_from_the_second_connection_the_proxy_opened(cell_id, leg):
    c = config(px.HTTP, rotates.EVERY_CONNECTION)
    failed = written(c, "CONNECT", px.CONNECT_FAILED, kind=px.KIND_NAME, target="dual.test", port=443, family=None, seq=3, **{rotates.EXIT_FIELD: EXIT_B})
    udp_associate = written(c, "UDP_ASSOCIATE", px.OK, kind=px.KIND_LIT4, atyp=px.ATYP_V4, port=0, seq=4)
    assert missing(rotates, cell_id, leg, [opened(c, "a.test", exit=EXIT_A), opened(c, "b.test", exit=EXIT_B)]) is None
    # one connection opened, a connection that failed and a UDP association are no second connection
    assert "two" in missing(rotates, cell_id, leg, [opened(c, "a.test", exit=EXIT_A), failed, udp_associate])
    assert "0 connections" in missing(rotates, cell_id, leg, [])


@pytest.mark.parametrize("leg", LEGS)
@pytest.mark.parametrize("cell_id", EVERY_CELLS)
def test_two_connections_from_the_same_exit_are_no_rotation_of_the_exit(cell_id, leg):
    c = config(px.HTTP, rotates.EVERY_CONNECTION)
    # two connections opened, both from the first exit; two that name no exit; one that names one and one that names none
    for records in ([opened(c, "a.test", exit=EXIT_A), opened(c, "b.test", exit=EXIT_A)], [opened(c, "a.test"), opened(c, "b.test")], [opened(c, "a.test", exit=EXIT_A), opened(c, "b.test")]):
        assert "two different exits" in missing(rotates, cell_id, leg, records)
    assert "1 distinct exit(s)" in missing(rotates, cell_id, leg, [opened(c, "a.test", exit=EXIT_A), opened(c, "b.test", exit=EXIT_A)])


@pytest.mark.parametrize("leg", LEGS)
@pytest.mark.parametrize("cell_id", EVERY_CELLS)
def test_connections_from_two_different_exits_are_a_rotation_of_the_exit(cell_id, leg):
    c = config(px.HTTP, rotates.EVERY_CONNECTION)
    # the two exits need not be the first two, nor follow one another
    assert missing(rotates, cell_id, leg, [opened(c, "a.test", exit=EXIT_B), opened(c, "b.test", exit=EXIT_B), opened(c, "c.test", exit=EXIT_A)]) is None


def test_the_record_of_a_connection_the_proxy_opened_carries_the_exit_it_was_assigned():
    """The proxy itself (not started: no socket opens), through the log it was given: the exit ``exit_source`` assigned is written in the record of the connection, once, and only in the record of a dial."""
    out: List[Dict[str, Any]] = []
    proxy = rotates.PROXY(config(px.HTTP, rotates.EVERY_CONNECTION), lambda name: [(4, "127.0.0.1")], out.append)
    try:
        first = proxy.exit_source(4, "198.51.100.9", 443)
        proxy._record_dial("CONNECT", px.Dial(px.KIND_NAME, "a.test", px.OK), 443)
        second = proxy.exit_source(4, "198.51.100.9", 443)
        proxy._record_dial("CONNECT", px.Dial(px.KIND_NAME, "b.test", px.OK), 443)
        proxy._record_dial("CONNECT", px.Dial(px.KIND_NAME, "c.test", px.OK), 443)      # no exit_source before this record: it carries none
    finally:
        proxy.stop()
    assert first != second
    assert [r.get(rotates.EXIT_FIELD) for r in out] == [first, second, None]


@pytest.mark.parametrize("leg", LEGS)
@pytest.mark.parametrize("cell_id", INSIDE_CELLS)
def test_the_change_of_the_exit_in_a_session_is_read_from_a_second_connection_to_the_same_destination(cell_id, leg):
    c = config(px.SOCKS5, rotates.INSIDE_SESSION)
    assert missing(rotates, cell_id, leg, [opened(c, "a.test"), opened(c, "b.test"), opened(c, "a.test")]) is None
    # two destinations once each, the same name at another port, and an address outside the lab (the record hides it) are no second connection to a destination
    assert missing(rotates, cell_id, leg, [opened(c, "a.test"), opened(c, "b.test")]) is not None
    assert missing(rotates, cell_id, leg, [opened(c, "a.test", 443), opened(c, "a.test", 80)]) is not None
    assert missing(rotates, cell_id, leg, [opened(c, None), opened(c, None)]) is not None


def test_both_legs_of_the_exit_cells_are_owed():
    assert rotates.LEGS_WITHOUT_THE_REQUEST == {}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the exit with no IPv6

@pytest.mark.parametrize("leg", LEGS)
@pytest.mark.parametrize("ingress, kind", [("socks5", px.SOCKS5), ("http", px.HTTP)])
def test_the_answer_of_the_class_to_an_ipv6_destination_is_read_from_its_code_and_wait(ingress, kind, leg):
    cell_id = "no-v6-exit-%s-v6-destinations" % ingress
    c = config(kind, nov6.CLASS_ID)
    code, after = nov6.ADDRESS_REPLY[kind]
    name_code, name_after = nov6.NAME_REPLY[kind]
    for answer in (written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_LIT6, target=None, port=443, code=code, delay_ms=after, order=1, seq=1),
                   written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_NAME, target="v6only.test", port=443, code=name_code, delay_ms=name_after, order=1, seq=1)):
        assert missing(nov6, cell_id, leg, [answer]) is None
    served = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, family=4, seq=1)
    wrong_wait = written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_LIT6, target=None, port=443, code=code, delay_ms=after + 1, order=1, seq=1)
    # the table of the literal is not the table of the name
    swapped = written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_NAME, target="v6only.test", port=443, code=code, delay_ms=after, order=1, seq=1)
    for records in ([], [served], [wrong_wait], [swapped]):
        assert missing(nov6, cell_id, leg, records) is not None


@pytest.mark.parametrize("ingress, kind", [("socks5", px.SOCKS5), ("http", px.HTTP)])
def test_retail_of_the_dual_name_cells_of_the_exit_with_no_ipv6_is_declared_and_its_records_hold_no_ipv6_destination(ingress, kind):
    cell_id = "no-v6-exit-%s" % ingress
    assert set(nov6.LEGS_WITHOUT_THE_REQUEST) == {"no-v6-exit-socks5", "no-v6-exit-http"}
    assert all(set(legs) == {"retail"} for legs in nov6.LEGS_WITHOUT_THE_REQUEST.values())
    c = config(kind, nov6.CLASS_ID)
    page = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, family=4, seq=1)
    assert missing(nov6, cell_id, "retail", [page]) is not None
    # and the cells of the IPv6 destinations are owed on both legs
    assert "no-v6-exit-%s-v6-destinations" % ingress not in nov6.LEGS_WITHOUT_THE_REQUEST


@pytest.mark.parametrize("ingress, kind", [("socks5", px.SOCKS5), ("http", px.HTTP)])
def test_the_names_that_firefox_asks_for_itself_and_the_double_answers_are_not_the_rule_of_the_exit_with_no_ipv6(ingress, kind):
    """Run 50514651613, ``proxies-px-log`` of the road of the class (job 155866680534, pair 2, socks5; job 155866680576, pair 3, http): the leg of retail of the cell of the dual name holds the reply of the class (socks5: 4 after 1156
    ms; http: 400 after 335 ms, ``scripted_reply``, target_kind name, port 443) for ``location.services.mozilla.com``, ``ads.mozilla.org`` and ``push.services.mozilla.com``, names of Firefox's own that the lab does not have, and
    no request of the page but ``dual.test``: the declaration of that leg was true and ``rule_fired`` read a reply that is not the rule. The same reply to an IPv6-only name of the lab (an echo name of the core) is the rule."""
    cell_id = "no-v6-exit-%s" % ingress
    c = config(kind, nov6.CLASS_ID)
    code, after = nov6.NAME_REPLY[kind]
    page = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, family=4, seq=1)
    own = [written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_NAME, target=name, port=443, code=code, delay_ms=after, order=n, seq=n + 1)
           for n, name in enumerate(("location.services.mozilla.com", "ads.mozilla.org", "push.services.mozilla.com"), 1)]
    echo = written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_NAME, target="api6.ipify.org", port=443, code=code, delay_ms=after, order=4, seq=5)
    assert missing(nov6, cell_id, "retail", [page] + own) is not None
    assert missing(nov6, cell_id, "ours", [page] + own + [echo]) is None
    assert nov6.ipv6_only_names() >= {"v6only.test", "api6.ipify.org", "ipv6.icanhazip.com"} and not nov6.ipv6_only_names() & {"dual.test", "api.ipify.org", "location.services.mozilla.com"}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the gateway with several addresses

def test_the_hold_of_the_gateway_is_read_from_the_connect_it_held():
    c = config(px.SOCKS5, several.KLASS, px.UDP_NONE, names_only=True)
    held = written(c, "CONNECT", px.HELD, kind=px.KIND_NAME, target="v6only.test", port=443, atyp=px.ATYP_NAME, order=2, seq=2)
    served = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, atyp=px.ATYP_NAME, family=4, seq=1)
    refused = written(c, "CONNECT", px.LITERAL_REFUSED, kind=px.KIND_LIT6, target=None, port=443, atyp=px.ATYP_V6, seq=3)
    assert missing(several, several.CELL_ID, "ours", [served, held]) is None
    for records in ([], [served], [served, refused]):
        assert px.HELD in missing(several, several.CELL_ID, "ours", records)


def test_retail_of_the_gateway_cell_is_declared_and_its_records_hold_no_held_connect():
    assert set(several.LEGS_WITHOUT_THE_REQUEST) == {several.CELL_ID} and set(several.LEGS_WITHOUT_THE_REQUEST[several.CELL_ID]) == {"retail"}
    c = config(px.SOCKS5, several.KLASS, px.UDP_NONE, names_only=True)
    page = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, atyp=px.ATYP_NAME, family=4, seq=1)
    assert missing(several, several.CELL_ID, "retail", [page]) is not None


def test_the_names_that_firefox_asks_for_itself_and_the_gateway_holds_are_not_its_rule():
    """Run 50514651613, ``proxies-px-log`` of the road of the class (job 155866680576, pair 3, part 6): the leg of retail of the cell holds (``held``) the CONNECT to ``location.services.mozilla.com``, ``ads.mozilla.org``,
    ``push.services.mozilla.com`` and ``incoming.telemetry.mozilla.org``, names of Firefox's own that the lab does not have, and sends no other request than the page: the declaration of that leg is true and ``rule_fired`` read a
    hold that is not the rule. The hold of an echo name that has only IPv6 (the leg of ours of the same run, ``api6.ipify.org`` and ``ipv6.icanhazip.com``) and of an IPv6 literal is the rule."""
    c = config(px.SOCKS5, several.KLASS, px.UDP_NONE, names_only=True)
    page = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, atyp=px.ATYP_NAME, family=4, seq=1)
    own = [written(c, "CONNECT", px.HELD, kind=px.KIND_NAME, target=name, port=443, atyp=px.ATYP_NAME, order=n, seq=n + 1)
           for n, name in enumerate(("location.services.mozilla.com", "ads.mozilla.org", "push.services.mozilla.com", "incoming.telemetry.mozilla.org"), 1)]
    assert px.HELD in missing(several, several.CELL_ID, "retail", [page] + own)
    for name in ("api6.ipify.org", "ipv6.icanhazip.com"):
        assert missing(several, several.CELL_ID, "ours", [page] + own + [written(c, "CONNECT", px.HELD, kind=px.KIND_NAME, target=name, port=443, atyp=px.ATYP_NAME, order=5, seq=6)]) is None
    assert missing(several, several.CELL_ID, "ours", [page, written(c, "CONNECT", px.HELD, kind=px.KIND_LIT6, target="2606:4700:4700::1111", port=443, atyp=px.ATYP_V6, order=5, seq=6)]) is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the 454 to an IPv6 literal

def test_the_454_is_read_from_the_connect_to_an_ipv6_literal_it_answered():
    c = config(px.HTTP, h454.KLASS, names_only=False)
    literal = written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_LIT6, target=px.lab.SITE6, port=443, code=h454.REPLY_STATUS, delay_ms=h454.REPLY_AFTER_MS, order=1, form="connect", seq=1)
    served = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, family=6, form="connect", seq=2)
    served_literal = written(c, "CONNECT", px.OK, kind=px.KIND_LIT4, target="198.51.100.9", port=443, family=4, form="connect", seq=3)
    other_status = written(c, "CONNECT", px.SCRIPTED_REPLY, kind=px.KIND_LIT6, target=px.lab.SITE6, port=443, code=502, delay_ms=h454.REPLY_AFTER_MS, order=1, form="connect", seq=1)
    assert missing(h454, h454.CELL_ID, "ours", [served, literal]) is None
    for records in ([], [served, served_literal], [other_status]):
        assert "454" in missing(h454, h454.CELL_ID, "ours", records)


def test_retail_of_the_454_cell_is_declared_and_its_records_hold_names_only():
    assert set(h454.LEGS_WITHOUT_THE_REQUEST) == {h454.CELL_ID} and set(h454.LEGS_WITHOUT_THE_REQUEST[h454.CELL_ID]) == {"retail"}
    c = config(px.HTTP, h454.KLASS)
    by_name = [written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target=name, port=443, family=6, form="connect", seq=n) for n, name in enumerate(("dual.test", "cdn.test"), 1)]
    assert missing(h454, h454.CELL_ID, "retail", by_name) is not None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the CONNECT to port 80

def test_the_connect_to_port_80_is_read_from_the_connect_the_proxy_served():
    c = config(px.HTTP, port80.KLASS)
    served = written(c, "CONNECT", px.OK, kind=px.KIND_LIT4, target="198.51.100.9", port=port80.PORT, family=4, form="connect", seq=1)
    refused = written(c, "CONNECT", px.CONNECT_FAILED, kind=px.KIND_LIT4, target="198.51.100.9", port=port80.PORT, family=None, form="connect", seq=1)
    on_443 = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, family=4, form="connect", seq=2)
    assert missing(port80, port80.CELL_ID, "ours", [on_443, served]) is None
    for records in ([], [on_443], [refused]):
        assert "port %d" % port80.PORT in missing(port80, port80.CELL_ID, "ours", records)


def test_retail_of_the_port_80_cell_is_declared_and_its_records_hold_no_connect_to_it():
    assert set(port80.LEGS_WITHOUT_THE_REQUEST) == {port80.CELL_ID, port80.PAGE_CELL_ID} and all(set(legs) == {"retail"} for legs in port80.LEGS_WITHOUT_THE_REQUEST.values()), "retail sends no CONNECT to port 80 in either cell"
    c = config(px.HTTP, port80.KLASS)
    # a plain http request to port 80 reaches an HTTP proxy in the absolute form: the record has the method, not CONNECT
    plain = written(c, "GET", px.OK, kind=px.KIND_NAME, target="detectportal.test", port=port80.PORT, family=4, form="absolute", seq=1)
    page = written(c, "CONNECT", px.OK, kind=px.KIND_NAME, target="dual.test", port=443, family=4, form="connect", seq=2)
    assert missing(port80, port80.CELL_ID, "retail", [plain, page]) is not None

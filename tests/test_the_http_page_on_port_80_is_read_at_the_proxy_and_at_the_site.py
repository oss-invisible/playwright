"""The http:// page on port 80 of the dual-stack lab, read at the proxy and at the site, ours against retail through the same double: the two cells that use it (``connect-port-80-http-page`` of the class ``accepts-connect-to-port-80`` and
``rewrites-headers-page`` of the class ``rewrites-request-headers-absolute-form``) and the difference each declares.

* THE PAGE (``_dualstack_services.PlainSiteServer`` named ``page-80``): at the addresses of the site, on port 80 in the plan of the lab and on none in the plan of the unit tests; it answers ``GET /family`` as the site does and records, in the order they
  arrived and as they were written, the request line and every header line, which the other plain sites do not.
* THE WORKLOAD ``plain-80`` and what the checks read of it: the URL has no port, the case file names port 80, the form of the request is read at port 80 and for the targets of the page only, and the site's reading is the request line, the order of
  ``Host``, ``Accept-Encoding`` and ``Connection`` (and the three ``Proxy-*``/``Via`` names a proxy may add) and their values; the parts that differ are the signature, and a leg the site did not write is not measured.
* THE SIGNATURES THE TWO CELLS DECLARE come from the code, not from a run: each double is started for real, the request a browser writes (the headers Firefox 159 sets, in the order its source sets them) goes through it in a tunnel (ours) and in the absolute form (retail) to a
  real page on port 80, and the two checks run on the records the double and the page wrote. What they write is exactly the entries of ``tests/gates/dualstack_known_differences.json`` for the cell: no more and no fewer. A signature that changes, or that is no longer seen, is red at the judge.

Loopback only; no test binds port 80 (the page takes the system's port in the unit tests); no test waits for a time.
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import socket
from typing import Any, Dict, List, Sequence, Tuple

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _dualstack_matrix as m
import _dualstack_proxies as px
import _dualstack_services as services
import _proxy_class_port_80 as port80
import _proxy_class_rewrites_headers as rewrites
import _proxy_classes as pc
from test_dualstack_matrix_verdict import record, result, visit
from test_dualstack_services import DEAD_MAN, LOOP4, LOOP6, Running, _need_ipv6_loopback, new_records
from test_proxy_classes import read_all, running as proxy_running

pytestmark = pytest.mark.unit

NAME = lab.destination_host("dual")
PAGE_CELLS = {port80.PAGE_CELL_ID: port80, rewrites.CELL_ID: rewrites}
#: What Firefox 159 writes for ``http://dual.test/family?v=1`` (the request line of the origin form, as a browser behind a tunnel or with no proxy writes it, and the lines of the absolute form), in the order it writes them: ``Host`` first (``HttpBaseChannel::Init``),
#: then ``User-Agent``, ``Accept``, ``Accept-Language`` and ``Accept-Encoding`` (``nsHttpHandler::AddStandardRequestHeaders``, called from the same ``Init``; the value of ``Accept-Encoding`` for an ``http`` URL is ``network.http.accept-encoding``, ``gzip, deflate``,
#: modules/libpref/init/all.js:1171), then ``Connection`` (``nsHttpChannel::BeginConnect``: ``nsHttpHandler::AddConnectionHeader``, ``keep-alive`` while the channel allows it), then the rest the catalogue's probe sends (``Upgrade-Insecure-Requests``, ``Priority``). No proxy header
#: is written inside a tunnel or in a request of the absolute form that is not a CONNECT (``Proxy-Connection`` is the CONNECT's own, nsHttpConnection.cpp ``SetupProxyConnect``), and the lab's roads carry no credentials, so no ``Proxy-Authorization``.
BROWSER_LINES: List[Tuple[str, str]] = [("Host", NAME), ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:159.0) Gecko/20100101 Firefox/159.0"), ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
                                        ("Accept-Language", "en-US,en;q=0.5"), ("Accept-Encoding", "gzip, deflate"), ("Connection", "keep-alive"), ("Upgrade-Insecure-Requests", "1"), ("Priority", "u=0, i")]
PATH = "/family?v=1"


def raw_request(target: str, lines: Sequence[Tuple[str, str]]) -> bytes:
    return ("GET %s HTTP/1.1\r\n%s\r\n" % (target, "".join("%s: %s\r\n" % pair for pair in lines))).encode("latin-1")


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory):
    """The services of the unit tests with the page on port 80 on the system's port, and the plain sites (their records have no ``line`` and no ``headers``)."""
    _need_ipv6_loopback()
    group = services.Services(dataclasses.replace(services.loopback_plan(), page_80_port=0), tmp_path_factory.mktemp("page-80"), namespace="unit")
    ports = group.start()
    try:
        yield Running(group, ports, group.ca_bundle)
    finally:
        leftovers = group.stop()
        assert leftovers == [], "threads of the services outlived their close: %s" % leftovers


def served(running: Running, before: int) -> List[Dict[str, Any]]:
    """The records of the page on port 80 that came after ``before``."""
    return [r for r in new_records(running, before) if r["service"] == services.PAGE_80_SERVICE]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the page

def test_the_plan_of_the_lab_has_the_page_on_port_80_at_the_addresses_of_the_site_and_the_plan_of_the_unit_tests_has_none(tmp_path):
    plan = services.default_plan()
    assert plan.page_80_port == services.HTTP_PORT == 80 and services.PAGE_80_SERVICE == "page-80" and plan.site, "the lab listens at the addresses of the site on port 80"
    assert services.default_plan(families=(4,)).page_80_port == 80 and services.loopback_plan().page_80_port is None, "port 80 is not free on every machine: the plan of the unit tests has no page on it"
    _need_ipv6_loopback()
    quiet = services.Services(services.loopback_plan(), tmp_path, namespace="quiet")
    try:
        assert services.PAGE_80_SERVICE not in quiet.start(), "a plan with no page on port 80 has no listener and no key in the ports file"
    finally:
        assert quiet.stop() == []


def test_the_ports_file_names_the_page_and_it_is_not_the_port_of_another_service(page):
    assert page.ports[services.PAGE_80_SERVICE] > 0 and page.ports[services.PAGE_80_SERVICE] not in (page.ports["site"], page.ports["plain"], page.ports["plain-page"], page.ports["echo"])
    assert services.PAGE_80_SERVICE in m.SITE_SERVICES, "its records are the record of the sites of a run (RunData.site_log)"
    sliced = m.slices_of([{"service": services.PAGE_80_SERVICE, "event": "request"}, {"service": "echo"}], [], [])
    assert [r["service"] for r in sliced["site_log"]] == [services.PAGE_80_SERVICE]


@pytest.mark.parametrize("address, family", [(LOOP4, 4), (LOOP6, 6)])
def test_the_page_answers_family_as_the_site_does_and_records_the_line_and_the_headers_as_they_were_written_and_in_the_order_they_arrived(page, address, family):
    lines = [("host", "dual.test"), ("X-Odd-Case", "A  b"), ("Accept-Encoding", "gzip, deflate"), ("connection", "keep-alive")]
    before = len(page.records())
    with contextlib.closing(socket.create_connection((address, page.ports[services.PAGE_80_SERVICE]), timeout=DEAD_MAN)) as client:
        client.sendall(raw_request(PATH, lines))
        answer = read_all(client)
    head, _, body = answer.partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 200 OK\r\n") and json.loads(body) == {"family": family, "protocol": "h1"}, answer
    asked = [r for r in served(page, before) if r["event"] == "request"]
    assert len(asked) == 1 and asked[0]["line"] == "GET /family?v=1 HTTP/1.1" and asked[0]["path"] == "/family" and asked[0]["query"] == "?v=1"
    assert asked[0]["headers"] == [["host", "dual.test"], ["X-Odd-Case", "A  b"], ["Accept-Encoding", "gzip, deflate"], ["connection", "keep-alive"]], "each line as it was written: the name with its case, in the order it came, the value without the blanks around it"
    assert [r["event"] for r in served(page, before)] == ["accept", "request"] and asked[0]["service"] == services.PAGE_80_SERVICE


def test_the_other_plain_sites_do_not_write_the_request_lines_and_a_line_with_no_colon_is_no_header(page):
    before = len(page.records())
    with contextlib.closing(socket.create_connection((LOOP4, page.ports["plain"]), timeout=DEAD_MAN)) as client:
        client.sendall(raw_request(PATH, BROWSER_LINES))
        read_all(client)
    plain = [r for r in new_records(page, before) if r["service"] == "plain" and r["event"] == "request"]
    assert len(plain) == 1 and "line" not in plain[0] and "headers" not in plain[0], "only the page on port 80 writes them"
    assert services.request_lines(b"GET / HTTP/1.1\r\nHost: a\r\nnot a header\r\nX: b: c") == ("GET / HTTP/1.1", [["Host", "a"], ["X", "b: c"]])


# ---------------------------------------------------------------------------------------------------------------------------------------------- the workload and the reading of the request

def test_the_workload_plain_80_is_the_plain_visit_at_port_80_with_no_port_in_the_url_and_the_case_names_it():
    spec = m.WORKLOADS["plain-80"]
    assert spec["page_port"] == services.HTTP_PORT and spec["reads"] == ["dual"] and spec["destinations"] == [] and "page_port" not in m.WORKLOADS["plain"]
    assert m.plain_page_url(80) == "http://dual.test/family?v=1" and m.plain_page_url(40003) == "http://dual.test:40003/family?v=1"
    ports = m.Ports(40001, 443, 40002, 40003, {})
    for build in (lambda: m._body("x", "plain-80", ports, None), lambda: m.build_reference_case(m.Reference("clipx", "plain-80", executor=m.EXECUTOR_PLAIN), ports, "ca.pem")):
        case = build()
        assert case["plain_port"] == 80 and cells.parse_case(case, "ours")["plain_port"] == 80, "the retail run and ours are given the same port"
    assert "plain_port" not in m._body("x", "plain", ports, None), "the plain visit of E2 has the port of the plain echo, from the command line"


U = m.UNMEASURED


def row(command: str, form: str, target: str, port: int = 80, outcome: str = px.OK) -> Dict[str, Any]:
    """A record of the proxy as ``Proxy._record`` writes it for a request that came to it (its fields, the ones the checks read)."""
    return {"proxy": "http-v4first-x", "type": "http", "command": command, "form": form, "target_kind": "name", "target": target, "port": port, "outcome": outcome}


@pytest.mark.parametrize("log, hosts, expected", [
    ([row("CONNECT", "connect", NAME)], None, "connect"),
    ([row("GET", "absolute", NAME)], [NAME], "absolute"),
    ([row("CONNECT", "connect", str(lab.SITE6)), row("CONNECT", "connect", "echo.test")], m.page_targets(), "connect"),
    ([row("CONNECT", "connect", "[%s]" % lab.SITE6)], m.page_targets(), "connect"),
    ([row("CONNECT", "connect", NAME.upper() + ".")], m.page_targets(), "connect"),
    ([row("CONNECT", "connect", "echo.test"), row("GET", "absolute", "detectportal.test")], m.page_targets(), U),
    ([row("CONNECT", "connect", NAME, port=443)], m.page_targets(), U),
    ([row("GET", "absolute", NAME), row("CONNECT", "connect", NAME)], m.page_targets(), "absolute+connect"),
    ([row("CONNECT", "connect", NAME, outcome="connect_failed")], m.page_targets(), "connect/connect_failed"),
    ([], m.page_targets(), U),
])
def test_the_form_of_the_request_is_read_at_one_port_and_for_the_targets_of_the_page_only(log, hosts, expected):
    assert m.request_form_reading(log, 80, hosts) == expected


def test_the_form_check_reads_port_80_and_the_targets_of_the_page_when_it_is_asked_and_the_port_of_the_plain_echo_when_it_is_not():
    ports = m.Ports(40001, 443, 40002, 40003, {})
    tunnel = m.RunData({}, proxy_log=[row("CONNECT", "connect", "echo.test"), row("CONNECT", "connect", str(lab.SITE4))])
    absolute = m.RunData({}, proxy_log=[row("GET", "absolute", NAME), row("GET", "absolute", "detectportal.test")])
    found = m.check_absolute_form(tunnel, absolute, ports, 80, m.page_targets())
    assert [(d.signature, d.unmeasured) for d in found] == [("request.form ours=connect retail=absolute", False)], "the CONNECT to an echo of the core and the check of the portal are not the page"
    assert m.check_absolute_form(absolute, absolute, ports, 80, m.page_targets()) == []
    assert [(d.signature, d.unmeasured) for d in m.check_absolute_form(tunnel, m.RunData({}), ports, 80, m.page_targets())] == [("request.form ours=connect retail=%s" % U, True)]
    on_echo = m.RunData({}, proxy_log=[row("GET", "absolute", NAME, port=40003)])
    assert m.check_absolute_form(on_echo, on_echo, ports) == [] and m.page_of(m.cell_by_id("e2-plain-http-connect-refused"), ports) == (40003, None), "with no port the check is the one of the plain echo"
    assert m.page_of(m.cell_by_id(port80.PAGE_CELL_ID), ports) == (80, m.page_targets())


def site_row(headers: Sequence[Sequence[str]], line: str = "GET /family?v=1 HTTP/1.1", path: str = "/family", **more: Any) -> Dict[str, Any]:
    """A record of the page on port 80 for a request, as ``PlainSiteServer`` writes it."""
    return {"service": services.PAGE_80_SERVICE, "event": "request", "transport": "tcp", "family": 4, "alpn": "http/1.1", "host": NAME, "path": path, "query": "?v=1", "conn": 1, "port": 80, "line": line, "headers": [list(h) for h in headers], **more}


def run_with(*site: Dict[str, Any]) -> m.RunData:
    return m.RunData({}, site_log=list(site))


KEPT = [("Host", NAME), ("Accept-Encoding", "gzip, deflate"), ("Connection", "keep-alive")]
CLOSED = [("Host", NAME), ("Accept-Encoding", "gzip, deflate"), ("Connection", "close")]


@pytest.mark.parametrize("ours, retail, expected", [
    (KEPT, KEPT, None),
    (KEPT, CLOSED, "request.site ours=Connection:keep-alive retail=Connection:close"),
    (KEPT, [("Accept-Encoding", "gzip, deflate"), ("Host", NAME), ("Connection", "close")], "request.site ours=order:Host>Accept-Encoding>Connection;Connection:keep-alive retail=order:Accept-Encoding>Host>Connection;Connection:close"),
    (KEPT, [("Accept-Encoding", "gzip, deflate"), ("Host", NAME), ("Connection", "keep-alive")], "request.site ours=order:Host>Accept-Encoding>Connection retail=order:Accept-Encoding>Host>Connection"),
    (KEPT, [("host", NAME), ("accept-encoding", "gzip, deflate"), ("connection", "keep-alive")], None),
    (KEPT, KEPT + [("Via", "1.1 gate")], "request.site ours=Via:- retail=Via:1.1 gate"),
    (KEPT + [("Proxy-Connection", "keep-alive")], KEPT, "request.site ours=Proxy-Connection:keep-alive retail=Proxy-Connection:-"),
    (KEPT, [("Host", NAME), ("Connection", "keep-alive")], "request.site ours=Accept-Encoding:gzip, deflate retail=Accept-Encoding:-"),
    (KEPT + [("Proxy-Authorization", "Basic x")], KEPT, "request.site ours=Proxy-Authorization:Basic x retail=Proxy-Authorization:-"),
    ([("Host", NAME), ("User-Agent", "a"), ("Accept-Encoding", "gzip, deflate"), ("Connection", "keep-alive")], [("Host", NAME), ("Accept-Encoding", "gzip, deflate"), ("Connection", "keep-alive"), ("User-Agent", "b")], None),
])
def test_the_site_reads_the_parts_that_differ_and_only_those_and_writes_them_as_the_signature(ours, retail, expected):
    found = m.check_site_request(run_with(site_row(ours)), run_with(site_row(retail)))
    assert [(d.column, d.signature, d.unmeasured) for d in found] == ([] if expected is None else [("request.site", expected, False)]), found


def test_a_request_line_that_is_not_the_same_is_a_part_of_the_signature_and_a_header_written_twice_reads_as_its_first_line():
    found = m.check_site_request(run_with(site_row(KEPT)), run_with(site_row(KEPT, line="GET http://dual.test/family?v=1 HTTP/1.1")))
    assert [d.signature for d in found] == ["request.site ours=line:GET /family?v=1 HTTP/1.1 retail=line:GET http://dual.test/family?v=1 HTTP/1.1"]
    twice = m.site_request_reading(site_row(KEPT + [("Connection", "close")]))
    assert twice["values"]["connection"] == "keep-alive" and twice["order"] == ["Host", "Accept-Encoding", "Connection", "Connection"]


def test_a_leg_the_site_did_not_write_is_not_measured_and_never_an_agreement():
    whole = run_with(site_row(KEPT))
    for ours, retail, text in ((m.RunData({}), whole, "request.site ours=%s retail=GET /family?v=1 HTTP/1.1" % U), (whole, m.RunData({}), "request.site ours=GET /family?v=1 HTTP/1.1 retail=%s" % U),
                               (m.RunData({}), m.RunData({}), "request.site ours=%s retail=%s" % (U, U))):
        assert [(d.signature, d.unmeasured) for d in m.check_site_request(ours, retail)] == [(text, True)]
    assert [(d.unmeasured) for d in m.check_site_request(whole, None)] == [True], "a retail run that was not made"
    for other in (site_row(KEPT, path="/favicon.ico"), site_row(KEPT, service="plain"), site_row(KEPT, event="accept"), {k: v for k, v in site_row(KEPT).items() if k != "headers"}):
        assert m.site_request_of([other]) is None, "a request of another path, another service, an accept, or a record that has no headers is no reading of the page"
    assert m.site_request_of([site_row(KEPT, path="/favicon.ico"), site_row(CLOSED)])["headers"][2] == ["Connection", "close"], "the first request for the page, whatever came before it for another path"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the two cells, and what each declares

def test_the_two_cells_are_the_plain_visit_at_port_80_through_the_http_road_of_their_double_with_retail_through_the_same_double():
    for cell_id, module in PAGE_CELLS.items():
        cell = m.cell_by_id(cell_id)
        road = cell.road
        assert (road.kind, road.policy, road.udp, road.klass, road.where) == ("http", "v4first", "none", module.KLASS, m.WHERE_PX), cell_id
        assert cell.workload == "plain-80" and cell.executor == m.EXECUTOR_PLAIN and cell.checks == ("exit-asked", m.ABSOLUTE_FORM_CHECK), cell_id
        assert cell.ref_outcome == m.retail_through("plain-80", road, m.EXECUTOR_PLAIN) and cell.ref_outcome.executor == m.EXECUTOR_PLAIN and cell.ref_outcome in cell.references
        assert cell.ref_family == m.Reference("cli46", "plain-80", executor=m.EXECUTOR_PLAIN) and cell.ref_udp is None and cell.windows_home is None, "the home line of the road, retail run by the same executor"
        assert pc.check_cells(module.__name__, list(module.cells())) == list(module.cells()) and m.reference_deviations(cell) == [] and m.uncovered_reference_deviations([cell])[0] == []
        assert m.perimeter(cell, "windows").runs and m.perimeter(cell, "linux") == m.Perimeter(), "it runs on both systems"
    assert m.cell_by_id(port80.PAGE_CELL_ID).road == m.cell_by_id(port80.CELL_ID).road, "the page is read on the road of the first cell of the class: one double for both"


KNOWN = m.read_known()["differences"]


def declared(cell_id: str) -> List[str]:
    return sorted(e["signature"] for e in KNOWN if e["cell"] == cell_id)


def through_the_double(double: type, port: int, running: Running) -> Tuple[m.RunData, m.RunData]:
    """ours and retail through ``double``, started for real, to the page, which is real too: ours sends a CONNECT to the name of the page and writes the request of the browser inside the tunnel (the origin form, the lines of ``BROWSER_LINES``), retail sends
    the same lines to the proxy in the absolute form. What each leg left is what the double and the page wrote: the records of the proxy and the ``page-80`` records of the services; the page's port is the unit tests' (the check is given it)."""
    with proxy_running(double, px.HTTP) as (proxy, records):
        before = len(running.records())
        with contextlib.closing(socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)) as client:
            client.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n" % (NAME, port, NAME, port)).encode("ascii"))
            head = b""
            while b"\r\n\r\n" not in head:
                head += client.recv(4096)
            assert head.startswith(b"HTTP/1.1 200 "), head
            client.sendall(raw_request(PATH, BROWSER_LINES))
            assert read_all(client).startswith(b"HTTP/1.1 200 OK")
        middle = len(running.records())
        ours = m.RunData({}, site_log=[r for r in running.records()[before:] if r["service"] == services.PAGE_80_SERVICE], proxy_log=list(records))
        records.clear()
        with contextlib.closing(socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)) as client:
            client.sendall(raw_request("http://%s:%d%s" % (NAME, port, PATH), BROWSER_LINES))
            assert read_all(client).startswith(b"HTTP/1.1 200 OK")
        retail = m.RunData({}, site_log=[r for r in running.records()[middle:] if r["service"] == services.PAGE_80_SERVICE], proxy_log=list(records))
    return ours, retail


@pytest.mark.parametrize("cell_id", sorted(PAGE_CELLS))
def test_the_checks_on_what_the_double_and_the_page_wrote_give_exactly_the_signatures_the_cell_declares(page, cell_id):
    """THE DERIVATION. The double of the cell is started, the request of the browser goes through it in a tunnel and in the absolute form to the page, and the two checks of the cell run on the records: their signatures are the entries of the file of known differences for the cell."""
    port = page.ports[services.PAGE_80_SERVICE]
    ours, retail = through_the_double(PAGE_CELLS[cell_id].PROXY, port, page)
    assert [r["command"] + "/" + r["form"] for r in ours.proxy_log] == ["CONNECT/connect"] and [r["command"] + "/" + r["form"] for r in retail.proxy_log] == ["GET/absolute"], "ours is a tunnel and retail the absolute form, at the proxy"
    assert [r["line"] for r in ours.site_log if r["event"] == "request"] == [r["line"] for r in retail.site_log if r["event"] == "request"] == ["GET /family?v=1 HTTP/1.1"], "the site reads the form of the origin in both"
    ports = m.Ports(40001, 443, 40002, 40003, {})
    found = m.check_absolute_form(ours, retail, ports, port, m.page_targets()) + m.check_site_request(ours, retail)
    assert all(not d.unmeasured for d in found) and sorted(d.signature for d in found) == declared(cell_id) and len(declared(cell_id)) == 2, found


def test_what_each_double_does_to_the_request_is_read_at_the_site(page):
    """What the page wrote in each leg, ``Host`` to ``Connection``: through the plain proxy of the class ``accepts-connect-to-port-80`` the lines keep their order and ``Connection`` is the proxy's own; through the double of the headers they are in the order of their names."""
    port = page.ports[services.PAGE_80_SERVICE]
    seen = {}
    for double in (port80.PROXY, rewrites.PROXY):
        ours, retail = through_the_double(double, port, page)
        seen[double] = ([h[0] for h in m.site_request_of(ours.site_log)["headers"]], [h[0] for h in m.site_request_of(retail.site_log)["headers"]], m.site_request_of(retail.site_log)["headers"][-1])
    browser = [name for name, _value in BROWSER_LINES]
    assert seen[port80.PROXY] == (browser, [n for n in browser if n != "Connection"] + ["Connection"], ["Connection", "close"]), "the plain proxy: the order of the browser, the proxy's Connection last"
    assert seen[rewrites.PROXY] == (browser, sorted([n for n in browser if n != "Connection"], key=str.lower) + ["Connection"], ["Connection", "close"]), "the double of the headers: the order of the names, the proxy's Connection last"


def judged(cell_id: str, *signatures: str, engine: int = 77, system: str = "linux") -> m.Verdict:
    return m.judge([result(cell_id, *signatures)], KNOWN, {}, [cell_id], engine=engine, system=system)


@pytest.mark.parametrize("engine", [76, 77])
@pytest.mark.parametrize("system", ["linux", "windows"])
@pytest.mark.parametrize("cell_id", sorted(PAGE_CELLS))
def test_the_declared_signatures_are_green_on_the_engine_76_and_the_final_engine_on_both_systems_and_red_when_one_changes_or_is_not_seen(cell_id, engine, system):
    signatures = declared(cell_id)
    assert judged(cell_id, *signatures, engine=engine, system=system).red == [], "what the checks write is declared at both engines and on both systems"
    for index, signature in enumerate(signatures):
        others = [s for n, s in enumerate(signatures) if n != index]
        column = signature.split(" ", 1)[0]
        changed = signature.replace("ours=", "ours=x", 1)
        red = judged(cell_id, *others, changed, engine=engine, system=system).red
        assert any(changed in line and "[differs]" in line for line in red) and any(signature in line and "no longer seen" in line for line in red), (column, red)
        missing = judged(cell_id, *others, engine=engine, system=system).red
        assert len(missing) == 1 and signature in missing[0] and "no longer seen" in missing[0], missing
    assert len([e for e in KNOWN if e["cell"] == cell_id]) == 2 and all("until_engine" not in e and "os" not in e for e in KNOWN if e["cell"] == cell_id), "no engine and no system closes or limits them"


def test_a_difference_of_another_column_in_the_cell_is_red_and_the_declared_ones_are_not():
    cell_id = port80.PAGE_CELL_ID
    verdict = judged(cell_id, *declared(cell_id), "request.site ours=Via:1.1 gate retail=Via:-")
    assert len(verdict.red) == 1 and "Via:1.1 gate" in verdict.red[0] and "[differs]" in verdict.red[0], verdict.red


def judge_cell_of(cell_id: str, ours: m.RunData, retail: m.RunData) -> m.CellResult:
    from test_dualstack_matrix_verdict import fake_ports
    cell = m.cell_by_id(cell_id)
    references = {cell.ref_family.id: m.RunData(record([visit("dual", 6, "h1")])), cell.ref_outcome.id: retail}
    return m.judge_cell(cell, ours, references, fake_ports(), lambda a: None)


def leg(forms: Sequence[Tuple[str, str, str]], headers: Sequence[Tuple[str, str]]) -> m.RunData:
    """A leg as the run leaves it, on the road of the cell: the page loaded; at the proxy the core's two tunnels to an echo (443, where the lab answers the question of the exit, and its twin on 80) and ``forms`` of the page (command, form, target); at the
    echo the request of the core; and at the page the request it read."""
    road = m.cell_by_id(port80.PAGE_CELL_ID).road.name
    log = [row("CONNECT", "connect", "api64.ipify.org", port=443), row("CONNECT", "connect", "api64.ipify.org", port=80)] + [row(c, f, t) for c, f, t in forms]
    return m.RunData(record([visit("dual", 6, "h1")]), proxy_log=[dict(r, proxy=road) for r in log], site_log=[site_row(headers)], echo_log=[{"service": "echo", "host": "api64.ipify.org", "path": "/"}])


def asking_what_the_road_says(cell_id: str, retail: m.RunData) -> m.RunData:
    """``retail`` with the questions to the resolver of the machine that retail through the same proxy puts and ours does not, as the cell says it and never from a list (``machine_expectation(...).not_asked``: on Linux the HTTPS record of the page that ours sends in a tunnel, ``dual.test/HTTPS`` in the
    retail legs of the gate-only round 2, run 50643700903 of the repo of the engine, and in none of ours; on Windows no name, the rule is written for Linux only)."""
    from test_dualstack_matrix_verdict import fake_ports
    for name in sorted(m.machine_expectation(m.cell_by_id(cell_id), fake_ports()).not_asked):
        retail.record["machine_resolver"]["questions"].append("%s/HTTPS" % name)
    return retail


@pytest.mark.parametrize("cell_id", sorted(PAGE_CELLS))
def test_the_cell_judged_on_legs_written_as_the_double_and_the_page_write_them_reads_both_columns_and_is_green_with_what_it_declares(cell_id):
    cell = m.cell_by_id(cell_id)
    road = dataclasses.replace(cell.road)
    rewritten = CLOSED if cell_id == port80.PAGE_CELL_ID else [("Accept-Encoding", "gzip, deflate"), ("Host", NAME), ("Connection", "close")]
    ours, retail = leg([("CONNECT", "connect", NAME)], KEPT), asking_what_the_road_says(cell_id, leg([("GET", "absolute", NAME)], rewritten))
    for run in (ours, retail):      # the records of the road of the cell: the road of the two cells of a class is one
        run.proxy_log = [dict(r, proxy=road.name) for r in run.proxy_log]
    found = judge_cell_of(cell_id, ours, retail)
    assert found.reference_problems == [] and sorted(d.signature for d in found.differences) == declared(cell_id), (found.reference_problems, [d.signature for d in found.differences])
    assert found.readings_ours["request.site"].startswith("GET /family?v=1 HTTP/1.1; order:Host>Accept-Encoding>Connection; ") and found.readings_retail["request.site"].endswith("Via:-")
    assert m.judge([found], KNOWN, {}, [cell_id], engine=77, system="linux").red == []
    same = judge_cell_of(cell_id, leg([("GET", "absolute", NAME)], rewritten), retail)
    assert [d.column for d in same.differences] == [], "legs that read the same have neither of the two signatures: nothing to declare, and the entries are then red as no longer seen"
    unseen = [line for line in m.judge([same], KNOWN, {}, [cell_id], engine=77, system="linux").red if "no longer seen" in line]
    assert len(unseen) == 2 and sorted(declared(cell_id)) == sorted(s for s in declared(cell_id) if any(s in line for line in unseen)), "the entries of the cell are red when neither signature is seen"
    silent = judge_cell_of(cell_id, ours, asking_what_the_road_says(cell_id, m.RunData(record([visit("dual", 6, "h1")]), proxy_log=[], site_log=[])))
    assert {(d.column, d.unmeasured) for d in silent.differences} == {("request.form", True), ("request.site", True)}, "a retail run with nothing recorded is not measured, never an agreement"

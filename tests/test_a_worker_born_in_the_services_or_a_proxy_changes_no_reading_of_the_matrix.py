"""When every worker of the pool of a lab server is busy the pool creates one and notes it in the log of the services or in the log of a proxy (``service`` ``workers``, ``event`` ``born``; ``proxy`` None in a proxy log), between the records the matrix reads. Every reader of those two logs must leave that record out and give the same result as on the log without it, or a late connection of the lab would change the verdict of a cell.
"""
from __future__ import annotations

import dataclasses
import json
import re
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _dualstack_matrix as m
import _dualstack_proxies as proxies
import _dualstack_services as services
import test_dualstack_matrix_e2e as e2e
import test_dualstack_matrix_verdict as verdict

pytestmark = pytest.mark.unit

# The readers of the services log: ``World.marks`` and ``World.since`` (``test_dualstack_matrix_e2e``), ``slices_of`` (the slicing of ``execute``), ``cells.log_mark``, ``quic_handshake``, ``quic_request``, ``quic_reading``
# (``visit_until_quic``), the two counts of ``run_preconnect`` and, on the slices, every function of ``_dualstack_matrix`` that takes ``site_log``, ``echo_log``, ``doh_log`` or ``stun_log``. The readers of a proxy log:
# ``World.marks``, ``World.since``, ``slices_of`` and every function that takes ``proxy_log``. ``scripts/dualstack_probe.py`` reads neither log (only the DNS, the echo, the trap and the UDP logs).

SITE, HINT, PLAIN, PLAIN_PAGE, ECHO = verdict.SITE_PORT, verdict.HINT_PORT, verdict.PLAIN_PORT, verdict.PLAIN_PAGE_PORT, verdict.ECHO_PORT
NAMESPACE = "lab-ns"
#: The proxies of the scenario: ``px`` (SOCKS5), ``hx`` (HTTP), the two of a run; ``other`` is one of another run, which no slice keeps.
KINDS = {"px": proxies.SOCKS5, "hx": proxies.HTTP, "other": proxies.SOCKS5}
NAMES = {"px", "hx"}
PLACES = ("start", "middle", "end")
EXIT4, EXIT6 = m.exit_sources(m.cell_by_id("preconnect-socks5-proxy").road)
HOME6 = lab.client("cli46").seen[0]
PRE = services.PRE_HOST
DUAL, HINT_NAME = lab.destination_host("dual"), services.HINT_HOST


def S(service: str, event: Optional[str] = None, **fields: Any) -> Tuple[str, Dict[str, Any]]:
    """A record of the services as the servers write it (the field names are those of ``_dualstack_services``)."""
    return "services", ({"service": service, "event": event, **fields} if event else {"service": service, **fields})


def P(proxy: str, command: str, outcome: str, **fields: Any) -> Tuple[str, Tuple[str, str, str, Dict[str, Any]]]:
    """A record of a proxy: the arguments of ``Proxy._record``."""
    return "proxy", (proxy, command, outcome, fields)


def _site(event: str, service: str = "site", transport: str = "tcp", family: int = 6, port: int = SITE, client: str = "unknown", **fields: Any) -> Tuple[str, Dict[str, Any]]:
    return S(service, event, transport=transport, family=family, port=port, client=client, **fields)


def _doh(name: str, kind: str) -> Tuple[str, Dict[str, Any]]:
    return S("doh", name=name, type=kind, family=6, method="POST")


#: What the lab's servers write during a run, in the order the events come: the page, the model, the hint site over TCP and QUIC, the preconnect (the connection of ``pre.test``, the fence, the real request), the plain site,
#: a connection from the home (a leak), the echo, the DoH, the STUN, and what the proxies carried.
SCENARIO: List[Tuple[str, Any]] = [
    _site("accept", conn=1, source=EXIT6),
    _site("handshake", alpn="h2", host=DUAL, conn=1),
    _site("request", alpn="h2", host=DUAL, path=services.FAMILY_PATH, query="?v=1", conn=1, accept_encoding="gzip, deflate, br, zstd", available_dictionary=None),
    P("px", "CONNECT", proxies.OK, kind=proxies.KIND_LIT6, target=str(lab.SITE6), port=SITE, atyp=proxies.ATYP_V6, family=6),
    _site("request", alpn="h2", host=DUAL, path=services.MODEL_USE_PATH, query="", conn=1, accept_encoding="gzip, deflate, br, zstd, dcz", available_dictionary=":pZGm1Av0IEBKARczz7exkNYsZb8LzaMrV7J32a2fFG4=:"),
    _site("accept", service="hint", family=4, port=HINT, conn=1, source=EXIT4),
    _site("attempt", service="hint", transport="quic", port=HINT, host=HINT_NAME),
    _site("handshake", service="hint", transport="quic", port=HINT, alpn="h3", host=HINT_NAME),
    _site("request", service="hint", transport="quic", port=HINT, alpn="h3", host=HINT_NAME, path=services.FAMILY_PATH, query="?v=2", conn=None, accept_encoding=None, available_dictionary=None),
    P("px", "CONNECT", "family_not_allowed", kind=proxies.KIND_LIT4, target=str(lab.SITE4), port=SITE, atyp=proxies.ATYP_V4, family=4),
    P("px", "CONNECT", proxies.OK, kind=proxies.KIND_LIT4, target=str(lab.SITE4), port=SITE, atyp=proxies.ATYP_V4, family=4),
    S("echo", family=6, host="icanhazip.com", path="/", client="unknown"),
    _site("request", transport="quic", alpn="h3", host="%s:%d" % (DUAL, SITE), path=services.FAMILY_PATH, query="?v=2", conn=None, accept_encoding=None, available_dictionary=None),
    P("hx", "CONNECT", proxies.OK, kind=proxies.KIND_LIT6, target=str(lab.SITE6), port=SITE, family=6, form="connect", status=200),
    _site("accept", family=4, conn=11, source=EXIT4),
    _site("handshake", family=4, host=PRE, conn=11),
    P("hx", "CONNECT", proxies.OK, kind=proxies.KIND_LIT4, target=str(lab.SITE4), port=SITE, family=4, form="connect", status=200),
    _site("request", family=4, alpn="h2", host=DUAL, path=services.FAMILY_PATH, query="?v=%d" % m.FENCE_VISIT, conn=1, accept_encoding=None, available_dictionary=None),
    S("plain", "accept", transport="tcp", family=4, conn=1, port=PLAIN, client="unknown", source=EXIT4),
    S("plain", "request", transport="tcp", family=4, alpn="http/1.1", host=PRE, path=services.FAMILY_PATH, query="?v=%d" % m.REAL_VISIT, conn=1, port=PLAIN, client="unknown", source=EXIT4),
    _site("request", family=4, alpn="h2", host=PRE, path=services.FAMILY_PATH, query="?v=%d" % m.REAL_VISIT, conn=11, accept_encoding=None, available_dictionary=None),
    S("plain-page", "accept", transport="tcp", family=4, conn=1, port=PLAIN_PAGE, client="unknown", source=EXIT4),
    P("hx", "CONNECT", proxies.OK, kind=proxies.KIND_LIT4, target=str(lab.SITE4), port=PLAIN, family=4, form="connect", status=200),
    P("hx", "GET", proxies.OK, kind=proxies.KIND_NAME, target=PRE, port=PLAIN, form="absolute"),
    P("hx", "CONNECT", proxies.PORT_NOT_ALLOWED, kind=proxies.KIND_NAME, target=DUAL, port=ECHO, form="connect", status=403),
    _site("accept", conn=12, source=HOME6, client="cli46"),
    _doh(DUAL, "A"), _doh(DUAL, "AAAA"), _doh(HINT_NAME, "A"), _doh(HINT_NAME, "AAAA"), _doh(HINT_NAME, "HTTPS"), _doh(PRE, "A"), _doh(PRE, "AAAA"),
    P("hx", "CONNECT", proxies.OK, kind=proxies.KIND_LIT6, target=str(lab.SITE6), port=SITE, family=6, form="h2", authority="%s:%d" % (lab.SITE6, SITE), status=200),
    S("stun", family=4, client="unknown", via="name", port=50000, mapped="cli46.wan4"),
    P("hx", "CONNECT", proxies.OK, kind=proxies.KIND_LIT6, target=m.h2_resolved_address("v6only"), port=SITE, family=6, form="h2", authority="[%s]:%d" % (m.h2_resolved_address("v6only"), SITE), status=200),
    P("other", "CONNECT", proxies.OK, kind=proxies.KIND_LIT4, target=str(lab.SITE4), port=SITE, atyp=proxies.ATYP_V4, family=4),
    S("mozilla", family=4, host="firefox.settings.services.mozilla.com", path="/v1/", query="", status=200, client="unknown"),
]
LAST = len(SCENARIO)
PLACE_OF = {"start": 0, "middle": LAST // 2, "end": LAST}
#: Where a worker is born in each of the logs: nowhere, at the start, in the middle and at the end of the services log, the same in the proxy log, and everywhere.
BORNS = [(), (("services", "start"),), (("services", "middle"),), (("services", "end"),), (("proxy", "start"),), (("proxy", "middle"),), (("proxy", "end"),),
         tuple((log, place) for log in ("services", "proxy") for place in PLACES)]
BORN_IDS = ["no-born", "services-start", "services-middle", "services-end", "proxy-start", "proxy-middle", "proxy-end", "both-everywhere"]


def a_worker_is_born(note: Callable[[Dict[str, Any]], None], pool: str) -> None:
    """What the pool of a server does when every worker is busy, with the code of the lab: a pool of one worker, busy, is handed a second job; a worker is created with the job and ``note`` is told."""
    workers = lab.Workers(pool, note, size=1)
    workers.start()
    gate = threading.Event()
    workers.run(gate.wait, "occupied")
    workers.run(lambda: None, "dsrv-site-connection")
    gate.set()
    assert workers.workers == 2 and workers.stop(10.0) == []


class Logs:
    """The two logs of a lab as the servers write them: the services log with ``services._Log`` (the ``seq`` of each record) through ``Services._record`` (the namespace), a proxy log with ``lab.JsonLog`` through
    ``Proxy._record``; a worker is born in the pool of the services (``Services._record`` is its note) or in the pool of the proxies (``proxies.workers_note``)."""

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.services_path, self.proxy_path = folder / services.LOG_NAME, folder / "proxies-log.jsonl"
        self.services_log, self.proxy_log = services._Log(self.services_path), lab.JsonLog(self.proxy_path)
        self.services_host = SimpleNamespace(log=self.services_log, namespace=NAMESPACE, _diagnostic=False)
        self.proxy_hosts = {name: SimpleNamespace(log=self.proxy_log, config=SimpleNamespace(name=name, kind=kind, policy="v6first", udp="both" if kind == proxies.SOCKS5 else None)) for name, kind in KINDS.items()}

    def service(self, record: Dict[str, Any]) -> None:
        services.Services._record(self.services_host, record)

    def proxy(self, proxy: str, command: str, outcome: str, fields: Dict[str, Any]) -> None:
        proxies.Proxy._record(self.proxy_hosts[proxy], command, outcome, **fields)

    def write(self, event: Tuple[str, Any]) -> None:
        log, what = event
        self.service(what) if log == "services" else self.proxy(*what)

    def born(self, log: str) -> None:
        if log == "services":
            a_worker_is_born(self.service, "services")
        else:
            a_worker_is_born(proxies.workers_note(self.proxy_log), "proxies")

    def services_rows(self) -> List[Dict[str, Any]]:
        return lab.read_jsonl(self.services_path)

    def proxy_rows(self) -> List[Dict[str, Any]]:
        return lab.read_jsonl(self.proxy_path)


def plain_of(value: Any) -> Any:
    """``value`` as plain data, with no ``seq``: a worker born before a record moves its number by one, and the number of a record in a log is not what any reader reads of it (the readers compare it with a mark taken in the same log)."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return plain_of(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {key: plain_of(item) for key, item in value.items() if key != "seq"}
    if isinstance(value, (list, tuple)):
        return [plain_of(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((plain_of(item) for item in value), key=repr)
    return value


def canon(value: Any) -> str:
    return json.dumps(plain_of(value), sort_keys=True, default=repr)


def is_born(record: Dict[str, Any]) -> bool:
    return record.get("service") == "workers" and record.get("event") == "born"


@dataclasses.dataclass
class Built:
    logs: Logs
    #: For each window ``(step of the mark, step of the end)`` of the scenario, what each reader said of it at each moment that is that step (a worker born at a step makes two moments of it).
    windows: Dict[Tuple[int, int], List[str]]
    services_rows: List[Dict[str, Any]]
    proxy_rows: List[Dict[str, Any]]


QUIC_READS = [(DUAL, SITE), (None, SITE), (HINT_NAME, HINT), (None, HINT)]


def build(folder: Path, borns: Sequence[Tuple[str, str]]) -> Built:
    """Write ``SCENARIO`` through the real writers, a worker born where ``borns`` says (before the event of that place), and read the logs at every moment as a run reads them: ``World.marks`` before and ``World.since``, ``slices_of``
    and the QUIC readings after, for every window between two moments."""
    logs = Logs(folder)
    world = e2e.World(platform="linux", work=folder, ports=verdict.fake_ports(), ca_bundle=folder / "ca.pem", geoip=folder / "geoip.mmdb", prefix=lambda net: [], services_log=logs.services_path,
                      proxy_logs=[logs.proxy_path], trap_log=None, description={})
    moments: List[Tuple[int, Dict[Path, int], int]] = []
    windows: Dict[Tuple[int, int], List[str]] = {}

    def moment(step: int) -> None:
        now = (step, world.marks(), cells.log_mark(logs.services_path))
        rows = world.read(logs.services_path)
        for first in moments + [now]:
            slices = m.slices_of(world.since(first[1], logs.services_path), [world.since(first[1], logs.proxy_path)], NAMES)
            quic = [cells.quic_reading(rows, first[2], now[2], host, port, n) for host, port in QUIC_READS for n in (1, 2)]
            quic += [cells.quic_handshake(rows, first[2], host, port) for host, port in QUIC_READS] + [cells.quic_request(rows, first[2], host, port, 2) for host, port in QUIC_READS]
            windows.setdefault((first[0], step), []).append(canon({"slices": slices, "quic": quic}))
        moments.append(now)

    for step in range(LAST + 1):
        moment(step)
        for log, place in borns:
            if PLACE_OF[place] == step:
                logs.born(log)
                moment(step)
        if step < LAST:
            logs.write(SCENARIO[step])
    return Built(logs, windows, logs.services_rows(), logs.proxy_rows())


@pytest.fixture(scope="module")
def without(tmp_path_factory: pytest.TempPathFactory) -> Built:
    return build(tmp_path_factory.mktemp("without"), ())


def test_the_record_of_a_worker_born_is_the_one_the_pools_write_and_the_scenario_is_the_one_the_servers_write(tmp_path: Path) -> None:
    built = build(tmp_path / "both", (("services", "middle"), ("proxy", "middle")))
    born = [r for r in built.services_rows if is_born(r)]
    assert [{k: v for k, v in r.items() if k not in ("seq", "wall_ns")} for r in born] == [{"service": "workers", "event": "born", "pool": "services", "job": "dsrv-site-connection", "workers": 2, "ns": NAMESPACE}]
    assert isinstance(born[0]["seq"], int) and isinstance(born[0]["wall_ns"], int)
    in_proxy = [r for r in built.proxy_rows if r.get("service") == "workers"]
    assert [{k: v for k, v in r.items() if k != "wall_ns"} for r in in_proxy] == [{"service": "workers", "event": "born", "pool": "proxies", "job": "dsrv-site-connection", "workers": 2, "proxy": None}]
    assert [r["seq"] for r in built.services_rows] == list(range(1, len(built.services_rows) + 1)), "the services log numbers every record it writes, a worker born included"
    kept = m.slices_of(built.services_rows, [built.proxy_rows], NAMES)
    assert not any(is_born(r) for rows in kept.values() for r in rows) and not any(r.get("service") == "workers" for r in kept["proxy_log"])
    assert {r["proxy"] for r in built.proxy_rows if r.get("proxy")} == set(KINDS), "a proxy that is not in the names of the run leaves a record the slice does not keep"
    assert {r["proxy"] for r in kept["proxy_log"]} == NAMES


@pytest.mark.parametrize("borns", BORNS[1:], ids=BORN_IDS[1:])
def test_the_marks_the_slices_and_the_quic_readings_of_every_window_of_a_run_are_the_same_with_a_worker_born_in_the_logs(without: Built, borns: Sequence[Tuple[str, str]], tmp_path: Path) -> None:
    """``World.marks`` and ``World.since`` take a position in a log, ``log_mark`` a ``seq``: a mark taken before the record of a worker, after it, or between it and the next event gives the window of the same events."""
    built = build(tmp_path / "with", borns)
    assert sum(is_born(r) for r in built.services_rows) == sum(log == "services" for log, _place in borns) and sum(r.get("service") == "workers" for r in built.proxy_rows) == sum(log == "proxy" for log, _place in borns)
    assert set(built.windows) == set(without.windows)
    for window, readings in built.windows.items():
        assert len(without.windows[window]) == 1 and set(readings) == {without.windows[window][0]}, window
    assert canon(m.slices_of(built.services_rows, [built.proxy_rows], NAMES)) == canon(m.slices_of(without.services_rows, [without.proxy_rows], NAMES))


# ---------------------------------------------------------------------------------------------------------------------------------------------- every function that reads a slice of the logs

def run_data(rows: Dict[str, List[Dict[str, Any]]]) -> m.RunData:
    record = verdict.record([verdict.visit("dual", outcome="error:NS_ERROR_NET_EMPTY_RESPONSE")], rtc=verdict.webrtc([verdict.candidate("srflx", 4, "cli46.wan4")]))
    record["model"] = {"upload": {"duplex_read": False, "content_type": None, "duplex_in_prototype": False}}
    return m.RunData(record, site_log=rows["site_log"], echo_log=rows["echo_log"], doh_log=rows["doh_log"], stun_log=rows["stun_log"], proxy_log=rows["proxy_log"], dns_log=[])


def every_reader(rows: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """What every function of the matrix that takes a slice of the services log or of a proxy log reads of it (``rows`` is ``slices_of``'s result, or the same lists with the record of a worker in each)."""
    site, echo, doh, stun, proxy = rows["site_log"], rows["echo_log"], rows["doh_log"], rows["stun_log"], rows["proxy_log"]
    ours = run_data(rows)
    ports = verdict.fake_ports()
    road = m.cell_by_id("preconnect-socks5-proxy").road
    cell = m.cell_by_id("preconnect-http-proxy")
    reads: Dict[str, Any] = {
        "attempts.hint": m.attempts(site, HINT_NAME, "hint"), "attempts.site": m.attempts(site, DUAL, "site"), "attempt_readings": m.attempt_readings(site, ["dual", cells.HINT_DESTINATION]),
        "site_requests": m._site_requests(site), "model.accept_encoding.first": m.model_accept_encoding_first(site), "model.dictionary": m.model_dictionary(site), "model_readings": m.model_readings(ours),
        "check_model": m.check_model(ours, ours), "check_atyp": m.check_atyp(proxy, SITE, echo), "echo_of": m._echo_of(echo), "doh_names": m.doh_names(doh), "check_doh": m.check_doh(doh),
        "types_by_name": m.types_by_name(doh), "https_rr": m.https_rr_readings(doh, [cells.HINT_DESTINATION], {"tcp.h3hint": "ok/4/h2"}), "pre_dns_types": m.pre_dns_types(ours), "stun_sources": m.stun_sources(ours.record, stun),
        "check_order": m.check_order(proxy, SITE, site), "check_leak.cli46": m.check_leak(site, "cli46"), "check_leak.cli4": m.check_leak(site, "cli4"),
        "preconnect_reading": m.preconnect_reading(site), "real_request_transport": m.real_request_transport(site),
        "pre_accepts": [m.pre_accepts(site, plain) for plain in (False, True)], "accepts_before": [m.accepts_before(site, plain, visit) for plain in (False, True) for visit in (m.FENCE_VISIT, m.REAL_VISIT)],
        "peer": m.peer_reading(m.accepts_before(site, False, m.REAL_VISIT) or [], road, "clipx"),
        "proxy_openings": [m.proxy_openings(proxy, port) for port in (SITE, PLAIN, ECHO)], "pre_openings": [m.pre_openings(proxy, site, plain, ports) for plain in (False, True)],
        "authority_records": m.authority_records(ours), "h2_authority_readings": m.h2_authority_readings(proxy, SITE), "check_h2_authority": [m.check_h2_authority(proxy, SITE, engine=number) for number in (73, 74)],
        "connect_target": [m.connect_target_reading(proxy, SITE), m.check_connect_target(proxy, SITE)], "check_connect_refused": m.check_connect_refused(ours, ports), "check_connect_allowed": m.check_connect_allowed(proxy, SITE),
        "check_preconnect": m.check_preconnect(ours, ours), "check_preconnect_readings": m.check_preconnect_readings(cell, ours, ours, ports),
        "quic": [cells.quic_reading(site, 0, 0, host, port, n) for host, port in QUIC_READS for n in (1, 2)],
    }
    return reads


def raw_of(built: Built) -> Dict[str, List[Dict[str, Any]]]:
    """The lists of a run as they would be if no slicing left the record of a worker out: every record of the log of the services that the slice takes, with the records of the workers in each list, and the records of a run's proxies and the notes."""
    rows = built.services_rows
    keep = lambda services_of: [r for r in rows if r.get("service") in services_of or is_born(r)]      # noqa: E731
    return {"site_log": keep(m.SITE_SERVICES), "echo_log": keep(("echo",)), "doh_log": keep(("doh",)), "stun_log": keep(("stun",)), "proxy_log": [r for r in built.proxy_rows if r.get("proxy") in NAMES or r.get("proxy") is None]}


def test_what_the_scenario_gives_the_readers_is_not_empty(without: Built) -> None:
    reads = every_reader(m.slices_of(without.services_rows, [without.proxy_rows], NAMES))
    assert reads["attempts.hint"] == [4, 6] and reads["attempts.site"] == [6, 6] and reads["preconnect_reading"] == "handshake" and reads["check_atyp"] is None
    assert reads["model.accept_encoding.first"] == "gzip, deflate, br, zstd" and reads["h2_authority_readings"] == {"lit6": "unbracketed", "v6only": "bracketed"}
    assert reads["proxy_openings"] == [6, 2, 0] and reads["connect_target"][0] == "literal" and reads["check_leak.cli46"].signature == "leak.site ours=1 expected=0" and reads["check_leak.cli4"] is None
    assert reads["doh_names"].startswith("dual.test:A+AAAA") and reads["stun_sources"] == "srflx/udp/4/cli46.wan4<-name" and reads["echo_of"] == [6]
    assert [len(rows) for rows in reads["accepts_before"]] == [1, 1, 0, 1] and reads["peer"] == "exit" and [r for r in reads["quic"] if r["request"]]


@pytest.mark.parametrize("borns", BORNS[1:], ids=BORN_IDS[1:])
def test_every_function_of_the_matrix_that_reads_the_logs_leaves_a_worker_born_out_and_reads_the_same(without: Built, borns: Sequence[Tuple[str, str]], tmp_path: Path) -> None:
    built = build(tmp_path / "with", borns)
    expected = canon(every_reader(m.slices_of(without.services_rows, [without.proxy_rows], NAMES)))
    sliced = m.slices_of(built.services_rows, [built.proxy_rows], NAMES)
    assert canon(every_reader(sliced)) == expected, "on the slices of a run"
    raw = raw_of(built)
    assert any(is_born(r) for r in raw["site_log"]) == any(log == "services" for log, _place in borns) and any(r.get("proxy") is None for r in raw["proxy_log"]) == any(log == "proxy" for log, _place in borns)
    assert canon(every_reader(raw)) == expected, "on lists that hold the record of the worker"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the readers of the cells and of the executor of the preconnect

class QuicTab(cells.Tab):
    """A page of a site that serves over h2 until the visit ``quic_from`` and over QUIC from it, writing in the services log what it served; ``borns`` are the ``(visit, phase)`` where a worker is born."""

    def __init__(self, logs: Logs, borns: Sequence[Tuple[int, str]], quic_from: int = 3, handshake_at: int = 2) -> None:
        self.logs, self.borns, self.quic_from, self.handshake_at = logs, borns, quic_from, handshake_at
        self.url: Optional[str] = None
        self.now = 0.0

    def born(self, n: int, phase: str) -> None:
        if (n, phase) in self.borns:
            self.logs.born("services")

    def goto(self, url: str) -> Optional[str]:
        n = int(url.rsplit("v=", 1)[1])
        self.url, self.now = url, self.now + 1.0
        self.born(n, "before")
        if n == self.handshake_at:
            self.logs.service(dict(_site("handshake", transport="quic", alpn="h3", host=DUAL)[1]))
        self.born(n, "between")
        quic = n >= self.quic_from
        self.logs.service(dict(_site("request", transport="quic" if quic else "tcp", alpn="h3" if quic else "h2", host="%s:%d" % (DUAL, SITE), path=services.FAMILY_PATH, query="?v=%d" % n, conn=None,
                                     accept_encoding=None, available_dictionary=None)[1]))
        self.born(n, "after")
        return None

    def current_url(self) -> Optional[str]:
        return self.url

    def page_eval(self, code: str) -> Any:
        assert code == cells.READ_JS and self.url is not None
        protocol = "h3" if int(self.url.rsplit("v=", 1)[1]) >= self.quic_from else "h2"
        return {"uri": self.url, "text": json.dumps({"family": 6, "protocol": protocol}), "hop": protocol}

    def pause(self) -> None:
        pass


QUIC_BORNS = [(), ((0, "start"),), ((1, "before"),), ((2, "between"),), ((3, "after"),), ((4, "after"),), ((0, "start"), (1, "before"), (2, "between"), (3, "after"), (4, "after"))]


@pytest.mark.parametrize("borns", QUIC_BORNS, ids=["none", "before-the-first-mark", "before-visit-1", "between-handshake-and-request-of-2", "after-visit-3", "after-the-last", "everywhere"])
def test_the_visits_that_wait_for_quic_in_the_log_of_the_sites_are_the_same_with_a_worker_born_in_it(borns: Sequence[Tuple[int, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def visits(folder: Path, born: Sequence[Tuple[int, str]]) -> Tuple[str, str]:
        logs = Logs(folder)
        if (0, "start") in born:
            logs.born("services")
        tab = QuicTab(logs, born)
        case = cells.parse_case({"name": "unit", "destinations": ["dual"], "site_port": SITE, "h3_visits": 4, "site_log": str(logs.services_path), "quic_road": True}, "ours")
        record = cells.new_record("ours", "unit")
        cells.visit_destination(tab, case, record, "default", "dual", lambda: tab.now)
        return canon(record["visits"]), canon([r for r in logs.services_rows() if not is_born(r)])

    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 0.0)
    expected = visits(tmp_path / "without", ())
    rows = json.loads(expected[0])
    assert [(r["n"], r["protocol"], r["quic"]["request"]) for r in rows] == [(1, "h2", False), (2, "h2", False), (3, "h3", True), (4, "h3", True)]
    assert visits(tmp_path / "with", borns) == expected


@pytest.mark.parametrize("plain", [False, True], ids=["https", "http"])
@pytest.mark.parametrize("at", [None, "start", "pause", "between", "end"])
def test_the_executor_of_the_preconnect_counts_the_connections_and_the_requests_of_the_site_log_without_a_worker_born(plain: bool, at: Optional[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``run_preconnect`` waits for a connection of ``pre.test`` and for each request in the log of the sites by counting the records of its own kind: the note of a worker born between two looks does not move a count."""
    def run(folder: Path, born_at: Optional[str]) -> Tuple[List[str], List[str], str]:
        logs = Logs(folder)
        seen: List[str] = []
        def connection(conn: int) -> None:
            if plain:
                logs.service(dict(S("plain", "accept", transport="tcp", family=4, conn=conn, port=PLAIN, client="unknown", source=EXIT4)[1]))
            else:
                logs.service(dict(_site("accept", family=4, conn=10 + conn, source=EXIT4)[1]))
                logs.service(dict(_site("handshake", family=4, host=PRE, conn=10 + conn)[1]))

        def born(place: str) -> None:
            if born_at == place:
                logs.born("services")

        class Tab(cells.Tab):
            def goto(self, url: str) -> None:
                born("start")
                seen.append("goto " + url)

            def pause(self) -> None:      # the connection of the preconnect arrives after the load
                seen.append("wait")
                born("pause")
                connection(2)

            def page_eval(self, code: str) -> Any:
                url = re.search(r'fetch\("([^"]+)"', code).group(1)
                seen.append("fetch " + url)
                visit = int(url.rsplit("v=", 1)[1])
                if visit == m.REAL_VISIT:
                    born("between")
                logs.service(dict(_site("request", family=4, alpn="h2", host=PRE if visit == m.REAL_VISIT else DUAL, path=services.FAMILY_PATH, query="?v=%d" % visit, conn=1, accept_encoding=None, available_dictionary=None)[1]))
                if visit == m.REAL_VISIT:
                    born("end")
                return True

        connection(1)      # of another run of the lab
        monkeypatch.setattr(m, "_launch", lambda side, case, record, stack: SimpleNamespace(default=Tab()))
        cell = m.cell_by_id("preconnect-socks5-proxy-plain" if plain else "preconnect-socks5-proxy")
        record = m.run_preconnect("ours", m.build_case(cell, verdict.fake_ports(), "ca.pem", "g.mmdb"), logs.services_path)
        return seen, record["errors"], canon([r for r in logs.services_rows() if not is_born(r)])

    expected = run(tmp_path / "without", None)
    assert expected[1] == [] and [step.split(" ")[0] for step in expected[0]] == ["goto", "wait", "fetch", "fetch"]
    assert run(tmp_path / "with", at) == expected


# ---------------------------------------------------------------------------------------------------------------------------------------------- the verdicts of the cells

def with_born(rows: Sequence[Dict[str, Any]], born: Dict[str, Any], places: Sequence[str]) -> List[Dict[str, Any]]:
    """``rows`` with the record of a worker inserted at each of ``places``, numbered as the log of the services numbers it (it takes the ``seq`` of the record it comes before, and every later record moves by one)."""
    out = [dict(r) for r in rows]
    numbered = any("seq" in r for r in out)
    for place in places:
        at = {"start": 0, "middle": len(out) // 2, "end": len(out)}[place]
        record = dict(born)
        if numbered:
            record["seq"] = out[at]["seq"] if at < len(out) else max(int(r["seq"]) for r in out) + 1
            for r in out[at:]:
                r["seq"] = int(r["seq"]) + 1
        else:
            record.pop("seq", None)
        out.insert(at, record)
    return out


def born_in(run: m.RunData, places: Sequence[str], services_born: Dict[str, Any], proxy_born: Dict[str, Any]) -> m.RunData:
    """The run with the record of a worker in each list that comes from the services log (``site``, ``echo``, ``doh``, ``stun``) and in the proxy log."""
    return dataclasses.replace(run, site_log=with_born(run.site_log, services_born, places), echo_log=with_born(run.echo_log, services_born, places), doh_log=with_born(run.doh_log, services_born, places),
                               stun_log=with_born(run.stun_log, services_born, places), proxy_log=with_born(run.proxy_log, proxy_born, places))


@pytest.fixture(scope="module")
def born_records(tmp_path_factory: pytest.TempPathFactory) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    logs = Logs(tmp_path_factory.mktemp("born"))
    logs.born("services")
    logs.born("proxy")
    return [r for r in logs.services_rows() if is_born(r)][0], logs.proxy_rows()[0]


Judge = Callable[[Dict[str, m.RunData]], m.CellResult]
Scenario = Tuple[Dict[str, m.RunData], Judge, List[str]]


def judging(cell_id: str, zone_of: Callable[[str], Optional[str]] = lambda address: None) -> Callable[[m.RunData, Dict[str, m.RunData]], m.CellResult]:
    cell = m.cell_by_id(cell_id)
    return lambda ours, refs: m.judge_cell(cell, ours, refs, verdict.fake_ports(), zone_of)


def scenarios(rows: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Callable[[], Tuple[str, Dict[str, m.RunData], List[str]]]]:
    """Each scenario: ``(the cell, its runs by name (``ours`` and the references), the signatures of the differences it must read)``; the logs of the runs are those of the scenario of the lab where the verdict lets them speak."""
    def direct() -> Tuple[str, Dict[str, m.RunData], List[str]]:
        cell = m.cell_by_id("direct-cli46")
        ours = verdict.run(verdict.standard_record(), verdict.declared(1), site_log=rows["site_log"], echo_log=rows["echo_log"], stun_log=rows["stun_log"], doh_log=rows["doh_log"])
        refs = {name: dataclasses.replace(run, site_log=rows["site_log"], echo_log=rows["echo_log"]) for name, run in verdict.refs_for(cell, verdict.standard_record()).items()}
        return cell.id, {"ours": ours, **refs}, []

    def hint(won: Any, signatures: List[str]) -> Callable[[], Tuple[str, Dict[str, m.RunData], List[str]]]:
        def make() -> Tuple[str, Dict[str, m.RunData], List[str]]:
            return "e4-sym", {"ours": verdict.run(won, verdict.declared(1), site_log=verdict.IPV6_ONLY), m.cell_by_id("e4-sym").ref_family.id: verdict.run(verdict.RETAIL_WON, verdict.declared(1), site_log=verdict.IPV4_FIRST)}, signatures
        return make

    def socks5(declared_v6: int, doh_types: Sequence[str], signatures: List[str]) -> Callable[[], Tuple[str, Dict[str, m.RunData], List[str]]]:
        def make() -> Tuple[str, Dict[str, m.RunData], List[str]]:
            rec = verdict.standard_record()
            connect = [{"command": "CONNECT", "port": SITE, "atyp": 4, "outcome": "ok"}]
            doh = [{"service": "doh", "type": "A", "name": "dual.test"}, {"service": "doh", "type": "AAAA", "name": "dual.test"}] + verdict.lab_rows(rec, tuple(doh_types))
            ours = verdict.run(rec, verdict.declared(declared_v6), proxy_log=connect, echo_log=[{"service": "echo", "family": 6, "host": "icanhazip.com"}], doh_log=doh if "AAAA" in doh_types else doh[:1] + verdict.lab_rows(rec, ("A",)))
            return "proxy-socks5-both-v6first", {"ours": ours, "cli46/standard": verdict.run(verdict.standard_record())}, signatures
        return make

    def context_a(proxy_log: List[Dict[str, Any]], site_log: List[Dict[str, Any]], signatures: List[str]) -> Callable[[], Tuple[str, Dict[str, m.RunData], List[str]]]:
        def make() -> Tuple[str, Dict[str, m.RunData], List[str]]:
            ours = verdict.record([verdict.visit("dual", 4, context="socks5v4"), verdict.visit("dual", 4, context="httpv4")])
            retail_site = [{"service": "site", "event": "accept", "port": SITE, "family": 4, "client": "cli4"}]
            return "context-a", {"ours": verdict.run(ours, verdict.declared(1), proxy_log=proxy_log, site_log=site_log), "cli4/dual-only": verdict.run(verdict.record([verdict.visit("dual", 4)]), site_log=retail_site)}, signatures
        return make

    def preconnect(cell_id: str, late: int, signatures: List[str]) -> Callable[[], Tuple[str, Dict[str, m.RunData], List[str]]]:
        def make() -> Tuple[str, Dict[str, m.RunData], List[str]]:
            cell = m.cell_by_id(cell_id)
            runs = {"ours": verdict.ours_preconnect(cell_id, ahead=1, late=late), cell.ref_family.id: verdict.retail_preconnect(cell_id.endswith("-plain"))}
            if not cell_id.endswith("-plain"):
                runs[verdict.plain_reference_of(cell).id] = verdict.retail_preconnect(True)      # the retail run of the plain twin: the reference of the cells that read https://pre.test
            return cell_id, runs, signatures
        return make

    def model() -> Tuple[str, Dict[str, m.RunData], List[str]]:
        cell = m.cell_by_id("remote-cli46")
        mine, theirs = verdict.standard_record(), verdict.standard_record()
        mine["model"] = theirs["model"] = {"upload": {"duplex_read": False, "content_type": None, "duplex_in_prototype": False}}
        requests = [r for r in rows["site_log"] if r.get("event") == "request" and r.get("service") == "site"]
        return cell.id, {"ours": verdict.run(mine, verdict.declared(1), site_log=requests), cell.ref_family.id: verdict.run(theirs, site_log=requests)}, []

    def allowed(log: List[Dict[str, Any]], signatures: List[str]) -> Callable[[], Tuple[str, Dict[str, m.RunData], List[str]]]:
        def make() -> Tuple[str, Dict[str, m.RunData], List[str]]:
            cell = m.cell_by_id("e2-https-connect-allowed")
            return cell.id, {"ours": verdict.run(verdict.standard_record(), proxy_log=log), cell.ref_family.id: verdict.run(verdict.standard_record())}, signatures
        return make

    made: Dict[str, Callable[[], Tuple[str, Dict[str, m.RunData], List[str]]]] = {
        "direct-cli46": direct,
        "hint-agree": hint(verdict.OURS_WON, []), "hint-http3-over-ipv4": hint(verdict.hint_visits((6, "h2"), (4, "h3"), (4, "h3")), ["h3.h3hint ours=h3/4 retail=h3/6"]),
        "socks5-agree": socks5(1, ("A", "AAAA"), []), "socks5-declares-0-and-asks-A-only": socks5(0, ("A",), ["declaration.v6 ours=0 expected=1", "doh.types ours=A expected=A+AAAA"]),
        "context-a-agree": context_a([{"command": "CONNECT", "port": SITE, "atyp": 1, "outcome": "ok"}], [{"service": "site", "client": "unknown"}], []),
        "context-a-order": context_a([{"command": "CONNECT", "port": SITE, "atyp": 4, "outcome": "family_not_allowed"}, {"command": "CONNECT", "port": SITE, "atyp": 1, "outcome": "ok"}], [{"service": "site", "client": "unknown"}],
                                     ["order.atyp ours=6,4 retail=4"]),
        "context-a-leak": context_a([{"command": "CONNECT", "port": SITE, "atyp": 1, "outcome": "ok"}], [{"service": "site", "client": "cli46", "family": 6}], ["leak.site ours=1 expected=0"]),
        "model": model,
        "connect-allowed": allowed([verdict.http_connect("lit6")], []), "connect-refused-by-the-proxy": allowed([{**verdict.http_connect("lit6"), "outcome": "connect_port_not_allowed"}], ["connect.allowed ours=connect_port_not_allowed expected=ok"]),
    }
    for cell_id in verdict.PRECONNECT_CELLS:
        made["preconnect-agree/" + cell_id] = preconnect(cell_id, 0, [])
        made["preconnect-late/" + cell_id] = preconnect(cell_id, 1, ["preconnect.reuse ours=2 retail=1", "preconnect.openings ours=2 expected=1"])
    return made


def verdict_of(cell_id: str, runs: Dict[str, m.RunData]) -> m.CellResult:
    refs = {name: run for name, run in runs.items() if name != "ours"}
    zone = {m.address_seen("cli46", 6): "Europe/Lisbon"}.get if cell_id in ("direct-cli46", "remote-cli46") else (lambda address: None)
    return m.judge_cell(m.cell_by_id(cell_id), runs["ours"], refs, verdict.fake_ports(), zone)


CASES = list(scenarios({"site_log": [], "echo_log": [], "doh_log": [], "stun_log": [], "proxy_log": []}))


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("places", [("start",), ("middle",), ("end",), PLACES], ids=["start", "middle", "end", "everywhere"])
def test_a_cell_is_judged_the_same_with_the_record_of_a_worker_in_the_logs_of_its_runs(name: str, places: Sequence[str], without: Built, born_records: Tuple[Dict[str, Any], Dict[str, Any]]) -> None:
    rows = m.slices_of(without.services_rows, [without.proxy_rows], NAMES)
    cell_id, runs, signatures = scenarios(rows)[name]()
    expected = verdict_of(cell_id, runs)
    assert [d.signature for d in expected.differences] == signatures and expected.reference_problems == [], (name, expected)
    services_born, proxy_born = born_records
    crowded = {run_name: born_in(run, places, services_born, proxy_born) for run_name, run in runs.items()}
    assert all(any(is_born(r) for r in run.site_log) and any(r.get("proxy") is None for r in run.proxy_log) for run in crowded.values()), "the record of a worker is in every list of every run"
    assert canon(verdict_of(cell_id, crowded)) == canon(expected)


@pytest.mark.parametrize("places", [("start",), ("middle",), ("end",), PLACES], ids=["start", "middle", "end", "everywhere"])
def test_the_diagnosis_of_the_h2_authority_and_the_refusal_of_the_connect_are_judged_the_same_with_the_record_of_a_worker_in_the_proxy_log(places: Sequence[str], born_records: Tuple[Dict[str, Any], Dict[str, Any]],
                                                                                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    verdict.sealed_to(monkeypatch, 73)
    diagnosis = m.diagnosis_by_id("d-h2-authority-of-an-ipv6-literal")
    services_born, proxy_born = born_records
    for log, signatures in (([verdict.bare(), verdict.named()], [verdict.LIT6_UNBRACKETED, verdict.V6ONLY_NAME]), ([verdict.bracketed(), verdict.bracketed()], [])):
        ours = m.RunData(verdict.record(), proxy_log=log)
        expected = m.judge_diagnosis(diagnosis, ours, verdict.fake_ports())
        assert [d.signature for d in expected.differences] == signatures
        assert canon(m.judge_diagnosis(diagnosis, born_in(ours, places, services_born, proxy_born), verdict.fake_ports())) == canon(expected)
    for outcome, columns in ((verdict.EMPTY_RESPONSE, []), ("error:NS_ERROR_PROXY_FORBIDDEN", ["connect.error ours=NS_ERROR_PROXY_FORBIDDEN expected=empty-response"])):
        refused = verdict.refused_run((verdict.REFUSED_ROW,), outcome)
        assert [d.signature for d in m.check_connect_refused(refused, verdict.fake_ports())] == columns
        assert canon(m.check_connect_refused(born_in(refused, places, services_born, proxy_born), verdict.fake_ports())) == canon(m.check_connect_refused(refused, verdict.fake_ports()))

"""The diagnostic measures ``d-m131-*`` of the dual-stack matrix (``_dualstack_matrix.MEASURES``) are runs of the lab that a diagnosis reads: they land in the JSON report of their part and nowhere else.

Held here: they are not cells and not references of any cell, so nothing of them reaches a verdict or a known difference; each is whole in one part of the division and no part is longer than 15 minutes on Linux (the seconds of the
estimates in ``tests/gates/dualstack_run_seconds.json``) nor on Windows; the lab's proxy with a login has it in the case of ours (as a user of the wrapper gives it) and in the file of the measure of retail, never in the case of
retail nor in a report; and what the report says of each kind is read from the records of the lab's servers (the questions of the DNS by type, the CONNECTs of a proxy by the header and the status, the connections of the site by port, name and address).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _dualstack_matrix as m
import _dualstack_mozlog as mozlog
import _dualstack_proxies as proxies
import _dualstack_services as services

pytestmark = pytest.mark.unit

GATES = Path(__file__).resolve().parent / "gates"
FIFTEEN_MINUTES = 15 * 60
PORTS = m.Ports(9000, 9443, 3478, 7000, {r.name: ("10.9.9.9", 41000 + n) for n, r in enumerate(m.all_roads())}, 8081, 8082)
RUNS = [run for measure in m.MEASURES for run in measure.runs]


def test_every_measure_is_named_d_m131_and_has_a_retail_run_and_a_run_of_ours_and_is_not_a_cell():
    assert [measure.id for measure in m.MEASURES] == ["d-m131-preconnect-h2", "d-m131-preconnect-auth-http", "d-m131-preconnect-auth-https", "d-m131-svcb-target", "d-m131-websocket", "d-m131-ech"]
    assert all(run.id.startswith("d-m131-") for run in RUNS) and len({run.name for run in RUNS}) == len(RUNS) == 16
    assert {run.side for run in RUNS} == {"retail", "ours"} and all({r.side for r in measure.runs} == {"retail", "ours"} for measure in m.MEASURES)
    assert not [c.id for c in m.cells_catalogue() if c.id.startswith("d-m131")] and not [r.id for c in m.cells_catalogue() for r in c.references if "m131" in r.id], "a measure is no cell and no reference of a cell: nothing of it is judged"
    assert set(mozlog.M131_RUNS) == {run.name for run in RUNS}, "each run of a measure is logged (MOZ_LOG)"
    assert all(mozlog.RUN_MODULES[run.name] == mozlog.MOZ_LOG for run in RUNS)


def test_no_known_difference_and_no_exception_names_a_measure():
    text = "".join(path.read_text(encoding="utf-8") for path in GATES.glob("dualstack_*.json") if path.name != "dualstack_run_seconds.json")
    assert "m131" not in text, "the measures have no entry in the known differences or the other files of the verdict"


def test_the_kinds_the_runs_read_and_the_executor_each_has():
    by_id = {measure.id: measure for measure in m.MEASURES}
    assert {run.kind for run in by_id["d-m131-preconnect-h2"].runs} == {m.KIND_PRECONNECT} and all(run.executor == m.EXECUTOR_PRECONNECT for run in by_id["d-m131-preconnect-h2"].runs)
    assert {run.kind for measure in m.MEASURES for run in measure.runs if run.kind != m.KIND_PRECONNECT} == {m.KIND_AUTH, m.KIND_SVCB, m.KIND_WEBSOCKET, m.KIND_ECH}
    assert all(run.executor == m.EXECUTOR_MEASURE for run in RUNS if run.kind != m.KIND_PRECONNECT)
    h2 = {run.side: run for run in by_id["d-m131-preconnect-h2"].runs}
    assert h2["ours"].road == m.H2_ROAD and h2["retail"].road == m.H2_ROAD, "the preconnect behind the h2 proxy: ours by the session road, retail through the same proxy"


def test_the_svcb_and_websocket_measures_have_retail_direct_and_ours_behind_the_proxies_the_brief_names():
    svcb = {run.id: run for measure in m.MEASURES if measure.id == "d-m131-svcb-target" for run in measure.runs}
    assert {k: (r.side, r.road.kind if r.road else None) for k, r in svcb.items()} == {"d-m131-svcb-target-direct": ("retail", None), "d-m131-svcb-target-http": ("ours", proxies.HTTP),
                                                                                       "d-m131-svcb-target-https": ("ours", proxies.HTTPS), "d-m131-svcb-target-socks5": ("ours", proxies.SOCKS5)}
    ws = {run.id: run for measure in m.MEASURES if measure.id == "d-m131-websocket" for run in measure.runs}
    assert {k: (r.side, r.road.kind if r.road else None) for k, r in ws.items()} == {"d-m131-websocket-direct": ("retail", None), "d-m131-websocket-http": ("ours", proxies.HTTP), "d-m131-websocket-https": ("ours", proxies.HTTPS)}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the parts

@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_each_measure_is_whole_in_one_part_and_no_part_is_over_fifteen_minutes(platform):
    parts = m.plan_parts(m.cells_catalogue(), 8, platform, measures=m.MEASURES)
    placed = [measure.id for part in parts for measure in part.measures]
    assert sorted(placed) == sorted(measure.id for measure in m.MEASURES), "each measure is in exactly one part"
    names = [name for part in parts for name, _visits in part.named_runs]
    assert all(run.name in names for run in RUNS)
    if platform == "linux":
        seconds = json.loads((GATES / "dualstack_run_seconds.json").read_text(encoding="utf-8"))["seconds"]
        assert all(run.name in seconds for run in RUNS), "each run has seconds: measured, or the estimate that the source of the file says is one"
        heaviest = max(sum(seconds.get(name, max(seconds.values())) for name, _visits in part.named_runs) for part in parts)
        assert heaviest < FIFTEEN_MINUTES, "the heaviest part weighs %.0f s by the seconds of the file" % heaviest


def test_the_division_without_the_measures_is_the_one_that_was():
    assert m.plan_parts(m.cells_catalogue(), 8, "linux") == m.plan_parts(m.cells_catalogue(), 8, "linux", measures=()), "a caller that asks for no measures gets the division of the cells and the diagnoses"
    assert all(not part.measures for part in m.plan_parts(m.cells_catalogue(), 8, "linux"))


def test_the_estimates_of_the_seconds_of_the_measures_say_so_in_the_source_of_the_file():
    data = json.loads((GATES / "dualstack_run_seconds.json").read_text(encoding="utf-8"))
    assert "ESTIMATES" in data["source"] and "d-m131-" in data["source"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the login of the proxy of the lab

def test_the_proxies_with_a_login_are_two_roads_and_carry_it_and_the_ones_without_do_not():
    auth = [r for r in m.all_roads() if r.credentials]
    assert sorted(r.name for r in auth) == ["http-v4first-auth", "https-v4first-auth"] and all(r.name.endswith("-auth") for r in auth)
    configs = {c["name"]: c for c in m.proxy_configs("px", "10.0.0.1", ("cert", "key"), site_port=1) + m.proxy_configs("host", "10.0.0.1", ("cert", "key"), site_port=1)}
    assert all((configs[r.name]["user"], configs[r.name]["password"]) == m.PROXY_LOGIN for r in auth if r.name in configs)
    assert not [c for name, c in configs.items() if "user" in c and not name.endswith("-auth")], "no other proxy asks for a login"


def test_ours_has_the_login_in_the_context_proxy_and_retail_has_it_in_no_case_file_but_in_the_file_of_its_measure():
    for measure in m.MEASURES:
        for run in measure.runs:
            case = m.measure_case(run, PORTS, "bundle.pem", "geoip.mmdb", "site.jsonl", platform="linux")
            text = json.dumps(case)
            assert case["name"] == run.name
            if run.kind != m.KIND_AUTH:
                assert "lab-pass" not in text, run.name
            elif run.side == "ours":
                (context,) = case["contexts"]
                assert (context["road"]["user"], context["road"]["password"]) == m.PROXY_LOGIN and "user" not in case["road"], "ours: the login is in the proxy of the context, as the wrapper's user gives it"
                assert cells.ours_proxy(context["road"])["username"] == m.PROXY_LOGIN[0]
            else:
                assert "lab-pass" not in text and "user" not in case["road"], "retail: the login is not in its case file: the prefs of a proxy cannot carry one (cells.retail_road_prefs)"
            params = m.measure_params(run, PORTS)
            assert params["kind"] == run.kind and params["site_port"] == PORTS.site
            if run.kind == m.KIND_AUTH:
                assert params["hosts"] == [services.PRE_HOST, services.M131_AUTH_NAME] and params["realm"] == proxies.PROXY_REALM
                assert ("login" in params) == (run.side == "retail"), "the login is in the measure of retail only: it puts it in the cache of its browser"
            else:
                assert "login" not in params


def test_the_retail_run_before_the_cache_is_not_run_and_says_why_and_the_key_comes_from_the_source():
    for measure in m.MEASURES:
        report = m.measure_report(measure, {}, PORTS)
        assert all(r == {"status": m.NOT_RUN, "why": "the run was not made"} for r in report["runs"].values())
        if any(run.kind == m.KIND_AUTH for run in measure.runs):
            assert report["retail_before_cache"] == {"status": m.NOT_RUN, "why": m.AUTH_BEFORE_CACHE_WHY} and "dialog" in m.AUTH_BEFORE_CACHE_WHY
            assert "nsHttpChannelAuthProvider.cpp" in report["identity_key_source"] and "724-727" in report["identity_key_source"]
        else:
            assert "retail_before_cache" not in report


# ---------------------------------------------------------------------------------------------------------------------------------------------- what the report reads of the records of the servers

def test_the_questions_of_the_dns_are_counted_by_type_for_the_names_asked():
    log = [{"name": "m131-wss.test", "type": "A"}, {"name": "m131-wss.test", "type": "AAAA"}, {"name": "m131-wss.test", "type": "HTTPS"}, {"name": "m131-wss.test", "type": "HTTPS"}, {"name": "other.test", "type": "A"}]
    assert m.question_counts(log, ["m131-wss.test", "m131-ws.test"]) == {"m131-wss.test": {"1": 1, "28": 1, "65": 2}, "m131-ws.test": {}}


def test_the_connects_of_a_proxy_are_listed_with_the_header_yes_or_no_and_the_status_and_summed():
    log = [{"command": "CONNECT", "proxy": "http-v4first-auth", "form": "h1", "outcome": "auth-failed", "status": 407, "proxy_authorization": False, "target_kind": "name", "port": 8080},
           {"command": "CONNECT", "proxy": "http-v4first-auth", "form": "h1", "outcome": "ok", "status": 200, "proxy_authorization": True, "target_kind": "name", "port": 8080},
           {"command": "GET", "proxy": "http-v4first-auth"}, {"command": "CONNECT", "proxy": "other", "status": 200, "proxy_authorization": True}]
    connects = m.connect_records(log, "http-v4first-auth")
    assert [(c["n"], c["status"], c["proxy_authorization"]) for c in connects] == [(1, 407, False), (2, 200, True)]
    assert m.connect_summary(connects) == {"connects": 2, "with_proxy_authorization": 1, "without_proxy_authorization": 1, "statuses": {"200": 1, "407": 1}}
    assert "lab-pass" not in json.dumps(connects) and "Basic" not in json.dumps(connects)


def test_the_connections_of_the_site_are_listed_with_port_name_and_address_reached():
    alt = PORTS.plain_page      # any port: the record carries the one the alt site was bound to
    log = [{"service": "alt", "event": "handshake", "transport": "tcp", "port": alt, "host": "alt.m131-svcb.test", "destination": "10.0.0.5", "alpn": "h2", "family": 4},
           {"service": "site", "event": "handshake", "transport": "tcp", "port": 443, "host": "m131-svcb.test", "destination": "10.0.0.5", "alpn": "h2", "family": 4},
           {"service": "alt", "event": "request", "port": alt, "host": "m131-svcb.test", "path": "/family", "query": "v=1", "alpn": "h2"},
           {"service": "site", "event": "websocket", "port": 443, "host": "m131-wss.test", "origin": "https://dual.test"}]
    seen = m.site_connections(log)
    assert [(h["service"], h["port"], h["sni"], h["destination"]) for h in seen["handshakes"]] == [("alt", alt, "alt.m131-svcb.test", "10.0.0.5"), ("site", 443, "m131-svcb.test", "10.0.0.5")]
    assert [(r["service"], r["port"], r["host"]) for r in seen["requests"]] == [("alt", alt, "m131-svcb.test")] and [(w["host"], w["origin"]) for w in seen["websockets"]] == [("m131-wss.test", "https://dual.test")]
    assert "alt" in m.SITE_SERVICES, "the records of the alt site reach the slice of the site's log of a run"


def test_the_names_of_the_measures_are_in_the_zone_and_the_alt_site_is_where_the_record_says():
    alt = PORTS.plain_page      # any port: the zone says the one it is given, the one the alt site was bound to
    zone = services.build_zone(alt_port=alt)
    assert all(name in zone for name in services.M131_NAMES) and "port=%d" % alt in zone[services.M131_SVCB_NAME]["HTTPS"][0]
    assert services.M131_SVCB_NAME in services.M131_NAMES and services.M131_SVCB_TARGET in services.M131_NAMES


def test_the_real_request_and_the_fence_of_the_auth_visits_have_visit_numbers_of_their_own():
    assert m.AUTH_VISIT_STEP >= 10 and {m.AUTH_VISIT_STEP * i + d for i in (1, 2) for d in (1, 8, 9)} == {11, 18, 19, 21, 28, 29}
    assert m.AUTH_VISIT_HOSTS[0] == services.PRE_HOST and m.AUTH_VISIT_HOSTS[1] == services.M131_AUTH_NAME, "visit 1 to pre.test on a fresh session, visit 2 to a new unique name in the same session"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the executors, with a page that answers from a table

class AnswerTab(cells.Tab):
    """A page that answers what the scripts of the measures ask: the document of a visit, the timing, the result of the real request and the events of a WebSocket."""

    def __init__(self, session: Any = None) -> None:
        self.session = session
        self.visited: List[str] = []
        self.url = None

    def goto(self, url: str):
        self.visited.append(url)
        self.url = url
        return None

    def current_url(self):
        return self.url

    def pause(self) -> None:
        pass

    def page_eval(self, code: str) -> Any:
        if code == cells.READ_JS:
            return {"uri": self.url, "text": json.dumps({"family": 4, "protocol": "h2"}), "hop": "h2", "timing": {"navigation": None, "resources": []}}
        if code == cells.TIMING_JS:
            return {"navigation": None, "resources": [{"name": "real", "nextHopProtocol": "h2"}]}
        if code == m.RESULT_READ_JS:
            return {"visit-1": "ok", "visit-2": "error:TypeError"}
        if code == m.WEBSOCKET_READ_JS:
            return {url: {"done": True, "events": [{"type": "open"}, {"type": "message", "data": services.WS_MESSAGE}, {"type": "close", "code": 1000}]} for url in self.urls}
        if "new WebSocket" in code:
            self.urls = getattr(self, "urls", []) + [code.rsplit("(", 1)[1].rstrip(")").strip('"')]
        return True


class Session:
    def __init__(self) -> None:
        self.calls: List[Any] = []

    def call(self, context: str, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
        self.calls.append(params)
        return {"value": '{"ok": true}'}


def _run_executor(monkeypatch, tmp_path, run, tab, new_tab=None) -> Dict[str, Any]:
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 0.05)
    monkeypatch.setattr(m, "_launch", lambda side, case, record, stack: (record.update({"launch": {"ok": True}}), cells.Opened(tab, new_tab))[1])
    site_log = tmp_path / "services.jsonl"
    site_log.write_text("", encoding="utf-8")
    case = m.measure_case(run, PORTS, "bundle.pem", "geoip.mmdb", str(site_log), platform="linux")
    if run.kind == m.KIND_PRECONNECT:      # the executor of the preconnect cells makes it (run.executor says so)
        return m.run_preconnect(run.side, case, site_log)
    return m.run_measure(run.side, case, m.measure_params(run, PORTS), site_log)


def test_the_auth_run_of_ours_visits_twice_in_one_tab_of_the_context_and_reports_what_the_page_saw_and_never_the_login(monkeypatch, tmp_path):
    run = next(r for r in RUNS if r.id == "d-m131-preconnect-auth-http" and r.side == "ours")
    tab = AnswerTab()
    roads: List[Any] = []
    record = _run_executor(monkeypatch, tmp_path, run, tab, lambda road: (roads.append(road), tab)[1])
    assert [r["kind"] for r in roads] == ["http"] and (roads[0]["user"], roads[0]["password"]) == m.PROXY_LOGIN, "the context carries the proxy with its login as the wrapper's user gives it"
    visits = record["measure"]["visits"]
    assert [v["host"] for v in visits] == [services.PRE_HOST, services.M131_AUTH_NAME] and [v["real_request"] for v in visits] == ["ok", "error:TypeError"]
    assert all(v["timing_after_request"]["resources"][0]["name"] == "real" for v in visits)
    assert any("/preconnect?v=11" in url for url in tab.visited) and any("/preconnect-name?name=%s&v=21" % services.M131_AUTH_NAME in url for url in tab.visited), tab.visited
    assert "lab-pass" not in json.dumps(record) and "identity" not in record["measure"], "no login in the record, and ours puts none in a cache"


def test_the_auth_run_of_retail_puts_the_login_in_the_cache_first_and_the_record_holds_the_key_and_not_the_login(monkeypatch, tmp_path):
    run = next(r for r in RUNS if r.id == "d-m131-preconnect-auth-https" and r.side == "retail")
    session = Session()
    record = _run_executor(monkeypatch, tmp_path, run, AnswerTab(session))
    (call,) = session.calls
    assert call["args"][0:5] == ["http", PORTS.proxies[run.road.name][0], PORTS.proxies[run.road.name][1], "basic", proxies.PROXY_REALM] and call["args"][-2:] == list(m.PROXY_LOGIN)
    assert record["measure"]["identity"] == cells.proxy_auth_key(PORTS.proxies[run.road.name][0], PORTS.proxies[run.road.name][1], proxies.PROXY_REALM)
    assert "lab-pass" not in json.dumps(record)


def test_the_svcb_run_navigates_to_the_name_with_the_record_and_the_websocket_run_opens_wss_and_ws_from_pages_of_its_own(monkeypatch, tmp_path):
    svcb = next(r for r in RUNS if r.id == "d-m131-svcb-target-direct")
    tab = AnswerTab()
    record = _run_executor(monkeypatch, tmp_path, svcb, tab)
    assert tab.visited == ["https://%s/family?v=1" % services.M131_SVCB_NAME] and record["measure"]["kind"] == m.KIND_SVCB and len(record["visits"]) == 1
    web = next(r for r in RUNS if r.id == "d-m131-websocket-http")
    tab = AnswerTab()
    record = _run_executor(monkeypatch, tmp_path, web, tab, lambda road: tab)
    sockets = record["measure"]["sockets"]
    assert sorted(sockets) == ["ws", "wss"] and sockets["wss"]["url"].startswith("wss://%s:" % services.M131_WSS_NAME) and sockets["ws"]["url"].startswith("ws://%s:" % services.M131_WS_NAME)
    assert [e["type"] for e in sockets["wss"]["events"]] == ["open", "message", "close"] and sockets["wss"]["events"][2]["code"] == 1000
    assert tab.visited[0].startswith("https://") and tab.visited[1].startswith("http://"), "the page of wss is https and the page of ws is plain http: no mixed content"


def test_a_preconnect_run_reads_the_timing_of_its_page_a_second_time_after_the_real_request(monkeypatch, tmp_path):
    run = next(r for r in RUNS if r.id == "d-m131-preconnect-h2" and r.side == "ours")
    tab = AnswerTab()
    record = _run_executor(monkeypatch, tmp_path, run, tab)
    assert record["timing_after_request"]["resources"][0]["name"] == "real", "the second read of the timing, made after the real request: the entry of that request is in it"
    assert run.executor == m.EXECUTOR_PRECONNECT


def test_the_report_of_each_measure_is_made_from_the_records_of_its_runs_and_says_what_each_kind_reads():
    site = [{"service": "site", "event": "handshake", "transport": "tcp", "host": services.PRE_HOST, "port": 9000, "conn": 1, "alpn": "h2", "family": 4, "destination": "10.0.0.5", "seq": 1},
            {"service": "site", "event": "accept", "transport": "tcp", "port": 9000, "conn": 1, "family": 4, "seq": 2},
            {"service": "site", "event": "request", "transport": "tcp", "host": services.PRE_HOST, "port": 9000, "conn": 1, "path": "/family", "query": "?v=99", "alpn": "h2", "seq": 3},
            {"service": "site", "event": "request", "transport": "tcp", "host": services.PRE_HOST, "port": 9000, "conn": 1, "path": "/family", "query": "?v=98", "alpn": "h2", "seq": 4}]
    proxy = [{"command": "CONNECT", "proxy": r.name, "form": "h2", "outcome": "ok", "status": 200, "proxy_authorization": True, "target_kind": "name", "target": services.PRE_HOST, "port": 9000} for r in m.all_roads() if r.name == m.H2_ROAD.name]
    dns = [{"name": services.M131_SVCB_NAME, "type": "HTTPS"}, {"name": services.M131_WSS_NAME, "type": "A"}, {"name": services.M131_ECH_NAME, "type": "HTTPS"}]
    for measure in m.MEASURES:
        runs = {run.name: m.RunData(record={"launch": {"ok": True}, "errors": [], "visits": [], "measure": {"kind": run.kind, "visits": [{"visit": 1, "host": services.PRE_HOST}]}, "timing_after_request": {"navigation": None, "resources": []}},
                                    site_log=site, proxy_log=proxy, dns_log=dns, doh_log=[]) for run in measure.runs}
        report = m.measure_report(measure, runs, PORTS)
        json.dumps(report)      # a report is JSON
        for run in measure.runs:
            item = report["runs"][run.name]
            assert item["run"] == run.name and item["side"] == run.side and item["timing_after_request"] == {"navigation": None, "resources": []}
            if run.kind == m.KIND_PRECONNECT:
                assert {"pre", "accepts_before_fence", "accepts_up_to_real_request", "openings", "real_request_transport", "h2"} <= set(item["preconnect"])
            elif run.kind == m.KIND_AUTH:
                assert [v["host"] for v in item["auth"]["visits"]] == [services.PRE_HOST, services.M131_AUTH_NAME] and "summary" in item["auth"] and "connects" in item["auth"]
            else:
                asked = {m.KIND_SVCB: services.M131_SVCB_NAME, m.KIND_ECH: services.M131_ECH_NAME}.get(run.kind, services.M131_WSS_NAME)
                assert {"sites", "connects", "questions"} <= set(item) and item["questions"]["dns"][asked] and ("client_hellos" in item) == (run.kind == m.KIND_ECH)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the ECH measure

def test_the_ech_measure_is_a_retail_run_direct_and_two_runs_of_ours_behind_socks5_and_http_and_its_name_has_the_record_with_ech_and_no_port():
    (measure,) = [x for x in m.MEASURES if x.id == "d-m131-ech"]
    assert {run.name: (run.side, run.road.kind if run.road else None) for run in measure.runs} == {"retail-d-m131-ech-direct": ("retail", None), "ours-d-m131-ech-socks5": ("ours", proxies.SOCKS5), "ours-d-m131-ech-http": ("ours", proxies.HTTP)}
    zone = services.build_zone()
    record = zone[services.M131_ECH_NAME]
    assert record["A"] == [services.STUN4] and record["AAAA"] == [services.STUN6], "the addresses of the recorder of the first record, not those of the site"
    (text,) = record["HTTPS"]
    import _dualstack_ech as ech
    assert text == "1 . alpn=h2 ech=%s" % ech.ech_param_text() and "port=" not in text, "an ech parameter and no port: a client that connects to 443 is reading ECH"
    assert services.M131_ECH_NAME not in services.M131_NAMES, "the certificate of the site does not name it: nothing answers TLS there"
    assert services.default_plan().ech == (services.STUN4, services.STUN6) and services.default_plan().ech_port == services.HTTPS_PORT and services.loopback_plan().ech == ()


def test_the_report_of_the_ech_runs_lists_each_client_hello_with_its_name_its_alpn_and_its_ech_and_says_when_the_bytes_were_no_hello():
    log = [{"service": "ech", "event": "client_hello", "dst": ["198.51.100.131", 443], "sni": "ech-public.test", "alpn": ["h2", "http/1.1"], "ech": {"type": 0, "config_id": 90}, "ech_kind": "real"},
           {"service": "site", "event": "request"},
           {"service": "ech", "event": "client_hello", "dst": ["198.51.100.131", 443], "error": "TLS record: too short"}]
    seen = m.client_hellos(log)
    assert [(h["n"], h["sni"], h["alpn"], h["ech_kind"]) for h in seen] == [(1, "ech-public.test", ["h2", "http/1.1"], "real"), (2, None, None, None)] and seen[1]["error"] == "TLS record: too short" and "ech" in m.SITE_SERVICES


def test_the_ech_run_navigates_to_the_name_and_an_error_of_the_network_is_its_outcome(monkeypatch, tmp_path):
    run = next(r for r in RUNS if r.id == "d-m131-ech-socks5")
    tab = AnswerTab()
    record = _run_executor(monkeypatch, tmp_path, run, tab)
    assert tab.visited == ["https://%s/" % services.M131_ECH_NAME] and record["measure"]["kind"] == m.KIND_ECH and len(record["visits"]) == 1

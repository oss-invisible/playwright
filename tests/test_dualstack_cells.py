"""The executor of one cell of the dual-stack matrix (``_dualstack_cells``) does what its docstring says, with no browser.

What is held:

* the case: its defaults, the ports a destination needs, and a refusal (with where, what and how to correct it) for a key it does not read, a destination it does not know, a declaration or a context on the retail side;
* the visits: the address of each destination (``?v=n``, no port for the hint site at 443, the IPv6 literal in brackets), the code of Firefox's error page, what a document says, and the rule of the extra visits that
  looks for HTTP/3 (a count: it stops one visit after the first h3, at the budget, and at anything that is not ``ok``);
* the candidates of WebRTC: the parse of an ICE line, the class of an address from the plan of the lab (``mdns``, ``<client>.lan4``, ``<router>.wan4``, ``private``, ``other``), the relations between candidates, and that no
  address of any kind reaches the output (the sources hold no address as text, an error is redacted);
* the roads: the prefs the retail browser is given for each kind of proxy, the ``proxy`` of the wrapper, the environment of the core's process;
* the script of the page as text (the same text on every side, no timer, the gathering ends at an event) and its answer unwrapped;
* a whole measurement on a fake tab (visits, the extra visits, an error page, WebRTC, the session, a reading that fails is ``unmeasured``), and a launch that fails (ours and retail) written as ``launch.ok = false`` with no visit.
"""
from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _dualstack_services as services

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def no_settling_deadline(monkeypatch):
    """A fake tab does not change by itself: the deadline of the wait for an error page is over at the first look, so a test that has none does not wait for it."""
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 0.0)

HERE = Path(__file__).resolve().parent
QUIC_DEADLINE_DEFAULT = cells.QUIC_DEADLINE_S
HTTP3_PREF = "network.http.http3.disable_when_third_party_roots_found"
SITE_PORT = 40001
HINT_PORT = 443
STUN_PORT = 40002


def case_of(**changes: Any) -> Dict[str, Any]:
    raw: Dict[str, Any] = {"name": "unit", "destinations": ["dual", "lit6"], "site_port": SITE_PORT}
    raw.update(changes)
    return raw


def parsed(side: str = "ours", **changes: Any) -> Dict[str, Any]:
    return cells.parse_case(case_of(**changes), side)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the case

def test_a_case_has_its_defaults():
    case = parsed()
    assert case["road"] == {"kind": "direct"} and case["h3_visits"] == 0 and case["webrtc"] is None and case["session"] is False
    assert case["prefs"] == {} and case["contexts"] == [] and case["declaration"] is None and case["seed"] == cells.DEFAULT_SEED
    assert case["site_port"] == SITE_PORT and "hint_port" not in case


def test_the_ports_a_destination_needs_are_asked_for():
    with pytest.raises(cells.CaseError, match="site_port"):
        cells.parse_case({"name": "x", "destinations": ["dual"]}, "ours")
    with pytest.raises(cells.CaseError, match="hint_port"):
        cells.parse_case({"name": "x", "destinations": ["h3hint"]}, "ours")
    assert cells.parse_case({"name": "x", "destinations": ["h3hint"], "hint_port": HINT_PORT}, "ours")["hint_port"] == HINT_PORT
    # a destination of a context needs the port too
    with pytest.raises(cells.CaseError, match="site_port"):
        cells.parse_case({"name": "x", "contexts": [{"name": "c", "road": {"kind": "direct"}, "destinations": ["dual"]}]}, "ours")


@pytest.mark.parametrize("changes, text", [
    ({"typo": 1}, "typo"),
    ({"destinations": ["dual", "nowhere"]}, "nowhere"),
    ({"destinations": ["dual", "dual"]}, "twice"),
    ({"road": {"kind": "ftp", "host": "h", "port": 1}}, "ftp"),
    ({"road": {"kind": "socks5", "host": "h"}}, "port"),
    ({"road": {"kind": "socks5", "host": "h", "port": 1, "user": "u"}}, "user and password"),
    ({"road": {"kind": "direct", "host": "h"}}, "direct"),
    ({"h3_visits": -1}, "h3_visits"),
    ({"webrtc": {"stun": ["name"]}}, "stun_port"),
    ({"webrtc": {"stun": ["other"], "stun_port": 1}}, "stun"),
    ({"webrtc": {"permission": "yes"}}, "permission"),
    ({"prefs": {"a": 1.5}}, "prefs"),
    ({"name": ""}, "name"),
])
def test_a_case_that_cannot_be_run_is_refused_with_where_and_how(changes, text):
    with pytest.raises(cells.CaseError) as failure:
        parsed(**changes)
    message = str(failure.value)
    assert text in message and message.startswith("case "), message
    assert ". " in message, "the message must say how to correct it: " + message


def test_declaration_and_contexts_are_for_ours_only():
    with pytest.raises(cells.CaseError, match="ours only"):
        parsed("retail", declaration="x")
    context = {"name": "px", "road": {"kind": "socks5", "host": "h", "port": 1}, "destinations": ["dual"]}
    with pytest.raises(cells.CaseError, match="ours only"):
        parsed("retail", contexts=[context])
    case = parsed("ours-remote", contexts=[context], declaration="x")
    assert case["contexts"][0]["name"] == "px" and case["declaration"] == "x"
    with pytest.raises(cells.CaseError, match="name"):
        parsed("ours", contexts=[context, context])
    with pytest.raises(cells.CaseError, match="name"):
        parsed("ours", contexts=[dict(context, name="default")])


def test_the_prefs_both_browsers_get():
    assert cells.effective_prefs(parsed(prefs={"network.http.happy_eyeballs_enabled": True})) == {"network.http.happy_eyeballs_enabled": True, HTTP3_PREF: False}
    with_permission = parsed(webrtc={"permission": True, "stun": [], "stun_port": None}, prefs={"media.navigator.streams.fake": False, "a.b": 1})
    prefs = cells.effective_prefs(with_permission)
    assert prefs["media.navigator.permission.disabled"] is True, "the permission is given without a prompt"
    assert prefs["media.navigator.permission.fake"] is True, "a fake device counts as capturing (DeviceListener::CapturingAudio), the condition that stops the host addresses being hidden"
    assert prefs["media.navigator.streams.fake"] is False, "a pref of the case wins over the media prefs"
    assert prefs["a.b"] == 1 and prefs[HTTP3_PREF] is False
    assert cells.effective_prefs(parsed(prefs={HTTP3_PREF: True}))[HTTP3_PREF] is True, "a pref of the case wins"
    assert "media.navigator.permission.disabled" not in cells.effective_prefs(parsed(webrtc={"permission": False}))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the roads and the environment

def test_the_wrapper_is_given_the_proxy_of_a_road():
    assert cells.ours_proxy({"kind": "direct"}) is None
    assert cells.ours_proxy({"kind": "socks5", "host": "px.test", "port": 7}) == {"server": "socks5://px.test:7"}
    got = cells.ours_proxy({"kind": "http", "host": "px.test", "port": 8, "user": "u", "password": "p"})
    assert got == {"server": "http://px.test:8", "username": "u", "password": "p"}


def test_the_retail_browser_is_given_the_road_by_its_prefs():
    assert cells.retail_road_prefs({"kind": "direct"}) == {"network.proxy.type": 0}
    http = cells.retail_road_prefs({"kind": "http", "host": "px.test", "port": 8})
    assert http["network.proxy.type"] == 1 and http["network.proxy.http"] == "px.test" and http["network.proxy.http_port"] == 8
    assert http["network.proxy.ssl"] == "px.test" and http["network.proxy.ssl_port"] == 8, "an https page goes through the http proxy"
    for kind, version in (("socks5", 5), ("socks4", 4)):
        socks = cells.retail_road_prefs({"kind": kind, "host": "px.test", "port": 9})
        assert socks["network.proxy.socks"] == "px.test" and socks["network.proxy.socks_port"] == 9 and socks["network.proxy.socks_version"] == version
        assert "network.proxy.socks_remote_dns" not in socks and "network.proxy.socks5_remote_dns" not in socks, "where the names are resolved stays at the defaults of Firefox 159 (StaticPrefList.yaml:16020-16030): retail resolves by the proxy behind SOCKS5 and by itself behind SOCKS4"
    tls = cells.retail_road_prefs({"kind": "https", "host": "px.test", "port": 10})
    assert tls["network.proxy.type"] == 2 and "HTTPS%20px.test%3A10" in tls["network.proxy.autoconfig_url"], tls
    with pytest.raises(cells.RoadUnsupported, match="credentials"):
        cells.retail_road_prefs({"kind": "http", "host": "px.test", "port": 8, "user": "u", "password": "p"})


def test_only_an_https_proxy_starts_the_retail_browser_without_the_high_priority_doh_events():
    pref = "network.trr.high_priority_events"
    assert cells.retail_road_prefs({"kind": "https", "host": "px.test", "port": 10})[pref] is False, "retail 159 hangs behind an https proxy with this pref on (Mozilla bug 2096698)"
    for road in ({"kind": "direct"}, *({"kind": kind, "host": "px.test", "port": 9} for kind in ("http", "socks5", "socks4"))):
        assert pref not in cells.retail_road_prefs(road), "%s: the pref is for the https proxy alone" % road["kind"]


def _why_the_retail_pref_cannot_stay(github: Path):
    """Each line of the yml files under ``github`` (workflows and actions) that downloads a retail Firefox (``firefox_build.py fetch``) and either has the fix of Mozilla bug 2096698 or has no written version; None when none downloads one."""
    found, problems = 0, []
    for path in sorted(list(github.rglob("*.yml")) + list(github.rglob("*.yaml"))):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "firefox_build.py fetch" not in line:
                continue
            found += 1
            where = "%s:%d: %s" % (path.relative_to(github).as_posix(), number, line.strip())
            version = re.search(r"--version[ =]+[\"']?(\d+)(?:\.\d+)*[\"']?(?:\s|$)", line)
            if version is None:
                problems.append("no written version, so the end of the pref cannot be seen: " + where)
            elif int(version.group(1)) >= cells.RETAIL_HTTPS_PROXY_PREF_FIXED_IN:
                problems.append("the retail Firefox has the fix of Mozilla bug 2096698, remove RETAIL_HTTPS_PROXY_PREF from tests/_dualstack_cells.py and these tests: " + where)
    return problems if found else None


_GITHUB = Path(__file__).resolve().parent.parent / ".github"


def test_the_retail_pref_of_the_https_proxy_ends_with_the_firefox_that_has_the_fix():
    """The retail Firefox is the one the workflows and the actions download: when one of them is at least the version with Mozilla's fix, the pref and its constants are to be removed."""
    assert _why_the_retail_pref_cannot_stay(_GITHUB) == []


@pytest.mark.parametrize("name, old, new", [
    ("actions/retail-firefox/action.yml", "--version 162.0.2", "--version 163.0"),
    ("workflows/e2e.yml", "--version 162.0.2", "--version 163.0"),
    ("actions/retail-firefox/action.yml", "--version 162.0.2", '--version "$RETAIL_VERSION"'),
], ids=["action-163", "workflow-163", "action-variable"])
def test_the_end_of_the_retail_pref_is_seen_in_each_place_that_downloads_the_retail_firefox(tmp_path, name, old, new):
    copy = tmp_path / ".github"
    shutil.copytree(_GITHUB, copy)
    text = (copy / name).read_text(encoding="utf-8")
    assert old in text, "%s no longer downloads the retail Firefox this way" % name
    (copy / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    problems = _why_the_retail_pref_cannot_stay(copy)
    assert len(problems) == 1 and problems[0].split(": ", 2)[1].startswith(name + ":"), problems


def test_the_output_never_says_the_credentials_of_a_road():
    road = {"kind": "socks5", "host": "px.test", "port": 7, "user": "someone", "password": "secret"}
    assert cells.road_record(road) == {"kind": "socks5", "host": "px.test", "port": 7}


def test_the_environment_of_the_process_of_the_core():
    base = {"PATH": "x", "STEALTHFOX_WEBRTC_NETWORK": "inherited", "KEEP": "1"}
    plain = cells.cell_environment(parsed(), "ours", base)
    assert "STEALTHFOX_WEBRTC_NETWORK" not in plain, "a declaration the caller had is not the case's"
    assert plain["KEEP"] == "1" and "REQUESTS_CA_BUNDLE" not in plain
    full = cells.cell_environment(parsed(ca_bundle="ca.pem", geoip_mmdb="geo.mmdb", declaration="v4=a;v6=0;p6="), "ours", base)
    assert full["REQUESTS_CA_BUNDLE"] == "ca.pem" and full["STEALTHFOX_GEOIP_MMDB"] == "geo.mmdb" and full["STEALTHFOX_WEBRTC_NETWORK"] == "v4=a;v6=0;p6="
    retail = cells.cell_environment(parsed("retail", ca_bundle="ca.pem"), "retail", base)
    assert "REQUESTS_CA_BUNDLE" not in retail, "the core's variables are for the core's process"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the addresses of the visits

def test_the_address_of_each_destination():
    case = parsed(destinations=list(cells.DESTINATIONS), hint_port=HINT_PORT)
    expected = {"dual": "dual.test", "v6only": "v6only.test", "v4only": "v4only.test"}
    for key, host in expected.items():
        assert cells.visit_url(case, key, 3) == "https://%s:%d/family?v=3" % (host, SITE_PORT)
    assert cells.visit_url(case, "lit6", 1) == "https://[%s]:%d/family?v=1" % (lab.SITE6, SITE_PORT)
    assert cells.visit_url(case, "lit4", 1) == "https://%s:%d/family?v=1" % (lab.SITE4, SITE_PORT)
    assert cells.visit_url(case, "h3hint", 2) == "https://h3hint.test/family?v=2", "the hint site is at 443: no port in the address"
    assert cells.visit_url(dict(case, hint_port=HINT_PORT + 1), "h3hint", 2) == "https://h3hint.test:%d/family?v=2" % (HINT_PORT + 1)


def test_the_udp_stun_servers_of_ours_are_the_lab_stun_over_ipv4_and_over_ipv6_in_brackets():
    servers = cells.exit_stun_servers(STUN_PORT)
    assert servers == ["%s:%d" % (services.STUN4, STUN_PORT), "[%s]:%d" % (services.STUN6, STUN_PORT)]
    assert parsed(udp_stun=servers)["udp_stun"] == servers and parsed()["udp_stun"] == []
    with pytest.raises(cells.CaseError, match="ours only"):
        parsed("retail", udp_stun=servers)
    for bad in ("x", [1], [""]):
        with pytest.raises(cells.CaseError, match="udp_stun"):
            parsed(udp_stun=bad)


def test_the_stun_servers_of_a_case():
    webrtc = {"permission": False, "stun": ["name", "lit4", "lit6"], "stun_port": STUN_PORT}
    assert cells.stun_servers(webrtc) == ["stun:stun.test:%d" % STUN_PORT, "stun:%s:%d" % (services.STUN4, STUN_PORT), "stun:[%s]:%d" % (services.STUN6, STUN_PORT)]
    assert cells.stun_servers({"permission": True, "stun": [], "stun_port": None}) == []


@pytest.mark.parametrize("text, code", [
    ("about:neterror?e=connectionFailure&u=https%3A//dual.test/&c=UTF-8&d=x", "connectionFailure"),
    ("unknown error: Reached error page: about:neterror?e=dnsNotFound&u=https%3A//v6only.test%3A1/", "dnsNotFound"),
    ("Reached error page: about:certerror?e=nssFailure2&u=x&d=y", "nssFailure2"),
    ("about:neterror", "unknown"),
    ("https://dual.test/family", None),
    ("NS_ERROR_CONNECTION_REFUSED", None),
    (None, None),
])
def test_the_code_of_the_error_page(text, code):
    assert cells.error_code(text) == code


def test_what_a_document_says():
    ok = cells.read_page({"uri": "u", "text": json.dumps({"family": 6, "protocol": "h2"}), "hop": "h2"})
    assert ok == {"family": 6, "protocol": "h2", "next_hop": "h2"}
    unread_hop = cells.read_page({"text": '{"family": 4, "protocol": "h3"}'})
    assert unread_hop["next_hop"] == cells.UNMEASURED, "a hop the page did not give is unmeasured, never a guess"
    unread_protocol = cells.read_page({"text": '{"family": 4}', "hop": "h2"})
    assert unread_protocol["protocol"] == cells.UNMEASURED
    for bad in ({"text": ""}, {"text": "not json"}, {"text": '{"family": 5}'}, {"text": "[]"}, None):
        with pytest.raises(ValueError):
            cells.read_page(bad)


def test_a_visit_carries_the_timing_the_page_read_and_nothing_when_it_read_none():
    """The page reads the Navigation Timing of its document and the Resource Timing of what it loaded (``fetchStart``, ``domainLookupStart``, ``domainLookupEnd``): the same two reads for ours and for retail, kept in the
    row of the visit for ``_dualstack_proxydns.timing_reading``. A page that gave none leaves the row as it was."""
    for field in ("fetchStart", "domainLookupStart", "domainLookupEnd", "connectStart", "requestStart", "getEntriesByType('navigation')", "getEntriesByType('resource')"):
        assert field in cells.READ_JS, field
    timing = {"navigation": {"fetchStart": 10.0, "domainLookupStart": 14.0, "domainLookupEnd": 15.5, "connectStart": 15.5, "requestStart": 20.0}, "resources": []}
    state = {"uri": "u", "text": json.dumps({"family": 4, "protocol": "h2"}), "hop": "h2", "timing": timing}
    read = cells.read_page(state)
    assert read["timing"] == timing and {k: read[k] for k in ("family", "protocol", "next_hop")} == {"family": 4, "protocol": "h2", "next_hop": "h2"}
    assert cells.visit_row("default", "dual", 1, "ok", read)["timing"] == timing
    for absent in ({k: v for k, v in state.items() if k != "timing"}, {**state, "timing": None}, {**state, "timing": "not an object"}):
        assert "timing" not in cells.read_page(absent), absent
    assert "timing" not in cells.visit_row("default", "dual", 1, "error:connectionFailure"), "a visit that failed read no timing"


@pytest.mark.parametrize("seen, budget, more", [
    ([("ok", "h2")], 1, False),                                     # the budget is the number of visits it may have
    ([("ok", "h2")], 4, True),
    ([("ok", "h2"), ("ok", "h2"), ("ok", "h2")], 4, True),
    ([("ok", "h2"), ("ok", "h2"), ("ok", "h2"), ("ok", "h2")], 4, False),
    ([("ok", "h2"), ("ok", "h3")], 4, True),                        # the first h3 gets a confirmation
    ([("ok", "h2"), ("ok", "h3"), ("ok", "h3")], 4, False),
    ([("ok", "h2"), ("ok", "h3"), ("ok", "h2")], 4, False),         # whatever the confirmation says
    ([("ok", "h3")], 4, True),
    ([("ok", "h3"), ("ok", "h3")], 4, False),
    ([("ok", "h2"), ("ok", "h3")], 2, False),                       # the budget ends it before the confirmation
    ([("error:connectionFailure", None)], 4, False),                # a refusal does not change by itself
    ([("unmeasured", None)], 4, False),
])
def test_the_extra_visits_that_look_for_http3(seen, budget, more):
    assert cells.another_visit(seen, budget) is more


# ---------------------------------------------------------------------------------------------------------------------------------------------- the candidates

def line(address: str, port: int, kind: str = "host", protocol: str = "UDP", related: Optional[str] = None, related_port: int = 0) -> str:
    text = "candidate:%d 1 %s 2122252543 %s %d typ %s" % (len(address) + port, protocol, address, port, kind)
    if related is not None:
        text += " raddr %s rport %d" % (related, related_port)
    return text + " generation 0"


def test_an_ice_line_is_parsed():
    host = cells.parse_candidate(line("a1b2.local", 5000))
    assert host == {"type": "host", "protocol": "udp", "address": "a1b2.local", "port": 5000, "related_address": None, "related_port": None}
    mapped = cells.parse_candidate("a=" + line(lab.SITE4, 6000, "srflx", related=lab.SITE6, related_port=7000))
    assert mapped["type"] == "srflx" and mapped["related_port"] == 7000 and mapped["related_address"] == lab.SITE6
    assert cells.parse_candidate(line(lab.SITE4, 9, protocol="TCP") + " tcptype active")["protocol"] == "tcp"
    for bad in ("", "candidate:1 1 UDP 1", "candidate:1 1 UDP 1 x y typ host", "foo bar baz qux quux corge grault garply"):
        assert cells.parse_candidate(bad) is None


def test_the_class_of_an_address_is_the_name_the_plan_gives_it():
    home = lab.client("cli46")
    exit4 = lab.router(home.router).wan4.client
    assert cells.address_class(home.v4.client) == "cli46.lan4"
    assert cells.address_class(home.v6.client) == "cli46.lan6"
    assert cells.address_class(exit4) == "rt46.wan4", "the address a NAT44 home is seen from is its router's WAN"
    assert cells.address_class(lab.client("cli6").v6.client) == "cli6.lan6"
    assert cells.address_class("0123abcd.local") == "mdns"
    assert cells.address_class(lab.v4(10, 1, 2, 3)) == "private"
    assert cells.address_class(lab.v4(172, 20, 0, 1)) == "private"
    assert cells.address_class(lab.v6(0xFD00, 0, 0, 0, 0, 0, 0, 5)) == "private"
    assert cells.address_class("%s%%eth0" % lab.v6(0xFE80, 0, 0, 0, 0, 0, 0, 5)) == "private", "a zone id is read through"
    assert cells.address_class(lab.SITE4) == "other" and cells.address_class(lab.v4(8, 8, 8, 8)) == "other" and cells.address_class("not an address") == "other"


def test_a_candidate_is_described_without_its_address():
    home = lab.client("cli46")
    parsed_host = cells.parse_candidate(line(home.v6.client, 4444))
    described = cells.describe_candidate(parsed_host)
    assert described == {"type": "host", "protocol": "udp", "family": 6, "port": 4444, "related_port": None, "address_class": "cli46.lan6"}
    mdns = cells.describe_candidate(cells.parse_candidate(line("x.local", 4445)))
    assert mdns["family"] is None and mdns["address_class"] == "mdns", "a name has no family a page can read"
    srflx = cells.describe_candidate(cells.parse_candidate(line(lab.router("rt46").wan4.client, 5555, "srflx", related=home.v4.client, related_port=4446)))
    assert srflx["address_class"] == "rt46.wan4" and srflx["related_port"] == 4446 and set(srflx) == {"type", "protocol", "family", "port", "related_port", "address_class"}


def candidates(*lines: str) -> List[Dict[str, Any]]:
    return [cells.parse_candidate(item) for item in lines]


def test_the_relations_between_candidates():
    home = lab.client("cli46")
    match = candidates(line(home.v6.client, 4000), line(home.v6.client, 4000, "srflx", related=home.v6.client, related_port=4000))
    assert cells.relations_of(match)["srflx_matches_host"] == [{"family": 6, "protocol": "udp", "matches_host": True}]
    other_port = candidates(line(home.v6.client, 4000), line(home.v6.client, 4001, "srflx"))
    assert cells.relations_of(other_port)["srflx_matches_host"][0]["matches_host"] is False
    through_nat = candidates(line(home.v4.client, 4000), line(lab.router("rt46").wan4.client, 4000, "srflx"))
    assert cells.relations_of(through_nat)["srflx_matches_host"][0]["matches_host"] is False, "the same port at another address is not a match"
    hidden = candidates(line("name.local", 4000), line(lab.router("rt46").wan4.client, 4000, "srflx"))
    assert cells.relations_of(hidden)["srflx_matches_host"][0]["matches_host"] is False, "a name is not known to be an address"


def _beside(address: str) -> str:
    """Another address of the same /64 (the host a declared prefix and a random identifier give), built from the number of the plan's address."""
    return str(ipaddress.ip_address(int(ipaddress.ip_address(address)) ^ 0xABCD))


def test_the_public_address_of_a_family_is_what_the_plan_says_a_server_sees():
    public = cells.public_addresses()
    home = lab.client("cli46")
    assert ipaddress.ip_address(home.v6.client) in public[6] and ipaddress.ip_address(lab.router("rt46").wan4.client) in public[4]
    assert ipaddress.ip_address(home.v4.client) not in public[4], "the private address of a home behind NAT44 is not public"
    assert all(ipaddress.ip_address(c.exit_address(f)) in public[f] for c in lab.CLIENTS for f in (4, 6) if c.exit_address(f) is not None)


def test_the_host_candidates_against_the_public_address_of_each_family():
    home = lab.client("cli46")
    same = cells.relations_of(candidates(line(home.v4.client, 4000), line(home.v6.client, 4001), line(lab.router("rt46").wan4.client, 4002, "srflx", related=home.v4.client, related_port=4000)))
    assert same["host_is_public"] == {"v4": False, "v6": True}, "the host at the address the lab sees is public; the private one of IPv4 is not"
    assert same["has_srflx"] == {"v4": True, "v6": False}
    built = cells.relations_of(candidates(line(home.v4.client, 4000), line(_beside(home.v6.client), 4001), line(home.v6.client, 4001, "srflx")))
    assert built["host_is_public"]["v6"] is False and built["has_srflx"]["v6"] is True, "a host built from the prefix is not the public address"
    mixed = cells.relations_of(candidates(line(home.v6.client, 4001), line(_beside(home.v6.client), 4001, protocol="TCP")))
    assert mixed["host_is_public"]["v6"] is False, "one host that is not public is the reading"
    hidden = cells.relations_of(candidates(line("name.local", 4000)))
    assert hidden["host_is_public"] == {"v4": None, "v6": None} and hidden["has_srflx"] == {"v4": False, "v6": False}, "a name has no address to compare"
    assert cells.relations_of([])["host_is_public"] == {"v4": None, "v6": None}
    assert cells.relations_of(candidates(line(home.v6.client, 4001)), public={4: set(), 6: set()})["host_is_public"]["v6"] is False, "the public addresses are the ones given"


def test_consecutive_host_ports_of_the_two_families():
    home = lab.client("cli46")
    consecutive = candidates(line(home.v4.client, 4000), line(home.v6.client, 4001))
    assert cells.relations_of(consecutive)["host_udp_ports_consecutive"] is True
    far = candidates(line(home.v4.client, 4000), line(home.v6.client, 4005))
    assert cells.relations_of(far)["host_udp_ports_consecutive"] is False
    one_family = candidates(line(home.v4.client, 4000), line(home.v4.client, 4001, protocol="TCP"))
    assert cells.relations_of(one_family)["host_udp_ports_consecutive"] is None, "nothing to compare is not an agreement"
    assert cells.relations_of([])["host_udp_ports_consecutive"] is None and cells.relations_of([])["srflx_matches_host"] == []


def test_consecutive_host_ports_of_the_two_families_over_the_ports_the_system_keeps():
    """The rule of #737 (``host_port_climbs``): a block the system keeps between the two ports, or the end of the dynamic range, leaves them next to each other; a port another program holds does not."""
    home = lab.client("cli46")

    def of(port4, port6, read_kept, errors=None):
        return cells.relations_of(candidates(line(home.v4.client, port4), line(home.v6.client, port6)), read_kept=read_kept, errors=errors)["host_udp_ports_consecutive"]

    assert of(50010, 50111, lambda: [[50011, 50110]]) is True, "only a kept block stands between the two"
    assert of(65535, 49152, lambda: []) is True, "after the last dynamic port comes the first"
    assert of(50010, 50012, lambda: []) is False, "the port between is not one the system keeps"
    assert of(50010, 50010, lambda: []) is False
    errors = []

    def unreadable():
        raise lab.LabError("netsh printed no table")

    assert of(4000, 4005, unreadable, errors) is None and len(errors) == 1, "apart is not said of ports whose blocks could not be read"
    assert of(4000, 4001, unreadable, errors) is True and len(errors) == 1, "a distance of 1 asks no block"


def test_the_webrtc_of_the_output_from_the_state_of_the_page():
    home = lab.client("cli46")
    state = {"done": True, "gathering": "complete", "gum": "granted", "error": None,
             "candidates": [line(home.v4.client, 4000), line(home.v6.client, 4001), line(lab.router("rt46").wan4.client, 4000, "srflx", related=home.v4.client, related_port=4000), "garbage"]}
    errors: List[str] = []
    result = cells.webrtc_result(state, True, errors)
    assert result["gathering"] == "complete" and result["permission"] is True and result["get_user_media"] == "granted"
    assert [c["address_class"] for c in result["candidates"]] == ["cli46.lan4", "cli46.lan6", "rt46.wan4"]
    assert result["relations"]["host_udp_ports_consecutive"] is True
    assert errors == ["webrtc: 1 candidate lines are not ICE candidates"]
    heard = ["gathering:gathering", "gathering:complete", "candidate:null"]
    assert cells.webrtc_result(dict(state, events=heard), True, [])["events"] == heard and result["events"] == [], "the order the page kept, and nothing where it kept none"
    text = json.dumps(result)
    for address in (home.v4.client, home.v6.client, lab.router("rt46").wan4.client):
        assert address not in text, "an address reached the output"
    assert cells.webrtc_result(dict(state, gum="granted"), False, [])["get_user_media"] is None, "no permission asked, no reading of it"


def test_a_webrtc_that_could_not_be_read_is_unmeasured_not_empty():
    result = cells.webrtc_unmeasured(True)
    assert result["gathering"] == cells.UNMEASURED and result["candidates"] == [] and result["events"] == [] and result["relations"]["host_udp_ports_consecutive"] is None


def test_an_error_carries_no_address():
    home = lab.client("cli46")
    for address in (home.v4.client, home.v6.client, lab.SITE6):
        for text in ("connect to %s failed" % address, "connect to [%s]:443 failed" % address, "peer %s:443 reset" % address):
            assert address not in cells.redact(text), text
    assert cells.redact("about:blank, v4only.test and 12:30:45 stay readable").startswith("about:blank, v4only.test")
    assert len(cells.redact("x" * 1000)) == 400
    assert cells.error_of(RuntimeError("no route to %s" % lab.SITE4)) == {"class": "RuntimeError", "message": "no route to <address>"}


def test_the_sources_of_the_executor_hold_no_address():
    text = (HERE / "_dualstack_cells.py").read_text(encoding="utf-8") + (HERE / "test_dualstack_cells.py").read_text(encoding="utf-8")
    assert not re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text), "an IPv4 address is written as text"
    assert not re.findall(r"\b[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{0,4}){3,}\b", text), "an IPv6 address is written as text"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the script of the page

def test_the_script_of_the_page_is_one_text_for_every_side():
    text = cells.call_text("1 + 1")
    assert text.startswith("(function () { try { var value = (1 + 1);") and "JSON.stringify" in text
    source = cells.injection_source("1 + 1")
    assert source.startswith("document.documentElement.setAttribute('%s', " % cells.ANSWER_ATTRIBUTE) and text in source
    assert cells.unwrap(json.dumps({"ok": True, "value": {"a": 1}})) == {"a": 1}
    assert cells.unwrap(json.dumps({"ok": True, "value": None})) is None
    with pytest.raises(cells.CellScriptError, match="no answer"):
        cells.unwrap(None)
    with pytest.raises(cells.CellScriptError, match="ReferenceError"):
        cells.unwrap(json.dumps({"ok": False, "error": "ReferenceError: x is not defined"}))


def test_the_page_is_capturing_while_the_ice_gathers():
    """Firefox 159 shows the host addresses only while the window actively captures (or has a persistent permission): the stream is taken before the connection, kept, and never stopped by the script."""
    script = cells.webrtc_start_js([], True)
    assert len(re.findall(r"\bgather\b", script)) == 2 and script.index("getUserMedia") < script.index("begin.then(gather)"), "the connection is made only by gather, which runs after the stream is granted"
    assert "window.__cellStream = stream" in script, "the page keeps the stream"
    assert not re.search(r"\.stop\(|getTracks|removeTrack|\.close\(", script), "nothing in the script ends the capture"
    assert cells.MEDIA_PREFS["media.navigator.permission.fake"] is True and cells.MEDIA_PREFS["media.navigator.streams.fake"] is True


def test_the_webrtc_script_ends_at_an_event_and_uses_no_timer():
    for permission in (True, False):
        script = cells.webrtc_start_js(cells.stun_servers({"permission": permission, "stun": ["name", "lit6"], "stun_port": STUN_PORT}), permission)
        assert "icegatheringstatechange" in script and "'complete'" in script and "createDataChannel" in script and "createOffer" in script and "setLocalDescription" in script
        assert not re.search(r"set(?:Timeout|Interval)\(|requestAnimationFrame", script), "a timer of the page decides when the gathering ends"
        config = json.loads(script[script.rindex("})(") + 3:-1])
        assert config["permission"] is permission and config["servers"][0] == "stun:stun.test:%d" % STUN_PORT
    assert "getUserMedia({audio: true})" in cells.webrtc_start_js([], True), "the permission is exercised by the same call a page makes"
    assert cells.WEBRTC_READ_JS == "window.__cellRtc || null"
    assert "nextHopProtocol" in cells.READ_JS and "documentURI" in cells.READ_JS
    assert "resolvedOptions().timeZone" in cells.SESSION_JS and "navigator.languages" in cells.SESSION_JS


def handler_of(script: str, event: str) -> str:
    """The body of the listener the script of the page registers for ``event`` on its connection."""
    found = re.search(r"addEventListener\('%s', function \(\) \{(.*?)\n    \}\);" % event, script, re.DOTALL)
    assert found, "the script registers no listener for %s" % event
    return found.group(1)


def test_the_webrtc_script_keeps_the_two_connection_states_and_ends_at_the_failed_one_as_at_the_complete_gathering():
    script = cells.webrtc_start_js([], False)
    assert "state.ice_connection = pc.iceConnectionState" in script and "state.connection = pc.connectionState" in script
    initial = script[script.index("window.__cellPc = pc;"):script.index("pc.createDataChannel")]
    assert "state.ice_connection = pc.iceConnectionState;" in initial and "state.connection = pc.connectionState;" in initial, "the states are read from the connection as it is made, not written as a literal"
    for event, key, value in (("iceconnectionstatechange", "ice_connection", "iceConnectionState"), ("connectionstatechange", "connection", "connectionState")):
        body = handler_of(script, event)
        assert "state.%s = pc.%s;" % (key, value) in body, event
        assert re.search(r"if \(pc\.%s === 'failed'\) \{ state\.done = true; \}" % value, body), "the measurement is over when %s is failed" % value
        assert "complete" not in body and not re.search(r"set(?:Timeout|Interval)\(", body), event
    gathering = handler_of(script, "icegatheringstatechange")
    assert "state.gathering = pc.iceGatheringState;" in gathering and "=== 'complete'" in gathering and "failed" not in gathering, "the gathering ends as before"
    assert "if (state.candidates.length) { end(); } else { pc.getStats().then(function () { return pc.getStats(); }).then(end, end); }" in gathering, "a gathering that completes with no candidate waits for the failure behind it (bug 2087632)"
    assert "state.events.push('gathering:' + pc.iceGatheringState);" in gathering and "state.events.push('ice:' + pc.iceConnectionState);" in handler_of(script, "iceconnectionstatechange")
    assert "if (event.candidate === null) { state.events.push('candidate:null'); }" in script and script.count("state.events.push(") == 3, "the three events a page hears, in the order it hears them"
    assert script.count("state.done = true") == 4, "complete, the two failed, and the error of the page: nothing else ends the measurement"
    assert script.count("'failed'") == 2, "nothing but the two terminal states of the connection is read as failed"


def test_the_webrtc_of_the_output_carries_the_connection_states_the_page_kept_and_unmeasured_where_it_kept_none():
    state = {"done": True, "gathering": "new", "ice_connection": "failed", "connection": "failed", "gum": None, "error": None, "candidates": []}
    result = cells.webrtc_result(state, False, [])
    assert (result["gathering"], result["ice_connection"], result["connection"], result["candidates"]) == ("new", "failed", "failed", [])
    kept_none = cells.webrtc_result({"done": True, "gathering": "complete", "gum": None, "error": None, "candidates": []}, False, [])
    assert kept_none["ice_connection"] == cells.UNMEASURED and kept_none["connection"] == cells.UNMEASURED, "a page that kept no state does not read as new"
    unmeasured = cells.webrtc_unmeasured(False)
    assert unmeasured["ice_connection"] == cells.UNMEASURED and unmeasured["connection"] == cells.UNMEASURED


# ---------------------------------------------------------------------------------------------------------------------------------------------- a whole measurement on a fake tab

class FakeTab(cells.Tab):
    """A tab that answers from a table: what each address does, what the page says, and the state of the WebRTC after a number of looks."""

    def __init__(self, behaviour: Dict[str, Any], rtc: Optional[Dict[str, Any]] = None, looks: int = 2, failing: Optional[str] = None) -> None:
        self.behaviour, self.rtc, self.looks, self.failing = behaviour, rtc, looks, failing
        self.visited: List[str] = []
        self.url: Optional[str] = None
        self.reads = 0
        self.last: Optional[str] = None

    def goto(self, url: str) -> Optional[str]:
        self.visited.append(url)
        self.last = url
        what = self.behaviour(url)
        if what.get("error"):
            self.url = "about:neterror?e=%s&u=x" % what["error"]
            return "Reached error page: " + self.url
        self.url = url
        return what.get("raise")

    def current_url(self) -> Optional[str]:
        return self.url

    def page_eval(self, code: str) -> Any:
        if self.failing == code:
            raise cells.CellScriptError("the script threw in the page: boom")
        if code == cells.READ_JS:
            what = self.behaviour(self.last)
            return {"uri": self.last, "text": json.dumps({"family": what["family"], "protocol": what["protocol"]}), "hop": what.get("hop", what["protocol"])}
        if code == cells.SESSION_JS:
            return {"timezone": "Europe/Rome", "language": "it-IT", "languages": ["it-IT", "it"]}
        if code == cells.WEBRTC_READ_JS:
            self.reads += 1
            return dict(self.rtc, done=self.reads >= self.looks, gathering="complete" if self.reads >= self.looks else "gathering")
        assert "icegatheringstatechange" in code, code
        return None

    def pause(self) -> None:
        pass


def opened(tab: cells.Tab, extra: Optional[Dict[str, cells.Tab]] = None) -> cells.Opened:
    return cells.Opened(tab, (lambda road: extra[road["host"]]) if extra else None)


def measure(tab: cells.Tab, **changes: Any) -> Dict[str, Any]:
    case = parsed(**changes)
    record = cells.new_record("ours", case["name"])
    cells.measure_tabs(opened(tab), case, record)
    return record


def h3_after_the_first(url: str) -> Dict[str, Any]:
    n = int(url.rsplit("v=", 1)[1])
    return {"family": 6, "protocol": "h2" if n == 1 else "h3"}


def test_the_visits_of_a_cell_and_the_extra_ones_that_look_for_http3():
    tab = FakeTab(h3_after_the_first)
    record = measure(tab, destinations=["dual"], h3_visits=4)
    rows = record["visits"]
    assert [(r["n"], r["protocol"], r["outcome"]) for r in rows] == [(1, "h2", "ok"), (2, "h3", "ok"), (3, "h3", "ok")], "the first h3 and its confirmation, and no more"
    assert all(r["context"] == "default" and r["dest"] == "dual" and r["family"] == 6 and r["next_hop"] == r["protocol"] for r in rows)
    assert [u.rsplit("?", 1)[1] for u in tab.visited] == ["v=1", "v=2", "v=3"]


def test_a_destination_that_never_gets_http3_stops_at_the_budget_and_one_that_fails_stops_at_once():
    def behaviour(url: str) -> Dict[str, Any]:
        return {"error": "connectionFailure"} if "lit6" in url or "[" in url else {"family": 4, "protocol": "h2"}

    record = measure(FakeTab(behaviour), destinations=["v4only", "lit6"], h3_visits=2)
    by_dest = {d: [r for r in record["visits"] if r["dest"] == d] for d in ("v4only", "lit6")}
    assert [r["n"] for r in by_dest["v4only"]] == [1, 2, 3] and {r["protocol"] for r in by_dest["v4only"]} == {"h2"}
    assert len(by_dest["lit6"]) == 1
    failed = by_dest["lit6"][0]
    assert failed["outcome"] == "error:connectionFailure" and failed["family"] is None and failed["protocol"] is None and failed["next_hop"] is None
    assert record["errors"] == []


def test_a_visit_that_could_not_be_read_is_unmeasured_and_says_why():
    def behaviour(url: str) -> Dict[str, Any]:
        return {"raise": "Page.goto: something odd"} if "dual" in url else {"family": 4, "protocol": "h2"}

    record = measure(FakeTab(behaviour, failing=cells.READ_JS), destinations=["dual", "v4only"])
    assert [r["outcome"] for r in record["visits"]] == [cells.UNMEASURED, cells.UNMEASURED]
    assert len(record["errors"]) == 2 and "no error page and no NS_ERROR name to read" in record["errors"][0] and "could not be read" in record["errors"][1]
    assert all(r["family"] is None and r["protocol"] is None for r in record["visits"])


def test_a_session_and_a_webrtc_are_read_when_asked():
    home = lab.client("cli46")
    rtc = {"candidates": [line(home.v4.client, 4000), line(home.v6.client, 4001), line(lab.router("rt46").wan4.client, 4000, "srflx", related=home.v4.client, related_port=4000)],
           "gum": "granted", "error": None}
    tab = FakeTab(lambda url: {"family": 6, "protocol": "h2"}, rtc, looks=3)
    record = measure(tab, destinations=["dual"], session=True, webrtc={"permission": True, "stun": ["name", "lit4"], "stun_port": STUN_PORT})
    assert record["session"] == {"timezone": "Europe/Rome", "language": "it-IT", "languages": ["it-IT", "it"]}
    assert tab.reads == 3, "the page is looked at until the gathering is complete"
    assert record["webrtc"]["gathering"] == "complete" and record["webrtc"]["get_user_media"] == "granted"
    assert [c["address_class"] for c in record["webrtc"]["candidates"]] == ["cli46.lan4", "cli46.lan6", "rt46.wan4"]
    assert tab.visited[-1] == "https://dual.test:%d/family?v=0" % SITE_PORT, "WebRTC runs on a document of a destination the cell reached"
    assert record["errors"] == []
    assert set(record["webrtc"]) == {"permission", "gathering", "ice_connection", "connection", "candidates", "events", "relations", "get_user_media"}


class FailedGatheringTab(FakeTab):
    """The page of a connection whose gathering never leaves ``new`` and whose ICE connection fails at once (retail 159 on Windows behind a SOCKS proxy that resolves the names)."""

    def page_eval(self, code: str) -> Any:
        if code == cells.WEBRTC_READ_JS:
            self.reads += 1
            return {"done": True, "gathering": "new", "ice_connection": "failed", "connection": "failed", "candidates": [], "gum": None, "error": None}
        return super().page_eval(code)


def test_a_webrtc_whose_connection_failed_carries_the_two_states_and_no_error(monkeypatch):
    tab = FailedGatheringTab(lambda url: {"family": 4, "protocol": "h2"}, {"candidates": [], "gum": None, "error": None})
    monkeypatch.setattr(cells, "WEBRTC_DEADLINE_S", 0.0)       # the deadline is over at the first look: the page already said it was finished
    record = measure(tab, destinations=["v4only"], webrtc={"permission": False, "stun": [], "stun_port": None})
    assert tab.reads == 1
    assert record["webrtc"]["gathering"] == "new" and record["webrtc"]["ice_connection"] == "failed" and record["webrtc"]["connection"] == "failed" and record["webrtc"]["candidates"] == []
    assert record["errors"] == [], "a connection that failed is a reading, not an error"


def test_a_webrtc_that_never_completes_says_so_and_keeps_what_it_has(monkeypatch):
    home = lab.client("cli46")
    tab = FakeTab(lambda url: {"family": 4, "protocol": "h2"}, {"candidates": [line(home.v4.client, 4000)], "gum": None, "error": None}, looks=10 ** 9)
    monkeypatch.setattr(cells, "WEBRTC_DEADLINE_S", 0.0)       # the deadline only ends a hang: here it is over at the first look
    record = measure(tab, destinations=["v4only"], webrtc={"permission": False, "stun": [], "stun_port": None})
    assert record["webrtc"]["gathering"] == "gathering" and len(record["webrtc"]["candidates"]) == 1
    assert any("did not reach 'complete'" in e for e in record["errors"])


def test_webrtc_with_no_document_to_run_on_is_unmeasured():
    record = measure(FakeTab(lambda url: {"error": "connectionFailure"}), destinations=["dual"], webrtc={"permission": True, "stun": [], "stun_port": None})
    assert record["webrtc"] == cells.webrtc_unmeasured(True)
    assert any("no destination" in e for e in record["errors"])


def test_the_session_that_cannot_be_read_is_unmeasured_not_a_value():
    record = measure(FakeTab(lambda url: {"family": 4, "protocol": "h2"}, failing=cells.SESSION_JS), destinations=[], session=True)
    assert record["session"] == {"timezone": "unmeasured", "language": "unmeasured", "languages": "unmeasured"}
    assert len(record["errors"]) == 1 and "session" in record["errors"][0]


def test_the_contexts_of_a_case_are_visited_with_their_own_tab():
    default = FakeTab(lambda url: {"family": 6, "protocol": "h2"})
    second = FakeTab(lambda url: {"family": 4, "protocol": "h2"})
    case = parsed(destinations=["dual"], contexts=[{"name": "proxied", "road": {"kind": "socks5", "host": "px.test", "port": 7}, "destinations": ["dual", "v4only"]}])
    record = cells.new_record("ours", "unit")
    cells.measure_tabs(opened(default, {"px.test": second}), case, record)
    assert [(r["context"], r["dest"], r["family"]) for r in record["visits"]] == [("default", "dual", 6), ("proxied", "dual", 4), ("proxied", "v4only", 4)]
    assert len(default.visited) == 1 and len(second.visited) == 2


def test_the_seconds_a_context_took_to_open_are_recorded_for_each_context_and_nothing_judges_them(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(cells, "WALL", lambda: clock["now"])
    default = FakeTab(lambda url: {"family": 6, "protocol": "h2"})
    seconds = {"first.test": 7.25, "second.test": 0.5}
    tabs = {host: FakeTab(lambda url: {"family": 4, "protocol": "h2"}) for host in seconds}

    def new_tab(road):      # the clock moves while the page of the context is made: what ``measure_tabs`` reads before and after
        clock["now"] += seconds[road["host"]]
        return tabs[road["host"]]

    road = lambda host: {"kind": "socks5", "host": host, "port": 7}      # noqa: E731
    case = parsed(destinations=["dual"], contexts=[{"name": "first", "road": road("first.test"), "destinations": ["dual"]}, {"name": "second", "road": road("second.test"), "destinations": ["dual"]}])
    record = cells.new_record("ours", "unit")
    cells.measure_tabs(cells.Opened(default, new_tab), case, record)
    assert record["contexts_opened"] == {"first": 7.25, "second": 0.5}
    plain = cells.new_record("ours", "unit")
    cells.measure_tabs(cells.Opened(default, new_tab), parsed(destinations=["dual"]), plain)
    assert "contexts_opened" not in plain, "a case with no context records none"


def test_the_moment_the_visits_of_each_destination_ended_is_recorded_in_the_order_they_ended_for_the_default_context_and_for_each_context(monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(cells, "WALL", lambda: clock["now"])

    class Moving(FakeTab):
        def goto(self, url: str) -> Optional[str]:      # every navigation takes a second of the clock
            clock["now"] += 1.0
            return super().goto(url)

    behaviour = lambda url: {"family": 4, "protocol": "h2"}      # noqa: E731
    default, second = Moving(behaviour), Moving(behaviour)
    road = {"kind": "http", "host": "px.test", "port": 7}
    case = parsed(destinations=["dual", "v4only"], contexts=[{"name": "second-context", "road": road, "destinations": ["dual", "v4only"]}])
    record = cells.new_record("retail", "unit")
    cells.measure_tabs(cells.Opened(default, lambda _road: second), case, record)
    assert [(row["context"], row["dest"], row["wall"]) for row in record["visits_ended"]] == [("default", "dual", 101.0), ("default", "v4only", 102.0), ("second-context", "dual", 103.0), ("second-context", "v4only", 104.0)]
    assert "visits_ended" not in cells.new_record("ours", "unit"), "a record that made no visit has none"


def test_the_retail_browser_of_every_road_ends_as_a_users_does_once_before_the_session_kills_what_is_left_and_a_road_given_by_name_is_told_from_the_others(monkeypatch):
    seen: List[str] = []

    class Fake(cells.CellRetailSession):
        def __enter__(self) -> "Fake":
            seen.append("open")
            return self

        def quit(self, seconds: float = 90.0) -> int:
            seen.append("quit")
            return 0

        def __exit__(self, *exc: Any) -> None:
            seen.append("exit")

    monkeypatch.setattr(cells, "CellRetailSession", Fake)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: seen.append("measured"))
    for host, expected in ((services.GATEWAY_HOST, ["open", "measured", "quit", "exit"]), ("px.test", ["open", "measured", "quit", "exit"]), (None, ["open", "measured", "quit", "exit"])):
        del seen[:]
        road = {"kind": "direct"} if host is None else {"kind": "http", "host": host, "port": 7}
        cells.run_side("retail", parsed("retail", road=road), cells.new_record("retail", "unit"))
        assert seen == expected, "the road %r" % (host,)
    assert cells.road_is_given_by_name({"kind": "socks5", "host": services.GATEWAY_HOST, "port": 1}) and not cells.road_is_given_by_name({"kind": "direct"})


def test_the_retail_browser_of_a_road_given_by_name_that_does_not_end_is_recorded_as_killed_with_the_word_of_its_quit_and_the_tree_is_still_ended(monkeypatch):
    seen: List[str] = []

    class Fake(cells.CellRetailSession):
        def __enter__(self) -> "Fake":
            return self

        def quit(self, seconds: float = 90.0) -> int:
            raise RuntimeError("the retail browser did not end in %.0f s after Marionette:Quit" % seconds)

        def __exit__(self, *exc: Any) -> None:
            seen.append("exit")

    monkeypatch.setattr(cells, "CellRetailSession", Fake)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", parsed("retail", road={"kind": "http", "host": services.GATEWAY_HOST, "port": 7}), record)
    assert record["retail_close"]["how"] == cells.CLOSED_BY_KILL and "did not end in 90 s after Marionette:Quit" in record["retail_close"]["error"]["message"], "the run says so with the word of the quit (the cell then reads it: retail_close_problems)"
    assert seen == ["exit"], "the session's own exit ends the tree whatever quit did"


def test_the_seconds_the_launch_took_to_return_are_recorded_whether_it_succeeded_or_failed(tmp_path, monkeypatch):
    clock = {"now": 50.0}
    monkeypatch.setattr(cells, "WALL", lambda: clock["now"])
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    case = cells.parse_case({"name": "unit", "destinations": ["dual"], "site_port": 40001}, "ours")

    def opener(fails):
        def open_it(stack, case):
            clock["now"] += 3.4567
            if fails:
                raise RuntimeError("no binary")
            return cells.Opened(object())
        return open_it

    for fails in (False, True):
        cells.phases.start(tmp_path / ("%s.out.json" % fails))
        monkeypatch.setitem(cells.OPENERS, "ours", opener(fails))
        record = cells.new_record("ours", "unit")
        cells.run_side("ours", case, record)
        assert record["launch"]["ok"] is (not fails) and record["launch"]["returned_seconds"] == 3.457, record["launch"]


#: The seconds of the fake clock of the tests below: what the lab does before the browser of the run (31.5 s, the silence of run 50977119429: the close of the retail browser that had made the roots of the profile) and the launch of that browser.
LAB_SECONDS, BROWSER_SECONDS = 31.5, 2.25
#: The launches whose clock is read here, not every launch of the lab: the side and what the case adds, at least one for each side of ``OPENERS``. A side of ``OPENERS`` with no launch here is red (``test_every_side_of_the_lab_has_a_launch_whose_clock_is_read``).
LAUNCHES = [
    pytest.param("retail", {}, id="retail-on-a-new-profile"),
    pytest.param("retail", {"first_startup": True}, id="retail-with-first-startup"),
    pytest.param("ours", {}, id="ours-on-a-new-profile"),
    pytest.param("ours", {"profile_model": "model-dir"}, id="ours-that-comes-back"),
    pytest.param("ours-remote", {}, id="ours-served"),
]


@pytest.fixture
def lab_clock(monkeypatch: pytest.MonkeyPatch) -> Dict[str, float]:
    """A clock that moves only with what the lab does first (``LAB_SECONDS``, whichever function makes the profile of the run) and with the browser of the run (``BROWSER_SECONDS``); no browser anywhere."""
    import sys
    import types

    from invisible_playwright._juggler import remote

    clock = {"now": 1700000000.0}

    def lab(*args: Any, **kwargs: Any) -> Path:
        clock["now"] += LAB_SECONDS
        return Path("made by the lab")

    class Browser:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "Browser":
            clock["now"] += BROWSER_SECONDS
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

        def quit(self, seconds: float = 90.0) -> int:
            return 0

        def new_page(self, **options: Any) -> object:
            return object()

        def new_context(self, **options: Any) -> "Browser":
            return self

        def close(self) -> None:
            return None

    def launch_server(*args: Any, **kwargs: Any) -> Any:
        clock["now"] += BROWSER_SECONDS
        return types.SimpleNamespace(ws_endpoint="ws://unit", close=lambda: None)

    client = contextlib.nullcontext(types.SimpleNamespace(firefox=types.SimpleNamespace(connect=lambda endpoint: Browser())))
    monkeypatch.setattr(cells, "WALL", lambda: clock["now"])
    monkeypatch.setattr(cells, "prepare_trust_model", lab)
    monkeypatch.setattr(cells, "copy_trust_model", lambda model, profile: profile)
    monkeypatch.setattr(cells, "returning_profile", lab)
    monkeypatch.setattr(cells, "CellRetailSession", Browser)
    monkeypatch.setattr(cells, "ours_session", Browser)
    monkeypatch.setattr(cells, "ours_browser", lambda session, entered, profile: entered)
    monkeypatch.setattr(remote, "launch_server", launch_server)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: client))
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "read_default_pref", lambda session, name: {"value": True})
    monkeypatch.setattr(cells, "read_first_startup", lambda session: {})
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    return clock


@pytest.mark.parametrize("side, changes", LAUNCHES)
def test_the_clock_of_the_launch_starts_with_the_browser_of_the_run_and_not_with_what_the_lab_does_first(side, changes, lab_clock, tmp_path):
    """RED on the code that read the start before the opener: 33.75 s for a browser that took 2.25, and the 31.5 s of the close of another browser were a launch of ours that missed its deadline (launch.deadline of
    http-525-late, run 50977119429)."""
    path = cells.phases.start(tmp_path / "unit.out.json")
    record = cells.new_record(side, "unit")
    try:
        cells.run_side(side, parsed(side, ca_bundle="ca.pem", **changes), record)
    finally:
        cells.phases.stop()
    assert lab_clock["now"] == 1700000000.0 + LAB_SECONDS + BROWSER_SECONDS, "the lab made the profile of the run first, then its browser started, once each"
    assert record["launch"] == {"ok": True, "error": None, "returned_seconds": BROWSER_SECONDS}, "the seconds of the launch hold what the lab did before the browser: %s" % record["launch"]
    if "timeline" in record:
        assert (record["timeline"]["launch_started"], record["timeline"]["launch_returned_seconds"]) == (1700000000.0 + LAB_SECONDS, BROWSER_SECONDS), record["timeline"]
    assert [line.split(" ", 1)[1] for line in cells.phases.lines(path)] == ["launching", "browser", "closing", "closed"], "the phase file says when the lab had finished: %s" % cells.phases.lines(path)


def test_every_side_of_the_lab_has_a_launch_whose_clock_is_read():
    assert {launch.values[0] for launch in LAUNCHES} == set(cells.OPENERS), "a side of the lab whose launch no test times: its opener must call launch_starts, and LAUNCHES must have it"


def test_a_profile_the_lab_could_not_make_is_a_failed_launch_with_the_seconds_it_took(lab_clock, monkeypatch):
    def broken(*args: Any, **kwargs: Any) -> Path:
        lab_clock["now"] += LAB_SECONDS
        raise RuntimeError("the retail browser that imported the roots of ca.pem ended with code 1")

    monkeypatch.setattr(cells, "prepare_trust_model", broken)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", parsed(ca_bundle="ca.pem"), record)
    assert record["launch"]["ok"] is False and record["launch"]["returned_seconds"] == LAB_SECONDS and "ended with code 1" in record["launch"]["error"]["message"], record["launch"]


def test_a_context_that_asks_a_webrtc_gathers_on_its_own_tab_and_its_own_destination_and_the_default_context_does_not():
    home = lab.client("cli46")
    default = FakeTab(lambda url: {"family": 6, "protocol": "h2"})
    rtc = {"candidates": [line(home.v4.client, 4000)], "gum": None, "error": None}
    second = FakeTab(lambda url: {"family": 4, "protocol": "h2"}, rtc, looks=2)
    asked = {"permission": False, "stun": ["name"], "stun_port": STUN_PORT}
    case = parsed(destinations=["dual"], contexts=[{"name": "proxied", "road": {"kind": "socks5", "host": "px.test", "port": 7}, "destinations": ["v4only"], "webrtc": asked}])
    assert case["contexts"][0]["webrtc"] == asked and case["webrtc"] is None
    record = cells.new_record("ours", "unit")
    cells.measure_tabs(opened(default, {"px.test": second}), case, record)
    assert record["webrtc"] is None and set(record["context_webrtc"]) == {"proxied"}
    assert record["context_webrtc"]["proxied"]["gathering"] == "complete" and [c["address_class"] for c in record["context_webrtc"]["proxied"]["candidates"]] == ["cli46.lan4"]
    assert second.visited[-1] == "https://v4only.test:%d/family?v=0" % SITE_PORT, "WebRTC runs on a document of a destination the context reached"
    assert len(default.visited) == 1 and record["errors"] == []


def test_a_context_that_asks_a_webrtc_and_reached_nothing_is_unmeasured_and_the_cases_that_ask_wrongly_are_refused():
    default = FakeTab(lambda url: {"family": 6, "protocol": "h2"})
    second = FakeTab(lambda url: {"error": "connectionFailure"})
    asked = {"permission": False, "stun": [], "stun_port": None}
    road = {"kind": "socks5", "host": "px.test", "port": 7}
    case = parsed(destinations=[], contexts=[{"name": "proxied", "road": road, "destinations": ["dual"], "webrtc": asked}])
    record = cells.new_record("ours", "unit")
    cells.measure_tabs(opened(default, {"px.test": second}), case, record)
    assert record["context_webrtc"]["proxied"] == cells.webrtc_unmeasured(False)
    assert any("no destination of the proxied context" in e for e in record["errors"])
    with pytest.raises(cells.CaseError, match="permission"):
        parsed(contexts=[{"name": "c", "road": road, "destinations": ["dual"], "webrtc": {"permission": True, "stun": [], "stun_port": None}}])
    with pytest.raises(cells.CaseError, match="no destination"):
        parsed(contexts=[{"name": "c", "road": road, "destinations": [], "webrtc": asked}])


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record and the launch

def test_the_record_has_its_fixed_keys_and_is_json():
    record = cells.new_record("retail", "unit")
    assert set(record) == {"side", "case", "prefs_that_differ", "tls", "launch", "visits", "webrtc", "session", "errors", "road", "declaration", "exit_udp"}
    assert record["exit_udp"] is None
    assert record["tls"] == "acceptInsecureCerts" and cells.new_record("ours", "u")["tls"] == "ignore_https_errors" and cells.new_record("ours-remote", "u")["tls"] == "ignore_https_errors"
    assert record["launch"] == {"ok": False, "error": None} and record["webrtc"] is None and record["session"] is None
    json.dumps(record)


def test_the_exit_udp_of_a_silent_probe_is_unmeasured_and_the_road_the_engine_is_told_carries_no_udp():
    import _lab_egress
    from invisible_core._udp_exit import stun_servers

    exit = _lab_egress.an_exit(verdict="unmeasured")
    found = cells.exit_udp_record(exit, [], {"server": "socks5://px.test:1080"})
    assert found["verdict"] == "unmeasured" and found["probe"] == {"outcome": "silent", "v4": None, "v6": None}
    assert found["exit"] == {"v4": cells.address_class(exit.v4), "v6": None} and found["road"] == {"v4": True, "v6": None, "udp": "none"}, "the road carries the IPv6 address of the exit or None (core ba6fb9d, _exit.py to_road): an exit with no IPv6 is None, read as no class"
    assert found["servers_asked"] == ["%s/%d/%d" % (cells.address_class(host), 6 if ":" in host else 4, port) for host, port in stun_servers(None)] and found["servers_asked"], "the list of the core, each as who/family/port"
    assert "servers" not in found, "the key says what it holds: the servers the launch asked, not the ones the session used"
    json.dumps(found)
    assert exit.v4 not in json.dumps(found), "no address is written"


def test_the_exit_udp_of_a_coherent_mapped_probe_is_coherent_and_the_road_carries_the_udp_whole_behind_a_socks5_proxy_only():
    import _lab_egress

    v4, v6 = services.STUN4, services.STUN6      # two addresses of the lab: only that they differ and are of their family matters
    elsewhere = str(ipaddress.ip_address(int(ipaddress.ip_address(v6)) + 1))      # the next address of the lab's network: not the lab's STUN
    exit = _lab_egress.an_exit(verdict="coherent", v4=v4, v6=v6)
    asked = ["%s:3478" % v4, "[%s]:19302" % v6, "[%s]:443" % elsewhere]
    found = cells.exit_udp_record(exit, asked, {"server": "socks5://px.test:1080", "username": "u", "password": "p"})
    assert found["verdict"] == "coherent" and found["probe"] == {"outcome": "mapped", "v4": cells.address_class(v4), "v6": cells.address_class(v6)}
    assert found["exit"] == {"v4": cells.address_class(v4), "v6": cells.address_class(v6)} and found["road"] == {"v4": True, "v6": cells.address_class(v6), "udp": "whole"}, "the road carries the IPv6 address of the exit (core ba6fb9d, _exit.py to_road), written as its class"
    assert found["servers_asked"] == ["lab-stun/4/3478", "lab-stun/6/19302", "%s/6/443" % cells.address_class(elsewhere)], "the list the core measured with, the ports included, the lab's STUN by its name"
    assert not any(address in json.dumps(found) for address in (v4, v6, elsewhere)), "no address is written"
    assert cells.exit_udp_record(exit, asked[:1], {"server": "http://px.test:8080"})["road"]["udp"] == "none", "a road without a UDP relay carries none whatever the verdict"
    assert cells.exit_udp_record(exit, None, None)["road"]["udp"] == "whole", "the direct line is whole"


def test_the_road_of_the_exit_udp_record_carries_the_class_of_the_ipv6_the_core_puts_on_the_road_and_never_the_address():
    import _lab_egress
    from invisible_core._proxy import parse_proxy, road_of

    v6 = str(ipaddress.ip_address(int(ipaddress.ip_address(services.STUN6)) + 1))      # the next address of the lab's network: an IPv6 exit that is not the lab's STUN (no address is written in this file)
    exit = _lab_egress.an_exit(verdict="coherent", v6=v6)
    proxy = {"server": "socks5://px.test:1080"}
    assert exit.to_road(road_of(parse_proxy(proxy)))["exit"]["v6"] == v6, "the core installed puts the IPv6 address of the exit on its road, not only the family (core ba6fb9d, _exit.py to_road): the cell has to turn it into a class"
    found = cells.exit_udp_record(exit, None, proxy)
    text = json.dumps(found)
    assert found["road"] == {"v4": True, "v6": cells.address_class(v6), "udp": "whole"} and found["exit"]["v6"] == found["road"]["v6"]
    addresses = []
    for token in re.findall(r"[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*", text):
        with contextlib.suppress(ValueError):
            addresses.append(ipaddress.ip_address(token))
    assert v6 not in text and not addresses, "no address, of either family, is written in the record"
    assert cells.exit_udp_record(_lab_egress.an_exit(verdict="coherent"), None, proxy)["road"]["v6"] is None, "an exit with no IPv6 has no class either"


def test_the_exit_udp_of_a_road_without_a_relay_has_no_probe_and_no_verdict_and_a_launch_that_measured_no_exit_has_none():
    import _lab_egress

    found = cells.exit_udp_record(_lab_egress.an_exit(verdict=None), None, None)
    assert found["verdict"] is None and found["probe"] is None
    assert cells.exit_udp_record(None, ["%s:3478" % services.STUN4], {"server": "socks5://px.test:1080"}) is None


def test_the_servers_of_the_exit_udp_are_the_defaults_of_the_core_installed_when_the_launch_names_none():
    import _lab_egress
    from invisible_core import _udp_exit

    exit = _lab_egress.an_exit(verdict="unmeasured")
    expected = ["%s/%d/%d" % (cells.address_class(host), 6 if ":" in host else 4, port) for host, port in (_udp_exit._server(entry) for entry in _udp_exit.DEFAULT_STUN_SERVERS)]
    assert expected, "the core has a default list"
    for named in (None, []):
        assert cells.exit_udp_record(exit, named, {"server": "socks5://px.test:1080"})["servers_asked"] == expected


def test_the_exit_udp_of_the_session_of_ours_is_in_its_record_and_the_other_sides_have_none(monkeypatch, tmp_path):
    import _lab_egress
    import invisible_playwright

    class Session:
        _exit = _lab_egress.an_exit(verdict="unmeasured")

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> Any:
            class Browser:
                def new_page(self, **options: Any) -> Any:
                    return object()
            return Browser()

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Session)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    monkeypatch.setattr(cells, "trusting_profile", lambda stack, case: None)
    asked = ["%s:3478" % services.STUN4]
    case = parsed(road={"kind": "socks5", "host": "px.test", "port": 7}, udp_stun=asked)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", case, record)
    assert record["launch"]["ok"] is True and record["exit_udp"]["verdict"] == "unmeasured" and record["exit_udp"]["servers_asked"] == ["lab-stun/4/3478"]
    assert record["exit_udp"]["road"] == {"v4": True, "v6": None, "udp": "none"}, "no IPv6 on the exit: the road of the core (ba6fb9d, _exit.py to_road) carries None"
    monkeypatch.setitem(cells.OPENERS, "ours-remote", lambda stack, case: cells.Opened(object()))
    remote = cells.new_record("ours-remote", "unit")
    cells.run_side("ours-remote", parsed("ours-remote"), remote)
    assert remote["exit_udp"] is None, "the served browser measures in the process of the server: nothing to read here"
    assert cells.new_record("retail", "unit")["exit_udp"] is None


def test_a_reading_of_the_exit_udp_that_fails_is_a_record_of_the_failure_and_the_launch_stays_ok(monkeypatch):
    import _lab_egress
    import invisible_playwright

    class Session:
        _exit = _lab_egress.an_exit(verdict="unmeasured")

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> Any:
            class Browser:
                def new_page(self, **options: Any) -> Any:
                    return object()
            return Browser()

        def __exit__(self, *exc: Any) -> None:
            return None

    def refusing(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("udp_stun_servers: a bad entry at %s" % services.STUN4)

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Session)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    monkeypatch.setattr(cells, "trusting_profile", lambda stack, case: None)
    monkeypatch.setattr(cells, "exit_udp_record", refusing)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", parsed(road={"kind": "socks5", "host": "px.test", "port": 7}), record)
    assert record["launch"] == {"ok": True, "error": None, "returned_seconds": record["launch"]["returned_seconds"]} and isinstance(record["launch"]["returned_seconds"], (int, float)) and record["launch"]["returned_seconds"] >= 0, record["launch"]
    assert set(record["exit_udp"]) == {"error"} and record["exit_udp"]["error"]["class"] == "ValueError" and "udp_stun_servers" in record["exit_udp"]["error"]["message"]
    assert services.STUN4 not in json.dumps(record["exit_udp"]), "the message of the failure is redacted as every error of the record"
    json.dumps(record)


def test_a_launch_of_ours_that_fails_is_a_record_and_not_an_exception(monkeypatch):
    import invisible_playwright

    class Refusing:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.kwargs = kwargs

        def __enter__(self) -> Any:
            raise RuntimeError("the core refuses a proxy whose exit is %s" % lab.SITE4)

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Refusing)
    case = parsed(road={"kind": "socks5", "host": "px.test", "port": 7}, prefs={"a.b": True})
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", case, record)
    assert record["launch"] == {"ok": False, "error": {"class": "RuntimeError", "message": "the core refuses a proxy whose exit is <address>"}, "returned_seconds": record["launch"]["returned_seconds"]}
    assert record["visits"] == [] and record["webrtc"] is None
    assert record["prefs_that_differ"] == {"a.b": True, HTTP3_PREF: False} and record["road"] == {"kind": "socks5", "host": "px.test", "port": 7}


def test_the_wrapper_is_launched_with_the_prefs_the_road_and_the_certificates_of_the_case(monkeypatch, tmp_path):
    import invisible_playwright

    seen: Dict[str, Any] = {}

    class Page:
        def __init__(self, options: Dict[str, Any]) -> None:
            self.options = options

    class Browser:
        def new_page(self, **options: Any) -> Page:
            seen["page_options"] = options
            return Page(options)

    class Context:
        """What a persistent launch gives back (the case has a CA to trust): its default context, and the browser that owns it."""
        browser = Browser()

    class Recording:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen["args"], seen["kwargs"] = args, kwargs

        def __enter__(self) -> Any:
            seen["environment"] = {k: os.environ.get(k) for k in ("REQUESTS_CA_BUNDLE", "STEALTHFOX_GEOIP_MMDB", "STEALTHFOX_WEBRTC_NETWORK")}
            return Context()

        def _patch_new_context_defaults(self, browser: Any) -> None:
            seen["patched"] = browser

        def __exit__(self, *exc: Any) -> None:
            seen["closed"] = True

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Recording)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: seen.setdefault("measured", True))
    monkeypatch.setattr(cells, "trusting_profile", lambda stack, case: tmp_path)       # the profile of the case is the subject of the tests of the trust model
    case = parsed(road={"kind": "http", "host": "px.test", "port": 8, "user": "u", "password": "p"}, prefs={"a.b": 1}, ca_bundle="ca.pem", geoip_mmdb="geo.mmdb", declaration="v4=a;v6=0;p6=",
                  webrtc={"permission": True, "stun": [], "stun_port": None}, seed=7)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", case, record)
    assert record["launch"]["ok"] is True and seen["measured"] and seen["closed"]
    assert seen["args"] == (7,) and seen["kwargs"]["headless"] is True
    assert seen["kwargs"]["udp_stun_servers"] is None, "a case that names no STUN servers leaves the launch on the defaults"
    assert seen["kwargs"]["proxy"] == {"server": "http://px.test:8", "username": "u", "password": "p"}
    assert seen["kwargs"]["extra_prefs"] == {"a.b": 1, HTTP3_PREF: False, "media.navigator.permission.disabled": True, "media.navigator.permission.fake": True,
                                         "media.navigator.streams.fake": True}
    assert record["prefs_that_differ"][HTTP3_PREF] is False, "the record lists it among the prefs set beyond the defaults of the retail build"
    assert seen["page_options"] == {"ignore_https_errors": True}
    assert seen["environment"] == {"REQUESTS_CA_BUNDLE": "ca.pem", "STEALTHFOX_GEOIP_MMDB": "geo.mmdb", "STEALTHFOX_WEBRTC_NETWORK": "v4=a;v6=0;p6="}
    assert record["declaration"] == "v4=a;v6=0;p6=" and "password" not in json.dumps(record) and record["road"] == {"kind": "http", "host": "px.test", "port": 8}
    assert os.environ.get("REQUESTS_CA_BUNDLE") != "ca.pem", "the environment of the process is what it was when the run ends"


def test_the_wrapper_is_launched_with_the_udp_stun_servers_of_the_case(monkeypatch):
    import invisible_playwright

    seen: Dict[str, Any] = {}

    class Recording:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen["kwargs"] = kwargs

        def __enter__(self) -> Any:
            return object()

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Recording)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    servers = cells.exit_stun_servers(STUN_PORT)
    cells.run_side("ours", parsed(udp_stun=servers), cells.new_record("ours", "unit"))
    assert seen["kwargs"]["udp_stun_servers"] == servers and servers[1].startswith("[") and servers[1].endswith("]:%d" % STUN_PORT)
    assert "udp_stun" not in cells.side_prefs("retail", parsed("retail")) and "udp_stun" not in cells.effective_prefs(parsed(udp_stun=servers)), "no pref carries it: the retail browser has no such input"


def test_a_retail_launch_that_fails_is_a_record_too(monkeypatch):
    def missing() -> str:
        raise cells.retail.MissingReference("MISSING REFERENCE: no retail Firefox 162")

    monkeypatch.setattr(cells.retail, "retail_executable", missing)
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", parsed("retail"), record)
    assert record["launch"]["ok"] is False and record["launch"]["error"]["class"] == "MissingReference" and record["visits"] == []

    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", parsed("retail", road={"kind": "http", "host": "px.test", "port": 8, "user": "u", "password": "p"}), record)
    assert record["launch"]["error"]["class"] == "RoadUnsupported" and "credentials" in record["launch"]["error"]["message"] and record["visits"] == []


def test_the_retail_session_is_given_the_certificate_capability_and_the_prefs_of_the_case(monkeypatch, tmp_path):
    made: Dict[str, Any] = {}

    class Fake(cells.CellRetailSession):
        def __enter__(self) -> "Fake":
            made["prefs"], made["capabilities"], made["executable"] = self.prefs, self.capabilities, self.executable
            return self

        def __exit__(self, *exc: Any) -> None:
            made["closed"] = True

    monkeypatch.setattr(cells, "CellRetailSession", Fake)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: made.setdefault("tab", type(opened.default).__name__))
    case = parsed("retail", prefs={"network.http.happy_eyeballs_enabled": True}, road={"kind": "socks5", "host": "px.test", "port": 7})
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", case, record)
    assert made["capabilities"] == {"acceptInsecureCerts": True} and made["executable"] == "firefox" and made["tab"] == "RetailTab" and made["closed"] is True
    assert made["prefs"]["network.http.happy_eyeballs_enabled"] is True and made["prefs"]["network.proxy.socks"] == "px.test"
    assert made["prefs"][HTTP3_PREF] is False and record["prefs_that_differ"][HTTP3_PREF] is False


def test_the_record_of_a_retail_run_has_the_version_of_the_browser_it_ran(monkeypatch, tmp_path):
    """The gathering that cannot start reads differently from retail 161 on (bug 2087632), so the control takes the version from the ``application.ini`` next to the executable the run launched."""
    (tmp_path / "application.ini").write_text("[App]\nVersion=162.0.2\n", encoding="utf-8")
    executable = str(tmp_path / "firefox")
    assert cells.retail.retail_version(executable) == "162.0.2" and cells.retail.retail_version(str(tmp_path / "other" / "firefox")) is None

    class Fake(cells.CellRetailSession):
        def __enter__(self) -> "Fake":
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(cells, "CellRetailSession", Fake)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: executable)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", parsed("retail"), record)
    assert record["launch"]["ok"] is True and record["retail_version"] == "162.0.2"


def test_both_browsers_are_given_the_pref_that_keeps_http3_on_with_the_root_of_the_lab(monkeypatch):
    """The root of the lab is a third-party root: Firefox 159 would turn HTTP/3 off for it (Http3Session.cpp:2791-2808), in retail and in ours alike. Red if either side loses the pref."""
    import invisible_playwright

    seen: Dict[str, Any] = {}

    class Recording:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen["ours"] = kwargs["extra_prefs"]

        def __enter__(self) -> Any:
            raise RuntimeError("stop here: the prefs are what is read")

        def __exit__(self, *exc: Any) -> None:
            return None

    class Fake(cells.CellRetailSession):
        def __enter__(self) -> "Fake":
            seen["retail"] = self.prefs
            raise RuntimeError("stop here: the prefs are what is read")

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Recording)
    monkeypatch.setattr(cells, "CellRetailSession", Fake)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    for side in ("ours", "retail"):
        cells.run_side(side, parsed(side), cells.new_record(side, "unit"))
    assert seen["ours"][HTTP3_PREF] is False and seen["retail"][HTTP3_PREF] is False


def test_the_command_line_writes_the_record_whatever_the_launch_did(monkeypatch, tmp_path):
    def missing() -> str:
        raise cells.retail.MissingReference("no retail")

    monkeypatch.setattr(cells.retail, "retail_executable", missing)
    case_file, out = tmp_path / "case.json", tmp_path / "out" / "record.json"
    case_file.write_text(json.dumps(case_of()), encoding="utf-8")
    assert cells.main(["run", "--side", "retail", "--case", str(case_file), "--out", str(out)]) == 0
    record = json.loads(out.read_text(encoding="utf-8"))
    assert record["side"] == "retail" and record["case"] == "unit" and record["launch"]["ok"] is False and record["visits"] == []
    case_file.write_text(json.dumps(case_of(declaration="x")), encoding="utf-8")
    assert cells.main(["run", "--side", "retail", "--case", str(case_file), "--out", str(out)]) == 2
    assert json.loads(out.read_text(encoding="utf-8"))["launch"]["error"]["class"] == "CaseError"



# ---------------------------------------------------------------------------------------------------------------------------------------------- the failures of a navigation, and the trust of the retail browser

@pytest.mark.parametrize("text, name", [
    ("Page.goto: NS_ERROR_UNKNOWN_HOST\nCall log:\n  - navigating to x", "NS_ERROR_UNKNOWN_HOST"),
    ("Page.goto: NS_ERROR_CONNECTION_REFUSED at https://dual.test/", "NS_ERROR_CONNECTION_REFUSED"),
    ("Page.goto: Timeout 60000ms exceeded", None),
    (None, None),
])
def test_the_name_mozilla_gives_a_failed_navigation(text, name):
    assert cells.error_name(text) == name


def test_a_navigation_that_failed_with_no_error_page_is_an_outcome_with_the_name_of_the_error():
    def behaviour(url: str) -> Dict[str, Any]:
        return {"raise": "Page.goto: NS_ERROR_UNKNOWN_HOST"} if "v6only" in url else {"family": 4, "protocol": "h2"}

    record = measure(FakeTab(behaviour), destinations=["v6only", "v4only"], h3_visits=3)
    rows = {r["dest"]: r for r in record["visits"] if r["n"] == 1}
    assert rows["v6only"]["outcome"] == "error:NS_ERROR_UNKNOWN_HOST" and rows["v6only"]["family"] is None
    assert len([r for r in record["visits"] if r["dest"] == "v6only"]) == 1
    # NS_ERROR_UNKNOWN_HOST is in the list of the failures of the top level that bring the page of the error (nsDocShell.cpp:6178, ``FilterStatusForErrorPage``; shown when the status is filtered as an error, :6359-6366): a tab that
    # never shows it within the guard is a blocked error that names the failure, and the row keeps the name
    assert len(record["errors"]) == 1 and record["errors"][0].startswith("blocked:") and "NS_ERROR_UNKNOWN_HOST" in record["errors"][0] and "default/v6only/1" in record["errors"][0], record["errors"]
    # the error page, when there is one, is read first: it is what the retail browser says too
    assert cells.read_visit(FakeTab(lambda url: {"error": "dnsNotFound"}), "default", "dual", 1, "x", [])["outcome"] == "error:dnsNotFound"


def pem_of(*bodies: str) -> str:
    return "".join("-----BEGIN CERTIFICATE-----\n%s\n-----END CERTIFICATE-----\n" % body for body in bodies)


def test_the_certificates_of_a_pem_file_are_its_bodies():
    text = "-----BEGIN CERTIFICATE-----\nQUJD\nREVG\n-----END CERTIFICATE-----\n" + pem_of("R0hJ")
    assert cells.pem_bodies(text) == ["QUJDREVG", "R0hJ"] and cells.pem_bodies("") == []
    assert 'addCertFromBase64(base64, "C,,")' in cells.TRUST_ROOT_JS, "trusted for TLS sites, as a root a user installed"


def test_the_retail_session_imports_each_root_of_the_bundle_before_any_visit(tmp_path):
    bundle = tmp_path / "ca.pem"
    bundle.write_text(pem_of("QUJD", "REVG"), encoding="ascii")
    calls: List[Any] = []

    class Session(cells.CellRetailSession):
        def call(self, context: str, command: str, params: Dict[str, Any]) -> Any:
            calls.append((context, command, params["script"], params["args"]))
            return {"value": "{}"}

    session = Session("firefox", {}, cells.RETAIL_CAPABILITIES, str(bundle))
    session.trust_roots(session.trusted_ca)
    assert [(c[0], c[1], c[2] is cells.TRUST_ROOT_JS, c[3]) for c in calls] == [("chrome", "WebDriver:ExecuteScript", True, ["QUJD"]), ("chrome", "WebDriver:ExecuteScript", True, ["REVG"])]


def test_the_retail_session_given_a_trust_model_has_its_files_in_the_profile_before_the_process_starts_and_imports_nothing(monkeypatch, tmp_path):
    """RED on a session that has no ``trust_model``: a browser whose prefs make it connect to the lab CA at start (DoH) must start on a profile that already trusts it, not import the roots after the start, where the import
    races the trust cache (``NSSCertDBTrustDomain::GetCertTrust`` inserts into it after ``ChangeCertTrustWithPossibleAuthentication`` cleared it)."""
    import webfont_probe

    model = tmp_path / "model"
    model.mkdir()
    for name in cells.TRUST_DATABASE_FILES:
        (model / name).write_bytes(("model " + name).encode())
    (model / "pkcs11.txt").write_text("not copied")
    seen: Dict[str, Any] = {"calls": []}

    class Display:
        def __enter__(self) -> "Display":
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

        def environ(self, base: Dict[str, str]) -> Dict[str, str]:
            return base

    class Process:
        pid = 0

    def popen(command: List[str], **kwargs: Any) -> Process:
        profile = Path(command[command.index("-profile") + 1])
        seen["at_start"] = {p.name: p.read_bytes() for p in profile.iterdir()}
        return Process()

    class Marionette:
        def __init__(self, port: int) -> None:
            seen["calls"].append(("connect", port))

        def call(self, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
            seen["calls"].append((command, params.get("script")))
            if params.get("script") == cells.PROFILE_PROBE_JS:      # the control of the profile: the browser that has the prefs of its user.js and the defaults of a user's Firefox (a platform that keeps no setting per installation)
                assert command == "WebDriver:ExecuteAsyncScript", "the probe is asynchronous: it reads the settings of the installation with a promise"
                names = params["args"][0]
                live = dict(cells.LAB_RETAIL_DEFAULTS, **seen["user_js"])
                return {"value": json.dumps({"applied": False, "values": {n: live.get(n) for n in names}, "user": {n: n in seen["user_js"] for n in names},
                                             "installation": {"supported": False, "values": {}, "in_file": {}}})}
            return {"value": "{}"}

    class Session(cells.CellRetailSession):
        def __exit__(self, *exc: Any) -> None:          # the real one kills the process tree of ``Process.pid``: there is none here
            seen["profile"] = self._profile
            shutil.rmtree(self._profile, ignore_errors=True)

    monkeypatch.setattr(cells, "OwnDisplay", Display)
    monkeypatch.setattr(cells, "subprocess", type("Subprocess", (), {"Popen": staticmethod(popen), "DEVNULL": -3}))
    monkeypatch.setattr(webfont_probe, "marionette_active_port", lambda profile, timeout: 4242)
    monkeypatch.setattr(webfont_probe, "_Marionette", Marionette)
    session = Session("firefox", {"network.trr.mode": 3}, cells.RETAIL_CAPABILITIES, trust_model=model)
    seen["user_js"] = session.profile_prefs()
    with session:
        pass
    assert seen["at_start"]["cert9.db"] == b"model cert9.db" and seen["at_start"]["key4.db"] == b"model key4.db", "the files of the model were not in the profile when the process started"
    assert sorted(seen["at_start"]) == sorted(["user.js"] + list(cells.TRUST_DATABASE_FILES)), "the profile has the prefs and the files of the model and nothing else"
    assert [c for c in seen["calls"] if c[1] == cells.TRUST_ROOT_JS] == [], "a root was imported after the start"
    assert not Path(seen["profile"]).exists()


def test_the_retail_session_is_given_the_roots_by_the_import_or_by_a_model_never_both(tmp_path):
    with pytest.raises(ValueError, match="not both"):
        cells.CellRetailSession("firefox", {}, {}, trusted_ca="ca.pem", trust_model=tmp_path)
    assert cells.CellRetailSession("firefox", {}, {}, trusted_ca="ca.pem").trust_model is None
    assert cells.CellRetailSession("firefox", {}, {}, trust_model=tmp_path).trusted_ca is None


def test_the_retail_output_says_when_it_trusts_the_ca_of_the_lab(monkeypatch):
    made: Dict[str, Any] = {}

    class Fake(cells.CellRetailSession):
        def __enter__(self) -> "Fake":
            made["trusted_ca"], made["trust_model"] = self.trusted_ca, self.trust_model
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(cells, "CellRetailSession", Fake)
    monkeypatch.setattr(cells, "prepare_trust_model", lambda executable, bundle, model: made.setdefault("prepared", (executable, bundle, model)) and model)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    with_ca = cells.new_record("retail", "unit")
    cells.run_side("retail", parsed("retail", ca_bundle="lab-ca.pem"), with_ca)
    assert with_ca["tls"] == "acceptInsecureCerts+trusted_ca" and made["trusted_ca"] is None, "the roots are not imported after the start"
    assert made["prepared"][:2] == ("firefox", "lab-ca.pem") and made["trust_model"] == made["prepared"][2], "the files that trust the CA of the case are in the profile before the start"
    made.clear()
    without = cells.new_record("retail", "unit")
    cells.run_side("retail", parsed("retail"), without)
    assert without["tls"] == "acceptInsecureCerts" and made["trusted_ca"] is None and made["trust_model"] is None and "prepared" not in made
    assert cells.new_record("ours", "unit")["tls"] == "ignore_https_errors"


# ---------------------------------------------------------------------------------------------------------------------------------------------- ours trusts the CA of the lab as the retail browser does: in its profile

def trusting_fakes(monkeypatch, tmp_path, seen: Dict[str, Any], write_databases: bool = True) -> None:
    """A fake retail session that writes the databases of its profile the way the import of a root does (each root is appended to ``cert9.db``), a fake wrapper that reads the profile it is given when it starts (the
    stack removes the directory afterwards), and the retail executable."""
    import invisible_playwright

    # The fake is the retail browser that makes the model: this unit tests what the lab does with a model made that way (Windows, and a Linux that is not the one of the e2e);
    # the model made by certutil on Linux, and that the choice follows the system, are tests of tests/test_the_browser_that_prepares_the_trust_model_ends_by_quit_and_not_by_kill.py.
    monkeypatch.setattr(cells, "TRUST_MODEL_BY_CERTUTIL", False)

    class Page:
        def __init__(self, owner: str) -> None:
            self.owner = owner

    class Browser:
        def new_page(self, **options: Any) -> Page:
            seen["page"] = ("browser.new_page", options)
            return Page("browser")

        def new_context(self, **options: Any) -> Any:
            seen["context"] = options
            return type("Ctx", (), {"new_page": lambda self_: Page("context"), "close": lambda self_: None})()

    class Context:
        browser = Browser()

        def new_page(self, **options: Any) -> Page:
            seen["page"] = ("context.new_page", options)
            return Page("default context")

    class Retail(cells.CellRetailSession):
        def __enter__(self) -> "Retail":
            self._profile = str(tmp_path / "retail-profile")
            Path(self._profile).mkdir()
            seen["retail_started_with"] = (self.executable, self.trusted_ca, dict(self.prefs), dict(self.capabilities))
            if write_databases:
                Path(self._profile, "cert9.db").write_bytes(b"roots:")
                Path(self._profile, "key4.db").write_bytes(b"keys")
                Path(self._profile, "pkcs11.txt").write_text("configdir='sql:%s'" % self._profile)
            if self.trusted_ca:
                self.trust_roots(self.trusted_ca)
            return self

        def call(self, context: str, command: str, params: Dict[str, Any]) -> Any:
            assert (context, command, params["script"]) == ("chrome", "WebDriver:ExecuteScript", cells.TRUST_ROOT_JS)
            if Path(self._profile, "cert9.db").exists():
                with open(Path(self._profile, "cert9.db"), "ab") as database:
                    database.write(params["args"][0].encode("ascii") + b";")
            return {"value": "{}"}

        def quit(self, seconds: float = 90.0) -> int:
            """As the real session's (``RetailSession.quit``, tests/_retail_reference.py): an open session is ended the way a user's ends and its exit code is returned; one that is not open is a ``RuntimeError``."""
            if self._profile is None:
                raise RuntimeError("the retail session is not open")
            seen["retail_quit"] = True
            return 0

        def __exit__(self, *exc: Any) -> None:
            seen["retail_closed"] = True

    class Ours:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen["args"], seen["kwargs"] = args, kwargs

        def __enter__(self) -> Any:
            seen["retail_closed_at_launch"] = seen.get("retail_closed", False)
            profile = seen["kwargs"].get("profile_dir")
            if profile is not None:
                seen["profile_files"] = sorted(path.name for path in Path(profile).iterdir())
                seen["cert9"] = Path(profile, "cert9.db").read_bytes()
                seen["profile"] = Path(profile)
            return Context() if profile is not None else Browser()

        def _patch_new_context_defaults(self, browser: Any) -> None:
            seen["patched"] = browser

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Ours)
    monkeypatch.setattr(cells, "CellRetailSession", Retail)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: seen.setdefault("opened", opened))


def test_ours_starts_on_a_profile_whose_database_of_roots_the_retail_function_prepared(monkeypatch, tmp_path):
    """RED on the code that gives ours no profile: ``ignore_https_errors`` is the context's, and the browser's own requests (the DoH ones, of the default context) fail with SEC_ERROR_UNKNOWN_ISSUER where retail's trust the CA."""
    bundle = tmp_path / "ca.pem"
    bundle.write_text(pem_of("QUJD", "REVG"), encoding="ascii")
    seen: Dict[str, Any] = {}
    trusting_fakes(monkeypatch, tmp_path, seen)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", parsed(ca_bundle=str(bundle), seed=7), record)
    assert record["launch"] == {"ok": True, "error": None, "returned_seconds": record["launch"]["returned_seconds"]}, record["launch"]
    assert "retail_started_with" in seen, "ours was started with no retail browser to prepare a profile that trusts the CA of the case (it has no profile_dir: %s)" % seen["kwargs"].get("profile_dir")
    assert seen["retail_started_with"][:2] == ("firefox", str(bundle)), "the model is made by the retail executable, from the bundle of the case"
    assert seen["cert9"] == b"roots:QUJD;REVG;", "the database ours starts with holds each root the retail function imported, in order"
    assert seen["profile_files"] == ["cert9.db", "key4.db"], "the databases and nothing else (pkcs11.txt names the directory of the profile it was made in)"
    assert seen["retail_closed_at_launch"] is True, "the retail browser that made the model is closed before ours starts"
    assert seen["retail_quit"] is True, "the retail browser that made the model was ended the way a user's ends (quit) before its files were copied"
    assert seen["args"] == (7,), "the seed of the case is the seed of ours: the profile has no record of another"
    assert not seen["profile"].exists(), "the directory of the session is removed when the session ends"
    assert record["tls"] == cells.TLS_OURS_CA == "ignore_https_errors+trusted_ca"


def remote_fakes(monkeypatch, seen: Dict[str, Any]) -> None:
    """``launch_server`` that makes the call the real one makes (``remote._launch_params`` read by the module's name, so what the lab patched is what runs) and reads the directory of ``userDataDir`` at that moment (the stack removes
    it afterwards), and a client of Playwright that is a fake with nothing to connect to."""
    import sys
    import types

    from invisible_playwright._juggler import remote

    monkeypatch.setattr(remote, "_launch_params", lambda *args, **kwargs: {"firefoxUserPrefs": {}, "args": []})

    class Server:
        ws_endpoint = "ws://unit"

        def close(self) -> None:
            seen["server_closed"] = True

    def launch_server(*args: Any, **kwargs: Any) -> Server:
        params = remote._launch_params(object(), virtual_display=True, headless=True, timeout_ms=1000, notes=[])
        seen["params"], seen["kwargs"] = params, kwargs
        seen["retail_closed_at_launch"] = seen.get("retail_closed", False)
        directory = params.get("userDataDir")
        if directory is not None:
            seen["profile_files"] = sorted(path.name for path in Path(directory).iterdir())
            seen["cert9"] = Path(directory, "cert9.db").read_bytes()
            seen["profile"] = Path(directory)
        return Server()

    class Context:
        def new_page(self) -> object:
            return object()

        def close(self) -> None:
            return None

    class Browser:
        def new_context(self, **options: Any) -> Context:
            return Context()

        def close(self) -> None:
            return None

    class Client:
        firefox = types.SimpleNamespace(connect=lambda endpoint: Browser())

        def __enter__(self) -> "Client":
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(remote, "launch_server", launch_server)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: Client()))


def test_ours_remote_starts_on_the_profile_that_ours_starts_on(monkeypatch, tmp_path):
    """RED on the code that gives ``launch_server`` no profile: the served browser started with no roots of the lab, and the Remote Settings of the lab answered it with SEC_ERROR_UNKNOWN_ISSUER (mozlog main.18628:10271 of run
    49853965544) where ours in process, on the profile of ``trusting_profile``, and retail did not. ``launch_server`` has no option for it: the lab puts ``userDataDir`` in the params of that one launch (``remote._launch_params``,
    which ``op_launch`` of server.py reads), and the patch does not outlive the call."""
    bundle = tmp_path / "ca.pem"
    bundle.write_text(pem_of("QUJD", "REVG"), encoding="ascii")
    case = dict(ca_bundle=str(bundle), seed=7)
    in_process: Dict[str, Any] = {}
    (tmp_path / "one").mkdir()
    trusting_fakes(monkeypatch, tmp_path / "one", in_process)
    cells.run_side("ours", parsed("ours", **case), cells.new_record("ours", "unit"))

    served: Dict[str, Any] = {}
    (tmp_path / "two").mkdir()
    trusting_fakes(monkeypatch, tmp_path / "two", served)
    remote_fakes(monkeypatch, served)
    from invisible_playwright._juggler import remote
    original = remote._launch_params
    record = cells.new_record("ours-remote", "unit")
    cells.run_side("ours-remote", parsed("ours-remote", **case), record)
    assert record["launch"] == {"ok": True, "error": None, "returned_seconds": record["launch"]["returned_seconds"]}, record["launch"]
    assert "profile_files" in served, "ours-remote was launched with no userDataDir: %s" % sorted(served.get("params", {}))
    assert served["profile_files"] == in_process["profile_files"] == ["cert9.db", "key4.db"], "the same files, and nothing else"
    assert served["cert9"] == in_process["cert9"] == b"roots:QUJD;REVG;", "the same roots, imported by the retail function, in the same order"
    assert served["retail_closed_at_launch"] is True, "the retail browser that made the model is closed before the served browser starts"
    assert served["params"]["firefoxUserPrefs"] == {} and served["params"]["args"] == [], "what the launch built is kept; only the directory is added"
    assert not served["profile"].exists(), "the directory is the stack's: removed when the session ends"
    assert served["server_closed"] is True
    assert remote._launch_params is original, "the patch lasts for the one launch"
    assert record["tls"] == cells.TLS_OURS_CA


def test_ours_remote_with_no_ca_is_launched_with_no_profile(monkeypatch, tmp_path):
    served: Dict[str, Any] = {}
    (tmp_path / "two").mkdir()
    trusting_fakes(monkeypatch, tmp_path / "two", served)
    remote_fakes(monkeypatch, served)

    class NoRetail(cells.CellRetailSession):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise AssertionError("a retail browser was started to prepare a profile for a case that has no CA")

    monkeypatch.setattr(cells, "CellRetailSession", NoRetail)
    record = cells.new_record("ours-remote", "unit")
    cells.run_side("ours-remote", parsed("ours-remote"), record)
    assert record["launch"]["ok"] is True and "userDataDir" not in served["params"] and record["tls"] == cells.TLS_OURS


def test_the_pages_of_ours_stay_in_new_contexts_of_the_browser_that_owns_the_profile(monkeypatch, tmp_path):
    bundle = tmp_path / "ca.pem"
    bundle.write_text(pem_of("QUJD"), encoding="ascii")
    seen: Dict[str, Any] = {}
    trusting_fakes(monkeypatch, tmp_path, seen)
    cells.run_side("ours", parsed(ca_bundle=str(bundle)), cells.new_record("ours", "unit"))
    opened = seen["opened"]
    assert seen["page"] == ("browser.new_page", {"ignore_https_errors": True}), "a context of its own, not the page of the persistent default context"
    assert seen["patched"] is not None, "the contexts made from the persistent launch get the defaults of the profile, as those of a launch that is not persistent"
    opened.new_tab({"kind": "http", "host": "px.test", "port": 8})
    assert seen["context"] == {"ignore_https_errors": True, "proxy": {"server": "http://px.test:8"}}


def test_a_case_with_no_ca_prepares_no_profile_and_ours_starts_as_before(monkeypatch, tmp_path):
    seen: Dict[str, Any] = {}
    trusting_fakes(monkeypatch, tmp_path, seen)

    class NoRetail(cells.CellRetailSession):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise AssertionError("a retail browser was started to prepare a profile for a case that has no CA")

    monkeypatch.setattr(cells, "CellRetailSession", NoRetail)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", parsed(), record)
    assert seen["kwargs"].get("profile_dir") is None and "patched" not in seen
    assert seen["page"] == ("browser.new_page", {"ignore_https_errors": True}) and record["tls"] == cells.TLS_OURS == "ignore_https_errors"


def test_a_model_the_retail_browser_did_not_write_is_a_failed_launch_with_the_words(monkeypatch, tmp_path):
    bundle = tmp_path / "ca.pem"
    bundle.write_text(pem_of("QUJD"), encoding="ascii")
    seen: Dict[str, Any] = {}
    trusting_fakes(monkeypatch, tmp_path, seen, write_databases=False)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", parsed(ca_bundle=str(bundle)), record)
    assert record["launch"]["ok"] is False and record["launch"]["error"]["class"] == "RuntimeError" and "cert9.db" in record["launch"]["error"]["message"]
    assert "kwargs" not in seen and record["visits"] == [], "ours was not started on a profile with no roots"


def test_the_model_is_copied_into_a_new_directory_for_each_session(tmp_path):
    model = tmp_path / "model"
    model.mkdir()
    for name in cells.TRUST_DATABASE_FILES:
        (model / name).write_bytes(name.encode())
    (model / "pkcs11.txt").write_text("not copied")
    one, two = cells.copy_trust_model(model, tmp_path / "one"), cells.copy_trust_model(model, tmp_path / "two")
    assert sorted(p.name for p in one.iterdir()) == sorted(cells.TRUST_DATABASE_FILES) == sorted(p.name for p in two.iterdir())
    (one / "cert9.db").write_bytes(b"changed by the first session")
    assert (two / "cert9.db").read_bytes() == b"cert9.db" and (model / "cert9.db").read_bytes() == b"cert9.db"


def test_the_remote_side_records_that_it_trusts_the_ca_of_the_lab(monkeypatch):
    """RED on the code that leaves ours-remote on a profile with no roots: the record said ``ignore_https_errors`` for it, as for a browser that does not trust the CA. The Remote Settings of the lab answers the browser's own
    request with the certificate of its CA, and a served browser that does not trust it reads SEC_ERROR_UNKNOWN_ISSUER where retail does not (mozlog main.18628:10271 of run 49853965544, SEC_ERROR_UNKNOWN_ISSUER from the Remote
    Settings of the lab). It still has no model (``launch_server`` serves no persistent profile: the profile is new, with only the roots)."""
    opened: List[Any] = []
    monkeypatch.setitem(cells.OPENERS, "ours-remote", lambda stack, case: opened.append((case["ca_bundle"], case["profile_model"])) or cells.Opened(object()))
    monkeypatch.setattr(cells, "measure_tabs", lambda opened_, case, record: None)
    monkeypatch.setattr(cells, "CellRetailSession", None)
    remote = cells.new_record("ours-remote", "unit")
    cells.run_side("ours-remote", parsed("ours-remote", ca_bundle="ca.pem"), remote)
    assert opened == [("ca.pem", None)] and remote["tls"] == cells.TLS_OURS_CA == "ignore_https_errors+trusted_ca"
    plain = cells.new_record("ours-remote", "unit")
    cells.run_side("ours-remote", parsed("ours-remote"), plain)
    assert plain["tls"] == cells.TLS_OURS, "a case with no CA to trust says what it always said"


def test_every_side_has_its_test_that_it_trusts_the_ca_of_the_lab():
    """A side of the lab that is added without a test of its trust is red: ours-remote was started on a profile with no roots for as long as nothing asked it (run 49853965544)."""
    tests_of_the_trust = {"retail": "test_the_retail_output_says_when_it_trusts_the_ca_of_the_lab",
                          "ours": "test_ours_starts_on_a_profile_whose_database_of_roots_the_retail_function_prepared",
                          "ours-remote": "test_ours_remote_starts_on_the_profile_that_ours_starts_on"}
    assert sorted(tests_of_the_trust) == sorted(cells.SIDES), "a side with no test of its trust, or a test of a side that is gone"
    missing = [name for name in tests_of_the_trust.values() if not callable(globals().get(name))]
    assert not missing, "the tests of the trust that are not in this file: %s" % missing
    assert sorted(cells.TLS_WITH_CA) == sorted(cells.SIDES), "every side says in its record what it trusts"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the matrix keeps the raw records and one trust file for the whole lab

def test_the_report_folder_keeps_the_raw_record_of_every_run_and_the_lab_has_one_trust_file(tmp_path):
    import test_dualstack_matrix_e2e as e2e

    class Run:
        def __init__(self, record: Dict[str, Any]) -> None:
            self.record = record

    again = e2e.Look(Run({"case": "e"}), "ours-proxy-https_direct.look2", {"cli46:plain": Run({"case": "f"})}, {"cli46:plain": "retail-cli46_plain.look2.proxy-https_direct"})      # a further reading of a cell (``Measured.looks``)
    measured = type("M", (), {"ours": {"proxy-https/direct": Run({"case": "a"})}, "references": {"cli46:plain": Run({"case": "b"})},
                              "diagnoses": {"authority": (Run({"case": "c"}), Run({"case": "d"}))}, "looks": {"proxy-https/direct": [again]}})()
    e2e.write_records(measured, tmp_path / "records")
    assert sorted(p.name for p in (tmp_path / "records").iterdir()) == ["ours-authority.json", "ours-proxy-https_direct.json", "ours-proxy-https_direct.look2.json", "ref-authority.json",
                                                                       "ref-cli46_plain.json", "ref-cli46_plain.look2.proxy-https_direct.json"]
    assert json.loads((tmp_path / "records" / "ref-cli46_plain.look2.proxy-https_direct.json").read_text(encoding="utf-8")) == {"case": "f"}, "the retail run made again for a further reading is kept too"
    assert json.loads((tmp_path / "records" / "ref-authority.json").read_text(encoding="utf-8")) == {"case": "d"}, "a diagnosis keeps both of its records"
    assert json.loads((tmp_path / "records" / "ref-cli46_plain.json").read_text(encoding="utf-8")) == {"case": "b"}
    first, second = tmp_path / "sites.pem", tmp_path / "proxies.pem"
    first.write_text(pem_of("QUJD").rstrip("\n"), encoding="ascii")
    second.write_text(pem_of("REVG"), encoding="ascii")
    assert cells.pem_bodies(e2e._trust_of_the_lab(tmp_path, first, second).read_text(encoding="ascii")) == ["QUJD", "REVG"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- a navigation that failed is settled before the next one, and a timeout is an outcome

def test_a_navigation_that_timed_out_is_error_timeout_with_its_limit_in_the_errors():
    assert cells.navigation_timeout("Page.goto: Timeout 60000ms exceeded.\nCall log:") == 60000 and cells.navigation_timeout("Page.goto: NS_ERROR_UNKNOWN_HOST") is None and cells.navigation_timeout(None) is None
    record = measure(FakeTab(lambda url: {"raise": "Page.goto: Timeout 60000ms exceeded."}), destinations=["v4only"], h3_visits=2)
    assert [(r["outcome"], r["family"]) for r in record["visits"]] == [("error:timeout", None)]
    assert record["errors"] == ["visit default/v4only/1: the navigation did not end within its limit of 60000 ms"]
    assert cells.GOTO_MS >= 30000, "the limit of a navigation is not under the 30 s the tests give a wait for something that must happen"


class SlowErrorPage(FakeTab):
    """The browser puts the page of the error in the tab only some looks after the navigation was refused, as the engine does: a navigation made before that is interrupted by it."""

    def __init__(self, looks_until_the_page: int) -> None:
        super().__init__(lambda url: {"family": 4, "protocol": "h2"})
        self.looks_until_the_page, self.looks = looks_until_the_page, 0
        self.interrupted: List[str] = []

    def goto(self, url: str) -> Optional[str]:
        if self.looks_until_the_page and self.looks < self.looks_until_the_page and self.visited and "v6only" in self.visited[-1]:
            self.interrupted.append(url)
        self.visited.append(url)
        if "v6only" in url:
            self.looks = 0
            self.url = url
            return "Page.goto: NS_ERROR_UNKNOWN_HOST"
        self.url = url
        return None

    def current_url(self) -> Optional[str]:
        if self.visited and "v6only" in self.visited[-1]:
            self.looks += 1
            if self.looks >= self.looks_until_the_page:
                self.url = "about:neterror?e=dnsNotFound&u=x"
        return self.url


def test_the_next_navigation_waits_for_the_page_of_the_error_of_the_last_one(monkeypatch):
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 30.0)
    tab = SlowErrorPage(looks_until_the_page=3)
    record = measure(tab, destinations=["v6only", "v4only"])
    assert [(r["dest"], r["outcome"]) for r in record["visits"]] == [("v6only", "error:dnsNotFound"), ("v4only", "ok")], "the code of the page that came, as retail reads it"
    assert [(r["error_page"], r["error_name"]) for r in record["visits"] if r["dest"] == "v6only"] == [("dnsNotFound", "NS_ERROR_UNKNOWN_HOST")]
    assert tab.interrupted == [], "the next navigation came while the page of the error was still on its way"
    assert record["errors"] == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the QUIC connection of an Alt-Svc is waited for, as an event of the site's log

def quic_record(seq: int, host: str = "dual.test", family: int = 6, event: str = "handshake", port: int = SITE_PORT, transport: str = "quic", service: str = "site") -> Dict[str, Any]:
    return {"seq": seq, "service": service, "event": event, "transport": transport, "family": family, "host": host, "port": port}


def test_the_record_that_says_a_quic_connection_arrived():
    records = [quic_record(1), quic_record(2, host="v4only.test"), quic_record(3, transport="tcp"), quic_record(4, port=SITE_PORT + 1), quic_record(5, event="accept")]
    assert cells.quic_handshake(records, 0, "dual.test", SITE_PORT)["seq"] == 1
    assert cells.quic_handshake(records, 1, "dual.test", SITE_PORT) is None, "a connection before the visit is not the visit's"
    assert cells.quic_handshake(records, 0, "v4only.test", SITE_PORT)["seq"] == 2
    assert cells.quic_handshake(records, 0, "h3hint.test", SITE_PORT) is None, "another name is another connection"
    assert cells.quic_handshake([quic_record(7, host="")], 0, None, SITE_PORT)["family"] == 6, "an address has no server name: the port says which site"
    assert cells.quic_handshake([quic_record(8, service="echo")], 0, None, SITE_PORT) is None
    case = parsed(destinations=["dual", "lit6", "h3hint"], hint_port=HINT_PORT)
    assert cells.quic_target(case, "dual") == ("dual.test", SITE_PORT) and cells.quic_target(case, "lit6") == (None, SITE_PORT) and cells.quic_target(case, "h3hint") == ("h3hint.test", HINT_PORT)


class FakeClock:
    """The time of a test: it only moves when the tab says a visit took a second."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class QuicTab(FakeTab):
    """A tab on a site that serves the pages over h2 until the visit ``quic_from``, and from then over QUIC (the Alt-Svc map of the browser is ready): the site writes what it served in its log, each request with
    the query of the visit. A visit takes a second of the fake clock, nothing else moves it."""

    def __init__(self, log: Path, quic_from: Optional[int], clock: FakeClock, family: int = 6, handshake_at: Optional[int] = None) -> None:
        super().__init__(self.answer)
        self.log, self.quic_from, self.clock, self.family, self.handshake_at = log, quic_from, clock, family, handshake_at
        self.seq = 0
        self.events: List[str] = []

    def write(self, **record: Any) -> None:
        self.seq += 1
        with open(self.log, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"seq": self.seq, "service": "site", "family": self.family, "port": SITE_PORT, "path": services.FAMILY_PATH, **record}) + "\n")

    def over_quic(self, n: int) -> bool:
        return self.quic_from is not None and n >= self.quic_from

    def answer(self, url: str) -> Dict[str, Any]:
        return {"family": self.family, "protocol": "h3" if self.over_quic(int(url.rsplit("v=", 1)[1])) else "h2"}

    def goto(self, url: str) -> Optional[str]:
        n = int(url.rsplit("v=", 1)[1])
        self.events.append("visit")
        self.clock.now += 1.0
        if self.handshake_at == n:
            self.write(event="handshake", transport="quic", host="dual.test", alpn="h3")
        quic = self.over_quic(n)
        self.write(event="request", transport="quic" if quic else "tcp", host="dual.test:%d" % SITE_PORT, alpn="h3" if quic else "h2", query="?v=%d" % n)
        return super().goto(url)

    def pause(self) -> None:
        self.events.append("pause")


def quic_case(log: Path, **changes: Any) -> Dict[str, Any]:
    return parsed(**{"destinations": ["dual"], "h3_visits": 4, "site_log": str(log), "quic_road": True, **changes})


def run_visits(tab: QuicTab, case: Dict[str, Any]) -> Dict[str, Any]:
    record = cells.new_record("ours", "unit")
    cells.visit_destination(tab, case, record, "default", "dual", tab.clock)
    return record


def reading(record: Dict[str, Any]) -> str:
    """What the matrix reads of the column h3 (``_dualstack_matrix``: the first visit that is ``ok`` and says h3)."""
    rows = [r for r in record["visits"] if r["outcome"] == "ok" and r["protocol"] == "h3"]
    return "h3/%s" % rows[0]["family"] if rows else "no-h3"


def test_the_request_over_quic_of_a_visit_is_the_record_with_its_query():
    records = [dict(quic_record(1), event="request", path="/family", query="?v=2", host="dual.test:%d" % SITE_PORT), dict(quic_record(2), event="request", path="/family", query="?v=3", host="")]
    assert cells.quic_request(records, 0, "dual.test", SITE_PORT, 2)["seq"] == 1
    assert cells.quic_request(records, 0, "dual.test", SITE_PORT, 3)["seq"] == 2
    assert cells.quic_request(records, 0, "dual.test", SITE_PORT, 4) is None, "no other visit's request"
    assert cells.quic_request(records, 1, "dual.test", SITE_PORT, 2) is None, "a request before the visit is not the visit's"
    assert cells.quic_request(records, 0, "v4only.test", SITE_PORT, 2) is None, "another name is another destination"
    assert cells.quic_request(records, 0, None, SITE_PORT, 2)["family"] == 6, "a literal has no name: the port says which site"
    assert cells.quic_request(records, 0, None, SITE_PORT + 1, 2) is None
    assert cells.quic_request([dict(quic_record(3), event="handshake", query="?v=2", path="/family")], 0, None, SITE_PORT, 2) is None, "a handshake is not a request"
    assert cells.quic_request([dict(quic_record(4, transport="tcp"), event="request", query="?v=2", path="/family")], 0, None, SITE_PORT, 2) is None, "a request over TCP is not QUIC"


def test_the_third_visit_is_the_one_served_over_quic_and_a_visit_more_confirms_it(tmp_path):
    log = tmp_path / "services.jsonl"
    tab = QuicTab(log, quic_from=3, clock=FakeClock())
    record = run_visits(tab, quic_case(log))
    rows = record["visits"]
    assert [(r["n"], r["protocol"]) for r in rows] == [(1, "h2"), (2, "h2"), (3, "h3"), (4, "h3")], "the third visit reads h3 and one more confirms it, and no more"
    assert [r["quic"]["request"] for r in rows] == [False, False, True, True] and rows[2]["quic"]["family"] == 6 and rows[0]["quic"]["family"] is None
    assert not any(r["quic"]["deadline"] for r in rows) and reading(record) == "h3/6"
    assert tab.events == ["visit"] * 4, "nothing between two visits: each visit is the stimulus of the next"


def test_a_visit_beyond_the_old_budget_is_still_waited_for(tmp_path):
    """RED on the code that spent a budget: ``h3_visits`` 2 gave three visits, all h2, and the column read no-h3, while the browser used QUIC from the sixth visit."""
    log = tmp_path / "services.jsonl"
    tab = QuicTab(log, quic_from=6, clock=FakeClock())
    record = cells.new_record("ours", "unit")
    cells.visit_destination(tab, quic_case(log, h3_visits=2), record, "default", "dual")
    assert [(r["n"], r["protocol"]) for r in record["visits"]] == [(1, "h2"), (2, "h2"), (3, "h2"), (4, "h2"), (5, "h2"), (6, "h3"), (7, "h3")]
    assert reading(record) == "h3/6"


def test_the_request_over_quic_at_the_second_visit_gives_h3_at_the_second(tmp_path):
    log = tmp_path / "services.jsonl"
    record = run_visits(QuicTab(log, quic_from=2, clock=FakeClock()), quic_case(log))
    assert [(r["n"], r["protocol"]) for r in record["visits"]] == [(1, "h2"), (2, "h3"), (3, "h3")] and reading(record) == "h3/6"


def test_a_first_visit_that_is_already_served_over_quic_gets_the_confirmation_only(tmp_path):
    log = tmp_path / "services.jsonl"
    record = run_visits(QuicTab(log, quic_from=1, clock=FakeClock()), quic_case(log))
    assert [(r["n"], r["protocol"], r["quic"]["request"]) for r in record["visits"]] == [(1, "h3", True), (2, "h3", True)]


def test_with_no_request_over_quic_the_deadline_ends_the_visits_and_the_reading_is_no_h3(tmp_path):
    log = tmp_path / "services.jsonl"
    clock = FakeClock()
    tab = QuicTab(log, quic_from=None, clock=clock, handshake_at=2)
    record = run_visits(tab, quic_case(log, h3_visits=1))
    rows = record["visits"]
    assert len(rows) == 1 + int(cells.QUIC_DEADLINE_S) and clock.now == len(rows), "a visit takes a second: the first, and the thirty of the deadline"
    assert {r["protocol"] for r in rows} == {"h2"} and reading(record) == "no-h3"
    assert [r["quic"]["deadline"] for r in rows] == [False] * (len(rows) - 1) + [True], "the record says the deadline ended it"
    assert not any(r["quic"]["request"] for r in rows) and rows[0]["quic"]["handshake"] is False and rows[-1]["quic"]["handshake"] is True, "the handshake alone is not the use of QUIC"
    assert cells.QUIC_DEADLINE_S == QUIC_DEADLINE_DEFAULT >= 30.0


def test_a_visit_that_fails_ends_the_repetition_at_once(tmp_path):
    log = tmp_path / "services.jsonl"
    record = cells.new_record("ours", "unit")
    cells.visit_destination(FakeTab(lambda url: {"error": "connectionFailure"}), quic_case(log), record, "default", "dual", FakeClock())
    assert [(r["outcome"], r["quic"]) for r in record["visits"]] == [("error:connectionFailure", None)]


@pytest.mark.parametrize("h3_visits", [0, 1, 4])
def test_a_network_with_no_udp_to_the_site_waits_for_nothing(tmp_path, h3_visits):
    """``quic_road`` false (cli46u, a proxy that carries no UDP): the event cannot come, so the budget of extra visits (0 in a case of the matrix: one visit) is all there is, and no visit looks at the log."""
    log = tmp_path / "services.jsonl"
    tab = QuicTab(log, quic_from=None, clock=FakeClock())
    record = run_visits(tab, quic_case(log, h3_visits=h3_visits, quic_road=False))
    assert [r["n"] for r in record["visits"]] == list(range(1, h3_visits + 2)), "the budget is spent as it was"
    assert all(r["quic"] is None for r in record["visits"]) and "pause" not in tab.events


def test_a_workload_with_no_extra_visits_makes_one_visit_even_where_udp_reaches_the_site(tmp_path):
    log = tmp_path / "services.jsonl"
    record = run_visits(QuicTab(log, quic_from=None, clock=FakeClock()), quic_case(log, h3_visits=0))
    assert [r["n"] for r in record["visits"]] == [1] and record["visits"][0]["quic"] is None


def test_the_case_says_whether_udp_reaches_the_site():
    assert parsed()["quic_road"] is False and parsed(quic_road=True)["quic_road"] is True
    with pytest.raises(cells.CaseError, match="quic_road"):
        parsed(quic_road="yes")


def test_a_case_with_no_log_waits_for_nothing(tmp_path):
    tab = QuicTab(tmp_path / "services.jsonl", quic_from=None, clock=FakeClock())
    record = cells.new_record("ours", "unit")
    cells.visit_destination(tab, parsed(destinations=["dual"], h3_visits=2), record, "default", "dual", tab.clock)
    assert [r["quic"] for r in record["visits"]] == [None, None, None] and "pause" not in tab.events


def test_the_case_carries_the_log_of_the_sites():
    assert parsed()["site_log"] is None and parsed(site_log="services.jsonl")["site_log"] == "services.jsonl"
    with pytest.raises(cells.CaseError, match="site_log"):
        parsed(site_log=3)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the profile of the retail side

CONNECTIVITY_PREF, CAPTIVE_PREF = "network.connectivity-service.enabled", "network.captive-portal-service.enabled"


def test_the_retail_browser_of_the_lab_is_launched_with_marionette_recommended_prefs_off():
    """Marionette's recommended prefs turn the connectivity and captive portal services off, and many more, on the default branch (remote/shared/RecommendedPreferences.sys.mjs:372, :375); with
    ``remote.prefs.recommended`` false it applies none of them (:528), so the defaults are those of a user's Firefox (modules/libpref/init/all.js:3261, browser/app/profile/firefox.js:1492) and nothing is put back by a pref."""
    session = cells.CellRetailSession("firefox", {}, {})
    assert session.marionette_recommended is False
    prefs = session.profile_prefs()
    assert prefs["remote.prefs.recommended"] is False
    assert CONNECTIVITY_PREF not in prefs and CAPTIVE_PREF not in prefs, "a user.js that set them would be a pref that a user's Firefox does not have"
    assert cells.side_prefs("retail", parsed("retail")) == cells.side_prefs("ours", parsed("ours")), "the prefs of the case are the same for both sides; the retail profile has no pref put back"


def test_the_profile_of_the_retail_browser_of_the_lab_is_the_declared_state_and_the_named_differences_and_nothing_else():
    prefs = cells.lab_retail_prefs(1.0)
    assert set(prefs) == set(cells.LAB_DECLARED_STATE) | set(cells.LAB_RETAIL_DIFFERENCES)
    assert all(reason.strip() for reason in cells.LAB_RETAIL_DIFFERENCES.values()), "a pref that a user's Firefox does not have is written with its reason"
    from invisible_core.prefs import _BASELINE

    for name in cells.LAB_DECLARED_STATE:
        assert prefs[name] == _BASELINE[name], "%s is the state the core declares for ours" % name
    assert prefs["termsofuse.acceptedVersion"] == _BASELINE["termsofuse.acceptedVersion"] and prefs["browser.preonboarding.enabled"] is False
    assert cells.lab_retail_prefs(1.25)["layout.css.devPixelsPerPx"] == "1.25"
    assert cells.CellRetailSession("firefox", {"a.b": 1}, {}).profile_prefs() == dict(prefs, **{"a.b": 1}), "the prefs of the case are on top, nothing else"


def test_a_name_the_core_does_not_declare_any_more_is_an_error_and_not_a_value_made_up(monkeypatch):
    from invisible_core import prefs as core_prefs

    monkeypatch.setattr(core_prefs, "_BASELINE", {k: v for k, v in core_prefs._BASELINE.items() if k != "termsofuse.acceptedVersion"})
    with pytest.raises(KeyError, match="termsofuse.acceptedVersion"):
        cells.lab_declared_state()


def test_the_chrome_twins_keep_the_recommended_prefs_and_their_profile():
    session = cells.CellRetailSession("firefox", {"a.b": 1}, {}, marionette_recommended=True)
    prefs = session.profile_prefs()
    assert prefs["browser.startup.page"] == 0 and prefs["layout.css.devPixelsPerPx"] == "1.0" and prefs["a.b"] == 1 and "remote.prefs.recommended" not in prefs


def _report(prefs: Dict[str, Any], **changes: Any) -> Dict[str, Any]:
    """What ``PROFILE_PROBE_JS`` reads of a browser that has the prefs of its user.js and the defaults of a user's Firefox."""
    live = dict(cells.LAB_RETAIL_DEFAULTS, **prefs)
    report = {"applied": False, "values": dict(live), "user": {name: True for name in prefs}}
    report["values"]["marionette.port"] = 49919      # Marionette writes the port it got
    report.update(changes)
    return report


def test_a_profile_that_is_the_one_it_was_given_has_no_problem():
    prefs = cells.lab_retail_prefs(1.0)
    assert cells.retail_profile_problems(_report(prefs), prefs) == []


def _windows(report: Dict[str, Any], prefs: Dict[str, Any], **installed: Any) -> Dict[str, Any]:
    """The report of a Windows browser: the settings of ``UpdateUtils.PER_INSTALLATION_PREFS`` are the installation's, kept in its file; Firefox migrated the user pref into the file and cleared it
    (UpdateUtils.sys.mjs:686-694), so the pref reads None and is not on the user branch. ``installed``: the value of the installation of each name that is in ``prefs``."""
    for name in installed:
        report["values"][name] = None
        report["user"][name] = False
    report["installation"] = {"supported": True, "values": dict(installed), "in_file": {name: True for name in installed}}
    return report


def test_the_update_setting_that_windows_keeps_per_installation_is_read_from_the_installation():
    prefs = cells.lab_retail_prefs(1.0)
    assert prefs["app.update.auto"] is False
    report = _windows(_report(prefs), prefs, **{"app.update.auto": False})
    assert report["values"]["app.update.auto"] is None and not report["user"]["app.update.auto"]
    assert cells.retail_profile_problems(report, prefs) == [], "the value is the one the installation holds, False, as user.js gave it"


def test_the_value_of_the_installation_must_still_be_the_one_of_the_profile_and_come_from_its_file():
    prefs = cells.lab_retail_prefs(1.0)
    default_only = _windows(_report(prefs), prefs, **{"app.update.auto": True})      # the default of the setting (true), not the False of user.js
    default_only["installation"]["in_file"]["app.update.auto"] = False
    found = cells.retail_profile_problems(default_only, prefs)
    assert len(found) == 1 and "app.update.auto is True on the installation" in found[0] and "file of the installation: False" in found[0], found
    wrong = _windows(_report(prefs), prefs, **{"app.update.auto": True})      # a value of the file that is not the one of the profile
    found = cells.retail_profile_problems(wrong, prefs)
    assert len(found) == 1 and "app.update.auto is True on the installation" in found[0], found
    not_in_file = _windows(_report(prefs), prefs, **{"app.update.auto": False})      # the right value, but only by default: not kept by the file
    not_in_file["installation"]["in_file"]["app.update.auto"] = False
    assert len(cells.retail_profile_problems(not_in_file, prefs)) == 1


def test_where_the_platform_keeps_no_setting_per_installation_the_update_pref_is_read_as_a_pref():
    prefs = cells.lab_retail_prefs(1.0)
    linux = _report(prefs, installation={"supported": False, "values": {"app.update.auto": False}, "in_file": {"app.update.auto": True}})
    assert cells.retail_profile_problems(linux, prefs) == []
    gone = _report(prefs, installation={"supported": False, "values": {"app.update.auto": False}, "in_file": {"app.update.auto": True}})
    gone["values"]["app.update.auto"] = None
    gone["user"]["app.update.auto"] = False
    found = cells.retail_profile_problems(gone, prefs)
    assert len(found) == 1 and "app.update.auto is None (user branch: False)" in found[0], found


def test_a_browser_on_which_marionette_applied_its_recommended_prefs_is_a_problem():
    prefs = cells.lab_retail_prefs(1.0)
    found = cells.retail_profile_problems(_report(prefs, applied=True), prefs)
    assert len(found) == 1 and "recommended prefs" in found[0], found
    report = _report(prefs)
    report["values"][CONNECTIVITY_PREF] = False      # what Marionette sets on the default branch
    found = cells.retail_profile_problems(report, prefs)
    assert len(found) == 1 and CONNECTIVITY_PREF in found[0] and "a user's Firefox has" in found[0], found


def test_a_pref_of_the_profile_that_is_not_in_effect_is_a_problem_and_a_case_that_names_a_default_is_not():
    prefs = cells.lab_retail_prefs(1.0)
    report = _report(prefs)
    report["values"]["termsofuse.acceptedVersion"] = 3
    del report["user"]["browser.preonboarding.enabled"]
    found = cells.retail_profile_problems(report, prefs)
    assert len(found) == 2 and any("termsofuse.acceptedVersion" in f for f in found) and any("browser.preonboarding.enabled" in f for f in found), found
    ask = dict(prefs, **{CONNECTIVITY_PREF: False})      # the case says so itself: the pref is in user.js and in effect
    assert cells.retail_profile_problems(_report(ask), ask) == []


def test_the_retail_session_refuses_to_go_on_with_a_profile_that_is_not_the_one_it_was_given(monkeypatch):
    class Quiet(cells.CellRetailSession):
        def __exit__(self, *exc: Any) -> None:
            return None

    seen: Dict[str, Any] = {}

    def broken(self) -> List[str]:
        seen["asked"] = True
        return ["Marionette applied its recommended prefs"]

    import webfont_probe

    class Marionette:
        def __init__(self, port: int) -> None:
            pass

        def call(self, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
            return {"value": "{}"}

    monkeypatch.setattr(webfont_probe, "marionette_active_port", lambda profile, timeout: 1)
    monkeypatch.setattr(webfont_probe, "_Marionette", Marionette)
    monkeypatch.setattr(cells, "OwnDisplay", type("Display", (), {"__enter__": lambda self: self, "__exit__": lambda self, *a: None, "environ": lambda self, base: base}))
    monkeypatch.setattr(cells, "subprocess", type("Subprocess", (), {"Popen": staticmethod(lambda command, **kw: type("P", (), {"pid": 0})()), "DEVNULL": -3}))
    monkeypatch.setattr(cells.CellRetailSession, "profile_problems", broken)
    with pytest.raises(RuntimeError, match="not the one it was given.*Marionette applied"):
        with Quiet("firefox", {}, {}):
            pass
    assert seen["asked"]


def test_the_retail_session_is_launched_with_the_prefs_of_the_case_and_the_record_lists_them(monkeypatch):
    made: Dict[str, Any] = {}

    class Fake(cells.CellRetailSession):
        def __enter__(self) -> "Fake":
            made["prefs"] = self.prefs
            made["recommended"] = self.marionette_recommended
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(cells, "CellRetailSession", Fake)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", parsed("retail"), record)
    assert made["recommended"] is False and CONNECTIVITY_PREF not in made["prefs"] and CAPTIVE_PREF not in made["prefs"]
    assert CONNECTIVITY_PREF not in record["prefs_that_differ"] and CAPTIVE_PREF not in record["prefs_that_differ"]


def test_ours_is_launched_without_the_two_prefs(monkeypatch):
    import invisible_playwright

    made: Dict[str, Any] = {}

    class Refusing:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            made["extra_prefs"] = kwargs["extra_prefs"]

        def __enter__(self) -> Any:
            raise RuntimeError("stop here: only the arguments are read")

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Refusing)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", parsed("ours"), record)
    assert CONNECTIVITY_PREF not in made["extra_prefs"] and CAPTIVE_PREF not in made["extra_prefs"] and CONNECTIVITY_PREF not in record["prefs_that_differ"]


def test_a_pref_of_the_case_is_in_the_profile_of_the_retail_browser():
    assert cells.side_prefs("retail", parsed("retail", prefs={CONNECTIVITY_PREF: False}))[CONNECTIVITY_PREF] is False


# ---------------------------------------------------------------------------------------------------------------------------------------------- the Firefox log of the selected runs (diagnosis)

def test_the_selected_runs_of_the_firefox_log_are_five_and_named_as_the_runs_are(tmp_path):
    import _dualstack_mozlog as mozlog
    import _dualstack_matrix as matrix
    import test_dualstack_matrix_e2e as e2e

    assert mozlog.SELECTED_RUNS == {"ours-proxy-socks5-both-v4", "ours-direct-cli46", "ours-remote-cli46", "retail-cli46_standard", "retail-cli46_pxa-socks4-v6_standard"}
    assert mozlog.SELECTED_RUNS == set(mozlog.RUN_MODULES), "the runs are the keys of the map of modules: one source"
    cell_ids = {c.id for c in matrix.cells_catalogue()}
    assert {r[len("ours-"):] for r in mozlog.SELECTED_RUNS if r.startswith("ours-")} <= cell_ids, "a selected cell that is not in the catalogue is never logged"
    assert e2e._run_name("retail-" + matrix.Reference("cli46", "standard").id) in mozlog.SELECTED_RUNS
    socks4_v6 = matrix.cell_by_id("proxy-socks4-v6")
    assert e2e._run_name("retail-" + socks4_v6.ref_family.id) == "retail-cli46_pxa-socks4-v6_standard" in mozlog.SELECTED_RUNS, "the retail browser through the SOCKS4 road whose exit has only IPv6"
    assert mozlog.MOZ_LOG.split(",") == ["timestamp", "sync", "nsHttp:5", "nsHostResolver:5", "TRR:5"] and "rotate" not in mozlog.MOZ_LOG
    assert mozlog.SOCKS4_V6_MOZ_LOG.split(",") == ["timestamp", "sync", "signaling:5", "mtransport:5"]
    assert {run: modules for run, modules in mozlog.RUN_MODULES.items() if run != "retail-cli46_pxa-socks4-v6_standard"} == {run: mozlog.MOZ_LOG for run in mozlog.SELECTED_RUNS - {"retail-cli46_pxa-socks4-v6_standard"}}, "the other four runs keep MOZ_LOG"
    assert mozlog.RUN_MODULES["retail-cli46_pxa-socks4-v6_standard"] == mozlog.SOCKS4_V6_MOZ_LOG


def test_a_run_that_is_not_selected_gets_no_log_variable_and_a_selected_one_a_file_of_its_own_when_the_option_is_on(tmp_path):
    import _dualstack_mozlog as mozlog

    on = {mozlog.OPTION: "1"}

    assert mozlog.environment("ours-direct-cli4", tmp_path, environ=on) == {} and mozlog.environment("retail-cli46_hint", tmp_path, environ=on) == {}
    env = mozlog.environment("ours-direct-cli46", tmp_path, environ=on)
    assert env["MOZ_LOG"] == mozlog.MOZ_LOG
    name = Path(env["MOZ_LOG_FILE"]).name
    assert name == "mozlog-ours-direct-cli46.%PID.moz.log", "the side and the cell are in the name, and Firefox puts the id of each process where %PID is"
    assert Path(env["MOZ_LOG_FILE"]).parent == tmp_path
    assert mozlog.environment("retail-cli46_standard", tmp_path, environ=on)["MOZ_LOG_FILE"].endswith("mozlog-retail-cli46_standard.%PID.moz.log")
    for run in ("ours-proxy-socks5-both-v4", "ours-direct-cli46", "ours-remote-cli46", "retail-cli46_standard"):
        assert mozlog.environment(run, tmp_path, environ=on)["MOZ_LOG"] == mozlog.MOZ_LOG, run
    socks4 = mozlog.environment("retail-cli46_pxa-socks4-v6_standard", tmp_path, environ=on)
    modules = socks4["MOZ_LOG"].split(",")
    assert "signaling:5" in modules and "mtransport:5" in modules and socks4["MOZ_LOG"] == mozlog.SOCKS4_V6_MOZ_LOG
    assert Path(socks4["MOZ_LOG_FILE"]).name == "mozlog-retail-cli46_pxa-socks4-v6_standard.%PID.moz.log"


def test_with_the_option_off_no_selected_run_has_a_log_and_the_run_the_control_observes_keeps_its_own(tmp_path, monkeypatch):
    import _dualstack_heorder as heorder
    import _dualstack_mozlog as mozlog

    monkeypatch.delenv(mozlog.OPTION, raising=False)
    assert mozlog.diagnostic() is False and mozlog.diagnostic({}) is False and mozlog.diagnostic({mozlog.OPTION: ""}) is False and mozlog.diagnostic({mozlog.OPTION: "0"}) is False
    assert {mozlog.diagnostic({mozlog.OPTION: v}) for v in ("1", "true", "True", "yes", "on")} == {True}
    for run in sorted(mozlog.SELECTED_RUNS):
        assert mozlog.selected(run) is False and mozlog.environment(run, tmp_path) == {}, "a normal run has no MOZ_LOG: %s" % run
        assert mozlog.selected(run, {mozlog.OPTION: "true"}) is True
    observed = mozlog.environment("ours-direct-cli46", tmp_path, observed=True)
    assert observed["MOZ_LOG"] == heorder.MOZ_LOG and "nsHostResolver" not in observed["MOZ_LOG"] and "TRR" not in observed["MOZ_LOG"], "the control of Happy Eyeballs logs nsHttp only"
    monkeypatch.setenv(mozlog.OPTION, "1")
    assert mozlog.selected("ours-direct-cli46") is True and mozlog.environment("ours-direct-cli46", tmp_path)["MOZ_LOG"] == mozlog.MOZ_LOG, "the process environment is the option's default source"


def test_the_core_lets_the_log_variables_through_to_the_engine():
    import _dualstack_mozlog as mozlog
    from invisible_core import _engine_env

    env = {"MOZ_LOG": mozlog.MOZ_LOG, "MOZ_LOG_FILE": "x.%PID.moz.log", "MOZ_DISABLE_SOCKET_PROCESS": "1", "PATH": "p"}
    kept = _engine_env.without_the_hosts(env)
    assert kept == {"MOZ_LOG": mozlog.MOZ_LOG, "MOZ_LOG_FILE": "x.%PID.moz.log", "PATH": "p"}, "the two variables arrive, the host's other MOZ_ variables do not"


def test_every_file_of_a_run_is_compressed_and_only_that_runs(tmp_path):
    import gzip
    import _dualstack_mozlog as mozlog

    (tmp_path / "mozlog-ours-direct-cli46.11.moz.log").write_bytes(b"main\n" * 100)
    (tmp_path / "mozlog-ours-direct-cli46.12.moz.log").write_bytes(b"socket\n")
    (tmp_path / "mozlog-ours-direct-cli46.13.moz.log.child-1").write_bytes(b"child\n")
    (tmp_path / "mozlog-ours-remote-cli46.21.moz.log").write_bytes(b"other run\n")
    made = mozlog.compress("ours-direct-cli46", tmp_path)
    assert [p.name for p in made] == ["mozlog-ours-direct-cli46.11.moz.log.gz", "mozlog-ours-direct-cli46.12.moz.log.gz", "mozlog-ours-direct-cli46.13.moz.log.child-1.gz"]
    assert gzip.open(made[0]).read() == b"main\n" * 100
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.endswith(".gz")) == ["mozlog-ours-remote-cli46.21.moz.log"], "the originals are gone, the other run's file is not touched"
    assert mozlog.compress("ours-direct-cli46", tmp_path) == [], "a second call finds nothing to compress"
    assert mozlog.compress("retail-cli46_standard", tmp_path) == [], "a run with no file is an empty list, not an error"


def test_a_diagnostic_run_keeps_the_whole_log_of_the_runs_the_control_observes_a_normal_run_cuts_it():
    import _dualstack_heorder as heorder
    import _dualstack_mozlog as mozlog

    on, off = {mozlog.OPTION: "1"}, {}
    assert mozlog.observed_cut("ours-direct-cli4", off) == heorder.LOG_MARKS, "a normal run: the observed run is cut to the lines of Happy Eyeballs and to those of a connection set up without it"
    assert mozlog.observed_cut("ours-direct-cli4", on) == "", "a diagnostic run: the observed run keeps every nsHttp line (the prefetch of the channel is one)"
    assert mozlog.observed_cut("ours-direct-cli46", on) == "", "a selected run (the option on) is never cut: its own log is the diagnosis"
    assert mozlog.observed_cut("ours-direct-cli46", off) == heorder.LOG_MARKS, "with the option off a run is not selected, so a selected name that the control observes is cut as today"
    assert mozlog.observed_cut("ours-direct-cli4", {mozlog.OPTION: "0"}) == heorder.LOG_MARKS


def test_an_uncut_log_keeps_the_lines_of_the_channel_and_a_cut_one_keeps_only_those_of_happy_eyeballs(tmp_path):
    import gzip
    import _dualstack_heorder as heorder
    import _dualstack_mozlog as mozlog

    prefetch = b"2026-12-16 10:00:00.000000 UTC - [Parent 1: Main Thread]: D/nsHttp nsHttpChannel::MaybeStartDNSPrefetch [this=1]\n"
    attempt = b"2026-12-16 10:00:00.010000 UTC - [Parent 1: Main Thread]: D/nsHttp HappyEyeballsConnectionAttempt ctor [this=2]\n"
    for run, only, kept in (("ours-direct-cli4", heorder.LOG_MARK, attempt), ("ours-remote-cli4", "", prefetch + attempt)):
        (tmp_path / ("mozlog-%s.5.moz.log" % run)).write_bytes(prefetch + attempt)
        (made,) = mozlog.compress(run, tmp_path, only=only)
        assert gzip.open(made).read() == kept, run


def test_the_report_says_which_file_each_selected_run_made_or_no_file_and_keeps_the_raw_trap_log(tmp_path):
    import gzip
    import json
    import _dualstack_mozlog as mozlog
    import test_dualstack_matrix_e2e as e2e

    work, report = tmp_path / "work", tmp_path / "report"
    (work / "mozlog").mkdir(parents=True)
    (work / "mozlog" / "mozlog-ours-direct-cli46.7.moz.log").write_bytes(b"line\n")
    made = mozlog.compress("ours-direct-cli46", work / "mozlog")
    trap = work / "trap-log.jsonl"
    trap.write_text('{"name": "a.test"}\n', encoding="utf-8")
    world = e2e.World("linux", work, None, work / "ca", work / "geo", lambda net: [], work / "s.jsonl", [], trap, {}, None, {"ours-direct-cli46": made, "retail-cli46_standard": []})
    said = e2e.write_diagnostic_logs(world, report, "dualstack-matrix-linux-1of4")
    assert said["ran"] == {"ours-direct-cli46": ["dualstack-matrix-linux-1of4.mozlog/mozlog-ours-direct-cli46.7.moz.log.gz"], "retail-cli46_standard": mozlog.NO_FILE}
    assert said["dns_trap_log"] == "dualstack-matrix-linux-1of4.mozlog/dns-trap-log.jsonl.gz" and said["modules"] == mozlog.RUN_MODULES and set(said["modules"]) == set(said["selected"]) == mozlog.SELECTED_RUNS
    folder = report / "dualstack-matrix-linux-1of4.mozlog"
    assert gzip.open(folder / "mozlog-ours-direct-cli46.7.moz.log.gz").read() == b"line\n"
    assert json.loads(gzip.open(folder / "dns-trap-log.jsonl.gz").read())["name"] == "a.test"
    world.trap_log = None
    assert e2e.write_diagnostic_logs(world, report, "dualstack-matrix-windows-1of3")["dns_trap_log"] == mozlog.NO_FILE


# ---------------------------------------------------------------------------------------------------------------------------------------------- the proof of the Windows DNS and the record of the fake proxies are in the artifact

def test_the_questions_of_the_dns_proof_are_in_the_log_before_every_run_and_no_run_reads_them(tmp_path):
    """The proof asks the lab's DNS for dual.test: those two records are the lab's own diagnosis. Whatever mark a run takes (none included), its slice of the log starts after them."""
    import test_dualstack_matrix_e2e as e2e

    assert "diagnostic" in e2e.World.__dataclass_fields__ and hasattr(e2e, "prove_the_dns"), "the world does not know which records of the DNS log are the lab's own"
    log = tmp_path / "dns-log.jsonl"
    log.write_text("", encoding="utf-8")
    said: List[str] = []

    class Windows:
        def dns_proof(self) -> str:
            with open(log, "a", encoding="utf-8") as file:
                file.write('{"name": "dual.test", "type": "A"}\n{"name": "dual.test", "type": "AAAA"}\n')
            return "dual.test A: ok"

    description: Dict[str, Any] = {}
    diagnostic = e2e.prove_the_dns(Windows(), log, description, said.append)
    assert diagnostic == {log: 2} and description["dns_proof"] == "dual.test A: ok" and "dual.test A: ok" in said[0]
    world = e2e.World("windows", tmp_path, None, tmp_path / "ca", tmp_path / "geo", lambda net: [], tmp_path / "s.jsonl", [], None, {}, log, diagnostic=diagnostic)
    marks = world.marks()
    assert marks[log] == 2
    with open(log, "a", encoding="utf-8") as file:
        file.write('{"name": "dual.test", "type": "HTTPS"}\n')
    assert [r["type"] for r in world.since(marks, log)] == ["HTTPS"]
    assert [r["type"] for r in world.since({}, log)] == ["HTTPS"], "a run with no mark of its own does not read the proof either"


def test_a_dns_proof_that_fails_or_cannot_be_printed_is_said_in_the_description_and_the_lab_goes_on(tmp_path):
    import test_dualstack_matrix_e2e as e2e

    assert hasattr(e2e, "prove_the_dns"), "the lab has no proof of the Windows DNS"
    log = tmp_path / "dns-log.jsonl"
    log.write_text('{"name": "dual.test", "type": "A"}\n', encoding="utf-8")

    class Broken:
        def dns_proof(self) -> str:
            raise RuntimeError("powershell is gone")

    def no_print(text: str) -> None:
        raise OSError("closed")

    description: Dict[str, Any] = {}
    assert e2e.prove_the_dns(Broken(), log, description, no_print) == {log: 1}
    assert "RuntimeError: powershell is gone" in description["dns_proof"] and "OSError: closed" in description["dns_proof_print_error"], description


def test_the_report_keeps_the_record_of_every_proxy_process_and_says_where_it_is(tmp_path):
    """In proxy-http-v6 and proxy-https-v6 the record (command, target_kind, target, family, outcome of each request) tells who resolved dual.test; it goes into <stem>.mozlog/ of the artifact like the trap's."""
    import gzip
    import _dualstack_mozlog as mozlog
    import test_dualstack_matrix_e2e as e2e

    work, report = tmp_path / "work", tmp_path / "report"
    work.mkdir()
    line = '{"command": "CONNECT", "family": null, "outcome": "no_address", "target": "dual.test", "target_kind": "name"}\n'
    px, pxa = work / "proxies-px-log.jsonl", work / "proxies-pxa-log.jsonl"
    px.write_bytes(line.encode("utf-8"))      # pxa never started a request: its file does not exist
    world = e2e.World("linux", work, None, work / "ca", work / "geo", lambda net: [], work / "s.jsonl", [px, pxa], None, {}, None)
    said = e2e.write_diagnostic_logs(world, report, "dualstack-matrix-linux-2of4")
    assert said.get("proxy_logs") == {"proxies-px": "dualstack-matrix-linux-2of4.mozlog/proxies-px-log.jsonl.gz", "proxies-pxa": mozlog.NO_FILE}, said
    assert gzip.open(report / "dualstack-matrix-linux-2of4.mozlog" / "proxies-px-log.jsonl.gz").read().decode("utf-8") == line
    px.write_text("", encoding="utf-8")
    said = e2e.write_diagnostic_logs(world, report, "dualstack-matrix-linux-2of4")
    assert gzip.open(report / "dualstack-matrix-linux-2of4.mozlog" / "proxies-px-log.jsonl.gz").read() == b"", "a proxy that saw nothing leaves an empty record: that is a reading too"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the packets of the DNS in the namespace of the home client (diagnosis only)

class _Tcpdump:
    """The process that a test hands in place of ``subprocess.Popen``: it says it listens, writes the file the command names, ends when it is signalled, and counts the signals."""

    def __init__(self, command, stderr, code=0, writes=True, listens=True):
        self.command, self.signals, self.returncode, self.killed = command, [], None, False
        self._code = code
        if listens:
            stderr.write(b"tcpdump: listening on any, link-type LINUX_SLL2\n")
            stderr.flush()
        if code != 0 and listens:
            self.returncode = code
        if writes:
            Path(command[command.index("-w") + 1]).write_bytes(b"\xd4\xc3\xb2\xa1packets")

    def poll(self):
        return self.returncode

    def send_signal(self, sig):
        self.signals.append(sig)
        self.returncode = self._code

    def wait(self, seconds=None):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


def _capture(tmp_path, popen, option="1", platform="linux"):
    import _dualstack_mozlog as mozlog

    return mozlog.DnsCapture("ds-cli46", tmp_path / "work", {mozlog.OPTION: option}, platform, popen)


def test_the_capture_command_exists_only_on_linux_with_the_option_on_and_names_the_namespace_it_is_given(tmp_path):
    import _dualstack_lab as lab
    import _dualstack_mozlog as mozlog

    target = tmp_path / "dns.pcap"
    ns = lab.client(lab.DUAL_STACK).ns
    command = mozlog.capture_command(ns, target, "linux", {mozlog.OPTION: "1"})
    assert command[:5] == ["ip", "netns", "exec", ns, "tcpdump"] and command[-2:] == ["port", "53"] and str(target) in command and "-U" in command and "any" in command
    assert command[command.index("-i") + 1] == "any" and command[command.index("-w") + 1] == str(target)
    assert mozlog.capture_command(ns, target, "linux", {}) is None, "no option, no capture"
    assert mozlog.capture_command(ns, target, "linux", {mozlog.OPTION: "0"}) is None
    assert mozlog.capture_command(ns, target, "win32", {mozlog.OPTION: "1"}) is None, "no capture on Windows"


def test_a_capture_that_runs_ends_with_sigterm_and_leaves_its_file_gzipped_next_to_the_dns_log(tmp_path):
    import gzip
    import signal
    import _dualstack_mozlog as mozlog

    made = []

    def popen(command, stdin, stdout, stderr):
        made.append(_Tcpdump(command, stderr))
        return made[0]

    capture = _capture(tmp_path, popen)
    capture.start()
    assert len(made) == 1 and made[0].command[:4] == ["ip", "netns", "exec", "ds-cli46"]
    assert capture.finish(tmp_path / "report") == mozlog.CAPTURE_NAME
    assert made[0].signals == [signal.SIGTERM] and not made[0].killed, "the process is closed with SIGTERM"
    assert gzip.open(tmp_path / "report" / mozlog.CAPTURE_NAME).read().endswith(b"packets") and not (tmp_path / "report" / mozlog.CAPTURE_NOTE).exists()
    capture.stop()
    assert made[0].signals == [signal.SIGTERM], "a second stop (the close of the lab) does nothing"


def test_a_capture_that_the_part_leaves_by_a_failure_is_still_ended_by_the_stop_of_the_lab(tmp_path):
    import signal

    made = []
    capture = _capture(tmp_path, lambda command, stdin, stdout, stderr: made.append(_Tcpdump(command, stderr)) or made[0])
    capture.start()
    capture.stop()
    assert made[0].signals == [signal.SIGTERM]


def test_a_tcpdump_that_is_missing_or_fails_is_a_note_that_says_why_and_the_part_goes_on(tmp_path):
    import _dualstack_mozlog as mozlog

    def missing(command, stdin, stdout, stderr):
        stderr.write(b"exec of \"tcpdump\" failed: No such file or directory\n")
        stderr.flush()
        return _Tcpdump(command, stderr, code=1, writes=False, listens=False)

    capture = _capture(tmp_path, missing)
    capture.start()
    assert capture.finish(tmp_path / "report") == mozlog.CAPTURE_NOTE
    note = (tmp_path / "report" / mozlog.CAPTURE_NOTE).read_text(encoding="utf-8")
    assert "exit 1" in note and "No such file" in note and not (tmp_path / "report" / mozlog.CAPTURE_NAME).exists()

    def refused(command, stdin, stdout, stderr):
        raise PermissionError("no ip")

    capture = _capture(tmp_path / "b", refused)
    capture.start()
    assert capture.finish(tmp_path / "b" / "report") == mozlog.CAPTURE_NOTE
    assert "PermissionError: no ip" in (tmp_path / "b" / "report" / mozlog.CAPTURE_NOTE).read_text(encoding="utf-8")
    capture.stop()


def test_a_capture_that_is_off_starts_nothing_and_writes_nothing(tmp_path):
    def popen(*args, **kwargs):
        raise AssertionError("the capture started although it is off")

    for option, platform in (("", "linux"), ("1", "win32")):
        capture = _capture(tmp_path, popen, option, platform)
        capture.start()
        assert capture.finish(tmp_path / "report") is None
        capture.stop()
    assert not (tmp_path / "report").exists()


def test_the_report_says_where_the_packets_of_the_dns_are_or_no_file(tmp_path):
    import _dualstack_mozlog as mozlog
    import test_dualstack_matrix_e2e as e2e

    work, report = tmp_path / "work", tmp_path / "report"
    work.mkdir()
    world = e2e.World("linux", work, None, work / "ca", work / "geo", lambda net: [], work / "s.jsonl", [], None, {}, None)
    assert e2e.write_diagnostic_logs(world, report, "dualstack-matrix-linux-1of4")["dns_cli46_capture"] == mozlog.NO_FILE
    world.capture = _capture(tmp_path, lambda command, stdin, stdout, stderr: _Tcpdump(command, stderr))
    world.capture.start()
    said = e2e.write_diagnostic_logs(world, report, "dualstack-matrix-linux-1of4")
    assert said["dns_cli46_capture"] == "dualstack-matrix-linux-1of4.mozlog/" + mozlog.CAPTURE_NAME
    assert (report / "dualstack-matrix-linux-1of4.mozlog" / mozlog.CAPTURE_NAME).is_file()


def test_the_lab_starts_the_capture_of_the_home_client_when_it_is_up_and_closes_it_before_the_lab():
    import inspect
    import test_dualstack_matrix_e2e as e2e

    source = inspect.getsource(e2e.build_world)
    assert "lab.client(lab.DUAL_STACK).ns" in source, "the namespace comes from the plan of the lab"
    assert source.index("linux.teardown") < source.index("capture.stop") < source.index("capture.start()") < source.index("geoip"), "the close of the capture is registered after the lab's, so it runs before it; it starts before the runs"


# ---------------------------------------------------------------------------------------------------------------------------------------------- a guard that ends a wait is a blocked error, never a reading

def test_the_deadline_of_the_visits_that_wait_for_quic_leaves_a_blocked_error_in_the_record(tmp_path):
    """RED on the code that leaves the record with no error when the deadline ends the visits: the destination then read ``no-h3``, as a browser that used no QUIC."""
    log = tmp_path / "services.jsonl"
    record = run_visits(QuicTab(log, quic_from=None, clock=FakeClock(), handshake_at=2), quic_case(log, h3_visits=1))
    assert [r["quic"]["deadline"] for r in record["visits"]][-1] is True
    blocked = [e for e in record["errors"] if e.startswith("blocked:")]
    assert len(blocked) == 1 and "no request over QUIC within the guard of %d s" % cells.QUIC_DEADLINE_S in blocked[0] and "dual" in blocked[0] and "a QUIC handshake reached the port" in blocked[0], record["errors"]


def test_a_destination_that_got_its_request_over_quic_leaves_no_blocked_error(tmp_path):
    log = tmp_path / "services.jsonl"
    record = run_visits(QuicTab(log, quic_from=3, clock=FakeClock()), quic_case(log))
    assert record["errors"] == []


class UrlTab(cells.Tab):
    """A tab whose navigation ends with ``problem`` and whose address is ``url``: it never changes by itself."""

    def __init__(self, problem: Optional[str], url: Optional[str]) -> None:
        self.problem, self.url = problem, url

    def goto(self, url: str) -> Optional[str]:
        return self.problem

    def current_url(self) -> Optional[str]:
        return self.url

    def pause(self) -> None:
        pass


def test_a_navigation_that_named_the_error_page_and_never_showed_it_is_a_blocked_error():
    """RED on the code that waited for the page of the error and went on in silence when the deadline ended the wait."""
    problem = "Page.goto: Navigation to https://dual.test/family?v=1 is interrupted by another navigation to about:neterror?e=dnsNotFound&u=x"
    errors: List[str] = []
    row = cells.read_visit(UrlTab(problem, "about:blank"), "default", "dual", 1, "https://dual.test/family?v=1", errors)
    assert row["outcome"] == "error:dnsNotFound"
    assert len(errors) == 1 and errors[0].startswith("blocked:") and "dnsNotFound" in errors[0] and "default/dual/1" in errors[0], errors
    shown: List[str] = []
    cells.read_visit(UrlTab(problem, "about:neterror?e=dnsNotFound&u=x"), "default", "dual", 1, "https://dual.test/family?v=1", shown)
    assert shown == [], "the page of the error is in the tab: nothing is blocked"


def test_a_navigation_that_named_a_failure_and_left_no_page_of_the_error_is_a_blocked_error_and_the_row_keeps_the_name():
    """NS_ERROR_CONNECTION_REFUSED is in the list of the failures of the top level that bring the page of the error (nsDocShell.cpp:6178-6180, ``FilterStatusForErrorPage``; shown when the status is filtered as an error, :6359-6366,
    and its ``document.documentURI`` holds the code: juggler/tests/navigation_refused_before_a_channel.test.mjs), so a tab that shows none within the guard is a blocked error that names the failure; the row keeps the name Mozilla gave."""
    errors: List[str] = []
    row = cells.read_visit(UrlTab("Page.goto: NS_ERROR_CONNECTION_REFUSED", "about:blank"), "default", "dual", 1, "https://dual.test/family?v=1", errors)
    assert row["outcome"] == "error:NS_ERROR_CONNECTION_REFUSED" and (row["error_page"], row["error_name"]) == (None, "NS_ERROR_CONNECTION_REFUSED")
    assert len(errors) == 1 and errors[0].startswith("blocked:") and "NS_ERROR_CONNECTION_REFUSED" in errors[0] and "default/dual/1" in errors[0], errors


class EngineTab(cells.Tab):
    """A side that answers a refused navigation with the name of the failure alone, and puts the page of the error in the tab after the answer (``looks`` looks of the address later), as the engine does."""

    def __init__(self, name: str, page: str, looks: int = 2) -> None:
        self.name, self.page, self.looks, self.seen = name, page, looks, 0
        self.url = "about:blank"

    def goto(self, url: str) -> Optional[str]:
        return "Page.goto: %s\nCall log:\n  - navigating to %s" % (self.name, url)

    def current_url(self) -> Optional[str]:
        self.seen += 1
        if self.seen > self.looks:
            self.url = self.page
        return self.url

    def pause(self) -> None:
        pass


def test_a_side_that_names_the_failure_and_shows_the_page_after_it_reads_the_code_of_the_page_as_the_side_whose_answer_holds_it(monkeypatch):
    """RED on the code that read the address of the tab at the moment of the answer, before the page of the error was in it: the row said the name of the failure where retail said the code of the page."""
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 30.0)
    page = "about:neterror?e=httpErrorPage&u=https%3A//dual.test/&c=UTF-8&d=x"
    url = "https://dual.test/family?v=1"
    engine_errors: List[str] = []
    engine = cells.read_visit(EngineTab("NS_ERROR_NET_EMPTY_RESPONSE", page), "default", "dual", 1, url, engine_errors)
    marionette = cells.read_visit(UrlTab("unknown error: Reached error page: " + page, "about:blank"), "default", "dual", 1, url, [])
    assert engine["outcome"] == marionette["outcome"] == "error:httpErrorPage", (engine, marionette)
    assert (engine["error_page"], engine["error_name"]) == ("httpErrorPage", "NS_ERROR_NET_EMPTY_RESPONSE"), "both the code of the page and the name of the failure are written"
    assert (marionette["error_page"], marionette["error_name"]) == ("httpErrorPage", None), "a side whose answer has no name writes none"
    assert engine_errors == [], "the page was in the tab: nothing is blocked"


def test_a_failure_with_no_page_in_the_tab_is_written_by_its_name_and_the_row_has_no_code():
    row = cells.read_visit(UrlTab("Page.goto: NS_ERROR_NET_EMPTY_RESPONSE", "about:blank"), "default", "dual", 1, "https://dual.test/family?v=1", [])
    assert (row["outcome"], row["error_page"], row["error_name"]) == ("error:NS_ERROR_NET_EMPTY_RESPONSE", None, "NS_ERROR_NET_EMPTY_RESPONSE")


class PlaywrightPage:
    """The page object of the wrapper's client as the engine answers it after a refused navigation: ``url`` is the address Juggler committed (``docShell.currentURI``, juggler/content/FrameTree.js:459, which on an error
    page stays the refused address), and ``document.documentURI`` is the one that holds the page of the error (``about:neterror?e=<code>``: the test juggler/tests/navigation_refused_before_a_channel.test.mjs records it). It shows
    that page after ``looks`` reads of the document, and a ``None`` for ``looks`` is a page that never shows it. A read of the document that ``fails`` raises, as a page with no context does. The clock is the fake one of the wait:
    the pause of the tab moves it, nothing sleeps."""

    def __init__(self, refused: str, failure: Optional[str], page: Optional[str] = None, looks: Optional[int] = 2, fails: bool = False, document: Optional[str] = None) -> None:
        self.url, self.failure, self.page, self.looks, self.fails, self.document = refused, failure, page, looks, fails, document
        self.reads, self.clock = 0, FakeClock()

    def goto(self, url: str, wait_until: str = "load", timeout: float = 0) -> None:
        if self.failure is not None:
            raise RuntimeError("Page.goto: %s\nCall log:\n  - navigating to %s" % (self.failure, url))
        self.url = url

    def evaluate(self, expression: str) -> Any:
        if expression == "document.documentURI":
            if self.fails:
                raise RuntimeError("Page.evaluate: Execution context was destroyed")
            self.reads += 1
            if self.document is not None:
                return self.document
            return self.page if self.page is not None and self.looks is not None and self.reads > self.looks else "about:blank"
        assert expression.startswith("() => "), expression
        return json.dumps({"ok": True, "value": {"uri": self.url, "text": json.dumps({"family": 4, "protocol": "h2"}), "hop": "h2"}})

    def wait_for_timeout(self, milliseconds: float) -> None:
        self.clock.now += milliseconds / 1000.0


@pytest.fixture
def fake_clock_of_the_wait(monkeypatch):
    """A guard of the wait that ends by the clock of the page (the pause moves it), so a wait that never ends costs no time."""
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 6.0)

    def tab_of(page: PlaywrightPage) -> cells.OursTab:
        real = cells.wait_until
        monkeypatch.setattr(cells, "wait_until", lambda condition, seconds, pump, clock=None: real(condition, seconds, pump, page.clock))
        return cells.OursTab(page)

    return tab_of


REFUSED = "https://dual.test:40001/"
ERROR_PAGE = "about:neterror?e=httpErrorPage&u=https%3A//dual.test%3A40001/&c=UTF-8&d=x"


def test_the_leg_of_ours_reads_the_code_of_the_error_page_from_the_document_when_the_tab_keeps_the_refused_address(fake_clock_of_the_wait):
    """RED on the code that read the address of the tab (``page.url``, the refused address) for the code of the page: the wait ended at the guard and the row had the name of the failure with no code, where retail
    (``document.documentURI``) writes ``httpErrorPage``."""
    page = PlaywrightPage(REFUSED, "NS_ERROR_NET_EMPTY_RESPONSE", ERROR_PAGE)
    errors: List[str] = []
    row = cells.read_visit(fake_clock_of_the_wait(page), "default", "dual", 1, REFUSED, errors)
    assert row["outcome"] == "error:httpErrorPage", row
    assert (row["error_page"], row["error_name"]) == ("httpErrorPage", "NS_ERROR_NET_EMPTY_RESPONSE")
    assert errors == [], "the page of the error was in the document: nothing is blocked"
    assert page.url == REFUSED, "the address of the tab is the refused one: it is not where the code is"


def test_a_visit_that_failed_by_a_name_and_whose_document_never_shows_the_page_is_a_blocked_error(fake_clock_of_the_wait):
    """RED on the code that went on in silence on the name when the guard ended the wait: the record had no error, as if the page of the error was never to come."""
    page = PlaywrightPage(REFUSED, "NS_ERROR_NET_EMPTY_RESPONSE", fails=True)
    errors: List[str] = []
    row = cells.read_visit(fake_clock_of_the_wait(page), "default", "dual", 1, REFUSED, errors)
    assert row["outcome"] == "error:NS_ERROR_NET_EMPTY_RESPONSE" and (row["error_page"], row["error_name"]) == (None, "NS_ERROR_NET_EMPTY_RESPONSE"), row
    assert len(errors) == 1 and errors[0].startswith("blocked:"), errors
    assert "NS_ERROR_NET_EMPTY_RESPONSE" in errors[0] and "default/dual/1" in errors[0] and "the guard of %d s" % cells.SETTLE_DEADLINE_S in errors[0], errors


def test_a_visit_that_failed_by_a_name_that_brings_no_page_of_the_error_is_read_by_the_name_with_no_wait_and_no_error(fake_clock_of_the_wait):
    """RED on the code that waited for the page of the error after every name: for a status the docshell filters to NS_OK (``FilterStatusForErrorPage``, nsDocShell.cpp:6252: the tab is left where it was, and
    ``DisplayLoadError`` is only called for a filtered error, :6359-6366) the wait ended at the guard and the record had a blocked error for a page that was never to come."""
    name = "NS_ERROR_ABORT"      # in no list of the filter: the test below holds it out of ERROR_PAGE_NAMES
    page = PlaywrightPage(REFUSED, name)
    errors: List[str] = []
    row = cells.read_visit(fake_clock_of_the_wait(page), "default", "dual", 1, REFUSED, errors)
    assert row["outcome"] == "error:" + name and (row["error_page"], row["error_name"]) == (None, name), row
    assert errors == [], errors
    assert page.clock.now == 0.0, "the wait never paused: the fake clock did not move (the old code waited the whole guard, %d s)" % cells.SETTLE_DEADLINE_S
    assert page.reads == 1, "the document was read once, before the answer of the visit, and never again"


def test_the_names_that_bring_the_page_of_the_error_are_those_of_the_filter_of_the_docshell():
    """The set is bound to the source (nsDocShell.cpp:6178-6219 and :3605/:9028 of the build 159) as far as a runner with no Mozilla can: the four names the run 50582651340 and its neighbours showed are in it (each is in a list
    of ``FilterStatusForErrorPage``: UNKNOWN_HOST and CONNECTION_REFUSED :6179-6180, NET_ERROR_RESPONSE and NET_EMPTY_RESPONSE :6196-6197), the name Juggler reports for a navigation the browser itself interrupted
    (NS_BINDING_ABORTED, FrameTree.js:517-551) is not, and neither is a name that the filter returns as NS_OK, nor the unknown protocol of a page-triggered load (:6224-6240). The count is that of the extraction (42 + 1)."""
    names = getattr(cells, "ERROR_PAGE_NAMES", frozenset())
    for shown in ("NS_ERROR_UNKNOWN_HOST", "NS_ERROR_CONNECTION_REFUSED", "NS_ERROR_NET_ERROR_RESPONSE", "NS_ERROR_NET_EMPTY_RESPONSE", "NS_ERROR_PORT_ACCESS_NOT_ALLOWED"):
        assert shown in names, shown
    for left in ("NS_BINDING_ABORTED", "NS_ERROR_ABORT", "NS_ERROR_UNKNOWN_PROTOCOL", "NS_ERROR_DOCUMENT_NOT_CACHED", "NS_OK"):
        assert left not in names, left
    assert len(names) == 43 and all(re.fullmatch(r"NS_ERROR_[A-Z0-9_]+", n) for n in names), sorted(names)


def test_a_visit_that_came_reads_the_page_after_the_address_of_the_document_as_before(fake_clock_of_the_wait):
    page = PlaywrightPage(REFUSED, None, document=REFUSED)
    errors: List[str] = []
    row = cells.read_visit(fake_clock_of_the_wait(page), "default", "dual", 1, REFUSED, errors)
    assert (row["outcome"], row["family"], row["protocol"]) == ("ok", 4, "h2") and "error_page" not in row, row
    assert errors == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the prefs of the build

IDLE_PREF = "network.http.http3.idle_timeout"


def test_a_case_may_ask_for_the_prefs_of_the_build_and_has_none_by_default():
    assert parsed().get("read_prefs") == [] and parsed(read_prefs=[IDLE_PREF, "a.b"]).get("read_prefs") == [IDLE_PREF, "a.b"]


@pytest.mark.parametrize("names", [[], IDLE_PREF, [1], [""], [IDLE_PREF, IDLE_PREF]])
def test_a_list_of_prefs_that_is_not_a_list_of_distinct_names_is_refused(names):
    with pytest.raises(cells.CaseError, match="read_prefs"):
        parsed(read_prefs=names)


class ChromeSession:
    """A retail session that answers the chrome script that reads a pref: ``answers`` is ``{name: what the browser holds (None: no such pref)}``, and a name that is an exception fails the read."""

    def __init__(self, answers: Dict[str, Any]) -> None:
        self.answers = answers
        self.calls: List[Tuple[str, str, Any]] = []

    def call(self, context: str, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
        self.calls.append((context, command, params["args"]))
        value = self.answers[params["args"][0]]
        if isinstance(value, Exception):
            raise value
        return {"value": json.dumps({"value": value})}


def test_the_prefs_of_a_retail_build_are_read_once_in_chrome_and_a_read_that_failed_is_unmeasured_with_its_reason():
    session = ChromeSession({IDLE_PREF: 30, "no.such": None, "broken": RuntimeError("chrome is gone")})
    errors: List[str] = []
    found = cells.read_retail_prefs(session, [IDLE_PREF, "no.such", "broken"], errors)
    assert found[IDLE_PREF] == {"branch": "effective", "value": 30}, "the value the browser holds is the record's, not a number of the test"
    assert found["no.such"]["value"] == cells.UNMEASURED and found["broken"]["value"] == cells.UNMEASURED
    assert len(errors) == 2 and "no pref named no.such" in errors[0] and "broken was not read" in errors[1] and "chrome is gone" in errors[1], errors
    assert [call[:2] for call in session.calls] == [("chrome", "WebDriver:ExecuteScript")] * 3 and [call[2] for call in session.calls] == [[IDLE_PREF], ["no.such"], ["broken"]]


def test_the_command_that_reads_the_prefs_of_ours_writes_its_answer_and_an_unreadable_one_is_unmeasured(monkeypatch, tmp_path):
    case_file, out = tmp_path / "case.json", tmp_path / "out" / "prefs.json"
    case_file.write_text(json.dumps(case_of(read_prefs=[IDLE_PREF])), encoding="utf-8")
    monkeypatch.setattr(cells, "read_ours_prefs", lambda case: {"build_prefs": {name: cells.pref_reading(30) for name in case["read_prefs"]}, "errors": []})
    assert cells.main(["prefs", "--side", "ours", "--case", str(case_file), "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8")) == {"build_prefs": {IDLE_PREF: {"branch": "effective", "value": 30}}, "errors": []}

    def fails(case: Dict[str, Any]) -> Dict[str, Any]:
        raise RuntimeError("the launch failed")

    monkeypatch.setattr(cells, "read_ours_prefs", fails)
    assert cells.main(["prefs", "--side", "ours", "--case", str(case_file), "--out", str(out)]) == 0
    answer = json.loads(out.read_text(encoding="utf-8"))
    assert answer["build_prefs"][IDLE_PREF]["value"] == cells.UNMEASURED and "the launch failed" in answer["errors"][0], answer


def test_ours_remote_is_refused_the_prefs_of_the_build_by_the_case_and_by_the_command_and_never_read_half_way(tmp_path):
    with pytest.raises(cells.CaseError, match="read_prefs.*ours-remote"):
        parsed("ours-remote", read_prefs=[IDLE_PREF])
    case_file, out = tmp_path / "case.json", tmp_path / "out" / "prefs.json"
    case_file.write_text(json.dumps(case_of(read_prefs=[IDLE_PREF])), encoding="utf-8")
    assert cells.main(["prefs", "--side", "ours-remote", "--case", str(case_file), "--out", str(out)]) == 2
    assert "ours-remote" in json.loads(out.read_text(encoding="utf-8"))["errors"][0], "the answer says why, and has no pref"


class FakeSession:
    """What ``read_ours_prefs`` opens in place of the wrapper: it records the case, the profile and ``probe`` it was made with, and the environment while it was open."""

    made: List[Dict[str, Any]] = []

    def __init__(self, case: Dict[str, Any], profile: Any, probe: bool = False) -> None:
        self.record = {"profile": profile, "probe": probe, "allowed": None}
        FakeSession.made.append(self.record)

    def __enter__(self) -> "FakeSession":
        self.record["allowed"] = os.environ.get("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS")
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    # The launch that reads the prefs opens a page before it asks for its session (``ours_browser(...).new_page``): the stand-in is its own browser, and its own persistent browser.
    @property
    def browser(self) -> "FakeSession":
        return self

    def _patch_new_context_defaults(self, root: Any) -> None:
        return None

    def new_page(self, **kwargs: Any) -> object:
        return object()


class FakeMarionette:
    def __init__(self, port: Any) -> None:
        pass

    def call(self, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
        return {"value": json.dumps({"value": 30})} if command == "WebDriver:ExecuteScript" else {}

    def close(self) -> None:
        pass


@pytest.mark.parametrize("changes, kind, taken", [
    pytest.param({"ca_bundle": "ca.pem"}, "trusting", "trusting_profile", id="the-profile-that-trusts-the-ca-of-the-lab"),
    pytest.param({"profile_model": "model-dir"}, "model", "returning_profile", id="the-copy-of-the-model-of-a-browser-that-comes-back"),
])
def test_the_launch_that_reads_the_prefs_of_ours_has_the_profile_of_the_measured_launch_and_only_the_four_differences_of_marionette(monkeypatch, tmp_path, changes, kind, taken):
    import webfont_probe

    FakeSession.made = []
    profile = tmp_path / "profile"
    called: List[str] = []
    for name in ("trusting_profile", "returning_profile"):
        monkeypatch.setattr(cells, name, lambda stack, case, name=name: called.append(name) or profile)
    monkeypatch.setattr(cells, "ours_session", FakeSession)
    ports: List[Any] = []
    monkeypatch.setattr(webfont_probe, "marionette_active_port", lambda found=None, **kw: ports.append(found) or 1)
    monkeypatch.setattr(webfont_probe, "_Marionette", FakeMarionette)
    answer = cells.read_ours_prefs(parsed(read_prefs=[IDLE_PREF], **changes))
    assert called == [taken], "the profile is made as open_ours makes it for this case (%s), not None: %s" % (taken, called)
    assert FakeSession.made == [{"profile": profile, "probe": True, "allowed": "1"}] and ports == [profile], "the launch is the measured one with probe=True, on that profile, and the port is read from it"
    assert answer["launch"] == {"profile": kind, "differs_from_the_measured_launch": list(getattr(cells, "PREFS_LAUNCH_DIFFERENCES", ()))} and len(answer["launch"]["differs_from_the_measured_launch"]) == 4, answer["launch"]
    assert answer["build_prefs"] == {IDLE_PREF: {"branch": "effective", "value": 30}}


def test_the_session_that_reads_the_prefs_differs_from_the_measured_one_by_the_marionette_argument_and_the_marionette_prefs_alone(monkeypatch):
    import invisible_playwright

    made: List[Dict[str, Any]] = []
    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", lambda *args, **kwargs: made.append(dict(kwargs, args=args)))
    case = parsed(prefs={"a.b": 1})
    cells.ours_session(case, None)
    cells.ours_session(case, None, probe=True)
    measured, probe = made
    assert {k for k in set(measured) | set(probe) if measured.get(k) != probe.get(k)} == {"extra_args", "extra_prefs"}, "only the argument and the prefs differ: %s %s" % (measured, probe)
    assert probe["extra_args"] == cells._marionette.launch()["extra_args"] and measured.get("extra_args") is None
    assert {k: v for k, v in probe["extra_prefs"].items() if k not in measured["extra_prefs"]} == {"marionette.port": 0, "remote.prefs.recommended": False} and {k: v for k, v in probe["extra_prefs"].items() if k in measured["extra_prefs"]} == measured["extra_prefs"]
    assert [d for d in getattr(cells, "PREFS_LAUNCH_DIFFERENCES", ()) if "marionette" in d.lower()] and len(cells.PREFS_LAUNCH_DIFFERENCES) == 4, "the record lists the argument, the variable and the two prefs"


@pytest.mark.parametrize("profile_model, taken", [
    pytest.param(None, "trusting_profile", id="no-model-is-the-profile-that-trusts-the-ca-of-the-lab"),
    pytest.param("model-dir", "returning_profile", id="a-model-is-the-copy-of-the-model-of-a-browser-that-comes-back"),
])
def test_the_profile_of_ours_is_chosen_by_one_function_from_the_model_of_the_case(monkeypatch, profile_model, taken):
    sentinels = {"trusting_profile": object(), "returning_profile": object()}
    called: List[str] = []
    for name, sentinel in sentinels.items():
        monkeypatch.setattr(cells, name, lambda stack, case, name=name, sentinel=sentinel: called.append(name) or sentinel)
    assert cells.launch_profile(None, parsed(profile_model=profile_model)) is sentinels[taken] and called == [taken], called


class Stopped(Exception):
    """Raised by the stand-in of ``ours_session`` once it has the profile it was given: nothing is launched."""


@pytest.mark.parametrize("launch", ["open_ours", "read_ours_prefs"])
def test_the_launch_of_the_run_and_the_launch_that_reads_the_prefs_both_take_their_profile_from_the_one_function(monkeypatch, launch):
    sentinel = object()
    given: List[Any] = []
    monkeypatch.setattr(cells, "launch_profile", lambda stack, case: sentinel)

    def session(case: Dict[str, Any], profile: Any, probe: bool = False) -> Any:
        given.append(profile)
        raise Stopped()

    monkeypatch.setattr(cells, "ours_session", session)
    with contextlib.ExitStack() as stack, pytest.raises(Stopped):
        if launch == "open_ours":
            cells.open_ours(stack, parsed(read_prefs=[IDLE_PREF]))
        else:
            cells.read_ours_prefs(parsed(read_prefs=[IDLE_PREF]))
    assert given == [sentinel], "the profile that ours_session gets is the one launch_profile gave, not one chosen again in %s: %s" % (launch, given)

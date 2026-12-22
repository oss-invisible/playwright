"""The network of ``late-aaaa-cli46`` decides by events which family of Happy Eyeballs succeeds first: the site answers the ClientHello of an IPv4 connection only after it completed the handshake of an IPv6 connection of the same
client for the same name (``_dualstack_services.SiteServer``, ``_dualstack_latency.Profile.tls_after_ipv6``). Held only by the delay between attempts of Firefox (50 ms), the AAAA arriving while the IPv4 connection is open
was a race with its TLS (run 51112890183: IPv6 succeeded while IPv4 was already accepted). On loopback only."""
from __future__ import annotations

import socket
import ssl
import threading
from pathlib import Path
from typing import Any, Dict, List

import pytest

import _dualstack_heorder as heorder
import _dualstack_latency as latency
import _dualstack_matrix as m
import _dualstack_services as services

HOST = m.destination_host("dual")


def _handshake(address: str, family: int, port: int, context: ssl.SSLContext, done: List[str]) -> None:
    with socket.socket(family, socket.SOCK_STREAM) as raw:
        raw.settimeout(30)
        raw.connect((address, port))
        with context.wrap_socket(raw, server_hostname=HOST) as tls:
            # A request and its whole answer: the server's handshake is complete, and a client that closes at once can reset the connection before the server read its Finished.
            tls.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (services.FAMILY_PATH, HOST)).encode("ascii"))
            while tls.recv(4096):
                pass
            done.append(address)


@pytest.fixture
def lab_of(tmp_path: Path):
    """``lab_of(seconds)`` is the TCP side of one ``SiteServer`` on both loopback addresses at one port, in a network that holds the AAAA and the IPv4 TLS, guarded by ``seconds``: its port, the client's TLS context and its records."""
    started: List[Any] = []

    def start(seconds: float):
        profile = tmp_path / "latency.json"
        latency.write_profile(profile, "AAAA", [HOST], seconds, tls_after_ipv6=True)
        authority = services.LabAuthority(tmp_path)
        certificate, key = authority.issue("site", [HOST], ["127.0.0.1", "::1"])
        records: List[Dict[str, Any]] = []
        site = services.SiteServer("site", services.open_sockets(["127.0.0.1", "::1"], ("tcp",), 0), certificate, key, records.append, lambda *what: None,      # a client that closes right after the handshake is not a failure of this test
                                   profile=latency.Profile(profile))
        for service in site._services:      # the TCP side alone: the QUIC server has no part in the order of two TCP handshakes
            service.start()
        started.append(site)
        return site.port, ssl.create_default_context(cafile=str(authority.bundle)), records

    yield start
    for site in started:
        assert [t for service in site._services for t in service.stop()] == []


def test_the_ipv4_handshake_completes_after_the_ipv6_one_of_the_same_client(lab_of) -> None:
    port, context, records = lab_of(30.0)
    done: List[str] = []
    first = threading.Thread(target=_handshake, args=("127.0.0.1", socket.AF_INET, port, context, done), daemon=True)
    first.start()
    first.join(1.0)
    assert first.is_alive() and done == [], "no IPv6 handshake yet: the site has not answered the ClientHello of the IPv4 connection"
    _handshake("::1", socket.AF_INET6, port, context, done)
    first.join(30)
    assert sorted(done) == ["127.0.0.1", "::1"]
    handshakes = [r["family"] for r in records if r.get("event") == "handshake"]
    assert handshakes == [6, 4]
    held = [r for r in records if r.get("event") == latency.TLS_HELD]
    assert [(r["host"], r["released_on"]) for r in held] == [(HOST, latency.RELEASED_BY_IPV6_HANDSHAKE)]
    assert heorder.tls_hold_problems("ours", HOST, records) == []


def test_a_handshake_no_ipv6_one_releases_goes_on_when_the_guard_runs_out_and_the_control_says_the_lab_was_blocked(lab_of) -> None:
    port, context, records = lab_of(0.2)
    done: List[str] = []
    _handshake("127.0.0.1", socket.AF_INET, port, context, done)
    assert done == ["127.0.0.1"]
    problems = heorder.tls_hold_problems("ours", HOST, records)
    assert len(problems) == 1 and "blocked:" in problems[0] and "guard" in problems[0]


def test_a_run_whose_site_held_no_handshake_is_a_lab_error(tmp_path: Path) -> None:
    problems = heorder.tls_hold_problems("retail", HOST, [{"service": "site", "event": "handshake", "host": HOST, "family": 4}])
    assert len(problems) == 1 and "lab error" in problems[0]


def test_only_a_network_that_holds_the_aaaa_holds_the_ipv4_tls(tmp_path: Path) -> None:
    for held in (None, "A"):
        with pytest.raises(ValueError):
            latency.write_network(tmp_path / "latency.json", held, [HOST] if held else [], tls_after_ipv6=True)


def test_the_late_cell_and_its_reference_keep_both_clocks_of_firefox_and_read_ipv6() -> None:
    late, twin = m.cell_by_id("late-aaaa-cli46"), m.cell_by_id("held-aaaa-cli46")
    both = {m.RESOLUTION_DELAY_PREF: m.KEPT_HELD, m.ATTEMPT_DELAY_PREF: m.KEPT_TLS_HELD}
    assert m.cell_clocks(late)[1] == both and m.reference_clocks(late.ref_family)[1] == both
    assert m.declared_family(late.ref_family) == 6 and m.declared_family(twin.ref_family) == 4

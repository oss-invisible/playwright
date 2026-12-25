"""The lab's DNS answers the HTTPS question of a name that has an HTTPS record only after the A and the AAAA questions of the same client arrived (``_dualstack_latency`` ``https_after_addresses``).

The resolution delay of Happy Eyeballs of Firefox starts from the first completed answer of any type. In the run of the cell ``e4-sym`` (retail, Linux) the HTTPS record of ``h3hint.test`` reached the browser
27 ms before the lab saw the A question, so the 24 ms timer started from it and ran out with no address: a race the lab did not order. The order is by the arrival of the two questions, never by a time."""
from __future__ import annotations

import socket
from pathlib import Path

import _dualstack_dns as dns
import _dualstack_heorder as heorder
import _dualstack_lab as lab
import _dualstack_latency as latency
import _dualstack_matrix as matrix
import _dualstack_services as services

LOOP4 = "127.0.0.1"
QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS = 1, 28, 65
DEAD_MAN = 30.0


def _query(name: str, qtype: int, ident: int) -> bytes:
    labels = b"".join(bytes([len(part)]) + part.encode("ascii") for part in name.split("."))
    return ident.to_bytes(2, "big") + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + labels + b"\x00" + qtype.to_bytes(2, "big") + b"\x00\x01"


def test_the_https_record_goes_out_after_the_a_and_the_aaaa_questions_arrived(tmp_path: Path) -> None:
    profile = tmp_path / latency.PROFILE_FILE
    latency.write_network(profile, None, [services.HINT_HOST], https_after_addresses=True)
    records = []
    server = dns.ZoneServer([LOOP4], 0, services.build_zone(), records.append, "unit", latency=latency.Profile(profile))
    server.start()
    try:
        port = server.ports[(LOOP4, "udp")]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(DEAD_MAN)

            def send(qtype: int) -> None:
                client.sendto(_query(services.HINT_HOST, qtype, qtype), (LOOP4, port))

            def received() -> int:
                return int.from_bytes(client.recvfrom(4096)[0][:2], "big")

            send(QTYPE_HTTPS)
            send(QTYPE_A)
            assert received() == QTYPE_A, "the HTTPS record is not sent before both address questions arrived"
            send(QTYPE_AAAA)
            assert sorted([received(), received()]) == [QTYPE_AAAA, QTYPE_HTTPS]
        server.flush()
    finally:
        server.stop()
    record = next(r for r in records if r["type"] == "HTTPS")
    assert (record["held_for"], record["released_on"]) == (heorder.ADDRESSES, heorder.ADDRESSES)


def test_a_guard_that_runs_out_is_said_as_a_blocked_lab() -> None:
    record = {"type": "HTTPS", "name": services.HINT_HOST, "client": "cli46", "held_for": heorder.ADDRESSES, "released_on": heorder.RELEASED_BY_GUARD}
    problems = heorder.https_problems("retail", services.HINT_HOST, [record], False, "inputs")
    assert len(problems) == 1 and problems[0].startswith("retail h3hint.test: blocked:") and "A and the AAAA questions" in problems[0]


def test_the_runs_with_the_default_resolution_delay_hold_the_record_and_no_other() -> None:
    cell = next(c for c in matrix.cells_catalogue() if c.id == "e4-sym")
    assert cell.https_after_addresses and cell.ref_family.https_after_addresses
    for c in matrix.cells_catalogue():
        if c.https_after_addresses:
            assert matrix.holds_https(c) and c.road is None and {4, 6} <= set(lab.client(c.net).families), c.id
    assert not matrix.https_after_addresses("cli46", None, holds_https=False, happy_eyeballs=True)
    assert not matrix.https_after_addresses("cli4", None, holds_https=True, happy_eyeballs=True)
    assert not matrix.https_after_addresses("cli46", None, holds_https=True, happy_eyeballs=True, ipv6_off=True)

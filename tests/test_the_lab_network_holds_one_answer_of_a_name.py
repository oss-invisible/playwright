"""The network of the dual-stack lab (``_dualstack_latency``): the answer of one type of the names that have both families is held, on every road a browser resolves them by, and the other type is answered at once.

The run 49732743388 of the matrix read ``tcp.h3hint ours=ok/6 retail=ok/4`` in six cells because Windows' DNS client sent the questions of retail 37-42 ms after the call and those of ours 1 ms after it, and with
Happy Eyeballs on the first answer that reaches it decides the family. With the answer of one type held until the site has accepted the connection of the other family the decision is the lab's, the same for both browsers. These tests
hold the servers to that, on a loopback socket: the lab's DNS over UDP and TCP, its DoH, and the resolver of the fake proxies (which asks the lab's DNS). Where no site accepts anything the profile's ``seconds`` is the guard that lets the answer go.
"""
from __future__ import annotations

import inspect
import json
import select
import socket
import struct
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_dns as dns  # noqa: E402
import _dualstack_heorder as heorder  # noqa: E402
import _dualstack_latency as latency  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_services as services  # noqa: E402

pytestmark = pytest.mark.unit

BOTH = "dual.test"
OTHER = "v4only.test"
#: The longest the tests wait for an answer: a bound for a server that does not answer, never the pace of one that does.
DEADLINE = 20.0


def zone() -> Dict[str, Dict[str, List[str]]]:
    return dns.build_zone(services.zone_records())


def query(name: str, kind: str, ident: int) -> bytes:
    labels = b"".join(bytes([len(l)]) + l.encode("ascii") for l in name.split("."))
    return struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0) + labels + b"\x00" + struct.pack(">HH", {"A": 1, "AAAA": 28}[kind], 1)


class Running:
    """The zone server on a loopback port, its records in a list, and the profile file it reads."""

    def __init__(self, tmp_path: Path, held: str = "A", seconds: float = heorder.held_seconds(), names=(BOTH,)) -> None:
        self.profile = tmp_path / "latency.json"
        latency.write_profile(self.profile, held, names, seconds)
        self.records: List[Dict[str, Any]] = []
        assert "latency" in inspect.signature(dns.ZoneServer).parameters, (
            "the lab's DNS takes no profile of a held answer, so it answers both types of a name together and the first to arrive decides the family"
        )
        self.server = dns.ZoneServer(["127.0.0.1"], 0, zone(), self.records.append, "test", latency.Profile(self.profile))

    def __enter__(self) -> "Running":
        self.server.start()
        self.port = self.server.ports[("127.0.0.1", "udp")]
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.stop()

    def ask_together(self, name: str, kinds=("A", "AAAA")) -> List[str]:
        """The kinds in the order their answers arrive, the questions sent one right behind the other on one socket (as a DNS client of a host does)."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(DEADLINE)
        try:
            for index, kind in enumerate(kinds):
                sock.sendto(query(name, kind, index + 1), ("127.0.0.1", self.port))
            order = []
            for _ in kinds:
                packet, _source = sock.recvfrom(4096)
                order.append(kinds[struct.unpack(">H", packet[:2])[0] - 1])
            return order
        finally:
            sock.close()

    def log(self) -> List[Dict[str, Any]]:
        self.server.flush()
        return list(self.records)


def hold_of(rows: List[Dict[str, Any]], name: str, kind: str) -> float:
    row = [r for r in rows if r["name"] == name and r["type"] == kind][-1]      # the last question of that name and type
    return row["answered_after"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the DNS over UDP and TCP

def test_the_held_type_is_answered_after_the_other_one_though_it_was_asked_first(tmp_path):
    with Running(tmp_path) as lab:
        assert lab.ask_together(BOTH, ("A", "AAAA")) == ["AAAA", "A"], "the A was sent first and the lab answered the AAAA first: the family is the lab's, not the order the host sent them in"
        rows = lab.log()
    assert hold_of(rows, BOTH, "A") >= heorder.held_seconds()
    assert hold_of(rows, BOTH, "AAAA") < heorder.held_seconds() / 2
    assert next(r for r in rows if r["type"] == "A")["held"] == heorder.held_seconds() and next(r for r in rows if r["type"] == "AAAA")["held"] == 0.0


def test_a_held_answer_that_nothing_releases_goes_out_when_its_guard_runs_out_and_the_record_says_so(tmp_path):
    """Here no site accepts a connection: the lab's answer is released by its guard (the ``seconds`` of the profile), which is the one time of the hold, and the record names it. The events that release it are in
    ``test_the_dualstack_lab_orders_its_answers_by_events.py``."""
    with Running(tmp_path) as lab:
        lab.ask_together(BOTH)
        rows = lab.log()
    held = next(r for r in rows if r["type"] == "A")
    assert held.get("released_on") == "guard", held
    assert "released_on" not in next(r for r in rows if r["type"] == "AAAA"), "only the held answer says what released it"


def test_the_twin_network_holds_the_aaaa_and_the_profile_is_read_again_at_the_next_question(tmp_path):
    with Running(tmp_path) as lab:
        assert lab.ask_together(BOTH) == ["AAAA", "A"]
        latency.write_profile(lab.profile, "AAAA", (BOTH,), heorder.held_seconds())      # the harness changes the network between two runs; the server is not restarted
        assert lab.ask_together(BOTH) == ["A", "AAAA"]
        rows = lab.log()
    assert hold_of(rows, BOTH, "AAAA") >= heorder.held_seconds()


def test_a_name_the_profile_does_not_list_and_a_server_with_no_profile_hold_nothing(tmp_path):
    with Running(tmp_path) as lab:
        assert lab.ask_together(OTHER) == ["A", "AAAA"]
        rows = lab.log()
    assert hold_of(rows, OTHER, "A") < heorder.held_seconds() / 2
    records: List[Dict[str, Any]] = []
    plain = dns.ZoneServer(["127.0.0.1"], 0, zone(), records.append, "test")
    plain.start()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(DEADLINE)
        sock.sendto(query(BOTH, "A", 1), ("127.0.0.1", plain.ports[("127.0.0.1", "udp")]))
        sock.recvfrom(4096)
        sock.close()
        plain.flush()
    finally:
        plain.stop()
    assert records[0]["answered_after"] < heorder.held_seconds() / 2 and "held" not in records[0]


def test_a_profile_file_that_is_not_there_is_the_network_with_nothing_held(tmp_path):
    profile = latency.Profile(tmp_path / "missing.json")
    assert profile.delay_of(BOTH, "A") == 0.0 and latency.Profile(None).delay_of(BOTH, "A") == 0.0


def test_the_other_questions_are_not_held_up_by_the_held_answer(tmp_path):
    with Running(tmp_path) as lab:
        order = lab.ask_together(BOTH, ("A", "AAAA", "A"))
        assert order[0] == "AAAA", "the loop that reads the socket goes on while an answer is held: the AAAA is not behind the A"


def test_the_answer_held_over_tcp_comes_after_its_question_too(tmp_path):
    with Running(tmp_path) as lab:
        tcp_port = lab.server.ports[("127.0.0.1", "tcp")]
        with socket.create_connection(("127.0.0.1", tcp_port), timeout=DEADLINE) as sock:
            for kind, ident in (("A", 1), ("AAAA", 2)):
                packet = query(BOTH, kind, ident)
                sock.sendall(struct.pack(">H", len(packet)) + packet)
                sock.recv(4096)
        rows = lab.log()
    assert hold_of(rows, BOTH, "A") >= heorder.held_seconds() and hold_of(rows, BOTH, "AAAA") < heorder.held_seconds() / 2


# ---------------------------------------------------------------------------------------------------------------------------------------------- the DoH

def test_the_doh_of_the_lab_holds_the_same_answer_by_the_same_profile(tmp_path):
    import _doh_servers as doh

    profile = tmp_path / "latency.json"
    latency.write_profile(profile, "A", (BOTH,), heorder.held_seconds())
    records: List[Dict[str, Any]] = []
    server = services.LabDoh(zone(), records.append, latency.Profile(profile))
    try:
        def ask(kind: int, ident: int) -> Any:
            return server._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(BOTH, kind, ident))

        assert ask(doh.QTYPE_A, 1).delay == heorder.held_seconds()
        assert ask(doh.QTYPE_AAAA, 2).delay == 0.0
        latency.write_profile(profile, "AAAA", (BOTH,), heorder.held_seconds())
        assert ask(doh.QTYPE_A, 3).delay == 0.0 and ask(doh.QTYPE_AAAA, 4).delay == heorder.held_seconds()
    finally:
        server.close()
    assert [r["held"] for r in records] == [heorder.held_seconds(), 0.0, 0.0, heorder.held_seconds()]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the resolver of the proxies

def test_the_resolver_of_the_fake_proxies_gets_both_families_through_the_held_answer(tmp_path):
    import _dualstack_proxies as proxies

    with Running(tmp_path) as lab:
        found = proxies.DnsResolver("127.0.0.1", lab.port)(BOTH)
    assert sorted(f for f, _a in found) == [4, 6], "the proxy asked the lab's DNS for both types and waited for the held one: it is not a question that timed out"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the matrix

def test_the_twin_cell_and_its_reference_are_given_the_network_of_the_aaaa_held_and_nothing_else_is():
    twin = next(c for c in matrix.cells_catalogue() if c.id == "held-aaaa-cli46")
    assert twin.held == heorder.HELD_AAAA and twin.ref_family.held == heorder.HELD_AAAA and twin.ref_family.id.endswith("/held=AAAA")
    assert twin.ref_family.id != matrix.Reference("cli46", "dual-only").id, "the references of the two networks are two runs: each is read against the retail run of its own network"
    late = next(c for c in matrix.cells_catalogue() if c.id == "late-aaaa-cli46")      # the same network, plus the order of the two TLS handshakes
    assert late.held == heorder.HELD_AAAA and late.ref_family.held == heorder.HELD_AAAA and late.tls_after_ipv6
    others = [c for c in matrix.cells_catalogue() if c.id not in (twin.id, late.id)]
    assert all(c.held is None for c in others)
    assert all(r.held is None for c in others for r in c.references)


def test_the_names_the_profile_lists_are_the_destinations_that_have_both_families():
    both = {name for name, records in {**zone()}.items() if records.get("A") and records.get("AAAA")}
    listed = {matrix.destination_host(d) for d in matrix.HE_DESTINATIONS}
    assert listed <= both and listed == {"dual.test", "h3hint.test"}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record holds the source port and the id of the question

def test_the_record_of_a_question_holds_its_source_port_and_its_message_id_over_udp_and_tcp(tmp_path):
    with Running(tmp_path) as lab:
        socks = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(3)]
        try:
            for sock in socks:
                sock.settimeout(DEADLINE)
                sock.bind(("127.0.0.1", 0))
            ports = [sock.getsockname()[1] for sock in socks]
            assert len(set(ports)) == 3
            socks[0].sendto(query(OTHER, "A", 11), ("127.0.0.1", lab.port))      # one socket of its own
            socks[1].sendto(query(OTHER, "A", 22), ("127.0.0.1", lab.port))      # a second one
            socks[2].sendto(query(OTHER, "A", 33), ("127.0.0.1", lab.port))      # a pair from one socket, as a resolver of a host sends it
            socks[2].sendto(query(OTHER, "AAAA", 34), ("127.0.0.1", lab.port))
            for sock, count in zip(socks, (1, 1, 2)):
                for _ in range(count):
                    sock.recvfrom(4096)
        finally:
            for sock in socks:
                sock.close()
        stream = socket.create_connection(("127.0.0.1", lab.server.ports[("127.0.0.1", "tcp")]), timeout=DEADLINE)
        try:
            packet = query(OTHER, "A", 44)
            stream.sendall(struct.pack(">H", len(packet)) + packet)
            stream.recv(4096)
            tcp_port = stream.getsockname()[1]
        finally:
            stream.close()
        rows = lab.log()
    seen = {(r["transport"], r["id"]): r["port"] for r in rows}
    assert seen == {("udp", 11): ports[0], ("udp", 22): ports[1], ("udp", 33): ports[2], ("udp", 34): ports[2], ("tcp", 44): tcp_port}, seen
    assert seen[("udp", 33)] == seen[("udp", 34)] != seen[("udp", 11)], "the pair of one socket has one port, two sockets two"


# ---------------------------------------------------------------------------------------------------------------------------------------------- a held answer goes to the client that asked

def test_a_held_answer_goes_to_the_client_that_asked_while_another_asks(tmp_path):
    """The held answer is sent by a thread of its own after the loop has read other questions: it goes to the source of its own question, not to the source of the last one read."""
    ids = {"x": 101, "y": 202}
    with Running(tmp_path) as lab:
        socks = {name: socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for name in ids}
        try:
            for sock in socks.values():
                sock.bind(("127.0.0.1", 0))
            ports = {name: sock.getsockname()[1] for name, sock in socks.items()}
            assert len(set(ports.values())) == 2
            sent = time.perf_counter()
            socks["x"].sendto(query(BOTH, "A", ids["x"]), ("127.0.0.1", lab.port))      # held for the hold of the lab
            socks["y"].sendto(query(BOTH, "AAAA", ids["y"]), ("127.0.0.1", lab.port))      # asked while the answer to x is held
            received: Dict[str, List[Any]] = {"x": [], "y": []}
            by_socket = {sock: name for name, sock in socks.items()}
            limit = time.monotonic() + DEADLINE
            while not received["x"] and not any(i == ids["x"] for _t, i in received["y"]) and time.monotonic() < limit:
                ready, _w, _e = select.select(list(socks.values()), [], [], 0.05)
                for sock in ready:
                    packet, _source = sock.recvfrom(4096)
                    received[by_socket[sock]].append((time.perf_counter() - sent, struct.unpack(">H", packet[:2])[0]))
            while True:      # what the lab sent to y before the answer to x arrived is in its buffer by now: the read ends when the buffer is empty
                ready, _w, _e = select.select([socks["y"]], [], [], 0)
                if not ready:
                    break
                packet, _source = socks["y"].recvfrom(4096)
                received["y"].append((time.perf_counter() - sent, struct.unpack(">H", packet[:2])[0]))
        finally:
            for sock in socks.values():
                sock.close()
        rows = lab.log()
    assert [i for _t, i in received["x"]] == [ids["x"]], "x asked for the A and got %r: the held answer went to another client" % (received["x"],)
    assert received["x"][0][0] >= heorder.held_seconds(), "the answer to x came after %.3f s, not after the hold of %.3f s" % (received["x"][0][0], heorder.held_seconds())
    assert [i for _t, i in received["y"]] == [ids["y"]], "y asked for the AAAA only and got the ids %r" % ([i for _t, i in received["y"]],)
    seen = {(r["type"], r["id"]): r["port"] for r in rows}
    assert seen == {("A", ids["x"]): ports["x"], ("AAAA", ids["y"]): ports["y"]}, seen

"""The lab's DNS answers the HTTPS question of a name that has an HTTPS record only after the A and the AAAA questions of the same client arrived (``_dualstack_latency`` ``https_after_addresses``).

The resolution delay of Happy Eyeballs of Firefox starts from the first completed answer of any type. In the run of the cell ``e4-sym`` (retail, Linux) the HTTPS record of ``h3hint.test`` reached the browser
27 ms before the lab saw the A question, so the 24 ms timer started from it and ran out with no address: a race the lab did not order. The order is by the arrival of the two questions, never by a time.

Where nothing is held the record goes out behind the address ANSWERS (``https_after_answers``), whatever the wait for the preferred address: an HTTPS record with a hint that arrives first gives Happy Eyeballs an address and the
preferred family, and in the cell ``e4-v6off`` of run 52155464251 ours connected first to the hint (HTTPS asked 6 ms before the A) while retail connected to the address answer."""
from __future__ import annotations

import socket
from pathlib import Path

import pytest

import _dualstack_dns as dns
import _dualstack_heorder as heorder
import _dualstack_lab as lab
import _dualstack_latency as latency
import _dualstack_matrix as matrix
import _dualstack_services as services

LOOP4 = "127.0.0.1"
QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS = 1, 28, 65
DEAD_MAN = 30.0


def matrix_cell(cell_id: str) -> "matrix.Cell":
    return next(c for c in matrix.cells_catalogue() if c.id == cell_id)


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


def _order_of_the_answers(tmp_path: Path, cell_types, questions) -> tuple:
    """The types of the answers in the order they arrive when ``questions`` are asked one after the other of a lab whose profile holds the HTTPS record of ``HINT_HOST`` behind ``cell_types``, and the record the lab wrote of the HTTPS question."""
    profile = tmp_path / latency.PROFILE_FILE
    latency.write_network(profile, None, [services.HINT_HOST], https_after_answers=cell_types)
    records = []
    server = dns.ZoneServer([LOOP4], 0, services.build_zone(), records.append, "unit", latency=latency.Profile(profile))
    server.start()
    try:
        port = server.ports[(LOOP4, "udp")]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(DEAD_MAN)
            for qtype in questions:
                client.sendto(_query(services.HINT_HOST, qtype, qtype), (LOOP4, port))
            received = [int.from_bytes(client.recvfrom(4096)[0][:2], "big") for _ in questions]
        server.flush()
    finally:
        server.stop()
    return received, next(r for r in records if r["type"] == "HTTPS")


def test_the_network_of_the_cell_that_declares_ipv6_off_sends_the_https_record_behind_both_address_answers(tmp_path: Path) -> None:
    cell = matrix_cell("e4-v6off")
    assert cell.https_after_answers == ("A", "AAAA") and cell.ref_family.https_after_answers == ("A",), "ours asks both families with the declaration, retail on cli4 one"
    received, record = _order_of_the_answers(tmp_path, cell.https_after_answers, (QTYPE_HTTPS, QTYPE_A, QTYPE_AAAA))
    assert received == [QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS], "the HTTPS record, asked first, is the last answer"
    assert (record["held_for"], record["released_on"]) == (heorder.ANSWERS, heorder.ANSWERS)


def test_the_network_of_a_client_with_one_family_waits_for_the_one_answer(tmp_path: Path) -> None:
    received, record = _order_of_the_answers(tmp_path, matrix_cell("e4-v6off").ref_family.https_after_answers, (QTYPE_HTTPS, QTYPE_A))
    assert received == [QTYPE_A, QTYPE_HTTPS] and record["released_on"] == heorder.ANSWERS


def test_every_run_on_a_network_that_holds_nothing_orders_the_https_record_behind_the_answers_of_its_families() -> None:
    cells = matrix.cells_catalogue()
    runs = [(c.id, c, c.contexts) for c in cells] + [(r.id, r, ()) for c in cells for r in c.references] + [(r.id, r, ()) for r in matrix.DIAGNOSTICS]
    for run_id, run, contexts in runs:
        ordered = run.held is None and run.road is None and not any(c.road is not None for c in contexts) and matrix.heorder.happy_eyeballs_on(run.prefs)
        families = set(lab.client(run.net).families) - ({6} if matrix.ipv6_off_in_the_browser(run.prefs) else set())
        expected = tuple({4: "A", 6: "AAAA"}[f] for f in sorted(families)) if ordered else ()
        assert run.https_after_answers == expected, run_id
    for reference in matrix.DIAGNOSTICS:
        assert reference.https_after_answers == ("A",), "the pref turns the AAAA question off"
    assert matrix.https_after_answers("cli46", "AAAA", None, happy_eyeballs=True) == ()


def test_a_network_that_holds_an_answer_never_makes_the_https_record_wait_for_it(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="an HTTPS record waits for address answers only where nothing is held"):
        latency.write_network(tmp_path / latency.PROFILE_FILE, "AAAA", [services.HINT_HOST], https_after_answers=("A", "AAAA"))


def test_a_guard_that_runs_out_behind_an_answer_is_said_as_a_blocked_lab() -> None:
    record = {"type": "HTTPS", "name": services.HINT_HOST, "client": "cli46", "held_for": heorder.ANSWERS, "released_on": heorder.RELEASED_BY_GUARD}
    problems = heorder.https_problems("ours", services.HINT_HOST, [record], False, "inputs")
    assert len(problems) == 1 and problems[0].startswith("ours h3hint.test: blocked:") and "address answers" in problems[0]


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

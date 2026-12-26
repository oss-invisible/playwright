"""A test that asserts the host ports of a connection are consecutive (N, N+1) runs alone, in the serial pass of the e2e run, and says so only with the probe.

``tests/test_declared_host_network_e2e.py`` reads the ports the browser chose for one connection: the engine draws a pair N, N+1 at random in
49152-65535. A pair is consecutive unless a port in between is taken by another socket: two sockets cannot hold one port, and the engine, like the
system's allocator, goes on to the next free port. With four workers in parallel, another worker's browser or test server can take N+1 between the draw and
the bind (the same port space, the same machine). The e2e run already has a place for a test that needs the machine alone: the ``wall_clock`` group
(``invisible_core.testing.e2e.passes``: everything else first at the width asked, then these on the serial path, after the last parallel test has ended).
The tests that assert consecutive ports carry that marker. Found by reading the file's AST: any test function with an assertion that something equals
another plus one.

Such an assertion is also never bare. The criterion, by name: in a test function, every ``assert`` whose test contains ``x == y + 1`` must be an ``or`` with
another operand of the form ``<name> is None`` where the name holds both words ``free`` and ``between`` (the probe's result, ``free_between``, or a call of
``_free_port_between``): the pair is consecutive, or no port in between is free. An assertion of consecutive ports without the probe is red again.
"""
from __future__ import annotations

import ast
import errno
import socket
import types
from contextlib import contextmanager
from pathlib import Path

import pytest

import _free_udp_port
import _udp_port_probe
from _free_udp_port import _a_free_port, _bind, _bindable

pytestmark = pytest.mark.unit

FILE = Path(__file__).resolve().parent / "test_declared_host_network_e2e.py"


def _marks(fn: ast.FunctionDef) -> set:
    return {d.attr for d in fn.decorator_list if isinstance(d, ast.Attribute) and isinstance(d.value, ast.Attribute) and d.value.attr == "mark"}


def _asserts_a_consecutive_pair(fn: ast.FunctionDef) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Add) and isinstance(sub.right, ast.Constant) and sub.right.value == 1:
                    return True
    return False


def _is_plus_one(node) -> bool:
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and isinstance(node.right, ast.Constant) and node.right.value == 1


def _is_consecutive_comparison(node) -> bool:
    return (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)
            and any(_is_plus_one(side) for side in [node.left, *node.comparators]))


def _is_probe_is_none(node) -> bool:
    """``<name holding "free" and "between"> is None`` (the name may be the result variable or the helper that was called)."""
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Is)
            and isinstance(node.comparators[0], ast.Constant) and node.comparators[0].value is None):
        return False
    return any(isinstance(n, ast.Name) and "free" in n.id and "between" in n.id for n in ast.walk(node.left))


def _without_the_probe(fn: ast.FunctionDef) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert) and any(_is_consecutive_comparison(sub) for sub in ast.walk(node.test)):
            test = node.test
            probed = (isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or)
                      and any(_is_probe_is_none(value) for value in test.values))
            if not probed:
                return True
    return False


def unprobed(source: str) -> list:
    tree = ast.parse(source)
    return [n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_") and _without_the_probe(n)]


def unserial(source: str) -> list:
    tree = ast.parse(source)
    return [n.name for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_") and _asserts_a_consecutive_pair(n) and "wall_clock" not in _marks(n)]


def test_every_test_that_asserts_consecutive_ports_runs_in_the_serial_group():
    assert unserial(FILE.read_text(encoding="utf-8")) == []


def test_the_known_port_pair_tests_are_found():
    tree = ast.parse(FILE.read_text(encoding="utf-8"))
    found = sorted(n.name for n in tree.body if isinstance(n, ast.FunctionDef) and _asserts_a_consecutive_pair(n))
    assert found == ["test_the_host_ports_are_those_of_a_windows_machine", "test_the_ports_of_a_candidate_pool_are_those_of_a_windows_machine",
                     "test_two_connections_on_one_page_get_their_own_port_pair"], found


def test_a_consecutive_port_test_without_the_marker_is_refused():
    body = ["def test_x():", "    assert b == a + 1"]
    assert unserial("\n".join(body)) == ["test_x"]
    assert unserial("\n".join(["@pytest.mark.wall_clock"] + body)) == []


def test_every_test_that_asserts_consecutive_ports_says_so_with_the_probe():
    assert unprobed(FILE.read_text(encoding="utf-8")) == []


def test_a_consecutive_port_assertion_without_the_probe_is_refused():
    bare = ["def test_x():", "    assert b == a + 1"]
    assert unprobed("\n".join(bare)) == ["test_x"]
    assert unprobed("\n".join(["def test_x():", "    assert b == a + 1, 'ports'"])) == ["test_x"]
    # An ``or`` whose other operand is not the probe's ``is None`` is not the probe.
    assert unprobed("\n".join(["def test_x():", "    assert b == a + 1 or c"])) == ["test_x"]
    assert unprobed("\n".join(["def test_x():", "    assert b == a + 1 or other is None"])) == ["test_x"]
    # An ``and`` is not an ``or``.
    assert unprobed("\n".join(["def test_x():", "    assert b == a + 1 and free_between is None"])) == ["test_x"]
    # One probed assertion does not cover another that is bare.
    both = ["def test_x():", "    assert b == a + 1 or free_between is None", "    assert d == c + 1"]
    assert unprobed("\n".join(both)) == ["test_x"]


def test_a_consecutive_port_assertion_with_the_probe_is_accepted():
    for probe in ("free_between is None", "_free_port_between(a, b) is None"):
        probed = ["def test_x():", "    assert b == a + 1 or %s, 'message'" % probe]
        assert unprobed("\n".join(probed)) == []
    assert unprobed("\n".join(["def test_x():", "    assert b >= a"])) == []


# The probe, with real sockets bound by the test (the free port is ``tests/_free_udp_port.py``).
@contextmanager
def _held(*bindings):
    """Sockets that hold ``(family, port)`` for the length of the block."""
    socks = []
    try:
        for family, port in bindings:
            socks.append(_bind(family, port))
        yield
    finally:
        for sock in socks:
            sock.close()


def test_a_port_held_by_an_ipv4_socket_is_taken():
    port = _a_free_port()
    with _held((socket.AF_INET, port)):
        assert _udp_port_probe._udp_port_is_taken(port) is True


def test_a_port_held_by_an_ipv6_only_socket_is_taken():
    port = _a_free_port()
    with _held((socket.AF_INET6, port)):
        assert _udp_port_probe._udp_port_is_taken(port) is True


def test_a_port_that_is_free_in_both_families_is_free_and_stays_free_after_the_probe():
    port = _a_free_port()
    assert _udp_port_probe._udp_port_is_taken(port) is False
    assert _bindable(port)


def test_the_free_port_between_two_ports_is_the_first_free_one_after_a_held_one():
    base = _a_free_port(room_after=1)
    with _held((socket.AF_INET, base)):
        assert _udp_port_probe._free_port_between(base - 1, base + 2) == base + 1


def test_no_free_port_between_two_ports_when_every_port_between_is_held():
    base = _a_free_port(room_after=1)
    with _held((socket.AF_INET, base), (socket.AF_INET6, base + 1)):
        assert _udp_port_probe._free_port_between(base - 1, base + 2) is None


def test_the_probe_is_not_called_when_no_port_lies_between_the_two(monkeypatch):
    def never(port):
        raise AssertionError("probed port %d with no port between" % port)

    monkeypatch.setattr(_udp_port_probe, "_udp_port_is_taken", never)
    assert _udp_port_probe._free_port_between(50000, 50001) is None
    assert _udp_port_probe._free_port_between(65535, 49152) is None


def test_the_ports_between_are_walked_in_the_engines_order_and_the_walk_stops_at_the_first_free_one(monkeypatch):
    seen = []

    def taken_only(*ports):
        def probe(port):
            seen.append(port)
            return port in ports
        return probe

    # Across the turn: after 65535 comes 49152.
    monkeypatch.setattr(_udp_port_probe, "_udp_port_is_taken", taken_only(65535, 49152))
    assert _udp_port_probe._free_port_between(65534, 49154) == 49153
    assert seen == [65535, 49152, 49153]
    # A pair turned round (IPv6 below IPv4) finds a free port at once and does not walk the range.
    seen.clear()
    monkeypatch.setattr(_udp_port_probe, "_udp_port_is_taken", taken_only())
    assert _udp_port_probe._free_port_between(50001, 50000) == 50002
    assert seen == [50002]


class _FakeSocket:
    """A socket whose bind fails with the error it is given; ``closed`` counts the closes."""
    closed = 0
    error = None

    def __init__(self, family, kind):
        pass

    def setsockopt(self, *args):
        pass

    def bind(self, address):
        raise self.error

    def close(self):
        type(self).closed += 1


def _with_a_socket_that_fails_to_bind(monkeypatch, error):
    fake = type("Fake", (_FakeSocket,), {"closed": 0, "error": error})
    names = ("AF_INET", "AF_INET6", "SOCK_DGRAM", "IPPROTO_IPV6", "IPV6_V6ONLY")
    monkeypatch.setattr(_udp_port_probe, "socket", types.SimpleNamespace(socket=fake, **{n: getattr(socket, n) for n in names}))
    return fake


def test_an_error_that_is_not_a_port_not_available_is_raised_and_the_socket_closed(monkeypatch):
    fake = _with_a_socket_that_fails_to_bind(monkeypatch, OSError(errno.EINVAL, "invalid argument"))
    with pytest.raises(OSError) as raised:
        _udp_port_probe._udp_port_is_taken(50000)
    assert raised.value.errno == errno.EINVAL
    assert fake.closed == 1


def test_access_denied_is_a_port_not_available_as_in_the_engine(monkeypatch):
    fake = _with_a_socket_that_fails_to_bind(monkeypatch, OSError(errno.EACCES, "permission denied"))
    assert _udp_port_probe._udp_port_is_taken(50000) is True
    assert fake.closed == 1


def test_the_free_port_is_found_when_the_systems_ephemeral_allocator_stands_above_65000(monkeypatch):
    """Windows hands out ephemeral ports one after the other: in a long job the next one is above 65000, where no port has room after it."""
    real = socket.socket
    state = {"next": 65000}

    class Sequential(real):
        def bind(self, address):
            if address[1] != 0:
                return super().bind(address)
            while True:
                port = state["next"]
                state["next"] += 1
                try:
                    return super().bind((address[0], port))
                except OSError:
                    if port >= 65535:
                        raise

    monkeypatch.setattr(_free_udp_port, "socket", types.SimpleNamespace(**{**vars(socket), "socket": Sequential}))
    for room_after in (0, 1):
        port = _a_free_port(room_after=room_after)
        assert 49152 <= port and port + room_after < 65000
        assert all(_bindable(port + n) for n in range(room_after + 1))


def test_the_free_port_walks_the_whole_range_from_the_start_and_fails_only_when_no_port_is_free(monkeypatch):
    """The only free port is found wherever it lies, also when the start is after it (the walk goes back to 49152); with none free the error names the range."""
    for free in (49152, 50000, 64999):
        start = free + 1 if free < 64999 else 49152
        monkeypatch.setattr(_free_udp_port, "random", types.SimpleNamespace(randrange=lambda first, stop, start=start: start))
        monkeypatch.setattr(_free_udp_port, "_bindable", lambda port, free=free: port == free)
        assert _a_free_port() == free
    monkeypatch.setattr(_free_udp_port, "_bindable", lambda port: False)
    with pytest.raises(AssertionError, match=r"49152\.\.64999"):
        _a_free_port()
    with pytest.raises(AssertionError, match=r"1 free after it in 49152\.\.64998"):
        _a_free_port(room_after=1)

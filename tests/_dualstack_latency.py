"""The latency of the network of the dual-stack lab: which answer of which name the lab's resolvers hold back, until WHAT, and in which order they send the two types of a name.

A browser that has both families of a name and Happy Eyeballs on connects over the family whose answer reaches it first (``third_party/rust/happy-eyeballs`` ``wait_for_preferred_address``: after the HTTPS
record has failed it waits ``network.http.happy_eyeballs_resolution_delay`` for the preferred family, then the first address wins). On Windows the DNS client sends the A and the AAAA of one lookup
apart by a time that is the machine's (retail: 42-47 ms after the call, ours: 1 ms, run 49732743388). The lab therefore never leaves the order of the two answers to the machine: it orders them by EVENTS, for the names the
profile lists (the ones that have both families and are visited: ``dual.test`` and ``h3hint.test``), on every road a name is resolved by (``Profile`` is read by the lab's DNS over UDP and TCP, ``_dualstack_dns.ZoneServer``, by its
DoH, ``_dualstack_services.LabDoh``, and by the resolver of the fake proxies, which asks the lab's DNS):

* ``held`` (``A`` or ``AAAA``): the answer of that type of a name is sent to a client when the site of the lab has ACCEPTED a connection of the same client over the OTHER family (``ACCEPT``): the AAAA waits for the IPv4 connection
  of the client, the A for its IPv6 connection. The browser's own wait for the preferred family is over by then, whatever the load of the machine, so the held answer reaches Happy Eyeballs after the other one and after its timer
  without the lab ever giving a time. The question is answered at once for the other type.
* ``aaaa_first`` (no A or AAAA is held; it also holds the HTTPS answer, in the next item, with the limit that remains of what it orders): the A answer of a name is sent to a client only after an AAAA answer of the same name has been sent to the same client in the same run (``AFTER_AAAA``), so the AAAA is the first answer on the wire
  of the first lookup of the run. A later lookup of the run finds the AAAA already sent and its A does not wait: the A and the AAAA are not paired one for one, because on Linux glibc sends both of a lookup together from one socket
  and returns when it has both, while the lookup of Firefox that asks the A alone comes from another socket.
* ``doh_aaaa_first`` (no other order with it; a run whose browser resolves with the lab's DoH behind a proxy): the DoH alone orders, by ticket: the n-th A question of a listed name (in a run) is answered once n AAAA answers of the name
  were sent by the DoH in that run (``_dualstack_services.LabDoh``), so a second context is ordered like the first. The lab's DNS answers at once, because the resolver of the fake proxies asks the A and then the AAAA one after the other; the HTTPS answer is not held.
* ``https_after_answers`` (a network that holds nothing else): the HTTPS answer of a listed name that HAS an HTTPS record is sent after the answers of its address types were SENT to the client, so
  Happy Eyeballs takes its first address from the address answer in every browser. Sent first, the record's address hints would be the first address of the browser whose HTTPS question was quicker.
* ``aaaa_first`` also holds the NEGATIVE answer to the HTTPS question (type 65, the bare name or ``_<port>._https.<name>``, ``https_owner``) of such a name when the zone has no HTTPS record for it, until the site has accepted a connection of
  the same client over EITHER family (``ACCEPT``, the count of accepts of family 4 plus that of family 6 read when the question arrives). A name that has an HTTPS record in the zone (``h3hint.test``) is never held. WHY: Happy Eyeballs of
  Firefox 159 starts its 25 ms resolution delay (``network.http.happy_eyeballs_resolution_delay``) from the FIRST completed answer of any type, the HTTPS one included (``third_party/rust/happy-eyeballs/src/lib.rs``,
  ``process_output_inner`` around :1227-1252), and moves on without the timer only with the addresses, the preferred family and the HTTPS answer (``lib.rs`` :1962-1999). On Windows the system resolver hands the A and the AAAA to Happy
  Eyeballs together and only after the A is answered, so a negative HTTPS answer that arrives first starts the timer before the pair is there. While it is held until the accept, the timer starts from the A and AAAA pair: when it fires
  Happy Eyeballs has both families and tries IPv6 first, with no race against the latency of the resolver or of the lab. THE LIMIT that remains: Windows hands A and AAAA to Happy Eyeballs together, and in 20 of 20 lookups of the retail
  runs of artifact dualstack-windows-3-50559852258-1 (run 50559852258) the gap between OnARecord and OnAAAARecord was within 1 ms (the resolution of the log), so which of the two the host's DNS client completes first is not the lab's to
  order and the lab orders the questions and the HTTPS answer only.

A time is only the guard against a hold that nothing releases (``RELEASE_GUARD_SECONDS``, the ``seconds`` of the profile): when it runs out the answer is sent all the same, the record of the lab says so (``released_on`` ``guard``,
``order_guard_expired``), and the control reads a guard that ran out as a lab BLOCKED (``_dualstack_heorder.control``), never as a result of the comparison.

The event travels between two processes, the lab's DNS and the services of the sites, which share the host (on Linux they run in the same network namespace with the loopback up, on Windows on the host itself). The channel is a
folder of the file system whose path is derived from the profile file both processes are given (``Accepts``): the services append one byte to the file of the client and family of each connection they accept, and the DNS,
which read the size of that file when the question arrived, releases the answer when the size has grown. The release is by EVENT, never by a read at a pace (a pace of a few milliseconds is rounded up to the tick of the clock
of Windows, about 15.6 ms, which is longer than the 25 ms timer of Happy Eyeballs is wide): the answer that waits blocks on a ``Waiter``, a datagram socket on the loopback whose port is listed in the folder ``<profile>.waiting``;
``Accepts.record`` sends a datagram to each port listed after it has appended its byte, and the in-process events (an AAAA sent, the stop of the server) send theirs. The waiter is listed BEFORE the event is read, so an event
between the two wakes it; a wake that finds the event not yet true costs one more read. The only time in a wait is the guard, the timeout of the block.

The profile is a file in the work folder of the lab, written by the harness before each run (``write_profile``) and read by the servers at each question (``Profile``): it is the network the run is made in,
not an expectation of a test. A profile that holds nothing (``held`` None) is a network the lab says so of: its records say ``held`` 0. A server without a profile (or whose file is not there) holds nothing and its records do not
say ``held`` at all.
"""
from __future__ import annotations

import json
import os
import re
import socket
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

from _dualstack_heorder import ADDRESSES, ANSWERS, HELD_A, HELD_AAAA, HELD_FACTOR, HELD_TYPES, HTTPS_SENT, HTTPS_TYPE, held_seconds, https_owner, resolution_delay_ms  # noqa: F401  (the one place the delay and its multiple are: the control reads them too)

PROFILE_FILE = "latency.json"
#: The guard against a hold that nothing releases, in seconds: the answer goes out when it runs out, and the record says so. It decides no result: it is far above what the event takes (the connection of a browser to a site of the lab
#: after the answer it waits for), so a run in which it runs out is a lab that was blocked, and is named so.
RELEASE_GUARD_SECONDS = 10.0
#: What releases the answer of a held type (a connection of the site accepted over the other family), and what the A answer of an ``aaaa_first`` name waits for (an AAAA answer of the name sent to the same client in the same run).
ACCEPT, AFTER_AAAA = "accept", "after-aaaa"
#: What the record of a held answer says released it: the event, the guard that ran out, or the server that was stopped.
RELEASED_BY_ACCEPT, RELEASED_BY_GUARD, RELEASED_BY_STOP = "accept", "guard", "stop"
#: The record of the site of an IPv4 TLS handshake the network held (``Profile.tls_after_ipv6``), and what released it when the guard did not.
TLS_HELD, RELEASED_BY_IPV6_HANDSHAKE = "tls-held", "ipv6-handshake"
ACCEPTS_SUFFIX = ".accepts"
#: The folder (next to the profile file) where each answer that waits for an accept writes the loopback port it is woken on (``Waiter``): a file named by the port.
WAITING_SUFFIX = ".waiting"
#: The family whose accepted connection releases the held type: the AAAA waits for IPv4, the A for IPv6.
RELEASING_FAMILY = {HELD_AAAA: 4, HELD_A: 6}
#: The families whose accepted connection releases a held answer, for each type that is held: the one family of ``RELEASING_FAMILY`` for the A and the AAAA, both for the negative HTTPS answer of an ``aaaa_first`` name, which any connection of
#: its client releases.
RELEASING_FAMILIES = {HELD_AAAA: (4,), HELD_A: (6,), HTTPS_TYPE: (4, 6)}


def write_profile(path: Path, held: Optional[str], names: Sequence[str], seconds: float, aaaa_first: bool = False, doh_aaaa_first: bool = False, hold_https: bool = True, tls_after_ipv6: bool = False,
                  tls_names: Optional[Sequence[str]] = None, https_after_addresses: bool = False, https_after_answers: Sequence[str] = (), https_first: bool = False) -> None:
    """The network of the next runs: the answers of ``held`` (``A`` or ``AAAA``) of ``names`` are held until the connection of the other family is accepted, and at most ``seconds`` (the guard); ``aaaa_first`` (with ``held``
    None) sends the A of ``names`` after an AAAA of the name (at most ``seconds`` after the question). ``held`` None with no ``aaaa_first`` is the network that holds nothing (no name, no second: a server that reads it answers all at once and
    its records say ``held`` 0). ``https_after_addresses`` holds the HTTPS answer of each of ``names`` that has an HTTPS record until the A and the AAAA questions of the client arrived; ``https_after_answers`` (the
    address types, only with ``held`` None) holds it until the answers of those types of the name were sent to the client. ``https_first`` (alone, with ``held`` None) is the mirror:
    the A and the AAAA answers of each of ``names`` that has an HTTPS record are held until that record was sent to the client. The file is replaced as a whole, so a
    server never reads half of it."""
    if aaaa_first and held is not None:
        raise ValueError("a network that sends the AAAA first holds no type, not %r" % (held,))
    if doh_aaaa_first and (held is not None or aaaa_first):
        raise ValueError("a network whose DoH sends the AAAA first holds no type and has no other order, not held %r, aaaa_first %r" % (held, aaaa_first))
    if https_after_answers and (held is not None or not set(https_after_answers) <= set(HELD_TYPES)):
        raise ValueError("an HTTPS record waits for address answers only where nothing is held (a held answer waits for a connection, which may wait for the HTTPS record), not held %r, types %r" % (held, list(https_after_answers)))
    if https_first and (held is not None or aaaa_first or doh_aaaa_first or https_after_addresses or https_after_answers):
        raise ValueError("a network that sends the HTTPS record first has no other order and holds no type, not held %r, aaaa_first %r, doh_aaaa_first %r, https_after_addresses %r, https_after_answers %r"
                         % (held, aaaa_first, doh_aaaa_first, https_after_addresses, list(https_after_answers)))
    if held is None and not aaaa_first and not doh_aaaa_first and not tls_after_ipv6 and not https_after_addresses and not https_after_answers and not https_first:
        if names or seconds:
            raise ValueError("a network that holds nothing has no names and no seconds, not %r and %r" % (list(names), seconds))
    elif held is not None and held not in HELD_TYPES:
        raise ValueError("a held type is one of %s, not %r" % (", ".join(HELD_TYPES), held))
    if tls_after_ipv6 and held not in (None, HELD_AAAA):
        raise ValueError("a network holds the TLS of the IPv4 connection for the IPv6 one with the AAAA answer held or with nothing held, not held %r" % (held,))
    if tls_after_ipv6 and held is None and not tls_names:
        raise ValueError("a network that holds no answer and holds the TLS of the IPv4 connection names the names it holds it for (tls_names)")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".new")
    temporary.write_text(json.dumps({"held": held, "names": sorted(n.lower() for n in names), "seconds": seconds, "aaaa_first": aaaa_first, "doh_aaaa_first": doh_aaaa_first, "hold_https": hold_https, "tls_after_ipv6": tls_after_ipv6,
                                     **({"tls_names": sorted(n.lower() for n in tls_names)} if tls_names is not None else {}), **({"https_after_addresses": True} if https_after_addresses else {}),
                                     **({"https_after_answers": sorted(https_after_answers)} if https_after_answers else {}), **({"https_first": True} if https_first else {})}, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def write_network(path: Path, held: Optional[str], names: Sequence[str], aaaa_first: bool = False, doh_aaaa_first: bool = False, hold_https: bool = True, tls_after_ipv6: bool = False,
                  tls_names: Optional[Sequence[str]] = None, https_after_addresses: bool = False, https_after_answers: Sequence[str] = (), https_first: bool = False) -> None:
    """The network of a cell (``Cell.held``): nothing is held (``held`` None), or the answers of ``held`` of ``names`` wait for the connection of the other family; with ``aaaa_first`` (``held`` None only, else ValueError) the A of
    ``names`` is sent after an AAAA of the name; with ``doh_aaaa_first`` (alone, else ValueError) the DoH alone orders them. The seconds written are the guard (``RELEASE_GUARD_SECONDS``)."""
    if aaaa_first and held is not None:
        raise ValueError("a network that sends the AAAA first holds no type, not %r" % (held,))
    on = held is not None or aaaa_first or doh_aaaa_first or tls_after_ipv6 or https_after_addresses or bool(https_after_answers) or https_first
    write_profile(path, held, names if on else (), RELEASE_GUARD_SECONDS if on else 0.0, aaaa_first, doh_aaaa_first, hold_https, tls_after_ipv6, tls_names, https_after_addresses, https_after_answers, https_first)


class Waiter:
    """What a held answer sleeps on: a datagram socket on the loopback that the first thing to happen wakes (``wake``), and a wait that ends when it does or when the guard (``seconds``) has run out. The wait is the BLOCK of the
    system call, never a loop that reads a channel at a pace: on Windows a short wait is rounded up to the tick of the clock (about 15.6 ms), longer than what separates the A from the AAAA at Happy Eyeballs (0-16 ms) inside its 25 ms timer,
    so a release that rode on that pace let the family of a cell depend on the machine. ``directory`` (the ``.waiting`` folder of the channel of the accepts) is where the port is written, so that ``Accepts.record`` of another process
    wakes it; None: only ``wake`` of this process reaches it (an answer that waits for another answer of the same server)."""

    def __init__(self, directory: Optional[Path]) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._entry: Optional[Path] = None
        try:
            self._socket.bind(("127.0.0.1", 0))
            self.port: int = self._socket.getsockname()[1]
            if directory is not None:
                directory.mkdir(parents=True, exist_ok=True)
                self._entry = directory / str(self.port)
                self._entry.write_bytes(b"")
        except BaseException:
            self._socket.close()
            raise

    def wait(self, seconds: float) -> None:
        """Returns when something woke this waiter (a datagram arrived) or ``seconds`` have run out. It says neither: the caller reads its own event, so a wake that is not for it costs one more read, never a wrong release."""
        try:
            self._socket.settimeout(max(seconds, 0.0))
            self._socket.recv(64)
        except (socket.timeout, OSError):
            pass      # the guard ran out, or the waiter was closed under the wait

    def wake(self) -> None:
        notify(self.port)

    def close(self) -> None:
        if self._entry is not None:
            try:
                self._entry.unlink()
            except OSError:
                pass
        self._socket.close()

    def __enter__(self) -> "Waiter":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def notify(port: int) -> None:
    """One datagram to the waiter that listens on ``port`` of the loopback; a port nobody listens on any more (a waiter that was closed) is not an error."""
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sender.sendto(b".", ("127.0.0.1", port))
    except OSError:
        pass
    finally:
        sender.close()


class Accepts:
    """The channel of the connections the site accepted: a folder next to the profile file (``<profile>.accepts``) with one file for each client of the plan (``lab.client_of_source``) and family, to which the services append one
    byte for each connection they accept. ``count`` is the size of that file: a reader that wants the NEXT accept reads it when its question arrives and waits for it to grow. ``base`` None is a channel nobody can write or read."""

    def __init__(self, base: Optional[Path]) -> None:
        self.directory: Optional[Path] = None if base is None else base.with_name(base.name + ACCEPTS_SUFFIX)
        #: Where the answers that wait for the next accept are listed (``waiter``); a sibling of ``directory``, so ``count`` never counts it.
        self.waiting: Optional[Path] = None if base is None else base.with_name(base.name + WAITING_SUFFIX)

    def _file(self, client: str, family: int) -> Path:
        assert self.directory is not None
        return self.directory / ("%s-%d" % (re.sub(r"[^a-z0-9]", "_", client.lower()), family))

    def record(self, client: str, family: int) -> None:
        """One connection of ``client`` over ``family`` was accepted: one byte is appended to its file (one write in append mode, which two threads of the services do not interleave)."""
        if self.directory is None:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        with open(self._file(client, family), "ab") as handle:
            handle.write(b".")
        self._tell_the_waiting()

    def waiter(self) -> Waiter:
        """A waiter that every ``record`` (of any process that was given the same profile file) wakes. A hold makes it BEFORE it reads whether its event came, so an accept that comes between the two wakes it (the byte is written
        before the waiters are read): no accept is lost, and nothing reads the channel at a pace."""
        return Waiter(self.waiting)

    def _tell_the_waiting(self) -> None:
        if self.waiting is None:
            return
        try:
            entries = [entry.name for entry in self.waiting.iterdir()]
        except OSError:
            return      # nobody waits
        for name in entries:
            if name.isdigit():
                notify(int(name))

    def count(self, client: Optional[str], family: int) -> int:
        """How many connections of ``client`` over ``family`` were accepted (of every client of the folder when ``client`` is None: a reader that does not know whose question it answers, the DoH)."""
        if self.directory is None:
            return 0
        try:
            if client is not None:
                return self._file(client, family).stat().st_size
            return sum(entry.stat().st_size for entry in self.directory.iterdir() if entry.name.endswith("-%d" % family))
        except OSError:
            return 0      # no file yet is no connection accepted


class Profile:
    """The profile a server reads: ``delay_of(name, type)`` is the guard in seconds of the held answer of that question (0 for any other), ``release_of(name, type)`` what that answer waits for."""

    def __init__(self, path: Optional[Path]) -> None:
        self.path = path
        self._key: Optional[Tuple[int, int]] = None
        self._value: Dict[str, Any] = {}
        #: The connections the site accepted, as the services write them and the lab's DNS reads them (the same folder: the path is derived from the profile file both are given).
        self.accepts = Accepts(path)

    def _read(self) -> Dict[str, Any]:
        if self.path is None:
            return {}
        try:
            stat = self.path.stat()
        except OSError:
            self._key, self._value = None, {}
            return {}
        key = (stat.st_mtime_ns, stat.st_size)
        if key != self._key:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return self._value      # a file that cannot be read now is read again at the next question: the last good profile stands
            self._key, self._value = key, value if isinstance(value, dict) else {}
        return self._value

    def generation(self) -> Optional[Tuple[int, int]]:
        """The key of the file of the profile as the last read saw it, ``(st_mtime_ns, st_size)``, None when there is no file: it changes with every write of the profile, which the harness makes before each run, so it names the network of
        ONE run. A count that an order keeps (``_dualstack_dns.ZoneServer``, ``_dualstack_services.LabDoh``) is kept under it: the questions of a run that was left behind never count for the next."""
        self._read()
        return self._key

    def _listed(self, name: str) -> bool:
        return name.lower().rstrip(".") in self._read().get("names", ())

    def aaaa_first(self, name: str) -> bool:
        """Whether the network sends the A answer of ``name`` only after an AAAA answer of the name was sent in the run."""
        return bool(self._read().get("aaaa_first")) and self._listed(name)

    def tls_after_ipv6(self, name: str) -> bool:
        """Whether the site of ``name`` holds the TLS handshake of an IPv4 connection of a client until it completed one over IPv6 with the same client in the same run."""
        value = self._read()
        if not value.get("tls_after_ipv6"):
            return False
        only = value.get("tls_names")      # the names the TLS is held for, when they are not all those of the network
        return self._listed(name) if only is None else name.lower().rstrip(".") in only

    def guard(self) -> float:
        """The guard in seconds of what the network orders: the ``seconds`` of the profile (0 when it has none)."""
        seconds = self._read().get("seconds", 0.0)
        return float(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else 0.0

    def doh_aaaa_first(self, name: str) -> bool:
        """Whether the network's DoH alone sends the n-th A answer of ``name`` only after n AAAA answers of the name (``release_of`` and ``guard_of`` say nothing of it)."""
        return bool(self._read().get("doh_aaaa_first")) and self._listed(name)

    def doh_guard(self) -> float:
        """The guard in seconds of an A the DoH orders (``doh_aaaa_first``): the ``seconds`` of the profile."""
        seconds = self._read().get("seconds", 0.0)
        return float(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else 0.0

    def https_after_addresses(self, name: str) -> bool:
        """Whether the network holds the HTTPS answer of ``name`` (either form, ``https_owner``), a name that has an HTTPS record, until the A and the AAAA questions of the client arrived."""
        return bool(self._read().get("https_after_addresses")) and self._listed(https_owner(name))

    def answers_before_https(self, name: str) -> Tuple[str, ...]:
        """The address types whose answers the network sends before the HTTPS answer of ``name`` (either form, ``https_owner``), a name that has an HTTPS record; () when it orders none."""
        types = self._read().get("https_after_answers")
        return tuple(types) if isinstance(types, list) and self._listed(https_owner(name)) else ()

    def https_first(self, name: str) -> bool:
        """Whether the network sends the A and the AAAA answers of ``name``, a name that has an HTTPS record, after that record."""
        return bool(self._read().get("https_first")) and self._listed(name)

    def release_of(self, name: str, qtype: str, has_https: bool = True) -> Optional[str]:
        """What the answer to the question waits for: ``ACCEPT`` (the held type of a listed name, and the negative HTTPS answer of a listed name of a network that sends the AAAA first: ``has_https`` False says the zone has no HTTPS record for
        the name, which only the server that holds the zone knows, so a caller that does not say it never holds the HTTPS answer), ``AFTER_AAAA`` (the A of a listed name of a network that sends the AAAA first), ``ADDRESSES`` (the HTTPS answer of a listed name that HAS an HTTPS record, in a network that says ``https_after_addresses``), ``ANSWERS`` (the same answer in a network that says ``https_after_answers``, which wins), None (it is sent at once).

        ``ADDRESSES`` is released by the arrival of the A and of the AAAA question, never by a time: the resolution delay starts from the first completed answer, so an HTTPS record answered before the lab saw the address questions
        would start the timer with no address on its way.

        ``ANSWERS`` is released by the SENDING of the address answers (``_dualstack_dns``), in a network that holds nothing: with a long wait for the preferred address an HTTPS record that reaches Happy Eyeballs before the
        addresses gives it an address by its hint and the preferred family, and the first connection comes from the hint in one browser and from the address answer in the other by chance.

        The hold of the HTTPS answer is the one that keeps the resolution delay of Happy Eyeballs of Firefox 159 from starting at the HTTPS answer (``third_party/rust/happy-eyeballs/src/lib.rs`` ``process_output_inner`` :1227-1252: the
        delay of ``network.http.happy_eyeballs_resolution_delay`` starts from the FIRST completed answer of any type, and it moves on without the timer only with the addresses, the preferred family and the HTTPS answer, :1962-1999).
        It is released by an accept of the client over either family, never by a time. THE LIMIT that remains: Windows hands A and AAAA to Happy Eyeballs together (in 20 of 20 lookups of the retail runs of artifact
        dualstack-windows-3-50559852258-1 (run 50559852258) the gap between OnARecord and OnAAAARecord was within 1 ms, the resolution of the log), so while the HTTPS answer is held the timer starts from that pair, and when it fires
        Happy Eyeballs has both families and tries IPv6 first; which of the two the host completes first is not ordered by the lab."""
        if qtype == HTTPS_TYPE:
            if has_https and self.answers_before_https(name):
                return ANSWERS
            if has_https and self.https_after_addresses(name):
                return ADDRESSES
            return ACCEPT if not has_https and self._read().get("hold_https", True) and self.aaaa_first(https_owner(name)) else None
        if qtype in HELD_TYPES and has_https and self.https_first(name):
            return HTTPS_SENT
        profile = self._read()
        if profile.get("held") == qtype and self._listed(name):
            return ACCEPT
        if qtype == HELD_A and self.aaaa_first(name):
            return AFTER_AAAA
        return None

    def guard_of(self, name: str, qtype: str, has_https: bool = True) -> float:
        """The guard of the answer to the question, in seconds: how long it waits at most for its event (0 when it waits for none)."""
        if self.release_of(name, qtype, has_https) is None:
            return 0.0
        seconds = self._read().get("seconds", 0.0)
        return float(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else 0.0

    def delay_of(self, name: str, qtype: str, has_https: bool = True) -> float:
        """The guard in seconds of a HELD answer (the one a record says it ``held``), 0 for any other, the A of an ``aaaa_first`` name included: that one is ordered, not held."""
        return self.guard_of(name, qtype, has_https) if self.release_of(name, qtype, has_https) == ACCEPT else 0.0

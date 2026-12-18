"""The latency of the network of the dual-stack lab: which answer of which name the lab's resolvers hold back, and for how long.

A browser that has both families of a name and Happy Eyeballs on connects over the family whose answer reaches it first (``third_party/rust/happy-eyeballs`` ``wait_for_preferred_address``: after the HTTPS
record has failed it waits ``network.http.happy_eyeballs_resolution_delay`` for the preferred family, then the first address wins). On Windows the DNS client sends the A and the AAAA of one lookup
apart by a time that is the machine's (retail: 42-47 ms after the call, ours: 1 ms, run 49732743388). The network of a cell holds nothing: both answers come back at once, and the browser reads the AAAA within the wait of Happy
Eyeballs after the A or before it, as ``he.control`` reads. The twin network gives both browsers the same facts the other way round: for the names the profile lists (the ones that have both families and are visited: ``dual.test``
and ``h3hint.test``) the answer of ONE type (``held``) comes back ``held_seconds()`` after its question, the other at once. Every road a name is resolved by uses the same profile (``Profile.delay_of``): the lab's DNS over
UDP and TCP (``_dualstack_dns.ZoneServer``), its DoH (``_dualstack_services.LabDoh``), and the resolver of the fake proxies, which asks the lab's DNS.

The delay is a multiple of what the held answer must outlast: ``HELD_FACTOR`` times ``wait_ms()`` (the time from the prefetch of the channel to the attempt of Happy Eyeballs, ``G_MAX_MS`` at most, and
``network.http.happy_eyeballs_resolution_delay``, whose value is read from ``ci/firefox-happy-eyeballs-delay.json``: ``scripts/extract_happy_eyeballs_delay.py`` writes it from the list of preferences of the retail tag).

The profile is a file in the work folder of the lab, written by the harness before each run (``write_profile``) and read by the servers at each question (``Profile``): it is the network the run is made in,
not an expectation of a test. A profile that holds nothing (``held`` None) is a network the lab says so of: its records say ``held`` 0. A server without a profile (or whose file is not there) holds nothing and its records do not
say ``held`` at all.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

from _dualstack_heorder import HELD_A, HELD_AAAA, HELD_FACTOR, HELD_TYPES, held_seconds, resolution_delay_ms  # noqa: F401  (the one place the delay and its multiple are: the control reads them too)

PROFILE_FILE = "latency.json"


def write_profile(path: Path, held: Optional[str], names: Sequence[str], seconds: float) -> None:
    """The network of the next runs: the answers of ``held`` (``A`` or ``AAAA``) of ``names`` are held ``seconds``; ``held`` None is the network that holds nothing (no name, no second: a server that reads it answers all at once and
    its records say ``held`` 0). The file is replaced as a whole, so a server never reads half of it."""
    if held is None:
        if names or seconds:
            raise ValueError("a network that holds nothing has no names and no seconds, not %r and %r" % (list(names), seconds))
    elif held not in HELD_TYPES:
        raise ValueError("a held type is one of %s, not %r" % (", ".join(HELD_TYPES), held))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".new")
    temporary.write_text(json.dumps({"held": held, "names": sorted(n.lower() for n in names), "seconds": seconds}, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def write_network(path: Path, held: Optional[str], names: Sequence[str]) -> None:
    """The network of a cell (``Cell.held``): nothing is held (``held`` None), or the answers of ``held`` of ``names`` are held ``held_seconds()``."""
    write_profile(path, held, names if held is not None else (), held_seconds() if held is not None else 0.0)


class Profile:
    """The profile a server reads: ``delay_of(name, type)`` is the seconds to hold the answer of that question (0 for any other)."""

    def __init__(self, path: Optional[Path]) -> None:
        self.path = path
        self._key: Optional[Tuple[int, int]] = None
        self._value: Dict[str, Any] = {}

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

    def delay_of(self, name: str, qtype: str) -> float:
        profile = self._read()
        if profile.get("held") != qtype or name.lower().rstrip(".") not in profile.get("names", ()):
            return 0.0
        seconds = profile.get("seconds", 0.0)
        return float(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else 0.0

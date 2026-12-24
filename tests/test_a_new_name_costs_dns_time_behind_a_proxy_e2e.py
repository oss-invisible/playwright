"""E2E: the time a browser spends resolving a name it has never seen is DNS time for the page, behind an HTTP, an HTTPS and a SOCKS5 proxy as on retail.

What a page reads. Resource Timing of a fetch to a new name gives three numbers: ``gap`` (``domainLookupStart - startTime``, what passed before the DNS phase began),
``dns`` (``domainLookupEnd - domainLookupStart``) and ``connect`` (``connectEnd - connectStart``). On retail Firefox 159 connected directly the time of the resolution is
the DNS phase: ``dns`` is the time the answer took and ``gap`` is small. A browser that spends that time before ``domainLookupStart`` instead (the transaction is
held while the name is resolved, and the phase is marked afterwards) shows ``dns`` about 0 and a ``gap`` as long as the resolution: a page reads that as a browser that
never resolved the name.

The stimulus. ``FakeDoh`` holds every answer for the names of the test's zone by ``DELAY_S``, a named delay and not a wait: the resolution of a new name takes that long on
every browser of the test, so the verdict reads where that time falls, and no load of the machine can move it into or out of the DNS phase. The test needs no fixed pause:
what it waits for is the end of a fetch, with a deadline.

The arms here, one lab, loopback only (the lab proxies refuse every address outside it, the names resolve at the FakeDoh and nowhere else, the machine's network and hosts file
are not touched):

* retail Firefox 159 connected directly, DNS over HTTPS (TRR mode 3) to the same FakeDoh: the reference, the model of a user at the exit (``dualstack_known_differences.json``);
* ours behind the lab HTTP proxy, ours behind the lab HTTPS proxy, ours behind the lab SOCKS5 proxy, each launched as the product launches it: the proxy goes to the core, the DoH
  provider and its bootstrap address are the FakeDoh's. The engine has two SOCKS5 roads, chosen from the exit the core measured for the proxy (``invisible_core._exit.Exit.forms``, carried to the engine by
  the first command of the launch): the ADDRESS road (forms ``accepted``: the proxy answered the exit echoes and tunnels addresses; the engine resolves the name with its DoH through the proxy and the
  CONNECT carries the address, SOCKS5 ATYP 1) and the NAME road (forms ``unmeasured``: the CONNECT carries the name, ATYP 3). The ``socks5`` case of the parametrized test runs the address road, the
  common one in production, and the proxy's record of every CONNECT to the site must say so (else it is a failure of the lab); the name road is the test described in "The name road" below;
* ours behind the lab SOCKS5 proxy on the name road (the arm ``socks5-name``): a proxy that declared no exit and answers no exit echo, so the core measures nothing through it and every form of its exit is ``unmeasured``.

The DoH of the lab answers like a real one where it matters here. The HTTPS-record question of the connectivity check (``cloudflare-dns.com``) gets a record (``1 . alpn=h3,h2``), as it does on a real
network: with the NXDOMAIN of a bare lab the browser marks ``DNS_HTTPS`` as not available, and ``canUseHTTPSRRonNetwork`` then stops the HTTPS-record lookup of every channel when the global TRR mode is
not 2 or 3 (ours: global mode 0, the engine applies mode 3 per proxy), so the speculative connection that waits for that record never opens and the case below is not the one a user lives. Every
visit of retail and every visit behind SOCKS5 also checks that the FakeDoh received the type 65 question ``_<port>._https.<name>`` of its name: a visit that never asked it did not run the path the
verdict is about. Behind an HTTP or an HTTPS proxy the channel asks no HTTPS record for a tunnel (``httpsRRAllowed`` in ``nsHttpChannel.cpp`` needs no CONNECT and the DNS strategy of the origin),
so there the question is not required.

The verdict. Each visit of each arm is judged alone and must give one of the two outcomes that ``nsHttpChannel::OnStopRequest`` (``netwerk/protocol/http/nsHttpChannel.cpp:10426-10434``) allows. The channel copies
the start and the end of its DNS prefetch into the timings of the transaction only when the timings of the prefetch are valid, ``requestStart`` and ``connectStart`` are set, and the prefetch ended no later than
``connectStart``; otherwise the page reads the times of the connection. Which of the two a visit gets is a race between threads of Firefox (the prefetch against the connection that starts at the same time), and
retail itself loses it in some visits: measured on retail Firefox 159, the copy in 7 of 8 visits, one visit stalled by its own main thread. So a visit gives either (1) the prefetch's times, ``dns >= DELAY_MS - 1``
(the browser clamps these timings to one millisecond) and ``gap < DELAY_MS``, or (2) the connection's times, ``gap + dns >= DELAY_MS - 1`` and ``dns < DELAY_MS - 1``: the DNS phase of the connection is the part of the
lookup that was left when the socket asked for the name, from none of it to all of it but a millisecond, and the rest is in the gap (the socket stamps RESOLVING_HOST and RESOLVED_HOST, ``netwerk/base/nsSocketTransport2.cpp:1084``
and ``:2159``; ``nsHttpTransaction::OnTransportStatus`` writes them as ``domainLookupStart`` and ``domainLookupEnd`` only while ``requestStart`` is null, ``netwerk/protocol/http/nsHttpTransaction.cpp:691-695``; and a lookup of a name
that is already being resolved is appended to the record in flight, ``netwerk/dns/nsHostResolver.cpp:669-675``). A third outcome has a name of its own, (3) the lookup started late and ran whole: ``dns >= DELAY_MS - 1`` with ``gap >= DELAY_MS``. Retail gives it when something delays the start of its lookup (published-gate 50315334890, job 155205635419, retail connected directly, visit 5 of 8: gap 74 ms, dns 60 ms, the other seven the prefetch's times), so it is an outcome of every retail arm and of ours with no proxy (``LATE_TIMES``); behind a proxy of the session the same numbers are the serialized times (below). What is left, ``gap + dns < DELAY_MS - 1`` (the held time is nowhere), is a finding in every arm, printed with the numbers of the visit and the conditions. A visit behind a proxy must also show a tunnel of its own to the site (the record of the
proxy says whether it came on a new connection to the proxy or on the one that was open). At least one of the ``VISITS`` visits of an arm must give the prefetch's times, else it is a finding that names the count
(0 of 8). The code that held the transaction behind a proxy while it resolved the name never gives them, because the prefetch is refused behind a proxy, and that is what keeps the test red on it. No
median decides anything (it is printed), no wait is made for the startup cache of the profile, and no visit is skipped: the second name of a browser, fetched with the page open and the first connections to the proxy
already made, is a visit like the others. Retail follows the same criterion as the control of the lab: every visit gives one of the two outcomes or the lookup that started late, and at least one gives the prefetch's times, or the lab is broken and
nothing is said about ours (``BrokenControl``, a lab failure, with every retail visit in the message); the report prints, for retail and for ours, how many visits gave each outcome and the outcome of each visit.

The third outcome behind a proxy. Behind a proxy of the session (``http``, ``https`` or ``socks5``) the channel starts the lookup of the origin in ``BeginConnect`` (``nsHttpChannel.cpp:8491``, which calls ``MaybeStartDNSPrefetch``, :8530), with the ORIGIN
strategy that the hook of ``ComputeProxyDNSStrategy`` gives (``nsHttpChannel.cpp:8107-8108``), and ``BeginConnect`` runs after the steps of the channel on the main thread (the IPC from the content, ``ResolveProxy`` with the filter of Juggler,
``OnProxyAvailable``); the transaction held in the connection manager writes no DNS time of its own (``netwerk/test/gtest/TestStealthConnectTarget.cpp:1565``). Retail connected directly takes the fast path when the proxy service is effectively direct
(``IsEffectivelyDirect``): the channel starts the prefetch when it opens (``nsHttpChannel.cpp:8065-8067``), and it runs beside those steps, so a delay of the steps lands in the gap with ``dns`` 0 (an outcome allowed above); retail starts its lookup late, and then runs it whole, only when something delays the start of the lookup itself (the lookup that started late, above). Ours puts the delay and then the whole lookup one after the other by construction, whenever those steps are slow, because ``BeginConnect``, where the lookup starts, runs after ``ResolveProxy``: ``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS``, named the serialized times in the ``http``, the ``https`` and the ``socks5`` arms. open defect, not a declared difference: no stimulus in the lab makes ``ResolveProxy`` slow without changing the product path; the test of 76 closes it, red on the old code. What happens: behind a proxy of the session the lookup of the origin starts in ``BeginConnect``, after the proxy of the request is resolved (``ResolveProxy``, ``OnProxyAvailable``), for http, https and socks5, where retail connected directly starts it when the channel opens, so a slow resolution of the proxy (the first request, the filter of the proxy on the principal of the parent) comes before the whole lookup.
For ``retail``, the retail arm with no proxy and the arm of ours with no proxy the same numbers are the lookup that started late. The held time that is nowhere (``gap + dns < DELAY_MS - 1``)
is red for every arm, and so is the rule of the arm (at least one of the ``VISITS`` visits gives the prefetch's times: neither the serialized times nor the lookup that started late count for it). The report prints "the serialized times (open defect, closes in 76)"
for each visit that gives them. Why this is an open defect and not a declared difference: the serialized times appear only when the steps of the channel are slow, and no stimulus in the lab makes them slow without changing the product path, so no test of this file turns red when the defect goes away; the serialized times are taken out with the correction of
the engine of 76 (the lookup of the origin behind such a proxy starts when the channel opens, beside the resolution of the proxy, as ``MaybeStartDNSPrefetch`` does on the fast path, ``nsHttpChannel.cpp:8067``), which brings its own test, red on the old code (a delay imposed before the transaction).

The SOCKS5 hold. A visit behind a SOCKS5 proxy must make exactly one tunnel to the site: the connection the channel opens speculatively waits for the lookup, and the transaction goes out on it. The lab proxy holds that CONNECT by
``HOLD_MS`` before its SOCKS5 reply (``LabProxy.hold_first_accepted`` with ``of=1``, armed for one visit and disarmed after it). The record of the held CONNECT is written before its hold and carries ``hold_ms`` from then on, and the
records of the visit are counted only after the event that it is written (``wait_for_both_connects_recorded``, bound by a guard). The hold is the stimulus of the lab (a connection that is slow on purpose). The source of the count is
retail Firefox 159 behind the same SOCKS5 proxy, which runs in the same run, under the same hold, before ours (``retail_behind_socks5``): every visit of retail shows one tunnel and one held CONNECT, else it is a
``BrokenControl`` (measured: study probe run 51498755525, one connection and one CONNECT in 8 visits of 8, direct and behind SOCKS5). A second tunnel of ours is red, with the tunnel counts of both; a visit of ours with none,
or with no held CONNECT, ran another case and is a lab failure, never a pass.

The name road. NAME_ROAD_DIFFERENCE: declared difference, closes with the correction of the DNS phase on the name road in the next engine: behind a SOCKS5 proxy whose road is not measured the name goes to the proxy and the transaction is held for the engine's own lookup, so in some visits the page reads a DNS phase of almost zero attached to connectStart (dns <= 1 and gap + dns < DELAY_MS - 1), where retail Firefox 159 connected directly reads the resolution as DNS time. stock-test: tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py::test_a_new_name_given_by_name_to_a_socks5_proxy_reads_the_declared_difference_of_the_dns_phase.
That difference is intermittent (measured on Windows, candidate run 50425391584: 2 visits of 8 read gap 0.0, dns 0.0, connect about 257 ms, the other six the prefetch's times), so the test of that arm has the same lab and the same control of retail as the others and judges EVERY visit alone: each gives one of the admitted outcomes, the prefetch's times, the connection's times, the serialized times (``SERIAL_TIMES``, as every arm behind a proxy of the session) or the numbers above (``NAME_ROAD_TIMES``, admitted only in this arm), and any other result is red. It is red also when no visit gives the prefetch's times, when a visit shows no tunnel of its own, or when a CONNECT to the site carries an address (the lab did not run the name road: a failure of the lab). It is never red because no visit shows the numbers above: a count of visits that must show an intermittent result would be a random red. The count k of N is only printed. When the correction of the DNS phase on the name road is in the engine, this case is narrowed to the two outcomes of retail (the prefetch's times and the connection's times) and ``NAME_ROAD_TIMES`` is taken out. On the address road (the ``socks5`` case) those numbers are not admitted.

The fifth arm, ours launched with NO proxy, is in ``test_a_new_name_costs_dns_time_with_no_proxy_linux_e2e.py``: with no proxy a browser resolves every lookup with the resolver of the machine, whatever the global TRR
mode (``netwerk/dns/StealthSessionResolver.h:26,35``, "the context has none: TRR disabled, the native resolver, as in retail"), so the FakeDoh cannot hold its answers; that file holds them in a resolver of the
lab that ``/etc/resolv.conf`` is pointed at, on Linux only (Windows has no way to delay its system resolver without changing the machine), and judges ours against retail given no TRR pref, in the same conditions,
visit by visit. It uses ``_visits``, ``_arm``, ``_missing`` and ``_report`` of this file.

Every visit fetches ``https://<a new random label>.<zone>:<port>/`` from a lab server whose certificate the profile trusts through the lab CA, so no name was ever resolved
before by that browser, and the name is a new one in the FakeDoh's zone for every visit.

A fetch on a connection already used. A second test makes pairs of fetches of one new name in SEQUENCE (``_proxy_lab.sequential_pair``): the first fetch ends, then the second one to the same host starts, to an h2 site of the lab
with one certificate per name (so no connection of an earlier name can be coalesced onto the new one). The second goes out on the connection the first opened, in both browsers: it is the fetch on a connection that had already carried
a stream (``used``) and finds the name resolved and the connection open; the first is the one that opened the connection (``other``). The source is ``nsHttpChannel::OnStopRequest`` (``netwerk/protocol/http/nsHttpChannel.cpp:10426-10434``):
the channel copies the start and the end of its DNS prefetch into the timings of the transaction only when the timings of the prefetch are valid, ``requestStart`` and ``connectStart`` are set, and the prefetch
ended no later than ``connectStart``. So the ``used`` fetch, which reuses a connection and gets no ``connectStart``, is never given the times of the prefetch: on retail it reads ``dns`` 0 and ``connect`` 0 in
every pair, which is deterministic, and ours is compared with retail pair by pair (same index) on the zero and non-zero pattern of both. The ``other`` fetch has the outcomes of a visit: (1) the times
of the prefetch (it ended by ``connectStart``): ``dns >= DELAY_MS - 1`` and ``gap < DELAY_MS``; (2) the times of the connection: ``gap + dns >= DELAY_MS - 1`` and ``dns < DELAY_MS - 1`` (the part of the lookup that was left when the socket asked
is the DNS phase and the rest is in the gap, see "The verdict"); (3) the lookup that started late, ``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS`` (the serialized times behind a proxy of the session).
Which of the first two it gets is a race between threads in Firefox (the prefetch against the connection that starts at the same time), so retail itself changes from pair to pair (measured on retail, one run, three
pairs: ``dns`` of the other fetch 0, 65, 0, with a gap of 77, 1, 118 ms): the ``other`` fetch is never compared index by index with retail. Rules: (1) the control (``BrokenControl`` otherwise): on retail the
``used`` fetch never reads ``dns > 0`` with ``connect == 0``, and the ``other`` fetch gives one of the outcomes of retail in every pair (the held time that is nowhere, on retail, means the lab or the rule is wrong, so nothing is said
about ours); (2) the verdict on ours: the ``used`` fetch has, pair by pair, the same zero and non-zero pattern as retail for ``dns`` and for ``connect`` (``(ours > 0) == (retail > 0)``), and the ``other`` fetch
gives one of the outcomes of its arm in every pair; the held time that is nowhere is a finding. No value is asked of retail that retail was not measured to read.

Two fetches started together. One round per arm of two fetches of one new name started in one task (``_proxy_lab.pair``, the second connection of the site held until the first has answered) says on how many connections of the site
the two came (the distinct ``conn`` of their two streams). Retail connected directly: one. Ours behind an HTTP or an HTTPS proxy: two, in every pair of every run so far. known difference, closes in 76: two fetches started together behind an HTTP or an HTTPS proxy come on two connections. stock-test: tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py::test_a_fetch_on_a_connection_already_used_reads_no_dns_time_behind_a_proxy.
Retail must show 1, else it is a ``BrokenControl``; ours must show 2, and any other number of ours is red with the connections used in the message: when it is 1 the point is closed and its declaration is taken out of the test.
A round in which the site did not record one stream for each of the two fetches is a failure of the lab.
"""
from __future__ import annotations

import statistics
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_cells as cells
from _stock_twin import BrokenControl

import _dualstack_proxies as dsp
import _proxy_lab as lab_of
from _doh_servers import QTYPE_HTTPS
from _proxy_lab import KINDS, Lab, ours_page, retail_page, visit

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The delay every answer of the zone is held, a stimulus the FakeDoh makes (``delay_names``).
DELAY_MS = 60
DELAY_S = DELAY_MS / 1000.0
#: Visits to a new name in one browser: every one is judged alone (the median is only printed). Eight, because retail loses the copy of the prefetch's times in some visits (the race of ``nsHttpChannel.cpp:10426-10434``) and at least one visit must give them.
VISITS = 8
#: The time the SOCKS5 lab proxy holds the connection it accepted first, once the second CONNECT to the site has arrived: the stimulus of the lab, never a wait.
HOLD_MS = 40
#: Pairs of fetches of one new name in one browser, for the fetch on a connection already used.
PAIRS = 3
#: What the round of two fetches started together says of the connections of the site, by arm: retail connected directly came on one, ours behind an HTTP or an HTTPS proxy on two. It is the sentence of the module docstring.
#: stock-test: tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py::test_a_fetch_on_a_connection_already_used_reads_no_dns_time_behind_a_proxy
PARALLEL_DIFFERENCE = "known difference, closes in 76: two fetches started together behind an HTTP or an HTTPS proxy come on two connections"
PARALLEL_CONNECTIONS = {"retail": 1, "ours": 2}
#: The serialized times, the name of the third outcome (``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS``) behind a proxy of the session (http, https, socks5), where ours gives it by construction; every other arm gives the same numbers as ``LATE_TIMES`` (it is the sentence of the module docstring, "The third outcome behind a proxy"). It is an open defect, not a declared difference: no test turns red when it goes away.
SERIAL_DIFFERENCE = "open defect, not a declared difference: no stimulus in the lab makes ResolveProxy slow without changing the product path; the test of 76 closes it, red on the old code. What happens: behind a proxy of the session the lookup of the origin starts in BeginConnect, after the proxy of the request is resolved (ResolveProxy, OnProxyAvailable), for http, https and socks5, where retail connected directly starts it when the channel opens, so a slow resolution of the proxy comes before the whole lookup. Retail gives the same numbers only when something delays the start of its lookup (published-gate 50315334890, retail_direct, visit 5: gap 74 ms, dns 60 ms, the lookup that started late); ours behind a proxy gives them by construction, because BeginConnect, where the lookup starts, runs after ResolveProxy"
SERIAL_KINDS = ("http", "https", "socks5")
#: The arm of ours behind the lab SOCKS5 proxy on the name road (a proxy that declared no exit: the echoes are refused, forms ``unmeasured``): the third outcome is the serialized times there as in the arms of ``SERIAL_KINDS``, which is a tuple that another test of the lab pins, so the name has its own rule (``_in_series``).
NAME_ROAD_ARM = "socks5-name"
#: What the arm ``NAME_ROAD_ARM`` admits besides the outcomes of every arm, the sentence of the module docstring ("The name road"): the open defect that the next engine corrects. It is intermittent (2 visits of 8 on Windows, candidate run 50425391584), so the test admits it in every visit and never requires it; the count of visits that show it is only printed.
#: stock-test: tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py::test_a_new_name_given_by_name_to_a_socks5_proxy_reads_the_declared_difference_of_the_dns_phase
NAME_ROAD_DIFFERENCE = ("declared difference, closes with the correction of the DNS phase on the name road in the next engine: behind a SOCKS5 proxy whose road is not measured the name goes to the proxy and the transaction is held for the engine's own lookup, "
                        "so in some visits the page reads a DNS phase of almost zero attached to connectStart (dns <= 1 and gap + dns < DELAY_MS - 1), where retail Firefox 159 connected directly reads the resolution as DNS time")
#: What the CONNECT to the site carries on each SOCKS5 road (``_dualstack_proxies``: ATYP 1 and 4 an address, 3 the name).
ADDRESS_ATYPS = (dsp.ATYP_V4, dsp.ATYP_V6)
NAME_ATYPS = (dsp.ATYP_NAME,)


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("dns-timing"), DELAY_S)
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    """The files of a profile that trusts the CA of the lab (``Lab.trust_model``, made once by the retail browser) and copied into the profile of every launch of ours."""
    return lab.trust_model()


# ------------------------------------------------------------------------------------------------------- what an arm reads
def _visits(lab: Lab, evaluate: Any, pause: Any, proxy: Optional[lab_of.LabProxy] = None, hold: bool = False, trap: Any = None) -> List[Dict[str, Any]]:
    """``VISITS`` fetches of new names in the one browser; a fetch that fails is a failure of the lab, with what the page said and what the proxy recorded. ``asked`` says whether the type 65 question of the
    name reached the resolver the browser asks: the FakeDoh, or, with ``trap`` (the arm resolves with the resolver of the machine), the resolver trap. With ``hold`` the proxy holds the
    CONNECT that asks for the site, during that visit only; the records of the proxy are counted after the event that the record of the held CONNECT is written
    (``wait_for_both_connects_recorded``, bound by its guard), never at the moment the page says the fetch ended."""
    out = []
    for _ in range(VISITS):
        first_record = len(proxy.records) if proxy is not None else 0
        if hold:
            proxy.hold_first_accepted(lab.site_port, HOLD_MS / 1000, of=1)
        try:
            reading = visit(lab, evaluate, pause, proxy=proxy)
            if hold:
                proxy.wait_for_both_connects_recorded()        # False (the guard ended) leaves no held CONNECT in the count below: a lab failure there
        finally:
            if hold:
                proxy.disarm_hold()
        if "error" in reading:
            pytest.fail("the fetch of %s failed: %s (the proxy recorded: %s)" % (reading["url"], reading["error"], lab_of.seen_by_the_proxy(lab, reading["url"])), pytrace=False)
        tunnels = [r for r in (proxy.records[first_record:] if proxy is not None else []) if r.get("command") == "CONNECT" and r.get("port") == lab.site_port and r.get("outcome") == dsp.OK]
        out.append(dict(reading["timing"], url=reading["url"], tunnels=reading["tunnels"], connections=reading["connections"], hold=hold,
                        question="_%d._https.%s" % (lab.site_port, lab_of.host_of(reading["url"])),
                        asked=bool(trap.asked("_%d._https.%s" % (lab.site_port, lab_of.host_of(reading["url"])), QTYPE_HTTPS)) if trap is not None else lab_of.asked_the_https_record(lab, reading["url"]),
                        held=[r for r in tunnels if "hold_ms" in r]))
    return out


#: The two outcomes of a fetch that opens a connection, which every visit is judged by and the fetch that opened the connection of a pair too (``nsHttpChannel.cpp:10426-10434``, ``nsHttpChannel::OnStopRequest``).
PREFETCH_TIMES = "the prefetch's times"
CONNECTION_TIMES = "the connection's times"
#: The third outcome in the arms of ``SERIAL_KINDS`` (``SERIAL_DIFFERENCE``): a delay before the lookup by construction (``BeginConnect`` after ``ResolveProxy``), then the whole lookup.
SERIAL_TIMES = "the serialized times (open defect, closes in 76)"
#: The third outcome in every other arm (``retail``, ``retail_direct``, ``direct``): the lookup started late (``gap >= DELAY_MS``) and ran whole (``dns >= DELAY_MS - 1``). Its source is retail: published-gate 50315334890, job 155205635419 (wrapper.e2e.doh_native-linux-x86_64), retail connected directly, visit 5 of 8, gap 74 ms, dns 60 ms, connect 5 ms, the other seven the prefetch's times.
LATE_TIMES = "the lookup started late and ran whole"
#: The fourth outcome, admitted ONLY in the arm ``NAME_ROAD_ARM`` (``NAME_ROAD_DIFFERENCE``): a DNS phase of almost zero attached to connectStart, ``dns <= 1`` (one tick of the clamp) and ``gap + dns < DELAY_MS - 1``. When the correction of the DNS phase on the name road is in the engine this outcome is taken out of ``_other_outcome`` and the arm is narrowed to the two outcomes of retail.
NAME_ROAD_TIMES = "the numbers of the name road (a DNS phase of almost zero attached to connectStart)"


def _in_series(kind: str) -> bool:
    """Whether the third outcome of the arm ``kind`` is the serialized times: the arms of ``SERIAL_KINDS`` and the arm of the name road."""
    return kind in SERIAL_KINDS or kind == NAME_ROAD_ARM


def _is_the_name_road_numbers(fetch: Dict[str, Any]) -> bool:
    """Whether the fetch reads a DNS phase of almost zero attached to connectStart (``NAME_ROAD_TIMES``): ``dns <= 1`` and the held time nowhere, ``gap + dns < DELAY_MS - 1``."""
    return fetch["dns"] <= 1 and fetch["gap"] + fetch["dns"] < DELAY_MS - 1


def _third_name(kind: str) -> str:
    """The name of the third outcome in a message of the arm ``kind``: the serialized times behind a proxy of the session (``SERIAL_KINDS``), the times of a lookup that started late in every other arm."""
    return "the serialized times" if _in_series(kind) else "the times of a lookup that started late"


def _other_outcome(fetch: Dict[str, Any], kind: str) -> Optional[str]:
    """The outcome of the fetch that opened the connection in the arm ``kind`` (``retail``, ``retail_direct``, ``http``, ``https``, ``socks5`` or ``direct``): the times of the DNS prefetch (``dns >= DELAY_MS - 1`` and ``gap < DELAY_MS``), the times of the connection (``gap + dns >= DELAY_MS - 1`` and ``dns < DELAY_MS - 1``), the third outcome, ``dns >= DELAY_MS - 1`` with ``gap >= DELAY_MS`` (``SERIAL_TIMES`` in the arms of ``SERIAL_KINDS``, ``SERIAL_DIFFERENCE``; ``LATE_TIMES``, the lookup that started late and ran whole, in every other arm, as retail gave it in published-gate 50315334890), or None when the held time is nowhere (``gap + dns < DELAY_MS - 1``), for every arm but one: in the arm ``NAME_ROAD_ARM`` (and only there) a held time that is nowhere with ``dns <= 1`` is the fourth outcome, ``NAME_ROAD_TIMES`` (``NAME_ROAD_DIFFERENCE``).

    The DNS phase of the connection is the part of the lookup that was left when the socket asked for the name, from none of it to all of it but a millisecond, and the rest is in the gap: the socket stamps RESOLVING_HOST
    and RESOLVED_HOST (``netwerk/base/nsSocketTransport2.cpp:1084`` and ``:2159``), ``nsHttpTransaction::OnTransportStatus`` writes them as ``domainLookupStart`` and ``domainLookupEnd`` while ``requestStart`` is
    null (``netwerk/protocol/http/nsHttpTransaction.cpp:691-695``), and a lookup of a name that is already being resolved is appended to the record in flight, so it ends when that one ends
    (``netwerk/dns/nsHostResolver.cpp:669-675``)."""
    if fetch["dns"] >= DELAY_MS - 1 and fetch["gap"] < DELAY_MS:
        return PREFETCH_TIMES
    if fetch["gap"] + fetch["dns"] >= DELAY_MS - 1 and fetch["dns"] < DELAY_MS - 1:
        return CONNECTION_TIMES
    if fetch["dns"] >= DELAY_MS - 1 and fetch["gap"] >= DELAY_MS:
        return SERIAL_TIMES if _in_series(kind) else LATE_TIMES
    if kind == NAME_ROAD_ARM and _is_the_name_road_numbers(fetch):
        return NAME_ROAD_TIMES
    return None


def _outcome_conditions(fetch: Dict[str, Any], kind: str) -> str:
    """The numbers of a fetch that opened the connection in the arm ``kind`` and the conditions of the three outcomes of that arm, for a message (the third is named by ``_third_name``)."""
    text = ("gap %.1f dns %.1f; the prefetch's times need dns >= %d and gap < %d, the connection's times need gap + dns >= %d and dns < %d"
            % (fetch["gap"], fetch["dns"], DELAY_MS - 1, DELAY_MS, DELAY_MS - 1, DELAY_MS - 1))
    text += ", %s need dns >= %d and gap >= %d" % (_third_name(kind), DELAY_MS - 1, DELAY_MS)
    if kind == NAME_ROAD_ARM:
        text += ", the numbers of the name road need dns <= 1 and gap + dns < %d" % (DELAY_MS - 1)
    return text


def _case(visit_: Dict[str, Any]) -> str:
    """What the proxy's record says the visit did: the tunnels it asked for and the connections to the proxy it needed (None with no proxy)."""
    if visit_["connections"] is None:
        return "no proxy"
    if visit_["tunnels"] < 1:
        return "no tunnel of its own"
    case = "a new tunnel on a new connection to the proxy" if visit_["connections"] >= 1 else "a new tunnel on the connection to the proxy that was open"
    held = ""
    if visit_["held"]:
        record = visit_["held"][0]
        held = ", one held (planned %.0f ms%s)" % (record["hold_ms"], ", measured %.0f ms" % record["held_ms"] if "held_ms" in record else "")
    return "%d tunnels, %s%s" % (visit_["tunnels"], case, held)


def _why(visit_: Dict[str, Any], kind: str) -> List[str]:
    """Why a visit of the arm ``kind`` is red: it gives none of the three outcomes of its arm, the held time is nowhere (the numbers and the conditions), and the tunnel of its own that a visit behind a proxy must show."""
    why = []
    if _other_outcome(visit_, kind) is None:
        text = "neither the prefetch's times nor the connection's times nor %s (%s)" % (_third_name(kind), _outcome_conditions(visit_, kind))
        if _is_the_name_road_numbers(visit_):
            text += ("; these numbers are a DNS phase of almost zero attached to connectStart, the outcome that %s admits only on the name road (arm %s), and this arm is not that road"
                     % ("NAME_ROAD_DIFFERENCE", NAME_ROAD_ARM))
        why.append(text)
    if visit_["connections"] is not None and visit_["tunnels"] < 1:
        why.append("it opened no tunnel of its own through the proxy, so the lab cannot say what the browser did for it")
    return why


def _missing(visit_: Dict[str, Any], https_required: Optional[bool] = None) -> List[str]:
    """What the lab needed to see in a visit and did not: the type 65 question of its name, and behind the SOCKS5 proxy exactly one tunnel to the site, held.

    The question is required of retail connected directly with DoH and of ours behind SOCKS5 (``https_required`` None: behind an HTTP(S) proxy the channel asks no HTTPS record for a tunnel). An arm that
    resolves with the resolver of the machine has no such rule of its own, because that resolver may not ask type 65 at all (Firefox asks it natively only where the platform has a native HTTPS-record query,
    and the question is the measure of a code path that exists only when it is asked): ``https_required`` is then given, true when the retail control of the arm asked it in this visit, so the arm is required
    to ask it exactly when its control did and a visit that never asked it is not blamed for a question retail does not ask."""
    missing = []
    resolver = "the resolver of the machine"
    if https_required is None:
        https_required, resolver = visit_["connections"] is None or visit_["hold"], "the FakeDoh"      # retail, and ours behind SOCKS5
    if https_required and not visit_["asked"]:
        missing.append("%s never received the type 65 question %s" % (resolver, visit_["question"]))
    if visit_["hold"]:
        if visit_["tunnels"] != 1:
            missing.append("the proxy served %d tunnel(s) to the site, the hold needs exactly 1" % visit_["tunnels"])
        if len(visit_["held"]) != 1:
            missing.append("%d CONNECT(s) of the visit carry hold_ms (the mark of the held one, written before its hold), exactly 1 is needed" % len(visit_["held"]))
    return missing


def _arm(visits: List[Dict[str, Any]], name: str, https_required: Optional[List[bool]] = None) -> Dict[str, Any]:
    """The arm: its visits, the outcome of each (``outcomes``), the reason each is red (``why``), what the lab did not see in each (``missing``), how many visits gave the prefetch's times and the connection's
    times (``prefetch``, ``connection``), the finding of the arm when no visit gave the prefetch's times (``arm_why``), and the median of each number, which is only printed. ``ok`` needs every visit to give one of the three outcomes of its arm (``_other_outcome``) and at least one to give the prefetch's times. ``https_required`` is the list, one per visit, of whether the type 65 question is required of it (see :func:`_missing`); None keeps the rule
    of the arms that ask the FakeDoh."""
    median = {key: statistics.median(v[key] for v in visits) for key in ("gap", "dns", "connect")}
    outcomes = [_other_outcome(v, name) for v in visits]
    whys, missing = [_why(v, name) for v in visits], [_missing(v, None if https_required is None else https_required[n]) for n, v in enumerate(visits)]
    prefetch, connection = outcomes.count(PREFETCH_TIMES), outcomes.count(CONNECTION_TIMES)
    arm_why = [] if prefetch else ["no visit gave the prefetch's times (%d of %d): the prefetch is refused or never ends by connectStart" % (prefetch, len(visits))]
    return {"name": name, "visits": visits, **median, "outcomes": outcomes, "whys": whys, "missing": missing, "prefetch": prefetch, "connection": connection, "arm_why": arm_why,
            "ok": not any(whys) and not arm_why, "lab_ok": not any(missing)}


def _problems(arm: Dict[str, Any]) -> List[str]:
    """What is wrong in an arm that must pass, for a message: per visit the reasons it is red and what the lab missed, then the finding of the arm."""
    return ["visit %d: %s" % (n + 1, "; ".join(arm["whys"][n] + arm["missing"][n])) for n in range(len(arm["visits"])) if arm["whys"][n] or arm["missing"][n]] + arm["arm_why"]


def _visit_line(arm: Dict[str, Any], number: int, against: Optional[Dict[str, Any]] = None, reference: str = "retail") -> str:
    v, why = arm["visits"][number], arm["whys"][number]
    outcome = arm["outcomes"][number]
    line = "visit %d: gap %6.1f ms  dns %6.1f ms  connect %6.1f ms  -> %s  (%s)" % (number + 1, v["gap"], v["dns"], v["connect"], "ok, %s" % outcome if not why else "RED: " + " and ".join(why), _case(v))
    if against is not None:
        r = against["visits"][number]
        line += "  | %s visit %d: gap %.1f dns %.1f connect %.1f" % (reference, number + 1, r["gap"], r["dns"], r["connect"])
    return line


def _report(lab: Lab, kind: Optional[str] = None, reference: str = "retail") -> str:
    """One block per arm (the ``reference`` arm, retail unless said, then ``kind``): how many visits gave the prefetch's times and the connection's times, the median, which is only printed, and every visit with its
    outcome, ours next to the visit of the reference of the same number."""
    lines = []
    for name in (reference,) + ((kind,) if kind else tuple(KINDS)):
        arm = lab.arms.get(name)
        if arm is None:
            continue
        lines.append("%-7s prefetch %d/%d, connection %d/%d (median of %d visits, printed only: gap %.1f ms, dns %.1f ms, connect %.1f ms)"
                     % (name, arm["prefetch"], len(arm["visits"]), arm["connection"], len(arm["visits"]), len(arm["visits"]), arm["gap"], arm["dns"], arm["connect"]))
        lines += ["    " + _visit_line(arm, n, lab.arms[reference] if name != reference and reference in lab.arms else None, reference) for n in range(len(arm["visits"]))]
    return "\n  " + "\n  ".join(lines)


def _site_connects(lab: Lab, proxy: lab_of.LabProxy) -> List[Dict[str, Any]]:
    """Every CONNECT the proxy recorded to the site port of the lab, whatever its outcome: what the browser put on the wire for the site (``atyp`` says whether it carried the name or an address)."""
    return [dict(r) for r in proxy.records if r.get("command") == "CONNECT" and r.get("port") == lab.site_port]


def _wrong_road(connects: List[Dict[str, Any]], road: str, atyps: Any) -> Optional[str]:
    """None when the proxy recorded at least one CONNECT to the site and every one carries one of ``atyps`` (the ``road`` the case must run); else the text of the lab failure, with the records."""
    wrong = [r for r in connects if r.get("atyp") not in atyps]
    if connects and not wrong:
        return None
    seen = [{"atyp": r.get("atyp"), "target_kind": r.get("target_kind"), "outcome": r.get("outcome")} for r in connects]
    return "the case did not run the %s road: %s (CONNECTs to the site recorded by the proxy: %s)" % (road, "no CONNECT to the site was recorded" if not connects else "%d of %d CONNECT(s) do not carry %s" % (len(wrong), len(connects), "an address" if atyps == ADDRESS_ATYPS else "the name"), seen)


def _require_the_retail_control(lab: Lab, retail_arm: Dict[str, Any]) -> None:
    """The control of every test of this file that is judged against retail: retail Firefox 159 connected directly gives, in every visit, one of the outcomes of its arm and at least one visit gives the prefetch's times, and the lab saw what it needs; else ``BrokenControl``, a lab failure, with every retail visit in the message."""
    if not retail_arm["ok"] or not retail_arm["lab_ok"]:
        raise BrokenControl("BROKEN CONTROL, no finding about ours, lab failure: retail Firefox 159, connected directly with DNS over HTTPS to the FakeDoh that holds each answer %d ms, does not give in every visit "
                            "the prefetch's times or the connection's times of nsHttpChannel.cpp:10426-10434 or the times of a lookup that started late, with at least one visit that gives the prefetch's times, or the lab did not see what it needs in one: %s%s"
                            % (DELAY_MS, " | ".join(_problems(retail_arm)), _report(lab)))


@pytest.fixture(scope="module")
def retail_arm(lab):
    """Retail Firefox 159, directly connected, resolving by DoH to the FakeDoh: the arm the others are judged by. Its numbers are read once per module."""
    with retail_page(lab) as (evaluate, pause):
        lab.arms["retail"] = _arm(_visits(lab, evaluate, pause), "retail")
    return lab.arms["retail"]


@pytest.fixture(scope="module")
def retail_behind_socks5(lab):
    """The tunnels to the site of retail Firefox 159 behind the SOCKS5 lab proxy with the prefs a user's proxy settings write, under the same hold as ours, one number per visit: the source of the count of ours.
    A visit that does not show one tunnel, held, is a ``BrokenControl``."""
    proxy = lab_of._start_proxy(lab, "socks5", "retail-socks5")
    try:
        prefs = cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": proxy.port})
        with retail_page(lab, prefs=prefs) as (evaluate, pause):
            visits = _visits(lab, evaluate, pause, proxy=proxy, hold=True)
    finally:
        proxy.stop()
    tunnels, held = [v["tunnels"] for v in visits], [len(v["held"]) for v in visits]
    if tunnels != [1] * len(visits) or held != [1] * len(visits):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 behind the SOCKS5 proxy does not show one tunnel to the site, held, in every visit (tunnels %s, held %s)" % (tunnels, held))
    return tunnels


def _require_no_second_tunnel(arm: Dict[str, Any], retail_tunnels: List[int]) -> None:
    """Ours opens no more tunnels to the site than retail behind the same proxy: a second one is a finding, with the counts of both."""
    ours = [v["tunnels"] for v in arm["visits"]]
    assert max(ours) <= 1, "a first visit of a new name opens a second tunnel to the site, that retail Firefox 159 behind the same proxy does not: ours %s, retail %s" % (ours, retail_tunnels)


# ============================================================================================================ tests
@pytest.mark.parametrize("kind", KINDS)
def test_a_new_name_costs_dns_time_behind_a_proxy(kind, lab, retail_arm, trust_model, engine_at_least, request, tmp_path):
    """The time of resolving a name never seen is read by a page as DNS time in every fetch behind a ``kind`` proxy, as on retail connected directly: each visit gives one of the two outcomes of ``nsHttpChannel::OnStopRequest``.

    The source is ``netwerk/protocol/http/nsHttpChannel.cpp:10426-10434``: the channel copies the times of its DNS prefetch into the timings of the transaction only when the prefetch ended no later than ``connectStart``,
    a race between threads of Firefox that retail itself loses in some visits (measured on retail Firefox 159: the copy in 7 of 8 visits, one visit stalled by its own main thread). So each of the ``VISITS`` visits
    gives the prefetch's times (``dns >= DELAY_MS - 1`` and ``gap < DELAY_MS``) or the connection's times (``gap + dns >= DELAY_MS - 1`` and ``dns < DELAY_MS - 1``); the numbers that retail gives as the lookup that started late (``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS``) are, behind a proxy of the session, the serialized times (``SERIAL_DIFFERENCE``, an open defect that closes in 76, why it is not a declared difference is in the module docstring); the held time that is nowhere is a finding with the numbers and the conditions. A visit shows a tunnel of its own, and behind SOCKS5 has exactly one, which the proxy held, as retail behind the same proxy. At least one visit must give the prefetch's times, else it is a finding that
    names the count (0 of 8): the code that held the transaction behind a proxy while the name resolved never gives them, because the prefetch is refused behind a proxy, and the test is red on it. The control
    first: retail follows the same criterion (every visit one of the two outcomes or the lookup that started late, at least one the prefetch's times) and the FakeDoh must have received its type 65 question, else it is a lab failure and nothing
    is said about ours. A visit that lacks what the lab needs is a failure of the lab, not a finding.

    The ``socks5`` case runs the ADDRESS road, the common one in production: the lab proxy declares its exit and the core measures it THROUGH the proxy (the question of the exit crosses it to the echo of the lab), so the exit is the one
    of a proxy that answered the exit echoes and tunnels every form (forms ``accepted``) and the engine resolves the name with its DoH through the proxy and the CONNECT carries the address; the lab proxy's record of every CONNECT to the site must
    say so (ATYP 1 or 4), else it is a failure of the lab and never a finding about ours. The name road, where the CONNECT carries the name, is the test ``test_a_new_name_given_by_name_to_a_socks5_proxy_reads_the_declared_difference_of_the_dns_phase``."""
    engine_at_least("firefox-74")
    _require_the_retail_control(lab, retail_arm)
    retail_tunnels = request.getfixturevalue("retail_behind_socks5") if kind == "socks5" else []
    with ours_page(lab, kind, trust_model, tmp_path) as (evaluate, pause, proxy):
        lab.arms[kind] = _arm(_visits(lab, evaluate, pause, proxy=proxy, hold=kind == "socks5"), kind)
        connects = _site_connects(lab, proxy) if kind == "socks5" else []
    print("dns timing, one block per arm (every visit judged alone):%s" % _report(lab, kind))
    arm = lab.arms[kind]
    if kind == "socks5":
        _require_no_second_tunnel(arm, retail_tunnels)
    if not arm["lab_ok"]:
        pytest.fail("LAB FAILURE, no finding about ours: a visit behind the %s proxy lacks what the lab needs (%s):%s"
                    % (kind, " | ".join("visit %d: %s" % (n + 1, "; ".join(m)) for n, m in enumerate(arm["missing"]) if m), _report(lab, kind)), pytrace=False)
    if kind == "socks5" and _wrong_road(connects, "address", ADDRESS_ATYPS):
        pytest.fail("LAB FAILURE, no finding about ours: %s:%s" % (_wrong_road(connects, "address", ADDRESS_ATYPS), _report(lab, kind)), pytrace=False)
    tunnel_counts = " (tunnels to the site per visit: ours %s, retail behind SOCKS5 %s)" % ([v["tunnels"] for v in arm["visits"]], retail_tunnels) if kind == "socks5" else ""
    assert arm["ok"], ("a name never seen costs no DNS time behind the %s proxy as it does on retail: %d of %d visits give neither the prefetch's times (dns >= %d ms and gap < %d ms) nor the connection's times (gap + dns >= %d ms and dns < %d ms) "
                       "of nsHttpChannel.cpp:10426-10434, or show no tunnel of their own; %s (the lab holds each answer %d ms; ours against retail visit by visit):%s"
                       % (kind, len([w for w in arm["whys"] if w]), len(arm["whys"]), DELAY_MS - 1, DELAY_MS, DELAY_MS - 1, DELAY_MS - 1,
                          "; ".join(arm["arm_why"]) or "at least one visit gave the prefetch's times", DELAY_MS, _report(lab, kind))) + tunnel_counts


# ----------------------------------------------------------------------------------------------------------- the name road
def test_a_new_name_given_by_name_to_a_socks5_proxy_reads_the_declared_difference_of_the_dns_phase(lab, retail_arm, retail_behind_socks5, trust_model, engine_at_least, engine_reaches, tmp_path):
    """Behind a SOCKS5 proxy whose road is not measured (the exit has every form ``unmeasured``: the NAME road, the CONNECT carries the name, ATYP 3) a visit may read what NAME_ROAD_DIFFERENCE says: declared difference, closes with the correction of the DNS phase on the name road in the next engine: behind a SOCKS5 proxy whose road is not measured the name goes to the proxy and the transaction is held for the engine's own lookup, so in some visits the page reads a DNS phase of almost zero attached to connectStart (dns <= 1 and gap + dns < DELAY_MS - 1), where retail Firefox 159 connected directly reads the resolution as DNS time. stock-test: tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py::test_a_new_name_given_by_name_to_a_socks5_proxy_reads_the_declared_difference_of_the_dns_phase.

    That difference is intermittent (2 visits of 8 on Windows, candidate run 50425391584), so it is ADMITTED in every visit and never required: each visit must give one of the admitted outcomes (``_other_outcome`` for ``NAME_ROAD_ARM``: the prefetch's times, the
    connection's times, the serialized times, or ``NAME_ROAD_TIMES``, the numbers above), and any other result is red. The test is also red when (a) a visit shows no tunnel of its own or (b) no visit gives the prefetch's times (the rule of the arm, as in the
    other arms). It is NOT red when no visit shows the numbers above: the report prints the count (k of ``VISITS``) and nothing more. The correction of the DNS phase on the name road is in the engine from firefox-78: from there a visit with ``NAME_ROAD_TIMES`` is red.
    The control is the one of the other arms: retail connected directly first (``BrokenControl`` otherwise), and the lab must see what it needs in every visit (one tunnel to the site, held, and the
    type 65 question of the name); on top of that every CONNECT the proxy recorded to the site must carry the NAME (ATYP 3), else the case did not run the name road, a failure of the lab and never a finding about ours."""
    engine_at_least("firefox-74")
    _require_the_retail_control(lab, retail_arm)
    with ours_page(lab, "socks5", trust_model, tmp_path, exit_ip=None) as (evaluate, pause, proxy):      # a proxy that answers no echo: the core measures nothing, every form is ``unmeasured``
        lab.arms[NAME_ROAD_ARM] = _arm(_visits(lab, evaluate, pause, proxy=proxy, hold=True), NAME_ROAD_ARM)
        connects = _site_connects(lab, proxy)
    arm = lab.arms[NAME_ROAD_ARM]
    _require_no_second_tunnel(arm, retail_behind_socks5)
    shown = [n + 1 for n, outcome in enumerate(arm["outcomes"]) if outcome == NAME_ROAD_TIMES]
    print("dns timing, name road, one block per arm (every visit judged alone; a visit with the numbers of the name road is admitted, never required: %d of %d visits show them, visits %s):%s"
          % (len(shown), len(arm["visits"]), shown, _report(lab, NAME_ROAD_ARM)))
    if not arm["lab_ok"]:
        pytest.fail("LAB FAILURE, no finding about ours: a visit behind the socks5 proxy on the name road lacks what the lab needs (%s):%s"
                    % (" | ".join("visit %d: %s" % (n + 1, "; ".join(m)) for n, m in enumerate(arm["missing"]) if m), _report(lab, NAME_ROAD_ARM)), pytrace=False)
    if _wrong_road(connects, "name", NAME_ATYPS):
        pytest.fail("LAB FAILURE, no finding about ours: %s:%s" % (_wrong_road(connects, "name", NAME_ATYPS), _report(lab, NAME_ROAD_ARM)), pytrace=False)
    findings = ["visit %d: %s" % (n + 1, "; ".join(whys)) for n, whys in enumerate(arm["whys"]) if whys] + arm["arm_why"]
    if engine_reaches("firefox-78"):      # the lookup holds the new connection and is its DNS phase: the numbers of the name road are a defect again
        findings += ["visit %d: %s, that no engine from firefox-78 may give" % (n, NAME_ROAD_TIMES) for n in shown]
    assert not findings, ("a new name given by name to a SOCKS5 proxy whose road is not measured does not read what is admitted (every visit gives the prefetch's times, the connection's times, the serialized times or the numbers of the name road; "
                          "%d of %d visits show the numbers of the name road, which is never required; the lab holds each answer %d ms): %s%s"
                          % (len(shown), len(arm["visits"]), DELAY_MS, "; ".join(findings), _report(lab, NAME_ROAD_ARM))
                          + " (tunnels to the site per visit: ours %s, retail behind SOCKS5 %s)" % ([v["tunnels"] for v in arm["visits"]], retail_behind_socks5))


# ------------------------------------------------------------------------------------------------- a fetch on a connection already used
def _fail_when_a_fetch_failed(raw: Dict[str, Any]) -> None:
    failed = {url: reading["error"] for url, reading in raw["readings"].items() if "error" in reading}
    if failed:
        pytest.fail("a fetch of the pair of %s failed: %s (the site recorded: %s)" % (raw["name"], failed, raw["streams"]), pytrace=False)


def _streams_of_the_fetches(raw: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One entry per fetch of a pair, in the order of its urls: the numbers the page read and ``path``, ``conn`` and ``order`` of its stream at the site (None when the site recorded none) and how many streams it recorded for the path."""
    fetches = []
    for index, url in enumerate(raw["urls"]):
        path = "/x?%d" % (index + 1)
        streams = [s for s in raw["streams"] if s["path"] == path]
        timing = raw["readings"][url]["timing"]
        fetches.append(dict(timing, path=path, conn=streams[0]["conn"] if streams else None, order=streams[0]["order"] if streams else None, streams=len(streams)))
    return fetches


def _read_pair(raw: Dict[str, Any]) -> Dict[str, Any]:
    """What a pair of fetches of one new name, one after the other, showed. ``used`` is the fetch that came SECOND on a connection that had already carried a stream (its ``order`` on the connection is 1 or more) and
    ``other`` the fetch that is not it; ``problems`` says what the lab did not see (the site must have recorded two streams, exactly one of them on a used connection)."""
    _fail_when_a_fetch_failed(raw)
    fetches = _streams_of_the_fetches(raw)
    problems = []
    if [f["streams"] for f in fetches] != [1, 1]:
        problems.append("the site recorded %s streams for the two fetches, one each is needed" % [f["streams"] for f in fetches])
    used = [f for f in fetches if f["order"] is not None and f["order"] >= 1]
    if not problems and len(used) != 1:
        problems.append("%d fetch(es) came second on a connection that had already carried a stream, exactly 1 is needed" % len(used))
    other = [f for f in fetches if f not in used]
    return {"name": raw["name"], "fetches": fetches, "used": used[0] if len(used) == 1 else None, "other": other[0] if len(used) == 1 else None, "problems": problems,
            "records": "streams %s, connections %s" % (raw["streams"], raw["connections"])}


def _opening_finding(number: int, fetch: Dict[str, Any], kind: str) -> Optional[str]:
    """What is wrong with the fetch that opened the connection in pair ``number`` (from 0) of the arm ``kind``, or None: it gives none of the outcomes of ``_other_outcome`` for that arm."""
    if _other_outcome(fetch, kind) is not None:
        return None
    return "pair %d: the fetch that opened the connection gives neither the prefetch's times nor the connection's times nor %s (%s)" % (number + 1, _third_name(kind), _outcome_conditions(fetch, kind))


def _pairs(lab: Lab, evaluate: Any, pause: Any) -> List[Dict[str, Any]]:
    """``PAIRS`` pairs of fetches of a new name, the second started when the first has ended."""
    return [_read_pair(lab_of.sequential_pair(lab, evaluate, pause)) for _ in range(PAIRS)]


def _read_round(raw: Dict[str, Any]) -> Dict[str, Any]:
    """What a round of two fetches started together showed: ``conns`` (the connection of the site each fetch came on, in the order of its urls) and ``count`` (how many distinct); ``problems`` says what the lab did not see
    (the site must have recorded exactly one stream for each of the two paths)."""
    _fail_when_a_fetch_failed(raw)
    fetches = _streams_of_the_fetches(raw)
    problems = []
    if [f["streams"] for f in fetches] != [1, 1]:
        problems.append("the site recorded %s streams for the two fetches, one each is needed" % [f["streams"] for f in fetches])
    conns = [f["conn"] for f in fetches]
    return {"name": raw["name"], "fetches": fetches, "conns": conns, "count": len(set(conns)), "problems": problems, "records": "streams %s, connections %s" % (raw["streams"], raw["connections"])}


def _parallel_round(lab: Lab, evaluate: Any, pause: Any) -> Dict[str, Any]:
    return _read_round(lab_of.pair(lab, evaluate, pause))


def _judge_round(arm: str, round_: Dict[str, Any]) -> Optional[str]:
    """What is wrong with the connections of a round of two fetches started together, or None. ``arm`` is ``"retail"`` (the control: it must show ``PARALLEL_CONNECTIONS["retail"]``) or ``"ours"`` (it must show
    ``PARALLEL_CONNECTIONS["ours"]``, which is ``PARALLEL_DIFFERENCE``); a round the lab did not see whole is not judged (its ``problems`` are the lab's failure)."""
    if round_["problems"]:
        return None
    used = "the connections of the site used: %s for %s" % (round_["conns"], [f["path"] for f in round_["fetches"]])
    if arm == "retail":
        if round_["count"] != PARALLEL_CONNECTIONS["retail"]:
            return "retail, connected directly, brought the two fetches started together on %d connections of the site, not %d (%s)" % (round_["count"], PARALLEL_CONNECTIONS["retail"], used)
        return None
    if round_["count"] == PARALLEL_CONNECTIONS["ours"]:
        return None
    if round_["count"] == PARALLEL_CONNECTIONS["retail"]:
        return ("ours brought the two fetches started together on ONE connection of the site, as retail does (%s): the point '%s' is closed, and its declaration is to be taken out of this test, which then requires %d"
                % (used, PARALLEL_DIFFERENCE, PARALLEL_CONNECTIONS["retail"]))
    return "ours brought the two fetches started together on %d connections of the site, and '%s' says %d (%s)" % (round_["count"], PARALLEL_DIFFERENCE, PARALLEL_CONNECTIONS["ours"], used)


def _fetch_text(fetch: Optional[Dict[str, Any]], outcome: Optional[str] = None) -> str:
    if fetch is None:
        return "none"
    text = "%s on connection %s (stream %s there): gap %.1f dns %.1f connect %.1f" % (fetch["path"], fetch["conn"], fetch["order"], fetch["gap"], fetch["dns"], fetch["connect"])
    return text + ", outcome: %s" % (_other_outcome(fetch, outcome) or "NEITHER the prefetch's times nor the connection's times") if outcome else text


def _pairs_report(name: str, pairs: List[Dict[str, Any]], round_: Optional[Dict[str, Any]] = None) -> str:
    """The sequential pairs of an arm and, with ``round_``, its round of two fetches started together."""
    lines = []
    for number, pair in enumerate(pairs):
        lines.append("%-7s pair %d: in sequence, on the used connection: %s; other: %s%s" % (name, number + 1, _fetch_text(pair["used"]), _fetch_text(pair["other"], outcome=name if pair["other"] is not None else None),
                                                                              "; LAB: %s (%s)" % ("; ".join(pair["problems"]), pair["records"]) if pair["problems"] else ""))
    if round_ is not None:
        lines.append("%-7s two fetches started together: on %d connection(s) of the site (%s for %s)%s" % (name, round_["count"], round_["conns"], [f["path"] for f in round_["fetches"]],
                                                                                                           "; LAB: %s (%s)" % ("; ".join(round_["problems"]), round_["records"]) if round_["problems"] else ""))
    return "\n  " + "\n  ".join(lines)


@pytest.fixture(scope="module")
def retail_runs(lab):
    """Retail Firefox 159, directly connected: ``PAIRS`` pairs of fetches of one new name to the h2 site of the lab, one after the other, and one round of two fetches started together; read once per module."""
    with retail_page(lab) as (evaluate, pause):
        pairs = _pairs(lab, evaluate, pause)
        return {"pairs": pairs, "round": _parallel_round(lab, evaluate, pause)}


@pytest.mark.parametrize("kind", ("http", "https"))
def test_a_fetch_on_a_connection_already_used_reads_no_dns_time_behind_a_proxy(kind, lab, retail_runs, trust_model, engine_at_least, tmp_path):
    """Of two fetches of one new name, the second started when the first has ended, the one that goes out on the connection already used reads on ours what it reads on retail, and the one that opened the connection reads one of the two outcomes the code of Firefox allows.

    The source is ``nsHttpChannel::OnStopRequest`` (``netwerk/protocol/http/nsHttpChannel.cpp:10426-10434``): the channel copies the start and the end of its DNS prefetch into the timings of the transaction only when
    the timings of the prefetch are valid, ``requestStart`` and ``connectStart`` are set, and the prefetch ended no later than ``connectStart``. The ``used`` fetch (the second, which goes out on the connection the first
    opened) reuses a connection and gets no ``connectStart``, so on retail it reads ``dns`` 0 and ``connect`` 0 in every pair: deterministic, and ours is compared with retail pair by pair (same index),
    ``(ours > 0) == (retail > 0)`` for ``dns`` and for ``connect``. The ``other`` fetch (the first, which opened the connection) is a race between threads in Firefox and retail itself changes from pair to pair, so it is never
    compared index by index: in every pair it must give one of two outcomes, the times of the prefetch (``dns >= DELAY_MS - 1`` and ``gap < DELAY_MS``) or the times of the connection (``gap + dns >= DELAY_MS - 1`` and
    ``dns < DELAY_MS - 1``), or the numbers ``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS``, which are the lookup that started late on retail and the serialized times behind the ``http``, ``https`` and ``socks5`` proxies (``SERIAL_DIFFERENCE``); the held time that is nowhere is a finding, with the numbers and the conditions. The control (``BrokenControl`` otherwise): on retail the ``used`` fetch never reads ``dns > 0`` with ``connect == 0`` and
    the ``other`` fetch gives one of the outcomes of retail in every pair (the held time that is nowhere, on retail, means the lab or the rule is wrong, so nothing is said about ours). The h2 site gives every name its own certificate, so no name can
    be coalesced onto an earlier connection. A pair in which the site did not record exactly one fetch on a used connection is a failure of the lab.

    One round of two fetches started together, the second connection of the site held until the first has answered, says on how many connections of the site they came. known difference, closes in 76: two fetches started together behind an HTTP or an HTTPS proxy come on two connections. stock-test: tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py::test_a_fetch_on_a_connection_already_used_reads_no_dns_time_behind_a_proxy.
    Retail must show one connection (else it is a ``BrokenControl``) and ours two; any other number of ours is red, with the connections used in the message, and when it is one the point is closed and its declaration is taken
    out of this test. A round in which the site did not record one stream for each fetch is a failure of the lab. The report prints the pairs and the round of both arms."""
    engine_at_least("firefox-74")
    broken = []
    for number, pair in enumerate(retail_runs["pairs"]):
        if pair["problems"]:
            broken.append("pair %d: the lab did not see what it needs: %s" % (number + 1, "; ".join(pair["problems"] + [pair["records"]])))
        else:
            if pair["used"]["dns"] > 0 and pair["used"]["connect"] == 0:
                broken.append("pair %d: the fetch on the used connection shows dns %.1f ms with no connect" % (number + 1, pair["used"]["dns"]))
            if _opening_finding(number, pair["other"], "retail"):
                broken.append(_opening_finding(number, pair["other"], "retail"))
    if retail_runs["round"]["problems"]:
        broken.append("two fetches started together: the lab did not see what it needs: %s" % "; ".join(retail_runs["round"]["problems"] + [retail_runs["round"]["records"]]))
    elif _judge_round("retail", retail_runs["round"]):
        broken.append(_judge_round("retail", retail_runs["round"]))
    if broken:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159, connected directly, reads DNS time with no connect on a fetch on a connection already used, or the fetch that opened the connection gives "
                            "none of the outcomes of retail (the two of nsHttpChannel.cpp:10426-10434 or the times of a lookup that started late), or the two fetches started together do not come on one connection (or the lab did not see the case): %s%s"
                            % (" | ".join(broken), _pairs_report("retail", retail_runs["pairs"], retail_runs["round"])))
    with ours_page(lab, kind, trust_model, tmp_path) as (evaluate, pause, _proxy):
        ours = _pairs(lab, evaluate, pause)
        ours_round = _parallel_round(lab, evaluate, pause)
    report = _pairs_report("retail", retail_runs["pairs"], retail_runs["round"]) + _pairs_report(kind, ours, ours_round)
    print("a fetch on a connection already used, every pair and the round of two fetches started together, of both arms:%s" % report)
    lab_failures = ["pair %d: %s (%s)" % (number + 1, "; ".join(pair["problems"]), pair["records"]) for number, pair in enumerate(ours) if pair["problems"]]
    if ours_round["problems"]:
        lab_failures.append("two fetches started together: %s (%s)" % ("; ".join(ours_round["problems"]), ours_round["records"]))
    if lab_failures:
        pytest.fail("LAB FAILURE, no finding about ours: %s%s" % (" | ".join(lab_failures), report), pytrace=False)
    findings = []
    for number, (theirs, mine) in enumerate(zip(retail_runs["pairs"], ours)):
        for key in ("dns", "connect"):
            if (mine["used"][key] > 0) != (theirs["used"][key] > 0):
                findings.append("pair %d: the used fetch reads %s %.1f ms (%s), retail's reads %s %.1f ms (%s)"
                                % (number + 1, key, mine["used"][key], "non-zero" if mine["used"][key] > 0 else "zero", key, theirs["used"][key], "non-zero" if theirs["used"][key] > 0 else "zero"))
        if _opening_finding(number, mine["other"], kind):
            findings.append(_opening_finding(number, mine["other"], kind))
    if _judge_round("ours", ours_round):
        findings.append("two fetches started together: %s" % _judge_round("ours", ours_round))
    assert not findings, ("a fetch behind the %s proxy does not read what retail reads: pair by pair, the fetch on the used connection must have the same zero or non-zero pattern as retail for dns and for connect, "
                          "and in every pair the fetch that opened the connection must give one of the two outcomes of nsHttpChannel.cpp:10426-10434, never compared index by index with retail (a race between threads; "
                          "retail varies from pair to pair); and the two fetches started together must come on %d connections of the site (%s, retail comes on %d): %s%s"
                          % (kind, PARALLEL_CONNECTIONS["ours"], PARALLEL_DIFFERENCE, PARALLEL_CONNECTIONS["retail"], "; ".join(findings), report))

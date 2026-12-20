"""The questions the processes of a run put to the resolver of the machine, for the cells with a proxy at the launch (column ``machine.questions``).

Behind a proxy the browser has no reason to ask the resolver of its own machine for the names of the page: the proxy names the site, and the core resolves what it needs through its DoH. A question that ours puts to the
resolver of the machine and that retail through the SAME proxy does not put is a request to the user's environment that retail does not make (the fourth question of the repository), so the column is read against retail, never
against zero.

WHAT IS JUDGED, BY NAME (the domain of the question, whatever its type), in ``check``:

* THE NAMES OF THE DESTINATIONS the load of the cell reads (``Expectation.destinations``: what the workload visits and reads, those of its contexts and the name of the STUN): by PRESENCE and by the SET OF TYPES. Ours asks the resolver of the machine for one and retail through the same proxy
  does not: a difference, the class ``destination`` (a leak of the name of the site to the resolver of the user). Both ask for it: the set of the types (A, AAAA, HTTPS, ...) of ours against that of retail, and sets that are not the same are a difference of the class ``destination`` that says both
  (the authoritative DNS server of the site sees the type of a question); how many times each type is asked is never judged for a destination. A destination that only retail asks is a difference of the class ``destination`` too (ours did not ask it: less than retail, and the authoritative DNS server of the site sees the question of retail and not ours), EXCEPT a name that the road of the launch of the cell says that ours does not ask (``Expectation.not_asked``: behind a SOCKS4 proxy every destination, behind an HTTP or an HTTPS proxy the STUN server): there that is the expected difference, derived from the road and written nowhere, and it is red in both directions, when ours asks the name or when retail does not. On Windows only the first direction is judged (``NOT_JUDGED_ON_WINDOWS``). A name that is not a destination and that only retail asks is no finding about ours.
* THE NAMES OF THE BACKGROUND (the ``background`` of the record of ours: the hosts that a pref or a file of the binary under test makes Firefox ask for by itself, each with its source; the proof is in the comment above ``Expectation``): the services of Mozilla with no relation to the proxy of
  the run and to the page: REPORTED (the readings of the column and of its count, with the numbers) and never judged, because whether a run asks for one of them in the time it lasts is a race of Firefox itself. A name with no source in the binary is judged by presence as any other.
* THE NAME OF THE PROXY (``Expectation.proxy_measures``: the host name with which the road of the cell gives the proxy to the browser and to the core, found by the matrix in the road, never written here): by COUNT, for each type apart (A and AAAA), with the formula
  ``ours <= retail + the lookups the core declares``. The core asks the resolver of the machine for the name of the proxy ONCE for each measure of the exit (decision H5 of the owner: the measure of the exit, the proof of the UDP and the tunnel of the DoH stay;
  core PR 448, ``fix/one-measure-asks-the-proxy-name-once``: ``_geo._proxy_addresses`` is called once by ``_measure_exit`` and every connection of the measure opens its TCP connection at those addresses): ``LOOKUPS_PER_MEASURE`` (1 for each of A and AAAA) times the number
  of measures of the run (``MEASURES_AT_LAUNCH`` and ``MEASURES_PER_PROXY_OF_A_CONTEXT``). The declared lookups are the core's, never the browser's: on Windows, where the processes of the tree are told apart, the browser is held to retail
  (``ours browser <= retail browser``) and the core to the declared lookups (``ours core <= the lookups``), each apart; on Linux, where the client of the network is one for the core and the browser (group ``all``), the total is held to ``retail + the lookups``.
  A type of the name of the proxy other than A and AAAA has no declared lookup. Red when ours is more.
* ANY OTHER NAME (not a destination, not the proxy, not of the background): by PRESENCE as the destinations, the class ``other``.

WHERE THE NUMBER OF MEASURES COMES FROM. The core installed does not export it (no constant, no function), so it is written here with the place in the core where each measure is made, read in the core at ``e77/candidate-2`` (``4dcb7ba``; ``invisible_core``):
the launch makes ONE measure of the exit of the proxy of the session (``prepare_session_geo``, ``_geo.py:2030`` ``measure_exit(proxy, stun_servers)``, called once by ``launcher.py:272`` and by ``async_api.py:121``); each context of the browser that has a proxy of its own
makes one more through ``own_proxy_context`` (``_juggler/server.py:6758`` of the wrapper, then ``_udp_exit.context_exit``, ``_udp_exit.py:715``) unless the ``ExitCache`` of the browser already holds the exit of that endpoint (``_udp_exit.py:676``: the proxy of the launch is
held by ``ExitCache.remember``, and a second context with the same proxy waits for the first), so the measures of a cell are the launch and each endpoint of a context that is not the one of the launch nor one of another context. The periodic check of the exit
(``_session.py:454``, every 120 s, ``measure_exit(proxy, (), known_forms=...)``) is one more measure of the same kind and is not counted: no cell of the matrix lasts that long.

THE TESTS THAT MEASURE EACH CONSTANT (the numbers are theirs; if they change, the constants change with them). After the merge of core PR 448 and of core PR 449 and wrapper PR 715, these tests hold ONE lookup for each measure, ONE measure at the launch and ONE for each context with a proxy of its own:

* ``LOOKUPS_PER_MEASURE`` (1, for each of A and AAAA): oss-invisible/core PR 448, ``tests/test_one_measure_of_the_exit_resolves_the_proxy_name_once.py``: ``test_one_measure_of_the_exit_behind_an_http_proxy_by_name_asks_the_resolver_for_the_name_once``,
  ``test_one_measure_of_the_exit_behind_a_socks5_proxy_by_name_with_the_udp_exchange_asks_the_resolver_for_the_name_once``, ``test_one_measure_of_the_exit_behind_a_socks5_proxy_by_name_without_the_udp_exchange_asks_the_resolver_for_the_name_once``
  and ``test_one_measure_of_the_exit_behind_an_https_proxy_by_name_asks_the_resolver_for_the_name_once``.
* ``MEASURES_AT_LAUNCH`` (1): oss-invisible/playwright PR 715, ``tests/test_a_launch_behind_a_proxy_measures_the_exit_once.py::test_a_launch_behind_a_proxy_that_shows_no_address_measures_the_exit_once``; oss-invisible/core PR 449,
  ``tests/test_the_udp_verdict_is_final_before_the_proxy_is_declared.py::test_the_default_context_of_a_launch_takes_the_exit_the_launch_measured_even_unseen``.
* ``MEASURES_PER_PROXY_OF_A_CONTEXT`` (1): oss-invisible/core PR 449, ``tests/test_the_udp_verdict_is_final_before_the_proxy_is_declared.py::test_a_context_born_after_the_launch_measures_an_exit_the_launch_did_not_see``.

THE EVENT LOG OF WINDOWS IS READ WITH ITS NAMESPACE (``parse_events``): ``wevtutil qe /f:xml`` writes ``<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'>`` with single quotes, and a reading that took off only the double-quoted form read no event at all (run 50586579546: 67 records
of Windows with no question, while the lab's DNS saw the name of the test 67 times in 67). The fields of the event 3006 are ``QueryName``, ``QueryType``, ``QueryOptions`` (the template of the provider ``Microsoft-Windows-DNS-Client`` in ``dnsapi.dll``, build 10.0.26100.9278, sha256 25F2DB4E1B757D044F9E4932DEFDD012244D46DC5E729E1866558867DFB1EC47: its ``QueryName``, ``QueryType`` and ``QueryOptions`` follow one another)
and the process that asked is the ``ProcessID`` of ``System/Execution`` in the header (as ``scripts/ci_runner_dns_names.py`` read them, ``15299c14``). A reading that was given events and parsed none is a lab error that says so (``windows_record``), and the channel that was turned on is read back (``enable_channel``).

WHERE EACH SYSTEM READS THEM. Linux: the questions of the client of the run in the log of the resolver of its network (the trap of the lab for the network of a browser behind a proxy, the lab's DNS otherwise); the namespace of the run has one client, so
the client says whose question it is. Windows: the lab's DNS is the one resolver of the whole machine and writes the client ``unknown`` for every process, so it cannot say who asked; the questions are read from the event log of the DNS
client of the system itself (``CHANNEL``, event 3006, the name, the type and, in the header of the event, the id of the process that asked), and the questions that count are those of the processes of the tree of the run (``ProcessTree``),
which starts at the executor of the run and follows every child, including the child of a parent that has already ended (the launcher of Firefox on Windows ends and leaves the browser behind it).

THE GUARD. A reading of zero questions is only worth anything if the reader can see a question at all. Each run therefore begins with a question of the test itself, for a name that exists once (``probe_name``), asked by the process of the test
from the same place a browser asks from. The record of the run is a lab error, never an empty list, when: no event of the channel carries the name (the channel is off, too small or cut); the events carry it but none with the id of the process of
the test (the system wrote the id of a service that asks for the process: a slice by process would read zero in silence); the lab's DNS did not see the name either; the tree of the run holds no process whose image name starts with ``BROWSER_IMAGE_PREFIX`` (a tree that does not
see the browser proves nothing: the executor and any child, the console host or the python of the core, would read ``none`` for the browser in silence).
"""
from __future__ import annotations

import contextlib
import dataclasses
import re
import subprocess
import sys
import threading
import uuid
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

import _dualstack_lab as lab

COLUMN = "machine.questions"
CHANNEL = "Microsoft-Windows-DNS-Client/Operational"
EVENT_DNS_QUERY = 3006
#: The size the channel is given while the matrix runs (bytes): the default of 1 MiB holds a few thousand events, and a run that fills it drops the oldest, among them the probe.
CHANNEL_MAX_SIZE = 67108864
#: The deadline of one command of ``wevtutil`` or of the probe of the test (seconds): a guard against a block, never a pace; the suite counts a deadline under 30 s on a wait as a clock (``_e2e_clocks``).
COMMAND_DEADLINE_S = 120.0
#: The step of the reader of the tree of processes (seconds) and the wait for its thread to end.
TREE_STEP_S = 0.05
TREE_JOIN_S = 60.0

#: The image names of the browser start with this (lower case): a process of the tree whose name does, is the browser, any other process of the tree (the python of the core and of the executor) is the core, in ``counts``.
BROWSER_IMAGE_PREFIX = "firefox"
COUNT_COLUMN = COLUMN + ".count"
#: The reading that says which names of the road were NOT judged as asked by retail because the system is Windows (``NOT_JUDGED_ON_WINDOWS``): shown with the readings of the cell, never judged, and present only where a name was left unjudged.
NOT_JUDGED_COLUMN = COLUMN + ".not_judged"
#: The groups of ``counts`` in the order a reading tells them: the browser, the core, and ``all`` (Linux: the client of the network does not tell the core from the browser).
COUNT_GROUPS = ("browser", "core", "all")

#: The classes of a difference of the column, as the message says them.
CLASS_DESTINATION, CLASS_PROXY, CLASS_OTHER = "destination", "proxy name", "other"
#: The core asks the resolver of the machine for the name of the proxy ONCE for each measure of the exit, for each of these types (``getaddrinfo`` with no family: an A and an AAAA): ``_geo._proxy_addresses`` (see the head of this module for where the measures are made).
#: Held by core PR 448, ``tests/test_one_measure_of_the_exit_resolves_the_proxy_name_once.py``: ``test_one_measure_of_the_exit_behind_an_http_proxy_by_name_asks_the_resolver_for_the_name_once``, ``..._behind_a_socks5_proxy_by_name_with_the_udp_exchange_asks_the_resolver_for_the_name_once``,
#: ``..._behind_a_socks5_proxy_by_name_without_the_udp_exchange_asks_the_resolver_for_the_name_once`` and ``..._behind_an_https_proxy_by_name_asks_the_resolver_for_the_name_once``: after the merge of 448 they hold 1 lookup for each measure; if they change, this changes with them.
LOOKUPS_PER_MEASURE = 1
LOOKUP_TYPES = ("A", "AAAA")
#: The measures of the exit of a run: one at the launch, and one for each endpoint that a context has as its own proxy (the endpoint of the launch is held by the cache of the browser and is not measured again).
#: Held by wrapper PR 715, ``tests/test_a_launch_behind_a_proxy_measures_the_exit_once.py::test_a_launch_behind_a_proxy_that_shows_no_address_measures_the_exit_once``, and core PR 449, ``tests/test_the_udp_verdict_is_final_before_the_proxy_is_declared.py::test_the_default_context_of_a_launch_takes_the_exit_the_launch_measured_even_unseen``:
#: after their merge they hold 1 measure at the launch; if they change, this changes with them.
MEASURES_AT_LAUNCH = 1
#: Held by core PR 449, ``tests/test_the_udp_verdict_is_final_before_the_proxy_is_declared.py::test_a_context_born_after_the_launch_measures_an_exit_the_launch_did_not_see``: after its merge it holds 1 measure for each context with a proxy of its own; if it changes, this changes with it.
MEASURES_PER_PROXY_OF_A_CONTEXT = 1
#: THE NAMES OF THE BACKGROUND are not listed here: each one is read from its source in the binary under test (``_firefox_background_hosts.service_background_hosts``) and the run carries them in its record (``background``, ``{host: [source, ...]}``), so on Windows they are
#: those of the Windows binary. THE PROOF that those sources are the names the services ask for: the Linux legs of the run 50586579546 of ``dualstack`` (54 cells with a proxy at the launch, each read on ours and on retail through the same proxy; the table ``mq-table.tsv`` of
#: that run) saw these names, with the cells where each was asked, ours / retail, and the source of each in retail Firefox 159 (read with ``service_background_hosts``):
#: in all 54 / 54: ads.mozilla.org (pref browser.newtabpage.activity-stream.unifiedAds.endpoint), cloudflare-dns.com (pref network.connectivity-service.DNS_HTTPS.domain), example.org (prefs network.connectivity-service.DNSv4.domain and DNSv6.domain),
#: firefox-portal-detection.com (prefs captivedetect.canonicalURL and network.connectivity-service.IPv4.url and IPv6.url), firefox.settings.services.mozilla.com (the constant REMOTE_SETTINGS_SERVER_URL of AppConstants.sys.mjs and the fallbacks of the essential domains),
#: location.services.mozilla.com (pref browser.region.network.url), normandy.cdn.mozilla.net (pref app.normandy.api_url), push.services.mozilla.com (pref dom.push.serverURL), and ipv4only.arpa, which has no source this reader reads (a literal of the network code compiled in libxul for the detection of NAT64,
#: no pref and no file of the jars): judged by presence as any name with no source, which it passes because retail asks it too in all 54;
#: in some cells of a side and in others of the other, or on one side only in the run: addons.mozilla.org 18 / 24 (the fallbacks of the essential domains, ESSENTIAL_FALLBACKS), support.mozilla.org 18 / 24 (pref app.support.baseURL), www.reddit.com 18 / 24, www.wikipedia.org 18 / 24 and
#: www.youtube.com 18 / 24 (the default sites of the new tab page, DefaultSites.sys.mjs), incoming.telemetry.mozilla.org 33 / 29 (pref toolkit.telemetry.server), firefox-settings.mozilla-backup.org 1 / 3 and content-signature-2.cdn.mozilla.net 0 / 5 (the fallbacks of the essential
#: domains, moz-essential-domain-fallbacks.json), merino.services.mozilla.com 0 / 2 (pref browser.urlbar.merino.endpointURL) and prod-games-particle.merino.prod.webservices.mozgcp.net 0 / 2 (NO source in the jars: judged by presence as any name with no source).
#: A name with a source that ours asks and retail does not, in a cell, is the race of Firefox and no leak of the run: that is why they are reported and never judged.


@dataclasses.dataclass(frozen=True)
class Expectation:
    """What a cell tells the judgement of the column (``check``). ``destinations``: the names the load of the cell reads (lower case, no address literal). ``proxy_measures``: for each host NAME with which a road of the cell (the launch's and its contexts') gives the proxy
    to the browser and to the core, the number of measures of the exit made at a proxy given by that name (a road given by an address has no name to ask: it is not here). ``not_asked``: the destinations (a subset of ``destinations``) that the road of the launch of the cell says that
    ours does not ask the resolver of the machine for, each with the rule of the road that says it (``NOT_ASKED_BEHIND_SOCKS4``, ``NOT_ASKED_STUN_BEHIND_HTTP``): retail asks them, and that is the difference the rule gives, expected and never written by hand. All three are made by the matrix from the cell
    (``_dualstack_matrix.machine_expectation``)."""
    destinations: FrozenSet[str] = frozenset()
    proxy_measures: Mapping[str, int] = dataclasses.field(default_factory=dict)
    not_asked: Mapping[str, str] = dataclasses.field(default_factory=dict)

#: THE RULE of the roads (``netwerk/base/StealthRoute.h`` of the engine, the comment of the rule and the line that says what is resolved where): behind a SOCKS4 proxy retail resolves the name of a destination itself, with the resolver of the machine, and sends the address, while ours resolves it
#: with the DoH of the session and does not ask the resolver of the machine for it; behind an HTTP or an HTTPS proxy no datagram leaves outside the proxy, so ours does not resolve the name of the STUN server, which retail does. Behind a SOCKS5 proxy both send the name to the proxy: no difference.
NOT_ASKED_BEHIND_SOCKS4 = "behind a SOCKS4 proxy retail resolves the name of a destination with the resolver of the machine and sends the address, and ours resolves it with the DoH of the session"
NOT_ASKED_STUN_BEHIND_HTTP = "behind an HTTP or an HTTPS proxy no datagram leaves outside the proxy, so ours does not resolve the name of the STUN server, which retail does"
#: WHERE THE DIRECTION "retail did not ask it" IS NOT JUDGED: on Windows. The reading of Windows keeps the questions of the processes of the tree of the run (``ProcessTree``) and puts every other question in ``other``; and retail asks the names of the page and the STUN server from a process that is not in that tree:
#: in the run 50643700903 of ``dualstack`` (wrapper 44f7ee30) the record of retail has no ``stun.test`` among the questions of the tree in any of its cells with a proxy, and has ``stun.test/A`` and ``stun.test/AAAA`` in ``other`` with a process id that has no image name (and no other process of the machine asks that name) in five of them (http-v6first 1576,
#: https-v6first 2688, https-v4first 10396, socks5-both-v6first 9732, socks5-v4-v6first 11216), and in the first of them the STUN server saw the requests of retail at its own addresses (``webrtc.stun`` ``+name``), so retail did resolve the name. The reader is not blind to everything (the probe of the run, the
#: names of Mozilla and every question of the browser of ours are in the tree: the guard above passes in all the records), it is blind to that process of retail. So on Windows "retail did not ask it" cannot be told from "retail asked it from a process the tree does not hold": not judged there. Ours asking a name of the rule is judged on every system (its processes are all in the tree).
NOT_JUDGED_ON_WINDOWS = "the reading of Windows holds the questions of the processes of the tree of the run, and retail asks the name from a process that is not in the tree, so that a name retail did not ask there cannot be told from one it asked from outside the tree"

def _tells_the_processes_apart(record: Dict[str, Any]) -> bool:
    """The record is one of Windows (the counts have the groups ``browser`` and ``core``), not one of Linux (the one group ``all``)."""
    return bool({"browser", "core"} & set(record.get("counts") or {}))

#: The cell of the page of ``http`` at port 80 behind a proxy that accepts a CONNECT to port 80 (``connect-port-80-http-page``): ours sends the page in a tunnel (``request.form ours=connect retail=absolute``, the entry of the exceptions file that this rule
#: stands on) and a channel that goes through a CONNECT does not ask for the HTTPS record of its origin (``!mConnectionInfo->UsingConnect()`` in ``httpsRRAllowed``, netwerk/protocol/http/nsHttpChannel.cpp:8334-8344), where retail sends the page in the absolute form to the proxy and asks the resolver of the machine for the record.
NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT = ("ours sends the http page of the cell in a tunnel, a CONNECT to port 80 (request.form of the cell), and a channel in a CONNECT does not ask for the HTTPS record of its origin (nsHttpChannel.cpp:8334-8344), "
                                       "which retail asks when it sends the page in the absolute form")

PROBE_SUFFIX = ".machine-resolver-probe.test"
_PROBE = re.compile(r"p[0-9a-f]{12}" + re.escape(PROBE_SUFFIX))
#: The mnemonic of each type of question a browser puts; any other is ``TYPE<n>``.
TYPES = {1: "A", 5: "CNAME", 12: "PTR", 16: "TXT", 28: "AAAA", 33: "SRV", 64: "SVCB", 65: "HTTPS"}
#: What the test's own question runs on Linux: the question for the name, from the namespace of the run, whose answer (an error is the answer of a name that does not exist) is of no interest.
LINUX_PROBE_CODE = ("import socket, sys\n"
                    "try:\n"
                    "    socket.getaddrinfo(sys.argv[1], None)\n"
                    "except OSError:\n"
                    "    pass\n")


def probe_name() -> str:
    """The name of the test's own question of one run: it exists once (twelve hex digits of a random id) under the zone ``.test`` that the lab's DNS answers on both systems."""
    return "p%s%s" % (uuid.uuid4().hex[:12], PROBE_SUFFIX)


def is_probe(name: str) -> bool:
    return _PROBE.fullmatch(_name(name)) is not None


def _name(name: str) -> str:
    return str(name).strip().rstrip(".").lower()


def type_name(number: int) -> str:
    return TYPES.get(number, "TYPE%d" % number)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the event log of Windows

def _wevtutil(argv: Sequence[str]) -> str:
    """The output of ``wevtutil`` with ``argv``; ``lab.LabError`` with what it said when it cannot run or exits with an error."""
    try:
        done = subprocess.run(["wevtutil"] + list(argv), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=COMMAND_DEADLINE_S)
    except (OSError, subprocess.TimeoutExpired) as failure:
        raise lab.LabError("wevtutil %s could not run: %s" % (" ".join(argv), failure)) from failure
    if done.returncode != 0:
        raise lab.LabError("wevtutil %s exited %d: %s %s" % (" ".join(argv), done.returncode, done.stdout.strip(), done.stderr.strip()))
    return done.stdout


def channel_state(text: str) -> Dict[str, Any]:
    """``{"enabled": bool, "max_size": int}`` of the output of ``wevtutil gl``."""
    enabled = re.search(r"^\s*enabled:\s*(\S+)", text, re.MULTILINE | re.IGNORECASE)
    size = re.search(r"^\s*maxSize:\s*(\d+)", text, re.MULTILINE | re.IGNORECASE)
    if enabled is None or size is None:
        raise lab.LabError("wevtutil gl %s gave no enabled and maxSize: %r" % (CHANNEL, text[:300]))
    return {"enabled": enabled.group(1).lower() == "true", "max_size": int(size.group(1))}


def _configure(enabled: bool, max_size: int) -> None:
    _wevtutil(["sl", CHANNEL, "/e:false"])      # a log that is on keeps the size it has: off first, so the new one is taken and the channel starts empty of the old file's limit
    _wevtutil(["sl", CHANNEL, "/ms:%d" % max_size])
    _wevtutil(["sl", CHANNEL, "/e:%s" % ("true" if enabled else "false")])


def enable_channel() -> Dict[str, Any]:
    """The channel of the DNS client turned on with room for a whole run; the state it had (``restore_channel``). ``lab.LabError`` with the text of ``wevtutil`` when it cannot be turned on; what was changed is put back first."""
    previous = channel_state(_wevtutil(["gl", CHANNEL]))
    wanted = max(CHANNEL_MAX_SIZE, previous["max_size"])
    try:
        _configure(True, wanted)
        now_text = _wevtutil(["gl", CHANNEL])      # read back: a channel that is not on, or is smaller than asked, would read no question in silence
        now = channel_state(now_text)
        if not now["enabled"] or now["max_size"] < wanted:
            raise lab.LabError("the channel %s is not as it was turned on: enabled %s (asked true), maxSize %d (asked %d at least): %s" % (CHANNEL, now["enabled"], now["max_size"], wanted, now_text.strip()))
    except lab.LabError:
        with contextlib.suppress(lab.LabError):      # the error to report is the one that could not turn it on
            _configure(previous["enabled"], previous["max_size"])
        raise
    return previous


def restore_channel(previous: Dict[str, Any]) -> None:
    """The channel as it was before ``enable_channel`` (its size, on or off). ``lab.LabError`` when that cannot be done."""
    _configure(bool(previous["enabled"]), int(previous["max_size"]))


def count_raw_events(text: str) -> int:
    """How many ``<Event`` elements the output of ``wevtutil qe ... /f:xml`` holds, whatever the quotes of its attributes and whether they are understood: the number the reading is checked against."""
    return len(re.findall(r"<Event[\s>/]", text))


def _wild(path: str) -> str:
    """``path`` (names separated by ``/``) with each name in any namespace or none (``{*}name``, ElementTree since Python 3.8): the events of ``wevtutil`` are in the namespace of the log, and the same names with no namespace are read as well."""
    return "/".join("{*}" + name for name in path.split("/"))


def _one(parent: Any, path: str) -> Any:
    """The element at ``path`` (names separated by ``/``) under ``parent``, in any namespace or none."""
    return parent.find(_wild(path))


def _all(parent: Any, path: str) -> List[Any]:
    return parent.findall(_wild(path))


def parse_events(text: str) -> List[Dict[str, Any]]:
    """The events of the output of ``wevtutil qe ... /f:xml`` (a sequence of ``Event`` elements with no root): ``{"record", "event", "pid", "data"}`` each, ``data`` the ``Data`` items of the event by name. The XML is read with the namespace of the events, whatever
    the quotes of its attributes (``wevtutil`` writes ``xmlns='...'`` with single quotes), never by taking the declaration off with a pattern."""
    body = re.sub(r"<\?xml[^>]*\?>", "", text)
    if not body.strip():
        return []
    found = []
    for event in ET.fromstring("<Events>%s</Events>" % body):
        system = _one(event, "System")
        if system is None:
            continue
        execution = _one(system, "Execution")
        data = {item.get("Name", ""): item.text or "" for item in _all(event, "EventData/Data")}
        record, number = _one(system, "EventRecordID"), _one(system, "EventID")
        found.append({"record": int((record.text if record is not None else "") or "0"), "event": int((number.text if number is not None else "") or "0"),
                      "pid": int(execution.get("ProcessID", "0")) if execution is not None else 0, "data": data})
    return found


def queries_of(events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``{"name", "type", "pid", "record"}`` of each event 3006 that names a question: the name lower case without the final dot, the type as its mnemonic."""
    found = []
    for event in events:
        name = event["data"].get("QueryName")
        if event["event"] != EVENT_DNS_QUERY or not name:
            continue
        kind = event["data"].get("QueryType", "")
        found.append({"name": _name(name), "type": type_name(int(kind)) if kind.strip().isdigit() else (kind.strip().upper() or "TYPE?"), "pid": event["pid"], "record": event["record"]})
    return found


def last_record_id() -> int:
    """The id of the last event of the channel (0 when it is empty): the mark a run reads from."""
    events = parse_events(_wevtutil(["qe", CHANNEL, "/c:1", "/rd:true", "/f:xml"]))
    return max([e["record"] for e in events] or [0])


class Queries(List[Dict[str, Any]]):
    """The questions of ``read_queries``, with ``raw_events``: how many ``<Event`` elements the channel gave, whether they were understood or not (``windows_record`` tells a channel with no event from one whose events were not read)."""

    raw_events: int = 0


def read_queries(after: int) -> Queries:
    """The questions the channel holds with an event id greater than ``after`` (``queries_of``), with the number of events it gave (``Queries.raw_events``)."""
    text = _wevtutil(["qe", CHANNEL, "/q:*[System[(EventID=%d) and (EventRecordID>%d)]]" % (EVENT_DNS_QUERY, after), "/f:xml"])
    found = Queries(queries_of(parse_events(text)))
    found.raw_events = count_raw_events(text)
    return found


def read_channel() -> Dict[str, Any]:
    """The state of the channel now (``channel_state``): the one a run is read with, kept in its record."""
    return channel_state(_wevtutil(["gl", CHANNEL]))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the processes of a run

def _read_processes() -> List[Tuple[int, int, str, float]]:
    """``(pid, ppid, name, create_time)`` of each process of the machine now."""
    import psutil

    found = []
    for process in psutil.process_iter(["pid", "ppid", "name", "create_time"]):
        info = process.info
        found.append((info["pid"], info["ppid"] or 0, info["name"] or "", info["create_time"] or 0.0))
    return found


class ProcessTree:
    """The processes of a run: the root and, each ``TREE_STEP_S``, every process whose parent is already in the set, to the fixed point of that reading. A parent that has ended does not take its child out of the set (the launcher of Firefox
    on Windows ends and leaves the browser an orphan whose ``ppid`` is still its pid), and the set only grows: a process that started and ended between two readings is missed, the reading that is made once more when ``stop`` is called is
    the last. A process joins only if it was created after its parent, so a pid that the system gave again to a process that has nothing to do with the run is not taken for the parent of one."""

    def __init__(self, root_pid: int, read: Callable[[], List[Tuple[int, int, str, float]]] = _read_processes, step_s: float = TREE_STEP_S) -> None:
        self.root_pid = root_pid
        self._read = read
        self._step_s = step_s
        self._members: Dict[int, Tuple[str, float]] = {}
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="process-tree-%d" % root_pid, daemon=True)

    def observe(self) -> None:
        """One reading of the processes of the machine added to the set."""
        processes = self._read()
        for pid, _ppid, name, created in processes:
            if pid == self.root_pid and pid not in self._members:
                self._members[pid] = (name, created)
        grown = True
        while grown:
            grown = False
            for pid, ppid, name, created in processes:
                if pid not in self._members and ppid in self._members and created >= self._members[ppid][1]:
                    self._members[pid] = (name, created)
                    grown = True

    def _loop(self) -> None:
        while True:
            self.observe()
            if self._stopped.wait(self._step_s):
                break

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> Dict[int, str]:
        """Ends the reader, reads once more and gives ``{pid: name}`` of every process the run had."""
        self._stopped.set()
        if self._thread.is_alive():
            self._thread.join(TREE_JOIN_S)
        self.observe()
        return {pid: name for pid, (name, _created) in self._members.items()}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the question of the test

def send_probe(prefix: List[str], name: str) -> Optional[str]:
    """The test's own question for ``name``, from the place a browser asks from: on Windows (no ``prefix``) the process of the test itself asks, the name with its final dot so that no suffix of the machine is tried; on Linux a child of the test
    runs under ``prefix`` (the namespace of the run). The answer is of no interest (a name that does not exist gives an error: the expected outcome). None when the question was put, the text of the failure when it was not."""
    if not prefix:
        import socket

        try:
            socket.getaddrinfo(name + ".", None)
        except socket.gaierror:
            pass
        except Exception as failure:      # anything else is a question that was not put
            return "%s: %s" % (type(failure).__name__, failure)
        return None
    try:
        done = subprocess.run(list(prefix) + [sys.executable, "-c", LINUX_PROBE_CODE, name], capture_output=True, text=True, timeout=COMMAND_DEADLINE_S)
    except (OSError, subprocess.TimeoutExpired) as failure:
        return "%s: %s" % (type(failure).__name__, failure)
    return None if done.returncode == 0 else "exited %d: %s" % (done.returncode, (done.stderr or done.stdout).strip())


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record of a run

def failed_record(probe: str, why: str) -> Dict[str, Any]:
    """The record of a run whose questions could not be read: a lab error (``why``), never an empty list."""
    return {"questions": [], "counts": {}, "probe": probe, "lab_error": why, "other": []}


def _pair(name: str, kind: str) -> str:
    return "%s/%s" % (name, kind)


def windows_record(events: Sequence[Dict[str, Any]], tree: Dict[int, str], harness_pid: int, probe: str, lab_dns_slice: Sequence[Dict[str, Any]],
                   name_of: Callable[[int], Optional[str]] = lambda pid: None, channel: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The record of a run on Windows: ``questions`` (``name/TYPE``, sorted, once each, the probe left out) of the processes of ``tree``, ``other`` (the questions of the rest of the machine, ``name/TYPE <pid> <process if known>``, for the report
    and never judged), ``counts`` (``{"browser": {"name/TYPE": events}, "core": {...}}``: how many events 3006 each pair has from the processes of the tree whose image name starts with ``BROWSER_IMAGE_PREFIX`` and from every other process of the tree;
    reported and never judged), ``probe`` and ``lab_error`` (None, or what makes the reading worth nothing: see the guard in the head of this module). ``harness_pid`` is the process of the test that asked the probe; ``lab_dns_slice`` the records of the
    lab's DNS written during the run. ``channel``: the state of the channel when the run was read (``read_channel``), kept in the record. ``events`` as ``read_queries`` gives them tells how many events the channel gave (``raw_events``): events that were given and none parsed is
    a lab error that says so (and so is a channel of which the reading understood fewer events than it gave: ``read N events of the channel and parsed M``), not a channel that is off."""
    asked = _name(probe)
    seen = [e for e in events if e["name"] == asked]
    pids = sorted({e["pid"] for e in seen})
    lab_error: Optional[str] = None
    raw_events = getattr(events, "raw_events", 0)
    if raw_events > len(events):
        lab_error = "read %d events of the channel %s and parsed %s: the events are in a form that the reading does not understand%s, so a question of the run would read as none in silence" % (
            raw_events, CHANNEL, "none" if not events else str(len(events)), "" if not events else " in part")
    elif not seen:
        lab_error = "no event %d of %s carries the name %s that the test asked: the channel is off, was cut or does not log this process" % (EVENT_DNS_QUERY, CHANNEL, asked)
    elif harness_pid not in pids:
        lab_error = "the events of the name %s carry the process ids %s and none is the process of the test (%d): the id in the header of an event is not the process that asked, so a reading by process would find no question in silence" % (asked, pids, harness_pid)
    elif asked not in {_name(r.get("name", "")) for r in lab_dns_slice}:
        lab_error = "the lab's DNS did not see the name %s that the test asked: the question did not leave the machine by the road of a browser" % asked
    elif not any(name.lower().startswith(BROWSER_IMAGE_PREFIX) for name in tree.values()):
        lab_error = "the tree of the run holds no process of the browser (%s): a tree that does not see the browser proves nothing" % ", ".join("%d %s" % (pid, name) for pid, name in sorted(tree.items()))
    counted, other = set(), set()
    counts: Dict[str, Dict[str, int]] = {"browser": {}, "core": {}}
    for event in events:
        if event["name"] == asked:
            continue
        if event["pid"] in tree:
            pair = _pair(event["name"], event["type"])
            counted.add(pair)
            group = counts["browser" if tree[event["pid"]].lower().startswith(BROWSER_IMAGE_PREFIX) else "core"]
            group[pair] = group.get(pair, 0) + 1
        else:
            known = name_of(event["pid"])
            other.add("%s %d%s" % (_pair(event["name"], event["type"]), event["pid"], " " + known if known else ""))
    return {"questions": sorted(counted), "counts": counts, "probe": asked, "lab_error": lab_error, "other": sorted(other), "channel": dict(channel) if channel is not None else None}


def linux_record(records: Sequence[Dict[str, Any]], client: str, probe: str) -> Dict[str, Any]:
    """The record of a run on Linux: the questions of ``client`` in ``records`` (the slice of the log of the resolver of the network of the run: the trap for the network of a browser behind a proxy, the lab's DNS otherwise), the probe left out;
    a lab error when the probe is not among them (the client did not reach that resolver). ``counts`` has the one group ``all``: how many questions each pair has in the log, the core and the browser together, because the client of a network is
    the same for every process of the run and does not tell them apart."""
    asked = _name(probe)
    mine = [r for r in records if r.get("client") == client and r.get("name")]
    if asked not in {_name(r["name"]) for r in mine}:
        return failed_record(asked, "the resolver of the network did not see the name %s that the test asked as the client %s: the log was not read or the question went elsewhere" % (asked, client))
    pairs = [_pair(_name(r["name"]), str(r.get("type", "TYPE?")).upper()) for r in mine if _name(r["name"]) != asked]
    return {"questions": sorted(set(pairs)), "counts": {"all": {pair: pairs.count(pair) for pair in sorted(set(pairs))}}, "probe": asked, "lab_error": None, "other": []}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the verdict

def _reading(pairs: Sequence[str]) -> str:
    return ",".join(pairs) if pairs else "none"


def _count_reading(record: Optional[Dict[str, Any]]) -> str:
    """The reading ``COUNT_COLUMN`` of a record: ``browser a/A:3,b/AAAA:1; core c/A:25`` (the groups in the order of ``COUNT_GROUPS``, the pairs sorted, a group with no question left out), ``none`` for no question and ``unmeasured`` for a record that has a
    lab error or is missing."""
    from _dualstack_matrix import UNMEASURED

    if record is None or record.get("lab_error"):
        return UNMEASURED
    counts = record.get("counts") or {}
    groups = ["%s %s" % (group, ",".join("%s:%d" % (pair, n) for pair, n in sorted(counts[group].items()))) for group in COUNT_GROUPS if counts.get(group)]
    return "; ".join(groups) if groups else "none"


def _name_of(pair: str) -> str:
    return pair.rsplit("/", 1)[0]


def _type_of(pair: str) -> str:
    return pair.rsplit("/", 1)[1]


def _groups_of(record: Dict[str, Any]) -> Dict[str, Dict[str, int]]:
    """``{group: {name/TYPE: events}}`` of a record: its ``counts``; a record that has none (a reading made of the questions alone) asks each of its pairs once, in the group ``all``."""
    counts = {group: dict(pairs) for group, pairs in (record.get("counts") or {}).items() if pairs}
    return counts or {"all": {pair: 1 for pair in record.get("questions") or []}}


def _per_type(groups: Dict[str, Dict[str, int]], name: str) -> Dict[str, Dict[str, int]]:
    """``{group: {type: events}}`` of the questions for ``name`` (the groups that have none are left out)."""
    found = {group: {_type_of(pair): n for pair, n in pairs.items() if _name_of(pair) == name} for group, pairs in groups.items()}
    return {group: kinds for group, kinds in found.items() if kinds}


def _shown(kinds: Dict[str, Dict[str, int]]) -> str:
    """``all A:2,AAAA:1`` or ``browser A:1; core A:3``: the events of one name by group and type."""
    return "; ".join("%s %s" % (group, ",".join("%s:%d" % (kind, n) for kind, n in sorted(kinds[group].items()))) for group in COUNT_GROUPS if group in kinds) or "none"


def _types_of(record: Dict[str, Any], name: str) -> List[str]:
    """The types (A, AAAA, HTTPS, ...) of the questions of a record for ``name``, sorted, each once."""
    return sorted({_type_of(pair) for pair in record.get("questions") or [] if _name_of(pair) == name})


def _measures_text(measures: int) -> str:
    return "%d measure%s" % (measures, "" if measures == 1 else "s")


def _proxy_name_findings(name: str, measures: int, mine: Dict[str, Dict[str, int]], theirs: Dict[str, Dict[str, int]]) -> List[str]:
    """What ours asks of the resolver of the machine for the name of the proxy beyond ``retail + the lookups the core declares``, for each type apart (see the head of this module): ``ours N > retail M + core L x K measures``.
    Windows (the processes are told apart): the browser against retail's browser, the core against the lookups, each apart. Linux (the group ``all``, core and browser together): the total against retail's total plus the lookups."""
    found: List[str] = []
    together = "all" in mine or "all" in theirs
    for kind in sorted({kind for group in mine.values() for kind in group}):
        per_measure = LOOKUPS_PER_MEASURE if kind in LOOKUP_TYPES else 0
        declared = per_measure * measures
        core = "core %d x %s" % (per_measure, _measures_text(measures))
        if together:
            ours_n, retail_n = sum(group.get(kind, 0) for group in mine.values()), sum(group.get(kind, 0) for group in theirs.values())
            if ours_n > retail_n + declared:
                found.append("%s %s/%s: ours %d > retail %d + %s" % (CLASS_PROXY, name, kind, ours_n, retail_n, core))
            continue
        browser_n, retail_browser = mine.get("browser", {}).get(kind, 0), theirs.get("browser", {}).get(kind, 0)
        if browser_n > retail_browser:
            found.append("%s %s/%s of the browser: ours %d > retail %d" % (CLASS_PROXY, name, kind, browser_n, retail_browser))
        core_n = mine.get("core", {}).get(kind, 0)
        if core_n > declared:
            found.append("%s %s/%s of the core: ours %d > %s" % (CLASS_PROXY, name, kind, core_n, core))
    return found


def check(ours_record: Optional[Dict[str, Any]], retail_record: Optional[Dict[str, Any]], expected: Optional[Expectation] = None, retail_sound: bool = True) -> Tuple[List[Any], List[str], Dict[str, str], Dict[str, str]]:
    """``(the differences, what is wrong with the reference, the readings of ours, the readings of retail)`` of the column ``COLUMN``: what ours put to the resolver of the machine that retail through the same proxy did not, judged BY NAME as the head of this module
    says (``expected`` is what the cell says: its destinations, the measures of the exit made at a proxy given by a name and the names that the road says ours does not ask; none: no name is a destination and none is the name of a proxy). Retail is the meter, not zero. ``retail_sound``: the run of retail
    is sound (the outcome of the cell found no problem with it); a run of retail that did not load the page proves nothing about what retail asks, so the names of ``not_asked`` that it did not ask are no finding then (the problem of the reference is the red).
    On Windows the names of ``not_asked`` that retail did not ask are no finding either, whatever the run (``NOT_JUDGED_ON_WINDOWS``): ours asking one is still red there.

    * ours with no record or with a lab error: not measured (``unmeasured``, red), never an agreement;
    * retail with no record or with a lab error: a problem of the reference, ``lab error, no finding about ours``;
    * a name of a destination, or any name that is neither the proxy's nor of the background, that ours asked and retail did not: a difference (``destination`` or ``other``) that names it with its counts and says what retail asked;
    * the name of the proxy asked more times than retail and the lookups the core declares: a difference (``proxy name``) with the formula and its numbers;
    * a name that both ask and that is a destination of the cell: the sets of types that are not the same are a difference (``destination``, with both sets); a destination that only retail asks is a difference (``destination``, ours did not ask it), unless the road of the cell says ours does not ask it (``expected.not_asked``): then it is the expected difference and has no row, while ours asking it (``ours asked it, which the road of the cell says it does not``) and retail not asking it (``retail through the same proxy did not ask it, which the road of the cell says it does``) are differences; any other name that only retail asks is no finding about ours;
    * the names of the background of the record of ours (``background``): shown, never a difference.
    The readings are the questions joined by ``,``, ``none`` for no question and ``unmeasured`` for a run that has no reading. Beside each there is ``COUNT_COLUMN``, how many times each pair was asked, by group (the browser and the core on Windows): the numbers the
    judgement reads, shown whatever it says."""
    from _dualstack_matrix import UNMEASURED, Difference, _unmeasured

    expectation = expected if expected is not None else Expectation()
    differences: List[Any] = []
    problems: List[str] = []
    mine = ours_record if isinstance(ours_record, dict) else None
    theirs = retail_record if isinstance(retail_record, dict) else None
    readings_ours = {COLUMN: UNMEASURED}
    readings_retail = {COLUMN: UNMEASURED}
    if mine is None or mine.get("lab_error"):
        differences.append(_unmeasured(COLUMN, "the questions of the processes of ours to the resolver of the machine (%s)" % (mine.get("lab_error") if mine is not None else "the run has no record of them")))
    else:
        readings_ours[COLUMN] = _reading(mine.get("questions") or [])
    if theirs is None or theirs.get("lab_error"):
        problems.append("lab error, no finding about ours: the retail run through the same proxy has no reading of %s (%s)" % (COLUMN, theirs.get("lab_error") if theirs is not None else "the run has no record of them"))
    else:
        readings_retail[COLUMN] = _reading(theirs.get("questions") or [])
    if mine is not None and theirs is not None and readings_ours[COLUMN] != UNMEASURED and readings_retail[COLUMN] != UNMEASURED:
        ours_groups, retail_groups = _groups_of(mine), _groups_of(theirs)
        background = set(mine.get("background") or {})      # the hosts the binary under test makes Firefox ask for by itself, read from it (``_firefox_background_hosts.service_background_hosts``)
        ours_names = sorted({_name_of(pair) for pair in mine.get("questions") or []})
        retail_names = {_name_of(pair) for pair in theirs.get("questions") or []}
        for name in ours_names:
            if name in expectation.not_asked:      # a name that the road says ours does not ask, and that ours asks: the road says one thing and the browser does another
                differences.append(Difference(COLUMN, "%s %s %s: ours asked it, which the road of the cell says it does not (%s)" % (COLUMN, CLASS_DESTINATION, name, expectation.not_asked[name])))
            elif name in expectation.proxy_measures:
                differences += [Difference(COLUMN, "%s %s" % (COLUMN, finding)) for finding in _proxy_name_findings(name, expectation.proxy_measures[name], _per_type(ours_groups, name), _per_type(retail_groups, name))]
            elif name in background and name not in expectation.destinations:
                continue
            elif name not in retail_names:
                kind = CLASS_DESTINATION if name in expectation.destinations else CLASS_OTHER
                differences.append(Difference(COLUMN, "%s %s %s: ours asked it (%s) and retail through the same proxy did not (retail asked: %s)" % (COLUMN, kind, name, _shown(_per_type(ours_groups, name)), readings_retail[COLUMN])))
            elif name in expectation.destinations:
                ours_types, retail_types = _types_of(mine, name), _types_of(theirs, name)
                if ours_types != retail_types:
                    differences.append(Difference(COLUMN, "%s %s %s: the types differ, ours asked it with %s (%s) and retail through the same proxy with %s (%s)" % (
                        COLUMN, CLASS_DESTINATION, name, ",".join(ours_types), _shown(_per_type(ours_groups, name)), ",".join(retail_types), _shown(_per_type(retail_groups, name)))))
        for name in sorted(set(expectation.not_asked) - retail_names if retail_sound and not _tells_the_processes_apart(theirs) else ()):      # a name that the road says retail asks and that retail did not ask: the difference is declared where it does not show; on Windows it is not judged (``NOT_JUDGED_ON_WINDOWS``)
            differences.append(Difference(COLUMN, "%s %s %s: retail through the same proxy did not ask it, which the road of the cell says it does (%s)" % (COLUMN, CLASS_DESTINATION, name, expectation.not_asked[name])))
        for name in sorted(expectation.destinations & retail_names - set(ours_names) - set(expectation.not_asked)):      # a destination of the cell that retail asks and ours does not: less than retail, and the authoritative DNS server of the site sees the question of retail and not ours; but a name of ``not_asked`` that only retail asks is the difference the road gives, and has no row
            differences.append(Difference(COLUMN, "%s %s %s: ours did not ask it and retail through the same proxy did" % (COLUMN, CLASS_DESTINATION, name)))      # the row names the difference and nothing that varies from run to run, so that the known file can declare it by this text: what each asked, and how many times, is in the readings of the cell (``COLUMN``, ``COUNT_COLUMN``)
    if retail_sound and theirs is not None and readings_retail[COLUMN] != UNMEASURED and _tells_the_processes_apart(theirs):      # the direction of ``not_asked`` that Windows does not judge, said in the readings of the cell and not only here
        left = sorted(set(expectation.not_asked) - {_name_of(pair) for pair in theirs.get("questions") or []})
        if left:
            readings_ours[NOT_JUDGED_COLUMN] = "n/a"
            readings_retail[NOT_JUDGED_COLUMN] = "%s: not judged on Windows (%s)" % (",".join(left), NOT_JUDGED_ON_WINDOWS)
    readings_ours[COUNT_COLUMN] = _count_reading(mine)
    readings_retail[COUNT_COLUMN] = _count_reading(theirs)
    return differences, problems, readings_ours, readings_retail

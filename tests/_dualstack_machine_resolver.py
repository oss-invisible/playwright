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
  THE PING PROCESSES (``GROUP_PINGS``) add to that, when the tree of the run was read (``record["processes"]``): one question of each of A and AAAA for each ``firefox --backgroundtask pingsender`` process of the tree, on Windows judged for the ping group alone (their questions are not the
  browser's), on Linux added to the total. Retail is closed as a user closes it (``_dualstack_cells.close_retail``), so its close and its pings run as ours do. The number of ping processes does not come from the polling alone: a process of the browser whose command line was not read (it ended first) is counted in ``processes[UNREAD]`` and an excess beyond retail and the groups is then NOT MEASURED, never a difference of ours; on Linux the test is the subreaper of the tree (``become_subreaper``, ``tree_for_run``), so the orphan of a ping process stays in it. THE GENERATOR OF THE SECURITY STATE (``GROUP_GENERATOR``) asks none for a proxy (red if it does), and a name that only it or a ping process asks is theirs and not ``other``.
  A group that is declared and gone is red: the lookups of the measures always (the core asks the name of the proxy at least once for each measure); the pings and the generator only where the rule of the cell says the run has them (``Expectation.pings_expected``, ``generator_expected``), which the matrix does not say: the
  close of ours may cut the pings before they start, and the generator runs once for each cache.
* ANY OTHER NAME (not a destination, not the proxy, not of the background): by PRESENCE as the destinations, the class ``other``.
* THE QUESTIONS OF THE TTL (``TTL_COLUMN``, read only where the events carry ``QueryOptions``): on Windows each entry of the cache of necko is not one event for each type but three (the resolution, and the "second async lookup for TTL": one more ``getaddrinfo`` and one ``DnsQuery_A`` with
  ``DNS_QUERY_DONT_RESET_TTL_VALUES``, 0x100000), and each renewal of an entry adds two (the lab's TTL is 1 s), so the count of events measured the time of the run and not the product (run 50841789782: ping 9 > 1 x 3, browser 8 > 5). Every count above is of the ENTRIES: the events with no
  flag minus the events with it; the events with it are the declared group of the questions of the TTL, shown in the reading with the renewals beyond the first, and red when an entry of a Firefox group has none, when one has no entry, or when an event with the flag is of a type that is not A or
  AAAA. The source is Mozilla's: ``nsHostResolver.cpp:1665-1681``, ``GetAddrInfo.cpp:418-441`` and ``:140-158`` (``:150-156``: the flag), ``StaticPrefList.yaml:15822-15828`` (``network.dns.get-ttl``). Linux has no such question: it is read as it was.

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
and the number of the process that asked is the ``ProcessID`` of ``System/Execution`` in the header (as ``scripts/ci_runner_dns_names.py`` read them, ``15299c14``), at the time ``System/TimeCreated@SystemTime`` of the same header. A reading that was given events and parsed none is a lab error that says so (``windows_record``), and the channel that was turned on is read back (``enable_channel``).

WHERE EACH SYSTEM READS THEM. Linux: the questions of the client of the run in the log of the resolver of its network (the trap of the lab for the network of a browser behind a proxy, the lab's DNS otherwise); the namespace of the run has one client, so
the client says whose question it is. Windows: the lab's DNS is the one resolver of the whole machine and writes the client ``unknown`` for every process, so it cannot say who asked; the questions are read from the event log of the DNS
client of the system itself (``CHANNEL``, event 3006, the name, the type and, in the header of the event, the id of the process that asked), and the questions that count are those of the processes of the tree of the run (``ProcessTree``),
which starts at the executor of the run and follows every child, including the child of a parent that has already ended (the launcher of Firefox on Windows ends and leaves the browser behind it).
Windows gives the number of a process that has ended to a new one, so a process is a number AND the time of its birth (a ``Life``), and an event is of the process that had its number at the time of the event (``holder``): a question asked before the
process of the run that has the number now was born, or by a program that took the number of a process of the run, is in ``other``. The record lists the events that the number alone would have given to the run (``KEPT_OUT``), for the report, never judged.

THE GUARD. A reading of zero questions is only worth anything if the reader can see a question at all. Each run therefore begins with a question of the test itself, for a name that exists once (``probe_name``), asked by the process of the test
from the same place a browser asks from. The record of the run is a lab error, never an empty list, when: no event of the channel carries the name (the channel is off, too small or cut); the events carry it but none with the id of the process of
the test (the system wrote the id of a service that asks for the process: a slice by process would read zero in silence); the lab's DNS did not see the name either; the tree of the run holds no process whose image name starts with ``BROWSER_IMAGE_PREFIX`` (a tree that does not
see the browser proves nothing: the executor and any child, the console host or the python of the core, would read ``none`` for the browser in silence).
"""
from __future__ import annotations

import calendar
import contextlib
import dataclasses
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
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
#: The reading of the questions of the TTL (the declared group of the questions that necko asks to renew the TTL of an entry of its cache, ``DNS_QUERY_DONT_RESET_TTL_VALUES`` in their ``QueryOptions``): how many each pair has, and how many of them are renewals beyond the first. Present only where the events of the run carry ``QueryOptions``.
TTL_COLUMN = COLUMN + ".ttl"
#: ``DNS_QUERY_DONT_RESET_TTL_VALUES`` of ``windns.h``: the flag of the ``DnsQuery_A`` that necko makes for the TTL of an entry (``GetAddrInfo.cpp:150-156``, ``:418-441``): the one event 3006 of a pair that carries it is not a resolution but the question of the TTL of one.
DONT_RESET_TTL_VALUES = 0x100000
#: The reading that says which names of the road were NOT judged as asked by retail because the system is Windows (``NOT_JUDGED_ON_WINDOWS``): shown with the readings of the cell, never judged, and present only where a name was left unjudged.
NOT_JUDGED_COLUMN = COLUMN + ".not_judged"
#: The groups of ``counts`` in the order a reading tells them: the browser, the core, and ``all`` (Linux: the client of the network does not tell the core from the browser).
COUNT_GROUPS = ("browser", "ping", "generator", "core", "all")

#: THE THREE GROUPS OF QUESTIONS OF OURS THAT RETAIL DOES NOT ASK. Each is wanted by the product, is read by nothing a page can reach, and has its own count from its own source; a question of ours outside them is a difference, and a declared one that is gone is one too.
#: (a) THE MEASURE OF THE EXIT of the core: ``LOOKUPS_PER_MEASURE`` for each of A and AAAA for each measure (see the head of this module for the source and the tests).
#: (b) THE PING PROCESSES: at the close the engine starts ``firefox --backgroundtask pingsender`` for each ping to send (new-profile, event, first-shutdown: at most three), and each of them asks the resolver of the machine for the name of the proxy once for each of A and AAAA
#: (``toolkit/components/telemetry/app/StealthPingsender.sys.mjs`` ``invocation``, ``pings/StealthPingsenderRoute.sys.mjs``: the road gives the proxy BY NAME to a process whose DNS cache is empty). Retail starts ``pingsender`` (its own program, which does not read the proxy
#: of the profile), so retail has none. The NUMBER OF PROCESSES is read from the run: the processes of its tree whose command line is that of a ping (``role_of_command``), never written here.
#: (c) THE GENERATOR OF THE SECURITY STATE: the first browser of a cache of the core (``-headless -no-remote -profile <empty profile>``, ``invisible_core/_security_state_generate.py`` ``default_argv``) asks the resolver of the machine for the names of the services of Firefox and for no name of
#: a proxy: it is given none. It runs once for each cache (the state it makes is kept and copied into every profile), so a run that has none is no regression; a run that has one is read from its tree, and the names it asks are its own (reported, never ``other``).
GROUP_MEASURE, GROUP_PINGS, GROUP_GENERATOR = "exit-measure", "ping-processes", "security-state-generator"
ROLE_PING, ROLE_GENERATOR = "ping", "generator"
#: The key of ``record["machine_resolver"]["processes"]`` that counts the processes of the browser whose command line could not be read (``ProcessTree.unread``): a process that ended before the reader got to it, so that nothing says if it was a ping process, the generator or a
#: process of the browser. Its questions are in the group of the browser (Windows) or in the total (Linux), and an excess of questions beyond the declared groups, with one such process in the run, is not measured (``check``, ``name_question_findings``) and no difference of ours.
UNREAD = "unread"
#: The key of ``record["machine_resolver"]`` (Windows, a tree with its lives) with the events whose number the run had and that are of no process of the run at their time: reported, never judged.
KEPT_OUT = "kept_out_by_birth"
#: The key of the record that says, for each question given to a process of the run, its number, image, first time and the birth and end of the life it was given to.
GIVEN_TO = "given_to"
#: ``prctl(PR_SET_CHILD_SUBREAPER, 1)``: the process of the test adopts the orphans of its descendants instead of the init of the machine, so that a ping process started at the close, whose parent has ended before the tree read it, still has the test as its parent.
PR_SET_CHILD_SUBREAPER = 36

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
    #: ``pings_expected`` / ``generator_expected``: True when the rule of the cell says that the run of ours has processes of that group (a ping process, the generator), so a tree with none is the declared group gone; None (the matrix gives none) when the run may have none:
    #: the close of ours may cut the pings before they start, and the generator runs once for each cache of the core. Only read when the record of ours has its ``processes``.
    pings_expected: Optional[bool] = None
    generator_expected: Optional[bool] = None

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

#: WHERE THE DIRECTION "retail did not ask it" IS NOT JUDGED, on every system, for the rule above: retail asks the HTTPS record of the page in the absolute form only while its connectivity check does not say the network cannot resolve HTTPS records
#: (``canUseHTTPSRRonNetwork``, netwerk/protocol/http/nsHttpChannel.cpp:1025-1068: the state ``DNS_HTTPS`` of the connectivity service, set after the start of the browser by its own lookups, NOT_AVAILABLE stops the question of every channel), so whether retail asks is a
#: state of retail that no cell of ours sets: the run 50643700903 read it asked on Linux, the run 50727996117 read it asked on Windows (windows.3) and not asked on Linux (linux.2, dual.test/HTTPS missing from the questions of retail while its cloudflare-dns.com/HTTPS and
#: firefox-portal-detection.com/HTTPS are there). What is judged on every system is the side that is ours and that the entry ``request.form`` of the cell declares: ours asking the name (``ours asked it, which the road of the cell says it does not``) is a row.
RETAIL_MAY_NOT_ASK = frozenset({NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT})
RETAIL_MAY_NOT_ASK_WHY = "retail asks the HTTPS record of a page in the absolute form only while the connectivity check of the network does not say it cannot resolve them (nsHttpChannel.cpp:1025-1068), a state of retail that varies between runs"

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

def _tool(tool: str, argv: Sequence[str]) -> str:
    """The output of ``tool`` with ``argv``; ``lab.LabError`` with what it said when it cannot run or exits with an error."""
    try:
        done = subprocess.run([tool] + list(argv), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=COMMAND_DEADLINE_S)
    except (OSError, subprocess.TimeoutExpired) as failure:
        raise lab.LabError("%s %s could not run: %s" % (tool, " ".join(argv), failure)) from failure
    if done.returncode != 0:
        raise lab.LabError("%s %s exited %d: %s %s" % (tool, " ".join(argv), done.returncode, done.stdout.strip(), done.stderr.strip()))
    return done.stdout


def _wevtutil(argv: Sequence[str]) -> str:
    """``_tool`` for ``wevtutil``."""
    return _tool("wevtutil", argv)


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


def _time_of(text: str) -> Optional[float]:
    """The ``SystemTime`` of an event (UTC, ``2026-12-22T10:11:12.1234567Z``) as seconds since the epoch; None for a text that is not one."""
    read = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?Z", text.strip())
    if read is None:
        return None
    try:
        whole = calendar.timegm(time.strptime(read.group(1), "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None
    return whole + float(read.group(2) or 0)


def parse_events(text: str) -> List[Dict[str, Any]]:
    """The events of the output of ``wevtutil qe ... /f:xml`` (a sequence of ``Event`` elements with no root): ``{"record", "event", "pid", "time", "data"}`` each, ``time`` when it was written (``_time_of``, None when the event does not say), ``data`` the ``Data`` items of the event by name. The XML is read with the namespace of the events, whatever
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
        created = _one(system, "TimeCreated")
        found.append({"record": int((record.text if record is not None else "") or "0"), "event": int((number.text if number is not None else "") or "0"),
                      "pid": int(execution.get("ProcessID", "0")) if execution is not None else 0,
                      "time": _time_of(created.get("SystemTime", "")) if created is not None else None, "data": data})
    return found


def _options_of(text: str) -> Optional[int]:
    """The ``QueryOptions`` of an event 3006 as a number (the event writes it as a decimal or as ``0x...``); None for a text that is neither."""
    text = text.strip()
    if re.fullmatch(r"0[xX][0-9a-fA-F]+", text):
        return int(text, 16)
    return int(text) if text.isdigit() else None


def queries_of(events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``{"name", "type", "pid", "record", "time", "options"}`` of each event 3006 that names a question: the name lower case without the final dot, the type as its mnemonic, ``QueryOptions`` as a number (None when the event writes something that is not one;
    the key is absent when the event has no ``QueryOptions`` at all, and the record then does not say what the TTL is)."""
    found = []
    for event in events:
        name = event["data"].get("QueryName")
        if event["event"] != EVENT_DNS_QUERY or not name:
            continue
        kind = event["data"].get("QueryType", "")
        question = {"name": _name(name), "type": type_name(int(kind)) if kind.strip().isdigit() else (kind.strip().upper() or "TYPE?"), "pid": event["pid"], "record": event["record"], "time": event.get("time")}
        if "QueryOptions" in event["data"]:
            question["options"] = _options_of(event["data"]["QueryOptions"])
        found.append(question)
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


# ---------------------------------------------------------------------------------------------------------------------------------------------- the births of the processes, from the Security log of Windows

# A process that lives a few milliseconds has ended before its command line is asked of it: reading more often does not win that race. The system writes the line when the process is born, in the event 4688 of the Security log
# ("Process Creation", with the value ``ProcessCreationIncludeCmdLine_Enabled``), and ``ProcessTree`` takes from there the lines it could not read.

SECURITY_LOG = "Security"
EVENT_PROCESS_BIRTH = 4688
#: The subcategory "Process Creation" of the audit policy by its GUID: ``auditpol`` wants its name in the language of the system.
AUDIT_PROCESS_CREATION = "{0CCE922B-69AE-11D9-BED3-505054503030}"
#: The value that makes the event 4688 carry the command line, under ``HKEY_LOCAL_MACHINE``.
AUDIT_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Audit"
AUDIT_VALUE = "ProcessCreationIncludeCmdLine_Enabled"
#: How far the time of the event may be from the birth of the process it is of: the two are two readings of the clock during the creation of one process. A number the system gave again is another life, born later.
BIRTH_MATCH_S = 0.5
BIRTHS_DEADLINE_S = 60.0


@dataclasses.dataclass(frozen=True)
class Birth:
    """One event 4688: the number, the image name, the time and the command line of a process that was born."""
    pid: int
    name: str
    time: float
    command: Tuple[str, ...]


def split_command_line(line: str) -> List[str]:
    """The arguments of a command line of Windows, by ``CommandLineToArgvW``, as ``psutil`` reads the line of a living process."""
    import ctypes
    from ctypes import wintypes

    shell, kernel = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes, shell.CommandLineToArgvW.restype = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)], ctypes.POINTER(wintypes.LPWSTR)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    count = ctypes.c_int()
    found = shell.CommandLineToArgvW(line, ctypes.byref(count))
    if not found:
        raise OSError("CommandLineToArgvW failed: %d" % ctypes.get_last_error())
    try:
        return [found[index] for index in range(count.value)]
    finally:
        kernel.LocalFree(found)


def births_of(events: Sequence[Dict[str, Any]], split: Callable[[str], List[str]] = split_command_line) -> List[Birth]:
    """The ``Birth`` of each event 4688 that says when it was written and has a command line."""
    found = []
    for event in events:
        data = event["data"]
        line = data.get("CommandLine", "").strip()
        if event["event"] != EVENT_PROCESS_BIRTH or event["time"] is None or not line:
            continue
        name = data.get("NewProcessName", "").rsplit("\\", 1)[-1]
        found.append(Birth(int(data.get("NewProcessId") or "0", 0), name, event["time"], tuple(split(line))))
    return found


def birth_of(births: Sequence[Birth], pid: int, name: str, created: float) -> Optional[Birth]:
    """The record of the birth of the process ``(pid, created)``: the same number and image, written within ``BIRTH_MATCH_S`` of its birth, the nearest of those; None when there is none (the line of another life of the number is not this one's)."""
    same = [birth for birth in births if birth.pid == pid and birth.name.lower() == name.lower() and abs(birth.time - created) <= BIRTH_MATCH_S]
    return min(same, key=lambda birth: abs(birth.time - created), default=None)


def last_birth_record_id() -> int:
    """The id of the last event of the Security log (0 when it is empty): the mark the births of a run are read from."""
    events = parse_events(_wevtutil(["qe", SECURITY_LOG, "/c:1", "/rd:true", "/f:xml"]))
    return max([e["record"] for e in events] or [0])


def _births_after(after: int) -> List[Birth]:
    text = _wevtutil(["qe", SECURITY_LOG, "/q:*[System[(EventID=%d) and (EventRecordID>%d)]]" % (EVENT_PROCESS_BIRTH, after), "/f:xml"])
    try:
        return births_of(parse_events(text))
    except (ET.ParseError, ValueError, OSError) as failure:
        raise lab.LabError("the events %d of the log %s were not understood: %s" % (EVENT_PROCESS_BIRTH, SECURITY_LOG, type(failure).__name__)) from failure


def _start_marker(marker: str) -> None:
    """A process born now whose command line holds ``marker``."""
    try:
        subprocess.run(["cmd", "/d", "/c", "rem", marker], capture_output=True, timeout=COMMAND_DEADLINE_S, check=True)
    except (OSError, subprocess.SubprocessError) as failure:
        raise lab.LabError("the process of the mark could not run: %s" % failure) from failure


def read_births(after: int, deadline_s: float = BIRTHS_DEADLINE_S, read: Optional[Callable[[int], List[Birth]]] = None, start: Optional[Callable[[str], None]] = None) -> List[Birth]:
    """The births the Security log holds after the event ``after``. The reading starts a process of its own and reads until that birth is there, with its line: the log is written in the order of the events, so what was born before is there too.
    ``lab.LabError`` when it is not there at the guard."""
    marker = "born-%s" % uuid.uuid4().hex
    (start or _start_marker)(marker)
    end = time.monotonic() + deadline_s
    while True:
        births = (read or _births_after)(after)
        if any(marker in birth.command for birth in births):
            return [birth for birth in births if marker not in birth.command]
        if time.monotonic() >= end:
            raise lab.LabError("a process started now is not in the log %s with its command line after %.0f s (%d births read)" % (SECURITY_LOG, deadline_s, len(births)))
        time.sleep(0.2)


def _auditpol(argv: Sequence[str]) -> str:
    return _tool("auditpol", argv)


def _audit_value() -> Optional[int]:
    """``AUDIT_VALUE`` as it is, None when the machine does not have it."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, AUDIT_KEY, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_WOW64_64KEY) as key:
            return int(winreg.QueryValueEx(key, AUDIT_VALUE)[0])
    except FileNotFoundError:
        return None


def _set_audit_value(value: Optional[int]) -> None:
    """Writes ``AUDIT_VALUE``; None takes it away."""
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, AUDIT_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
        if value is not None:
            winreg.SetValueEx(key, AUDIT_VALUE, 0, winreg.REG_DWORD, value)
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(key, AUDIT_VALUE)


def enable_process_audit() -> Dict[str, Any]:
    """The Security log records each process that is born with its command line; the state before (``restore_process_audit``). ``lab.LabError`` when it cannot be turned on, or when a process started after it is not in the log with its line;
    what was changed is put back first."""
    folder = tempfile.mkdtemp(prefix="process-audit-")
    previous: Optional[Dict[str, Any]] = None
    try:
        backup = os.path.join(folder, "policy.csv")
        _auditpol(["/backup", "/file:%s" % backup])
        previous = {"folder": folder, "policy": backup, "command_line": _audit_value()}
        _set_audit_value(1)
        _auditpol(["/set", "/subcategory:%s" % AUDIT_PROCESS_CREATION, "/success:enable"])
        read_births(last_birth_record_id())      # read back with a process of its own: a log that holds no birth, or no line, would fill nothing in silence
    except (lab.LabError, OSError) as failure:
        if previous is not None:
            with contextlib.suppress(lab.LabError, OSError):      # the error to report is the one that could not turn it on
                restore_process_audit(previous)
        shutil.rmtree(folder, ignore_errors=True)
        raise lab.LabError("the audit of the creation of processes (event %d) could not be turned on: %s" % (EVENT_PROCESS_BIRTH, failure)) from failure
    return previous


def restore_process_audit(previous: Dict[str, Any]) -> None:
    """The audit policy and ``AUDIT_VALUE`` as they were before ``enable_process_audit``. ``lab.LabError`` when that cannot be done."""
    try:
        _set_audit_value(previous["command_line"])
        _auditpol(["/restore", "/file:%s" % previous["policy"]])
    except OSError as failure:
        raise lab.LabError("the audit of the creation of processes could not be put back: %s" % failure) from failure
    finally:
        shutil.rmtree(previous["folder"], ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the processes of a run

def _read_processes() -> List[Tuple[int, int, str, float]]:
    """``(pid, ppid, name, create_time)`` of each process of the machine now."""
    import psutil

    found = []
    for process in psutil.process_iter(["pid", "ppid", "name", "create_time"]):
        info = process.info
        found.append((info["pid"], info["ppid"] or 0, info["name"] or "", info["create_time"] or 0.0))
    return found


def _read_command(pid: int) -> Optional[List[str]]:
    """The command line of the process ``pid`` now, None when it cannot be read (it ended, or the system does not say)."""
    import psutil

    try:
        return [str(part) for part in psutil.Process(pid).cmdline()]
    except psutil.Error:
        return None


#: What ``ProcessTree`` records of a process whose command line it could not read.
STATE_ALIVE = "alive"
STATE_ZOMBIE = "zombie"
STATE_ENDED = "ended"


def _read_state(pid: int) -> str:
    """``STATE_ZOMBIE``, ``STATE_ENDED`` (the system has no process of that number any more) or ``STATE_ALIVE``."""
    import psutil

    try:
        return STATE_ZOMBIE if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE else STATE_ALIVE
    except psutil.ZombieProcess:
        return STATE_ZOMBIE
    except psutil.NoSuchProcess:
        return STATE_ENDED
    except psutil.Error:
        return STATE_ALIVE


#: The step of the clock Windows stamps the end of a process with: an event that far after a written end may still be of that process.
CLOCK_STEP_S = 0.016


class _ProcessHandle:
    """An open handle to a process of Windows: while it is open the system does not give the number of the process to another one."""

    _QUERY_LIMITED_INFORMATION, _SYNCHRONIZE, _ERROR_INVALID_PARAMETER = 0x1000, 0x00100000, 87

    def __init__(self, pid: int) -> None:
        """``ProcessLookupError`` when no process has the number any more, ``OSError`` when the system refuses it."""
        import ctypes
        from ctypes import wintypes

        self._ctypes, self._filetime = ctypes, wintypes.FILETIME
        kernel = self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.WaitForSingleObject.argtypes, kernel.WaitForSingleObject.restype = [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self._handle = kernel.OpenProcess(self._QUERY_LIMITED_INFORMATION | self._SYNCHRONIZE, False, pid)
        if not self._handle:
            error = ctypes.get_last_error()
            raise (ProcessLookupError if error == self._ERROR_INVALID_PARAMETER else OSError)("OpenProcess(%d) failed: %d" % (pid, error))

    def _times(self) -> Tuple[float, float]:
        """``(birth, exit)`` in the seconds of ``time.time``; the exit means something only for a process that has ended."""
        found = [self._filetime() for _ in range(4)]
        if not self._kernel.GetProcessTimes(self._handle, *[self._ctypes.byref(one) for one in found]):
            raise OSError("GetProcessTimes failed: %d" % self._ctypes.get_last_error())
        born, exited = (((one.dwHighDateTime << 32 | one.dwLowDateTime) - 116444736000000000) / 1e7 for one in found[:2])
        return born, exited

    def born(self) -> float:
        return self._times()[0]

    def ended(self) -> Optional[float]:
        """When the process ended, None while it runs."""
        return self._times()[1] if self._kernel.WaitForSingleObject(self._handle, 0) == 0 else None

    def close(self) -> None:
        if self._handle:
            self._kernel.CloseHandle(self._handle)
            self._handle = None


def role_of_command(name: str, command: Optional[Sequence[str]]) -> Optional[str]:
    """What a process of the tree of ours is for the groups of questions, from its image name and its command line alone: ``ROLE_PING`` for ``firefox --backgroundtask pingsender ...`` (the program of the pings, ``StealthPingsender.sys.mjs`` ``invocation``),
    ``ROLE_GENERATOR`` for the line of the generator of the security state (``-headless -no-remote -profile <profile>``, and none of what the line of a browser of the session has: ``-juggler-pipe``, a marionette flag, a ``-contentproc`` child, a background task), None for
    any other process. A process whose command line could not be read is None: it is a browser or the core, as before."""
    if not command or not name.lower().startswith(BROWSER_IMAGE_PREFIX):
        return None
    args = [str(part) for part in command[1:]]
    lowered = [part.lower() for part in args]
    for index, part in enumerate(lowered):
        if part in ("--backgroundtask", "-backgroundtask"):
            return ROLE_PING if lowered[index + 1:index + 2] == ["pingsender"] else None
    if any(part.startswith(("-juggler", "--juggler", "-marionette", "--marionette", "-contentproc", "--contentproc", "-remote-debugging", "--remote-debugging")) for part in lowered):
        return None
    return ROLE_GENERATOR if {"-headless", "-no-remote", "-profile"} <= set(lowered) else None


def _reap_child(pid: int) -> None:
    """Waits (without blocking) for the child ``pid`` of this process, so that an orphan the test adopted and that has ended does not stay a zombie. Not a child of this process, or still alive: nothing."""
    with contextlib.suppress(ChildProcessError, OSError, AttributeError):
        os.waitpid(pid, os.WNOHANG)


def become_subreaper(platform: str = sys.platform, prctl: Optional[Callable[..., int]] = None) -> bool:
    """Makes this process the adopter of the orphans of its descendants (Linux ``PR_SET_CHILD_SUBREAPER``): True when it is one. Not on another system (Windows keeps the ``ppid`` of an orphan: ``ProcessTree``), and False where the call is refused. The run of the lab is no
    namespace of processes of its own (``ip netns exec`` changes the network and the mounts only: ``_dualstack_lab.exec_prefix``), so the orphan of a process of the run goes to the nearest subreaper above it, and that is the test. ``prctl`` is the call of the C library (the test gives one)."""
    return _set_subreaper(1, platform, prctl)


def leave_subreaper(platform: str = sys.platform, prctl: Optional[Callable[..., int]] = None) -> bool:
    """Gives the role of ``become_subreaper`` back: True when this process is no adopter any more. The role is of the whole process of the tests, so a run that kept it made every later test of that process the parent of the orphans of any other (job 157899939958: the
    detached ``git`` of one test was a dead child of the process, and a test that waits for the name of its own child read that one)."""
    return _set_subreaper(0, platform, prctl)


def _set_subreaper(value: int, platform: str, prctl: Optional[Callable[..., int]]) -> bool:
    if not platform.startswith("linux"):
        return False
    if prctl is None:
        import ctypes

        try:
            prctl = ctypes.CDLL(None, use_errno=True).prctl
        except (OSError, AttributeError):
            return False
    return prctl(PR_SET_CHILD_SUBREAPER, value, 0, 0, 0) == 0


def tree_for_run(root_pid: int, linux: bool, subreaper: Callable[[], bool] = become_subreaper, leave: Callable[[], Any] = leave_subreaper, **more: Any) -> "ProcessTree":
    """The reader of the processes of the run whose root is ``root_pid``: on Linux the test is made a subreaper first and is the adopter of the tree (``ProcessTree``'s ``adopter_pid``), so a ping process whose parent ended before it was read is still in the tree; on Windows it is not asked. The tree gives the role back when it stops (``leave``)."""
    adopts = linux and subreaper()
    return ProcessTree(root_pid, adopter_pid=os.getpid() if adopts else None, release=leave if adopts else None, **more)


def _last_born(lives: Sequence[Any], at: float) -> Optional[Any]:
    found = None
    for life in lives:
        if life.created <= at:
            found = life
    return found


def holder(lives: Sequence[Any], at: float) -> Optional[Any]:
    """Who had a number at the time ``at``: of the lives of that number, in the order of their births, the last one born at ``at`` or before; None when none was born yet, or when that one had ended before ``at`` (``Life.ended``)."""
    found = _last_born(lives, at)
    ended = getattr(found, "ended", None)
    return None if ended is not None and at > ended + CLOCK_STEP_S else found


@dataclasses.dataclass(frozen=True)
class Life:
    """One process that had a number: when it was born, its image name, whether it is of the run, and its role for the groups of questions (``role_of_command``, None for a browser or the core), and when it ended (None where that was not read)."""
    created: float
    name: str
    of_the_run: bool
    role: Optional[str] = None
    ended: Optional[float] = None


class Processes(Dict[int, str]):
    """``{pid: name}`` of the processes the run had (``ProcessTree.stop``), with ``lives``: for each of those numbers every ``Life`` it had while the tree was read, in the order of their births."""

    def __init__(self, names: Mapping[int, str], lives: Mapping[int, Sequence[Life]], holds: Optional[Mapping[Tuple[int, float], Any]] = None) -> None:
        super().__init__(names)
        self.lives: Dict[int, Tuple[Life, ...]] = {pid: tuple(found) for pid, found in lives.items()}
        self._holds: Dict[Tuple[int, float], Any] = dict(holds or {})      # ``(pid, birth)``: the open handle of that process (``ProcessTree``)

    def read_ends(self) -> None:
        """Writes in ``lives`` when each held process ended; asked after the events of the channel were read, before ``close``."""
        for (pid, created), held in self._holds.items():
            ended = held.ended()
            if ended is not None:
                self.lives[pid] = tuple(dataclasses.replace(life, ended=ended) if life.created == created else life for life in self.lives[pid])

    def close(self) -> None:
        """Gives the numbers of the run back to the system."""
        holds, self._holds = self._holds, {}
        for held in holds.values():
            held.close()


@dataclasses.dataclass(frozen=True)
class _Member:
    """A life as the reader keeps it: what ``Life`` is made of."""
    created: float
    name: str
    ppid: int
    command: Optional[List[str]]
    of_the_run: bool
    #: When the command line was not read: what the system said of the process at the last try (``zombie``, ``alive``, ``ended``), and the time of that try.
    state: Optional[str] = None
    seen: float = 0.0
    #: A time the process is known to have ended by, when it had ended before a handle to it was open.
    ended: Optional[float] = None


class ProcessTree:
    """The processes of a run: the root and, each ``TREE_STEP_S``, every process whose parent is already in the set, to the fixed point of that reading. A parent that has ended does not take its child out of the set (the launcher of Firefox
    on Windows ends and leaves the browser an orphan whose ``ppid`` is still its pid), and the set only grows: a process that started and ended between two readings is missed, the reading that is made once more when ``stop`` is called is
    the last. A process is a number and the time of its birth: a number that the system gave again is a new life, and the parent of a process is the life that had its ``ppid`` when it was born, so a process that has nothing to do with the run is not taken for the parent of one. A number that was of the run and is now
    held by a process that is not of it has that life too, so that its events are not given to the run.

    The command line of each process is read when it joins (``read_command``; only the real reader of the processes of the machine reads them), so that ``roles`` can tell the processes of the pings and of the generator from the browser and the core. A process of the browser that is seen
    between its birth and the end of its ``exec`` has no line, or still its parent's: it is read again at each reading while it lives (``read_state`` says it is no zombie) and its line is empty or its parent's. A process of the browser whose
    command line could not be read (it ended first) is counted (``unread``), never put in the group of the browser in silence, with its state and how long it lived (``unread_processes``).

    ``adopter_pid`` (Linux, the process of the test made a subreaper by ``become_subreaper``): a process of the browser whose parent is the adopter and that started after the root of the tree is an orphan of the run (the ping process that the browser started at its close, whose parent ended before
    the reader saw the child) and joins the set; without it the orphan has the init of the machine as parent and is in no reading. ``reap`` (the adopted orphans that ended stay zombies of the test until it waits for them) is called once with each adopted pid when the reader ends,
    and then ``release``, once, whatever the last reading did: the process of the test adopts for the time of the run and no longer.

    ``hold`` (on Windows ``_ProcessHandle``; only the real reader of the machine opens handles) is called with each process of the run when it joins, and the handle stays open until ``Processes.close``: the number of a process that ended is not given to a process that the reader
    does not see while the events of the channel are not read. A handle whose birth is not the one that was read, or no process to open, says the process had ended: by the birth of the new holder, or by the time of the try."""

    def __init__(self, root_pid: int, read: Callable[[], List[Tuple[int, int, str, float]]] = _read_processes, step_s: float = TREE_STEP_S,
                 read_command: Optional[Callable[[int], Optional[List[str]]]] = None, adopter_pid: Optional[int] = None, reap: Optional[Callable[[int], None]] = None,
                 release: Optional[Callable[[], Any]] = None, read_state: Optional[Callable[[int], str]] = None, clock: Callable[[], float] = time.time, hold: Optional[Callable[[int], Any]] = None,
                 births: Optional[Callable[[], Sequence[Birth]]] = None) -> None:
        self.root_pid = root_pid
        self._births = births
        #: How many processes got their command line from the record of their birth, and why the records could not be read.
        self.filled = 0
        self.births_failure: Optional[str] = None
        self._read = read
        self._read_command = read_command if read_command is not None else (_read_command if read is _read_processes else (lambda pid: None))
        self._read_state = read_state if read_state is not None else (_read_state if read is _read_processes else (lambda pid: STATE_ALIVE))
        self._clock = clock
        self._adopter_pid = adopter_pid
        self._reap = reap if reap is not None else (_reap_child if read is _read_processes else (lambda pid: None))
        self._release = release if release is not None else (lambda: None)
        self._adopted: List[int] = []
        self._hold = hold if hold is not None else (_ProcessHandle if read is _read_processes and sys.platform == "win32" else (lambda pid: None))
        self._holds: Dict[Tuple[int, float], Any] = {}
        self._step_s = step_s
        self._members: Dict[int, List[_Member]] = {}      # for each number the run had, its lives in the order of their births
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="process-tree-%d" % root_pid, daemon=True)

    def _join(self, pid: int, ppid: int, name: str, created: float) -> None:
        ended = self._take_hold(pid, created)      # before the line is read: the line is then of the process that is held
        command = self._read_command(pid)
        state = None if command else self._read_state(pid)
        self._members.setdefault(pid, []).append(_Member(created, name, ppid, command, True, state, self._clock(), ended))

    def _take_hold(self, pid: int, created: float) -> Optional[float]:
        """Opens the handle of the process ``(pid, created)``; a time it is known to have ended by when it was not there any more, else None."""
        try:
            held = self._hold(pid)
        except ProcessLookupError:
            return self._clock()
        except OSError:
            return None      # the system refused: the life has no end that is known
        if held is None:
            return None
        born = held.born()
        if abs(born - created) < 0.001:
            self._holds[(pid, created)] = held
            return None
        held.close()
        return born

    def _close_holds(self) -> None:
        holds, self._holds = self._holds, {}
        for held in holds.values():
            held.close()

    def _read_again(self, now: Mapping[int, float]) -> None:
        """The command line of each living process of the browser of the run that has none, or still its parent's (it was seen before the end of its ``exec``), read once more. A zombie has no line to give and is not asked again; a reading that gives nothing
        takes nothing away from what was read before."""
        for pid, lives in self._members.items():
            member = lives[-1]
            if not member.of_the_run or now.get(pid) != member.created or member.state == STATE_ZOMBIE or not member.name.lower().startswith(BROWSER_IMAGE_PREFIX):
                continue
            parent = holder(self._members.get(member.ppid, ()), member.created)
            if member.command and (parent is None or member.command != parent.command):
                continue
            command = self._read_command(pid) or member.command
            lives[-1] = dataclasses.replace(member, command=command, state=None if command else self._read_state(pid), seen=self._clock())

    def _is_new(self, pid: int, created: float) -> bool:
        """A process not yet known: a number never seen, or one seen with an earlier birth (the system gave the number again)."""
        lives = self._members.get(pid)
        return not lives or created > lives[-1].created

    def _is_child_of_the_run(self, ppid: int, created: float, now: Mapping[int, float]) -> bool:
        """The process that had the number ``ppid`` when the child was born is of the run. ``now`` (number to birth, this reading): a later life of that number, born before the child, that the set has not taken is not yet told apart and the child waits for it."""
        parent = holder(self._members.get(ppid, ()), created)
        return parent is not None and parent.of_the_run and not parent.created < now.get(ppid, parent.created) <= created

    def _is_orphan_of_the_run(self, ppid: int, name: str, created: float) -> bool:
        """A process of the browser that the adopter took when its parent ended and that started after the root of the tree: an orphan of the run (``adopter_pid``)."""
        root = self._members.get(self.root_pid)
        return self._adopter_pid is not None and ppid == self._adopter_pid and root is not None and created >= root[0].created and name.lower().startswith(BROWSER_IMAGE_PREFIX)

    def observe(self) -> None:
        """One reading of the processes of the machine added to the set."""
        processes = self._read()      # a number that was given again is seen as such because ``ppid`` is read with it: ``psutil`` checks the identity of the process for ``Process.ppid`` and ``process_iter`` makes it anew at the next step, so ``ppid`` stays in ``_read_processes``
        now = {pid: created for pid, _ppid, _name, created in processes}
        self._read_again(now)      # before the new ones join: a process that joins in this reading has just been read
        for pid, ppid, name, created in processes:
            if pid == self.root_pid and pid not in self._members:
                self._join(pid, ppid, name, created)
        grown = True
        while grown:
            grown = False
            for pid, ppid, name, created in processes:
                if not self._is_new(pid, created):
                    continue
                if self._is_child_of_the_run(ppid, created, now):
                    self._join(pid, ppid, name, created)
                    grown = True
                elif self._is_orphan_of_the_run(ppid, name, created):
                    self._join(pid, ppid, name, created)
                    self._adopted.append(pid)
                    grown = True
        for pid, ppid, name, created in processes:      # after the fixed point, because a parent may join in the same reading: a number of the run that a process outside it holds now
            if pid in self._members and self._is_new(pid, created):
                self._members[pid].append(_Member(created, name, ppid, None, False))

    def _loop(self) -> None:
        while True:
            self.observe()
            if self._stopped.wait(self._step_s):
                break

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> Processes:
        """Ends the reader, reads once more and gives ``{pid: name}`` of every process the run had (``Processes``: with the lives of each number)."""
        self._stopped.set()
        if self._thread.is_alive():
            self._thread.join(TREE_JOIN_S)
        try:
            try:
                self.observe()
                for pid in self._adopted:      # the orphans of the run that have ended are zombies of the test: waited for once the last reading has seen them
                    self._reap(pid)
            finally:
                self._release()
            self._fill_from_births()
            roles = self._roles_of_lives()
            found = Processes({pid: member.name for pid, member in self._of_the_run()},
                              {pid: [Life(m.created, m.name, m.of_the_run, roles.get((pid, m.created)), m.ended) for m in lives] for pid, lives in self._members.items()},
                              self._holds)
        except BaseException:
            self._close_holds()
            raise
        self._holds = {}      # the handles are of ``found`` now: ``Processes.close``
        return found

    def _fill_from_births(self) -> None:
        """Each process of the browser of the run with no command line takes it from the record of its birth (``births``: on Windows ``read_births``), matched by number, image and time of birth (``birth_of``). The records are asked once, and only
        when there is such a process. One with no record of its birth stays unread."""
        blank = [(pid, index) for pid, lives in self._members.items() for index, member in enumerate(lives)
                 if member.of_the_run and not member.command and member.name.lower().startswith(BROWSER_IMAGE_PREFIX)]
        if not blank or self._births is None:
            return
        try:
            births = self._births()
        except lab.LabError as failure:
            self.births_failure = str(failure)
            return
        for pid, index in blank:
            member = self._members[pid][index]
            birth = birth_of(births, pid, member.name, member.created)
            if birth is not None:
                self._members[pid][index] = dataclasses.replace(member, command=list(birth.command), state=None)
                self.filled += 1

    def _of_the_run(self) -> List[Tuple[int, _Member]]:
        """``(pid, life)`` of each process of the run, in the order of their births."""
        return sorted(((pid, m) for pid, found in self._members.items() for m in found if m.of_the_run), key=lambda item: item[1].created)

    def processes(self) -> Dict[str, int]:
        """How many processes of the tree are of each role, by their own command line (``role_of_command``): ``{"ping": 3, "generator": 1}``, both always there, 0 for none. A process of the pings or of the generator is counted once, and so is not each ``-contentproc`` child of it."""
        found = {ROLE_PING: 0, ROLE_GENERATOR: 0}
        for _pid, member in self._of_the_run():
            role = role_of_command(member.name, member.command)
            if role is not None:
                found[role] += 1
        return found

    def unread(self) -> int:
        """How many processes of the tree are of the browser (the image name starts with ``BROWSER_IMAGE_PREFIX``) and have no command line read (it ended before the reader got to it, or the system did not say): nothing tells whether each was a ping process, the generator or a
        process of the browser, and ``role_of_command`` gives them none. The count is kept in the record (``UNREAD``) and a run that has any does not judge an excess of questions beyond the declared groups."""
        return sum(1 for _pid, member in self._of_the_run() if member.name.lower().startswith(BROWSER_IMAGE_PREFIX) and not member.command)

    def unread_processes(self) -> List[Dict[str, Any]]:
        """Each process that ``unread`` counts: its number, what the system said of it at the last try and the seconds from its birth to the last try at its line."""
        return [{"pid": pid, "state": member.state, "seconds": round(member.seen - member.created, 3)} for pid, member in self._of_the_run()
                if member.name.lower().startswith(BROWSER_IMAGE_PREFIX) and not member.command]

    def process_counts(self) -> Dict[str, int]:
        """``processes`` plus ``UNREAD``: what the record of the run keeps (``record["machine_resolver"]["processes"]``)."""
        return dict(self.processes(), **{UNREAD: self.unread()})

    def _roles_of_lives(self) -> Dict[Tuple[int, float], str]:
        """``{(pid, birth): role}`` of the processes that are of the pings or of the generator, a ``-contentproc`` child of one of them included (a socket process of a ping asks the resolver for its parent, the life that had its ``ppid`` when it was born)."""
        found: Dict[Tuple[int, float], str] = {}
        for pid, member in self._of_the_run():
            role = role_of_command(member.name, member.command)
            if role is None and any(part.lower().startswith(("-contentproc", "--contentproc")) for part in (member.command or ())):
                parent = holder(self._members.get(member.ppid, ()), member.created)
                role = found.get((member.ppid, parent.created)) if parent is not None else None
            if role is not None:
                found[(pid, member.created)] = role
        return found

    def roles(self) -> Dict[int, str]:
        """``{pid: role}`` of ``_roles_of_lives``, the latest life of a number that has one. The reading of the questions takes the role from the life (``Processes.lives``)."""
        return {pid: role for (pid, _created), role in sorted(self._roles_of_lives().items(), key=lambda item: item[0][1])}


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


# ---------------------------------------------------------------------------------------------------------------------------------------------- the questions of the end of a run (Windows)
#
# The channel is filled from buffers that are per processor: one question asked after the run can be written before a question of the run that waits in the buffer of another processor. So the reading that follows the exit of the last process of a
# run asks one name on EVERY logical processor the test has, with its thread bound to that processor, and reads the channel until it holds all of them.

#: The guard of the wait for those names: never a clock of the judgement, only the end of a reading that cannot succeed (a lab error).
END_PROBES_DEADLINE_S = 60.0


def processors() -> List[int]:
    """The logical processors the test may run on (Windows: the bits of the affinity mask of the process)."""
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    own, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not kernel.GetProcessAffinityMask(kernel.GetCurrentProcess(), ctypes.byref(own), ctypes.byref(system)):
        raise lab.LabError("GetProcessAffinityMask failed: %d" % ctypes.get_last_error())
    return [bit for bit in range(ctypes.sizeof(ctypes.c_size_t) * 8) if own.value >> bit & 1]


def bind_thread(processor: int) -> Callable[[], None]:
    """The thread of the caller bound to ``processor``; the function returned binds it again as it was."""
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentThread.restype = ctypes.c_void_p
    kernel.SetThreadAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    kernel.SetThreadAffinityMask.restype = ctypes.c_size_t
    before = kernel.SetThreadAffinityMask(kernel.GetCurrentThread(), 1 << processor)
    if not before:
        raise lab.LabError("SetThreadAffinityMask(%d) failed: %d" % (processor, ctypes.get_last_error()))
    return lambda: kernel.SetThreadAffinityMask(kernel.GetCurrentThread(), before) and None


def send_end_probes(cpus: Optional[Sequence[int]] = None, bind: Callable[[int], Callable[[], None]] = bind_thread, send: Callable[[List[str], str], Optional[str]] = send_probe) -> List[str]:
    """One question for a name of its own on each processor; the names asked. ``lab.LabError`` when one was not put."""
    names = []
    for processor in processors() if cpus is None else cpus:
        name = probe_name()
        restore = bind(processor)
        try:
            why = send([], name)
        finally:
            restore()
        if why is not None:
            raise lab.LabError("the question of the end of the run for %s (processor %d) was not put: %s" % (name, processor, why))
        names.append(_name(name))
    return names


def read_until(after: int, names: Sequence[str], read: Optional[Callable[[int], "Queries"]] = None, deadline_s: float = END_PROBES_DEADLINE_S) -> "Queries":
    """The questions of the channel after ``after``, read until every name of ``names`` is among them, and without the questions for those names. ``lab.LabError`` when they are not all there at the guard."""
    end = time.monotonic() + deadline_s
    wanted = set(names)
    while True:
        events = (read or read_queries)(after)
        missing = wanted - {event["name"] for event in events}
        if not missing:
            break
        if time.monotonic() >= end:
            raise lab.LabError("%d of the %d questions of the end of the run are not in the channel %s after %.0f s" % (len(missing), len(wanted), CHANNEL, deadline_s))
        time.sleep(0.2)
    found = Queries(event for event in events if event["name"] not in wanted)
    found.raw_events = events.raw_events - (len(events) - len(found))
    return found


# ---------------------------------------------------------------------------------------------------------------------------------------------- the connections of the pings

def connections_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The connections a double wrote as arrived (the records ``service`` ``accept`` and ``first-bytes``, joined by the port of the peer), in the order of their arrival: ``road``, ``time``, ``peer_port``, ``pid``, ``first``."""
    found: Dict[Tuple[str, int], Dict[str, Any]] = {}
    for record in records:
        if record.get("service") not in ("accept", "first-bytes"):
            continue
        entry = found.setdefault((record["road"], record["peer_port"]), {"road": record["road"], "peer_port": record["peer_port"], "time": None, "pid": None, "first": None})
        entry.update({key: record[key] for key in ("time", "pid", "first") if key in record})
    return sorted(found.values(), key=lambda entry: entry["time"] or 0.0)


def ping_road_problem(record: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The text of the red of a run of ours whose ping processes opened no connection to the doubles of the proxies; None when one did, when the run had no ping process, or when the connections of the run were not read (a record with no
    ``ping_connections``: Linux, a lab error)."""
    if not record or "ping_connections" not in record:
        return None
    pings = (record.get("processes") or {}).get(ROLE_PING, 0)
    ours = set(record.get("ping_pids") or [])
    arrived = record["ping_connections"]
    if not pings or any(entry["pid"] in ours for entry in arrived):
        return None
    return ("the %d ping processes of the run opened no connection to the proxy of the launch (%d connections arrived, %d of them from a process that was not read) and put %d questions to the resolver of the machine"
            % (pings, len(arrived), sum(1 for entry in arrived if entry["pid"] is None), len(record.get("ping_questions") or [])))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record of a run

def failed_record(probe: str, why: str) -> Dict[str, Any]:
    """The record of a run whose questions could not be read: a lab error (``why``), never an empty list."""
    return {"questions": [], "counts": {}, "probe": probe, "lab_error": why, "other": []}


def _pair(name: str, kind: str) -> str:
    return "%s/%s" % (name, kind)


def _names_of_the_run(tree: Mapping[int, str]) -> List[str]:
    """The image names of the processes of the run: every life of it when the tree has its lives (a number that was given again still tells that the run had the browser)."""
    lives = getattr(tree, "lives", None)
    return list(tree.values()) if lives is None else [life.name for found in lives.values() for life in found if life.of_the_run]


def _why_kept_out(lives: Sequence[Life], life: Optional[Life], at: float) -> str:
    """Why an event at ``at`` of a number of the run is of no process of it: ``life`` is who had the number then."""
    if life is None:
        born = _last_born(lives, at)
        if born is not None:
            return "%.3f s after the end of %s" % (at - born.ended, born.name)
        return "%.3f s before the birth of %s" % (lives[0].created - at, lives[0].name)
    return "%.3f s after the birth of %s, which is not of the run" % (at - life.created, life.name)


def windows_record(events: Sequence[Dict[str, Any]], tree: Dict[int, str], harness_pid: int, probe: str, lab_dns_slice: Sequence[Dict[str, Any]],
                   name_of: Callable[[int], Optional[str]] = lambda pid: None, channel: Optional[Dict[str, Any]] = None, roles: Optional[Mapping[int, str]] = None,
                   processes: Optional[Mapping[str, int]] = None) -> Dict[str, Any]:
    """The record of a run on Windows: ``questions`` (``name/TYPE``, sorted, once each, the probe left out) of the processes of ``tree``, ``other`` (the questions of the rest of the machine, ``name/TYPE <pid> <process if known>``, for the report
    and never judged), ``counts`` (``{"browser": {"name/TYPE": events}, "core": {...}}``: how many events 3006 each pair has from the processes of the tree whose image name starts with ``BROWSER_IMAGE_PREFIX`` and from every other process of the tree;
    reported and never judged), ``probe`` and ``lab_error`` (None, or what makes the reading worth nothing: see the guard in the head of this module). ``harness_pid`` is the process of the test that asked the probe; ``lab_dns_slice`` the records of the
    lab's DNS written during the run. ``channel``: the state of the channel when the run was read (``read_channel``), kept in the record. ``events`` as ``read_queries`` gives them tells how many events the channel gave (``raw_events``): events that were given and none parsed is
    a lab error that says so (and so is a channel of which the reading understood fewer events than it gave: ``read N events of the channel and parsed M``), not a channel that is off.

    ``roles`` (``ProcessTree.roles``) puts the questions of a ping process and of the generator of the security state in their own groups of ``counts`` (``ping``, ``generator``) and not in ``browser``: they are two of the three groups of ours that retail has no counterpart of
    (``GROUP_PINGS``, ``GROUP_GENERATOR``). ``processes`` (``ProcessTree.processes``) is how many processes of each role the tree had, kept in the record; without them the record is as it always was.

    ``counts`` is the ENTRIES of the cache of necko, not the events: on Windows an entry is three events for each type (the resolution, and the "second async lookup for TTL" that is one more ``getaddrinfo`` and one ``DnsQuery_A`` with
    ``DNS_QUERY_DONT_RESET_TTL_VALUES`` in ``QueryOptions``: ``nsHostResolver.cpp:1665-1681``, ``GetAddrInfo.cpp:418-441`` and ``:140-158``), and every renewal of an entry adds two (the lab's TTL is 1 s), so the events measure the time of the run and not the
    product. ``counts`` = events with no flag minus events with it; ``ttl`` (only where the events carry ``QueryOptions``) = the events with the flag, the declared group of the questions of the TTL (``TTL_COLUMN``, judged by ``_ttl_findings``). An event
    that has the flag and no resolution is a reading that does not hold, a lab error, never a zero.

    A ``tree`` with its lives (``Processes``, what ``ProcessTree.stop`` gives) says who had a number at the time of each event: the name, the role and whether it is of the run are those of that life (``holder``), and ``KEPT_OUT`` lists the events of a number of the run that are of no process of it at their time (they are in
    ``other``). An event of a number of the run with no time is a lab error. A plain ``{pid: name}`` is read by the number alone, with ``roles``."""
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
    elif not any(name.lower().startswith(BROWSER_IMAGE_PREFIX) for name in _names_of_the_run(tree)):
        lab_error = "the tree of the run holds no process of the browser (%s): a tree that does not see the browser proves nothing" % ", ".join("%d %s" % (pid, name) for pid, name in sorted(tree.items()))
    counted, other = set(), set()
    asked_by: Dict[str, Dict[str, List[int]]] = {"browser": {}, "core": {}}      # group -> pair -> [events with no flag, events with ``DONT_RESET_TTL_VALUES``]
    options_read = False
    lives: Optional[Mapping[int, Sequence[Life]]] = getattr(tree, "lives", None)
    kept_out: List[str] = []
    given: Dict[Tuple[str, str, int, float], Dict[str, Any]] = {}      # which life each question was given to: recorded, never judged
    if lives is not None:
        getattr(tree, "read_ends", lambda: None)()
        lives = tree.lives
    for event in events:
        if event["name"] == asked:
            continue
        if event["pid"] in tree:
            pair = _pair(event["name"], event["type"])
            name, role = tree[event["pid"]], (roles or {}).get(event["pid"])
            if lives is not None:
                at = event.get("time")
                if at is None:
                    lab_error = lab_error or "an event %d of %s of the number %d, which the run had, says no time (%s): whether the run's process had the number then cannot be told" % (EVENT_DNS_QUERY, CHANNEL, event["pid"], pair)
                    continue
                life = holder(lives[event["pid"]], at)
                if life is None or not life.of_the_run:
                    kept_out.append("%s %d: %s" % (pair, event["pid"], _why_kept_out(lives[event["pid"]], life, at)))
                    other.add("%s %d%s" % (pair, event["pid"], " " + life.name if life is not None else ""))
                    continue
                name, role = life.name, life.role
                given.setdefault((event["name"], event["type"], event["pid"], life.created), {"name": event["name"], "type": event["type"], "pid": event["pid"], "image": life.name, "time": at, "born": life.created, "ended": life.ended})
            counted.add(pair)
            group = asked_by.setdefault(role, {}) if role in (ROLE_PING, ROLE_GENERATOR) else asked_by["browser" if name.lower().startswith(BROWSER_IMAGE_PREFIX) else "core"]
            flagged = 0
            if "options" in event:
                options_read = True
                if event["options"] is None:
                    lab_error = lab_error or "an event %d of %s writes a QueryOptions that is not a number (%s): the questions of the TTL cannot be told from the resolutions" % (EVENT_DNS_QUERY, CHANNEL, pair)
                else:
                    flagged = 1 if event["options"] & DONT_RESET_TTL_VALUES else 0
            group.setdefault(pair, [0, 0])[flagged] += 1
        else:
            known = name_of(event["pid"])
            other.add("%s %d%s" % (_pair(event["name"], event["type"]), event["pid"], " " + known if known else ""))
    # ON WINDOWS EACH ENTRY OF THE CACHE OF NECKO IS THREE EVENTS FOR EACH TYPE: the resolution (``getaddrinfo``, no flag) and the "second async lookup for TTL" (another ``getaddrinfo`` with no flag and a ``DnsQuery_A`` with ``DNS_QUERY_DONT_RESET_TTL_VALUES``), and each
    # renewal (``network.dnsCacheExpirationGracePeriod`` is 60 s, the lab's TTL is 1 s) adds two more of them (one of each). What is counted and judged is the ENTRY: the events with no flag minus the events with it (``counts``); the questions of the TTL (the events with it) are their own group
    # (``ttl``, ``TTL_COLUMN``). The source: ``nsHostResolver.cpp:1665-1681`` (the second lookup for the TTL, once a result has no TTL), ``GetAddrInfo.cpp:418-441`` (the ``DnsQuery_A`` of that lookup) and ``:140-158`` (``:150-156``: the flag), ``StaticPrefList.yaml:15822-15828`` (``network.dns.get-ttl``).
    counts: Dict[str, Dict[str, int]] = {"browser": {}, "core": {}}
    ttl: Dict[str, Dict[str, int]] = {}
    for group, pairs in asked_by.items():
        counts.setdefault(group, {})
        for pair, (plain, flagged) in sorted(pairs.items()):
            if plain - flagged > 0:
                counts[group][pair] = plain - flagged
            elif plain - flagged < 0:
                lab_error = lab_error or "%s of the %s has %d events with the flag DNS_QUERY_DONT_RESET_TTL_VALUES and only %d without it: more questions of the TTL than resolutions, so the reading does not hold the resolutions they belong to" % (pair, group, flagged, plain)
            if flagged:
                ttl.setdefault(group, {})[pair] = flagged
    found = {"questions": sorted(counted), "counts": counts, "probe": asked, "lab_error": lab_error, "other": sorted(other), "channel": dict(channel) if channel is not None else None}
    if options_read:
        found["ttl"] = ttl
    if processes is not None:
        found["processes"] = dict(processes)
    if lives is not None:
        found[KEPT_OUT] = sorted(kept_out)
        found[GIVEN_TO] = [given[key] for key in sorted(given)]
    return found


def linux_record(records: Sequence[Dict[str, Any]], client: str, probe: str, processes: Optional[Mapping[str, int]] = None) -> Dict[str, Any]:
    """The record of a run on Linux: the questions of ``client`` in ``records`` (the slice of the log of the resolver of the network of the run: the trap for the network of a browser behind a proxy, the lab's DNS otherwise), the probe left out;
    a lab error when the probe is not among them (the client did not reach that resolver). ``counts`` has the one group ``all``: how many questions each pair has in the log, the core and the browser together, because the client of a network is
    the same for every process of the run and does not tell them apart. ``processes`` (``ProcessTree.processes``): how many processes of each role the tree of the run had (the pings, the generator), kept in the record: the count of the second group of ours that retail has no counterpart of."""
    asked = _name(probe)
    mine = [r for r in records if r.get("client") == client and r.get("name")]
    if asked not in {_name(r["name"]) for r in mine}:
        return failed_record(asked, "the resolver of the network did not see the name %s that the test asked as the client %s: the log was not read or the question went elsewhere" % (asked, client))
    pairs = [_pair(_name(r["name"]), str(r.get("type", "TYPE?")).upper()) for r in mine if _name(r["name"]) != asked]
    found = {"questions": sorted(set(pairs)), "counts": {"all": {pair: pairs.count(pair) for pair in sorted(set(pairs))}}, "probe": asked, "lab_error": None, "other": []}
    if processes is not None:
        found["processes"] = dict(processes)
    return found


# ---------------------------------------------------------------------------------------------------------------------------------------------- the questions for the name of the gateway (``name.questions``)

@dataclasses.dataclass(frozen=True)
class DeclaredNameQuestions:
    """The groups of questions of ours for the name of the proxy that retail has no counterpart of, as ``name.questions`` judges them: ``measures`` (the measures of the exit of the run at the road given by that name, from the cell: ``GROUP_MEASURE``, ``LOOKUPS_PER_MEASURE`` of each of
    A and AAAA for each) and ``pings`` (the processes ``--backgroundtask pingsender`` the tree of ours had, read from the run: ``GROUP_PINGS``, one question of each of A and AAAA for each). The generator of the security state (``GROUP_GENERATOR``) asks none for the name of a proxy, so it adds
    nothing here. Only built from a run whose tree was read (``record["machine_resolver"]["processes"]``): without that the groups are not told apart and the reading is the strict one."""
    measures: int = 0
    pings: int = 0
    #: The processes of the browser of the tree of ours whose command line was not read (``ProcessTree.unread``): with any, an excess beyond the groups is not measured (the count of the ping processes may be short), and no difference of ours.
    unread: int = 0


def declared_text(declared: DeclaredNameQuestions) -> str:
    """The groups as the readings of the cell show them: ``exit-measure 1 x A,AAAA; ping-processes 2 x A,AAAA; security-state-generator 0`` and, when the tree had processes whose command line was not read, ``; unread-processes 1``."""
    kinds = ",".join(LOOKUP_TYPES)
    text = "%s %d x %s; %s %d x %s; %s 0" % (GROUP_MEASURE, declared.measures * LOOKUPS_PER_MEASURE, kinds, GROUP_PINGS, declared.pings, kinds, GROUP_GENERATOR)
    return text + ("; unread-processes %d" % declared.unread if declared.unread else "")


def name_question_findings(ours: Mapping[str, int], retail: Mapping[str, int], declared: DeclaredNameQuestions, counted: bool = True) -> List[str]:
    """What is wrong in the questions of ours for the name of the proxy once the declared groups are taken into account: the texts of ``name_question_judgement``."""
    return [text for _excess, text in name_question_judgement(ours, retail, declared, counted)]


def _engine_floor(kind: str, retail_asked: int) -> int:
    """The least the engine of ours asks of a type for the name of the proxy when retail asks ``retail_asked``: A and AAAA once (the engine resolves the name with one key for each endpoint, ``_proxy_class_proxy_by_name`` \"THE QUESTIONS FOR THE NAME DO NOT GROW\", final 8, 0aa69d89e09, where retail asks once for each origin attribute: a context and a partition key of its own), any other type as many as retail."""
    return min(retail_asked, 1) if kind in LOOKUP_TYPES else retail_asked


def _name_floor(kind: str, retail_asked: int, measures: int) -> int:
    """The least ours asks of a type for the name of the proxy when retail asks ``retail_asked``: ``_engine_floor`` plus, for a type retail asked, the lookups of the ``measures`` of the exit (A and AAAA: ``LOOKUPS_PER_MEASURE`` for each)."""
    declared = measures * LOOKUPS_PER_MEASURE if retail_asked and kind in LOOKUP_TYPES else 0
    return _engine_floor(kind, retail_asked) + declared


def _name_floor_total(retail: Mapping[str, int], measures: int) -> int:
    """The least ours asks for the name of the proxy over all the types: the engine floor of each type retail asked, plus one for each measure (a core that measures through the name asks it at least once for each, whatever the type)."""
    return sum(_engine_floor(kind, asked) for kind, asked in retail.items()) + measures


def name_question_judgement(ours: Mapping[str, int], retail: Mapping[str, int], declared: DeclaredNameQuestions, counted: bool = True) -> List[Tuple[bool, str]]:
    """``(excess, text)`` of each finding of ``name_question_findings``: ``excess`` is True for a question of ours beyond what retail and the declared groups ask (the count of the type above them, or a type that only a group-less ours put), the one direction in which a ping process that was
    not counted (``DeclaredNameQuestions.unread``) makes the finding no measure of ours; False for fewer than retail and for a declared group gone, which no uncounted process explains.

    The findings, ``ours`` and ``retail`` being ``{type: how many}`` (``counted``: Linux, where the trap sees each question once) or ``{type: 1}`` for each type that was
    put (not ``counted``: Windows, where Dnscache sends a question again when its answer is late and a count is no reading of a browser):

    * counted, for each type that retail asked: fewer than ``_engine_floor`` (retail's, but at most one for A and AAAA: the engine of ours asks once for each endpoint where retail asks once for each origin attribute) plus the lookups of the measures (A and AAAA: ``LOOKUPS_PER_MEASURE`` for each measure) is a finding, so that one measure lost of two shows; more than ``retail + the lookups of the measures + the ping processes`` (A and AAAA only: ``LOOKUPS_PER_MEASURE`` for each measure, one
      for each process) is a question outside the three groups; and in total ours must be at least that floor plus one for each measure (a core that measures through the name asks it at least once for each, whatever the type): fewer is the declared group of the measures gone;
    * presence: a type that retail put and ours did not is a finding; a type that ours put and retail did not is one, unless it is A or AAAA and a group of the run (a measure, a ping process) is declared to ask it."""
    found: List[Tuple[bool, str]] = []
    for kind in sorted(set(ours) | set(retail)):
        asked, theirs = ours.get(kind, 0), retail.get(kind, 0)
        per_measure = LOOKUPS_PER_MEASURE if kind in LOOKUP_TYPES else 0
        pings = declared.pings if kind in LOOKUP_TYPES else 0
        allowed = declared.measures * per_measure + pings
        floor = _name_floor(kind, theirs, declared.measures)
        if counted and asked < floor:
            found.append((False, "%s: ours %d < the engine floor %d + %s %d" % (kind, asked, _engine_floor(kind, theirs), GROUP_MEASURE, floor - _engine_floor(kind, theirs))))
        elif counted and asked > theirs + allowed:
            found.append((True, "%s: ours %d > retail %d + %s %d + %s %d" % (kind, asked, theirs, GROUP_MEASURE, declared.measures * per_measure, GROUP_PINGS, pings)))
        elif not counted and theirs and not asked:
            found.append((False, "%s: ours did not put it and retail did" % kind))
        elif not counted and asked and not theirs and not allowed:
            found.append((True, "%s: ours put it, retail did not, and no declared group asks it" % kind))
    total = _name_floor_total(retail, declared.measures)
    if counted and declared.measures > 0 and sum(ours.values()) < total:
        found.append((False, "%s gone: ours %d < retail %d + %d measure%s" % (GROUP_MEASURE, sum(ours.values()), total - declared.measures, declared.measures, "" if declared.measures == 1 else "s")))
    return found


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


def _ttl_reading(record: Optional[Dict[str, Any]]) -> Optional[str]:
    """The reading ``TTL_COLUMN`` of a record: ``browser a/A:3,b/AAAA:2(+1 renewal); ping c/A:3`` (the questions of the TTL of each pair, the groups in the order of ``COUNT_GROUPS``; ``(+N renewals)`` is how many are beyond the one of each entry of the cache: the TTL of the lab is 1 s, so an entry
    that lives longer than that is renewed), ``none`` for a reading that holds none, ``unmeasured`` for a record that has a lab error or is missing, and None for a record whose events did not carry ``QueryOptions`` (it says nothing of the TTL, so there is no reading)."""
    from _dualstack_matrix import UNMEASURED

    if record is None or record.get("lab_error"):
        return UNMEASURED
    if "ttl" not in record:
        return None
    counts = _groups_of(record)
    shown = []
    for group in COUNT_GROUPS:
        pairs = record["ttl"].get(group) or {}
        if pairs:
            items = []
            for pair, n in sorted(pairs.items()):
                renewals = max(0, n - counts.get(group, {}).get(pair, 0))
                items.append("%s:%d%s" % (pair, n, "(+%d renewal%s)" % (renewals, "" if renewals == 1 else "s") if renewals else ""))
            shown.append("%s %s" % (group, ",".join(items)))
    return "; ".join(shown) if shown else "none"


def _ttl_findings(record: Dict[str, Any], skip: FrozenSet[str] = frozenset()) -> List[str]:
    """What is wrong with the questions of the TTL of a record that carries them (``record["ttl"]``; none for one that does not), by pair and group, with nothing that varies from run to run in the text (the text is what the cells of the matrix match on): on Windows necko asks, for each entry of its cache and
    for each of A and AAAA, one question of the TTL (``nsHostResolver.cpp:1665-1681``, ``GetAddrInfo.cpp:418-441``), so

    * a question of the TTL with no resolution of its own is a reading that lost the resolution or a question that is no entry's;
    * an event with the flag of a type that is not A or AAAA is neither a resolution nor a question of the TTL that is paired with one (the TTL is asked for those two).

    The reverse (a resolution with no question of the TTL) is not judged: not every resolution of Firefox goes through the second lookup of the TTL (``ipv4only.arpa`` does not), retail does the same, and the questions of the TTL are Mozilla's behaviour on both sides, not a difference from retail; ``machine.questions.ttl`` only shows them.
    ``skip``: the names that are not judged (those of the background)."""
    found: List[str] = []
    ttl = record.get("ttl")
    if ttl is None:
        return found
    counts = record.get("counts") or {}
    for group in sorted(ttl):
        for pair, asked in sorted(ttl[group].items()):
            if _name_of(pair) in skip:
                continue
            if _type_of(pair) not in LOOKUP_TYPES:
                found.append("ttl %s of the %s: an event with the flag of the TTL that is neither a resolution nor a question of the TTL paired with one (the TTL is asked for A and AAAA)" % (pair, group))
            elif not counts.get(group, {}).get(pair, 0):
                found.append("ttl %s of the %s: a question of the TTL with no resolution of its own" % (pair, group))
    return found


def _name_of(pair: str) -> str:
    return pair.rsplit("/", 1)[0]


def _type_of(pair: str) -> str:
    return pair.rsplit("/", 1)[1]


def _groups_of(record: Dict[str, Any]) -> Dict[str, Dict[str, int]]:
    """``{group: {name/TYPE: events}}`` of a record: its ``counts``; a record that has none (a reading made of the questions alone) asks each of its pairs once, in the group ``all``."""
    counts = {group: dict(pairs) for group, pairs in (record.get("counts") or {}).items() if pairs}
    if "ttl" in record and not counts:      # a reading that tells the entries from the questions of the TTL has none and says so: a pair that only has the questions of the TTL is no entry
        return {}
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


def _proxy_name_findings(name: str, measures: int, mine: Dict[str, Dict[str, int]], theirs: Dict[str, Dict[str, int]], pings: int = 0) -> List[str]:
    """What ours asks of the resolver of the machine for the name of the proxy beyond ``retail + the three groups it declares`` (the head of this module, ``GROUP_MEASURE``, ``GROUP_PINGS``, ``GROUP_GENERATOR``), for each type apart: ``ours N > retail M + core L x K measures``.
    Windows (the processes are told apart): the browser against retail's browser, the core against the lookups, the ping processes against ``pings`` (their number, read from the tree: one question of each of A and AAAA for each) and the generator against none (it has no proxy), each apart.
    Linux (the group ``all``, core, browser and pings together): the total against retail's total plus the lookups plus one for each ping process (``+ ping processes 1 x P``, only when the run had some)."""
    found: List[str] = []
    together = "all" in mine or "all" in theirs
    for kind in sorted({kind for group in mine.values() for kind in group}):
        per_measure = LOOKUPS_PER_MEASURE if kind in LOOKUP_TYPES else 0
        declared = per_measure * measures
        ping_asks = pings if kind in LOOKUP_TYPES else 0
        core = "core %d x %s" % (per_measure, _measures_text(measures))
        if together:
            ours_n, retail_n = sum(group.get(kind, 0) for group in mine.values()), sum(group.get(kind, 0) for group in theirs.values())
            if ours_n > retail_n + declared + ping_asks:
                found.append("%s %s/%s: ours %d > retail %d + %s%s" % (CLASS_PROXY, name, kind, ours_n, retail_n, core, " + ping processes 1 x %d" % pings if pings else ""))
            continue
        browser_n, retail_browser = mine.get("browser", {}).get(kind, 0), theirs.get("browser", {}).get(kind, 0)
        if browser_n > retail_browser:
            found.append("%s %s/%s of the browser: ours %d > retail %d" % (CLASS_PROXY, name, kind, browser_n, retail_browser))
        core_n = mine.get("core", {}).get(kind, 0)
        if core_n > declared:
            found.append("%s %s/%s of the core: ours %d > %s" % (CLASS_PROXY, name, kind, core_n, core))
        ping_n = mine.get(ROLE_PING, {}).get(kind, 0)
        if ping_n > ping_asks:
            found.append("%s %s/%s of the ping processes: ours %d > 1 x %s" % (CLASS_PROXY, name, kind, ping_n, "%d process%s" % (pings, "" if pings == 1 else "es")))
        if mine.get(ROLE_GENERATOR, {}).get(kind, 0):
            found.append("%s %s/%s of the generator of the security state: ours %d > 0, it is given no proxy" % (CLASS_PROXY, name, kind, mine[ROLE_GENERATOR][kind]))
    return found


def _lookups_gone_findings(name: str, measures: int, mine: Dict[str, Dict[str, int]], theirs: Dict[str, Dict[str, int]]) -> List[str]:
    """The group of the measures of the exit is declared, so it must be there: the core asks the resolver of the machine for the name of the proxy at least once for each measure (``measures``, whatever the type: a machine with no IPv6 asks for A alone). Windows: the questions of the core
    alone; Linux (the group ``all``): for each of A and AAAA that retail asked, ours against ``_name_floor``, and in total against ``_name_floor_total`` (the floors of ``name_question_judgement``: the engine of ours asks once for each endpoint where retail asks once for each origin
    attribute). Fewer is the declared group gone (the core measures no more, or no longer through the name), and the declaration is to be taken out with the change that did it."""
    if measures <= 0:
        return []
    if "all" in mine or "all" in theirs:
        ours: Dict[str, int] = {}
        retail: Dict[str, int] = {}
        for found, groups in ((ours, mine), (retail, theirs)):
            for group in groups.values():
                for kind, n in group.items():
                    found[kind] = found.get(kind, 0) + n
        gone = "%s %s: the lookups of the measures of the exit are gone, " % (CLASS_PROXY, name)
        short = [gone + "%s: ours %d < the engine floor %d + %s" % (kind, ours.get(kind, 0), _engine_floor(kind, retail[kind]), _measures_text(measures))
                 for kind in sorted(retail) if kind in LOOKUP_TYPES and ours.get(kind, 0) < _name_floor(kind, retail[kind], measures)]
        total = _name_floor_total(retail, measures)
        if not short and sum(ours.values()) < total:
            short = [gone + "ours %d < the engine floor %d + %s" % (sum(ours.values()), total - measures, _measures_text(measures))]
        return short
    core_n = sum(mine.get("core", {}).values())
    return ["%s %s of the core: the lookups of the measures of the exit are gone, ours %d < %s" % (CLASS_PROXY, name, core_n, _measures_text(measures))] if core_n < measures else []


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
        differences += [Difference(COLUMN, "%s %s" % (COLUMN, finding)) for finding in _ttl_findings(mine, frozenset(mine.get("background") or ()))]
    if theirs is None or theirs.get("lab_error"):
        problems.append("lab error, no finding about ours: the retail run through the same proxy has no reading of %s (%s)" % (COLUMN, theirs.get("lab_error") if theirs is not None else "the run has no record of them"))
    else:
        readings_retail[COLUMN] = _reading(theirs.get("questions") or [])
        problems += ["retail %s %s" % (COLUMN, finding) for finding in _ttl_findings(theirs, frozenset((mine or {}).get("background") or ()))]
    if mine is not None and theirs is not None and readings_ours[COLUMN] != UNMEASURED and readings_retail[COLUMN] != UNMEASURED:
        ours_groups, retail_groups = _groups_of(mine), _groups_of(theirs)
        processes = mine.get("processes")      # how many processes of the groups of pings and of the generator the tree of ours had (None: not measured, the groups are then not told from the browser and the core)
        pings = (processes or {}).get(ROLE_PING, 0)
        unread = int((processes or {}).get(UNREAD, 0))      # the processes of the browser whose command line was not read: a ping process that ended first is one of them, and its questions are in the group of the browser
        excess: List[Any] = []      # what ours asks beyond retail and the declared groups: with ``unread`` processes in the tree it is not told from the questions of a ping that was not counted
        background = set(mine.get("background") or {})      # the hosts the binary under test makes Firefox ask for by itself, read from it (``_firefox_background_hosts.service_background_hosts``)
        ours_names = sorted({_name_of(pair) for pair in mine.get("questions") or []})
        retail_names = {_name_of(pair) for pair in theirs.get("questions") or []}
        for name in ours_names:
            if name in expectation.not_asked:      # a name that the road says ours does not ask, and that ours asks: the road says one thing and the browser does another
                differences.append(Difference(COLUMN, "%s %s %s: ours asked it, which the road of the cell says it does not (%s)" % (COLUMN, CLASS_DESTINATION, name, expectation.not_asked[name])))
            elif name in expectation.proxy_measures:
                excess += [Difference(COLUMN, "%s %s" % (COLUMN, finding)) for finding in _proxy_name_findings(name, expectation.proxy_measures[name], _per_type(ours_groups, name), _per_type(retail_groups, name), pings)]
            elif name in background and name not in expectation.destinations:
                continue
            elif name not in expectation.destinations and set(_per_type(ours_groups, name)) <= {ROLE_PING, ROLE_GENERATOR}:      # a name that only a ping process or the generator of the security state asks: ours has them and retail has not, and they are declared (``GROUP_PINGS``, ``GROUP_GENERATOR``), shown in the counts
                continue
            elif name not in retail_names:
                kind = CLASS_DESTINATION if name in expectation.destinations else CLASS_OTHER
                excess.append(Difference(COLUMN, "%s %s %s: ours asked it (%s) and retail through the same proxy did not (retail asked: %s)" % (COLUMN, kind, name, _shown(_per_type(ours_groups, name)), readings_retail[COLUMN])))
            elif name in expectation.destinations:
                ours_types, retail_types = _types_of(mine, name), _types_of(theirs, name)
                if ours_types != retail_types:
                    excess.append(Difference(COLUMN, "%s %s %s: the types differ, ours asked it with %s (%s) and retail through the same proxy with %s (%s)" % (
                        COLUMN, CLASS_DESTINATION, name, ",".join(ours_types), _shown(_per_type(ours_groups, name)), ",".join(retail_types), _shown(_per_type(retail_groups, name)))))
        if excess and unread:      # not a difference of ours: the lab did not count every process that could have asked (the reference of the lab is short), and that is told as not measured
            differences.append(_unmeasured(COLUMN, "the questions of the processes of ours beyond retail and the declared groups cannot be told from those of %d process%s of the browser whose command line was not read (it ended first): %s" % (
                unread, "" if unread == 1 else "es", "; ".join(difference.signature for difference in excess))))
        else:
            differences += excess
        if processes is not None:      # the groups are measured: a group that is declared and is not there is a difference (the measures of the exit always; the others only where the rule of the cell says the run has them)
            for name, measures in sorted(expectation.proxy_measures.items()):
                differences += [Difference(COLUMN, "%s %s" % (COLUMN, finding)) for finding in _lookups_gone_findings(name, measures, _per_type(ours_groups, name), _per_type(retail_groups, name))]
            for group, role, expected in ((GROUP_PINGS, ROLE_PING, expectation.pings_expected), (GROUP_GENERATOR, ROLE_GENERATOR, expectation.generator_expected)):
                if expected and not processes.get(role, 0):
                    differences.append(Difference(COLUMN, "%s declared group %s is gone: the tree of ours has no %s process" % (COLUMN, group, role)))
        for name in sorted({n for n, rule in expectation.not_asked.items() if rule not in RETAIL_MAY_NOT_ASK} - retail_names if retail_sound and not _tells_the_processes_apart(theirs) else ()):      # a name that the road says retail asks and that retail did not ask: the difference is declared where it does not show; on Windows it is not judged (``NOT_JUDGED_ON_WINDOWS``)
            differences.append(Difference(COLUMN, "%s %s %s: retail through the same proxy did not ask it, which the road of the cell says it does (%s)" % (COLUMN, CLASS_DESTINATION, name, expectation.not_asked[name])))
        for name in sorted(expectation.destinations & retail_names - set(ours_names) - set(expectation.not_asked)):      # a destination of the cell that retail asks and ours does not: less than retail, and the authoritative DNS server of the site sees the question of retail and not ours; but a name of ``not_asked`` that only retail asks is the difference the road gives, and has no row
            differences.append(Difference(COLUMN, "%s %s %s: ours did not ask it and retail through the same proxy did" % (COLUMN, CLASS_DESTINATION, name)))      # the row names the difference and nothing that varies from run to run, so that the known file can declare it by this text: what each asked, and how many times, is in the readings of the cell (``COLUMN``, ``COUNT_COLUMN``)
    if retail_sound and theirs is not None and readings_retail[COLUMN] != UNMEASURED and _tells_the_processes_apart(theirs):      # the direction of ``not_asked`` that Windows does not judge, said in the readings of the cell and not only here
        left = sorted(set(expectation.not_asked) - {_name_of(pair) for pair in theirs.get("questions") or []})
        if left:
            readings_ours[NOT_JUDGED_COLUMN] = "n/a"
            readings_retail[NOT_JUDGED_COLUMN] = "%s: not judged on Windows (%s)" % (",".join(left), NOT_JUDGED_ON_WINDOWS)
    elif retail_sound and theirs is not None and readings_retail[COLUMN] != UNMEASURED:      # the direction that no system judges for the rule of the HTTPS record in a CONNECT, said in the readings of the cell and not only here
        left = sorted(name for name, rule in expectation.not_asked.items() if rule in RETAIL_MAY_NOT_ASK and name not in {_name_of(pair) for pair in theirs.get("questions") or []})
        if left:
            readings_ours[NOT_JUDGED_COLUMN] = "n/a"
            readings_retail[NOT_JUDGED_COLUMN] = "%s: not judged (%s)" % (",".join(left), RETAIL_MAY_NOT_ASK_WHY)
    readings_ours[COUNT_COLUMN] = _count_reading(mine)
    readings_retail[COUNT_COLUMN] = _count_reading(theirs)
    for readings, record in ((readings_ours, mine), (readings_retail, theirs)):
        shown = _ttl_reading(record)
        if shown is not None:
            readings[TTL_COLUMN] = shown
    return differences, problems, readings_ours, readings_retail

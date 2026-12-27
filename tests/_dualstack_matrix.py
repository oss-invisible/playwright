"""The matrix "our browser against retail Firefox 162 in the same dual-stack lab": the cases, the reference of each, and the pure verdict "same outcome as retail". No browser, no network here.

``test_dualstack_matrix_e2e.py`` builds the lab (``_dualstack_lab``), starts its services, proxies and trap, runs each case with the executor of the cells (``_dualstack_cells``: retail first, then ours, never
at once on one machine) and hands the records to this module. ``test_dualstack_matrix_verdict.py`` holds this module's logic against synthetic records.

THE CASES (``cells_catalogue``). Each cell is run by OURS in a network of the lab and compared with RETAIL 162, DIRECT, in the network that has the same exit (``road_references``):

* a direct road in ``cli4``, ``cli6``, ``cli46``, ``cli46u``: the reference is the retail in the same network;
* a road through a proxy (``clipx``, the browser with no direct road; proxies in ``ds-px``), the kinds ``http``, ``https``, ``socks5`` with UDP ``both``, ``v4`` and ``none``, ``socks4``, each under the exit
  policies ``v4``, ``v6``, ``v6first``, ``v4first``. TCP and the families are read against the network that has the exit's families (``v4``: cli4, ``v6``: cli6, both: cli46); what travels over UDP (HTTP/3, the
  reflexive WebRTC candidates) against the network that has the road's UDP (a road that carries no UDP, or none over IPv6 where the exit has it: cli46u, whose router drops every datagram). SOCKS4 sends only IPv4
  literals: an exit with IPv4 reads as cli4; an exit with IPv6 only reads as the retail through the same SOCKS4 proxy (the protocol has no IPv6: both fail);
  the cells of the exit policies ``v4first`` and ``v6first`` of every kind (the classes ``accepts-connect-by-address-and-name`` and ``dual-stack-name-resolves-to-ipv4`` and ``-ipv6``) and those of the SOCKS5 proxy with the exit ``v4`` (the class
  ``fixed-exit-without-session-parameter``) are also judged on the OUTCOME against retail run through the SAME proxy (``Cell.ref_outcome``, ``judged_on_the_outcome``), as the cells of a proxy that takes names only are, and keep their readings
  against the home line;
* the cells of a proxy that takes names only (``socks5-names-only``, ``http-names-only``, ``names-only-literal``): the dual name loaded behind it (and an IPv4 literal, which such a proxy cannot reach). The OUTCOME is judged against retail run through the SAME proxy (``Cell.ref_outcome``, ``judge_outcome``; a proxy that refuses a CONNECT to an address and serves one to a name: ours must start, measure its exit and load the page where retail loads it, and a cell that is red there says nothing of its readings); the READINGS of a cell whose outcome is green are compared with the user at home on the road of the cell (``road_references``: ``ref_family``, ``ref_udp``), as every cell behind a proxy is, except the destinations a road that takes names only cannot reach (``Cell.unreachable``);
* the preconnect cell of the road that sends the name (``preconnect-socks5``, group ``preconnect-names-only``): the page's preconnect behind the SOCKS5 proxy that takes names only, against retail run directly in the home of the exit; the connection it prepares arrives ahead of the first request;
* the cell of the HTTPS record behind such a proxy that carries no UDP (``names-only-h3``): the page ``h3hint.test`` (``alpn=h3,h2`` and the two address hints) loaded from a HOME that has a road to the site, through a SOCKS5 proxy that takes names only and refuses UDP ASSOCIATE. The outcome is judged as the cells above are, and two more checks read the records of ours: ``connect-name`` (the CONNECT of the page is to the name, never to a hint address) and ``direct-udp`` (no datagram reaches the UDP port of the site from the home: the listener of the site counts every source, and the run begins with a datagram of the test itself per family, which the listener must count, so a count of zero is not a deaf listener); the same browser then opens a second context (``SECOND_CONTEXT``) on the same road and loads the page again, judged by a column of its own (``load.ctx:second-context/h3hint``), because what the first answers of the DoH set in the browser is in force for the second context only. A third check reads the TIME of the page (``connect-start``, ``check_connect_start``): the ``connectStart`` of its navigation, in each context, against the idle timeout of HTTP/3 of the browser's own build (a pref read from the browser, ``H3_IDLE_TIMEOUT_PREF``), because engine 76 loads the page only after waiting for that timeout; retail through the same proxy, in the same run, is the meter of the load (``Reference.reads``);
* the extra cells: the contexts A, B and C, the remote client, E1 and E1-e (WebRTC with the permission), E2 (plain HTTP through an HTTP proxy), E4 (Happy Eyeballs with a forced declaration), the preconnect through each kind of proxy (``preconnect-<kind>-proxy`` towards ``https://pre.test``, ``preconnect-<kind>-proxy-plain`` towards ``http://pre.test``, each against retail run directly in the network that has the families of the exit; a cell towards ``https://pre.test`` reads ``preconnect.reuse`` and ``preconnect.openings`` against the plain one of that network where that retail run sent the real request over QUIC: ``Cell.ref_plain``), and one diagnosis
  (the ``:authority`` an HTTP/2 proxy is sent for an IPv6 literal): ours is judged against RFC 3986, retail's is only reported (``PROXY_DIAGNOSES``).

WHAT IS COMPARED (columns; the slot says which reference a column is read against): ``tcp.<dest>`` (outcome class, family, protocol of the first visit: the outcome and the family against the reference of the families, the protocol, which is HTTP/3 only where UDP reaches the site, against the reference of the UDP when a cell has one apart; for a destination that has an HTTPS record in the zone of the lab, ``HTTPS_DESTINATIONS``, ``h3hint``
today, only the outcome and the family: Firefox 159 without TRR and without Happy Eyeballs does not wait for the record, so the first visit is h2 or h3 by a race, the same retail reference was h2 in one part and h3 in three of run 48691380194, nsHttpChannel.cpp:8343-8348 sets NS_HTTP_FORCE_WAIT_HTTP_RR only with the TRR, nsHttpConnectionMgr.cpp:1759-1764 holds a transaction only with that flag,
nsHttpTransaction.cpp:3816 ``if (mActivated)`` discards a record that arrives later; its protocol is the reading ``protocol.<dest>``, reported on both sides and never judged), ``https_rr.<dest>`` (``yes``: an HTTPS question for the name; ``no``: the name is in the log with A or AAAA and no HTTPS; not measured, never an agreement: the name is nowhere in the log although the first visit is ok; read from the lab's DNS where the browser resolves (ours direct, and every retail run), from the DoH of the core
of ours behind any proxy (http, https, socks: Juggler sets ALWAYS_TUNNEL_VIA_PROXY on the http and https proxy of the session, the browser resolves every name by the DoH of the core and the CONNECT names the address, ``network/doh/FEATURE.md`` of the series), against the reference of the families; ``n/a`` on both sides where either first visit failed; judged behind an HTTP or an HTTPS proxy too: the channel asks no record for a CONNECT in the engines before the 75 (nsHttpChannel.cpp:8334-8344, ``httpsRRAllowed`` needs ``!UsingConnect()``), declared there with ``until_engine``, and the engine 75 asks it inside the tunnel as retail does without a proxy), ``h3.<dest>`` (the family QUIC arrived by, or none), and, for the cell of the question of HTTP/3 by the families (``Cell.sync``), reported and never judged: ``won.<dest>`` and ``sync.<dest>`` (the family that won the first visit, a race between the families), ``attempt.first.<dest>`` and ``attempt.families.<dest>`` (the family of the first connection attempt that reached the site for the name and the families attempted, read from the order of the server's record; see ``ATTEMPT_FIRST``), ``webrtc.host``
and ``webrtc.reflexive`` (candidate tokens ``type/protocol/family/role``; the role is what a page can tell: ``mdns``, ``private``, ``public``), ``webrtc.relation.host`` (the host address against the public address
of each family, read against the reference of the families), ``webrtc.relation.srflx`` (whether a server-reflexive candidate exists, read against the reference of the UDP) and ``webrtc.events`` (the order of the gathering states, the null candidate and the ICE states, against the reference of the families), and the checks beside them: ``declaration.v6``, ``atyp.family``, ``doh.types`` (each name of the page that has an A record asked for A and AAAA, ``RESOLVED_TYPES``, whatever the exit), ``doh.home`` (where the exit has no IPv4, the resolver of the machine of the browser is never asked the name of the DoH: the trap of the lab, Linux),
``machine.questions`` (the questions the processes of each run put to the resolver of the machine, a proxy at the launch, judged by name: a destination or an unknown name that ours asks and retail through the same proxy does not, and the name of the proxy by count (``ours <= retail + the lookups of the measures of the exit``), the services of the background of Firefox only shown; the destinations that the road of the launch says ours does not ask (behind a SOCKS4 proxy all of them, behind an HTTP or an HTTPS proxy the STUN server) are expected from the road, never from a list, and red in both directions: when ours asks them or when retail does not; read by process on Windows from the event log of the DNS client and by client on Linux from the log of the resolver of the network; ``_dualstack_machine_resolver``), ``zone.timezone``, ``order.atyp``, ``leak.site`` (a direct IPv6 connection of the home), ``zone.context``, ``connect.target`` (the preconnect cell: the target of the CONNECT is an address, not a name), ``h2.authority.<dest>`` (the diagnosis: the raw ``:authority`` is ``[address]:port`` for the IPv6 literal and for a name that resolves only to IPv6). An outcome is a class (``ok`` with its family, or ``error``: Firefox's own error page codes differ between a refused proxy and a missing
address, a page cannot tell and neither does this). A value that was not measured is a failure, never an agreement.

THE VISITS. A destination gets the extra visits that look for HTTP/3 (``H3_VISITS``, and one QUIC wait after the first visit) only where UDP reaches the site (``quic_road``: the network of the UDP reference carries UDP and has
no proxy road). On cli46u and behind a proxy without a UDP relay HTTP/3 cannot arrive and ``tcp.<dest>`` reads the first visit, so a case there visits each destination once (``extra_visits``).

THE KNOWN DIFFERENCES (``tests/gates/dualstack_known_differences.json``): one entry per difference, ``cell``, ``signature`` (the text ``judge`` recomputes from the records), ``why``, ``closes``, ``until_engine`` where an engine closes it (the entry declares nothing from that engine on) and ``os`` (``linux`` or ``windows``) where only one system has the difference (the entry declares nothing on the other) and, on an entry of Windows that is a difference of the lab's retail only, ``reference`` (``windows-below-22000``: the retail of the lab is Windows Server 2022, build 20348, and the machine declared is Windows 11; the entry is red on a host of build 22000 or more). A difference no entry declares
is red; an entry whose difference is no longer seen, neither in the reading of its cell nor in the ``MORE_LOOKS`` readings then made of it, is red; the file may only shorten against ``origin/main``, except for an entry on a column that main did not judge on that cell and an entry with a ``reference`` (``known_problems``, ``main_unjudged_slots``).
Each known difference is measured against retail in the same run: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import importlib
import ipaddress
import json
import os
import re
import subprocess
import sys
import urllib.parse
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Collection, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from unittest import mock

import _dualstack_cells as cells
import _dualstack_heorder as heorder
import _dualstack_lab as lab
import _dualstack_machine_resolver as machine_resolver
import _dualstack_names as lab_names
import _dualstack_proxies as proxies
import _dualstack_services as services
from _doh_servers import DOH_HOST, DOH_PROVIDER_PREFS
from _engine_tag import engine_number_of_tag
from invisible_core import seal as core_seal
from _waits import wait_until

ROOT = Path(__file__).resolve().parent.parent
KNOWN_RELATIVE = "tests/gates/dualstack_known_differences.json"
KNOWN_PATH = ROOT / KNOWN_RELATIVE
PART_VARIABLE = "DUALSTACK_PART"
REPORT_VARIABLE = "DUALSTACK_REPORT_DIR"
MAIN_FILE_VARIABLE = "DUALSTACK_MAIN_KNOWN"
MAIN_UNJUDGED_VARIABLE = "DUALSTACK_MAIN_UNJUDGED"
MAIN_REF = "origin/main"

UNMEASURED = cells.UNMEASURED
ABSENT = "absent"
FAMILY, UDP = "family", "udp"
#: The slot of the columns ``https_rr.<dest>``: who asks for the names of the page (ours direct and every retail run: the browser, to the lab's DNS; ours behind any proxy, http, https or socks: the core, through its DoH).
RESOLVER = "resolver"
#: The WebRTC columns that are read against the reference of the UDP: the server-reflexive candidates and whether one exists need a road that carries UDP, so a road with none is read against the network that
#: has none; the host candidates and where they stand (``webrtc.relation.host``) are the machine's and are read against the reference of the families.
UDP_WEBRTC_COLUMNS = ("webrtc.reflexive", "webrtc.relation.srflx")
#: The events of a gathering as the page heard them, joined in that order: read against the reference of the families (retail direct, the user at home), as one text and not as a set of tokens.
EVENTS_COLUMN = "webrtc.events"
#: The slot of the column ``preconnect.peer`` (the address a connection reached the site from, against the exit of the proxy): a system where the connection of the browser to a proxy and the connection of the
#: proxy to the site leave from the same address cannot read it (``PEER_WHY``).
PEER = "peer"
PEER_COLUMN = "preconnect.peer"
#: The key of ``lab.WINDOWS_WHY_OS`` that says why Windows cannot read ``preconnect.peer``: one adapter holds the browser, the proxies and the sites, so a connection that bypasses the proxy is not told from one that went through it by its source.
PEER_WHY = "proxies with an exit of their own, reached from a home"
#: The visits MORE than the first one a destination may get while the answer is not HTTP/3 (a count, never a time). Only a case on a network that carries UDP to the site gets them (``extra_visits``): elsewhere
#: HTTP/3 cannot arrive (cli46u drops every datagram, a proxy without a UDP relay has no direct road) and ``tcp.<dest>`` reads the first visit, so no visit after the first can change a column.
H3_VISITS = 3
SEED = cells.DEFAULT_SEED
#: Where a proxy is hosted: ``px`` (the namespace of the proxies, the road of ``clipx``) and ``pxa`` (the proxies of context A: reached from the dual-stack home over its extended LAN, leaving by an exit of their own).
WHERE_PX, WHERE_CTX = "px", lab.CONTEXT_PROXY
#: The executors a case may be run by: the one of the cells, and the three of this module.
EXECUTOR_CELLS, EXECUTOR_PLAIN, EXECUTOR_CONTEXT, EXECUTOR_PRECONNECT = "cells", "plain", "context-session", "preconnect"
#: The visit that ends the preconnect cell (the fence), a number no visit of the cells has: the executor waits for its request in the site's record, an event, never a time.
FENCE_VISIT = 99
#: The request the preconnect was made for, after the fence: a subresource the SAME document asks ``pre.test`` for. Firefox keeps the connections of one top-level site apart from those of another (the preconnect takes the
#: partition of its document: dom/base/Document.cpp, Document::MaybePreconnect, GetOriginAttributesForNetworkState), so a navigation of the tab to ``pre.test`` uses a connection of its own, on retail too, and would say nothing
#: of the reuse. With credentials (``REAL_REQUEST_JS``): the link has no ``crossorigin``, and a request without credentials uses other connections. The executor waits for it in the record, an event, never a time.
REAL_VISIT = 98
#: What the document runs to ask for the URL of ``%s`` as a subresource; the answer is not read (the record of the site says what arrived), so a failure is left to the record.
REAL_REQUEST_JS = "(fetch(%s, {mode: 'no-cors', credentials: 'include', cache: 'no-store'}).catch(function () {}), true)"
#: What the document runs to make the fence: a request to its own origin, so the document of the preconnect stays.
FENCE_REQUEST_JS = "(fetch(%s, {cache: 'no-store'}).catch(function () {}), true)"
#: The address types of the questions about ``pre.test`` that ``preconnect.dns`` reads; the question for the HTTPS record is the column ``PRE_HTTPS_COLUMN``, judged by the rule of every ``https_rr.<dest>``.
ADDRESS_TYPES = ("A", "AAAA")
#: The address types a browser that resolves a name asks for a name that has an A record, whatever the exit it goes out by: retail asks A and AAAA. Sources: Windows retail with a native resolver on a machine with only IPv4
#: (run 49156100056), and retail through the DoH, which skips the AAAA only with ``network.dns.disableIPv6`` (netwerk/dns/TRRQuery.cpp:129). A name that has only an AAAA record is not judged by this.
RESOLVED_TYPES = "+".join(ADDRESS_TYPES)
PRE_HTTPS_COLUMN = "https_rr.pre"
#: The destinations the HTTP/2 proxy diagnosis visits, in this order: the IPv6 literal of the site, and the name that only has an AAAA record.
H2_DESTINATIONS = ("lit6", "v6only")
#: The destinations that are an IPv6 literal. Firefox never uses an Alt-Svc mapping for an IPv6 literal origin (Firefox 159, FIREFOX_159_0_RELEASE 9a2dc53c369c7ae5172018b35988e1d2ffeff402, netwerk/protocol/http/AlternateServices.cpp: AltSvcMapping::Serialize 467-503 joins the fields with ':'
#: and an empty alternate host of ``h3=":port"`` becomes the origin host at 320-322, which for the literal contains ':'; the constructor that reads the string back, 505-571, splits it on ':' with no brackets; LookupMapping drops the hit at 792-801 (invalid) and 815-826 (expired);
#: GetAltServiceMapping 977-1033, called at nsHttpChannel.cpp:8264, finds nothing and the request stays HTTP/2): retail
#: reaching one without HTTP/3 on a network that carries UDP is no broken control, and ``h3.<dest>`` of it stays a compared column.
IPV6_LITERAL_DESTINATIONS = ("lit6",)
HAPPY_EYEBALLS = (("network.http.happy_eyeballs_enabled", True),)
FIRST_COMPARED = ("tcp", "h3")
HTTPS_COLUMN = "https_rr."


def destination_host(dest: str) -> str:
    """The name a destination of the matrix is loaded from: the hint site's own name, or the name (or literal) of the lab."""
    return services.HINT_HOST if dest == cells.HINT_DESTINATION else lab.destination_host(dest)


#: The destinations whose name has an HTTPS record in the zone of the lab (``services.https_record_hosts``, read from the zone and never written by hand). Their first visit is a race in Firefox 159 where the browser has no
#: TRR and no Happy Eyeballs: the channel does not wait for the record (nsHttpChannel.cpp:8343-8348 sets NS_HTTP_FORCE_WAIT_HTTP_RR only when the TRR is on, nsHttpConnectionMgr.cpp:1759-1764 holds a transaction only with that flag, and
#: nsHttpTransaction.cpp:3816 ``if (mActivated)`` discards a record that arrives after the activation), so retail itself is h2 or h3 at the first visit from one run to the next (run 48691380194: retail cli46 h2 in part 4 and h3 in
#: parts 3, 5 and 6). ``tcp.<dest>`` of these judges the outcome and the family only, the protocol is reported (``protocol.<dest>``), and ``https_rr.<dest>`` judges whether the browser asked the record.
HTTPS_DESTINATIONS = tuple(dest for dest in cells.DESTINATIONS if destination_host(dest) in services.https_record_hosts())


# ---------------------------------------------------------------------------------------------------------------------------------------------- the data

@dataclass(frozen=True)
class Road:
    """A proxy of the lab: its kind, its exit policy, its UDP mode (only a SOCKS5 proxy has one; the others carry none) and where it runs."""
    kind: str
    policy: str
    udp: str = proxies.UDP_NONE
    where: str = WHERE_PX
    #: An ``https`` proxy that offers HTTP/2 and takes CONNECT inside a stream.
    h2: bool = False
    #: An ``http`` or ``https`` proxy that serves a CONNECT to 443 and to the port of the lab's https site, and refuses any other port with 403 (``connect_ports`` of ``_dualstack_proxies``): the rule of Squid that
    #: many real proxies keep (``http_access deny CONNECT !SSL_ports``: 443 only). The sites of the lab are at ports the system picks, so the site's port stands for the 443 of the page (``proxy_configs``); the 443 itself is
    #: served too, because the core's launch reaches its echo endpoints there (``https://<address>/cdn-cgi/trace``, ``CONNECT <address>:443``), as a real Squid with ``SSL_ports`` 443 does.
    ssl_ports_only: bool = False
    #: An ``http`` or ``socks5`` proxy that takes a destination by name and never by address (``names_only`` of ``_dualstack_proxies``): the CONNECT to a literal is refused (HTTP 403, SOCKS5 reply 2) and the CONNECT to a name is
    #: resolved by the lab's DNS and served. A proxy of a provider that resolves every name with its own resolver is such a proxy.
    names_only: bool = False
    #: The id of a class of the catalogue of proxies (``_proxy_classes.CLASSES``, the file ``classes/<id>.json`` of the catalogue of the classes): the proxy of this road is the double of that class (the subclass of ``Proxy`` of its module
    #: ``tests/_proxy_class_<slug>.py``, ``ProxyConfig.klass``). Empty: the plain proxy. It is part of the name, so two roads that differ only by class are two proxies.
    klass: str = ""
    #: The browser, ours and retail, is given the proxy BY NAME: the host of the road is ``services.GATEWAY_HOST``, a name whose A records are ``lab.GATEWAY_ADDRESSES`` (the host name of a gateway that has several addresses), and
    #: the proxy listens at all of them at its one port (``ProxyConfig.also_listen``; at all but the first on a road with ``first_dead``). A road in the namespace of the proxies (``WHERE_PX``) only. It is part of the name.
    by_name: bool = False
    #: A road given by name whose proxy does NOT listen at the first address of the name (``lab.GATEWAY_ADDRESSES[0]``) and listens at the other nine: the namespace holds that address, so the TCP connection to it is refused at once (a reset: an event,
    #: neither a wait nor a black hole) and the browser has to go on to the second address. A browser that tries the next address only when the TCP connection to the previous one failed ends up at the second. It is part of the name.
    #: No cell of the matrix has this road any more: the cell ``by-name-socks5-first-dead`` left the matrix by a deliberate choice, not because it failed. The road, its listening rule below and the checks stay:
    #: the cell comes back when its run of retail is read with a log of the browser. The listening rule (no listener at the first address, one at each of the others) has its own unit test,
    #: ``tests/test_proxy_classes.py::test_a_road_whose_first_address_is_dead_is_given_no_listener_at_that_address_and_one_at_each_of_the_others_and_no_cell_has_that_road``.
    first_dead: bool = False
    #: An ``http`` proxy that serves a CONNECT to 443 only (``connect_ports`` of ``_dualstack_proxies``: the 443 where the lab answers the echo endpoints of the core's launch) and refuses with 403 a CONNECT to any other port, the port of the lab's https site
    #: included (the sites of the lab are at ports the system picks, so that port stands for the 443 of a page): the https page of the lab is refused by it, in retail as in ours. Not ``ssl_ports_only``, which serves the port of the site too. It is part of the name.
    ssl_443_only: bool = False

    def __post_init__(self) -> None:
        if self.ssl_443_only and self.ssl_ports_only:
            raise ValueError("a road serves a CONNECT to 443 only (ssl_443_only) or to 443 and the port of the site (ssl_ports_only), not both")
        if self.by_name and self.where != WHERE_PX:
            raise ValueError("a road given by name is in the namespace of the proxies (%s), not in %s: the addresses of its name are held there" % (WHERE_PX, self.where))
        if self.first_dead and not self.by_name:
            raise ValueError("a road whose first address is dead is given by name (Road.by_name): it is the first address of the name that nothing listens at")

    @property
    def name(self) -> str:
        parts = ([] if self.where == WHERE_PX else [self.where]) + [self.kind] + (["h2"] if self.h2 else []) + ([self.udp] if self.kind == proxies.SOCKS5 else []) + [self.policy] + (["ssl-ports"] if self.ssl_ports_only else []) + (["ssl-443"] if self.ssl_443_only else []) + (["names-only"] if self.names_only else []) + (["by-name"] if self.by_name else []) + (["first-dead"] if self.first_dead else []) + ([self.klass] if self.klass else [])
        return "-".join(parts)

    @property
    def carries_v6(self) -> bool:
        """Whether the protocol can name an IPv6 destination: every kind but SOCKS4."""
        return self.kind != proxies.SOCKS4


def road(kind: str, policy: str, udp: Optional[str] = None, where: str = WHERE_PX, h2: bool = False, ssl_ports_only: bool = False, names_only: bool = False, klass: str = "", by_name: bool = False, first_dead: bool = False, ssl_443_only: bool = False) -> Road:
    return Road(kind, policy, (udp or proxies.UDP_BOTH) if kind == proxies.SOCKS5 else proxies.UDP_NONE, where, h2, ssl_ports_only, names_only, klass, by_name, first_dead, ssl_443_only)


#: The last part of the id of a ``Reference`` that is started with ``-first-startup``.
FIRST_STARTUP_ID = "first-startup"


def ours_starts_on_a_new_profile(executor: str, road: Optional["Road"], workload: str) -> bool:
    """Whether the browser of ours that a run of ``(executor, road, workload)`` is read against starts on a profile Firefox has never started, the rule of the core: ``invisible_core/juggler/connection.py`` adds ``-first-startup`` to
    the launch of a profile with no ``compatibility.ini`` (Firefox writes it at the end of its first start), and Firefox then runs ``FirstStartup`` before the first window (``toolkit/modules/FirstStartup.sys.mjs`` 63, 126-128, bounded by
    ``first-startup.timeout``, ``browser/app/profile/firefox.js`` 3603). Ours has a ``compatibility.ini`` in its profile only in the runs that come back from a model (``observed_by_the_control``: the model is a browser that started once and
    ended cleanly, ``test_dualstack_matrix_e2e.returns_cell``); every other run of ours is a new profile, and the retail it is read against must start as ours does or the two launches are not the same work. The rule is this one function:
    no list of cells."""
    return not observed_by_the_control(executor, road, workload)


@dataclass(frozen=True)
class Reference:
    """One run of retail 162: the network it runs in (a label of the plan; ``clipx`` with a ``road`` is the retail through that proxy), what it visits and the prefs it is given."""
    net: str
    workload: str
    road: Optional[Road] = None
    prefs: Tuple[Tuple[str, Any], ...] = ()
    executor: str = EXECUTOR_CELLS
    #: The type of answer the network of the run holds back for the names that have both families (``_dualstack_latency``): None is the network of the lab (nothing is held), ``AAAA`` its twin. A network that holds nothing, for a run
    #: whose client has both families, whose browser has IPv6 and that has no road and is not a race on purpose (``aaaa_first``), declares the order too: the AAAA answer arrives first (``AAAA_FIRST``, ``aaaa_first``), so the family of the first connection to such a name is declared by the network (``declared_family``), never read from the race of retail.
    held: Optional[str] = None
    #: The site holds the TLS handshake of the IPv4 connection until the one of IPv6 completed (``Profile.tls_after_ipv6``): the order in which the two succeed is decided by that event. With ``held`` ``AAAA`` or nothing held
    #: (then for the dual-stack name alone).
    tls_after_ipv6: bool = False
    #: The A and the AAAA answers of a name with an HTTPS record go out after that record (``Profile.https_first``): the order opposite to the one ``https_after_answers`` declares. Only with nothing held.
    https_first: bool = False
    #: Retail started on a NEW profile with the command-line flag ``-first-startup`` (``FirstStartup.sys.mjs``: the first window waits for the first Nimbus update). None (the default) is the rule of the core, written once in
    #: ``ours_starts_on_a_new_profile``: the flag goes on the run exactly when the browser of ours it is read against starts on a profile with no ``compatibility.ini``; a value written in the constructor says otherwise
    #: (``remote-cli46``). It is part of the id only where it is not what the rule gives: the run of a reference that could come back from a model and is started on a new profile is a run of its own, never shared with the
    #: reference of the same network and workload that comes back, and it never comes back (``test_dualstack_matrix_e2e.returns_reference``).
    first_startup: Optional[bool] = None
    #: The prefs of the BUILD the run reads once from the browser itself and writes in its record (``build_prefs``, the case key ``read_prefs``). Not part of the id: it adds a read, not a run.
    reads: Tuple[str, ...] = ()

    @property
    def id(self) -> str:
        parts = [self.net] + ([self.road.name] if self.road is not None else []) + [self.workload]
        if self.prefs:
            parts.append(",".join("%s=%s" % pair for pair in self.prefs))
        if self.held is not None:
            parts.append("held=%s" % self.held)
        if self.tls_after_ipv6:
            parts.append("tls-after-ipv6")
        if self.https_first:
            parts.append("https-first")
        if self.first_startup != ours_starts_on_a_new_profile(self.executor, self.road, self.workload):
            parts.append(FIRST_STARTUP_ID if self.first_startup else "no-" + FIRST_STARTUP_ID)
        return "/".join(parts)

    @property
    def reads_the_rollouts(self) -> bool:
        """Whether the run makes the reads of the rollouts of Nimbus on its first visit (the case key ``model_reads``, the check ``MODEL_CHECK``): only a reference that is on a new profile although the rule would let it come back from a model
        (``remote-cli46``, whose ours cannot come back). A run that is on a new profile by the rule (every run through a road, every run that no control observes) only starts with the flag: it makes no read it was not made for."""
        return bool(self.first_startup) and not ours_starts_on_a_new_profile(self.executor, self.road, self.workload)

    def __post_init__(self) -> None:
        if self.first_startup is None:
            object.__setattr__(self, "first_startup", ours_starts_on_a_new_profile(self.executor, self.road, self.workload))

    @property
    def aaaa_first(self) -> bool:
        """The order the network of the run is declared to answer in (``AAAA_FIRST``): the same function as the one of ``Cell.aaaa_first``, written to the lab with ``held`` (``test_dualstack_matrix_e2e.World.set_network``)."""
        return aaaa_first(self.net, self.held, self.road, ipv6_off=ipv6_off_in_the_browser(self.prefs), sync=self.id in sync_reference_ids())

    @property
    def https_after_addresses(self) -> bool:
        """``https_after_addresses`` of this retail run, written to the lab with ``held``."""
        return not self.https_first and https_after_addresses(self.net, self.road, ipv6_off=ipv6_off_in_the_browser(self.prefs), holds_https=holds_https(self), happy_eyeballs=heorder.happy_eyeballs_on(self.prefs))

    @property
    def https_after_answers(self) -> Tuple[str, ...]:
        """``https_after_answers`` of this retail run, written to the lab with ``held``."""
        return () if self.https_first else https_after_answers(self.net, self.held, self.road, ipv6_off=ipv6_off_in_the_browser(self.prefs), happy_eyeballs=heorder.happy_eyeballs_on(self.prefs))


def home_twin(r: Road) -> Road:
    """The same double as ``r`` (kind, exit policy, options) hosted where the dual-stack home reaches it (``WHERE_CTX``, the namespace ``pxa``), so a retail run in ``cli46`` can go through it."""
    return replace(r, where=WHERE_CTX)


def retail_through(workload: str, r: Road, executor: str = EXECUTOR_CELLS) -> Reference:
    """The retail run through the proxy ``r``: where it runs and which double it goes through. ``executor`` is the one of the cell it is the reference of (a cell of the plain page is made by ``EXECUTOR_PLAIN``, and so is its retail run).

    THE RULE: a retail reference behind SOCKS4 runs in a network whose DNS answers the zone of the lab (the home line, ``cli46``, through the twin of the road with the SAME exit policy: ``home_twin``); ours stays
    in ``clipx``, whose resolver is the trap that records and refuses every question. The retail run behind SOCKS5, HTTP or HTTPS stays in ``clipx`` through the road itself: those browsers send the NAME to the proxy
    and ask no DNS of their own machine.
    Sources, Firefox 159: behind SOCKS4 the browser resolves the names itself (``network.proxy.socks_remote_dns`` is false by default: modules/libpref/init/StaticPrefList.yaml:16027-16030;
    netwerk/base/nsProtocolProxyService.cpp:2135-2139), so a real user behind a SOCKS4 proxy has a local DNS that answers. In ``clipx`` retail got dnsNotFound for every name (run 50518071631, part 1, Linux,
    ``retail-clipx_socks4-v4first_standard``: dual, v6only and v4only ``error:dnsNotFound``), a reference that is no user."""
    if r.kind == proxies.SOCKS4:
        return Reference(lab.DUAL_STACK, workload, road=home_twin(r), executor=executor)
    return Reference(lab.PROXY_CLIENT, workload, road=r, executor=executor)


@dataclass(frozen=True)
class Context:
    """A context of the browser of ours with a road of its own, and the destinations it visits. ``webrtc``: the page of the context also runs the WebRTC gathering of the ``standard`` workload (the same STUN servers) on the
    document of its first destination that loaded, and its columns (``ctx:<name>/webrtc.*``) are read against retail at the home line of its road (``road_references``, the ``standard`` workload). ``tcp_of_its_road``: the ``tcp.<dest>`` of its destinations
    (``ctx:<name>/tcp.<dest>``) is compared with retail at the home line of the road of the context (``road_references``, the ``standard`` workload), as its WebRTC columns, and not with the reference of the cell: the family a context
    reads follows its own road. False: it is compared with the reference of the cell (``Cell.ref_family``)."""
    name: str
    road: Road
    destinations: Tuple[str, ...]
    webrtc: bool = False
    tcp_of_its_road: bool = False


#: The check of the name of the DoH of a session whose exit has no IPv4: the browser sends the NAME to the exit (the proxy resolves it with the DNS of the exit) and never asks the resolver of its own machine for it.
DOH_HOME_CHECK = "doh-home"
#: The checks of the cell of the HTTPS record behind a proxy that takes names only and carries no UDP (``NAMES_ONLY_H3_CELL``): the CONNECT of the page names the site, and no datagram reaches the site direct.
CONNECT_NAME_CHECK, DIRECT_UDP_CHECK = "connect-name", "direct-udp"
#: The name of the second context of a cell judged on the outcome (``Cell.contexts``): a new context of the SAME browser loading the same destinations after the first context, on the road of the cell (the cell of the HTTPS record, after the first
#: context had its answers of the DoH: the state of the browser that the first answers set, the DoH of the browser tried on HTTP/3 first, is the browser's, so it is in force for the second context and not for the first) or, in a cell whose road and
#: whose context road are both given by name, on ANOTHER road (``Cell.ref_context_outcome``: retail through that road is read beside it). A load of its own, judged by its own column.
SECOND_CONTEXT = "second-context"
#: The name of the third context of a cell judged on the outcome: a context of the same browser after the second one, on the road of the cell and on the same workload, only where the cell has both (``Cell.contexts`` is then ``(SECOND_CONTEXT, THIRD_CONTEXT)``,
#: both on the road of the cell: the cell reads what a page of a context reads of the lookup of its name, one context after another, with retail through the road of the cell as the one reference).
THIRD_CONTEXT = "third-context"
#: The check of the cell of the class ``socks-reply-4-after-three-seconds-to-a-service-of-mozilla`` (and of no other cell): of the names the double of the road refused, how many the browser then asks the resolver of its own machine for (``check_direct_after_refusal``).
#: It reads the records of ours AND those of retail through the same double: retail is the meter, as for ``CONNECT_START_CHECK``.
DIRECT_AFTER_REFUSAL_CHECK = "direct-after-refusal"
#: The check of the cells that give the proxy to the browser by the NAME of its gateway (``Road.by_name``): at which of the addresses of that name each browser connected, ours and retail through the same double (``check_name_address``). Like
#: ``DIRECT_AFTER_REFUSAL_CHECK`` it reads the records of the double in both legs, and retail is the meter. The same check reads, beside the addresses, the questions each browser put to the resolver of its own machine for that name (``NAME_QUESTIONS_COLUMN``, ``check_name_questions``).
NAME_ADDRESS_CHECK = "name-address"
#: The columns of that check: the addresses of the name the double accepted a connection at, as indices in ``lab.GATEWAY_ADDRESSES`` (``0,3``), and how many distinct ones there are. The columns of the proxy of a second context on another road have the
#: suffix ``.ctx:<name>``.
NAME_ADDRESS_COLUMN, NAME_ADDRESSES_COLUMN = "name.address", "name.addresses"
#: The check of the cell ``by-name-http-contexts-sites`` (and of no other cell): the questions a browser given its proxy by the NAME of its gateway puts to the resolver of its own machine for that name do not grow with the contexts it opens and the sites it visits
#: (``check_name_questions_flat``): the questions that arrived before the end of the first visit are the questions that arrived before the end of the last one, the one count of a browser with one context and one site. It reads the records of ours only (the moments the visits
#: ended, ``record["visits_ended"]``, and the log of its machine's resolver), and it is not ``NAME_ADDRESS_CHECK``: it asks nothing of retail, whose browser has one context (the same two readings are SHOWN for retail, cut at the moments its own visits ended, never compared). The same cell SHOWS, for each leg, what the resolver was asked after the last visit
#: ended, i.e. when the browser closes (``NAME_QUESTIONS_CLOSING_COLUMN``), and the telemetry prefs each browser holds (``NAME_QUESTIONS_TELEMETRY_COLUMN``): readings, never compared.
NAME_QUESTIONS_FLAT_CHECK = "name-questions-flat"
NAME_QUESTIONS_FLAT_COLUMN = "name.questions.flat"
#: The columns the cell shows beside that check (their prefix is ``NAME_QUESTIONS_COLUMN``, so ``judge_cell`` keeps them with the readings): the questions of the first visit and of the whole workload (ours), what each leg asked after its last visit ended, and the telemetry prefs of each build.
NAME_QUESTIONS_FIRST_COLUMN, NAME_QUESTIONS_WHOLE_COLUMN = "name.questions.first", "name.questions.whole"
NAME_QUESTIONS_CLOSING_COLUMN = "name.questions.closing"
NAME_QUESTIONS_TELEMETRY_COLUMN = "name.questions.telemetry"
#: The prefs read from each browser that decide whether it sends a ping when it closes and where it sends it (``toolkit/components/telemetry``): the state of the telemetry on both sides, read from the browsers and not from what the lab wrote.
TELEMETRY_PREFS = ("datareporting.healthreport.uploadEnabled", "datareporting.policy.dataSubmissionEnabled", "toolkit.telemetry.enabled", "toolkit.telemetry.reportingpolicy.firstRun",
                   "toolkit.telemetry.server", "toolkit.telemetry.shutdownPingSender.enabled", "toolkit.telemetry.unified")
#: The check of the cell of the class ``socks5-takes-addresses`` (and of no other cell): what each CONNECT to a site of the workload names, the site by its name or by an address (``check_connect_form``). It reads the records of the double of the road in both legs: retail is the meter.
CONNECT_FORM_CHECK = "connect-form"
#: The time check of the same cell: the page loaded as soon as the proxy answered, and did not wait for the idle timeout of HTTP/3 (``check_connect_start``). Its threshold is a pref of the BUILD under test (``H3_IDLE_TIMEOUT_PREF``, read
#: from the browser, never a number written here); retail through the same proxy, in the same job, is the meter of the load (``Cell.ref_outcome``).
CONNECT_START_CHECK = "connect-start"
H3_IDLE_TIMEOUT_PREF = "network.http.http3.idle_timeout"
#: The unit of that pref: SECONDS. modules/libpref/init/StaticPrefList.yaml:17023-17026 (``value: 30``) and netwerk/protocol/http/Http3Session.cpp:162 hand it to ``NeqoHttp3Conn::Init``, which makes ``Duration::from_secs(idle_timeout.into())``
#: (netwerk/socket/neqo_glue/src/lib.rs:517); Navigation Timing reads milliseconds.
H3_IDLE_TIMEOUT_MS_PER_UNIT = 1000
#: The check of the request a browser sends an HTTP proxy for an http:// page, read in the proxy's record of ours and of retail through the same road (``check_absolute_form``): the form it came in, a tunnel or the absolute form. For the workload whose page is served on
#: port 80 (``plain-80``) it also reads what the site received of the request (``check_site_request``): the request line and the headers a proxy that carries a request in the absolute form may move, change or drop.
ABSOLUTE_FORM_CHECK = "absolute-form"
#: The check of the https page behind an HTTP proxy that refuses the CONNECT to its port, in ours and in retail through the same road (``check_connect_refused``): the error each shows and the refused CONNECT in the proxy's record.
CONNECT_REFUSED_CHECK = "connect-refused"
#: The check of the cell of the class ``socks-reply-4-to-connect-by-name-and-by-address`` (and of no other cell): the error of the navigation to each destination the road cannot carry (``Cell.unreachable``), read in the records of ours and of retail through the same double
#: (``check_navigation_error``). The proxy answers 0x04 (host unreachable) to the CONNECT, and retail reads it as a name that does not exist: nsSOCKSIOLayer.cpp:937-939 (0x04 is ``PR_BAD_ADDRESS_ERROR``), nsSocketTransport2.cpp:237-238 (it becomes ``NS_ERROR_UNKNOWN_HOST``),
#: nsDocShell.cpp:3377-3385 (the error page ``dnsNotFound``), Firefox 159.
NAVIGATION_ERROR_CHECK = "navigation-error"
#: The column of that check (one for each destination: ``navigation.error.<dest>``) and the outcome both legs must read: the error page ``dnsNotFound``.
NAVIGATION_ERROR_COLUMN = "navigation.error."
EXPECTED_NAVIGATION_ERROR = "error:dnsNotFound"
#: The checks a cell judged on the outcome (``Cell.ref_outcome``) may carry: each reads the records of ours only (its launch, the declaration, the log of the proxy, the echo, the DoH, the trap, the HTTPS record behind
#: a proxy that takes names only), never a reading of retail (``CONNECT_START_CHECK`` reads one reading of retail, the meter of the load, and the records of ours; ``DIRECT_AFTER_REFUSAL_CHECK``, ``ABSOLUTE_FORM_CHECK``, ``NAME_ADDRESS_CHECK`` and ``CONNECT_FORM_CHECK`` read the records of the double of both legs, retail's the meter).
#: ``exit-asked`` is read with the outcome (``verify_outcome_checks``); the others are read by ``judge_cell`` once the outcome is green, as in every other cell. ``doh`` is the one whose dispatcher also runs, on Windows, the control
#: of the home line a cell keeps (``reference_resolution_problems``): that control reads ``ref_family``, which says only that the reference is broken and decides nothing about ours.
#: The check ``preconnect`` of a cell run by the preconnect executor is the one other check allowed: it reads ours against the home line (``ref_family``), as every reading of a cell behind a proxy; the run of ``ref_outcome`` is judged on the outcome only (the real request reached the site).
OUTCOME_CHECKS = ("exit-asked", "declaration", "atyp", "doh", DOH_HOME_CHECK, CONNECT_NAME_CHECK, DIRECT_UDP_CHECK, CONNECT_START_CHECK, DIRECT_AFTER_REFUSAL_CHECK, ABSOLUTE_FORM_CHECK, NAME_ADDRESS_CHECK, CONNECT_FORM_CHECK, CONNECT_REFUSED_CHECK, NAVIGATION_ERROR_CHECK, NAME_QUESTIONS_FLAT_CHECK)


@dataclass(frozen=True)
class Cell:
    id: str
    group: str
    net: str
    side: str = "ours"
    road: Optional[Road] = None
    workload: str = "standard"
    ref_family: Optional[Reference] = None
    ref_udp: Optional[Reference] = None
    prefs: Tuple[Tuple[str, Any], ...] = ()
    declaration: Optional[str] = None
    expect_v6: Optional[bool] = None
    contexts: Tuple[Context, ...] = ()
    checks: Tuple[str, ...] = ()
    executor: str = EXECUTOR_CELLS
    #: A Windows config key (``lab.WINDOWS_WHY_OS``) that keeps this cell off Windows, whatever its references.
    windows_key: Optional[str] = None
    #: The home of the plan (``lab.CLIENTS``) whose families the Windows lab holds while this cell runs there, when it is not the dual-stack one: ``direct-cli4`` and the cells behind a proxy that takes names only (their home line
    #: is cli4) run on a lab with IPv4 only (``lab.WindowsLab(label="cli4")``), the same client as on Linux, so the network of this cell and of its references is not read as the home with NAT44 that Windows cannot make.
    windows_home: Optional[str] = None
    sync: bool = False
    #: The product promises to refuse this launch (direct, on an exit with no IPv4): the cell asserts the refusal, nothing is compared.
    refusal: bool = False
    #: On Windows, a cell that sets this is launched with ``udp_stun_servers`` naming the lab's STUN over IPv4 and over IPv6, so that the engine observes the IPv6 of the exit; the retail browser is given nothing. On Linux every cell is (``build_case``).
    #: On Windows the cells that set it and run there are ``context-b`` (its context gathers WebRTC and its reference, the home with both families, is one Windows makes); e1-permission is Linux only (``windows_key``), e1e-permission-no-udp
    #: has a reference on the network that filters UDP, which Windows does not make, and ``context-d`` and ``context-e`` are off Windows with their reference ``cli4`` (the home with IPv4 only).
    exit_stun: bool = False
    #: The fixed UDP ports of the lab's STUN (``_dualstack_services.STUN_FIXED_PORTS``) at which the launch of ours measures the UDP of its exit, in a cell that stands for a class of proxy whose catalogue entry names ports (``request.ports``): ``build_case``
    #: writes ``udp_stun_servers`` as the lab's STUN over IPv4 at each of them, on Linux and on Windows, from any engine (an IPv4 entry is read by every core; the class has no IPv6 on the road, so no IPv6 entry is asked). Set by the module of the class, never decided
    #: from the id of the cell. Empty: the launch of ours is given what ``exit_stun`` and the platform say.
    exit_stun_ports: Tuple[int, ...] = ()
    #: The launch of ours measures the UDP of its exit with the STUN list the core asks in production (``invisible_core._udp_exit.DEFAULT_STUN_SERVERS``, read through ``stun_servers(None)`` when the case is built, never copied), carried to the
    #: lab: ``build_case`` writes ``udp_stun_servers`` as the lab's STUN of the family of each entry, at the port of that entry, in the order of the list, on Linux and on Windows; the entries over IPv6 from the engine that takes them
    #: (``ENGINE_WITH_STUN6``). A port of the list that the lab's STUN does not answer at (``_dualstack_services.STUN_FIXED_PORTS``) is refused. The cell measures the product, not a list of the catalogue. Set by the module of the class, never decided from
    #: the id of the cell; refused together with ``exit_stun_ports``. False: the launch of ours is given what ``exit_stun_ports``, ``exit_stun`` and the platform say.
    exit_stun_core: bool = False
    #: The site holds the TLS of the IPv4 connection until the IPv6 one completed (``Reference.tls_after_ipv6``): its references are given the same network.
    tls_after_ipv6: bool = False
    #: The address answers of a name with an HTTPS record go out after that record (``Reference.https_first``): its references are given the same network, and the preference and the first connection of ours are compared with retail's.
    https_first: bool = False
    #: The type of answer the network of the cell holds back (``Reference.held``): its references are given the same network. None: nothing is held, and a cell that ``aaaa_first`` says so of (both families at its client, IPv6 on in its browser, no road, no road in a context, not ``sync``) is then given the order ``AAAA_FIRST`` (``Cell.aaaa_first``);
    #: the family ours must read for a name of ``HE_DESTINATIONS`` is the one the condition of its reference declares (``declared_family``), whoever wins the race.
    #: Behind a road (its own or a context's), where nothing is held, the DoH of the lab alone sends the AAAA first (``doh_aaaa_first``).
    held: Optional[str] = None
    #: A preconnect cell towards ``https://pre.test`` only: retail run directly in the same network towards ``http://pre.test`` (its twin cell's reference). Where the real request of the retail run of the
    #: families went over QUIC, ``preconnect.reuse`` and ``preconnect.openings`` are read against this one (``check_preconnect_readings``). None in every other cell.
    ref_plain: Optional[Reference] = None
    #: Retail run through THE SAME proxy as the cell, with no prefs of its own (retail's defaults plus what ``cells.retail_road_prefs`` writes for that road). Only its OUTCOME is read, never a reading: the cell is judged on the outcome
    #: first (``judge_outcome``): ours launches, passes its checks and loads every destination of its workload that this run loads (a destination of ``unreachable`` is the other way), and this run must load every one of them (a proxy of
    #: the lab that refuses what retail sends proves nothing). When that is green the READINGS are compared with the home line of the road (``ref_family`` and ``ref_udp``, both retail run directly, which such a cell must have),
    #: as the cell of any proxy; when it is red the outcome is the verdict and no reading is compared. None in every other cell.
    ref_outcome: Optional[Reference] = None
    #: The destinations of the workload that the road cannot reach: for a road which takes names only a resource written as an IP address (the browser sends the address, the proxy takes names only; a home line reaches it), and for
    #: the plain proxy what its exit has no family for (``unreachable_through``: an exit with IPv4 only has no route to the IPv6 literal or to the name that has only an AAAA, and SOCKS4 with its default prefs resolves the name itself and sends an IPv4 address, so it cannot carry the IPv6 literal or the name that has only an AAAA). Only a cell
    #: that has ``ref_outcome`` has them. It is the declared difference from the home line, measured by this cell against retail through the same proxy and against the home line: the retail run through the same proxy must not
    #: load them (one that does is a problem of the reference: the proxy of the lab tunnelled an address, so it does not take names only), ours loading one is a difference (``load.<dest> ours=ok expected=not loaded``, red),
    #: and the readings against the home line skip them. stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    unreachable: Tuple[str, ...] = ()
    #: Retail through the road of the SECOND CONTEXT, when that road is not the road of the cell (the proxy the browser is launched with): the same page through the proxy ``new_context(proxy=...)`` is given, with no prefs of its own
    #: (``retail_through(workload, road of the context)``). Only a cell whose road and the road of its second context are both given by name (``Road.by_name``) has it, and it must have it: the core measures the exit of a context only when
    #: the endpoint of its proxy is not already in the cache of the browser (``context_exit`` of the core measures only the first context with an endpoint, and the proxy of the launch is already there), so a second context on the road of the launch
    #: asks the proxy of the context nothing and proves nothing of how that proxy is given. On another road the core must ask it, and the page must load through it where retail loads it (``judge_outcome``, ``verify_context_road``). None where the second
    #: context is on the road of the cell (``names-only-h3``: retail through that road is ``ref_outcome``) and in every cell without a second context.
    ref_context_outcome: Optional[Reference] = None

    @property
    def aaaa_first(self) -> bool:
        """The order the network of the cell is declared to answer in (``AAAA_FIRST``): the same function as the one of ``Reference.aaaa_first``, written to the lab with ``held`` (``test_dualstack_matrix_e2e.World.set_network``)."""
        return aaaa_first(self.net, self.held, self.road, contexts=self.contexts, ipv6_off=ipv6_off_in_the_browser(self.prefs, self.declaration), sync=self.sync)

    @property
    def https_after_addresses(self) -> bool:
        """``https_after_addresses`` of this cell, written to the lab with ``held``."""
        return not self.https_first and https_after_addresses(self.net, self.road, contexts=self.contexts, ipv6_off=ipv6_off_in_the_browser(self.prefs, self.declaration), holds_https=holds_https(self), happy_eyeballs=heorder.happy_eyeballs_on(self.prefs))

    @property
    def https_after_answers(self) -> Tuple[str, ...]:
        """``https_after_answers`` of this cell, written to the lab with ``held``."""
        return () if self.https_first else https_after_answers(self.net, self.held, self.road, contexts=self.contexts, ipv6_off=ipv6_off_in_the_browser(self.prefs), happy_eyeballs=heorder.happy_eyeballs_on(self.prefs))

    @property
    def doh_aaaa_first(self) -> bool:
        """Whether the DoH of the lab sends the A of a name of ``HE_DESTINATIONS`` after its AAAA in this run (``_dualstack_latency`` ``doh_aaaa_first``): a cell that has a road, its own or in a context, resolves with the DoH behind it,
        holds nothing, is no race on purpose and has IPv6 on in the browser. Never together with ``aaaa_first``; a reference never has it (retail behind a road sends the names to the proxy)."""
        behind_a_road = self.road is not None or any(c.road is not None for c in self.contexts)
        return behind_a_road and self.held is None and not self.sync and not ipv6_off_in_the_browser(self.prefs, self.declaration)

    def __post_init__(self) -> None:
        if self.unreachable and self.ref_outcome is None:
            raise ValueError("the cell %s has unreachable destinations and no ref_outcome: a destination a road cannot reach is declared against retail through the same proxy, which only a cell judged on the outcome has" % self.id)
        if self.ref_context_outcome is not None and self.ref_outcome is None:
            raise ValueError("the cell %s has a ref_context_outcome and no ref_outcome: the retail run of a second context is read beside the one of the cell, which only a cell judged on the outcome has" % self.id)
        if self.ref_outcome is None:
            return
        if self.road is None:
            raise ValueError("the cell %s has a ref_outcome and no road: the retail run it is judged against goes through the proxy of the cell" % self.id)
        if self.ref_outcome.road != retail_through(self.ref_outcome.workload, self.road).road:
            raise ValueError("the cell %s has a ref_outcome that does not go through the road of the cell (%s): it must be retail through the same proxy (``retail_through``: behind SOCKS4 its twin on the home line)" % (self.id, self.road.name))
        if self.ref_outcome.prefs != ():
            raise ValueError("the cell %s has a ref_outcome with prefs of its own: retail runs with its defaults and the prefs of the road only" % self.id)
        if CONNECT_START_CHECK in self.checks and H3_IDLE_TIMEOUT_PREF not in self.ref_outcome.reads:
            raise ValueError("the cell %s has the check %s and its ref_outcome does not read %s: retail through the same proxy is the meter of the load, and its record must carry the pref of its build" % (self.id, CONNECT_START_CHECK, H3_IDLE_TIMEOUT_PREF))
        if self.ref_family is None:
            raise ValueError("the cell %s has a ref_outcome and no ref_family: its readings are compared with the home line of its road (road_references), as every cell behind a proxy" % self.id)
        through_proxy = [slot for slot in ("ref_family", "ref_udp") if getattr(self, slot) is not None and getattr(self, slot).road is not None]
        if through_proxy:
            raise ValueError("the cell %s has a ref_outcome and its %s goes through a proxy: the reference of its readings is the home line, retail run directly (the outcome is the one reference through the proxy)" % (self.id, " and ".join(through_proxy)))
        if self.ref_plain is not None:
            raise ValueError("the cell %s has a ref_outcome and a ref_plain: a cell judged on the outcome reads no preconnect against a plain twin" % self.id)
        other = [c for c in self.checks if c not in OUTCOME_CHECKS and not (c == "preconnect" and self.executor == EXECUTOR_PRECONNECT)]      # the preconnect cell reads its readings of ours against the home line (``ref_family``), as any cell behind a proxy
        if other:
            raise ValueError("the cell %s has a ref_outcome and the checks %s, which are not in OUTCOME_CHECKS %s: a cell judged on the outcome reads the records of ours only" % (self.id, other, OUTCOME_CHECKS))
        if self.contexts:
            names = tuple(c.name for c in self.contexts)
            if names not in ((SECOND_CONTEXT,), (SECOND_CONTEXT, THIRD_CONTEXT)) or any(c.destinations != tuple(reads_of(self.workload)) for c in self.contexts):
                raise ValueError("the cell %s has a ref_outcome and contexts: a cell judged on the outcome has one road and one workload, and at most one more context of the same browser (%s) on that workload, on the road of the cell or on another road given by name like it, or two more (%s and %s) on the road of the cell" % (self.id, SECOND_CONTEXT, SECOND_CONTEXT, THIRD_CONTEXT))
            if len(self.contexts) == 2 and any(c.road != self.road for c in self.contexts):
                raise ValueError("the cell %s has a ref_outcome and contexts: its two more contexts (%s and %s) are on the road of the cell, where retail through that road is its ref_outcome; a context on another road is judged alone, with its own ref_context_outcome" % (self.id, SECOND_CONTEXT, THIRD_CONTEXT))
            context = self.contexts[0]
            if context.road == self.road:
                if self.ref_context_outcome is not None:
                    raise ValueError("the cell %s has a ref_outcome and contexts: its %s is on the road of the cell, where retail through that road is its ref_outcome, and a ref_context_outcome says nothing more" % (self.id, SECOND_CONTEXT))
            else:
                lacking = ["the road of the cell (%s) is not given by name (Road.by_name)" % self.road.name] if not self.road.by_name else []
                lacking += ["the road of the %s (%s) is not given by name (Road.by_name)" % (SECOND_CONTEXT, context.road.name)] if not context.road.by_name else []
                if self.ref_context_outcome is None:
                    lacking.append("it has no ref_context_outcome (retail through the road of the %s: ``retail_through(workload, road of the context)``)" % SECOND_CONTEXT)
                elif self.ref_context_outcome != retail_through(self.workload, context.road):
                    lacking.append("its ref_context_outcome is not retail through the road of the %s (%s), with no prefs of its own" % (SECOND_CONTEXT, context.road.name))
                if lacking:
                    raise ValueError("the cell %s has a ref_outcome and contexts: a %s on another road than the cell's is judged only where both roads are given by name, with retail through its road beside it, and %s" % (self.id, SECOND_CONTEXT, "; ".join(lacking)))
        elif self.ref_context_outcome is not None:
            raise ValueError("the cell %s has a ref_context_outcome and no context on another road: retail through the road of a second context is read only where that context is not on the road of the cell" % self.id)
        if NAME_ADDRESS_CHECK in self.checks and not self.road.by_name:
            raise ValueError("the cell %s has the check %s and its road (%s) is not given by name (Road.by_name): the addresses of a name are read where the browser is given the name of the gateway" % (self.id, NAME_ADDRESS_CHECK, self.road.name))
        if NAME_QUESTIONS_FLAT_CHECK in self.checks and not (self.road.by_name and self.road.kind == proxies.HTTP and self.contexts and len(reads_of(self.workload)) > 1):
            raise ValueError("the cell %s has the check %s and it is not a browser given an HTTP proxy by name (Road.by_name) that visits two sites or more in two contexts or more (%s, %s): there is nothing that could grow" % (self.id, NAME_QUESTIONS_FLAT_CHECK, self.contexts, reads_of(self.workload)))
        absent = [d for d in self.unreachable if d not in reads_of(self.workload)]
        if absent:
            raise ValueError("the cell %s has unreachable destinations %s that its workload %s does not visit (it visits %s)" % (self.id, absent, self.workload, reads_of(self.workload)))

    @property
    def context_references(self) -> Tuple[Reference, ...]:
        """The retail runs the columns of the contexts that are read against the home line of their own road (the WebRTC of a context that gathers, the ``tcp.<dest>`` of a context with ``tcp_of_its_road``): for each such context the references of the home line of its road (``road_references``, the ``standard`` workload)."""
        found = [r for ctx in self.contexts if ctx.webrtc or ctx.tcp_of_its_road for r in road_references(ctx.road) if r is not None]
        return tuple(dict.fromkeys(found))

    @property
    def references(self) -> Tuple[Reference, ...]:
        found = [r for r in (self.ref_family, self.ref_udp, self.ref_plain, self.ref_outcome, self.ref_context_outcome) if r is not None] + list(self.context_references)
        return tuple(dict.fromkeys(found))

    @property
    def udp_reference(self) -> Optional[Reference]:
        return self.ref_udp if self.ref_udp is not None else self.ref_family


@dataclass(frozen=True)
class Ports:
    """What the servers of the lab published: the site's port, the hint site's, the STUN's, the plain echo's, each proxy ``name -> (host, port)`` and the two plain sites'."""
    site: int
    hint: int
    stun: int
    echo: int
    proxies: Dict[str, Tuple[str, int]]
    #: The ports of the two plain sites (``services.PlainSiteServer``): where ``http://pre.test`` is served, and where the page that names it is.
    plain: int = 0
    plain_page: int = 0

    def __post_init__(self) -> None:
        # The plain echo (``_dualstack_echo.EchoServer``: the wildcard, port 0, the system's pick) is the port the cell ``e2-plain-http-connect-refused`` sends its request to, in absolute form as retail does, and the road of that cell refuses a CONNECT to it, so a tunnel would fail the page: it must be neither
        # the 443 of the echo endpoints of the core's launch nor the port of the site, the two the road serves (``proxy_configs``).
        if self.echo in (services.HTTPS_PORT, self.site):
            raise ValueError("the plain echo is at port %d, which the proxy of the CONNECT to a port it does not allow serves (443 and the port of the site %d): the cell could not prove a refusal" % (self.echo, self.site))


@dataclass(frozen=True)
class Difference:
    column: str
    signature: str
    unmeasured: bool = False


@dataclass
class RunData:
    """What one run left: the record of the executor, the declaration read from the browser's own environment (None: not seen), and the slice of each server's log written during the run."""
    record: Dict[str, Any]
    declared: Optional[str] = None
    site_log: List[Dict[str, Any]] = field(default_factory=list)
    echo_log: List[Dict[str, Any]] = field(default_factory=list)
    doh_log: List[Dict[str, Any]] = field(default_factory=list)
    #: The questions the browser (and the core before it) put to the lab's DNS during the run: ``name``, ``type`` and the rest of ``_dualstack_dns``'s record. Shown in the report, never compared.
    dns_log: List[Dict[str, Any]] = field(default_factory=list)
    #: The records of the lab's STUN written during the run (``service`` ``stun``: ``via``, ``port``, ``mapped``). Shown in the report (``stun_sources``), never compared.
    stun_log: List[Dict[str, Any]] = field(default_factory=list)
    proxy_log: List[Dict[str, Any]] = field(default_factory=list)
    #: The questions the resolver of the browser's own machine (the trap of the lab: ``_dualstack_trap``) received during the run, the answers to the connectivity service of Firefox included (``lab.trap_queries`` tells them
    #: apart). None where the lab has no such resolver (Windows has one resolver, the lab's DNS): a check that reads it then has not measured.
    trap_log: Optional[List[Dict[str, Any]]] = None
    extra: Dict[str, Any] = field(default_factory=dict)
    #: The logs of the machine's resolver the harness could not read for this run (``"trap"``: the file of the trap is missing on Linux; ``"dns"``: the file of the lab's DNS is missing): a check that needs one says ``unmeasured`` (red), never zero questions.
    unread: Tuple[str, ...] = ()
    #: The files of the Firefox log the run was observed by (``he_control``): None for a run that was not observed (nothing is judged), an empty list for one that was and left none.
    mozlog: Optional[List[Path]] = None
    #: The DNS path of the browser's machine, as the lab that built it says (``_dualstack_lab.dns_path_of``): ``he.control`` names it in a problem of the browser part. None where the caller did not name it.
    dns_path: Optional[str] = None
    #: What the laboratory found out about the double of the class of the cell BEFORE the leg of ours (``test_dualstack_matrix_e2e.probe_relay``, ``relay_probe_module``): ``{"client": the answer of the probe, "records": the records the double wrote for it}``, None for a cell
    #: that has no such probe. The records are written before the marks of the logs of the run (``execute``), so they are in none of the slices above; ``verify_class_rule_fired`` hands this to the module of the class (``probe_problems``).
    relay_probe: Optional[Dict[str, Any]] = None


#: The services of the lab whose records are the record of the sites of a run (``RunData.site_log``).
SITE_SERVICES = ("site", "hint", "plain", "plain-page", services.PAGE_80_SERVICE)


def after_the_mark(records: Sequence[Dict[str, Any]], mark: int) -> List[Dict[str, Any]]:
    """The records of a log that belong to the run that begins at ``mark`` (the number of records the log held when it began): those that arrived after the mark, minus those of a connection that was accepted BEFORE it. The
    order is the order of arrival (the position, the ``seq`` the server wrote), never the moment of a write: the launch that reads the prefs of ours (``cells.read_ours_prefs``) ends before the run begins, and a record
    of one of ITS connections that arrives late (a request the server read after the browser was closed) is after the mark and is not the run's. A connection is ``(service, conn)``; a record with no ``conn`` (a datagram, a
    DNS question) is the run's when it is after the mark."""
    older = {(r.get("service"), r.get("conn")) for r in records[:mark] if r.get("conn") is not None}
    return [r for r in records[mark:] if r.get("conn") is None or (r.get("service"), r.get("conn")) not in older]


def slices_of(site_records: Sequence[Dict[str, Any]], proxy_records_by_log: Sequence[Sequence[Dict[str, Any]]], names: Collection[str]) -> Dict[str, List[Dict[str, Any]]]:
    """The slices of the servers' records a run reads, from what its servers wrote during it (``RunData`` takes them as its keywords): ``site_log`` (the records of ``SITE_SERVICES``), ``echo_log``, ``doh_log`` and
    ``stun_log`` (the records of that ``service``) of the services' log, and ``proxy_log`` (the records of the proxies named ``names``, of every proxy log in turn). A record of another service, such as the note of a worker
    the pool of a process had to create (``service`` ``workers``; ``proxy`` None in a proxy log), is in none of them."""
    return {"site_log": [r for r in site_records if r.get("service") in SITE_SERVICES], "echo_log": [r for r in site_records if r.get("service") == "echo"],
            "doh_log": [r for r in site_records if r.get("service") == "doh"], "stun_log": [r for r in site_records if r.get("service") == "stun"],
            "proxy_log": [r for records in proxy_records_by_log for r in records if r.get("proxy") in names]}


@dataclass
class CellResult:
    cell: str
    differences: List[Difference]
    reference_problems: List[str] = field(default_factory=list)
    readings_ours: Dict[str, str] = field(default_factory=dict)
    readings_retail: Dict[str, str] = field(default_factory=dict)
    #: Where to look when the cell is red and has a UDP relay (``udp_where``): what the core measured of the UDP of its exit in the run of ours and what the double carried and dropped, by port, in that leg. Empty for a cell with no relay. Said in the red line of ``judge``.
    udp_where: str = ""


@dataclass(frozen=True)
class Perimeter:
    """What a system runs of a cell: whether it runs at all, the slots it cannot read, and ``why_os`` for each configuration it lacks (``(key, why, cost)`` of ``lab.WINDOWS_WHY_OS``)."""
    runs: bool = True
    skip_slots: Tuple[str, ...] = ()
    why_os: Tuple[Tuple[str, str, str], ...] = ()
    #: The home the lab of this system is made for while the cell runs (``lab.WindowsLab(label=...)``): the families of that home are the families of the lab's adapter. ``lab.DUAL_STACK`` unless the cell says otherwise (``Cell.windows_home``).
    lab_home: str = lab.DUAL_STACK


# ---------------------------------------------------------------------------------------------------------------------------------------------- the workloads

#: What each case visits and reads. ``standard`` is the whole matrix; the others are the narrow cells (the destinations a column needs, nothing else).
WORKLOADS: Dict[str, Dict[str, Any]] = {
    "standard": {"destinations": list(lab.DESTINATIONS) + [cells.HINT_DESTINATION], "h3_visits": H3_VISITS, "session": True,
                 "webrtc": {"permission": False, "stun": list(cells.STUN_KINDS)}},
    "permission": {"destinations": ["dual"], "h3_visits": 0, "session": False, "webrtc": {"permission": True, "stun": list(cells.STUN_KINDS)}},
    "hint": {"destinations": [cells.HINT_DESTINATION], "h3_visits": H3_VISITS, "session": False, "webrtc": None},
    "dual-only": {"destinations": ["dual"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The dual name and the IPv4 literal of the site, one visit each: the cell behind a proxy that takes names only, where the browser sends the literal as an address (``names-only-literal``).
    "dual-lit4": {"destinations": ["dual", "lit4"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The two names that lead to an IPv4 address of the site and its IPv4 literal, one visit each: the cell behind a proxy that takes addresses, where each CONNECT to the site names the site by its name or by an address (``socks5-takes-addresses-form``).
    "dual-v4only-lit4": {"destinations": ["dual", "v4only", "lit4"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The two names that lead to an address of the site, one visit each: the cell that counts what a browser asks the resolver of its machine for the name of its proxy while two sites (two top-level sites, so two keys of the cache of the connections) are visited in each of two contexts
    #: (``by-name-http-contexts-sites``, the check ``NAME_QUESTIONS_FLAT_CHECK``).
    "dual-v4only": {"destinations": ["dual", "v4only"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The name that leads to an IPv4 address of the site (``v4only``, which the zone gives A ``lab.SITE4``) and the name the zone does not have (``nxdomain``, NXDOMAIN), one visit each: the cell behind a SOCKS5 proxy that answers 0x04 to the CONNECT of the first by name and by address and to the CONNECT of the
    #: second by name (``socks5-unreachable-by-address``, ``socks5-unreachable-by-name``): neither page loads and the error of the navigation is the reading.
    "v4only-nxdomain": {"destinations": ["v4only", "nxdomain"], "h3_visits": 0, "session": False, "webrtc": None},
    "lit6": {"destinations": ["lit6"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The diagnosis of the HTTP/2 proxy: the IPv6 literal of the site first, then the name that resolves only to IPv6, one visit each (the order is the one the proxy's record is read in, ``h2_authority_readings``).
    "h2-authority": {"destinations": list(H2_DESTINATIONS), "h3_visits": 0, "session": False, "webrtc": None},
    #: The preconnect cell: the executor of this module loads the page and the fence; the cell reads the site's record.
    "preconnect": {"destinations": [], "reads": [], "h3_visits": 0, "session": False, "webrtc": None, "scheme": "https"},
    #: The same cell with the preconnect towards ``http://pre.test`` at the port of the lab's plain site (``services.PlainSiteServer``).
    "preconnect-plain": {"destinations": [], "reads": [], "h3_visits": 0, "session": False, "webrtc": None, "scheme": "http"},
    #: E2: the visit is made by the executor of this module (plain HTTP at the lab's plain echo), so the case names none and the cell READS the dual name.
    "plain": {"destinations": [], "reads": ["dual"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The same visit as ``plain``, at port 80 (``page_port``): the dual name over ``http`` with no port in the URL, served by the page on port 80 of the lab (``services.PAGE_80_SERVICE``, at the addresses of the site). A proxy sees it as the request of an
    #: ``http://`` page to its default port: a tunnel to port 80 (ours, where the proxy accepts it) or ``GET http://host/path`` (retail).
    "plain-80": {"destinations": [], "reads": ["dual"], "h3_visits": 0, "session": False, "webrtc": None, "page_port": services.HTTP_PORT},
    #: The contexts A, B and C: the default context visits nothing, each context its own destinations.
    "contexts": {"destinations": [], "h3_visits": 0, "session": False, "webrtc": None},
}


def reads_of(workload: str) -> List[str]:
    """The destinations of the default context a workload READS (what it visits, unless it says otherwise)."""
    spec = WORKLOADS[workload]
    return list(spec.get("reads", spec["destinations"]))


#: The destinations whose name has both families and decides its first connection by Happy Eyeballs: the ones the control column reads (``he.control``).
HE_DESTINATIONS = ("dual", cells.HINT_DESTINATION)


def he_hosts(workload: str) -> List[str]:
    """The names of ``HE_DESTINATIONS`` that ``workload`` reads, as the lab's DNS knows them."""
    return [destination_host(d) for d in reads_of(workload) if d in HE_DESTINATIONS]


def observed_by_the_control(executor: str, road: Optional[Road], workload: str) -> bool:
    """Whether a run is observed by ``he.control``: its browser resolves the names itself (no road, the executor of the cells) and it reads a name of ``HE_DESTINATIONS``."""
    return executor == EXECUTOR_CELLS and road is None and bool(he_hosts(workload))


#: The networks of the lab whose UDP is carried: retail must reach HTTP/3 there, or the h3 columns compare two absences.
UDP_NETWORKS = ("cli4", "cli6", "cli46")
FAMILY_NET = {proxies.V4: "cli4", proxies.V6: "cli6", proxies.V6FIRST: "cli46", proxies.V4FIRST: "cli46"}


def road_references(r: Road) -> Tuple[Reference, Optional[Reference]]:
    """``(the reference of the families, the reference of what travels over UDP or None when it is the same)`` of a proxy road, with the standard workload."""
    if r.kind == proxies.SOCKS4:
        if r.policy == proxies.V6:
            both = retail_through("standard", r)      # the control that the road carries nothing: retail behind SOCKS4 on the home line (``retail_through``) loads no destination (``refusal_control``)
            return both, None
        family = Reference("cli4", "standard")
    else:
        family = Reference(FAMILY_NET[r.policy], "standard")
    if r.kind == proxies.SOCKS5 and r.udp in (proxies.UDP_BOTH, proxies.UDP_STRICT):      # they carry the families of the exit policy: the same families as the exit
        return family, None
    if r.kind == proxies.SOCKS5 and r.udp == proxies.UDP_EXTRA and r.policy in (proxies.V6FIRST, proxies.V4FIRST):      # extra carries both: coherent only where the exit has both
        return family, None
    if r.kind == proxies.SOCKS5 and r.udp == proxies.UDP_V4 and r.policy == proxies.V4:
        return family, None
    return family, Reference("cli46u", "standard")


def road_expects_v6(r: Road, family: Reference) -> bool:
    """Whether the declaration of the session must say IPv6: the network of the reference has it and the road can carry it."""
    return 6 in lab.client(family.net).families and r.carries_v6


#: The first engine whose declaration is ``v4=<address>;v6=<0|1>`` and no more: the engine 74 refuses a third field, the engine 73 reads ``p6`` beside them.
ENGINE_WITHOUT_P6 = 74
#: The first engine whose core takes an IPv6 STUN server (``[ip]:port``) in ``udp_stun_servers``: ours is launched with the lab's STUN over IPv4 and
#: over IPv6 from this engine on, and over IPv4 alone before it, where the core refuses an IPv6 literal (on Linux every cell; on Windows the cells that ask it, and from this engine on only, see ``build_case``).
ENGINE_WITH_STUN6 = 74
#: The first engine whose HTTP/2 CONNECT names an origin the browser does not replace with an address it resolved as Mozilla's expression does (engine source commit 0510a2bbec, netwerk/protocol/http/StealthConnectTarget.cpp,
#: ``StealthConnectAuthorityOf``: the origin is returned unchanged; Firefox 159 netwerk/protocol/http/Http2StreamTunnel.cpp:309-312 builds ``GetOrigin() + ":" + port``, so an IPv6 literal is written without brackets, the
#: same as retail). Only an address resolved through the proxy is written as an RFC 3986 authority (bracketed). Before it the engine writes the literal unbracketed and puts the name of a destination in the authority.
ENGINE_WITH_MOZILLA_AUTHORITY = 74


def engine_number() -> int:
    """The number of the engine under test: the ``N`` of the tag of ``invisible_core.seal.active_seal()``, ``firefox-N`` or ``firefox-N-candidate``, read at each call. Not
    ``invisible_core.constants.CONTRACT_N``: the core sets it to 0 for the seal of a candidate by its own choice. A tag with no number (``local``) is an error that names the tag, never 0. Never the
    ``.dist-info`` of the distribution, which can be stale."""
    tag = core_seal.active_seal().tag
    number = engine_number_of_tag(tag)
    if number is None:
        raise RuntimeError("the lab does not know which engine is under test: the tag of the active seal is %r and it must be a seal 'firefox-N' or 'firefox-N-candidate'" % (tag,))
    return number


def declaration_text(label: str, v6: bool, engine: Optional[int] = None) -> str:
    """The value of ``STEALTHFOX_WEBRTC_NETWORK`` for a launch in ``label``, in the form of ``engine`` (the one the installed core is sealed to when None, ``engine_number``): its private IPv4 address and
    ``v6=<0|1>``, and for an engine before ``ENGINE_WITHOUT_P6`` also ``p6=<the /64 of its IPv6 address>`` (empty without IPv6), as that engine reads them."""
    home = lab.client(label)
    assert home.v4 is not None and home.v6 is not None
    text = "v4=%s;v6=%d" % (home.v4.client, 1 if v6 else 0)
    if (engine_number() if engine is None else engine) >= ENGINE_WITHOUT_P6:
        return text
    prefix = "%s/64" % ipaddress.ip_interface("%s/64" % home.v6.client).network.network_address if v6 else ""
    return "%s;p6=%s" % (text, prefix)


def _ours_proxy_prefs() -> Tuple[Tuple[str, Any], ...]:
    return tuple(sorted(DOH_PROVIDER_PREFS.items()))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the catalogue

ROAD_KINDS = ((proxies.HTTP, None), (proxies.HTTPS, None), (proxies.SOCKS5, proxies.UDP_BOTH), (proxies.SOCKS5, proxies.UDP_V4), (proxies.SOCKS5, proxies.UDP_NONE), (proxies.SOCKS4, None))
HE_PREFS = HAPPY_EYEBALLS
#: The roads of the extra cells (their proxies are hosted by the catalogue too).
LAUNCH_ROAD = road(proxies.SOCKS5, proxies.V4)
CONTEXT_ROAD_DUAL = road(proxies.SOCKS5, proxies.V6FIRST)
CONTEXT_ROAD_V4 = road(proxies.SOCKS5, proxies.V4)
CONTEXT_ROAD_V6 = road(proxies.SOCKS5, proxies.V6)
HOME_SOCKS5_V4 = road(proxies.SOCKS5, proxies.V4, where=WHERE_CTX)
HOME_HTTP_V4 = road(proxies.HTTP, proxies.V4, where=WHERE_CTX)
#: A SOCKS5 relay that applies RFC 1928 section 7 (the association is bound to the source port of the first datagram), and the HTTPS proxy that takes CONNECT inside HTTP/2.
STRICT_ROAD = road(proxies.SOCKS5, proxies.V4, proxies.UDP_STRICT)
H2_ROAD = road(proxies.HTTPS, proxies.V6FIRST, h2=True)
PLAIN_ROAD = road(proxies.HTTP, proxies.V4FIRST)
#: An HTTP proxy that refuses a CONNECT to any port but the one of the https site (which stands for the lab's 443 of the page) and the 443 of the echo endpoints of the core's launch: the road of the two cells of the CONNECT to a
#: port the proxy does not allow (the one refused is the port of the plain echo, ``Ports.echo``, a port the system picks that is neither of the two).
SSL_PORTS_ROAD = road(proxies.HTTP, proxies.V6FIRST, ssl_ports_only=True)
#: The same proxy that refuses the port of the https site too (``Road.ssl_443_only``): the road of the cell where the CONNECT of the https page is refused, in ours and in retail.
SSL_443_ROAD = road(proxies.HTTP, proxies.V6FIRST, ssl_443_only=True)
#: A SOCKS5 relay that carries IPv6 although the exit has only IPv4 (the core's rule: coherent only when the relay carries none of the families the exit lacks): no UDP is expected.
EXTRA_ROAD = road(proxies.SOCKS5, proxies.V4, proxies.UDP_EXTRA)
NO_UDP_V6_ROAD = road(proxies.SOCKS5, proxies.V6FIRST, proxies.UDP_NONE)
#: The two proxies that take names only (``Road.names_only``), with an exit that has IPv4 only: the SOCKS5 one carries no UDP (UDP ASSOCIATE is refused with reply 2, connection not allowed by ruleset: the answer a residential provider that takes names only gives
#: on its endpoint that carries no UDP, census of 18/12/2026, the catalogue of the classes), the HTTP one has no such thing. The outcome of the cells is judged against retail run through the same proxy (``Cell.ref_outcome``), their readings against the
#: user at home on the road (``road_references``).
NAMES_ONLY_GROUP = "names-only"
NAMES_ONLY_SOCKS5_ROAD = road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, names_only=True)
NAMES_ONLY_HTTP_ROAD = road(proxies.HTTP, proxies.V4, names_only=True)


#: The home with IPv4 only that the Windows lab can be (``lab.WindowsLab(label=...)``: its adapter holds IPv4 addresses only, and ``lab.WindowsLab.check_ipv4_only`` reads from the system that no adapter has an IPv6 address that is not link-local).
WINDOWS_IPV4_ONLY_HOME = "cli4"


def _direct_cells() -> List[Cell]:
    out = []
    for label in ("cli4", "cli6", "cli46", "cli46u"):
        if label == "cli6":      # the product promises to refuse a direct launch on an exit with no IPv4: the cell asserts the refusal (retail is still run there: the control that IPv6 works)
            out.append(Cell("direct-cli6", "direct", label, ref_family=Reference(label, "standard"), checks=("refusal",), refusal=True))
            continue
        out.append(Cell("direct-" + label, "direct", label, ref_family=Reference(label, "standard"), expect_v6=6 in lab.client(label).families, checks=("declaration", "zone") + (("host-ports",) if label == "cli46" else ()),
                        windows_home=label if label == WINDOWS_IPV4_ONLY_HOME else None))
    return out


def refusal_behind(r: Road) -> bool:
    """Whether the core refuses a launch behind this road: SOCKS4 names no IPv6 address, so behind one whose exit has only IPv6 no echo can be asked and the exit cannot be measured."""
    return r.kind == proxies.SOCKS4 and r.policy == proxies.V6


def refusal_control(cell: Cell) -> bool:
    """Whether the reference of the families of ``cell`` is the control of a refusal whose road loads no destination: the cell asserts the refusal of the core (``refusal``), behind a road that ``refusal_behind`` says carries nothing
    (SOCKS4 whose exit has only IPv6), and its ``ref_family`` is retail through that road (``retail_through``).

    That control is read for what it says and for nothing else: retail loads no destination through the road, and its WebRTC has no page to run on. SOCKS4 sends the proxy IPv4 addresses only and the exit has no IPv4, so every
    visit fails (run 50518071631, Windows, ``error:connectionFailure`` for the six destinations, with a resolver that answered); for a destination that is an IPv6 address Firefox tries SOCKS5 (netwerk/socket/nsSOCKSIOLayer.cpp:459-462,
    Firefox 159) and the double of SOCKS4 answers ``bad_request``. With no page loaded the WebRTC has no secure document to run on (``webrtc: no destination of the default context was reached``), so its four columns are unmeasured.
    This is the same reason the core refuses the launch. The rule holds for this reference only: every other reference is asked for every column measured (``control_problems``)."""
    return cell.refusal and cell.road is not None and refusal_behind(cell.road) and cell.ref_family is not None and cell.ref_family.road == retail_through("standard", cell.road).road


def judged_on_the_outcome(r: Road) -> bool:
    """Whether the cell of the plain proxy ``r`` is judged on the outcome against retail through the same proxy (``Cell.ref_outcome``): the cells that stand for a class of real proxies in ``_proxy_classes.CLASSES`` (``covered_by``),
    that is, the exit with both families (``v4first`` and ``v6first``, every kind: ``accepts-connect-by-address-and-name``) and the SOCKS5 proxy with the exit ``v4`` (``fixed-exit-without-session-parameter``)."""
    return r.policy in (proxies.V4FIRST, proxies.V6FIRST) or (r.kind == proxies.SOCKS5 and r.policy == proxies.V4)


def unreachable_through(r: Road) -> Tuple[str, ...]:
    """The destinations of the lab that the plain proxy ``r`` cannot carry, so that retail through it does not load them and ours must not either (``Cell.unreachable``), in the order of ``lab.DESTINATIONS``: a destination of a
    family the exit lacks (a name with no address of the exit's families fails, SOCKS5 reply 4 and HTTP 502; a literal of the other family fails, SOCKS5 reply 3, SOCKS4 0x5B and HTTP 502), and the IPv6 literal where the protocol
    cannot name it (SOCKS4): retail through SOCKS4 with the defaults of its prefs (``network.proxy.socks_remote_dns`` false: ``cells.retail_road_prefs``) resolves the name itself and sends the proxy an IPv4 address, so the IPv6 literal
    and the name that has only an AAAA (which it resolves to an IPv6 address it cannot send) do not load, whatever the exit has.

    The retail run that decides this is the one of ``retail_through``: on the home line (``cli46``), whose DNS answers the zone, through the twin of the road. For a destination that is an IPv6 address retail behind
    SOCKS4 does not stay on version 4: it tries SOCKS5 (netwerk/socket/nsSOCKSIOLayer.cpp:459-462, \"Try socks5 if the destination address is IPv6\"), so the double of SOCKS4 records ``bad_request`` (\"a SOCKS4 proxy was sent
    version byte 5\") and ``lit6`` and ``v6only`` do not load, which is what this list says."""
    exit_families = set(proxies.preference(r.policy))
    gone = [dest for dest, family in (("v6only", 6), ("v4only", 4), ("lit6", 6), ("lit4", 4)) if family not in exit_families or (family == 6 and not r.carries_v6)]
    return tuple(dest for dest in lab.DESTINATIONS if dest in gone)


def _proxy_cells() -> List[Cell]:
    out = []
    for kind, udp in ROAD_KINDS:
        for policy in proxies.POLICIES:
            r = road(kind, policy, udp)
            family, udp_ref = road_references(r)
            if refusal_behind(r):      # SOCKS4 carries no IPv6 and the exit has only IPv6: the core cannot measure the exit and refuses the launch (retail through the proxy is still run: the control)
                out.append(Cell("proxy-" + r.name, "proxy", "clipx", road=r, ref_family=family, ref_udp=udp_ref, prefs=_ours_proxy_prefs(), expect_v6=road_expects_v6(r, family),
                                checks=("refusal",), refusal=True))
                continue
            checks = ["declaration"] + (["atyp", "doh"] if kind == proxies.SOCKS5 else ["doh"] if kind == proxies.SOCKS4 else [])
            if policy == proxies.V6:      # an exit with no IPv4: the name of the DoH goes to the exit, never to the resolver of the machine of the browser
                checks.append(DOH_HOME_CHECK)
            outcome = dict(ref_outcome=retail_through("standard", r), unreachable=unreachable_through(r)) if judged_on_the_outcome(r) else {}
            out.append(Cell("proxy-" + r.name, "proxy", "clipx", road=r, ref_family=family, ref_udp=udp_ref, prefs=_ours_proxy_prefs(), expect_v6=road_expects_v6(r, family),
                            checks=tuple(checks), **outcome))
    return out


def _extra_cells() -> List[Cell]:
    cli46_dual = Reference("cli46", "dual-only")
    return [
        Cell("context-a", "context", "cli46", workload="contexts", prefs=_ours_proxy_prefs(), ref_family=Reference("cli4", "dual-only"), expect_v6=True,
             contexts=(Context("socks5v4", HOME_SOCKS5_V4, ("dual",)), Context("httpv4", HOME_HTTP_V4, ("dual",))), checks=("declaration", "order", "leak"),
             windows_key="proxies with an exit of their own, reached from a home"),
        #: The launch is on IPv4 only (``v6=0``) and the context has a proxy of its own with both families: its page gathers WebRTC (``Context.webrtc``) and reads the candidates against retail at the home line of its
        #: road, the dual-stack home (host IPv4 and IPv6, server-reflexive of both). Runs on Windows as it did.
        Cell("context-b", "context", "clipx", road=LAUNCH_ROAD, workload="contexts", prefs=_ours_proxy_prefs(), ref_family=cli46_dual, expect_v6=False, exit_stun=True,
             contexts=(Context("dual", CONTEXT_ROAD_DUAL, ("dual",), webrtc=True),), checks=("declaration",)),
        #: The same launch with a second context whose proxy has an exit with IPv4 only, read against retail at the home with IPv4 only (``cli4``, which Windows cannot make: off Windows with the key of that network).
        Cell("context-e", "context", "clipx", road=LAUNCH_ROAD, workload="contexts", prefs=_ours_proxy_prefs(), ref_family=cli46_dual, expect_v6=False, exit_stun=True,
             contexts=(Context("dual", CONTEXT_ROAD_DUAL, ("dual",), webrtc=True), Context("v4", CONTEXT_ROAD_V4, ("dual",), webrtc=True, tcp_of_its_road=True)), checks=("declaration",)),
        #: The other way round: the launch is on a road with both families (``v6=1``), the contexts are the ones of ``context-e``.
        Cell("context-d", "context", "clipx", road=CONTEXT_ROAD_DUAL, workload="contexts", prefs=_ours_proxy_prefs(), ref_family=cli46_dual, expect_v6=True, exit_stun=True,
             contexts=(Context("v4", CONTEXT_ROAD_V4, ("dual",), webrtc=True, tcp_of_its_road=True), Context("dual", CONTEXT_ROAD_DUAL, ("dual",), webrtc=True)), checks=("declaration",)),
        Cell("context-c", "context", "clipx", road=LAUNCH_ROAD, workload="contexts", prefs=_ours_proxy_prefs(), contexts=(Context("own", CONTEXT_ROAD_V6, ("dual",)),),
             checks=("context-zone", DOH_HOME_CHECK), executor=EXECUTOR_CONTEXT, windows_key="browser with a proxy and no direct road"),
        #: ``launch_server`` serves no persistent profile, so ours-remote cannot come back from a model and stays on a NEW profile; the pair is coherent (new with new): its retail reference is retail on a new profile started
        #: with ``-first-startup``, which holds the first window until the first Nimbus update ends (``FirstStartup.sys.mjs``, ``BrowserContentHandler.sys.mjs`` 706-712), and is no run of ``direct-cli46``'s reference.
        Cell("remote-cli46", "remote", "cli46", side="ours-remote", ref_family=Reference("cli46", "standard", first_startup=True), expect_v6=True, checks=("declaration", "zone", "model")),
        #: The twin network (``_dualstack_latency``): the lab holds the AAAA of the names that have both families until the site has accepted the IPv4 connection of the same client (never a time) and answers the A at once, so both browsers read the A first and connect over IPv4
        #: where Happy Eyeballs waits for the preferred family no longer than its own delay. The same dual-stack home, the same name: the first visit of ``dual`` is read against retail in the network of the A first, as it is read
        #: in the network that holds nothing (the AAAA within the wait of Happy Eyeballs after the A or before it) by every other cell.
        Cell("held-aaaa-cli46", "held", "cli46", workload="dual-only", held=heorder.HELD_AAAA, ref_family=Reference("cli46", "dual-only", held=heorder.HELD_AAAA), expect_v6=True,
             checks=("declaration",)),
        #: The same network with one order more (``Profile.tls_after_ipv6``): the AAAA arrives after the browser opened its IPv4 connection, the IPv6 attempt starts while that one is in progress, and the site completes the TLS of the IPv4
        #: connection only after the IPv6 one, so IPv6 wins by that event, for ours as for retail. The delay between attempts stays the one of Firefox (``KEPT_TLS_HELD``).
        Cell("late-aaaa-cli46", "held", "cli46", workload="dual-only", held=heorder.HELD_AAAA, tls_after_ipv6=True, ref_family=Reference("cli46", "dual-only", held=heorder.HELD_AAAA, tls_after_ipv6=True), expect_v6=True,
             checks=("declaration",)),
        Cell("e4-sym", "e4", "cli46", workload="hint", prefs=HE_PREFS, declaration=declaration_text("cli46", True), ref_family=Reference("cli46", "hint", prefs=HE_PREFS), checks=(), sync=True),
        #: The same visit with the opposite order (``Profile.https_first``): the HTTPS record of the name, with its hints, goes out first and the A and the AAAA answers behind it, the order a Linux resolver gives on its own
        #: in most runs. Happy Eyeballs of ours must prefer the same family and make the same first connection as retail's.
        Cell("e4-https-first", "e4", "cli46", workload="hint", prefs=HE_PREFS, declaration=declaration_text("cli46", True), ref_family=Reference("cli46", "hint", prefs=HE_PREFS, https_first=True), checks=(), sync=True, https_first=True),
        Cell("e4-v6off", "e4", "cli46", workload="hint", prefs=HE_PREFS, declaration=declaration_text("cli46", False), ref_family=Reference("cli4", "hint", prefs=HE_PREFS), checks=()),
        Cell("e1-permission", "e1", "cli46", workload="permission", ref_family=Reference("cli46", "permission"), expect_v6=True, checks=("declaration",), exit_stun=True,
             windows_key="a machine whose host addresses are only its own"),
        Cell("e1e-permission-no-udp", "e1", "clipx", road=NO_UDP_V6_ROAD, workload="permission", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46u", "permission"), expect_v6=True,
             checks=("declaration",), exit_stun=True),
        Cell("e2-plain-http", "e2", "clipx", road=PLAIN_ROAD, workload="plain", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46", "plain", executor=EXECUTOR_PLAIN),
             executor=EXECUTOR_PLAIN),
        Cell("e2-plain-http-connect-refused", "e2", "clipx", road=SSL_PORTS_ROAD, workload="plain", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46", "plain", executor=EXECUTOR_PLAIN),
             ref_outcome=retail_through("plain", SSL_PORTS_ROAD, EXECUTOR_PLAIN), checks=(ABSOLUTE_FORM_CHECK,), executor=EXECUTOR_PLAIN),
        Cell("e2-https-connect-allowed", "e2", "clipx", road=SSL_PORTS_ROAD, workload="dual-only", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46", "dual-only"), checks=("connect-allowed",)),
        # The https page behind the proxy that serves 443 only: its CONNECT to the port of the site is refused with 403, in retail as in ours, so the page does not load on either side (``unreachable``) and the error each shows is the one of Mozilla (``check_connect_refused``).
        Cell("e2-https-connect-refused", "e2", "clipx", road=SSL_443_ROAD, workload="dual-only", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46", "dual-only"), ref_outcome=retail_through("dual-only", SSL_443_ROAD),
             checks=(CONNECT_REFUSED_CHECK,), unreachable=("dual",)),
        Cell("proxy-socks5-strict-v4", "strict", "clipx", road=STRICT_ROAD, ref_family=road_references(STRICT_ROAD)[0], prefs=_ours_proxy_prefs(), expect_v6=False,
             checks=("declaration", "atyp", "doh")),
        Cell("proxy-socks5-extra-v4", "extra", "clipx", road=EXTRA_ROAD, ref_family=road_references(EXTRA_ROAD)[0], ref_udp=road_references(EXTRA_ROAD)[1], prefs=_ours_proxy_prefs(),
             expect_v6=False, checks=("declaration", "atyp", "doh")),
        Cell("preconnect-http-proxy", "preconnect", "clipx", road=PLAIN_ROAD, workload="preconnect", prefs=_ours_proxy_prefs(),
             ref_family=Reference("cli46", "preconnect", executor=EXECUTOR_PRECONNECT), checks=("preconnect", "connect-target"), executor=EXECUTOR_PRECONNECT,
             ref_plain=preconnect_reference("cli46", "preconnect-plain")),
    ] + _preconnect_cells()


def _names_only_cells() -> List[Cell]:
    """``socks5-names-only``, ``http-names-only`` and ``names-only-literal``: the dual name (and, in the last, an IPv4 literal) loaded behind a proxy that takes names only. The OUTCOME is judged against retail run through THE SAME
    proxy (``Cell.ref_outcome``, ``judge_outcome``): the launch of ours measures the exit through the proxy (``exit-asked``) and the page loads where it loads for retail. The READINGS (family, protocol, HTTP/3, WebRTC) keep
    the reference of every cell behind a proxy: the user at home on the road of the proxy (``road_references``: ``ref_family``, and ``ref_udp`` where the road's UDP is another network), with the workload of the cell, and
    the declaration the road makes (``road_expects_v6``). ``names-only-literal`` visits the IPv4 literal too: a road that takes names only cannot reach it (the browser sends the address), a home line does (``Cell.unreachable``).
    On Windows they run in the lab of their home, the one with IPv4 only (``Cell.windows_home``), with the outcome and the readings of the family; the UDP columns (reference ``cli46u``, the dual-stack network that filters UDP,
    which Windows cannot make) are read on Linux only (``Perimeter.skip_slots``, ``Perimeter.why_os``)."""
    out: List[Cell] = []
    for cell_id, r, workload, unreachable in (("socks5-names-only", NAMES_ONLY_SOCKS5_ROAD, "dual-only", ()), ("http-names-only", NAMES_ONLY_HTTP_ROAD, "dual-only", ()),
                                              ("names-only-literal", NAMES_ONLY_SOCKS5_ROAD, "dual-lit4", ("lit4",))):
        family, udp = road_references(r)
        out.append(Cell(cell_id, NAMES_ONLY_GROUP, "clipx", road=r, workload=workload, prefs=_ours_proxy_prefs(), ref_family=Reference(family.net, workload), ref_udp=Reference(udp.net, workload) if udp is not None else None,
                        expect_v6=road_expects_v6(r, family), ref_outcome=retail_through(workload, r), checks=("exit-asked",), unreachable=unreachable,
                        windows_home=family.net if family.net == WINDOWS_IPV4_ONLY_HOME else None))
    return out


#: The cell of the HTTPS record behind a proxy that takes names only and carries no UDP, in a home that has a direct road to the site. ``clipx`` (the other cells of a proxy that takes names only) has no road to the site, so a datagram
#: it sent around the proxy would go nowhere and a count of zero at the site would read the same whether the browser sent none or the lab could not hear it: the browser of this cell is in the dual-stack home, which reaches the site
#: direct (IPv4 and IPv6, TCP and UDP), and the proxy is one that home reaches (``WHERE_CTX``, the namespace of the proxies with an exit of their own). The proxy is the one of the class seen in the census of 18/12/2026 (a private study
#: repository): SOCKS5, names only, UDP ASSOCIATE refused with reply 2.
NAMES_ONLY_H3_GROUP, NAMES_ONLY_H3_CELL = "names-only-h3", "names-only-h3-direct-home"
HOME_NAMES_ONLY_SOCKS5_ROAD = road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, where=WHERE_CTX, names_only=True)
#: The first bytes of the datagram the test sends to the UDP port of the site, per family, before the browser starts (``test_dualstack_matrix_e2e.send_udp_probe``): a QUIC packet has the high bit of its first byte set, this has not.
UDP_PROBE = b"LABPROBE"
assert len(UDP_PROBE) == services.UDP_HEAD_BYTES


def _names_only_h3_cells() -> List[Cell]:
    """``names-only-h3-direct-home``: ``h3hint.test`` (``HINT_DESTINATION``) loaded by the browser of the dual-stack home through ``HOME_NAMES_ONLY_SOCKS5_ROAD``. The outcome is judged against retail through the SAME proxy from the same
    home (``Cell.ref_outcome``, ``judge_outcome``), then the load of the same page in the second context of the same browser (``SECOND_CONTEXT``, a column of its own), then ``connect-name`` and ``direct-udp`` read the records of ours (the whole run, both contexts). The READINGS are compared with the user at home on the road of the proxy (``road_references``), as the cells of
    the other proxies that take names only are. Linux only (``windows_key``): Windows has one adapter, so a datagram that goes around the proxy cannot be told from one that went through it by its source."""
    r = HOME_NAMES_ONLY_SOCKS5_ROAD
    family, udp = road_references(r)
    return [Cell(NAMES_ONLY_H3_CELL, NAMES_ONLY_H3_GROUP, "cli46", road=r, workload="hint", prefs=_ours_proxy_prefs(), ref_family=Reference(family.net, "hint"), ref_udp=Reference(udp.net, "hint") if udp is not None else None,
                 expect_v6=road_expects_v6(r, family), ref_outcome=Reference("cli46", "hint", road=r, reads=(H3_IDLE_TIMEOUT_PREF,)), checks=("exit-asked", CONNECT_NAME_CHECK, DIRECT_UDP_CHECK, CONNECT_START_CHECK),
                 contexts=(Context(SECOND_CONTEXT, r, tuple(reads_of("hint"))),), windows_key="proxies with an exit of their own, reached from a home")]


#: The reference of the plain preconnect that starts with Happy Eyeballs off: retail run directly in the home that has both families, towards ``http://pre.test`` (the one the cells ``preconnect-{http,https,socks5}-proxy-plain`` are compared with).
PLAIN_PRECONNECT_REFERENCE = ("cli46", "preconnect-plain")
HAPPY_EYEBALLS_OFF = (("network.http.happy_eyeballs_enabled", False),)
#: Why that reference is given the pref, and only that one. Sources: Firefox 159, FIREFOX_159_0_RELEASE; the lines are those of the tag.
PLAIN_PRECONNECT_REFERENCE_WHY = (
    "The cell measures whether the real request reuses the connection the preconnect opened. network.http.happy_eyeballs_enabled is one byte of the key of the connection (byte 10, 'H' or '.': nsHttpConnectionInfo.cpp:165, "
    "nsHttpConnectionInfo.h:226-227 and 318-319): the speculative connection reads the pref when the preconnect starts (nsHttpHandler.cpp:2596-2597) and the channel when the real request starts (nsHttpChannel.cpp:8381-8387, "
    "and 8352-8354 for the pref), so a pref that changes between the two gives them two keys, the real request does not reuse the connection and the site accepts two. A rollout can change the pref while the browser runs "
    "(the feature manifest sets it on the default branch: FeatureManifest.yaml:3445-3450, happyEyeballsEnabled), a few seconds after the start and in the middle of a run of about four seconds; the state of a rollout is not what the "
    "cell measures. A value set by the run itself wins over the rollout (the user branch over the default one), and false is the default of Firefox 159 (StaticPrefList.yaml:17339-17342, value @IS_NIGHTLY_BUILD@). "
    "The comparison stays equality with retail: the number of connections ours makes against the number the reference makes.")

#: What both browsers of a run of the preconnect are given (``run_preconnect``): the next attempt of Happy Eyeballs starts when the one before it fails, never because a time has passed. The cell counts the connections of ``pre.test``,
#: a name with both families is two attempts, and Firefox starts the second 50 ms after the first when that one has not ended (network.http.happy_eyeballs_connection_attempt_delay, StaticPrefList.yaml:17360-17363; the rule is in
#: third_party/rust/happy-eyeballs/src/lib.rs:1180-1199 and 1564-1572: only an attempt in progress holds the next one, so a failed one lets it start at once). On a machine that takes more than 50 ms to open a connection through the
#: proxy the site then accepts two where the reference makes one, and the count is the speed of the machine and not what the page asked for (run 51101379306, job 157797670658: ``preconnect-socks5-proxy-plain``,
#: ``preconnect.accepts ours=2 retail=1``). The value is in milliseconds, as long as a run may last (``CASE_DEADLINE_S`` of tests/test_dualstack_matrix_e2e.py). A connection opened for any other reason is still counted.
#:
#: It is the second clock of ``clock_choice`` below, which gives it to every run that does not keep it for a reason; the preconnect is always given it.
CLOCK_MS = 600000
RESOLUTION_DELAY_PREF = "network.http.happy_eyeballs_resolution_delay"
ATTEMPT_DELAY_PREF = "network.http.happy_eyeballs_connection_attempt_delay"
ONE_ATTEMPT_AT_A_TIME = {ATTEMPT_DELAY_PREF: CLOCK_MS}

#: The two clocks of Happy Eyeballs that would let the speed of the machine decide which family wins (third_party/rust/happy-eyeballs/src/lib.rs:1180-1256, 1564-1572, 1955-2000): the wait for the preferred address
#: (25 ms) and the start of the next attempt while one is in progress (50 ms). Every run of ours and of retail is given both as long as a run may last, unless it KEEPS one, with the reason here: the choice follows the
#: road of that run, so ours behind a proxy may keep one that its reference, run directly, does not.
KEPT_SYNC = "the run measures the race between the families: both clocks are what is measured"
KEPT_HELD = ("the lab sends the answer it holds when the site accepts a connection of the other family, and the browser only opens that connection when its wait for the preferred address has run out: "
             "with a long wait the two would wait for each other")
KEPT_TLS_HELD = ("the site holds the TLS of the IPv4 connection until the IPv6 one completed, and the IPv6 one starts only when the delay between attempts has run out: "
                 "with a long delay the IPv4 handshake would wait out the guard of the lab")
KEPT_NO_QUIC = ("UDP does not reach the site on this road: the QUIC attempt is never answered, and only the delay between attempts starts the TCP one")
KEPT_UNANSWERED = "the proxy of this road takes a connection and never answers it: only the delay between attempts starts the one it serves, and that is what the cell measures"
#: The classes of proxies whose double never answers some of the connections it takes (``tests/_proxy_class_unanswered.py``, ``ID``).
#: The gateway whose name has several addresses (``tests/_proxy_class_several_addresses.py``) holds a reply too, the CONNECT towards the family its exit lacks. It is not listed: no other attempt serves that target, and the names
#: with an A record are answered at once, so the delay between attempts decides nothing there.
UNANSWERED_CLASSES = ("socks-reply-unanswered-within-three-seconds",)


def clock_choice(held: Optional[str], sync: bool, quic: bool, road: Optional[Road] = None, tls_after_ipv6: bool = False) -> Tuple[Dict[str, int], Dict[str, str]]:
    """The one place the two clocks are chosen: ``(prefs given to the browser, {pref it keeps at the value of Firefox: why})``. Every run has each of the two in exactly one of them."""
    kept: Dict[str, str] = {}
    if sync:
        kept = {RESOLUTION_DELAY_PREF: KEPT_SYNC, ATTEMPT_DELAY_PREF: KEPT_SYNC}
    else:
        if held is not None:
            kept[RESOLUTION_DELAY_PREF] = KEPT_HELD
        if tls_after_ipv6:
            kept[ATTEMPT_DELAY_PREF] = KEPT_TLS_HELD
        elif road is not None and road.klass in UNANSWERED_CLASSES:
            kept[ATTEMPT_DELAY_PREF] = KEPT_UNANSWERED
        elif not quic:
            kept[ATTEMPT_DELAY_PREF] = KEPT_NO_QUIC
    return {pref: CLOCK_MS for pref in (RESOLUTION_DELAY_PREF, ATTEMPT_DELAY_PREF) if pref not in kept}, kept


def cell_clocks(cell: "Cell") -> Tuple[Dict[str, int], Dict[str, str]]:
    """``clock_choice`` of the run of ours of ``cell``."""
    return clock_choice(cell.held, cell.sync, quic_road(cell.udp_reference), cell.road, cell.tls_after_ipv6)


def reference_clocks(ref: "Reference") -> Tuple[Dict[str, int], Dict[str, str]]:
    """``clock_choice`` of the retail run ``ref``."""
    return clock_choice(ref.held, ref.id in sync_reference_ids(), quic_road(ref), ref.road, ref.tls_after_ipv6)


def holds_https(run: Any) -> bool:
    """Whether the lab holds the negative HTTPS answer in the network of ``run`` (a cell or a reference): only where the browser keeps its wait for the preferred address, which an early HTTPS answer would start. With a long wait the hold would only
    stall the run, since Happy Eyeballs moves on only with the HTTPS answer (lib.rs :1962-1999)."""
    clocks = cell_clocks(run) if isinstance(run, Cell) else reference_clocks(run)
    return RESOLUTION_DELAY_PREF in clocks[1]


def preconnect_reference(net: str, workload: str) -> Reference:
    """The reference of a preconnect cell: retail run directly in ``net``; the plain one of ``cli46`` starts with Happy Eyeballs off (``PLAIN_PRECONNECT_REFERENCE_WHY``), no other reference is given the pref."""
    return Reference(net, workload, prefs=HAPPY_EYEBALLS_OFF if (net, workload) == PLAIN_PRECONNECT_REFERENCE else (), executor=EXECUTOR_PRECONNECT)


#: The roads of the preconnect cells (``preconnect-<kind>-proxy``): the proxies the catalogue already has, with the exit policy ``v4first`` (so a connection of the preconnect that bypasses the proxy, or a name the proxy
#: resolves, is told from one that goes through it by its address), the HTTP one first. Its reference is retail run directly in the network that has the families of the exit (``road_references``): cli46, and cli4 for SOCKS4.
PRECONNECT_ROADS = (("http", PLAIN_ROAD), ("https", road(proxies.HTTPS, proxies.V4FIRST)), ("socks5", road(proxies.SOCKS5, proxies.V4FIRST, proxies.UDP_BOTH)), ("socks4", road(proxies.SOCKS4, proxies.V4FIRST)))


def _preconnect_cells() -> List[Cell]:
    """The preconnect cells besides the first: ``preconnect-<kind>-proxy`` (the page names ``https://pre.test``) for the other three kinds, and ``preconnect-<kind>-proxy-plain`` (``http://pre.test``) for all four.
    A cell towards ``https://pre.test`` has the reference of its plain twin too (``Cell.ref_plain``)."""
    out: List[Cell] = []
    for scheme, workload in (("https", "preconnect"), ("http", "preconnect-plain")):
        for kind, r in PRECONNECT_ROADS:
            if scheme == "https" and kind == "http":
                continue      # the cell above, with the check of the CONNECT target
            net = road_references(r)[0].net
            out.append(Cell("preconnect-%s-proxy%s" % (kind, "" if scheme == "https" else "-plain"), "preconnect", "clipx", road=r, workload=workload, prefs=_ours_proxy_prefs(),
                            ref_family=preconnect_reference(net, workload), checks=("preconnect",), executor=EXECUTOR_PRECONNECT,
                            ref_plain=preconnect_reference(net, "preconnect-plain") if scheme == "https" else None))
    return out


#: The preconnect cell on the road that sends the NAME of the site to the proxy (a SOCKS5 proxy that takes names only, ``NAMES_ONLY_SOCKS5_ROAD``: the CONNECT of a literal is refused, the one of a name served). Retail sends the name there,
#: but a Firefox that sends the name to a SOCKS5 proxy gives the connection the address 0.0.0.0 and makes no speculative connection (netwerk/base/nsSocketTransport2.cpp:1004-1016 and :1395-1408): retail through the proxy never preconnects. The page names
#: ``http://pre.test`` (the plain site). Every reading of the preconnect (``check_preconnect_readings``: the accepts before the fence, the real request that reuses the connection, the openings of the proxy, the questions asked of a resolver)
#: is read against the user at home (``Cell.ref_family``, retail run directly in the home of the exit), as every reading of a cell behind a proxy; retail run through THE SAME proxy (``Cell.ref_outcome``) is judged on the OUTCOME only (``judge_outcome``):
#: the real request of the page reached the site, ours too.
PRECONNECT_NAMES_GROUP = "preconnect-names-only"


def _preconnect_names_cells() -> List[Cell]:
    family = road_references(NAMES_ONLY_SOCKS5_ROAD)[0]
    return [Cell("preconnect-socks5", PRECONNECT_NAMES_GROUP, "clipx", road=NAMES_ONLY_SOCKS5_ROAD, workload="preconnect-plain", prefs=_ours_proxy_prefs(),
                 ref_family=preconnect_reference(family.net, "preconnect-plain"), ref_outcome=Reference("clipx", "preconnect-plain", road=NAMES_ONLY_SOCKS5_ROAD, executor=EXECUTOR_PRECONNECT),
                 checks=("preconnect",), executor=EXECUTOR_PRECONNECT, windows_home=family.net if family.net == WINDOWS_IPV4_ONLY_HOME else None)]


@dataclass(frozen=True)
class ProxyDiagnosis:
    """Ours and retail, each through ``road`` in ``net``, visit ``workload``; the report keeps what the proxy recorded of each (``authority_records``). Ours is judged (``judge_diagnosis``); retail's run
    is only reported, never judged: it is the evidence of a defect of Mozilla's, not a reference."""
    id: str
    net: str
    road: Road
    workload: str

    @property
    def cell(self) -> "Cell":
        return Cell(self.id, "diagnosis", self.net, road=self.road, workload=self.workload, prefs=_ours_proxy_prefs())

    @property
    def reference(self) -> "Reference":
        return Reference(self.net, self.workload, road=self.road)


#: D<n>: the HTTPS proxy that takes CONNECT inside HTTP/2 is asked, by ours and by retail, for the IPv6 literal of the site and for a name that resolves only to IPv6. The raw ``:authority`` of ours must be
#: ``[address]:port`` (RFC 3986 section 3.2.2; ``check_h2_authority``: the address is the one the browser resolved) for the name, and for the literal before ``ENGINE_WITH_MOZILLA_AUTHORITY``; from that engine on the literal is
#: written as Mozilla's expression builds it, unbracketed like retail (``h2_expected_form``). The one of retail is reported, never judged (it is the case of a defect of Mozilla's: port-08 of the series, a defect that is also in stock Firefox gets no patch).
PROXY_DIAGNOSES: Tuple[ProxyDiagnosis, ...] = (ProxyDiagnosis("d-h2-authority-of-an-ipv6-literal", "clipx", H2_ROAD, "h2-authority"),)


#: Reported, never judged: retail with the IPv6 of its resolver off and Happy Eyeballs on, towards the hint site in the dual-stack home (does stock make the same QUIC escape?).
DIAGNOSTICS: Tuple[Reference, ...] = (Reference("cli46", "hint", prefs=(("network.dns.disableIPv6", True),) + HE_PREFS),)


# ---------------------------------------------------------------------------------------------------------------------------------------------- THE EXPLICIT POINT OF THE EXTENSIONS
# Two lists, in this one place, are the only door by which a module that is not this one adds to the matrix. Another module (of another coordinator) adds its rows to these two lists after the merge, one line each,
# and touches no other line of this file. NOTHING IS FOUND BY THE NAME OF A FILE: no glob, no listing of the folder, no scan of a prefix; a module that is not named here is not in the matrix, and a module that is named
# here and does not exist is an error that names it.

#: The modules whose ``cells()`` enter the catalogue (``cells_catalogue``), in this order, after the built-in cells. A module that is registered in ``_proxy_classes.CLASSES`` and is not pending must be named here, and a
#: ``_proxy_class_<slug>`` named here must be registered and not pending (``tests/test_proxy_classes.py``); for such a module the checks of the registry still apply to its cells (``_proxy_classes.check_cells``). The
#: modules of the classes of proxies, in the order of the registry.
CELL_MODULES: Tuple[str, ...] = (
    "_proxy_class_connect_5s",
    "_proxy_class_udp_associate",
    "_proxy_class_exit_rotates",
    "_proxy_class_no_v6_exit",
    "_proxy_class_fails_sometimes",
    "_proxy_class_several_addresses",
    "_proxy_class_http454",
    "_proxy_class_522_late",
    "_proxy_class_http525",
    "_proxy_class_reply4_late",
    "_proxy_class_unanswered",
    "_proxy_class_refuses_service",
    "_proxy_class_port_80",
    "_proxy_class_udp_every_port",
    "_proxy_class_proxy_by_name",
    "_proxy_class_takes_addresses",
    "_proxy_class_socks5_unreachable",
    "_proxy_class_udp_443",
    "_proxy_class_rewrites_headers",
)

#: The verifications ``judge_outcome`` runs, in this order, on every cell that has ``Cell.ref_outcome``: rows ``(module, function)``, each resolved by ``importlib`` when the cell is judged (a row that does not resolve is
#: an error that names it: ``outcome_verifications``) and each called as ``function(cell, ours, outcome_run, ports, result) -> None``: ``ours`` and ``outcome_run`` are the ``RunData`` of ours and of the retail run through the
#: same proxy (never None), ``result`` is the ``CellResult`` being judged, on which the verification appends its ``differences`` and ``reference_problems`` (``judge_outcome`` has already put the readings of the two runs in
#: ``result.readings_ours`` and ``result.readings_retail``). The three rows of this module: what every destination of the workload did (``verify_outcome_loads``), the checks of the cell (``verify_outcome_checks``) and that the rule of the double of the class of the cell fired in each leg that was due (``verify_class_rule_fired``); the fourth, in ``_dualstack_deadlines``, reads how long the launch and the opening of a context took against the deadline of the core (``verify_launch_deadline``); the fifth and the sixth, in ``_dualstack_page_lookup``, read who asked the lab's zone for the name of each page (``verify_resolvers``) and what the page reads of the phase of the lookup in each context (``verify_dns_phase``).
OUTCOME_VERIFICATIONS: Tuple[Tuple[str, str], ...] = (
    ("_dualstack_matrix", "verify_outcome_loads"),
    ("_dualstack_matrix", "verify_outcome_checks"),
    ("_dualstack_matrix", "verify_class_rule_fired"),
    ("_dualstack_deadlines", "verify_launch_deadline"),
    ("_dualstack_page_lookup", "verify_resolvers"),
    ("_dualstack_page_lookup", "verify_dns_phase"),
)


#: The cells behind a road, besides those of UDP ASSOCIATE (``_proxy_class_udp_associate``), whose browser reaches the dual-stack name with both literals through a proxy that carries IPv6: the family of the tunnel whose TLS
#: finishes first wins, a race of the browser and of the machine (job 158570919635), so the site holds the ClientHello of IPv4 until the handshake of IPv6 completed (``Cell.tls_after_ipv6``). Only for ours: retail through
#: the same proxy sends the name, the proxy picks the family by its exit policy and no handshake of IPv6 comes (``Cell.ref_outcome`` holds nothing). Not here: a road with an exit of one family (no race), a road that refuses or delays IPv6 (the hold would wait for a handshake that does not come), a page of plain HTTP (no TLS), a workload
#: that does not read the dual name, and ``context-d``, one of whose contexts reaches that name by IPv4 alone.
TLS_OF_IPV4_HELD_BEHIND_A_ROAD = (
    "proxy-http-v6first", "proxy-http-v4first", "proxy-https-v6first", "proxy-https-v4first", "proxy-socks5-both-v6first", "proxy-socks5-both-v4first", "proxy-socks5-v4-v6first", "proxy-socks5-v4-v4first",
    "proxy-socks5-none-v6first", "proxy-socks5-none-v4first", "e1e-permission-no-udp", "connect-port-80-http", "udp-443-socks5-webrtc", "http-522-late-v6first", "http-522-late-v4first",
    "e2-https-connect-allowed")


def _with_the_tls_of_ipv4_held(cells: Sequence[Cell]) -> List[Cell]:
    missing = sorted(set(TLS_OF_IPV4_HELD_BEHIND_A_ROAD) - {c.id for c in cells})
    if missing:
        raise ValueError("TLS_OF_IPV4_HELD_BEHIND_A_ROAD names cells the catalogue does not have: %s" % ", ".join(missing))
    return [c if c.id not in TLS_OF_IPV4_HELD_BEHIND_A_ROAD else replace(c, tls_after_ipv6=True) for c in cells]


def outcome_hold_problems(cell: Cell, ours: RunData, outcome_red: bool) -> List[str]:
    """The handshakes of IPv4 the network held in ours and no IPv6 one released, when the outcome is red: the cell ends there, before the control that reads them (``he_control``)."""
    if not (cell.tls_after_ipv6 and outcome_red):
        return []
    return ["he.control %s" % p for p in heorder.tls_hold_problems("ours", destination_host("dual"), ours.site_log) if ": blocked: " in p]


def cells_catalogue() -> Tuple[Cell, ...]:
    """The cells of the matrix: the direct ones, those behind each kind of proxy, the extra ones, those of the proxy that takes names only (and its HTTPS record, ``_names_only_h3_cells``), the cells of the preconnect of the road that sends the name
    (``_preconnect_names_cells``, the group ``preconnect-names-only``) and those of each module of ``CELL_MODULES`` (the classes of the catalogue of
    proxies: each class that has a double brings its own cells, judged on the outcome against retail through the same double). A module that is named and missing is an error here, never a cell less; the cells of a module that
    the registry of the classes holds are checked by it (``_proxy_classes.check_cells``)."""
    import _proxy_classes      # the registry imports this module only inside its functions: no cycle
    found: List[Cell] = []
    for name in CELL_MODULES:
        found += _proxy_classes.check_cells(name, list(_proxy_classes.load_module(name).cells()))
    return tuple(_with_the_tls_of_ipv4_held(_direct_cells() + _proxy_cells() + _extra_cells() + _names_only_cells() + _names_only_h3_cells() + _preconnect_names_cells() + found))


def judged_ids() -> List[str]:
    """The ids an entry of the file of known differences may name: the cells of the catalogue and the proxy diagnoses (ours is judged there).
    stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    """
    return [c.id for c in cells_catalogue()] + [d.id for d in PROXY_DIAGNOSES]


def diagnosis_by_id(diagnosis_id: str) -> ProxyDiagnosis:
    for diagnosis in PROXY_DIAGNOSES:
        if diagnosis.id == diagnosis_id:
            return diagnosis
    raise KeyError("no diagnosis %r" % diagnosis_id)


def cell_by_id(cell_id: str) -> Cell:
    for cell in cells_catalogue():
        if cell.id == cell_id:
            return cell
    raise KeyError("no cell %r in the catalogue" % cell_id)


def all_roads() -> List[Road]:
    """Every proxy road any cell (or context) uses, once each, in catalogue order."""
    found: List[Road] = []
    for cell in cells_catalogue():
        for r in ([cell.road] if cell.road is not None else []) + [c.road for c in cell.contexts] + [ref.road for ref in cell.references if ref.road is not None]:
            if r not in found:
                found.append(r)
    for diagnosis in PROXY_DIAGNOSES:
        if diagnosis.road not in found:
            found.append(diagnosis.road)
    return found


# ---------------------------------------------------------------------------------------------------------------------------------------------- the references against the exit of the cell

def exit_families(cell: Cell) -> Tuple[int, ...]:
    """The families of the exit the cell declares, read from the cell and never from its references. A cell with contexts: the families of the exits of its contexts. A cell behind a proxy: the families of the exit
    policy of the proxy (``proxies.preference``: ``v4`` is 4, ``v6`` is 6, ``v4first`` and ``v6first`` are both), without 6 where the road cannot name an IPv6 destination (``Road.carries_v6``: SOCKS4). A direct cell:
    the families of its home (``lab.client(...).families``), and the IPv6 its declaration says (``declared_v6``) when it has one."""
    def of_road(r: Road) -> Tuple[int, ...]:
        return tuple(sorted(f for f in proxies.preference(r.policy) if f == 4 or r.carries_v6))

    if cell.contexts:
        return tuple(sorted({f for c in cell.contexts for f in of_road(c.road)}))
    if cell.road is not None:
        return of_road(cell.road)
    if cell.declaration is None:
        return tuple(lab.client(cell.net).families)
    v6 = declared_v6(cell.declaration)
    if v6 is None:
        raise ValueError("the declaration of the cell %s says nothing of IPv6: %r" % (cell.id, cell.declaration))
    return (4, 6) if v6 else (4,)


def reference_deviations(cell: Cell) -> List[Tuple[str, str]]:
    """``(slot, what differs)`` for each reference of the cell (``ref_family``, ``ref_udp``, ``ref_plain``) that is not retail run directly in a network with the families of the exit the cell declares (``exit_families``)."""
    found: List[Tuple[str, str]] = []
    want = exit_families(cell)
    for slot in ("ref_family", "ref_udp", "ref_plain"):
        ref = getattr(cell, slot)
        if ref is None:
            continue
        if ref.road is not None:
            found.append((slot, "%s runs retail through the proxy %s: the reference is retail run directly" % (ref.id, ref.road.name)))
            continue
        have = tuple(lab.client(ref.net).families)
        if have != want:
            found.append((slot, "%s runs in %s, which has IPv%s, and the cell declares an exit with IPv%s" % (ref.id, ref.net, "+".join(map(str, have)), "+".join(map(str, want)))))
    return found


@dataclass(frozen=True)
class ReferenceException:
    """A reference that is not retail run directly at an exit with the families of the cell, declared: which reference of which cells, why, and the tests that measure it."""
    slot: str
    applies: Callable[[Cell], bool]
    why: str
    measured_by: Tuple[str, ...]


def _udp_reference_drops_every_datagram(cell: Cell) -> bool:
    """The reference of the UDP is a home whose router drops every forwarded datagram (``Router.drops_udp``) and the exit of the cell has one family."""
    ref = cell.ref_udp
    home = lab.client(ref.net) if ref is not None and ref.road is None else None
    return home is not None and home.router is not None and lab.router(home.router).drops_udp and len(exit_families(cell)) == 1


#: THE table of the references that are not a direct retail at the families of the exit. Each entry says which reference of which cells, why, and the tests that measure it and break if it stops being true.
REFERENCE_EXCEPTIONS: Tuple[ReferenceException, ...] = (
    ReferenceException("ref_family", lambda cell: cell.id == "proxy-socks4-v6",
                       "the control that the road carries nothing, not a reference of comparison: the cell asserts the refusal and compares nothing with it. Retail through SOCKS4 whose exit has only IPv6 loads no destination (SOCKS4 sends the proxy "
                       "IPv4 addresses only and the exit has none; for an IPv6 destination Firefox tries SOCKS5, netwerk/socket/nsSOCKSIOLayer.cpp:459-462, and the double answers bad_request; run 50518071631, Windows, error:connectionFailure for the six "
                       "destinations), so its WebRTC has no secure document to run on and is not measured: the same reason the core refuses the launch. The control is red if retail loads a destination or measures its WebRTC "
                       "(``refusal_control``, ``refusal_control_problems``)",
                       ("tests/test_the_retail_control_of_the_refusal_behind_socks4_with_an_exit_of_only_ipv6_loads_nothing.py::test_the_control_of_the_refusal_is_sound_when_no_destination_loads_and_the_webrtc_is_not_measured",)),
    ReferenceException("ref_udp", _udp_reference_drops_every_datagram,
                       "every UDP datagram is dropped except port 53 of the lab's DNS: from this reference only h3.*, h3.sync.*, webrtc.reflexive, webrtc.relation.srflx and the protocol of the first visit are read, "
                       "and each is a yes or a no that does not depend on the families (cells whose exit has one family only)",
                       ("tests/test_dualstack_matrix_verdict.py::test_the_udp_reference_gives_the_cell_only_the_udp_columns_and_the_protocol",
                        "tests/test_dualstack_matrix_verdict.py::test_the_router_of_the_udp_reference_drops_every_datagram_but_the_dns_of_the_lab")),
)


def uncovered_reference_deviations(selected: Sequence[Cell], exceptions: Sequence[ReferenceException] = REFERENCE_EXCEPTIONS) -> Tuple[List[str], List[ReferenceException]]:
    """``(the deviations that no exception covers, the exceptions that cover none)``: each message names the cell, the reference, what differs and where to correct it."""
    problems: List[str] = []
    used: List[ReferenceException] = []
    for cell in selected:
        for slot, what in reference_deviations(cell):
            covering = [e for e in exceptions if e.slot == slot and e.applies(cell)]
            used += [e for e in covering if e not in used]
            if not covering:
                problems.append("cell %s, %s: %s; correct the reference of the cell in tests/_dualstack_matrix.py (``road_references`` or the cell), or declare it in ``REFERENCE_EXCEPTIONS`` with its why and the test that measures it" % (cell.id, slot, what))
    return problems, [e for e in exceptions if e not in used]


def references_of(selected: Sequence[Cell]) -> List[Reference]:
    """The references the selected cells need, once each, the diagnoses last."""
    found: List[Reference] = []
    for cell in selected:
        for ref in cell.references:
            if ref not in found:
                found.append(ref)
    return found + [d for d in DIAGNOSTICS if d not in found]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the parts and the systems

def parse_part(text: Optional[str]) -> Tuple[int, int]:
    """``i/n`` (1 <= i <= n) of ``DUALSTACK_PART``, ``1/1`` when it is not set; ``ValueError`` says what is wrong."""
    if not text:
        return 1, 1
    match = re.fullmatch(r"(\d+)/(\d+)", text.strip())
    if match is None or not 1 <= int(match.group(1)) <= int(match.group(2)):
        raise ValueError("%s is %r: write it as <part>/<parts>, for example 1/3, with the part between 1 and the number of parts" % (PART_VARIABLE, text))
    return int(match.group(1)), int(match.group(2))


def perimeter(cell: Cell, platform: str) -> Perimeter:
    """What ``platform`` (``linux`` or ``windows``) runs of ``cell``. Windows has the one dual-stack adapter: a cell whose family reference is another network does not run, a cell whose UDP reference is
    another runs without its UDP columns, a preconnect cell runs without the column of the peer (``PEER``), and each missing configuration says why with the words of ``lab.WINDOWS_WHY_OS``. A cell that names its
    home (``Cell.windows_home``: ``direct-cli4`` and the cells behind a proxy that takes names only) runs there on a lab of that home, with its network read as it is on Linux, and ``Perimeter.lab_home`` says which."""
    if platform != "windows":
        return Perimeter()
    keys_of_net = {net: key for net, key in (("cli4", "home with NAT44"), ("cli6", "direct IPv6 only"), ("cli46u", "dual-stack network that filters UDP")) if net != cell.windows_home}
    why: List[str] = []
    runs = True
    if cell.windows_key is not None:
        runs = False
        why.append(cell.windows_key)
    if cell.ref_family is not None and cell.ref_family.net in keys_of_net:
        runs = False
        why.append(keys_of_net[cell.ref_family.net])
    for ref in cell.context_references:      # the home line a context that gathers WebRTC is read against: a network Windows cannot make keeps the cell off Windows, with the words of that network
        if ref.net in keys_of_net:
            runs = False
            why.append(keys_of_net[ref.net])
    skip: Tuple[str, ...] = ()
    udp = cell.udp_reference
    if runs and udp is not None and udp.net in keys_of_net:
        skip += (UDP,)
        why.append(keys_of_net[udp.net])
    if runs and "preconnect" in cell.checks:      # the source of a connection is the adapter's own, whoever opened it: the peer of the preconnect is not read
        skip += (PEER,)
        why.append(PEER_WHY)
    return Perimeter(runs, skip, tuple((key, lab.WINDOWS_WHY_OS[key][0], lab.WINDOWS_WHY_OS[key][1]) for key in dict.fromkeys(why)), cell.windows_home or lab.DUAL_STACK)


def needed_references(cell: Cell, perimeter: Perimeter) -> List[Reference]:
    """The references ``cell`` is read against on a system whose perimeter is ``perimeter``: the family reference, the plain one (``Cell.ref_plain``) and the ones of the outcome (``Cell.ref_outcome``, ``Cell.ref_context_outcome``), and the UDP one unless the system cannot read the UDP slot."""
    return [r for r in cell.references if r in (cell.ref_family, cell.ref_plain, cell.ref_outcome, cell.ref_context_outcome) or UDP not in perimeter.skip_slots]


def quic_road(reference: Optional[Reference]) -> bool:
    """Whether UDP reaches the site on the road of ``reference``, the retail run itself or the UDP reference of a cell of ours (``Cell.udp_reference``): its network is one that carries UDP and it has no proxy
    road (a proxy that carries UDP is read against the network that has it, ``road_references``). Only there can the QUIC connection of an Alt-Svc come, so only there does a visit wait for it."""
    return reference is not None and reference.road is None and reference.net in UDP_NETWORKS


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cost of a part, and the division in parts

#: What a run of a browser costs besides its visits, in visits: opening a profile, the launch of the engine (ours: the core's measurement of the exit too) and the close are about as much work as four navigations of
#: the lab. A count, coarse on purpose: ``plan`` prints the parts, and a measured run of the whole matrix is what corrects this number (never a clock in a test).
START_VISITS = 4
#: The visits an executor of this module makes that its workload does not list (``plain``: one; ``preconnect``: the page, the fence and the real request).
EXECUTOR_VISITS = {EXECUTOR_PLAIN: 1, EXECUTOR_PRECONNECT: 3}


def extra_visits(workload: str, udp: Optional[Reference]) -> int:
    """The visits MORE than the first one each destination of a case may get: the ``h3_visits`` of its workload where UDP reaches the site (``quic_road`` of ``udp``: the UDP reference of a cell, or the
    retail run itself), 0 elsewhere. The one place that says it: the case files and the cost of a part read it."""
    return WORKLOADS[workload]["h3_visits"] if quic_road(udp) else 0


def run_visits(workload: str, udp: Optional[Reference], executor: str = EXECUTOR_CELLS, contexts: Sequence[Context] = ()) -> int:
    """The most visits one run of a browser makes: the destinations of its workload (and of its contexts) times ``1 + extra_visits`` (the extra visits only happen while the answer is not HTTP/3)."""
    listed = len(WORKLOADS[workload]["destinations"]) + sum(len(c.destinations) for c in contexts)
    return listed * (1 + extra_visits(workload, udp)) + EXECUTOR_VISITS.get(executor, 0)


def run_name(text: str) -> str:
    """The name of a run in the report files and in ``tests/gates/dualstack_run_seconds.json``: ``ours-<cell id>``, ``retail-<reference id>`` (``retail-<id>`` and ``ours-<id>`` for a proxy diagnosis), with every
    character that is not a letter, a digit, ``-`` or ``.`` written as ``_``."""
    return "".join(c if c.isalnum() or c in "-." else "_" for c in text)


def named_diagnosis_runs() -> List[Tuple[str, int]]:
    """The name and the visits of each browser run of the diagnoses (``DIAGNOSTICS``: retail; ``PROXY_DIAGNOSES``: ours and retail each)."""
    return ([(run_name("retail-" + r.id), run_visits(r.workload, r, r.executor)) for r in DIAGNOSTICS]
            + [(run_name(("ours-" if side == 0 else "retail-") + d.id), run_visits(d.workload, udp, d.cell.executor))
               for d in PROXY_DIAGNOSES for side, udp in enumerate((d.cell.udp_reference, d.reference))])


def diagnosis_runs() -> List[int]:
    """The visits of each browser run of the diagnoses."""
    return [visits for _, visits in named_diagnosis_runs()]


SECONDS_RELATIVE = "tests/gates/dualstack_run_seconds.json"
SECONDS_RELATIVE_WINDOWS = "tests/gates/dualstack_run_seconds_windows.json"
SECONDS_FILES = {"linux": SECONDS_RELATIVE, "windows": SECONDS_RELATIVE_WINDOWS}


@functools.lru_cache(maxsize=None)
def run_seconds(platform: str = "linux") -> Dict[str, float]:
    """The seconds each browser run of the legs of ``platform`` took, as measured (``SECONDS_FILES``: the run they come from and the way they were read are written in each file), by run name. The same run takes another
    time on each system: in run 50541882455 the longest runs on Windows were two of ours, ``ours-http-525-late`` (98 s) and ``ours-udp-every-port-socks5-names-only`` (96 s), while the seven retail references behind a SOCKS5 proxy took 4 to 6 s; in run 50532641522 those seven took 94 to 98 s (the six of them that run on Linux too took 6 to 8 s on Linux)."""
    return {name: float(seconds) for name, seconds in json.loads((ROOT / SECONDS_FILES[platform]).read_text(encoding="utf-8"))["seconds"].items()}


@functools.lru_cache(maxsize=None)
def longest_measured_run(platform: str = "linux") -> float:
    """The seconds of the longest run in ``run_seconds(platform)``: what a run with no measure on that system (a cell or a reference added after the run the file comes from) costs, never zero and never a count of visits."""
    seconds = run_seconds(platform)
    if not seconds:
        raise ValueError("%s measures no run: a run with no measure has nothing to cost as" % SECONDS_FILES[platform])
    return max(seconds.values())


@dataclass(frozen=True)
class PartPlan:
    """One part of the division: its cells (catalogue order), the DISTINCT references they need (retail, run once each), and whether it also runs the diagnoses (``DIAGNOSTICS``, ``PROXY_DIAGNOSES``)."""
    index: int
    cells: Tuple[Cell, ...]
    references: Tuple[Reference, ...]
    diagnostics: bool = False
    platform: str = "linux"

    @property
    def named_runs(self) -> List[Tuple[str, int]]:
        """The name (``run_name``) and the visits of each browser run of the part: ours for each cell, retail for each reference, the diagnoses."""
        return ([(run_name("ours-" + c.id), run_visits(c.workload, c.udp_reference, c.executor, c.contexts)) for c in self.cells]
                + [(run_name("retail-" + r.id), run_visits(r.workload, r, r.executor)) for r in self.references]
                + (named_diagnosis_runs() if self.diagnostics else []))

    @property
    def runs(self) -> List[int]:
        """The visits of each browser run of the part."""
        return [visits for _, visits in self.named_runs]

    @property
    def browser_runs(self) -> int:
        return len(self.runs)

    @property
    def visits(self) -> int:
        return sum(self.runs)

    @property
    def cost(self) -> int:
        """The estimated cost, in visits: every run costs its visits and ``START_VISITS``."""
        return self.visits + START_VISITS * self.browser_runs

    @property
    def seconds(self) -> float:
        """The estimated time of the part, in seconds: each run takes the seconds measured for it on the system of the part (``run_seconds``), and a run with no measure the seconds of the longest run measured there
        (``longest_measured_run``)."""
        measured, longest = run_seconds(self.platform), longest_measured_run(self.platform)
        return sum(measured.get(name, longest) for name, _visits in self.named_runs)


def weigh_visits(part: PartPlan) -> float:
    """The weight of a part in visits (``PartPlan.cost``): a count, no clock. No division uses it by default: the seconds of a run differ from system to system and from run to run, and the visits do not tell them."""
    return part.cost


def weigh_seconds(part: PartPlan) -> float:
    """The weight of a part in seconds (``PartPlan.seconds``): what the division of every system uses, with the seconds measured on that system."""
    return part.seconds


def plan_parts(all_cells: Sequence[Cell], total: int, platform: str = "linux", weigh: Optional[Callable[[PartPlan], float]] = None) -> List[PartPlan]:
    """The division of the cells of ``platform`` in ``total`` parts: disjoint, together every cell that runs there, the same on every call (no hash, no order of a set).

    A part runs its cells (ours) and, once each, the retail references they ask (``needed_references``: on Windows a cell that does not run there and a reference it does not read there do not count), so
    cells that ask the same references belong together. The cost of a part is its weight (``weigh``; by default ``weigh_seconds`` on both systems: the seconds measured for each run on ``platform`` (a run with no measure takes those of the longest run measured there), never
    a count of visits, which does not tell a run of 96 to 98 s on Windows (``ours-http-525-late``, ``ours-udp-every-port-socks5-names-only``, run 50541882455) from one of 4 to 6 s (a retail reference behind SOCKS5 in the same run)). The algorithm:

    1. the cells that run on ``platform`` are grouped by the set of references they need; the diagnoses are one more group, with no cell;
    2. the groups are taken the most costly first (ties: the place in the catalogue); the mean cost is that of everything done once, divided by ``total``;
    3. a group that alone costs more than the mean, and has more than one cell, is cut in two at the middle of its cells' cost and each piece is placed as a group of its own (and cut again if it still costs
       more than the mean): only then is a reference run in two parts;
    4. a group goes to the part where it adds the least cost (the references that part already runs are free), among the parts it leaves at or under the mean; when none is, to the part it leaves the cheapest;
       ties go to the lowest part;
    5. then, while the costliest part has a cell whose move to another part lowers the larger of the two costs, the best such move is made (ties: the lowest cell, the lowest part).

    The diagnoses are in exactly one part, the one the division gave them.
    """
    if total < 1:
        raise ValueError("the number of parts is %r: it must be at least 1" % total)
    weigh = weigh or weigh_seconds
    place = {cell.id: n for n, cell in enumerate(all_cells)}
    perimeters = {cell.id: perimeter(cell, platform) for cell in all_cells}

    def make(index: int, members: Sequence[Cell], diagnostics: bool) -> PartPlan:
        ordered = sorted(members, key=lambda c: place[c.id])
        return PartPlan(index, tuple(ordered), tuple(dict.fromkeys(r for c in ordered for r in needed_references(c, perimeters[c.id]))), diagnostics, platform)

    by_references: Dict[Tuple[Reference, ...], List[Cell]] = {}
    for cell in all_cells:
        if perimeters[cell.id].runs:
            by_references.setdefault(tuple(needed_references(cell, perimeters[cell.id])), []).append(cell)
    groups: List[Tuple[Cell, ...]] = [tuple(members) for members in by_references.values()]
    mean = weigh(make(0, [c for g in groups for c in g], True)) / total

    def cost_of(group: Tuple[Cell, ...], diagnostics: bool = False) -> int:
        return weigh(make(0, group, diagnostics))

    queue = sorted([(g, False) for g in groups] + [((), True)], key=lambda item: (-cost_of(*item), place[item[0][0].id] if item[0] else len(place)))
    parts: List[Tuple[List[Cell], bool]] = [([], False) for _ in range(total)]

    def put(group: Tuple[Cell, ...], diagnostics: bool) -> None:
        if len(group) > 1 and cost_of(group) > mean:
            costs = [cost_of((c,)) for c in group]
            running, half = 0, 1
            for half, cost in enumerate(costs, 1):
                running += cost
                if 2 * running >= sum(costs):
                    break
            half = min(max(half, 1), len(group) - 1)
            put(group[:half], False)
            put(group[half:], False)
            return
        scored = []
        for index, (members, has) in enumerate(parts):
            before = weigh(make(0, members, has))
            after = weigh(make(0, list(members) + list(group), has or diagnostics))
            scored.append((after > mean, after - before if after <= mean else after, after, index))
        index = min(scored)[3]
        parts[index] = (parts[index][0] + list(group), parts[index][1] or diagnostics)

    for group, diagnostics in queue:
        put(group, diagnostics)

    def costs_now() -> List[float]:
        return [weigh(make(0, members, has)) for members, has in parts]

    while True:
        costs = costs_now()
        source = costs.index(max(costs))
        best: Optional[Tuple[float, int, int]] = None
        for cell in parts[source][0]:
            rest = [c for c in parts[source][0] if c is not cell]
            for target in range(total):
                if target == source:
                    continue
                worst = max(weigh(make(0, rest, parts[source][1])), weigh(make(0, parts[target][0] + [cell], parts[target][1])))
                if worst < costs[source] and (best is None or (worst, place[cell.id], target) < best):
                    best = (worst, place[cell.id], target)
        if best is None:
            break
        moved = all_cells[best[1]]
        parts[source] = ([c for c in parts[source][0] if c is not moved], parts[source][1])
        parts[best[2]] = (parts[best[2]][0] + [moved], parts[best[2]][1])
    return [make(index, members, has) for index, (members, has) in enumerate(parts, 1)]


def part_plan(all_cells: Sequence[Cell], part: Tuple[int, int], platform: str = "linux") -> PartPlan:
    """Part ``i`` of ``n`` (``parse_part``) of the division ``plan_parts`` makes for ``platform``."""
    index, total = part
    return plan_parts(all_cells, total, platform)[index - 1]


@dataclass(frozen=True)
class HomeGroup:
    """What a part runs in the lab of one home (``Perimeter.lab_home``): its cells (catalogue order), the retail references they read themselves against (once each) and whether the diagnoses are run there."""
    home: str
    cells: Tuple[Cell, ...]
    references: Tuple[Reference, ...]
    diagnostics: bool = False


def homes_of_part(plan: PartPlan, platform: str = "linux") -> List[HomeGroup]:
    """The part divided by the home whose lab it runs in, in the order the labs are built: the dual-stack home first, then each other home in the order of its first cell. The dual-stack group is always there, even with no cell
    (the models are made in the lab of ``cli46``, and so are the diagnoses). A reference runs in the lab of the cells that need it (``needed_references``); one that cells of two homes ask is a ``ValueError`` that names the reference and the
    cells: it would run in the lab of the wrong home for one of them, and this is never decided silently. On Linux (``Perimeter.lab_home`` is always the dual-stack home) a part is one group, with the cells and references of the part in their order."""
    perimeters = {cell.id: perimeter(cell, platform) for cell in plan.cells}
    homes = list(dict.fromkeys([lab.DUAL_STACK] + [perimeters[cell.id].lab_home for cell in plan.cells]))
    asked_by: Dict[Reference, List[Cell]] = {}
    for cell in plan.cells:
        for reference in needed_references(cell, perimeters[cell.id]):
            asked_by.setdefault(reference, []).append(cell)
    home_of: Dict[Reference, str] = {}
    for reference, askers in asked_by.items():
        asking = list(dict.fromkeys(perimeters[cell.id].lab_home for cell in askers))
        if len(asking) > 1:
            raise ValueError("the reference %s is asked by cells of %d homes: %s: it can run in the lab of one home only (Perimeter.lab_home), and in the other it would be read in the wrong lab"
                             % (reference.id, len(asking), "; ".join("%s: %s" % (home, ", ".join(c.id for c in askers if perimeters[c.id].lab_home == home)) for home in asking)))
        home_of[reference] = asking[0]
    return [HomeGroup(home, tuple(c for c in plan.cells if perimeters[c.id].lab_home == home), tuple(r for r in plan.references if home_of.get(r, lab.DUAL_STACK) == home), plan.diagnostics and home == lab.DUAL_STACK) for home in homes]


def select_cells(all_cells: Sequence[Cell], part: Tuple[int, int], platform: str = "linux") -> List[Cell]:
    """The cells of part ``i`` of ``n`` that run on ``platform`` (``plan_parts``: disjoint, and together all of them)."""
    return list(part_plan(all_cells, part, platform).cells)


def render_plan(parts: Sequence[PartPlan], platform: str) -> str:
    """The division as text, for choosing the number of parts: for each part its cells, references, browser runs, most visits, estimated cost and estimated seconds, and the total."""
    lines = []
    for p in parts:
        lines.append("part %d/%d (%s): cells=%d references=%d browser_runs=%d max_visits=%d cost=%d seconds=%.0f%s" % (p.index, len(parts), platform, len(p.cells), len(p.references), p.browser_runs, p.visits, p.cost,
                                                                                                                      p.seconds, " diagnoses" if p.diagnostics else ""))
        lines.append("    cells: " + (", ".join(c.id for c in p.cells) or "none"))
        lines.append("    references: " + (", ".join(r.id for r in p.references) or "none"))
    lines.append("total (%s, %d parts): cells=%d references=%d browser_runs=%d max_visits=%d cost=%d, the most costly part %d, the cheapest %d; seconds: the longest part %.0f, the shortest %.0f"
                 % (platform, len(parts), sum(len(p.cells) for p in parts), sum(len(p.references) for p in parts), sum(p.browser_runs for p in parts), sum(p.visits for p in parts),
                    sum(p.cost for p in parts), max(p.cost for p in parts), min(p.cost for p in parts), max(p.seconds for p in parts), min(p.seconds for p in parts)))
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cases the executors read

def _road_json(r: Optional[Road], ports: Ports) -> Dict[str, Any]:
    if r is None:
        return {"kind": cells.ROAD_DIRECT}
    host, port = ports.proxies[r.name]
    if r.by_name:
        host = services.GATEWAY_HOST      # the proxy is given by its name: the address it announced is one of the name's, and the browser is never told it
    return {"kind": r.kind, "host": host, "port": port}


def _body(name: str, workload: str, ports: Ports, udp: Optional[Reference]) -> Dict[str, Any]:
    spec = WORKLOADS[workload]
    case: Dict[str, Any] = {"name": name, "destinations": list(spec["destinations"]), "site_port": ports.site, "hint_port": ports.hint, "h3_visits": extra_visits(workload, udp), "session": spec["session"]}
    if spec["webrtc"] is not None:
        case["webrtc"] = {"permission": spec["webrtc"]["permission"], "stun": list(spec["webrtc"]["stun"]), "stun_port": ports.stun}
    if spec.get("scheme") == "http":
        case["plain_port"], case["plain_page_port"] = ports.plain, ports.plain_page
    if "page_port" in spec:      # the plain page of the executor ``plain`` at a port of the lab's own (``plain-80``), not the port of the lab's plain echo
        case["plain_port"] = spec["page_port"]
    return case


def core_stun_on_the_lab(cell: Cell, engine: int) -> List[str]:
    """The ``udp_stun_servers`` of the launch of ours in a cell with ``exit_stun_core``: for each entry of the list the core asks in production (``stun_servers(None)``, ``DEFAULT_STUN_SERVERS`` of the core installed, read now), the lab's
    STUN of the same family (``STUN4`` or ``STUN6``) at the same port, in the order of the list, each once; the entries over IPv6 only from ``ENGINE_WITH_STUN6``. ``ValueError`` naming the port and the cell for a port the lab's STUN does not answer at
    (``STUN_FIXED_PORTS``)."""
    from invisible_core._udp_exit import stun_servers

    out: List[str] = []
    for host, port in stun_servers(None):
        if port not in services.STUN_FIXED_PORTS:
            raise ValueError("cell %s: the core asks the STUN list at port %d, which the lab's STUN does not answer at (%s)" % (cell.id, port, ", ".join(str(p) for p in services.STUN_FIXED_PORTS)))
        if ":" in host:
            if engine >= ENGINE_WITH_STUN6:
                entry = "[%s]:%d" % (services.STUN6, port)
                if entry not in out:
                    out.append(entry)
        else:
            entry = "%s:%d" % (services.STUN4, port)
            if entry not in out:
                out.append(entry)
    return out


def build_case(cell: Cell, ports: Ports, ca_bundle: str, geoip_mmdb: str, site_log: Optional[str] = None, engine: Optional[int] = None, platform: Optional[str] = None,
               proxy_logs: Sequence[str] = (), resolver: Optional["MachineResolver"] = None) -> Dict[str, Any]:
    """The case file of ours for ``cell`` on ``platform`` (``linux`` or ``windows``; the system this process runs on when None, ``system_name``): the workload, the lab's STUN servers (``udp_stun``, where the core measures the UDP of the exit: on Linux in every cell, on Windows in the cells that ask it; in a cell with ``exit_stun_ports``, the lab's STUN over IPv4 at each of those ports on both systems; in a cell with ``exit_stun_core``, the list of the core carried to the lab, ``core_stun_on_the_lab``), whether UDP reaches the site (``quic_road`` of its UDP reference) and with it the extra visits (``extra_visits``), the road, the contexts, the prefs (the DoH provider of the lab where a proxy is used), the declaration, the authority of the lab and its GeoIP database."""
    case = _body(cell.id, cell.workload, ports, cell.udp_reference)
    case["quic_road"] = quic_road(cell.udp_reference)
    case["road"] = _road_json(cell.road, ports)
    if cell.contexts:
        case["contexts"] = [{"name": c.name, "road": _road_json(c.road, ports), "destinations": list(c.destinations),
                             **({"webrtc": {"permission": False, "stun": list(WORKLOADS["standard"]["webrtc"]["stun"]), "stun_port": ports.stun}} if c.webrtc else {})} for c in cell.contexts]
    if cell.prefs:
        case["prefs"] = dict(cell.prefs)
    case["clock_prefs"] = cell_clocks(cell)[0]
    if "host-ports" in cell.checks:
        case["webrtc"]["host_repeats"] = HOST_PORTS_REPEATS
    if cell.declaration is not None:
        case["declaration"] = cell.declaration
    number = engine_number() if engine is None else engine
    # TODO(75): every cell on Windows too. On Windows ours is given the lab's STUN only in the cells that set it: the two cells of each of two classes, all four of which ``perimeter(cell, "windows")`` runs, with no slot skipped (``exit_stun_ports``: udp-every-port-socks5 and udp-every-port-socks5-names-only, in
    # the lab of the home cli4; ``exit_stun_core``: udp-443-socks5 and udp-443-socks5-webrtc, in the dual-stack lab), and the cells that set ``exit_stun`` from the engine that takes it (the one that runs on Windows is ``context-b``; e1-permission is Linux only, e1e-permission-no-udp is off Windows with its reference, and ``context-d`` and ``context-e`` are off Windows with their reference ``cli4``). A run that hangs names itself: ``CASE_DEADLINE_S`` (600 s) cuts it, its record
    # names it and the last phase it wrote, and its record, its phase file and the servers' records are kept in the report folder.
    if cell.exit_stun_ports and cell.exit_stun_core:
        raise ValueError("cell %s sets exit_stun_ports and exit_stun_core: the lab's STUN is asked at the ports of one list, not two" % cell.id)
    if cell.exit_stun_core:
        case["udp_stun"] = core_stun_on_the_lab(cell, number)
    elif cell.exit_stun_ports:
        case["udp_stun"] = ["%s:%d" % (services.STUN4, port) for port in cell.exit_stun_ports]
    elif (system_name() if platform is None else platform) == "linux":
        case["udp_stun"] = cells.exit_stun_servers(ports.stun, ipv6=number >= ENGINE_WITH_STUN6)
    elif cell.exit_stun and number >= ENGINE_WITH_STUN6:
        case["udp_stun"] = cells.exit_stun_servers(ports.stun)
    case.update({"ca_bundle": ca_bundle, "geoip_mmdb": geoip_mmdb, "seed": SEED})
    if MODEL_CHECK in cell.checks:
        case["model_reads"] = True
    if CONNECT_START_CHECK in cell.checks:
        case["read_prefs"] = [H3_IDLE_TIMEOUT_PREF]      # the threshold is the pref of the build under test, read from the browser (``read_ours_prefs``)
    if NAME_QUESTIONS_FLAT_CHECK in cell.checks:
        case["read_prefs"] = list(TELEMETRY_PREFS)      # the state of the telemetry of the browser under test, read from the browser (``read_ours_prefs``); retail reads the same list (``Cell.ref_outcome.reads``)
    if site_log is not None:
        case["site_log"] = site_log
    if DIRECT_AFTER_REFUSAL_CHECK in cell.checks and proxy_logs and resolver is not None and cell.ref_outcome is not None:
        refused = retail_waits_for(cell.ref_outcome)      # the record of the answered refusal: the road is the same for both legs
        if refused is not None:
            case["wait_for_refusal"] = refusal_window(case, proxy_logs, refused, resolver, site_log)
    return case


#: The ``?v=`` of the page of the mark (``refusal_window``): a number no visit of a workload and no other read of the cells uses (``WEBRTC_VISIT``, ``FENCE_VISIT``, ``REAL_VISIT`` are others).
REFUSAL_MARK_VISIT = 97


def refusal_window(case: Dict[str, Any], proxy_logs: Sequence[str], refused: Dict[str, Any], resolver: "MachineResolver", site_log: Optional[str]) -> Dict[str, Any]:
    """The ``wait_for_refusal`` of a case, the same for ours and for retail: the window of a run that reads what the browser does after the double answered a refusal (``refused``, the fields of that record of ``proxy_logs``). Once the
    refusal was answered the browser loads the page of the mark (``REFUSAL_MARK_VISIT`` of the first destination), and the window ends when the log of the lab's sites (``site_log``) records the request of that page: the end is the arrival
    of the request at the lab's server, built by the lab, and not the end of a load of the browser. What the run reads inside the window is the questions of the browser to the resolver of its machine (``resolver``)."""
    if site_log is None:
        raise ValueError("a case that waits for a refusal ends its window at the arrival of the mark in the log of the lab's sites, and none was given")
    destination = case["destinations"][0]
    mark = {"service": "site" if destination != cells.HINT_DESTINATION else "hint", "event": "request", "port": cells.quic_target(case, destination)[1], "path": services.FAMILY_PATH, "query": "?v=%d" % REFUSAL_MARK_VISIT}
    return {"refused": {"logs": [str(path) for path in proxy_logs], "match": refused},
            "mark": {"load": cells.visit_url(case, destination, REFUSAL_MARK_VISIT), "logs": [site_log], "match": mark},
            "questions": {"logs": [resolver.log], "match": {"client": resolver.client}}}


@dataclass(frozen=True)
class MachineResolver:
    """The resolver of the browser's own machine as the lab that runs the case has it: ``log`` (the path of the file of its records: on Linux the trap, on Windows the lab's DNS) and ``client`` (the label of the client the
    browser's questions come from, ``records_of_the_client``)."""
    log: str
    client: str


def machine_client(cell: Cell, platform: str) -> str:
    """The label of the client whose source address is the browser's of ``cell`` on ``platform``: on Linux ``clipx`` (the one client of the trap), on Windows the home the lab of the cell is built for (``Perimeter.lab_home``)."""
    return lab.PROXY_CLIENT if platform != "windows" else perimeter(cell, "windows").lab_home


def records_of_the_client(records: Sequence[Dict[str, Any]], client: str) -> List[Dict[str, Any]]:
    """The records of a log of the lab's DNS (the one resolver of the machine on Windows, ``dns_log``; the trap on Linux) whose question came from the browser of the run: the ``client`` of a record is the label of the client
    whose address the question came from (``lab.client_of_source`` of the source address), so the questions of another run's client and of an address the plan does not name are not in it. On Windows every question reaches the lab's DNS from an address of the lab itself, which names no client: the server is given the home it was built for and writes it as the client of every question (``lab.dns_argv``, ``_dualstack_dns.ZoneServer.client``), so the questions of the machine are those of that home and a process of the machine cannot be told from the browser (both sides are cut by the marks of their run)."""
    return [r for r in records if r.get("client") == client]


def retail_waits_for(ref: Reference) -> Optional[Dict[str, Any]]:
    """The record of the double of its class that the retail run ``ref`` waits for before it closes its browser, or None. Only a road of a class whose module has ``retail_waits_for()`` (the optional name of the contract in
    ``_proxy_classes``) is made to wait: that is the fields a record of the road's proxy must have (the record of the CONNECT the rule acts on, which the browser may ask in its own background after the page was read), and
    this adds the name of the road, so the record of another road is not taken for it. Every other reference waits for nothing."""
    klass = ref.road.klass if ref.road is not None else ""
    if not klass:
        return None
    import _proxy_classes      # the registry imports this module only inside its functions: no cycle
    module_name = next((name for name, ids in _proxy_classes.modules().items() if klass in ids), None)
    waits = getattr(_proxy_classes.load_module(module_name), "retail_waits_for", None) if module_name is not None else None
    return None if waits is None else dict(waits(), proxy=ref.road.name)


def build_reference_case(ref: Reference, ports: Ports, ca_bundle: str, site_log: Optional[str] = None, proxy_logs: Sequence[str] = (), resolver: Optional[MachineResolver] = None) -> Dict[str, Any]:
    """The case file of the retail run of ``ref``: whether UDP reaches the site (``quic_road``), no declaration, no contexts, the same prefs ours was given where the cell says so, and the authority of the lab (the executor imports it into the retail profile)."""
    case = _body("retail-" + ref.id, ref.workload, ports, ref)
    case["quic_road"] = quic_road(ref)
    case["road"] = _road_json(ref.road, ports)
    if ref.prefs:
        case["prefs"] = dict(ref.prefs)
    case["clock_prefs"] = reference_clocks(ref)[0]
    if any("host-ports" in c.checks and c.ref_family is not None and c.ref_family.id == ref.id for c in cells_catalogue()):
        case["webrtc"]["host_repeats"] = HOST_PORTS_REPEATS
    if ref.first_startup:
        case["first_startup"] = True
    if ref.reads_the_rollouts:
        case["model_reads"] = True      # the run a cell with the check ``model`` is read against (``MODEL_CHECK``): the same reads, on the same visit
    if ref.reads:
        case["read_prefs"] = list(ref.reads)
    case["ca_bundle"] = ca_bundle
    if site_log is not None:
        case["site_log"] = site_log
    waits = retail_waits_for(ref) if proxy_logs else None      # the logs of the proxies are those of the lab that runs the case (``World.proxy_logs``): a case built to be read has none
    if waits is not None and closes_on_the_mark(ref):      # a class whose run reads what the browser does after the refusal: it closes at the arrival of the mark, not at the record of the double
        if resolver is not None:
            case["wait_for_refusal"] = refusal_window(case, proxy_logs, waits, resolver, site_log)
    elif waits is not None:
        case["wait_for_record"] = {"logs": [str(path) for path in proxy_logs], "match": waits}
    return case


def closes_on_the_mark(ref: Reference) -> bool:
    """Whether the retail run ``ref`` closes at the arrival of the mark that follows the refusal of the double (``refusal_window``), not at a record of the double (``wait_for_record``): only a road of a class whose module has ``closes_on_the_mark()``."""
    klass = ref.road.klass if ref.road is not None else ""
    if not klass:
        return False
    import _proxy_classes
    module_name = next((name for name, ids in _proxy_classes.modules().items() if klass in ids), None)
    closes = getattr(_proxy_classes.load_module(module_name), "closes_on_the_mark", None) if module_name is not None else None
    return closes is not None and bool(closes())


def proxy_configs(where: str, host: str, certificate: Optional[Tuple[str, str]], site_port: Optional[int] = None) -> List[Dict[str, Any]]:
    """The ``--config`` of the proxies hosted at ``where``: one object per road, listening on ``host`` at a port of the system's pick (``certificate``: ``(cert, key)`` for the ``https`` roads; ``site_port``: the port
    of the lab's https site, which a road with ``ssl_ports_only`` serves a CONNECT to besides the 443 of the echo endpoints the core's launch reaches: ``services.HTTPS_PORT``, where the lab answers them)."""
    out: List[Dict[str, Any]] = []
    for r in all_roads():
        if r.where != where:
            continue
        item: Dict[str, Any] = {"name": r.name, "type": r.kind, "host": host, "port": 0, "policy": r.policy}
        if r.by_name:
            # ``first_dead`` is used by no cell now: the cell ``by-name-socks5-first-dead`` left the matrix by a deliberate choice, not because it failed, and comes back when its run of retail is read with a log of the browser.
            # The listening rule below (no listener at the first address, one at each of the others) is tested by ``tests/test_proxy_classes.py::test_a_road_whose_first_address_is_dead_is_given_no_listener_at_that_address_and_one_at_each_of_the_others_and_no_cell_has_that_road``.
            listening = lab.GATEWAY_ADDRESSES[1:] if r.first_dead else lab.GATEWAY_ADDRESSES      # a road with a dead first address leaves it with no listener: the connection to it is refused
            item["host"], item["also_listen"] = listening[0], list(listening[1:])
        if r.kind == proxies.SOCKS5:
            item["udp"] = r.udp
        if r.h2:
            item["h2"] = True
        if r.names_only:
            item["names_only"] = True
        if r.klass:
            item["klass"] = r.klass
        if r.ssl_ports_only:
            if site_port is None:
                raise ValueError("a road that serves a CONNECT to 443 and to the port of the site needs that port")
            item["connect_ports"] = [site_port, services.HTTPS_PORT]
        if r.ssl_443_only:
            item["connect_ports"] = [services.HTTPS_PORT]
        if r.kind == proxies.HTTPS:
            if certificate is None:
                raise ValueError("an https proxy needs a certificate and its key")
            item["cert"], item["key"] = certificate
        out.append(item)
    return out


def allowed_networks() -> List[str]:
    """What the proxies may reach besides loopback and the documentation ranges: the addresses the services of the lab stand for (public ones among them), as host networks."""
    return ["%s/%d" % (address, 32 if family == 4 else 128) for family, address in lab.held_addresses()]


# ---------------------------------------------------------------------------------------------------------------------------------------------- what a run reads

def slot_of(column: str) -> str:
    """Which reference a column is read against: what travels over UDP (HTTP/3, the reflexive candidates) against the reference of the UDP, everything else against that of the families (``https_rr.<dest>`` is of the slot ``RESOLVER``, read against that of the families too; ``preconnect.peer`` is of the slot ``PEER``, which a system whose adapter is the browser's and the proxy's cannot read) (``tcp.<dest>`` too, except its protocol: ``with_udp_protocol``)."""
    if column.startswith(HTTPS_COLUMN):
        return RESOLVER
    if column == PEER_COLUMN:
        return PEER
    return UDP if column.startswith("h3.") or column in UDP_WEBRTC_COLUMNS else FAMILY


def role_of(address_class: str) -> str:
    """What a page can tell of a candidate's address: an mDNS name, a private address, or a public one."""
    if address_class == "mdns":
        return "mdns"
    if address_class == "private" or address_class.endswith(".lan4"):
        return "private"
    return "public"


def _tcp_reading(rows: Sequence[Dict[str, Any]], protocol: bool = True) -> str:
    """The first visit as ``ok/<family>/<protocol>``, ``error`` or not measured; ``protocol=False`` leaves the protocol out (``ok/<family>``): the destinations that have an HTTPS record (``HTTPS_DESTINATIONS``) do not judge it."""
    if not rows:
        return UNMEASURED
    first = rows[0]
    if first.get("outcome") == cells.OUTCOME_OK:
        return "ok/%s/%s" % (first.get("family"), first.get("protocol")) if protocol else "ok/%s" % first.get("family")
    if str(first.get("outcome", "")).startswith("error:"):
        return "error"
    return UNMEASURED


def _quic_guard_ended(rows: Sequence[Dict[str, Any]]) -> bool:
    """Whether a visit of the destination says that the guard of ``visit_until_quic`` ended the visits with no request over QUIC in the log of the sites (``quic.deadline``)."""
    return any(isinstance(r.get("quic"), dict) and r["quic"].get("deadline") for r in rows)


def _h3_reading(rows: Sequence[Dict[str, Any]]) -> str:
    """``h3/<family>`` for the first ok visit that read HTTP/3, ``no-h3`` when the visits ended and none did, ``n/a`` for a destination no visit reached, and ``blocked: ...`` (``cells.blocked_quic_reading``) when the
    guard ended the visits with no request over QUIC: the event that decides it did not come, so nothing is said of HTTP/3."""
    if not rows or _tcp_reading(rows) == UNMEASURED:
        return UNMEASURED
    if _tcp_reading(rows) == "error":
        return "n/a"
    if _quic_guard_ended(rows):
        return cells.blocked_quic_reading()
    quic = [r for r in rows if r.get("outcome") == cells.OUTCOME_OK and r.get("protocol") == cells.H3]
    return "h3/%s" % quic[0].get("family") if quic else "no-h3"


def h3_where_reached(udp_ref: Dict[str, str], family_ref: Dict[str, str]) -> Dict[str, str]:
    """The ``h3.<dest>`` columns of the reference of the UDP, read by one rule with the ones of ours (``_h3_reading``: a destination with no ok visit is ``n/a``): the reference of the UDP is another network
    than the reference of the families, so it can reach a destination the road of the cell cannot (a proxy whose exit has only IPv6, an IPv4 literal). A destination the family reference did not reach
    is ``n/a`` in the UDP reference too: nothing about HTTP/3 can be said of a destination no side reached."""
    out = dict(udp_ref)
    for column in udp_ref:
        if column.startswith("h3.") and not column.startswith("h3.sync.") and family_ref.get("tcp." + column[3:]) == "error":
            out[column] = "n/a"
    return out


def with_udp_protocol(family_ref: Dict[str, str], udp_tcp: Dict[str, str]) -> Dict[str, str]:
    """The ``tcp.<dest>`` columns (also the ones of a context) of the reference of the families, with the protocol of the first visit taken from the reference of the UDP: the first visit is HTTP/3 only where
    QUIC reaches the site, a property of the UDP, so on a road whose UDP reference is another network (cli46u, whose router drops every datagram) the outcome and the family are the families' and the protocol
    is the UDP's. An outcome that is not ``ok`` has no protocol and stays; a first visit of the UDP reference that is not ``ok`` leaves the protocol not measured, which is a failure and never an agreement."""
    out = dict(family_ref)
    for column, value in family_ref.items():
        if not column.split("/")[-1].startswith("tcp.") or not value.startswith("ok/") or value.count("/") != 2:      # no protocol in the reading: a destination with an HTTPS record
            continue
        udp = udp_tcp.get(column, ABSENT)
        out[column] = "ok/%s/%s" % (value.split("/")[1], udp.split("/")[2]) if udp.startswith("ok/") else UNMEASURED
    return out


def _sync_reading(rows: Sequence[Dict[str, Any]]) -> str:
    """Whether TCP and QUIC used one family: ``same``, ``tcp=<f>,quic=<f>``, ``no-h3`` (nothing came over QUIC), ``blocked: ...`` (the guard ended the visits, see ``_h3_reading``), or unmeasured."""
    if not rows or _tcp_reading(rows) == UNMEASURED:
        return UNMEASURED
    if _quic_guard_ended(rows):
        return cells.blocked_quic_reading()
    quic = [r for r in rows if r.get("outcome") == cells.OUTCOME_OK and r.get("protocol") == cells.H3]
    if not quic:
        return "no-h3"
    tcp = rows[0].get("family")
    return "same" if quic[0].get("family") == tcp else "tcp=%s,quic=%s" % (tcp, quic[0].get("family"))


def relation_reading(relations: Dict[str, Any]) -> Dict[str, str]:
    """``webrtc.relation.host`` and ``webrtc.relation.srflx``: how the host candidates stand against the public address of each family (``host4=public|other|none``, ``host6=...``) and whether a server-reflexive
    candidate exists (``srflx4=yes|no``, ``srflx6=...``), as tokens without a port or an address, joined with ``|``. Two columns because two slots: the host candidates are read against the reference of the
    families, the server-reflexive ones against the reference of the UDP (a road with no UDP is not compared with a reference that has it); both unmeasured for a record that does not carry them."""
    host, srflx = relations.get("host_is_public"), relations.get("has_srflx")
    if not isinstance(host, dict) or not isinstance(srflx, dict) or any(key not in host or key not in srflx for key in ("v4", "v6")):
        return {"webrtc.relation.host": UNMEASURED, "webrtc.relation.srflx": UNMEASURED}
    return {"webrtc.relation.host": "|".join("host%s=%s" % (family, "none" if host["v" + family] is None else "public" if host["v" + family] else "other") for family in ("4", "6")),
            "webrtc.relation.srflx": "|".join("srflx%s=%s" % (family, "yes" if srflx["v" + family] else "no") for family in ("4", "6"))}


def exit_addresses(road: Optional["Road"]) -> Tuple[str, ...]:
    """The addresses a site sees of a connection that left the proxy of ``road``, which a page compares a host candidate with: ``exit_sources`` of the road, none for a browser with no road."""
    return () if road is None else exit_sources(road)


def public_with_the_exit(road: Optional["Road"]) -> Dict[int, Any]:
    """``cells.public_addresses()`` and the addresses the sites see of the road of the cell: the host candidate of a browser behind a proxy is at the address of the exit (as it is for a user at home, whose
    public address is the one its candidate has), and that address is not one of a client of the lab."""
    public = cells.public_addresses()
    for address in exit_addresses(road):
        parsed = ipaddress.ip_address(address)
        public[parsed.version].add(parsed)
    return public


def host_is_public_at(webrtc: Dict[str, Any], road: Optional["Road"]) -> Dict[str, Optional[bool]]:
    """``relations["host_is_public"]`` of a record's WebRTC read against the public addresses of ``public_with_the_exit(road)``, from the class each host candidate carries (the address is never in the record): per
    family True when every host candidate of that family is at a public address, False when one is not, None when none has an address (a name has none), as ``cells.relations_of`` reads it."""
    public = public_with_the_exit(road)
    by_class = {name: address for address, name in cells.plan_names().items()}
    out: Dict[str, Optional[bool]] = {}
    for family in (4, 6):
        classes = [c.get("address_class") for c in webrtc.get("candidates") or [] if c.get("type") == "host" and c.get("family") == family]
        out["v%d" % family] = all(by_class.get(k) in public[family] for k in classes) if classes else None
    return out


def webrtc_columns(webrtc: Any, road: Optional["Road"] = None) -> Dict[str, str]:
    """``webrtc.host``, ``webrtc.reflexive``, ``webrtc.relation.host``, ``webrtc.relation.srflx`` and ``webrtc.events`` (the gathering states, the null candidate and the ICE states, in the order the page heard them) of the record's WebRTC: the sorted tokens of the candidates (``type/protocol/family/role``) and of their
    relations, joined with ``|``; the two relation columns are ``relation_reading`` (the host address against the public address of the family, which the role cannot tell); unmeasured when the gathering did
    not complete; nothing when the case did not ask for WebRTC."""
    if not isinstance(webrtc, dict):
        return {}
    if webrtc.get("gathering") != "complete":
        return {"webrtc.host": UNMEASURED, "webrtc.reflexive": UNMEASURED, "webrtc.relation.host": UNMEASURED, "webrtc.relation.srflx": UNMEASURED, EVENTS_COLUMN: UNMEASURED}
    host: List[str] = []
    reflexive: List[str] = []
    for candidate in webrtc.get("candidates") or []:
        token = "%s/%s/%s/%s" % (candidate.get("type"), candidate.get("protocol"), candidate.get("family") or "-", role_of(str(candidate.get("address_class"))))
        (host if candidate.get("type") == "host" else reflexive).append(token)
    relations = dict(webrtc.get("relations") or {})
    if road is not None:      # the address a page compares a host candidate with is the one the site sees: behind a proxy, the address of its exit
        relations["host_is_public"] = host_is_public_at(webrtc, road)
    host.append("rel:ports_consecutive=%s" % relations.get("host_udp_ports_consecutive"))
    for item in relations.get("srflx_matches_host") or []:
        reflexive.append("rel:srflx/%s/%s/matches_host=%s" % (item.get("family"), item.get("protocol"), item.get("matches_host")))
    return {"webrtc.host": "|".join(sorted(host)), "webrtc.reflexive": "|".join(sorted(reflexive)) or "none", **relation_reading(relations),
            EVENTS_COLUMN: "|".join(webrtc.get("events") or []) or UNMEASURED}


#: The reading of the host UDP ports of the two families (``rel:ports_consecutive=<True|False|None>``), a token of the column ``webrtc.host``.
PORTS_TOKEN = "rel:ports_consecutive="
#: The cells that do not compare that one token on Linux, and no other token or cell: the retail they are read against runs on Linux, where the host UDP ports are the ones the kernel chooses (apart), and ours has the ports of Windows
#: on every system (consecutive), so there the comparison does not measure the product. Retail on Windows is the reference of that reading, and its ports were consecutive in every run read (run 49106034642: 63248 and 63249,
#: 64495 and 64496, 58323 and 58324; the run with the permission, 25 ports from 61378 to 61402). These cells run on Linux only (the first, because its reference, the network that filters UDP, is not one Windows makes; the second, the WebRTC
#: cell of the class of the relay that carries 443 only, because of the host addresses of the adapter of the lab, ``windows_key``), and both are read there against a retail on Linux, so the ports are read
#: elsewhere: ``direct-cli46`` on Windows (the check ``host-ports``) and ``e1-permission`` (an entry of the exceptions file with ``os`` linux).
PORTS_NOT_COMPARED_ON_LINUX = ("e1e-permission-no-udp", "udp-443-socks5-webrtc")


def without_the_ports_token(columns: Dict[str, str]) -> Dict[str, str]:
    """``columns`` without the token ``PORTS_TOKEN`` of the column ``webrtc.host``; every other token and every other column as it is."""
    host = columns.get("webrtc.host")
    if host is None or host == UNMEASURED:
        return columns
    return {**columns, "webrtc.host": "|".join(t for t in host.split("|") if not t.startswith(PORTS_TOKEN))}


def context_webrtc_columns(record: Dict[str, Any], context: str, road: Optional["Road"] = None) -> Dict[str, str]:
    """The WebRTC columns (``webrtc_columns``) of the page of ``context``: a context that asked for a gathering and has none in the record (``record["context_webrtc"]``) reads unmeasured, never nothing."""
    found = (record.get("context_webrtc") or {}).get(context)
    return webrtc_columns(found if isinstance(found, dict) else {}, road)


#: The further connections the page makes where its host ports are judged (the check ``host-ports`` and its reference), and the longest climb between two ports of one connection that still is one.
HOST_PORTS_REPEATS = 2
HOST_PORTS_CLIMB = 64
HOST_PORTS_DYNAMIC, host_port_climbs = cells.HOST_PORTS_DYNAMIC, cells.host_port_climbs   # the one rule of the ports, shared with ``cells.ports_of_the_two_families_are_next``


def host_ports_reading(webrtc: Any) -> str:
    """How the UDP ports of the host candidates stand to each other, whatever the candidates say of their address (an mDNS name has no family, so ``rel:ports_consecutive`` reads nothing of it): ``consecutive``, ``apart``,
    or ``one`` when there are no two to compare; unmeasured when the gathering of a connection did not complete. No port is in the reading.

    Retail asks the kernel for port 0, and the Windows kernel draws a base and gives the next FREE port: a second socket gets the port after the first unless another one holds it or the system keeps it, and then a later one. The
    blocks the system keeps are read from the machine at that moment (``webrtc["host_ports_kept"]``) and their ports are not counted (``host_port_climbs``); unread, the reading is unmeasured. Measured on
    loopback: with N+1 held, 2987 pairs of 2997 came out at N+2). Ours does the same (``StealthHostPorts::NextAvailable``). So one connection does not tell the rule from the neighbours: the page makes three
    (``HOST_PORTS_REPEATS`` more), and the reading is ``consecutive`` when at least one has its ports at a distance of exactly 1 and in all the others each port climbs from the one before by 1 to ``HOST_PORTS_CLIMB``
    (the ports between were held by other programs); anything else is ``apart``: ports chosen at random are thousands apart, and ports never next to each other are another rule."""
    if not isinstance(webrtc, dict) or webrtc.get("gathering") != "complete":
        return UNMEASURED
    repeats = webrtc.get("host_repeats") or []
    if any(c.get("gathering") != "complete" for c in repeats):
        return UNMEASURED
    kept = webrtc.get("host_ports_kept", [])
    if kept is None:
        return UNMEASURED
    connections = [[c["port"] for c in webrtc.get("candidates") or [] if c.get("type") == "host" and c.get("protocol") == "udp"]] + [c.get("ports") or [] for c in repeats]
    if any(len(ports) < 2 for ports in connections):
        return "one"
    climbs = [host_port_climbs(ports, kept) for ports in connections]
    exact = any(all(step == 1 for step in steps) for steps in climbs)
    return "consecutive" if exact and all(1 <= step <= HOST_PORTS_CLIMB for steps in climbs for step in steps) else "apart"


def readings(record: Dict[str, Any], context: str = cells.DEFAULT_CONTEXT, dests: Optional[Sequence[str]] = None, prefix: str = "", kinds: Sequence[str] = FIRST_COMPARED,
             webrtc: bool = True, sync: bool = False, road: Optional["Road"] = None) -> Dict[str, str]:
    """The columns of one run: for each destination of ``dests`` (all the context visited when None) ``tcp.<dest>`` and ``h3.<dest>``, ``h3.sync.<dest>`` when ``sync``, and the WebRTC columns of the default
    context. ``prefix`` goes before each column name. A destination asked for and not visited is unmeasured."""
    by_dest: Dict[str, List[Dict[str, Any]]] = {}
    for row in record.get("visits") or []:
        if row.get("context") == context:
            by_dest.setdefault(str(row.get("dest")), []).append(row)
    out: Dict[str, str] = {}
    for dest in dests if dests is not None else list(by_dest):
        rows = sorted(by_dest.get(dest, []), key=lambda r: r.get("n", 0))
        if "tcp" in kinds:
            out["%stcp.%s" % (prefix, dest)] = _tcp_reading(rows, protocol=dest not in HTTPS_DESTINATIONS)
        if "h3" in kinds:
            out["%sh3.%s" % (prefix, dest)] = _h3_reading(rows)
            if sync:
                out["%sh3.sync.%s" % (prefix, dest)] = _sync_reading(rows)
    if webrtc and context == cells.DEFAULT_CONTEXT:
        out.update({prefix + column: value for column, value in webrtc_columns(record.get("webrtc"), road).items()})
    return out


#: The events of the site's record that say which name a TCP connection is for: its handshake ended, or the client closed it before the site had ended it (``services.GIVEN_UP``, which says why the order of the two is nobody's).
NAMED_BY = ("handshake", services.GIVEN_UP)

#: The columns a cell that asks the question of HTTP/3 by the families (``Cell.sync``) reports and never judges: the family of the first connection attempt that reached the site for the name, and the families it
#: attempted at all. Which family is attempted first and whether the other is attempted at all is a race of the resolver and of Happy Eyeballs, not a reading of the page: retail 159, run 49163102015, 15 runs per
#: system: on Windows the first attempt was IPv4 in 5 of 15 (the A answered and the 25 ms Resolution Delay ended before the AAAA), on Linux IPv6 in 15 of 15; the HTTP/3 visits were IPv6 in 30 of 30.
ATTEMPT_FIRST, ATTEMPT_FAMILIES = "attempt.first.", "attempt.families."
#: The columns that are reported and never judged for such a cell, with the attempts: the family that won the first visit (a race between the families) and whether the first visit and HTTP/3 used one family.
WON_COLUMN, SYNC_COLUMN = "won.", "sync."


def attempts(site_log: Sequence[Dict[str, Any]], host: str, service: str) -> List[int]:
    """The family of each connection attempt that reached ``service`` (``site`` or ``hint``) for the name ``host``, in the order the server wrote them (``seq``): the ``accept`` of a TCP connection and the ``attempt`` of a
    QUIC connection, which the server writes when the connection begins, so one that never finishes its handshake, as the loser of a race between the families does not, is in it. The server names a connection when
    its handshake ends or the client gives it up (``NAMED_BY``): a TCP connection that names ANOTHER host, or a QUIC attempt whose hello names another, is left out; one that never named itself is counted, because the ``hint`` service is the
    one port (443) at which only the destination of the hint workload is visited (``test_the_only_name_visited_at_the_port_of_the_hint_site_is_the_hint_name``)."""
    rows = sorted((r for r in site_log if r.get("service") == service), key=lambda r: int(r.get("seq", 0)))
    named = {r.get("conn"): str(r.get("host") or "") for r in rows if r.get("event") in NAMED_BY and r.get("transport") == "tcp"}
    tried: List[int] = []
    for r in rows:
        if r.get("event") == "accept" and r.get("transport") == "tcp":
            name = named.get(r.get("conn"), "")
        elif r.get("event") == "attempt" and r.get("transport") == "quic":
            name = str(r.get("host") or "")
        else:
            continue
        if name in ("", host) and r.get("family") in (4, 6):
            tried.append(int(r["family"]))
    return tried


def attempt_readings(site_log: Sequence[Dict[str, Any]], dests: Sequence[str]) -> Dict[str, str]:
    """``attempt.first.<dest>`` (the family of the first attempt, ``4`` or ``6``) and ``attempt.families.<dest>`` (the families attempted, ``4+6``) for each destination served by the ``hint`` service, for the report:
    neither is judged (see ``ATTEMPT_FIRST``). ``unmeasured`` when no attempt for the name is in the record; the verdict of the cell does not change for that, it comes from ``h3.<dest>``."""
    out: Dict[str, str] = {}
    for dest in (d for d in dests if d == cells.HINT_DESTINATION):
        tried = attempts(site_log, destination_host(dest), "hint")
        out[ATTEMPT_FIRST + dest] = str(tried[0]) if tried else UNMEASURED
        out[ATTEMPT_FAMILIES + dest] = "+".join(str(f) for f in sorted(set(tried))) or UNMEASURED
    return out


def without_the_race(columns: Dict[str, str]) -> Tuple[Dict[str, str], Dict[str, str]]:
    """``(judged, reported)`` for a cell of the question of HTTP/3 by the families: the family that won the first visit to a destination that has an HTTPS record is a race (retail itself wins it with IPv4 in
    some runs and with IPv6 in others), so ``tcp.<dest>`` keeps the outcome and leaves the family to ``won.<dest>``, and ``h3.sync.<dest>`` (the winner against the family of HTTP/3) goes to ``sync.<dest>``;
    neither is judged, nor are the attempts (``attempt_readings``). The family of the HTTP/3 visits (``h3.<dest>``) is."""
    judged: Dict[str, str] = {}
    reported: Dict[str, str] = {}
    for column, value in columns.items():
        if column.startswith("tcp.") and column[len("tcp."):] in HTTPS_DESTINATIONS and value.startswith("ok/"):
            judged[column] = "ok"
            reported[WON_COLUMN + column[len("tcp."):]] = value.split("/")[1]
        elif column.startswith("h3.sync."):
            reported[SYNC_COLUMN + column[len("h3.sync."):]] = value
        else:
            judged[column] = value
    return judged, reported


def token_diff(ours: str, retail: str) -> List[str]:
    """The tokens ours has that retail has not (``+token``) and the other way (``-token``), sorted."""
    a, b = Counter(ours.split("|")), Counter(retail.split("|"))
    return sorted(["+" + t for t in (a - b).elements()] + ["-" + t for t in (b - a).elements()], key=lambda s: s[1:])


def difference_of(column: str, ours: str, retail: str) -> Difference:
    name = column.split("/")[-1]
    if name.startswith("webrtc.") and name != EVENTS_COLUMN:      # an order is not a set of tokens
        return Difference(column, "%s %s" % (column, " ".join(token_diff(ours, retail))))
    return Difference(column, "%s ours=%s retail=%s" % (column, ours, retail))


def compare(ours: Dict[str, str], family_ref: Dict[str, str], udp_ref: Dict[str, str], skip: Sequence[str] = ()) -> Tuple[List[Difference], List[str]]:
    """``(the differences, the columns the reference did not measure)``. A column is read against the reference of its slot; a value ours did not measure is a difference that cannot be declared, a value that
    is missing on one side only is a difference (an absence is not an agreement), a value the reference did not measure is a broken control. A reading that says a guard ended a wait (``cells.BLOCKED``) is not measured:
    on ours it is a difference that cannot be declared, on the reference a broken control, whatever the other side reads (two ``blocked`` readings are no agreement)."""
    differences: List[Difference] = []
    broken: List[str] = []
    for column in sorted(set(ours) | set(family_ref) | set(udp_ref)):
        slot = slot_of(column.split("/")[-1])
        if slot in skip:
            continue
        reference = udp_ref if slot == UDP else family_ref
        if column not in ours and column not in reference:
            continue
        mine, theirs = ours.get(column, ABSENT), reference.get(column, ABSENT)
        if mine == UNMEASURED or cells.is_blocked(mine):      # a wait that a guard ended says nothing of the page: never equal to retail's reading, never declarable
            differences.append(Difference(column, "%s ours=%s retail=%s" % (column, mine, theirs), unmeasured=True))
        elif theirs == UNMEASURED or cells.is_blocked(theirs):
            broken.append(column)
        elif mine != theirs:
            differences.append(difference_of(column, mine, theirs))
    return differences, broken


# ---------------------------------------------------------------------------------------------------------------------------------------------- the checks beside the columns

_V6_FIELD = re.compile(r"(?:^|;)v6=([01])(?:;|$)")


def declared_v6(value: Optional[str]) -> Optional[int]:
    """The ``v6`` of a value of ``STEALTHFOX_WEBRTC_NETWORK`` (``v4=<address>;v6=<0|1>``, and ``;p6=...`` for the engine 73), None when there is none or it does not say."""
    found = _V6_FIELD.search(value or "")
    return int(found.group(1)) if found else None


def _unmeasured(column: str, what: str) -> Difference:
    return Difference(column, "%s ours=%s expected=%s" % (column, UNMEASURED, what), unmeasured=True)


#: The check of the reads of what the rollouts of Nimbus change for a page, in a cell whose retail reference starts on a new profile with ``-first-startup`` (``Reference.first_startup``): its browser and ours are both enrolled after they start.
MODEL_CHECK = "model"
MODEL_COLUMNS = ("model.accept_encoding.first", "model.dictionary", "model.upload")


def _site_requests(site_log: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [r for r in site_log if r.get("service") == "site" and r.get("event") == "request"]


def _offered(value: Any) -> str:
    return "none" if value is None else str(value)


def model_accept_encoding_first(site_log: Sequence[Dict[str, Any]]) -> str:
    """The ``Accept-Encoding`` of the first request the site of the run answered (the document of the first visit), as the server saw it; ``unmeasured`` when the log has no request or the record carries no such key."""
    requests = _site_requests(site_log)
    if not requests or "accept_encoding" not in requests[0]:
        return UNMEASURED
    return _offered(requests[0]["accept_encoding"])


def model_dictionary(site_log: Sequence[Dict[str, Any]]) -> str:
    """What the browser offered the path the dictionary is for (``services.MODEL_USE_PATH``), the first time it asked: ``accept-encoding=<value>; available-dictionary=<value or none>``; ``unmeasured`` when it never asked."""
    asked = [r for r in _site_requests(site_log) if r.get("path") == services.MODEL_USE_PATH and "accept_encoding" in r and "available_dictionary" in r]
    if not asked:
        return UNMEASURED
    return "accept-encoding=%s; available-dictionary=%s" % (_offered(asked[0]["accept_encoding"]), _offered(asked[0]["available_dictionary"]))


def model_upload(record: Dict[str, Any]) -> str:
    """What the page read of a ``ReadableStream`` body (``cells.measure_model``) as one stable text: whether ``duplex`` was read, the ``Content-Type`` the request says (``none`` for no header), whether the interface has ``duplex``, and the
    name of the error where the constructor threw; ``unmeasured`` when the reads were not made."""
    model = record.get("model")
    upload = model.get("upload") if isinstance(model, dict) else None
    if not isinstance(upload, dict):
        return UNMEASURED
    text = "duplex_read=%s; content_type=%s; duplex_in_prototype=%s" % ("yes" if upload.get("duplex_read") else "no", _offered(upload.get("content_type")), "yes" if upload.get("duplex_in_prototype") else "no")
    return text + ("; error=%s" % upload["error"] if upload.get("error") else "")


def model_readings(run: RunData) -> Dict[str, str]:
    return {"model.accept_encoding.first": model_accept_encoding_first(run.site_log), "model.dictionary": model_dictionary(run.site_log), "model.upload": model_upload(run.record)}


def check_model(ours: RunData, retail: RunData) -> Tuple[List[Difference], List[str], Dict[str, str], Dict[str, str]]:
    """``(the differences, the problems of the reference, the readings of ours, the readings of retail)`` of the three columns of ``MODEL_COLUMNS``: each is equal to the retail reading or a difference. A reading of ours that is absent
    or ``unmeasured`` is a difference that cannot be declared (never a pass); one of retail that is, a problem of the reference."""
    mine, theirs = model_readings(ours), model_readings(retail)
    differences: List[Difference] = []
    problems: List[str] = []
    for column in MODEL_COLUMNS:
        if theirs[column] == UNMEASURED:
            problems.append("the retail reading %s was not measured" % column)
        if mine[column] == UNMEASURED:
            differences.append(_unmeasured(column, "a reading equal to retail's" if theirs[column] == UNMEASURED else theirs[column]))
        elif theirs[column] != UNMEASURED and mine[column] != theirs[column]:
            differences.append(difference_of(column, mine[column], theirs[column]))
    return differences, problems, mine, theirs


def check_declaration(expected: Optional[bool], value: Optional[str]) -> Optional[Difference]:
    """The v6 the core wrote into the environment of the browser against what the road gives (``road_expects_v6``): 1 if and only if the network of the reference has IPv6 and the road carries it."""
    if expected is None:
        return None
    got = declared_v6(value)
    want = 1 if expected else 0
    if got is None:
        return _unmeasured("declaration.v6", str(want))
    return None if got == want else Difference("declaration.v6", "declaration.v6 ours=%d expected=%d" % (got, want))


def _echo_of(records: Sequence[Dict[str, Any]]) -> List[int]:
    return sorted({int(r["family"]) for r in records if r.get("service") == "echo" and r.get("family") in (4, 6)})


def check_atyp(proxy_log: Sequence[Dict[str, Any]], site_port: int, echo_log: Sequence[Dict[str, Any]]) -> Optional[Difference]:
    """The family of the ATYP the SOCKS5 proxy received for the first destination (the dual name, visited first) must be one the core's own requests to the echo arrived by through that proxy."""
    connected = [r for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == site_port and r.get("atyp") is not None and r.get("outcome") == proxies.OK]
    seen = _echo_of(echo_log)
    if not connected or not seen:
        return _unmeasured("atyp.family", "a family of %s" % (seen or "the core's requests"))
    atyp = connected[0]["atyp"]
    family = {proxies.ATYP_V4: 4, proxies.ATYP_V6: 6}.get(atyp)
    if family in seen:
        return None
    return Difference("atyp.family", "atyp.family ours=%s expected=%s" % (family if family else "name", "+".join(str(f) for f in seen)))


EXIT_ASKED_COLUMN = "exit.asked"


def check_exit_asked(proxy_log: Sequence[Dict[str, Any]], echo_log: Sequence[Dict[str, Any]]) -> Optional[Difference]:
    """The question of the exit of a launch behind a proxy that takes names only went through that proxy and was answered: the proxy served a CONNECT to port 443 (where the lab answers the echoes of the core) and
    the echo service of the lab recorded a request. Ours has no direct road, so what the echo recorded came through the proxy. What the question was sent as (a name or an address) is not read: it is the proxy's
    record of the CONNECT, whatever its kind."""
    asked = [r for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == services.HTTPS_PORT]
    if any(r.get("outcome") == proxies.OK for r in asked) and echo_log:
        return None
    refused = sorted({str(r.get("outcome")) for r in asked} - {proxies.OK})
    return Difference(EXIT_ASKED_COLUMN, "%s ours=%s expected=answered through the proxy" % (EXIT_ASKED_COLUMN, refused[0] if refused else "not asked"))


CONNECT_NAME_COLUMN, DIRECT_UDP_COLUMN = "connect.name", "direct.udp"


def check_connect_name(proxy_log: Sequence[Dict[str, Any]], port: int) -> Optional[Difference]:
    """The CONNECT of the page ``h3hint.test`` that a proxy which takes names only was sent is to the NAME of the site (retail sends the name, and the proxy resolves it): the proxy served a CONNECT to ``services.HINT_HOST`` at ``port``
    and was sent no CONNECT to an address of the site (the hints of the HTTPS record, ``lab.SITE4`` and ``lab.SITE6``: a proxy of that class refuses an address, ``literal_refused``). Absent is unmeasured (red)."""
    site = {services.HINT_HOST, lab.SITE4, lab.SITE6}
    asked = [r for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == port and str(r.get("target")).strip("[]") in site]
    named = [r for r in asked if r.get("target_kind") == "name" and r.get("outcome") == proxies.OK]
    literal = [r for r in asked if r.get("target_kind") != "name"]
    if named and not literal:
        return None
    if not asked:
        return _unmeasured(CONNECT_NAME_COLUMN, "a CONNECT to the name of the site")
    seen = sorted({"%s:%s" % (r.get("target_kind"), r.get("outcome")) for r in asked})
    return Difference(CONNECT_NAME_COLUMN, "%s ours=%s expected=name:ok only" % (CONNECT_NAME_COLUMN, ",".join(seen)))


def udp_sources(site_log: Sequence[Dict[str, Any]], home: str) -> List[Dict[str, Any]]:
    """The records of the sources that sent a datagram to the UDP port of a site (``site`` or ``hint``) from the client ``home``: the first datagram of each source (``_dualstack_services``, ``event`` ``datagram``)."""
    return [r for r in site_log if r.get("service") in ("site", "hint") and r.get("event") == "datagram" and r.get("client") == home]


def blocked_probe_reading(seconds: float) -> str:
    """What ``direct.udp.listener`` reads when the guard of the wait for the listener to count the datagram of the test ended (``test_dualstack_matrix_e2e.PROBE_DEADLINE_S``): ``blocked: ...`` as ``cells.blocked_quic_reading`` says it of
    the visits. Red and never green, and not the same as ``unmeasured``: the listener was not shown deaf, the wait was cut."""
    return "%s the listener of the site counted no datagram of the test within the guard of %d s" % (cells.BLOCKED, seconds)


def check_direct_udp(site_log: Sequence[Dict[str, Any]], home: str, probe: Optional[Dict[str, Any]] = None) -> List[Difference]:
    """No datagram reached the UDP port of the site from ``home`` during the run, which is the browser sending QUIC around the proxy, and the listener was shown to hear: the run began with one datagram of the test per
    family (``UDP_PROBE``, from the home to the site), and the listener must have counted both. ``probe`` is what the record of the run says of that wait (``{"counted": bool, "guard_s": seconds}``): a wait the guard ended
    is ``direct.udp.listener ours=blocked: ...`` (red, cannot be declared, ``blocked_probe_reading``); a probe not counted with the wait over is ``direct.udp.listener`` unmeasured (red: a count of zero from a listener that heard
    nothing proves nothing); a source whose first datagram is not the probe is ``direct.udp.site`` (the count, expected 0)."""
    heard = udp_sources(site_log, home)
    probes = [r for r in heard if r.get("head") == UDP_PROBE.hex()]
    deaf = sorted({4, 6} - {r.get("family") for r in probes})
    expected = "the datagram of the test counted, over IPv%s" % "+".join(map(str, deaf or (4, 6)))
    found: List[Difference] = []
    if isinstance(probe, dict) and probe.get("counted") is False:
        found.append(Difference(DIRECT_UDP_COLUMN + ".listener", "%s.listener ours=%s expected=%s" % (DIRECT_UDP_COLUMN, blocked_probe_reading(float(probe.get("guard_s") or 0)), expected), unmeasured=True))
    elif deaf:
        found.append(_unmeasured(DIRECT_UDP_COLUMN + ".listener", expected))
    leaked = [r for r in heard if r.get("head") != UDP_PROBE.hex()]
    if leaked:
        found.append(Difference(DIRECT_UDP_COLUMN + ".site", "%s.site ours=%d expected=0" % (DIRECT_UDP_COLUMN, len(leaked))))
    return found


DIRECT_AFTER_REFUSAL_COLUMN = "direct.after_refusal"


def names_refused(proxy_log: Sequence[Dict[str, Any]]) -> List[str]:
    """The names, in the order the double first refused them, of the CONNECTs by name that the double of the road ANSWERED with a code of its own (``scripted_reply``): a CONNECT whose client left during the wait (``client_gone``) was never refused, so what the browser did after it is not
    known. Lower case, no final dot."""
    found: Dict[str, None] = {}
    for r in proxy_log:
        if r.get("command") == "CONNECT" and r.get("outcome") == proxies.SCRIPTED_REPLY and r.get("target_kind") == proxies.KIND_NAME and r.get("target"):
            found.setdefault(str(r["target"]).strip().rstrip(".").lower(), None)
    return list(found)


def names_asked_of_the_machine(run: "RunData", client: str) -> Optional[Set[str]]:
    """The names the resolver of the browser's own machine was asked by the browser of the run, every type, within the window of its wait (``cells.wait_for_refusal``), or None when its log could not be read (``RunData.unread``: the file of
    the trap on Linux, or of the lab's DNS on Windows, is missing): on Linux the trap (``trap_log``: the one resolver of ``clipx``), where the lab has no trap (Windows: ``trap_log`` is None) the lab's DNS (``dns_log``: the one resolver of the machine, shared by
    every run, so only the questions of the client of the run count, ``records_of_the_client``). The log has no time, so the window is a count: the run says how many questions of its client the resolver had been asked when the lab saw the
    request of the mark arrive (``refusal_wait["questions"]``), and the questions beyond that count came after the window and are not read, on either side; a run with no such count reads the whole log. Behind a SOCKS5 proxy that
    resolves names the browser asks its own machine for none of the names it sends to the proxy."""
    if "trap" in run.unread:      # a log with no file reads as no record, so a trap that is missing on Linux has an empty list here and not None: what was not read is looked for first, never counted as no questions
        return None
    if run.trap_log is not None:
        records = records_of_the_client(run.trap_log, lab.PROXY_CLIENT)
    elif "dns" in run.unread:
        return None
    else:
        records = records_of_the_client(run.dns_log, client)
    window = (run.record.get("refusal_wait") or {}).get("questions") if isinstance(run.record, dict) else None
    if isinstance(window, int) and not isinstance(window, bool):
        records = records[:window]
    return {str(r["name"]).strip().rstrip(".").lower() for r in records if r.get("name")}


def check_direct_after_refusal(cell: "Cell", ours: "RunData", outcome_run: "RunData", result: "CellResult") -> None:
    """``direct.after_refusal`` (``DIRECT_AFTER_REFUSAL_CHECK``): of the names the double of the road refused (``names_refused``, per leg), how many the browser then asked the resolver of its own machine for, which is what a browser does that goes direct when the proxy refuses
    (retail 159: ``network.proxy.failover_direct``, netwerk/protocol/http/nsHttpChannel.cpp:9777-9788 and 4047-4081). Both counts are readings (``<asked> of <refused>``, in the readings of ours and of retail). Retail is the meter. Both legs
    are read inside the same window: it ends when the lab's server records the request of the page of the mark that each browser loads once the refusal was answered (``refusal_window``), so a question that came after it is read in neither:

    * a leg whose wait was ended by its guard (``record["refusal_wait"]`` says ``blocked``) reads ``blocked: ...``: red, never a comparison (ours: a difference that cannot be declared; retail: a problem of the reference);
    * a leg whose log of the resolver could not be read reads ``unmeasured``: red as well, never zero questions;
    * retail asked at least one and ours none: a difference ``direct.after_refusal ours=0 retail=at least 1``;
    * retail asked none: a problem of the reference (the refusal was answered and retail did not go direct, so the cell measures nothing);
    * a leg whose double answered no refusal reads nothing here (``verify_class_rule_fired`` says it: a lab error).
    The records of the double of the road of the cell are those with ``proxy`` equal to ``cell.road.name``; the questions of the browser are those of its client on each system (``machine_client``)."""
    count: Dict[str, Tuple[int, int]] = {}
    unread: Dict[str, str] = {}
    for leg, run in (("ours", ours), ("retail", outcome_run)):
        column = (result.readings_ours if leg == "ours" else result.readings_retail)
        waited = (run.record.get("refusal_wait") or {}) if isinstance(run.record, dict) else {}
        if waited.get("ended_by") == cells.ENDED_BLOCKED:
            column[DIRECT_AFTER_REFUSAL_COLUMN] = "%s %s" % (cells.BLOCKED, waited.get("why"))
            unread[leg] = column[DIRECT_AFTER_REFUSAL_COLUMN]
            continue
        refused = names_refused([r for r in run.proxy_log if r.get("proxy") == cell.road.name])
        asked = names_asked_of_the_machine(run, machine_client(cell, "windows"))      # the client of the questions where the machine's resolver is the lab's DNS; the trap has one client
        if asked is None:
            column[DIRECT_AFTER_REFUSAL_COLUMN] = UNMEASURED
            unread[leg] = UNMEASURED
            continue
        count[leg] = (len([name for name in refused if name in asked]), len(refused))
        column[DIRECT_AFTER_REFUSAL_COLUMN] = "%d of %d" % count[leg]
    if "retail" in unread:
        result.reference_problems.append("the retail run %s through the same proxy has no reading of %s (%s): the questions to the resolver of its machine were not read or its wait was ended by its guard, so the cell measures nothing" % (cell.ref_outcome.id, DIRECT_AFTER_REFUSAL_COLUMN, unread["retail"]))
    if "ours" in unread:
        result.differences.append(Difference(DIRECT_AFTER_REFUSAL_COLUMN, "%s ours=%s expected=at least 1 when retail goes direct" % (DIRECT_AFTER_REFUSAL_COLUMN, unread["ours"]), unmeasured=True))
    if unread or not count["ours"][1] or not count["retail"][1]:
        return
    if count["retail"][0] == 0:
        result.reference_problems.append("the retail run %s through the same proxy asked the resolver of its machine for none of the %d names the double refused (%s is %s): retail did not go direct, so the cell measures nothing"
                                         % (cell.ref_outcome.id, count["retail"][1], DIRECT_AFTER_REFUSAL_COLUMN, result.readings_retail[DIRECT_AFTER_REFUSAL_COLUMN]))
    elif count["ours"][0] == 0:
        result.differences.append(Difference(DIRECT_AFTER_REFUSAL_COLUMN, "%s ours=0 retail=at least 1" % DIRECT_AFTER_REFUSAL_COLUMN))


def gateway_indices(proxy_log: Sequence[Dict[str, Any]], road_name: str) -> Tuple[int, ...]:
    """The addresses of the name of the gateway (``lab.GATEWAY_ADDRESSES``) that the double of the road ``road_name`` accepted a connection at, as sorted distinct indices into that tuple. The double writes, in every record of a request
    that reached it by a connection, the local address of that connection (``dialled``, only where it listens at several addresses: ``_dualstack_proxies.Proxy``), so a connection that sent no request leaves no trace and a record
    without the field (a datagram of the relay, a proxy that listens at one address) says nothing. An address that is not one of the name is not counted."""
    found = {lab.GATEWAY_ADDRESSES.index(r["dialled"]) for r in proxy_log if r.get("proxy") == road_name and r.get("dialled") in lab.GATEWAY_ADDRESSES}
    return tuple(sorted(found))


def check_name_address(ours_log: Sequence[Dict[str, Any]], retail_log: Sequence[Dict[str, Any]], road_name: str, suffix: str = "") -> Tuple[List[Difference], List[str], Dict[str, str], Dict[str, str]]:
    """``(the differences, what is wrong with the reference, the readings of ours, the readings of retail)`` of ``NAME_ADDRESS_CHECK`` for the road ``road_name`` given by name: at which of the ten addresses of the name each browser connected
    (``name.address``: the indices in ``lab.GATEWAY_ADDRESSES``, ``0,3``) and how many distinct addresses that is (``name.addresses``), read from the records of the double of that road in each leg (``ours_log`` and ``retail_log``, the slices of the
    two runs; ``gateway_indices``). ``suffix`` is ``.ctx:<name>`` for the proxy of a second context. Retail through the same double is the meter, as for ``check_connect_start``:

    * the same addresses in both legs: nothing;
    * different ones: a difference of the product in the column, ``name.address ours=<indices> retail=<indices>`` and, when the counts differ, ``name.addresses ours=<n> retail=<n>``;
    * ours connected nowhere (no record with an address of the name): not measured, ``unmeasured`` in both columns, red; retail connected nowhere: a problem of the reference (the double of that road never saw it, so the cell measures nothing).
    The readings ``unmeasured`` stand for a leg without a connection."""
    mine, theirs = gateway_indices(ours_log, road_name), gateway_indices(retail_log, road_name)
    columns = (NAME_ADDRESS_COLUMN + suffix, NAME_ADDRESSES_COLUMN + suffix)

    def shown(indices: Tuple[int, ...]) -> Dict[str, str]:
        return {columns[0]: ",".join(str(i) for i in indices) if indices else UNMEASURED, columns[1]: str(len(indices)) if indices else UNMEASURED}
    ours_readings, retail_readings = shown(mine), shown(theirs)
    differences: List[Difference] = []
    problems: List[str] = []
    if not theirs:
        problems.append("the retail run through the road %s has no connection at an address of the name %s in the records of the double (%s is %s): the cell measures nothing of the addresses" % (road_name, services.GATEWAY_HOST, columns[0], UNMEASURED))
    if not mine:
        differences += [_unmeasured(column, "a connection of ours at an address of the name %s" % services.GATEWAY_HOST) for column in columns]
    if mine and theirs:
        if mine != theirs:
            differences.append(Difference(columns[0], "%s ours=%s retail=%s" % (columns[0], ours_readings[columns[0]], retail_readings[columns[0]])))
        if len(mine) != len(theirs):
            differences.append(Difference(columns[1], "%s ours=%d retail=%d" % (columns[1], len(mine), len(theirs))))
    return differences, problems, ours_readings, retail_readings


def record_name_address(result: "CellResult", ours_log: Sequence[Dict[str, Any]], retail_log: Sequence[Dict[str, Any]], road_name: str, suffix: str = "") -> None:
    """``check_name_address`` for the road ``road_name``, its differences, problems and readings put in ``result``."""
    found, broken, shown_ours, shown_retail = check_name_address(ours_log, retail_log, road_name, suffix)
    result.differences += found
    result.reference_problems += [problem for problem in broken if problem not in result.reference_problems]
    result.readings_ours.update(shown_ours)
    result.readings_retail.update(shown_retail)


#: The column of the questions of each browser for the name of the gateway (``services.GATEWAY_HOST``), read by the cells that carry ``NAME_ADDRESS_CHECK`` beside the addresses: how many, and of which type (``A:1,AAAA:1``).
NAME_QUESTIONS_COLUMN = "name.questions"


def gateway_questions(run: "RunData", client: str) -> Optional[List[Dict[str, Any]]]:
    """The questions of the browser of ``run`` for the name of the gateway (``services.GATEWAY_HOST``) that the resolver of its own machine received, or None when the log of that resolver could not be read (``RunData.unread``).

    WHICH CLIENT READS EACH SIDE. The lab tells the clients apart by the source address of a question (``lab.client_of_source``), not the processes of one machine, and each run is a slice of the log cut when it started and ended, so both sides are read the same way and on each
    system: on Linux the trap (``RunData.trap_log``, one client, ``lab.PROXY_CLIENT``) whose record of that name is marked ``lab.TRAP_GATEWAY_FIELD`` (``lab.trap_gateway_queries``); on Windows, where the lab has no trap and the one resolver of the machine is the lab's DNS (``RunData.dns_log``, whose server writes the home of the lab as the client of every question), the
    records of ``client`` (``machine_client``: the home of the lab) whose name is the gateway's. The questions of ours are those of its machine, the browser's and the core's before it (both ask from the one address of the machine, so the label cannot tell them apart and does not need to: a
    question of the core is a question the retail browser does not ask, and is part of what is measured); the questions of retail are the browser's alone. An empty list is a log that was read and holds no such question."""
    if run.trap_log is not None:
        return lab.trap_gateway_queries(records_of_the_client(run.trap_log, lab.PROXY_CLIENT))
    if "trap" in run.unread or "dns" in run.unread:
        return None
    gateway = services.GATEWAY_HOST.lower()
    return [r for r in records_of_the_client(run.dns_log, client) if str(r.get("name") or "").strip().rstrip(".").lower() == gateway]


def questions_reading(questions: Sequence[Dict[str, Any]]) -> str:
    """How many questions of each type: ``A:1,AAAA:1`` (the types in alphabetical order), or ``unmeasured`` for none."""
    counts: Dict[str, int] = {}
    for r in questions:
        kind = str(r.get("type") or "?")
        counts[kind] = counts.get(kind, 0) + 1
    return ",".join("%s:%d" % (kind, counts[kind]) for kind in sorted(counts)) if counts else UNMEASURED


def questions_presence_reading(questions: Sequence[Dict[str, Any]]) -> str:
    """Which questions were put, and not how many: the pairs (name, type) of ``questions``, as ``<name>/<type>`` in alphabetical order (``gateway.test/A,gateway.test/AAAA``), or ``unmeasured`` for none. The name is written as
    the lab's DNS compares it (case and the final dot do not count)."""
    pairs = sorted({(str(r.get("name") or "").strip().rstrip(".").lower(), str(r.get("type") or "?")) for r in questions})
    return ",".join("%s/%s" % pair for pair in pairs) if pairs else UNMEASURED


def read_from_the_trap(run: "RunData") -> bool:
    """Whether the questions of ``run`` are read from the trap of the lab (Linux: one resolver of the machine, which sees each question the browser's resolver put once) and not from the lab's DNS cut by client (Windows)."""
    return run.trap_log is not None or "trap" in run.unread


def questions_within_the_measures(mine: Sequence[Dict[str, Any]], theirs: Sequence[Dict[str, Any]], measures: int) -> bool:
    """The formula of the name of the proxy, for each type apart: ``retail <= ours <= retail + the lookups the core declares``, where the core declares ``LOOKUPS_PER_MEASURE`` (1 for each of A and AAAA, none for another type) for each of ``measures`` measures of the
    exit made at a proxy given by that name (``machine_resolver``: the same formula, from the same source, as the column ``machine.questions``; the questions of the core are asked from the address of the machine with the browser's, so the log cannot tell them apart). A type that retail puts and ours does not is not within it."""
    ours_n, retail_n = _types_of_questions(mine, True), _types_of_questions(theirs, True)
    for kind in set(ours_n) | set(retail_n):
        declared = machine_resolver.LOOKUPS_PER_MEASURE * measures if kind in machine_resolver.LOOKUP_TYPES else 0
        if not retail_n.get(kind, 0) <= ours_n.get(kind, 0) <= retail_n.get(kind, 0) + declared:
            return False
    return True


def check_name_questions(ours_questions: Optional[Sequence[Dict[str, Any]]], retail_questions: Optional[Sequence[Dict[str, Any]]], suffix: str = "", counted: bool = True, measures: int = 0,
                         declared: Optional["machine_resolver.DeclaredNameQuestions"] = None) -> Tuple[List[Difference], List[str], Dict[str, str], Dict[str, str]]:
    """``(the differences, what is wrong with the reference, the readings of ours, the readings of retail)`` of the questions of each browser for the name of the gateway (``gateway_questions`` of each leg: ``None`` is a log that could not be read) in the column ``name.questions``.
    Retail through the same double is the meter, as for ``check_name_address``. ``counted`` is how the questions are read: True, the exact count of each type (``questions_reading``: Linux, where the trap sees one question for each the resolver of the machine was asked);
    False, the pairs (name, type) that were put and not how many (``questions_presence_reading``: Windows). On Windows the resolver of the machine is Dnscache, which sends a question again when its first answer is late, so the count of the
    questions of ONE retail browser changes from one run to the next: ``by-name-socks5-context`` read ``A:12`` in run 50582651340 and ``A:8`` in run 50583121783, both retail, for the same name through the same double. A count is not a reading of the browser there, and a type
    that is put or not is.

    * the same questions of the same types in both legs (the same counts too, when ``counted``): nothing;
    * ``measures`` (the measures of the exit of ours at a proxy given by this name, ``gateway_measures``) and ``counted``: the questions of the core are in the log of ours (one for each measure: the core asks for the name once for each measure of the exit, core PR 448), so the counts
      are not equal and the rule is the formula of ``machine.questions`` (``questions_within_the_measures``: for each type, ``retail <= ours <= retail + the lookups of the measures``); a count above it is the difference, a measure that asks more than once is a defect of the product and stays red. ``measures`` 0 is the exact count;
    * different ones: a difference of the product, ``name.questions ours=<reading> retail=<reading>``;
    * no question of ours (a log that was not read, or one that holds none for the name: a browser given the name asks it): not measured, ``unmeasured``, red; no question of retail: a problem of the reference, the cell measures nothing of the questions.

    ``declared`` (``_dualstack_machine_resolver.DeclaredNameQuestions``; None where the tree of ours was not read, and then ``measures`` alone is the rule above) is what ours asks that retail has no counterpart of, each group with the count of its own source: the measures of the exit of the core (``GROUP_MEASURE``: the cell says how many) and
    the ping processes the close of ours starts (``GROUP_PINGS``: the run says how many). The perimeter is then ``ours <= retail + the groups`` and ``ours >= the engine floor + the measures`` (the engine of ours asks A and AAAA once for each endpoint where retail asks once for each origin attribute, ``_engine_floor``), and the column is red both ways: a question beyond them, or a declared group gone
    (``machine_resolver.name_question_findings``). The groups are shown in ``name.questions.declared``; the difference is written as it always was, ``name.questions ours=<reading> retail=<reading>``."""
    column = NAME_QUESTIONS_COLUMN + suffix
    mine, theirs = list(ours_questions or ()), list(retail_questions or ())
    reading = questions_reading if counted else questions_presence_reading
    ours_readings, retail_readings = {column: reading(mine)}, {column: reading(theirs)}
    differences: List[Difference] = []
    problems: List[str] = []
    if not theirs:
        problems.append("the retail run has no question for the name %s in the log of the resolver of its machine (%s is %s): the cell measures nothing of the questions of the name" % (services.GATEWAY_HOST, column, UNMEASURED))
    if not mine:
        differences.append(_unmeasured(column, "a question of ours for the name %s in the log of the resolver of its machine" % services.GATEWAY_HOST))
    if declared is not None:
        ours_readings[column + ".declared"], retail_readings[column + ".declared"] = machine_resolver.declared_text(declared), "none"
    if mine and theirs:
        judged = [] if declared is None else machine_resolver.name_question_judgement(_types_of_questions(mine, counted), _types_of_questions(theirs, counted), declared, counted)
        if declared is not None:
            different = bool(judged)
        elif counted and measures:      # no reading of the tree of ours: the groups are not told apart, and the measures of the exit are the only group the cell knows (``questions_within_the_measures``)
            different = not questions_within_the_measures(mine, theirs, measures)
        else:
            different = ours_readings[column] != retail_readings[column]
        if different and declared is not None and declared.unread and all(excess for excess, _text in judged):      # only an excess, and the tree of ours holds processes of the browser whose command line was not read (a ping process that ended first): not told from a ping that was not counted
            differences.append(_unmeasured(column, "the questions of ours beyond retail and the declared groups (%s) cannot be told from those of %d process%s of the browser whose command line was not read (it ended first)" % (
                "; ".join(text for _excess, text in judged), declared.unread, "" if declared.unread == 1 else "es")))
        elif different:
            differences.append(Difference(column, "%s ours=%s retail=%s" % (column, ours_readings[column], retail_readings[column])))
    return differences, problems, ours_readings, retail_readings


def _types_of_questions(questions: Sequence[Dict[str, Any]], counted: bool) -> Dict[str, int]:
    """``{type: how many}`` of ``questions`` (``counted``), or ``{type: 1}`` for each type that was put."""
    found: Dict[str, int] = {}
    for r in questions:
        kind = str(r.get("type") or "?")
        found[kind] = found.get(kind, 0) + 1 if counted else 1
    return found


def declared_name_questions(ours_runs: Sequence["RunData"], measures: int) -> Optional["machine_resolver.DeclaredNameQuestions"]:
    """The groups of questions of ours for the name of the proxy that retail has no counterpart of (``check_name_questions``): ``measures`` from the cell and the ping processes the trees of the runs of ours had, and the processes of the browser whose command line was not read (``machine_resolver.UNREAD``), summed (``machine_resolver``'s ``processes``). None when a run of ours has no
    reading of its processes: the groups are not told apart there, and the column is then read by the formula of the measures alone (``questions_within_the_measures``; the exact count where the cell has no measure)."""
    counts = [(run.record.get("machine_resolver") or {}).get("processes") for run in ours_runs]
    if not counts or any(not isinstance(found, dict) for found in counts):
        return None
    return machine_resolver.DeclaredNameQuestions(measures, sum(int(found.get(machine_resolver.ROLE_PING, 0)) for found in counts), sum(int(found.get(machine_resolver.UNREAD, 0)) for found in counts))


def record_name_questions(result: "CellResult", ours_runs: Sequence["RunData"], retail_runs: Sequence["RunData"], client: str, suffix: str = "", measures: int = 0) -> None:
    """``check_name_questions`` for the runs of each leg (one run, or the two retail runs of a cell whose second context is on another road: each launches its own browser, and ours asks for both roads in the one), its differences, problems and readings put in ``result``. A run whose log
    could not be read makes its whole leg unread. ``measures``: the measures of the exit the cell makes at the road given by the name of the gateway (``gateway_measures``), the first group of ours that retail has no counterpart of."""
    legs = [[gateway_questions(run, client) for run in runs] for runs in (ours_runs, retail_runs)]
    ours_questions, retail_questions = [None if any(part is None for part in leg) else [r for part in leg for r in part or ()] for leg in legs]
    found, broken, shown_ours, shown_retail = check_name_questions(ours_questions, retail_questions, suffix, counted=all(read_from_the_trap(run) for run in (*ours_runs, *retail_runs)), measures=measures, declared=declared_name_questions(ours_runs, measures))
    result.differences += found
    result.reference_problems += [problem for problem in broken if problem not in result.reference_problems]
    result.readings_ours.update(shown_ours)
    result.readings_retail.update(shown_retail)


def machine_questions(run: "RunData", client: str) -> Optional[List[Dict[str, Any]]]:
    """Every question the resolver of the machine of ``run`` received from its browser, whatever the name (``gateway_questions`` reads only the one of the gateway), read the same way: on Linux the records of the trap of the client of the lab, on Windows those of the lab's DNS
    whose ``client`` is ``client``; None when the log of that resolver could not be read (``RunData.unread``)."""
    if run.trap_log is not None:
        return records_of_the_client(run.trap_log, lab.PROXY_CLIENT)
    if "trap" in run.unread or "dns" in run.unread:
        return None
    return records_of_the_client(run.dns_log, client)


def _arrival(question: Dict[str, Any]) -> Optional[float]:
    """The moment (``time.time()``) the resolver of the machine read ``question`` (``arrived_wall``, written by ``_dualstack_dns``), None where the record has none."""
    at = question.get("arrived_wall")
    return float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else None


def visit_ends(record: Dict[str, Any]) -> List[float]:
    """The moments the visits of the run ended, in the order they ended (``record["visits_ended"]``, ``_dualstack_cells.note_visits_ended``); a row with no number is left out."""
    return [float(row["wall"]) for row in record.get("visits_ended") or () if isinstance(row, dict) and isinstance(row.get("wall"), (int, float)) and not isinstance(row.get("wall"), bool)]


def check_name_questions_flat(questions: Optional[Sequence[Dict[str, Any]]], ends: Sequence[float], counted: bool = True) -> Tuple[List[Difference], Dict[str, str]]:
    """``(the differences, the readings of ours)`` of ``NAME_QUESTIONS_FLAT_CHECK``: ``questions`` are the questions of ours for the name of its proxy (``gateway_questions``; None is a log that could not be read) and ``ends`` the moments its visits ended (``visit_ends``).

    A browser given its proxy by name asks the resolver of its machine for that name once for the endpoint of the proxy, however many contexts it opens and sites it visits: the cache of the connections of Firefox keeps a connection to a proxy for each site (``partitionKey``)
    and each context (``userContextId``), but the NAME of the proxy is one thing and is asked once. A browser that asks it again for each context and each site (the questions of the name of the proxy grew with the contexts and the sites, in the finale 7: one lookup for each key of the cache of
    the host resolver) shows the same questions before the end of its first visit (one context, one site) and before the end of its last (all of them) only if it does not. The two readings are compared, by type (``questions_reading`` on Linux, where the trap sees each question the resolver of
    the machine was asked once; ``questions_presence_reading`` on Windows, where Dnscache sends a question again when its first answer is late and a count is not a reading of the browser). The closing of the browser is not in either: what it asks when it ends comes after the last visit.
    * a log that was not read, fewer than two visits that ended, a visit end that is not a number, a question with no moment, or no question before the end of the first visit (a browser given the name asks it before its first page): not measured, red (``unmeasured``);
    * the two readings differ: a difference of the product with both, ``name.questions.flat first visit=<reading> whole workload=<reading>``."""
    column = NAME_QUESTIONS_FLAT_COLUMN
    if questions is None:
        return [_unmeasured(column, "the log of the resolver of the machine of ours")], {}
    if len(ends) < 2:
        return [_unmeasured(column, "the moments two visits ended (the record of ours has %d)" % len(ends))], {}
    moments = [_arrival(q) for q in questions]
    if any(m is None for m in moments):
        return [_unmeasured(column, "the moment each question of the name arrived (arrived_wall)")], {}
    reading = questions_reading if counted else questions_presence_reading
    first = [q for q, at in zip(questions, moments) if at <= ends[0]]
    whole = [q for q, at in zip(questions, moments) if at <= ends[-1]]
    shown = {NAME_QUESTIONS_FIRST_COLUMN: reading(first), NAME_QUESTIONS_WHOLE_COLUMN: reading(whole)}
    if not first:
        return [_unmeasured(column, "a question of ours for the name %s before the end of its first visit" % services.GATEWAY_HOST)], shown
    if shown[NAME_QUESTIONS_FIRST_COLUMN] != shown[NAME_QUESTIONS_WHOLE_COLUMN]:
        return [Difference(column, "%s first visit=%s whole workload=%s" % (column, shown[NAME_QUESTIONS_FIRST_COLUMN], shown[NAME_QUESTIONS_WHOLE_COLUMN]))], shown
    return [], shown


def closing_questions_reading(questions: Optional[Sequence[Dict[str, Any]]], ends: Sequence[float], counted: bool = True) -> str:
    """What the resolver of the machine was asked after the last visit of the run ended, for every name: ``<name>/<type>:<count>`` in alphabetical order (``<name>/<type>`` where ``counted`` is False: Windows), ``none`` for no question, ``unmeasured`` for a log that was not read, a run
    with no visit end or a question with no moment. It is the close of the browser (and what it launches then: the sender of the telemetry pings looks its server up), shown for ours and for retail the same way, never compared."""
    if questions is None or not ends:
        return UNMEASURED
    moments = [_arrival(q) for q in questions]
    if any(m is None for m in moments):
        return UNMEASURED
    counts: Dict[Tuple[str, str], int] = {}
    for q, at in zip(questions, moments):
        if at > ends[-1]:
            key = (str(q.get("name") or "").strip().rstrip(".").lower(), str(q.get("type") or "?"))
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        return "none"
    return ",".join(("%s/%s:%d" % (name, kind, n)) if counted else "%s/%s" % (name, kind) for (name, kind), n in sorted(counts.items()))


def telemetry_reading(record: Dict[str, Any]) -> str:
    """The telemetry prefs of ``TELEMETRY_PREFS`` as the browser of the run reported them (``build_prefs``): ``<name>=<value>`` in the order of the list, ``unmeasured`` for a pref the record does not have."""
    held = record.get("build_prefs") or {}
    parts = []
    for name in TELEMETRY_PREFS:
        entry = held.get(name)
        value = entry.get("value") if isinstance(entry, dict) and "value" in entry else UNMEASURED
        parts.append("%s=%s" % (name, value))
    return ";".join(parts)


def record_name_questions_flat(cell: Cell, ours: "RunData", retail: "RunData", result: "CellResult") -> None:
    """``NAME_QUESTIONS_FLAT_CHECK`` on the run of ours, and the readings the cell shows beside it for each leg (``NAME_QUESTIONS_CLOSING_COLUMN``, ``NAME_QUESTIONS_TELEMETRY_COLUMN``). The same two readings of the check (the questions before the end of the first visit and before the end of the last,
    ``NAME_QUESTIONS_FIRST_COLUMN`` and ``NAME_QUESTIONS_WHOLE_COLUMN``) are also shown for retail, cut at the moments ITS visits ended (``visit_ends`` of its record): only shown, never compared with ours and never judged (the differences of that call are dropped), ``unmeasured`` where it could not be read."""
    client = machine_client(cell, "windows")
    found, shown = check_name_questions_flat(gateway_questions(ours, client), visit_ends(ours.record), counted=read_from_the_trap(ours))
    result.differences += found
    result.readings_ours.update(shown)
    _, retail_shown = check_name_questions_flat(gateway_questions(retail, client), visit_ends(retail.record), counted=read_from_the_trap(retail))
    for column in (NAME_QUESTIONS_FIRST_COLUMN, NAME_QUESTIONS_WHOLE_COLUMN):
        result.readings_retail[column] = retail_shown.get(column, UNMEASURED)
    for run, readings_of_the_leg in ((ours, result.readings_ours), (retail, result.readings_retail)):
        readings_of_the_leg[NAME_QUESTIONS_CLOSING_COLUMN] = closing_questions_reading(machine_questions(run, client), visit_ends(run.record), counted=read_from_the_trap(run))
        readings_of_the_leg[NAME_QUESTIONS_TELEMETRY_COLUMN] = telemetry_reading(run.record)


CONNECT_FORM_COLUMN = "connect.form"
NAME_FORM, ADDRESS_FORM, NO_CONNECT = "name", "address", "none"


def connect_form_reading(proxy_log: Sequence[Dict[str, Any]], port: int, dests: Sequence[str]) -> Dict[str, str]:
    """What the CONNECTs the double of a road received at ``port`` (the port of the site) name, for each destination of ``dests``: ``name`` when the destination is a name of the zone and a CONNECT names it (``target_kind`` ``name``, the name of ``lab.NAMES``),
    ``address`` when it was reached by an address, ``none`` when no CONNECT to it was seen. Whatever the outcome of the CONNECT: it is what the browser sent.

    WHAT THE RECORDS CAN TELL APART. A name is its own: a CONNECT by name to ``dual.test`` is the site ``dual``. An address is not: ``dual``, ``v4only`` and ``lit4`` lead to the same address of the site (``lab.SITE4``), so a CONNECT to it does not say which of the three
    asked it. The reading is therefore made by what cannot be confused: a destination that is a literal (``lit4``, ``lit6``) reads ``address`` when a CONNECT to an address of the site was received (a literal is never sent as a name); a destination that is a name reads ``name``
    when a CONNECT by its name was received, else ``address`` when a CONNECT to an address of the site was received, else ``none``. A name that was sent both by its name and by an address reads ``name``: the address of the other destinations cannot be told from the address of this one.

    AN ADDRESS IS READ BY ITS TEXT, NOT BY THE KIND OF THE RECORD. Retail Firefox with ``network.proxy.socks5_remote_dns`` true hands the proxy the host of an IP literal as a SOCKS5 domain name (ATYP 3: the text ``198.51.100.65``), which the double records as ``target_kind`` ``name``
    whose target is the address (run 50550104384, cell ``socks5-takes-addresses-form``: retail's CONNECT of the literal was ``target=198.51.100.65 target_kind=name``); ours sends it as an IPv4 address (ATYP 1, ``lit4``). Both are a CONNECT to an address of the site: a record whose target is an address of the site is
    an ``address`` whatever its kind, and a name of the zone is never one (``lab.NAMES`` are host names)."""
    site_addresses = {lab.SITE4, lab.SITE6}
    names = {str(r.get("target") or "").lower().rstrip(".") for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == port and r.get("target_kind") == proxies.KIND_NAME}
    address = any(r.get("command") == "CONNECT" and r.get("port") == port and str(r.get("target") or "").strip("[]") in site_addresses for r in proxy_log)
    found: Dict[str, str] = {}
    for dest in dests:
        if dest in lab.NAMES and lab.NAMES[dest].lower() in names:
            found[dest] = NAME_FORM
        else:
            found[dest] = ADDRESS_FORM if address else NO_CONNECT
    return found


def check_connect_form(cell: "Cell", ours: "RunData", outcome_run: "RunData", ports: "Ports", result: "CellResult") -> None:
    """``connect.form`` (``CONNECT_FORM_CHECK``): for each destination of the workload of the cell (in alphabetical order), whether the CONNECTs to the site that the double of the road received say its NAME or an ADDRESS (``connect_form_reading``), in the leg of ours
    (``ours.proxy_log``) and in the run of retail through the same double (``outcome_run.proxy_log``); only the records of the road of the cell (``proxy`` equal to ``cell.road.name``) at the port of the site (``ports.site``). Each leg is a reading
    ``dual:address,lit4:address,v4only:address`` in the readings of the result. The two readings are the whole comparison: when they differ the difference is ``connect.form ours=<reading of ours> retail=<reading of retail>``, one signature for the cell; when
    they agree there is none. A leg in which a destination has no CONNECT at all is not a reading: that is ``unmeasured`` (a problem of the lab, red and never an agreement), whatever the other leg read."""
    dests = sorted(reads_of(cell.workload))
    found, _problems, shown_ours, shown_retail = compare_connect_form([r for r in ours.proxy_log if r.get("proxy") == cell.road.name], [r for r in outcome_run.proxy_log if r.get("proxy") == cell.road.name], ports.site, dests)
    result.differences += found
    result.readings_ours.update(shown_ours)
    result.readings_retail.update(shown_retail)


def compare_connect_form(ours_log: Sequence[Dict[str, Any]], retail_log: Sequence[Dict[str, Any]], port: int, dests: Sequence[str], suffix: str = "", retail_gap_is_reference: bool = False) -> Tuple[List[Difference], List[str], Dict[str, str], Dict[str, str]]:
    """``(the differences, what is wrong with the reference, the readings of ours, the readings of retail)`` of ``connect.form<suffix>``: ``connect_form_reading`` of the records of each leg (``ours_log``, ``retail_log``: the records of the double of one road) at ``port`` for ``dests``, compared as ``check_connect_form`` says.
    ``suffix`` is ``.ctx:<name>`` for the proxy of a second context on another road. A destination with no CONNECT in the leg of retail is, with ``retail_gap_is_reference``, a problem of the reference (the rule of the class says the same of that run: the cell measures nothing) and no difference; else it is ``unmeasured`` as in ours."""
    column = CONNECT_FORM_COLUMN + suffix
    found: Dict[str, Dict[str, str]] = {}
    shown: Dict[str, Dict[str, str]] = {}
    differences: List[Difference] = []
    problems: List[str] = []
    for leg, log in (("ours", ours_log), ("retail", retail_log)):
        found[leg] = connect_form_reading(log, port, dests)
        shown[leg] = {column: ",".join("%s:%s" % (d, found[leg][d]) for d in dests)}
        missing = [d for d in dests if found[leg][d] == NO_CONNECT]
        if missing and leg == "retail" and retail_gap_is_reference:
            problems.append("the retail run through the road of the context has no CONNECT at the site for %s (%s is %s): the cell measures nothing of the form the page was sent in" % (",".join(missing), column, UNMEASURED))
        elif missing:
            differences.append(Difference(column, "%s %s=%s expected=a CONNECT to each site of the workload (none: %s)" % (column, leg, UNMEASURED, ",".join(missing)), unmeasured=True))
    if not differences and not problems and found["ours"] != found["retail"]:
        differences.append(Difference(column, "%s ours=%s retail=%s" % (column, shown["ours"][column], shown["retail"][column])))
    return differences, problems, shown["ours"], shown["retail"]


CONNECT_START_COLUMN = "connect."
#: The prefix of the columns that the module of a class adds to the readings of a leg (``readings`` of ``_proxy_classes``): ``judge_cell`` keeps them with the readings of a green cell. It is not ``CONNECT_START_COLUMN``, whose columns are the time of the page and are judged.
CLASS_READINGS_COLUMN = "double."
#: The cell whose run of ours is red when no ping process opened a connection to the proxy of the launch (``_dualstack_machine_resolver.ping_road_problem``).
PING_ROAD_CELL = "by-name-socks5-context"

#: The columns of the outcome that ``judge_cell`` shows with the readings, never compared.
SHOWN_WITH_THE_READINGS = (CONNECT_START_COLUMN, NAME_ADDRESS_COLUMN, NAME_QUESTIONS_COLUMN, CLASS_READINGS_COLUMN, machine_resolver.COLUMN)


def build_pref_ms(record: Dict[str, Any], name: str) -> Optional[float]:
    """The pref ``name`` of the build that made ``record``, as the browser itself reported it (``build_prefs``, ``cells.read_pref``), in MILLISECONDS (``H3_IDLE_TIMEOUT_MS_PER_UNIT``); None where the record has none, or not a positive number."""
    entry = (record.get("build_prefs") or {}).get(name)
    value = entry.get("value") if isinstance(entry, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value) * H3_IDLE_TIMEOUT_MS_PER_UNIT


def navigation_connect_start(record: Dict[str, Any], context: str, dest: str) -> Optional[float]:
    """``connectStart`` (ms, Navigation Timing of the document) of the FIRST visit of ``dest`` in ``context``, as the page read it; None where that visit is not in the record, did not load, or the page gave no number."""
    rows = [r for r in record.get("visits") or [] if r.get("context") == context and r.get("dest") == dest and r.get("n") == 1 and r.get("outcome") == cells.OUTCOME_OK]
    navigation = (rows[0].get("timing") or {}).get("navigation") if rows and isinstance(rows[0].get("timing"), dict) else None
    value = navigation.get("connectStart") if isinstance(navigation, dict) else None
    return None if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0 else float(value)


def connect_start_column(prefix: str, dest: str) -> str:
    """The name of the column of the time of the page ``dest``: ``connect.<dest>`` in the default context (``prefix`` empty), ``connect.ctx:<name>/<dest>`` in another (``prefix`` is ``ctx:<name>/``). The ONE place that builds it:
    ``check_connect_start`` names its differences and ``judge_outcome`` its readings with it, and ``time_columns`` lists the names it can give."""
    return "%s%s%s" % (CONNECT_START_COLUMN, prefix, dest)


def connect_start_pages(cell: Cell, dests: Sequence[str]) -> List[Tuple[str, str, str]]:
    """``(context, prefix, dest)`` of every page whose time ``check_connect_start`` reads in ``cell``, whose default context visits ``dests`` (``judge_outcome``): the default context first (prefix empty), then each context of the cell
    (prefix ``ctx:<name>/``), never a destination of ``Cell.unreachable`` (the page is not loaded, it has no time)."""
    return [(context, prefix, dest) for context, prefix, destinations in [(cells.DEFAULT_CONTEXT, "", dests)] + [(c.name, "ctx:%s/" % c.name, c.destinations) for c in cell.contexts]
            for dest in destinations if dest not in cell.unreachable]


@functools.lru_cache(maxsize=None)
def time_columns() -> frozenset:
    """The columns of the time of a page that a cell of the catalogue can produce: ``connect_start_column`` of each page of ``connect_start_pages`` of each cell that has the check ``CONNECT_START_CHECK``."""
    return frozenset(connect_start_column(prefix, dest) for cell in cells_catalogue() if CONNECT_START_CHECK in cell.checks for _, prefix, dest in connect_start_pages(cell, reads_of(cell.workload)))


#: The columns of the deadline of the launch and of the opening of a context (``_dualstack_deadlines.verify_launch_deadline``): ``launch.deadline`` and ``context.deadline.<name>``. Like the columns of the time of a page they are never declared.
LAUNCH_DEADLINE_COLUMN, CONTEXT_DEADLINE_PREFIX = "launch.deadline", "context.deadline."


def is_deadline_column(column: str) -> bool:
    """Whether ``column`` is ``launch.deadline`` or ``context.deadline.<name>``: the deadline of the launch or of the opening of a context, a defect to correct and never a difference to wait for (``is_time_column``)."""
    return column == LAUNCH_DEADLINE_COLUMN or column.startswith(CONTEXT_DEADLINE_PREFIX)


def is_time_column(column: str) -> bool:
    """Whether ``column`` is a column of the time of a page, one of ``time_columns`` (``connect.<dest>``, ``connect.ctx:<name>/<dest>`` of a cell with ``CONNECT_START_CHECK``) or a column of a deadline (``is_deadline_column``: ``launch.deadline``, ``context.deadline.<name>``). Not the other columns that begin with ``connect.``
    (``connect.name``, ``connect.target``, ``connect.allowed``): those are the CONNECT of the proxy, and a difference there can be declared (``request.form``, the form of the request of the page, begins with another word)."""
    return column in time_columns() or is_deadline_column(column)


def check_connect_start(ours: Dict[str, Any], retail: Dict[str, Any], context: str, dest: str, prefix: str = "") -> Tuple[List[Difference], List[str]]:
    """``(the differences, what is wrong with the reference)`` for the page ``dest`` in ``context`` of ours: how long after the start of the navigation the browser began to connect (``connectStart``), against the idle
    timeout of HTTP/3 of ITS OWN BUILD (``H3_IDLE_TIMEOUT_PREF``, read from the browser: ours from ours, retail from retail). A browser that is told there is no UDP road, and takes HTTP/3 first, waits for that timeout before it falls
    back to TCP: the page loads, late, and the time is the only thing a page reads of it. With T the timeout of ours, T' the one of retail, and the page of ours reading ``c``:
      * T and T' differ: red by itself, ``<column> ours=<T> s retail=<T'> s expected=the same idle timeout`` (a site reads it on the wire: the QUIC transport parameter ``max_idle_timeout``);
      * ``c`` >= T: red, ``<column> ours=<c> ms expected=below <T> ms``, the page waited for the HTTP/3 timeout;
      * ``c`` from T/2 to T, or retail through the same proxy in the same job (the meter of the load) reading min(T, T')/2 or more: ``blocked: ...``, red and never green (the load of the machine is not shown to be small, or the time
        is neither a wait nor a quick connect), ``cells.BLOCKED`` as the visits that a guard ended say it;
      * ``c`` < T/2 and the meter below min(T, T')/2, with T = T': green, nothing.
    T or ``c`` not in the record of ours: unmeasured, red (``_unmeasured``); T' or the reading of retail not in the record of retail: a problem of the reference (the meter is broken). NONE of these can be entered in
    tests/gates/dualstack_known_differences.json: each is a defect of the page, not something to wait for (``known_problems`` refuses the entry and ``judge`` does not take it, ``is_time_column``).
    The visit of ours that did not load has no ``c``, and says so by its own column (``load.<dest>``): nothing is said here. The same reading of retail (its first context) is the meter of every context of ours."""
    column = connect_start_column(prefix, dest)
    own = build_pref_ms(ours, H3_IDLE_TIMEOUT_PREF)
    if not any(r.get("context") == context and r.get("dest") == dest and r.get("n") == 1 and r.get("outcome") == cells.OUTCOME_OK for r in ours.get("visits") or []):
        return [], []
    mine = navigation_connect_start(ours, context, dest)
    if own is None:
        return [_unmeasured(column, "the pref %s of the build, read from the browser" % H3_IDLE_TIMEOUT_PREF)], []
    if mine is None:
        return [_unmeasured(column, "the connectStart of the navigation of the page")], []
    seconds = own / H3_IDLE_TIMEOUT_MS_PER_UNIT
    meter, meter_limit = navigation_connect_start(retail, cells.DEFAULT_CONTEXT, dest), build_pref_ms(retail, H3_IDLE_TIMEOUT_PREF)
    found: List[Difference] = []
    if meter_limit is not None and meter_limit != own:
        found.append(Difference(column, "%s ours=%g s retail=%g s expected=the same idle timeout (%s): a site reads it on the wire, in the QUIC transport parameter max_idle_timeout"
                                % (column, seconds, meter_limit / H3_IDLE_TIMEOUT_MS_PER_UNIT, H3_IDLE_TIMEOUT_PREF)))
    if mine >= own:
        return found + [Difference(column, "%s ours=%.0f ms expected=below %.0f ms: the page waited for the HTTP/3 idle timeout of the build (%s = %g s)" % (column, mine, own, H3_IDLE_TIMEOUT_PREF, seconds))], []
    problems: List[str] = []
    retail_loaded = any(r.get("context") == cells.DEFAULT_CONTEXT and r.get("dest") == dest and r.get("n") == 1 and r.get("outcome") == cells.OUTCOME_OK for r in retail.get("visits") or [])
    if retail_loaded and (meter is None or meter_limit is None):      # a retail run that did not load the page is already a problem of the reference (``judge_outcome``)
        problems.append("the retail run through the same proxy did not measure the load of %s (its connectStart is %s, the pref %s of its build is %s): the meter of the load is broken, so the cell proves nothing"
                        % (dest, "missing" if meter is None else "%.0f ms" % meter, H3_IDLE_TIMEOUT_PREF, "missing" if meter_limit is None else "%g s" % (meter_limit / H3_IDLE_TIMEOUT_MS_PER_UNIT)))
    half = min(own, meter_limit if meter_limit is not None else own) / 2
    if mine >= own / 2:
        return found + [Difference(column, "%s ours=%s expected=below %.0f ms (half of the HTTP/3 idle timeout, %s = %g s)" % (
            column, "%s connectStart %.0f ms is between half of the idle timeout and the whole of it: neither a quick connect nor a wait for the timeout" % (cells.BLOCKED, mine), own / 2, H3_IDLE_TIMEOUT_PREF, seconds), unmeasured=True)], problems
    if meter is not None and meter >= half:
        return found + [Difference(column, "%s ours=%s expected=below %.0f ms (half of the smaller idle timeout of the two builds, %s)" % (
            column, "%s retail through the same proxy read %.0f ms, which is half of the smaller idle timeout or more: the load of the machine is not small, so %.0f ms of ours is not shown to be quick" % (cells.BLOCKED, meter, mine),
            half, H3_IDLE_TIMEOUT_PREF), unmeasured=True)], []
    return found, problems


#: The names of the pages of the lab: what the browser looks up to load a destination. Any other name a session asks the DoH for (the STUN server of an ICE lookup) is not a name of the page.
PAGE_NAMES = frozenset(lab.NAMES.values()) | {services.HINT_HOST, services.PRE_HOST}


def _names_asked(log: Sequence[Dict[str, Any]], types: Sequence[str]) -> str:
    """``name:TYPE+TYPE`` for each name of ``log`` with the ``types`` it was asked, the names of the page first, then the others marked ``(not a name of the page)``; ``none`` when no such query."""
    asked: Dict[str, set] = {}
    for r in log:
        if r.get("type") in types:
            asked.setdefault(str(r.get("name")), set()).add(str(r.get("type")))
    ordered = sorted(asked, key=lambda name: (name not in PAGE_NAMES, name))
    return ", ".join("%s%s:%s" % (name, "" if name in PAGE_NAMES else " (not a name of the page)", "+".join(sorted(asked[name]))) for name in ordered) or "none"


def doh_names(doh_log: Sequence[Dict[str, Any]]) -> str:
    """The names the session asked the DoH for with the types of each (``dual.test:A+AAAA, h3hint.test:A+HTTPS``), the names of the page first: the report shows where an AAAA query comes from and whether the HTTPS record of a name was asked at all."""
    return _names_asked(doh_log, DNS_TYPES)


#: The types of the lab's DNS a run is read by: what a browser asks to connect (the address records and the service binding record that can carry address hints). Any other type is counted apart.
DNS_TYPES = ("A", "AAAA", "HTTPS")


def dns_names(dns_log: Sequence[Dict[str, Any]]) -> str:
    """The names a run asked the lab's DNS for with the types of each, in the format of ``doh_names`` (``dual.test:A+AAAA+HTTPS``): the report shows whether an AAAA was asked at all, or an address came from a hint."""
    return _names_asked(dns_log, DNS_TYPES)


def https_rr_readings(log: Sequence[Dict[str, Any]], dests: Sequence[str], tcp: Dict[str, str]) -> Dict[str, str]:
    """``https_rr.<dest>`` for each destination of ``dests`` that has an HTTPS record in the zone: whether the browser asked for the HTTPS record of its name. ``log`` is the lab's DNS where the browser resolves the names
    (ours direct, retail), the DoH of the core where a proxy of any kind carries the session of ours (``resolver_log``). ``yes``: the log has an HTTPS question for the name; ``no``: the name is in the log with A or AAAA and no HTTPS; not measured:
    the name is nowhere in the log although the first visit (``tcp``, the ``tcp.<dest>`` readings of the same side) is ok, a log that lost the run is a failure and never an agreement (as ``with_udp_protocol`` for a protocol not measured)."""
    out: Dict[str, str] = {}
    for dest in (d for d in dests if d in HTTPS_DESTINATIONS):
        mine = [r for r in log if r.get("name") == destination_host(dest)]
        out[HTTPS_COLUMN + dest] = ("yes" if any(r.get("type") == "HTTPS" for r in mine) else "no" if any(r.get("type") in ("A", "AAAA") for r in mine)
                                    else UNMEASURED if str(tcp.get("tcp." + dest, "")).startswith("ok/") else "no")
    return out


def resolver_log(cell: "Cell", run: "RunData", ours: bool) -> List[Dict[str, Any]]:
    """The questions about names of the run the ``https_rr`` columns are read from: the DoH of the core for ours behind ANY proxy road (``proxies.KINDS``: http, https, socks5, socks4), the lab's DNS for ours direct and for every
    retail run. Behind a SOCKS proxy the core resolves; behind an http or an https proxy Juggler sets ALWAYS_TUNNEL_VIA_PROXY on the proxy of the session, so the browser resolves every name itself by the DoH of the core
    through the proxy and the CONNECT names the address (``network/doh/FEATURE.md`` of the series: the proxy resolves nothing of its own): the lab's DNS never sees the names of ours there."""
    return run.doh_log if ours and cell.road is not None and cell.road.kind in proxies.KINDS else run.dns_log


def first_protocol(record: Dict[str, Any], dest: str, context: str = cells.DEFAULT_CONTEXT) -> str:
    """The protocol of the first visit to ``dest`` (``h2``, ``h3``), ``error`` when it failed, not measured when it was not visited: ``protocol.<dest>``, reported and never judged."""
    rows = sorted((r for r in record.get("visits") or [] if r.get("context") == context and r.get("dest") == dest), key=lambda r: r.get("n", 0))
    reading = _tcp_reading(rows)
    return reading.split("/")[2] if reading.startswith("ok/") else reading


def dns_other_types(dns_log: Sequence[Dict[str, Any]]) -> str:
    """How many queries of each type that is not A, AAAA or HTTPS the run put to the lab's DNS (``PTR:2, SOA:1``), or ``none``."""
    counts: Dict[str, int] = {}
    for r in dns_log:
        kind = r.get("type")
        if kind is not None and kind not in DNS_TYPES:
            counts[str(kind)] = counts.get(str(kind), 0) + 1
    return ", ".join("%s:%d" % (kind, counts[kind]) for kind in sorted(counts)) or "none"


def dns_queries(dns_log: Sequence[Dict[str, Any]]) -> List[List[str]]:
    """The ``[name, type]`` pairs of the queries of a run, every type, in the order they first arrived (a pair asked again is not repeated)."""
    seen: List[List[str]] = []
    for r in dns_log:
        if r.get("name") is not None and r.get("type") is not None:
            pair = [str(r["name"]), str(r["type"])]
            if pair not in seen:
                seen.append(pair)
    return seen


def dns_report(dns_log: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """What the report says of the lab's DNS for one run: ``dns.names`` and ``dns.other_types``. Reported, never compared."""
    return {"dns.names": dns_names(dns_log), "dns.other_types": dns_other_types(dns_log)}


def stun_sources(record: Dict[str, Any], stun_log: Sequence[Dict[str, Any]]) -> str:
    """Which ICE server of the page answered each server-reflexive candidate of ``record``, joined with ``|`` in the order of the candidates: ``srflx/<protocol>/<family>/<class><-<vias>``, the ``vias`` being the sorted
    distinct ``via`` (``name``, ``lit4``, ``lit6``) of the records of the STUN whose ``mapped`` is the class of the candidate and whose ``port`` is its port, joined with ``+``; ``<-?`` when no record is such;
    ``none`` when the run has no server-reflexive candidate. Two candidates of the same class and port (the same mapping told twice, by two servers) read the same: every answer that could be theirs is named.
    Reported, never compared: the page cannot read the server of a candidate, only the lab can."""
    tokens: List[str] = []
    for candidate in (record.get("webrtc") or {}).get("candidates") or []:
        if candidate.get("type") != "srflx":
            continue
        vias = sorted({str(r.get("via")) for r in stun_log if r.get("mapped") == candidate.get("address_class") and r.get("port") == candidate.get("port")})
        tokens.append("srflx/%s/%s/%s<-%s" % (candidate.get("protocol"), candidate.get("family") or "-", candidate.get("address_class"), "+".join(vias) or "?"))
    return "|".join(tokens) or "none"


def stun_report(cell: Cell, ours: RunData, references: Dict[str, RunData], skip: Sequence[str] = ()) -> Optional[Dict[str, str]]:
    """``{"ours": ..., "retail": ...}`` of ``stun_sources`` for the cell: ours, and the retail run of the reference of the UDP (that of the families when the cell does not read the slot of the UDP, as ``judge_cell`` does);
    None when the cell has no WebRTC record. Reported, never compared: it enters no reading, no difference and no verdict."""
    if not isinstance(ours.record.get("webrtc"), dict):
        return None
    udp = cell.udp_reference
    run = references.get(cell.ref_family.id) if UDP in skip and cell.ref_family is not None else references.get(udp.id) if udp is not None else None
    return {"ours": stun_sources(ours.record, ours.stun_log), "retail": stun_sources(run.record, run.stun_log) if run is not None else "-"}


def names_with_an_a_record() -> frozenset:
    """The names of the page that have an A record in the zone of the lab (``lab.ZONE_RECORDS`` and ``services.page_zone_records``): the only ones whose address types are judged (``RESOLVED_TYPES``)."""
    zone = {**lab.ZONE_RECORDS, **services.page_zone_records()}
    return frozenset(name for name, records in zone.items() if records.get("A") and name in PAGE_NAMES)


def types_by_name(log: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """``name -> A+AAAA`` (the address types asked, sorted) for each name of the page that has an A record and that ``log`` has a question about; the other names (a STUN name, a name with only an AAAA record) are not here."""
    judged = names_with_an_a_record()
    asked: Dict[str, set] = {}
    for r in log:
        if r.get("name") in judged and r.get("type") in ADDRESS_TYPES:
            asked.setdefault(str(r.get("name")), set()).add(str(r.get("type")))
    return {name: "+".join(sorted(types)) for name, types in asked.items()}


def check_doh(doh_log: Sequence[Dict[str, Any]]) -> Optional[Difference]:
    """Through a SOCKS proxy the browser resolves the names of the PAGE by the lab's DoH, and each name that has an A record is asked for both address types (``RESOLVED_TYPES``), whatever the exit and whatever the
    session declares. Judged name by name: one name that lacks a type is a difference, which a union of all the names would hide (``v6only.test`` carries the AAAA). ``ours`` is the types of the names that fail,
    ``|``-joined when they differ; ``none`` when no such name was asked. The lookups of the ICE servers (a STUN name) are not the page's and are not judged here; ``doh_names`` shows them in the report."""
    asked = types_by_name(doh_log)
    wrong = sorted({types for types in asked.values() if types != RESOLVED_TYPES})
    if asked and not wrong:
        return None
    return Difference("doh.types", "doh.types ours=%s expected=%s" % ("|".join(wrong) or "none", RESOLVED_TYPES))


def check_doh_home(trap_log: Optional[Sequence[Dict[str, Any]]], name: str = DOH_HOST) -> Optional[Difference]:
    """The resolver of the machine of the browser (the trap of the lab, which records every question and refuses it) was never asked the name of the DoH of the session: where the exit has no IPv4 the literal of the
    bootstrap is out of reach, the name goes to the exit (SOCKS5 DOMAINNAME, SOCKS4a, the name of the CONNECT behind an HTTP or an HTTPS proxy) and the proxy resolves it with the DNS of the exit. ``ours`` is the number of
    questions for that name, whatever their type; the answers to Firefox's own connectivity service are not counted (they are other names). A log that was not read (None) is not an agreement: not measured."""
    if trap_log is None:
        return _unmeasured("doh.home", "0")
    asked = [r for r in lab.trap_queries(trap_log)[0] if r.get("name") == name]
    return None if not asked else Difference("doh.home", "doh.home ours=%d expected=0" % len(asked))


def reference_resolution_problems(cell: "Cell", retail: Optional["RunData"]) -> List[str]:
    """On Windows the retail run of a cell whose browser resolves the names itself (a SOCKS road) must ask the address types of ``RESOLVED_TYPES`` too, for the names the cell judges (``doh.types``,
    ``preconnect.dns``): a retail that asks for A only says nothing of ours, so the control is broken. Nothing is read from the retail of Linux: its glibc resolver asks for the types by another rule."""
    if system_name() != "windows" or retail is None or cell.road is None or cell.road.kind not in (proxies.SOCKS4, proxies.SOCKS5) or cell.road.names_only:      # a road that takes names only: the proxy resolves, no lookup of the browser is read
        return []
    problems: List[str] = []
    if "doh" in cell.checks:
        asked = types_by_name(retail.dns_log)
        if not asked or any(types != RESOLVED_TYPES for types in asked.values()):
            problems.append("the retail run of %s asked the lab's DNS for %s and Windows retail asks %s for each name that has an A record: the expectation of doh.types has no retail to stand on"
                            % (cell.id, ", ".join("%s:%s" % pair for pair in sorted(asked.items())) or "no name of the page", RESOLVED_TYPES))
    if "preconnect" in cell.checks and pre_dns_types(retail) != RESOLVED_TYPES:
        problems.append("the retail run of %s asked %s for %s and Windows retail asks %s: the expectation of preconnect.dns has no retail to stand on" % (cell.id, pre_dns_types(retail), services.PRE_HOST, RESOLVED_TYPES))
    return problems


def check_order(ours_proxy_log: Sequence[Dict[str, Any]], site_port: int, retail_site_log: Sequence[Dict[str, Any]]) -> Optional[Difference]:
    """The families ours tried against the site, in the order they first appeared, are those the retail run of the reference tried. Ours: the families of the CONNECT records of the SOCKS5 proxy to the port of the site
    (ATYP 4 is family 6, ATYP 1 is family 4), whatever the outcome: a refused CONNECT left the host all the same. Retail: the families of the ``accept`` records of the site on its port in the record of the site of the
    reference run. The reference of ``context-a`` is ``cli4`` run directly (a user at an exit with only IPv4); the plan of the lab gives ``cli4`` no IPv6 leg (``CLIENTS`` in ``_dualstack_lab.py``), so no IPv6
    attempt leaves the host there and the retail sequence is ``4``. Both empty is not an agreement: it is not measured."""
    family_of_atyp = {proxies.ATYP_V4: 4, proxies.ATYP_V6: 6}

    def first_seen(families: Sequence[Any]) -> List[Any]:
        return list(dict.fromkeys(f for f in families if f in (4, 6)))

    ours = first_seen([family_of_atyp.get(r.get("atyp")) for r in ours_proxy_log if r.get("command") == "CONNECT" and r.get("port") == site_port])
    retail = first_seen([r.get("family") for r in retail_site_log if r.get("service") == "site" and r.get("event") == "accept" and r.get("port") == site_port])
    if not ours or not retail:
        return _unmeasured("order.atyp", ",".join(map(str, retail)) or "the families the retail run tried")
    if ours == retail:
        return None
    return Difference("order.atyp", "order.atyp ours=%s retail=%s" % (",".join(map(str, ours)), ",".join(map(str, retail))))


def check_leak(site_log: Sequence[Dict[str, Any]], home: str) -> Optional[Difference]:
    """No connection or request of the case reached a site from the exit of the home (IPv4 or IPv6): the proxies of context A leave by an exit of their own (``lab.context_proxy_exits``), so a connection
    from the home's exit did not go through them. The record of the sites names each connection when it is accepted, so a connection that sent nothing is counted too."""
    leaked = [r for r in site_log if r.get("service") in ("site", "hint") and r.get("client") == home]
    return None if not leaked else Difference("leak.site", "leak.site ours=%d expected=0" % len(leaked))


GEO_ERROR = "GeoTimezoneError"
#: What the message of the refusal must say (the product's own words, ``invisible_core._geo.refusal_of``): why, what to do, and that the IPv4 echoes failed.
REFUSAL_WORDS = (("ipv6-only host without a proxy is not supported", "that a host with no IPv4 is not supported without a proxy"), ("use a proxy", "to use a proxy"),
                 ("ipv4 echoes asked of this exit failed", "which IPv4 echoes failed"))


def check_refusal(launch: Dict[str, Any], echo_names: Sequence[str]) -> List[Difference]:
    """A direct launch on an exit with no IPv4 is refused with ``GeoTimezoneError`` (kind ``ipv6_only_no_proxy``): the message says an IPv6-only host is not supported without a proxy, to use one, and which
    IPv4 echoes failed (it names at least one of ``echo_names``). A launch that succeeded, or failed for another reason, is a difference."""
    if launch.get("ok"):
        return [Difference("refusal.launch", "refusal.launch ours=launched expected=%s ipv6_only_no_proxy" % GEO_ERROR)]
    error = launch.get("error") or {}
    if error.get("class") != GEO_ERROR:
        return [Difference("refusal.launch", "refusal.launch ours=%s expected=%s ipv6_only_no_proxy" % (error.get("class") or "unknown", GEO_ERROR))]
    message = str(error.get("message") or "").lower()
    out = [Difference("refusal.message", "refusal.message ours=without it expected=%s" % what) for words, what in REFUSAL_WORDS if words not in message]
    if not any(name.lower() in message for name in echo_names):
        out.append(Difference("refusal.message", "refusal.message ours=names no echo expected=the failed IPv4 echoes by name"))
    return out


#: What the message of the refusal behind a proxy must say (the core's words, ``invisible_core._geo._unseen``): that the egress IP could not be discovered through the proxy, and that every endpoint asked was tried
#: (SOCKS4 asks IPv4 echoes only, and none can be reached from an exit with only IPv6).
PROXY_REFUSAL_WORDS = ("could not discover the egress ip through the proxy", "that the egress IP could not be discovered through the proxy")
PROXY_REFUSAL_TRIED = re.compile(r"tried (\d+) of \1 endpoint\(s\)")


def check_proxy_refusal(launch: Dict[str, Any]) -> List[Difference]:
    """A launch behind SOCKS4 on an exit with only IPv6 is refused with ``GeoTimezoneError``: the message says the egress IP could not be discovered through the proxy and that every endpoint asked was tried.
    A launch that succeeded, or failed for another reason, is a difference."""
    if launch.get("ok"):
        return [Difference("refusal.launch", "refusal.launch ours=launched expected=%s" % GEO_ERROR)]
    error = launch.get("error") or {}
    if error.get("class") != GEO_ERROR:
        return [Difference("refusal.launch", "refusal.launch ours=%s expected=%s" % (error.get("class") or "unknown", GEO_ERROR))]
    message = str(error.get("message") or "").lower()
    out = [] if PROXY_REFUSAL_WORDS[0] in message else [Difference("refusal.message", "refusal.message ours=without it expected=%s" % PROXY_REFUSAL_WORDS[1])]
    if not PROXY_REFUSAL_TRIED.search(message):
        out.append(Difference("refusal.message", "refusal.message ours=not every endpoint tried expected=every endpoint asked tried"))
    return out


def _index_of_visit(site_log: Sequence[Dict[str, Any]], visit: int) -> Optional[int]:
    """The place in the record of the first request of the visit ``visit`` (the fence, the real request), None when the record does not hold it: the record is written in the order of the events."""
    for place, r in enumerate(site_log):
        if r.get("event") == "request" and r.get("query") == "?v=%d" % visit:
            return place
    return None


def preconnect_reading(site_log: Sequence[Dict[str, Any]]) -> str:
    """What the site's record says, before the fence, of the name that only a preconnect names (``pre.test``): ``handshake`` (a connection was made and its TLS handshake ended, no request), ``handshake+request``,
    ``given-up`` (a connection was made and named, no other ended its handshake, and the client closed it before the site had ended the handshake), ``request`` or ``none``; unmeasured when the fence request (the last visit
    of the page, made after it was loaded) is not in the record: the record is not yet complete. Only what the record holds before the fence is read: the real request that follows it is not the preconnect."""
    fence = _index_of_visit(site_log, FENCE_VISIT)
    if fence is None:
        return UNMEASURED
    events = {str(r.get("event")) for r in site_log[:fence] if r.get("host") == services.PRE_HOST}
    made = next((name for name in NAMED_BY if name in events), None)
    shown = [name for name in (made, "request" if "request" in events else None) if name]
    return "+".join(shown) or "none"


def retail_preconnect_reading(site_log: Sequence[Dict[str, Any]]) -> str:
    """The reading of retail run directly in the home, as ours is compared with it: a connection it gave up is one it made. The page's HTTP/3 connection can serve ``pre.test`` too (same address, same certificate), so retail
    closes the connection of its preconnect the moment its handshake ends, and whether the site saw that end first is not what retail did (``services.GIVEN_UP``). Ours goes through a proxy, where a connection is never
    joined to another (netwerk/protocol/http/ConnectionEntry.cpp, ``MaybeProcessCoalescingKeys`` returns for ``UsingProxy``): it keeps the one it made, so ours is asked for the handshake that ended (``check_preconnect``)."""
    return preconnect_reading(site_log).replace(services.GIVEN_UP, "handshake")


def plain_scheme(workload: str) -> bool:
    """Whether the preconnect of the workload names ``http://pre.test`` (the plain site) and not ``https://pre.test`` (the site)."""
    return WORKLOADS[workload].get("scheme") == "http"


def pre_accepts(site_log: Sequence[Dict[str, Any]], plain: bool, end: Optional[int] = None) -> List[Dict[str, Any]]:
    """The ``accept`` records of the connections made to ``pre.test`` in ``site_log[:end]`` (the whole record when None). ``plain``: every accept of the plain site, which serves no other name. Otherwise the accepts
    of the site's TCP connections that name ``pre.test`` (anywhere in the record): an accept has no name yet, only the handshake of its connection, or the record that the client gave it up (``NAMED_BY``, same port and ``conn``), does."""
    window = site_log if end is None else site_log[:end]
    if plain:
        return [r for r in window if r.get("service") == "plain" and r.get("event") == "accept"]
    named = {(r.get("port"), r.get("conn")) for r in site_log if r.get("service") == "site" and r.get("event") in NAMED_BY and r.get("transport") == "tcp" and r.get("host") == services.PRE_HOST}
    return [r for r in window if r.get("service") == "site" and r.get("event") == "accept" and (r.get("port"), r.get("conn")) in named]


def accepts_before(site_log: Sequence[Dict[str, Any]], plain: bool, visit: int) -> Optional[List[Dict[str, Any]]]:
    """The accepts of ``pre.test`` the record holds up to the request of ``visit`` (the fence: what the preconnect did; the real request included: what the browser had opened when the request arrived), None when
    the record does not hold that request."""
    place = _index_of_visit(site_log, visit)
    return None if place is None else pre_accepts(site_log, plain, place if visit == FENCE_VISIT else place + 1)


def exit_sources(road: Road) -> Tuple[str, ...]:
    """The addresses a site sees of a connection that left a proxy of ``road``: the WAN legs of the router of the namespace of the proxies (``lab.ROUTERS``)."""
    wan = lab.router("px" if road.where == WHERE_PX else lab.CONTEXT_PROXY)
    return tuple(leg.client for leg in (wan.wan4, wan.wan6) if leg is not None)


def peer_reading(accepts: Sequence[Dict[str, Any]], road: Road, home: str) -> str:
    """Where the connections of ``accepts`` came from: ``none`` (no connection), ``exit`` (every one from the exit of the proxy of ``road``), ``host`` (one from the client ``home`` itself, the machine that runs the
    browser: it did not go through the proxy) or ``other``."""
    if not accepts:
        return "none"
    sources = [str(r.get("source")) for r in accepts]
    exits = {ipaddress.ip_address(a) for a in exit_sources(road)}
    own = {ipaddress.ip_address(a) for a in lab.client(home).seen}

    def address(text: str) -> Optional[Any]:
        try:
            return ipaddress.ip_address(text)
        except ValueError:
            return None

    found = [address(text) for text in sources]
    if all(a is not None and a in exits for a in found):
        return "exit"
    return "host" if any(a is not None and a in own for a in found) else "other"


def proxy_openings(proxy_log: Sequence[Dict[str, Any]], port: int) -> int:
    """The connections the proxy opened towards ``port`` for the browser: each CONNECT (HTTP, HTTPS, SOCKS5, SOCKS4) and each request in absolute form of an HTTP proxy that it carried (outcome ok)."""
    return sum(1 for r in proxy_log if r.get("port") == port and r.get("outcome") == proxies.OK and (r.get("command") == "CONNECT" or r.get("form") == "absolute"))


def pre_openings(proxy_log: Sequence[Dict[str, Any]], site_log: Sequence[Dict[str, Any]], plain: bool, ports: Ports) -> int:
    """The connections the proxy opened for ``pre.test`` in the run. On the plain site's port all of them (no other name is served there). On the site's port the proxy also carried the page and the fence, each one
    connection that the site accepted and did not name ``pre.test``: the openings of ``pre.test`` are the proxy's openings towards that port less the accepts of the site that are not its."""
    if plain:
        return proxy_openings(proxy_log, ports.plain)
    other = sum(1 for r in site_log if r.get("service") == "site" and r.get("event") == "accept" and r.get("transport") == "tcp" and r.get("port") == ports.site) - len(pre_accepts(site_log, False))
    return proxy_openings(proxy_log, ports.site) - other


def pre_dns_types(run: "RunData") -> str:
    """The address types of the questions about ``pre.test`` the run put to a resolver of the lab, from either one it may use (the lab's DNS, which the proxy and retail use, and the DoH of the core, which a browser
    behind a proxy uses): ``A+AAAA``, sorted; unmeasured when no resolver was asked, a log that lost the run is a failure and never an agreement. The HTTPS question is ``pre_https_question``."""
    types = sorted({str(r.get("type")) for r in list(run.dns_log) + list(run.doh_log) if r.get("name") == services.PRE_HOST and r.get("type") in ADDRESS_TYPES})
    return "+".join(types) or UNMEASURED


def https_question_names(host: str, port: int) -> Tuple[str, str]:
    """The two names a browser may ask the HTTPS record of ``host`` for: ``host`` itself (the question of the default port) and ``_<port>._https.<host>`` (RFC 9460 section 9.1: the question of any other port). The port
    is that of the site of the run, never a number written here."""
    return host, "_%d._https.%s" % (port, host)


def pre_https_question(cell: "Cell", run: "RunData", ours: bool, port: int) -> str:
    """Whether the browser asked for the HTTPS record of ``pre.test`` served at ``port`` (``yes``, ``no``), read from the log of the resolver of that side as every ``https_rr.<dest>`` is (``resolver_log``): an HTTPS
    question for either form of the name (``https_question_names``) is a yes; a question for the addresses of ``pre.test`` and none for the HTTPS record is a no; unmeasured when the name is nowhere in that log."""
    log = resolver_log(cell, run, ours)
    asked = https_question_names(services.PRE_HOST, port)
    if any(r.get("name") in asked and r.get("type") == "HTTPS" for r in log):
        return "yes"
    return "no" if any(r.get("name") == services.PRE_HOST and r.get("type") in ADDRESS_TYPES for r in log) else UNMEASURED


def _count(found: Optional[Sequence[Any]]) -> str:
    return UNMEASURED if found is None else str(len(found))


def _same_as_retail(column: str, mine: str, theirs: str) -> Optional[Difference]:
    if mine == UNMEASURED:
        return _unmeasured(column, theirs)
    return None if mine == theirs else Difference(column, "%s ours=%s retail=%s" % (column, mine, theirs))


def check_preconnect(ours: RunData, retail: RunData) -> Optional[Difference]:
    """The connection the page's ``<link rel="preconnect">`` asks for arrives, or not, as it does for retail (the same page, retail direct: ``retail_preconnect_reading``). Ours that gave its connection up is a difference."""
    mine, theirs = preconnect_reading(ours.site_log), retail_preconnect_reading(retail.site_log)
    if mine == UNMEASURED:
        return _unmeasured("preconnect.pre", theirs)
    return None if mine == theirs else Difference("preconnect.pre", "preconnect.pre ours=%s retail=%s" % (mine, theirs))


#: The ``transport`` the record of the site writes for a request that came over HTTP/3 (``_dualstack_services``: ``tcp`` for HTTP/1.1 and HTTP/2).
QUIC_TRANSPORT = "quic"


def real_request_transport(site_log: Sequence[Dict[str, Any]]) -> str:
    """The transport the real request of the preconnect (``REAL_VISIT``) came over, as the record of the site of the run wrote it (``tcp`` or ``QUIC_TRANSPORT``); unmeasured when the record does not hold it."""
    place = _index_of_visit(site_log, REAL_VISIT)
    return UNMEASURED if place is None else str(site_log[place].get("transport") or UNMEASURED)


#: How many connections of ``pre.test`` more than the preconnect made the real request may open and still agree with retail: one. A connection of the preconnect that is not yet idle and reusable on the client when the real
#: request starts is not reused and Firefox opens a second one, a race between the end of the speculative connection and the real request, inside the client. Retail itself reads it both ways (the retail run
#: ``cli4/preconnect-plain``, over TCP, 10 runs of the lab: the connections of ``pre.test`` up to the real request are 1 in 13 observations on Linux and 2 in 1; on Windows 1 in 2 and 2 in 2: runs 50515824618 (Linux),
#: 50517319458 and 50516796991 (Windows) had 2, runs 50511049325 and 50517882857 (Windows) had 1), while the connections accepted before the fence, which is what the preconnect does, are 1 in all 18.
PRECONNECT_RACE = 1


def race_window(base: str) -> Optional[Tuple[int, int]]:
    """The counts of ``pre.test`` connections up to the real request that agree with a reference whose preconnect made ``base``: ``base`` and ``base + PRECONNECT_RACE``; None when ``base`` is not measured."""
    return None if base == UNMEASURED else (int(base), int(base) + PRECONNECT_RACE)


def _window_text(window: Tuple[int, int]) -> str:
    return "%d..%d" % window


def race_reference(cell: "Cell", retail: RunData, plain_retail: Optional[RunData]) -> Tuple[Optional[RunData], bool, Optional["Reference"]]:
    """The run the readings of the preconnect are read against, whether its page is the plain one, and its reference: ``retail`` (r0, the run of ``Cell.ref_family``) where its real request went over TCP; where it
    went over QUIC (a cell towards ``https://pre.test``), ``plain_retail``, the run of ``Cell.ref_plain``."""
    if not plain_scheme(cell.workload) and real_request_transport(retail.site_log) == QUIC_TRANSPORT:
        ref = cell.ref_plain
        return (plain_retail if ref is not None else None), (plain_scheme(ref.workload) if ref is not None else True), ref
    return retail, plain_scheme(cell.workload), cell.ref_family


def preconnect_reference_counts(cell: "Cell", retail: RunData, plain_retail: Optional[RunData]) -> Tuple[str, str]:
    """What the reference of the preconnect measured: the connections of ``pre.test`` accepted before the fence (what its preconnect did, ``base``) and up to the real request (``reuse``); each unmeasured when the run
    is not there or its record lacks the request."""
    run, plain, _unused = race_reference(cell, retail, plain_retail)
    if run is None:
        return UNMEASURED, UNMEASURED
    return _count(accepts_before(run.site_log, plain, FENCE_VISIT)), _count(accepts_before(run.site_log, plain, REAL_VISIT))


def preconnect_reference_problems(cell: "Cell", retail: RunData, plain_retail: Optional[RunData]) -> List[str]:
    """What is wrong with the reference of ``preconnect.reuse`` and ``preconnect.openings``: it did not measure the connections of its preconnect or of its real request, or its real request used a number outside
    the window of the race (``race_window``), which is not what retail does and so no control. A run that was not made is already a problem (``judge_cell``)."""
    run, _unused, ref = race_reference(cell, retail, plain_retail)
    if run is None or ref is None:
        return []
    base, reuse = preconnect_reference_counts(cell, retail, plain_retail)
    window = race_window(base)
    if window is None or reuse == UNMEASURED:
        return ["the retail reading preconnect.reuse was not measured (the retail run %s)" % ref.id]
    if not window[0] <= int(reuse) <= window[1]:
        return ["the retail run %s made %s connections of %s before the fence and its real request counted %s up to it: outside %s, so the reading of the race of the real request has no retail to stand on"
                % (ref.id, base, services.PRE_HOST, reuse, _window_text(window))]
    return []


def read_in_the_race_window(column: str, mine: str, base: str, reuse: str, word: str, why: str = "") -> Optional[Difference]:
    """``column`` (``preconnect.reuse`` or ``preconnect.openings``) of ours, ``mine`` connections, against the window of the race of the reference (``race_window(base)``): green inside it, red outside, written as
    ``<column> ours=<mine> <word>=<n>..<n+1>``. Ours not measured is not measured; a reference that did not measure what the window stands on (``base``) or its real request (``reuse``) is read as before,
    ``<word>=unmeasured``, a failure and never an agreement."""
    window = race_window(base)
    if mine == UNMEASURED:
        return Difference(column, "%s ours=%s %s=%s, not measured%s" % (column, mine, word, base, why), unmeasured=True) if why else _unmeasured(column, base)
    if window is None or reuse == UNMEASURED:
        return Difference(column, "%s ours=%s %s=%s, not measured%s" % (column, mine, word, UNMEASURED, why), unmeasured=True) if why else Difference(column, "%s ours=%s %s=%s" % (column, mine, word, UNMEASURED))
    return None if window[0] <= int(mine) <= window[1] else Difference(column, "%s ours=%s %s=%s%s" % (column, mine, word, _window_text(window), why))


def plain_reference_readings(cell: "Cell", plain_retail: Optional[RunData], reused: str, opened: str) -> List[Optional[Difference]]:
    """``preconnect.reuse`` and ``preconnect.openings`` of a cell towards ``https://pre.test`` whose retail run sent the real request over QUIC. There the real request of retail used no TCP connection of
    ``pre.test``: what its record counts up to that request is the connection of the preconnect and, when it started, the TCP connection HTTP/3 keeps in reserve when QUIC is not ready in time (Firefox 159:
    network.http.http3.backup_timer_delay, StaticPrefList.yaml:17111-17113; nsHttpTransaction.cpp:3881-3885 and 4060-4099), one or two from run to run of the same lab (2 in run 49982872018, 1 in run
    49986541761). The fact the two readings stand for, the real request using the connection the preconnect made, is read where retail's real request goes over TCP: the retail run of the plain preconnect of
    the same network (``Cell.ref_plain``), so both are read against its window (``read_in_the_race_window``: its connections before the fence, and one more). A plain reference that was not made or whose record lacks the real request is not measured: a failure, never an agreement."""
    ref = cell.ref_plain
    named = ref.id if ref is not None else "of the plain preconnect (the cell has none)"
    family = cell.ref_family.id if cell.ref_family is not None else "of the families"
    why = " (read against the retail run %s: the real request of the retail run %s went over QUIC)" % (named, family)
    base = reuse = UNMEASURED
    if ref is not None and plain_retail is not None:
        base, reuse = (_count(accepts_before(plain_retail.site_log, plain_scheme(ref.workload), visit)) for visit in (FENCE_VISIT, REAL_VISIT))
    return [read_in_the_race_window(column, mine, base, reuse, word, why) for column, mine, word in (("preconnect.reuse", reused, "retail"), ("preconnect.openings", opened, "expected"))]


def check_preconnect_readings(cell: "Cell", ours: RunData, retail: RunData, ports: Ports, skip: Sequence[str] = (), plain_retail: Optional[RunData] = None) -> List[Difference]:
    """What the page's preconnect did, in ours and in retail run directly (r0), read from the record of the site (and of the plain site), the proxy and the resolver:
    ``preconnect.pre`` (https only: the connection ahead of the fence is named ``pre.test`` by its handshake), ``preconnect.accepts`` (the connections of ``pre.test`` accepted before the fence: as many as r0's),
    ``preconnect.peer`` (every connection of ``pre.test`` came from the exit of the proxy of the cell, never from the machine of the browser; not judged where the system cannot read it), ``preconnect.reuse`` (the
    connections of ``pre.test`` accepted up to the real request: as many as r0's preconnect made, ``n``, or one more, ``n..n+1``: the real request does not open more than one connection of its own, as the race inside the client between
    the end of the speculative connection and the real request makes retail itself open one in some runs, 1 of 14 observations of retail ``cli4/preconnect-plain`` on Linux and 2 of 4 on Windows (runs 50515824618, 50517319458,
    50516796991 with 2 and 50511049325, 50517882857 with 1), where ``n`` is 1 in all 18; the limit that remains: the window does not see a difference of FREQUENCY, ours that always opens 2 connections where retail opens 2 once in fourteen on Linux or 2 in 4 on Windows is green, not measured), ``preconnect.openings`` (the proxy opened as many connections for ``pre.test`` as that window: ``n..n+1``, no CONNECT, or SOCKS opening, in addition), ``preconnect.dns`` (the address types of the questions asked about ``pre.test``: ``RESOLVED_TYPES`` where the browser resolves (a SOCKS road), r0's where the proxy does; on a road that takes names only the proxy resolves and r0 is the run of the home line of that road (``Cell.ref_family``), which resolves with the system resolver, never the run through the proxy) and ``https_rr.pre`` (whether the browser asked for its HTTPS record: r0's, where the slot
    ``RESOLVER`` is judged, as for every ``https_rr.<dest>``). A reading not measured (the record lacks the fence or the real request) is not
    measured, a failure and never an agreement. In a cell towards ``https://pre.test`` whose r0 sent the real request over QUIC (read from r0's record of the site, ``real_request_transport``),
    ``preconnect.reuse`` and ``preconnect.openings`` are read against ``plain_retail``, the run of ``Cell.ref_plain`` (``plain_reference_readings``); over TCP, against r0."""
    plain = plain_scheme(cell.workload)
    out: List[Optional[Difference]] = [] if plain else [check_preconnect(ours, retail)]
    before_ours, before_retail = accepts_before(ours.site_log, plain, FENCE_VISIT), accepts_before(retail.site_log, plain, FENCE_VISIT)
    out.append(_same_as_retail("preconnect.accepts", _count(before_ours), _count(before_retail)))
    reused_ours, reused_retail = accepts_before(ours.site_log, plain, REAL_VISIT), accepts_before(retail.site_log, plain, REAL_VISIT)
    if PEER not in skip and cell.road is not None:
        if reused_ours is None:
            out.append(_unmeasured(PEER_COLUMN, "exit"))
        else:
            peer = peer_reading(reused_ours, cell.road, cell.net)
            out.append(None if peer in ("exit", "none") else Difference(PEER_COLUMN, "%s ours=%s expected=exit" % (PEER_COLUMN, peer)))
    opened = UNMEASURED if reused_ours is None else str(pre_openings(ours.proxy_log, ours.site_log, plain, ports))
    if not plain and real_request_transport(retail.site_log) == QUIC_TRANSPORT:
        out += plain_reference_readings(cell, plain_retail, _count(reused_ours), opened)
    else:
        base_retail = _count(before_retail)
        out.append(read_in_the_race_window("preconnect.reuse", _count(reused_ours), base_retail, _count(reused_retail), "retail"))
        out.append(read_in_the_race_window("preconnect.openings", opened, base_retail, _count(reused_retail), "expected"))
    if cell.road is not None and cell.road.kind in (proxies.SOCKS4, proxies.SOCKS5) and not cell.road.names_only:      # the browser resolves: it asks the types of ``RESOLVED_TYPES`` whatever the exit (the retail of Linux is not what it is read against)
        asked = pre_dns_types(ours)
        out.append(_unmeasured("preconnect.dns", RESOLVED_TYPES) if asked == UNMEASURED else None if asked == RESOLVED_TYPES else Difference("preconnect.dns", "preconnect.dns ours=%s expected=%s" % (asked, RESOLVED_TYPES)))
    else:      # an HTTP or an HTTPS proxy resolves the name: what the lab's DNS is asked is retail's
        out.append(_same_as_retail("preconnect.dns", pre_dns_types(ours), pre_dns_types(retail)))
    if RESOLVER not in skip:
        port = ports.plain if plain else ports.site      # the port the page asks pre.test at: the plain site's, or the site's
        out.append(_same_as_retail(PRE_HTTPS_COLUMN, pre_https_question(cell, ours, True, port), pre_https_question(cell, retail, False, port)))
    return [d for d in out if d is not None]


def authority_records(run: RunData) -> List[Dict[str, Any]]:
    """What an HTTP/2 proxy recorded of each CONNECT it was sent: the raw ``:authority`` as it arrived, the outcome and the status it answered (the diagnosis D<n>)."""
    return [{"authority": r.get("authority"), "outcome": r.get("outcome"), "status": r.get("status"), "target_kind": r.get("target_kind")} for r in run.proxy_log if r.get("form") == "h2"]


H2_COLUMN = "h2.authority"
BRACKETED, UNBRACKETED, NAME_FORM, OTHER_FORM = "bracketed", "unbracketed", "name", "other"


def _authority_form(raw: Any, address: str, port: int) -> Optional[str]:
    """``bracketed`` for ``[address]:port``, ``unbracketed`` for ``address:port``, None when ``raw`` is not an authority of ``address`` at ``port`` in either form."""
    suffix = ":%d" % port
    if not isinstance(raw, str) or not raw.endswith(suffix):
        return None
    host = raw[:-len(suffix)]
    bracketed = host.startswith("[") and host.endswith("]")
    try:
        found = ipaddress.ip_address(host[1:-1] if bracketed else host)
    except ValueError:
        return None
    return (BRACKETED if bracketed else UNBRACKETED) if found == ipaddress.ip_address(address) else None


def h2_resolved_address(destination: str) -> str:
    """The IPv6 address the browser reaches ``destination`` at: the literal itself, or the AAAA record of the lab's zone for the name."""
    if destination == "lit6":
        return lab.SITE6
    return lab.ZONE_RECORDS[lab.NAMES[destination]]["AAAA"][0]


def h2_authority_readings(proxy_log: Sequence[Dict[str, Any]], site_port: int) -> Dict[str, str]:
    """The form of the raw ``:authority`` the HTTP/2 proxy recorded for each destination of ``H2_DESTINATIONS``, read from its CONNECTs to the site's port in the order they arrived (the visits are made in the
    order of ``H2_DESTINATIONS``): ``bracketed``, ``unbracketed``, ``name`` (the name of the destination instead of an address), ``other`` (an authority at that port that is neither), or unmeasured.
    The literal takes the first record that holds an address; the name takes a record that holds its own name, or else the second record that holds an address."""
    name = lab.NAMES["v6only"]
    forms: List[str] = []
    for raw in (r.get("authority") for r in proxy_log if r.get("form") == "h2"):
        if not isinstance(raw, str) or not raw.endswith(":%d" % site_port):
            continue
        forms.append(_authority_form(raw, h2_resolved_address("lit6"), site_port) or (NAME_FORM if raw == "%s:%d" % (name, site_port) else OTHER_FORM))
    addresses = [f for f in forms if f in (BRACKETED, UNBRACKETED)]
    others = OTHER_FORM if OTHER_FORM in forms else UNMEASURED
    lit6 = addresses[0] if addresses else others
    v6only = NAME_FORM if NAME_FORM in forms else addresses[1] if len(addresses) > 1 else others
    return {"lit6": lit6, "v6only": v6only}


def h2_expected_form(destination: str, engine: Optional[int] = None) -> str:
    """The form the raw ``:authority`` of ours is expected in for ``destination`` at ``engine`` (the one the installed core is sealed to when None, ``engine_number``). The name that resolves only to IPv6 is the address
    the browser resolved through the proxy: ``bracketed`` at every engine. The IPv6 literal of the site is an origin the browser does not replace: before ``ENGINE_WITH_MOZILLA_AUTHORITY`` it is expected ``bracketed``; from it
    on it is ``unbracketed``, the origin as Mozilla's expression builds it (Firefox 159 Http2StreamTunnel.cpp:309-312, ``GetOrigin() + ":" + port``; engine source commit 0510a2bbec, StealthConnectTarget.cpp,
    ``StealthConnectAuthorityOf``), the same as retail."""
    if destination == "lit6" and (engine_number() if engine is None else engine) >= ENGINE_WITH_MOZILLA_AUTHORITY:
        return UNBRACKETED
    return BRACKETED


def check_h2_authority(proxy_log: Sequence[Dict[str, Any]], site_port: int, engine: Optional[int] = None) -> List[Difference]:
    """For each destination of ``H2_DESTINATIONS`` the raw ``:authority`` of the CONNECT inside HTTP/2 that ours sent is in the form ``h2_expected_form`` gives at ``engine``: the IP-literal form with brackets,
    ``[address]:port`` (RFC 3986 section 3.2.2), the address being the one the browser resolved (the name that resolves only to IPv6 at every engine, the literal of the site before ``ENGINE_WITH_MOZILLA_AUTHORITY``),
    and the origin unchanged, ``address:port`` as retail writes it, for the literal from that engine on. The proxy records the value as it arrived and never corrects it. A value that was not recorded is
    unmeasured (red), never an agreement. Only the run of ours is read: retail's is reported, never judged."""
    out: List[Difference] = []
    for destination, reading in h2_authority_readings(proxy_log, site_port).items():
        column = "%s.%s" % (H2_COLUMN, destination)
        expected = h2_expected_form(destination, engine)
        if reading == UNMEASURED:
            out.append(_unmeasured(column, expected))
        elif reading != expected:
            out.append(Difference(column, "%s ours=%s expected=%s" % (column, reading, expected)))
    return out


def judge_diagnosis(diagnosis: ProxyDiagnosis, ours: RunData, ports: Ports) -> CellResult:
    """The differences of ours in a proxy diagnosis against what the RFC says (``check_h2_authority``). There is no retail argument: the run of retail is reported by the report and never reaches the verdict."""
    result = CellResult(diagnosis.id, [])
    launch = ours.record.get("launch") or {}
    if not launch.get("ok"):
        result.differences.append(Difference("launch", "launch ours=failed:%s expected=ok" % ((launch.get("error") or {}).get("class") or "unknown")))
        return result
    result.differences += check_h2_authority(ours.proxy_log, ports.site)
    result.readings_ours = {"%s.%s" % (H2_COLUMN, d): reading for d, reading in h2_authority_readings(ours.proxy_log, ports.site).items()}
    return result


CONNECT_COLUMN = "connect.target"
TARGET_LITERAL, TARGET_NAME = "literal", "name"


def connect_target_reading(proxy_log: Sequence[Dict[str, Any]], site_port: int) -> str:
    """What the HTTP proxy recorded as the target of the CONNECTs to the site's port (the page's and the preconnect's: the engine decides once for both): ``name`` if any CONNECT carried a name (the proxy
    resolves it and chooses the family), ``literal`` if every one carried an address (the browser resolved it), unmeasured when the proxy recorded none."""
    kinds = {r.get("target_kind") for r in proxy_log if r.get("form") == "connect" and r.get("command") == "CONNECT" and r.get("port") == site_port}
    if proxies.KIND_NAME in kinds:
        return TARGET_NAME
    if kinds & {proxies.KIND_LIT4, proxies.KIND_LIT6}:
        return TARGET_LITERAL
    return UNMEASURED


def check_connect_target(proxy_log: Sequence[Dict[str, Any]], site_port: int) -> Optional[Difference]:
    """The CONNECT the HTTP proxy was sent for the connection ahead of a request names an address (the one the browser resolved), not the name of the site. Absent is unmeasured (red)."""
    reading = connect_target_reading(proxy_log, site_port)
    if reading == TARGET_LITERAL:
        return None
    if reading == UNMEASURED:
        return _unmeasured(CONNECT_COLUMN, TARGET_LITERAL)
    return Difference(CONNECT_COLUMN, "%s ours=%s expected=%s" % (CONNECT_COLUMN, reading, TARGET_LITERAL))


REQUEST_FORM_COLUMN, CONNECT_ALLOWED_COLUMN = "request.form", "connect.allowed"
#: What the page of an http:// address that went through a CONNECT the proxy refused with 403 shows: the error page ``proxyConnectFailure`` (``NS_ERROR_PROXY_FORBIDDEN``, netwerk/protocol/http/nsHttp.cpp:866-872 maps the
#: status 403 to it; 405 is ``NS_ERROR_PROXY_METHOD_NOT_ALLOWED``, 404, 400 and 500 are ``NS_ERROR_UNKNOWN_HOST``), or the name of the error when the navigation has no page.
PROXY_FORBIDDEN_OUTCOMES = ("error:proxyConnectFailure", "error:NS_ERROR_PROXY_FORBIDDEN")
#: What the page shows when that 403 has no body. The channel fails with NS_ERROR_PROXY_FORBIDDEN, and the loader of the document turns an error status with no content into NS_ERROR_NET_EMPTY_RESPONSE
#: (Firefox 159: uriloader/base/nsURILoader.cpp:121-152) unless browser.http.blank_page_with_error_response.enabled is true (false on desktop: modules/libpref/init/StaticPrefList.yaml:1810-1816). Measured on
#: stock 159 behind the lab's proxy with the tunnel forced: the 403 with no body showed the page httpErrorPage with the error 0x804B0024 (run s19), the same 403 with a body proxyConnectFailure (run s20).
#: The outcome of a visit is the code of the error page the tab shows (``cells.read_visit``), as retail reads it, so the empty response is ``httpErrorPage`` (0x804B0024 is the name NS_ERROR_NET_EMPTY_RESPONSE
#: of the failure, ``error_name`` of the row, not the code of the page).
EMPTY_RESPONSE_OUTCOMES = ("error:httpErrorPage",)


def refused_connect_outcomes() -> Tuple[Tuple[str, ...], str]:
    """``(the outcomes, their name in a signature)`` the page of a CONNECT the lab's proxy refused with 403 is expected to fail with, by the rule of Mozilla on the refusal the proxy actually writes: its body is
    ``proxies.REFUSAL_BODY``, the bytes ``Proxy._status`` sends. With a body ``PROXY_FORBIDDEN_OUTCOMES``; with none ``EMPTY_RESPONSE_OUTCOMES``."""
    return (PROXY_FORBIDDEN_OUTCOMES, "proxy-forbidden") if proxies.REFUSAL_BODY else (EMPTY_RESPONSE_OUTCOMES, "empty-response")


def request_form_reading(proxy_log: Sequence[Dict[str, Any]], port: int, hosts: Optional[Collection[str]] = None) -> str:
    """What the proxy's record holds of the requests that came to it for ``port``, the port of the page: the form of each (``absolute``: ``GET http://host/path``, which needs no tunnel; ``connect``: the tunnel), with its outcome after a ``/`` when it is
    not ``ok`` (``connect/connect_port_not_allowed``), the distinct ones sorted and joined with ``+``. ``hosts``, when given, are the targets the page is reached by (the name, and the addresses of the site a browser that resolves the name itself sends instead; case,
    the final dot and the brackets of an IPv6 literal do not count): the requests to another host at that port (the core's own tunnel to an echo, the portal check of the browser) are not read. ``UNMEASURED`` where the record holds no row for that port (and those hosts): a record that is empty,
    or that has not the request, never an agreement."""
    wanted = None if hosts is None else {str(h).strip("[]").lower().rstrip(".") for h in hosts}
    seen = sorted({"%s%s" % (r.get("form"), "" if r.get("outcome") == proxies.OK else "/%s" % r.get("outcome")) for r in proxy_log
                   if r.get("port") == port and isinstance(r.get("form"), str) and (wanted is None or str(r.get("target") or "").strip("[]").lower().rstrip(".") in wanted)})
    return "+".join(seen) if seen else UNMEASURED


def check_absolute_form(ours: RunData, retail: Optional[RunData], ports: Ports, port: Optional[int] = None, hosts: Optional[Collection[str]] = None) -> List[Difference]:
    """The http:// page behind an HTTP proxy that serves a CONNECT to 443 and to the port of the https site only (``Road.ssl_ports_only``): the form of the request that came to the proxy for the port of the page (the plain echo's, ``ports.echo``)
    is the one of retail through the same road (``Cell.ref_outcome``, ``request_form_reading`` of each record). Retail sends an http:// request to an HTTP proxy in absolute form, which needs no tunnel and which the proxy serves; a tunnel of ours is
    refused by the road and shows as ``connect/connect_port_not_allowed`` against retail's ``absolute``. Two forms that differ are a difference with both; a form that one record does not hold is not measured (red), never an agreement. The twin CONNECT to
    port 80 that the core sends at its measurement of the exit is the core's and goes to port 80, not to ``ports.echo``, so it is not read here. ``port`` and ``hosts`` name another page (``page_of``: the page on port 80, which a proxy that accepts the tunnel
    to port 80 is sent as a tunnel by ours and in absolute form by retail): the port, and the targets it is reached by."""
    mine = request_form_reading(ours.proxy_log, ports.echo if port is None else port, hosts)
    theirs = request_form_reading(retail.proxy_log if retail is not None else [], ports.echo if port is None else port, hosts)
    signature = "%s ours=%s retail=%s" % (REQUEST_FORM_COLUMN, mine, theirs)
    if UNMEASURED in (mine, theirs):
        return [Difference(REQUEST_FORM_COLUMN, signature, unmeasured=True)]
    return [] if mine == theirs else [Difference(REQUEST_FORM_COLUMN, signature)]


REQUEST_SITE_COLUMN = "request.site"
#: The headers of the request the site reads the value of, and whose place in the order it compares (``check_site_request``): the ones a proxy that carries a request in the absolute form decides about (``Connection`` and the ``Proxy-*`` lines, ``Via``) and the two
#: the browser sends that a rewrite may move or drop (``Host``, ``Accept-Encoding``). The value of each is the same from one run to the next (the browser writes ``Host``, ``Accept-Encoding`` and ``Connection`` the same way every time), unlike a ``User-Agent`` or a ``Priority``.
SITE_REQUEST_HEADERS = ("Host", "Accept-Encoding", "Connection", "Proxy-Connection", "Proxy-Authorization", "Via")
ABSENT_HEADER = "-"


def page_targets() -> Tuple[str, ...]:
    """The targets a proxy is sent the request of the dual page by: its name, and the two addresses of the site (a browser that resolves the name itself tunnels to the address it chose)."""
    return (lab.destination_host("dual"), lab.SITE4, lab.SITE6)


def page_of(cell: "Cell", ports: "Ports") -> Tuple[int, Optional[Collection[str]]]:
    """``(the port, the targets)`` the request of the http:// page of ``cell`` comes to the proxy by (``check_absolute_form``): the port of the lab's plain echo and every target for the workload ``plain``; port 80 and the name of the dual site, or the
    addresses of the site (a browser that resolves the name itself tunnels to the address it chose), for the workload ``plain-80``."""
    if WORKLOADS[cell.workload].get("page_port") is None:
        return ports.echo, None
    return WORKLOADS[cell.workload]["page_port"], page_targets()


def site_request_of(site_log: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The first request of the page on port 80 (``services.PAGE_80_SERVICE``) for ``services.FAMILY_PATH`` in the slice of a run's site log, as the page wrote it (``line`` and ``headers``), or None: a log with no such record, or one whose record has no ``line``
    and ``headers`` (a server that does not write them), is no reading."""
    for record in site_log:
        if record.get("service") == services.PAGE_80_SERVICE and record.get("event") == "request" and record.get("path") == services.FAMILY_PATH and isinstance(record.get("line"), str) and isinstance(record.get("headers"), list):
            return record
    return None


def site_request_reading(record: Dict[str, Any]) -> Dict[str, Any]:
    """What a leg's request read at the site, for the comparison: ``line`` (the request line as written), ``order`` (the names of ``SITE_REQUEST_HEADERS`` the request has, in the order they arrived, as written) and ``values`` (the value of each of those names, by the
    name in lower case; a name the request has not is ``ABSENT_HEADER``)."""
    wanted = {name.lower() for name in SITE_REQUEST_HEADERS}
    pairs = [(str(name), str(value)) for name, value in record["headers"] if str(name).lower() in wanted]
    values = {name.lower(): ABSENT_HEADER for name in SITE_REQUEST_HEADERS}
    for name, value in reversed(pairs):      # a header written twice reads as its first line
        values[name.lower()] = value
    return {"line": str(record["line"]), "order": [name for name, _value in pairs], "values": values}


def site_request_text(reading: Dict[str, Any]) -> str:
    """A reading of the request at the site, in a line, for the report: the request line, the order of the headers it follows, and their values."""
    return "%s; order:%s; %s" % (reading["line"], ">".join(reading["order"]), "; ".join("%s:%s" % (name, reading["values"][name.lower()]) for name in SITE_REQUEST_HEADERS))


def check_site_request(ours: RunData, retail: Optional[RunData]) -> List[Difference]:
    """What the site (the page on port 80) read of the request of ours, against what it read of the request of retail through the same road (``Cell.ref_outcome``). Each reading is the request line, the order of the headers of ``SITE_REQUEST_HEADERS`` the request has and
    their values (``site_request_reading``). A reading that is the same in the two legs is nothing; the parts that differ, and only those, are the signature, ``request.site ours=<parts of ours> retail=<parts of retail>``, a part being ``line:<the request line>``, ``order:<the names,
    joined with >>`` or ``<name>:<value>`` (``-`` for a header the request has not), the parts in this order and joined with ``;``. A leg whose record the site did not write is not measured (red, never an agreement). stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    """
    mine = site_request_of(ours.site_log)
    theirs = site_request_of(retail.site_log if retail is not None else [])
    if mine is None or theirs is None:
        return [Difference(REQUEST_SITE_COLUMN, "%s ours=%s retail=%s" % (REQUEST_SITE_COLUMN, UNMEASURED if mine is None else mine["line"], UNMEASURED if theirs is None else theirs["line"]), unmeasured=True)]
    a, b = site_request_reading(mine), site_request_reading(theirs)
    parts_ours: List[str] = []
    parts_retail: List[str] = []
    if a["line"] != b["line"]:
        parts_ours.append("line:%s" % a["line"])
        parts_retail.append("line:%s" % b["line"])
    in_a, in_b = {n.lower() for n in a["order"]}, {n.lower() for n in b["order"]}
    if [n.lower() for n in a["order"] if n.lower() in in_b] != [n.lower() for n in b["order"] if n.lower() in in_a]:      # the order of the names both requests have: a header only one has is a difference of its value
        parts_ours.append("order:%s" % ">".join(a["order"]))
        parts_retail.append("order:%s" % ">".join(b["order"]))
    for name in SITE_REQUEST_HEADERS:
        if a["values"][name.lower()] != b["values"][name.lower()]:
            parts_ours.append("%s:%s" % (name, a["values"][name.lower()]))
            parts_retail.append("%s:%s" % (name, b["values"][name.lower()]))
    if not parts_ours:
        return []
    return [Difference(REQUEST_SITE_COLUMN, "%s ours=%s retail=%s" % (REQUEST_SITE_COLUMN, ";".join(parts_ours), ";".join(parts_retail)))]


def check_connect_allowed(proxy_log: Sequence[Dict[str, Any]], site_port: int) -> Optional[Difference]:
    """The control of the cell of the refused CONNECT: the https page behind the same proxy goes through a CONNECT to the port of the site, and the proxy served it (no CONNECT of it was refused)."""
    connects = [r for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == site_port]
    if not connects:
        return _unmeasured(CONNECT_ALLOWED_COLUMN, "ok")
    if all(r.get("outcome") == proxies.OK for r in connects):
        return None
    return Difference(CONNECT_ALLOWED_COLUMN, "%s ours=%s expected=ok" % (CONNECT_ALLOWED_COLUMN, sorted({str(r.get("outcome")) for r in connects} - {proxies.OK})[0]))


CONNECT_REFUSED_PAGE_COLUMN, CONNECT_REFUSED_PROXY_COLUMN = "connect.refused.page", "connect.refused.proxy"
#: What ``request_form_reading`` writes for the CONNECT of the page that the proxy of ``Road.ssl_443_only`` refused.
REFUSED_CONNECT_FORM = "connect/%s" % proxies.PORT_NOT_ALLOWED


def visit_outcome(record: Dict[str, Any], dest: str) -> str:
    """The outcome string of the first visit of ``dest`` in the default context of a record (``ok``, ``error:<name>``), ``UNMEASURED`` where the record holds none."""
    rows = sorted((r for r in record.get("visits") or [] if r.get("context") == cells.DEFAULT_CONTEXT and r.get("dest") == dest), key=lambda r: r.get("n", 0))
    outcome = rows[0].get("outcome") if rows else None
    return outcome if isinstance(outcome, str) and outcome else UNMEASURED


def check_connect_refused(ours: RunData, retail: Optional[RunData], ports: Ports, dest: str = "dual") -> List[Difference]:
    """The https page behind the HTTP proxy that refuses the CONNECT to its port (``Road.ssl_443_only``), read in the records of ours and of retail through the same road (``Cell.ref_outcome``), in two columns:

    * ``connect.refused.page``: the outcome of the page of each is one of the errors Mozilla gives the refusal the lab's proxy writes (``refused_connect_outcomes``: the 403 with no body is an empty response, with a body the error of the 403) and the two
      are the same. An outcome outside them, or two that differ, is a difference with both and the name of the rule;
    * ``connect.refused.proxy``: the proxy's record of each holds the CONNECT to the port of the page, refused (``connect/connect_port_not_allowed``, ``request_form_reading``): the page asked for the tunnel and was refused, it did not reach the site some other way.

    A reading that one of the records does not hold (no visit, no row for the port, or a retail run that was not made) is not measured (red), never an agreement."""
    expected, rule = refused_connect_outcomes()
    mine, theirs = visit_outcome(ours.record, dest), visit_outcome(retail.record, dest) if retail is not None else UNMEASURED
    page = "%s ours=%s retail=%s expected=%s" % (CONNECT_REFUSED_PAGE_COLUMN, mine, theirs, rule)
    found: List[Difference] = []
    if UNMEASURED in (mine, theirs):
        found.append(Difference(CONNECT_REFUSED_PAGE_COLUMN, page, unmeasured=True))
    elif mine != theirs or mine not in expected:
        found.append(Difference(CONNECT_REFUSED_PAGE_COLUMN, page))
    form_mine = request_form_reading(ours.proxy_log, ports.site)
    form_theirs = request_form_reading(retail.proxy_log, ports.site) if retail is not None else UNMEASURED
    proxy = "%s ours=%s retail=%s expected=%s" % (CONNECT_REFUSED_PROXY_COLUMN, form_mine, form_theirs, REFUSED_CONNECT_FORM)
    if UNMEASURED in (form_mine, form_theirs):
        found.append(Difference(CONNECT_REFUSED_PROXY_COLUMN, proxy, unmeasured=True))
    elif form_mine != REFUSED_CONNECT_FORM or form_theirs != REFUSED_CONNECT_FORM:
        found.append(Difference(CONNECT_REFUSED_PROXY_COLUMN, proxy))
    return found


def check_navigation_error(cell: Cell, ours: RunData, retail: Optional[RunData], result: CellResult) -> None:
    """``navigation.error.<dest>`` (``NAVIGATION_ERROR_CHECK``) for each destination of ``Cell.unreachable``: the outcome of the first visit of the destination in ours and in retail through the same double (``visit_outcome``), both ``EXPECTED_NAVIGATION_ERROR``
    (``error:dnsNotFound``, the error page of Mozilla for a CONNECT answered 0x04: see ``NAVIGATION_ERROR_CHECK``). The cell declares no difference: it is red when ours reads another error than retail (the difference ``navigation.error.<dest> ours=<error> retail=<error>
    expected=<error>``, a finding about ours), red as unmeasured when a leg holds no visit of the destination, and a lab error (``result.reference_problems``) when retail does not read the error Mozilla's code gives (the double did not make it). Both readings are shown in
    ``result.readings_ours`` and ``result.readings_retail``."""
    for dest in cell.unreachable:
        column = NAVIGATION_ERROR_COLUMN + dest
        mine = visit_outcome(ours.record, dest)
        theirs = visit_outcome(retail.record, dest) if retail is not None else UNMEASURED
        result.readings_ours[column], result.readings_retail[column] = mine, theirs
        text = "%s ours=%s retail=%s expected=%s" % (column, mine, theirs, EXPECTED_NAVIGATION_ERROR)
        if UNMEASURED in (mine, theirs):
            result.differences.append(Difference(column, text, unmeasured=True))
        elif theirs != EXPECTED_NAVIGATION_ERROR:
            result.reference_problems.append("the retail run through the same proxy read %s for %s, not %s: the double did not make the error Mozilla's code gives a CONNECT answered 0x04, so the cell proves nothing" % (theirs, dest, EXPECTED_NAVIGATION_ERROR))
        elif mine != theirs:
            result.differences.append(Difference(column, text))


def address_seen(label: str, family: int) -> str:
    """The address a server of the lab sees of the client ``label`` over ``family`` (its router's exit when the router translates IPv4)."""
    home = lab.client(label)
    seen = home.seen
    if family == 4 and home.v4 is not None:
        return seen[0]
    if family == 6 and home.v6 is not None:
        return seen[-1]
    raise ValueError("client %s has no IPv%d address" % (label, family))


def proxy_exit_address(family: int) -> str:
    """The address the sites see of a connection that left a proxy of ``ds-px`` over ``family``."""
    leg = lab.router("px").wan4 if family == 4 else lab.router("px").wan6
    assert leg is not None
    return leg.client


def check_zone(ours: Dict[str, Any], reference: Reference, zone_of: Callable[[str], Optional[str]]) -> List[Difference]:
    """The zone ours declares is the zone the GeoIP of the lab gives the address a server of the lab sees of a browser on the network of ``reference`` over the family its condition declares (``declared_family``: on cli46 the IPv6
    exit, as the AAAA answer arrives first; the IPv4 exit where the network holds the AAAA back), never the family retail won: a race lost by retail changes no zone. The language is the first of the languages."""
    out: List[Difference] = []
    family = declared_family(reference)
    session = ours.get("session") if isinstance(ours.get("session"), dict) else {}
    zone = session.get("timezone")
    expected = zone_of(address_seen(reference.net, family)) if family in (4, 6) else None
    if expected is None or zone in (None, UNMEASURED):
        out.append(_unmeasured("zone.timezone", str(expected)))
    elif zone != expected:
        out.append(Difference("zone.timezone", "zone.timezone ours=%s expected=%s" % (zone, expected)))
    languages = session.get("languages")
    language = session.get("language")
    if not isinstance(languages, list) or not languages or language in (None, UNMEASURED):
        out.append(_unmeasured("zone.language", "the first of navigator.languages"))
    elif language != languages[0]:
        out.append(Difference("zone.language", "zone.language ours=%s expected=%s" % (language, languages[0])))
    return out


def context_exit_family(road: Road, arrived: Any) -> Optional[int]:
    """The family of the exit of the proxy of a context: the one of its road when the road has one family (the lab fixes it, whatever the visit did), else the family the visit arrived by (None when it
    did not arrive: nothing is known)."""
    if road.policy in (proxies.V4, proxies.V6):
        return 4 if road.policy == proxies.V4 else 6
    return arrived if arrived in (4, 6) else None


def check_context_zone(extra: Dict[str, Any], zone_of: Callable[[str], Optional[str]], road: Road) -> Optional[Difference]:
    """The zone of a context with a proxy of its own (``road``) is the zone the GeoIP gives the exit of that proxy. The exit is read from the road, not from the visit of the context: that visit can fail (a
    name behind an exit that has only IPv6) and the zone of the session is still the context's."""
    family = context_exit_family(road, extra.get("family"))
    zone = extra.get("timezone")
    expected = zone_of(proxy_exit_address(family)) if family in (4, 6) else None
    if expected is None or zone in (None, UNMEASURED):
        return _unmeasured("zone.context", str(expected))
    return None if zone == expected else Difference("zone.context", "zone.context ours=%s expected=%s" % (zone, expected))


def zone_reader(mmdb: Path) -> Callable[[str], Optional[str]]:
    """``address -> IANA zone`` from the GeoIP database the core is given, None for an address it has no record for."""
    def lookup(address: str) -> Optional[str]:
        import maxminddb

        with maxminddb.open_database(str(mmdb)) as reader:
            found = reader.get(address)
        zone = ((found or {}).get("location") or {}).get("time_zone")
        return str(zone) if zone else None

    return lookup


# ---------------------------------------------------------------------------------------------------------------------------------------------- one cell


#: The order a network that holds nothing is declared to answer in, for a run whose client has both families and whose browser has IPv6: "the AAAA answer arrives first". The lab's DNS sends the A answer of a name of ``HE_DESTINATIONS``
#: only after it has sent the AAAA answer of the same name to the same client (``_dualstack_latency.write_network(..., aaaa_first=True)``), so the family of the first connection to the name is the lab's, never the winner of a race
#: between two answers that the machine orders (the DNS client of Windows sends the A and the AAAA of one lookup apart by a time of its own, ``_dualstack_latency``). The same network holds the negative answer to the HTTPS
#: question of such a name that has no HTTPS record until the site has accepted a connection of the same client over either family, so the resolution delay of Happy Eyeballs starts from the A and AAAA answers and never from
#: the HTTPS one (``_dualstack_latency``, with the condition measured on Windows and the limit that remains).
#: Behind a road the lab declares no family and this condition does not apply: there the DoH of the lab alone sends the AAAA first (``Cell.doh_aaaa_first``).
AAAA_FIRST = "the AAAA answer arrives first"
#: The pref that turns IPv6 off in the browser: it asks no AAAA, so the A of a name has no AAAA to follow.
IPV6_OFF_PREF = "network.dns.disableIPv6"


def ipv6_off_in_the_browser(prefs: Sequence[Tuple[str, Any]], declaration: Optional[str] = None) -> bool:
    """Whether the browser of a run has IPv6 turned off: the pref ``IPV6_OFF_PREF`` is true, or the declaration of the machine (``declaration_text``, ``v4=<address>;v6=<0|1>``) says ``v6=0``. A browser with IPv6 off asks the A of a
    name and never its AAAA."""
    if any(name == IPV6_OFF_PREF and value is True for name, value in prefs):
        return True
    return declaration is not None and "v6=0" in declaration.split(";")


def sync_reference_ids() -> frozenset:
    """The ids of the references of the cells that are ``Cell.sync`` (the question of HTTP/3 by the families, a race between the families that no order may remove), derived from the catalogue. A reference is shared between the cells that
    name it by id, so what a reference declares depends on it alone: ``test_dualstack_matrix_verdict`` is red for a reference of such a cell that a cell that is not sync uses too."""
    return _sync_reference_ids(CELL_MODULES)


@functools.lru_cache(maxsize=None)
def _sync_reference_ids(modules: Tuple[str, ...]) -> frozenset:
    return frozenset(ref.id for cell in cells_catalogue() if cell.sync for ref in cell.references)


def aaaa_first(net: str, held: Optional[str], road: Optional[Road], *, contexts: Sequence[Context] = (), ipv6_off: bool = False, sync: bool = False) -> bool:
    """Whether the network of a run is declared with the condition ``AAAA_FIRST``: nothing is held (``held`` None), the browser resolves the names itself (no ``road``, and none in its ``contexts``: the resolver of the fake proxies asks the A and
    then the AAAA one after the other, so the A would wait for its guard), its client has both families (the A of a client with one family has no AAAA to follow), its browser has IPv6 (``ipv6_off`` False: it asks no AAAA) and the
    run is not a race on purpose (``sync``). The one function ``Cell.aaaa_first`` and ``Reference.aaaa_first`` call, and the one ``declared_family`` takes the order from."""
    families = lab.client(net).families
    return held is None and road is None and not any(c.road is not None for c in contexts) and 4 in families and 6 in families and not ipv6_off and not sync


def https_after_addresses(net: str, road: Optional[Road], *, contexts: Sequence[Context] = (), ipv6_off: bool = False, holds_https: bool, happy_eyeballs: bool) -> bool:
    """Whether the network of a run holds the HTTPS record of a name until its A and AAAA questions arrived: the browser resolves the names itself, asks both families (a client with both, IPv6 on), has Happy Eyeballs on and keeps its
    wait for the preferred address (``holds_https``), which the HTTPS answer alone would start. A run that is a race on purpose (``sync``) is one of these: the race is between the families, not with the HTTPS answer."""
    families = lab.client(net).families
    return road is None and not any(c.road is not None for c in contexts) and 4 in families and 6 in families and not ipv6_off and holds_https and happy_eyeballs


def https_after_answers(net: str, held: Optional[str], road: Optional[Road], *, contexts: Sequence[Context] = (), ipv6_off: bool = False, happy_eyeballs: bool) -> Tuple[str, ...]:
    """The address types whose answers the network of a run sends before the HTTPS record of a name (() for none): where nothing is held, the browser resolves the names itself and has Happy Eyeballs on, one type per family of the client.
    Without it the first connection to a name with a hint comes from the hint or from the address answer by the order the answers happen to reach the lab, in one browser and not in the other. ``ipv6_off`` is the pref alone
    (``ipv6_off_in_the_browser`` of the prefs, never of the declaration): a browser declared with no IPv6 still asks the AAAA, one with the pref does not. A held network has no such order: its held answer waits for a connection that may wait for the HTTPS record."""
    if held is not None or road is not None or any(c.road is not None for c in contexts) or not happy_eyeballs:
        return ()
    families = lab.client(net).families
    return tuple(qtype for family, qtype in ((4, heorder.HELD_A), (6, heorder.HELD_AAAA)) if family in families and not (family == 6 and ipv6_off))


def doh_order_problems(ours: RunData) -> List[str]:
    """The lab errors of the DoH of ours on the names of ``HE_DESTINATIONS``: an A it was to send after its AAAA (``Cell.doh_aaaa_first``) that the guard let go (``order_guard_expired``) is a lab BLOCKED, said as ``heorder.blocked_problems`` says it."""
    out: List[str] = []
    for host in (destination_host(d) for d in HE_DESTINATIONS):
        expired = next((r for r in ours.doh_log if r.get("name") == host and r.get("type") == heorder.HELD_A and r.get("order_guard_expired")), None)
        if expired is not None:
            out += ["lab error, no finding about ours: %s" % p for p in heorder.blocked_problems("ours", host, {heorder.HELD_A: expired}, "the DoH of the lab")]
    return out


def declared_family(reference: Reference) -> Optional[int]:
    """The family the first connection to a name of ``HE_DESTINATIONS`` is declared to have in the network of ``reference``, from its condition and from nothing the run did: the only family of the client (``lab.client(net).families``);
    with both, IPv4 where the browser has IPv6 off (it asks no AAAA), IPv4 where the network holds the AAAA back (``held`` ``AAAA``) and IPv6 where it holds the A back or declares the AAAA first (``AAAA_FIRST``). None for a run through a proxy (the family is the proxy's, not a network's)
    or for an order that is not declared. A reference that does not read it is a lab error (``family_by_the_condition``); ours is read against it, whatever retail won."""
    if reference.road is not None:
        return None
    families = lab.client(reference.net).families
    if 6 not in families:
        return 4 if 4 in families else None
    if 4 not in families:
        return 6
    if ipv6_off_in_the_browser(reference.prefs):
        return 4
    if reference.held == heorder.HELD_AAAA:
        return 6 if reference.tls_after_ipv6 else 4
    return 6 if reference.held == heorder.HELD_A or reference.aaaa_first else None


def condition_text(reference: Reference) -> str:
    """The condition of the network of ``reference`` in words, as the lab error says it."""
    tls = ", and the TLS of the IPv4 connection until IPv6 completed its own" if reference.tls_after_ipv6 else ""
    held = "the lab holds the %s answer back%s" % (reference.held, tls) if reference.held is not None else ("nothing is held, %s" % AAAA_FIRST if reference.aaaa_first else "nothing is held")
    if reference.held is None:
        held += tls
    if reference.https_first:
        held += ", and the HTTPS record of a name goes out before its addresses"
    return "network %s with the families %s, %s" % (reference.net, "+".join(str(f) for f in lab.client(reference.net).families), held)


def dns_answers_text(dns_log: Sequence[Dict[str, Any]], host: str) -> str:
    """What the lab's DNS did with the questions of ``host`` in a run, from its records: for each type, when it arrived (``arrived_wall``, from the first question of the name), how long the answer took and how long the lab held it."""
    records = {kind: next((r for r in dns_log if r.get("name") == host and r.get("type") == kind), None) for kind in heorder.HELD_TYPES}
    origin = min((float(r["arrived_wall"]) for r in records.values() if r is not None and isinstance(r.get("arrived_wall"), (int, float))), default=None)
    parts = []
    for kind, record in records.items():
        if record is None:
            parts.append("%s not asked" % kind)
            continue
        took = heorder.answered_after(record)
        at = "at +%.0f ms" % ((float(record["arrived_wall"]) - origin) * 1000.0) if origin is not None and isinstance(record.get("arrived_wall"), (int, float)) else "at an unknown time"
        held = "" if "held" not in record else ", held %.0f ms" % (float(record["held"]) * 1000.0)
        parts.append("%s asked %s, %s%s" % (kind, at, "never answered" if took is None else "answered after %.0f ms" % (took * 1000.0), held))
    for record in dns_log:      # the HTTPS question of the name (either form of it) is held by the lab too (``_dualstack_latency``), and what released it (the accept of a connection of the client, or the guard) is what a lab that blocked a run is told by
        if record.get("type") != heorder.HTTPS_TYPE or heorder.https_owner(str(record.get("name", ""))) != host:
            continue
        took = heorder.answered_after(record)
        at = "at +%.0f ms" % ((float(record["arrived_wall"]) - origin) * 1000.0) if origin is not None and isinstance(record.get("arrived_wall"), (int, float)) else "at an unknown time"
        held = "" if "held" not in record else ", held %.0f ms" % (float(record["held"]) * 1000.0)
        parts.append("%s asked %s, %s%s, released_on %s" % (heorder.HTTPS_TYPE, at, "never answered" if took is None else "answered after %.0f ms" % (took * 1000.0), held, record.get("released_on", "not said")))
    return "; ".join(parts)


def family_by_the_condition(reference: Optional[Reference], family_run: RunData, family_ref: Dict[str, str], judged: Callable[[str], bool] = lambda column: True) -> Tuple[Dict[str, str], List[str]]:
    """``(the readings of the reference of the families as the condition of its network declares them, the problems of the reference)``. Ours is read against the family the condition declares for a name of ``HE_DESTINATIONS``
    (``declared_family`` of ``reference``: ``ok/<declared>/<protocol>``, the protocol the one retail read), never against the family retail won, which is a race of its own when the lab's order is not what its machine does. A reading
    of retail on another family is a problem of the REFERENCE, ``lab error: retail was outside the conditions of the lab``, with the answers of the lab's DNS for the name, the family it won and the one declared: never a difference of ours.
    A reading that is not ``ok`` (an error, not measured) and a cell that judges no family of the first visit (``without_the_race``, the cells of the HTTP/3 question) are left as they are. A family declared by the ORDER (``AAAA_FIRST``) is checked in the lab's DNS log of the retail run (``_dualstack_heorder.aaaa_sent_first``: the A answer went out after the AAAA answer): a run whose log does not say it is a lab error of its own, ``the lab did not keep the order the network declared``, not ``retail was outside the conditions``, and the reading of retail is no difference of ours either way. Every column is judged against the reference
    it is read from: ``judged`` says which columns of ``family_ref`` are read from ``reference`` and ``family_run`` is its run (the ``tcp.<dest>`` of a context that reads its own road is read from the home line of that road, not from the
    reference of the cell)."""
    declared = declared_family(reference) if reference is not None else None
    if declared is None:
        return family_ref, []
    out = dict(family_ref)
    problems: List[str] = []
    for column, value in family_ref.items():
        bare = column.rpartition("/")[2]
        dest = bare[len("tcp."):]
        parts = value.split("/")
        if not judged(column) or not bare.startswith("tcp.") or dest not in HE_DESTINATIONS or parts[0] != "ok" or len(parts) < 2 or parts[1] == str(declared):
            continue
        host = destination_host(dest)
        out[column] = "/".join([parts[0], str(declared)] + parts[2:])
        if reference.aaaa_first and not heorder.aaaa_sent_first(family_run.dns_log, host):      # the family is declared by the ORDER of the answers: the run is read for what it did, not for the condition it was given
            problem = ("lab error: the lab did not keep the order the network declared for the retail run %s: it read %s over IPv%s, the network says %s and the lab's DNS log does not say that its A answer for %s went out after its AAAA answer (%s); the lab's DNS for %s: %s"
                       % (reference.id, bare, parts[1], AAAA_FIRST, host, condition_text(reference), host, dns_answers_text(family_run.dns_log, host)))
        else:
            problem = ("lab error: retail was outside the conditions of the lab: the retail run %s read %s over IPv%s and the lab declared IPv%d for it (%s); the lab's DNS for %s: %s"
                       % (reference.id, bare, parts[1], declared, condition_text(reference), host, dns_answers_text(family_run.dns_log, host)))
        if problem not in problems:
            problems.append(problem)
    return out, problems


def he_control(cell: Cell, ours: RunData, family_run: Optional[RunData]) -> Tuple[List[str], Dict[str, str], Dict[str, str]]:
    """``(problems, readings of ours, readings of retail)`` of the control column of a cell: each direct run that was observed (``RunData.mozlog``) is judged by ``_dualstack_heorder.control`` with the network of its
    own (``Cell.held`` for ours, ``Reference.held`` for retail). ``he.control`` reads ``ok``, ``not observed`` (a run that is not direct, or was not logged) or the number of problems, which are listed in ``problems``."""
    problems: List[str] = []
    readings: Tuple[Dict[str, str], Dict[str, str]] = ({}, {})
    if cell.executor != EXECUTOR_CELLS:
        return problems, readings[0], readings[1]
    hosts = he_hosts(cell.workload)
    reference = cell.ref_family
    sides = (("ours", ours, cell.road, cell.held, cell.prefs, cell.aaaa_first, holds_https(cell), cell.tls_after_ipv6, cell.https_first),
             ("retail", family_run, reference.road if reference is not None else None, reference.held if reference is not None else None, reference.prefs if reference is not None else (),
              reference.aaaa_first if reference is not None else False, reference is not None and holds_https(reference), reference is not None and reference.tls_after_ipv6,
              reference is not None and reference.https_first))
    found_by_side: Dict[str, List[str]] = {}
    sourced: Dict[str, Dict[str, Optional[str]]] = {}
    attempted: Dict[str, List[heorder.Attempt]] = {}
    for side, run, road, held, prefs, order, https_held, tls_held, https_first in sides:
        if run is not None and road is not None and tls_held:
            # Behind a road only a held handshake that no IPv6 one released is a problem: whether the browser opens its IPv4 connection at all is its own race, not the lab's condition.
            problems += ["he.control %s" % p for p in heorder.tls_hold_problems(side, destination_host("dual"), run.site_log) if ": blocked: " in p]
        if run is None or run.mozlog is None or road is not None or not hosts:
            continue
        attempts = heorder.read_files(run.mozlog) if run.mozlog else []
        found_by_side[side] = heorder.control(side, held, hosts, run.dns_log, run.mozlog, attempts, happy_eyeballs=heorder.happy_eyeballs_on(prefs), dns_path=run.dns_path, aaaa_first=order, holds_https=https_held, https_first=https_first)
        if tls_held:
            found_by_side[side] += [p for host in hosts for p in heorder.tls_hold_problems(side, host, run.site_log)]
        sourced[side] = heorder.sources(hosts, run.dns_log, run.mozlog, attempts, held)
        attempted[side] = attempts
    if len(sourced) == 2:      # each browser was given the network the lab says; was it given the same facts: the source of the first address is the one of retail
        found_by_side["ours"] += ["ours %s" % p for p in heorder.same_source_as_retail(hosts, sourced["ours"], sourced["retail"])]
        if cell.https_first:
            found_by_side["ours"] += ["ours %s" % p for p in heorder.same_choice_as_retail(hosts, attempted["ours"], attempted["retail"])]
    for side, found in found_by_side.items():
        (readings[0] if side == "ours" else readings[1])["he.control"] = "ok" if not found else "red (%d)" % len(found)
        problems += ["he.control %s" % p for p in found]
    return problems, readings[0], readings[1]



def he_control_problems(results: Sequence[CellResult]) -> List[str]:
    """The problems of ``he.control`` in the results of the cells, each with its cell: a run that was not given the network the lab says (or whose Happy Eyeballs was not measured) is a broken control, the same as a retail run that did not launch."""
    return ["%s: %s" % (result.cell, problem) for result in results for problem in result.reference_problems if problem.startswith("he.control ")]


#: Whether the names column is read by the verdict: ``names_control_problems`` (the runs that have a Firefox log, and the diagnostic runs that must have one) and the structure of the closed lab (``_dualstack_structure``).
#: ON since the lab of Windows is closed: its rule of the name-resolution policy sends every name ("." of ``_dualstack_lab.WindowsLab._nrpt``) to the lab's DNS, as the ``resolv.conf`` of each namespace does on Linux.
#: ``test_the_names_a_browser_resolves_are_the_labs_own.py`` says it is on, and goes with the constant.
NAMES_CONTROL_ON = True


def names_asked_outside_the_zone(asked: Iterable[str], zone: Iterable[str]) -> List[str]:
    """The names, sorted, that the lab's DNS or its trap were asked and that the zone does not have: the lab refused them, so nothing left the lab. A report field (``names_asked_outside_the_zone``), never red: a browser
    asks for names the lab does not know (measured: 21 to 37 in a part on Linux) and a refused name is not a leak. ``asked`` is the names of both logs of the session."""
    return lab_names.outside_the_zone(asked, zone)


def core_refused_runs() -> List[str]:
    """The names of the runs whose cell DECLARES that the core refuses the launch (``ours-<cell id>`` as ``run_name`` writes it): the direct cells whose expected outcome is ``refusal`` (``direct-cli6``, a launch on an
    exit that has IPv6 and no IPv4). It is a declared difference from retail, which starts on that network (the retail run of the same cell, ``retail-cli6_standard``, is the control that IPv6 works there: ``control_problems``,
    ``tcp.lit6`` and ``tcp.dual`` must be ``ok/6`` on ``cli6``): the core refuses it by decision page-15 of the core, ``docs/decisions/page-15-the-network-of-the-machine-is-declared-by-the-core.md`` (the machine a
    session declares always has an IPv4 adapter; commits d4b0422, 61bc6c4 and 3175254 of the core). The same run of the matrix measures both sides, the refusal of ours on
    ``direct-cli6`` and retail on ``cli6``: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared. The run is judged against that outcome by ``_dualstack_names.declared_refusal_control``: it has no Firefox log and is not a run observed by the names column."""
    return [run_name("ours-" + cell.id) for cell in cells_catalogue() if cell.refusal and cell.road is None]


def names_control_problems(runs: Dict[str, RunData], known: Iterable[str], diagnostic: Optional[Dict[str, bool]] = None) -> List[str]:
    """``names.control`` for each run in ``runs`` (a run id to its ``RunData``): the names its Firefox log shows resolved that the lab never answered (``_dualstack_names.control``). ``known`` is every name the
    lab answered during the whole session: its DNS log, its trap's log and its zone (a cache of the DNS client of Windows keeps a name from reaching the lab's DNS a second time). A run that was not observed
    (``RunData.mozlog`` None) is not judged, except a run of ``diagnostic`` (a run id to whether its log must hold the lines of ``nsHostResolver``: ``_dualstack_mozlog.required_logs``, only in a diagnostic run): it must
    have a log, and one that was to log the resolver and has no line of it is red as well. A run of a cell that declares the refusal of the core (``core_refused_runs``) is judged by that refusal and has no log to read; the same refusal anywhere else is red. Never a known difference: a name that leaves the lab is a lab that is not closed. Empty while ``NAMES_CONTROL_ON`` is off."""
    if not NAMES_CONTROL_ON:
        return []
    names = sorted(set(known))
    required = diagnostic or {}
    refused = set(core_refused_runs())
    found: List[str] = []
    for run_id, run in sorted(runs.items()):
        if run_id in refused:      # the cell declares the refusal of the core: no browser is born, so there is no log to read; the refusal is the outcome judged
            found += ["names.control %s" % problem for problem in lab_names.declared_refusal_control(run_id, run.record, run.mozlog)]
            continue
        undeclared = lab_names.undeclared_refusal_control(run_id, run.record)      # the same refusal in a cell that does not declare it
        found += ["names.control %s" % problem for problem in (undeclared or lab_names.control(run_id, run.mozlog, names))]
    for run_id in sorted(required):
        log = runs[run_id].mozlog if run_id in runs else []      # a run this part did not make is not required
        if log is None or required[run_id]:
            found += ["names.control %s" % problem for problem in lab_names.resolver_log_problem(run_id, log)]
    return found


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


#: The reading of ``request.form`` that the entry of the page of ``http`` at port 80 declares (``tests/gates/dualstack_known_differences.json``, cell ``connect-port-80-http-page``): ours in a tunnel, retail in the absolute form.
CONNECT_FOR_ABSOLUTE_SIGNATURE = "request.form ours=connect retail=absolute"
def connect_for_absolute_is_declared(cell: Cell, system: Optional[str] = None) -> bool:
    """Whether the questions of ``cell`` to the resolver of the machine are read with the HTTPS record of its destination asked by retail only (``machine_resolver.NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT``): the cell is a page of ``http`` at port 80
    of the classes that accept a CONNECT to port 80 (``_proxy_class_port_80.PAGE_CELL_ID`` and ``_proxy_class_rewrites_headers.CELL_ID``, and no other cell), on either system (the cell reads the same row on Linux and on Windows: the HTTPS record that retail asks and ours does not, run 50727996117, windows.3), and the file of exceptions holds, for that cell and that system, the entry
    ``CONNECT_FOR_ABSOLUTE_SIGNATURE``: the question is not asked because the page goes in a tunnel, and the entry that says it does is the one the rule is tied to (its why and its closes, and the test that measures it), so with the entry gone the destination is judged as any other
    and a question that retail asks and ours does not is a row again."""
    import _proxy_class_port_80
    import _proxy_class_rewrites_headers

    cell_id = getattr(cell, "id", None)      # a stand-in of a test for the cell has no id: it is no cell of the catalogue
    if cell_id not in (_proxy_class_port_80.PAGE_CELL_ID, _proxy_class_rewrites_headers.CELL_ID):      # the two pages of ``http`` at port 80 that the file of exceptions declares in a tunnel (``request.form ours=connect retail=absolute``), behind the plain proxy and behind the proxy that rewrites the headers: the same channel, the same ``UsingConnect`` (nsHttpChannel.cpp:8334-8344)
        return False
    return any(entry.get("cell") == cell_id and entry.get("signature") == CONNECT_FOR_ABSOLUTE_SIGNATURE and entry_applies(entry, system=system) for entry in read_known().get("differences", []))


def machine_expectation(cell: Cell, ports: Ports, system: Optional[str] = None) -> "machine_resolver.Expectation":
    """What the cell tells the judgement of ``machine.questions`` (``_dualstack_machine_resolver.check``), read from the cell and from its roads, never written by hand: the NAMES of the destinations its load reads (what its workload visits and reads, what its
    contexts visit, the name of the STUN when a page of the cell gathers with it; an address literal is no name), and, for each host NAME with which a road of the cell gives its proxy to the browser and to the core (``_road_json``: the road given by name, whatever the lab
    calls it), how many measures of the exit are made at a proxy given by it: one at the launch (``MEASURES_AT_LAUNCH``) and one for each endpoint of a context that is neither the endpoint of the launch nor one of an earlier context (the cache of exits of the browser
    holds it, ``MEASURES_PER_PROXY_OF_A_CONTEXT``). A road given by an address has no name to ask and counts none. And the destinations that the road of the LAUNCH says that ours does not ask the resolver of the machine for (``not_asked``, each with the rule): every destination behind
    a SOCKS4 proxy (retail resolves it with the resolver of the machine, ours with the DoH of the session), the STUN server behind an HTTP or an HTTPS proxy (no datagram leaves outside the proxy); none behind a SOCKS5 proxy, where both send the name to it. One cell more, on one system
    (``connect_for_absolute_is_declared``): the destination of the page of ``http`` at port 80 behind a proxy that accepts the CONNECT to port 80, whose HTTPS record retail may ask and ours does not while the entry ``request.form ours=connect retail=absolute`` of the cell stands. ``system`` is the one the
    judgement runs on (None: this one)."""
    spec = WORKLOADS[cell.workload]
    keys = list(spec["destinations"]) + reads_of(cell.workload) + [dest for ctx in cell.contexts for dest in ctx.destinations]
    names = {destination_host(key).lower() for key in keys}
    if (spec["webrtc"] is not None and "name" in spec["webrtc"]["stun"]) or any(ctx.webrtc for ctx in cell.contexts):
        names.add(services.STUN_HOST)
    measures: Dict[str, int] = {}
    endpoints: Set[Tuple[str, str, int]] = set()
    for index, r in enumerate([cell.road] + [ctx.road for ctx in cell.contexts]):
        if r is None or r.kind not in proxies.KINDS:
            continue
        road = _road_json(r, ports)
        endpoint = (road["kind"], road["host"], road["port"])
        if endpoint in endpoints:
            continue
        endpoints.add(endpoint)
        if not _is_address(road["host"]):
            measures[road["host"].lower()] = measures.get(road["host"].lower(), 0) + (machine_resolver.MEASURES_AT_LAUNCH if index == 0 else machine_resolver.MEASURES_PER_PROXY_OF_A_CONTEXT)
    destinations = frozenset(name for name in names if not _is_address(name))
    kind = cell.road.kind if cell.road is not None else None      # the road of the launch only: a context has its own road and is no cell of this rule
    if kind == "socks4":
        not_asked = {name: machine_resolver.NOT_ASKED_BEHIND_SOCKS4 for name in destinations}
    elif kind in ("http", "https"):
        not_asked = {name: machine_resolver.NOT_ASKED_STUN_BEHIND_HTTP for name in destinations if name == services.STUN_HOST}
    else:
        not_asked = {}
    if connect_for_absolute_is_declared(cell, system):      # the one cell whose page goes in a tunnel where retail sends it in the absolute form, and only while its entry of the exceptions file says so
        not_asked = {**not_asked, **{name: machine_resolver.NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT for name in destinations}}
    return machine_resolver.Expectation(destinations, measures, not_asked)


def gateway_measures(cell: Cell, ports: Ports) -> int:
    """How many measures of the exit the core makes in a run of ``cell`` at the road given by the name of the gateway (``services.GATEWAY_HOST``): the first group of questions of ours that retail has no counterpart of (``machine_resolver.GROUP_MEASURE``), from the roads of the cell
    (``machine_expectation``), never written by hand; 0 for a cell whose proxy is given by another name or by an address."""
    return int(machine_expectation(cell, ports).proxy_measures.get(services.GATEWAY_HOST.lower(), 0))


def udp_where(cell: Cell, ours: RunData) -> str:
    """Where to look when a cell with a UDP relay is red, as one text; empty for a cell whose road has no relay (not a SOCKS5 road, or ``udp`` none). Nothing is read from the network: it is the record of the run of ours and the log of the double of that leg, both already read.
    What the core measured of the UDP of its exit (``exit_udp`` of the record, ``_dualstack_cells.exit_udp_record``: the verdict, the probe, the road the engine is told, ``servers_asked``, the servers the launch asked) and how many datagrams the double carried (``forwarded``), dropped by its
    class (``dropped_class``) and did anything else with (any other outcome), by destination port, in the records of that leg (``UDP``, ``out``)."""
    road = cell.road
    if road is None or road.kind != proxies.SOCKS5 or road.udp == proxies.UDP_NONE:
        return ""
    exit_udp = (ours.record or {}).get("exit_udp")

    def shown(value: Any) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"))

    if exit_udp is None:
        measured = "exit.udp: none (the launch measured no exit)"
    elif "error" in exit_udp:
        measured = "exit.udp: not read (%s)" % shown(exit_udp["error"])
    else:
        measured = "exit.udp: verdict=%s probe=%s road=%s servers_asked=%s" % (shown(exit_udp.get("verdict")), shown(exit_udp.get("probe")), shown(exit_udp.get("road")), shown(exit_udp.get("servers_asked")))
    by_port: Dict[Any, List[int]] = {}
    for record in ours.proxy_log:
        if record.get("proxy") == road.name and record.get("command") == "UDP" and record.get("direction") == "out":
            counts = by_port.setdefault(record.get("port"), [0, 0, 0])
            counts[0 if record.get("outcome") == proxies.FORWARDED else 1 if record.get("outcome") == proxies.DROPPED_CLASS else 2] += 1
    carried = ", ".join("%s: %d carried, %d dropped by the class, %d otherwise" % (port, *by_port[port]) for port in sorted(by_port, key=lambda p: (p is None, p))) or "none"
    return "%s; datagrams of the double in the leg of ours, by destination port: %s" % (measured, carried)


def udp_where_text(cell: Cell, ours: RunData) -> str:
    """``udp_where`` for the judgement of a cell: a text to look at must never break the judgement, so a record that ``udp_where`` cannot read (an ``exit_udp`` that is not a dict, a record of the log that is not one) is the text ``not read (<Class>: <message>)``."""
    try:
        return udp_where(cell, ours)
    except Exception as failure:      # a concrete error only: BaseException (an interrupt) goes on
        return "not read (%s: %s)" % (type(failure).__name__, failure)


def judge_cell(cell: Cell, ours: RunData, references: Dict[str, RunData], ports: Ports, zone_of: Callable[[str], Optional[str]], skip: Sequence[str] = (),
               echo_names: Optional[Sequence[str]] = None) -> CellResult:
    """``_judge_cell``, with the lab errors of the DoH of ours (``doh_order_problems``) said however the judgment ended."""
    result = _judge_cell(cell, ours, references, ports, zone_of, skip, echo_names)
    result.reference_problems += doh_order_problems(ours)
    return result


def _judge_cell(cell: Cell, ours: RunData, references: Dict[str, RunData], ports: Ports, zone_of: Callable[[str], Optional[str]], skip: Sequence[str] = (),
                echo_names: Optional[Sequence[str]] = None) -> CellResult:
    """The differences of ``cell`` against its references (``references`` maps a ``Reference.id`` to its run), and what is wrong with the references themselves."""
    result = CellResult(cell.id, [], udp_where=udp_where_text(cell, ours))
    skip = tuple(skip)
    for ref in cell.references:
        if ref in (cell.ref_family, cell.ref_plain, cell.ref_outcome, cell.ref_context_outcome) or UDP not in skip:      # a system that cannot read the UDP slot does not need its reference
            if references.get(ref.id) is None:
                result.reference_problems.append("the retail run %s was not made" % ref.id)
    launch = ours.record.get("launch") or {}
    if cell.refusal:
        if cell.road is not None:
            result.differences += check_proxy_refusal(launch)
            control = references.get(cell.ref_family.id) if refusal_control(cell) else None
            if control is not None and (control.record.get("launch") or {}).get("ok"):      # a run that did not launch is already a broken control (``control_problems``)
                result.reference_problems += refusal_control_problems(cell.ref_family, control.record)
        else:
            result.differences += check_refusal(launch, sorted(services.echo_hosts()[0]) if echo_names is None else echo_names)
        return result
    if not launch.get("ok"):
        error = launch.get("error") or {}
        result.differences.append(Difference("launch", "launch ours=failed:%s retail=ok" % (error.get("class") or "unknown")))
        return result
    outcome: Dict[str, Dict[str, str]] = {"ours": {}, "retail": {}}
    if cell.ref_outcome is not None:      # the outcome first: what a red outcome says is all it says, the readings are compared only once the page loaded where it loads for retail through the same proxy
        judge_outcome(cell, ours, references.get(cell.ref_outcome.id), ports, result, references.get(cell.ref_context_outcome.id) if cell.ref_context_outcome is not None else None)
        reference_problems_of_the_outcome = bool(result.reference_problems)
        outcome_red = bool(result.differences or result.reference_problems)      # only the outcome stops the comparison of the other columns: a difference of the questions to the resolver of the machine is one more, never the end of the cell
        outcome_run = references.get(cell.ref_outcome.id)
        result.reference_problems += outcome_hold_problems(cell, ours, outcome_red)
        if cell.road is not None and cell.road.kind in proxies.KINDS and outcome_run is not None:      # the questions the processes of each run put to the resolver of the machine, read against retail through the same proxy (a run of it that was not made is the problem ``judge_outcome`` says)
            found, broken, asked_ours, asked_retail = machine_resolver.check(ours.record.get("machine_resolver"), outcome_run.record.get("machine_resolver"), machine_expectation(cell, ports), not reference_problems_of_the_outcome)
            result.differences += found
            if cell.id == PING_ROAD_CELL:      # the ping of the close of ours goes through the proxy of the launch: a run whose ping processes opened no connection to it is red, with what was read
                unreached = machine_resolver.ping_road_problem(ours.record.get("machine_resolver"))
                if unreached is not None:
                    result.differences.append(Difference(machine_resolver.COLUMN + ".ping-road", unreached))
            result.reference_problems += [problem for problem in broken if problem not in result.reference_problems]
            result.readings_ours.update(asked_ours)
            result.readings_retail.update(asked_retail)
        if outcome_red:
            return result
        outcome["ours"], outcome["retail"] = result.readings_ours, result.readings_retail
    family_run = references.get(cell.ref_family.id) if cell.ref_family is not None else None
    udp = cell.udp_reference
    udp_run = family_run if UDP in skip else (references.get(udp.id) if udp is not None else None)
    mine: Dict[str, str] = {}
    family_ref: Dict[str, str] = {}
    udp_ref: Dict[str, str] = {}
    raced: Dict[str, Dict[str, str]] = {"ours": {}, "retail": {}}      # what a cell of the question of HTTP/3 by the families reports and does not judge
    if cell.executor != EXECUTOR_CONTEXT:
        if family_run is None or udp_run is None:
            return result
        dests = [d for d in reads_of(cell.workload) if d not in cell.unreachable]      # a destination the road cannot reach is not read against a home line that reaches it
        mine = readings(ours.record, dests=dests, sync=cell.sync, road=cell.road)      # a host candidate behind a proxy is at the address of its exit (``public_with_the_exit``)
        family_ref = readings(family_run.record, dests=dests, sync=cell.sync)
        udp_ref = readings(udp_run.record, dests=dests, sync=cell.sync)
        udp_tcp = {k: v for k, v in udp_ref.items() if k.startswith("tcp.")}
        udp_ref = h3_where_reached(udp_ref, family_ref)
        for ctx in (c for c in cell.contexts if not c.tcp_of_its_road):      # read against the reference of the cell; the context that reads its own road is below
            prefix = "ctx:%s/" % ctx.name
            mine.update(readings(ours.record, ctx.name, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
            family_ref.update(readings(family_run.record, cells.DEFAULT_CONTEXT, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
            udp_tcp.update(readings(udp_run.record, cells.DEFAULT_CONTEXT, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
        if UDP not in skip and cell.ref_udp is not None and cell.ref_udp != cell.ref_family:
            family_ref = with_udp_protocol(family_ref, udp_tcp)
        for ctx in (c for c in cell.contexts if c.webrtc or c.tcp_of_its_road):      # a context with a proxy of its own: its WebRTC and, with ``tcp_of_its_road``, its ``tcp.<dest>``, against retail at the home line of that road (never the reference of the launch)
            prefix = "ctx:%s/" % ctx.name
            family, udp_of_road = road_references(ctx.road)
            ctx_family_run = references.get(family.id)
            ctx_udp_run = ctx_family_run if UDP in skip else references.get((udp_of_road or family).id)
            if ctx_family_run is None or ctx_udp_run is None:      # a retail run that was not made is already a problem of the reference
                continue
            if ctx.tcp_of_its_road:
                road_tcp = readings(ctx_family_run.record, cells.DEFAULT_CONTEXT, ctx.destinations, prefix, kinds=("tcp",), webrtc=False)
                if UDP not in skip and udp_of_road is not None:      # the protocol of the first visit is the one of the UDP of the road
                    road_tcp = with_udp_protocol(road_tcp, readings(ctx_udp_run.record, cells.DEFAULT_CONTEXT, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
                mine.update(readings(ours.record, ctx.name, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
                family_ref.update(road_tcp)
            if ctx.webrtc:
                mine.update({prefix + column: value for column, value in context_webrtc_columns(ours.record, ctx.name, ctx.road).items()})
                family_ref.update({prefix + column: value for column, value in webrtc_columns(ctx_family_run.record.get("webrtc")).items()})
                udp_ref.update({prefix + column: value for column, value in webrtc_columns(ctx_udp_run.record.get("webrtc")).items()})
        if cell.sync:      # the first visit is a race between the families: what is judged is the family of the HTTP/3 visits (see ``without_the_race``)
            mine, raced["ours"] = without_the_race(mine)
            family_ref, raced["retail"] = without_the_race(family_ref)
            udp_ref, _unused = without_the_race(udp_ref)
            raced["ours"].update(attempt_readings(ours.site_log, dests))
            raced["retail"].update(attempt_readings(family_run.site_log, dests))
        if RESOLVER not in skip:
            asked_ours, asked_retail = https_rr_readings(resolver_log(cell, ours, True), dests, mine), https_rr_readings(resolver_log(cell, family_run, False), dests, family_ref)
            for column in asked_ours:      # a destination that did not load on a side is not read: ``tcp.<dest>`` already carries it, and a name nothing resolved says nothing of the record
                if "error" in (mine.get("tcp." + column[len(HTTPS_COLUMN):]), family_ref.get("tcp." + column[len(HTTPS_COLUMN):])):
                    asked_ours[column] = asked_retail[column] = "n/a"
            mine.update(asked_ours)
            family_ref.update(asked_retail)
    declared_ref: Dict[str, str] = family_ref
    if family_run is not None and cell.executor != EXECUTOR_CONTEXT:
        own_roads = tuple("ctx:%s/" % ctx.name for ctx in cell.contexts if ctx.tcp_of_its_road)
        declared_ref, wrong_network = family_by_the_condition(cell.ref_family, family_run, family_ref, lambda column: not column.startswith(own_roads))      # ours is read against the family the condition of the network declares, retail against the condition
        result.reference_problems += wrong_network
        for ctx in (c for c in cell.contexts if c.tcp_of_its_road):      # the columns of a context that reads its own road: against the condition of the home line of that road, the reference they are read from
            road_ref = road_references(ctx.road)[0]
            road_run = references.get(road_ref.id)
            if road_run is not None:      # a retail run that was not made is already a problem of the reference
                declared_ref, wrong_road = family_by_the_condition(road_ref, road_run, declared_ref, lambda column, prefix="ctx:%s/" % ctx.name: column.startswith(prefix))
                result.reference_problems += [problem for problem in wrong_road if problem not in result.reference_problems]
    if cell.id in PORTS_NOT_COMPARED_ON_LINUX and system_name() == "linux":      # the one token of the ports, in the cells named there, on Linux (``PORTS_NOT_COMPARED_ON_LINUX``); the readings shown keep it
        differences, broken = compare(without_the_ports_token(mine), without_the_ports_token(declared_ref), udp_ref, skip)
    else:
        differences, broken = compare(mine, declared_ref, udp_ref, skip)
    result.differences += differences
    result.reference_problems += ["the retail reading %s was not measured" % column for column in broken]
    result.readings_ours = dict(mine)
    result.readings_retail = {**{k: v for k, v in udp_ref.items() if slot_of(k.split("/")[-1]) == UDP}, **{k: v for k, v in family_ref.items() if slot_of(k.split("/")[-1]) in (FAMILY, RESOLVER)}}
    for side, shown in (("ours", result.readings_ours), ("retail", result.readings_retail)):      # the time of the page, shown with the readings (``check_connect_start`` judged it)
        shown.update({column: value for column, value in outcome[side].items() if column.startswith(SHOWN_WITH_THE_READINGS)})
    problems, he_ours, he_retail = he_control(cell, ours, family_run)      # the network each browser was given (the control of ``tcp.<dest>``), shown and never compared
    result.reference_problems += problems
    result.readings_ours.update(he_ours)
    result.readings_retail.update(he_retail)
    if cell.executor != EXECUTOR_CONTEXT:      # reported, never compared: the protocol of the first visit to a destination that has an HTTPS record
        for dest in (d for d in reads_of(cell.workload) if d in HTTPS_DESTINATIONS and d not in cell.unreachable):
            result.readings_ours["protocol." + dest] = first_protocol(ours.record, dest)
            if family_run is not None:
                result.readings_retail["protocol." + dest] = first_protocol(family_run.record, dest)
    for dest in cell.unreachable:      # shown, never compared with the home line: what ours and retail through the same proxy read for it (``judge_outcome``)
        result.readings_ours["tcp." + dest] = outcome["ours"]["tcp." + dest]
        result.readings_retail["tcp." + dest] = outcome["retail"]["tcp." + dest]
    result.readings_ours.update(raced["ours"])      # reported, never judged (``without_the_race``)
    result.readings_retail.update(raced["retail"])
    result.readings_ours["doh.names"] = doh_names(ours.doh_log)      # shown in the report, never compared
    result.readings_ours.update(dns_report(ours.dns_log))      # shown in the report, never compared
    for check in cell.checks:
        found: List[Optional[Difference]] = []
        if check == "declaration":
            found = [check_declaration(cell.expect_v6, ours.declared)]
        elif check == "atyp":
            found = [check_atyp(ours.proxy_log, ports.site, ours.echo_log)]
        elif check == DOH_HOME_CHECK:
            found = [check_doh_home(ours.trap_log)]
        elif check == "doh":
            found = [check_doh(ours.doh_log)]
            result.reference_problems += reference_resolution_problems(cell, family_run)
        elif check == "zone" and family_run is not None and cell.ref_family is not None:
            found = list(check_zone(ours.record, cell.ref_family, zone_of))
        elif check == "host-ports" and family_run is not None:
            found = [_same_as_retail("webrtc.ports", host_ports_reading(ours.record.get("webrtc")), host_ports_reading(family_run.record.get("webrtc")))]
        elif check == "order":
            found = [check_order(ours.proxy_log, ports.site, family_run.site_log)] if family_run is not None else [_unmeasured("order.atyp", "the site record of the retail run of the families")]
        elif check == "leak":
            found = [check_leak(ours.site_log, cell.net)]
        elif check == "preconnect" and family_run is not None:
            plain_run = references.get(cell.ref_plain.id) if cell.ref_plain is not None else None
            found = list(check_preconnect_readings(cell, ours, family_run, ports, skip, plain_run))      # the readings are read against the home line (``ref_family``) in every cell, a cell that has ``ref_outcome`` too: that run is the outcome only
            result.reference_problems += reference_resolution_problems(cell, family_run) + preconnect_reference_problems(cell, family_run, plain_run)
        elif check == "connect-target":
            found = [check_connect_target(ours.proxy_log, ports.site)]
        elif check == "connect-allowed":
            found = [check_connect_allowed(ours.proxy_log, ports.site)]
        elif check == "exit-asked":
            found = [check_exit_asked(ours.proxy_log, ours.echo_log)]
        elif check == DIRECT_UDP_CHECK:      # judged in ``judge_outcome``; the count is shown here, with the datagrams of the test left out
            result.readings_ours[DIRECT_UDP_COLUMN + ".sources"] = str(len([r for r in udp_sources(ours.site_log, cell.net) if r.get("head") != UDP_PROBE.hex()]))
        elif check == "context-zone":
            found = [check_context_zone(ours.extra, zone_of, cell.contexts[0].road)]
        elif check == MODEL_CHECK and family_run is not None:
            found, problems, read_ours, read_retail = check_model(ours, family_run)
            result.reference_problems += problems
            result.readings_ours.update(read_ours)
            result.readings_retail.update(read_retail)
        result.differences += [d for d in found if d is not None]
    return result


def outcome_verifications() -> List[Tuple[Tuple[str, str], Callable[..., None]]]:
    """The rows of ``OUTCOME_VERIFICATIONS`` with their function, in order. A row that does not resolve (the module is not there, or has no such name, or the name is not callable) is an error that names the row, never a
    verification less; an error inside a module that is there is its own error."""
    resolved: List[Tuple[Tuple[str, str], Callable[..., None]]] = []
    for row in OUTCOME_VERIFICATIONS:
        module_name, function_name = row
        try:
            function = getattr(importlib.import_module(module_name), function_name, None)
        except ModuleNotFoundError as failure:
            if failure.name != module_name:
                raise
            function = None
        if not callable(function):
            raise ValueError("the row %r of OUTCOME_VERIFICATIONS (tests/_dualstack_matrix.py) does not resolve: the module %s has no function %s" % (row, module_name, function_name))
        resolved.append((row, function))
    return resolved


def retail_close_problems(runs: Sequence[Optional[RunData]]) -> List[str]:
    """What is wrong with how the retail runs ``runs`` ended, a problem of the reference for each. Retail is closed as a user closes it (``_dualstack_cells.close_retail``: ``Marionette:Quit``, then the wait for its exit), so that its close and its pings run and ours is compared with a browser that did
    them. A run that did not end in the time the guard gives was ended with its whole tree: its close and its pings never ran, and what it asked is not the perimeter that ours is compared against; one that ended with a code other than 0 did not close as a user's does. A run with no ``retail_close``
    (a record that is not a retail run of the cells, or an older one) says nothing."""
    found: List[str] = []
    for run in runs:
        closed = run.record.get("retail_close") if run is not None else None
        if not isinstance(closed, dict):
            continue
        which = run.record.get("case") or "?"
        if closed.get("how") != cells.CLOSED_BY_QUIT:
            found.append("lab error, no finding about ours: the retail run %s did not end after Marionette:Quit in the time the guard gives (%s), so its tree was ended: its close and its pings never ran, and the questions it asked are not those of a browser closed as a user closes it" % (
                which, (closed.get("error") or {}).get("message") or "no reason given"))
        elif closed.get("exit_code") != 0:
            found.append("lab error, no finding about ours: the retail run %s ended with the code %s after Marionette:Quit, which is not the close of a user's browser" % (which, closed.get("exit_code")))
    return found


def judge_outcome(cell: Cell, ours: RunData, outcome_run: Optional[RunData], ports: Ports, result: CellResult, context_run: Optional[RunData] = None) -> CellResult:
    """The outcome of a cell that has ``Cell.ref_outcome``, after its launch succeeded: the readings of the two runs (``tcp.<dest>`` of each destination of the workload) are put in ``result``, and then every row of
    ``OUTCOME_VERIFICATIONS`` is called, in order, on the cell (``function(cell, ours, outcome_run, ports, result)``). The three rows of this module are ``verify_outcome_loads`` (for each destination of its workload, the
    retail run through the same proxy must have loaded it (``tcp.<dest>`` is ``ok``: a proxy of the lab that refuses what retail sends proves nothing, a problem of the reference) and ours must have loaded it too (a
    difference ``load.<dest>`` when it did not, whatever the reason); a destination of ``Cell.unreachable`` is the other way: retail through the proxy must not have loaded it (one that did is a problem of the reference:
    the proxy of the lab tunnelled an address, so it does not take names only and the cell proves nothing), and ours loading it is the difference (``load.<dest> ours=ok expected=not loaded``); a cell of the preconnect executor has no destination
    to read: the retail run through the same proxy must have sent the real request of the page to the site (otherwise a problem of the reference) and ours must have sent it too (otherwise the difference ``load.pre``)) and
    ``verify_outcome_checks`` (the question of the exit, ``exit-asked``, and the checks of the HTTPS record behind a proxy that takes names only, ``connect-name``, ``direct-udp`` and ``connect-start``, on the records of ours; ``direct-after-refusal`` and ``name-address``, which read the records of the double of both legs; the other checks of the cell, all of ``OUTCOME_CHECKS``, are read by ``judge_cell`` once this is green) and ``verify_class_rule_fired`` (the rule of the double of the class of the cell fired in each leg that was due: a lab error, in ``reference_problems``, which is red). What the page was loaded over (family, protocol, HTTP/3, WebRTC) is not read here: ``tcp.<dest>`` of both runs is shown
    in the readings. A retail run that was not made is already a problem of the reference (``judge_cell``), and nothing more is said.

    A cell whose second context is on ANOTHER road than the cell's (``Cell.ref_context_outcome``) has a fourth reading, which is not a row of ``OUTCOME_VERIFICATIONS`` because it needs the run of retail through the road of the context
    (``context_run``, the run of ``Cell.ref_context_outcome``, which ``judge_cell`` hands over as it hands over the run of ``Cell.ref_outcome``), and the rows are given one run of retail: after the rows ``judge_outcome`` calls
    ``verify_context_road`` (what the page did through the proxy of the context, in retail and in ours) and ``verify_context_rule_fired`` (the rule of the double of the class fired in the retail run through the road of the context). A
    context_run that was not made is already a problem of the reference (``judge_cell``) and is not read. ``judge_cell`` goes on to compare the readings with the home line (``ref_family``,
    ``ref_udp``) only when this found no difference and no problem of the reference: the outcome is the verdict, and the readings say nothing of a cell that is red here."""
    if outcome_run is None:
        return result
    result.reference_problems += [problem for problem in retail_close_problems((outcome_run, context_run)) if problem not in result.reference_problems]      # retail is closed as a user closes it, or the cell says it was not
    dests = reads_of(cell.workload)
    result.readings_ours = dict(readings(ours.record, dests=dests, kinds=("tcp",), webrtc=False))
    result.readings_retail = dict(readings(outcome_run.record, dests=dests, kinds=("tcp",), webrtc=False))
    for _row, verification in outcome_verifications():
        verification(cell, ours, outcome_run, ports, result)
    if context_run is not None and other_road_context(cell) is not None:
        verify_context_road(cell, ours, context_run, ports, result)
        verify_context_rule_fired(cell, ours, context_run, ports, result)
        verify_context_form(cell, ours, context_run, ports, result)
        if NAME_ADDRESS_CHECK in cell.checks:      # the browser of ours asks for the name of the launch and the name of the context in one log; retail asked each in its own run, so the two runs are summed
            record_name_questions(result, [ours], [outcome_run, context_run], machine_client(cell, "windows"), measures=gateway_measures(cell, ports))
    return result


def other_road_context(cell: Cell) -> Optional[Context]:
    """The second context of ``cell`` when it is on another road than the cell's (the one that has ``Cell.ref_context_outcome``), else None."""
    return next((c for c in cell.contexts if c.road != cell.road), None)


CONTEXT_EXIT_COLUMN, CONTEXT_CONNECT_COLUMN = "exit.asked.ctx:", "connect.page.ctx:"


def check_context_exit_asked(proxy_log: Sequence[Dict[str, Any]], context: str) -> Optional[Difference]:
    """The core asked the exit of the proxy of a second context through THAT proxy: it served a CONNECT to port 443 (where the lab answers the echoes of the core), whatever it was sent as. ``proxy_log`` is the records of the road of the
    context only. The core measures the exit of a context only when the endpoint of its proxy is not in the cache of the browser (``context_exit``), and the proxy of the launch is: a context on the road of the launch is never asked, which is why
    a cell whose context is on another road reads this and a cell whose context is on the same one cannot. Not asked, or refused, is red: ``exit.asked.ctx:<name>``."""
    column = CONTEXT_EXIT_COLUMN + context
    asked = [r for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == services.HTTPS_PORT]
    if any(r.get("outcome") == proxies.OK for r in asked):
        return None
    refused = sorted({str(r.get("outcome")) for r in asked} - {proxies.OK})
    return Difference(column, "%s ours=%s expected=answered through the proxy of the context" % (column, refused[0] if refused else "not asked"))


def check_context_connect(proxy_log: Sequence[Dict[str, Any]], context: str, names: Sequence[str], site_port: int) -> Optional[Difference]:
    """The page of the second context went through the proxy of THAT context: the proxy served a CONNECT (outcome ok) at ``site_port`` to the name of each page ``names``, which the page of the context is loaded from. ``proxy_log`` is the
    records of the road of the context only, so a page that went through the proxy of the launch leaves nothing here. A CONNECT to an address of the site of the page counts as the page having gone through the proxy (the form it was sent in, name or address, is read by ``compare_connect_form``). Missing is red: ``connect.page.ctx:<name>``, with the pages whose CONNECT is missing."""
    column = CONTEXT_CONNECT_COLUMN + context
    ok = [r for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == site_port and r.get("outcome") == proxies.OK]
    served = {str(r.get("target") or "").lower().rstrip(".") for r in ok}
    by_address = any(r.get("target_kind") != proxies.KIND_NAME and str(r.get("target") or "").strip("[]") in (lab.SITE4, lab.SITE6) for r in ok)      # the page went through the proxy by an address of its site: the form it was sent in is ``connect.form.ctx:<name>``
    missing = [] if by_address else [name for name in names if name.lower().rstrip(".") not in served]
    if not missing:
        return None
    return Difference(column, "%s ours=not served expected=a CONNECT served to %s through the proxy of the context" % (column, "+".join(missing)))


def verify_context_road(cell: Cell, ours: RunData, context_run: RunData, ports: Ports, result: CellResult) -> None:
    """The second context of ``cell`` is on another road than the cell's: what its page did through the proxy of THAT road. In this order, and each in its own column:

    * retail through the road of the context (``context_run``) must have loaded every destination of the context: one that did not is a problem of the reference (``result.reference_problems``, the proxy of the lab refuses what retail
      sends, so the cell proves nothing of its second context), and then ours is not read (a column of ours against a reference that is broken is a finding about nothing);
    * ours must have loaded each destination in the context (``load.ctx:<name>/<dest>``);
    * the proxy of the context (the records of ``ours.proxy_log`` whose ``proxy`` is the road of the context) must have served a CONNECT to port 443, the question of the exit of the core through that proxy (``exit.asked.ctx:<name>``), and
      one to the name of the page (``connect.page.ctx:<name>``). A proxy of the context that the core never asked, or a page that went around it, is a difference of the product with a column of its own, never a problem of the lab;
    * in a cell with ``NAME_ADDRESS_CHECK``, the addresses of the name that each browser connected at through the proxy of the context, ours against the retail run through that road (``name.address.ctx:<name>``, ``name.addresses.ctx:<name>``: ``check_name_address``)."""
    context = other_road_context(cell)
    if context is None:
        return
    prefix = "ctx:%s/" % context.name
    dests = [d for d in context.destinations if d not in cell.unreachable]
    theirs = readings(context_run.record, cells.DEFAULT_CONTEXT, context.destinations, prefix, kinds=("tcp",), webrtc=False)
    result.readings_retail.update(theirs)
    broken = [d for d in dests if theirs["%stcp.%s" % (prefix, d)].split("/")[0] != "ok"]
    for dest in broken:
        result.reference_problems.append("the retail run %s through the road of the %s (%s) did not load %s (%stcp.%s is %s): the proxy of the lab refuses what retail sends, so the cell proves nothing of its second context"
                                         % (cell.ref_context_outcome.id, context.name, context.road.name, dest, prefix, dest, theirs["%stcp.%s" % (prefix, dest)]))
    if broken:
        return
    shown = readings(ours.record, context.name, context.destinations, prefix, kinds=("tcp",), webrtc=False)
    for dest in dests:
        if shown["%stcp.%s" % (prefix, dest)].split("/")[0] != "ok":
            result.differences.append(Difference("load.%s%s" % (prefix, dest), "load.%s%s ours=%s retail=ok" % (prefix, dest, shown["%stcp.%s" % (prefix, dest)])))
    through = [r for r in ours.proxy_log if r.get("proxy") == context.road.name]
    found = [check_context_exit_asked(through, context.name), check_context_connect(through, context.name, [destination_host(d) for d in dests], ports.site)]
    result.differences += [d for d in found if d is not None]
    if NAME_ADDRESS_CHECK in cell.checks:
        record_name_address(result, through, [r for r in context_run.proxy_log if r.get("proxy") == context.road.name], context.road.name, ".ctx:%s" % context.name)


def verify_context_form(cell: Cell, ours: RunData, context_run: RunData, ports: Ports, result: CellResult) -> None:
    """``connect.form.ctx:<name>`` for a cell with ``CONNECT_FORM_CHECK`` whose second context is on another road: the form the page of the context was sent to the proxy of THAT road in, a name or an address of its site, ours against the retail run through that road
    (``compare_connect_form``). It is read only once the rest of the context says the page went through that proxy in both legs: where the page of ours did not (``connect.page.ctx``) or the reference is broken (``reference_problems``) a second column would say the same fact again."""
    context = other_road_context(cell)
    if context is None or CONNECT_FORM_CHECK not in cell.checks or result.reference_problems or any(d.column.startswith(CONTEXT_CONNECT_COLUMN) for d in result.differences):
        return
    dests = sorted(d for d in context.destinations if d not in cell.unreachable)
    formed, broken, shown_ours, shown_retail = compare_connect_form([r for r in ours.proxy_log if r.get("proxy") == context.road.name], [r for r in context_run.proxy_log if r.get("proxy") == context.road.name], ports.site, dests, ".ctx:%s" % context.name, retail_gap_is_reference=True)
    result.differences += formed
    result.reference_problems += [problem for problem in broken if problem not in result.reference_problems]
    result.readings_ours.update(shown_ours)
    result.readings_retail.update(shown_retail)


def verify_context_rule_fired(cell: Cell, ours: RunData, context_run: RunData, ports: Ports, result: CellResult) -> None:
    """The rule of the double of the class fired in the retail run through the road of the second context (``Cell.ref_context_outcome``): the double of that road received what the road is for. A cell that is green against a retail run
    through a double that never saw the page has proved nothing, and that is an error of the laboratory (``result.reference_problems``, text ``lab error: ...``), never a finding about ours.

    Read only for a cell whose road has a class with a module that the registry holds and has written (as ``verify_class_rule_fired``), and whose second context is on another road. The module has ``context_rule_fired(cell, leg, records)``,
    the rule of ``rule_fired`` for the road of the context (``None`` when it fired in that leg, else the text of what was missing); it is called with ``leg`` ``retail`` and the records of ``context_run.proxy_log`` whose ``proxy`` is the road
    of the context. A module without it is a lab error that names it: nothing proves that the double of the context received the page. The leg of ours is not read here: a proxy of the context that ours did not use is a difference of the
    product (``verify_context_road``)."""
    context = other_road_context(cell)
    found = class_module_of(cell) if context is not None else None
    if context is None or found is None:
        return
    rule = getattr(found[1], "context_rule_fired", None)
    if not callable(rule):
        result.reference_problems.append("lab error: the module of the class %s has no context_rule_fired(cell, leg, records), so nothing proves that the double of the road of the %s (%s) received the page of the cell %s in the retail run"
                                         % (cell.road.klass, context.name, context.road.name, cell.id))
        return
    missing = rule(cell, "retail", [r for r in context_run.proxy_log if r.get("proxy") == context.road.name])
    if missing is not None:
        result.reference_problems.append("lab error: the rule of the class %s did not fire in the retail run through the road of the %s (%s) of the cell %s, so the cell proves nothing about it: %s" % (cell.road.klass, context.name, context.road.name, cell.id, missing))


def class_module_of(cell: Cell) -> Optional[Tuple[str, Any]]:
    """``(name, module)`` of the class of the road of ``cell`` (``Road.klass``) when the registry holds it and has written it (``_proxy_classes.modules()``), else None."""
    klass = cell.road.klass if cell.road is not None else ""
    if not klass:
        return None
    import _proxy_classes      # the registry imports this module only inside its functions: no cycle
    module_name = next((name for name, ids in _proxy_classes.modules().items() if klass in ids), None)
    return None if module_name is None else (module_name, _proxy_classes.load_module(module_name))


def verify_outcome_loads(cell: Cell, ours: RunData, outcome_run: RunData, ports: Ports, result: CellResult) -> None:
    """The first row of ``OUTCOME_VERIFICATIONS``: what each destination of the workload did in the two runs, from the readings ``judge_outcome`` put in ``result`` (``tcp.<dest>``): see ``judge_outcome``."""
    mine, theirs = result.readings_ours, result.readings_retail
    for dest in reads_of(cell.workload):
        column = "tcp." + dest
        if dest in cell.unreachable:
            if theirs[column].split("/")[0] == "ok":
                result.reference_problems.append("the retail run %s through the same proxy loaded %s (%s is %s): the proxy of the lab tunnelled an address, so it does not take names only and the cell proves nothing"
                                                 % (cell.ref_outcome.id, dest, column, theirs[column]))
            elif mine[column].split("/")[0] == "ok":
                result.differences.append(Difference("load." + dest, "load.%s ours=ok expected=not loaded" % dest))
        elif theirs[column].split("/")[0] != "ok":
            result.reference_problems.append("the retail run %s through the same proxy did not load %s (%s is %s): the proxy of the lab refuses what retail sends, so the cell proves nothing"
                                             % (cell.ref_outcome.id, dest, column, theirs[column]))
        elif mine[column].split("/")[0] != "ok":
            result.differences.append(Difference("load." + dest, "load.%s ours=%s retail=ok" % (dest, mine[column])))
    if cell.executor == EXECUTOR_PRECONNECT:      # the page of the preconnect executor has no destination to read: it is loaded when its real request (the last visit) reached the site
        if _index_of_visit(outcome_run.site_log, REAL_VISIT) is None:
            result.reference_problems.append("the retail run %s through the same proxy did not send the real request of the page to the site (no request of the visit %d in the record of the site): the proxy of the lab refuses what retail sends, so the cell proves nothing"
                                             % (cell.ref_outcome.id, REAL_VISIT))
        elif _index_of_visit(ours.site_log, REAL_VISIT) is None:
            result.differences.append(Difference("load.pre", "load.pre ours=not loaded retail=ok"))
    for ctx in cell.contexts:      # the load of each destination in the second context of the same browser: a column of its own (``load.ctx:<name>/<dest>``), so a red says which context did not load
        prefix = "ctx:%s/" % ctx.name
        shown = readings(ours.record, ctx.name, ctx.destinations, prefix, kinds=("tcp",), webrtc=False)
        result.readings_ours.update(shown)
        if ctx.road != cell.road:      # a context on another road is judged with the retail run through that road beside it (``verify_context_road``): a load that fails there is a problem of the reference when retail did not load it either
            continue
        for dest in (d for d in ctx.destinations if d not in cell.unreachable):
            if shown["%stcp.%s" % (prefix, dest)].split("/")[0] != "ok":
                result.differences.append(Difference("load.%s%s" % (prefix, dest), "load.%s%s ours=%s retail=ok" % (prefix, dest, shown["%stcp.%s" % (prefix, dest)])))


def verify_outcome_checks(cell: Cell, ours: RunData, outcome_run: RunData, ports: Ports, result: CellResult) -> None:
    """The second row of ``OUTCOME_VERIFICATIONS``: the check of the cell that is part of the outcome, on the records of ours: ``exit-asked`` reads that the core asked its exit through the proxy; ``connect-name``, ``direct-udp`` and ``connect-start`` (the cell of the HTTPS
    record behind a proxy that takes names only) are read here too, and so are ``direct-after-refusal`` (``check_direct_after_refusal``: the cell of the refused service of Mozilla) and ``name-address`` (``check_name_address``: the cells of the proxy given by name), the checks that read the records of retail. The other checks a cell judged on the outcome may carry (``OUTCOME_CHECKS``: the declaration, the ATYP, the DoH) read the records of ours too and are read by
    ``judge_cell``, in its loop of the checks, once the outcome is green."""
    for check in cell.checks:
        if check == "exit-asked":
            found = check_exit_asked(ours.proxy_log, ours.echo_log)
            result.differences += [found] if found is not None else []
        elif check == CONNECT_NAME_CHECK:
            named = check_connect_name(ours.proxy_log, ports.hint)
            result.differences += [named] if named is not None else []
        elif check == DIRECT_UDP_CHECK:
            result.differences += check_direct_udp(ours.site_log, cell.net, ours.record.get("udp_probe"))
        elif check == DIRECT_AFTER_REFUSAL_CHECK:
            check_direct_after_refusal(cell, ours, outcome_run, result)
        elif check == ABSOLUTE_FORM_CHECK:
            result.differences += check_absolute_form(ours, outcome_run, ports, *page_of(cell, ports))
            if WORKLOADS[cell.workload].get("page_port") is not None:      # the page on port 80 writes the request as it read it: what the proxy did to it is read at the site too
                result.differences += check_site_request(ours, outcome_run)
                for run, shown in ((ours, result.readings_ours), (outcome_run, result.readings_retail)):
                    seen = site_request_of(run.site_log)
                    shown[REQUEST_SITE_COLUMN] = UNMEASURED if seen is None else site_request_text(site_request_reading(seen))
        elif check == CONNECT_REFUSED_CHECK:
            result.differences += check_connect_refused(ours, outcome_run, ports)
        elif check == NAVIGATION_ERROR_CHECK:
            check_navigation_error(cell, ours, outcome_run, result)
        elif check == NAME_ADDRESS_CHECK:
            record_name_address(result, ours.proxy_log, outcome_run.proxy_log, cell.road.name)
            if other_road_context(cell) is None:      # a cell with a second context on another road reads the questions of the name in ``judge_outcome``: ours asks for both roads in one browser, retail in two
                record_name_questions(result, [ours], [outcome_run], machine_client(cell, "windows"), measures=gateway_measures(cell, ports))
        elif check == CONNECT_FORM_CHECK:
            check_connect_form(cell, ours, outcome_run, ports, result)
        elif check == NAME_QUESTIONS_FLAT_CHECK:
            record_name_questions_flat(cell, ours, outcome_run, result)
        elif check == CONNECT_START_CHECK:
            for context, prefix, dest in connect_start_pages(cell, reads_of(cell.workload)):
                late, broken = check_connect_start(ours.record, outcome_run.record, context, dest, prefix)
                result.differences += late
                result.reference_problems += [problem for problem in broken if problem not in result.reference_problems]
                reading = navigation_connect_start(ours.record, context, dest)
                result.readings_ours[connect_start_column(prefix, dest)] = cells.UNMEASURED if reading is None else "%.0f ms" % reading
                if not prefix:
                    meter = navigation_connect_start(outcome_run.record, context, dest)
                    result.readings_retail[connect_start_column(prefix, dest)] = cells.UNMEASURED if meter is None else "%.0f ms" % meter


def class_module(cell: Cell) -> Optional[Tuple[str, Any]]:
    """``(the name of the module, the module)`` of the class of the road of ``cell`` when the registry (``_proxy_classes.modules()``) holds one and it is written; None for a cell with no class and for a class of a module outside the registry."""
    klass = cell.road.klass if cell.road is not None else ""
    if not klass:
        return None
    import _proxy_classes      # the registry imports this module only inside its functions: no cycle
    module_name = next((name for name, ids in _proxy_classes.modules().items() if klass in ids), None)
    return None if module_name is None else (module_name, _proxy_classes.load_module(module_name))


def relay_probe_module(cell: Cell) -> Optional[Any]:
    """The module of the class of ``cell`` when the laboratory probes the double of that class before the leg of ours of this cell (the module lists the cell in ``PROBED_CELLS`` and has ``probe_argv`` and ``probe_problems``: see the contract in
    ``_proxy_classes``), else None. ``test_dualstack_matrix_e2e.execute`` makes the probe for such a cell and ``verify_class_rule_fired`` judges it."""
    found = class_module(cell)
    if found is None or cell.id not in getattr(found[1], "PROBED_CELLS", ()):
        return None
    return found[1]


def verify_class_rule_fired(cell: Cell, ours: RunData, outcome_run: RunData, ports: Ports, result: CellResult) -> None:
    """The third row of ``OUTCOME_VERIFICATIONS``: the rule of the double of the class of the cell fired, in each leg that was due. A cell that is green against retail through a double whose rule never fired has proved nothing, and
    that is an error of the laboratory (``result.reference_problems``, text ``lab error: ...``), never a finding about ours.

    Only a cell whose road has a class (``cell.road.klass``) whose module the registry holds and has written (``_proxy_classes.modules()``) is read; any other cell, and a class of a module outside the registry, is left alone. The
    module of the class has ``rule_fired(cell, leg, records) -> Optional[str]`` (the contract is in the docstring of ``_proxy_classes``): ``None`` when the rule of the class fired in that leg, otherwise a text that says what
    was missing; and, where a leg by construction never sends the request the rule acts on, ``LEGS_WITHOUT_THE_REQUEST = {cell id: {leg: why}}``. For each leg (``ours``: ``ours.proxy_log``; ``retail``: ``outcome_run.proxy_log``,
    the run of retail through the same road):

    * a leg that is due and whose ``rule_fired`` gives a text is a lab error with that text;
    * a leg declared without the request whose ``rule_fired`` says the rule fired is a lab error too: the declaration is false and the leg is due;
    * a module that is registered and written and has no ``rule_fired`` is a lab error that names it;
    * a cell that its module lists in ``PROBED_CELLS`` is given the probe of the laboratory made before the leg of ours (``RunData.relay_probe``): each thing ``probe_problems`` of the module says is wrong with the double, and a probe that was not made, is a lab error too.

    HOW THE LOG TELLS THE ROADS APART. Every record the proxies write has ``proxy``, the name of its road (``Road.name``, the name of ``ProxyConfig``: ``_dualstack_proxies.Proxy._record``), and the slice of a run (``RunData.proxy_log``,
    ``slices_of``, cut by ``test_dualstack_matrix_e2e.execute`` from the marks taken at the launch of the run) holds the records of the roads of that run: the road of the cell and those of its ``contexts``. The records
    ``rule_fired`` is given are those with ``proxy`` equal to ``cell.road.name``, in the order they were written. The road of a second context that is not the road of the cell is read by ``verify_context_rule_fired``, called by
    ``judge_outcome`` with the retail run through that road."""
    found = class_module_of(cell)
    if found is None:
        return
    module_name, module = found
    klass = cell.road.klass
    rule_fired = getattr(module, "rule_fired", None)
    if not callable(rule_fired):
        result.reference_problems.append("lab error: the module %s of the class %s has no rule_fired(cell, leg, records), so nothing proves that the rule of the double fired in the cell %s" % (module_name, klass, cell.id))
        return
    if relay_probe_module(cell) is not None:
        for problem in module.probe_problems(ours.relay_probe):
            result.reference_problems.append("lab error: the probe of the laboratory of the double of the class %s, made before the leg of ours of the cell %s, says: %s" % (klass, cell.id, problem))
    without_the_request = dict(getattr(module, "LEGS_WITHOUT_THE_REQUEST", {}).get(cell.id, {}))
    for leg, run in (("ours", ours), ("retail", outcome_run)):
        records = [r for r in run.proxy_log if r.get("proxy") == cell.road.name]
        missing = rule_fired(cell, leg, records)
        shown = getattr(module, "readings", None)      # the columns a class adds to the readings of the leg (``_proxy_classes``, the contract of a module): shown, never compared
        if callable(shown):
            (result.readings_ours if leg == "ours" else result.readings_retail).update(shown(cell, leg, records))
        if leg in without_the_request:
            if missing is None:
                result.reference_problems.append("lab error: the leg %s of the cell %s is declared without the request of the class %s (%s) and the rule fired in it: the declaration is false and the leg is due"
                                                 % (leg, cell.id, klass, without_the_request[leg]))
        elif missing is not None:
            result.reference_problems.append("lab error: the rule of the class %s did not fire in the leg %s of the cell %s, so the cell proves nothing about it: %s" % (klass, leg, cell.id, missing))


def socks_proxy_resolves_names(ref: Reference) -> bool:
    """Whether the retail run ``ref`` goes through a SOCKS proxy that resolves the names: the pref that ``nsProtocolProxyService::SOCKSRemoteDNS`` reads for the version of the road (``network.proxy.socks5_remote_dns``, default true,
    for SOCKS5; ``network.proxy.socks_remote_dns``, default false, for SOCKS4: netwerk/base/nsProtocolProxyService.cpp:2135-2139, modules/libpref/init/StaticPrefList.yaml:16020-16030), from the prefs its road gives the browser
    (``cells.retail_road_prefs``, which leaves both at their defaults) and its own."""
    if ref.road is None or ref.road.kind not in (proxies.SOCKS5, proxies.SOCKS4):
        return False
    pref, default = ("network.proxy.socks5_remote_dns", True) if ref.road.kind == proxies.SOCKS5 else ("network.proxy.socks_remote_dns", False)
    return {**cells.retail_road_prefs({"kind": ref.road.kind, "host": "", "port": 0}), **dict(ref.prefs)}.get(pref, default) is True


def retail_gathering_cannot_start(ref: Reference, system: str) -> bool:
    """Whether the ICE gathering of the retail run ``ref`` cannot start on ``system``: retail on Windows, through a SOCKS proxy that resolves the names, with a workload that asks for WebRTC and does not grant the permission of capture.
    With the permission Firefox does not take the road of the default address only (``PeerConnectionImpl::GetPrefDefaultAddressOnly``, dom/media/webrtc/jsapi/PeerConnectionImpl.cpp:4592-4603: ``default_address_only |= !MediaManager::Get()->IsActivelyCapturingOrHasAPermission(winId)``), so it gathers."""
    webrtc = WORKLOADS[ref.workload]["webrtc"]
    return system == "windows" and webrtc is not None and not webrtc["permission"] and socks_proxy_resolves_names(ref)


#: The first major of retail Firefox that completes an ICE gathering that fails to start: Mozilla bug 2087632, "Complete ICE gathering when it fails to start, so end-of-candidates is still signaled" (``NrIceCtx::StartGathering`` of
#: dom/media/webrtc/transport/nricectx.cpp calls ``GatheringFailed`` on every stream before ``SignalAllStreamsFailed``; FIREFOX_161_0_RELEASE has it, FIREFOX_160_0_RELEASE does not).
FIRST_MAJOR_THAT_COMPLETES_A_FAILED_GATHERING = 161


def state_of_a_gathering_that_cannot_start(version: str) -> str:
    """The ``iceGatheringState`` that retail Firefox of ``version`` (the ``Version`` of its ``application.ini``) has when the ICE gathering cannot start."""
    return "complete" if int(version.split(".")[0]) >= FIRST_MAJOR_THAT_COMPLETES_A_FAILED_GATHERING else "new"


def no_gathering_problems(ref: Reference, record: Dict[str, Any]) -> List[str]:
    """What is wrong with the WebRTC of a retail run whose ICE gathering cannot start (``retail_gathering_cannot_start``): nothing when it was read, its gathering is the one of its version (``state_of_a_gathering_that_cannot_start``), it has no candidate, its ICE connection or its connection is ``failed`` and
    the page reported no error of the deadline. A run that waited for the deadline of the gathering is blocked, never a retail that does not start: the failure is a state the page reads at once.

    Retail 159 on Windows, through a SOCKS proxy that resolves the names and with no permission of capture, does not start the ICE gathering: its state stays ``new``, it has no candidate and its ICE connection goes to ``failed`` at once (run 50541882455, the retail
    runs behind SOCKS5 of part 2 on Windows: ``gathering`` new, no candidate, ``ice_connection`` and ``connection`` failed, no error of the deadline). With the permission of capture it gathers (PeerConnectionImpl.cpp:4592-4603).
    Why, in the code of Mozilla (FIREFOX_159_0_RELEASE): with a proxy that resolves the names the transport connects to an empty address, INADDR_ANY (netwerk/base/nsSocketTransport2.cpp:1004-1017); the SOCKS layer keeps the destination 0.0.0.0 (netwerk/socket/nsSOCKSIOLayer.cpp:226-228) and returns it as the address of the peer (:1359-1370);
    PeerConnectionImpl.cpp:4752-4777 hands it to nICEr as the target of the search for the default address; nICEr connects a UDP socket to that target (dom/media/webrtc/transport/third_party/nICEr/src/ice/ice_ctx.cpp:582-626); Windows refuses a UDP connect to 0.0.0.0
    (WSAEADDRNOTAVAIL, 10049; measured with a socket of a script, not inside the browser), so there is no default address and the gathering stops (ice_ctx.cpp:784-786, ABORT(R_FAILED)). On Linux the connect to 0.0.0.0 succeeds and the gathering of the same run completes.
    Measured on retail 159 on Windows, one page and one variable: with the name resolved by the proxy (SOCKS4 and SOCKS5) the state stays ``new``, there is no candidate and the browser's log says "ICE FAILED: Couldn't gather ICE candidates"; with the name resolved by the browser, through the same proxy, and with no proxy, the gathering completes.
    Retail 162 (bug 2087632, ``FIRST_MAJOR_THAT_COMPLETES_A_FAILED_GATHERING``) fails at the same place and then completes the gathering: run 52043218156, windows part 3, the retail runs behind SOCKS5: ``gathering`` complete, no candidate,
    ``ice_connection`` and ``connection`` failed.
    Ours gathers as the home user does, which is what the reference of a reading behind a proxy is: this is a declared difference of the retail reference on Windows behind SOCKS. The proof is the comparison of the columns of ours behind the proxy with the retail run direct, as the home user, on the same runner (``road_references`` and ``judge_cell``).
    stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared"""
    rtc = record.get("webrtc")
    state = rtc.get("gathering") if isinstance(rtc, dict) else None
    if state is None or state == UNMEASURED:
        return ["the retail run %s: the state of its ICE gathering was not read" % ref.id]
    version = record.get("retail_version")
    if not version:
        return ["the retail run %s: its version was not recorded, so what its browser does with a gathering that cannot start is not known" % ref.id]
    expected = state_of_a_gathering_that_cannot_start(version)
    problems: List[str] = []
    if state != expected or rtc.get("candidates") != []:
        problems.append("the retail run %s: its ICE gathering is %s with %d candidates, and through a SOCKS proxy that resolves the names retail %s on Windows cannot start it (%s, 0 candidates)"
                        % (ref.id, state, len(rtc.get("candidates") or []), version, expected))
    elif "failed" not in (rtc.get("ice_connection"), rtc.get("connection")):
        problems.append("the retail run %s: its ICE gathering is %s with no candidate but neither its ICE connection (%s) nor its connection (%s) is failed: retail on Windows fails them at once, so this run is blocked, not one that does not start"
                        % (ref.id, state, rtc.get("ice_connection"), rtc.get("connection")))
    problems += ["the retail run %s: %s%s" % (ref.id, e, " (blocked: a run that does not start fails at once and never waits for the deadline)" if e.startswith("webrtc: the gathering did not reach") else "")
                 for e in record.get("errors") or [] if e.startswith("webrtc:")]
    return problems


def outcome_only_references(catalogue: Optional[Sequence[Cell]] = None) -> frozenset:
    """The references of the catalogue that stand for the OUTCOME of a cell and for no reading: the ``Cell.ref_outcome`` of a cell that is not the ``ref_family``, ``ref_udp`` or ``ref_plain`` of any cell. Derived from the
    catalogue (``cells_catalogue``, or ``catalogue``), never listed by hand."""
    cells_of = cells_catalogue() if catalogue is None else catalogue
    read = {r for c in cells_of for r in (c.ref_family, c.ref_udp, c.ref_plain) if r is not None}
    return frozenset(c.ref_outcome for c in cells_of if c.ref_outcome is not None and c.ref_outcome not in read)


def refusal_control_references() -> Tuple[Reference, ...]:
    """The retail runs that are the control of a refusal whose road loads nothing (``refusal_control``) and the reference of no other cell: the only runs whose WebRTC is not asked for measured."""
    others = {ref for cell in cells_catalogue() if not refusal_control(cell) for ref in cell.references}
    return tuple(ref for ref in dict.fromkeys(cell.ref_family for cell in cells_catalogue() if refusal_control(cell)) if ref not in others)


def refusal_control_problems(ref: Reference, record: Dict[str, Any]) -> List[str]:
    """What is wrong with the retail run ``ref``, the control of a refusal whose road loads nothing (``refusal_control``): it is a broken control if it loaded any destination of its workload through the road, if one of its visits was
    not made, or if its WebRTC was measured. Every destination failed and the WebRTC is not measured is what the control says; the columns of its WebRTC are not asked for as measured."""
    values = readings(record, dests=reads_of(ref.workload), webrtc=False, kinds=("tcp",))
    problems = ["the retail run %s: %s was not measured" % (ref.id, column) for column, value in sorted(values.items()) if value == UNMEASURED]
    loaded = sorted(column[len("tcp."):] for column, value in values.items() if value.startswith("ok/"))
    if loaded:
        problems.append("the retail run %s loaded %s through the road the core refuses (SOCKS4 whose exit has only IPv6 carries no destination): the control of the refusal is broken, the road is not what the cell says it is" % (ref.id, ", ".join(loaded)))
    measured = sorted(column for column, value in webrtc_columns(record.get("webrtc")).items() if value != UNMEASURED)
    if measured:
        problems.append("the retail run %s measured its WebRTC (%s) with no page loaded through the road the core refuses: the control of the refusal is broken, the run is not the one the cell says it is" % (ref.id, ", ".join(measured)))
    return problems


def control_problems(runs: Dict[str, RunData], references: Sequence[Reference], system: Optional[str] = None) -> List[str]:
    """What is wrong with the retail runs themselves (a broken control, always red): a run that did not launch or read something, retail not reaching the sites over IPv6 on cli46 or cli6, or over IPv6 on cli4.
    ``system`` is the one the runs were made on (this one when None, ``system_name``): it decides only what the WebRTC of a run through a SOCKS proxy that resolves the names, with no permission of capture, must be (``retail_gathering_cannot_start``, ``no_gathering_problems``). A preconnect reference that only
    stands for the outcome of a cell (``outcome_only_references``) must hold the fence and the real request in the record of the site, which is what its outcome reads; that its preconnect happened (a connection to ``pre.test``
    before the fence, a question of the lab's DNS about it) is asked of the references the readings are read against only: retail through a SOCKS5 proxy that takes the name makes no preconnect."""
    system = system_name() if system is None else system
    problems: List[str] = []
    for ref in references:
        data = runs.get(ref.id)
        if data is None:
            problems.append("the retail run %s was not made: no reference to compare with" % ref.id)
            continue
        launch = data.record.get("launch") or {}
        if not launch.get("ok"):
            problems.append("the retail run %s did not launch: %s" % (ref.id, (launch.get("error") or {}).get("message", "no reason given")))
            continue
        if data.record.get("tls") != cells.TLS_RETAIL_CA:
            problems.append("the retail run %s did not import the lab's authority into its profile (tls is %s): every https visit of it would be a certificate error" % (ref.id, data.record.get("tls")))
            continue
        if ref in DIAGNOSTICS:
            continue
        if ref.road is not None and refusal_behind(ref.road) and ref in refusal_control_references():      # the control of a refusal whose road loads nothing: it is read by ``judge_cell`` (``refusal_control_problems``), not for measured readings
            continue
        if ref.executor == EXECUTOR_PRECONNECT:
            if preconnect_reading(data.site_log) == UNMEASURED:
                problems.append("the retail run %s: the fence request is not in the record of the site, so what its preconnect did was not measured" % ref.id)
            else:
                plain = plain_scheme(ref.workload)
                outcome_only = ref in outcome_only_references()
                if not outcome_only and not accepts_before(data.site_log, plain, FENCE_VISIT):
                    problems.append("the retail run %s made no connection to %s before the fence: its preconnect did not happen, so there is nothing for ours to be read against" % (ref.id, services.PRE_HOST))
                if accepts_before(data.site_log, plain, REAL_VISIT) is None:
                    problems.append("the retail run %s: the real request is not in the record of the site, so whether it used the connection of the preconnect was not measured" % ref.id)
                if not outcome_only and pre_dns_types(data) == UNMEASURED:
                    problems.append("the retail run %s: no question about %s is in the record of the lab's DNS, so what it asked was not measured" % (ref.id, services.PRE_HOST))
        gathers = not retail_gathering_cannot_start(ref, system)
        if not gathers:
            problems += no_gathering_problems(ref, data.record)
        values = readings(data.record, webrtc=gathers)
        problems += ["the retail run %s: %s was not measured" % (ref.id, column) for column, value in sorted(values.items()) if value == UNMEASURED]
        problems += ["the retail run %s: %s is %s" % (ref.id, column, value) for column, value in sorted(values.items()) if cells.is_blocked(value)]
        if ref.road is None and ref.net in UDP_NETWORKS and WORKLOADS[ref.workload]["h3_visits"] > 0:
            for column, value in sorted(values.items()):
                if column.startswith("tcp.") and column[4:] not in IPV6_LITERAL_DESTINATIONS and value.startswith("ok/") and not values.get("h3." + column[4:], "").startswith("h3/"):
                    problems.append("the retail run %s reached %s and never over HTTP/3 (%s is %s) on a network that carries UDP, from a server that serves Alt-Svc: the h3 columns prove nothing"
                                    % (ref.id, column[4:], "h3." + column[4:], values.get("h3." + column[4:])))
        if ref.workload != "standard" or ref.road is not None:
            continue
        if ref.net in ("cli46", "cli6") and not values.get("tcp.lit6", "").startswith("ok/6"):
            problems.append("retail does not reach the IPv6 literal over IPv6 on %s (tcp.lit6 is %s): the lab or the retail build is broken" % (ref.net, values.get("tcp.lit6")))
        if ref.net in ("cli46", "cli6") and not values.get("tcp.dual", "").startswith("ok/6"):
            problems.append("retail does not prefer IPv6 for the dual name on %s (tcp.dual is %s)" % (ref.net, values.get("tcp.dual")))
        if ref.net == "cli4" and values.get("tcp.lit6") != "error":
            problems.append("retail reaches the IPv6 literal from the IPv4-only network cli4 (tcp.lit6 is %s): the lab leaks IPv6 into it" % values.get("tcp.lit6"))
    return problems


# ---------------------------------------------------------------------------------------------------------------------------------------------- the known differences
# stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared

KNOWN_KEYS = ("cell", "signature", "why", "closes")
#: ``until_engine`` is the number of the first engine that closes the difference: an entry that has it declares nothing for an engine at or after that number (the difference is red there if it is seen, and
#: the entry is not "no longer seen"); an entry without it holds for every engine. It is explicit, never read from the text of ``closes``.
#: ``os`` is the one system the entry holds on, ``linux`` or ``windows`` (``OS_VALUES``): on the other system the entry declares nothing (the difference is red there if it is seen, and the entry is not "no
#: longer seen"); an entry without it holds on every system. It is explicit, and a difference that one system has and the other does not is declared with it.
#: ``reference`` marks a difference that exists only because the retail of the lab is not the machine declared: its one value is ``windows-below-22000`` (the retail runs on Windows Server 2022, build 20348, ``IsWin11OrLater``
#: false; the machine declared is Windows 11), and it needs ``os`` ``windows``. ``known_problems`` admits such an entry although main lacks it, and ``judge`` makes it red on a host of build ``WINDOWS_11_BUILD`` or more
#: (the reference moved to a newer Windows: delete the entry). It is not part of the identity (cell, signature, os).
#: ``may_be_absent`` (only the value true, and only with ``until_engine``) says that the difference is there or it is not, and both are fine: a run where the entry's difference is not seen is NOT "no longer seen" (the lookup of a context after the first may find its answer
#: ready, so the page of the context reads a phase of lookup in one run and none in the next). Any other reading of the same column (another signature), another cell and another system are red as before. It is not part of the identity (cell, signature, os).
OPTIONAL_KEYS = ("until_engine", "os", "reference", "may_be_absent")
OS_VALUES = ("linux", "windows")
REFERENCE_VALUES = ("windows-below-22000",)
WINDOWS_11_BUILD = 22000
FIRST_UNTIL_ENGINE = 74
#: The form of ``closes``: the number of the engine that closes the difference, a colon, one space, the line.
CLOSES_FORM = re.compile(r"([0-9]+): (.*\S.*)", re.DOTALL)


def read_known(path: Path = KNOWN_PATH) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def system_name() -> str:
    """The system this process runs on, as the entries of the known file name it: ``windows`` or ``linux``."""
    return "windows" if sys.platform == "win32" else "linux"


def host_windows_build() -> Optional[int]:
    """The build of the Windows this process runs on (``sys.getwindowsversion().build``, the real one), None on another system. Only the leg that launches the retail asks it (``World.windows_build``): the judge
    reads the build from the result of the leg, never from its own process."""
    return sys.getwindowsversion().build if sys.platform == "win32" else None


def leg_problems(platform: str, windows_build: Optional[int]) -> List[str]:
    """What is wrong with the result of a leg itself: a Windows leg that did not record the build of its host cannot say whether the entries with a ``reference`` still hold, which is a fault of the lab."""
    if platform == "windows" and windows_build is None:
        return ["the Windows leg did not record the build of its host (World.windows_build, tests/test_dualstack_matrix_e2e.py): the entries with a reference cannot be judged; "
                "correct the lab so that the leg reads it with host_windows_build"]
    return []


def entry_applies(entry: Dict[str, Any], engine: Optional[int] = None, system: Optional[str] = None) -> bool:
    """Whether ``entry`` declares its difference for ``engine`` (the one the installed core is sealed to when None, ``engine_number``) on ``system`` (this one when None, ``system_name``): an entry with
    ``until_engine`` does not, from that engine on, and an entry with ``os`` does not on the other system."""
    until = entry.get("until_engine")
    if until is not None and (engine_number() if engine is None else engine) >= until:
        return False
    only = entry.get("os")
    return only is None or only == (system_name() if system is None else system)


def known_problems(raw: Any, cell_ids: Sequence[str], main: Optional[Dict[str, Any]], main_status: str = "present",
                   main_unjudged: Optional[Dict[str, Tuple[str, ...]]] = None) -> List[str]:
    """What is wrong with the file of known differences ``raw``: its shape, an entry without a reason, a cell the catalogue lacks, a difference nobody can declare (one that was not measured), a duplicate,
    and (``main`` is the file of ``origin/main``, None when main has none) an entry main does not have: the file may only shorten, and the pull request that introduces it is free. An entry is
    (cell, signature, os): one that adds, drops or changes ``os`` against main's is not main's, so it is a new entry, never a shortening. Two exceptions: an entry on a column that main did not judge on
    that cell (``main_unjudged``, from ``main_unjudged_slots``: the slots main does not judge for each cell or diagnosis of its catalogue; a cell it lacks has none judged; None admits nothing), and an entry with
    a valid ``reference`` (a difference of the lab's retail, closed by ``judge`` when the host is Windows 11).
    stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    """
    if main_status == "unknown":
        return ["the file of main cannot be read (%s is not in this checkout): fetch it with `git fetch --no-tags --depth=1 origin main:refs/remotes/origin/main`" % MAIN_REF]
    problems: List[str] = []
    entries = raw.get("differences") if isinstance(raw, dict) and set(raw) == {"differences"} else None
    if not isinstance(entries, list):
        return ["%s must be {\"differences\": [...]}, one entry (%s) per difference" % (KNOWN_RELATIVE, ", ".join(KNOWN_KEYS))]
    seen: List[Tuple[str, str, Optional[str]]] = []
    of_the_lab: set = set()      # (cell, signature, os) of the entries with a valid ``reference``
    for index, entry in enumerate(entries):
        where = "%s entry %d" % (KNOWN_RELATIVE, index)
        if not isinstance(entry, dict) or not set(KNOWN_KEYS) <= set(entry) <= set(KNOWN_KEYS + OPTIONAL_KEYS):
            problems.append("%s must have exactly the keys %s (and may have %s)" % (where, ", ".join(KNOWN_KEYS), ", ".join(OPTIONAL_KEYS)))
            continue
        if "until_engine" in entry and (type(entry["until_engine"]) is not int or entry["until_engine"] < FIRST_UNTIL_ENGINE):
            problems.append("%s: until_engine must be an integer of at least %d (the number of the engine that closes the difference), not %r" % (where, FIRST_UNTIL_ENGINE, entry["until_engine"]))
        if "may_be_absent" in entry and (entry["may_be_absent"] is not True or "until_engine" not in entry):
            problems.append("%s: may_be_absent must be true and only on an entry that has until_engine (a difference that may or may not be seen is declared until the engine that closes it), not %r with until_engine %r: write true with until_engine, or take the key out"
                            % (where, entry["may_be_absent"], entry.get("until_engine")))
        if "os" in entry and entry["os"] not in OS_VALUES:
            problems.append("%s: os must be one of %s (the one system the entry holds on; without it the entry holds on both), not %r" % (where, " or ".join(OS_VALUES), entry["os"]))
        if "reference" in entry:
            if entry["reference"] not in REFERENCE_VALUES or entry.get("os") != "windows":
                problems.append("%s: reference must be one of %s and only on an entry with os windows (a difference of the retail of the lab, Windows Server 2022, that Windows 11 does not have), not %r with os %r: "
                                "write one of them with os windows, or take the key out" % (where, " or ".join(REFERENCE_VALUES), entry["reference"], entry.get("os")))
            else:
                of_the_lab.add((entry["cell"], entry["signature"], "windows"))
        for key in KNOWN_KEYS:
            if not isinstance(entry[key], str) or not entry[key].strip():
                problems.append("%s: %s is empty: say why the difference is known and which line of the list of 74 closes it" % (where, key))
        closes = entry["closes"]
        form = CLOSES_FORM.fullmatch(closes) if isinstance(closes, str) else None
        if isinstance(closes, str) and closes.strip() and (form is None or int(form.group(1)) < FIRST_UNTIL_ENGINE):
            problems.append("%s: closes must be \"<engine>: <line>\", the number of the engine (an integer of at least %d) that closes the difference, a colon, one space and the line of its list, not %r" % (where, FIRST_UNTIL_ENGINE, closes))
        elif form is not None and type(entry.get("until_engine")) is int and entry["until_engine"] >= FIRST_UNTIL_ENGINE and entry["until_engine"] != int(form.group(1)):
            problems.append("%s: until_engine %d is not the engine number of closes (%d): write the same number in both" % (where, entry["until_engine"], int(form.group(1))))
        if entry["cell"] not in cell_ids:
            problems.append("%s: the cell %r is not in the catalogue (tests/_dualstack_matrix.py cells_catalogue)" % (where, entry["cell"]))
        if UNMEASURED in str(entry["signature"]):
            problems.append("%s: a difference that was not measured cannot be declared" % where)
        if is_time_column(str(entry["signature"]).split(" ", 1)[0]):
            problems.append("%s: a difference of the time of a page (%s) cannot be declared: the page waited, or the load is not shown to be small, and that is a defect to correct, not a difference to wait for" % (where, str(entry["signature"]).split(" ", 1)[0]))
        key_pair = (entry["cell"], entry["signature"])
        only = entry.get("os")
        if any(c == key_pair[0] and s == key_pair[1] and (o is None or only is None or o == only) for c, s, o in seen):      # two entries that hold on the same system
            problems.append("%s: %r is declared twice" % (where, key_pair))
        seen.append((key_pair[0], key_pair[1], only))
    if main is not None:
        theirs = {(e.get("cell"), e.get("signature"), e.get("os")) for e in main.get("differences", []) if isinstance(e, dict)}
        for cell_id, signature, only in seen:
            if (cell_id, signature, only) not in theirs:
                if (cell_id, signature, only) in of_the_lab:
                    continue      # a difference of the retail of the lab: ``judge`` closes it when the host is Windows 11
                if main_unjudged is not None and (cell_id not in main_unjudged or slot_of(signature.split(" ", 1)[0].split("/")[-1]) in main_unjudged[cell_id]):
                    continue      # main did not judge this column on this cell: the entry shortens nothing
                problems.append("%s: (%s, %s%s) is not in the file of main: this file may only shorten, a new difference (or one that adds, drops or changes its os) is fixed in the product, not declared"
                                % (KNOWN_RELATIVE, cell_id, signature, "" if only is None else ", os %s" % only))
    return problems


def main_known(run: Callable[..., "subprocess.CompletedProcess[str]"] = subprocess.run, root: Path = ROOT, environ: Optional[Dict[str, str]] = None) -> Tuple[str, Optional[Dict[str, Any]]]:
    """``(status, the file of main)``: ``present``, ``absent`` (main has no such file: the pull request that introduces it is free) or ``unknown`` (``origin/main`` is not in this checkout). The variable
    ``DUALSTACK_MAIN_KNOWN`` names a copy of main's file, or ``absent``, for a job that has no git history."""
    env = os.environ if environ is None else environ
    given = env.get(MAIN_FILE_VARIABLE)
    if given:
        return ("absent", None) if given == "absent" else ("present", json.loads(Path(given).read_text(encoding="utf-8")))
    have = run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", MAIN_REF], capture_output=True, text=True)
    if have.returncode != 0:
        return "unknown", None
    shown = run(["git", "-C", str(root), "show", "%s:%s" % (MAIN_REF, KNOWN_RELATIVE)], capture_output=True, text=True)
    if shown.returncode != 0:
        return "absent", None
    return "present", json.loads(shown.stdout)


#: Run in a process of its own, in the tree of main's tests: the slots main does not judge for each id of its catalogue (``unjudged_slots``; none where main has no such function: it judges everything).
_MAIN_UNJUDGED_SCRIPT = """
import json, sys
sys.path.insert(0, sys.argv[1])
import _dualstack_matrix as main
cells = main.cells_catalogue()
slots = {c.id: list(main.unjudged_slots(c)) if hasattr(main, "unjudged_slots") else [] for c in cells}
ids = main.judged_ids() if hasattr(main, "judged_ids") else [c.id for c in cells]
print(json.dumps({i: slots.get(i, []) for i in ids}))
"""


def main_unjudged_slots(run: Callable[..., "subprocess.CompletedProcess"] = subprocess.run, root: Path = ROOT, environ: Optional[Dict[str, str]] = None) -> Tuple[str, Optional[Dict[str, Tuple[str, ...]]]]:
    """``(status, {id: the slots main does not judge there})``, computed from the code of ``origin/main`` (its tests and scripts are extracted to a temporary folder and its ``_dualstack_matrix`` is asked in a process of its own),
    never from a list: ``present``, ``absent`` (main has no matrix: every cell is new, the table is empty) or ``unknown`` (``origin/main`` is not in this checkout, or its matrix cannot be read). The variable
    ``DUALSTACK_MAIN_UNJUDGED`` names a copy of the table as JSON, or ``absent``, for a job that has no git history."""
    env = os.environ if environ is None else environ
    given = env.get(MAIN_UNJUDGED_VARIABLE)
    if given:
        return ("absent", {}) if given == "absent" else ("present", {k: tuple(v) for k, v in json.loads(Path(given).read_text(encoding="utf-8")).items()})
    if run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", MAIN_REF], capture_output=True).returncode != 0:
        return "unknown", None
    if run(["git", "-C", str(root), "cat-file", "-e", "%s:tests/_dualstack_matrix.py" % MAIN_REF], capture_output=True).returncode != 0:
        return "absent", {}
    archive = run(["git", "-C", str(root), "archive", "--format=tar", MAIN_REF, "tests", "scripts"], capture_output=True)
    if archive.returncode != 0:
        return "unknown", None
    import io
    import tarfile
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tree:
            tree.extractall(folder, filter="data")
        asked = run([sys.executable, "-c", _MAIN_UNJUDGED_SCRIPT, str(Path(folder) / "tests")], capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    if asked.returncode != 0 or not asked.stdout.strip():
        return "unknown", None
    return "present", {k: tuple(v) for k, v in json.loads(asked.stdout.strip().splitlines()[-1]).items()}


@dataclass
class Verdict:
    rows: List[Dict[str, Any]] = field(default_factory=list)
    red: List[str] = field(default_factory=list)
    #: One line for each declared difference, whatever else is red: ``seen``, ``not seen``, or ``not judged`` with the reason, so the calibration of the file reads in one look.
    known: List[Dict[str, Any]] = field(default_factory=list)


#: How many more times a cell is read, in the same job, when one of its declared differences is not in the reading of it. A reading that sees a difference shows it is there; one that does not shows nothing, because a
#: difference can come from a race inside the browser that this reading did not hit (connect-5s-contexts, third context, run 51953217757). So "no longer seen" is said only when none of the readings has it.
MORE_LOOKS = 3


def declared_not_shown(result: CellResult, known: Sequence[Dict[str, Any]], perimeter: Perimeter = Perimeter(), engine: Optional[int] = None, system: Optional[str] = None) -> List[str]:
    """The signatures ``known`` declares for the cell of ``result`` that this one reading does not have: the ones ``judge`` would call "no longer seen" on it alone (an entry that applies and is not ``may_be_absent``,
    of a column the system reads). Empty for a reading whose browser did not launch: nothing was read there."""
    if any(d.column == "launch" for d in result.differences):
        return []
    shown = {d.signature for d in result.differences}
    return [e["signature"] for e in known
            if e["cell"] == result.cell and e["signature"] not in shown and entry_applies(e, engine, system) and e.get("may_be_absent") is not True
            and slot_of(str(e["signature"]).split(" ", 1)[0].split("/")[-1]) not in perimeter.skip_slots]


def judge(results: Sequence[CellResult], known: Sequence[Dict[str, Any]], perimeters: Dict[str, Perimeter], executed: Sequence[str], engine: Optional[int] = None, system: Optional[str] = None,
          host_build: Optional[int] = None, more_looks: Optional[Dict[str, Sequence[CellResult]]] = None) -> Verdict:
    """The one verdict "same outcome as retail": red for a difference no entry declares, a difference that cannot be declared (not measured), a reference that was not measured, and an entry of a cell
    that ran whose difference is no longer seen. ``perimeters`` says which slots a system could not read (an entry of such a column is not judged there). An entry the engine under test has closed
    (``until_engine``, see ``entry_applies``; ``engine`` is ``engine_number`` when None) and an entry of the other system (``os``; ``system`` is ``system_name`` when None) declare nothing. An entry that applies and has a ``reference`` is red, seen or not, on a host of Windows build ``WINDOWS_11_BUILD`` or more (``host_build``, the build of the Windows of the leg that
    ran, None where there is none: nothing is read from this process): the retail of the lab is no longer below it, so the entry goes. ``more_looks`` has, by cell, the other readings of a cell whose first reading (the one
    of ``results``) did not have one of its declared differences (``declared_not_shown``, ``MORE_LOOKS``): a declared difference that any reading has is seen, one that no reading has is "no longer seen"; a difference no
    entry declares, or a broken reference, is red in whichever reading it is, and said once.
    stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared"""
    verdict = Verdict()
    known = [e for e in known if entry_applies(e, engine, system)]
    for entry in known:
        if "reference" in entry and host_build is not None and host_build >= WINDOWS_11_BUILD:
            verdict.red.append("cell %s: the entry %r has the reference %s, and the build of Windows of this host is %d, at or above %d. Where: %s. How: delete the entry, the reference of the lab is not below %d anymore"
                               % (entry["cell"], entry["signature"], entry["reference"], host_build, WINDOWS_11_BUILD, KNOWN_RELATIVE, WINDOWS_11_BUILD))
    index = {(e["cell"], e["signature"]): e for e in known}
    used: set = set()
    seen: set = set()
    more = more_looks or {}
    looks_of = [(result, [result, *more.get(result.cell, ())]) for result in results]
    not_launched = {result.cell for result, looks in looks_of if any(d.column == "launch" for look in looks for d in look.differences)}      # nothing else was read there: nothing is "no longer seen"
    shown_in: Dict[Tuple[str, str], Set[int]] = {}      # the readings of its cell each declared difference was seen in
    for result, looks in looks_of:
        said: Set[str] = set()      # the problems and the signatures an earlier reading of the cell already has
        for number, look in enumerate(looks, 1):
            which = "" if number == 1 else " (look %d of %d)" % (number, len(looks))
            for problem in look.reference_problems:
                if problem in said:
                    continue
                if problem.startswith("he.control ") and "answers go through" in problem:      # the browser-part problems of ``heorder.control`` name the DNS path (``answers_by_path``); the lab-side ones do not
                    suffix = ("control broken: no finding about ours; the answers of the lab's DNS reach the browser through the DNS path of the client machine named in the line, which the lab sets at its build "
                              "(tests/_dualstack_lab.py, WindowsLab); correct that path")
                else:
                    suffix = "control broken: no finding about ours; correct the lab or the retail build"
                verdict.red.append("cell %s%s: %s (%s)" % (result.cell, which, problem, suffix))
            for difference in look.differences:
                key = (result.cell, difference.signature)
                entry = index.get(key)
                if entry is not None:
                    used.add(key)      # seen, or not measured: either way it is not also "no longer seen"
                if entry is not None and not difference.unmeasured and not is_time_column(difference.column):      # the time of a page is never declared (``check_connect_start``)
                    seen.add(key)
                    shown_in.setdefault(key, set()).add(number)
                    if difference.signature not in said:
                        verdict.rows.append({"cell": result.cell, "column": difference.column, "signature": difference.signature, "status": "declared", "why": entry["why"], "closes": entry["closes"]})
                    continue
                if difference.signature in said:
                    continue
                status = "unmeasured" if difference.unmeasured else "differs"
                verdict.rows.append({"cell": result.cell, "column": difference.column, "signature": difference.signature, "status": status})
                if entry is not None and is_time_column(difference.column):
                    verdict.red.append("cell %s%s: the entry %r declares the time of a page, and that cannot be declared (%s). Where: %s. How: delete the entry and correct the product" % (result.cell, which, difference.signature, status, KNOWN_RELATIVE))
                verdict.red.append("cell %s%s: %s [%s]. Where: the browser of the cell (tests/_dualstack_matrix.py, cell %s)%s. How: correct the product so that it reads what retail reads; only a difference "
                                   "the product cannot close yet is declared, in %s with its why and the line of the list of 74 that closes it (the file may only shorten against main)"
                                   % (result.cell, which, difference.signature, status, result.cell, "; the UDP of the cell, in the run of ours: " + look.udp_where if look.udp_where else "", KNOWN_RELATIVE))
            said.update(look.reference_problems)
            said.update(d.signature for d in look.differences)
    for entry in known:
        cell_id = entry["cell"]
        column = str(entry["signature"]).split(" ", 1)[0]
        if (cell_id, entry["signature"]) in seen:
            state = "seen"
        elif cell_id not in executed:
            state = "not judged: the cell did not run in this part or on this system"
        elif cell_id in not_launched:
            state = "not judged: the browser of the cell did not launch"
        elif slot_of(column.split("/")[-1]) in perimeters.get(cell_id, Perimeter()).skip_slots:
            state = "not judged: the column is of a slot this system cannot read"
        elif (cell_id, entry["signature"]) in used:
            state = "not judged: the column was not measured"
        else:
            state = "not seen"
        item = {"cell": cell_id, "signature": entry["signature"], "closes": entry["closes"], "status": state}
        if more.get(cell_id):
            item.update(looks=1 + len(more[cell_id]), seen_in=len(shown_in.get((cell_id, entry["signature"]), ())))
        verdict.known.append(item)
    for entry in known:
        cell_id = entry["cell"]
        if cell_id not in executed or (cell_id, entry["signature"]) in used or cell_id in not_launched or entry.get("may_be_absent") is True:      # ``may_be_absent``: both a run that sees it and one that does not are fine
            continue
        slot = slot_of(str(entry["signature"]).split(" ", 1)[0].split("/")[-1])
        if slot in perimeters.get(cell_id, Perimeter()).skip_slots:
            continue
        verdict.rows.append({"cell": cell_id, "column": entry["signature"].split(" ", 1)[0], "signature": entry["signature"], "status": "no longer seen", "why": entry["why"], "closes": entry["closes"]})
        readings = " in any of the %d looks of the cell" % (1 + len(more[cell_id])) if more.get(cell_id) else ""
        # Each known difference is measured against retail in the same run: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
        verdict.red.append("cell %s: the known difference %r is no longer seen%s (%s). Where: %s. How: delete the entry, the product closed it (a known difference that is not seen anymore fails the gate)"
                           % (cell_id, entry["signature"], readings, entry["closes"], KNOWN_RELATIVE))
    return verdict


# ---------------------------------------------------------------------------------------------------------------------------------------------- the report

SUMMARY_COLUMNS = ("v6 declared (ours vs expected)", "tcp.dual", "tcp.v6only", "tcp.lit6", "IPv6 srflx", "zone")


def _srflx6(value: Optional[str]) -> str:
    return "-" if value is None else "yes" if "srflx/udp/6/" in value else "no"


def summary_rows(report: Dict[str, Any]) -> List[Dict[str, str]]:
    """The line of issue 651 for each cell of the report, ours against retail: the v6 the session declared against what the road gives, ``tcp.dual``, ``tcp.v6only`` and ``tcp.lit6`` (ours vs retail), whether a
    server-reflexive candidate over IPv6 was gathered (ours vs retail), and the zone (``ok`` or ours against the expected one). A cell has a dash where it does not read the column."""
    rows: List[Dict[str, str]] = []
    for cell_id, item in report["cells"].items():
        ours, retail = item.get("readings_ours") or {}, item.get("readings_retail") or {}
        try:
            cell = cell_by_id(cell_id)
        except KeyError:
            cell = None
        v6 = item.get("declared_v6")
        wanted = None if cell is None or cell.expect_v6 is None else int(cell.expect_v6)
        zone = "-"
        if cell is not None and "zone" in cell.checks:
            zone = "ok"
            for r in item.get("rows") or []:
                if r["signature"].startswith("zone.timezone"):
                    zone = r["signature"].split(" ", 1)[1]
        row = {"cell": cell_id, SUMMARY_COLUMNS[0]: "%s vs %s" % ("?" if v6 is None else v6, "-" if wanted is None else wanted)}
        for column in SUMMARY_COLUMNS[1:4]:
            row[column] = "%s vs %s" % (ours.get(column, "-"), retail.get(column, "-")) if column in ours else "-"
        row[SUMMARY_COLUMNS[4]] = "%s vs %s" % (_srflx6(ours.get("webrtc.reflexive")), _srflx6(retail.get("webrtc.reflexive"))) if "webrtc.reflexive" in ours else "-"
        row[SUMMARY_COLUMNS[5]] = zone
        rows.append(row)
    return rows


def render_markdown(report: Dict[str, Any]) -> str:
    """The report of a part as Markdown: the verdict, then one line per cell with its references and what differs."""
    lines = ["## Dual-stack matrix: our browser against retail 162 (part %s, %s)" % (report["part"], report["platform"]), "",
             "Verdict: **%s**" % ("same as retail, but for the declared differences" if not report["red"] else "RED (%d)" % len(report["red"])), ""]
    if report.get("mozilla_unreachable"):
        lines += ["Mozilla was made unreachable from the runner for this run (the input mozilla_unreachable of the dispatch; the names and addresses blocked: mozilla-unreachable.json).", ""]
    lines += ["The line of issue 651, ours vs retail:", "", "| cell | " + " | ".join(SUMMARY_COLUMNS) + " |", "|---|" + "---|" * len(SUMMARY_COLUMNS)]
    lines += ["| %s | %s |" % (row["cell"], " | ".join(row[c] for c in SUMMARY_COLUMNS)) for row in summary_rows(report)] + [""]
    lines += ["- RED: %s" % text for text in report["red"]] + [""]
    lines += ["| cell | retail reference | status | differences |", "|---|---|---|---|"]
    for cell_id, item in report["cells"].items():
        differences = "; ".join("%s%s" % (r["signature"], " (declared: %s)" % r["closes"] if r["status"] == "declared" else "") for r in item["rows"]) or "none"
        lines.append("| %s | %s | %s | %s |" % (cell_id, ", ".join(item["references"]), item["status"], differences.replace("|", "\\|")))
    if report.get("known"):
        lines += ["", "Declared differences (calibration):", "", "| cell | signature | status |", "|---|---|---|"]
        lines += ["| %s | %s | %s |" % (k["cell"], k["signature"].replace("|", "\\|"), k["status"] + (" (in %d of %d looks)" % (k["seen_in"], k["looks"]) if "looks" in k else "")) for k in report["known"]]
    if "second_looks" in report:
        again = report["second_looks"]
        # How often a declared difference was not in the first reading of its cell: a difference that begins to come and go shows here.
        # stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
        lines += ["", "Second looks: %d cell%s read again because a declared difference was not in the first reading%s" % (
            len(again), "" if len(again) == 1 else "s", ": " + ", ".join(sorted(again)) + "." if again else ".")]
    if report["os_perimeter"]:
        lines += ["", "Not run on this system (why_os):", ""] + ["- %s: %s (%s)" % (cell_id, "; ".join(key for key, _w, _c in why), "; ".join(c for _k, _w, c in why)) for cell_id, why in report["os_perimeter"].items()]
    asked = [(cell_id, item["readings_ours"]) for cell_id, item in report["cells"].items() if "dns.names" in (item.get("readings_ours") or {})]
    if asked:
        lines += ["", "Names our browser asked the lab's DNS (reported, never judged):", "", "| cell | dns.names | dns.other_types |", "|---|---|---|"]
        lines += ["| %s | %s | %s |" % (cell_id, ours["dns.names"],ours.get("dns.other_types", "-")) for cell_id, ours in asked]
    stun = [(cell_id, item["webrtc.stun"]) for cell_id, item in report["cells"].items() if item.get("webrtc.stun")]
    if stun:
        lines += ["", "STUN server of each server-reflexive candidate (reported, never judged):", "", "| cell | ours | retail |", "|---|---|---|"]
        lines += ["| %s | %s | %s |" % (cell_id, both["ours"].replace("|", "\\|"), both["retail"].replace("|", "\\|")) for cell_id, both in stun]
    if "names_structure" in report:
        structure = report["names_structure"]
        outside = report.get("names_asked_outside_the_zone") or []
        lines += ["", "Names: the structure that closes the lab reads %s (set by %s); %d name%s asked of the lab's DNS or its trap that its zone does not have, refused (reported, never red)." % (
            "as the plan says" if not structure["problems"] else "RED (%d)" % len(structure["problems"]), structure["set_by"], len(outside), "" if len(outside) == 1 else "s")]
    lines += ["", "Diagnosis (reported, never judged):", "", "```json", json.dumps(report["diagnosis"], indent=2, sort_keys=True), "```", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the two executors that are this module's

def _launch(side: str, case: Dict[str, Any], record: Dict[str, Any], stack: contextlib.ExitStack) -> Optional[cells.Opened]:
    """The launch of ``run_side`` of the cells (the environment of the case, a launch that fails is a record and no visit)."""
    record["prefs_that_differ"] = cells.side_prefs(side, case)
    record["road"] = cells.road_record(case["road"])
    record["declaration"] = case["declaration"]
    if case["ca_bundle"]:
        record["tls"] = cells.TLS_WITH_CA.get(side, record["tls"])
    stack.enter_context(mock.patch.dict(os.environ, cells.cell_environment(case, side), clear=True))
    try:
        opened = cells.OPENERS[side](stack, case)
    except Exception as failure:      # noqa: BLE001  a refusal of the core is the cell's reading: its class and message, no visit
        record["launch"] = {"ok": False, "error": cells.error_of(failure)}
        return None
    record["launch"] = {"ok": True, "error": None}
    return opened


def plain_page_url(port: int) -> str:
    """The URL of the plain-HTTP visit of E2: the dual name over ``http`` at ``port`` (written in the URL unless it is the default port of ``http``, 80) and ``?v=1``."""
    host = lab.destination_host("dual")
    return urllib.parse.urlunsplit(("http", host if port == services.HTTP_PORT else "%s:%d" % (host, port), services.FAMILY_PATH, "v=1", ""))


def run_plain(side: str, raw: Dict[str, Any], echo_port: int) -> Dict[str, Any]:
    """The plain-HTTP visit of E2: the dual name over ``http`` at the port of the lab's plain echo, on the default context of ``side``; at the port the case names (``plain_port``: the workload ``plain-80``, port 80, which the URL does not write) when it names one."""
    record = cells.new_record(side, str(raw.get("name")))
    case = cells.parse_case(raw, side)
    port = case.get("plain_port", echo_port)
    with contextlib.ExitStack() as stack:
        opened = _launch(side, case, record, stack)
        if opened is None:
            return record
        url = plain_page_url(port)
        row = cells.read_visit(opened.default, cells.DEFAULT_CONTEXT, "dual", 1, url, record["errors"])
        if row["protocol"] in (None, UNMEASURED):
            row["protocol"] = "h1"
        record["visits"].append(row)
    return record


def run_preconnect(side: str, raw: Dict[str, Any], site_log: Path) -> Dict[str, Any]:
    """The preconnect cell: load the page of the dual name that carries ``<link rel="preconnect">`` for ``pre.test`` (``https`` at the port of the site, or a page of ``http`` that names ``http://pre.test`` at the port of
    the plain site when the case has ``plain_port``), wait until the record holds the connection of the preconnect (or for the
    deadline: a browser that makes none is what the cell reads), then the document itself makes a request to its own origin (the fence, ``?v=99``) and the executor waits until the record holds it, then the document asks ``pre.test`` for
    the real request the preconnect was made for (a subresource, ``?v=98``) and the executor waits until the record holds that one. The record of the site is written in the order of the events, so what the page's preconnect did before the fence is in it by then, and what the
    browser had opened when the real request arrived is in it by the second; the cell reads it (``check_preconnect_readings``)."""
    record = cells.new_record(side, str(raw.get("name")))
    case = cells.parse_case(raw, side)
    case["prefs"] = {**ONE_ATTEMPT_AT_A_TIME, **case["prefs"]}      # ours and retail: what is counted is what the page asks for, not how fast the machine opens a connection
    with contextlib.ExitStack() as stack:
        opened = _launch(side, case, record, stack)
        if opened is None:
            return record
        tab = opened.default
        plain = case.get("plain_port")
        scheme, page_port, pre_port, page = (("http", case["plain_page_port"], plain, services.PRECONNECT_PLAIN_PATH) if plain
                                             else ("https", raw["site_port"], raw["site_port"], services.PRECONNECT_PATH))

        def url(host: str, port: int, path: str, visit: int) -> str:
            return urllib.parse.urlunsplit((scheme, "%s:%d" % (host, port), path, "v=%d" % visit, ""))

        def ahead() -> int:
            own = {"service": "plain"} if plain else {"service": "site", "transport": "tcp", "host": services.PRE_HOST}
            return sum(1 for r in lab.read_jsonl(site_log) if r.get("event") in (("accept",) if plain else NAMED_BY) and all(r.get(key) == value for key, value in own.items()))

        dual = lab.destination_host("dual")
        opened_before = ahead()
        problem = tab.goto(url(dual, page_port, page, 1))
        if problem is not None:
            record["errors"].append("the preconnect page did not load: %s" % cells.redact(problem))
        # the connection of the preconnect takes a name and a handshake, the fence one request on a connection already open: the fence waits for the connection, or for the deadline when the browser makes none (the cell reads which)
        wait_until(lambda: ahead() > opened_before, cells.SETTLE_DEADLINE_S, tab.pause)

        def requests(visit: int) -> int:
            return sum(1 for r in lab.read_jsonl(site_log) if r.get("event") == "request" and r.get("query") == "?v=%d" % visit)

        def ask_and_wait(script: str, address: str, visit: int, what: str) -> None:
            before = requests(visit)      # the record is shared by every run of the lab: only a request that arrives after this one counts
            _value, failure = cells.safe_eval(tab, script % json.dumps(address))
            if failure is not None:
                record["errors"].append("the %s request was not made: %s" % (what, failure))
            elif not wait_until(lambda: requests(visit) > before, cells.SETTLE_DEADLINE_S, tab.pause):
                record["errors"].append("%s the %s request (?v=%d) did not reach the site's record within the guard of %d s (the connections of the preconnect seen since the page: %d)"
                                        % (cells.BLOCKED, what, visit, cells.SETTLE_DEADLINE_S, ahead() - opened_before))

        ask_and_wait(FENCE_REQUEST_JS, url(dual, page_port, services.FAMILY_PATH, FENCE_VISIT), FENCE_VISIT, "fence")
        ask_and_wait(REAL_REQUEST_JS, url(services.PRE_HOST, pre_port, services.FAMILY_PATH, REAL_VISIT), REAL_VISIT, "real")
    return record


def run_context_session(raw: Dict[str, Any]) -> Dict[str, Any]:
    """C: the session (zone, language) a context with a proxy of its own reads, with the family its visit arrived by. ``record["extra"]`` holds them (the cells read the session of the default tab only)."""
    record = cells.new_record("ours", str(raw.get("name")))
    case = cells.parse_case(raw, "ours")
    with contextlib.ExitStack() as stack:
        opened = _launch("ours", case, record, stack)
        if opened is None:
            return record
        context = case["contexts"][0]
        tab = opened.new_tab(context["road"])
        row = cells.read_visit(tab, context["name"], "dual", 1, cells.visit_url(case, "dual", 1), record["errors"])
        record["visits"].append(row)
        value, problem = cells.safe_eval(tab, cells.SESSION_JS)
        session = value if isinstance(value, dict) else {}
        record["extra"] = {"timezone": session.get("timezone", UNMEASURED), "language": session.get("language", UNMEASURED), "family": row.get("family")}
        if problem is not None:
            record["errors"].append("session: not read: %s" % problem)
    return record


def main(argv: Optional[Sequence[str]] = None) -> int:
    """``plan --parts N --platform linux|windows`` prints the division in N parts (``plan_parts``) and exits; ``plain --side S --case FILE --echo-port N --out FILE``, ``context-session --case FILE --out FILE`` and ``preconnect --side S --case FILE --site-log FILE --out FILE``: written whatever happened (a crash is in
    ``errors``); exit 1 on a crash."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--parts", type=int, required=True)
    plan.add_argument("--platform", choices=("linux", "windows"), required=True)
    plain = sub.add_parser(EXECUTOR_PLAIN)
    plain.add_argument("--side", choices=cells.SIDES, required=True)
    plain.add_argument("--echo-port", type=int, required=True)
    context = sub.add_parser(EXECUTOR_CONTEXT)
    preconnect = sub.add_parser(EXECUTOR_PRECONNECT)
    preconnect.add_argument("--side", choices=cells.SIDES, required=True)
    preconnect.add_argument("--site-log", type=Path, required=True)
    for command in (plain, context, preconnect):
        command.add_argument("--case", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "plan":
        print(render_plan(plan_parts(cells_catalogue(), args.parts, args.platform), args.platform))
        return 0
    raw = json.loads(args.case.read_text(encoding="utf-8"))
    side = args.side if args.command in (EXECUTOR_PLAIN, EXECUTOR_PRECONNECT) else "ours"
    record = cells.new_record(side, str(raw.get("name")))
    code = 0
    try:
        if args.command == EXECUTOR_PLAIN:
            record = run_plain(side, raw, args.echo_port)
        elif args.command == EXECUTOR_PRECONNECT:
            record = run_preconnect(side, raw, args.site_log)
        else:
            record = run_context_session(raw)
    except BaseException as failure:      # noqa: BLE001  the record is written whatever happened; the browser was closed by the stack
        record["errors"].append("the measurement crashed: %s: %s" % (type(failure).__name__, cells.redact(str(failure))))
        code = 1
    cells.write_record(args.out, record)
    return code


if __name__ == "__main__":
    sys.exit(main())

"""The matrix "our browser against retail Firefox 159 in the same dual-stack lab": the cases, the reference of each, and the pure verdict "same outcome as retail". No browser, no network here.

``test_dualstack_matrix_e2e.py`` builds the lab (``_dualstack_lab``), starts its services, proxies and trap, runs each case with the executor of the cells (``_dualstack_cells``: retail first, then ours, never
at once on one machine) and hands the records to this module. ``test_dualstack_matrix_verdict.py`` holds this module's logic against synthetic records.

THE CASES (``cells_catalogue``). Each cell is run by OURS in a network of the lab and compared with RETAIL 159, DIRECT, in the network that has the same exit (``road_references``):

* a direct road in ``cli4``, ``cli6``, ``cli46``, ``cli46u``: the reference is the retail in the same network;
* a road through a proxy (``clipx``, the browser with no direct road; proxies in ``ds-px``), the kinds ``http``, ``https``, ``socks5`` with UDP ``both``, ``v4`` and ``none``, ``socks4``, each under the exit
  policies ``v4``, ``v6``, ``v6first``, ``v4first``. TCP and the families are read against the network that has the exit's families (``v4``: cli4, ``v6``: cli6, both: cli46); what travels over UDP (HTTP/3, the
  reflexive WebRTC candidates) against the network that has the road's UDP (a road that carries no UDP, or none over IPv6 where the exit has it: cli46u, whose router drops every datagram). SOCKS4 sends only IPv4
  literals: an exit with IPv4 reads as cli4; an exit with IPv6 only reads as the retail through the same SOCKS4 proxy (the protocol has no IPv6: both fail);
* the cells of a proxy that takes names only (``socks5-names-only``, ``http-names-only``, ``names-only-literal``): the dual name loaded behind it (and an IPv4 literal, which such a proxy cannot reach). The OUTCOME is judged against retail run through the SAME proxy (``Cell.ref_outcome``, ``judge_outcome``; a proxy that refuses a CONNECT to an address and serves one to a name: ours must start, measure its exit and load the page where retail loads it, and a cell that is red there says nothing of its readings); the READINGS of a cell whose outcome is green are compared with the user at home on the road of the cell (``road_references``: ``ref_family``, ``ref_udp``), as every cell behind a proxy is, except the destinations a road that takes names only cannot reach (``Cell.unreachable``);
* the cell of the HTTPS record behind such a proxy that carries no UDP (``names-only-h3``): the page ``h3hint.test`` (``alpn=h3,h2`` and the two address hints) loaded from a HOME that has a road to the site, through a SOCKS5 proxy that takes names only and refuses UDP ASSOCIATE. The outcome is judged as the cells above are, and two more checks read the records of ours: ``connect-name`` (the CONNECT of the page is to the name, never to a hint address) and ``direct-udp`` (no datagram reaches the UDP port of the site from the home: the listener of the site counts every source, and the run begins with a datagram of the test itself per family, which the listener must count, so a count of zero is not a deaf listener); the same browser then opens a second context (``SECOND_CONTEXT``) on the same road and loads the page again, judged by a column of its own (``load.ctx:second-context/h3hint``), because what the first answers of the DoH set in the browser is in force for the second context only. A third check reads the TIME of the page (``connect-start``, ``check_connect_start``): the ``connectStart`` of its navigation, in each context, against the idle timeout of HTTP/3 of the browser's own build (a pref read from the browser, ``H3_IDLE_TIMEOUT_PREF``), because engine 76 loads the page only after waiting for that timeout; retail through the same proxy, in the same run, is the meter of the load (``Reference.reads``);
* the extra cells: the contexts A, B and C, the remote client, E1 and E1-e (WebRTC with the permission), E2 (plain HTTP through an HTTP proxy), E4 (Happy Eyeballs with a forced declaration), the preconnect through each kind of proxy (``preconnect-<kind>-proxy`` towards ``https://pre.test``, ``preconnect-<kind>-proxy-plain`` towards ``http://pre.test``, each against retail run directly in the network that has the families of the exit; a cell towards ``https://pre.test`` reads ``preconnect.reuse`` and ``preconnect.openings`` against the plain one of that network where that retail run sent the real request over QUIC: ``Cell.ref_plain``), and one diagnosis
  (the ``:authority`` an HTTP/2 proxy is sent for an IPv6 literal): ours is judged against RFC 3986, retail's is only reported (``PROXY_DIAGNOSES``).

WHAT IS COMPARED (columns; the slot says which reference a column is read against): ``tcp.<dest>`` (outcome class, family, protocol of the first visit: the outcome and the family against the reference of the families, the protocol, which is HTTP/3 only where UDP reaches the site, against the reference of the UDP when a cell has one apart; for a destination that has an HTTPS record in the zone of the lab, ``HTTPS_DESTINATIONS``, ``h3hint``
today, only the outcome and the family: Firefox 159 without TRR and without Happy Eyeballs does not wait for the record, so the first visit is h2 or h3 by a race, the same retail reference was h2 in one part and h3 in three of run 48691380194, nsHttpChannel.cpp:8343-8348 sets NS_HTTP_FORCE_WAIT_HTTP_RR only with the TRR, nsHttpConnectionMgr.cpp:1759-1764 holds a transaction only with that flag,
nsHttpTransaction.cpp:3816 ``if (mActivated)`` discards a record that arrives later; its protocol is the reading ``protocol.<dest>``, reported on both sides and never judged), ``https_rr.<dest>`` (``yes``: an HTTPS question for the name; ``no``: the name is in the log with A or AAAA and no HTTPS; not measured, never an agreement: the name is nowhere in the log although the first visit is ok; read from the lab's DNS where the browser resolves (ours direct, and every retail run), from the DoH of the core
of ours behind any proxy (http, https, socks: Juggler sets ALWAYS_TUNNEL_VIA_PROXY on the http and https proxy of the session, the browser resolves every name by the DoH of the core and the CONNECT names the address, ``network/doh/FEATURE.md`` of the series), against the reference of the families; ``n/a`` on both sides where either first visit failed; judged behind an HTTP or an HTTPS proxy too: the channel asks no record for a CONNECT in the engines before the 75 (nsHttpChannel.cpp:8334-8344, ``httpsRRAllowed`` needs ``!UsingConnect()``), declared there with ``until_engine``, and the engine 75 asks it inside the tunnel as retail does without a proxy), ``h3.<dest>`` (the family QUIC arrived by, or none), and, for the cell of the question of HTTP/3 by the families (``Cell.sync``), reported and never judged: ``won.<dest>`` and ``sync.<dest>`` (the family that won the first visit, a race between the families), ``attempt.first.<dest>`` and ``attempt.families.<dest>`` (the family of the first connection attempt that reached the site for the name and the families attempted, read from the order of the server's record; see ``ATTEMPT_FIRST``), ``webrtc.host``
and ``webrtc.reflexive`` (candidate tokens ``type/protocol/family/role``; the role is what a page can tell: ``mdns``, ``private``, ``public``), ``webrtc.relation.host`` (the host address against the public address
of each family, read against the reference of the families) and ``webrtc.relation.srflx`` (whether a server-reflexive candidate exists, read against the reference of the UDP), and the checks beside them: ``declaration.v6``, ``atyp.family``, ``doh.types`` (each name of the page that has an A record asked for A and AAAA, ``RESOLVED_TYPES``, whatever the exit), ``doh.home`` (where the exit has no IPv4, the resolver of the machine of the browser is never asked the name of the DoH: the trap of the lab, Linux),
``zone.timezone``, ``order.atyp``, ``leak.site`` (a direct IPv6 connection of the home), ``zone.context``, ``connect.target`` (the preconnect cell: the target of the CONNECT is an address, not a name), ``h2.authority.<dest>`` (the diagnosis: the raw ``:authority`` is ``[address]:port`` for the IPv6 literal and for a name that resolves only to IPv6). An outcome is a class (``ok`` with its family, or ``error``: Firefox's own error page codes differ between a refused proxy and a missing
address, a page cannot tell and neither does this). A value that was not measured is a failure, never an agreement.

THE VISITS. A destination gets the extra visits that look for HTTP/3 (``H3_VISITS``, and one QUIC wait after the first visit) only where UDP reaches the site (``quic_road``: the network of the UDP reference carries UDP and has
no proxy road). On cli46u and behind a proxy without a UDP relay HTTP/3 cannot arrive and ``tcp.<dest>`` reads the first visit, so a case there visits each destination once (``extra_visits``).

THE KNOWN DIFFERENCES (``tests/gates/dualstack_known_differences.json``): one entry per difference, ``cell``, ``signature`` (the text ``judge`` recomputes from the records), ``why``, ``closes``, ``until_engine`` where an engine closes it (the entry declares nothing from that engine on) and ``os`` (``linux`` or ``windows``) where only one system has the difference (the entry declares nothing on the other) and, on an entry of Windows that is a difference of the lab's retail only, ``reference`` (``windows-below-22000``: the retail of the lab is Windows Server 2022, build 20348, and the machine declared is Windows 11; the entry is red on a host of build 22000 or more). A difference no entry declares
is red; an entry whose difference is no longer seen is red; the file may only shorten against ``origin/main``, except for an entry on a column that main did not judge on that cell and an entry with a ``reference`` (``known_problems``, ``main_unjudged_slots``).
Each known difference is measured against retail in the same run: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import ipaddress
import json
import os
import re
import subprocess
import sys
import urllib.parse
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Collection, Dict, Iterable, List, Optional, Sequence, Tuple
from unittest import mock

import _dualstack_cells as cells
import _dualstack_heorder as heorder
import _dualstack_lab as lab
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

    @property
    def name(self) -> str:
        parts = ([] if self.where == WHERE_PX else [self.where]) + [self.kind] + (["h2"] if self.h2 else []) + ([self.udp] if self.kind == proxies.SOCKS5 else []) + [self.policy] + (["ssl-ports"] if self.ssl_ports_only else []) + (["names-only"] if self.names_only else [])
        return "-".join(parts)

    @property
    def carries_v6(self) -> bool:
        """Whether the protocol can name an IPv6 destination: every kind but SOCKS4."""
        return self.kind != proxies.SOCKS4


def road(kind: str, policy: str, udp: Optional[str] = None, where: str = WHERE_PX, h2: bool = False, ssl_ports_only: bool = False, names_only: bool = False) -> Road:
    return Road(kind, policy, (udp or proxies.UDP_BOTH) if kind == proxies.SOCKS5 else proxies.UDP_NONE, where, h2, ssl_ports_only, names_only)


#: The last part of the id of a ``Reference`` that is started with ``-first-startup``.
FIRST_STARTUP_ID = "first-startup"


@dataclass(frozen=True)
class Reference:
    """One run of retail 159: the network it runs in (a label of the plan; ``clipx`` with a ``road`` is the retail through that proxy), what it visits and the prefs it is given."""
    net: str
    workload: str
    road: Optional[Road] = None
    prefs: Tuple[Tuple[str, Any], ...] = ()
    executor: str = EXECUTOR_CELLS
    #: The type of answer the network of the run holds back for the names that have both families (``_dualstack_latency``): None is the network of the lab (nothing is held), ``AAAA`` its twin.
    held: Optional[str] = None
    #: Retail started on a NEW profile with the command-line flag ``-first-startup`` (``FirstStartup.sys.mjs``: the first window waits for the first Nimbus update). It is part of the id: it is a run of its own, never shared with
    #: the reference of the same network and workload that comes back from a model, and it never comes back (``test_dualstack_matrix_e2e.returns_reference``).
    first_startup: bool = False
    #: The prefs of the BUILD the run reads once from the browser itself and writes in its record (``build_prefs``, the case key ``read_prefs``). Not part of the id: it adds a read, not a run.
    reads: Tuple[str, ...] = ()

    @property
    def id(self) -> str:
        parts = [self.net] + ([self.road.name] if self.road is not None else []) + [self.workload]
        if self.prefs:
            parts.append(",".join("%s=%s" % pair for pair in self.prefs))
        if self.held is not None:
            parts.append("held=%s" % self.held)
        if self.first_startup:
            parts.append(FIRST_STARTUP_ID)
        return "/".join(parts)


@dataclass(frozen=True)
class Context:
    name: str
    road: Road
    destinations: Tuple[str, ...]


#: The checks of the cell of the HTTPS record behind a proxy that takes names only and carries no UDP (``NAMES_ONLY_H3_CELL``): the CONNECT of the page names the site, and no datagram reaches the site direct.
CONNECT_NAME_CHECK, DIRECT_UDP_CHECK = "connect-name", "direct-udp"
#: The name of the second context of the cell of the HTTPS record (``Cell.contexts`` of a cell judged on the outcome): a new context of the SAME browser, on the same road, loading the same destinations after the first context had its
#: answers of the DoH. The state of the browser that the first answers set (the DoH of the browser tried on HTTP/3 first) is the browser's, so it is in force for the second context and not for the first: a load of its own, judged by its own column.
SECOND_CONTEXT = "second-context"
#: The time check of the same cell: the page loaded as soon as the proxy answered, and did not wait for the idle timeout of HTTP/3 (``check_connect_start``). Its threshold is a pref of the BUILD under test (``H3_IDLE_TIMEOUT_PREF``, read
#: from the browser, never a number written here); retail through the same proxy, in the same job, is the meter of the load (``Cell.ref_outcome``).
CONNECT_START_CHECK = "connect-start"
H3_IDLE_TIMEOUT_PREF = "network.http.http3.idle_timeout"
#: The unit of that pref: SECONDS. modules/libpref/init/StaticPrefList.yaml:17023-17026 (``value: 30``) and netwerk/protocol/http/Http3Session.cpp:162 hand it to ``NeqoHttp3Conn::Init``, which makes ``Duration::from_secs(idle_timeout.into())``
#: (netwerk/socket/neqo_glue/src/lib.rs:517); Navigation Timing reads milliseconds.
H3_IDLE_TIMEOUT_MS_PER_UNIT = 1000
#: The checks a cell judged on the outcome alone (``Cell.ref_outcome``) may carry: each reads the records of ours only, never a reading of retail (``CONNECT_START_CHECK`` reads one reading of retail, the meter of the load, and the
#: records of ours).
OUTCOME_CHECKS = ("exit-asked", CONNECT_NAME_CHECK, DIRECT_UDP_CHECK, CONNECT_START_CHECK)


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
    #: Today no cell that runs on Windows sets it: e1-permission is Linux only (``windows_key``) and e1e-permission-no-udp has a reference on the network that filters UDP, which Windows does not make.
    exit_stun: bool = False
    #: The type of answer the network of the cell holds back (``Reference.held``): its references are given the same network. None: nothing is held.
    held: Optional[str] = None
    #: A preconnect cell towards ``https://pre.test`` only: retail run directly in the same network towards ``http://pre.test`` (its twin cell's reference). Where the real request of the retail run of the
    #: families went over QUIC, ``preconnect.reuse`` and ``preconnect.openings`` are read against this one (``check_preconnect_readings``). None in every other cell.
    ref_plain: Optional[Reference] = None
    #: Retail run through THE SAME proxy as the cell, with no prefs of its own (retail's defaults plus what ``cells.retail_road_prefs`` writes for that road). Only its OUTCOME is read, never a reading: the cell is judged on the outcome
    #: first (``judge_outcome``): ours launches, passes its checks and loads every destination of its workload that this run loads (a destination of ``unreachable`` is the other way), and this run must load every one of them (a proxy of
    #: the lab that refuses what retail sends proves nothing). When that is green the READINGS are compared with the home line of the road (``ref_family`` and ``ref_udp``, both retail run directly, which such a cell must have),
    #: as the cell of any proxy; when it is red the outcome is the verdict and no reading is compared. None in every other cell.
    ref_outcome: Optional[Reference] = None
    #: The destinations of the workload that a road which takes names only cannot reach, a resource written as an IP address (the browser sends the address, the proxy takes names only; a home line reaches it). Only a cell
    #: that has ``ref_outcome`` has them. It is the declared difference from the home line, measured by this cell against retail through the same proxy and against the home line: the retail run through the same proxy must not
    #: load them (one that does is a problem of the reference: the proxy of the lab tunnelled an address, so it does not take names only), ours loading one is a difference (``load.<dest> ours=ok expected=not loaded``, red),
    #: and the readings against the home line skip them. stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    unreachable: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.unreachable and self.ref_outcome is None:
            raise ValueError("the cell %s has unreachable destinations and no ref_outcome: a destination a road cannot reach is declared against retail through the same proxy, which only a cell judged on the outcome has" % self.id)
        if self.ref_outcome is None:
            return
        if self.road is None:
            raise ValueError("the cell %s has a ref_outcome and no road: the retail run it is judged against goes through the proxy of the cell" % self.id)
        if self.ref_outcome.road != self.road:
            raise ValueError("the cell %s has a ref_outcome that does not go through the road of the cell (%s): it must be retail through the same proxy" % (self.id, self.road.name))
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
        other = [c for c in self.checks if c not in OUTCOME_CHECKS]
        if other:
            raise ValueError("the cell %s has a ref_outcome and the checks %s, which are not in OUTCOME_CHECKS %s: a cell judged on the outcome reads the records of ours only" % (self.id, other, OUTCOME_CHECKS))
        if self.contexts and self.contexts != (Context(SECOND_CONTEXT, self.road, tuple(reads_of(self.workload))),):
            raise ValueError("the cell %s has a ref_outcome and contexts: a cell judged on the outcome has one road and one workload, and at most one more context of the same browser on that road and workload (%s)" % (self.id, SECOND_CONTEXT))
        absent = [d for d in self.unreachable if d not in reads_of(self.workload)]
        if absent:
            raise ValueError("the cell %s has unreachable destinations %s that its workload %s does not visit (it visits %s)" % (self.id, absent, self.workload, reads_of(self.workload)))

    @property
    def references(self) -> Tuple[Reference, ...]:
        found = [r for r in (self.ref_family, self.ref_udp, self.ref_plain, self.ref_outcome) if r is not None]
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
        # The plain echo (``_dualstack_echo.EchoServer``: the wildcard, port 0, the system's pick) is the port the cell ``e2-plain-http-connect-refused`` sends its CONNECT to and the road of that cell must refuse: it must be neither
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
    #: The files of the Firefox log the run was observed by (``he_control``): None for a run that was not observed (nothing is judged), an empty list for one that was and left none.
    mozlog: Optional[List[Path]] = None
    #: The DNS path of the browser's machine, as the lab that built it says (``_dualstack_lab.dns_path_of``): ``he.control`` names it in a problem of the browser part. None where the caller did not name it.
    dns_path: Optional[str] = None


#: The services of the lab whose records are the record of the sites of a run (``RunData.site_log``).
SITE_SERVICES = ("site", "hint", "plain", "plain-page")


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
    "lit6": {"destinations": ["lit6"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The diagnosis of the HTTP/2 proxy: the IPv6 literal of the site first, then the name that resolves only to IPv6, one visit each (the order is the one the proxy's record is read in, ``h2_authority_readings``).
    "h2-authority": {"destinations": list(H2_DESTINATIONS), "h3_visits": 0, "session": False, "webrtc": None},
    #: The preconnect cell: the executor of this module loads the page and the fence; the cell reads the site's record.
    "preconnect": {"destinations": [], "reads": [], "h3_visits": 0, "session": False, "webrtc": None, "scheme": "https"},
    #: The same cell with the preconnect towards ``http://pre.test`` at the port of the lab's plain site (``services.PlainSiteServer``).
    "preconnect-plain": {"destinations": [], "reads": [], "h3_visits": 0, "session": False, "webrtc": None, "scheme": "http"},
    #: E2: the visit is made by the executor of this module (plain HTTP at the lab's plain echo), so the case names none and the cell READS the dual name.
    "plain": {"destinations": [], "reads": ["dual"], "h3_visits": 0, "session": False, "webrtc": None},
    #: The contexts A, B and C: the default context visits nothing, each context its own destinations.
    "contexts": {"destinations": [], "h3_visits": 0, "session": False, "webrtc": None},
}


def reads_of(workload: str) -> List[str]:
    """The destinations of the default context a workload READS (what it visits, unless it says otherwise)."""
    spec = WORKLOADS[workload]
    return list(spec.get("reads", spec["destinations"]))


#: The networks of the lab whose UDP is carried: retail must reach HTTP/3 there, or the h3 columns compare two absences.
UDP_NETWORKS = ("cli4", "cli6", "cli46")
FAMILY_NET = {proxies.V4: "cli4", proxies.V6: "cli6", proxies.V6FIRST: "cli46", proxies.V4FIRST: "cli46"}


def road_references(r: Road) -> Tuple[Reference, Optional[Reference]]:
    """``(the reference of the families, the reference of what travels over UDP or None when it is the same)`` of a proxy road, with the standard workload."""
    if r.kind == proxies.SOCKS4:
        if r.policy == proxies.V6:
            both = Reference("clipx", "standard", road=r)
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
#: The first engine whose core takes an IPv6 STUN server (``[ip]:port``) in ``udp_stun_servers`` and writes it to ``stealthfox.network.exit_stun_servers``: ours is launched with the lab's STUN over IPv4 and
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
#: A SOCKS5 relay that carries IPv6 although the exit has only IPv4 (the core's rule: coherent only when the relay carries none of the families the exit lacks): no UDP is expected.
EXTRA_ROAD = road(proxies.SOCKS5, proxies.V4, proxies.UDP_EXTRA)
NO_UDP_V6_ROAD = road(proxies.SOCKS5, proxies.V6FIRST, proxies.UDP_NONE)
#: The two proxies that take names only (``Road.names_only``), with an exit that has IPv4 only: the SOCKS5 one carries no UDP (UDP ASSOCIATE is refused with reply 2, connection not allowed by ruleset: the answer a residential provider that takes names only gives
#: on its endpoint that carries no UDP, census of 18/12/2026, a private study repository), the HTTP one has no such thing. The outcome of the cells is judged against retail run through the same proxy (``Cell.ref_outcome``), their readings against the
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
            out.append(Cell("proxy-" + r.name, "proxy", "clipx", road=r, ref_family=family, ref_udp=udp_ref, prefs=_ours_proxy_prefs(), expect_v6=road_expects_v6(r, family),
                            checks=tuple(checks)))
    return out


def _extra_cells() -> List[Cell]:
    cli46_dual = Reference("cli46", "dual-only")
    return [
        Cell("context-a", "context", "cli46", workload="contexts", prefs=_ours_proxy_prefs(), ref_family=Reference("cli4", "dual-only"), expect_v6=True,
             contexts=(Context("socks5v4", HOME_SOCKS5_V4, ("dual",)), Context("httpv4", HOME_HTTP_V4, ("dual",))), checks=("declaration", "order", "leak"),
             windows_key="proxies with an exit of their own, reached from a home"),
        Cell("context-b", "context", "clipx", road=LAUNCH_ROAD, workload="contexts", prefs=_ours_proxy_prefs(), ref_family=cli46_dual, expect_v6=False,
             contexts=(Context("dual", CONTEXT_ROAD_DUAL, ("dual",)),), checks=("declaration",)),
        Cell("context-c", "context", "clipx", road=LAUNCH_ROAD, workload="contexts", prefs=_ours_proxy_prefs(), contexts=(Context("own", CONTEXT_ROAD_V6, ("dual",)),),
             checks=("context-zone", DOH_HOME_CHECK), executor=EXECUTOR_CONTEXT, windows_key="browser with a proxy and no direct road"),
        #: ``launch_server`` serves no persistent profile, so ours-remote cannot come back from a model and stays on a NEW profile; the pair is coherent (new with new): its retail reference is retail on a new profile started
        #: with ``-first-startup``, which holds the first window until the first Nimbus update ends (``FirstStartup.sys.mjs``, ``BrowserContentHandler.sys.mjs`` 706-712), and is no run of ``direct-cli46``'s reference.
        Cell("remote-cli46", "remote", "cli46", side="ours-remote", ref_family=Reference("cli46", "standard", first_startup=True), expect_v6=True, checks=("declaration", "zone", "model")),
        #: The twin network (``_dualstack_latency``): the lab holds the AAAA of the names that have both families ``heorder.held_seconds()`` and answers the A at once, so both browsers read the A first and connect over IPv4 where Happy Eyeballs
        #: waits for the preferred family no longer than its own delay. The same dual-stack home, the same name: the first visit of ``dual`` is read against retail in the network of the A first, as it is read
        #: in the network that holds nothing (the AAAA within the wait of Happy Eyeballs after the A or before it) by every other cell.
        Cell("held-aaaa-cli46", "held", "cli46", workload="dual-only", held=heorder.HELD_AAAA, ref_family=Reference("cli46", "dual-only", held=heorder.HELD_AAAA), expect_v6=True,
             checks=("declaration",)),
        Cell("e4-sym", "e4", "cli46", workload="hint", prefs=HE_PREFS, declaration=declaration_text("cli46", True), ref_family=Reference("cli46", "hint", prefs=HE_PREFS), checks=(), sync=True),
        Cell("e4-v6off", "e4", "cli46", workload="hint", prefs=HE_PREFS, declaration=declaration_text("cli46", False), ref_family=Reference("cli4", "hint", prefs=HE_PREFS), checks=()),
        Cell("e1-permission", "e1", "cli46", workload="permission", ref_family=Reference("cli46", "permission"), expect_v6=True, checks=("declaration",), exit_stun=True,
             windows_key="a machine whose host addresses are only its own"),
        Cell("e1e-permission-no-udp", "e1", "clipx", road=NO_UDP_V6_ROAD, workload="permission", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46u", "permission"), expect_v6=True,
             checks=("declaration",), exit_stun=True),
        Cell("e2-plain-http", "e2", "clipx", road=PLAIN_ROAD, workload="plain", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46", "plain", executor=EXECUTOR_PLAIN),
             executor=EXECUTOR_PLAIN),
        Cell("e2-plain-http-connect-refused", "e2", "clipx", road=SSL_PORTS_ROAD, workload="plain", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46", "plain", executor=EXECUTOR_PLAIN),
             checks=("connect-refused",), executor=EXECUTOR_PLAIN),
        Cell("e2-https-connect-allowed", "e2", "clipx", road=SSL_PORTS_ROAD, workload="dual-only", prefs=_ours_proxy_prefs(), ref_family=Reference("cli46", "dual-only"), checks=("connect-allowed",)),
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
                        expect_v6=road_expects_v6(r, family), ref_outcome=Reference("clipx", workload, road=r), checks=("exit-asked",), unreachable=unreachable,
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


def cells_catalogue() -> Tuple[Cell, ...]:
    return tuple(_direct_cells() + _proxy_cells() + _extra_cells() + _names_only_cells() + _names_only_h3_cells())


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
                       "a control that the road works, not a reference of comparison: the cell asserts the refusal and compares nothing with it",
                       ("tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared",)),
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
    """The references ``cell`` is read against on a system whose perimeter is ``perimeter``: the family reference, the plain one (``Cell.ref_plain``) and the one of the outcome (``Cell.ref_outcome``), and the UDP one unless the system cannot read the UDP slot."""
    return [r for r in cell.references if r in (cell.ref_family, cell.ref_plain, cell.ref_outcome) or UDP not in perimeter.skip_slots]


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


@functools.lru_cache(maxsize=None)
def run_seconds() -> Dict[str, float]:
    """The seconds each browser run of the Linux legs took, as measured (``SECONDS_RELATIVE``: the run they come from and the way they were read are written in the file), by run name."""
    return {name: float(seconds) for name, seconds in json.loads((ROOT / SECONDS_RELATIVE).read_text(encoding="utf-8"))["seconds"].items()}


@functools.lru_cache(maxsize=None)
def longest_measured_run() -> float:
    """The seconds of the longest run in ``run_seconds``: what a run with no measure (a cell or a reference added after the run the file comes from) costs, never zero and never a count of visits."""
    seconds = run_seconds()
    if not seconds:
        raise ValueError("%s measures no run: a run with no measure has nothing to cost as" % SECONDS_RELATIVE)
    return max(seconds.values())


@dataclass(frozen=True)
class PartPlan:
    """One part of the division: its cells (catalogue order), the DISTINCT references they need (retail, run once each), and whether it also runs the diagnoses (``DIAGNOSTICS``, ``PROXY_DIAGNOSES``)."""
    index: int
    cells: Tuple[Cell, ...]
    references: Tuple[Reference, ...]
    diagnostics: bool = False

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
        """The estimated time of the part, in seconds: each run takes the seconds measured for it (``run_seconds``), and a run with no measure the seconds of the longest measured run (``longest_measured_run``)."""
        measured, longest = run_seconds(), longest_measured_run()
        return sum(measured.get(name, longest) for name, _visits in self.named_runs)


def weigh_visits(part: PartPlan) -> float:
    """The weight of a part in visits (``PartPlan.cost``): what the division of Windows uses."""
    return part.cost


def weigh_seconds(part: PartPlan) -> float:
    """The weight of a part in seconds (``PartPlan.seconds``): what the division of Linux uses."""
    return part.seconds


def plan_parts(all_cells: Sequence[Cell], total: int, platform: str = "linux", weigh: Optional[Callable[[PartPlan], float]] = None) -> List[PartPlan]:
    """The division of the cells of ``platform`` in ``total`` parts: disjoint, together every cell that runs there, the same on every call (no hash, no order of a set).

    A part runs its cells (ours) and, once each, the retail references they ask (``needed_references``: on Windows a cell that does not run there and a reference it does not read there do not count), so
    cells that ask the same references belong together. The cost of a part is its weight (``weigh``; by default ``weigh_seconds`` on Linux, the seconds measured for each run (a run with no measure takes those of the longest measured run), and ``weigh_visits`` on Windows,
    a count of visits, no clock). The algorithm:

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
    weigh = weigh or (weigh_seconds if platform == "linux" else weigh_visits)
    place = {cell.id: n for n, cell in enumerate(all_cells)}
    perimeters = {cell.id: perimeter(cell, platform) for cell in all_cells}

    def make(index: int, members: Sequence[Cell], diagnostics: bool) -> PartPlan:
        ordered = sorted(members, key=lambda c: place[c.id])
        return PartPlan(index, tuple(ordered), tuple(dict.fromkeys(r for c in ordered for r in needed_references(c, perimeters[c.id]))), diagnostics)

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
    return {"kind": r.kind, "host": host, "port": port}


def _body(name: str, workload: str, ports: Ports, udp: Optional[Reference]) -> Dict[str, Any]:
    spec = WORKLOADS[workload]
    case: Dict[str, Any] = {"name": name, "destinations": list(spec["destinations"]), "site_port": ports.site, "hint_port": ports.hint, "h3_visits": extra_visits(workload, udp), "session": spec["session"]}
    if spec["webrtc"] is not None:
        case["webrtc"] = {"permission": spec["webrtc"]["permission"], "stun": list(spec["webrtc"]["stun"]), "stun_port": ports.stun}
    if spec.get("scheme") == "http":
        case["plain_port"], case["plain_page_port"] = ports.plain, ports.plain_page
    return case


def build_case(cell: Cell, ports: Ports, ca_bundle: str, geoip_mmdb: str, site_log: Optional[str] = None, engine: Optional[int] = None, platform: Optional[str] = None) -> Dict[str, Any]:
    """The case file of ours for ``cell`` on ``platform`` (``linux`` or ``windows``; the system this process runs on when None, ``system_name``): the workload, the lab's STUN servers (``udp_stun``, where the core measures the UDP of the exit: on Linux in every cell, on Windows in the cells that ask it), whether UDP reaches the site (``quic_road`` of its UDP reference) and with it the extra visits (``extra_visits``), the road, the contexts, the prefs (the DoH provider of the lab where a proxy is used), the declaration, the authority of the lab and its GeoIP database."""
    case = _body(cell.id, cell.workload, ports, cell.udp_reference)
    case["quic_road"] = quic_road(cell.udp_reference)
    case["road"] = _road_json(cell.road, ports)
    if cell.contexts:
        case["contexts"] = [{"name": c.name, "road": _road_json(c.road, ports), "destinations": list(c.destinations)} for c in cell.contexts]
    if cell.prefs:
        case["prefs"] = dict(cell.prefs)
    if cell.declaration is not None:
        case["declaration"] = cell.declaration
    number = engine_number() if engine is None else engine
    # TODO(75): every cell on Windows too. What kept it out: in run 48991925386 the leg windows.2 was cancelled at 15 minutes with the main thread in ``execute``, waiting for a run; which run it was is not
    # known, because nothing recorded it. The wait did not come back in run 49061443448 (windows.2 ended in 3 min 33 s). A run that hangs now names itself: ``CASE_DEADLINE_S`` (600 s) cuts it, its record
    # names it and the last phase it wrote, and its record, its phase file and the servers' records are kept in the report folder as they are born. Until then the Windows cells keep the STUN they had: only
    # the cells that ask it (``exit_stun``), and only from the engine that takes it. No cell that runs on Windows asks it today (e1-permission is Linux only, e1e-permission-no-udp is off Windows with its
    # reference).
    if (system_name() if platform is None else platform) == "linux":
        case["udp_stun"] = cells.exit_stun_servers(ports.stun, ipv6=number >= ENGINE_WITH_STUN6)
    elif cell.exit_stun and number >= ENGINE_WITH_STUN6:
        case["udp_stun"] = cells.exit_stun_servers(ports.stun)
    case.update({"ca_bundle": ca_bundle, "geoip_mmdb": geoip_mmdb, "seed": SEED})
    if MODEL_CHECK in cell.checks:
        case["model_reads"] = True
    if CONNECT_START_CHECK in cell.checks:
        case["read_prefs"] = [H3_IDLE_TIMEOUT_PREF]      # the threshold is the pref of the build under test, read from the browser (``read_ours_prefs``)
    if site_log is not None:
        case["site_log"] = site_log
    return case


def build_reference_case(ref: Reference, ports: Ports, ca_bundle: str, site_log: Optional[str] = None) -> Dict[str, Any]:
    """The case file of the retail run of ``ref``: whether UDP reaches the site (``quic_road``), no declaration, no contexts, the same prefs ours was given where the cell says so, and the authority of the lab (the executor imports it into the retail profile)."""
    case = _body("retail-" + ref.id, ref.workload, ports, ref)
    case["quic_road"] = quic_road(ref)
    case["road"] = _road_json(ref.road, ports)
    if ref.prefs:
        case["prefs"] = dict(ref.prefs)
    if ref.first_startup:
        case["first_startup"] = True
        case["model_reads"] = True      # the run a cell with the check ``model`` is read against (``MODEL_CHECK``): the same reads, on the same visit
    if ref.reads:
        case["read_prefs"] = list(ref.reads)
    case["ca_bundle"] = ca_bundle
    if site_log is not None:
        case["site_log"] = site_log
    return case


def proxy_configs(where: str, host: str, certificate: Optional[Tuple[str, str]], site_port: Optional[int] = None) -> List[Dict[str, Any]]:
    """The ``--config`` of the proxies hosted at ``where``: one object per road, listening on ``host`` at a port of the system's pick (``certificate``: ``(cert, key)`` for the ``https`` roads; ``site_port``: the port
    of the lab's https site, which a road with ``ssl_ports_only`` serves a CONNECT to besides the 443 of the echo endpoints the core's launch reaches: ``services.HTTPS_PORT``, where the lab answers them)."""
    out: List[Dict[str, Any]] = []
    for r in all_roads():
        if r.where != where:
            continue
        item: Dict[str, Any] = {"name": r.name, "type": r.kind, "host": host, "port": 0, "policy": r.policy}
        if r.kind == proxies.SOCKS5:
            item["udp"] = r.udp
        if r.h2:
            item["h2"] = True
        if r.names_only:
            item["names_only"] = True
        if r.ssl_ports_only:
            if site_port is None:
                raise ValueError("a road that serves a CONNECT to 443 and to the port of the site needs that port")
            item["connect_ports"] = [site_port, services.HTTPS_PORT]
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


def webrtc_columns(webrtc: Any) -> Dict[str, str]:
    """``webrtc.host``, ``webrtc.reflexive``, ``webrtc.relation.host`` and ``webrtc.relation.srflx`` of the record's WebRTC: the sorted tokens of the candidates (``type/protocol/family/role``) and of their
    relations, joined with ``|``; the two relation columns are ``relation_reading`` (the host address against the public address of the family, which the role cannot tell); unmeasured when the gathering did
    not complete; nothing when the case did not ask for WebRTC."""
    if not isinstance(webrtc, dict):
        return {}
    if webrtc.get("gathering") != "complete":
        return {"webrtc.host": UNMEASURED, "webrtc.reflexive": UNMEASURED, "webrtc.relation.host": UNMEASURED, "webrtc.relation.srflx": UNMEASURED}
    host: List[str] = []
    reflexive: List[str] = []
    for candidate in webrtc.get("candidates") or []:
        token = "%s/%s/%s/%s" % (candidate.get("type"), candidate.get("protocol"), candidate.get("family") or "-", role_of(str(candidate.get("address_class"))))
        (host if candidate.get("type") == "host" else reflexive).append(token)
    relations = webrtc.get("relations") or {}
    host.append("rel:ports_consecutive=%s" % relations.get("host_udp_ports_consecutive"))
    for item in relations.get("srflx_matches_host") or []:
        reflexive.append("rel:srflx/%s/%s/matches_host=%s" % (item.get("family"), item.get("protocol"), item.get("matches_host")))
    return {"webrtc.host": "|".join(sorted(host)), "webrtc.reflexive": "|".join(sorted(reflexive)) or "none", **relation_reading(relations)}


def host_ports_reading(webrtc: Any) -> str:
    """How the UDP ports of the host candidates stand to each other, whatever the candidates say of their address (an mDNS name has no family, so ``rel:ports_consecutive`` reads nothing of it): ``consecutive``, ``apart``,
    or ``one`` when there are no two to compare; unmeasured when the gathering did not complete. No port is in the reading."""
    if not isinstance(webrtc, dict) or webrtc.get("gathering") != "complete":
        return UNMEASURED
    ports = sorted(c["port"] for c in webrtc.get("candidates") or [] if c.get("type") == "host" and c.get("protocol") == "udp")
    if len(ports) < 2:
        return "one"
    return "consecutive" if all(b - a == 1 for a, b in zip(ports, ports[1:])) else "apart"


def readings(record: Dict[str, Any], context: str = cells.DEFAULT_CONTEXT, dests: Optional[Sequence[str]] = None, prefix: str = "", kinds: Sequence[str] = FIRST_COMPARED,
             webrtc: bool = True, sync: bool = False) -> Dict[str, str]:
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
        out.update({prefix + column: value for column, value in webrtc_columns(record.get("webrtc")).items()})
    return out


#: The columns a cell that asks the question of HTTP/3 by the families (``Cell.sync``) reports and never judges: the family of the first connection attempt that reached the site for the name, and the families it
#: attempted at all. Which family is attempted first and whether the other is attempted at all is a race of the resolver and of Happy Eyeballs, not a reading of the page: retail 159, run 49163102015, 15 runs per
#: system: on Windows the first attempt was IPv4 in 5 of 15 (the A answered and the 25 ms Resolution Delay ended before the AAAA), on Linux IPv6 in 15 of 15; the HTTP/3 visits were IPv6 in 30 of 30.
ATTEMPT_FIRST, ATTEMPT_FAMILIES = "attempt.first.", "attempt.families."
#: The columns that are reported and never judged for such a cell, with the attempts: the family that won the first visit (a race between the families) and whether the first visit and HTTP/3 used one family.
WON_COLUMN, SYNC_COLUMN = "won.", "sync."


def attempts(site_log: Sequence[Dict[str, Any]], host: str, service: str) -> List[int]:
    """The family of each connection attempt that reached ``service`` (``site`` or ``hint``) for the name ``host``, in the order the server wrote them (``seq``): the ``accept`` of a TCP connection and the ``attempt`` of a
    QUIC connection, which the server writes when the connection begins, so one that never finishes its handshake, as the loser of a race between the families does not, is in it. The server names a connection only when
    its handshake ends: a TCP connection whose handshake names ANOTHER host, or a QUIC attempt whose hello names another, is left out; one that never named itself is counted, because the ``hint`` service is the
    one port (443) at which only the destination of the hint workload is visited (``test_the_only_name_visited_at_the_port_of_the_hint_site_is_the_hint_name``)."""
    rows = sorted((r for r in site_log if r.get("service") == service), key=lambda r: int(r.get("seq", 0)))
    named = {r.get("conn"): str(r.get("host") or "") for r in rows if r.get("event") == "handshake" and r.get("transport") == "tcp"}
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
    if column.split("/")[-1].startswith("webrtc."):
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


CONNECT_START_COLUMN = "connect."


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


def is_time_column(column: str) -> bool:
    """Whether ``column`` is a column of the time of a page, one of ``time_columns`` (``connect.<dest>``, ``connect.ctx:<name>/<dest>`` of a cell with ``CONNECT_START_CHECK``). Not the other columns that begin with ``connect.``
    (``connect.name``, ``connect.target``, ``connect.refused``, ``connect.absolute``, ``connect.error``, ``connect.allowed``): those are the CONNECT of the proxy, and a difference there can be declared."""
    return column in time_columns()


def check_connect_start(ours: Dict[str, Any], retail: Dict[str, Any], context: str, dest: str, prefix: str = "") -> Tuple[List[Difference], List[str]]:
    """``(the differences, what is wrong with the reference)`` for the page ``dest`` in ``context`` of ours: how long after the start of the navigation the browser began to connect (``connectStart``), against the idle
    timeout of HTTP/3 of ITS OWN BUILD (``H3_IDLE_TIMEOUT_PREF``, read from the browser: ours from ours, retail from retail). A browser that is told there is no UDP road, and takes HTTP/3 first, waits for that timeout before it falls
    back to TCP: the page loads, late, and the time is the only thing a page reads of it. With T the timeout of ours, T' the one of retail, and the page of ours reading ``c``:
      * T and T' differ: red by itself, ``<column> ours=<T> s retail=<T'> s expected=the same idle timeout`` (a site reads it on the wire: the QUIC transport parameter ``max_idle_timeout``);
      * ``c`` >= T: red, ``<column> ours=<c> ms expected=below <T> ms``, the page waited for the HTTP/3 timeout;
      * ``c`` from T/2 to T, or retail through the same proxy in the same job (the meter of the load) reading min(T, T')/2 or more: ``blocked: ...``, red and never green (the load of the machine is not shown to be small, or the time
        is neither a wait nor a quick connect), ``cells.BLOCKED`` as the visits that a guard ended say it;
      * ``c`` < T/2 and the meter below min(T, T')/2, with T = T': green, nothing.
    T or ``c`` not in the record of ours: unmeasured, red (``_unmeasured``); T' or the reading of retail not in the record of retail: a problem of the reference (the meter is broken). NONE of these differences can be declared in the file
    of known differences: it is a defect of the page, not a difference to wait for (``known_problems`` refuses the entry and ``judge`` does not take it, ``is_time_column``).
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


#: The check of the name of the DoH of a session whose exit has no IPv4: the browser sends the NAME to the exit (the proxy resolves it with the DNS of the exit) and never asks the resolver of its own machine for it.
DOH_HOME_CHECK = "doh-home"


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
    if system_name() != "windows" or retail is None or cell.road is None or cell.road.kind not in (proxies.SOCKS4, proxies.SOCKS5):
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
    ``request`` or ``none``; unmeasured when the fence request (the last visit of the page, made after it was loaded) is not in the record: the record is not yet complete. Only what the record holds before the fence is read:
    the real request that follows it is not the preconnect."""
    fence = _index_of_visit(site_log, FENCE_VISIT)
    if fence is None:
        return UNMEASURED
    events = {str(r.get("event")) for r in site_log[:fence] if r.get("host") == services.PRE_HOST}
    shown = [name for name in ("handshake", "request") if name in events]
    return "+".join(shown) or "none"


def plain_scheme(workload: str) -> bool:
    """Whether the preconnect of the workload names ``http://pre.test`` (the plain site) and not ``https://pre.test`` (the site)."""
    return WORKLOADS[workload].get("scheme") == "http"


def pre_accepts(site_log: Sequence[Dict[str, Any]], plain: bool, end: Optional[int] = None) -> List[Dict[str, Any]]:
    """The ``accept`` records of the connections made to ``pre.test`` in ``site_log[:end]`` (the whole record when None). ``plain``: every accept of the plain site, which serves no other name. Otherwise the accepts
    of the site's TCP connections whose handshake (anywhere in the record) names ``pre.test``: an accept has no name yet, only the handshake of its connection (same port and ``conn``) does."""
    window = site_log if end is None else site_log[:end]
    if plain:
        return [r for r in window if r.get("service") == "plain" and r.get("event") == "accept"]
    named = {(r.get("port"), r.get("conn")) for r in site_log if r.get("service") == "site" and r.get("event") == "handshake" and r.get("transport") == "tcp" and r.get("host") == services.PRE_HOST}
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
    """The connection the page's ``<link rel="preconnect">`` asks for arrives, or not, as it does for retail (the same page, retail direct)."""
    mine, theirs = preconnect_reading(ours.site_log), preconnect_reading(retail.site_log)
    if mine == UNMEASURED:
        return _unmeasured("preconnect.pre", theirs)
    return None if mine == theirs else Difference("preconnect.pre", "preconnect.pre ours=%s retail=%s" % (mine, theirs))


#: The ``transport`` the record of the site writes for a request that came over HTTP/3 (``_dualstack_services``: ``tcp`` for HTTP/1.1 and HTTP/2).
QUIC_TRANSPORT = "quic"


def real_request_transport(site_log: Sequence[Dict[str, Any]]) -> str:
    """The transport the real request of the preconnect (``REAL_VISIT``) came over, as the record of the site of the run wrote it (``tcp`` or ``QUIC_TRANSPORT``); unmeasured when the record does not hold it."""
    place = _index_of_visit(site_log, REAL_VISIT)
    return UNMEASURED if place is None else str(site_log[place].get("transport") or UNMEASURED)


def plain_reference_readings(cell: "Cell", plain_retail: Optional[RunData], reused: str, opened: str) -> List[Optional[Difference]]:
    """``preconnect.reuse`` and ``preconnect.openings`` of a cell towards ``https://pre.test`` whose retail run sent the real request over QUIC. There the real request of retail used no TCP connection of
    ``pre.test``: what its record counts up to that request is the connection of the preconnect and, when it started, the TCP connection HTTP/3 keeps in reserve when QUIC is not ready in time (Firefox 159:
    network.http.http3.backup_timer_delay, StaticPrefList.yaml:17111-17113; nsHttpTransaction.cpp:3881-3885 and 4060-4099), one or two from run to run of the same lab (2 in run 49982872018, 1 in run
    49986541761). The fact the two readings stand for, the real request using the connection the preconnect made, is read where retail's real request goes over TCP: the retail run of the plain preconnect of
    the same network (``Cell.ref_plain``), so both are read against its ``preconnect.reuse``. A plain reference that was not made or whose record lacks the real request is not measured: a failure, never an agreement."""
    ref = cell.ref_plain
    named = ref.id if ref is not None else "of the plain preconnect (the cell has none)"
    family = cell.ref_family.id if cell.ref_family is not None else "of the families"
    why = " (read against the retail run %s: the real request of the retail run %s went over QUIC)" % (named, family)
    expected = UNMEASURED
    if ref is not None and plain_retail is not None:
        expected = _count(accepts_before(plain_retail.site_log, plain_scheme(ref.workload), REAL_VISIT))
    out: List[Optional[Difference]] = []
    for column, mine, word in (("preconnect.reuse", reused, "retail"), ("preconnect.openings", opened, "expected")):
        if UNMEASURED in (mine, expected):
            out.append(Difference(column, "%s ours=%s %s=%s, not measured%s" % (column, mine, word, expected, why), unmeasured=True))
        elif mine != expected:
            out.append(Difference(column, "%s ours=%s %s=%s%s" % (column, mine, word, expected, why)))
    return out


def check_preconnect_readings(cell: "Cell", ours: RunData, retail: RunData, ports: Ports, skip: Sequence[str] = (), plain_retail: Optional[RunData] = None) -> List[Difference]:
    """What the page's preconnect did, in ours and in retail run directly (r0), read from the record of the site (and of the plain site), the proxy and the resolver:
    ``preconnect.pre`` (https only: the connection ahead of the fence is named ``pre.test`` by its handshake), ``preconnect.accepts`` (the connections of ``pre.test`` accepted before the fence: as many as r0's),
    ``preconnect.peer`` (every connection of ``pre.test`` came from the exit of the proxy of the cell, never from the machine of the browser; not judged where the system cannot read it), ``preconnect.reuse`` (the
    connections of ``pre.test`` accepted up to the real request: as many as r0's, so the request used the one the preconnect made), ``preconnect.openings`` (the proxy opened as many connections for ``pre.test`` as r0 made:
    no CONNECT, or SOCKS opening, in addition), ``preconnect.dns`` (the address types of the questions asked about ``pre.test``: ``RESOLVED_TYPES`` where the browser resolves (a SOCKS road), r0's where the proxy does) and ``https_rr.pre`` (whether the browser asked for its HTTPS record: r0's, where the slot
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
        out.append(_same_as_retail("preconnect.reuse", _count(reused_ours), _count(reused_retail)))
        expected = _count(reused_retail)
        out.append(_unmeasured("preconnect.openings", expected) if opened == UNMEASURED else None if opened == expected
                   else Difference("preconnect.openings", "preconnect.openings ours=%s expected=%s" % (opened, expected)))
    if cell.road is not None and cell.road.kind in (proxies.SOCKS4, proxies.SOCKS5):      # the browser resolves: it asks the types of ``RESOLVED_TYPES`` whatever the exit (the retail of Linux is not what it is read against)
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


CONNECT_REFUSED_COLUMN, CONNECT_ABSOLUTE_COLUMN, CONNECT_ERROR_COLUMN, CONNECT_ALLOWED_COLUMN = "connect.refused", "connect.absolute", "connect.error", "connect.allowed"
#: What the page of an http:// address that went through a CONNECT the proxy refused with 403 shows: the error page ``proxyConnectFailure`` (``NS_ERROR_PROXY_FORBIDDEN``, netwerk/protocol/http/nsHttp.cpp:866-872 maps the
#: status 403 to it; 405 is ``NS_ERROR_PROXY_METHOD_NOT_ALLOWED``, 404, 400 and 500 are ``NS_ERROR_UNKNOWN_HOST``), or the name of the error when the navigation has no page.
PROXY_FORBIDDEN_OUTCOMES = ("error:proxyConnectFailure", "error:NS_ERROR_PROXY_FORBIDDEN")
#: What the page shows when that 403 has no body. The channel fails with NS_ERROR_PROXY_FORBIDDEN, and the loader of the document turns an error status with no content into NS_ERROR_NET_EMPTY_RESPONSE
#: (Firefox 159: uriloader/base/nsURILoader.cpp:121-152) unless browser.http.blank_page_with_error_response.enabled is true (false on desktop: modules/libpref/init/StaticPrefList.yaml:1810-1816). Measured on
#: stock 159 behind the lab's proxy with the tunnel forced: the 403 with no body showed the page httpErrorPage with the error 0x804B0024 (run s19), the same 403 with a body proxyConnectFailure (run s20).
EMPTY_RESPONSE_OUTCOMES = ("error:NS_ERROR_NET_EMPTY_RESPONSE",)


def refused_connect_outcomes() -> Tuple[Tuple[str, ...], str]:
    """``(the outcomes, their name in a signature)`` the page of a CONNECT the lab's proxy refused with 403 is expected to fail with, by the rule of Mozilla on the refusal the proxy actually writes: its body is
    ``proxies.REFUSAL_BODY``, the bytes ``Proxy._status`` sends. With a body ``PROXY_FORBIDDEN_OUTCOMES``; with none ``EMPTY_RESPONSE_OUTCOMES``."""
    return (PROXY_FORBIDDEN_OUTCOMES, "proxy-forbidden") if proxies.REFUSAL_BODY else (EMPTY_RESPONSE_OUTCOMES, "empty-response")


def check_connect_refused(ours: RunData, ports: Ports) -> List[Difference]:
    """The http:// page behind a proxy that serves a CONNECT to 443 and to the port of the https site only (``Road.ssl_ports_only``), as ours does it: the browser sent a CONNECT to the port of the page (the plain echo's, ``ports.echo``) and the proxy refused it
    (``connect.refused``: the record of the proxy holds it, outcome ``connect_port_not_allowed``), it sent no request in absolute form (``connect.absolute``: never a fallback to the form that needs no tunnel), and the
    page failed with the error of Mozilla for the 403 the proxy sent (``connect.error``, ``refused_connect_outcomes``). A reading the record does not hold is not measured, never an agreement."""
    log = ours.proxy_log
    out: List[Optional[Difference]] = []
    if not log:
        out.append(_unmeasured(CONNECT_REFUSED_COLUMN, "refused"))
    else:
        refused = any(r.get("command") == "CONNECT" and r.get("form") == "connect" and r.get("outcome") == proxies.PORT_NOT_ALLOWED and r.get("port") == ports.echo and r.get("status") == 403 for r in log)
        out.append(None if refused else Difference(CONNECT_REFUSED_COLUMN, "%s ours=none expected=refused" % CONNECT_REFUSED_COLUMN))
        absolute = any(r.get("form") == "absolute" for r in log)
        out.append(Difference(CONNECT_ABSOLUTE_COLUMN, "%s ours=absolute expected=none" % CONNECT_ABSOLUTE_COLUMN) if absolute else None)
    visits = [r for r in ours.record.get("visits") or [] if r.get("dest") == "dual"]
    outcome = visits[0].get("outcome") if visits else None
    expected, name = refused_connect_outcomes()
    if outcome in expected:
        out.append(None)
    elif not isinstance(outcome, str) or outcome == UNMEASURED:
        out.append(_unmeasured(CONNECT_ERROR_COLUMN, name))
    else:
        out.append(Difference(CONNECT_ERROR_COLUMN, "%s ours=%s expected=%s" % (CONNECT_ERROR_COLUMN, "loaded" if outcome == cells.OUTCOME_OK else outcome.split(":", 1)[-1], name)))
    return [d for d in out if d is not None]


def check_connect_allowed(proxy_log: Sequence[Dict[str, Any]], site_port: int) -> Optional[Difference]:
    """The control of the cell of the refused CONNECT: the https page behind the same proxy goes through a CONNECT to the port of the site, and the proxy served it (no CONNECT of it was refused)."""
    connects = [r for r in proxy_log if r.get("command") == "CONNECT" and r.get("port") == site_port]
    if not connects:
        return _unmeasured(CONNECT_ALLOWED_COLUMN, "ok")
    if all(r.get("outcome") == proxies.OK for r in connects):
        return None
    return Difference(CONNECT_ALLOWED_COLUMN, "%s ours=%s expected=ok" % (CONNECT_ALLOWED_COLUMN, sorted({str(r.get("outcome")) for r in connects} - {proxies.OK})[0]))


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


def _first_family(record: Dict[str, Any], context: str, dest: str) -> Optional[int]:
    rows = sorted((r for r in record.get("visits") or [] if r.get("context") == context and r.get("dest") == dest), key=lambda r: r.get("n", 0))
    return rows[0].get("family") if rows and rows[0].get("outcome") == cells.OUTCOME_OK else None


def check_zone(ours: Dict[str, Any], retail: Dict[str, Any], net: str, zone_of: Callable[[str], Optional[str]]) -> List[Difference]:
    """The zone ours declares is the zone the GeoIP of the lab gives the address the lab's server saw of retail on that network (retail arrives over IPv6 where it can: on cli46 that is the IPv6 exit); the
    language is the first of the languages."""
    out: List[Difference] = []
    family = _first_family(retail, cells.DEFAULT_CONTEXT, "dual")
    session = ours.get("session") if isinstance(ours.get("session"), dict) else {}
    zone = session.get("timezone")
    expected = zone_of(address_seen(net, family)) if family in (4, 6) else None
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

#: The destinations whose name has both families and decides its first connection by Happy Eyeballs: the ones the control column reads (``he.control``).
HE_DESTINATIONS = ("dual", cells.HINT_DESTINATION)


def he_hosts(workload: str) -> List[str]:
    """The names of ``HE_DESTINATIONS`` that ``workload`` reads, as the lab's DNS knows them."""
    return [destination_host(d) for d in reads_of(workload) if d in HE_DESTINATIONS]


def observed_by_the_control(executor: str, road: Optional[Road], workload: str) -> bool:
    """Whether a run is observed by ``he.control``: its browser resolves the names itself (no road, the executor of the cells) and it reads a name of ``HE_DESTINATIONS``."""
    return executor == EXECUTOR_CELLS and road is None and bool(he_hosts(workload))


def he_control(cell: Cell, ours: RunData, family_run: Optional[RunData]) -> Tuple[List[str], Dict[str, str], Dict[str, str]]:
    """``(problems, readings of ours, readings of retail)`` of the control column of a cell: each direct run that was observed (``RunData.mozlog``) is judged by ``_dualstack_heorder.control`` with the network of its
    own (``Cell.held`` for ours, ``Reference.held`` for retail). ``he.control`` reads ``ok``, ``not observed`` (a run that is not direct, or was not logged) or the number of problems, which are listed in ``problems``."""
    problems: List[str] = []
    readings: Tuple[Dict[str, str], Dict[str, str]] = ({}, {})
    if cell.executor != EXECUTOR_CELLS:
        return problems, readings[0], readings[1]
    hosts = he_hosts(cell.workload)
    reference = cell.ref_family
    sides = (("ours", ours, cell.road, cell.held, cell.prefs),
             ("retail", family_run, reference.road if reference is not None else None, reference.held if reference is not None else None, reference.prefs if reference is not None else ()))
    found_by_side: Dict[str, List[str]] = {}
    sourced: Dict[str, Dict[str, Optional[str]]] = {}
    for side, run, road, held, prefs in sides:
        if run is None or run.mozlog is None or road is not None or not hosts:
            continue
        attempts = heorder.read_files(run.mozlog) if run.mozlog else []
        found_by_side[side] = heorder.control(side, held, hosts, run.dns_log, run.mozlog, attempts, happy_eyeballs=heorder.happy_eyeballs_on(prefs), dns_path=run.dns_path)
        sourced[side] = heorder.sources(hosts, run.dns_log, run.mozlog, attempts, held)
    if len(sourced) == 2:      # each browser was given the network the lab says; was it given the same facts: the source of the first address is the one of retail
        found_by_side["ours"] += ["ours %s" % p for p in heorder.same_source_as_retail(hosts, sourced["ours"], sourced["retail"])]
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


def judge_cell(cell: Cell, ours: RunData, references: Dict[str, RunData], ports: Ports, zone_of: Callable[[str], Optional[str]], skip: Sequence[str] = (),
               echo_names: Optional[Sequence[str]] = None) -> CellResult:
    """The differences of ``cell`` against its references (``references`` maps a ``Reference.id`` to its run), and what is wrong with the references themselves."""
    result = CellResult(cell.id, [])
    skip = tuple(skip)
    for ref in cell.references:
        if ref in (cell.ref_family, cell.ref_plain, cell.ref_outcome) or UDP not in skip:      # a system that cannot read the UDP slot does not need its reference
            if references.get(ref.id) is None:
                result.reference_problems.append("the retail run %s was not made" % ref.id)
    launch = ours.record.get("launch") or {}
    if cell.refusal:
        if cell.road is not None:
            result.differences += check_proxy_refusal(launch)
        else:
            result.differences += check_refusal(launch, sorted(services.echo_hosts()[0]) if echo_names is None else echo_names)
        return result
    if not launch.get("ok"):
        error = launch.get("error") or {}
        result.differences.append(Difference("launch", "launch ours=failed:%s retail=ok" % (error.get("class") or "unknown")))
        return result
    outcome: Dict[str, Dict[str, str]] = {"ours": {}, "retail": {}}
    if cell.ref_outcome is not None:      # the outcome first: what a red outcome says is all it says, the readings are compared only once the page loaded where it loads for retail through the same proxy
        judge_outcome(cell, ours, references.get(cell.ref_outcome.id), ports, result)
        if result.differences or result.reference_problems:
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
        mine = readings(ours.record, dests=dests, sync=cell.sync)
        family_ref = readings(family_run.record, dests=dests, sync=cell.sync)
        udp_ref = readings(udp_run.record, dests=dests, sync=cell.sync)
        udp_tcp = {k: v for k, v in udp_ref.items() if k.startswith("tcp.")}
        udp_ref = h3_where_reached(udp_ref, family_ref)
        for ctx in cell.contexts:
            prefix = "ctx:%s/" % ctx.name
            mine.update(readings(ours.record, ctx.name, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
            family_ref.update(readings(family_run.record, cells.DEFAULT_CONTEXT, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
            udp_tcp.update(readings(udp_run.record, cells.DEFAULT_CONTEXT, ctx.destinations, prefix, kinds=("tcp",), webrtc=False))
        if UDP not in skip and cell.ref_udp is not None and cell.ref_udp != cell.ref_family:
            family_ref = with_udp_protocol(family_ref, udp_tcp)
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
    differences, broken = compare(mine, family_ref, udp_ref, skip)
    result.differences += differences
    result.reference_problems += ["the retail reading %s was not measured" % column for column in broken]
    result.readings_ours = dict(mine)
    result.readings_retail = {**{k: v for k, v in udp_ref.items() if slot_of(k.split("/")[-1]) == UDP}, **{k: v for k, v in family_ref.items() if slot_of(k.split("/")[-1]) in (FAMILY, RESOLVER)}}
    for side, shown in (("ours", result.readings_ours), ("retail", result.readings_retail)):      # the time of the page, shown with the readings (``check_connect_start`` judged it)
        shown.update({column: value for column, value in outcome[side].items() if column.startswith(CONNECT_START_COLUMN)})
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
            found = list(check_zone(ours.record, family_run.record, cell.ref_family.net, zone_of))
        elif check == "host-ports" and family_run is not None:
            found = [_same_as_retail("webrtc.ports", host_ports_reading(ours.record.get("webrtc")), host_ports_reading(family_run.record.get("webrtc")))]
        elif check == "order":
            found = [check_order(ours.proxy_log, ports.site, family_run.site_log)] if family_run is not None else [_unmeasured("order.atyp", "the site record of the retail run of the families")]
        elif check == "leak":
            found = [check_leak(ours.site_log, cell.net)]
        elif check == "preconnect" and family_run is not None:
            plain_run = references.get(cell.ref_plain.id) if cell.ref_plain is not None else None
            found = list(check_preconnect_readings(cell, ours, family_run, ports, skip, plain_run))
            result.reference_problems += reference_resolution_problems(cell, family_run)
        elif check == "connect-target":
            found = [check_connect_target(ours.proxy_log, ports.site)]
        elif check == "connect-refused":
            found = check_connect_refused(ours, ports)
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


def judge_outcome(cell: Cell, ours: RunData, outcome_run: Optional[RunData], ports: Ports, result: CellResult) -> CellResult:
    """The outcome of a cell that has ``Cell.ref_outcome``, after its launch succeeded: for each destination of its workload, the retail run through the same proxy must have loaded it (``tcp.<dest>`` is ``ok``:
    a proxy of the lab that refuses what retail sends proves nothing, a problem of the reference) and ours must have loaded it too (a difference ``load.<dest>`` when it did not, whatever the reason), then the checks of the
    cell (``OUTCOME_CHECKS``) on the records of ours. A destination of ``Cell.unreachable`` is the other way: retail through the proxy must not have loaded it (one that did is a problem of the reference: the proxy of the lab
    tunnelled an address, so it does not take names only and the cell proves nothing), and ours loading it is the difference (``load.<dest> ours=ok expected=not loaded``). What the page was loaded over (family, protocol, HTTP/3, WebRTC) is not read here: ``tcp.<dest>`` of both runs is shown in the readings. A retail run that
    was not made is already a problem of the reference (``judge_cell``), and nothing more is said. ``judge_cell`` goes on to compare the readings with the home line (``ref_family``, ``ref_udp``) only when this found
    no difference and no problem of the reference: the outcome is the verdict, and the readings say nothing of a cell that is red here."""
    if outcome_run is None:
        return result
    dests = reads_of(cell.workload)
    mine = readings(ours.record, dests=dests, kinds=("tcp",), webrtc=False)
    theirs = readings(outcome_run.record, dests=dests, kinds=("tcp",), webrtc=False)
    result.readings_ours = dict(mine)
    result.readings_retail = dict(theirs)
    for dest in dests:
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
    for ctx in cell.contexts:      # the load of each destination in the second context of the same browser: a column of its own (``load.ctx:<name>/<dest>``), so a red says which context did not load
        prefix = "ctx:%s/" % ctx.name
        shown = readings(ours.record, ctx.name, ctx.destinations, prefix, kinds=("tcp",), webrtc=False)
        result.readings_ours.update(shown)
        for dest in (d for d in ctx.destinations if d not in cell.unreachable):
            if shown["%stcp.%s" % (prefix, dest)].split("/")[0] != "ok":
                result.differences.append(Difference("load.%s%s" % (prefix, dest), "load.%s%s ours=%s retail=ok" % (prefix, dest, shown["%stcp.%s" % (prefix, dest)])))
    for check in cell.checks:
        if check == "exit-asked":
            found = check_exit_asked(ours.proxy_log, ours.echo_log)
            result.differences += [found] if found is not None else []
        elif check == CONNECT_NAME_CHECK:
            named = check_connect_name(ours.proxy_log, ports.hint)
            result.differences += [named] if named is not None else []
        elif check == DIRECT_UDP_CHECK:
            result.differences += check_direct_udp(ours.site_log, cell.net, ours.record.get("udp_probe"))
        elif check == CONNECT_START_CHECK:
            for context, prefix, dest in connect_start_pages(cell, dests):
                late, broken = check_connect_start(ours.record, outcome_run.record, context, dest, prefix)
                result.differences += late
                result.reference_problems += [problem for problem in broken if problem not in result.reference_problems]
                reading = navigation_connect_start(ours.record, context, dest)
                result.readings_ours[connect_start_column(prefix, dest)] = cells.UNMEASURED if reading is None else "%.0f ms" % reading
                if not prefix:
                    meter = navigation_connect_start(outcome_run.record, context, dest)
                    result.readings_retail[connect_start_column(prefix, dest)] = cells.UNMEASURED if meter is None else "%.0f ms" % meter
    return result


def socks_proxy_resolves_names(ref: Reference) -> bool:
    """Whether the retail run ``ref`` goes through a SOCKS proxy that resolves the names, read from the prefs its road gives the browser (``cells.retail_road_prefs``) and its own."""
    if ref.road is None or ref.road.kind not in (proxies.SOCKS5, proxies.SOCKS4):
        return False
    return {**cells.retail_road_prefs({"kind": ref.road.kind, "host": "", "port": 0}), **dict(ref.prefs)}.get("network.proxy.socks_remote_dns") is True


def no_gathering_problems(ref: Reference, record: Dict[str, Any]) -> List[str]:
    """What is wrong with the WebRTC of a retail run whose ICE gathering cannot start: nothing when it was read, its state is ``new`` and it has no candidate.

    Retail on Windows, through a SOCKS proxy that resolves the names. Firefox 159 gives such a connection the remote address 0.0.0.0 (netwerk/base/nsSocketTransport2.cpp:1006-1017); to choose the interface nICEr
    connects a UDP socket to the remote address of the page (dom/media/webrtc/transport/third_party/nICEr/src/ice/ice_ctx.cpp:584-628), and with no address the gathering fails before its first state.
    Measured on retail 159 on Windows, one page and one variable: with the name resolved by the proxy (SOCKS4 and SOCKS5) the state stays ``new``, there is no candidate and the browser's log says
    "ICE FAILED: Couldn't gather ICE candidates"; with the name resolved by the browser, through the same proxy, and with no proxy, the gathering completes. That Windows refuses a UDP connect to 0.0.0.0
    (WSAEADDRNOTAVAIL, 10049) was measured with a socket of a script, not inside the browser. On Linux the gathering of the same run completes."""
    rtc = record.get("webrtc")
    state = rtc.get("gathering") if isinstance(rtc, dict) else None
    if state is None or state == UNMEASURED:
        return ["the retail run %s: the state of its ICE gathering was not read" % ref.id]
    problems: List[str] = []
    if state != "new" or rtc.get("candidates") != []:
        problems.append("the retail run %s: its ICE gathering is %s with %d candidates, and through a SOCKS proxy that resolves the names retail on Windows does not start it (new, 0 candidates)"
                        % (ref.id, state, len(rtc.get("candidates") or [])))
    problems += ["the retail run %s: %s" % (ref.id, e) for e in record.get("errors") or [] if e.startswith("webrtc:") and e != cells.not_complete_error("new")]
    return problems


def control_problems(runs: Dict[str, RunData], references: Sequence[Reference], system: Optional[str] = None) -> List[str]:
    """What is wrong with the retail runs themselves (a broken control, always red): a run that did not launch or read something, retail not reaching the sites over IPv6 on cli46 or cli6, or over IPv6 on cli4.
    ``system`` is the one the runs were made on (this one when None, ``system_name``): it decides only what the WebRTC of a run through a SOCKS proxy must be (``no_gathering_problems``)."""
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
        if ref.executor == EXECUTOR_PRECONNECT:
            if preconnect_reading(data.site_log) == UNMEASURED:
                problems.append("the retail run %s: the fence request is not in the record of the site, so what its preconnect did was not measured" % ref.id)
            else:
                plain = plain_scheme(ref.workload)
                if not accepts_before(data.site_log, plain, FENCE_VISIT):
                    problems.append("the retail run %s made no connection to %s before the fence: its preconnect did not happen, so there is nothing for ours to be read against" % (ref.id, services.PRE_HOST))
                if accepts_before(data.site_log, plain, REAL_VISIT) is None:
                    problems.append("the retail run %s: the real request is not in the record of the site, so whether it used the connection of the preconnect was not measured" % ref.id)
                if pre_dns_types(data) == UNMEASURED:
                    problems.append("the retail run %s: no question about %s is in the record of the lab's DNS, so what it asked was not measured" % (ref.id, services.PRE_HOST))
        gathers = not (system == "windows" and WORKLOADS[ref.workload]["webrtc"] is not None and socks_proxy_resolves_names(ref))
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
OPTIONAL_KEYS = ("until_engine", "os", "reference")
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


def judge(results: Sequence[CellResult], known: Sequence[Dict[str, Any]], perimeters: Dict[str, Perimeter], executed: Sequence[str], engine: Optional[int] = None, system: Optional[str] = None,
          host_build: Optional[int] = None) -> Verdict:
    """The one verdict "same outcome as retail": red for a difference no entry declares, a difference that cannot be declared (not measured), a reference that was not measured, and an entry of a cell
    that ran whose difference is no longer seen. ``perimeters`` says which slots a system could not read (an entry of such a column is not judged there). An entry the engine under test has closed
    (``until_engine``, see ``entry_applies``; ``engine`` is ``engine_number`` when None) and an entry of the other system (``os``; ``system`` is ``system_name`` when None) declare nothing. An entry that applies and has a ``reference`` is red, seen or not, on a host of Windows build ``WINDOWS_11_BUILD`` or more (``host_build``, the build of the Windows of the leg that
    ran, None where there is none: nothing is read from this process): the retail of the lab is no longer below it, so the entry goes."""
    verdict = Verdict()
    known = [e for e in known if entry_applies(e, engine, system)]
    for entry in known:
        if "reference" in entry and host_build is not None and host_build >= WINDOWS_11_BUILD:
            verdict.red.append("cell %s: the entry %r has the reference %s, and the build of Windows of this host is %d, at or above %d. Where: %s. How: delete the entry, the reference of the lab is not below %d anymore"
                               % (entry["cell"], entry["signature"], entry["reference"], host_build, WINDOWS_11_BUILD, KNOWN_RELATIVE, WINDOWS_11_BUILD))
    index = {(e["cell"], e["signature"]): e for e in known}
    used: set = set()
    seen: set = set()
    not_launched = {r.cell for r in results if any(d.column == "launch" for d in r.differences)}      # nothing else was read there: nothing is "no longer seen"
    for result in results:
        for problem in result.reference_problems:
            if problem.startswith("he.control ") and "answers go through" in problem:      # the browser-part problems of ``heorder.control`` name the DNS path (``answers_by_path``); the lab-side ones do not
                suffix = ("control broken: no finding about ours; the answers of the lab's DNS reach the browser through the DNS path of the client machine named in the line, which the lab sets at its build "
                          "(tests/_dualstack_lab.py, WindowsLab); correct that path")
            else:
                suffix = "control broken: no finding about ours; correct the lab or the retail build"
            verdict.red.append("cell %s: %s (%s)" % (result.cell, problem, suffix))
        for difference in result.differences:
            entry = index.get((result.cell, difference.signature))
            if entry is not None:
                used.add((result.cell, difference.signature))      # seen, or not measured: either way it is not also "no longer seen"
            if entry is not None and not difference.unmeasured and not is_time_column(difference.column):      # the time of a page is never declared (``check_connect_start``)
                seen.add((result.cell, difference.signature))
                verdict.rows.append({"cell": result.cell, "column": difference.column, "signature": difference.signature, "status": "declared", "why": entry["why"], "closes": entry["closes"]})
                continue
            status = "unmeasured" if difference.unmeasured else "differs"
            verdict.rows.append({"cell": result.cell, "column": difference.column, "signature": difference.signature, "status": status})
            if entry is not None and is_time_column(difference.column):
                verdict.red.append("cell %s: the entry %r declares the time of a page, and that cannot be declared (%s). Where: %s. How: delete the entry and correct the product" % (result.cell, difference.signature, status, KNOWN_RELATIVE))
            verdict.red.append("cell %s: %s [%s]. Where: the browser of the cell (tests/_dualstack_matrix.py, cell %s). How: correct the product so that it reads what retail reads; only a difference "
                               "the product cannot close yet is declared, in %s with its why and the line of the list of 74 that closes it (the file may only shorten against main)"
                               % (result.cell, difference.signature, status, result.cell, KNOWN_RELATIVE))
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
        verdict.known.append({"cell": cell_id, "signature": entry["signature"], "closes": entry["closes"], "status": state})
    for entry in known:
        cell_id = entry["cell"]
        if cell_id not in executed or (cell_id, entry["signature"]) in used or cell_id in not_launched:
            continue
        slot = slot_of(str(entry["signature"]).split(" ", 1)[0].split("/")[-1])
        if slot in perimeters.get(cell_id, Perimeter()).skip_slots:
            continue
        verdict.rows.append({"cell": cell_id, "column": entry["signature"].split(" ", 1)[0], "signature": entry["signature"], "status": "no longer seen", "why": entry["why"], "closes": entry["closes"]})
        # Each known difference is measured against retail in the same run: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
        verdict.red.append("cell %s: the known difference %r is no longer seen (%s). Where: %s. How: delete the entry, the product closed it (a known difference that is not seen anymore fails the gate)"
                           % (cell_id, entry["signature"], entry["closes"], KNOWN_RELATIVE))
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
    lines = ["## Dual-stack matrix: our browser against retail 159 (part %s, %s)" % (report["part"], report["platform"]), "",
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
        lines += ["| %s | %s | %s |" % (k["cell"], k["signature"].replace("|", "\\|"), k["status"]) for k in report["known"]]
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


def run_plain(side: str, raw: Dict[str, Any], echo_port: int) -> Dict[str, Any]:
    """The plain-HTTP visit of E2: the dual name over ``http`` at the port of the lab's plain echo, on the default context of ``side``."""
    record = cells.new_record(side, str(raw.get("name")))
    case = cells.parse_case(raw, side)
    with contextlib.ExitStack() as stack:
        opened = _launch(side, case, record, stack)
        if opened is None:
            return record
        url = urllib.parse.urlunsplit(("http", lab.destination_host("dual") + ":%d" % echo_port, services.FAMILY_PATH, "v=1", ""))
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
            own = {"service": "plain", "event": "accept"} if plain else {"service": "site", "event": "handshake", "transport": "tcp", "host": services.PRE_HOST}
            return sum(1 for r in lab.read_jsonl(site_log) if all(r.get(key) == value for key, value in own.items()))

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

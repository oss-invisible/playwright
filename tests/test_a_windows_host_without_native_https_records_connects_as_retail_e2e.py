"""On a Windows host below build 22000 the system resolver gives no HTTPS record (DNS type 65). Our browser declares Windows 11 and asks for it, as the
retail Firefox of that machine does; with no record back it connects as the retail Firefox 162.0.2 of the host does.

THE DECLARED LIMIT. Windows Server 2022 (build 20348, the windows-2022 image) is below Windows 11: its ``DnsQuery_A`` returns no HTTPS record. Firefox turns
its native HTTPS query on from build 22000 (``netwerk/dns/nsHostResolver.cpp``), and asks the Windows it runs on: the retail build on this image asks for no
record. Our browser asks the Windows it declares, which is Windows 11, so it sends the question, as a DNS server sees it from the retail Firefox of the
declared machine; this host answers it with no record (run 53134052534: the type 65 question goes on the wire on build 20348 and returns nothing, and on
26100 it returns the record). Up to firefox-79 the engine asked the build of the host here, and sent no question on such a host.

What is held, on the one row that runs on that image (``wrapper.e2e.host_floor``):

1. ``DnsQuery_A`` of this host, asked type 65 for a name that has an HTTPS record, returns zero records of type 65. Red the day Windows gives one: the limit is gone and is no longer declared.
2. Retail and ours, with no proxy and no DoH pref, go to ``http://<name>:<port>/page`` of a name that has an HTTPS record (a record a browser that reads it upgrades to https). The first
   connection that reaches the server is the same (plain HTTP or a TLS handshake, on that port), the page reads the same protocol, port and next hop protocol, and the DNS server of the
   lab is asked, for the name, the types of question retail asks and type 65.
3. Both of 2, with ``network.http.happy_eyeballs_enabled`` pinned to the same value on the two sides, once off and once on. Mozilla's rollout ``happy-eyeballs-release-rollout``
   (Remote Settings, release 157+) turns it on at run time, seconds after a start, so two browsers started apart can make the same visit in different states; and with it on a host with no
   global IPv6 asks no AAAA. A preference a user set wins over the rollout. The value each browser really holds is read after its visit, through Marionette, which ours is started with for
   that read as retail always is: a value that is not the pinned one is a red of its own.
4. ``network.connectivity-service.enabled`` is off on the two sides, as the retail of the lab always has it (``_proxy_lab.RETAIL_PREFS``), and read back with
   the other. Its check asks Windows for an HTTPS record of its own, gets none on this host and marks the record unavailable on the network
   (``NetworkConnectivityService.cpp``, ``OnLookupComplete``); with Happy Eyeballs off a channel then asks for no record (``nsHttpChannel.cpp``,
   ``canUseHTTPSRRonNetwork``), so whether ours asks would depend on which comes first, the check or the visit. The check resets its answer and runs again
   at startup, so there is no one moment to wait for. What is held with it off is a visit made before the check has answered.

The DNS is a server of this file on 127.0.0.1:53, and a name-resolution policy rule of Windows sends it the names under ``SUFFIX`` and no other: every lookup still goes through the DNS
Client service of the machine, as a user's does. It needs an administrator, which the Windows runners are, and the retail build (``INVPW_RETAIL_FIREFOX``); a missing one is red.
"""
from __future__ import annotations

import contextlib
import ctypes
import json
import socket
import socketserver
import sys
import threading
import uuid

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _retail_reference as retail
import webfont_probe
from _doh_servers import QTYPE_A, QTYPE_HTTPS, RCODE_OK, answer_for, build_response, encode_query, parse_query
from _proxy_lab import RETAIL_PREFS
import _marionette
from _udp_sockets import ignore_port_unreachable

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(sys.platform != "win32", reason="the resolver that is measured is the one of Windows: on Linux there is none")]

#: The build from which Firefox asks Windows for HTTPS records (``IsWin11OrLater``).
FIRST_BUILD_WITH_NATIVE_HTTPS = 22000
SEED = 6023
HE_PREF = "network.http.happy_eyeballs_enabled"
#: Off on the two sides: its answer arrives at a time of its own and decides whether a channel asks for the HTTPS record (point 4 above).
CHECK_PREF = "network.connectivity-service.enabled"
SUFFIX = ".hostfloor.test"
LOOPBACK = "127.0.0.1"
#: The system resolver of the host asks this port and no other.
DNS_PORT = 53
#: An HTTPS record with priority 1, target "." and no parameter: its presence alone makes a browser that reads it go to https.
HTTPS_RDATA = b"\x00\x01\x00"
RULE_COMMENT = "invisible host floor test"
BODY = b"<!doctype html><title>host floor</title><p>host floor</p>"


class LabDns:
    """A UDP DNS server on 127.0.0.1:53. A name under ``SUFFIX`` has the address 127.0.0.1 and an HTTPS record (its ``_<port>._https.`` form too). ``asked`` is every question, as ``(name, type)``."""

    def __init__(self) -> None:
        self.asked = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((LOOPBACK, DNS_PORT))
        ignore_port_unreachable(self.sock)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        while True:
            try:
                message, client = self.sock.recvfrom(4096)
            except ConnectionResetError:
                continue
            except OSError:
                return
            try:
                query = parse_query(message)
            except ValueError:
                continue
            self.asked.append((query.name, query.qtype))
            if query.qtype == QTYPE_HTTPS and query.name.endswith(SUFFIX):
                reply = build_response(query, RCODE_OK, ((QTYPE_HTTPS, HTTPS_RDATA),))
            else:
                name = query.name if query.name.endswith(SUFFIX) else None
                reply = answer_for({name: LOOPBACK} if name else {}, query)
            self.sock.sendto(reply, client)

    def types_asked_for(self, host: str) -> set:
        """The types asked for ``host``, under its own name or under a prefixed one (``_<port>._https.<host>``)."""
        return {qtype for name, qtype in list(self.asked) if name == host or name.endswith("." + host)}

    def close(self) -> None:
        self.sock.close()
        self.thread.join(timeout=10)


class FirstBytes(socketserver.ThreadingTCPServer):
    """A server on a port of the loopback that records how each connection that sends something begins: ``tls`` (a handshake) or ``http`` (a plain request, which it answers)."""

    daemon_threads = True

    def __init__(self) -> None:
        self.seen = []
        super().__init__((LOOPBACK, 0), _Connection)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class _Connection(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        self.request.settimeout(30)
        try:
            data = self.request.recv(4096)
            if not data:
                return
            if data[:1] == b"\x16":
                self.server.seen.append("tls")
                return
            self.server.seen.append("http" if data.startswith(b"GET ") else "other %r" % data[:16])
            self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % len(BODY) + BODY)
        except OSError:
            return


@contextlib.contextmanager
def lab_resolver():
    """The DNS of the lab, and the rule of Windows that sends it the names under ``SUFFIX``. The rule is removed at the end."""
    remove = "Get-DnsClientNrptRule | Where-Object { $_.Comment -eq '%s' } | ForEach-Object { Remove-DnsClientNrptRule -Name $_.Name -Force }; Clear-DnsClientCache" % RULE_COMMENT
    dns = LabDns()
    try:
        lab.powershell("Add-DnsClientNrptRule -Namespace '%s' -NameServers '%s' -Comment '%s'; Clear-DnsClientCache" % (SUFFIX, LOOPBACK, RULE_COMMENT))
        yield dns
    finally:
        try:
            lab.powershell(remove, check=False)
        finally:
            dns.close()


class _DnsRecord(ctypes.Structure):
    """The head of ``DNS_RECORDA`` (``windns.h``)."""


_DnsRecord._fields_ = [("pNext", ctypes.POINTER(_DnsRecord)), ("pName", ctypes.c_char_p), ("wType", ctypes.c_ushort), ("wDataLength", ctypes.c_ushort),
                       ("Flags", ctypes.c_uint32), ("dwTtl", ctypes.c_uint32), ("dwReserved", ctypes.c_uint32)]


def dns_query_a(name: str, qtype: int):
    """``DnsQuery_A(name, qtype, DNS_QUERY_STANDARD)``, the call Firefox makes: ``(status, the types of the records it returned)``."""
    dnsapi = ctypes.WinDLL("dnsapi")
    first = ctypes.POINTER(_DnsRecord)()
    status = dnsapi.DnsQuery_A(name.encode("ascii"), ctypes.c_ushort(qtype), 0, None, ctypes.byref(first), None)
    types = []
    record = first
    while record:
        types.append(record.contents.wType)
        record = record.contents.pNext
    if first:
        dnsapi.DnsRecordListFree(first, 1)
    return status, types


def ask_the_lab(name: str, qtype: int) -> bytes:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(30)
        sock.sendto(encode_query(name, qtype), (LOOPBACK, 53))
        return sock.recv(4096)


def visit(goto, evaluate, url: str):
    """What the page reads after going to ``url``: ``[protocol, port, next hop protocol]``, or the error of a navigation that failed."""
    try:
        goto(url)
        return evaluate("[location.protocol, location.port, performance.getEntriesByType('navigation')[0].nextHopProtocol]")
    except Exception as failure:  # noqa: BLE001  a failed navigation is an outcome to compare, not an end of the test
        return "navigation failed: %s" % type(failure).__name__


def prefs_of_ours(names) -> dict:
    """``{name: value}`` of the prefs ``names`` as the running browser of ours uses them, read through its Marionette in chrome scope (the profile is found in its command line)."""
    marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port())
    try:
        marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        marionette.call("Marionette:SetContext", {"value": "chrome"})
        return {name: json.loads(marionette.call("WebDriver:ExecuteScript", {"script": cells.EFFECTIVE_PREF_JS, "args": [name]})["value"])["value"]
                for name in names}
    finally:
        marionette.close()


def test_no_native_https_record_and_the_first_connection_of_retail(firefox_binary, monkeypatch):
    from invisible_playwright import InvisiblePlaywright

    host_build = sys.getwindowsversion().build
    assert host_build < FIRST_BUILD_WITH_NATIVE_HTTPS, (
        "this test is for a Windows host below build %d (the windows-2022 leg of wrapper.e2e.host_floor); this machine is 10.0.%d" % (FIRST_BUILD_WITH_NATIVE_HTTPS, host_build))
    executable = retail.retail_executable()
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    token = uuid.uuid4().hex[:8]
    names = {who: "%s-%s%s" % (who, token, SUFFIX) for who in ("windows", "retail-off", "ours-off", "retail-on", "ours-on")}

    with lab_resolver() as dns:
        # the limit: the record is there (the lab gives it), Windows reaches the lab for the name (A), and DnsQuery_A returns no record of type 65
        assert HTTPS_RDATA in ask_the_lab(names["windows"], QTYPE_HTTPS), "the DNS of the lab does not give the HTTPS record"
        status, types = dns_query_a(names["windows"], QTYPE_A)
        assert status == 0 and QTYPE_A in types, "Windows does not resolve a name of the lab (status %s, types %s): the policy rule is not in force" % (status, types)
        status, types = dns_query_a(names["windows"], QTYPE_HTTPS)
        print("DnsQuery_A type 65 on build %d: status %s, record types %s, questions the lab got %s" % (host_build, status, types, sorted(dns.types_asked_for(names["windows"]))))
        # 0 success, 9501 DNS_INFO_NO_RECORDS: a call that fails also returns no record, and that would prove nothing
        assert status in (0, 9501), "DnsQuery_A for the HTTPS record did not answer (status %s)" % status
        assert QTYPE_HTTPS not in types, (
            "Windows build %d now returns a native HTTPS record: the declared limit of this host is gone, and so is what this test holds" % host_build)

        readings, held = {}, {}

        def reading(who, goto_evaluate):
            goto, evaluate = goto_evaluate
            with FirstBytes() as server:
                try:
                    page = visit(goto, evaluate, "http://%s:%d/page" % (names[who], server.server_address[1]))
                finally:
                    server.shutdown()
                readings[who] = {"first connection": server.seen[0] if server.seen else None, "page": page if isinstance(page, str) else [page[0], int(page[1]) == server.server_address[1], page[2]],
                                 "types asked": sorted(dns.types_asked_for(names[who]))}

        prefs = {name: value for name, value in RETAIL_PREFS.items() if name != "dom.security.https_first"}
        for state, label in ((False, "off"), (True, "on")):
            retail_side, ours_side = "retail-" + label, "ours-" + label
            pinned = {HE_PREF: state, CHECK_PREF: False}
            with cells.CellRetailSession(executable, {**prefs, **pinned}, {}, marionette_recommended=True) as session:
                driver = retail.RetailDriver(session)
                reading(retail_side, (driver.goto, driver.eval))
                held[retail_side] = {name: cells.read_pref(session, name)["value"] for name in pinned}
            with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True,
                                     **_marionette.launch(pinned)) as browser:
                page = browser.new_context().new_page()
                reading(ours_side, (page.goto, page.evaluate))
                held[ours_side] = prefs_of_ours(pinned)

    for state, label in ((False, "off"), (True, "on")):
        retail_read, ours_read = readings["retail-" + label], readings["ours-" + label]
        print("%s %s\nretail: %s\nours:   %s" % (HE_PREF, label, retail_read, ours_read))
        values = {who: held[who + "-" + label] for who in ("retail", "ours")}
        pinned = {HE_PREF: state, CHECK_PREF: False}
        assert values == {"retail": pinned, "ours": pinned}, "the prefs were not the pinned %s after the visit, so the two sides are not compared in one state: %s" % (pinned, values)
        assert retail_read["first connection"] == "http" and QTYPE_A in retail_read["types asked"], "the reference did not reach the server through the DNS of the lab (%s %s): %s" % (HE_PREF, label, retail_read)
        # retail asks the Windows of the host, which is below 11; ours asks the Windows it declares, and sends the question of the HTTPS record too
        expected = {**retail_read, "types asked": sorted(set(retail_read["types asked"]) | {QTYPE_HTTPS})}
        assert ours_read == expected, "ours does not connect as retail on the same host, with the HTTPS question of the declared Windows 11 (%s %s):\nretail: %s\nours:   %s" % (HE_PREF, label, retail_read, ours_read)

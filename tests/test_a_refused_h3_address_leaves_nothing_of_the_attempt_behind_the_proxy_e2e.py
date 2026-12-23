"""E2E: behind a SOCKS5 proxy whose exit has no IPv6, a connection to an HTTP/3 site on an IPv6 address that the engine refuses leaves nothing alive: not the connection attempt, not the request, not the channel, not the window that asked for it.

What it proves. The engine refuses the UDP socket of an HTTP/3 connection to an IPv6 address when the exit of the context has no IPv6 (network/ipv6-literal, ``StealthUdpPeerRefused``). With Happy Eyeballs on (behind the SOCKS5 proxy of the
session) a connection attempt whose ``Start()`` returns false keeps its callbacks for ever (Mozilla's ``ConnectionEstablisher``), so the attempt, the transaction, the channel and the window that made the request stay in memory until the browser ends.
The refusal now reaches the attempt as a failed connection on the next turn of the socket thread. A site cannot read memory; what is at stake is a browser that grows with every page on such a road.

What a page reads, against retail. A ``fetch`` of the same URL, from a page of the lab: retail Firefox 159 on a host with no IPv6 route (the runners have none: the send to the address fails with ``ENETUNREACH``) is the user at home whose road has no IPv6,
and ours must read what it reads. That is measured here, not declared.

Both browsers run with Happy Eyeballs on (the pref of the rollout of a release Firefox): without it there is no connection attempt that can leak.

The road. A name with an AAAA record only (``2001:db8::7``, a documentation address, so no server has to answer and no datagram may leave) and an HTTPS record ``1 . alpn=h3 port=<port>``; the lab SOCKS5 proxy declares an IPv4 exit and no IPv6 one, and its relay
is whole (the STUN server of the lab), so the engine is allowed HTTP/3 behind it. A server on the address would be reached by nothing: the refusal is before the first datagram.

The order of the assertions. First that the refusal happened: an HTTP/3 connection attempt for the name was made (the engine's log) and no datagram of the relay was for the address. Without that the count would pass with nothing refused. Then, after the pages are
closed, ``page.request_gc()`` is asked until the counts are at zero (a bounded number of collections, never a time): every UDP connection establisher and every Happy Eyeballs attempt that the log says were made are destroyed, every channel of the name is destroyed,
and every window of the parent process that was made for the three pages is destroyed. The counts are read from the engine's own log (``MOZ_LOG``), which is written to the test's own folder and removed at the end.

Red on the engine of firefox-77: the attempts, the establishers, the channels and the windows stay.
"""
from __future__ import annotations

import re
import secrets
import shutil
import socket
from pathlib import Path
from typing import Any, Dict, List, Set

import pytest

import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_cells import HTTP3_PREFS
from _dualstack_dns import encode_https
from _proxy_lab import ZONE, Lab, ours_tab, retail_tab
from _socks_servers import EXIT, FakeStun
from _stock_twin import BrokenControl

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: An IPv6 address of the documentation range: global scope for the engine (it is not loopback, link-local or a mapped IPv4), and routed nowhere.
ADDRESS = "2001:db8::7"
#: The port of the HTTP/3 service of the HTTPS record.
PORT = 8443
#: The SOCKS5 address type of an IPv6 destination: the relay records the destination of a datagram outside the lab by its type, not by its address.
ATYP_IPV6 = 4
#: Happy Eyeballs, which a release Firefox has off by default and a user of its rollout has on: the connection attempt that leaked exists only with it, so both browsers run with it.
HAPPY_EYEBALLS = {"network.http.happy_eyeballs_enabled": True}
#: The pages that are opened, fetch the site and are closed.
PAGES = 3
#: The collections asked before the counts are read as they are: a number of round trips, not a time.
COLLECTIONS = 40
#: What the engine writes for the objects this test counts, and for the windows of the parent process.
MOZ_LOG = "sync,nsHttp:5,DocShellAndDOMWindowLeak:4"
#: What a page reads of the fetch: the rejection, or that it resolved; the signal ends a request that never answers, so that the reading is one of the page and the test does not hang.
FETCH = "fetch('%s', {mode: 'no-cors', cache: 'no-store', signal: AbortSignal.timeout(20000)}).then(() => 'resolved', e => e.name + ': ' + e.message)"

LINE = re.compile(r"^\[(?P<thread>[^\]]*)\]: [VDIWE]/(?:nsHttp|DocShellAndDOMWindowLeak) (?P<text>.*)$")
ESTABLISHER = re.compile(r"ConnectionEstablisher (?P<what>ctor|dtor):(?P<at>\w+)")
ATTEMPT = re.compile(r"HappyEyeballsConnectionAttempt (?P<what>ctor|dtor) (?P<at>\w+)")
UDP_START = re.compile(r"UDPConnectionEstablisher::CreateAndConfigureUDPConn \[this=(?P<at>\w+) info=(?P<info>.*)")
CHANNEL_INIT = re.compile(r"HttpBaseChannel::Init \[this=(?P<at>\w+)\]")
CHANNEL_URI = re.compile(r"^uri=(?P<uri>\S+)")
CHANNEL_END = re.compile(r"Destroying nsHttpChannel \[this=(?P<at>\w+),")
WINDOW = re.compile(r"(?P<what>\+\+|--)DOMWINDOW == \d+ \(\w+\) \[pid = (?P<pid>\d+)\] \[serial = (?P<serial>\d+)\]")


def _parent_log(folder: Path) -> str:
    """The text of the log of the parent process: the one that holds the lines of the channels (the child processes write their own files, ``.child-``, which are not read)."""
    texts = [path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.glob("*")) if ".child-" not in path.name]
    return "".join(text for text in texts if "nsHttp" in text and "HttpBaseChannel::Init" in text)


def _alive(text: str, name: str, windows_before: Set[str]) -> Dict[str, Any]:
    """The establishers, attempts, channels of ``name`` and windows of the parent that the log says were made and not destroyed (the windows: those made after ``windows_before``), and the HTTP/3 attempts for the name."""
    establishers: Set[str] = set()
    attempts: Set[str] = set()
    channels: Set[str] = set()
    initing: Dict[str, str] = {}
    windows: Set[str] = set()
    udp_for_name: List[str] = []
    for line in text.splitlines():
        match = LINE.match(line)
        if not match:
            continue
        thread, message = match.group("thread"), match.group("text")
        for pattern, alive in ((ESTABLISHER, establishers), (ATTEMPT, attempts)):
            found = pattern.search(message)
            if found:
                (alive.add if found.group("what") == "ctor" else alive.discard)(found.group("at"))
        start = UDP_START.search(message)
        if start and name in start.group("info"):
            udp_for_name.append(start.group("at"))
        if CHANNEL_INIT.search(message):
            initing[thread] = CHANNEL_INIT.search(message).group("at")
        uri = CHANNEL_URI.match(message)
        if uri and thread in initing:
            at = initing.pop(thread)
            if name in uri.group("uri"):
                channels.add(at)
        end = CHANNEL_END.search(message)
        if end:
            channels.discard(end.group("at"))
        window = WINDOW.search(message)
        if window:
            key = "%s/%s" % (window.group("pid"), window.group("serial"))
            (windows.add if window.group("what") == "++" else windows.discard)(key)
    return {"establishers": sorted(establishers), "attempts": sorted(attempts), "channels": sorted(channels), "windows": sorted(windows - windows_before), "udp_for_name": udp_for_name}


def _all_windows(text: str) -> Set[str]:
    return {"%s/%s" % (m.group("pid"), m.group("serial")) for m in WINDOW.finditer(text)}


def _no_ipv6_route_here() -> None:
    probe = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    try:
        probe.connect((ADDRESS, PORT))
    except OSError:
        return
    finally:
        probe.close()
    raise BrokenControl("this machine has an IPv6 route to %s, so retail here is not the user whose road has no IPv6, and this says nothing about ours" % ADDRESS)


def test_a_refused_ipv6_address_of_an_h3_site_leaves_no_attempt_channel_or_window_alive(tmp_path, monkeypatch):
    _no_ipv6_route_here()
    lab = Lab(tmp_path)
    stun = FakeStun(EXIT)
    logs = tmp_path / "moz-log"
    logs.mkdir()
    try:
        name = "v%s.%s" % (secrets.token_hex(6), ZONE)
        url = "https://%s:%d/" % (name, PORT)
        lab.doh.names[name] = ADDRESS
        lab.doh.records[(shared.https_question(PORT, name), QTYPE_HTTPS)] = encode_https("1 . alpn=h3 port=%d" % PORT)
        with retail_tab(lab, dict(shared.RETAIL_USER_PREFS, **HTTP3_PREFS, **HAPPY_EYEBALLS)) as (evaluate, _pause, goto):
            goto(lab.page_url())
            retail = evaluate(FETCH % url)
        assert lab.doh.queries_for(name), "retail never asked the FakeDoh for %s" % name
        if not retail.startswith("TypeError: "):
            raise BrokenControl("retail Firefox 159 did not fail the fetch of an address it cannot reach as a network error: %s" % retail)

        # The environment is set after the retail browser ended: only ours writes the log.
        monkeypatch.setenv("MOZ_LOG", MOZ_LOG)
        monkeypatch.setenv("MOZ_LOG_FILE", str(logs / "moz-%PID"))
        opened: List[Any] = []
        ours: List[str] = []
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path, extra_prefs=dict(HTTP3_PREFS, **HAPPY_EYEBALLS), udp_stun_servers=["%s:%d" % stun.address], pages=opened) as (_evaluate, _pause, goto, _proxy):
            stays = opened[0]
            goto(lab.page_url())
            windows_before = _all_windows(_parent_log(logs))
            for _ in range(PAGES):
                page = stays.context.new_page()
                page.goto(lab.page_url(), wait_until="load", timeout=45000)
                ours.append(page.evaluate("() => %s" % (FETCH % url)))
                page.close()

            # The refusal, before any count: an HTTP/3 attempt for the name, and no datagram of the relay for the address.
            read = _alive(_parent_log(logs), name, windows_before)
            assert read["udp_for_name"], "no HTTP/3 connection attempt for %s was made, so nothing was refused (the fetches read %s)" % (name, ours)
            datagrams = [r for r in lab.proxy_log if r.get("command") == "UDP" and r.get("atyp") == ATYP_IPV6]
            assert not datagrams, "the relay saw datagrams for the address the engine refuses: %s" % datagrams[:3]

            for _ in range(COLLECTIONS):
                stays.request_gc()
                read = _alive(_parent_log(logs), name, windows_before)
                if not (read["establishers"] or read["attempts"] or read["channels"] or read["windows"]):
                    break
        left = {what: len(read[what]) for what in ("establishers", "attempts", "channels", "windows")}
        assert left == {"establishers": 0, "attempts": 0, "channels": 0, "windows": 0}, (
            "after %d pages fetched the refused address and were closed, and %d collections, these are still alive: %s; %d HTTP/3 attempts were for the name; the fetches read %s" % (PAGES, COLLECTIONS, left, len(read["udp_for_name"]), ours))
        assert ours == [retail] * PAGES, "a page of ours reads %s of the fetch of the refused address, retail on a road with no IPv6 reads %r" % (ours, retail)
    finally:
        stun.close()
        lab.close()
        shutil.rmtree(logs, ignore_errors=True)

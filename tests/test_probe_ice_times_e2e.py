"""Probe, not for merge (F345): ICE gathering of a user at home with no proxy (retail 159) against ours behind a SOCKS5 proxy that only carries TCP.

The same page, three cases (no STUN server, one that answers, one whose datagrams are dropped), the two arms taking turns. It reports every candidate with
its instant and the gathering state over time; it judges nothing but that every gathering was read."""
from __future__ import annotations

import http.server
import ipaddress
import json
import socket
import struct
import threading
import time
import warnings

import pytest

from _retail_reference import RetailDriver, RetailSession, retail_executable
from test_declared_host_network_e2e import NETWORK_ENV, V4_ONLY
from test_webrtc_realness import _e2e_binary, _launch

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

PAGE = b"""<!doctype html><meta charset=utf-8><pre id=o></pre><script>
(async () => {
  const q = new URLSearchParams(location.search);
  const pc = new RTCPeerConnection(q.has('stun') ? {iceServers: [{urls: 'stun:' + q.get('stun')}]} : {});
  pc.createDataChannel('x');
  const offer = await pc.createOffer();
  const events = [], t0 = performance.now(), at = () => Math.round(performance.now() - t0);
  pc.onicecandidate = e => events.push([at(), 'cand', e.candidate ? e.candidate.candidate : null]);
  const end = new Promise(r => { pc.onicegatheringstatechange = () => { events.push([at(), 'state', pc.iceGatheringState]); if (pc.iceGatheringState === 'complete') r(); };
    setTimeout(r, 45000); });
  await pc.setLocalDescription(offer);
  events.push([at(), 'sld', pc.iceGatheringState]);
  await end;
  document.getElementById('o').textContent = JSON.stringify({total: at(), state: pc.iceGatheringState, events});
})().catch(e => { document.getElementById('o').textContent = JSON.stringify({error: String(e)}); });
</script>"""

#: The address the answering server gives back: documentation range, so that the srflx candidate is never the host one.
MAPPED = ("203.0.113.7", 40000)
COOKIE = 0x2112A442


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


@pytest.fixture
def ice_page():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()


class _Stun:
    """A STUN server on the machine's own IPv4 (not the loopback). It counts what reaches it and answers a binding request only if asked to."""

    def __init__(self, answers):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            host = s.getsockname()[0]
        assert not ipaddress.ip_address(host).is_loopback
        self.answers = answers
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, 0))
        self.server = "%s:%d" % (host, self.sock.getsockname()[1])
        self.got = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                data, peer = self.sock.recvfrom(2048)
            except ConnectionResetError:
                continue
            except OSError:
                return
            self.got += 1
            if self.answers and len(data) >= 20 and data[:2] == b"\x00\x01":
                port = MAPPED[1] ^ (COOKIE >> 16)
                address = struct.unpack("!I", socket.inet_aton(MAPPED[0]))[0] ^ COOKIE
                value = struct.pack("!BBHI", 0, 1, port, address)
                attribute = struct.pack("!HH", 0x0020, len(value)) + value
                self.sock.sendto(struct.pack("!HH", 0x0101, len(attribute)) + data[4:20] + attribute, peer)


def _result(read):
    deadline = time.monotonic() + 80
    while time.monotonic() < deadline:
        text = read()
        if text:
            got = json.loads(text)
            assert "error" not in got, got["error"]
            return got
        time.sleep(0.2)
    raise AssertionError("the page never wrote its result")


def _short(event):
    at, what, value = event
    if what != "cand":
        return "%d %s=%s" % (at, what, value)
    if not value:
        return "%d cand=end" % at
    words = value.split()
    address = words[4]
    kind = "mdns" if address.endswith(".local") else "mapped" if address == MAPPED[0] else \
        "unspecified" if ipaddress.ip_address(address).is_unspecified else "private" if ipaddress.ip_address(address).is_private else "public"
    extra = " " + words[words.index("tcptype") + 1] if "tcptype" in words else ""
    return "%d %s/%s/%s%s" % (at, words[7], words[2].lower(), kind, extra)


def test_ice_of_a_home_user_without_a_proxy_and_ours_behind_tcp_only(ice_page, socks5_tcp_only, monkeypatch):
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    monkeypatch.setenv(NETWORK_ENV, V4_ONLY)
    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "",
             "media.peerconnection.ice.obfuscate_host_addresses": True}
    read = "() => document.getElementById('o').textContent"
    read_count = 0
    with _launch(binary_path=binary, proxy={"server": "socks5://127.0.0.1:%d" % socks5_tcp_only.port}, extra_prefs=prefs, seed=42) as browser, \
            RetailSession(retail_executable(), 1.0) as session:
        driver = RetailDriver(session)
        for rep in (1, 2):
            for case in ("none", "answering", "silent"):
                for arm in ("retail", "ours"):
                    stun = _Stun(case == "answering") if case != "none" else None
                    url = ice_page + ("?stun=" + stun.server if stun else "?n=%d%s" % (rep, arm))
                    associates = socks5_tcp_only.udp_associate_attempts
                    if arm == "retail":
                        driver.goto(url)
                        got = _result(lambda: driver.eval("document.getElementById('o').textContent"))
                        driver.goto("about:blank")
                    else:
                        context = browser.new_context()
                        page = context.new_page()
                        page.goto(url, wait_until="load", timeout=60000)
                        got = _result(lambda: page.evaluate(read))
                        context.close()
                    warnings.warn("F345 rep%d %s %s total=%d %s stun_got=%s udp_associates=%d | %s" % (
                        rep, case, arm, got["total"], got["state"], stun.got if stun else "-",
                        socks5_tcp_only.udp_associate_attempts - associates, "; ".join(_short(e) for e in got["events"])))
                    read_count += 1
                    if stun:
                        stun.sock.close()
    assert read_count == 12

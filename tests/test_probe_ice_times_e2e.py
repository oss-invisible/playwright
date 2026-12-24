"""Probe, not for merge (P9.20): the time of ICE gathering behind a proxy, ours against the retail 159 in the same job.

The page itself gathers (offer and answer) and writes the two SDPs into the document; both browsers go through the same local SOCKS5 proxy. Ours declares one
adapter (192.168.31.7): no address of the machine under it may appear, and every address field has the kind retail shows on its own machine."""
from __future__ import annotations

import http.server
import ipaddress
import json
import socket
import threading
import time
import warnings

import pytest

from _retail_reference import RetailDriver, RetailSession, retail_executable
from test_declared_host_network_e2e import NETWORK_ENV, V4_ONLY
from test_webrtc_realness import _e2e_binary, _launch

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

DECLARED = "192.168.31.7"

PAGE = b"""<!doctype html><meta charset=utf-8><pre id=o></pre><script>
(async () => {
  if (location.search === '?mic') await navigator.mediaDevices.getUserMedia({audio: true});
  const q = new URLSearchParams(location.search);
  const cfg = q.has('stun') ? {iceServers: [{urls: 'stun:' + q.get('stun')}]} : {};
  const a = new RTCPeerConnection(cfg), b = new RTCPeerConnection(cfg);
  const times = {};
  const timed = async (name, pc, d) => { const t = performance.now(); await pc.setLocalDescription(d); await done(pc); times[name] = [Math.round(performance.now() - t), pc.iceGatheringState]; };
  a.createDataChannel('x');
  const done = pc => new Promise(r => { const f = () => { if (pc.iceGatheringState === 'complete') r(); };
    pc.addEventListener('icegatheringstatechange', f); f(); setTimeout(r, 60000); });
  await timed('offer', a, await a.createOffer());
  await b.setRemoteDescription(a.localDescription);
  await timed('answer', b, await b.createAnswer());
  document.getElementById('o').textContent = JSON.stringify({offer: a.localDescription.sdp, answer: b.localDescription.sdp, times});
})().catch(e => { document.getElementById('o').textContent = JSON.stringify({error: String(e)}); });
</script>"""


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
def sdp_page():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()


def _machine_addresses():
    found = {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None)}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))        # sends nothing: only asks which address the default route would use
        found.add(s.getsockname()[0])
    return {a.split("%")[0] for a in found if not ipaddress.ip_address(a.split("%")[0]).is_loopback}


def _literals(sdp):
    """(field, address) of every place an SDP writes an address."""
    out = []
    for line in sdp.splitlines():
        words = line.split()
        if line.startswith("c="):
            out.append(("c", words[-1]))
        elif line.startswith("o="):
            out.append(("o", words[-1]))
        elif line.startswith("a=rtcp:") and len(words) == 4:
            out.append(("a=rtcp", words[-1]))
        elif line.startswith("a=candidate:"):
            out.append(("candidate", words[4]))
            if "raddr" in words:
                out.append(("raddr", words[words.index("raddr") + 1]))
    return out


def _kind(address, own):
    if address in own:
        return "own"
    if address.endswith(".local"):
        return "mdns"
    ip = ipaddress.ip_address(address)
    if ip.is_unspecified:
        return "unspecified"
    if ip.is_loopback:
        return "loopback"
    return "other-private" if ip.is_private or ip.is_link_local else "public"


class _SilentStun:
    """A STUN server that answers nothing, on the machine's own IPv4 (not the loopback): it counts what reaches it."""

    def __init__(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            host = s.getsockname()[0]
        assert not ipaddress.ip_address(host).is_loopback
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, 0))
        self.server = "%s:%d" % (host, self.sock.getsockname()[1])
        self.got = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                data, _ = self.sock.recvfrom(2048)
            except OSError:
                return
            self.got.append((time.monotonic(), len(data)))


def _candidates(sdp):
    """(type, transport, kind of address) of every candidate line."""
    out = []
    for line in sdp.splitlines():
        if line.startswith("a=candidate:"):
            words = line.split()
            out.append((words[7], words[2].lower(), "mdns" if words[4].endswith(".local") else
                        "unspecified" if ipaddress.ip_address(words[4]).is_unspecified else
                        "private" if ipaddress.ip_address(words[4]).is_private else "public"))
    return out


def _result(read):
    deadline = time.monotonic() + 200
    while time.monotonic() < deadline:
        text = read()
        if text:
            got = json.loads(text)
            assert "error" not in got, got["error"]
            return got
        time.sleep(0.2)
    raise AssertionError("the page never wrote its SDPs")


def _proxy_prefs(port):
    return {"network.proxy.type": 1, "network.proxy.socks": "127.0.0.1", "network.proxy.socks_port": port,
            "network.proxy.socks_version": 5, "network.proxy.socks_remote_dns": True,
            "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}


@pytest.mark.parametrize("stun", [False, True], ids=["no-server", "silent-stun"])
def test_ice_gathering_behind_a_proxy_takes_what_it_takes_on_retail(stun, sdp_page, socks5_tcp_only, monkeypatch):
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    machine = _machine_addresses()
    silent = _SilentStun()
    url = sdp_page + ("?stun=" + silent.server if stun else "")
    media = {}
    monkeypatch.setenv(NETWORK_ENV, V4_ONLY)

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "",
             "media.peerconnection.ice.obfuscate_host_addresses": True, **media}
    with _launch(binary_path=binary, proxy={"server": "socks5://127.0.0.1:%d" % socks5_tcp_only.port}, extra_prefs=prefs, seed=42) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load", timeout=60000)
        ours = _result(lambda: page.evaluate("() => document.getElementById('o').textContent"))
    ours_wire = (len(silent.got), socks5_tcp_only.udp_associate_attempts)

    with RetailSession(retail_executable(), 1.0) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        direct = _result(lambda: driver.eval("document.getElementById('o').textContent"))
        direct_report = "F345 retail without a proxy: times %r, candidates of the offer %r" % (direct["times"], _candidates(direct["offer"]))
        driver.goto("about:blank")
        driver.chrome.script(
            "for (const [k, v] of Object.entries(arguments[0])) {"
            " if (typeof v === 'boolean') Services.prefs.setBoolPref(k, v);"
            " else if (typeof v === 'number') Services.prefs.setIntPref(k, v);"
            " else Services.prefs.setStringPref(k, v); } return JSON.stringify({});",
            ({**_proxy_prefs(socks5_tcp_only.port), **media},))
        driver.goto(url)
        retail = _result(lambda: driver.eval("document.getElementById('o').textContent"))
        prefs_read = driver.chrome.script(
            "const d = Services.prefs.getDefaultBranch(''); const out = {};"
            " for (const n of ['media.peerconnection.ice.proxy_only', 'media.peerconnection.ice.proxy_only_if_behind_proxy',"
            " 'media.peerconnection.ice.proxy_only_if_pbmode', 'media.peerconnection.ice.default_address_only',"
            " 'media.peerconnection.ice.no_host', 'media.peerconnection.mtransport_process', 'network.process.enabled']) {"
            " let dv = null; try { dv = d.getBoolPref(n); } catch (e) {}"
            " out[n] = [Services.prefs.getBoolPref(n, null), dv, Services.prefs.prefHasUserValue(n)]; }"
            " return JSON.stringify(out);", ())
        warnings.warn("%s | F345 retail behind the proxy, prefs [value, default, user value]: %s" % (direct_report, prefs_read))

    retail_wire = (len(silent.got) - ours_wire[0], socks5_tcp_only.udp_associate_attempts - ours_wire[1])
    silent.sock.close()
    report = "P920 stun=%s ours=%r retail=%r" % (stun, ours["times"], retail["times"])
    report += " | F345 (datagrams at the STUN, UDP associates) ours=%r retail=%r | candidates of the offer ours=%r retail=%r" % (
        ours_wire, retail_wire, _candidates(ours["offer"]), _candidates(retail["offer"]))
    warnings.warn(report)
    for name in ("offer", "answer"):
        assert ours["times"][name][1] == retail["times"][name][1] == "complete", report
        assert abs(ours["times"][name][0] - retail["times"][name][0]) <= max(100, retail["times"][name][0] // 4), report

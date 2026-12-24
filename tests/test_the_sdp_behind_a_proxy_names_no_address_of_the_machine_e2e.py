"""The SDP a page reads behind a proxy names no address of the machine, and writes its address fields as the retail Firefox does.

The page itself gathers (offer and answer) and writes the two SDPs into the document; both browsers go through the same local SOCKS5 proxy. Ours declares one
adapter (192.168.31.7): neither an address of the machine under it nor another private one may appear in any line, and the session and default-address lines
(``o=``, ``c=``, ``a=rtcp``) have the kind retail writes on its own machine."""
from __future__ import annotations

import http.server
import ipaddress
import json
import socket
import threading
import time

import pytest

from _retail_reference import RetailDriver, RetailSession, retail_executable
from test_declared_host_network_e2e import NETWORK_ENV, V4_ONLY
from test_webrtc_realness import _e2e_binary, _launch

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

DECLARED = "192.168.31.7"

PAGE = b"""<!doctype html><meta charset=utf-8><pre id=o></pre><script>
(async () => {
  if (location.search === '?mic') await navigator.mediaDevices.getUserMedia({audio: true});
  const a = new RTCPeerConnection(), b = new RTCPeerConnection();
  a.createDataChannel('x');
  const done = pc => new Promise(r => { const f = () => { if (pc.iceGatheringState === 'complete') r(); };
    pc.addEventListener('icegatheringstatechange', f); f(); setTimeout(r, 30000); });
  await a.setLocalDescription(await a.createOffer());
  await done(a);
  await b.setRemoteDescription(a.localDescription);
  await b.setLocalDescription(await b.createAnswer());
  await done(b);
  document.getElementById('o').textContent = JSON.stringify({offer: a.localDescription.sdp, answer: b.localDescription.sdp});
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


def _result(read):
    deadline = time.monotonic() + 90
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


@pytest.mark.parametrize("mic", [False, True], ids=["no-permission", "microphone-granted"])
def test_the_sdp_behind_a_proxy_names_no_address_of_the_machine(mic, sdp_page, socks5_tcp_only, monkeypatch):
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    machine = _machine_addresses()
    url = sdp_page + ("?mic" if mic else "")
    media = {"media.navigator.permission.disabled": True, "media.navigator.streams.fake": True} if mic else {}
    monkeypatch.setenv(NETWORK_ENV, V4_ONLY)

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "",
             "media.peerconnection.ice.obfuscate_host_addresses": True, **media}
    with _launch(binary_path=binary, proxy={"server": "socks5://127.0.0.1:%d" % socks5_tcp_only.port}, extra_prefs=prefs, seed=42) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load", timeout=60000)
        ours = _result(lambda: page.evaluate("() => document.getElementById('o').textContent"))

    with RetailSession(retail_executable(), 1.0) as session:
        driver = RetailDriver(session)
        driver.chrome.script(
            "for (const [k, v] of Object.entries(arguments[0])) {"
            " if (typeof v === 'boolean') Services.prefs.setBoolPref(k, v);"
            " else if (typeof v === 'number') Services.prefs.setIntPref(k, v);"
            " else Services.prefs.setStringPref(k, v); } return JSON.stringify({});",
            ({**_proxy_prefs(socks5_tcp_only.port), **media},))
        driver.goto(url)
        retail = _result(lambda: driver.eval("document.getElementById('o').textContent"))

    read = {}
    for side, got, own in (("ours", ours, {DECLARED}), ("retail", retail, machine)):
        read[side] = {name: sorted({(field, _kind(address, own)) for field, address in _literals(got[name])}) for name in ("offer", "answer")}

    for name in ("offer", "answer"):
        leaked = [(field, address) for field, address in _literals(ours[name]) if address in machine]
        assert not leaked, "%s names an address of the machine: %r" % (name, leaked)
        foreign = [(field, address) for field, address in _literals(ours[name]) if _kind(address, {DECLARED}) == "other-private"]
        assert not foreign, "%s names a private address that is not the declared one: %r" % (name, foreign)
        # The session line and the default address fields: candidates of the list differ by the proxy road and are judged by their own tests.
        keep = ("c", "o", "a=rtcp")
        assert [x for x in read["ours"][name] if x[0] in keep] == [x for x in read["retail"][name] if x[0] in keep], (read["ours"][name], read["retail"][name])

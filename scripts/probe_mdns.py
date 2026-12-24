"""Probe (not part of the suite), F333. Two RTCPeerConnections of one page connect a data channel, retail Firefox 159 and ours, with
media.peerconnection.ice.obfuscate_host_addresses true and false, arms in turn on one runner. Only kinds of the candidates are printed, never addresses.
Criterion, written before any number: the cause of F333 is the runner's mDNS if retail fails with the obfuscation on and connects with it off."""
import http.server, json, os, socket, struct, subprocess, sys, threading, time

sys.path.insert(0, "tests")
import _retail_reference as retail  # noqa: E402

PREF = "media.peerconnection.ice.obfuscate_host_addresses"
PASSES = 20
PAGE = b"""<!doctype html><script>
window.result = null;
(async () => {
  const a = new RTCPeerConnection(), b = new RTCPeerConnection(), kinds = [];
  const kind = c => { const w = c.candidate.split(' '); return w[2].toLowerCase() + '/' + w[7] + '/' + (w[4].endsWith('.local') ? 'mdns' : w[4].includes(':') ? 'v6' : 'v4'); };
  a.onicecandidate = e => { if (e.candidate && e.candidate.candidate) { kinds.push(kind(e.candidate)); b.addIceCandidate(e.candidate); } };
  b.onicecandidate = e => { if (e.candidate && e.candidate.candidate) { a.addIceCandidate(e.candidate); } };
  const channel = a.createDataChannel('x'), began = performance.now();
  const open = new Promise(done => { channel.onopen = () => done(true); setTimeout(() => done(false), 15000); });
  await a.setLocalDescription(); await b.setRemoteDescription(a.localDescription);
  await b.setLocalDescription(); await a.setRemoteDescription(b.localDescription);
  const opened = await open;
  window.result = {opened, ms: Math.round(performance.now() - began), ice: a.iceConnectionState, kinds: kinds.sort()};
})();
</script>"""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def loop_of_the_runner():
    """A datagram to a multicast group, joined on the interface of the default route, comes back to a second socket of this machine."""
    found = []
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.connect(("192.0.2.1", 9))
    own = probe.getsockname()[0]
    probe.close()
    got = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    got.bind(("", 5454))
    got.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton("224.0.0.251") + socket.inet_aton(own))
    got.settimeout(2)
    send = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    send.sendto(b"x", ("224.0.0.251", 5454))
    try:
        found = got.recv(10) == b"x"
    except OSError as error:
        found = repr(error)
    print("RUNNER multicast_loop=%s" % found, flush=True)
    for command in () if sys.platform == "win32" else (["ss", "-ulnH", "sport", "=", ":5353"], ["ip", "maddr", "show"]):
        out = subprocess.run(command, capture_output=True, text=True).stdout
        print("RUNNER %s lines=%d with_224.0.0.251=%d" % (command[0], len(out.splitlines()), sum("224.0.0.251" in line for line in out.splitlines())), flush=True)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % server.server_address[1]
loop_of_the_runner()
TALLY = {}


def say(arm, n, result):
    print("READING arm=%s n=%d %s" % (arm, n, json.dumps(result)), flush=True)
    TALLY.setdefault(arm, []).append(bool(result and result.get("opened")))


def theirs(on, n):
    usual = retail.PROFILE_PREFS
    retail.PROFILE_PREFS = {**usual, PREF: on}
    try:
        with retail.RetailSession(retail.retail_executable(), 1.0) as session:
            driver = retail.RetailDriver(session)
            driver.goto(URL)
            retail.wait_until(lambda: driver.eval("window.result") is not None, 25, lambda: driver.wait_for_timeout(200))
            return driver.eval("window.result")
    finally:
        retail.PROFILE_PREFS = usual


def ours(on, n):
    import _broken_sites as sites
    launch = {} if on else {"extra_prefs": {PREF: False}}
    with sites.EndingPlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], headless=True, humanize=False, timezone="America/New_York", locale="en-US", **launch) as browser:
        page = browser.new_page()
        page.goto(URL)
        page.wait_for_function("window.result !== null", timeout=25000)
        return page.evaluate("window.result")




def rounds(arms):
    for n in range(PASSES):
        for k in range(len(arms)):
            arm, run, on = arms[(n + k) % len(arms)]
            try:
                say(arm, n, run(on, n))
            except Exception as error:  # noqa: BLE001
                print("RAISED arm=%s n=%d %r" % (arm, n, str(error)[:200]), flush=True)


def netsh(*args):
    out = subprocess.run(["netsh", "advfirewall", *args], capture_output=True, text=True).stdout
    print("FIREWALL %s: %s" % (" ".join(args[:2]), " ".join(out.split())[:300]), flush=True)


# Windows: retail as it is on the runner, then with the inbound rule an installed Firefox has (the installer adds one for firefox.exe).
netsh("show", "allprofiles", "state")
exe = os.path.normpath(retail.retail_executable())
netsh("firewall", "show", "rule", "name=probe-mdns")
rounds((("retail-obf", theirs, True), ("retail-plain", theirs, False)))
netsh("firewall", "add", "rule", "name=probe-mdns", "dir=in", "action=allow", "program=" + exe, "enable=yes")
rounds((("retail-obf-rule", theirs, True),))
for arm in TALLY:
    print("TOTAL arm=%s opened %d/%d" % (arm, sum(TALLY[arm]), len(TALLY[arm])), flush=True)
server.shutdown()

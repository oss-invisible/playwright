"""An offline context sends nothing: not from its pages, not from a worker they share, not on the browser's own account for them.

``set_offline(True)`` covers every load made for the context. It reaches the engine through the BrowsingContext of the context's pages,
and a load that has none (a shared worker's, a service worker's, the report of a policy violation) is covered all the same: a context is
offline, or online, in every scope at once, as a retail Firefox is.

The same page is driven in two contexts of one browser, each with a user agent and a SOCKS5 proxy of its own, and both run at the same
time. They take turns being offline: the first, then the second, then neither. The one that is online proves that every trigger reaches
the server; the one that is offline must send none of them, and sends them all again once it is back online. Each proxy leaves from a
loopback address of its own, so a server tells that what reached it came by the road of its context and said its context's user agent.
"""
from __future__ import annotations

import http.server
import threading
import time

import pytest
from _servers import LISTEN_QUEUE
from _socks_servers import EXIT, Gateway

pytestmark = pytest.mark.e2e

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082")

# What each trigger asks for, and the scope that asks it.
TRIGGERS = ("window", "dedicated", "shared", "shared-socket", "service", "icon", "report")

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 Of%s"
# Each context's user agent, and the loopback address its proxy leaves from.
CONTEXTS = {"first": (AGENT % "TheFirst", "127.7.0.2"), "second": (AGENT % "TheSecond", "127.7.0.3")}
# Loopback goes through the proxy of a context too: the servers of the test are on it.
PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}
# What each step asks for, which context is offline in it, and the order the two are asked in.
STEPS = (("one", "first", ("first", "second")), ("two", "second", ("second", "first")), ("three", None, ("first", "second")))

PAGE = """<!doctype html><meta charset=utf-8><title>off</title><link rel=icon href=/icon.png><script>
const dedicated = new Worker('/dedicated.js');
const shared = new SharedWorker('/shared.js');
let service;
(async () => {
  await navigator.serviceWorker.register('/sw.js');
  service = (await navigator.serviceWorker.ready).active;
  window.ready = true;
})();
const answer = (target, tag) => new Promise((ok) => {
  const hear = (e) => { if (e.data === tag) { target.removeEventListener('message', hear); ok(); } };
  target.addEventListener('message', hear);
});
window.go = async (tag) => {
  const waiting = [answer(dedicated, tag), answer(shared.port, tag), answer(navigator.serviceWorker, tag)];
  shared.port.start();
  navigator.serviceWorker.startMessages();
  dedicated.postMessage(tag);
  shared.port.postMessage(tag);
  service.postMessage(tag);
  document.querySelector('link').href = '/icon-' + tag + '.png';
  new Image().src = 'http://localhost:' + location.port + '/report-' + tag + '.png';
  await fetch('/window-' + tag).catch(() => {});
  await Promise.all(waiting);
};
</script>"""

SCRIPTS = {
    "/dedicated.js": "onmessage = (e) => fetch('/dedicated-' + e.data).catch(() => {}).then(() => postMessage(e.data));",
    "/shared.js": """onconnect = (c) => {
  const port = c.ports[0];
  port.onmessage = async (e) => {
    await fetch('/shared-' + e.data).catch(() => {});
    await new Promise((ok) => {
      const s = new WebSocket('ws://' + location.host + '/shared-socket-' + e.data);
      s.onopen = s.onerror = () => { s.close(); ok(); };
    });
    port.postMessage(e.data);
  };
};""",
    "/sw.js": """addEventListener('message', (e) => e.waitUntil(
  fetch('/service-' + e.data).catch(() => {}).then(() => e.source.postMessage(e.data))));""",
}


def _road(source):
    """The SOCKS5 proxy of a context: what it carries leaves from ``source``."""
    return Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_host=source, tcp_from_exit=True)


def _serve(seen, came):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self, kind, content, headers=()):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def _keep(self, body):
            came.add((self.client_address[0], self.headers.get("User-Agent")))
            seen.append((self.path, body))

        def do_GET(self):
            self._keep(b"")
            if self.path == "/":
                port = self.server.server_address[1]
                self._answer("text/html", PAGE.encode(), (
                    ("Content-Security-Policy", "img-src 'self'; report-to csp"),
                    ("Reporting-Endpoints", 'csp="http://127.0.0.1:%d/reports"' % port)))
            elif self.path in SCRIPTS:
                self._answer("text/javascript", SCRIPTS[self.path].encode())
            elif self.path.endswith(".png"):
                self._answer("image/png", PNG)
            else:
                self._answer("text/plain", b"ok")

        def do_POST(self):
            self._keep(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            self._answer("text/plain", b"ok")

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = LISTEN_QUEUE

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _asked(seen, tag):
    """The triggers of ``tag`` that reached the server."""
    asked = {name for name in TRIGGERS if name not in ("icon", "report") for path, _ in list(seen) if path == "/%s-%s" % (name, tag)}
    asked |= {"icon" for path, _ in list(seen) if path == "/icon-%s.png" % tag}
    asked |= {"report" for path, body in list(seen) if path == "/reports" and ("report-%s.png" % tag).encode() in body}
    return asked


def _wait_for(seen, tag, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end and _asked(seen, tag) != set(TRIGGERS):
        time.sleep(0.2)
    return _asked(seen, tag)


def test_an_offline_context_sends_nothing_from_any_scope(firefox_binary):
    """An offline context sends nothing: not its pages, not the workers they share, not the reports of their violations."""
    from invisible_playwright import InvisiblePlaywright

    seen = {name: [] for name in CONTEXTS}
    came = {name: set() for name in CONTEXTS}
    servers = {name: _serve(seen[name], came[name]) for name in CONTEXTS}
    try:
        with _road(CONTEXTS["first"][1]) as of_first, _road(CONTEXTS["second"][1]) as of_second, InvisiblePlaywright(
                seed=5150, binary_path=firefox_binary, headless=True, timezone="UTC", extra_prefs=PREFS) as browser:
            proxies = {"first": of_first.proxy, "second": of_second.proxy}
            pages = {name: browser.new_context(user_agent=agent, proxy=proxies[name]).new_page() for name, (agent, _) in CONTEXTS.items()}
            for name, page in pages.items():
                page.goto("http://127.0.0.1:%d/" % servers[name].server_address[1], timeout=30_000)
                page.wait_for_function("window.ready === true", timeout=30_000)

            for tag, offline, order in STEPS:
                for name in order:
                    pages[name].context.set_offline(name == offline)
                # None waits for another: what the two contexts send is interleaved.
                for name in order:
                    pages[name].evaluate("void go('%s')" % tag)
                for name in order:
                    if name != offline:
                        missing = set(TRIGGERS) - _wait_for(seen[name], tag)
                        assert not missing, "step %s, the %s context is online: not sent %r" % (tag, name, sorted(missing))
                if offline:
                    # A report leaves some seconds after the violation: the offline context gets the same time, and more.
                    time.sleep(10)
                    assert not _asked(seen[offline], tag), "step %s, the %s context sent while offline: %r" % (
                        tag, offline, sorted(_asked(seen[offline], tag)))
    finally:
        for server in servers.values():
            server.shutdown()

    for name, (agent, road) in CONTEXTS.items():
        assert came[name] == {(road, agent)}, "the %s context: every request comes from %s with its user agent: %r" % (name, road, came[name])

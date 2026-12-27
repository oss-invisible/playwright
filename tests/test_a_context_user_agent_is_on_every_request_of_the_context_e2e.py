"""What a context declares, its user agent, its language and its proxy, is what every page and worker of it says and what every request
made for it carries and goes out on.

``new_context(user_agent=..., locale=..., proxy=...)`` declares them. They reach the engine through the BrowsingContext of the context's
pages and through the proxy filter of the context, and a load or a worker that has no BrowsingContext (a shared worker, a service
worker, the icon the browser fetches for a tab, the report of a policy violation) has to take them all the same: one client, never two.

The headers are read where a server reads them, the raw header lines of a local socket; ``navigator.userAgent`` is read in the window, in
a frame of another site and in every kind of worker, the first one started by the first line of the page. Two contexts of one browser
declare a user agent, a language and a SOCKS5 proxy of their own each, and a third declares nothing and goes direct. All three are made
before the first visit, visited in another order, and their pages load at the same time. Each proxy leaves from a loopback address of its
own, so the server of a context tells which road each request took. In all three, a ``User-Agent`` the page writes itself on a ``fetch``
or an XHR is what the server gets, in the window and in every worker, as in a retail Firefox; and one the page empties is sent as the
context with none of its own sends it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import socket
import threading
import time

import pytest
from _servers import LISTEN_QUEUE
from _socks_servers import EXIT, Gateway

pytestmark = pytest.mark.e2e

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfTheContext"
OTHER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfAnotherContext"
WRITTEN = "PageWritten/1.0"
# Where the requests of each context come from at its server: the loopback address its proxy leaves from, and this host's own when direct.
ROADS = {"other": "127.7.0.2", "own": "127.7.0.3", "plain": "127.0.0.1"}
LOCALES = {"other": "de-DE", "own": "fr-FR"}
# Loopback goes through the proxy of a context too: the servers of the test are on it.
PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082")

OWN = "{headers: {'User-Agent': '%s'}}" % WRITTEN
EMPTY = "{headers: {'User-Agent': ''}}"

# The first script of the page starts a worker: whatever the worker reads, it reads as early as a page can make it.
PAGE = """<!doctype html><script>
const first = new Worker('/first-worker.js');
const firstSaid = new Promise((ok) => { first.onmessage = (e) => ok(e.data); });
</script><meta charset=utf-8><title>ua</title>
<link rel=icon href=/icon.png>
<link rel=stylesheet href=/style.css><script src=/script.js></script>
<iframe></iframe><img src=/image.png>
<script>
const said = {window: navigator.userAgent};
const ask = (start) => new Promise(start);
(async () => {
  const other = 'http://localhost:' + location.port;
  said.frame = await ask((ok) => {
    addEventListener('message', (e) => ok(e.data));
    document.querySelector('iframe').src = other + '/frame';
  });
  await fetch('/fetch');
  await ask((ok) => { const x = new XMLHttpRequest(); x.open('GET', '/xhr'); x.onloadend = ok; x.send(); });
  await fetch('/own-fetch', OWN);
  await ask((ok) => {
    const x = new XMLHttpRequest(); x.open('GET', '/own-xhr'); x.setRequestHeader('User-Agent', 'WRITTEN'); x.onloadend = ok; x.send();
  });
  await fetch('/empty-fetch', EMPTY);
  await ask((ok) => {
    const x = new XMLHttpRequest(); x.open('GET', '/empty-xhr'); x.setRequestHeader('User-Agent', ''); x.onloadend = ok; x.send();
  });
  said.first = await firstSaid;
  Object.assign(said, await ask((ok) => { new Worker('/worker.js').onmessage = (e) => ok(e.data); }));
  said.shared = await ask((ok) => { new SharedWorker('/shared.js').port.onmessage = (e) => ok(e.data); });
  const blob = "fetch('" + location.origin + "/from-blob').then(() => postMessage(navigator.userAgent));";
  said.blob = await ask((ok) => { new Worker(URL.createObjectURL(new Blob([blob]))).onmessage = (e) => ok(e.data); });
  await navigator.serviceWorker.register('/sw.js');
  const registration = await navigator.serviceWorker.ready;
  said.service = await ask((ok) => {
    navigator.serviceWorker.onmessage = (e) => ok(e.data);
    registration.active.postMessage(1);
  });
  await ask((ok) => { const s = new WebSocket('ws://' + location.host + '/socket'); s.onopen = s.onerror = () => { s.close(); ok(); }; });
  navigator.sendBeacon('/beacon', 'x');
  new Image().src = other + '/blocked.png';
  window.said = said;
})();
</script>""".replace("OWN", OWN).replace("WRITTEN", WRITTEN).replace("EMPTY", EMPTY)

FRAME = b"<!doctype html><script>fetch('/from-frame').then(() => parent.postMessage(navigator.userAgent, '*'));</script>"

SCRIPTS = {
    "/script.js": "window.loaded = 1;",
    "/first-worker.js": "postMessage(navigator.userAgent); fetch('/from-first');",
    "/worker.js": """(async () => {
  await fetch('/from-dedicated');
  await fetch('/own-dedicated', OWN);
  await fetch('/empty-dedicated', EMPTY);
  new Worker('/nested.js').onmessage = (e) => postMessage({dedicated: navigator.userAgent, nested: e.data});
})();""".replace("OWN", OWN).replace("EMPTY", EMPTY),
    "/nested.js": "fetch('/from-nested').then(() => postMessage(navigator.userAgent));",
    "/shared.js": """onconnect = async (e) => {
  await fetch('/from-shared');
  await fetch('/own-shared', OWN);
  await fetch('/empty-shared', EMPTY);
  e.ports[0].postMessage(navigator.userAgent);
};""".replace("OWN", OWN).replace("EMPTY", EMPTY),
    "/sw.js": """addEventListener('install', (e) => e.waitUntil((async () => {
  await fetch('/from-service');
  await fetch('/own-service', OWN);
  await fetch('/empty-service', EMPTY);
})()));
addEventListener('message', (e) => e.source.postMessage(navigator.userAgent));""".replace("OWN", OWN).replace("EMPTY", EMPTY),
}

# The requests that carry the context's user agent, and the ones that carry what the page wrote on them.
OF_THE_CONTEXT = {
    "/", "/frame", "/from-frame", "/style.css", "/script.js", "/image.png", "/icon.png", "/fetch", "/xhr", "/first-worker.js",
    "/from-first", "/worker.js", "/from-dedicated", "/nested.js", "/from-nested", "/shared.js", "/from-shared", "/from-blob", "/sw.js",
    "/from-service", "/socket", "/beacon", "/reports",
}
OF_THE_PAGE = {"/own-fetch", "/own-xhr", "/own-dedicated", "/own-shared", "/own-service"}
EMPTIED = {"/empty-fetch", "/empty-xhr", "/empty-dedicated", "/empty-shared", "/empty-service"}
SAID = {"window", "frame", "first", "dedicated", "nested", "shared", "blob", "service"}


def _serve(seen, reports):
    """A server that keeps each request's path, raw User-Agent and Accept-Language values and source address, and the body of each report."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(LISTEN_QUEUE)
    port = server.getsockname()[1]

    def answer(path):
        headers = [b"Cache-Control: no-store"]
        if path == "/":
            headers.append(b"Content-Security-Policy: img-src 'self'; report-to csp")
            headers.append(b'Reporting-Endpoints: csp="http://127.0.0.1:%d/reports"' % port)
            return PAGE.encode(), b"text/html", headers
        if path == "/frame":
            return FRAME, b"text/html", headers
        if path in SCRIPTS:
            return SCRIPTS[path].encode(), b"text/javascript", headers
        if path.endswith(".png"):
            return PNG, b"image/png", headers
        if path.endswith(".css"):
            return b"body{}", b"text/css", headers
        return b"ok", b"text/plain", headers

    def one(conn):
        buf = b""
        try:
            while True:
                while b"\r\n\r\n" not in buf:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    buf += chunk
                head, buf = buf.split(b"\r\n\r\n", 1)
                lines = head.split(b"\r\n")
                path = lines[0].split(b" ")[1].decode("latin-1").split("?", 1)[0]
                named = [ln.decode("latin-1").split(":", 1) for ln in lines[1:]]
                headers = [(name.lower(), value.strip()) for name, value in named]
                length = sum(int(value) for name, value in headers if name == "content-length")
                while len(buf) < length:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    buf += chunk
                body, buf = buf[:length], buf[length:]
                seen.append((path, [value for name, value in headers if name == "user-agent"],
                             [value for name, value in headers if name == "accept-language"], conn.getpeername()[0]))
                if path == "/reports" and lines[0].startswith(b"POST"):
                    reports.extend(json.loads(body))
                key = [value for name, value in headers if name == "sec-websocket-key"]
                if key:
                    accept = base64.b64encode(hashlib.sha1((key[0] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
                    conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                 b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
                    conn.recv(65536)
                    return
                content, kind, more = answer(path)
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: " + kind + b"\r\n" + b"".join(h + b"\r\n" for h in more)
                             + b"Content-Length: " + str(len(content)).encode() + b"\r\n\r\n" + content)
        except OSError:
            return
        finally:
            conn.close()

    def loop():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=one, args=(conn,), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    return server


def _wait_for(seen, paths, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if paths <= {request[0] for request in list(seen)}:
            return
        time.sleep(0.2)


def _road(source):
    """The SOCKS5 proxy of a context: what it carries leaves from ``source``."""
    return Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_host=source, tcp_from_exit=True)


@pytest.fixture(scope="module")
def visits(firefox_binary):
    """One browser, two contexts with a user agent, a language and a proxy of their own and one that asked for nothing, each on its own server."""
    from invisible_playwright import InvisiblePlaywright

    seen = {name: [] for name in ROADS}
    reports = {name: [] for name in ROADS}
    servers = {name: _serve(seen[name], reports[name]) for name in seen}
    said = {}
    try:
        with _road(ROADS["other"]) as of_other, _road(ROADS["own"]) as of_own, InvisiblePlaywright(
                seed=5150, binary_path=firefox_binary, headless=True, timezone="UTC", extra_prefs=PREFS) as browser:
            # All three are made before the first visit: the engine reads what one declares among what the others declare.
            pages = {name: browser.new_context(**options).new_page() for name, options in (
                ("other", {"user_agent": OTHER, "locale": LOCALES["other"], "proxy": of_other.proxy}),
                ("own", {"user_agent": AGENT, "locale": LOCALES["own"], "proxy": of_own.proxy}),
                ("plain", {}))}
            # Visited in another order than they were made, and none waits for another: the three pages load at the same time.
            for name in ("own", "plain", "other"):
                pages[name].goto("http://127.0.0.1:%d/" % servers[name].getsockname()[1], wait_until="commit", timeout=30_000)
            for name in ("plain", "other", "own"):
                pages[name].wait_for_function("window.said !== undefined", timeout=90_000)
                said[name] = pages[name].evaluate("window.said")
            # The icon is fetched after the load, and a report is delivered some seconds after the violation.
            for name in seen:
                _wait_for(seen[name], {"/icon.png", "/reports"})
    finally:
        for server in servers.values():
            server.close()

    session = said["plain"]["window"]
    assert session != AGENT and "Firefox/" in session
    sent, languages, sources = {}, {}, {}
    for name in seen:
        sent[name], languages[name], sources[name] = {}, {}, {}
        for path, agents, accepted, source in seen[name]:
            sent[name].setdefault(path, []).append(agents)
            languages[name].setdefault(path, []).append(accepted)
            sources[name].setdefault(path, set()).add(source)
    return {"agents": {"other": OTHER, "own": AGENT, "plain": session}, "said": said, "sent": sent, "languages": languages,
            "sources": sources, "reports": reports}


def test_a_context_requests_go_out_on_the_context_road(visits):
    """⛔ A REQUEST MADE FOR A PAGE OF A CONTEXT WITH A PROXY LEFT WITHOUT IT. The server of a context behind a proxy got a request from
    this host's own address, or from the proxy of another context.
    """
    for name, road in ROADS.items():
        sources = visits["sources"][name]
        assert OF_THE_CONTEXT <= set(sources), "the %s context: requests not seen %r" % (name, sorted(OF_THE_CONTEXT - set(sources)))
        wrong = {path: sorted(got) for path, got in sources.items() if got != {road}}
        assert not wrong, "the %s context: every request must come from %s: %r" % (name, road, wrong)


def test_a_context_language_is_on_every_request(visits):
    """⛔ A CONTEXT'S LANGUAGE WAS ONLY ITS PAGES'. A request made for a page without a BrowsingContext said the session's language."""
    documents = {}
    for name in ROADS:
        languages = visits["languages"][name]
        assert OF_THE_CONTEXT <= set(languages), "the %s context: requests not seen %r" % (name, sorted(OF_THE_CONTEXT - set(languages)))
        documents[name] = languages["/"][0]
        assert len(documents[name]) == 1, "the %s context: Accept-Language of its document %r" % (name, documents[name])
        wrong = {path: values for path, values in languages.items() if any(v != documents[name] for v in values)}
        assert not wrong, "the %s context must send %r on every request: %r" % (name, documents[name], wrong)
    for name, locale in LOCALES.items():
        assert documents[name][0].split(",")[0] == locale, "the %s context: %r" % (name, documents[name])
        assert documents[name] != documents["plain"], "the %s context says the session's language" % name


def test_a_context_user_agent_is_said_and_sent_everywhere(visits):
    """⛔ A CONTEXT'S USER AGENT WAS ONLY ITS PAGES'. A shared worker, a service worker, the browser's own requests for a page and a
    violation report said or sent the session's user agent while the window of the same context said the context's.
    """
    for name, agent in visits["agents"].items():
        said, sent, reports = visits["said"][name], visits["sent"][name], visits["reports"][name]
        assert set(said) == SAID, "the %s context: scopes that answered %r" % (name, sorted(said))
        wrong = {scope: value for scope, value in said.items() if value != agent}
        assert not wrong, "the %s context: navigator.userAgent must be %r everywhere: %r" % (name, agent, wrong)

        assert OF_THE_CONTEXT <= set(sent), "the %s context: requests not seen %r" % (name, sorted(OF_THE_CONTEXT - set(sent)))
        wrong = {path: values for path, values in sent.items() if path in OF_THE_CONTEXT and any(v != [agent] for v in values)}
        assert not wrong, "the %s context must send %r on every request: %r" % (name, agent, wrong)

        assert reports, "the %s context: no violation report" % name
        assert {report["user_agent"] for report in reports} == {agent}, (
            "the %s context: user_agent in the report bodies %r" % (name, reports))


def test_a_user_agent_the_page_writes_is_the_one_sent(visits):
    """⛔ A CONTEXT'S USER AGENT COVERED THE PAGE'S OWN HEADER. A retail Firefox sends the ``User-Agent`` a page writes on a ``fetch``
    or an XHR; with a context user agent the browser sent the context's instead, and the page's server saw it.
    """
    for name in visits["agents"]:
        sent = visits["sent"][name]
        assert OF_THE_PAGE <= set(sent), "the %s context: requests not seen %r" % (name, sorted(OF_THE_PAGE - set(sent)))
        wrong = {path: values for path, values in sent.items() if path in OF_THE_PAGE and any(v != [WRITTEN] for v in values)}
        assert not wrong, "the %s context: a User-Agent the page wrote must be the one sent: %r" % (name, wrong)


def test_a_user_agent_the_page_empties_is_sent_as_a_context_with_none_of_its_own_sends_it(visits):
    """⛔ A CONTEXT'S USER AGENT COVERED THE HEADER THE PAGE EMPTIED. A ``User-Agent`` a page sets to nothing on a ``fetch`` or an XHR
    leaves a retail Firefox empty; with a context user agent the browser sent the context's.
    """
    control = visits["sent"]["plain"]
    assert EMPTIED <= set(control), "the plain context: requests not seen %r" % sorted(EMPTIED - set(control))
    for name in ("other", "own"):
        sent = visits["sent"][name]
        assert EMPTIED <= set(sent), "the %s context: requests not seen %r" % (name, sorted(EMPTIED - set(sent)))
        wrong = {path: (sent[path], control[path]) for path in EMPTIED if sent[path] != control[path]}
        assert not wrong, "the %s context: an emptied User-Agent, (sent, sent by the plain context): %r" % (name, wrong)

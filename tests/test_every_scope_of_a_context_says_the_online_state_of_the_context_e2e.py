"""Every scope of a context says the online state of the context, and hears each of its changes once.

``navigator.onLine`` and the ``offline`` and ``online`` events are read in a window and in every kind of worker: dedicated, nested,
shared and service. ``set_offline`` changes them all: each scope of the context ends up saying the new state and gets one event for it,
and the other context's scopes get none. A worker, a new frame, a frame's new document or a window born while its context is offline
says so from the start, a window in the very line that opens it, and hears the context come back. The order in which the scopes hear a
change is not part of the rule: they run on different threads.

Two contexts of one browser, each with a user agent and a SOCKS5 proxy of its own, go offline and come back in mixed order.
"""
from __future__ import annotations

import http.server
import json
import threading

import pytest
from _servers import LISTEN_QUEUE
from _socks_servers import EXIT, Gateway
from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 Of%s"
# Each context's user agent, and the loopback address its proxy leaves from.
CONTEXTS = {"first": (AGENT % "TheFirst", "127.7.0.2"), "second": (AGENT % "TheSecond", "127.7.0.3")}
# Loopback goes through the proxy of a context too: the server of the test is on it.
PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}
# The context that changes and whether it has a network afterwards, in the order of the changes.
STEPS = (("first", False), ("second", False), ("first", True), ("second", True),
         ("second", False), ("first", False), ("second", True), ("first", True))
# The scopes of a page that has loaded, and those born after the first change.
LOADED = ("window", "dedicated", "nested", "shared", "service")
BORN = ("born", "bornNested", "bornShared", "bornFrame", "bornBlob", "popup")

# What every scope runs: it keeps each event with what navigator.onLine says while it is heard, and when it was heard.
WATCH = """const seen = [], at = [];
for (const type of ['offline', 'online']) addEventListener(type, () => {
  seen.push([type, navigator.onLine]);
  at.push(performance.timeOrigin + performance.now());
});
const state = () => ({onLine: navigator.onLine, events: seen.slice(), at: at.slice()});
"""
# A frame is read by calling into it: its window keeps the function.
FRAME = WATCH + "window.answer = state;"
DEDICATED = """const nested = new Worker(NESTED);
onmessage = (e) => e.data === 'nested' ? nested.postMessage(null, [e.ports[0]]) : e.ports[0].postMessage(state());"""
ANSWER = "onmessage = (e) => e.ports[0].postMessage(state());"
SHARED = "onconnect = (c) => { c.ports[0].onmessage = (e) => e.ports[0].postMessage(state()); };"
SERVICE = "addEventListener('message', (e) => e.ports[0].postMessage(state()));"

SCRIPTS = {
    "/dedicated.js": WATCH + DEDICATED.replace("NESTED", "'/nested.js'"),
    "/nested.js": WATCH + ANSWER,
    "/shared.js": WATCH + SHARED,
    "/sw.js": WATCH + SERVICE,
}

PAGE = """<!doctype html><meta charset=utf-8><title>state</title>
<button id=open style="position:fixed;left:0;top:0;z-index:1">open</button><script>
%(watch)s
const dedicated = new Worker('/dedicated.js');
const shared = new SharedWorker('/shared.js');
shared.port.start();
let service, born, bornShared, bornFrame, moved;
const url = (source, type) => URL.createObjectURL(new Blob([source], {type: type || 'text/javascript'}));
const show = (frame, html) => new Promise((ok) => { frame.onload = ok; frame.src = url(html, 'text/html'); });
const frames = async (count) => { for (let i = 0; i < count; i++) await new Promise(requestAnimationFrame); };
// A scope that does not answer is read as null.
const ask = (target, what) => Promise.race([new Promise((ok) => {
  const channel = new MessageChannel();
  channel.port1.onmessage = (e) => ok(e.data);
  target.postMessage(what, [channel.port2]);
}), frames(600).then(() => null)]);
window.read = async () => {
  const read = {window: state(), dedicated: await ask(dedicated, 'self'), nested: await ask(dedicated, 'nested'),
                shared: await ask(shared.port, 'self'), service: await ask(service, 'self')};
  if (born) {
    read.born = await ask(born, 'self');
    read.bornNested = await ask(born, 'nested');
    read.bornShared = await ask(bornShared.port, 'self');
    read.bornFrame = bornFrame.contentWindow.answer();
    read.bornBlob = moved.contentWindow.answer();
  }
  if (window.popup) read.popup = window.popup.window.answer();
  return read;
};
// A window a click opens, read by its opener in the line that opens it. It is a window of its own, so the page stays in front.
window.popup = null;
document.getElementById('open').onclick = () => {
  const opened = window.open('', '', 'width=300,height=200'), first = opened.navigator.onLine;
  opened.eval(%(frame)s);
  window.popup = {window: opened, first};
};
// Workers of a blob: URL, which start whether or not their context has a network, a new about:blank frame, and a frame that
// moves from the document it has to a new blob: one.
window.bear = async () => {
  born = new Worker(url(%(dedicated)s.replace('NESTED', JSON.stringify(url(%(answer)s)))));
  bornShared = new SharedWorker(url(%(shared)s), 'born');
  bornShared.port.start();
  bornFrame = document.createElement('iframe');
  document.documentElement.append(bornFrame);
  bornFrame.contentWindow.eval(%(frame)s);
  await show(moved, '<!doctype html><script>' + %(frame)s + '<' + '/script>');
};
// The scopes once they all say `online`, or what they say after many reads.
window.settled = async (online) => {
  for (let i = 0; ; i++) {
    const read = await window.read();
    if (i === 600 || Object.values(read).every((scope) => scope && scope.onLine === online)) return read;
    await new Promise(requestAnimationFrame);
  }
};
(async () => {
  await navigator.serviceWorker.register('/sw.js');
  service = (await navigator.serviceWorker.ready).active;
  moved = document.createElement('iframe');
  const shown = show(moved, '<!doctype html><p>before');
  document.documentElement.append(moved);
  await shown;
  window.ready = true;
})();
</script>""" % {"watch": WATCH, "dedicated": json.dumps(WATCH + DEDICATED), "answer": json.dumps(WATCH + ANSWER),
                "shared": json.dumps(WATCH + SHARED), "frame": json.dumps(FRAME)}


def _road(source):
    """The SOCKS5 proxy of a context: what it carries leaves from ``source``."""
    return Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_host=source, tcp_from_exit=True)


def _serve():
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            content = (SCRIPTS[self.path] if self.path in SCRIPTS else PAGE).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript" if self.path in SCRIPTS else "text/html")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = LISTEN_QUEUE

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _check(pages, online, heard, heard_since_birth, when):
    """Each scope of each context says the state of its context and has heard its changes, one event each.

    When a scope heard an event is printed and not judged: the scopes run on different threads.
    """
    for name, page in pages.items():
        read = page.evaluate("online => window.settled(online)", online[name])
        at = {scope: value.pop("at") for scope, value in read.items() if value}
        if at.get("window") and heard[name]:
            print("%s, the %s context, %s heard after the window (ms): %s" % (when, name, heard[name][-1][0], ", ".join(
                "%s %+.0f" % (scope, times[-1] - at["window"][-1]) for scope, times in at.items() if scope != "window" and times)))
        expected = {scope: {"onLine": online[name], "events": heard[name]} for scope in LOADED}
        if name in heard_since_birth:
            expected.update({scope: {"onLine": online[name], "events": heard_since_birth[name]} for scope in BORN})
        assert read == expected, "%s, the %s context: %r, expected %r" % (when, name, read, expected)


def test_every_scope_of_a_context_says_the_online_state_of_the_context(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = _serve()
    try:
        with _road(CONTEXTS["first"][1]) as of_first, _road(CONTEXTS["second"][1]) as of_second, InvisiblePlaywright(
                seed=5150, binary_path=firefox_binary, headless=True, timezone="UTC", extra_prefs={**PREFS, **GESTURE_NEVER_EXPIRES}) as browser:
            proxies = {"first": of_first.proxy, "second": of_second.proxy}
            pages = {name: browser.new_context(user_agent=agent, proxy=proxies[name]).new_page() for name, (agent, _) in CONTEXTS.items()}
            for page in pages.values():
                page.goto("http://127.0.0.1:%d/" % server.server_address[1], timeout=30_000)
                page.wait_for_function("window.ready === true", timeout=30_000)

            online = dict.fromkeys(CONTEXTS, True)
            heard = {name: [] for name in CONTEXTS}
            heard_since_birth = {}
            _check(pages, online, heard, heard_since_birth, "at the start")

            for step, (changed, has_network) in enumerate(STEPS, 1):
                pages[changed].context.set_offline(not has_network)
                online[changed] = has_network
                event = ["online", True] if has_network else ["offline", False]
                heard[changed] = heard[changed] + [event]
                if changed in heard_since_birth:
                    heard_since_birth[changed] = heard_since_birth[changed] + [event]
                _check(pages, online, heard, heard_since_birth, "after change %d" % step)
                if not heard_since_birth:
                    # Born now: in a context with no network and in one with a network.
                    for name, page in pages.items():
                        page.evaluate("window.bear()")
                        page.click("#open")
                        page.wait_for_function("window.popup", timeout=30_000)
                        assert page.evaluate("window.popup.first") == online[name], "the %s context: the window a click opened" % name
                        heard_since_birth[name] = []
                    _check(pages, online, heard, heard_since_birth, "with the scopes born after change %d" % step)
    finally:
        server.shutdown()

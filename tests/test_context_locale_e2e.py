"""`new_context(locale=...)` is the context's language, not the launch one.

Measured on 0.25.11 with firefox-35: a session launched with ``locale="it-IT"``
opened ``browser.new_context(locale="de-DE")`` and every page of it reported
it-IT - ``navigator.language``, ``navigator.languages``, ``Intl`` and the
Accept-Language header alike. The option travelled to the engine as
``Browser.setLocaleOverride`` and landed on ``docShell.languageOverride``, which
nothing in Firefox reads, and on the realm that was current at that moment,
usually the initial ``about:blank``.

Two halves, one per side of the protocol:

* the ENGINE puts the context's language into the BrowsingContext's
  LanguageOverride field, the one Firefox reads for ``navigator.languages``,
  for the realm's default ``Intl`` locale and for the Accept-Language header.
  The launch locale already reaches pages through that field (seeded from
  ``juggler.locale.override``), so both arrive the same way;
* the SERVER sends the language LIST the core derives for the locale, not the
  bare tag. A German Firefox reports ``de-DE, de, en-US, en``; a context that
  sent ``"de-DE"`` would report one entry, and the default context - which
  receives the launch locale through the same defaults - would drop from the
  profile's four entries to one.

The header is compared by its tags only: firefox-35 sends the override list
raw, firefox-36 prepares it with q-values the way it prepares
``intl.accept_languages`` (``prfix/firefox-36-extra``).

Workers speak the context's language too. On firefox-35 a dedicated Worker
in the de-DE context still reported the launch locale, because its realm and
its ``navigator.languages`` were built from process-wide sources; from
firefox-36 a worker carries the language override of the document that made
it. A request with no browsing context (a service worker's, a shared worker's,
one of a page that is going away) takes the language its context declared, so
it needs no page of the context to be open. Retail 151 under its own ``emulation.setLocaleOverride`` leaves every
worker on the process language, so window and worker disagreeing there is a
gap of that override, not behaviour to copy.

A popup is read at once, by the page that opens it. ``window.open()`` with no URL hands the opener an about:blank window it can read in the same
turn, before that window has loaded anything, and a worker made from that window's own constructors is born in its realm. There is no earlier
moment for the language to arrive, so the language of the context has to be on the window and on the worker the instant they exist: the
about:blank popup's ``navigator`` and ``Intl``, the dedicated worker made from it, and the first request of a popup that navigates all say the
language of the context that opened them. At retail the language is one per profile, so popup, worker and page always agree; here that agreement
is the expectation, and a popup that speaks the session's language while its opener speaks the context's is a gap a site reads.
"""
from __future__ import annotations

import glob
import http.server
import json
import os
import queue
import tempfile
import threading
import urllib.parse
from pathlib import Path

import pytest

PAGE = b"<!doctype html><html><head><title>t</title></head><body>%s</body></html>"
OPENER = (b"<button id=pop onclick=\"window.open('/echo', '_blank')\" "
          b"style='width:200px;height:40px'>pop</button>")


# One script for the three kinds of worker: it answers with what its own
# realm reports, to a dedicated worker's `message`, a shared worker's port and
# a service worker's client.
WORKER = b"""
const read = () => ({languages: [...navigator.languages],
                     intl: Intl.DateTimeFormat().resolvedOptions().locale});
onmessage = (e) => (e.source || self).postMessage(read());
onconnect = (e) => e.ports[0].postMessage(read());
"""

# The page of the popup tests. ``#read`` opens an about:blank popup and, in the same synchronous turn, reads it and starts a worker from it;
# ``#nav`` opens a popup that navigates (its page, /echo, prints the Accept-Language of its own request).
POPUP_READER = b"""
<button id=read style='width:200px;height:40px'>read</button>
<button id=nav onclick="window.open('/echo', '_blank')" style='width:200px;height:40px'>nav</button>
<script>
const SRC = 'onmessage = () => postMessage({languages: [...navigator.languages], ' +
            'intl: Intl.DateTimeFormat().resolvedOptions().locale});';
const snapshot = (g) => ({languages: [...g.navigator.languages], language: g.navigator.language,
                          intl: new g.Intl.DateTimeFormat().resolvedOptions().locale,
                          number: new g.Intl.NumberFormat().resolvedOptions().locale});
document.getElementById('read').onclick = function () {
  try {
    const w = window.open();
    window.__popup = snapshot(w);
    const f = document.createElement('iframe'); document.body.appendChild(f);
    window.__frame = snapshot(f.contentWindow);
    const url = w.URL.createObjectURL(new w.Blob([SRC], {type: 'text/javascript'}));
    const wk = new w.Worker(url);
    wk.onmessage = (e) => { window.__popupWorker = e.data; };
    wk.onerror = (e) => { window.__error = 'the popup worker failed: ' + e.message; };
    wk.postMessage(0);
    window.__opener = snapshot(window);
  } catch (e) { window.__error = String(e); }
};
</script>
"""

# The service worker of the language cell: on a message it reads what its own realm says of the language, asks `/echo-header` (the server prints
# the Accept-Language of the request it got) and answers on the port the page sent.
SW_LANG = b"""
self.addEventListener('install', (e) => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('message', (e) => e.waitUntil((async () => {
  const header = await (await fetch('/echo-header?from=sw', {cache: 'no-store'})).text();
  e.ports[0].postMessage({languages: [...navigator.languages], language: navigator.language,
                          intl: Intl.DateTimeFormat().resolvedOptions().locale,
                          number: new Intl.NumberFormat().resolvedOptions().locale, header});
})()));
"""

# The page of the same cell: registers the service worker, waits for it to be active, asks it on a MessageChannel, then reads the same four
# properties of its own realm and asks `/echo-header` itself. Nothing here waits on a time: each step is a promise.
SW_READ_JS = """async () => {
  await navigator.serviceWorker.register('/sw-lang.js');
  const reg = await navigator.serviceWorker.ready;
  const channel = new MessageChannel();
  const answered = new Promise((ok) => { channel.port1.onmessage = (e) => ok(e.data); });
  reg.active.postMessage(0, [channel.port2]);
  const sw = await answered;
  const header = await (await fetch('/echo-header?from=page', {cache: 'no-store'})).text();
  return {sw, page: {languages: [...navigator.languages], language: navigator.language,
                     intl: Intl.DateTimeFormat().resolvedOptions().locale,
                     number: new Intl.NumberFormat().resolvedOptions().locale, header}};
}"""

# One script for the dedicated worker and the shared worker of the language cell: on a message (a dedicated worker's `onmessage`, or the
# message on the port of a shared worker's `onconnect`) it reads what its own realm says of the language, asks `/echo-header` (the server prints
# the Accept-Language of the request it got) and answers. Every step is a promise: no timer.
WK_LANG = b"""
const shared = typeof SharedWorkerGlobalScope !== 'undefined' && self instanceof SharedWorkerGlobalScope;
const read = async () => {
  const header = await (await fetch('/echo-header?from=' + (shared ? 'shared' : 'dedicated'), {cache: 'no-store'})).text();
  return {languages: [...navigator.languages], language: navigator.language,
          intl: Intl.DateTimeFormat().resolvedOptions().locale,
          number: new Intl.NumberFormat().resolvedOptions().locale, header};
};
onmessage = (e) => { read().then((answer) => postMessage(answer)); };
onconnect = (e) => {
  const port = e.ports[0];
  port.onmessage = () => { read().then((answer) => port.postMessage(answer)); };
};
"""

# The page of that cell: starts a dedicated worker and a shared worker of the same script, asks each, then reads the same four properties of
# its own realm and asks `/echo-header` itself. A worker that fails to load rejects, so a broken script is a red with its message.
WK_READ_JS = """async () => {
  const ask = (send) => new Promise((ok, fail) => send(ok, (e) => fail(new Error('a worker failed: ' + (e.message || e)))));
  const dedicated = await ask((ok, fail) => {
    const w = new Worker('/wk-lang.js'); w.onmessage = (e) => ok(e.data); w.onerror = fail; w.postMessage(0);
  });
  const shared = await ask((ok, fail) => {
    const s = new SharedWorker('/wk-lang.js'); s.onerror = fail; s.port.onmessage = (e) => ok(e.data); s.port.postMessage(0);
  });
  const header = await (await fetch('/echo-header?from=page', {cache: 'no-store'})).text();
  return {dedicated, shared, page: {languages: [...navigator.languages], language: navigator.language,
                                    intl: Intl.DateTimeFormat().resolvedOptions().locale,
                                    number: new Intl.NumberFormat().resolvedOptions().locale, header}};
}"""

# The service worker that asks after the last page of its context has closed. On a message it confirms on the port the page sent, waits until
# no window is left (it repeats the same question to `clients`, a step of a wait on a condition, not a time that decides the verdict), and then
# asks `/echo-header` with what its own realm says of the language in the query.
SW_AFTER = b"""
self.addEventListener('install', (e) => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('message', (e) => {
  const port = e.ports[0];
  e.waitUntil((async () => {
    port.postMessage('received');
    for (;;) {
      const windows = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
      if (windows.length === 0) break;
      await new Promise((ok) => setTimeout(ok, 50));
    }
    await fetch('/echo-header?from=sw-after-close&languages=' + encodeURIComponent(JSON.stringify([...navigator.languages])) +
                '&intl=' + encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().locale), {cache: 'no-store'});
  })());
});
"""

# The page of that cell: registers the service worker, waits for it to be active, sends it a message on a MessageChannel and waits for its
# confirmation, which arrives before the page is closed.
SW_AFTER_JS = """async () => {
  await navigator.serviceWorker.register('/sw-after.js');
  const reg = await navigator.serviceWorker.ready;
  const channel = new MessageChannel();
  const received = new Promise((ok) => { channel.port1.onmessage = (e) => ok(e.data); });
  reg.active.postMessage(0, [channel.port2]);
  return await received;
}"""

# The page of the shared worker from a data: URL. The worker has an opaque origin, so it is given the whole address to ask, and the server
# answers that one path with `Access-Control-Allow-Origin`. It reads what its own realm says of the language, and `self.origin`.
DATA_WORKER_JS = """async () => {
  const source = `onconnect = (e) => {
    const port = e.ports[0];
    port.onmessage = (m) => {
      fetch(m.data, {cache: 'no-store'}).then((r) => r.text()).then((header) => port.postMessage({
        origin: self.origin, languages: [...navigator.languages], language: navigator.language,
        intl: Intl.DateTimeFormat().resolvedOptions().locale, number: new Intl.NumberFormat().resolvedOptions().locale, header
      }), (error) => port.postMessage({error: String(error)}));
    };
  };`;
  const shared = await new Promise((ok, fail) => {
    const s = new SharedWorker('data:text/javascript,' + encodeURIComponent(source));
    s.onerror = (e) => fail(new Error('the worker failed: ' + (e.message || e)));
    s.port.onmessage = (e) => ok(e.data);
    s.port.postMessage(location.origin + '/echo-header?from=data-shared');
  });
  const header = await (await fetch('/echo-header?from=page', {cache: 'no-store'})).text();
  return {shared, page: {languages: [...navigator.languages], language: navigator.language,
                         intl: Intl.DateTimeFormat().resolvedOptions().locale,
                         number: new Intl.NumberFormat().resolvedOptions().locale, header}};
}"""

# The page that leaves: it sends a beacon and a keepalive POST from `pagehide`, each with its tab number in the query.
LEAVING = b"""
<script>
const tab = new URLSearchParams(location.search).get('tab');
addEventListener('pagehide', () => {
  navigator.sendBeacon('/beacon?tab=' + tab, 'x');
  fetch('/keepalive?tab=' + tab, {method: 'POST', body: 'x', keepalive: true});
});
</script>
"""

WORKERS_JS = """async () => {
  const dedicated = await new Promise((ok) => {
    const w = new Worker('/w.js'); w.onmessage = (e) => ok(e.data); w.postMessage(0);
  });
  const shared = await new Promise((ok) => {
    const s = new SharedWorker('/w.js'); s.port.onmessage = (e) => ok(e.data);
  });
  const reg = await navigator.serviceWorker.register('/w.js');
  const sw = reg.active || reg.waiting || reg.installing;
  const service = await new Promise((ok) => {
    navigator.serviceWorker.onmessage = (e) => ok(e.data);
    const send = () => sw.postMessage(0);
    if (sw.state === 'activated') send();
    else sw.addEventListener('statechange', () => sw.state === 'activated' && send());
  });
  return {dedicated, shared, service};
}"""


def _serve(arrivals=None, scripts=None):
    """The server of the cells. With ``arrivals`` (a ``queue.Queue``) it also puts there what a request of ``from=sw-after-close`` to
    `/echo-header` carried: its Accept-Language and the ``languages`` and ``intl`` its worker put in the query; and, for each POST of the
    page that leaves (`/leaving`), ``kind`` (``beacon-<tab>`` or ``keepalive-<tab>``) and its Accept-Language. With ``scripts`` (a list) it
    appends there, in order, the Accept-Language of every request for `/sw-lang.js`, the script of the service worker."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/opener"):
                body = PAGE % OPENER
            elif self.path.startswith("/popup-reader"):
                body = PAGE % POPUP_READER
            elif self.path.startswith("/w.js"):
                self._send(WORKER, "text/javascript")
                return
            elif self.path.startswith("/leaving"):
                body = PAGE % LEAVING
            elif self.path.startswith("/sw-page"):
                body = PAGE % b"<p>sw</p>"
            elif self.path.startswith("/sw-lang.js"):
                if scripts is not None:
                    scripts.append(self.headers.get("Accept-Language", ""))
                self._send(SW_LANG, "text/javascript")
                return
            elif self.path.startswith("/wk-lang.js"):
                self._send(WK_LANG, "text/javascript")
                return
            elif self.path.startswith("/sw-after.js"):
                self._send(SW_AFTER, "text/javascript")
                return
            elif self.path.startswith("/echo-header"):
                header = self.headers.get("Accept-Language", "")
                if arrivals is not None and "from=sw-after-close" in self.path:
                    query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    arrivals.put({"header": header, "languages": json.loads(query["languages"][0]), "intl": query["intl"][0]})
                # the one reader that is not same-origin is the worker of a data: URL
                allow = "*" if "from=data-shared" in self.path else None
                self._send(header.encode(), "text/plain; charset=utf-8", allow)
                return
            else:
                lang = self.headers.get("Accept-Language", "")
                body = PAGE % (b"<pre id=al>" + lang.encode() + b"</pre>")
            self._send(body, "text/html; charset=utf-8")

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            parts = urllib.parse.urlsplit(self.path)
            if arrivals is not None:
                kind = "%s-%s" % (parts.path.strip("/"), urllib.parse.parse_qs(parts.query)["tab"][0])
                arrivals.put({"kind": kind, "header": self.headers.get("Accept-Language", "")})
            self._send(b"ok", "text/plain")

        def _send(self, body, kind, allow_origin=None):
            self.send_response(200)
            if allow_origin:
                self.send_header("Access-Control-Allow-Origin", allow_origin)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def _tags(header):
    return [t.split(";")[0].strip() for t in header.split(",") if t.strip()]


def _read(page):
    return {
        "header": _tags(page.inner_text("#al")),
        "language": page.evaluate("navigator.language"),
        "languages": page.evaluate("[...navigator.languages]"),
        "intl": page.evaluate("Intl.DateTimeFormat().resolvedOptions().locale"),
    }


def _expected(locale):
    from invisible_core import decide_session_locale

    langs = list(decide_session_locale(locale).languages)
    return {"header": langs, "language": langs[0], "languages": langs,
            "intl": locale}


@pytest.mark.e2e
def test_a_context_locale_reaches_navigator_intl_and_the_header(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    srv, base = _serve()
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary,
                                 headless=True, locale="it-IT",
                                 timezone="Europe/Rome", extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            ctx = browser.new_context()
            page = ctx.new_page()
            page.goto(base + "/echo", wait_until="load", timeout=30_000)
            assert _read(page) == _expected("it-IT"), (
                "the default context must keep the launch locale's full list")
            ctx.close()

            ctx = browser.new_context(locale="de-DE")
            page = ctx.new_page()
            page.goto(base + "/echo", wait_until="load", timeout=30_000)
            assert _read(page) == _expected("de-DE"), (
                "new_context(locale='de-DE') inside an it-IT session")
            want = {"languages": _expected("de-DE")["languages"], "intl": "de-DE"}
            workers = page.evaluate(WORKERS_JS)
            for kind, seen in workers.items():
                assert seen == want, "a %s worker of a de-DE context: %r" % (kind, seen)

            # A page the site opens belongs to the same context and speaks
            # its language from its first request.
            page.goto(base + "/opener", wait_until="load", timeout=30_000)
            with ctx.expect_page(timeout=30_000) as info:
                page.click("#pop")
            popup = info.value
            popup.wait_for_load_state("load", timeout=30_000)
            assert _read(popup) == _expected("de-DE"), "the popup of a de-DE context"
            ctx.close()
    finally:
        srv.shutdown()


# ---------------------------------------------------------------------------------------------------------------------------------
# What a worker, a worklet, a canvas and the page's own realm say of the language and the zone of their context.
#
# Characterisation of firefox-68 (the hooks of fingerprint/locale-time/{workers,language,timezone} in the engine series cite these
# tests by name): each one is green on the published engine and has to stay green on the one that replaces its hooks. The language
# and the zone are read where a page reads them (a worker's own `navigator` and `Intl`, a worklet's processor, a canvas's text
# metrics, an inline script of the page). Where a context's value is compared with another value, the other is a control that can
# fail: the context left on the launch language, or a context with a language of its own that the change must not reach.
# ---------------------------------------------------------------------------------------------------------------------------------
import _locale_probe as probe  # noqa: E402
from _waits import GESTURE_NEVER_EXPIRES

DE_LIST = ["de-DE", "de", "en-US", "en"]

#: One page for every tab the tests below open: the URL is what tells the tabs apart for the chrome scope, so each one carries a query.
SITE = {
    "/page": probe.PAGE,
    "/lang-worker.js": (probe.LANG_WORKER, "text/javascript"),
    "/measure-worker.js": (probe.MEASURE_WORKER, "text/javascript"),
}


def _wait_for(condition, page):
    """True once ``condition()`` holds, polled with the page's event loop as the pump; the deadline is the one of ``wait_until``."""
    from _waits import wait_until

    return wait_until(condition, 30, lambda: page.wait_for_timeout(100))


@pytest.mark.e2e
def test_a_worker_with_its_own_language_ignores_the_accept_languages_pref(firefox_binary):
    """⛔ A LANGUAGE THE PERSON CHANGES IN THE PERSONA FILE IS THE LANGUAGE OF A BROWSER THAT DECLARED NONE. When the list of languages changes
    (``intl.accept_languages``) Firefox tells every worker, and a worker that has no language of its own takes the new list. A worker whose context
    declares a language reads that list from its owner and has to ignore the broadcast (WorkerPrivate::UpdateLanguagesInternal): a site cannot see two
    languages move apart in one browser because the list of the session moved. The engine's own refusal is what is pinned here.

    One session and two contexts: one asks for de-DE, the other for nothing (``locale=None``: its language is the session's, wrapper-18,
    ``BrowserDispatcher._given_the_session_s_values``). The list in the persona file of the profile goes to "fr-FR, fr, en-US, en", as an editor saves it.
    The worker of the context with nothing declared takes it (the control: the change reaches workers, so the other worker's silence is its own);
    the worker with de-DE keeps de-DE and its four entries. The two contexts are in different content processes, so the change of the other worker
    proves nothing about the process of the silent one: after the list, the file is saved once more with another zone, and the test waits on the CONDITION
    "the page of the de-DE context reads the new zone" (that context follows the zone, it wrote only its language). The zone comes after the list, in the
    same order, in the same process: a page that reads it has handled the change of the list before it answered, so the worker with de-DE is read after
    the change reached its own process.
    """
    from _persona_live import DEADLINE_S, edit, launched_values, other_than_born
    from _waits import wait_until
    from invisible_core.juggler._profile import PROFILE_PREFIX
    from invisible_playwright import InvisiblePlaywright

    def profile_dirs():
        return set(glob.glob(os.path.join(tempfile.gettempdir(), "%s%d_*" % (PROFILE_PREFIX, os.getpid()))))

    lists = (("fr-FR", "fr", "en-US", "en"), ("es-ES", "es", "en-US", "en"))
    zones = ("Asia/Tokyo", "Pacific/Auckland", "America/Chicago", "America/New_York")
    srv, base = probe.serve(SITE)
    try:
        before_launch = profile_dirs()
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, humanize=False, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            made = profile_dirs() - before_launch
            assert len(made) == 1, "the launch made %d profile folders (%r), expected one" % (len(made), sorted(made))
            profile = Path(next(iter(made)))
            own = browser.new_context(locale="de-DE").new_page()
            none = browser.new_context(locale=None).new_page()
            for name, page in (("own", own), ("none", none)):
                page.goto("%s/page?%s" % (base, name), wait_until="load", timeout=30_000)
                page.evaluate(probe.START_LANG_WORKER_JS)

            def pump():
                none.wait_for_timeout(50)

            kept = {"languages": DE_LIST, "intl": "de-DE"}
            assert own.evaluate(probe.ASK_LANG_WORKER_JS) == kept, "the worker with its own language before the file moves"
            born = launched_values(profile)
            new_list = other_than_born("list of languages", born.languages, lists)   # the list and the zone the file names are not the ones the launch wrote
            zone_to = other_than_born("zone", born.timezone, zones)
            launched = list(born.languages)
            before = none.evaluate(probe.ASK_LANG_WORKER_JS)["languages"]
            assert before == launched != list(new_list), (
                "the control worker does not speak the list of the launch (%r, the file says %r) or already speaks the list the file is about to take" % (before, launched))

            edit(profile, languages=new_list)
            seen = []

            def follows():
                seen.append(none.evaluate(probe.ASK_LANG_WORKER_JS)["languages"])
                return seen[-1] == list(new_list)

            assert wait_until(follows, DEADLINE_S, pump), (
                "the worker with no language of its own never took the list of the file (it answered %r): the change does not reach workers, "
                "so the silence of the other worker proves nothing" % (seen[-3:],))

            # The barrier: the zone is saved after the list; the de-DE context follows the zone, and its page reads it once its process handled both.
            edit(profile, timezone=zone_to)
            zone = "() => Intl.DateTimeFormat().resolvedOptions().timeZone"
            assert wait_until(lambda: own.evaluate(zone) == zone_to, DEADLINE_S, pump), (
                "the page of the de-DE context never read the zone of the file: %s" % own.evaluate(zone))
            assert own.evaluate(probe.ASK_LANG_WORKER_JS) == kept, (
                "the worker with its own language followed the list of the session instead of its context")
    finally:
        probe.stop(srv)


SW_ZONE = b"""
const read = () => ({timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                     january: new Date(Date.UTC(2024, 0, 15, 12)).getTimezoneOffset()});
onmessage = (e) => e.source.postMessage(read());
"""

SW_JS = """async () => {
  const reg = await navigator.serviceWorker.register('/sw-zone.js');
  const sw = reg.active || reg.waiting || reg.installing;
  return await new Promise((ok) => {
    navigator.serviceWorker.onmessage = (e) => ok(e.data);
    const send = () => sw.postMessage(0);
    if (sw.state === 'activated') send();
    else sw.addEventListener('statechange', () => sw.state === 'activated' && send());
  });
}"""


@pytest.mark.e2e
def test_a_service_worker_of_a_context_with_its_own_zone_has_it(firefox_binary):
    """⛔ A SERVICE WORKER IS BORN FAR FROM ITS PAGE. It has no window; the engine hands it the language and the zone of its context in
    the data it is started with (ServiceWorkerPrivate::RefreshRemoteWorkerData), and a worker that missed them told a site the
    SESSION's zone while the page in the same context told another: the one clock of a context, read twice. A context asks for its own
    zone with ``timezone_id``; the service worker it registers reads it back in ``Intl`` and in the offset of a date.

    An Europe/Rome session, a context with ``timezone_id="Asia/Tokyo"``: its service worker answers Asia/Tokyo and -540 (no daylight
    time, one answer all year). The control is the session's own context: its service worker answers Europe/Rome and -60 in January.
    """
    from invisible_playwright import InvisiblePlaywright

    srv, base = probe.serve(dict(SITE, **{"/sw-zone.js": (SW_ZONE, "text/javascript")}))
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            answers = {}
            for name, options in (("session", {}), ("tokyo", {"timezone_id": "Asia/Tokyo"})):
                page = browser.new_context(**options).new_page()
                page.goto("%s/page?%s" % (base, name), wait_until="load", timeout=30_000)
                answers[name] = page.evaluate(SW_JS)
            assert answers["tokyo"] == {"timeZone": "Asia/Tokyo", "january": -540}, "the service worker of the Asia/Tokyo context"
            assert answers["session"] == {"timeZone": "Europe/Rome", "january": -60}, (
                "the service worker of the context that asked for no zone (the session's)")
    finally:
        probe.stop(srv)


WORKLET = b"""
class Probe extends AudioWorkletProcessor {
  constructor() {
    super();
    const options = Intl.DateTimeFormat().resolvedOptions();
    this.port.postMessage({locale: options.locale, timeZone: options.timeZone,
                           january: new Date(Date.UTC(2024, 0, 15, 12)).getTimezoneOffset()});
  }
  process() { return false; }
}
registerProcessor('probe', Probe);
"""

# An OfflineAudioContext: a worklet needs no sound device, and the processor is built when its node is.
WORKLET_JS = """async () => {
  const ctx = new OfflineAudioContext(1, 128, 44100);
  await ctx.audioWorklet.addModule('/worklet.js');
  const node = new AudioWorkletNode(ctx, 'probe');
  const heard = new Promise((ok) => { node.port.onmessage = (e) => ok(e.data); });
  node.connect(ctx.destination);
  ctx.startRendering();
  return await heard;
}"""


@pytest.mark.e2e
def test_an_audio_worklet_of_a_context_speaks_its_language_and_zone(firefox_binary):
    """⛔ A WORKLET IS A GLOBAL OF ITS OWN AND ASKS ITS OWN QUESTIONS. An AudioWorkletProcessor runs on the audio thread in a realm that is
    not the page's and not a worker's (WorkletGlobalScope::CreateRealmOptions); a realm built from the process's sources told a site that
    reads ``Intl`` in a processor the host's language and zone. The engine gives the realm the language and the zone that the context
    declares, read by the context's id when the realm is born (StealthDeclareWorkletRealm), as a worker's realm.

    An it-IT, Europe/Rome session; a context with ``locale="de-DE"`` and ``timezone_id="Asia/Tokyo"``; the processor posts what its own
    ``Intl`` says. The context's worklet answers de-DE, Asia/Tokyo and -540 for a January date. The control is the context that asked
    for neither: its worklet answers it-IT, Europe/Rome and -60. The two answers differ in each field.
    """
    from invisible_playwright import InvisiblePlaywright

    srv, base = probe.serve(dict(SITE, **{"/worklet.js": (WORKLET, "text/javascript")}))
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            answers = {}
            for name, options in (("session", {}), ("own", {"locale": "de-DE", "timezone_id": "Asia/Tokyo"})):
                page = browser.new_context(**options).new_page()
                page.goto("%s/page?%s" % (base, name), wait_until="load", timeout=30_000)
                answers[name] = page.evaluate(WORKLET_JS)
            assert answers["own"] == {"locale": "de-DE", "timeZone": "Asia/Tokyo", "january": -540}, (
                "the worklet of the de-DE, Asia/Tokyo context")
            assert answers["session"] == {"locale": "it-IT", "timeZone": "Europe/Rome", "january": -60}, (
                "the worklet of the context that asked for neither (the session's)")
            assert all(answers["own"][key] != answers["session"][key] for key in answers["own"]), answers
    finally:
        probe.stop(srv)


def _canvas_widths(page):
    return page.evaluate(probe.MEASURE_PAGE_JS, ["ja", "en"])


@pytest.mark.e2e
def test_text_without_lang_takes_the_language_group_of_the_session_language(firefox_binary):
    """⛔ TEXT WITH NO ``lang`` TAKES THE LANGUAGE OF THE MACHINE, AND THE MACHINE IS THE SESSION. An OffscreenCanvas on the main thread has
    no element and no document: its font comes from nsLanguageAtomService::GetLocaleLanguage, which asked the host's regional settings
    and now asks the language the session declares. Two sessions launched with two languages measure the same strings differently, each
    as the canvas of its own language group.

    A ja-JP launch and an en-US launch (one browser at a time). In each, a main-thread OffscreenCanvas with no ``lang`` measures as the
    canvas element with the session's language and not as the one with the other language, and as a worker of the session's own context
    (another reader of the same language). The control is the pair of sessions: their OffscreenCanvases do not measure alike.
    """
    from invisible_playwright import InvisiblePlaywright

    srv, base = probe.serve(SITE)
    try:
        read = {}
        for name, locale, zone in (("ja", "ja-JP", "Asia/Tokyo"), ("en", "en-US", "America/New_York")):
            with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale=locale, timezone=zone) as browser:
                page = browser.new_context().new_page()
                page.goto("%s/page?%s" % (base, name), wait_until="load", timeout=30_000)
                read[name] = _canvas_widths(page)
        for name, other in (("ja", "en"), ("en", "ja")):
            got = read[name]
            assert got["element"]["ja"] != got["element"]["en"], (
                "the two language groups draw these strings alike here, so nothing can tell them apart: %r" % (got["element"],))
            assert got["offscreen"] == got["element"][name], (
                "the %s session's OffscreenCanvas measures %r, a canvas of the %s group %r" % (name, got["offscreen"], name, got["element"][name]))
            assert got["offscreen"] != got["element"][other], "the %s session's OffscreenCanvas measures as the %s group" % (name, other)
            assert got["offscreen"] == got["worker"], "the %s session: the main thread and a worker of the session's context disagree" % name
        assert read["ja"]["offscreen"] != read["en"]["offscreen"], "the two sessions' OffscreenCanvases measure alike"
    finally:
        probe.stop(srv)


INTL_JS = "const o = Intl.DateTimeFormat().resolvedOptions(); return {locale: o.locale, timeZone: o.timeZone};"


@pytest.mark.e2e
def test_intl_in_the_page_realm_follows_the_language_and_zone_of_its_context(firefox_binary):
    """The page's own global is built from the language and the zone of its context (xpc::InitGlobalObjectOptions, fed by
    nsGlobalWindowOuter::CreateNativeGlobalForInner), and that realm is the one a site's inline script runs in. It is read here the way a
    site reads it: an INLINE script writes ``Intl.DateTimeFormat().resolvedOptions()`` into the DOM (``page.evaluate`` is not necessarily
    that realm on this engine, so a read through it would say nothing about it).

    An it-IT, Europe/Rome launch: the default context's page realm says it-IT and Europe/Rome. A context with ``locale="de-DE"`` and
    ``timezone_id="Asia/Tokyo"``: de-DE and Asia/Tokyo. The control is the pair: the two contexts' answers differ in both fields.
    """
    from invisible_playwright import InvisiblePlaywright

    srv, base = probe.serve(SITE)
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            read = {}
            for name, options in (("session", {}), ("own", {"locale": "de-DE", "timezone_id": "Asia/Tokyo"})):
                page = browser.new_context(**options).new_page()
                page.goto("%s/page?%s" % (base, name), wait_until="load", timeout=30_000)
                read[name] = probe.read_in_page_realm(page, INTL_JS)
        assert read["session"] == {"locale": "it-IT", "timeZone": "Europe/Rome"}, "the page realm of the default context"
        assert read["own"] == {"locale": "de-DE", "timeZone": "Asia/Tokyo"}, "the page realm of the de-DE, Asia/Tokyo context"
        assert all(read["own"][key] != read["session"][key] for key in read["own"]), read
    finally:
        probe.stop(srv)


@pytest.mark.e2e
def test_intl_in_the_clients_own_realm_says_what_the_page_says_for_an_arabic_context(firefox_binary):
    """``page.evaluate`` runs in a realm of the client's own, born with the language of its context: it must say the default ``Intl``
    locale a script of the page says. A context holds the language LIST of its locale and a realm takes one tag of it; a realm given the
    list itself can read no locale in it and answers with another one.

    An it-IT session and a context with ``locale="ar-SA"``, which shares neither language nor region with the session: both say ar-SA.
    """
    from invisible_playwright import InvisiblePlaywright

    srv, base = probe.serve(SITE)
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            page = browser.new_context(locale="ar-SA").new_page()
            page.goto("%s/page?ar" % base, wait_until="load", timeout=30_000)
            of_the_page = probe.read_in_page_realm(page, INTL_JS)["locale"]
            of_the_client = page.evaluate("Intl.DateTimeFormat().resolvedOptions().locale")
        assert of_the_page == "ar-SA", "the page's own script"
        assert of_the_client == of_the_page, "the client's realm and the page's realm of the same window"
    finally:
        probe.stop(srv)


# ---------------------------------------------------------------------------------------------------------------------------------
# A popup read at once by the page that opened it, the worker made from it, and the first navigation of a popup.
# ---------------------------------------------------------------------------------------------------------------------------------
def _want_of(locale):
    """What the opener, its popup and the popup's worker all say for ``locale``: the list the core derives, and the locale of ``Intl``."""
    expected = _expected(locale)
    window = {"languages": expected["languages"], "language": expected["language"], "intl": locale, "number": locale}
    return {"popup": window, "frame": window, "worker": {"languages": expected["languages"], "intl": locale}, "opener": window}


def _read_a_popup_at_once(firefox_binary, **context_options):
    """In an it-IT session, a context made with ``context_options`` opens an about:blank popup and reads it, and a worker made from it, in the
    turn that opened it. Returns what the popup, its worker and the opener said."""
    from invisible_playwright import InvisiblePlaywright

    srv, base = _serve()
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome", extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            ctx = browser.new_context(**context_options)
            page = ctx.new_page()
            page.goto(base + "/popup-reader", wait_until="load", timeout=30_000)
            page.click("#read")  # a real click: a window.open with no user activation can be held by the popup blocker
            page.wait_for_function("window.__popupWorker !== undefined || window.__error !== undefined", timeout=30_000)
            seen = page.evaluate("({popup: window.__popup, frame: window.__frame, worker: window.__popupWorker, "
                                 "opener: window.__opener, error: window.__error || null})")
            ctx.close()
    finally:
        srv.shutdown()
    assert seen["error"] is None, "the page could not read its popup: %s" % seen["error"]
    return seen


def _assert_the_popup_speaks(seen, locale, whose):
    want = _want_of(locale)
    detail = "popup %r, its frame %r, its worker %r, the opener %r" % (seen["popup"], seen["frame"], seen["worker"], seen["opener"])
    assert seen["opener"] == want["opener"], "the opener of %s: %s" % (whose, detail)
    assert seen["popup"] == want["popup"], "the about:blank popup of %s, read at once: %s" % (whose, detail)
    assert seen["frame"] == want["frame"], "a new about:blank iframe of the opener of %s, read at once: %s" % (whose, detail)
    assert seen["worker"] == want["worker"], "a worker made from the popup of %s: %s" % (whose, detail)
    assert seen["popup"]["languages"] == seen["frame"]["languages"] == seen["opener"]["languages"] == seen["worker"]["languages"], (
        "the popup, its frame, its worker and the opener disagree on the languages: " + detail)


@pytest.mark.e2e
def test_a_popup_read_at_once_and_its_worker_speak_the_language_of_the_context_that_opened_it(firefox_binary):
    """⛔ A POPUP IS BORN SPEAKING THE LANGUAGE OF THE PAGE THAT OPENED IT. At retail the language is one per profile, so the opener, the
    about:blank window it opens and a worker made from that window always agree; a site reads all three in one turn. In an it-IT session, a
    context with ``locale="de-DE"`` opens ``window.open()`` and, before any await, reads the popup's ``navigator.languages``,
    ``navigator.language``, ``Intl.DateTimeFormat`` and ``Intl.NumberFormat``, and starts a dedicated worker with the popup's own ``Worker``
    constructor (a blob made by the popup's ``URL``). The popup, the worker and the opener all answer de-DE and its four entries.
    A third road is read in the same turn: a new about:blank iframe the opener appends to its own page, read at once with the same four
    properties and with the same wanted answer as the popup.

    Red on an engine that builds the popup's realm from the session: the popup and its worker answer it-IT while the opener answers de-DE.
    """
    seen = _read_a_popup_at_once(firefox_binary, locale="de-DE")
    _assert_the_popup_speaks(seen, "de-DE", "a de-DE context in an it-IT session")


@pytest.mark.e2e
def test_the_first_navigation_of_a_popup_asks_in_the_language_of_its_context(firefox_binary):
    """⛔ THE FIRST REQUEST OF A POPUP CARRIES THE LANGUAGE OF THE CONTEXT. In an it-IT session, a de-DE context opens a popup that navigates
    (``window.open('/echo', '_blank')``) and the page that answers prints the Accept-Language of its own request. The tags are the ones
    the core derives for de-DE (``de-DE, de, en-US, en``): a popup whose first request still carried the session's it-IT list tells a site
    that two windows of one profile speak two languages.

    Red on an engine whose popup asks before the context's language has reached it: the tags are the it-IT list.
    """
    from invisible_playwright import InvisiblePlaywright

    srv, base = _serve()
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome", extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            ctx = browser.new_context(locale="de-DE")
            page = ctx.new_page()
            page.goto(base + "/popup-reader", wait_until="load", timeout=30_000)
            with ctx.expect_page(timeout=30_000) as info:
                page.click("#nav")
            popup = info.value
            popup.wait_for_load_state("load", timeout=30_000)
            sent = popup.inner_text("#al")
            assert _tags(sent) == _expected("de-DE")["header"], (
                "the first request of the popup of a de-DE context in an it-IT session carried %r" % sent)
            ctx.close()
    finally:
        srv.shutdown()


@pytest.mark.e2e
def test_a_popup_of_a_context_with_no_language_of_its_own_speaks_the_sessions(firefox_binary):
    """The control of the two tests above: a context that asked for no language of its own speaks the session's, and so do its popup read at
    once and the worker made from it. In an it-IT session, ``new_context()`` with no locale opens ``window.open()``; the popup, its worker
    and the opener all answer it-IT and its list. It proves that the reading of the first test is the language of the context that opened
    the popup (it-IT here, de-DE there), not a value the page always gets, and it stays green on an engine that builds the popup from the
    session, where the context's language and the session's are the same.
    """
    seen = _read_a_popup_at_once(firefox_binary)
    _assert_the_popup_speaks(seen, "it-IT", "a context with no locale in an it-IT session")


# ---------------------------------------------------------------------------------------------------------------------------------
# A service worker of a context, read for the language it speaks and the one it asks in.
# ---------------------------------------------------------------------------------------------------------------------------------
def _read_a_service_worker(firefox_binary, **context_options):
    """In an it-IT session, a context made with ``context_options`` registers a service worker, and the worker and the page each read the
    language of their own realm and ask the server for the Accept-Language they send. Returns ``{"sw": ..., "page": ..., "script": ...}``;
    ``script`` is the list, in order, of the Accept-Language of every request for the script of the service worker."""
    from invisible_playwright import InvisiblePlaywright

    scripts = []
    srv, base = _serve(scripts=scripts)
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            ctx = browser.new_context(**context_options)
            try:
                page = ctx.new_page()
                page.goto(base + "/sw-page", wait_until="load", timeout=30_000)
                seen = page.evaluate(SW_READ_JS)
                seen["script"] = list(scripts)
                return seen
            finally:
                ctx.close()
    finally:
        srv.shutdown()


def _assert_page_and_service_worker_speak(seen, locale, whose):
    """Every reading of the page and of its service worker is the wanted ``locale``'s: what each reads of its own realm and the
    Accept-Language of its own request, and the Accept-Language of every request for the script of the service worker (an empty list is a
    difference, never a pass). ALL the differences are collected, by road, and reported in one assertion with the whole readings, so that one
    red run says which road differs."""
    expected = _expected(locale)
    want = {"languages": expected["languages"], "language": expected["language"], "intl": locale, "number": locale}
    mismatches = {}
    for who, key in (("service worker", "sw"), ("page", "page")):
        got = seen[key]
        reads = {name: {"seen": got[name], "wanted": value} for name, value in want.items() if got[name] != value}
        if reads:
            mismatches["%s navigator and Intl" % who] = reads
        if _tags(got["header"]) != expected["header"]:
            mismatches["%s Accept-Language" % who] = {"seen": got["header"], "wanted": expected["header"]}
    if not seen["script"]:
        mismatches["service worker script Accept-Language"] = {"seen": [], "wanted": expected["header"],
                                                               "why": "no request for the script was seen"}
    else:
        wrong = [header for header in seen["script"] if _tags(header) != expected["header"]]
        if wrong:
            mismatches["service worker script Accept-Language"] = {"seen": wrong, "wanted": expected["header"]}
    assert not mismatches, (
        "the page and the service worker of %s do not speak %s alike. Differences: %r. Whole readings: service worker %r, page %r, "
        "requests for the script %r" % (whose, locale, mismatches, seen["sw"], seen["page"], seen["script"]))


@pytest.mark.e2e
def test_a_service_worker_of_a_context_with_its_own_language_reads_and_asks_in_it(firefox_binary):
    """At retail the language is one per profile, so a page and its service worker always agree, in what they read and in what they ask
    for. In an it-IT session, a context with ``locale="de-DE"`` registers a service worker; the worker (on a message of the page) and the
    page each read ``navigator.languages``, ``navigator.language``, ``Intl.DateTimeFormat`` and ``Intl.NumberFormat`` of their own realm, and
    each ``fetch`` a path that prints the Accept-Language of the request the server got. Expected: the page and the worker read de-DE, and
    both ask in de-DE (the header compared by its tags). The request for the script of the service worker (the GET of ``/sw-lang.js`` the
    registration makes) is read too, and it carries the language of the context as well. A request of a service worker has no browsing
    context, so the engine takes its language from what the context declared. One assertion collects every difference, so a red run names
    which road disagrees.
    """
    seen = _read_a_service_worker(firefox_binary, locale="de-DE")
    _assert_page_and_service_worker_speak(seen, "de-DE", "a de-DE context in an it-IT session")


@pytest.mark.e2e
def test_a_service_worker_of_a_context_with_no_language_of_its_own_speaks_the_sessions(firefox_binary):
    """The control of the test above: a context that asked for no language of its own speaks the session's, in the page and in the service
    worker alike. In an it-IT session, ``new_context()`` with no locale registers the same worker; the page and the worker both answer it-IT
    and its list, and both ask in it. It shows that the reading of the first test is the language of the context (it-IT here, de-DE there),
    not a value the worker always gets.
    """
    seen = _read_a_service_worker(firefox_binary)
    _assert_page_and_service_worker_speak(seen, "it-IT", "a context with no locale in an it-IT session")


def _read_the_workers_of_a_context(firefox_binary, **context_options):
    """In an it-IT session, a context made with ``context_options`` starts a dedicated worker and a shared worker of one script; the page and
    each worker read the language of their own realm and ask the server for the Accept-Language they send. Returns
    ``{"dedicated": ..., "shared": ..., "page": ...}``."""
    from invisible_playwright import InvisiblePlaywright

    srv, base = _serve()
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            ctx = browser.new_context(**context_options)
            try:
                page = ctx.new_page()
                page.goto(base + "/sw-page", wait_until="load", timeout=30_000)
                return page.evaluate(WK_READ_JS)
            finally:
                ctx.close()
    finally:
        srv.shutdown()


def _assert_the_workers_speak(seen, locale, whose):
    """Every reading of the page and of its two workers is ``locale``'s: what each reads of its own realm and the Accept-Language of its
    own request. ALL the differences are collected, by road, and reported in one assertion with the whole readings."""
    expected = _expected(locale)
    want = {"languages": expected["languages"], "language": expected["language"], "intl": locale, "number": locale}
    mismatches = {}
    for who, key in (("page", "page"), ("dedicated worker", "dedicated"), ("shared worker", "shared")):
        got = seen[key]
        reads = {name: {"seen": got[name], "wanted": value} for name, value in want.items() if got[name] != value}
        if reads:
            mismatches["%s navigator and Intl" % who] = reads
        if _tags(got["header"]) != expected["header"]:
            mismatches["%s Accept-Language" % who] = {"seen": got["header"], "wanted": expected["header"]}
    assert not mismatches, (
        "the page and the workers of %s do not speak %s alike. Differences: %r. Whole readings: page %r, dedicated worker %r, "
        "shared worker %r" % (whose, locale, mismatches, seen["page"], seen["dedicated"], seen["shared"]))


@pytest.mark.e2e
def test_the_workers_of_a_context_with_its_own_language_read_and_ask_in_it(firefox_binary):
    """At retail the language is one per profile, so a page and every worker it starts agree, in what they read and in what they ask for.
    In an it-IT session, a context with ``locale="de-DE"`` starts a dedicated worker and a shared worker of one script; each worker, and the
    page, read ``navigator.languages``, ``navigator.language``, ``Intl.DateTimeFormat`` and ``Intl.NumberFormat`` of their own realm and
    each ``fetch`` a path that prints the Accept-Language of the request the server got. Expected: all three read de-DE and ask in de-DE
    (the header compared by its tags). A dedicated worker has the browsing context of its window; a shared worker has none, so the engine
    takes its language from what the context declared. The navigator and Intl of both workers are also measured by
    ``test_a_context_locale_reaches_navigator_intl_and_the_header``; what this adds is their requests. One assertion collects every
    difference, so a red run names the road.
    """
    seen = _read_the_workers_of_a_context(firefox_binary, locale="de-DE")
    _assert_the_workers_speak(seen, "de-DE", "a de-DE context in an it-IT session")


@pytest.mark.e2e
def test_a_shared_worker_from_a_data_url_reads_and_asks_in_the_language_of_its_context(firefox_binary):
    """A shared worker made from a ``data:`` URL has an opaque origin and no browsing context. In an it-IT session, a context with
    ``locale="de-DE"`` starts one; the worker reads ``navigator.languages``, ``navigator.language``, ``Intl.DateTimeFormat`` and
    ``Intl.NumberFormat`` of its own realm and ``fetch``es a path that prints the Accept-Language of the request the server got; the page
    reads the same. Expected: both read de-DE and ask in de-DE. The worker also answers ``self.origin``, which must be ``"null"``: a cell
    whose worker has the origin of the page would not be this one. One assertion collects every difference, so a red run names the road.
    """
    from invisible_playwright import InvisiblePlaywright

    srv, base = _serve()
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            ctx = browser.new_context(locale="de-DE")
            try:
                page = ctx.new_page()
                page.goto(base + "/sw-page", wait_until="load", timeout=30_000)
                seen = page.evaluate(DATA_WORKER_JS)
            finally:
                ctx.close()
    finally:
        srv.shutdown()
    assert seen["shared"].get("origin") == "null", "the worker of a data: URL did not answer from an opaque origin: %r" % (seen["shared"],)
    expected = _expected("de-DE")
    want = {"languages": expected["languages"], "language": expected["language"], "intl": "de-DE", "number": "de-DE"}
    mismatches = {}
    for who, key in (("page", "page"), ("shared worker from a data: URL", "shared")):
        got = seen[key]
        reads = {name: {"seen": got[name], "wanted": value} for name, value in want.items() if got[name] != value}
        if reads:
            mismatches["%s navigator and Intl" % who] = reads
        if _tags(got["header"]) != expected["header"]:
            mismatches["%s Accept-Language" % who] = {"seen": got["header"], "wanted": expected["header"]}
    assert not mismatches, (
        "the page and the shared worker from a data: URL of a de-DE context in an it-IT session differ. Differences: %r. Whole readings: "
        "page %r, shared worker %r" % (mismatches, seen["page"], seen["shared"]))


@pytest.mark.e2e
def test_the_beacon_of_the_last_page_of_a_context_asks_in_the_language_of_its_context(firefox_binary):
    """A page sends a beacon and a keepalive POST from ``pagehide`` as it closes, and it is the only page of its context. In an it-IT
    session, a context with ``locale="de-DE"`` opens a page and closes it, up to ten times; the server keeps the Accept-Language of each
    request. Expected: every request that arrives asks in de-DE.

    A beacon of a closing tab can be lost, by retail too (``test_the_beacon_of_a_closing_tab_arrives_e2e.py``), so no single one is owed:
    the test waits for the keepalive of each page, which the parent process carries out, and stops at the first page whose beacon has
    arrived. It is red if none of the ten does, and every request that did arrive is judged. If a keepalive never arrives the test is red
    with ``blocked``.
    """
    from invisible_playwright import InvisiblePlaywright

    arrivals = queue.Queue()
    srv, base = _serve(arrivals)
    asked = []

    def hear(kind):
        """Takes arrivals until one of ``kind`` is in ``asked``; False if none comes before the guard."""
        while not any(a["kind"] == kind for a in asked):
            try:
                asked.append(arrivals.get(timeout=30))
            except queue.Empty:
                return False
        return True

    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            ctx = browser.new_context(locale="de-DE")
            try:
                for tab in range(10):
                    page = ctx.new_page()
                    page.goto("%s/leaving?tab=%d" % (base, tab), wait_until="load", timeout=30_000)
                    page.close()
                    if not hear("keepalive-%d" % tab):
                        pytest.fail("blocked: the keepalive of closed page %d never arrived; arrived: %r" % (tab, asked))
                    if any(a["kind"].startswith("beacon") for a in asked):
                        break
                # the last beacon can still be on its way when the keepalive of its page is in
                if not any(a["kind"].startswith("beacon") for a in asked):
                    try:
                        asked.append(arrivals.get(timeout=30))
                    except queue.Empty:
                        pass
            finally:
                ctx.close()
    finally:
        srv.shutdown()
    assert any(a["kind"].startswith("beacon") for a in asked), "no beacon of the closed pages arrived; arrived: %r" % (asked,)
    wanted = _expected("de-DE")["header"]
    wrong = [a for a in asked if _tags(a["header"]) != wanted]
    assert not wrong, (
        "requests sent as the last page of a de-DE context closed, in an it-IT session, not asking in %r: %r. All requests: %r"
        % (wanted, wrong, asked))


@pytest.mark.e2e
def test_a_service_worker_that_outlives_the_last_page_of_its_context_asks_in_the_contexts_language(firefox_binary):
    """A service worker asks after the last page of its context has closed. In an it-IT session, a context with ``locale="de-DE"``
    registers a service worker and sends it a message on a MessageChannel; the worker confirms at once, then waits until
    ``clients.matchAll({type: 'window', includeUncontrolled: true})`` lists no window, and only then ``fetch``es a path that prints the
    Accept-Language of the request, with its own ``navigator.languages`` and ``Intl`` locale in the query. The test closes the page after
    the confirmation and waits for that request.

    Why the order is certain, not a race: in the parent process the browsing context of the closed page is detached in the same task that
    asks the process of the page to destroy it (``nsFrameLoader::DestroyDocShell``); the window leaves ``clients.matchAll`` only after that
    process has destroyed it, and the request of the worker is made after that, on the main thread of the parent. So the request is made
    when the context has no browsing context left, and its language can only come from what the context declared.

    Expected: the worker reads de-DE (``navigator.languages`` and ``Intl``), and the header of its request is de-DE and its list (compared
    by their tags). If the worker never asks, the test is red with ``blocked``, never with an outcome of the comparison.
    """
    from invisible_playwright import InvisiblePlaywright

    arrivals = queue.Queue()
    srv, base = _serve(arrivals)
    try:
        with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                                 timezone="Europe/Rome") as browser:
            ctx = browser.new_context(locale="de-DE")
            try:
                page = ctx.new_page()
                page.goto(base + "/sw-page", wait_until="load", timeout=30_000)
                assert page.evaluate(SW_AFTER_JS) == "received", "the service worker did not confirm the message"
                page.close()
                try:
                    asked = arrivals.get(timeout=60)
                except queue.Empty:
                    pytest.fail("blocked: the service worker never asked after the last page closed")
            finally:
                ctx.close()
    finally:
        srv.shutdown()
    de = _expected("de-DE")
    reads = {"languages": {"seen": asked["languages"], "wanted": de["languages"]}, "intl": {"seen": asked["intl"], "wanted": "de-DE"}}
    mismatches = {name: read for name, read in reads.items() if read["seen"] != read["wanted"]}
    if _tags(asked["header"]) != de["header"]:
        mismatches["Accept-Language"] = {"seen": asked["header"], "wanted": de["header"]}
    assert not mismatches, (
        "the service worker that asked after the last page of its de-DE context in an it-IT session differs. Differences: %r. "
        "Whole request: %r" % (mismatches, asked))

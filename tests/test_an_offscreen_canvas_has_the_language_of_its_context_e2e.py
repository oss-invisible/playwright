"""Text with no language of its own draws with that of its context in every realm: an OffscreenCanvas reads as the ``<canvas>`` of the page.

The fonts of the generic families (``serif``, ``sans-serif``, ``monospace``) are those of the language group of the text. Text with no ``lang`` anywhere takes it
from the document, and in a context with a language of its own (``new_context(locale=...)``) from that language. A worker has no element, and neither has an
OffscreenCanvas of a window: both must answer the language of their context, not that of the browser's session.

THE READINGS. The width of one Latin line in each of the three families, by ``measureText``: of the ``<canvas>`` and of an OffscreenCanvas of the page and of a frame of
another site, and of an OffscreenCanvas of a dedicated, a shared and a service worker.

THE REFERENCE is the official Firefox of the context's language, so that the canvas and the OffscreenCanvases are not wrong in the same way. Windows reads it live and
writes what it read into the evidence of the job (``retail_records/offscreen_language_retail_162_<language>.json``). Linux has no retail for Windows: it compares ours
with that record, kept in ``tests/data``, and a missing record is red.
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
from typing import Any

import pytest
from _persona_live import edit, launched_values, other_than_born, serving
from _retail_record import keep_reading, kept
from _retail_reference import RetailDriver, RetailSession, localized_executable
from _servers import LocalServer
from _stock_twin import BrokenControl
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case
from _windows_culture import FORMAT_OF, windows_regional_format

#: On Windows the retail reading sets the regional format of the user, which every browser started on the machine reads: the file has the machine alone there.
pytestmark = [pytest.mark.e2e] + ([pytest.mark.wall_clock] if sys.platform == "win32" else [])

CASE = "1920x1080-dpr1.0"
#: (the language of the session, that of the context, the official build of the context's language): the two languages of each pair are of two language groups.
PAIRS = (("en-US", "ja-JP", "ja"), ("ja-JP", "de-DE", "de"))
#: the localized builds the file asks for: the rows list them in retail_locales
LOCALIZED_LANGUAGES = tuple(build for _session, _context, build in PAIRS)
CANVAS = "canvas of the page"
REALMS = (CANVAS, "OffscreenCanvas of the page", "canvas of the frame of another site", "OffscreenCanvas of the frame of another site",
          "OffscreenCanvas of a dedicated worker", "OffscreenCanvas of a shared worker", "OffscreenCanvas of a service worker")
READ = "document.getElementById('readings').textContent"
#: Lists whose first language is of a language group of its own: the change of the persona file goes to the first one that the launch did not write.
OTHER_GROUPS = (("ja-JP", "ja", "en-US", "en"), ("ko-KR", "ko", "en-US", "en"))

MEASURE = b"""
self.widths = pen => ['serif', 'sans-serif', 'monospace'].map(family => {
  pen.font = '16px ' + family;
  return pen.measureText('Hamburgefonstiv 0123 ZZ').width;
});
self.offscreen = () => widths(new OffscreenCanvas(300, 40).getContext('2d'));
self.element = () => widths(document.createElement('canvas').getContext('2d'));
"""
WORKER = b"""
importScripts('/measure.js');
self.onmessage = () => postMessage({language: navigator.language, widths: offscreen()});
"""
SHARED = b"""
importScripts('/measure.js');
self.onconnect = event => event.ports[0].postMessage(offscreen());
"""
SERVICE = b"""
importScripts('/measure.js');
self.oninstall = () => self.skipWaiting();
self.onmessage = event => event.source.postMessage(offscreen());
"""
FRAME = b"""<!doctype html><meta charset="utf-8"><title>frame</title><script src="/measure.js"></script>
<script>parent.postMessage({element: element(), offscreen: offscreen()}, '*');</script>"""
PAGE = b"""<!doctype html><meta charset="utf-8"><title>canvases</title><body><pre id="readings" hidden></pre>
<script src="/measure.js"></script>
<script>
async function read() {
  const frame = await new Promise(done => {
    addEventListener('message', event => done(event.data), {once: true});
    const box = document.createElement('iframe');
    box.src = location.origin.replace('127.0.0.1', '127.0.0.2') + '/frame';
    document.body.appendChild(box);
  });
  const dedicated = await new Promise((done, fail) => {
    const worker = new Worker('/worker.js');
    worker.onmessage = event => done(event.data.widths);
    worker.onerror = event => fail(new Error('dedicated worker: ' + event.message));
    worker.postMessage('measure');
  });
  const shared = await new Promise((done, fail) => {
    const worker = new SharedWorker('/shared.js');
    worker.port.onmessage = event => done(event.data);
    worker.onerror = () => fail(new Error('the shared worker did not load'));
  });
  await navigator.serviceWorker.register('/sw.js');
  const registration = await navigator.serviceWorker.ready;
  const service = await new Promise(done => {
    navigator.serviceWorker.onmessage = event => done(event.data);
    registration.active.postMessage('measure');
  });
  return {
    'canvas of the page': element(),
    'OffscreenCanvas of the page': offscreen(),
    'canvas of the frame of another site': frame.element,
    'OffscreenCanvas of the frame of another site': frame.offscreen,
    'OffscreenCanvas of a dedicated worker': dedicated,
    'OffscreenCanvas of a shared worker': shared,
    'OffscreenCanvas of a service worker': service,
  };
}
const show = reading => document.getElementById('readings').textContent = JSON.stringify(reading);
read().then(show, error => show({error: String(error)}));
</script>"""
#: The page of the change of language: it asks its own canvas and a dedicated worker born before the change, each time it is told to.
LIVING = b"""<!doctype html><meta charset="utf-8"><title>canvases</title>
<script src="/measure.js"></script>
<script>
const worker = new Worker('/worker.js');
self.ask = () => new Promise(done => {
  worker.onmessage = event => done({canvas: element(), offscreen: offscreen(), language: event.data.language, worker: event.data.widths});
  worker.postMessage('measure');
});
</script>"""
ROUTES = {
    "/": ("text/html", PAGE), "/frame": ("text/html", FRAME), "/living": ("text/html", LIVING),
    "/measure.js": ("text/javascript", MEASURE), "/worker.js": ("text/javascript", WORKER),
    "/shared.js": ("text/javascript", SHARED), "/sw.js": ("text/javascript", SERVICE),
}


class _Site(http.server.BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        route = ROUTES.get(self.path.split("?", 1)[0])
        kind, body = route if route else ("text/plain", b"")
        self.send_response(200 if route else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def two_sites():
    """The same server on every loopback address: 127.0.0.1 and 127.0.0.2 are two sites for the browser."""
    with LocalServer(("0.0.0.0", 0), _Site) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield "http://127.0.0.1:%d/" % server.server_port
        finally:
            server.shutdown()


def _retail_reads(executable: str, url: str) -> dict[str, Any]:
    with RetailSession(executable, CASES[CASE][0]) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        if not wait_until(lambda: driver.eval(READ), DEADLINE_S, lambda: driver.wait_for_timeout(100)):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the page of retail read nothing in %d s" % DEADLINE_S)
        return json.loads(driver.eval(READ))


def _check_the_reference(language: str, retail: dict[str, Any]) -> None:
    if set(retail) != set(REALMS) or any(retail[realm] != retail[CANVAS] for realm in REALMS):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail of %s does not read one width in its %d realms: %r" % (language, len(REALMS), retail))


@pytest.mark.parametrize("session, context, build", PAIRS)
def test_an_offscreen_canvas_draws_as_the_canvas_of_the_window_in_every_realm(firefox_binary, two_sites, session, context, build):
    record = "offscreen_language_retail_162_" + build
    if sys.platform == "win32":
        executable = localized_executable(build)
        with windows_regional_format(FORMAT_OF[build]):
            retail = _retail_reads(executable, two_sites)
        _check_the_reference(build, retail)
        keep_reading(record, {}, retail, executable)        # before ours is read: a red run leaves the record in its evidence too
    else:
        stored = kept(record)
        if stored is None:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: tests/data/%s.json is not there; a Windows leg of this test writes it in its evidence" % record)
        retail = stored["reading"]
        _check_the_reference(build, retail)

    with launch_case(firefox_binary, CASE, locale=session) as browser:
        of_the_session = browser.new_page()
        of_the_session.goto(two_sites + "living")
        session_canvas = of_the_session.evaluate("() => element()")
        page = browser.new_context(locale=context).new_page()
        page.goto(two_sites)
        page.wait_for_function(READ, timeout=DEADLINE_S * 1000, polling=100)
        ours = json.loads(page.evaluate(READ))

    assert set(ours) == set(REALMS), "the page of a %s context did not read its %d realms: %r" % (context, len(REALMS), ours)
    assert ours[CANVAS] != session_canvas, "%s and %s give one reading %r: this test would see nothing" % (session, context, session_canvas)
    differing = ["%s: %r" % (realm, ours[realm]) for realm in REALMS if ours[realm] != ours[CANVAS]]
    assert not differing, ("%d realms of a %s context in a %s session do not draw as the canvas of their page, %r (the canvas of the session reads %r):\n%s"
                           % (len(differing), context, session, ours[CANVAS], session_canvas, "\n".join(differing)))
    assert ours == retail, "a %s context reads %r, the retail of %s reads %r" % (context, ours[CANVAS], build, retail[CANVAS])
    if sys.platform == "win32":
        stale = kept(record)
        assert stale is None or stale["reading"] == retail, "tests/data/%s.json is not what retail reads here: take the file of this run's evidence" % record


def test_the_offscreen_canvases_follow_the_language_of_the_persona_file_with_the_canvas_of_the_page(firefox_binary, tmp_path):
    """A change of the languages in the persona file moves the canvas of an open page: the OffscreenCanvas of the page and of a worker born before it move with it."""
    from invisible_playwright import InvisiblePlaywright

    profile = tmp_path / "profile"
    with serving(ROUTES) as base, InvisiblePlaywright(seed=43, binary_path=firefox_binary, headless=True, humanize=False, profile_dir=profile) as context:
        page = context.new_page()
        page.goto(base + "/living")
        born = page.evaluate("() => ask()")
        # the list of the launch comes from its exit: the new one is of a language group that is not the group of that list
        languages = other_than_born("list of languages", launched_values(profile).languages, OTHER_GROUPS)
        edit(profile, languages=languages)
        seen: dict[str, Any] = {}

        def the_worker_reads_the_new_language() -> bool:
            seen.update(page.evaluate("() => ask()"))
            return seen["language"] == languages[0]

        assert wait_until(the_worker_reads_the_new_language, DEADLINE_S, lambda: page.wait_for_timeout(100)), "the worker did not read %s: %r" % (languages[0], seen)

    assert born["offscreen"] == born["worker"] == born["canvas"], "at the launch the three canvases read differently: %r" % born
    assert seen["canvas"] != born["canvas"], "the canvas of the page did not move with the change to %s: %r, before %r" % (languages[0], seen, born)
    assert seen["offscreen"] == seen["worker"] == seen["canvas"], "after the change to %s the three canvases read differently: %r" % (languages[0], seen)

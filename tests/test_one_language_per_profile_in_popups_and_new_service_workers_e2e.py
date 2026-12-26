"""One language (and one zone) per context, at the first reading of a popup and of a service worker born right after a change.

At retail the language and the zone are one per profile, so every global agrees whenever it is read. Here a context may declare its own, so the
expectation is the same inside the context: a popup read by the script that opens it, a popup that navigates to another site and reads itself
while it parses (with an opener and without), the frame of another site inside it, and a service worker registered the moment a new list or a
new zone exists, all say what the page of the context says.
"""
from __future__ import annotations

import http.server
import threading

import pytest

from _persona_live import DEADLINE_S, edit, launched_values, other_than_born, serving
from _session_end import EndingPlaywright
from _waits import GESTURE_NEVER_EXPIRES, wait_until

pytestmark = pytest.mark.e2e

READ = ("({languages: [...navigator.languages], intl: Intl.DateTimeFormat().resolvedOptions().locale,"
        " zone: Intl.DateTimeFormat().resolvedOptions().timeZone})")

OPENER = """<!doctype html><title>opener</title>
<button id=popup>popup</button><button id=alone>alone</button>
<script>
const other = 'http://127.0.0.2:' + location.port + '/popup';
document.getElementById('popup').onclick = () => {
  const blank = window.open();
  window.__blank = %s;
  blank.location = other;
};
document.getElementById('alone').onclick = () => window.open(other, '_blank', 'noopener');
</script>""" % READ.replace("navigator", "blank.navigator").replace("Intl", "blank.Intl")

POPUP = """<!doctype html><title>popup</title>
<script>window.__first = %s;</script>
<iframe></iframe>
<script>document.querySelector('iframe').src = 'http://127.0.0.1:' + location.port + '/frame';</script>""" % READ

FRAME = "<!doctype html><title>frame</title><script>window.__first = %s;</script>" % READ

LISTS = (("it-IT", "it", "en-US", "en"), ("fr-FR", "fr", "en-US", "en"), ("de-DE", "de", "en-US", "en"))
ZONES = ("Asia/Tokyo", "Pacific/Auckland", "America/Chicago")

SERVICE_WORKER = ("""
self.addEventListener('message', (e) => e.ports[0].postMessage(%s));
""" % READ).encode()

REGISTER = """async (scope) => {
  const registration = await navigator.serviceWorker.register('/sw.js', {scope});
  const sw = registration.installing || registration.waiting || registration.active;
  if (sw.state !== 'activated') {
    await new Promise((ok) => sw.addEventListener('statechange', () => sw.state === 'activated' && ok()));
  }
  return await new Promise((ok) => {
    const channel = new MessageChannel();
    channel.port1.onmessage = (e) => ok(e.data);
    sw.postMessage(0, [channel.port2]);
  });
}"""


class _Sites(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        kind, body = "text/html; charset=utf-8", {"/popup": POPUP, "/frame": FRAME}.get(self.path, OPENER).encode()
        if self.path == "/sw.js":
            kind, body = "text/javascript", SERVICE_WORKER
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def two_sites():
    """One server on every loopback address: 127.0.0.1 and 127.0.0.2 are two sites for the browser."""
    server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), _Sites)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def test_a_popup_and_the_frame_of_another_site_in_it_read_what_their_context_reads(firefox_binary, two_sites):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                             timezone="Europe/Rome", extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        context = browser.new_context(locale="de-DE", timezone_id="Asia/Tokyo")
        page = context.new_page()
        page.goto(two_sites + "/")
        readings = {"page": page.evaluate(READ)}
        for button in ("popup", "alone"):
            with context.expect_page() as opened:
                page.click("#" + button)
            popup = opened.value
            popup.wait_for_url("**/popup", wait_until="load")
            popup.wait_for_function("() => window.frames[0] && window.__first")
            frame = next(f for f in popup.frames if f.url.endswith("/frame"))
            frame.wait_for_function("() => window.__first")
            readings[button] = popup.evaluate("window.__first")
            readings[button + " frame"] = frame.evaluate("window.__first")
        readings["about:blank popup"] = page.evaluate("window.__blank")
    page_reads = readings["page"]
    assert (page_reads["intl"], page_reads["zone"]) == ("de-DE", "Asia/Tokyo"), readings
    assert all(reading == page_reads for reading in readings.values()), readings


def test_a_service_worker_registered_at_once_in_a_new_context_reads_what_the_page_reads(firefox_binary, two_sites):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=5150, binary_path=firefox_binary, headless=True, locale="it-IT",
                             timezone="Europe/Rome") as browser:
        readings = []
        for locale, zone in (("de-DE", "Asia/Tokyo"), ("ja-JP", "America/Chicago"), ("fr-FR", "Pacific/Auckland")):
            context = browser.new_context(locale=locale, timezone_id=zone)
            page = context.new_page()
            page.goto(two_sites + "/")
            readings.append((page.evaluate(REGISTER, "/"), page.evaluate(READ), locale, zone))
            context.close()
    for worker, page_reads, locale, zone in readings:
        assert (page_reads["intl"], page_reads["zone"]) == (locale, zone), readings
        assert worker == page_reads, readings


def test_a_service_worker_registered_right_after_a_change_of_the_persona_file_reads_the_new_values(firefox_binary, tmp_path):
    profile = tmp_path / "profile"
    routes = {"/": ("text/html", b"<!doctype html><title>persona</title>"), "/sw.js": ("text/javascript", SERVICE_WORKER)}
    persona = EndingPlaywright(seed=43, binary_path=firefox_binary, headless=True, humanize=False, profile_dir=profile)
    with serving(routes) as base, persona as context:
        page = context.new_page()
        page.goto(base + "/")
        before = launched_values(profile)
        languages = other_than_born("language list", before.languages, LISTS)
        zone = other_than_born("zone", before.timezone, ZONES)

        def page_has_both():
            reading = page.evaluate(READ)
            return reading["languages"] == list(languages) and reading["zone"] == zone

        edit(profile, languages=languages, timezone=zone)
        assert wait_until(page_has_both, DEADLINE_S, lambda: page.wait_for_timeout(50)), page.evaluate(READ)
        worker = page.evaluate(REGISTER, "/")
        assert worker == page.evaluate(READ), (worker, page.evaluate(READ))

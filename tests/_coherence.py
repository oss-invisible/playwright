"""One page, every road: what a site can read of one value, and the judge of the readings.

A road is a way a page has to read a value: its own document, a CSS media query, the three kinds of worker, a frame of the same site, of another
site, ``about:blank`` and ``srcdoc``, a popup, an ``OffscreenCanvas``, the request headers, and the same document after a reload, after a change of
process, after a back navigation and read a second time. Every road of one browser has to say the same thing (:func:`disagreements`), the thing
the core declares for the seed (:func:`undeclared`), and in the same shape as a Firefox of the same release (:func:`shape_differences`).

``LIB_JS`` is the one reader: it runs in documents and in workers, and returns a flat ``{name: value}`` of what exists where it runs.
"""
from __future__ import annotations

import contextlib
import json

from _fission_frames import Sites
from _waits import GESTURE_NEVER_EXPIRES, wait_until

#: The prefs of both browsers of the bench, ours and the retail: site isolation, so that the other site has a process of its own, and no clock
#: on the gesture of the click that opens the popup (a machine that stands still would make no popup and the bench would judge the machine).
PREFS = {"fission.autostart": True, "fission.webContentIsolationStrategy": 1, **GESTURE_NEVER_EXPIRES}

#: Seed and language of each launch of a pull request. The Linux judge wants the readings of every one.
SEEDS = ((42, "it-IT"), (7, "en-AU"), (1234, "fr-FR"))
#: Seeds that together take every discrete value the profile of a seed can declare (a greedy cover over the seeds 0..5999 with the core of
#: firefox-78), each with a session language. The gate walks them in ``BLOCKS`` files of one quarter each.
SEEDS_OF_ALL_VALUES = tuple((seed, ("it-IT", "en-AU", "fr-FR", "en-US")[i % 4]) for i, seed in enumerate((0, 5, 16, 56, 65, 69, 79, 80, 109, 139, 152, 154, 156, 163, 170,
                                                        182, 195, 212, 231, 271, 297, 343, 388, 405, 410, 533, 537, 562, 571, 600,
                                                        660, 685, 699, 772, 775, 780, 809, 883, 926, 971, 1038, 1069, 1161, 1186, 1252,
                                                        1259, 1325, 1367, 1460, 1487, 1547, 1605, 1656, 1962, 1976, 2302, 2477, 2543, 2569, 2613,
                                                        2731, 3096, 3158, 3457, 3656, 4016, 4639, 4713, 4837, 4865, 5180)))
BLOCKS = 4


def block(number: int) -> tuple:
    """The seeds of the block ``number`` (from 1) of ``SEEDS_OF_ALL_VALUES``."""
    return SEEDS_OF_ALL_VALUES[number - 1::BLOCKS]

#: Read in the document and in workers: a road that gives none of these gave nothing, it did not agree.
EVERYWHERE = (
    "nav.userAgent", "nav.appVersion", "nav.appCodeName", "nav.product", "nav.platform", "nav.language", "nav.languages",
    "nav.hardwareConcurrency", "tz.zone", "tz.offsets", "tz.dateString", "intl.locale", "intl.number", "math.values", "gzip.os",
    "gl.vendor", "gl.renderer", "gl.unmaskedVendor", "gl.unmaskedRenderer", "gl.extensions", "gl.params", "gl2.params",
    "font.widths", "font.present", "canvas.hash", "media.decoding", "media.webrtc", "gl.pixels", "opfs.backslash",
)

#: Read in documents only: the screen, the media queries, the system colours, the voices and the capture devices.
DOCUMENTS_ONLY = (
    "screen.size", "screen.avail", "screen.depth", "win.dpr", "css.media", "css.colors", "nav.webdriver", "nav.maxTouchPoints", "nav.oscpu",
    "speech.voices", "media.devices",
)

DOCUMENT_ROADS = ("document", "second", "frame_same", "frame_cross", "blank", "srcdoc", "popup", "reload", "process", "bfcache")
WORKER_ROADS = ("worker", "shared_worker", "service_worker")
#: The document read through an ``OffscreenCanvas``: the drawing values only.
OFFSCREEN_ROAD = "offscreen"
OFFSCREEN_NAMES = tuple(n for n in EVERYWHERE if n.startswith(("gl.", "gl2.", "font.", "canvas.")))
#: The request headers, as the server of the page sees them: the first language and the user agent of every request.
HEADER_ROAD = "header"
HEADER_NAMES = ("nav.userAgent", "nav.language")
ROADS = DOCUMENT_ROADS + WORKER_ROADS + (OFFSCREEN_ROAD, HEADER_ROAD)
#: The names whose VALUE is the same on every machine: ours is the retail Firefox's, not only of its shape.
VALUES_AS_RETAIL = ("math.values", "gzip.os", "nav.appCodeName", "nav.product", "nav.platform", "nav.oscpu", "nav.appVersion", "nav.userAgent",
                    "screen.depth", "page.persisted", "opfs.backslash", "pointer.events")
#: Lists whose length belongs to the person or the card: against the retail only the types of their items are compared; their values are
#: compared among the roads of one browser.
LENGTH_OF_THE_PERSON = ("nav.languages", "gl.extensions")
#: What the machine of the retail has of its own (the voices installed, the capture hardware, the fonts): against it only the answer
#: being a list is compared; their values are compared among the roads of one browser and with what the core declares.
NOT_OF_THE_MACHINE = ("speech.voices", "media.devices", "font.present")
#: Families a PC with Windows has, and families only a Linux host has: which of them a page can use.
WINDOWS_FAMILIES = ("Arial", "Calibri", "Courier New", "Segoe UI", "Times New Roman")
LINUX_FAMILIES = ("DejaVu Sans", "Liberation Sans", "Ubuntu")

LIB_JS = r"""
const __inWindow = typeof window !== 'undefined' && typeof document !== 'undefined';
function __try(out, name, fn) {
  try { const v = fn(); if (v !== undefined) out[name] = v; } catch (e) { out[name] = 'error:' + e.name; }
}
function __canvas(offscreen, w, h) {
  if (!offscreen && __inWindow) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
  return new OffscreenCanvas(w, h);
}
function __hash(s) { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; } return h; }
function __drawing(out, offscreen) {
  for (const [kind, prefix] of [['webgl', 'gl.'], ['webgl2', 'gl2.']]) {
    const gl = __canvas(offscreen, 32, 32).getContext(kind);
    if (!gl) { out[prefix + 'params'] = 'no context'; continue; }
    const names = ['MAX_TEXTURE_SIZE', 'MAX_VIEWPORT_DIMS', 'MAX_VERTEX_UNIFORM_VECTORS', 'MAX_FRAGMENT_UNIFORM_VECTORS', 'MAX_VARYING_VECTORS',
                   'MAX_RENDERBUFFER_SIZE', 'ALIASED_LINE_WIDTH_RANGE', 'ALIASED_POINT_SIZE_RANGE'];
    const params = names.map(n => { const v = gl.getParameter(gl[n]); return v && v.length !== undefined ? Array.from(v) : v; });
    const multiview = gl.getExtension('OVR_multiview2');
    params.push(multiview ? gl.getParameter(multiview.MAX_VIEWS_OVR) : null);
    out[prefix + 'params'] = params;
    if (kind !== 'webgl') continue;
    out['gl.vendor'] = gl.getParameter(gl.VENDOR);
    out['gl.renderer'] = gl.getParameter(gl.RENDERER);
    out['gl.extensions'] = gl.getSupportedExtensions().slice();
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    out['gl.unmaskedVendor'] = info ? gl.getParameter(info.UNMASKED_VENDOR_WEBGL) : null;
    out['gl.unmaskedRenderer'] = info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : null;
    // only the bottom half is cleared: a context that is drawn upside down reads other bytes
    gl.enable(gl.SCISSOR_TEST); gl.scissor(0, 0, 32, 16); gl.clearColor(0.2, 0.4, 0.6, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    const pixels = new Uint8Array(32 * 32 * 4);
    gl.readPixels(0, 0, 32, 32, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    out['gl.pixels'] = __hash(Array.from(pixels).join(','));
  }
  const ctx = __canvas(offscreen, 240, 40).getContext('2d');
  out['font.widths'] = ['Arial', 'Segoe UI', 'Times New Roman', 'Courier New', 'Calibri', 'Leelawadee UI', 'Wingdings', 'sans-serif', 'serif', 'monospace']
    .map(f => { ctx.font = '32px "' + f + '", monospace'; return ctx.measureText('mmmmmlli WA 0123').width; });
  // a family is there when the text set in it is not the width of the generic fallback, for one of the two fallbacks
  const width = font => { ctx.font = '72px ' + font; return ctx.measureText('mmmmmmmmmmlli WA 0123').width; };
  out['font.present'] = __FAMILIES__.filter(f => ['monospace', 'serif'].some(g => width('"' + f + '", ' + g) !== width(g)));
  ctx.font = '18px Arial'; ctx.fillStyle = '#c0392b'; ctx.fillRect(4, 4, 90, 24); ctx.fillStyle = '#1b4f72'; ctx.fillText('Cwm fjordbank glyphs', 6, 26);
  out['canvas.hash'] = __hash(Array.from(ctx.getImageData(0, 0, 240, 40).data).join(','));
}
async function readHere(offscreen) {
  const out = {};
  const n = navigator;
  for (const k of ['userAgent', 'appVersion', 'appCodeName', 'product', 'platform', 'language', 'hardwareConcurrency']) __try(out, 'nav.' + k, () => n[k]);
  __try(out, 'nav.languages', () => Array.from(n.languages));
  __try(out, 'tz.zone', () => Intl.DateTimeFormat().resolvedOptions().timeZone);
  __try(out, 'tz.offsets', () => [new Date(Date.UTC(2026, 0, 15)).getTimezoneOffset(), new Date(Date.UTC(2026, 6, 15)).getTimezoneOffset()]);
  __try(out, 'tz.dateString', () => new Date(0).toString());
  __try(out, 'intl.locale', () => Intl.DateTimeFormat().resolvedOptions().locale);
  __try(out, 'intl.number', () => (1234567.5).toLocaleString());
  __try(out, 'math.values', () => [Math.sin(1e300), Math.cos(1e300), Math.tan(-1e300), Math.sin(2 ** 120), Math.pow(Math.PI, -100), Math.expm1(1e-10)].map(String));
  try {
    const stream = new Blob(['a']).stream().pipeThrough(new CompressionStream('gzip'));
    out['gzip.os'] = new Uint8Array(await new Response(stream).arrayBuffer())[9];
  } catch (e) { out['gzip.os'] = 'error:' + e.name; }
  try { __drawing(out, offscreen); } catch (e) { out['gl.params'] = 'error:' + e.name; }
  try {
    const video = t => ({type: 'file', video: {contentType: t, width: 1920, height: 1080, bitrate: 4000000, framerate: 30}});
    const types = ['video/webm; codecs="vp8"', 'video/webm; codecs="vp09.00.10.08"', 'video/mp4; codecs="av01.0.08M.08"', 'video/mp4; codecs="avc1.640028"'];
    const answers = await Promise.all(types.map(t => n.mediaCapabilities.decodingInfo(video(t))));
    out['media.decoding'] = answers.map(a => [a.supported, a.smooth, a.powerEfficient]);
  } catch (e) { out['media.decoding'] = 'error:' + e.name; }
  try {
    const answer = await n.mediaCapabilities.decodingInfo({type: 'webrtc', video: {contentType: 'video/VP8', width: 1280, height: 720, bitrate: 2000000, framerate: 30}});
    out['media.webrtc'] = [answer.supported, answer.smooth, answer.powerEfficient];
  } catch (e) { out['media.webrtc'] = 'error:' + e.name; }
  try {
    const root = await n.storage.getDirectory();
    await root.getFileHandle('a\\b', {create: true});
    out['opfs.backslash'] = 'created';
    await root.removeEntry('a\\b').catch(() => {});
  } catch (e) { out['opfs.backslash'] = 'error:' + e.name; }
  if (__inWindow && !offscreen) {
    __try(out, 'screen.size', () => [screen.width, screen.height]);
    __try(out, 'screen.avail', () => [screen.availWidth, screen.availHeight, screen.availLeft, screen.availTop]);
    __try(out, 'screen.depth', () => [screen.colorDepth, screen.pixelDepth]);
    __try(out, 'win.dpr', () => devicePixelRatio);
    __try(out, 'nav.webdriver', () => n.webdriver);
    __try(out, 'nav.maxTouchPoints', () => n.maxTouchPoints);
    __try(out, 'nav.oscpu', () => n.oscpu);
    __try(out, 'css.media', () => ['(pointer: fine)', '(hover: hover)', '(any-pointer: coarse)', '(prefers-color-scheme: dark)', '(prefers-reduced-motion: reduce)',
      '(prefers-contrast: more)', '(forced-colors: active)', '(color-gamut: p3)', '(dynamic-range: high)', '(device-width: ' + screen.width + 'px)',
      '(device-height: ' + screen.height + 'px)', '(resolution: ' + devicePixelRatio + 'dppx)'].map(q => matchMedia(q).matches));
    // what a walk that never gets this document's readings prints: the focus of the document and, in ms of the document, when each of the two answered
    const diag = self.__diag = {focusedAtStart: document.hasFocus(), focusAt: null, voicesAt: null, devicesAt: null};
    addEventListener('focus', () => { diag.focusAt = Math.round(performance.now()); }, {once: true});
    // the two that may never answer are asked side by side, so that the one that does is told apart from the one that does not
    await Promise.all([(async () => {
      try {
        // a process that never asked has no list yet: it comes with `voiceschanged`
        // no timer here: a list that never comes leaves the page without its readings, and the walk's deadline names the road
        if (!speechSynthesis.getVoices().length) await new Promise(r => speechSynthesis.addEventListener('voiceschanged', r, {once: true}));
        out['speech.voices'] = speechSynthesis.getVoices().map(v => [v.name, v.lang, +v.default, +v.localService].join('|'));
      } catch (e) { out['speech.voices'] = 'error:' + e.name; }
      diag.voicesAt = Math.round(performance.now());
    })(), (async () => {
      try {
        out['media.devices'] = (await n.mediaDevices.enumerateDevices()).map(d => d.kind + '|' + d.label).sort();
      } catch (e) { out['media.devices'] = 'error:' + e.name; }
      diag.devicesAt = Math.round(performance.now());
    })()]);
    __try(out, 'css.colors', () => {
      const el = document.createElement('div');
      (document.body || document.documentElement).appendChild(el);
      const got = ['Canvas', 'CanvasText', 'Highlight', 'HighlightText', 'SelectedItem', 'ButtonFace', 'GrayText', 'LinkText', '-moz-dialog']
        .map(c => { el.style.color = ''; el.style.color = c; return getComputedStyle(el).color; });
      el.remove();
      return got;
    });
  }
  return out;
}
"""

LIB_JS = LIB_JS.replace("__FAMILIES__", json.dumps(list(WINDOWS_FAMILIES + LINUX_FAMILIES)))

#: The script of the dedicated, the shared and the service worker: the same reader, asked by message.
WORKER_JS = LIB_JS + r"""
async function answer(port) { port.postMessage(await readHere(false)); }
self.onconnect = e => { const p = e.ports[0]; answer(p); };
self.oninstall = () => self.skipWaiting();
self.onmessage = e => { if (e.ports && e.ports[0]) answer(e.ports[0]); else if (!self.registration) answer(self); };
"""

#: The top document. ``window.__reads`` gathers the roads it drives itself; the popup answers when the button is pressed.
TOP_JS = r"""
window.__reads = {};
addEventListener('pageshow', e => { window.__persisted = e.persisted; });
window.__pointer = [];
for (const type of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) {
  addEventListener(type, e => window.__pointer.push([e.type, e.pressure === undefined ? null : e.pressure, e.pointerType === undefined ? null : e.pointerType,
    e.pointerId === undefined ? null : e.pointerId, e.button, e.buttons, e.detail].join(' ')), true);
}
window.__headers = {};
addEventListener('message', e => { const m = e.data; if (m && m.road) window.__reads[m.road] = m.values; });
const asked = w => new Promise(resolve => { w.onmessage = e => resolve(e.data); w.onerror = e => resolve({'worker.error': String(e.message)}); });
async function run(frameCross) {
  window.__reads.document = await readHere(false);
  window.__reads.offscreen = await readHere(true);
  const w = new Worker('/worker.js'); const d = asked(w); w.postMessage(1); window.__reads.worker = await d;
  const sw = new SharedWorker('/worker.js'); const s = asked(sw.port); sw.port.start(); window.__reads.shared_worker = await s;
  await navigator.serviceWorker.register('/service.js');
  const reg = await navigator.serviceWorker.ready;
  const channel = new MessageChannel(); const sv = asked(channel.port1); reg.active.postMessage(1, [channel.port2]); window.__reads.service_worker = await sv;
  const add = (attrs) => { const f = document.createElement('iframe'); for (const k in attrs) f.setAttribute(k, attrs[k]); document.body.appendChild(f); return f; };
  add({src: '/frame?road=frame_same'});
  add({src: frameCross, allow: 'camera; microphone'});
  add({srcdoc: '<script src="/lib.js"><\/script><script>readHere(false).then(v => parent.postMessage({road: "srcdoc", values: v}, "*"))<\/script>'});
  const blank = add({});
  const s1 = blank.contentDocument.createElement('script');
  s1.src = location.origin + '/lib.js';
  s1.onload = () => { const s2 = blank.contentDocument.createElement('script');
    s2.textContent = 'readHere(false).then(v => parent.postMessage({road: "blank", values: v}, "*"))'; blank.contentDocument.body.appendChild(s2); };
  blank.contentDocument.head.appendChild(s1);
  window.__reads.second = await readHere(false);
}
"""


def page(body: str) -> str:
    return "<!doctype html><html><head><meta charset='utf-8'><title>one value</title><script src='/lib.js'></script></head><body>%s</body></html>" % body


def reporting_page(road: str) -> str:
    """A document that reads itself and sends what it read to whoever opened or framed it. A popup then closes: the window of the page is the
    newest window of the browser again, which is where the retail driver sends the next click."""
    return page("<script>readHere(false).then(v => { (window.opener || window.parent).postMessage({road: %s, values: v}, '*'); "
                "if (window.opener) window.close(); });</script>" % json.dumps(road))


@contextlib.contextmanager
def served():
    """``(sites, url of the top document)``: the three sites of ``_fission_frames`` with the routes of the bench on them."""
    with Sites() as sites:
        yield sites, _route(sites)


def _route(sites) -> str:
    js = "application/javascript; charset=utf-8"
    for site in ("A", "C"):
        sites.route(site, "/lib.js", LIB_JS, ctype=js)
    sites.route("A", "/worker.js", WORKER_JS, ctype=js)
    sites.route("A", "/service.js", WORKER_JS, ctype=js)
    sites.route("A", "/top.js", TOP_JS, ctype=js)
    sites.route("A", "/frame", reporting_page("frame_same"))
    sites.route("C", "/frame", reporting_page("frame_cross"))
    sites.route("A", "/popup", reporting_page("popup"))
    sites.route("A", "/", page("<button id='open' onclick=\"window.__popup = window.open('/popup', 'p', 'width=400,height=300')\">popup</button>"
                               "<button id='reload' onclick='location.reload()'>reload</button>"
                               "<script src='/top.js'></script><script>run(%s).then(() => { window.__state = 'ran'; }, e => { window.__state = 'failed: ' + e; });</script>"
                               % json.dumps(sites.url("C", "/frame"))))
    sites.route("C", "/elsewhere", page("<button id='back' onclick='history.back()'>back</button>"
                                             "<script>readHere(false).then(v => { window.__values = v; });</script>"))
    return sites.url("A", "/")


def names_of(road: str) -> tuple:
    """Every name a road has to give."""
    if road == OFFSCREEN_ROAD:
        return OFFSCREEN_NAMES
    if road == HEADER_ROAD:
        return HEADER_NAMES
    return EVERYWHERE + (DOCUMENTS_ONLY if road in DOCUMENT_ROADS else ())


def unread(reads: dict) -> list:
    """``[(road, name)]``: every name a road did not give. A road that gives nothing does not agree with anything."""
    return [(road, name) for road in ROADS for name in names_of(road) if name not in (reads.get(road) or {})]


def disagreements(reads: dict) -> list:
    """``[(name, road, value, value_of_the_document)]``: every road that says something else than the document, or nothing at all."""
    out = []
    first = reads.get("document") or {}
    for road in ROADS:
        got = reads.get(road) or {}
        for name in names_of(road):
            if name not in first and name not in got:
                continue  # neither has it: the shape comparison with the retail Firefox says whether that is right
            if name not in got or name not in first or got[name] != first[name]:
                out.append((name, road, got.get(name, "<absent>"), first.get(name, "<absent>")))
    return out


def undeclared(reads: dict, declared: dict) -> list:
    """``[(name, road, value, declared)]``: every reading that is not the value the core declares for the seed."""
    return [(name, road, got[name], want)
            for road, got in reads.items() for name, want in declared.items()
            if name in got and got[name] != want]


def _shape(value):
    if isinstance(value, bool) or value is None:
        return type(value).__name__
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return value if value.startswith("error:") or value == "no context" else "string"
    if isinstance(value, list):
        return [_shape(v) for v in value]
    return type(value).__name__


def _form(value):
    """The shape of a reading as a key: a part of a header that is empty is not the shape of one that is not."""
    if isinstance(value, str):
        return (_shape(value), tuple(bool(part) for part in value.split("|")))
    return repr(_shape(value))


#: What Linux reads, where the retail of Windows refuses the name, with an engine before firefox-78 (the engine 78 refuses it too).
BEFORE_78_ON_LINUX = {"opfs.backslash": "created"}


def shape_differences(ours: dict, retail: dict, before: dict = None) -> list:
    """``[(name, road, ours, retail)]``: presence, type and length of every reading against the same road of the retail Firefox,
    and the value itself for the names of ``VALUES_AS_RETAIL``. A name of ``before`` is expected as it says where the retail
    refuses it, and only that: the same value as the retail's is a difference too."""
    out = []
    for road in sorted(set(ours) | set(retail)):
        a, b = ours.get(road) or {}, retail.get(road) or {}
        for name in sorted(set(a) | set(b)):
            expected = b.get(name, "<absent>")
            if before and name in before and expected == "error:TypeError":
                expected = before[name]
            left = _shape(a[name]) if name in a else "<absent>"
            right = _shape(expected) if name in b else "<absent>"
            if name in NOT_OF_THE_MACHINE and isinstance(left, list) and isinstance(right, list):
                left = right = "list"
            if name in LENGTH_OF_THE_PERSON and isinstance(left, list) and isinstance(right, list):
                left, right = sorted(set(left)), sorted(set(right))
            if left != right or (name in VALUES_AS_RETAIL and a.get(name, "<absent>") != expected):
                out.append((name, road, a.get(name, "<absent>"), b.get(name, "<absent>")))
    return out


def verdicts(ours: dict, retail: dict, before: dict = None) -> list:
    """The two verdicts that need the retail Firefox: (a) a road that disagrees where the retail does not, (c) the shape.

    A disagreement is the retail's too only when the retail has it on the same road for the same name AND ours reads, on the road and in
    the document, the shape the retail reads there: a road where the retail gives nothing does not excuse any value of ours."""
    excused = {(name, road, _form(value), _form(first)) for name, road, value, first in disagreements(retail)}
    found = ["disagreement %s in %s: %r, the document reads %r" % (name, road, value, first)
             for name, road, value, first in disagreements(ours) if (name, road, _form(value), _form(first)) not in excused]
    found += ["not as retail %s in %s: %r, retail %r" % row for row in shape_differences(ours, retail, before)]
    return found


#: The keys of the keyboard bench: a letter the US layout lacks, a character of the third level and two punctuation keys whose key code
#: is not Chromium's.
KEYS = ("\u00f2", "@", ";", "-")
#: Read where the keys are typed: the last keydown of each character, ``[key, code, keyCode]``.
#: The page's own script, not an evaluate: the caller's world reads the native getters of an event, a page reads its own realm.
KEYS_JS = ("window.__keys = []; addEventListener('keydown', e => { if (e.key.length === 1) "
           "window.__keys.push([e.key, e.code, e.keyCode]); }, true);")


def key_mismatches(reads: dict, declared: list) -> list:
    """``[(road, read, declared)]``: every road whose key events are not the ones the layout of the session declares."""
    return [(road, got, declared) for road, got in sorted(reads.items()) if got != declared]


#: The roads the first walk of the page gathers by itself.
GATHERED = ("document", "second", "offscreen", "frame_same", "frame_cross", "blank", "srcdoc", "popup", "worker", "shared_worker", "service_worker")


def walk(driver, sites, top: str) -> dict:
    """Every road of one browser, ``{road: {name: value}}``. ``driver`` is a ``_retail_reference.Driver``: ours and the retail are walked alike."""
    def until(expression):
        errors = []

        def holds():
            try:
                return driver.eval(expression)
            except Exception as error:      # noqa: BLE001  a read during the navigation the step waits for has no document to run in
                errors.append(error)
                return False

        ok = wait_until(holds, 60, lambda: driver.wait_for_timeout(200))
        assert ok, "%s never held: state %r, roads %r, popup [focused now, visibility, what it saw] %r, top [focused now, visibility, what it saw] %r, frames %r, last error %r" % (
            expression, driver.eval("window.__state || null"), driver.eval("Object.keys(window.__reads || {})"),
            driver.eval("window.__popup && !window.__popup.closed ? [window.__popup.document.hasFocus(), window.__popup.document.visibilityState, window.__popup.__diag || null] : null"),
            driver.eval("[document.hasFocus(), document.visibilityState, window.__diag || null]"),
            driver.eval("[...document.querySelectorAll('iframe')].map(f => { const name = f.getAttribute('src') || (f.hasAttribute('srcdoc') ? 'srcdoc' : 'blank'); "
                        "try { return [name, f.contentDocument.hasFocus(), f.contentWindow.__diag || null]; } catch (e) { return [name, 'another origin']; } })"),
            errors[-1:])

    seen = len(sites.requests)
    driver.goto(top)
    until("window.__state === 'ran'")
    def press(button):
        """A click of the person on a button of the page: what it starts (a popup, a reload, a back) is started by the page."""
        x, y = driver.eval("(r => [r.x + r.width / 2, r.y + r.height / 2])(document.getElementById('%s').getBoundingClientRect())" % button)
        driver.click(x, y)

    press("open")
    until("%s.every(n => n in window.__reads) && window.__popup.closed" % json.dumps(list(GATHERED)))
    closed = wait_until(lambda: driver.windows() == 1, 60, lambda: driver.wait_for_timeout(200))
    assert closed, "the popup closed itself and its window is still there: %d windows" % driver.windows()
    reads = driver.eval("window.__reads")
    #: what the person's click on the button said of the pointer (its pressure among the rest): a road of its own, compared with the retail
    until("window.__pointer.length >= 5")
    reads["input"] = {"pointer.events": driver.eval("window.__pointer")}
    driver.eval("(window.__old = 1, 1)")
    press("reload")
    until("window.__old === undefined && window.__state === 'ran'")
    reads["reload"] = driver.eval("window.__reads.document")
    driver.goto(sites.url("C", "/elsewhere"))
    until("!!window.__values")
    reads["process"] = driver.eval("window.__values")
    press("back")
    until("window.__state === 'ran' && !window.__values")
    driver.eval("(readHere(false).then(v => { window.__again = v; }), 1)")
    until("!!window.__again")
    reads["bfcache"] = dict(driver.eval("window.__again"), **{"page.persisted": driver.eval("window.__persisted")})
    sent = [r["headers"] for r in sites.requests[seen:]]
    reads["header"] = {"nav.userAgent": "|".join(sorted({h.get("User-Agent", "") for h in sent})),
                       "nav.language": "|".join(sorted({h.get("Accept-Language", "").split(",")[0] for h in sent}))}
    return reads

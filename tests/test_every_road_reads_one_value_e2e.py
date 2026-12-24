"""A value of the profile is one value: every road a page has to it says the same, says what the core declares for the seed, and in the
shape a retail Firefox 159 says it.

The page, the roads and the judges are in ``_coherence.py``. Each seed is one launch. The declared values are judged on every system. The two
verdicts against the retail Firefox are judged here where it is the Windows one (Windows), and for Linux by the job ``coherence`` of e2e.yml,
on the readings both write under ``invpw-evidence/coherence``. The last test is the proof that the judge can fail: one value of every group
falsified in ONE road (the iframe of another site) is named with that road. The keys of a session are a value too: the last test types them
in the document and in the frame of another site.
"""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _focus_evidence import focus_evidence  # noqa: E402
from _coherence import (BEFORE_78_ON_LINUX, KEYS, KEYS_JS, LINUX_FAMILIES, PREFS, SEEDS, WINDOWS_FAMILIES, disagreements,  # noqa: E402
                        key_mismatches, served, undeclared, unread, verdicts, walk)
from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable  # noqa: E402

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

#: The zone of every launch, which is not the runner's.
ZONE = "Asia/Tokyo"
#: The retail's profile: a runner has no GPU, and without the force the retail makes no WebGL2 context there, which a user's PC does
#: (the same pref as tests/_page_bytes_stock.py).
RETAIL_PREFS = {**PREFS, "webgl.force-enabled": True}

#: What the falsified road says, each in the iframe of the other site only: one value of every group of the bench.
FALSIFY_JS = r"""
if (location.hostname === '127.0.0.2') {
  Object.defineProperty(Navigator.prototype, 'language', {get: () => 'xx', configurable: true});
  Object.defineProperty(Navigator.prototype, 'userAgent', {get: () => 'xx', configurable: true});
  Math.sin = () => 0;
  MediaCapabilities.prototype.decodingInfo = async () => ({supported: false, smooth: false, powerEfficient: false});
  CanvasRenderingContext2D.prototype.measureText = () => ({width: 1});
  // 0x0D33 is MAX_TEXTURE_SIZE, the first of the limits the bench reads; 0x9246 the unmasked renderer
  for (const type of [WebGLRenderingContext, WebGL2RenderingContext]) {
    const read = type.prototype.getParameter;
    type.prototype.getParameter = function (p) { return p === 0x9246 ? 'xx' : p === 0x0D33 ? 1 : read.call(this, p); };
  }
  WebGLRenderingContext.prototype.getSupportedExtensions = () => ['xx'];
  Object.defineProperty(Navigator.prototype, 'product', {get: () => 'xx', configurable: true});
  Object.defineProperty(Navigator.prototype, 'webdriver', {get: () => true, configurable: true});
  const resolved = Intl.DateTimeFormat.prototype.resolvedOptions;
  Intl.DateTimeFormat.prototype.resolvedOptions = function () { return Object.assign(resolved.call(this), {timeZone: 'xx', locale: 'xx'}); };
  Number.prototype.toLocaleString = () => 'xx';
  Object.defineProperty(window, 'devicePixelRatio', {get: () => 9, configurable: true});
  Response.prototype.arrayBuffer = async () => new ArrayBuffer(10);
  // the road of the headers: a request of this document that says another language
  fetch('/falsified', {headers: {'Accept-Language': 'xx'}});
  Object.defineProperty(Screen.prototype, 'width', {get: () => 1, configurable: true});
  Object.defineProperty(Navigator.prototype, 'hardwareConcurrency', {get: () => 999, configurable: true});
  Date.prototype.getTimezoneOffset = () => 1;
  CanvasRenderingContext2D.prototype.getImageData = () => ({data: [1]});
  window.matchMedia = () => ({matches: false});
  window.getComputedStyle = () => ({color: 'xx'});
  WebGLRenderingContext.prototype.readPixels = () => {};
  FileSystemDirectoryHandle.prototype.getFileHandle = async () => { throw new DOMException('xx', 'xx'); };
  SpeechSynthesis.prototype.getVoices = () => [{name: 'xx', lang: 'xx', default: true, localService: false}];
  MediaDevices.prototype.enumerateDevices = async () => [];
} else if (window.top === window) {
  // the road of the person's click is the top document: what it says of the pointer is falsified there
  Object.defineProperty(PointerEvent.prototype, 'pressure', {get: () => 0.25, configurable: true});
}
"""
FALSIFIED = ("nav.language", "nav.userAgent", "math.values", "media.decoding", "font.widths", "gl.unmaskedRenderer", "screen.size",
             "nav.hardwareConcurrency", "tz.offsets", "canvas.hash", "css.media", "css.colors",
             "media.webrtc", "gl.pixels", "opfs.backslash", "speech.voices", "media.devices", "font.present",
             "gl.params", "gl2.params", "gl.extensions", "nav.product", "nav.webdriver", "tz.zone", "gzip.os",
             "intl.locale", "intl.number", "win.dpr")


def _declared(seed: int, locale: str) -> dict:
    """What the installed core declares for the seed, under the names the page reads it by."""
    from invisible_core import generate_profile
    from invisible_core._fpforge.profile import voices_for

    profile = generate_profile(seed=seed)
    screen = profile.screen

    # Gecko lays out on a whole number of app units per device pixel (60 per CSS pixel, rounded from the scale:
    # ``nsDeviceContext::ComputeAppUnitsPerDevPixelForWidgetScale``), so the scale a page lives is not always the one
    # Windows names: at 225% it is 60/27, and the retail Firefox reads that too.
    unit = max(1, int(60 / screen.dpr + 0.5))

    def css(*pixels):
        """The core declares the screen in device pixels; a page reads CSS pixels."""
        return [int(p * unit / 60 + 0.5) for p in pixels]

    # The GPU is not here: the renderer string a page reads is Firefox's own rendering of the declared card, not the declared string.
    return {"screen.size": css(screen.width, screen.height), "win.dpr": 60 / unit,
            "screen.avail": css(screen.avail_width, screen.avail_height, 0, 0), "screen.depth": [screen.color_depth, screen.color_depth],
            "nav.webdriver": False, "nav.maxTouchPoints": profile.hardware.max_touch_points,
            "nav.hardwareConcurrency": profile.hardware.concurrency,
            "nav.language": locale, "tz.zone": ZONE,
            # one fake audio input and one video input (FAKE_MEDIA_DEVICES of the core), with no label while no page was given leave
            "media.devices": ["audioinput|", "videoinput|"], "speech.voices": voices_for(locale).split(","),
            "font.present": list(WINDOWS_FAMILIES)}


def _keep(name: str, reads: dict) -> None:
    """The readings as evidence of the run: the job ``coherence`` judges Linux against the retail of Windows from these files."""
    base = os.environ.get("RUNNER_TEMP")
    if not base:
        return
    folder = os.path.join(base, "invpw-evidence", "coherence")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name + ".json"), "w", encoding="utf-8") as out:
        json.dump(reads, out, sort_keys=True)


def _read(firefox_binary, seed: int, locale: str, init_script: str = None) -> dict:
    """One launch and one walk of the page. A falsified road still gives every name."""
    from invisible_playwright import InvisiblePlaywright

    with served() as (sites, top), focus_evidence("seed%d_%s" % (seed, locale)) as focus:
        with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, humanize=False, headless=True,
                                 locale=locale, timezone=ZONE, extra_prefs=PREFS) as browser:
            context = browser.new_context()
            if init_script:
                context.add_init_script(init_script)
            with focus.on_red():
                reads = walk(PlaywrightDriver(context.new_page(), None), sites, top)
    assert not unread(reads), "(road, name) not read: %r" % unread(reads)
    return reads


@pytest.fixture(scope="module")
def retail_at():
    """``seed -> the readings`` of the retail Firefox on Windows, at the scale the seed declares (the glyph advances of a document follow
    the scale and those of a worker do not, so a disagreement is the retail's only at the same scale); None elsewhere, where the job of
    e2e.yml judges against them."""
    by_scale = {}

    def read(seed: int):
        if sys.platform == "win32":
            from invisible_core import generate_profile

            scale = generate_profile(seed=seed).screen.dpr  # the scale Windows names, as ours is told
            if scale not in by_scale:
                with served() as (sites, top):
                    with RetailSession(retail_executable(), scale, RETAIL_PREFS, reads_focus=True) as session:
                        by_scale[scale] = walk(RetailDriver(session), sites, top)
            reads = by_scale[scale]
            assert not unread(reads), "(road, name) the retail did not read: %r" % unread(reads)
            _keep("retail-windows-%d" % seed, reads)
            return reads
        return None

    return read


@pytest.fixture(scope="module", params=SEEDS, ids=["seed%d_%s" % pair for pair in SEEDS])
def walked(request, firefox_binary, engine_reaches):
    return walk_of_the_seed(*request.param, firefox_binary, engine_reaches)


def walk_of_the_seed(seed: int, locale: str, firefox_binary, engine_reaches) -> tuple:
    """``(seed, locale, the readings)``, with the readings kept as evidence. The files of the blocks of ``SEEDS_OF_ALL_VALUES`` walk with it."""
    reads = _read(firefox_binary, seed, locale)
    _keep("ours-%s-%d" % (sys.platform, seed), reads)
    _keep("expected-%s-%d" % (sys.platform, seed), {} if engine_reaches("firefox-78") else BEFORE_78_ON_LINUX)
    return seed, locale, reads


def test_every_road_reads_one_value_as_the_retail_does(walked, retail_at):
    seed, _, reads = walked
    retail = retail_at(seed)
    if retail is None:
        return  # judged by the job `coherence` of e2e.yml, on the file kept above
    found = verdicts(reads, retail)
    assert not found, "seed %d:\n%s" % (seed, "\n".join(found))


def test_every_road_reads_what_the_core_declares(walked):
    seed, locale, reads = walked
    found = undeclared(reads, _declared(seed, locale))
    assert not found, "seed %d, (name, road, read, declared): %r" % (seed, found)


def test_a_value_falsified_in_one_road_is_named_with_that_road(firefox_binary):
    """The judge fails when it should: every falsified value is named in the falsified document, and in no other road."""
    reads = _read(firefox_binary, 42, "it-IT", init_script=FALSIFY_JS)
    found = {(name, road) for name, road, _, _ in disagreements(reads)}
    expected = {(name, "frame_cross") for name in FALSIFIED}
    expected |= {("nav.language", "header")}
    assert expected <= found, "the judge did not name %r; it named %r" % (sorted(expected - found), sorted(found))
    pressed = reads["input"]["pointer.events"]
    assert any(line.startswith("pointerdown 0.25 ") for line in pressed), "the bench did not read the pointer: %r" % pressed
    # `process` is the other site too: the same document script runs there.
    elsewhere = {(name, road) for name, road in found - expected if name in FALSIFIED and road != "process"}
    assert not elsewhere, "roads that were not falsified: %r" % sorted(elsewhere)
    declared = {(name, road) for name, road, _, _ in undeclared(reads, _declared(42, "it-IT"))}
    assert {("nav.language", "frame_cross"), ("screen.size", "frame_cross")} <= declared, sorted(declared)


def _typed(firefox_binary, init_script: str = None) -> dict:
    """The keys of ``KEYS`` typed by an Italian session in its document and in a frame of another site: ``{road: [[key, code, keyCode]]}``."""
    from invisible_playwright import InvisiblePlaywright

    with served() as (sites, top):
        sites.route("A", "/keys", "<!doctype html><title>keys</title><textarea autofocus></textarea><iframe src='%s'></iframe><script>%s</script>"
                    % (sites.url("C", "/field"), KEYS_JS))
        sites.route("C", "/field", "<!doctype html><title>field</title><textarea></textarea><script>%s</script>" % KEYS_JS)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True,
                                 locale="it-IT", timezone=ZONE, extra_prefs=PREFS) as browser:
            context = browser.new_context()
            if init_script:
                context.add_init_script(init_script)
            page = context.new_page()
            page.goto(sites.url("A", "/keys"))
            frame = page.frame_locator("iframe")
            reads = {}
            for road, field, scope in (("document", page.locator("textarea"), 0), ("frame_cross", frame.locator("textarea"), 1)):
                field.click()
                scope = page.frames[scope]
                for key in KEYS:
                    field.press(key)
                reads[road] = scope.evaluate("() => window.__keys")
    return reads


def test_the_keys_of_the_session_language_read_one_value_in_every_document(firefox_binary):
    """(a) and (b) for the keyboard: the events of a key are the ones of the Windows layout the core declares for the language (its tables
    are extracted from the Windows keyboard files), in the document and in the frame of another site. The falsified frame is named."""
    from invisible_core.juggler.keyboard import closure_for, layouts_for

    table = closure_for(layouts_for("it-IT,it,en-US,en")[0])
    declared = [[table[key]["key"], table[key]["code"], table[key]["keyCode"]] for key in KEYS]
    assert key_mismatches(_typed(firefox_binary), declared) == []
    falsified = _typed(firefox_binary, init_script="if (location.hostname === '127.0.0.2') "
                       "Object.defineProperty(KeyboardEvent.prototype, 'keyCode', {get: () => 186, configurable: true});")
    assert [road for road, _, _ in key_mismatches(falsified, declared)] == ["frame_cross"]

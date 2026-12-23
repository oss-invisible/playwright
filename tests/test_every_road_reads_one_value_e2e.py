"""A value of the profile is one value: every road a page has to it says the same, says what the core declares for the seed, and in the
shape a retail Firefox 159 says it.

The page, the roads and the judges are in ``_coherence.py``. Each seed is one launch. The declared values are judged on every system. The two
verdicts against the retail Firefox are judged here where it is the Windows one (Windows), and for Linux by the job ``coherence`` of e2e.yml,
on the readings both write under ``invpw-evidence/coherence``. The last test is the proof that the judge can fail: one value of every group
falsified in ONE road (the iframe of another site) is named with that road.
"""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _coherence import BEFORE_78_ON_LINUX, PREFS, SEEDS, disagreements, served, undeclared, unread, verdicts, walk  # noqa: E402
from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable  # noqa: E402

pytestmark = pytest.mark.e2e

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
  const read = WebGLRenderingContext.prototype.getParameter;
  WebGLRenderingContext.prototype.getParameter = function (p) { return p === 0x9246 ? 'xx' : read.call(this, p); };
  Object.defineProperty(Screen.prototype, 'width', {get: () => 1, configurable: true});
  Object.defineProperty(Navigator.prototype, 'hardwareConcurrency', {get: () => 999, configurable: true});
  Date.prototype.getTimezoneOffset = () => 1;
  CanvasRenderingContext2D.prototype.getImageData = () => ({data: [1]});
  window.matchMedia = () => ({matches: false});
  window.getComputedStyle = () => ({color: 'xx'});
  WebGLRenderingContext.prototype.readPixels = () => {};
  FileSystemDirectoryHandle.prototype.getFileHandle = async () => { throw new DOMException('xx', 'xx'); };
}
"""
FALSIFIED = ("nav.language", "nav.userAgent", "math.values", "media.decoding", "font.widths", "gl.unmaskedRenderer", "screen.size",
             "nav.hardwareConcurrency", "tz.offsets", "canvas.hash", "css.media", "css.colors",
             "media.webrtc", "gl.pixels", "opfs.backslash")


def _declared(seed: int, locale: str) -> dict:
    """What the installed core declares for the seed, under the names the page reads it by."""
    from invisible_core import generate_profile

    profile = generate_profile(seed=seed)
    screen = profile.screen

    def css(*pixels):
        """The core declares the screen in device pixels; a page reads CSS pixels."""
        return [round(p / screen.dpr) for p in pixels]

    # The GPU is not here: the renderer string a page reads is Firefox's own rendering of the declared card, not the declared string.
    return {"screen.size": css(screen.width, screen.height), "win.dpr": screen.dpr,
            "screen.avail": css(screen.avail_width, screen.avail_height, 0, 0), "screen.depth": [screen.color_depth, screen.color_depth],
            "nav.webdriver": False, "nav.maxTouchPoints": profile.hardware.max_touch_points,
            "nav.hardwareConcurrency": profile.hardware.concurrency,
            "nav.language": locale, "tz.zone": ZONE}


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

    with served() as (sites, top):
        with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, humanize=False, headless=True,
                                 locale=locale, timezone=ZONE, extra_prefs=PREFS) as browser:
            context = browser.new_context()
            if init_script:
                context.add_init_script(init_script)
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
            scale = _declared(seed, "en-US")["win.dpr"]
            if scale not in by_scale:
                with served() as (sites, top):
                    with RetailSession(retail_executable(), scale, RETAIL_PREFS) as session:
                        by_scale[scale] = walk(RetailDriver(session), sites, top)
            reads = by_scale[scale]
            assert not unread(reads), "(road, name) the retail did not read: %r" % unread(reads)
            _keep("retail-windows-%d" % seed, reads)
            return reads
        return None

    return read


@pytest.fixture(scope="module", params=SEEDS, ids=["seed%d_%s" % pair for pair in SEEDS])
def walked(request, firefox_binary, engine_reaches):
    seed, locale = request.param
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
    assert expected <= found, "the judge did not name %r; it named %r" % (sorted(expected - found), sorted(found))
    # `process` is the other site too: the same document script runs there.
    elsewhere = {(name, road) for name, road in found if name in FALSIFIED and road not in ("frame_cross", "process")}
    assert not elsewhere, "roads that were not falsified: %r" % sorted(elsewhere)
    declared = {(name, road) for name, road, _, _ in undeclared(reads, _declared(42, "it-IT"))}
    assert {("nav.language", "frame_cross"), ("screen.size", "frame_cross")} <= declared, sorted(declared)

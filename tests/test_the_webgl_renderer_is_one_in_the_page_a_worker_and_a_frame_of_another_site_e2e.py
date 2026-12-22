"""The WebGL renderer a session declares is ONE value, whichever way a page reads it: its own document, a worker, an iframe of another site.

A site reads the unmasked renderer (``WEBGL_debug_renderer_info``, ``UNMASKED_RENDERER_WEBGL``) from more places than the canvas of its own
document: from a dedicated Worker that draws on an ``OffscreenCanvas('webgl')``, and from an iframe on another site, which with site isolation
runs in a content process of its own. Each of those reads is born in a different part of the engine (the document's context, the worker's
context, the other process's context), and the declared renderer reaches each one by its own road. A road that is missing there gives the
page the host's GPU (or another persona) in that one place only, and a site that asks twice, in the page and in a frame, reads two machines:
the loudest mismatch there is. The value is declared by the core (the ``renderer=`` line of ``zoom.stealth.webgl.persona``) and every way of reading it has to give
that one value, the same in all of them.

Three reads with seed 42, all made by the pages themselves (the top document sends them to itself with ``postMessage``; nothing depends
on how the driver reaches a frame):

- the top document, ``canvas.getContext('webgl')``;
- a dedicated Worker of the top document, ``new OffscreenCanvas(...).getContext('webgl')``;
- an iframe of ANOTHER SITE (``127.0.0.2`` under a top on ``127.0.0.1``: sites are told apart by host, never by port), run with site
  isolation (``fission.webContentIsolationStrategy=1``) and proved by the page itself to run in another process (the top's 10 ms timer ticks
  while the iframe spins; ``_fission_frames.other_process_proved``), so that the frame is not the top's own process under another name.

The iframe also draws in a Worker of its own: the same read, from the other process.

What each test says:

1. the three reads are present, non-empty, and equal to each other (an absence is not an agreement: two empty answers prove nothing);
2. that one value is the renderer the installed core declares for the seed, and not the host's. The page does not read the raw renderer the launch
   writes (the ``renderer=`` line of ``zoom.stealth.webgl.persona``, the Direct3D form ending in ``, D3D11)``): the engine passes it through ``SanitizeRenderer``, as
   Firefox does for every renderer it hands a page, so the page reads the sanitized name, ``... ps_5_0), or similar``. The core keeps that
   name as the ``renderer_out`` of the persona's entry of its pool (``webgl_gpu_pool.json``). The test holds no renderer string: it reads that
   ``renderer_out`` from the entry of the persona the core draws for the seed, so it is the same test with a core that moves the AMD integrated
   device to another bucket. The comparison is exact: each of the four reads must be the very string
   the core declares as ``renderer_out``, character for character (no prefix, no stripped suffix, no normalisation). Another rewrite of the
   name by the engine would be a second truth in the browser, and it must turn this test red. The check that the launch writes the persona's
   own pref stays, in the device test below;
3. seed 42 draws the AMD integrated device (``renoir_21925``), whose adapter name carries no model number, so its bucket depends on the device
   id ANGLE writes: the test reads the profile and says so if the seeds or the tables move, because the comparison above is about that device;
4. the iframe ran in a process of its own.

Not compared here: the vendor, the masked ``RENDERER`` and the numeric parameters (``test_webgl_declared_parameters_e2e.py`` and the fission
parity test read them); a different seed (``test_fission_identity_parity_e2e.py``).
"""
from __future__ import annotations

import importlib.resources
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _fission_frames import PROOF_SECONDS, Sites, other_process_proved, spin_trial, ticks_inside, wait_frame  # noqa: E402
from _waits import wait_until  # noqa: E402

pytestmark = pytest.mark.e2e

SEED = 42

#: The device the core draws for the seed (``Profile.gpu.device``, a label of its ``win_gfx_devices.json``): the AMD integrated device.
DEVICE = "renoir_21925"

#: Site isolation, passed explicitly so that the case keeps its meaning on the day the core writes another strategy by default
#: (``dom.ipc.processCount.webIsolated`` stays at its default of 1, which is one process per site).
ISOLATION_PREFS = {"fission.autostart": True, "fission.webContentIsolationStrategy": 1}

#: The ways of reading, in the order the test reports them.
WAYS = ("top_document", "top_worker", "frame_document", "frame_worker")

#: What every document does: reads the unmasked renderer on its own canvas and in a worker on an OffscreenCanvas, and sends both to the top.
#: The worker answers by message: the test waits for the condition, there is no timer in the page.
READ_JS = r"""
function readHere() {
  try {
    const gl = document.createElement('canvas').getContext('webgl');
    if (!gl) return {error: 'no webgl context'};
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    if (!ext) return {error: 'no WEBGL_debug_renderer_info'};
    return {renderer: String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL))};
  } catch (e) { return {error: 'error:' + e}; }
}
const WORKER_SRC = "onmessage = () => { try {" +
  "const gl = new OffscreenCanvas(32, 32).getContext('webgl');" +
  "if (!gl) { postMessage({error: 'no webgl context'}); return; }" +
  "const ext = gl.getExtension('WEBGL_debug_renderer_info');" +
  "if (!ext) { postMessage({error: 'no WEBGL_debug_renderer_info'}); return; }" +
  "postMessage({renderer: String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL))});" +
  "} catch (e) { postMessage({error: 'error:' + e}); } };";
function readInWorker() {
  return new Promise(resolve => {
    const w = new Worker(URL.createObjectURL(new Blob([WORKER_SRC])));
    w.onmessage = e => { w.terminate(); resolve(e.data); };
    w.onerror = e => { w.terminate(); resolve({error: 'worker error: ' + e.message}); };
    w.postMessage(1);
  });
}
async function report(name) {
  const out = {name: name, origin: location.origin, document: readHere(), worker: await readInWorker()};
  window.top.postMessage({renderer_reads: out}, '*');
}
"""


def _top_page(frame_url: str) -> bytes:
    """The top document: reads its own two ways, holds the iframe, and gathers what both documents report in ``window.__reads``."""
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>webgl renderer reads</title>"
        "<script>window.__reads = {}; window.__done = false;\n"
        "window.addEventListener('message', e => {\n"
        "  const r = e.data && e.data.renderer_reads;\n"
        "  if (!r) return;\n"
        "  window.__reads[r.name] = r;\n"
        "  window.__done = 'top' in window.__reads && 'frame' in window.__reads;\n"
        "});</script></head><body>"
        "<iframe id=\"other\" src=\"%s\" width=\"320\" height=\"120\"></iframe>"
        "<script>%s\nreport('top');</script></body></html>" % (frame_url, READ_JS)
    ).encode("utf-8")


def _frame_page() -> bytes:
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>webgl renderer reads, frame</title></head><body>"
        "<script>%s\nreport('frame');</script></body></html>" % READ_JS
    ).encode("utf-8")


def _core_data(name: str) -> dict:
    """A data file of the installed core, read from the package where that core keeps it: ``data/machine/`` or, before it, ``_fpforge/data/``."""
    root = importlib.resources.files("invisible_core")
    for folder in (("data", "machine"), ("_fpforge", "data")):
        found = root.joinpath(*folder, name)
        if found.is_file():
            return json.loads(found.read_text(encoding="utf-8"))
    raise AssertionError("the installed core has no data file %s in data/machine/ or _fpforge/data/" % name)


def _declared_by_the_core() -> dict:
    """What the installed core declares for ``SEED``: its profile, the pref the launch writes (``renderer``), the persona the core reads back
    for the profile's GPU, and the name the page reads (``renderer_out``, the field of the persona's entry of the pool file, ``None`` when
    the entry has none)."""
    from invisible_core import generate_profile, translate_profile_to_prefs
    from invisible_core._webgl_personas import WEBGL_PERSONA_PREF, parse_webgl_persona, persona_for

    profile = generate_profile(seed=SEED)
    prefs = translate_profile_to_prefs(profile, timezone="America/New_York")
    persona = persona_for(profile.gpu.renderer, profile.gpu.vendor)
    # The pool file has one entry for each persona: the one that declares the persona's renderer is the persona's own.
    entries = [e for e in _core_data("webgl_gpu_pool.json")["win"]
               if e["prefs"]["zoom.stealth.webgl.renderer"] == profile.gpu.renderer]
    assert persona is not None and len(entries) == 1, (
        "the core's pool file has %d entries for the renderer %r of seed %d, and the persona read back is %r" % (
            len(entries), profile.gpu.renderer, SEED, persona))
    # The launch writes the GPU as ONE pref (``zoom.stealth.webgl.persona``: the lines ``renderer=``, ``vendor=``, ``int_params=``), never the three.
    return {"profile": profile, "renderer": parse_webgl_persona(prefs[WEBGL_PERSONA_PREF])["renderer"], "renderer_out": entries[0].get("renderer_out"),
            "persona": persona}


@pytest.fixture(scope="module")
def run(firefox_binary):
    """One launch: what the four reads gave, and the spin trials that say where the iframe ran."""
    from invisible_playwright import InvisiblePlaywright

    with Sites() as sites:
        sites.route("C", "/frame", _frame_page())
        sites.route("A", "/", _top_page(sites.url("C", "/frame")))
        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, humanize=False, headless=True,
                                 locale="en-US", timezone="America/New_York", extra_prefs=ISOLATION_PREFS) as browser:
            page = browser.new_context().new_page()
            page.goto(sites.url("A", "/"), wait_until="load", timeout=60_000)
            reported = wait_until(lambda: page.evaluate("() => window.__done"), 60, lambda: page.wait_for_timeout(200))
            reads = page.evaluate("() => window.__reads")
            trials = []
            if reported:
                frame = wait_frame(page, sites.origin["C"])
                # spins until one shows the top's ticks inside it (a healthy machine needs one), within the deadline
                end = time.monotonic() + PROOF_SECONDS
                while not other_process_proved(trials) and time.monotonic() < end:
                    trials.append(spin_trial(page.main_frame, frame))
    return {"reported": reported, "reads": reads, "trials": trials,
            "ways": {"top_document": reads.get("top", {}).get("document"), "top_worker": reads.get("top", {}).get("worker"),
                     "frame_document": reads.get("frame", {}).get("document"), "frame_worker": reads.get("frame", {}).get("worker")}}


def _renderer(answer):
    """The renderer an answer holds, or None for an absence (no answer, an error, an empty string)."""
    value = (answer or {}).get("renderer")
    return value if isinstance(value, str) and value else None


def _the_four_reads(run) -> dict:
    assert run["reported"], "the documents did not all report before the deadline: %r" % run["reads"]
    found = {way: _renderer(run["ways"][way]) for way in WAYS}
    absent = {way: run["ways"][way] for way in WAYS if found[way] is None}
    assert not absent, "a way of reading the unmasked renderer gave no renderer (an absence is not an agreement): %r" % absent
    return found


def test_seed_42_draws_the_amd_integrated_device():
    """The comparison below is about this device: if the seeds or the core's tables move, this says so."""
    core = _declared_by_the_core()
    gpu, persona = core["profile"].gpu, core["persona"]
    assert gpu.device == DEVICE and "AMD" in gpu.vendor, (
        "seed %d draws the device %r behind %r, this test is about %s, the AMD integrated device" % (SEED, gpu.device, gpu.renderer, DEVICE))
    assert core["renderer"] == persona["prefs"]["zoom.stealth.webgl.renderer"] == gpu.renderer, (
        "the launch writes %r for seed %d, its persona declares %r and its profile says %r" % (
            core["renderer"], SEED, persona["prefs"]["zoom.stealth.webgl.renderer"], gpu.renderer))


def test_the_page_a_worker_and_a_frame_of_another_site_read_one_renderer(run):
    found = _the_four_reads(run)
    assert len(set(found.values())) == 1, "the unmasked renderer depends on where it is read: %r" % found


def test_that_one_renderer_is_the_one_the_core_declares(run):
    found = _the_four_reads(run)
    core = _declared_by_the_core()
    declared = core["renderer_out"]
    assert isinstance(declared, str) and declared, (
        "the core's pool entry of seed %d (pref %r) has no renderer_out, the name the page reads (what SanitizeRenderer gives for "
        "the pref); the four reads: %r" % (SEED, core["renderer"], found))
    wrong = {way: value for way, value in found.items() if value != declared}
    assert not wrong, (
        "the core declares renderer_out %r (pref %r) for seed %d, and these ways read something else: %r (the four reads: %r)"
        % (declared, core["renderer"], SEED, wrong, found))


def test_the_iframe_of_the_other_site_runs_in_a_process_of_its_own(run):
    """The precondition of the third read: read from the page, with no help from the driver."""
    trials = run["trials"]
    seen = [(ticks_inside(ticks, spun), len(ticks), (spun[1] - spun[0]) if spun else None) for ticks, spun in trials]
    assert other_process_proved(trials), (
        "with site isolation the iframe on another site should run in a process of its own, so the top's timer should tick inside its spin; in %d spins it never did "
        "(ticks inside, ticks in all, spin ms): %r" % (len(trials), seen))

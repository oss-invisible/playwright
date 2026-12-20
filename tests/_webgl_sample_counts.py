"""What a WebGL2 page reads about the multisample counts of a renderbuffer, and what retail Firefox 159 on Windows read: the shared part of the two e2e files
``test_the_sample_counts_of_a_webgl2_renderbuffer_are_the_retails_e2e.py`` and ``test_the_coverage_levels_of_a_multisample_edge_follow_the_count_the_host_allocates_e2e.py``.

* THE CAPTURE. ``tests/data/webgl_sample_counts/summary.json`` is, byte for byte, the file ``summarize.py`` of the study repository wrote from the two launches of retail
  Firefox 159.0.1 (BuildID 20261102144711) on an Intel GPU whose ``MAX_SAMPLES`` is 8; its sha256, the build, the sha256 of ``libGLESv2.dll``, of the page and of the script are in
  ``tests/data/webgl_sample_counts/sources.json``. Nothing of it is typed here: the lists and the cells a test expects are the capture's own text, read by ``capture()``.
* THE RULE THAT GENERALISES IT TO ANOTHER ``MAX_SAMPLES``. The capture has one GPU. The persona declares a power of two from 4 to 32 (the core's pool), and the engine answers by the rule of
  ANGLE's D3D11 renderer, the code retail runs: the list of a renderbuffer format is 1 and the powers of two up to ``MAX_SAMPLES``, from the greatest down, the same for every format the
  retail lists; a storage of n samples is ``INVALID_OPERATION`` above ``MAX_SAMPLES`` and else reads back (``RENDERBUFFER_SAMPLES``, and ``SAMPLES`` of a bound framebuffer) the first listed
  count that is at least n; ``SAMPLE_BUFFERS`` is 1 whenever that count is. ``formula()`` writes the capture's text for a class of format and a ``MAX_SAMPLES``; the capture itself is
  the test of the formula (``test_the_formula_gives_the_capture_text_at_the_max_samples_of_the_capture``): at 8 it must give every group of the capture, letter for letter.
* THE FORMATS WITHOUT A SIZE. ``tests/data/webgl_sample_counts/unsized/`` holds, byte for byte, the second capture of the study repository (``webgl-sample-counts-unsized``, the same retail build and GPU):
  for ``RGB`` (0x1907) and ``RGBA`` (0x1908), which Mozilla passes to the graphics layer (``WebGL2ContextRenderbuffers.cpp:22-38``), the list ``getInternalformatParameter(RENDERBUFFER, f, SAMPLES)``
  returns and the ``getError()`` right after it (the list of a sized colour format and ``NO_ERROR``); for ``DEPTH_STENCIL`` (0x84F9), an empty list and one ``INVALID_ENUM``. Its four files and the
  sha256 of each, of the page and of the scripts are in ``unsized/sources.json``. ``unsized_formula()`` writes the pair (list, error) for a ``MAX_SAMPLES``, and the capture is its test.
* THE READING. ``READ_JS`` is the measuring function of the capture's page (``pages/webgl-sample-counts-1.html`` of the study repository, sha256 in ``sources.json``) with the canvas made by
  a parameter, so that a Worker can run it on an ``OffscreenCanvas``, and with the text of ``summarize.py``'s ``sig`` written in the page, so that a reading is one string per format.
* THE DECLARATION. ``declared()`` is the persona of a seed with the one entry ``36183|M`` (``MAX_SAMPLES``) changed: the pref the core writes, in the form the core writes it (one pref with
  three lines, or the three prefs of an older core), through ``extra_prefs``, which the core applies last.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "webgl_sample_counts"

#: ``MAX_SAMPLES`` of the GL enum list of ``int_params``: ``36183`` is ``gl.MAX_SAMPLES``.
MAX_SAMPLES_ENUM = 36183

#: The counts a page asks a renderbuffer for (the capture's own list: ``N`` of ``summarize.py``).
REQUESTED = [0, 1, 2, 3, 4, 5, 8, 9, 16, 17, 32, 33]

#: The persona's ``MAX_SAMPLES`` values the tests declare: every one a power of two the core's pool holds, from 4 to 32 (the core's pool test holds the set of the pool).
DECLARED_MAX = (4, 8, 16)

#: The capture's context of each reading of the page, and the extension a format needs to be a renderbuffer format (None: none).
CAPTURE_CONTEXT = {"all": "default-attrs-all-extensions", "none": "default-attrs-no-extensions", "noaa": "antialias-false-all-extensions"}
GATE = {"float": "EXT_color_buffer_float", "norm16": "EXT_texture_norm16"}

#: The second capture (formats without a size): its directory, the files ``sources.json`` holds to a sha256, and the formats whose list and ``getError`` right after it a page reads.
UNSIZED_DIR = DATA / "unsized"
UNSIZED_FILES = ("launch-1.json", "launch-2.json", "summary.md", "meta.json")
UNSIZED_FORMATS = ("RGB", "RGBA")
LIST_FORMATS = ("RGB", "RGBA", "DEPTH_STENCIL")

#: Site isolation, passed explicitly so that the frame of another site keeps its meaning on the day the core writes another strategy by default.
ISOLATION_PREFS = {"fission.autostart": True, "fission.webContentIsolationStrategy": 1}


# -- the capture ----------------------------------------------------------------------------

def capture():
    """-> (the capture as the study repository wrote it, its sha256, its entry of sources.json)."""
    path = DATA / "summary.json"
    raw = path.read_bytes()
    sources = json.loads((DATA / "sources.json").read_text(encoding="utf-8"))["summary.json"]
    return json.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest(), sources


def unsized_capture():
    """-> the second capture as the study repository wrote it: ``{"sha256": {file: sha256}, "source": the entries of unsized/sources.json (the shared ones are those of meta.json), "meta": meta.json, "summary": summary.md,
    "launches": [{"max_samples", "extensions_enabled", "formats": {name: {"enum", "list", "error", "thrown"}}}, ...]}``; the lists and errors are the raw launches' own."""
    table = json.loads((UNSIZED_DIR / "sources.json").read_text(encoding="utf-8"))
    source = dict(table["meta.json"], files_sha256={name: table[name]["sha256"] for name in UNSIZED_FILES})
    raw = {name: (UNSIZED_DIR / name).read_bytes() for name in UNSIZED_FILES}
    launches = []
    for name in ("launch-1.json", "launch-2.json"):
        final = json.loads(raw[name].decode("utf-8"))["final"]
        launches.append({"max_samples": final["info"]["max_samples"], "extensions_enabled": final["context"]["extensions_enabled"],
                         "renderer": final["info"]["unmasked_renderer"],
                         "formats": {f["format"]: {"enum": f["enum"], "list": None if f["list"] is None else f["list"]["numbers"], "error": f["list_error"], "thrown": f["list_thrown"]}
                                     for f in final["context"]["formats"]}})
    return {"sha256": {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()}, "source": source, "meta": json.loads(raw["meta.json"].decode("utf-8")),
            "summary": raw["summary.md"].decode("utf-8"), "launches": launches}


def unsized_formula(name, maximum):
    """-> (the list, the ``getError`` right after it) a page reads for ``name`` with ``maximum`` declared.

    ``RGB`` and ``RGBA``: the list of the sized colour formats and no error (the graphics layer answers for them, and ANGLE answers as for RGB8 and RGBA8). ``DEPTH_STENCIL``: an empty list and one
    ``INVALID_ENUM``, whatever ``maximum`` is."""
    if name in UNSIZED_FORMATS:
        return counts(maximum), "NO_ERROR"
    if name == "DEPTH_STENCIL":
        return [], "INVALID_ENUM"
    raise ValueError("no list of the second capture for the format %r" % name)


def unsized_text(listed, error):
    """The text the page of ``READ_JS`` writes for a format of the group ``unsized``: the list and the ``getError`` right after it."""
    return "list=%s ; getError=%s" % (listed, error)


def classify(behaviour):
    """The class of a group of the capture, read from its text: what the formula must write for it at another ``MAX_SAMPLES``."""
    if behaviour.startswith("not exposed"):
        return "not_exposed"
    if behaviour.startswith("list=INVALID_ENUM ; 0:INVALID_ENUM"):
        return "not_a_renderbuffer_format"
    if behaviour.startswith("list=INVALID_ENUM ; 0:ok"):
        return "unsized_depth_stencil"
    if " 1:INVALID_OPERATION" in behaviour:
        return "integer"
    return "renderable"


def counts(maximum):
    """The list a renderbuffer format reads: ``maximum`` and every power of two below it, down to 1."""
    out, c = [], maximum
    while c >= 1:
        out.append(c)
        c //= 2
    return out


def nearest(maximum, requested):
    """The count a storage of ``requested`` samples reads back: the first listed count that is at least ``requested`` (0 stays 0)."""
    return 0 if requested == 0 else min(c for c in counts(maximum) if c >= requested)


def formula(klass, maximum):
    """The capture's text (the ``behaviour`` of ``summarize.py``) of a class of format, for a declared ``MAX_SAMPLES``."""
    if klass == "not_exposed":
        return "not exposed: EXT_texture_norm16 not available"
    cells = []
    for n in REQUESTED:
        if klass == "not_a_renderbuffer_format":
            cells.append("%d:INVALID_ENUM|rb=0|INCO|S=0|B=0" % n)
        elif n == 0:
            cells.append("0:ok|rb=0|COMP|S=0|B=0")
        elif klass in ("integer", "unsized_depth_stencil") or n > maximum:
            cells.append("%d:INVALID_OPERATION|rb=0|INCO|S=0|B=0" % n)
        else:
            c = nearest(maximum, n)
            cells.append("%d:ok|rb=%d|COMP|S=%d|B=1" % (n, c, c))
    lst = "INVALID_ENUM" if klass in ("not_a_renderbuffer_format", "unsized_depth_stencil") else str(counts(maximum))
    return "list=%s ; %s" % (lst, " ".join(cells))


def capture_text_of(cap, label, name):
    """The capture's text of the format ``name`` read in the context ``label`` of the capture."""
    for group in cap["contexts"][label]["groups"]:
        if name in group["formats"]:
            return group["behaviour"]
    raise AssertionError("the capture has no format %s in the context %s" % (name, label))


def expected(cap, reading, maximum, name, group):
    """What a page with ``maximum`` declared reads for the format ``name`` of ``group``: the capture's class of that format, written for ``maximum``.

    The class comes from the context of the capture that holds the extensions the page enabled: a format that needs an extension the page could not enable is read in the capture's
    context without extensions (a page that cannot enable ``EXT_color_buffer_float`` reads what a retail page that has not enabled it reads).
    The formats of the group ``unsized`` (RGB, RGBA) are the second capture's: ``unsized_formula``, the same in every context (the capture reads the same with and without the extension)."""
    if group == "unsized":
        return unsized_text(*unsized_formula(name, maximum))
    gate = GATE.get(group)
    label = CAPTURE_CONTEXT[reading["label"]]
    if gate and not reading["extensions_enabled"].get(gate):
        label = CAPTURE_CONTEXT["none"]
    return formula(classify(capture_text_of(cap, label, name)), maximum)


# -- the declaration ------------------------------------------------------------------------

def declared(seed, maximum):
    """``extra_prefs`` that make the persona of ``seed`` declare ``MAX_SAMPLES`` = ``maximum`` (None: no ``MAX_SAMPLES`` entry at all, the host's own answer).

    The persona is the core's own for the seed; only the entry 36183 of its ``int_params`` changes, so every other parameter a page reads is the persona's."""
    from invisible_core import generate_profile, translate_profile_to_prefs

    prefs = translate_profile_to_prefs(generate_profile(seed=seed), timezone="America/New_York")

    def change(int_params):
        entries = [e for e in int_params.split(",") if e and not e.startswith("%d|" % MAX_SAMPLES_ENUM)]
        assert len(entries) + 1 == len([e for e in int_params.split(",") if e]), (
            "the persona of seed %d declares no MAX_SAMPLES (entry %d) in its int_params: %r" % (seed, MAX_SAMPLES_ENUM, int_params[:200]))
        if maximum is not None:
            entries.append("%d|%d" % (MAX_SAMPLES_ENUM, maximum))
        return ",".join(entries)

    one = prefs.get("zoom.stealth.webgl.persona")
    if one:
        lines = one.split("\n")
        at = [i for i, line in enumerate(lines) if line.startswith("int_params=")]
        assert len(at) == 1, "the persona pref has %d int_params lines: %r" % (len(at), one[:200])
        lines[at[0]] = "int_params=" + change(lines[at[0]][len("int_params="):])
        return {"zoom.stealth.webgl.persona": "\n".join(lines)}
    return {"zoom.stealth.webgl.int_params": change(prefs["zoom.stealth.webgl.int_params"])}


# -- the page -------------------------------------------------------------------------------

#: The measuring function of the capture's page, and the line of ``summarize.py`` that makes one string of a format. ``makeCanvas`` is the one change: a Worker passes an ``OffscreenCanvas``.
READ_JS = r"""
const N = [0, 1, 2, 3, 4, 5, 8, 9, 16, 17, 32, 33];
const F = {
  color: {R8: 0x8229, RG8: 0x822B, RGB8: 0x8051, RGBA8: 0x8058, SRGB8: 0x8C41, SRGB8_ALPHA8: 0x8C43, RGB565: 0x8D62, RGB5_A1: 0x8057, RGBA4: 0x8056, RGB10_A2: 0x8059},
  int: {R8UI: 0x8232, R8I: 0x8231, R16UI: 0x8234, R16I: 0x8233, R32UI: 0x8236, R32I: 0x8235, RG8UI: 0x8238, RG8I: 0x8237,
        RG16UI: 0x823A, RG16I: 0x8239, RG32UI: 0x823C, RG32I: 0x823B, RGBA8UI: 0x8D7C, RGBA8I: 0x8D8E, RGBA16UI: 0x8D76,
        RGBA16I: 0x8D88, RGBA32UI: 0x8D70, RGBA32I: 0x8D82, RGB10_A2UI: 0x906F},
  float: {R16F: 0x822D, RG16F: 0x822F, RGB16F: 0x881B, RGBA16F: 0x881A, R32F: 0x822E, RG32F: 0x8230, RGB32F: 0x8815,
          RGBA32F: 0x8814, R11F_G11F_B10F: 0x8C3A},
  norm16: {R16_EXT: 0x822A, RG16_EXT: 0x822C, RGB16_EXT: 0x8054, RGBA16_EXT: 0x805B},
  unsized: {RGB: 0x1907, RGBA: 0x1908},
  depthstencil: {DEPTH_COMPONENT16: 0x81A5, DEPTH_COMPONENT24: 0x81A6, DEPTH_COMPONENT32F: 0x8CAC, DEPTH24_STENCIL8: 0x88F0,
                 DEPTH32F_STENCIL8: 0x8CAD, STENCIL_INDEX8: 0x8D48, DEPTH_STENCIL: 0x84F9},
};
const ERR = {0: 'NO_ERROR', 0x500: 'INVALID_ENUM', 0x501: 'INVALID_VALUE', 0x502: 'INVALID_OPERATION', 0x505: 'OUT_OF_MEMORY', 0x506: 'INVALID_FRAMEBUFFER_OPERATION', 0x9242: 'CONTEXT_LOST_WEBGL'};
const STATUS = {0x8CD5: 'COMPLETE', 0x8CD6: 'INCOMPLETE_ATTACHMENT', 0x8CD7: 'INCOMPLETE_MISSING_ATTACHMENT', 0x8CDD: 'UNSUPPORTED', 0x8D56: 'INCOMPLETE_MULTISAMPLE', 0x8CD9: 'INCOMPLETE_DIMENSIONS'};
const SAMPLES = 0x80A9, SAMPLE_BUFFERS = 0x80A8, RB_SAMPLES = 0x8CAB, NUM_SAMPLE_COUNTS = 0x9380;
function errName(e) { return ERR[e] || ('0x' + e.toString(16)); }
function drain(gl) { let last = 0, e, i = 0; while ((e = gl.getError()) !== 0 && i++ < 20) last = e; return last; }
function call(gl, fn) {
  drain(gl);
  let value = null, thrown = null;
  try { value = fn(); } catch (x) { thrown = String(x && x.name || x) + ': ' + String(x && x.message || ''); }
  const e = gl.getError();
  return {value, error: errName(e), thrown};
}
function lst(v) { return v == null ? null : Array.from(v); }
function attachmentFor(gl, name) {
  if (name === 'STENCIL_INDEX8') return gl.STENCIL_ATTACHMENT;
  if (name.startsWith('DEPTH_COMPONENT')) return gl.DEPTH_ATTACHMENT;
  if (name.includes('STENCIL')) return gl.DEPTH_STENCIL_ATTACHMENT;
  return gl.COLOR_ATTACHMENT0;
}
function measureFormat(gl, name, f) {
  const out = {format: name};
  const l = call(gl, () => lst(gl.getInternalformatParameter(gl.RENDERBUFFER, f, gl.SAMPLES)));
  out.list = l.value; out.list_error = l.error; out.list_thrown = l.thrown;
  const c = call(gl, () => gl.getInternalformatParameter(gl.RENDERBUFFER, f, NUM_SAMPLE_COUNTS));
  out.num_error = c.error; out.num_thrown = c.thrown;
  out.n = {};
  for (const n of N) {
    const r = {};
    const rb = gl.createRenderbuffer(), fb = gl.createFramebuffer();
    gl.bindRenderbuffer(gl.RENDERBUFFER, rb);
    const s = call(gl, () => gl.renderbufferStorageMultisample(gl.RENDERBUFFER, n, f, 16, 16));
    r.storage_error = s.error; r.storage_thrown = s.thrown;
    const q = call(gl, () => gl.getRenderbufferParameter(gl.RENDERBUFFER, RB_SAMPLES));
    r.rb_samples = q.value; r.rb_samples_error = q.error;
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    call(gl, () => gl.framebufferRenderbuffer(gl.FRAMEBUFFER, attachmentFor(gl, name), gl.RENDERBUFFER, rb));
    r.status = (v => STATUS[v] || ('0x' + v.toString(16)))(gl.checkFramebufferStatus(gl.FRAMEBUFFER));
    drain(gl);
    const sm = call(gl, () => gl.getParameter(SAMPLES)); r.fb_samples = sm.value;
    const sb = call(gl, () => gl.getParameter(SAMPLE_BUFFERS)); r.fb_sample_buffers = sb.value;
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.bindRenderbuffer(gl.RENDERBUFFER, null);
    gl.deleteFramebuffer(fb); gl.deleteRenderbuffer(rb);
    drain(gl);
    out.n[n] = r;
  }
  return out;
}
// the text of `sig` of summarize.py: one string for a format, the capture's own
function sig(fmt) {
  const cells = [];
  for (const n of N) {
    const r = fmt.n[n];
    cells.push(n + ':' + (r.storage_error !== 'NO_ERROR' ? r.storage_error : 'ok') + '|rb=' + r.rb_samples + '|' + r.status.slice(0, 4) +
               '|S=' + r.fb_samples + '|B=' + r.fb_sample_buffers + (r.storage_thrown ? '|THROWN ' + r.storage_thrown : ''));
  }
  const list = fmt.list_error === 'NO_ERROR' ? JSON.stringify(fmt.list).replace(/,/g, ', ') : fmt.list_error;
  return 'list=' + list + (fmt.list_thrown ? ' THROWN ' + fmt.list_thrown : '') + ' ; ' + cells.join(' ');
}
// one reading: what a page reads in one context, as one string per format
function measureContext(label, attrs, wantExt, makeCanvas) {
  const gl = makeCanvas().getContext('webgl2', attrs);
  if (!gl) return {label, error: 'no webgl2 context'};
  const enabled = {};
  if (wantExt) for (const e of ['EXT_color_buffer_float', 'EXT_texture_norm16']) enabled[e] = !!gl.getExtension(e);
  const res = {label, extensions_enabled: enabled, max_samples: gl.getParameter(gl.MAX_SAMPLES), formats: []};
  for (const [group, fmts] of Object.entries(F)) {
    for (const [name, f] of Object.entries(fmts)) {
      if (group === 'norm16' && !enabled['EXT_texture_norm16']) {
        res.formats.push({format: name, group, text: 'not exposed: EXT_texture_norm16 not available', num_error: null});
        continue;
      }
      if (group === 'unsized') {
        // the formats without a size: the list and the getError right after it, as the second capture's page reads them (no storage)
        const l = call(gl, () => lst(gl.getInternalformatParameter(gl.RENDERBUFFER, f, gl.SAMPLES)));
        res.formats.push({format: name, group, text: 'list=' + JSON.stringify(l.value).replace(/,/g, ', ') + ' ; getError=' + l.error + (l.thrown ? ' THROWN ' + l.thrown : ''),
                          list: l.value, list_error: l.error, list_thrown: l.thrown, num_error: null});
        continue;
      }
      const m = measureFormat(gl, name, f);
      res.formats.push({format: name, group, text: sig(m), list: m.list, list_error: m.list_error, list_thrown: m.list_thrown, num_error: m.num_error, num_thrown: m.num_thrown});
    }
  }
  return res;
}
"""

#: What a Worker does with it: one context on an OffscreenCanvas, by message (the test waits for the answer, no timer in the page).
WORKER_JS = r"""
onmessage = () => {
  try { postMessage({reading: measureContext('all', {}, true, () => new OffscreenCanvas(16, 16))}); }
  catch (e) { postMessage({error: 'worker: ' + ((e && e.stack) || e)}); }
};
"""

#: A document's whole report: its own canvas and the Worker's; the top document reads three contexts of the capture and an OffscreenCanvas of its own thread.
REPORT_JS = r"""
const makeElement = () => document.createElement('canvas');
function readInWorker() {
  return new Promise(resolve => {
    const w = new Worker(URL.createObjectURL(new Blob([READ_SOURCE + WORKER_SOURCE])));
    w.onmessage = e => { w.terminate(); resolve(e.data); };
    w.onerror = e => { w.terminate(); resolve({error: 'worker error: ' + e.message}); };
    w.postMessage(1);
  });
}
async function report(name) {
  const out = {name, origin: location.origin, document: {all: measureContext('all', {}, true, makeElement)}};
  try {
    if (name === 'top') {
      out.document.none = measureContext('none', {}, false, makeElement);
      out.document.noaa = measureContext('noaa', {antialias: false}, true, makeElement);
      out.offscreen = measureContext('all', {}, true, () => new OffscreenCanvas(16, 16));
    }
    out.worker = await readInWorker();
  } catch (e) { out.error = String((e && e.stack) || e); }
  window.top.postMessage({sample_reads: out}, '*');
}
"""


def page(frame_url=None, name="top"):
    """The HTML of a document that reads and reports to the top document; the top one holds the frame of another site and gathers the reports in ``window.__reads``."""
    scripts = "const READ_SOURCE = %s; const WORKER_SOURCE = %s;\n%s\n%s\n" % (json.dumps(READ_JS), json.dumps(WORKER_JS), READ_JS, REPORT_JS)
    gather = ""
    if frame_url is not None:
        gather = ("<script>window.__reads = {}; window.__done = false;\n"
                  "window.addEventListener('message', e => { const r = e.data && e.data.sample_reads; if (!r) return;\n"
                  "  window.__reads[r.name] = r; window.__done = 'top' in window.__reads && 'frame' in window.__reads; });</script>")
    frame = '<iframe id="other" src="%s" width="320" height="120"></iframe>' % frame_url if frame_url is not None else ""
    return ("<!doctype html><html><head><meta charset=\"utf-8\"><title>webgl sample counts</title>%s</head><body>%s<script>%s\nreport(%s);</script></body></html>"
            % (gather, frame, scripts, json.dumps(name))).encode("utf-8")

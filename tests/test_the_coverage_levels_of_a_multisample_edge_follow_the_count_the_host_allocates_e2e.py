"""The pixels of a multisample renderbuffer carry the count the HOST allocates, and the page reads the count the session declares (e2e, every OS).

THE CASE. The persona declares a ``MAX_SAMPLES`` (4, 8, 16, 32) and the page reads, for a renderbuffer of n samples, the declared count (``test_the_sample_counts_of_a_webgl2_renderbuffer_are_the_retails_e2e.py``).
The renderbuffer the host holds behind it is allocated by the engine as the smallest count the host does that is at least the declared one, or the greatest the host does, and a declared 1 (or a host
that does no count above 1) is a plain renderbuffer (``StealthPhysicalRenderbufferSamples``, series folder ``fingerprint/webgl/multisample``): the host cannot be asked for a count it does not
have, and Mozilla's own validation of framebuffers and blits reads the declared one. Where the host does the declared count the pixels are the retail's; where it does not, the page reads the declared
count and the pixels hold the host's own: the levels of coverage of an antialiased edge are the host's count plus one. That remainder is this test's expected value, and it is read from a page.

WHAT THE PAGE COUNTS. It draws three discs (each a fan of 120 triangles, edges at every angle and every sub-pixel offset) with the alpha 1 on a transparent target of 256 x 256 pixels, a renderbuffer of
n samples; resolves it with ``blitFramebuffer`` into a plain renderbuffer; reads the pixels back, and counts the distinct values of the ALPHA channel. A pixel on an edge has the fraction of its samples the
edge covers: k of p samples is the alpha k/p, so a target that carries p samples holds p + 1 levels (0 and 255 included), and a plain one holds 2. The alpha is the channel the canvas noise never writes
(``gfx/2d/StealthCanvasProjection.cpp`` changes only the low bit of R, G and B, and only on a pixel whose neighbours differ), and the drawn colour is black, so the colour channels are flat. The
count of levels is therefore the host's count of samples, not the noise's.

WHAT THE HOST DOES is read from the host, not typed: a first session declares NO ``MAX_SAMPLES`` (the entry is left out of the persona's ``int_params``: the engine's hooks stand aside, as Mozilla's code
does, and the page reads the host's own list for RGBA8), and says which counts this runner can do. That session is also this test's control that the levels are readable: the scene drawn into the host's
greatest count shows exactly that count plus one levels. From that list, for each declared count c, the allocated count is the model below (``allocated``), and the expected levels are that count plus one
(2 for a plain renderbuffer). A cell where the host does the declared count reads c + 1 levels, as retail does; a cell where it does not reads the host's count plus one, and that is the one remainder.

THE VERDICT. For each declared ``MAX_SAMPLES`` (4, 8 and 16, one launch each) and each count a page can ask for that the persona allows (1, 2, 3, 4, 5, 8, 16), the levels read are the expected ones:
red if the levels of the declared count appear on a host that cannot do it (the engine would be claiming a count the pixels do not carry, and nobody declared it), red if they are the host's where the host
does the declared count (the allocation would have stopped following the declaration), red if they are neither. A count of 0 is the control of the launch: 2 levels.

The page does not read the host's list in the launches that declare a ``MAX_SAMPLES``: the list it reads there is the declared one.

Run: pytest tests/test_the_coverage_levels_of_a_multisample_edge_follow_the_count_the_host_allocates_e2e.py -m e2e -v
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import _webgl_sample_counts as sc  # noqa: E402

pytestmark = pytest.mark.e2e

SEED = 42

#: The counts a page asks a renderbuffer for in this test: the cells of the capture's list that a persona can declare (a count above its ``MAX_SAMPLES`` is an error, read by the other file).
ASKED = (1, 2, 3, 4, 5, 8, 16)

#: gl.RGBA8
RGBA8 = 0x8058

HOST_JS = """() => {
  const gl = document.createElement('canvas').getContext('webgl2', {antialias: false});
  if (!gl) return {error: 'no webgl2 context'};
  gl.getError();
  const list = gl.getInternalformatParameter(gl.RENDERBUFFER, %d, gl.SAMPLES);
  return {list: list === null ? null : Array.from(list), error: gl.getError(), max_samples: gl.getParameter(gl.MAX_SAMPLES)};
}""" % RGBA8

#: The levels of coverage of the edges of three discs, in the alpha of the resolved target, for each count asked.
LEVELS_JS = """(counts) => {
  const S = 256, SIDES = 120;
  const gl = document.createElement('canvas').getContext('webgl2', {antialias: false});
  if (!gl) return {error: 'no webgl2 context'};
  const src = (type, text) => { const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); return s; };
  const prog = gl.createProgram();
  gl.attachShader(prog, src(gl.VERTEX_SHADER, '#version 300 es\\nin vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }'));
  gl.attachShader(prog, src(gl.FRAGMENT_SHADER, '#version 300 es\\nprecision mediump float; out vec4 o; void main() { o = vec4(0.0, 0.0, 0.0, 1.0); }'));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return {error: 'link: ' + gl.getProgramInfoLog(prog)};
  const tri = [];
  for (const [cx, cy, r] of [[-0.50, 0.45, 0.40], [0.52, 0.41, 0.37], [0.03, -0.47, 0.43]]) {
    for (let i = 0; i < SIDES; i++) {
      const a = (i / SIDES) * 2 * Math.PI, b = ((i + 1) / SIDES) * 2 * Math.PI;
      tri.push(cx, cy, cx + r * Math.cos(a), cy + r * Math.sin(a), cx + r * Math.cos(b), cy + r * Math.sin(b));
    }
  }
  const vbo = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(tri), gl.STATIC_DRAW);
  const at = gl.getAttribLocation(prog, 'p');
  gl.enableVertexAttribArray(at);
  gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
  const plain = gl.createRenderbuffer(), plainFb = gl.createFramebuffer();
  gl.bindRenderbuffer(gl.RENDERBUFFER, plain);
  gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, S, S);
  gl.bindFramebuffer(gl.FRAMEBUFFER, plainFb);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, plain);
  const buf = new Uint8Array(S * S * 4);
  const out = {};
  for (const n of counts) {
    gl.getError();
    const rb = gl.createRenderbuffer(), fb = gl.createFramebuffer();
    gl.bindRenderbuffer(gl.RENDERBUFFER, rb);
    gl.renderbufferStorageMultisample(gl.RENDERBUFFER, n, gl.RGBA8, S, S);
    const storage = gl.getError();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, rb);
    const status = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
    const read = gl.getRenderbufferParameter(gl.RENDERBUFFER, 0x8CAB);
    let levels = null, full = 0;
    if (status === gl.FRAMEBUFFER_COMPLETE) {
      gl.viewport(0, 0, S, S);
      gl.disable(gl.BLEND);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(prog);
      gl.drawArrays(gl.TRIANGLES, 0, tri.length / 2);
      gl.bindFramebuffer(gl.READ_FRAMEBUFFER, fb);
      gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, plainFb);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.blitFramebuffer(0, 0, S, S, 0, 0, S, S, gl.COLOR_BUFFER_BIT, gl.NEAREST);
      gl.bindFramebuffer(gl.READ_FRAMEBUFFER, plainFb);
      gl.readPixels(0, 0, S, S, gl.RGBA, gl.UNSIGNED_BYTE, buf);
      const seen = new Set();
      for (let i = 3; i < buf.length; i += 4) { seen.add(buf[i]); if (buf[i] === 255) full++; }
      levels = Array.from(seen).sort((x, y) => x - y);
    }
    out[n] = {levels, full, status, storage_error: storage, rb_samples: read, error: gl.getError()};
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.deleteFramebuffer(fb);
    gl.deleteRenderbuffer(rb);
  }
  return {max_samples: gl.getParameter(gl.MAX_SAMPLES), cells: out};
}"""


def allocated(declared_count, host_counts):
    """The count the host holds for a renderbuffer whose declared count is ``declared_count``: the smallest count the host does that is at least it, else the greatest it does; a declared 0 or 1, or a host that
    does nothing above 1, is a plain renderbuffer (0). The text of the engine's ``StealthPhysicalRenderbufferSamples``, as a function of the host's list."""
    if declared_count <= 1:
        return 0
    at_least = min([h for h in host_counts if h >= declared_count], default=0)
    physical = at_least or max(host_counts, default=0)
    return physical if physical >= 2 else 0


def levels_of(count):
    """The levels of coverage an edge reads on a target that carries ``count`` samples (0: plain)."""
    return count + 1 if count >= 2 else 2


def _session(firefox_binary, prefs, js, arg=None):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, humanize=False, headless=True, extra_prefs=dict(prefs)) as browser:
        page = browser.new_page()
        page.goto("about:blank")
        return page.evaluate(js) if arg is None else page.evaluate(js, arg)


def test_the_allocated_count_is_the_smallest_the_host_does_that_is_at_least_the_declared_one():
    """The model of the verdict, on made-up hosts, from the engine's rule: no browser."""
    assert [allocated(c, [8, 4, 2, 1]) for c in (0, 1, 2, 4, 8)] == [0, 0, 2, 4, 8]
    assert [allocated(c, [4]) for c in (1, 2, 4, 8, 16)] == [0, 4, 4, 4, 4]
    assert [allocated(c, [8, 4]) for c in (2, 3, 4, 16)] == [4, 4, 4, 8]
    assert allocated(16, [32, 8]) == 32 and allocated(2, []) == 0 and allocated(4, [1]) == 0
    assert [levels_of(c) for c in (0, 2, 4, 8, 16)] == [2, 3, 5, 9, 17]


@pytest.fixture(scope="module")
def host(firefox_binary):
    """The host's own counts for RGBA8 (a session that declares no ``MAX_SAMPLES``), and the levels its greatest count gives."""
    prefs = sc.declared(SEED, None)
    listed = _session(firefox_binary, prefs, HOST_JS)
    assert "list" in listed and listed["list"] is not None and listed["error"] == 0, "a session with no MAX_SAMPLES declared could not read the host's list: %r" % listed
    counts = sorted(set(listed["list"]), reverse=True)
    greatest = max(counts, default=0)
    control = _session(firefox_binary, prefs, LEVELS_JS, [greatest]) if greatest >= 2 else None
    assert control is None or "error" not in control, "the page could not draw on the host: %r" % control
    return {"list": listed["list"], "counts": counts, "greatest": greatest, "control": control}


def test_the_levels_of_an_edge_are_readable_on_this_host_in_its_greatest_count(host):
    """The control of every cell below: where the host does a count above 1, an edge drawn into that count reads exactly that count plus one levels, in the alpha, noise or not."""
    if host["greatest"] < 2:
        assert host["control"] is None, "the host lists %r and a control ran" % host["list"]
        pytest.fail("this host lists no multisample count above 1 for RGBA8 (%r): no edge can carry more than 2 levels here, so the cells below read 2 levels everywhere and prove nothing about the allocation; "
                    "the lab needs a host that does multisample (a Mesa llvmpipe, a Direct3D adapter), and the verdict cannot be given on this one" % (host["list"],))
    cell = host["control"]["cells"][str(host["greatest"])]
    assert cell["status"] == "COMPLETE" and cell["levels"], "the host's greatest count %d could not be drawn into: %r" % (host["greatest"], cell)
    assert len(cell["levels"]) == levels_of(host["greatest"]), (
        "an edge drawn into the host's greatest count (%d samples, the host lists %r) reads %d levels of alpha %r, not %d: the levels are not readable here, "
        "and no cell below can be judged" % (host["greatest"], host["list"], len(cell["levels"]), cell["levels"], levels_of(host["greatest"])))


@pytest.fixture(scope="module", params=sc.DECLARED_MAX, ids=lambda m: "max_samples_%d" % m)
def declared_run(request, firefox_binary):
    maximum = request.param
    asked = [n for n in ASKED if n <= maximum]
    prefs = sc.declared(SEED, maximum)
    read = _session(firefox_binary, prefs, LEVELS_JS, [0] + asked)
    return {"max": maximum, "asked": asked, "read": read}


def test_the_levels_an_edge_has_follow_the_count_the_host_allocates(host, declared_run):
    maximum, read = declared_run["max"], declared_run["read"]
    assert "error" not in read, "the page could not draw: %r" % read
    cells = read["cells"]
    assert read["max_samples"] == maximum, (
        "MAX_SAMPLES declared as %d reads %r: the declaration is not what the page reads, so the cells below say nothing about it" % (maximum, read["max_samples"]))
    # the control of the launch: a plain renderbuffer has no level between the two
    plain = cells["0"]
    assert plain["status"] == "COMPLETE" and plain["levels"] == [0, 255], (
        "a renderbuffer of 0 samples must read exactly the levels 0 and 255 (the scene has hard edges there): %r" % plain)
    rows, wrong = [], []
    for n in declared_run["asked"]:
        declared_count = sc.nearest(maximum, n)
        count = allocated(declared_count, host["counts"])
        want = levels_of(count)
        cell = cells[str(n)]
        got = len(cell["levels"]) if cell["levels"] else None
        same = want == levels_of(declared_count if declared_count >= 2 else 0)
        rows.append("n=%d: declared %d, allocated %d: %s: want %d levels, read %r (%s; alpha %r)"
                    % (n, declared_count, count, "as retail" if same else "the host's count", want, got, cell["status"], cell["levels"]))
        if cell["status"] != "COMPLETE" or got != want or cell["storage_error"] != 0 or cell["rb_samples"] != declared_count:
            wrong.append("n=%d: %s; storage error %r, RENDERBUFFER_SAMPLES %r (declared %d)" % (n, rows[-1], cell["storage_error"], cell["rb_samples"], declared_count))
    assert not wrong, (
        "MAX_SAMPLES %d declared on a host that does %r: %d cell(s) are not as the allocation promises (the declared count where the host does it, the host's count plus one levels where it does not):\n%s\n"
        "all cells:\n%s" % (maximum, host["counts"], len(wrong), "\n".join(wrong), "\n".join(rows)))

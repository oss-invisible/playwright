"""A WebGL float division is computed as a * (1 / b), the reciprocal rounded to float32 first.

The Direct3D 11.3 functional specification (3.1.3.2, floating point rules) lets a divide be implemented as x*(1.0f/y)
and the GPU of a retail Windows computes it that way. Mesa's llvmpipe, which the engine draws with on Linux, divided:
the quotient rounded once. The two results differ in the last bit for a large share of operand pairs, so a page that
reads a quotient back with floatBitsToUint sees a different number on the same shader.

One WebGL2 context. The page writes the bits of a[i] / b[i], with a and b in uniform arrays so that nothing is folded at
compile time, two ways: a fragment shader that renders one pixel per pair into an RGBA32UI target, and a vertex shader
whose output is captured by transform feedback. The expected value is float32(a * float32(1 / b)), computed here. Most
pairs are chosen so that it differs from float32(a / b); the others are pairs where both forms agree, so a wrong
shader setup cannot pass for the old behaviour.

Linux only: on Windows the shaders run on the host's Direct3D 11, which this repository does not build.
"""
from __future__ import annotations

import random
import struct
import sys

import pytest

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not sys.platform.startswith("linux"),
                       reason="the shaders of a Windows engine run on the host's Direct3D 11; llvmpipe is the Linux path"),
]

#: Pairs where the two forms differ, and pairs where they agree.
DIFFERENT, SAME = 48, 16

PAGE = r"""(plan) => {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return { error: 'no webgl2' };
  const n = plan.a.length;
  function program(vsSrc, fsSrc, varyings) {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, vsSrc], [gl.FRAGMENT_SHADER, fsSrc]]) {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) return { error: 'shader: ' + gl.getShaderInfoLog(s) };
      gl.attachShader(p, s);
    }
    if (varyings) gl.transformFeedbackVaryings(p, varyings, gl.INTERLEAVED_ATTRIBS);
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) return { error: 'link: ' + gl.getProgramInfoLog(p) };
    gl.useProgram(p);
    gl.uniform1fv(gl.getUniformLocation(p, 'a'), plan.a);
    gl.uniform1fv(gl.getUniformLocation(p, 'b'), plan.b);
    return { p };
  }
  const head = '#version 300 es\nprecision highp float;\nprecision highp int;\n';
  const arrays = 'uniform float a[' + n + '];\nuniform float b[' + n + '];\n';
  const out = {};

  // fragment: one pixel per pair into RGBA32UI
  const fragment = program(
    head + 'void main(){vec2 p=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));gl_Position=vec4(p*2.-1.,0.,1.);}',
    head + arrays + 'out uvec4 o;\nvoid main(){ int i = int(gl_FragCoord.x); o = uvec4(floatBitsToUint(a[i] / b[i]), 0u, 0u, 0u); }');
  if (fragment.error) return fragment;
  const rb = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, rb);
  gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA32UI, n, 1);
  const fb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, rb);
  if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) return { error: 'RGBA32UI target incomplete' };
  gl.viewport(0, 0, n, 1);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  const px = new Uint32Array(n * 4);
  gl.readPixels(0, 0, n, 1, gl.RGBA_INTEGER, gl.UNSIGNED_INT, px);
  out.fragment = Array.from({ length: n }, (_, i) => px[i * 4]);

  // vertex: one point per pair, captured by transform feedback
  const vertex = program(
    head + arrays + 'flat out uint o;\nvoid main(){ o = floatBitsToUint(a[gl_VertexID] / b[gl_VertexID]); gl_Position = vec4(0.); }',
    head + 'out vec4 c;\nvoid main(){ c = vec4(0.); }', ['o']);
  if (vertex.error) return vertex;
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  const buf = gl.createBuffer(); gl.bindBuffer(gl.TRANSFORM_FEEDBACK_BUFFER, buf);
  gl.bufferData(gl.TRANSFORM_FEEDBACK_BUFFER, n * 4, gl.STATIC_READ);
  gl.bindBufferBase(gl.TRANSFORM_FEEDBACK_BUFFER, 0, buf);
  gl.enable(gl.RASTERIZER_DISCARD);
  gl.beginTransformFeedback(gl.POINTS);
  gl.drawArrays(gl.POINTS, 0, n);
  gl.endTransformFeedback();
  gl.disable(gl.RASTERIZER_DISCARD);
  const bits = new Uint32Array(n);
  gl.getBufferSubData(gl.TRANSFORM_FEEDBACK_BUFFER, 0, bits);
  out.vertex = Array.from(bits);

  const e = gl.getError();
  return e ? { error: 'GL error 0x' + e.toString(16) } : out;
}"""


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


def _bits(x: float) -> int:
    return struct.unpack("<I", struct.pack("<f", x))[0]


def quotient(a: float, b: float) -> float:
    """float32(a / b): the quotient rounded once. a and b are float32 values."""
    return _f32(a / b)


def through_reciprocal(a: float, b: float) -> float:
    """float32(a * float32(1 / b)): the divide as the specification allows it."""
    return _f32(a * _f32(1.0 / b))


def build_pairs() -> list:
    """DIFFERENT pairs where the two forms differ and SAME pairs where they agree, in a fixed order."""
    rng = random.Random(1)
    differ, agree = [], []
    while len(differ) < DIFFERENT or len(agree) < SAME:
        a, b = _f32(rng.uniform(1.0, 64.0)), _f32(rng.uniform(1.0, 64.0))
        side, wanted = (differ, DIFFERENT) if quotient(a, b) != through_reciprocal(a, b) else (agree, SAME)
        if len(side) < wanted:
            side.append((a, b))
    return differ + agree


def problems(pairs: list, bits: list) -> list:
    found = []
    for i, ((a, b), got) in enumerate(zip(pairs, bits)):
        want = _bits(through_reciprocal(a, b))
        if got != want:
            note = " (the quotient rounded once)" if got == _bits(quotient(a, b)) else ""
            found.append(f"pair {i}: {a!r} / {b!r} read 0x{got:08x}{note}, a * (1 / b) is 0x{want:08x}")
    return found


def test_a_division_is_a_times_the_reciprocal(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    pairs = build_pairs()
    assert sum(quotient(a, b) != through_reciprocal(a, b) for a, b in pairs) == DIFFERENT
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto("about:blank")
        got = page.evaluate(PAGE, {"a": [a for a, _ in pairs], "b": [b for _, b in pairs]})
    assert "error" not in got, got.get("error")
    failed = {stage: problems(pairs, got[stage]) for stage in ("fragment", "vertex")}
    assert not any(failed.values()), "a division is not a * (1 / b):\n" + "\n".join(
        f"- {stage}: {len(found)} of {len(pairs)} wrong, first:\n    " + "\n    ".join(found[:4])
        for stage, found in failed.items() if found)

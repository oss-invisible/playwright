"""A limit a page reads from a WebGL context is a limit the context refuses calls with.

The engine declares the numbers of the GPU (``getParameter``). A driver with more than the declared number
(Mesa llvmpipe on Linux: 192 texture units against 32, 4096 uniform vectors against 4095) would still take
the call over the limit, and a page reads that in one line: ``activeTexture(TEXTURE0 + max)`` returns no
error where every Windows PC returns ``INVALID_VALUE``. On ``firefox-78`` the declared numbers are the ones
the context enforces: the call at the limit passes, the call one past it fails with the retail's error code or the retail's
text (read on Firefox 159 retail, the numbers being the declared ones), and
the ``gl_Max*`` built-ins of a shader carry the same numbers (``StealthWebGLParams.cpp``,
``StealthDeclareContextLimits``).

The first test declares numbers lower than any host has, so it tells the two engines apart on every
runner: an engine before ``firefox-78`` accepts the calls past the limit, which the test asserts there.
The second keeps the session's own GPU and probes every limit AT the number the page reads: a driver with
less than the declared number would show here, and the known ones are listed.

The test reads the engine through ``extra_prefs`` (applied last by the core), RFP stays off.
"""
from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.e2e

SEED = 4246

INVALID_VALUE = 1281
OUT_OF_MEMORY = 1285

#: pname -> the number the first test declares. Each is lower than what llvmpipe and ANGLE on WARP give, but the
#: two transform feedback ones: those are every Direct3D 11 GPU's, and ANGLE's linker words the refusal itself.
LIMITS = {
    "MAX_TEXTURE_SIZE": (3379, 8192),
    "MAX_CUBE_MAP_TEXTURE_SIZE": (34076, 4096),
    "MAX_RENDERBUFFER_SIZE": (34024, 8192),
    "MAX_3D_TEXTURE_SIZE": (32883, 1024),
    "MAX_ARRAY_TEXTURE_LAYERS": (35071, 1024),
    "MAX_COMBINED_TEXTURE_IMAGE_UNITS": (35661, 24),
    "MAX_TEXTURE_IMAGE_UNITS": (34930, 12),
    "MAX_VERTEX_TEXTURE_IMAGE_UNITS": (35660, 8),
    "MAX_VERTEX_ATTRIBS": (34921, 16),
    "MAX_VERTEX_UNIFORM_VECTORS": (36347, 600),
    "MAX_VARYING_VECTORS": (36348, 16),
    "MAX_FRAGMENT_UNIFORM_VECTORS": (36349, 300),
    "MAX_VERTEX_OUTPUT_COMPONENTS": (37154, 64),
    "MAX_FRAGMENT_INPUT_COMPONENTS": (37157, 64),
    "MAX_DRAW_BUFFERS": (34852, 4),
    "MAX_COLOR_ATTACHMENTS": (36063, 4),
    "MAX_UNIFORM_BUFFER_BINDINGS": (35375, 20),
    "UNIFORM_BUFFER_OFFSET_ALIGNMENT": (35380, 512),
    "MAX_VERTEX_UNIFORM_BLOCKS": (35371, 10),
    "MAX_FRAGMENT_UNIFORM_BLOCKS": (35373, 10),
    "MIN_PROGRAM_TEXEL_OFFSET": (35076, -6),
    "MAX_PROGRAM_TEXEL_OFFSET": (35077, 5),
    "MAX_TRANSFORM_FEEDBACK_INTERLEAVED_COMPONENTS": (35978, 120),
    "MAX_TRANSFORM_FEEDBACK_SEPARATE_COMPONENTS": (35968, 4),
}

PERSONA = "renderer=%s\nvendor=%s\nint_params=%s" % (
    "ANGLE (AMD, Radeon HD 5850 Direct3D11 vs_5_0 ps_5_0, D3D11-27.20.1020.2002)",
    "Google Inc. (AMD)",
    ",".join("%d|%d" % pair for pair in LIMITS.values()),
)

#: Every limit is probed at the number ``getParameter`` gives (``at``) and one past it (``past``). A probe is
#: ``[at_ok, past]``: ``past`` is the GL error of a call, or ``false`` when a shader or a program was refused.
PROBE_JS = """() => {
  const gl = document.createElement("canvas").getContext("webgl2");
  if (!gl) return null;
  const names = %s;
  const L = {};
  for (const n of names) L[n] = gl.getParameter(gl[n]);
  const err = f => { gl.getError(); f(); return gl.getError(); };
  const probes = {};
  const call = (name, at, past) => { probes[name] = {at: err(at), past: err(past)}; };

  const tex = (target, f) => { const t = gl.createTexture(); gl.bindTexture(target, t); f(); };
  const rgba = [gl.RGBA, gl.UNSIGNED_BYTE, null];
  const image2d = w => () => tex(gl.TEXTURE_2D, () => gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, 1, 0, ...rgba));
  call("texture_size", image2d(L.MAX_TEXTURE_SIZE), image2d(L.MAX_TEXTURE_SIZE + 1));
  const top = Math.floor(Math.log2(L.MAX_CUBE_MAP_TEXTURE_SIZE));
  const face = level => () => tex(gl.TEXTURE_CUBE_MAP, () =>
    gl.texImage2D(gl.TEXTURE_CUBE_MAP_POSITIVE_X, level, gl.RGBA, 1, 1, 0, ...rgba));
  call("cube_map_size", face(top), face(top + 1));
  const storage = w => () => { gl.bindRenderbuffer(gl.RENDERBUFFER, gl.createRenderbuffer());
                               gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA4, w, 1); };
  call("renderbuffer_size", storage(L.MAX_RENDERBUFFER_SIZE), storage(L.MAX_RENDERBUFFER_SIZE + 1));
  const image3d = (target, w, d) => () => tex(target, () => gl.texImage3D(target, 0, gl.RGBA, w, 1, d, 0, ...rgba));
  call("texture_3d_size", image3d(gl.TEXTURE_3D, L.MAX_3D_TEXTURE_SIZE, 1),
       image3d(gl.TEXTURE_3D, L.MAX_3D_TEXTURE_SIZE + 1, 1));
  call("array_layers", image3d(gl.TEXTURE_2D_ARRAY, 1, L.MAX_ARRAY_TEXTURE_LAYERS),
       image3d(gl.TEXTURE_2D_ARRAY, 1, L.MAX_ARRAY_TEXTURE_LAYERS + 1));
  const units = L.MAX_COMBINED_TEXTURE_IMAGE_UNITS;
  call("texture_units", () => gl.activeTexture(gl.TEXTURE0 + units - 1), () => gl.activeTexture(gl.TEXTURE0 + units));
  gl.activeTexture(gl.TEXTURE0);
  call("vertex_attribs", () => gl.enableVertexAttribArray(L.MAX_VERTEX_ATTRIBS - 1),
       () => gl.enableVertexAttribArray(L.MAX_VERTEX_ATTRIBS));
  gl.bindFramebuffer(gl.FRAMEBUFFER, gl.createFramebuffer());
  const none = n => new Array(n).fill(gl.NONE);
  call("draw_buffers", () => gl.drawBuffers(none(L.MAX_DRAW_BUFFERS)),
       () => gl.drawBuffers(none(L.MAX_DRAW_BUFFERS + 1)));
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.UNIFORM_BUFFER, buffer);
  gl.bufferData(gl.UNIFORM_BUFFER, 4096, gl.STATIC_DRAW);
  const bindings = L.MAX_UNIFORM_BUFFER_BINDINGS;
  call("uniform_bindings", () => gl.bindBufferBase(gl.UNIFORM_BUFFER, bindings - 1, buffer),
       () => gl.bindBufferBase(gl.UNIFORM_BUFFER, bindings, buffer));
  const align = L.UNIFORM_BUFFER_OFFSET_ALIGNMENT;
  call("uniform_alignment", () => gl.bindBufferRange(gl.UNIFORM_BUFFER, 0, buffer, align, 16),
       () => gl.bindBufferRange(gl.UNIFORM_BUFFER, 0, buffer, align / 2, 16));

  const head = "#version 300 es\\nprecision highp float;\\nprecision highp sampler2D;\\n";
  const plainV = "void main() { gl_Position = vec4(0); }";
  const plainF = "out vec4 o; void main() { o = vec4(1); }";
  let log = "";
  const link = (vs, fs, varyings, mode) => {
    const p = gl.createProgram();
    for (const [type, body] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, head + body);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) { log = gl.getShaderInfoLog(s); return false; }
      gl.attachShader(p, s);
    }
    if (varyings) gl.transformFeedbackVaryings(p, varyings, mode);
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) { log = gl.getProgramInfoLog(p); return false; }
    return true;
  };
  const build = (name, make, at) => {
    log = "";
    const atOk = make(at);
    const atLog = log;
    log = "";
    probes[name] = {at: atOk, past: make(at + 1), at_log: atLog, past_log: log};
  };
  const vsUniforms = n => `uniform vec4 u[${n}]; void main() { gl_Position = u[gl_VertexID]; }`;
  const fsUniforms = n => `uniform vec4 u[${n}]; out vec4 o; void main() { o = u[int(gl_FragCoord.x)]; }`;
  build("vertex_uniforms", n => link(vsUniforms(n), plainF), L.MAX_VERTEX_UNIFORM_VECTORS);
  build("fragment_uniforms", n => link(plainV, fsUniforms(n)), L.MAX_FRAGMENT_UNIFORM_VECTORS);
  build("varyings", n => link(
    `out vec4 v[${n}]; void main() { for (int i = 0; i < ${n}; i++) v[i] = vec4(i); gl_Position = vec4(0); }`,
    `in vec4 v[${n}]; out vec4 o; void main() { o = vec4(0); for (int i = 0; i < ${n}; i++) o += v[i]; }`),
    L.MAX_VARYING_VECTORS);
  const sum = n => Array.from({length: n}, (_, i) => `texture(t[${i}], vec2(0))`).join(" + ");
  build("fragment_samplers", n => link(plainV,
    `uniform sampler2D t[${n}]; out vec4 o; void main() { o = ${sum(n)}; }`), L.MAX_TEXTURE_IMAGE_UNITS);
  build("vertex_samplers", n => link(
    `uniform sampler2D t[${n}]; void main() { gl_Position = ${sum(n)}; }`, plainF),
    L.MAX_VERTEX_TEXTURE_IMAGE_UNITS);
  const blocks = n => Array.from({length: n}, (_, i) => `uniform B${i} { vec4 b${i}; };`).join("");
  const used = n => Array.from({length: n}, (_, i) => `b${i}`).join(" + ");
  build("vertex_blocks", n => link(`${blocks(n)} void main() { gl_Position = ${used(n)}; }`, plainF),
    L.MAX_VERTEX_UNIFORM_BLOCKS);
  build("fragment_blocks", n => link(plainV, `${blocks(n)} out vec4 o; void main() { o = ${used(n)}; }`),
    L.MAX_FRAGMENT_UNIFORM_BLOCKS);
  const offset = k => link(plainV,
    `uniform sampler2D t; out vec4 o; void main() { o = textureOffset(t, vec2(0), ivec2(${k}, 0)); }`);
  build("max_texel_offset", offset, L.MAX_PROGRAM_TEXEL_OFFSET);
  build("min_texel_offset", k => offset(-k), -L.MIN_PROGRAM_TEXEL_OFFSET);
  const captured = (n, mode) => link(
    Array.from({length: n}, (_, i) => `out vec4 c${i};`).join("") +
    `void main() { ${Array.from({length: n}, (_, i) => `c${i} = vec4(1);`).join("")} gl_Position = vec4(0); }`,
    plainF, Array.from({length: n}, (_, i) => `c${i}`), mode);
  build("feedback_interleaved", n => captured(n, gl.INTERLEAVED_ATTRIBS),
    L.MAX_TRANSFORM_FEEDBACK_INTERLEAVED_COMPONENTS / 4);
  log = "";
  const separate = size => link(
    `out ${size} c; void main() { c = ${size}(1); gl_Position = vec4(0); }`, plainF, ["c"], gl.SEPARATE_ATTRIBS);
  const atOk = separate("vec4");
  log = "";
  probes.feedback_separate = {at: atOk, past: separate("mat2x3"), past_log: log};

  const builtins = {
    gl_MaxVertexAttribs: L.MAX_VERTEX_ATTRIBS,
    gl_MaxVertexUniformVectors: L.MAX_VERTEX_UNIFORM_VECTORS,
    gl_MaxFragmentUniformVectors: L.MAX_FRAGMENT_UNIFORM_VECTORS,
    gl_MaxVertexTextureImageUnits: L.MAX_VERTEX_TEXTURE_IMAGE_UNITS,
    gl_MaxCombinedTextureImageUnits: L.MAX_COMBINED_TEXTURE_IMAGE_UNITS,
    gl_MaxTextureImageUnits: L.MAX_TEXTURE_IMAGE_UNITS,
    gl_MaxVertexOutputVectors: L.MAX_VERTEX_OUTPUT_COMPONENTS / 4,
    gl_MaxFragmentInputVectors: L.MAX_FRAGMENT_INPUT_COMPONENTS / 4,
    gl_MaxDrawBuffers: L.MAX_DRAW_BUFFERS,
    gl_MinProgramTexelOffset: L.MIN_PROGRAM_TEXEL_OFFSET,
    gl_MaxProgramTexelOffset: L.MAX_PROGRAM_TEXEL_OFFSET,
  };
  const shader = {};
  for (const [name, value] of Object.entries(builtins)) {
    // An array of size -1 does not compile: the shader carries the number or it is refused.
    shader[name] = link(plainV,
      `const int same = ${name} == ${value} ? 1 : -1; out vec4 o; void main() { float a[same]; o = vec4(0); }`);
  }
  return {limits: L, probes, shader};
}""" % ("[%s]" % ",".join('"%s"' % name for name in LIMITS))


#: What Firefox 159 retail answers to each program one past a limit (its own numbers there, the declared here).
_BLOCKS = "ERROR: 0:4: '' : uniform block count greater than per stage maximum uniform blocks"
_OFFSET = "ERROR: 0:4: '%d' : Texture offset value out of valid range"
_SAMPLERS = "%s shader texture image units count exceeds MAX_%sTEXTURE_IMAGE_UNITS(%d)"
RETAIL_LOGS = {
    "vertex_uniforms": "ERROR: too many uniforms",
    "fragment_uniforms": "ERROR: too many uniforms",
    "varyings": "Statically used varyings do not fit within packing limits. "
                "(see GLSL ES Specification 1.0.17, p111)",
    "fragment_samplers": _SAMPLERS % ("FRAGMENT", "", 12),
    "vertex_samplers": _SAMPLERS % ("VERTEX", "VERTEX_", 8),
    "vertex_blocks": _BLOCKS,
    "fragment_blocks": _BLOCKS,
    "max_texel_offset": _OFFSET % 6,
    "min_texel_offset": _OFFSET % -7,
}

#: The same for transform feedback, ANGLE's linker's own words. Linux links with Mesa, which words it its own
#: way: a difference a page reads there, and the test fails when it goes.
RETAIL_LINKER_LOGS = {
    "feedback_interleaved": "Transform feedback varying total components (124) exceed the maximum "
                            "interleaved components (120).",
    "feedback_separate": "Transform feedback varying webgl_b4a0c1ca0ea7ec32 components (6) exceed the maximum "
                         "separate components (4).",
}


def _read(firefox_binary, prefs):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True,
                             extra_prefs=dict(prefs)) as browser:
        page = browser.new_page()
        page.goto("about:blank")
        got = page.evaluate(PROBE_JS)
    assert got is not None, "no webgl2 context at all"
    return got


#: Where the driver has less than the session declares. llvmpipe captures 64 interleaved components against
#: the 120 of the declared GPU. A new name here is a new difference a page reads.
KNOWN_SHORT = {"linux": ["feedback_interleaved"]}

#: The session's own GPU declares 16384 for cube maps. On llvmpipe the upload of level 14, or 13, of a cube map
#: whose base was never uploaded comes back OUT_OF_MEMORY (F237): Mesa's st_cb_texture.c guess_base_level_size
#: takes a base of 1 << level and allocates the whole mipmap chain, which at 13 is already past llvmpipe's 2 GiB
#: LP_MAX_TEXTURE_SIZE. An open defect, red also the day it is gone.
KNOWN_SHORT_AT_THE_SESSION_LIMITS = {"linux": ["cube_map_size", "feedback_interleaved"]}


def _passed_at_the_limit(probe):
    at = probe["at"]
    return at is True or (type(at) is int and at == 0)


def test_the_declared_webgl_limits_are_the_ones_the_context_enforces(firefox_binary, engine_reaches):
    got = _read(firefox_binary, {"zoom.stealth.webgl.persona": PERSONA})
    assert got["limits"] == {name: value for name, (_, value) in LIMITS.items()}
    probes = got["probes"]
    short = KNOWN_SHORT.get(sys.platform, [])
    refused_at = sorted(name for name, p in probes.items() if not _passed_at_the_limit(p))
    calls = {name: p["past"] for name, p in probes.items() if type(p["past"]) is int}
    if not engine_reaches("firefox-78"):
        assert refused_at in ([], short), "refused at the declared limit"
        # The engines before it take the calls past what they declare: the difference a page reads.
        assert calls["texture_size"] == calls["renderbuffer_size"] == calls["texture_units"] == 0
        assert probes["fragment_samplers"]["past"] is True
        return
    assert refused_at == short, "refused at the declared limit"
    assert calls == {name: INVALID_VALUE for name in calls}, "not the retail's answer past the declared limit"
    refused = {name: p["past_log"].strip() for name, p in probes.items() if p["past"] is False and name in RETAIL_LOGS}
    assert refused == RETAIL_LOGS, "accepted past the declared limit, or refused with another text than the retail's"
    linker = {name: probes[name]["past_log"].strip() for name in RETAIL_LINKER_LOGS}
    assert [probes[name]["past"] for name in RETAIL_LINKER_LOGS] == [False, False], "linked past the declared limit"
    if sys.platform == "linux":
        assert [name for name, log in linker.items() if log == RETAIL_LINKER_LOGS[name]] == []
    else:
        assert linker == RETAIL_LINKER_LOGS
    assert [name for name, carried in got["shader"].items() if not carried] == []


def test_the_session_s_own_gpu_takes_every_call_at_the_limits_it_declares(firefox_binary, engine_reaches):
    got = _read(firefox_binary, {})
    short = sorted(name for name, p in got["probes"].items() if not _passed_at_the_limit(p))
    known = KNOWN_SHORT_AT_THE_SESSION_LIMITS.get(sys.platform, [])
    if sys.platform == "linux" and "cube_map_size" in short:
        assert got["probes"]["cube_map_size"]["at"] == OUT_OF_MEMORY, "not the error of F237"
    if engine_reaches("firefox-78"):
        assert short == known
    else:
        assert short == [] or short == known

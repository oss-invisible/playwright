"""The browsers that test 3 of tests/test_software_compositing_is_declared_e2e.py launches on Windows to read the host keys of the probe
(tests/_page_bytes.py, HOST_KEYS): stock Firefox 159.0 and our engine, in the same job, on the same local page, one browser at a time.

* `stock_launch`: stock Firefox 159.0 driven by Marionette alone (tests/_retail_reference.py), headed, with the pref `webgl.force-enabled` true in its profile: on
  the virtual machine of a runner stock blocklists WebGL and, without the pref, gives no WebGL byte at all; and with `gfx.font_rendering.fallback.async` false, so
  that the text it draws is the settled state of the fallback of the fonts (see RETAIL_PREFS). It evaluates tests/page_bytes_probe.js on the page.
* `stock_launches`: one launch whose result is thrown away (the first browser of a runner draws text with a cold cache of the system fonts), then the launches
  that count.
* `ours_launch`: our engine with the persona of the e2e (LAUNCH), the same probe, and `extra_prefs` when the arm needs them: the projection of the engine
  off (`OURS_RAW_PREFS`) is the arm that gives the bytes the engine would project.
* `ours_and_projections`: our engine as the e2e launches it; it evaluates the probe, then in the same browser draws given RGBA bytes as a NEAREST texture of a
  webgl or webgl2 canvas and reads them back (`PROJECT_JS`): this is the projection of the engine applied to those bytes.
"""
from __future__ import annotations

import contextlib
import json
from typing import Any, Dict, List, Optional, Tuple

import _page_bytes as pb
import _retail_reference as rr

#: Added to the profile of every launch of stock Firefox of this test (no other profile of stock has them).
#: `gfx.font_rendering.fallback.async` false: stock 159 has it true (modules/libpref/init/StaticPrefList.yaml). In a content process a fallback search over a family whose cmap is not
#: loaded yet skips it and starts the loading of the cmaps (gfx/thebes/gfxTextRun.cpp:3115-3118, gfx/thebes/gfxPlatformFontList.cpp:1487-1490); the parent loads one family per idle
#: slice (LoadCmapsRunnable, gfxPlatformFontList.cpp:1580-1650) and at the end NotifyUpdatedFonts (dom/ipc/ContentParent.cpp:5261) rebuilds the list and the text reflows: a read just
#: after the load can fall before that end, and two launches of stock then give other bytes. Our engine under bundle-only never defers (MayDeferCmapLoading is false:
#: StealthMayDeferCmapLoadingCore = pref && !bundleOnly, fingerprint/fonts/font-list of the series), so its reads are the search without the deferral. With the pref false stock does the
#: same search without the deferral (the same SearchAllFontsForChar, over a family that is initialized): the state the deferring branch reaches after the update.
RETAIL_PREFS = {"webgl.force-enabled": True, "gfx.font_rendering.fallback.async": False}
#: Our engine with the projection of the seed off: its WebGL bytes are what it draws, before the projection.
OURS_RAW_PREFS = {"zoom.stealth.canvas.substitute_pixels": False}

#: In the page: the bytes of a readPixels are put in a texture of the same size, drawn on a quad that covers the viewport (nearest filter, texel centres), and read
#: back; hashBytes and b64 are those of tests/page_bytes_probe.js, and the result has the form of its `put`.
PROJECT_JS = """
async ({kind, b64: encoded, w, h}) => {
  function hashBytes(u8) {   // cyrb53 over bytes: no crypto.subtle (it needs a secure context)
    let h1 = 0xdeadbeef ^ u8.length, h2 = 0x41c6ce57 ^ u8.length;
    for (let i = 0; i < u8.length; i++) { const ch = u8[i]; h1 = Math.imul(h1 ^ ch, 2654435761); h2 = Math.imul(h2 ^ ch, 1597334677); }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16);
  }
  function b64(u8) {
    let s = "";
    for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
    return btoa(s);
  }
  try {
    const bin = atob(encoded);
    const data = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) data[i] = bin.charCodeAt(i);
    if (data.length !== w * h * 4) return { error: "the bytes are " + data.length + ", " + w + "x" + h + " RGBA is " + (w * h * 4) };
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    const gl = c.getContext(kind, { preserveDrawingBuffer: true, antialias: false });
    if (!gl) return { error: "no " + kind + " context" };
    gl.disable(gl.DITHER); gl.disable(gl.BLEND); gl.viewport(0, 0, w, h);
    const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, data);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const mk = (type, src) => {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("shader: " + gl.getShaderInfoLog(s));
      return s;
    };
    const pr = gl.createProgram();
    gl.attachShader(pr, mk(gl.VERTEX_SHADER, "attribute vec2 p; varying vec2 uv; void main(){ uv=p*0.5+0.5; gl_Position=vec4(p,0.,1.); }"));
    gl.attachShader(pr, mk(gl.FRAGMENT_SHADER, "precision highp float; varying vec2 uv; uniform sampler2D t; void main(){ gl_FragColor=texture2D(t, uv); }"));
    gl.bindAttribLocation(pr, 0, "p");
    gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error("link: " + gl.getProgramInfoLog(pr));
    gl.useProgram(pr);
    gl.uniform1i(gl.getUniformLocation(pr, "t"), 0);
    const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    const out = new Uint8Array(w * h * 4);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, out);
    return { h: hashBytes(out), n: out.length, w, bpp: 4, b64: b64(out) };
  } catch (e) {
    return { error: String((e && e.message) || e) };
  }
}
"""


@contextlib.contextmanager
def _profile_prefs(extra: Dict[str, Any]):
    """The prefs of the profile of stock Firefox with `extra` added, for the time the session writes its user.js (RetailSession.__enter__ reads the dict of the module)."""
    original = rr.PROFILE_PREFS
    rr.PROFILE_PREFS = dict(original, **extra)
    try:
        yield
    finally:
        rr.PROFILE_PREFS = original


def stock_launch(retail: str, probe: str, url: str) -> Dict[str, Any]:
    """The values of the probe (tests/page_bytes_probe.js) read by one launch of stock Firefox 159.0 on `url`."""
    session = rr.RetailSession(retail, 1.0)
    with _profile_prefs(RETAIL_PREFS):
        session.__enter__()
    try:
        session._marionette.sock.settimeout(900)       # the probe is one script that ends when its promise does
        rr.RetailDriver(session).goto(url)
        session.call("content", "WebDriver:SetTimeouts", {"script": 300000})
        value = session.call("content", "WebDriver:ExecuteScript",
                             {"script": "return (\n" + probe + "\n).then(v => JSON.stringify(v));", "args": []})["value"]
        return json.loads(value)
    finally:
        session.__exit__(None, None, None)


def stock_launches(retail: str, probe: str, url: str, count: int = pb.STOCK_LAUNCHES) -> List[Dict[str, Any]]:
    """The launches of stock Firefox that count (`count` of them), after one whose result is thrown away: the first browser of a runner draws text with a cold
    cache of the system fonts, and a launch that is read after it is at a warm cache."""
    stock_launch(retail, probe, url)
    return [stock_launch(retail, probe, url) for _ in range(count)]


def ours_launch(binary: str, probe: str, url: str, launch: Dict[str, Any], extra_prefs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The values of the probe read by one launch of our engine (`launch` is what the e2e gives InvisiblePlaywright), with `extra_prefs` when the arm has them."""
    from invisible_playwright import InvisiblePlaywright

    kwargs = dict(launch)
    if extra_prefs:
        kwargs["extra_prefs"] = extra_prefs
    with InvisiblePlaywright(binary_path=binary, **kwargs) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=60000)
        return page.evaluate(probe)


def bytes_to_project(key: str, value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The argument of PROJECT_JS for the bytes of `value` (the probe value of a key of HOST_WEBGL_PROJECTED_KEYS), or None when the probe did not keep them."""
    if not isinstance(value, dict) or "b64" not in value or not value.get("w") or not value.get("n") or value["n"] % (4 * value["w"]):
        return None
    return {"kind": "webgl" if key.startswith("gl1") else "webgl2", "b64": value["b64"], "w": value["w"], "h": value["n"] // (4 * value["w"])}


def ours_and_projections(binary: str, probe: str, url: str, launch: Dict[str, Any],
                         sources: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """(the values of the probe, {source: {key: the bytes of that source drawn as a texture and read back}}) of one launch of our engine, as the e2e launches it.
    `sources` are named probe launches (stock's first, our engine's without the projection); a key whose bytes the source does not hold is None."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=binary, **launch) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=60000)
        measured = page.evaluate(probe)
        projected: Dict[str, Dict[str, Any]] = {}
        for name, source in sources.items():
            projected[name] = {}
            for key in pb.HOST_WEBGL_PROJECTED_KEYS:
                argument = bytes_to_project(key, source.get(key))
                projected[name][key] = None if argument is None else page.evaluate(PROJECT_JS, argument)
    return measured, projected

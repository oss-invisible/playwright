"""F237, a one-off measurement: which cube map uploads without a base level come back GL_OUT_OF_MEMORY (1285) on the
Linux product. Prediction from Mesa 25.2.8 (llvmpipe, 2 GiB per resource): level 14 and 13 fail (a whole chain of
16384 or 8192 faces is allocated, the second 5632 bytes over), level 12 passes, level 14 after a 1x1 level 0 passes."""

from __future__ import annotations

from invisible_playwright import InvisiblePlaywright

JS = """() => {
  const gl = document.createElement("canvas").getContext("webgl2");
  const out = {declared: gl.getParameter(gl.MAX_CUBE_MAP_TEXTURE_SIZE),
               renderer: gl.getParameter(gl.RENDERER)};
  const up = level => { gl.texImage2D(gl.TEXTURE_CUBE_MAP_POSITIVE_X, level, gl.RGBA, 1, 1, 0, gl.RGBA,
                                      gl.UNSIGNED_BYTE, null); return gl.getError(); };
  for (const [name, levels] of [["14", [14]], ["13", [13]], ["12", [12]], ["0 then 14", [0, 14]]]) {
    gl.getError();
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_CUBE_MAP, t);
    out["level " + name] = levels.map(up).join(" ");
    gl.deleteTexture(t);
  }
  return out;
}"""

with InvisiblePlaywright(seed=4246, headless=True) as browser:
    page = browser.new_page()
    print(page.evaluate(JS), flush=True)

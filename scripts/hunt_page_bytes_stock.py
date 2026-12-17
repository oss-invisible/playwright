"""HUNT ONLY (branch hunt/page-bytes-stock-2025, never merged): what a page reads, retail Firefox 159.0 against the engine candidate, on ONE runner.

    python scripts/hunt_page_bytes_stock.py --engine EXE --retail EXE --retail-build build.json --candidate candidate.json --launches 2 --out DIR

The probe tests/page_bytes_probe.js is read by (a) the retail Firefox 159.0 (tests/_retail_reference.py: Marionette alone, headed, the profile of the retail
twins) and (b) the engine candidate (the wrapper, the launch test 3 of tests/test_software_compositing_is_declared_e2e.py makes), on the same machine, in
turn, one browser at a time, each closed with its tree before the next. With the facts of the host (Windows build, the DirectWrite and WARP libraries, the
fonts the probe draws with, the font smoothing), so that a difference between the two is read with the machine that made it.

Every retail launch has webgl.force-enabled true in its profile (RETAIL_PREFS: the runner's VM blocklists WebGL in retail; without it no WebGL bytes).

Arms, in this order:
  stock_warmup-1   retail Firefox 159.0, one launch like stock, thrown away: on a fresh runner only the first browser draws the Latin of Arial in another state
                   (the cold cache of the system fonts), so stock-1 and stock-2 are both at a warm cache. It is not in `stock`, `equal`, `formula` or the rows;
                   table.json carries it as the arm stock_warmup and the flag warmup_eq_stock
  stock-N          retail Firefox 159.0; the first one also reads the prefs of the branches PREFS_BRANCHES (chrome scope)
  ours-prefs       the engine with Marionette: the same prefs
  stock_persona-N  retail again, with the font and text prefs the engine declares and the retail does not (PERSONA) in its user.js
  ours-N           the engine, the persona of the e2e (seed 42, en-US, Europe/Rome)
  ours_raw-1       the engine with the canvas noise declared off and nothing else (zoom.stealth.canvas.substitute_pixels false)
  ours_project-1   the engine, no probe: the four 8-bit WebGL texture keys of the retail (and of ours_raw, and of ours) drawn as a texture and read back,
                   the way the engine's projection of the seed (gfx::StealthProjectPixels) is applied to the bytes of a readPixels

Out, in DIR: host.json, retail.json, engine.json (the facts), launches/<arm>-<n>.json.gz (the raw probe values), prefs.json, projection.json, table.json (the 12
keys, every arm, the flags), page_bytes_rows.json (the keys that are equal, in the form of tests/data/page_bytes_<os>.json), errors.json, summary.txt. The log
carries page_bytes_rows.json between RECORD-BEGIN windows and RECORD-END.

Exit code: 0 when every arm ran and every key is in every launch; 2 otherwise (the reason is printed). Whether the arms are equal is a measurement, not an exit code.
"""
from __future__ import annotations

import argparse
import contextlib
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import traceback
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import _page_bytes as pb  # noqa: E402
import _retail_reference as rr  # noqa: E402
import test_software_compositing_is_declared_e2e as t  # noqa: E402  (LAUNCH, the page server, the Marionette helpers: what test 3 uses)
from _retail_reference import RetailDriver, RetailSession  # noqa: E402

KEYS = [
    "c2d.gradtext.getImageData", "c2d.gradtext.png", "c2d.text.getImageData", "c2d.text.jpeg", "c2d.text.png", "c2d.text.toBlob", "c2d.text.webp",
    "gl1.texture.linear.readPixels", "gl1.texture.mip.readPixels", "gl2.float_target.readPixels", "gl2.texture.linear.readPixels",
    "gl2.texture.mip.readPixels",
]
#: RGBA / UNSIGNED_BYTE readPixels of a texture: the engine applies the projection of its seed to these bytes; the other keys are compared as they are.
PROJECTED = [k for k in KEYS if re.fullmatch(r"gl[12]\.texture\.(linear|mip)\.readPixels", k)]
PREFS_BRANCHES = ["gfx.font_rendering.", "font.", "layout.css.font-visibility.", "gfx.text.", "zoom.stealth.canvas.", "zoom.stealth.text.",
                  "zoom.stealth.fpp.", "gfx.webrender.", "webgl."]
PERSONA_BRANCHES = ["gfx.font_rendering.", "font.", "layout.css.font-visibility.", "gfx.text."]
PROJECT_SOURCES = ["stock-1", "ours_raw-1", "ours-1"]
#: Added to the profile of every retail launch. On the VM of the runners retail 159 with no pref gives no byte from any WebGL road (the blocklist refuses WebGL on Microsoft
#: Basic Render Driver); with webgl.force-enabled it draws on WARP (RetailCaptures notes/canvas-readback.md, run 48642239202), and without it the 5 gl* keys are missing from the stock.
RETAIL_PREFS = {"webgl.force-enabled": True}
PAGE_HTML = "<!doctype html><meta charset=utf-8><title>probe</title><body></body>"

#: chrome scope: every pref of the branches, as [type, value] (type none: the name is known and holds no value).
PREFS_JS = """
const out = {};
for (const branch of arguments[0]) {
  for (const name of Services.prefs.getChildList(branch)) {
    const type = Services.prefs.getPrefType(name);
    out[name] = type === 32 ? ["string", Services.prefs.getStringPref(name)]
              : type === 64 ? ["int", Services.prefs.getIntPref(name)]
              : type === 128 ? ["bool", Services.prefs.getBoolPref(name)] : ["none", null];
  }
}
return JSON.stringify(out);
"""

#: In the page: the bytes of a readPixels are put in a texture of the same size, drawn on a quad that covers the viewport (nearest filter, texel centres),
#: and read back; hashBytes and b64 are those of tests/page_bytes_probe.js, and the result has the form of its `put`.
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

FONT_PREFIXES = ("arial", "times", "cour", "consola", "segoeui", "seguiemj", "seguisym", "calibri", "verdana", "tahoma", "georgia", "msyh", "yugoth")
SYSTEM_LIBRARIES = ["dwrite.dll", "d3d10warp.dll", "d3d11.dll", "d2d1.dll"]


# ------------------------------------------------------------------------------------------------------------------------- the facts

def sha256_of(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def file_version(path: str) -> str:
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-Item '%s').VersionInfo.FileVersion" % path],
                           capture_output=True, text=True, timeout=120)
        return r.stdout.strip() or ("error: " + r.stderr.strip()[:200])
    except Exception as exc:  # noqa: BLE001  a fact that cannot be read is written as such
        return "error: %r" % (exc,)


def host_facts() -> dict:
    facts: dict = {"env": {k: os.environ.get(k) for k in ("ImageOS", "ImageVersion", "GITHUB_RUN_ID", "GITHUB_SHA")}}
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            registry = {}
            for name in ("CurrentBuild", "UBR", "DisplayVersion", "ProductName", "EditionID"):
                try:
                    registry[name] = winreg.QueryValueEx(key, name)[0]
                except OSError as exc:
                    registry[name] = "error: %r" % (exc,)
        facts["registry"] = registry
    except Exception as exc:  # noqa: BLE001
        facts["registry"] = "error: %r" % (exc,)
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    libraries = {}
    for name in SYSTEM_LIBRARIES:
        path = system / "System32" / name
        try:
            libraries[name] = {"sha256": sha256_of(path), "FileVersion": file_version(str(path))}
        except OSError as exc:
            libraries[name] = "error: %r" % (exc,)
    facts["libraries"] = libraries
    fonts = {}
    try:
        for entry in sorted((system / "Fonts").iterdir(), key=lambda p: p.name.lower()):
            if entry.is_file() and entry.name.lower().startswith(FONT_PREFIXES):
                fonts[entry.name] = sha256_of(entry)
    except OSError as exc:
        fonts = {"error": repr(exc)}
    facts["fonts"] = fonts
    smoothing = {}
    try:
        import ctypes

        for name, action in (("SPI_GETFONTSMOOTHING", 0x004A), ("SPI_GETFONTSMOOTHINGTYPE", 0x200A),
                             ("SPI_GETFONTSMOOTHINGCONTRAST", 0x200C), ("SPI_GETFONTSMOOTHINGORIENTATION", 0x2012)):
            value = ctypes.c_uint(0)
            ok = ctypes.windll.user32.SystemParametersInfoW(action, 0, ctypes.byref(value), 0)
            smoothing[name] = value.value if ok else "error: SystemParametersInfoW returned 0"
    except Exception as exc:  # noqa: BLE001
        smoothing = "error: %r" % (exc,)
    facts["font_smoothing"] = smoothing
    return facts


def application_ini(exe: str) -> dict:
    text = (Path(exe).parent / "application.ini").read_text(encoding="utf-8", errors="replace")
    out = {}
    for name in ("Version", "BuildID"):
        found = re.search(r"^%s=(.*)$" % name, text, re.MULTILINE)
        out[name] = found.group(1).strip() if found else None
    return out


def build_facts(exe: str, record_path: Path, record_name: str) -> dict:
    record = json.loads(record_path.read_text(encoding="utf-8"))
    out = {record_name: record, "xul_dll_sha256": sha256_of(Path(exe).parent / "xul.dll")}
    out.update(application_ini(exe))
    return out


def find_sha(record, *wanted: str) -> str:
    """A sha256 the build record holds: a key with `sha256` and one of the words of `wanted` in its name, anywhere in the record."""
    found = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, path + [str(k).lower()])
        elif isinstance(node, str) and re.fullmatch(r"[0-9a-f]{64}", node):
            found.append(("_".join(path), node))

    walk(record, [])
    for word in wanted:
        for name, value in found:
            if "sha256" in name and word in name:
                return value
    return found[0][1] if found else "?"


# ------------------------------------------------------------------------------------------------------------------------ the arms

def read_probe() -> str:
    return (ROOT / "tests" / "page_bytes_probe.js").read_text(encoding="utf-8")


@contextlib.contextmanager
def page_server():
    server, url = t._a_page_server(PAGE_HTML)
    try:
        yield url
    finally:
        server.shutdown()


@contextlib.contextmanager
def profile_prefs(extra: dict):
    """The prefs of the retail profile with `extra` added, for the time the session writes its user.js (RetailSession.__enter__ reads the module's dict)."""
    original = rr.PROFILE_PREFS
    rr.PROFILE_PREFS = dict(original, **extra)
    try:
        yield
    finally:
        rr.PROFILE_PREFS = original


def stock_launch(retail: str, probe: str, persona: dict = None, read_prefs: bool = False):
    """(probe values, prefs or None) of one retail Firefox 159.0 launch."""
    session = RetailSession(retail, 1.0)
    with profile_prefs(dict(RETAIL_PREFS, **(persona or {}))):
        session.__enter__()
    try:
        session._marionette.sock.settimeout(900)   # the probe is one script that ends when its promise does
        with page_server() as url:
            RetailDriver(session).goto(url)
            session.call("content", "WebDriver:SetTimeouts", {"script": 300000})
            value = session.call("content", "WebDriver:ExecuteScript",
                                 {"script": "return (\n" + probe + "\n).then(v => JSON.stringify(v));", "args": []})["value"]
            prefs = None
            if read_prefs:
                prefs = json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": PREFS_JS, "args": [PREFS_BRANCHES]})["value"])
            return json.loads(value), prefs
    finally:
        session.__exit__(None, None, None)


def ours_prefs_launch(engine: str) -> dict:
    from invisible_playwright import InvisiblePlaywright

    key = "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"
    before = os.environ.get(key)
    os.environ[key] = "1"
    marionette = None
    try:
        with page_server() as url:
            with InvisiblePlaywright(binary_path=engine, extra_args=t.MARIONETTE_ARGS, extra_prefs={"marionette.port": 0}, **t.LAUNCH) as browser:
                page = browser.new_page()
                page.goto(url, wait_until="load", timeout=60000)
                marionette = t._marionette()
                return t._script(marionette, PREFS_JS, [PREFS_BRANCHES])
    finally:
        if marionette is not None:
            marionette.close()
        if before is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = before


def ours_launch(engine: str, probe: str, extra_prefs: dict = None) -> dict:
    from invisible_playwright import InvisiblePlaywright

    kwargs = dict(t.LAUNCH)
    if extra_prefs:
        kwargs["extra_prefs"] = extra_prefs
    with page_server() as url:
        with InvisiblePlaywright(binary_path=engine, **kwargs) as browser:
            page = browser.new_page()
            page.goto(url, wait_until="load", timeout=60000)
            return page.evaluate(probe)


def project_launch(engine: str, launches: dict, errors: dict) -> dict:
    """{key: {source: the readPixels value of that source drawn as a texture and read back}}."""
    from invisible_playwright import InvisiblePlaywright

    out: dict = {key: {} for key in PROJECTED}
    with page_server() as url:
        with InvisiblePlaywright(binary_path=engine, **t.LAUNCH) as browser:
            page = browser.new_page()
            page.goto(url, wait_until="load", timeout=60000)
            for key in PROJECTED:
                for source in PROJECT_SOURCES:
                    value = (launches.get(source) or {}).get(key)
                    if not value or "b64" not in value:
                        errors["projection %s of %s" % (key, source)] = "the source has no b64 for the key"
                        out[key][source] = None
                        continue
                    out[key][source] = page.evaluate(PROJECT_JS, {"kind": "webgl" if key.startswith("gl1") else "webgl2",
                                                                  "b64": value["b64"], "w": 64, "h": 64})
    return out


def persona_of(stock: dict, ours: dict) -> dict:
    """The prefs of the persona branches that the engine holds with another value than the retail (or that the retail does not have): type none left out, no zoom. name."""
    out = {}
    for name, entry in sorted(ours.items()):
        if not any(name.startswith(branch) for branch in PERSONA_BRANCHES) or name.startswith("zoom.") or name in RETAIL_PREFS or entry[0] == "none":
            continue
        if stock.get(name) != entry:
            out[name] = entry[1]
    return out


# ------------------------------------------------------------------------------------------------------------------------- the table

def eq(a, b) -> bool:
    return a is not None and b is not None and a == b


def stable(entries) -> bool:
    return bool(entries) and entries[0] is not None and all(e == entries[0] for e in entries)


def projected_ident(projection: dict, key: str, source: str):
    value = (projection.get(key) or {}).get(source)
    return pb.ident(value) if isinstance(value, dict) and "h" in value else None


def entry_or_none(key: str, launch: dict):
    value = launch.get(key)
    if value is None:
        return None
    try:
        return pb.entry_of(key, value)
    except Exception as exc:  # noqa: BLE001  an entry that cannot be made is written as such, not hidden
        return {"error": repr(exc)}


def chunks_of(key: str, launch: dict):
    value = launch.get(key)
    try:
        data = pb.png_bytes_of(value) if value else None
        return None if data is None else [[tag.decode("latin-1"), len(body)] for tag, body in pb.png_chunks(data)]
    except Exception as exc:  # noqa: BLE001
        return "error: %r" % (exc,)


def build_table(by_arm: dict, projection: dict) -> dict:
    table = {}
    for key in KEYS:
        row: dict = {"projected": key in PROJECTED}
        entries = {arm: [entry_or_none(key, launch) for launch in launches] for arm, launches in by_arm.items()}
        row["entries"] = entries
        if pb.is_png_key(key):
            row["chunks"] = {arm: [chunks_of(key, launch) for launch in launches] for arm, launches in by_arm.items()}
        row["stock_stable"] = stable(entries["stock"])
        row["ours_stable"] = stable(entries["ours"])
        row["persona_stable"] = stable(entries["stock_persona"])
        row["ours_eq_stock"] = bool(entries["ours"]) and all(eq(e, (entries["stock"] or [None])[0]) for e in entries["ours"])
        row["warmup_eq_stock"] = eq((entries["stock_warmup"] or [None])[0], (entries["stock"] or [None])[0])
        row["ours_eq_persona"] = bool(entries["ours"]) and all(eq(e, (entries["stock_persona"] or [None])[0]) for e in entries["ours"])
        stock1 = (by_arm["stock"] or [{}])[0]
        ours1 = (by_arm["ours"] or [{}])[0]
        raw1 = (by_arm["ours_raw"] or [{}])[0]
        if key in PROJECTED:
            ident_of = lambda launch: pb.ident(launch[key]) if launch.get(key) is not None else None  # noqa: E731
            p_stock = projected_ident(projection, key, "stock-1")
            p_raw = projected_ident(projection, key, "ours_raw-1")
            p_ours = projected_ident(projection, key, "ours-1")
            row["raw_eq_stock"] = eq(ident_of(raw1), ident_of(stock1))
            row["ours_eq_P_stock"] = eq(ident_of(ours1), p_stock)
            row["control_P_raw_eq_ours"] = eq(p_raw, ident_of(ours1))
            row["P_ours_eq_ours"] = eq(p_ours, ident_of(ours1))
            row["formula"] = p_stock
            row["equal"] = bool(row["ours_eq_P_stock"] and row["ours_stable"] and row["stock_stable"])
        else:
            row["formula"] = entries["stock"][0] if entries["stock"] else None
            row["equal"] = bool(row["ours_eq_stock"] and row["ours_stable"] and row["stock_stable"])
        table[key] = row
    return table


def rows_of(table: dict, source: str) -> dict:
    keys, pngs = {}, {}
    for key, row in table.items():
        if row["equal"] and row["formula"] is not None:
            (pngs if pb.is_png_key(key) else keys)[key] = row["formula"]
    return {"source": source, "keys": keys, "pngs": pngs}


def short(entry) -> str:
    if entry is None:
        return "missing"
    if "sha256" in entry:
        return "%s n=%s" % (entry["sha256"][:12], entry.get("n"))
    if "h" in entry:
        return "%s/%s" % (entry["h"], entry.get("n"))
    if "s" in entry:
        return "s:" + hashlib.sha256(entry["s"].encode("utf-8")).hexdigest()[:12]
    return json.dumps(entry)[:60]


def source_sentence(host: dict, retail: dict, engine: dict, candidate: dict, launches: int) -> str:
    registry = host.get("registry") if isinstance(host.get("registry"), dict) else {}
    libraries = host.get("libraries") or {}
    env = host.get("env") or {}

    def library(name):
        item = libraries.get(name)
        return "%s %s sha256 %s" % (name, item.get("FileVersion"), item.get("sha256")) if isinstance(item, dict) else "%s unreadable" % name

    return ("GitHub Actions run %s (runner image %s %s, Windows build %s.%s), retail Firefox %s build %s (installer sha256 %s, xul.dll sha256 %s) with webgl.force-enabled true in its profile (the runner's VM blocklists WebGL in retail; without it no WebGL bytes), %s, %s, "
            "the engine candidate of run %s (seal %s, binary sha256 %s), wrapper commit %s, core ref %s, %d launches per arm equal to each other; "
            "the four 8-bit WebGL texture keys (gl1.texture.linear, gl1.texture.mip, gl2.texture.linear, gl2.texture.mip readPixels) are the projection of the engine "
            "(gfx::StealthProjectPixels) of the bytes of the retail."
            % (env.get("GITHUB_RUN_ID") or "?", env.get("ImageOS") or "?", env.get("ImageVersion") or "?", registry.get("CurrentBuild", "?"),
               registry.get("UBR", "?"), retail.get("Version"), retail.get("BuildID"), find_sha(retail.get("build"), "installer", "setup"),
               retail.get("xul_dll_sha256"), library("dwrite.dll"), library("d3d10warp.dll"), candidate.get("run_id"), candidate.get("seal_tag"),
               candidate.get("binary_sha256"), (env.get("GITHUB_SHA") or "?")[:10], candidate.get("core_ref"), launches))


# -------------------------------------------------------------------------------------------------------------------------- the run

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--retail", required=True)
    ap.add_argument("--retail-build", required=True, type=Path)
    ap.add_argument("--candidate", required=True, type=Path)
    ap.add_argument("--launches", type=int, default=2)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    out = args.out
    (out / "launches").mkdir(parents=True, exist_ok=True)

    def write_json(name: str, data) -> None:
        (out / name).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

    errors: dict = {}

    def guarded(name: str, fn):
        """The value of fn(), or None with the reason in errors.json: an arm that fails never stops the others."""
        print("== %s" % name)
        sys.stdout.flush()
        try:
            return fn()
        except BaseException as exc:  # noqa: BLE001
            if isinstance(exc, KeyboardInterrupt):
                raise
            errors[name] = "%r\n%s" % (exc, traceback.format_exc()[-1500:])
            print("ARM FAILED %s: %r" % (name, exc))
            write_json("errors.json", errors)
            return None

    probe = read_probe()
    host = host_facts()
    write_json("host.json", host)
    retail_facts = build_facts(args.retail, args.retail_build, "build")
    retail_facts["profile_prefs_added"] = RETAIL_PREFS
    write_json("retail.json", retail_facts)
    candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
    engine_facts = build_facts(args.engine, args.candidate, "candidate")
    write_json("engine.json", engine_facts)

    launches: dict = {}   # "arm-n" -> the raw probe value

    def save(arm: str, n: int, data: dict) -> None:
        name = "%s-%d" % (arm, n)
        launches[name] = data
        with gzip.open(out / "launches" / ("%s.json.gz" % name), "wt", encoding="utf-8") as f:
            json.dump(data, f)
        missing = [k for k in KEYS if k not in data]
        print("%s: %d keys, %d scene error(s), missing of the 12: %s" % (name, len(data), len([k for k in data if k.endswith(".error")]), missing or "none"))
        sys.stdout.flush()

    prefs = {"stock": None, "ours": None, "persona": None}

    # 0. retail, a launch thrown away: the cache of the system fonts is cold only for the first browser of the runner
    result = guarded("stock_warmup-1", lambda: stock_launch(args.retail, probe))
    if result is not None:
        save("stock_warmup", 1, result[0])
    # 1. retail
    for n in range(1, args.launches + 1):
        result = guarded("stock-%d" % n, lambda n=n: stock_launch(args.retail, probe, read_prefs=(n == 1)))
        if result is not None:
            save("stock", n, result[0])
            if n == 1:
                prefs["stock"] = result[1]
    # 2. ours, the prefs
    prefs["ours"] = guarded("ours-prefs", lambda: ours_prefs_launch(args.engine))
    # 3. retail with the persona
    persona = None
    if prefs["stock"] is not None and prefs["ours"] is not None:
        persona = persona_of(prefs["stock"], prefs["ours"])
        prefs["persona"] = persona
        print("PERSONA: %d pref(s) of %s that the engine holds differently from the retail%s"
              % (len(persona), PERSONA_BRANCHES, "" if persona else " - EMPTY: the arm runs all the same, with the profile of the other retail arm"))
        for n in range(1, args.launches + 1):
            result = guarded("stock_persona-%d" % n, lambda n=n: stock_launch(args.retail, probe, persona=persona))
            if result is not None:
                save("stock_persona", n, result[0])
    else:
        errors["stock_persona"] = "not run: the prefs of the retail (stock-1) or of the engine (ours-prefs) are missing"
    write_json("prefs.json", prefs)
    # 4. ours
    for n in range(1, args.launches + 1):
        result = guarded("ours-%d" % n, lambda: ours_launch(args.engine, probe))
        if result is not None:
            save("ours", n, result)
    # 5. ours with the declared noise off
    result = guarded("ours_raw-1", lambda: ours_launch(args.engine, probe, {"zoom.stealth.canvas.substitute_pixels": False}))
    if result is not None:
        save("ours_raw", 1, result)
    # 6. the projection
    projection = guarded("ours_project-1", lambda: project_launch(args.engine, launches, errors))
    if projection is None:
        projection = {key: {} for key in PROJECTED}
    write_json("projection.json", projection)

    by_arm = {arm: [launches[k] for k in sorted(launches, key=lambda k: int(k.rsplit("-", 1)[1])) if k.rsplit("-", 1)[0] == arm]
              for arm in ("stock_warmup", "stock", "stock_persona", "ours", "ours_raw")}
    table = build_table(by_arm, projection)
    write_json("table.json", table)
    rows = rows_of(table, source_sentence(host, retail_facts, engine_facts, candidate, args.launches))
    write_json("page_bytes_rows.json", rows)

    lines = ["page bytes, retail Firefox %s vs the engine candidate (run %s), %d launches per arm, invisible-core %s, PERSONA %s"
             % (retail_facts.get("Version"), candidate.get("run_id"), args.launches, metadata.version("invisible-core"),
                "n/a" if persona is None else "%d pref(s)" % len(persona))]
    for key in KEYS:
        row = table[key]
        lines.append("%s  ours=%s  stock=%s  formula=%s  equal=%s" % (
            key, short((row["entries"]["ours"] or [None])[0]), short((row["entries"]["stock"] or [None])[0]),
            short(row["formula"]), row["equal"]))
    for key in KEYS:
        row = table[key]
        flags = ["stock_stable", "ours_stable", "persona_stable", "ours_eq_stock", "ours_eq_persona", "warmup_eq_stock"]
        if key in PROJECTED:
            flags += ["raw_eq_stock", "ours_eq_P_stock", "control_P_raw_eq_ours", "P_ours_eq_ours"]
        lines.append("  flags %s: %s" % (key, " ".join("%s=%s" % (f, row[f]) for f in flags)))
    lines += ["  error %s: %s" % (k, v.splitlines()[0] if v else v) for k, v in errors.items()]

    # an arm that did not run, or a key that a launch does not hold, is the one result that is not a measurement
    problems = ["%s: %s" % (k, v.splitlines()[0]) for k, v in errors.items() if k != "stock_warmup-1"]   # the warm-up is thrown away
    expected = {"stock": args.launches, "stock_persona": args.launches, "ours": args.launches, "ours_raw": 1}
    for arm, count in expected.items():
        if len(by_arm[arm]) != count:
            problems.append("arm %s has %d launch(es), expected %d" % (arm, len(by_arm[arm]), count))
        for n, launch in enumerate(by_arm[arm], 1):
            gone = [k for k in KEYS if k not in launch]
            if gone:
                problems.append("%s-%d lacks %s" % (arm, n, gone))
    lines.append("exit: %s" % ("2 (%s)" % "; ".join(problems) if problems else "0"))

    summary = "\n".join(lines)
    (out / "summary.txt").write_text(summary + "\n", encoding="utf-8", newline="\n")
    write_json("errors.json", errors)
    print(summary)
    print("RECORD-BEGIN windows")
    print(json.dumps(rows, sort_keys=True))
    print("RECORD-END")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### Page bytes, retail against the engine candidate\n\n```\n%s\n```\n" % summary)
    return 2 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

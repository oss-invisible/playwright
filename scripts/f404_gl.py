"""Probe, not for merge (F404): where the time of a WebGL context of a worker goes on Linux, by arm.

Arms: our engine with its own GL (Mesa and LLVM built by us, every option compiled in); our engine with the host's Mesa in its place; the host's
Mesa with the shader cache off, with our compiled options, with one thread; retail Firefox with and without the cache. The page times each step
(context, first clear, readPixels, link, first draw, a second context) in a worker and in the window, plus the exact calls of the e2e of the worker
canvas. A last pass samples the whole machine with perf and splits the CPU time of one context by thread and library.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _retail_reference  # noqa: E402
import f183_arms as base  # noqa: E402

LAUNCHES = int(os.environ.get("F404_LAUNCHES", "24"))
PERF_CONTEXTS = 150

PAGE = """<!doctype html>
<meta charset="utf-8">
<title>gl phases</title>
<body><script type="module">
const VS = "#version 300 es\\nvoid main(){ vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }";
const FS = "#version 300 es\\nprecision mediump float; out vec4 o; void main(){ o = vec4(0.2, 0.4, 0.6, 1.0); }";
const ATTRS = {preserveDrawingBuffer: true, antialias: false, alpha: false};

function clears(gl) {
  gl.enable(gl.SCISSOR_TEST);
  gl.scissor(0, 32, 64, 32); gl.clearColor(1, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.scissor(0, 0, 64, 32); gl.clearColor(0, 0, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT);
}

function orig(canvas) {
  const gl = canvas.getContext("webgl2", ATTRS);
  clears(gl);
  gl.readPixels(0, 0, 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(64 * 64 * 4));
  return {};
}

function split(canvas) {
  const out = {};
  let last = performance.now();
  const lap = (name) => { const n = performance.now(); out[name] = n - last; last = n; };
  const px = new Uint8Array(64 * 64 * 4);
  const gl = canvas.getContext("webgl2", ATTRS); lap("ctx");
  gl.finish(); lap("sync0");
  gl.enable(gl.SCISSOR_TEST);
  gl.scissor(0, 32, 64, 32); gl.clearColor(1, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.finish(); lap("clear1");
  gl.scissor(0, 0, 64, 32); gl.clearColor(0, 0, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.finish(); lap("clear2");
  gl.readPixels(0, 0, 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, px); lap("read1");
  gl.readPixels(0, 0, 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, px); lap("read2");
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, FS]]) {
    const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s); gl.attachShader(program, s);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  lap("link");
  gl.useProgram(program); gl.disable(gl.SCISSOR_TEST);
  gl.drawArrays(gl.TRIANGLES, 0, 3); gl.finish(); lap("draw1");
  gl.drawArrays(gl.TRIANGLES, 0, 3); gl.finish(); lap("draw2");
  gl.readPixels(0, 0, 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, px); lap("read3");
  out.pixel = px[0] + "," + px[1] + "," + px[2];
  const second = typeof document !== "undefined" ? document.createElement("canvas") : new OffscreenCanvas(64, 64);
  second.width = second.height = 64;
  const gl2 = second.getContext("webgl2", ATTRS); lap("ctx2");
  clears(gl2); gl2.finish(); lap("clear_ctx2");
  return out;
}

const WORKER = `const VS = ${JSON.stringify(VS)}; const FS = ${JSON.stringify(FS)}; const ATTRS = ${JSON.stringify(ATTRS)};
${clears}
${orig}
${split}
onmessage = (ev) => {
  const t0 = performance.now();
  let r;
  try { r = (ev.data.mode === "orig" ? orig : split)(ev.data.canvas); } catch (e) { r = {error: String(e)}; }
  r.work = performance.now() - t0;
  postMessage(r);
};`;

const frame = () => new Promise(r => requestAnimationFrame(r));

async function inWorker(mode) {
  const placeholder = document.createElement("canvas");
  placeholder.width = placeholder.height = 64;
  document.body.appendChild(placeholder);
  const off = placeholder.transferControlToOffscreen();
  const url = URL.createObjectURL(new Blob([WORKER], {type: "text/javascript"}));
  const w = new Worker(url);
  URL.revokeObjectURL(url);
  const said = new Promise(r => { w.onmessage = (ev) => r(ev.data); w.onerror = (ev) => r({error: "worker " + ev.message}); });
  w.postMessage({canvas: off, mode}, [off]);
  const out = await said;
  await frame();
  w.terminate();
  placeholder.remove();
  return out;
}

async function inWindow(mode) {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  document.body.appendChild(c);
  const t0 = performance.now();
  let out;
  try { out = (mode === "orig" ? orig : split)(c); } catch (e) { out = {error: String(e)}; }
  out.work = performance.now() - t0;
  await frame();
  c.remove();
  return out;
}

const ORDERS = {
  w: [["w", "orig", 4], ["w", "split", 6], ["m", "split", 4], ["m", "orig", 2]],
  m: [["m", "split", 4], ["m", "orig", 2], ["w", "orig", 4], ["w", "split", 6]],
  s: [["w", "split", 6], ["w", "orig", 4], ["m", "split", 4], ["m", "orig", 2]],
};
const rows = [];
const hash = location.hash.slice(1);
const plan = hash.startsWith("perf-") ? [["w", "orig", Number(hash.slice(5))]] : ORDERS[hash];
await frame(); await frame();
for (const [where, mode, count] of plan) {
  for (let i = 0; i < count; i++) {
    const out = await (where === "w" ? inWorker(mode) : inWindow(mode));
    rows.push(Object.assign({where, mode, block: i, index: rows.length}, out));
  }
}
await fetch("/result", {method: "POST", body: JSON.stringify({rows, coi: crossOriginIsolated})});
</script>"""

PHASES = ("work", "ctx", "sync0", "clear1", "clear2", "read1", "read2", "link", "draw1", "draw2", "read3", "ctx2", "clear_ctx2")
posted: list = []
arrived = threading.Event()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()
        arrived.set()

    def log_message(self, *args):
        pass


def launch(binary, url, compose, extra, want_maps=None):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        env = dict(compose(profile))
        env.update(extra)
        posted.clear()
        arrived.clear()
        process = subprocess.Popen([binary, "-no-remote", "-profile", profile, url], env=env, start_new_session=True)
        try:
            assert arrived.wait(150), "no result posted in 150 s (exit code %s)" % process.poll()
            if want_maps:
                print("maps %s: %s" % (want_maps, base.mapped_gl(Path(binary).resolve().parent)), flush=True)
        finally:
            base.kill_tree(process)
            time.sleep(0.5)
        return posted[0]


def folder_size(path):
    files = [p for p in Path(path).rglob("*") if p.is_file()]
    return "%d files %d bytes" % (len(files), sum(p.stat().st_size for p in files))


def median(values):
    return round(statistics.median(values), 2) if values else None


def report(arm, launches):
    rows = [r for got in launches for r in got["rows"]]
    bad = [r["error"] for r in rows if "error" in r]
    pixels = sorted({r["pixel"] for r in rows if "pixel" in r})
    print("== %s: launches %d rows %d errors %s pixels %s" % (arm, len(launches), len(rows), bad[:3], pixels), flush=True)
    for where, mode in (("w", "orig"), ("w", "split"), ("m", "split"), ("m", "orig")):
        here = [r for r in rows if r["where"] == where and r["mode"] == mode and "error" not in r]
        print("== %s %s-%s med %s" % (arm, where, mode, " ".join("%s=%s" % (k, median([r[k] for r in here if k in r]))
                                                             for k in PHASES if any(k in r for r in here))), flush=True)
        print("== %s %s-%s work q1/med/q3 %s by block %s" % (
            arm, where, mode, base.quartiles([r["work"] for r in here]),
            [median([r["work"] for r in here if r["block"] == i]) for i in range(1 + max((r["block"] for r in here), default=-1))]), flush=True)
    for where, mode in (("w", "orig"), ("w", "split"), ("m", "split")):
        first = [r for r in rows if r["index"] == 0 and r["where"] == where and r["mode"] == mode and "error" not in r]
        print("== %s FIRST-in-process %s-%s n=%d med %s" % (arm, where, mode, len(first), " ".join(
            "%s=%s" % (k, median([r[k] for r in first if k in r])) for k in PHASES if any(k in r for r in first))), flush=True)


def perf_pass(arms, url, caches):
    """CPU time of one worker context, by thread name and library: the whole machine is sampled for 0 and for PERF_CONTEXTS contexts."""
    for arm in ("ours", "hostgl", "hostgl-nocache"):
        binary, make, extra = arms[arm]
        totals = {}
        for count in (0, PERF_CONTEXTS):
            data = str(Path(tempfile.gettempdir(), "perf-%s-%d.data" % (arm, count)))
            recorder = subprocess.Popen(["sudo", "-n", "perf", "record", "-q", "-e", "task-clock", "-F", "2000", "-a", "-o", data],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            try:
                time.sleep(2)
                if recorder.poll() is not None:
                    print("== perf: not available: %s" % recorder.stderr.read()[:300], flush=True)
                    return
                launch(binary, "%s#perf-%d" % (url, count), make(1), extra)
            finally:
                subprocess.run(["sudo", "-n", "pkill", "-INT", "-x", "perf"], check=False)
                try:
                    recorder.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    recorder.kill()
            text = subprocess.run(["sudo", "-n", "perf", "report", "-i", data, "--no-children", "--sort", "comm,dso", "-F", "period,comm,dso",
                                   "-t", "|", "--stdio"], capture_output=True, text=True, timeout=600).stdout
            table = {}
            for line in text.splitlines():
                parts = [p.strip() for p in line.split("|")]
                if len(parts) < 3 or not parts[0].isdigit():
                    continue
                period, comm, dso = int(parts[0]), parts[1], parts[2]
                if dso.startswith(("[JIT]", "//anon", "perf-")) or "anon" in dso:
                    dso = "[jit]"
                comm = comm.rstrip("0123456789 -#")
                table[(comm, dso)] = table.get((comm, dso), 0) + period
            totals[count] = table
            print("== perf %s contexts=%d total cpu ms %.0f" % (arm, count, sum(table.values()) / 1e6), flush=True)
        diff = {k: (totals[PERF_CONTEXTS].get(k, 0) - totals[0].get(k, 0)) / 1e6 / PERF_CONTEXTS for k in set(totals[0]) | set(totals[PERF_CONTEXTS])}
        print("== perf %s cpu ms per context total %.2f" % (arm, sum(diff.values())), flush=True)
        by_dso = {}
        for (_, dso), value in diff.items():
            by_dso[dso] = by_dso.get(dso, 0) + value
        for dso, value in sorted(by_dso.items(), key=lambda kv: -kv[1])[:8]:
            print("== perf %s dso %.2f ms %s" % (arm, value, dso), flush=True)
        for (comm, dso), value in sorted(diff.items(), key=lambda kv: -kv[1])[:14]:
            print("== perf %s thread %.2f ms %s | %s" % (arm, value, comm, dso), flush=True)


def main(argv) -> int:
    ours = os.path.realpath(argv[argv.index("--ff") + 1])
    retail = _retail_reference.retail_executable()
    from invisible_core._exit import UNMEASURED, Exit, Forms
    from invisible_core._geo import SessionGeo
    from invisible_core import decide_session_locale
    from invisible_playwright import _session
    from _socks_servers import EXIT

    geo = SessionGeo("America/New_York", Exit(EXIT, EXIT, None, None, None, forms=Forms(UNMEASURED, UNMEASURED, UNMEASURED), stable=None),
                     locale=decide_session_locale("en-US"))
    _session.session_geo = lambda *_a, **_k: geo

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    work = Path(tempfile.mkdtemp(prefix="f404-"))
    hostgl = base.host_gl_copy(ours, str(work / "engine"))
    caches = {name: str(work / ("cache-" + name)) for name in ("hostgl", "retail")}
    product = lambda binary: (lambda seed: (lambda p: base.product_profile(binary, p, seed)))
    bare = lambda seed: (lambda p: base.bare_profile(p))
    off = {"MESA_SHADER_CACHE_DISABLE": "true"}
    arms = {
        "ours": (ours, product(ours), {}),
        "hostgl": (hostgl, product(hostgl), {"MESA_SHADER_CACHE_DIR": caches["hostgl"]}),
        "hostgl-nocache": (hostgl, product(hostgl), off),
        "hostgl-ourlike": (hostgl, product(hostgl), {**off, "LP_NATIVE_VECTOR_WIDTH": "128", "LP_NUM_THREADS": "4"}),
        "hostgl-nocache-1thread": (hostgl, product(hostgl), {**off, "LP_NUM_THREADS": "1"}),
        "retail": (retail, bare, {"MESA_SHADER_CACHE_DIR": caches["retail"]}),
        "retail-nocache": (retail, bare, off),
    }
    print("cpus %d" % os.cpu_count(), flush=True)
    subprocess.run("dpkg-query -W -f '${Package} ${Version}\\n' libgl1-mesa-dri libegl-mesa0 'libllvm*' 2>/dev/null", shell=True, check=False)
    sys.stdout.flush()
    names = tuple(arms)
    out = {arm: [] for arm in names}
    errors = {arm: 0 for arm in names}
    began = time.monotonic()
    for number in range(LAUNCHES):
        if time.monotonic() - began > 27 * 60:
            print("stopping at %d launches for the time budget" % number, flush=True)
            break
        for arm in names[number % len(names):] + names[:number % len(names)]:
            binary, make, extra = arms[arm]
            try:
                got = launch(binary, url + "#" + "wms"[number % 3], make(number + 1), extra, arm if number == 0 else None)
            except Exception as error:
                errors[arm] += 1
                print("%s launch %d: FAILED %r" % (arm, number, error), flush=True)
                continue
            assert got["coi"], "not cross origin isolated"
            out[arm].append(got)
        print("launch %d done, %.0f s" % (number, time.monotonic() - began), flush=True)

    for arm in names:
        report(arm, out[arm])
        print("== %s errors %d" % (arm, errors[arm]), flush=True)
    caches_seen = dict(caches)
    caches_seen.update({name: str(Path.home() / ".cache" / name) for name in ("mesa_shader_cache", "mesa_shader_cache_db")})
    for name, path in caches_seen.items():
        print("== cache of %s: %s" % (name, folder_size(path) if Path(path).exists() else "absent"), flush=True)
    evidence = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir()), "invpw-evidence")
    evidence.mkdir(parents=True, exist_ok=True)
    Path(evidence, "f404-gl.json").write_text(json.dumps({"arms": out}), encoding="utf-8")
    try:
        perf_pass(arms, url, caches)
    except Exception as error:
        print("== perf: FAILED %r" % (error,), flush=True)
    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

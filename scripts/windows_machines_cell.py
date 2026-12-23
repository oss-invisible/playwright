"""The cells of one system of the "different Windows computers" matrix: the same seed, read by a local page on a computer that
differs in one way from the next (tests/test_ci_windows_machines_compare.py checks that every pair of values meets in a cell).

    python scripts/windows_machines_cell.py --binary FF --system windows-2022 --out DIR

Writes DIR/SYSTEM.json with what the page read in every cell; scripts/windows_machines_compare.py compares them all.
"""
import argparse
import http.server
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import traceback

SEED = 4242

SYSTEMS = ("windows-2022", "windows-2025")
SCALES = (100, 125, 150, 175)
PATHS = ("plain", "spaces", "non-latin", "long")
ENVIRONMENT = {"MOZ_HEADLESS": "1", "MOZ_HEADLESS_WIDTH": "800", "MOZ_HEADLESS_HEIGHT": "600", "MOZ_WEBRENDER": "0",
               "MOZ_ACCELERATED": "0", "MOZ_FORCE_DISABLE_E10S": "1", "LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "softpipe",
               "MOZ_GFX_SPOOF_DEVICE_ID": "0x0000", "TZ": "Asia/Tokyo", "LANG": "ja_JP.UTF-8"}

PAGE = b"""<!doctype html><meta charset=utf-8><title>cell</title><h1>local page</h1><button id=b>open</button>
<script>b.onclick = () => open('', '_blank', b.dataset.features);</script>"""

POPUPS = ("width=10,height=10", "width=5000,height=5000", "width=300,height=300,left=-500,top=9000")

READ = r"""async () => {
  const sha = async data => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', data)))
    .map(b => b.toString(16).padStart(2, '0')).join('');
  const out = {};
  const pick = (o, names) => Object.fromEntries(names.map(n => [n, o[n]]));
  out.navigator = pick(navigator, ['userAgent', 'platform', 'oscpu', 'appVersion', 'hardwareConcurrency', 'language',
    'languages', 'maxTouchPoints', 'doNotTrack', 'cookieEnabled', 'webdriver', 'pdfViewerEnabled']);
  out.screen = pick(screen, ['width', 'height', 'availWidth', 'availHeight', 'availLeft', 'availTop', 'colorDepth', 'pixelDepth']);
  out.window = pick(window, ['innerWidth', 'innerHeight', 'outerWidth', 'outerHeight', 'screenX', 'screenY', 'devicePixelRatio']);
  out.media = ['(prefers-color-scheme: dark)', '(prefers-reduced-motion: reduce)', '(forced-colors: active)', '(pointer: fine)',
    '(any-pointer: coarse)', '(hover: hover)', '(color-gamut: p3)', '(dynamic-range: high)', '(inverted-colors: inverted)']
    .map(q => q + ' ' + matchMedia(q).matches);
  out.intl = {date: Intl.DateTimeFormat().resolvedOptions(), number: Intl.NumberFormat().resolvedOptions().locale,
    offset: new Date(Date.UTC(2020, 6, 1)).getTimezoneOffset(), text: new Date(0).toString()};
  out.math = [Math.tan(-1e300), Math.acos(0.5), Math.exp(100), Math.cbrt(Math.PI), Math.log1p(10)].map(String);
  const c = document.createElement('canvas');
  c.width = 300; c.height = 80;
  const x = c.getContext('2d');
  out.fonts = ['Arial', 'Segoe UI', 'Times New Roman', 'Consolas', 'Calibri', 'MS Gothic', 'no such family'].map(f => {
    x.font = '32px "' + f + '", monospace';
    return f + ' ' + x.measureText('mmmmmmmmmmlli Ww 0123 éαж漢').width;
  });
  x.fillStyle = '#f60'; x.fillRect(10, 10, 100, 40);
  x.font = '18px Arial'; x.fillStyle = '#069'; x.fillText('Cell text 0123 \u{1F600}', 4, 40);
  x.beginPath(); x.arc(200, 40, 30, 0, 5); x.stroke();
  out.canvas = await sha(x.getImageData(0, 0, c.width, c.height).data);
  // Firefox ends the PNG of a page served over HTTP with a `deBG` chunk that differs from one launch to the next, so it is left out of the file's hash.
  const png = Uint8Array.from(atob(c.toDataURL().split(',')[1]), ch => ch.charCodeAt(0));
  const kept = [];
  for (let at = 8; at < png.length;) {
    const end = at + 12 + new DataView(png.buffer).getUint32(at);
    if (String.fromCharCode(...png.subarray(at + 4, at + 8)) !== 'deBG') kept.push(...png.subarray(at, end));
    at = end;
  }
  out.canvasPng = await sha(new Uint8Array(kept));
  for (const kind of ['webgl', 'webgl2']) {
    const g = document.createElement('canvas').getContext(kind);
    if (!g) { out[kind] = null; continue; }
    const debug = g.getExtension('WEBGL_debug_renderer_info');
    const program = g.createProgram();
    for (const [type, source] of [[g.VERTEX_SHADER, 'attribute vec2 p;void main(){gl_Position=vec4(p,0,1);}'],
      [g.FRAGMENT_SHADER, 'precision mediump float;void main(){gl_FragColor=vec4(sin(gl_FragCoord.x*0.7),0.3,cos(gl_FragCoord.y),1);}']]) {
      const shader = g.createShader(type);
      g.shaderSource(shader, source); g.compileShader(shader); g.attachShader(program, shader);
    }
    g.linkProgram(program); g.useProgram(program);
    g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer());
    g.bufferData(g.ARRAY_BUFFER, new Float32Array([-0.9, -0.8, 0.95, -0.7, 0.1, 0.9]), g.STATIC_DRAW);
    g.enableVertexAttribArray(0);
    g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0);
    g.drawArrays(g.TRIANGLES, 0, 3);
    const pixels = new Uint8Array(300 * 150 * 4);
    g.readPixels(0, 0, 300, 150, g.RGBA, g.UNSIGNED_BYTE, pixels);
    out[kind] = {vendor: debug && g.getParameter(debug.UNMASKED_VENDOR_WEBGL),
      renderer: debug && g.getParameter(debug.UNMASKED_RENDERER_WEBGL),
      limits: ['MAX_TEXTURE_SIZE', 'MAX_VIEWPORT_DIMS', 'MAX_VARYING_VECTORS', 'MAX_FRAGMENT_UNIFORM_VECTORS', 'ALIASED_LINE_WIDTH_RANGE']
        .map(n => { const v = g.getParameter(g[n]); return n + ' ' + (v && v.length ? Array.from(v).join(',') : v); }),
      extensions: g.getSupportedExtensions(), image: await sha(pixels)};
  }
  const audio = new OfflineAudioContext(1, 44100, 44100);
  const osc = audio.createOscillator(), comp = audio.createDynamicsCompressor();
  osc.type = 'triangle'; osc.frequency.value = 10000; osc.connect(comp); comp.connect(audio.destination); osc.start(0);
  out.audio = await sha((await audio.startRendering()).getChannelData(0).buffer);
  let voices = speechSynthesis.getVoices();
  if (!voices.length) {
    await new Promise(done => { speechSynthesis.onvoiceschanged = done; setTimeout(done, 5000); });
    voices = speechSynthesis.getVoices();
  }
  out.voices = voices.map(v => [v.name, v.lang, v.default, v.localService].join(' '));
  out.devices = (await navigator.mediaDevices.enumerateDevices()).map(d => d.kind);
  out.quota = (await navigator.storage.estimate()).quota;
  const media = document.createElement('video');
  out.canPlay = ['audio/mp4; codecs="mp4a.40.2"', 'video/mp4; codecs="avc1.42E01E"', 'video/mp4; codecs="hvc1.1.6.L93.B0"',
    'video/webm; codecs="vp9"', 'video/mp4; codecs="av01.0.05M.08"', 'audio/ogg; codecs="opus"']
    .map(t => t + ' ' + media.canPlayType(t));
  out.encoders = RTCRtpSender.getCapabilities('video').codecs.map(c => c.mimeType + ' ' + (c.sdpFmtpLine || ''));
  const box = document.body.appendChild(document.createElement('div'));
  box.style.cssText = 'width:100px;height:100px;overflow:scroll';
  const span = document.body.appendChild(document.createElement('span'));
  span.textContent = 'mmmmmmmmmmlli Ww 0123';
  out.page = {scrollbar: box.offsetWidth - box.clientWidth, button: getComputedStyle(b).fontSize,
    text: [span.getBoundingClientRect().width, span.getBoundingClientRect().height], family: getComputedStyle(span).fontFamily};
  box.remove(); span.remove();
  return out;
}"""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass



# The unchanged computer, read twice.
BASELINE = [{"name": "baseline%d" % n, "scale": 100, "path": "plain", "taskbar_hidden": False, "standard_user": False,
             "environment": False, "desktop": False, "sessions": 1} for n in (1, 2)]


def plan(system):
    """The cells of `system`, a pairwise design: the scale and the path take their four values, and every other factor is an
    exclusive-or of their bits, so that every pair of values of two factors meets in at least one cell of the two systems."""
    cells = []
    for number in range(16):
        scale, path = number % 4, number // 4
        a0, a1, b0, b1 = scale & 1, scale >> 1, path & 1, path >> 1
        if SYSTEMS[a0 ^ b0] != system:
            continue
        cells.append({"name": "c%02d" % number, "scale": SCALES[scale], "path": PATHS[path], "taskbar_hidden": bool(a1 ^ b1),
                      "standard_user": bool(a0 ^ b1), "environment": bool(a1 ^ b0), "desktop": bool(a0 ^ a1 ^ b0),
                      "sessions": 1 + (a0 ^ a1 ^ b0 ^ b1)})
    return cells


def labels(system):
    """The name of every reading that `system` must have: the two launches of the unchanged computer, and every session of every cell."""
    return ["%s session %d" % (cell["name"], n) for cell in BASELINE + plan(system) for n in range(1, cell["sessions"] + 1)]


def read_page(binary, url):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=SEED, binary_path=binary, humanize=False, headless=False,
                             timezone="America/New_York", locale="en-US") as browser:
        page = browser.new_page()
        page.goto(url)
        read = page.evaluate(READ)
        read["popups"] = {}
        for features in POPUPS:
            page.evaluate("f => { b.dataset.features = f; }", features)
            with page.context.expect_page() as opened:
                page.click("#b")
            popup = opened.value
            popup.wait_for_load_state()
            read["popups"][features] = popup.evaluate(
                "async () => { for (let i = 0; i < 10; i++) await new Promise(requestAnimationFrame);"
                " return [screenX, screenY, outerWidth, outerHeight, innerWidth, innerHeight, devicePixelRatio]; }")
            popup.close()
        return read


def child(path):
    """One session: apply what belongs to the person who is logged on, launch, read, write the answer next to the request."""
    import windows_machines_host as host

    with open(path, encoding="utf-8") as handle:
        request = json.load(handle)
    try:
        os.environ.update(request["job"])
        os.environ["TEMP"] = os.environ["TMP"] = request["temp"]
        tempfile.tempdir = None
        if request["environment"]:
            os.environ.update(ENVIRONMENT)
        host.set_desktop(request["desktop"])
        answer = {"read": read_page(request["binary"], request["url"])}
    except Exception:
        answer = {"error": traceback.format_exc()[-1500:]}
    with open(path + ".answer", "w", encoding="utf-8") as handle:
        json.dump(answer, handle)


def base_of(path, work):
    """The directory of a cell's engine and temporary folder, by kind of path. The long one puts the engine's files near 260 characters."""
    if path == "spaces":
        return os.path.join(work, "Program Files (x86) of a person")
    if path == "non-latin":
        return os.path.join(work, "\u041f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044c \u6f22\u5b57")
    if path == "long":
        return os.path.join(work, *["a-folder-with-a-long-name-%d" % n for n in range(7)])
    return os.path.join(work, "plain")


def temp_of(path, name, work):
    """A cell's temporary folder. Under a long path it stops short of the engine's depth: the retail Firefox 159.0 exits at once
    with a profile directory past 260 characters (measured on windows-2022 and windows-2025), so no computer runs one there."""
    if path == "long":
        return os.path.join(work, *["a-folder-with-a-long-name-%d" % n for n in range(4)], "temp", name)
    return os.path.join(base_of(path, work), "temp", name)


def run_cell(cell, binary, url, work):
    """The sessions of one cell, started together on one temporary folder. Returns [(label, reading or None)] and the problems."""
    import windows_machines_host as host

    problems, answers = [], []
    base = base_of(cell["path"], work)
    temp = temp_of(cell["path"], cell["name"], work)
    os.makedirs(temp, exist_ok=True)
    requests = []
    try:
        engine = host.engine_copy(binary, base)
        host.set_scale(cell["scale"])
        host.set_taskbar(cell["taskbar_hidden"])
        for number in range(1, cell["sessions"] + 1):
            request = os.path.join(work, "%s-%d.json" % (cell["name"], number))
            with open(request, "w", encoding="utf-8") as handle:
                # A session of another user does not inherit the job's environment: what names the engine of the round goes with it.
                job = {k: v for k, v in os.environ.items() if k.startswith(("INVISIBLE_", "INVPW_"))}
                json.dump({"binary": engine, "url": url, "temp": temp, "job": job, "environment": cell["environment"],
                           "desktop": cell["desktop"]}, handle)
            requests.append(request)
        said = {}
        commands = [([sys.executable, os.path.abspath(__file__), "--child", request], request) for request in requests]

        def session(command):
            argv, request = command
            try:
                done = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=150)
                said[request] = (done.returncode, done.stdout + done.stderr)
            except Exception:
                said[request] = (1, traceback.format_exc())

        if cell["standard_user"]:
            said = dict(zip(requests, host.run_as_standard_user(commands, 150)))
        else:
            threads = [threading.Thread(target=session, args=(command,)) for command in commands]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        for number, request in enumerate(requests, 1):
            label = "%s session %d" % (cell["name"], number)
            answer = {}
            if os.path.isfile(request + ".answer"):
                with open(request + ".answer", encoding="utf-8") as handle:
                    answer = json.load(handle)
            if "read" not in answer:
                code, output = said.get(request, (None, ""))
                problems.append("%s: no reading (exit %s): %s" % (label, code, answer.get("error") or output[-1500:]))
            answers.append((label, answer.get("read")))
        left = host.processes_under(base)
        if left:
            problems.append("%s: processes of the browser are still running after the close: %s" % (cell["name"], left))
        files = sorted(os.listdir(temp))
        if files:
            problems.append("%s: the temporary folder is not empty after the close: %s" % (cell["name"], files[:10]))
    except Exception:
        problems.append("%s: %s" % (cell["name"], traceback.format_exc()[-1500:]))
    return answers, problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--child")
    parser.add_argument("--binary")
    parser.add_argument("--system", choices=SYSTEMS)
    parser.add_argument("--work")
    parser.add_argument("--out")
    args = parser.parse_args()
    if args.child:
        return child(args.child)
    # The paths of the cells are not Latin, and a runner prints in cp1252.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    import windows_machines_host as host

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_port
    os.makedirs(args.work, exist_ok=True)
    names, runs, problems = [], [], []
    for cell in BASELINE + plan(args.system):
        answers, found = run_cell(cell, args.binary, url, args.work)
        for label, read in answers:
            names.append(label)
            runs.append(read)
        problems += found
        print("%s %s: %d problems" % (cell["name"], {k: v for k, v in cell.items() if k != "name"}, len(found)), flush=True)
    os.makedirs(args.out, exist_ok=True)
    described = "%s %s" % (platform.system(), platform.version())
    with open(os.path.join(args.out, args.system + ".json"), "w", encoding="utf-8") as handle:
        json.dump({"cell": args.system, "host": described, "labels": names, "runs": runs, "problems": problems}, handle,
                  indent=1, sort_keys=True)
    for problem in problems:
        print("FAIL " + problem)
    print("%s on %s: %d readings" % (args.system, described, len(runs)))


if __name__ == "__main__":
    main()

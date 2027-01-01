"""What a client is told of every kind of navigation, by the driver as it is (``today``) and by a form of it in which only the parent process says
where the frames are (``form``): the parent reads the identifier of a document's load on the channel it keeps with that document, at the commit.

A third copy, ``form-nouri``, is the form with one line more changed: the window ``newPage`` opens is given no address. Today's driver never says
the page of such a window ready (measured); the question is whether the form does.

A measurement, not a test, never merged. Both copies are the engine under test with the JavaScript of its driver replaced, from the file named by
``VARIANTS_FILE`` (``{"today": {path: text}, "form": {path: text}}``). Every scenario has a page of its own in a context of its own; what the client
receives is noted in order until a last navigation to a page of the probe, then the two copies are compared.

    parent_commits.py copy <engine folder> <folder of the copies>
    parent_commits.py run <arm> <exe> <out.json>          (INVISIBLE_SEAL_FILE: the seal of that copy)
    parent_commits.py compare <folder of the out.json> <arm> <arm> [<arm> <arm> ...]
    parent_commits.py tally <folder of the out.json> <arm> <arm>

With ``E1_ERRORS=1`` only the scenes of a navigation that fails run, twenty times each, and after its end every scene goes on listening for a
second (a time of the probe): what one arm is told late is not read as never told. ``tally`` counts them.

Only rows that start with TRIAL leave the machine: names of files, of scenarios and of events, and addresses of the probe's own server.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import threading
import time
import zipfile
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "e2"))

ARMS = ("today", "form", "form-nouri")
NOURI = ("    args.appendElement(urlSupports); // 0\n", "    args.appendElement(undefined); // 0\n")
ROUNDS = 2
LIMIT = 20000  # ms, of every wait of a scenario
SHORT = 5000  # ms, of a wait for what the driver of today may never say (a load state of an error page)
MANY = 20  # the rounds of the scenarios that differ from one run to the next, on Linux
BAD = {"port": "http://127.0.0.1:25/", "noname": "http://no-such-name.invalid/"}
ERRORS = os.environ.get("E1_ERRORS") == "1"
ERROR_SCENES = ("port", "empty", "noname", "frame-noname", "frame-port", "two-failures", "reload-failed")
ERROR_ROUNDS = 20
AFTER = 1000  # ms, that a scene of a failed navigation goes on listening after its end


# ------------------------------------------------------------------------------------------------ the copies

def copy(engine: str, folder: str) -> int:
    import variants

    texts = json.loads(Path(os.environ["VARIANTS_FILE"]).read_text("utf-8"))
    code = 0
    for arm in ARMS:
        target = Path(folder) / arm
        shutil.copytree(engine, target, symlinks=True)
        files = dict(texts[arm.split("-")[0]])
        if arm.endswith("-nouri"):
            assert files["TargetRegistry.js"].count(NOURI[0]) == 1, "the line of the address"
            files["TargetRegistry.js"] = files["TargetRegistry.js"].replace(*NOURI)
        base = {}
        for path in files:
            base.setdefault(path.rsplit("/", 1)[-1], []).append(path)
        placed, archives, names = set(), 0, []
        for archive in sorted(target.rglob("omni.ja")):
            entries = list(variants.entries(archive.read_bytes()))
            if not any(variants.is_the_file(name, "juggler/NetworkObserver.js") for name, _ in entries):
                continue
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as out:
                for name, body in entries:
                    if "juggler" in name.split("/") and name.endswith((".js", ".mjs")):
                        found = [p for p in files if name.endswith("/" + p)]
                        same = base.get(name.rsplit("/", 1)[-1], [])
                        path = max(found, key=len) if found else same[0] if len(same) == 1 else None
                        if path is None:
                            names.append(name.rsplit("/", 1)[-1])
                        else:
                            body = files[path].encode("utf-8")
                            placed.add(path)
                    out.writestr(name, body)
            archives += 1
        missing = sorted(set(files) - placed)
        print("TRIAL " + json.dumps({"copy": arm, "archives": archives, "placed": len(placed), "not in the archive": missing, "left as built": sorted(names)}))
        if archives != 1 or "protocol/PageHandler.js" not in placed or "FrameNavigations.js" not in placed:
            code = 1
    return code


# ------------------------------------------------------------------------------------------------ the server

PAGES = {
    "plain": "<title>p</title><a id=a href='#x'>a</a><a id=dl href='/dl' >d</a>",
    "plain2": "<title>p2</title>2",
    "a": "<title>a</title>a",
    "b": "<title>b</title>b",
    "srcdoc": "<title>s</title><iframe srcdoc='<p>x</p>'></iframe>",
    "blobmaker": "<title>bm</title>",
    "blobframe": "<title>bf</title><script>const f=document.createElement('iframe');"
                 "f.src=URL.createObjectURL(new Blob(['<p>in</p>'],{type:'text/html'}));addEventListener('DOMContentLoaded',()=>document.body.appendChild(f))</script>",
    "frames": "<title>fr</title><iframe name=far src='http://127.0.0.2:PORT/a'></iframe><iframe name=near src='/b'></iframe>",
    "docopen": "<title>do</title>before",
    "pop": "<title>po</title><button id=go onclick=\"window.open('/a')\">go</button>",
    "swreg": "<title>sr</title><script>navigator.serviceWorker.register('/sw.js')</script>",
    "sentinel": "<title>end</title>",
    "linkport": "<title>lp</title><a id=go href='http://127.0.0.1:25/'>x</a>",
    "linknoname": "<title>ln</title><a id=go href='http://no-such-name.invalid/'>x</a>",
    "link204": "<title>l2</title><a id=go href='/c204'>x</a>",
    "frameport": "<title>fp</title><iframe name=bad src='http://127.0.0.1:25/'></iframe>",
    "framenoname": "<title>fn</title><iframe name=bad src='http://no-such-name.invalid/'></iframe>",
    "slow": "<title>sl</title><p>slow</p><img src='/hang'>",
    "stay": "<title>st</title><a id=go href='/b'>go</a><script>onbeforeunload = e => { e.preventDefault(); return 'x' }</script>",
}
SW = ("addEventListener('install', e => skipWaiting()); addEventListener('activate', e => e.waitUntil(clients.claim()));"
      "addEventListener('fetch', e => { if (e.request.url.includes('/served')) e.respondWith(new Response('<title>sw</title>sw',"
      " {headers: {'content-type': 'text/html'}})); });")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def answer(self, status, body=b"", headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if status != 204:
            self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0].strip("/")
        port = self.server.server_address[1]
        if path in PAGES:
            self.answer(200, ("<!doctype html><meta charset=utf-8>" + PAGES[path].replace("PORT", str(port))).encode(), [("Content-Type", "text/html")])
        elif path in ("r301", "r302"):
            self.answer(int(path[1:]), headers=[("Location", "/plain2")])
        elif path == "r302far":
            self.answer(302, headers=[("Location", f"http://127.0.0.2:{port}/plain2")])
        elif path == "c204":
            self.answer(204)
        elif path == "empty":
            self.close_connection = True
        elif path == "dl":
            self.answer(200, b"d", [("Content-Type", "application/octet-stream"), ("Content-Disposition", "attachment; filename=f.bin")])
        elif path == "hang":
            # never answered: the request ends when the browser closes the connection
            with contextlib.suppress(OSError):
                self.rfile.read(1)
            self.close_connection = True
        elif path == "sw.js":
            self.answer(200, SW.encode(), [("Content-Type", "text/javascript")])
        else:
            self.answer(404)


# ------------------------------------------------------------------------------------------------ the scenarios

def goto(page, url):
    return page.goto(url)


def s_blob(page, at, note):
    goto(page, at("/blobmaker"))
    page.evaluate("location.href = URL.createObjectURL(new Blob(['<title>blob</title>b'], {type: 'text/html'}))")
    page.wait_for_url(lambda u: u.startswith("blob:"))


def s_bfcache(page, at, note):
    goto(page, at("/a"))
    goto(page, at("/b"))
    note("back", page.go_back())
    note("forward", page.go_forward())


def s_pushstate(page, at, note):
    goto(page, at("/plain"))
    page.evaluate("history.pushState({}, '', '/pushed')")
    page.wait_for_url("**/pushed")


def s_anchor(page, at, note):
    goto(page, at("/plain"))
    page.click("#a")
    page.wait_for_url("**#x")
    note("goto anchor", goto(page, at("/plain#y")))


def s_docopen(page, at, note):
    goto(page, at("/docopen"))
    page.evaluate("document.open(); document.write('after'); document.close()")
    note("title", page.title())


def s_204(page, at, note):
    goto(page, at("/plain"))
    note("goto", goto(page, at("/c204")))


def s_download(page, at, note):
    goto(page, at("/plain"))
    with page.expect_download() as download:
        page.click("#dl")
    note("download", download.value.suggested_filename)


def s_popup(page, at, note):
    goto(page, at("/pop"))
    with page.expect_popup() as popup:
        page.click("#go")
    popup.value.wait_for_load_state()
    note("popup", popup.value.url)


def s_reload(page, at, note):
    goto(page, at("/plain"))
    note("reload", page.reload())


def s_across(page, at, note):
    goto(page, at("/a"))
    note("far", goto(page, at("/b").replace("127.0.0.1", "127.0.0.2")))
    note("near", goto(page, at("/a")))


def s_sw(page, at, note):
    goto(page, at("/swreg").replace("127.0.0.1", "localhost"))
    page.evaluate("navigator.serviceWorker.ready.then(() => 1)")
    page.wait_for_function("navigator.serviceWorker.controller !== null")
    note("served", goto(page, at("/served").replace("127.0.0.1", "localhost")))


# Before the first goto. With no address the window of newPage is in another kind of process until an address arrives: what a client does with the
# page before that must read the same.
VALUES = """() => {
  const gl = document.createElement('canvas').getContext('webgl');
  const info = gl && gl.getExtension('WEBGL_debug_renderer_info');
  return {href: location.href, origin: String(origin), history: history.length, ready: document.readyState, agent: navigator.userAgent,
    cpus: navigator.hardwareConcurrency, languages: navigator.languages.join(), zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    screen: screen.width + 'x' + screen.height, ratio: devicePixelRatio, inner: innerWidth + 'x' + innerHeight,
    outer: outerWidth + 'x' + outerHeight, at: screenX + ',' + screenY, secure: isSecureContext, focus: document.hasFocus(),
    visibility: document.visibilityState, renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : String(!!gl),
    font: document.fonts.check('12px Calibri'), webdriver: navigator.webdriver, controller: !!navigator.serviceWorker?.controller};
}"""


def read(page, note, label):
    for key, value in page.evaluate(VALUES).items():
        note(label + " " + key, str(value))


def s_values(page, at, note):
    note("url", page.url)
    read(page, note, "blank")
    page.evaluate("console.log('from the blank')")
    note("handle", page.evaluate_handle("({a: 1})").json_value())
    note("goto", goto(page, at("/plain")))
    read(page, note, "after")


def s_content(page, at, note):
    page.set_content("<title>sc</title><p>in</p><script>window.made = 1</script>")
    note("title", page.title())
    note("made", page.evaluate("window.made"))
    note("url", page.url)
    note("goto", goto(page, at("/plain")))


def s_init(page, at, note):
    page.add_init_script("window.early = 1")
    note("before", page.evaluate("window.early || 0"))
    note("goto", goto(page, at("/plain")))
    note("after", page.evaluate("window.early || 0"))


def s_binding(page, at, note):
    page.expose_binding("tell", lambda source, value: value * 2)
    note("before", page.evaluate("tell(2)"))
    note("goto", goto(page, at("/plain")))
    note("after", page.evaluate("tell(3)"))


def s_blankpopup(page, at, note):
    with page.expect_popup() as popup:
        page.evaluate("url => { window.open(url) }", at("/a"))
    popup.value.wait_for_load_state()
    note("popup", popup.value.url)
    note("opener", str(popup.value.evaluate("!!window.opener")))
    note("page", page.url)


def tried(note, label, act):
    """What one step of a scenario answers, when the next one has to run whatever it answers."""
    try:
        note(label, act())
    except Exception as error:  # noqa: BLE001 - what a client is told is what is measured
        note(label + " raised", (str(error).splitlines() or [""])[0])


def state(page, note, wanted):
    tried(note, wanted, lambda: page.wait_for_load_state(wanted, timeout=SHORT))


def s_linkfails(path, kind):
    def scenario(page, at, note):
        goto(page, at(path))
        with page.expect_event("framenavigated", lambda f: f.url == BAD[kind]):
            page.click("#go")
        state(page, note, "domcontentloaded")
        note("url after", page.url)
        tried(note, "next", lambda: goto(page, at("/a")))
    return scenario


def s_framefails(path):
    def scenario(page, at, note):
        tried(note, "goto", lambda: goto(page, at(path)))
        note("frames", sorted((f.name, f.url) for f in page.frames))
    return scenario


def s_link204(page, at, note):
    goto(page, at("/link204"))
    with page.expect_event("requestfailed"):
        page.click("#go")
    note("title", page.title())
    note("url after", page.url)
    tried(note, "next", lambda: goto(page, at("/a")))


def s_twofail(page, at, note):
    goto(page, at("/plain"))
    for label, kind in (("first", "noname"), ("same again", "noname"), ("other", "port")):
        tried(note, label, lambda: goto(page, BAD[kind]))
    note("url after", page.url)
    tried(note, "next", lambda: goto(page, at("/a")))


def s_reloadfail(page, at, note):
    tried(note, "goto", lambda: goto(page, at("/empty")))
    note("url after", page.url)
    tried(note, "reload", page.reload)
    note("url then", page.url)
    tried(note, "next", lambda: goto(page, at("/plain")))


def s_sameloading(page, at, note):
    note("goto", page.goto(at("/slow"), wait_until="domcontentloaded"))
    tried(note, "again", lambda: page.goto(at("/slow"), wait_until="domcontentloaded"))
    note("title", page.title())


def s_stoploading(page, at, note):
    note("goto", page.goto(at("/slow"), wait_until="domcontentloaded"))
    with page.expect_event("requestfailed"):
        page.evaluate("window.stop()")
    state(page, note, "load")
    tried(note, "next", lambda: goto(page, at("/a")))


def s_stoppending(page, at, note):
    goto(page, at("/plain"))
    with page.expect_request("**/hang"):
        page.evaluate("() => { location.href = '/hang' }")
    with page.expect_event("requestfailed"):
        page.evaluate("window.stop()")
    note("title", page.title())
    note("url after", page.url)
    tried(note, "next", lambda: goto(page, at("/a")))


def s_stay(page, at, note):
    page.on("dialog", lambda dialog: dialog.dismiss())
    goto(page, at("/stay"))
    page.click("body")
    with page.expect_event("dialog"):
        page.click("#go", no_wait_after=True)
    note("url after", page.url)
    note("frame", page.evaluate("new Promise(done => { const f = document.createElement('iframe'); f.name = 'new'; f.onload = () => done(f.contentDocument.title);"
                                " f.src = '/a'; document.body.appendChild(f) })"))
    note("frames", sorted((f.name, f.url) for f in page.frames))
    page.evaluate("onbeforeunload = null")


def one(path, after=None):
    def scenario(page, at, note):
        note("goto", goto(page, at(path) if path.startswith("/") else path))
        if after:
            note("after", after(page))
    return scenario


SCENARIOS = {
    # what the first script of a new page reads of its history (F537, F556), and the address before the first goto
    "first": lambda page, at, note: (note("url", page.url), note("goto", goto(page, at("/plain"))),
                                     note("history", page.evaluate("history.length + ' ' + performance.getEntriesByType('navigation')[0].type"))),
    "blank-values": s_values,
    "blank-content": s_content,
    "blank-init": s_init,
    "blank-binding": s_binding,
    "blank-popup": s_blankpopup,
    "plain": one("/plain"),
    "data": one("data:text/html,<title>d</title>x"),
    "srcdoc": one("/srcdoc", lambda p: [f.url for f in p.frames]),
    "blob": s_blob,
    "blobframe": one("/blobframe", lambda p: len(p.frames)),
    "r301": one("/r301"),
    "r302": one("/r302"),
    "r302far": one("/r302far"),
    "frames": one("/frames", lambda p: sorted((f.name, f.url, f.evaluate("document.title")) for f in p.frames)),
    "sw": s_sw,
    "viewsource": lambda page, at, note: note("goto", goto(page, "view-source:" + at("/plain"))),
    "aboutblank": lambda page, at, note: (goto(page, at("/plain")), note("goto", goto(page, "about:blank"))),
    "port": one("http://127.0.0.1:25/"),
    "empty": one("/empty"),
    "noname": one("http://no-such-name.invalid/"),
    "204": s_204,
    "download": s_download,
    "bfcache": s_bfcache,
    "pushstate": s_pushstate,
    "anchor": s_anchor,
    "docopen": s_docopen,
    "popup": s_popup,
    "reload": s_reload,
    "across": s_across,
    "link-port": s_linkfails("/linkport", "port"),
    "link-noname": s_linkfails("/linknoname", "noname"),
    "frame-port": s_framefails("/frameport"),
    "frame-noname": s_framefails("/framenoname"),
    "link-204": s_link204,
    "two-failures": s_twofail,
    "reload-failed": s_reloadfail,
    "same-while-loading": s_sameloading,
    "stop-loading": s_stoploading,
    "stop-pending": s_stoppending,
    "stay": s_stay,
}


def rounds_of(name):
    if ERRORS:
        return ERROR_ROUNDS if name in ERROR_SCENES else 0
    return MANY if name == "blank-init" and os.name != "nt" else ROUNDS


def run(arm: str, exe: str, out: str) -> int:
    from invisible_playwright import InvisiblePlaywright

    servers = []
    for host in ("127.0.0.1", "127.0.0.2"):
        server = ThreadingHTTPServer((host, servers[0].server_address[1] if servers else 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
    port = servers[0].server_address[1]
    at = lambda path: f"http://127.0.0.1:{port}{path}"

    def tidy(value) -> str:
        text = str(value).replace(str(port), "P")
        if "blob:" in text:
            text = text[:text.index("blob:") + 5] + "X"
        return text[:160]

    def short(url):
        return tidy(url.replace("http://", "")) if url else url

    def said(value):
        if value is None or isinstance(value, (str, int)):
            return tidy(value)
        if isinstance(value, list):
            return tidy(value)
        status = getattr(value, "status", None)
        return f"{status} {short(value.url)}" if status is not None else tidy(type(value).__name__)

    trace = Path(out).with_suffix(".trace")
    trace.mkdir(parents=True, exist_ok=True)
    os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = str(trace)
    result = {}
    with InvisiblePlaywright(seed=42, pin={"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}, binary_path=exe,
                             headless=True, humanize=False) as browser:
        unopened = 0
        for round_ in range(max(MANY, ERROR_ROUNDS)):
            for name, scenario in SCENARIOS.items():
                if round_ >= rounds_of(name):
                    continue
                if unopened == 2:  # a driver that opens no page: two waits say it, the rest would only repeat them
                    break
                events = []
                add = events.append
                context = browser.new_context(accept_downloads=True)
                context.set_default_timeout(LIMIT)

                def frame_of(request):
                    try:
                        frame = request.frame
                        return "main" if frame.parent_frame is None else "sub " + (frame.name or "-")
                    except Exception:  # noqa: BLE001
                        return "?"

                def watch(page, tag, add=add, frame_of=frame_of):
                    page.on("request", lambda r: add("{}req {}{} {}".format(tag, "nav " if r.is_navigation_request() else "", frame_of(r), short(r.url))))
                    page.on("response", lambda r: add(f"{tag}res {r.status} {short(r.url)}"))
                    page.on("requestfinished", lambda r: add(f"{tag}done {short(r.url)}"))
                    page.on("requestfailed", lambda r: add(f"{tag}failed {short(r.url)} {r.failure}"))
                    page.on("framenavigated", lambda f: add("{}navigated {} {}".format(tag, "main" if f.parent_frame is None else "sub", short(f.url))))
                    page.on("domcontentloaded", lambda _: add(tag + "domcontentloaded"))
                    page.on("load", lambda _: add(tag + "load"))
                    page.on("frameattached", lambda _: add(tag + "frameattached"))
                    page.on("framedetached", lambda _: add(tag + "framedetached"))
                    page.on("download", lambda d: add(f"{tag}download {d.suggested_filename}"))
                    page.on("pageerror", lambda thrown: add(f"{tag}pageerror {tidy(thrown.message)}"))
                    page.on("console", lambda m: add(f"{tag}console {tidy(m.text)}"))
                    page.on("crash", lambda _: add(tag + "crash"))

                def note(label, value, add=add):
                    add(f"= {label}: {said(value)}")

                began = time.monotonic()
                try:
                    page = context.new_page()
                    watch(page, "")
                    context.on("page", lambda p: watch(p, "popup> "))
                    scenario(page, at, note)
                except Exception as error:  # noqa: BLE001 - what a client is told is what is measured
                    add("= raised {} {}".format(type(error).__name__, tidy((str(error).splitlines() or [""])[0])))
                    if "new_page" in str(error):
                        unopened += 1
                        print("TRIAL " + json.dumps({"arm": arm, "scenario": name, "no new page": tidy((str(error).splitlines() or [""])[0])}))
                if ERRORS:
                    with contextlib.suppress(Exception):
                        add("= url at once: " + tidy(short(page.url)))
                        page.wait_for_timeout(AFTER)
                try:
                    add("= url: " + tidy(short(page.url)))
                    # the cut: what the client receives before the request of a last page is of the scenario
                    page.goto(at("/sentinel"))
                except Exception as error:  # noqa: BLE001 - what a client is told is what is measured
                    add("= sentinel raised {} {}".format(type(error).__name__, tidy((str(error).splitlines() or [""])[0])))
                cut = next((i for i, e in enumerate(events) if e.startswith("req ") and e.endswith("/sentinel")), len(events))
                tail = [e for e in events[cut:] if e.startswith("= sentinel")]
                result.setdefault(name, []).append(events[:cut] + tail)
                print(f"R {arm} {name} {round_} {(time.monotonic() - began) * 1000:.0f} ms", flush=True)
                with contextlib.suppress(Exception):
                    context.close()
    Path(out).write_text(json.dumps(result), "utf-8")
    probes = []
    for file in trace.glob("*.jsonl"):
        for line in file.read_text("utf-8").splitlines():
            if '"probe"' in line:
                probes.append(json.loads(line)["detail"])
    for detail in [] if ERRORS else probes[: len(probes) // ROUNDS + 1]:
        detail["url"] = short(detail.get("url"))
        detail.pop("frameId", None)
        print("TRIAL channel " + json.dumps(detail))
    print("TRIAL " + json.dumps({"arm": arm, "scenarios": len(result), "channel rows": len(probes)}), flush=True)
    return 0


def compare(out: str, *pairs: str) -> int:
    """``pairs``: names of arms, two at a time; the results of an arm are ``<out>/<arm>.json``."""
    results = {arm: json.loads((Path(out) / (arm + ".json")).read_text("utf-8")) for arm in ARMS if (Path(out) / (arm + ".json")).exists()}
    for left, right in zip(pairs[::2], pairs[1::2]):
        if left not in results or right not in results:
            print("TRIAL " + json.dumps({"compare": [left, right], "missing": [a for a in (left, right) if a not in results]}))
            continue
        for name in SCENARIOS:
            first, second = results[left].get(name, []), results[right].get(name, [])
            orders = [sorted(set(map(tuple, side))) for side in (first, second)]
            multisets = [sorted({tuple(sorted(run_)) for run_ in side}) for side in (first, second)]
            verdict = "uguale" if orders[0] == orders[1] else "uguale, altro ordine" if multisets[0] == multisets[1] else "diversa"
            print("TRIAL " + json.dumps({"scenario": name, "of": [left, right], "verdict": verdict}))
            if len(first) > ROUNDS:
                for arm, side in ((left, first), (right, second)):
                    print("TRIAL " + json.dumps({"counts of": name, "arm": arm, "rounds": len(side),
                                                 "raised": sum(any(e.startswith("= raised") for e in events) for events in side)}))
            if verdict == "uguale":
                continue
            # the lines that one arm is told and the other is not, with how many times in each of its rounds
            for event in sorted({event for events in first + second for event in events}):
                told = [",".join(str(events.count(event)) for events in side) for side in (first, second)]
                if sorted(told[0].split(",")) != sorted(told[1].split(",")):
                    print(f"TRIAL diff {name} | {left} {told[0]} | {right} {told[1]} | {event}")
            for arm, side in ((left, first), (right, second)):
                for round_, events in enumerate(side):
                    for at, event in enumerate(events):
                        print(f"TRIAL {name} {arm} r{round_} {at:02d} {event}")
    for arm, result in results.items():
        for events in result.get("first", []):
            print("TRIAL " + json.dumps({"first of": arm, "said": [e for e in events if e.startswith("=")]}))
    return 0


def tally(out: str, *arms: str) -> int:
    """Every scene of a failed navigation, line by line: in how many rounds each arm is told a line how many times; how many times an error is
    given before the ``navigated`` of the page that failed; and every order the rounds came in, with how many rounds had it. The console is
    left out."""
    results = {arm: json.loads((Path(out) / (arm + ".json")).read_text("utf-8")) for arm in arms}

    def kept(events):
        return [e for e in events if not e.startswith("console ")]

    for name in ERROR_SCENES:
        runs = {arm: [kept(events) for events in results[arm].get(name, [])] for arm in arms}
        print("TRIAL " + json.dumps({"errors of": name, "rounds": {arm: len(side) for arm, side in runs.items()}}))
        for line in sorted({e for side in runs.values() for events in side for e in events}):
            told = {}
            for arm, side in runs.items():
                times = Counter(events.count(line) for events in side)
                told[arm] = " ".join(f"{n}x{times[n]}" for n in sorted(times))
            mark = "same" if len(set(told.values())) == 1 else "DIFF"
            print(f"TRIAL count {name} | {mark} | " + " | ".join(f"{arm} {told[arm]}" for arm in arms) + f" | {line}")
        for arm, side in runs.items():
            before, after = Counter(), Counter()
            for events in side:
                seen = 0
                for event in events:
                    if event.startswith("navigated main ") and not event.endswith(("/plain", "/a")):
                        seen += 1
                    elif event.startswith("=") and " raised" in event:
                        word = event[2:].split(" raised")[0]
                        (after if seen else before)[word] += 1
                        seen = 0
            print("TRIAL " + json.dumps({"errors of": name, "arm": arm, "error given before navigated": dict(before), "after it": dict(after)}))
            for order, times in Counter(tuple(events) for events in side).most_common():
                print(f"TRIAL order {name} {arm} x{times} | " + " | ".join(e[:70] for e in order))
    return 0


if __name__ == "__main__":
    what, *rest = sys.argv[1:]
    sys.exit({"copy": copy, "run": run, "compare": compare, "tally": tally}[what](*rest))

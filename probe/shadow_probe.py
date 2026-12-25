"""F386 probe (never merged): the new Juggler FrameTree.js inside the candidate D4b, read on the real engine.

Arms: base (D4b as built), new (D4b with the new FrameTree.js), chrome (the new one with the native getter's result
thrown away, because D4b's native getter is still hooked in C++ and would answer before the new chrome path does).
"""
import hashlib
import json
import os
import pathlib
import shutil
import struct
import sys
import threading
import time
import traceback
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_SHA = "e48899088570306d12fb1a6262d6d323aba2b1fdec071ea2181fe438f86592cd"
NATIVE_FIRST = "native.call(element) ?? closedRootOf(element)"


def read_jar(jar):
    """Entries of Mozilla's optimized jar: the central directory comes first, so zipfile refuses it."""
    data = jar.read_bytes()
    end = data.rfind(b"PK\x05\x06")
    count, _, at = struct.unpack_from("<HII", data, end + 10)
    entries = {}
    for _ in range(count):
        method, = struct.unpack_from("<H", data, at + 10)
        size, = struct.unpack_from("<I", data, at + 20)
        n, extra, comment = struct.unpack_from("<HHH", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        name = data[at + 46:at + 46 + n].decode("utf-8")
        ln, le = struct.unpack_from("<HH", data, local + 26)
        raw = data[local + 30 + ln + le:local + 30 + ln + le + size]
        entries[name] = zlib.decompress(raw, -15) if method == 8 else raw
        at += 46 + n + extra + comment
    return entries


def patch(engine_dir, arm):
    new = (pathlib.Path(__file__).parent / "FrameTree.js").read_text(encoding="utf-8").replace("\r\n", "\n")
    if arm == "chrome":
        assert new.count(NATIVE_FIRST) == 1
        new = new.replace(NATIVE_FIRST, "(native.call(element), null) ?? closedRootOf(element)")
    done = 0
    ff = pathlib.Path(engine_dir)
    for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
        entries = read_jar(jar)
        hit = False
        for entry in [e for e in entries if "juggler" in e and e.rsplit("/", 1)[-1] == "FrameTree.js"]:
            text = entries[entry].decode("utf-8").replace("\r\n", "\n")
            sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            assert sha == BASE_SHA, "the packaged FrameTree.js is not the base one: %s %s" % (entry, sha)
            entries[entry] = new.encode("utf-8")
            done += 1
            hit = True
        if hit:
            with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
                for entry, body in entries.items():
                    if not (entry.startswith("jsloader/") and "juggler" in entry):
                        out.writestr(entry, body)
    print("patched", arm, done, flush=True)
    assert done == 1


BODY = """<div id=host></div><div id=open></div><div id=none></div><video id=v controls></video>
<details id=d><summary>s</summary>x</details>
<script>(() => {
const r = document.getElementById('host').attachShadow({mode:'closed'});
r.innerHTML = '<span id=in>closed-text</span><div id=h2></div>';
r.getElementById('h2').attachShadow({mode:'closed'}).innerHTML = '<b>deep</b>';
document.getElementById('open').attachShadow({mode:'open'}).innerHTML = '<i>o</i>';
})()</script>"""

# What the PAGE reads, written by the page's own script: it must be the same in every arm.
PAGE = """<script>
document.addEventListener('p-reopen', () => { document.open(); document.write(REOPENED); document.close(); });
window.openOrClosedShadowRoot = () => 'mine';
const say = (name, value) => document.documentElement.setAttribute(name, value);
document.addEventListener('p-fp', () => {
  const g = Object.getOwnPropertyDescriptor(Element.prototype, 'shadowRoot');
  say('data-fp', JSON.stringify({g: String(g.get), s: String(g.set), e: g.enumerable, c: g.configurable,
    n: Object.getOwnPropertyNames(Element.prototype).join(), w: Object.getOwnPropertyNames(window).join(),
    closed: String(document.getElementById('host').shadowRoot),
    open: document.getElementById('open').shadowRoot.mode, t: openOrClosedShadowRoot()}));
});
document.addEventListener('p-freeze', () => Object.freeze(Element.prototype));
document.addEventListener('p-mk', () => {
  const f = document.createElement('iframe'); f.id = 'gc'; f.name = 'gc'; f.src = '/child';
  f.onload = () => { window.ref = new WeakRef(f.contentDocument); say('data-gc', 'made'); };
  document.body.appendChild(f);
});
document.addEventListener('p-rm', () => document.getElementById('gc').remove());
document.addEventListener('p-deref', () => say('data-gc', window.ref.deref() ? 'alive' : 'gone'));
</script>"""

READ = """(() => {
  const $ = id => document.getElementById(id);
  const d = Object.getOwnPropertyDescriptor(Element.prototype, 'shadowRoot');
  const root = $('host').shadowRoot;
  const h2 = root && root.getElementById('h2').shadowRoot;
  return JSON.stringify({
    fn: typeof openOrClosedShadowRoot, ownGetter: !String(d.get).includes('[native code]'),
    mode: root && root.mode, text: root && root.querySelector('#in').textContent, deep: h2 && h2.textContent,
    open: $('open').shadowRoot && $('open').shadowRoot.mode,
    none: $('none').shadowRoot, v: $('v').shadowRoot, d: $('d').shadowRoot,
    own: typeof openOrClosedShadowRoot === 'function' ? openOrClosedShadowRoot($('host')).mode : null,
  });
})()"""

FROM_CHILD = """(() => {
  const h = top.document.getElementById('host');
  const attr = h.shadowRoot && h.shadowRoot.mode;
  if (typeof openOrClosedShadowRoot !== 'function') return JSON.stringify({attr});
  const r = openOrClosedShadowRoot(h);
  let bad = 'no-throw';
  try { openOrClosedShadowRoot({}); } catch (e) { bad = e.name; }
  return JSON.stringify({attr, fn: r && r.mode, text: r && r.querySelector('#in').textContent,
    v: openOrClosedShadowRoot(top.document.getElementById('v')), bad});
})()"""

REACH_TOP = "(() => { try { return top.document ? 'reachable' : 'null'; } catch (e) { return e.name; } })()"


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        port = self.server.server_address[1]
        path = self.path.split("?")[0]
        if path == "/child":
            html = "<!doctype html><meta charset=utf-8><body>" + BODY
        elif path in ("/", "/frozen", "/next"):
            head = "<script>Object.freeze(Element.prototype)</script>" if path == "/frozen" else ""
            frames = ""
            if path == "/":
                srcdoc = BODY.replace("&", "&amp;").replace('"', "&quot;")
                frames = ('<iframe name=same src="/child"></iframe>'
                          '<iframe name=cross src="http://localhost:%d/child"></iframe>'
                          '<iframe name=sbx sandbox="allow-scripts" src="/child"></iframe>'
                          '<iframe name=sd srcdoc="%s"></iframe>' % (port, srcdoc))
            html = "<!doctype html><meta charset=utf-8>" + head + "<body>" + BODY + PAGE.replace("REOPENED", json.dumps("<!doctype html><body>" + BODY).replace("</", "<\\/")) + frames
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def run(arm, binary):
    from invisible_playwright import InvisiblePlaywright

    server = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    out = {}

    def note(name, make):
        try:
            out[name] = make()
        except Exception as error:  # a probe: every failure is a reading
            out[name] = "ERR %s: %s" % (type(error).__name__, str(error).split("\n")[0][:200])
            traceback.print_exc()
        print("%s %s = %s" % (arm, name, str(out[name])[:600]), flush=True)

    with InvisiblePlaywright(seed=42, binary_path=binary, humanize=False, headless=True) as browser:
        page = browser.new_page()
        client = page._impl_obj._connection._transport._server

        def world(frame, expression):
            dispatcher = client._objects[frame._impl_obj._guid]
            return dispatcher.page.injected.evaluate(dispatcher.frame_id, expression)

        def send(event):
            page.evaluate("name => { document.dispatchEvent(new Event(name)); }", event)

        def fingerprint():
            send("p-fp")
            return page.locator("html").get_attribute("data-fp")

        page.goto(base + "/")
        page.wait_for_load_state("load")
        time.sleep(1)
        note("load", lambda: world(page.main_frame, READ))
        note("page_fp", fingerprint)
        note("locator_closed", lambda: page.locator("#in").first.text_content(timeout=5000))
        note("locator_deep", lambda: page.locator("b").first.text_content(timeout=5000))
        note("content_has_closed", lambda: "closed-text" in page.content())
        note("content_sha", lambda: hashlib.sha256(
            page.content().replace(str(server.server_address[1]), "PORT").encode()).hexdigest()[:16])
        for name in ("same", "cross", "sbx", "sd"):
            note("frame_" + name, lambda name=name: world(page.frame(name=name), READ))
            note("top_from_" + name, lambda name=name: world(page.frame(name=name), REACH_TOP))
        note("child_reads_top", lambda: world(page.frame(name="same"), FROM_CHILD))

        send("p-freeze")
        note("frozen_after", lambda: world(page.main_frame, READ))
        note("page_fp_frozen", fingerprint)

        send("p-reopen")
        time.sleep(1)
        note("document_open", lambda: world(page.main_frame, READ))

        page.goto(base + "/next")
        note("navigation", lambda: world(page.main_frame, READ))
        page.goto(base + "/frozen")
        note("frozen_in_head", lambda: world(page.main_frame, READ))

        def removed_frame():
            page.goto(base + "/next")
            send("p-mk")
            page.wait_for_selector("html[data-gc=made]", state="attached", timeout=10000)
            time.sleep(1)
            child = page.frame(name="gc")
            world(child, READ)
            world(child, FROM_CHILD)
            send("p-rm")
            seen = []
            for _ in range(5):
                page.request_gc()
                time.sleep(0.5)
                send("p-deref")
                seen.append(page.locator("html").get_attribute("data-gc"))
                if seen[-1] == "gone":
                    break
            print(arm, "removed_frame readings", seen, flush=True)
            return seen[-1]

        note("removed_frame", removed_frame)
    server.shutdown()
    pathlib.Path(os.environ.get("PROBE_OUT", ".")).mkdir(parents=True, exist_ok=True)
    (pathlib.Path(os.environ.get("PROBE_OUT", ".")) / (arm + ".json")).write_text(json.dumps(out, indent=1))


def judge(folder):
    arms = {arm: json.loads((pathlib.Path(folder) / (arm + ".json")).read_text()) for arm in ("base", "new", "chrome")}
    bad = []
    for arm in ("new", "chrome"):
        for key, value in arms[arm].items():
            if key in ("load", "frozen_after", "document_open", "navigation", "frozen_in_head") or key.startswith("frame_"):
                want = {"fn": "function", "ownGetter": True, "mode": "closed", "text": "closed-text", "deep": "deep",
                        "open": "open", "none": None, "v": None, "d": None, "own": "closed"}
                if str(value).startswith("ERR") or json.loads(value) != want:
                    bad.append("%s %s: %s" % (arm, key, value))
            elif key == "child_reads_top":
                got = {} if str(value).startswith("ERR") else json.loads(value)
                if (got.get("fn"), got.get("text"), got.get("v"), got.get("bad")) != ("closed", "closed-text", None, "TypeError"):
                    bad.append("%s %s: %s" % (arm, key, value))
            elif value != arms["base"].get(key):
                bad.append("%s %s differs from base: %s | %s" % (arm, key, str(value)[:200], str(arms["base"].get(key))[:200]))
    for line in bad:
        print("NOT AS WANTED:", line)
    print("VERDICT:", "OK" if not bad else "%d readings not as wanted" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1] == "patch":
        patch(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3])
    else:
        sys.exit(judge(sys.argv[2]))

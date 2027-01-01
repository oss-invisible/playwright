"""Which documents of a page the engine tells the client the DOMContentLoaded and the load of, with copies of it.

``documents.py <folder of the copies> <copy>...``. Every scene runs twice on each copy: ``light``, where the client only
listens to events of its own and asks the page nothing, and ``awake``, where it listens to the console and asks one
question first, so that the agents of the content are there. Lines: ``DOCS <copy> <mode> <scene> <what the client saw>``
and, for every frame the pipe spoke of, ``DOCS <copy> <mode> <scene> pipe <top|sub> <tokens>``, in the order received:
``C:<path>#<load|made|bfcache>`` a commit (by the kind of its navigation id), ``D`` DOMContentLoaded, ``L`` load, ``A`` a navigation that ended in nothing.
"""
from __future__ import annotations

import socket
import sys
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frames_events import launched  # noqa: E402

ROUNDS = 2
HEAD = "<!doctype html><meta charset=utf-8>"
WAIT_MS = 5000
AFTER_LOAD = "<script>addEventListener('load',()=>setTimeout(()=>{%s},200));</script>"


def dead_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def pages(dead):
    gone = "http://127.0.0.1:%d/" % dead
    return {
        "/leaf": "<p>leaf</p>",
        "/docs": ("<iframe name=bare></iframe><iframe name=ab src=about:blank></iframe><iframe name=sd srcdoc='<p>x</p>'></iframe>"
                  "<iframe name=js src=\"javascript:'<p>js</p>'\"></iframe><iframe name=err src='%s'></iframe>"
                  "<iframe name=ok src=/leaf></iframe>" % gone),
        "/opened": "<iframe name=o src=/leaf></iframe>" + AFTER_LOAD % (
            "const d=frames[0].document;d.open();d.write('<p>again</p>');d.close();"
            "setTimeout(()=>{document.open();document.write('<p>top again</p>');document.close();},300);"),
        "/jsurl": "<iframe name=j src=/leaf></iframe>" + AFTER_LOAD % (
            "frames[0].location.href=\"javascript:'<p>jsframe</p>'\";"
            "setTimeout(()=>{location.href=\"javascript:'<p>jsmain</p>'\";},300);"),
        "/errored": "<iframe name=e src=/leaf></iframe>" + AFTER_LOAD % (
            "frames[0].location.href='%s';setTimeout(()=>{location.href='%s';},700);" % (gone, gone)),
        "/framed": "<iframe name=w src=/leaf></iframe>",
        "/kept": "<script>addEventListener('pageshow',e=>{window.restored=e.persisted});</script><p>kept</p>",
    }


def site(dead):
    served = pages(dead)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            body = served.get(path)
            data = ((HEAD + body) if body is not None else "").encode()
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if path != "/kept":
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % server.server_port


class Pipe:
    """Every document event of the engine, frame by frame, as received."""

    def __init__(self):
        self.lock, self.frames = threading.Lock(), {}

    def take_event(self, key, method, params):
        with self.lock:
            tokens = self.frames.setdefault(key, [])
            if method == "Page.navigationCommitted":
                url = params.get("url") or ""
                parts = urlsplit(url)
                ident = str(params.get("navigationId") or "")
                kind = next((k for k in ("bfcache", "made") if ident.startswith("nav-%s-" % k)), "load")
                tokens.append("C:%s#%s" % (parts.path if parts.scheme == "http" else url[:11], kind))
            elif method == "Page.navigationAborted":
                tokens.append("A")
            elif params.get("name") in ("DOMContentLoaded", "load"):
                tokens.append("D" if params["name"] == "DOMContentLoaded" else "L")

    def take(self):
        with self.lock:
            frames, self.frames = self.frames, {}
        return sorted(("top" if str(key[2]).startswith("mainframe-") else "sub", " ".join(tokens))
                      for key, tokens in frames.items() if tokens)


def watch_pipe():
    from invisible_core.juggler.connection import Connection

    pipe, carried = Pipe(), Connection.dispatch_event

    def dispatch_event(connection, method, params, session):
        if method in ("Page.navigationCommitted", "Page.navigationAborted", "Page.eventFired"):
            pipe.take_event((id(connection), str(session), params.get("frameId")), method, params)
        return carried(connection, method, params, session)

    Connection.dispatch_event = dispatch_event
    return pipe


def tried(of):
    try:
        of()
        return "ok"
    except Exception as error:  # noqa: BLE001
        return "%s(%s)" % (type(error).__name__, str(error).partition("\n")[0][:80])


def goto(page, url, **more):
    return tried(lambda: page.goto(url, timeout=WAIT_MS, **more))


def frames_loaded(page):
    return " ".join("%s=%s" % (f.name or "?", tried(lambda: f.wait_for_load_state("load", timeout=WAIT_MS)))
                    for f in page.frames[1:])


def docs(page, base):
    said = ["goto=" + goto(page, base + "/docs")]
    page.wait_for_timeout(1500)
    said.append(frames_loaded(page))
    return said


def blank(page, base):
    said = [goto(page, "about:blank"), goto(page, base + "/leaf"), goto(page, "about:blank")]
    page.wait_for_timeout(800)
    return said


def waits(path):
    def scene(page, base):
        said = ["goto=" + goto(page, base + path)]
        page.wait_for_timeout(2500)
        said.append("load=" + tried(lambda: page.wait_for_load_state("load", timeout=WAIT_MS)))
        said.append(frames_loaded(page))
        return said
    return scene


def error_direct(page, base):
    said = ["goto=" + goto(page, "http://127.0.0.1:%d/" % DEAD)]
    page.wait_for_timeout(1500)
    return said


def written(state):
    def scene(page, base):
        said = ["goto=" + goto(page, base + "/leaf")]
        said.append("set=" + tried(lambda: page.set_content("<p>s</p>", wait_until=state, timeout=WAIT_MS)))
        page.wait_for_timeout(800)
        return said
    return scene


def written_first(page, base):
    said = ["set=" + tried(lambda: page.set_content("<p>s</p>", timeout=WAIT_MS))]
    page.wait_for_timeout(800)
    return said


def written_frame(page, base):
    said = ["goto=" + goto(page, base + "/framed")]
    frame = page.frames[-1]
    said.append("set=" + tried(lambda: frame.set_content("<p>s</p>", timeout=WAIT_MS)))
    page.wait_for_timeout(800)
    return said


def restore(page, base):
    said = ["goto=" + goto(page, base + "/kept"), goto(page, base + "/leaf")]
    page.wait_for_timeout(500)
    said.append("back=" + tried(lambda: page.go_back(wait_until="load", timeout=WAIT_MS)))
    page.wait_for_timeout(800)
    said.append("persisted=%s" % page.evaluate("window.restored"))
    return said


SCENES = {"docs": docs, "blank": blank, "opened": waits("/opened"), "jsurl": waits("/jsurl"), "errored": waits("/errored"),
          "error_direct": error_direct, "set_load": written("load"), "set_dcl": written("domcontentloaded"),
          "set_first": written_first, "set_frame": written_frame, "restore": restore}
DEAD = 0


def run(browser, base, scene, mode, pipe):
    page = browser.new_page()
    said, heard = [], []
    try:
        page.set_default_timeout(WAIT_MS)
        if mode == "awake":
            page.on("console", lambda _: None)
            page.evaluate("1")
        page.on("domcontentloaded", lambda _: heard.append("DCL"))
        page.on("load", lambda _: heard.append("LOAD"))
        pipe.take()
        said = SCENES[scene](page, base)
    except Exception as error:  # noqa: BLE001
        said.append("ERROR " + type(error).__name__)
    rows = pipe.take()
    heard_now = Counter(heard)
    try:
        page.close()
    except Exception:  # noqa: BLE001
        pass
    return " ".join(said) + " client:DCL=%d,LOAD=%d" % (heard_now["DCL"], heard_now["LOAD"]), rows


def main():
    global DEAD
    folder, copies = Path(sys.argv[1]), sys.argv[2:]
    exe = "firefox.exe" if sys.platform == "win32" else "firefox"
    DEAD = dead_port()
    base = site(DEAD)
    pipe = watch_pipe()
    for copy in copies:
        try:
            with launched(copy, folder, exe) as browser:
                for mode in ("light", "awake"):
                    for scene in SCENES:
                        saw, piped = Counter(), Counter()
                        for _ in range(ROUNDS):
                            said, rows = run(browser, base, scene, mode, pipe)
                            saw[said] += 1
                            piped.update(rows)
                        for said, times in saw.most_common():
                            print("DOCS %s %s %s x%d %s" % (copy, mode, scene, times, said), flush=True)
                        for (which, tokens), times in sorted(piped.items()):
                            print("DOCS %s %s %s pipe x%d %s %s" % (copy, mode, scene, times, which, tokens), flush=True)
        except Exception as error:  # noqa: BLE001
            print("DOCS launch %s %s" % (copy, type(error).__name__), flush=True)


if __name__ == "__main__":
    main()

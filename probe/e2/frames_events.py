"""The events a client hears of a page with frames, and ``page.frames`` after it, with two copies of the engine.

``frames_events.py <folder of the copies> <copy> <copy>``. Each scene is loaded ROUNDS times with each copy. Lines: ``EVENTS <scene> <copy>
x<times> <sequence>`` for every distinct sequence, then ``SAME`` or ``DIFF`` per scene. A sequence holds numbers of frames, names and paths of
the pages of this file only; of an error only its type leaves the machine (the copies run texts that are not published).
"""
from __future__ import annotations

import os
import sys
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROUNDS = 5
SETTLE_MS = 1500
HEAD = "<!doctype html><meta charset=utf-8>"


def scenes(port):
    other = "http://127.0.0.2:%d" % port
    append = "const f=document.createElement('iframe');f.name='%s';%sdocument.body.appendChild(f);"
    return {
        "many": "".join("<iframe name=f%d src=/leaf?%d></iframe>" % (i, i) for i in range(20)),
        "nested": "<iframe name=a src=/mid></iframe><iframe name=b src=/leaf></iframe><iframe name=c src='%s/mid'></iframe>" % other,
        "script": "<body><script>{%s}{%s}{%sf.remove();}</script><p>end</p>" % (
            append % ("blank", ""), append % ("sourced", "f.src='/leaf';"), append % ("gone", "f.src='/leaf';")),
        "handlers": "<iframe name=first src=/leaf></iframe><script>addEventListener('DOMContentLoaded',()=>{%s});addEventListener('load',()=>{%s});</script>" % (
            append % ("at_dcl", "f.src='/leaf';"), append % ("at_load", "f.src='/leaf';")),
        "pushed": "<iframe name=p src=/leaf></iframe><script>history.pushState({},'','/pushed');</script>",
        "hashed": "<iframe name=h src=/leaf></iframe><script>location.hash='here';</script><p>end</p>",
        "removed": "<iframe name=r1 src=/leaf></iframe><iframe name=r2 src='%s/leaf'></iframe><script>document.querySelector('[name=r1]').remove();</script><iframe name=r3 src=/leaf></iframe>" % other,
        "srcless": "<iframe name=s></iframe><iframe name=t srcdoc='<p>x</p>'></iframe><script>frames[0].document.body.textContent='written';</script>",
    }


def site():
    pages = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            body = {"/leaf": HEAD + "<p>leaf</p>", "/mid": HEAD + "<iframe name=m src=/leaf></iframe>"}.get(path)
            if body is None:
                body = pages.get(path)
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len((body or "").encode())))
            self.end_headers()
            self.wfile.write((body or "").encode())

    server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name, body in scenes(server.server_port).items():
        pages["/" + name] = HEAD + body
    return server, "http://127.0.0.1:%d" % server.server_port, list(scenes(server.server_port))


def path_of(url):
    parts = urlsplit(url)
    if parts.scheme != "http":
        return url[:20]
    return ("b:" if parts.hostname == "127.0.0.2" else "") + parts.path + ("#" + parts.fragment if parts.fragment else "")


def visit(browser, url, scene):
    page = browser.new_page()
    said, numbers = [], {}

    def number(frame):
        if frame == page.main_frame:
            return "top"
        return numbers.setdefault(frame, "f%d" % len(numbers))

    page.on("frameattached", lambda f: said.append("+" + number(f)))
    page.on("framenavigated", lambda f: said.append("n:%s:%s" % (number(f), path_of(f.url))))
    page.on("framedetached", lambda f: said.append("-" + number(f)))
    page.on("domcontentloaded", lambda _: said.append("DCL"))
    page.on("load", lambda _: said.append("LOAD"))
    try:
        page.goto(url)
        at_once = []
        for frame in page.frames:           # asked right after the goto: a frame the client was told of answers
            try:
                frame.evaluate("1")
                at_once.append("ok")
            except Exception as error:  # noqa: BLE001
                at_once.append(type(error).__name__)
        page.wait_for_timeout(SETTLE_MS)
        said.append("| url:" + path_of(page.url))
        said.append("| at once:" + ",".join(sorted(Counter(at_once))))
        for frame in page.frames:
            try:
                there = path_of(frame.evaluate("location.href"))
            except Exception as error:  # noqa: BLE001
                there = type(error).__name__
            parent = frame.parent_frame
            said.append("| %s[%s]<%s %s=%s" % (number(frame), frame.name, "-" if parent is None else number(parent), path_of(frame.url), there))
        for scene_path in ("/pushed", "/hashed"):
            if scene_path == "/" + scene:
                page.wait_for_url(lambda u: path_of(u) in ("/pushed", "/hashed#here"), timeout=5000)
                said.append("| wait_for_url ok")
    except Exception as error:  # noqa: BLE001
        said.append("ERROR " + type(error).__name__)
    finally:
        page.close()
    return " ".join(said)


def main():
    from invisible_playwright import InvisiblePlaywright

    folder, copies = Path(sys.argv[1]), sys.argv[2:]
    exe = "firefox.exe" if sys.platform == "win32" else "firefox"
    server, base, names = site()
    heard = {}
    for copy in copies:
        os.environ["INVISIBLE_SEAL_FILE"] = str(folder / ("%s.seal.json" % copy))
        try:
            with InvisiblePlaywright(seed=4321, binary_path=str(folder / copy / exe), headless=True) as browser:
                for name in names:
                    heard[name, copy] = Counter(visit(browser, "%s/%s" % (base, name), name) for _ in range(ROUNDS))
        except Exception as error:  # noqa: BLE001
            print("EVENTS launch", copy, type(error).__name__)
    for name in names:
        for copy in copies:
            for sequence, times in heard.get((name, copy), Counter()).most_common():
                print("EVENTS %s %s x%d %s" % (name, copy, times, sequence))
        kinds = [set(heard.get((name, copy), ())) for copy in copies]
        print("EVENTS %s %s" % (name, "SAME" if kinds[0] == kinds[-1] and kinds[0] else "DIFF"))
    server.shutdown()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()

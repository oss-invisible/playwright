"""Diagnostic only (throwaway branch): does a popup's wait_until="load" return on the load of the about:blank it left?"""
import collections, http.server, itertools, json, os, subprocess, sys, threading, time, traceback

SECONDS, WORKERS = 330, 4
OPENER = """<!doctype html><title>opener</title>
<button id=popup>popup</button><button id=alone>alone</button>
<script>
const other = 'http://127.0.0.2:' + location.port + '/popup';
document.getElementById('popup').onclick = () => { const blank = window.open(); blank.location = other; };
document.getElementById('alone').onclick = () => window.open(other, '_blank', 'noopener');
</script>"""
POPUP = """<!doctype html><title>popup</title>
<script>window.__first = 1;</script>
<iframe></iframe>
<script>document.querySelector('iframe').src = 'http://127.0.0.1:' + location.port + '/frame';</script>"""
FRAME = "<!doctype html><title>frame</title><script>window.__first = 1;</script>"


class Sites(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"/popup": POPUP, "/frame": FRAME}.get(self.path, OPENER).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


WIRE = collections.deque(maxlen=4000)
ORDER = itertools.count()


def record_wire():
    import invisible_core.juggler.connection as connection
    real = connection.json

    class Recording:
        def __getattr__(self, name):
            return getattr(real, name)

        def loads(self, *a, **k):
            msg = real.loads(*a, **k)
            method = str(msg.get("method", ""))
            if method.startswith(("Page.", "Browser.attachedToTarget", "Runtime.executionContext")):
                p = msg.get("params") or {}
                keep = {key: p[key] for key in ("frameId", "parentFrameId", "name", "url", "navigationId", "executionContextId") if key in p}
                if "auxData" in p:
                    keep["ctxFrame"] = p["auxData"].get("frameId")
                WIRE.append((next(ORDER), round(time.monotonic(), 4), str(msg.get("sessionId", ""))[-6:], method, keep))
            return msg

    connection.json = Recording()


def analyse(wire):
    """The popup is the session that commits /popup. A document says DOMContentLoaded before load: a load after the commit
    with no DOMContentLoaded since it is of the document the frame left."""
    for i, (_, _, session, method, p) in enumerate(wire):
        if method == "Page.navigationCommitted" and str(p.get("url", "")).endswith("/popup"):
            for _, _, s2, m2, p2 in wire[i + 1:]:
                if s2 == session and m2 == "Page.eventFired" and p2.get("frameId") == p.get("frameId"):
                    return session, p2.get("name") == "load"
            return session, False
    return None, False


def show(wire, session):
    base = wire[0][1] if wire else 0
    for n, t, s, method, p in wire:
        if session is None or s == session or method == "Browser.attachedToTarget":
            print("    %d +%.4f %s %s %s" % (n, t - base, s, method, json.dumps(p)[:170]))


def worker(label, number):
    record_wire()
    from invisible_playwright import InvisiblePlaywright
    server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Sites)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = "http://127.0.0.1:%d/" % server.server_address[1]
    kwargs = {"binary_path": os.environ["ENGINE"]} if os.environ.get("ENGINE") else {}
    count, shown, end = collections.Counter(), 0, time.monotonic() + SECONDS
    while time.monotonic() < end:
        try:
            with InvisiblePlaywright(seed=5150, headless=True, locale="it-IT", timezone="Europe/Rome",
                                     extra_prefs={"dom.user_activation.transient.timeout": 0}, **kwargs) as browser:
                context = browser.new_context(locale="de-DE", timezone_id="Asia/Tokyo")
                page = context.new_page()
                page.goto(address)
                for button in ("popup", "alone"):
                    WIRE.clear()
                    with context.expect_page() as opened:
                        page.click("#" + button)
                    popup = opened.value
                    popup.wait_for_url("**/popup", wait_until="load")
                    popup.wait_for_function("() => window.frames[0] && window.__first")
                    found = any(f.url.endswith("/frame") for f in popup.frames)
                    time.sleep(1.0)
                    wire = list(WIRE)
                    session, stale = analyse(wire)
                    count[button, "runs"] += 1
                    count[button, "no_frame"] += not found
                    count[button, "stale_load"] += stale
                    if (not found or stale) and shown < 3:
                        shown += 1
                        print("CASE %s worker=%d button=%s no_frame=%s stale_load=%s" % (label, number, button, not found, stale))
                        show(wire, session)
                context.close()
        except Exception:
            count["error"] += 1
            if count["error"] <= 2:
                traceback.print_exc()
    server.shutdown()
    print("COUNT " + json.dumps({" ".join(k) if isinstance(k, tuple) else k: v for k, v in count.items()}), flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 2:
        worker(sys.argv[1], int(sys.argv[2]))
    else:
        procs = [subprocess.Popen([sys.executable, "-u", __file__, sys.argv[1], str(n)], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True) for n in range(WORKERS)]
        total = collections.Counter()
        for p in procs:
            out = p.communicate(timeout=SECONDS + 90)[0]
            print(out)
            for line in out.splitlines():
                if line.startswith("COUNT "):
                    total.update(json.loads(line[6:]))
        print("SUM " + sys.argv[1] + " " + json.dumps(total))

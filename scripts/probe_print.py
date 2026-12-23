"""Probe (not part of the suite): who makes a page that calls window.print() after its load read visibilityState 'hidden'. One reading per launch, variants of our browser against stock."""
import http.server, os, tempfile, threading, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

PAGE = (b"<script>function e(n){navigator.sendBeacon('/ev/'+n+'?'+Math.round(performance.now()))}"
        b"e('start-'+document.visibilityState+'-focus-'+document.hasFocus()+'-size-'+outerWidth+'x'+outerHeight+'-at-'+screenX+','+screenY);"
        b"['beforeprint','afterprint','blur','focus','resize','pagehide'].forEach(function(n){addEventListener(n,function(){e(n)})});"
        b"document.addEventListener('visibilitychange',function(){e('visibility-'+document.visibilityState)});"
        b"addEventListener('load',function(){fetch('/go').then(function(){e('before');window.print();e('returned')})})</script>")
READINGS = 10
# The page and the worker of the row print-after-load of tests/_broken_sites.py, byte for byte.
_PRINT_AFTER_LOAD = ("<script>function e(n){navigator.sendBeacon('/ev/'+n)}"
                     "addEventListener('beforeprint',function(){e('beforeprint');e(matchMedia('print').matches?'media-print':'media-screen')});"
                     "addEventListener('afterprint',function(){e('afterprint')});addEventListener('blur',function(){e('blur')});"
                     "document.addEventListener('visibilitychange',function(){e('visibility-'+document.visibilityState)});"
                     "var w=new Worker('/worker.js');w.onmessage=function(m){if(m.data==='ping')w.postMessage('pong')};"
                     "addEventListener('load',function(){fetch('/go').then(function(){w.postMessage('calling');e('before');window.print();e('returned')})})</script>")
_PRINT_WORKER = (b"var answered=false;function held(){return fetch('/held')}onmessage=function(m){if(m.data==='pong'){answered=true}else{"
                 b"held().then(function(){postMessage('ping');return held()}).then(function(){return fetch(answered?'/ev/running':'/ev/stopped')})}}")

seen = []
LEAVE = {"at_stopped": False}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self):
        if self.path.startswith("/ev/"):
            seen.append(self.path[4:])
            self.send_response(204)
            self.end_headers()
            return
        if self.path == "/held":
            time.sleep(1.0)
        body = {"/": PAGE, "/bench": _PRINT_AFTER_LOAD.encode(), "/worker.js": _PRINT_WORKER}.get(self.path, b"ok")
        self.send_response(200)
        self.send_header("Content-Type", "application/javascript" if self.path == "/worker.js" else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = answer

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.answer()


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % server.server_port


def read(page, path=""):
    del seen[:]
    page.goto(URL + path, wait_until="load", timeout=60000)
    if LEAVE["at_stopped"]:
        # as the bench does: the context is closed as soon as the worker said whether the document answers
        deadline = time.monotonic() + 30
        while not any(one in ("stopped", "running") for one in seen) and time.monotonic() < deadline:
            time.sleep(0.02)
    else:
        time.sleep(6)
    out = list(seen)
    return out


def ours(headless, prefs):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=headless, humanize=False, timezone="America/New_York", locale="en-US", extra_prefs=prefs) as browser:
        return read(browser.new_page())


def ours_persistent(which, prefs=None):
    """The launch of the bench: a persistent profile, whose window is already there, then the page of a new context (``which='new'``) or of that window."""
    from invisible_playwright import InvisiblePlaywright
    session = InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True, humanize=False, timezone="America/New_York", locale="en-US", extra_prefs=prefs,
                                  profile_dir=tempfile.mkdtemp(prefix="probe-print-"))
    with session as context:
        browser = context.browser
        session._patch_new_context_defaults(browser)
        if which == "new":
            return read(browser.new_context().new_page())
        return read(context.pages[0] if context.pages else context.new_page())


def stock_persistent(which):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        context = p.firefox.launch_persistent_context(tempfile.mkdtemp(prefix="probe-print-stock-"), headless=True)
        try:
            if which == "new":
                return read(context.browser.new_context().new_page())
            return read(context.pages[0] if context.pages else context.new_page())
        finally:
            context.close()


def reused(launch):
    """One browser for all the readings, a new context for each, as the bench runs its rows."""
    state = {}

    def run():
        if not state:
            state["browser"], state["close"] = launch()
        context = state["browser"].new_context()
        try:
            return read(context.new_page(), "bench")
        finally:
            context.close()

    return run


def ours_launch():
    from invisible_playwright import InvisiblePlaywright
    session = InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True, humanize=False, timezone="America/New_York", locale="en-US",
                                  profile_dir=tempfile.mkdtemp(prefix="probe-print-"))
    context = session.__enter__()
    session._patch_new_context_defaults(context.browser)
    return context.browser, lambda: session.__exit__(None, None, None)


def stock_launch():
    from playwright.sync_api import sync_playwright
    playwright = sync_playwright().start()
    context = playwright.firefox.launch_persistent_context(tempfile.mkdtemp(prefix="probe-print-stock-"), headless=True)
    return context.browser, lambda: (context.close(), playwright.stop())


def ours_bench_fresh():
    browser, close = ours_launch()
    try:
        return read(browser.new_context().new_page(), "bench")
    finally:
        close()


def stock(headless):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.firefox.launch(headless=headless)
        try:
            return read(browser.new_context().new_page())
        finally:
            browser.close()


VARIANTS = {
    "stock-reused-at-stopped": (reused(stock_launch), True),
    "ours-reused-at-stopped": (reused(ours_launch), True),
    "ours-reused-after-6s": (reused(ours_launch), False),
}

for name, (run, at_stopped) in VARIANTS.items():
    LEAVE["at_stopped"] = at_stopped
    count = Counter()
    # One thread for each variant: a sync Playwright left running in a thread refuses the next one in the same thread.
    thread = ThreadPoolExecutor(max_workers=1)
    for n in range(READINGS):
        try:
            got = thread.submit(run).result()
        except Exception as error:      # noqa: BLE001
            got = ["error-%s" % str(error).splitlines()[0][:200]]
        print("READING", name, n, got, flush=True)
        count[" ".join(one.split("?")[0] for one in got)] += 1
    hidden = sum(v for k, v in count.items() if "visibility-hidden" in k)
    print("TOTAL", name, "hidden", hidden, "of", READINGS, dict(count), flush=True)

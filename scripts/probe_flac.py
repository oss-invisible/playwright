"""Probe (not part of the suite): does the bar of a blocked popup take height from the page, ours with and without the default viewport, against the retail Firefox 159.0."""
import http.server, os, pathlib, sys, threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))

PAGE = (b"<!doctype html><title>bar</title><script>window.r=[];var h=[innerHeight,outerHeight];"
        b"addEventListener('resize',function(){window.r.push(innerHeight)});"
        b"window.done=new Promise(function(ok){addEventListener('load',function(){h=[innerHeight,outerHeight];fetch('/go').then(function(){"
        b"var w=window.open('/popup');setTimeout(function(){ok([w?'opened':'blocked',h[0],h[1],innerHeight,outerHeight,window.r.join()])},5000)})})})</script>")
READ = "window.done"
ASKED = []


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        ASKED.append(self.path)
        body = PAGE if self.path == "/" else b"<!doctype html><title>x</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % server.server_port


def ours(**page_args):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True, humanize=False, timezone="America/New_York", locale="en-US") as browser:
        page = browser.new_page(**page_args)
        page.goto(URL)
        return page.evaluate(READ)


def retail():
    import _retail_reference as reference
    with reference.RetailSession(reference.retail_executable(), 1.0) as session:
        session.call("content", "WebDriver:Navigate", {"url": URL})
        return session.call("content", "WebDriver:ExecuteScript", {"script": "return " + READ + ";", "args": []})["value"]


print("columns: popup, innerHeight and outerHeight at load, innerHeight and outerHeight after, resize events", flush=True)
for name, run in (("ours-default", ours), ("ours-no-viewport", lambda: ours(no_viewport=True)), ("retail", retail)):
    for n in range(3):
        del ASKED[:]
        try:
            got = run()
        except Exception as error:      # noqa: BLE001
            got = "error-%s" % str(error).splitlines()[0][:200]
        print("READING", name, n, got, "popup-asked=%d" % ASKED.count("/popup"), flush=True)

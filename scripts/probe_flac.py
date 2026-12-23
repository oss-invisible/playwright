"""Probe (not part of the suite): how often mediaCapabilities.decodingInfo of audio/flac reads unsupported, ours against the retail Firefox 159.0, one reading per launch."""
import http.server, os, pathlib, sys, tempfile, threading
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))

QUERY = "navigator.mediaCapabilities.decodingInfo({type:'file',audio:{contentType:'audio/flac',channels:'2',bitrate:128000,samplerate:48000}})"
READ = QUERY + ".then(function(r){return [r.supported,r.smooth,r.powerEfficient]},function(e){return String(e)})"
READINGS = 30


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b"<!doctype html><title>flac</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % server.server_port


def log_to(folder):
    os.environ["MOZ_LOG"] = "PlatformDecoderModule:4,sync"
    os.environ["MOZ_LOG_FILE"] = os.path.join(folder, "pdm")


def flac_lines(folder):
    out = []
    for path in pathlib.Path(folder).glob("pdm*"):
        out += ["%s %s" % (path.name, line) for line in path.read_text(errors="replace").splitlines() if "flac" in line.lower()]
    return out[:12]


def ours(folder):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True, humanize=False, timezone="America/New_York", locale="en-US") as browser:
        page = browser.new_page()
        page.goto(URL)
        return page.evaluate(READ)


def retail(folder):
    import _retail_reference as reference
    with reference.RetailSession(reference.retail_executable(), 1.0) as session:
        session.call("content", "WebDriver:Navigate", {"url": URL})
        return session.call("content", "WebDriver:ExecuteScript", {"script": "return " + READ + ";", "args": []})["value"]


for name, run in (("ours", ours), ("retail", retail)):
    count = Counter()
    for n in range(READINGS):
        folder = tempfile.mkdtemp(prefix="probe-flac-")
        log_to(folder)
        try:
            got = run(folder)
        except Exception as error:      # noqa: BLE001
            got = "error-%s" % str(error).splitlines()[0][:200]
        print("READING", name, n, got, flush=True)
        if str(got) != str([True, True, True]) or n == 0:
            for line in flac_lines(folder):
                print("LOG", name, n, line[:220], flush=True)
        count[str(got)] += 1
    print("TOTAL", name, dict(count), flush=True)

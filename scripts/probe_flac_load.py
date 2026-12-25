"""Probe (not part of the suite): decodingInfo of audio/flac on the first page of a new browser, six browsers launched together.

One round is six launches at once, two per side (the published 77, the engine 78 of the line, the retail Firefox 159.0), so
every side gets the same number of launches under the same load.
"""
import concurrent.futures, http.server, json, os, pathlib, random, subprocess, sys, tempfile, threading, time
from collections import Counter

SIDES = ("ours77", "ours78", "retail")
QUERY = "navigator.mediaCapabilities.decodingInfo({type:'file',audio:{contentType:'audio/flac',channels:'2',bitrate:128000,samplerate:48000}})"
READ = QUERY + ".then(function(r){return [r.supported,r.smooth,r.powerEfficient]},function(e){return String(e)})"
SEED = 56
BUDGET_S = 270
LAUNCH_TIMEOUT_S = 90
MARKS = ("Broadcast support", "Link result", "unable to load library")


def one(side, url):
    """One new browser, one page, one reading. Runs in a process of its own, with the interpreter of its side."""
    if side == "retail":
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))
        import _retail_reference as reference
        with reference.RetailSession(reference.retail_executable(), 1.0) as session:
            session.call("content", "WebDriver:Navigate", {"url": url})
            return session.call("content", "WebDriver:ExecuteScript", {"script": "return " + READ + ";", "args": []})["value"]
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=SEED, binary_path=os.environ["FF_" + side[-2:]], headless=True, humanize=False,
                             timezone="America/New_York", locale="en-US") as browser:
        page = browser.new_page()
        page.goto(url)
        return page.evaluate(READ)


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


def log_lines(folder):
    out = []
    for path in sorted(folder.glob("pdm*")):
        for line in path.read_text(errors="replace").splitlines():
            if any(mark in line for mark in MARKS) or "flac" in line.lower():
                out.append("%s %s" % (path.name, line[:700]))
    return out


def launch(side, url, folder):
    env = dict(os.environ, MOZ_LOG="PlatformDecoderModule:5,sync", MOZ_LOG_FILE=str(folder / "pdm"))
    if side == "ours78":
        env["INVISIBLE_SEAL_FILE"] = os.environ["SEAL_78"]
    python = os.environ["PY77"] if side == "ours77" else sys.executable
    try:
        done = subprocess.run([python, __file__, "one", side, url], env=env, capture_output=True, text=True, timeout=LAUNCH_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return "error-timeout"
    for line in done.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[7:])
    if not (folder.parent / ("shown-error-" + side)).exists():
        (folder.parent / ("shown-error-" + side)).touch()
        print("STDERR", side, done.stderr[-3000:], flush=True)
    return "error-%s" % (done.stderr.strip().splitlines() or ["no output"])[-1][:200]


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_port
    root = pathlib.Path(tempfile.gettempdir()) / "probe-flac"
    root.mkdir(exist_ok=True)
    counts = {side: Counter() for side in SIDES}
    shown = set()
    start = time.monotonic()
    number = 0
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        while time.monotonic() - start < BUDGET_S:
            number += 1
            batch = list(SIDES) * 2
            random.shuffle(batch)
            folders = [root / ("r%d-%d-%s" % (number, i, side)) for i, side in enumerate(batch)]
            for folder in folders:
                folder.mkdir()
            results = pool.map(launch, batch, [url] * 6, folders)
            for side, folder, got in zip(batch, folders, results):
                print("READING", side, number, json.dumps(got), flush=True)
                kind = "error" if isinstance(got, str) else ("false" if got[0] is not True else "true")
                counts[side][kind] += 1
                if kind != "error" and (kind == "false" or side not in shown):
                    for line in log_lines(folder)[:40]:
                        print("LOG", side, number, kind, line, flush=True)
                    shown.add(side)
                if kind != "false":
                    for path in folder.glob("pdm*"):
                        path.unlink()
            for side in SIDES:
                print("TOTAL", side, "rounds", number, json.dumps(counts[side]), flush=True)


if sys.argv[1:2] == ["one"]:
    print("RESULT " + json.dumps(one(sys.argv[2], sys.argv[3])), flush=True)
else:
    main()

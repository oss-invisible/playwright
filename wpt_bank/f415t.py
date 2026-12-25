"""Temporary, never merged: probe F415t. Where the millisecond per request goes, on the main thread of the parent.

After the load and one second, fetches one at a time. In a copy of the engine, Juggler carries a clock (ChromeUtils.now) around each step
it does for a request, and writes the samples to a file when the page asks for /f415-dump. Arms: a-asis, a-timed (the clock), c-nohook (no
hook per request), nocopy (no copy of the body for the client). All the arms in one job, in turns.
"""
import argparse
import contextlib
import json
import os
import queue
import statistics
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from f415 import patched_engine  # noqa: E402

PAGE = rb"""<!DOCTYPE html><meta charset=utf-8><title>f415t</title><body>t<script>
addEventListener('load', () => setTimeout(run, 1000));
async function run() {
  const q = new URLSearchParams(location.search), n = +q.get('n'), tag = q.get('tag');
  const get = async url => (await fetch(url)).arrayBuffer();
  performance.setResourceTimingBufferSize(2000);
  await get('/f415-start?' + tag);
  const rows = [];
  for (let i = 0; i < n; i++) {
    const path = '/x?' + tag + '-' + i;
    const t0 = performance.now();
    const response = await fetch(path);
    const t1 = performance.now();
    await response.arrayBuffer();
    rows.push([t0, t1, performance.now(), path]);
  }
  await get('/f415-dump?' + tag);
  const out = rows.map(([t0, t1, t2, path]) => {
    const e = performance.getEntriesByName(location.origin + path)[0];
    return {'fetch to response': t1 - t0, 'response to body': t2 - t1, 'fetch to startTime': e.startTime - t0,
            'startTime to requestStart': e.requestStart - e.startTime, 'requestStart to responseStart': e.responseStart - e.requestStart,
            'responseStart to the page': t1 - e.responseStart};
  });
  await fetch('/report?' + tag, {method: 'POST', body: JSON.stringify(out)});
}
</script>"""

NET = "NetworkObserver.js"
DISPATCHER = "Dispatcher.js"
# the last lines of NetworkObserver.js: the tail of the clock goes after them
END = "  return result.join('');\n}\n"

TAIL = r"""
// probe F415t: microseconds per step, for the requests between /f415-start?r and /f415-dump
const f415S = {on: false, t: {}};
function f415add(key, us) { if (f415S.on) (f415S.t[key] ||= []).push(Math.round(us * 10) / 10); }
globalThis.f415add = f415add;
function f415time(key, f, self, args) { const s = ChromeUtils.now(); try { return f.apply(self, args); } finally { f415add(key, (ChromeUtils.now() - s) * 1000); } }
function f415wrap(key, f) { return function(...args) { return f415time(key, f, this, args); }; }
const f415epoch = (() => { let a = Date.now(), b; while ((b = Date.now()) === a); return b - ChromeUtils.now(); })();
causeTypeToString = f415wrap('causeTypeToString (one of the two)', causeTypeToString);
requestHeaders = f415wrap('requestHeaders', requestHeaders);
readRequestPostData = f415wrap('readRequestPostData', readRequestPostData);
responseHead = f415wrap('responseHead', responseHead);
getSecurityDetails = f415wrap('getSecurityDetails', getSecurityDetails);
for (const name of ['shouldPrepareForIntercept', 'getInterface', 'onDataAvailable', 'onStopRequest', '_keepBody', '_sendOnRequestFinished'])
  NetworkRequest.prototype[name] = f415wrap(name, NetworkRequest.prototype[name]);
// the emit of the events of a page is a property of each PageNetwork: wrapped the first time a request of that page comes by
function f415emit(pageNetwork) {
  if (!pageNetwork || pageNetwork.f415wrapped)
    return;
  const emit = pageNetwork.emit;
  pageNetwork.emit = function(...args) { return f415time(`emit ${String(args[0])}, whole (PageHandler to the pipe)`, emit, this, args); };
  pageNetwork.f415wrapped = true;
}
// the two that answer at once after the first time: only the call that does the work is timed
for (const [name, flag] of [['_sendOnRequest', '_sentOnRequest'], ['_sendOnResponse', '_sentOnResponse']]) {
  const f = NetworkRequest.prototype[name];
  NetworkRequest.prototype[name] = function(...args) {
    f415emit(this._pageNetwork);
    return this[flag] ? f.apply(this, args) : f415time(name, f, this, args);
  };
}
const f415start = NetworkRequest.prototype.onStartRequest;
NetworkRequest.prototype.onStartRequest = function(request) {
  if (f415S.on) {
    try {
      const at = this.httpChannel.QueryInterface(Ci.nsITimedChannel).responseStartTime;
      f415add('WAIT response at the socket to onStartRequest on the main thread', (ChromeUtils.now() + f415epoch) * 1000 - at);
    } catch (e) {}
  }
  return f415time('onStartRequest', f415start, this, [request]);
};
const F415Request = NetworkRequest;
NetworkRequest = function(...args) { return f415time('constructor of NetworkRequest', (...a) => new F415Request(...a), null, args); };
NetworkRequest.prototype = F415Request.prototype;
const f415onRequest = NetworkObserver.prototype._onRequest;
NetworkObserver.prototype._onRequest = function(channel, topic) {
  if (!(channel instanceof Ci.nsIHttpChannel))
    return f415onRequest.call(this, channel, topic);
  const url = channel.URI.spec;
  if (url.includes('/f415-start?r'))
    f415S.on = true;
  if (url.includes('/f415-dump')) {
    f415S.on = false;
    IOUtils.writeJSON(__OUT__, f415S.t);
  }
  return f415time('_onRequest (http-on-modify-request, whole)', f415onRequest, this, [channel, topic]);
};
NetworkObserver.prototype._onResponse = f415wrap('_onResponse (http-on-examine-response, whole)', NetworkObserver.prototype._onResponse);
"""


def timed(out: Path) -> list:
    """The edits of the arm with the clock: a tail at the end of NetworkObserver.js, and the lines a wrapper cannot reach."""
    def line(key, text):
        return f"{{ const f415s = ChromeUtils.now(); {text} f415add('{key}', (ChromeUtils.now() - f415s) * 1000); }}"

    return [
        (NET, END, END + TAIL.replace("__OUT__", json.dumps(str(out)))),
        (NET, "    this._originalListener = httpChannel.setNewListener(this);\n",
         "    " + line("constructor: setNewListener", "this._originalListener = httpChannel.setNewListener(this);") + "\n"),
        (NET, "    this._previousCallbacks = httpChannel.notificationCallbacks;\n    httpChannel.notificationCallbacks = this;\n",
         "    " + line("constructor: notificationCallbacks", "this._previousCallbacks = httpChannel.notificationCallbacks; httpChannel.notificationCallbacks = this;") + "\n"),
        (NET, "    this._sendOnRequest(false);\n    this._originalListener.onStartRequest(aRequest);\n",
         "    this._sendOnRequest(false);\n    " + line("onStartRequest: the listener of the channel", "this._originalListener.onStartRequest(aRequest);") + "\n"),
        (NET, "        file.startChunk();\n", "        " + line("onDataAvailable: startChunk", "file.startChunk();") + "\n"),
        (NET, "        file.listener.onDataAvailable(aRequest, aInputStream, aOffset, aCount);\n",
         "        " + line("onDataAvailable: the tee and behind it the listener of the channel", "file.listener.onDataAvailable(aRequest, aInputStream, aOffset, aCount);") + "\n"),
        (DISPATCHER, "    if (!checkScheme(scheme, params || {}, details))\n", "    const f415a = ChromeUtils.now();\n    if (!checkScheme(scheme, params || {}, details))\n"),
        (DISPATCHER, "    this._connection.send(JSON.stringify({method: eventName, params, sessionId}));\n",
         "    const f415b = ChromeUtils.now();\n"
         "    const f415text = JSON.stringify({method: eventName, params, sessionId});\n"
         "    const f415c = ChromeUtils.now();\n"
         "    this._connection.send(f415text);\n"
         "    if (domain === 'Network') {\n"
         "      const f415d = ChromeUtils.now();\n"
         "      globalThis.f415add?.(`emit ${eName}: check of the schema`, (f415b - f415a) * 1000);\n"
         "      globalThis.f415add?.(`emit ${eName}: JSON`, (f415c - f415b) * 1000);\n"
         "      globalThis.f415add?.(`emit ${eName}: write to the pipe`, (f415d - f415c) * 1000);\n"
         "    }\n"),
    ]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    wbufsize = -1
    reports: dict = {}
    arrived: dict = {}

    def log_message(self, *args):
        pass

    def answer(self, body: bytes, kind: str = "text/plain"):
        self.send_response(200)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("Cross-Origin-Opener-Policy", "same-origin"), ("Cross-Origin-Embedder-Policy", "require-corp")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/page"):
            self.answer(PAGE, "text/html")
        else:
            self.answer(b"x" * 1024 if self.path.startswith("/x?") else b"")

    def do_POST(self):
        tag = self.path.split("?", 1)[1]
        self.reports[tag] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.answer(b"")
        self.arrived.setdefault(tag, threading.Event()).set()


class Arm:
    """One browser in a thread of its own (the sync API takes one instance per thread), driven by evaluate: an arm with no hook cannot goto."""

    def __init__(self, name, binary):
        self.name, self.binary = name, binary
        self.asked, self.answered = queue.Queue(), queue.Queue()
        self.thread = threading.Thread(target=self.serve, daemon=True)

    def serve(self):
        from invisible_playwright import InvisiblePlaywright

        try:
            with InvisiblePlaywright(seed=7, binary_path=self.binary, headless=True, humanize=False, show_cursor=False,
                                     profile_dir=Path(tempfile.mkdtemp(prefix="invpw-f415t-")), timezone="America/Los_Angeles", locale="en-US") as context:
                page = context.new_page()
                page.evaluate("1")
                self.answered.put("ready")
                while (url := self.asked.get()) is not None:
                    page.evaluate("u => { setTimeout(() => location.assign(u), 0); }", url)
                    self.answered.put("ok")
        except BaseException as failure:  # noqa: BLE001
            self.answered.put(repr(failure)[:600])

    def start(self):
        self.thread.start()
        state = self.answered.get(timeout=180)
        if state != "ready":
            raise RuntimeError(state)

    def round(self, port, tag, count):
        self.asked.put(f"http://127.0.0.1:{port}/page?n={count}&tag={tag}")
        state = self.answered.get(timeout=60)
        if state != "ok":
            raise RuntimeError(state)
        if not Handler.arrived.setdefault(tag, threading.Event()).wait(90):
            raise RuntimeError(f"no report for {tag}")
        return Handler.reports[tag]

    def stop(self):
        self.asked.put(None)
        self.thread.join(60)


def quantile(values, part):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(part * len(ordered)))]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--count", type=int, default=50)
    args = parser.parse_args()
    engine = os.environ["INVPW_BINARY_PATH"]
    dump = Path(tempfile.mkdtemp(prefix="invpw-f415t-dump-")) / "steps.json"
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    builds = {
        "a-asis": lambda: engine,
        "a-timed": lambda: patched_engine(engine, timed(dump)),
        "c-nohook": lambda: patched_engine(engine, [(NET, "  _onRequest(channel, topic) {\n", "  _onRequest(channel, topic) {\n    return;\n")]),
        "nocopy": lambda: patched_engine(engine, [(NET, "  _keepBody() {\n", "  _keepBody() {\n    return null;\n")]),
    }
    arms, rows = {}, {}
    try:
        for name, build in builds.items():
            try:
                arm = Arm(name, build())
                arm.start()
            except Exception as failure:  # noqa: BLE001 -- an arm that does not start ends alone
                print(f"arm {name} did not start: {failure!r}"[:700], flush=True)
                continue
            arms[name], rows[name] = arm, []
            print(f"arm {name} started", flush=True)
        names = list(arms)
        for number in range(-1, args.rounds):
            turn = number % len(names)
            for name in names[turn:] + names[:turn]:
                if name not in arms:
                    continue
                tag = f"{'r' if number >= 0 else 'w'}{number}-{name}"
                try:
                    got = arms[name].round(port, tag, args.count)
                except Exception as failure:  # noqa: BLE001
                    print(f"arm {name} stopped at round {number}: {failure!r}"[:700], flush=True)
                    arms.pop(name).stop()
                    continue
                if number >= 0:
                    rows[name] += got
            print(f"round {number} done", flush=True)
    finally:
        for arm in arms.values():
            with contextlib.suppress(Exception):
                arm.stop()
        server.shutdown()

    print(f"\nPAGE, milliseconds, {args.rounds * args.count} fetches per arm after load + 1 s (mean / median)")
    rows = {name: got for name, got in rows.items() if got}
    for key in next(iter(rows.values()))[0]:
        cells = [f"{name} {statistics.fmean(r[key] for r in rows[name]):.3f}/{statistics.median(r[key] for r in rows[name]):.3f}" for name in rows]
        print(f"  {key:32s} " + " | ".join(cells))
    steps = json.loads(dump.read_text(encoding="utf-8"))
    total = args.rounds * (args.count + 1)  # each round also counts its /f415-start
    print(f"\nPARENT, microseconds on the main thread, arm a-timed, {total} requests (calls, median, p90, mean per request)")
    for key, values in sorted(steps.items(), key=lambda item: -sum(item[1])):
        print(f"  {key:72s} {len(values):5d} {statistics.median(values):9.1f} {quantile(values, 0.9):9.1f} {sum(values) / total:9.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

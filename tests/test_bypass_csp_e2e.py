"""`bypass_csp=True` lets the CLIENT's scripts and styles through; the page's policy stays in force.

⛔ WHAT A PAGE MUST NOT SEE. Retail Firefox has no switch that drops a document's policy. Until firefox-77 the option dropped it
for the whole document: the page's own inline script and `eval` ran, no `securitypolicyviolation` was fired and nothing reached
`report-uri`, which a site reads in one line. So a hostile page reads here everything it can read about its own policy, with the
option and without it, and the two readings have to be equal, reports included.

⛔ WITHOUT THE OPTION BOTH TAGS RAISE. Stock Playwright raises for a tag the policy refuses, by `url` on its `error` and by `content`
with the refusal's console line (`_raceWithCSPError`, packages/playwright-core/src/server/frames.ts, tag v1.61.0). Until [F448] the
`content` one answered an element, and this test expected it to.

The reports are judged by what they say and by the load they belong to, never by a quiet spell. A load waits for its own reports
before its context goes; a report too many is judged at the end, over every load, when every context is closed and one last load
has delivered its own.

⛔ WHAT THE OPTION STILL DOES. `add_script_tag` and `add_style_tag` work against the policy, the way an extension's do: the
element is written by the client's world, whose principal expands the document's. The script a tag runs says nothing of this
package in its stack, and `document.currentScript` is the tag.

`set_content` writes with the page's own principal, so under a policy that limits scripts or styles it cannot keep the promise of
the option and says so.
"""
from __future__ import annotations

import collections
import http.server
import json
import re
import socket
import threading
from urllib.parse import urlsplit

import pytest
from _waits import round_trip, wait_until

# The reports of one call of report() that the page's listener does not hear: the inline script of the srcdoc frame is
# refused in the frame's document, which sends its own report.
UNHEARD = 1

# 'report-sample': the report of the srcdoc frame says which load it is of in the sample of the refused script, its
# document-uri being `about`.
POLICY = "default-src 'none'; script-src 'self' 'nonce-x' 'report-sample'; style-src 'self'; report-uri /r"

PAGE = """<!doctype html><head>%(meta)s</head><body><div id="t">t</div><p id="s" style="color: rgb(1, 2, 3)">s</p>
<script>window.inline = 1</script>
<script nonce="x">
const violations = [];
document.addEventListener('securitypolicyviolation',
    e => violations.push(e.effectiveDirective + ' ' + e.blockedURI));
window.failures = [];
window.addEventListener('error', e => failures.push([e.filename, e.error ? e.error.stack : e.message]));
const settled = (target, start) => new Promise(done => {
  target.onload = () => done('load');
  target.onerror = () => done('error');
  start();
});
// Resolves once a violation that ends in `text` is among those heard since `from`.
const heard = (from, text) => new Promise(done => {
  const look = () => {
    if (!violations.slice(from).some(v => v.endsWith(text))) return;
    document.removeEventListener('securitypolicyviolation', look);
    done();
  };
  document.addEventListener('securitypolicyviolation', look);
  look();
});
window.report = async () => {
  const mark = violations.length;
  const appended = document.createElement('script');
  appended.textContent = 'window.appended = 1';
  document.body.appendChild(appended);
  const image = new Image();
  const imageResult = await settled(image, () => { image.src = '/i.png'; });
  const frame = document.createElement('iframe');
  await settled(frame, () => {
    frame.srcdoc = '<script>parent.fromFrame = 1//?n=%(n)s</' + 'script>';
    document.body.appendChild(frame);
  });
  let worker;
  try {
    const w = new Worker(URL.createObjectURL(new Blob(['postMessage(1)'])));
    worker = await settled(w, () => { w.onmessage = () => w.onload(); });
  } catch (e) { worker = e.name; }
  let evaluated;
  try { evaluated = window.eval('2 + 2'); } catch (e) { evaluated = e.name; }
  const last = new Image();
  await settled(last, () => { last.src = '/last.png'; });
  // The list is complete when it holds the events of this call's refused image and eval, and the one of the favicon,
  // which the browser asks for on its own, once per document.
  await heard(mark, '/last.png');
  await heard(mark, ' eval');
  await heard(0, '/favicon.ico');
  return {inline: window.inline === 1, appended: window.appended === 1, eval: evaluated,
          styleAttribute: getComputedStyle(document.getElementById('s')).color,
          image: imageResult, fromFrame: window.fromFrame === 1, worker: worker,
          violations: violations.slice().sort()};
};
window.violationsNow = () => violations.length;
</script>"""

META = '<meta http-equiv="Content-Security-Policy" content="%s">' % POLICY

EXTERNAL = {
    "/ext.js": ("text/javascript", b"window.ext = 1"),
    "/ext.css": ("text/css", b"#t { background-color: rgb(7, 8, 9) }"),
}


class _Server:
    def __init__(self):
        #: (load, (directive, blocked, line)) of every report, in the order of arrival
        self.reports = []
        record = self.record

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                header = False
                url = urlsplit(self.path)
                if url.path in ("/header", "/meta"):
                    kind, header = "text/html", url.path == "/header"
                    body = (PAGE % {"meta": META if url.path == "/meta" else "", "n": url.query[2:]}).encode()
                elif self.path in EXTERNAL:
                    kind, body = EXTERNAL[self.path]
                elif self.path == "/plain":
                    kind, body = "text/html", b"<!doctype html><p>plain</p>"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", kind)
                if header:
                    self.send_header("Content-Security-Policy", POLICY)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/r":
                    report = json.loads(body)["csp-report"]
                    mark = report["document-uri"] if report["document-uri"] != "about" else report.get("script-sample", "")
                    found = re.search(r"\?n=(\d+)", mark)
                    record(int(found.group(1)) if found else None,
                           (report["violated-directive"], report["blocked-uri"], report.get("line-number")))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *a):
                pass

        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % port

    def record(self, load, report):
        self.reports.append((load, report))

    def of(self, load) -> collections.Counter:
        return collections.Counter(report for n, report in list(self.reports) if n == load)

    def close(self):
        self.server.shutdown()


def shown(*seen) -> str:
    """The message of a failed comparison: every report, one by line."""
    return "\n".join(repr(x) for part in seen for x in (part if isinstance(part, list) else [part]))


@pytest.mark.e2e
def test_bypass_csp_lets_the_client_through_and_leaves_the_page_policy_in_force(firefox_binary):
    from invisible_playwright import InvisiblePlaywright
    from invisible_playwright.sync_api import Error

    site, other = _Server(), _Server()

    #: what each load has to have sent, and nothing else, once the test is over
    expected = {}
    loads = []

    def load(browser, path, **options):
        """A fresh context on `path`: the load's number, and what its page reads of its own policy."""
        loads.append(path)
        n = len(loads)
        context = browser.new_context(**options)
        page = context.new_page()
        page.goto(f"{site.base}{path}?n={n}", wait_until="load")
        return context, page, page.evaluate("() => window.report()"), n

    def arrive(context, n, at_least):
        assert wait_until(lambda: sum(site.of(n).values()) >= at_least, 30, round_trip(context)), shown(n, at_least, site.reports)

    def delivered(context, n, reports):
        assert wait_until(lambda: not reports - site.of(n), 30, round_trip(context)), shown(
            n, sorted(reports.elements()), site.reports)

    try:
        with InvisiblePlaywright(seed=4245, binary_path=firefox_binary, headless=True) as browser:
            for path in ("/header", "/meta"):
                # report-uri is ignored in a <meta> policy, so only the header variant sends reports: what the page heard, plus
                # the ones it cannot hear. The load without the option is the reference of the load with it.
                header = path == "/header"
                context, page, without, n = load(browser, path)
                # the baseline is a policy that holds
                assert without["inline"] is False and without["appended"] is False and without["eval"] == "EvalError"
                assert without["violations"], "%s: the page saw no violation" % path
                sent = len(without["violations"]) + UNHEARD if header else 0
                arrive(context, n, sent)
                first = site.of(n)
                if header:
                    one_call = first
                again_without = page.evaluate("() => window.report()")
                both = len(again_without["violations"]) + 2 * UNHEARD if header else 0
                arrive(context, n, both)
                reference = site.of(n)
                with pytest.raises(Error):
                    page.add_script_tag(url=other.base + "/ext.js")
                with pytest.raises(Error, match="Content-Security-Policy"):
                    page.add_script_tag(content="window.added = 7")
                assert page.evaluate("() => [window.ext === undefined, window.added === undefined]") == [True, True]
                # the two refused tags are reported too, and arrive before their context goes
                refused = 2 if header else 0
                arrive(context, n, both + refused)
                expected[n] = (both + refused, site.of(n))
                context.close()

                context, page, lifted, n = load(browser, path, bypass_csp=True)
                assert lifted == without, "%s: bypass_csp=True changed what the page reads of its own policy" % path
                delivered(context, n, first)

                seen = page.evaluate("() => window.violationsNow()")
                tags = [page.add_script_tag(url=other.base + "/ext.js"),
                        page.add_script_tag(content="window.added = 7; window.where = [new Error().stack, "
                                                    "document.currentScript && document.currentScript.tagName]"),
                        page.add_style_tag(content="#t { color: rgb(4, 5, 6) }"),
                        page.add_style_tag(url=other.base + "/ext.css")]
                assert [tag.evaluate("e => e.isConnected") for tag in tags] == [True] * 4, path
                assert page.evaluate("() => [window.ext, window.added]") == [1, 7], path
                assert page.evaluate("() => [getComputedStyle(document.getElementById('t')).color,"
                                     " getComputedStyle(document.getElementById('t')).backgroundColor]") == [
                    "rgb(4, 5, 6)", "rgb(7, 8, 9)"], path
                assert page.evaluate("() => window.violationsNow()") == seen, "%s: a client tag was a violation" % path

                # what the script of a tag can say of where it runs from: the frame of a script of the page, and the tag
                stack, current = page.evaluate("() => window.where")
                assert current == "SCRIPT"
                assert re.match(r"^@blob:%s/[0-9a-f-]+:\d+:\d+\n?$" % re.escape(site.base), stack), stack
                # a data block runs nothing: it goes in with its text, at once, and the policy has nothing to say of it
                block = page.add_script_tag(content='{"a":1}', type="application/json")
                assert block.evaluate("e => [e.isConnected, e.type, e.textContent, e.getAttribute('src')]") == [
                    True, "application/json", '{"a":1}', None], path
                assert page.evaluate("() => window.violationsNow()") == seen, "%s: a data block was a violation" % path
                # the policy reads an import map, and there is no address to give it: refused, nothing inserted
                tags_before = page.evaluate("() => document.scripts.length")
                with pytest.raises(Error, match="bypass_csp"):
                    page.add_script_tag(content='{"imports":{}}', type="importmap")
                assert page.evaluate("() => [document.scripts.length, window.violationsNow()]") == [tags_before, seen], path

                page.add_script_tag(content="throw new Error('boom')")
                filename, stack = page.evaluate("() => window.failures[window.failures.length - 1]")
                assert filename.startswith("blob:" + site.base), filename
                for text in (filename, stack):
                    for word in ("debugger", "juggler", "stealth", "chrome://", "resource://", "eval code", "injected"):
                        assert word not in text.lower(), (word, text)

                # the page's own policy still refuses what the page does afterwards, and those reports arrive before the context goes
                again = page.evaluate("() => window.report()")
                assert again == again_without, f"{path}: bypass_csp=True changed what the page reads the second time"
                assert again["eval"] == "EvalError"
                delivered(context, n, reference)
                expected[n] = (sum(reference.values()), reference)

                markup = "<!doctype html><p id=w>written</p><script>window.written = 1</script>"
                with pytest.raises(Error, match="bypass_csp"):
                    page.set_content(markup)
                assert page.query_selector("#t") is not None and page.query_selector("#w") is None
                page.goto(site.base + "/plain")
                page.set_content(markup)
                assert page.evaluate("() => window.written") == 1
                context.close()

            # one last load delivers its reports after every other context is gone, and then nothing is owed
            context, page, _, n = load(browser, "/header")
            delivered(context, n, one_call)
            expected[n] = (sum(one_call.values()), one_call)
            context.close()
        # a report too many, of whatever load, is read here with the load it is of
        assert {n: site.of(n) for n, _ in site.reports} == {
            n: reports for n, (count, reports) in expected.items() if count}, shown(site.reports)
        assert {n: sum(site.of(n).values()) for n in expected} == {
            n: count for n, (count, _) in expected.items()}, shown(site.reports)
    finally:
        site.close()
        other.close()

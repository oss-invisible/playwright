"""`bypass_csp=True` lets the CLIENT's scripts and styles through; the page's policy stays in force.

⛔ WHAT A PAGE MUST NOT SEE. Retail Firefox has no switch that drops a document's policy. Until firefox-77 the option dropped it
for the whole document: the page's own inline script and `eval` ran, no `securitypolicyviolation` was fired and nothing reached
`report-uri`, which a site reads in one line. So a hostile page reads here everything it can read about its own policy, with the
option and without it, and the two readings have to be equal, reports included.

⛔ WHAT THE OPTION STILL DOES. `add_script_tag` and `add_style_tag` work against the policy, the way an extension's do: the
element is written by the client's world, whose principal expands the document's. The script a tag runs says nothing of this
package in its stack, and `document.currentScript` is the tag.

`set_content` writes with the page's own principal, so under a policy that limits scripts or styles it cannot keep the promise of
the option and says so.
"""
from __future__ import annotations

import http.server
import json
import re
import socket
import threading
import time

import pytest

# The reports of one call of report() that the page's listener does not hear: the inline script of the srcdoc frame is
# refused in the frame's document, which sends its own report.
UNHEARD = 1

POLICY = "default-src 'none'; script-src 'self' 'nonce-x'; style-src 'self'; report-uri /r"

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
    frame.srcdoc = '<script>parent.fromFrame = 1</' + 'script>';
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
        reports = self.reports = []
        log = self.log = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                log.append((round(time.monotonic() % 1000, 3), "GET", self.path, self.headers.get("Sec-Fetch-Dest"),
                            self.headers.get("Cache-Control"), self.client_address[1]))
                header = False
                if self.path in ("/header", "/meta"):
                    kind, header = "text/html", self.path == "/header"
                    body = (PAGE % {"meta": META if self.path == "/meta" else ""}).encode()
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
                    log.append((round(time.monotonic() % 1000, 3), "POST", report["violated-directive"], report["blocked-uri"][-12:],
                                report.get("line-number"), report.get("column-number"), report["document-uri"][-8:],
                                report.get("referrer"), report.get("disposition"), self.client_address[1]))
                    reports.append((report["violated-directive"], report["blocked-uri"]))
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

    def reports_settled(self, at_least: int) -> int:
        """The count of the reports once `at_least` have arrived and no more come for half a second."""
        end = time.monotonic() + 10
        while time.monotonic() < end and len(self.reports) < at_least:
            time.sleep(0.05)
        count = -1
        while count != len(self.reports):
            count = len(self.reports)
            time.sleep(0.5)
        return count

    def close(self):
        self.server.shutdown()


SITE = []


def shown(*seen) -> str:
    """The message of a failed count: every report, one by line."""
    seen = seen + (SITE[0].log[-80:],)
    return "\n".join(repr(x) for part in seen for x in (part if isinstance(part, list) else [part]))


@pytest.mark.e2e
def test_bypass_csp_lets_the_client_through_and_leaves_the_page_policy_in_force(firefox_binary):
    from invisible_playwright import InvisiblePlaywright
    from invisible_playwright.sync_api import Error

    site, other = _Server(), _Server()
    SITE[:] = [site]

    def load(browser, path, **options):
        """A fresh context on `path`: what the page reads of its own policy, and the report count before the load."""
        before = len(site.reports)
        context = browser.new_context(**options)
        page = context.new_page()
        page.goto(site.base + path, wait_until="load")
        return context, page, page.evaluate("() => window.report()"), before

    try:
        with InvisiblePlaywright(seed=4245, binary_path=firefox_binary, headless=True) as browser:
            for path in ("/header", "/meta"):
                context, page, without, before = load(browser, path)
                # report-uri is ignored in a <meta> policy, so only the header variant sends reports. How many it sends is what
                # the page heard, plus the ones it cannot hear: a quiet spell does not say that the last report has arrived.
                expected = len(without["violations"]) + UNHEARD if path == "/header" else 0
                sent = site.reports_settled(before + expected) - before
                assert sent == expected, shown(path, expected, without["violations"], site.reports[before:])
                # the baseline is a policy that holds
                assert without["inline"] is False and without["appended"] is False and without["eval"] == "EvalError"
                assert without["violations"], "%s: the page saw no violation" % path
                with pytest.raises(Error):
                    page.add_script_tag(url=other.base + "/ext.js")
                page.add_script_tag(content="window.added = 7")
                assert page.evaluate("() => [window.ext === undefined, window.added === undefined]") == [True, True]
                # the two refused tags are reported too: those reports belong to this context, so they arrive before the next count starts
                refused = 2 if path == "/header" else 0
                assert site.reports_settled(before + sent + refused) - before == sent + refused, shown(path, sent, site.reports[before:])
                context.close()

                context, page, lifted, before = load(browser, path, bypass_csp=True)
                assert lifted == without, "%s: bypass_csp=True changed what the page reads of its own policy" % path
                assert site.reports_settled(before + sent) - before == sent, shown(path, sent, site.reports[before:])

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
                page.add_script_tag(content="throw new Error('boom')")
                filename, stack = page.evaluate("() => window.failures[window.failures.length - 1]")
                assert filename.startswith("blob:" + site.base), filename
                for text in (filename, stack):
                    for word in ("debugger", "juggler", "stealth", "chrome://", "resource://", "eval code", "injected"):
                        assert word not in text.lower(), (word, text)

                # the page's own policy still refuses what the page does afterwards, and those reports arrive before the context goes
                again = page.evaluate("() => window.report()")
                assert again["eval"] == "EvalError"
                repeated = len(again["violations"]) - len(lifted["violations"]) + UNHEARD if path == "/header" else 0
                assert site.reports_settled(before + sent + repeated) - before == sent + repeated, shown(path, sent, repeated, site.reports[before:])

                markup = "<!doctype html><p id=w>written</p><script>window.written = 1</script>"
                with pytest.raises(Error, match="bypass_csp"):
                    page.set_content(markup)
                assert page.query_selector("#t") is not None and page.query_selector("#w") is None
                page.goto(site.base + "/plain")
                page.set_content(markup)
                assert page.evaluate("() => window.written") == 1
                context.close()
    finally:
        site.close()
        other.close()

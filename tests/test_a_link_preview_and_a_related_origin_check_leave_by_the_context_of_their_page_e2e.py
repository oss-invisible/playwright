"""A request the browser makes for a page on its own leaves as the requests of the page do: by the proxy of the page's context, with its user agent, and with the header lines a retail Firefox
sends, in retail's order.

Two such requests are read here, at the server that gets them. The picture of a link preview is drawn by a window of the browser: the window of the tab opens the card of a link (``LinkPreview``, called
through Marionette, the same call in both browsers), which fetches the page of the link and then the picture that page names. The list of related origins (``/.well-known/webauthn``) is asked by the
browser when a page makes a passkey for a name that is not its own.

The names of the test are ``.test`` names that nothing resolves: only a proxy of the lab serves them, so a request that leaves by no proxy reaches nothing and is missing at the server. The launch proxy
of ours serves them as the context proxy does, so a request that leaves by the wrong one still arrives, and the records of the proxies say which one carried it. Retail is behind a proxy of the same
kind, with the same prefs of the feature and the same calls. The two values that say who a browser is, its user agent and its languages, are set aside from the comparison, and ours is held to the user
agent its context declared.
"""
from __future__ import annotations

import base64
import http.server
import ssl
import threading

import _dualstack_cells as cells
import _dualstack_proxies as dsp
import _marionette
import _proxy_lab as lab_of
import pytest
from _servers import LocalServer
from _stock_twin import Chrome
from _waits import wait_until

pytestmark = pytest.mark.e2e

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfTheContext"
IDENTITY = ("user-agent", "accept-language")

HOSTS = ("www.loadctx.test", "article.loadctx.test", "images.loadctx.test", "rp-loadctx.test")
HOME = "https://www.loadctx.test/"
STORY = "https://article.loadctx.test/story"
CHECK_PAGE = "https://www.loadctx.test/check"
STORY_AT = ("article.loadctx.test", "/story")
PICTURE_AT = ("images.loadctx.test", "/pic.png")
LIST_AT = ("rp-loadctx.test", "/.well-known/webauthn")

# The card on, and the summary of a model off: the card is the title, the picture and the link.
LINK_PREVIEW = {"browser.ml.linkPreview.enabled": True, "browser.ml.linkPreview.optin": False}

# The same call in both browsers: the tab that holds ``page`` is selected and its window opens the card of ``link``, as the item of the context menu of a link does.
PREVIEW_JS = r"""
const [page, link] = arguments;
for (const win of Services.wm.getEnumerator("navigator:browser")) {
  const tab = win.gBrowser.tabs.find(t => t.linkedBrowser.currentURI.spec === page);
  if (!tab) continue;
  win.gBrowser.selectedTab = tab;
  const { LinkPreview } = ChromeUtils.importESModule("moz-src:///browser/components/genai/LinkPreview.sys.mjs");
  return LinkPreview.renderLinkPreviewPanel(win, link, "context").then(() => JSON.stringify("rendered"), e => JSON.stringify(String(e)));
}
return JSON.stringify("no tab holds " + page);
"""

# The page asks for a passkey of a name that is not its own, and writes what came of it in its title, which both browsers are read by.
CHECK = b"""<!doctype html><title>pending</title><script>
navigator.credentials.create({publicKey: {rp: {id: "rp-loadctx.test", name: "x"}, user: {id: new Uint8Array([1]), name: "u", displayName: "u"},
  challenge: new Uint8Array(32), pubKeyCredParams: [{type: "public-key", alg: -7}]}}).then(() => document.title = "created", e => document.title = e.name);
</script>"""

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")

# The card has a picture only for a page that says what it is about: with no description and no text of an article it is the card of an error, which has none and asks for none.
STORY_PAGE = (b'<!doctype html><meta property="og:title" content="Story"><meta property="og:description" content="A story with a picture.">'
              b'<meta property="og:image" content="https://images.loadctx.test/pic.png">')

PAGES = {
    ("www.loadctx.test", "/"): ("text/html", b"<!doctype html><title>home</title>"),
    ("www.loadctx.test", "/check"): ("text/html", CHECK),
    STORY_AT: ("text/html", STORY_PAGE),
    PICTURE_AT: ("image/png", PNG),
}


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401

    made = lab_of.Lab(tmp_path_factory.mktemp("loadctx"))
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(scope="module")
def site(lab):
    """The server of the test's names, over TLS under the authority of the lab: ``(port, seen)``, where ``seen`` is every request as ``(host, path, header lines in order)``."""
    certificate, key = lab.ca.leaf("loadctx", list(HOSTS), [], None)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(str(certificate), str(key))
    seen: list = []

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

        def setup(self):
            self.request = tls.wrap_socket(self.request, server_side=True)
            super().setup()

        def do_GET(self):
            host = self.headers.get("Host", "")
            seen.append((host, self.path, list(self.headers.items())))
            kind, body = PAGES.get((host, self.path), (None, b""))
            self.send_response(200 if kind else 404)
            if kind:
                self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port, seen
    finally:
        server.shutdown()
        server.server_close()


def _first(requests, at):
    """The header lines of the first request of ``requests`` for ``at`` (host, path); None when none came."""
    return next((headers for host, path, headers in requests if (host, path) == at), None)


def _as_sent(headers):
    """The header lines in the order they came, the values that say who the browser is set aside."""
    return [(name, "(identity)" if name.lower() in IDENTITY else value) for name, value in headers]


def _carried(proxy):
    """The names of the test that ``proxy`` opened a tunnel to."""
    return sorted({record["target"] for record in proxy.records
                   if record["command"] == "CONNECT" and record["outcome"] == dsp.OK and record["port"] == 443 and record["target"] in HOSTS})


def _retail(lab, serve, prefs, act):
    """``act(driver, pause)`` on retail Firefox behind an HTTP proxy of the lab that serves the names of the test."""
    proxy = lab_of._start_proxy(lab, "http", "http-stock", dsp.UDP_NONE)
    try:
        serve(proxy)
        road = cells.retail_road_prefs({"kind": "http", "host": "127.0.0.1", "port": proxy.port})
        with lab_of._retail_driver(lab, native=True, prefs=dict(prefs, **road)) as (driver, pause):
            return act(driver, pause)
    finally:
        proxy.stop()


def _previewed(seen, goto, chrome, pause):
    """The page is opened, its window previews the link to the story, and the requests of the card are waited for: ``{(host, path): header lines}``."""
    start = len(seen)
    goto(HOME)
    rendered = chrome.script(PREVIEW_JS, (HOME, STORY))
    assert rendered == "rendered", rendered
    wait_until(lambda: _first(seen[start:], PICTURE_AT) is not None, 60, pause)
    return {at: _first(seen[start:], at) for at in (STORY_AT, PICTURE_AT)}


def _checked(seen, goto, evaluate, pause):
    """The page that asks for a passkey of another name is opened and its answer waited for: ``(the answer, header lines of the request for the list)``."""
    start = len(seen)
    goto(CHECK_PAGE)
    wait_until(lambda: evaluate("document.title") != "pending", 60, pause)
    return evaluate("document.title"), _first(seen[start:], LIST_AT)


def test_the_picture_of_a_link_preview_leaves_by_the_context_of_the_page_as_retail_sends_it(lab, site, tmp_path):
    port, seen = site

    def serve(proxy):
        proxy.serve_hosts(HOSTS, ("127.0.0.1", port), 443)

    retail = _retail(lab, serve, LINK_PREVIEW, lambda driver, pause: _previewed(seen, driver.goto, driver.chrome, pause))
    assert None not in retail.values(), "retail: the card did not ask for everything, %r" % retail

    given = _marionette.launch(LINK_PREVIEW)
    pages: list = []
    with lab_of._ours(lab, "http", lab.trust_model(), tmp_path, own_context=True, start=False, routes=serve, before_context=serve, pages=pages,
                      extra_prefs=given["extra_prefs"], extra_args=given["extra_args"], context_options={"user_agent": AGENT}) as (_, pause, launch_proxy, page_proxy, goto):
        goto(HOME)
        chrome = Chrome(pages[0])
        try:
            ours = _previewed(seen, goto, chrome, pause)
        finally:
            chrome.close()
        context_road, launch_road = _carried(page_proxy), _carried(launch_proxy)

    missing = [at for at, headers in ours.items() if headers is None]
    assert not missing, "ours: %r never reached the server; the context proxy carried %r, the launch proxy %r" % (missing, context_road, launch_road)
    assert {STORY_AT[0], PICTURE_AT[0]} <= set(context_road) and not launch_road, "the context proxy carried %r, the launch proxy %r" % (context_road, launch_road)
    for at in (STORY_AT, PICTURE_AT):
        assert dict(ours[at])["User-Agent"] == AGENT, at
        assert _as_sent(ours[at]) == _as_sent(retail[at]), at


def test_the_related_origins_list_is_asked_in_the_context_of_the_page_as_retail_asks_it(lab, site, tmp_path):
    port, seen = site

    def serve(proxy):
        proxy.serve_hosts(HOSTS, ("127.0.0.1", port), 443)

    retail_said, retail = _retail(lab, serve, {}, lambda driver, pause: _checked(seen, driver.goto, driver.eval, pause))
    assert retail is not None and retail_said == "SecurityError", "retail: answer %r, request %r" % (retail_said, retail)

    with lab_of._ours(lab, "http", lab.trust_model(), tmp_path, own_context=True, start=False, routes=serve, before_context=serve,
                      context_options={"user_agent": AGENT}) as (evaluate, pause, launch_proxy, page_proxy, goto):
        ours_said, ours = _checked(seen, goto, evaluate, pause)
        context_road, launch_road = _carried(page_proxy), _carried(launch_proxy)

    assert ours is not None, "ours: the list was never asked of the server (answer %r); the context proxy carried %r, the launch proxy %r" % (ours_said, context_road, launch_road)
    assert LIST_AT[0] in context_road and not launch_road, "the context proxy carried %r, the launch proxy %r" % (context_road, launch_road)
    assert ours_said == retail_said
    assert dict(ours)["User-Agent"] == AGENT
    assert _as_sent(ours) == _as_sent(retail)

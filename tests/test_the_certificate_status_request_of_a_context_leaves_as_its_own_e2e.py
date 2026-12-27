"""The request the browser makes for a page to ask whether its certificate is revoked (OCSP) is the context's: it leaves by the proxy of
that context, with the user agent and the language the context declares, in the order and with the headers retail Firefox writes behind
the same kind of proxy.

No page makes this request, so nothing of a page gives it what a page carries: the engine has to. Whoever runs the OCSP responder a
certificate names sees the address, the user agent and the language it is asked with, and can join them to the page it served.

Two contexts of one browser, each with an HTTP proxy of the lab, a user agent and a language of its own, load a page over TLS of its own.
Each leaf is signed by the authority the profile trusts and names one OCSP responder, over http, at the address of this host: a request
that reaches it and was written to no proxy came direct. The proxies read the request as it was written to them. Retail Firefox loads the
first of the two pages behind a proxy of the same kind, and its request is the reference for the order and the headers: the user agent
and the language are each browser's own, and the length of the request follows the serial of the certificate.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import _dualstack_cells as cells
import _dualstack_proxies as dsp
import _proxy_lab as lab_of
import pytest
from _host_address import this_host_address
from _lab_pki import OCSP_PREFS, OcspResponder, TlsPage
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The contexts: the user agent and the language each declares.
CONTEXTS = {
    "one": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfContextOne", "fr-FR"),
    "two": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfContextTwo", "de-DE"),
}


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = lab_of.Lab(tmp_path_factory.mktemp("status"))
    try:
        yield made
    finally:
        made.close()


def _host(tag):
    return "%s.status.loadctx.test" % tag


def _written_to(proxy):
    """``[(method, port, path, [(name, value), ...]), ...]``: the requests of the absolute form ``proxy`` was given, in order, as the client
    wrote them."""
    written = []
    pass_on = proxy.request_headers

    def request_headers(method, target, headers):
        parts = urlsplit(target)
        written.append((method, parts.port, parts.path, [(name, value.strip()) for name, value in headers]))
        return pass_on(method, target, headers)

    proxy.request_headers = request_headers
    return written


def _asked(written, responder):
    return [request for request in written if request[1] == responder.port]


def _as_sent(headers):
    """The lines of a request with what is each browser's own (user agent, language) or follows the serial of the certificate (length) left
    out of the comparison; names and order stay."""
    return [(name, "(own)" if name.lower() in ("user-agent", "accept-language", "content-length") else value) for name, value in headers]


def _of_retail(lab, serve, responder, url):
    """The status requests retail Firefox writes to an HTTP proxy of the lab while it loads ``url``."""
    proxy = lab_of._start_proxy(lab, "http", "http-stock", dsp.UDP_NONE)
    try:
        serve(proxy)
        written = _written_to(proxy)
        road = cells.retail_road_prefs({"kind": "http", "host": "127.0.0.1", "port": proxy.port})
        with lab_of._retail_driver(lab, native=True, prefs=dict(OCSP_PREFS, **road)) as (driver, pause):
            driver.goto(url)
            assert wait_until(lambda: _asked(written, responder), 60, pause), "retail never asked for the status: %s" % proxy.records
        return _asked(written, responder)
    finally:
        proxy.stop()


def test_the_status_request_of_each_context_leaves_as_that_context_as_retail_writes_it(lab, tmp_path):
    address = this_host_address()       # before any server: it skips on a host with no route
    responder = OcspResponder(address)
    sites, proxies = {}, []
    try:
        for tag in CONTEXTS:
            leaf, key = lab.ca.leaf("status-" + tag, [_host(tag)], [], "http://%s:%d/%s" % (address, responder.port, tag))
            sites[tag] = TlsPage(leaf, key, "status-" + tag)
        urls = {tag: "https://%s:%d/" % (_host(tag), site.port) for tag, site in sites.items()}

        def serve(proxy):
            proxy.serve_hosts([address], (address, responder.port), responder.port)
            for tag, site in sites.items():
                proxy.serve_hosts([_host(tag)], ("127.0.0.1", site.port), site.port)

        method, _port, path, reference = _of_retail(lab, serve, responder, urls["one"])[0]
        assert path == "/one", "retail asked for another certificate: %s" % path

        arrived, loaded = len(responder.requests), {tag: len(site.sent) for tag, site in sites.items()}
        written, pages = {}, []

        def serve_the_launch(proxy):
            serve(proxy)
            written["launch"] = _written_to(proxy)

        with lab_of._ours(lab, "http", lab.trust_model(), tmp_path, own_context=False, start=False, extra_prefs=OCSP_PREFS,
                          routes=serve_the_launch, pages=pages) as (_evaluate, pause, _launch, _page, _goto):
            opened = {}
            for tag, (agent, locale) in CONTEXTS.items():
                proxy = lab_of._start_proxy(lab, "http", "http-status-" + tag, dsp.UDP_NONE)
                proxies.append(proxy)
                serve(proxy)
                written[tag] = _written_to(proxy)
                context = pages[0].context.browser.new_context(proxy={"server": proxy.server}, user_agent=agent, locale=locale)
                opened[tag] = context.new_page()
            for tag, page in opened.items():
                page.goto(urls[tag], wait_until="load", timeout=45000)

            def every_certificate_was_asked_for():
                paths = {request[2] for seen in written.values() for request in _asked(seen, responder)}
                return all("/" + tag in paths for tag in CONTEXTS)

            wait_until(every_certificate_was_asked_for, 60, pause)

        roads = {name: sorted({request[2] for request in _asked(seen, responder)}) for name, seen in written.items()}
        assert roads == {"launch": [], "one": ["/one"], "two": ["/two"]}, \
            "a status request is not on the proxy of its context: %s, %d reached the responder" % (roads, len(responder.requests) - arrived)
        through = sum(len(_asked(seen, responder)) for seen in written.values())
        assert len(responder.requests) - arrived == through, ("a status request came with no proxy: %d reached the responder, %d were "
                                                              "written to a proxy" % (len(responder.requests) - arrived, through))

        for tag, (agent, locale) in CONTEXTS.items():
            documents = [headers for target, headers in sites[tag].sent[loaded[tag]:] if target == "/"]
            assert documents and documents[0]["user-agent"] == agent and documents[0]["accept-language"].split(",")[0] == locale, \
                "the control: the page of the %s context does not say what the context declares: %s" % (tag, documents)
            for _method, _port, _path, headers in _asked(written[tag], responder):
                said = {name.lower(): value for name, value in headers}
                assert (said.get("user-agent"), said.get("accept-language")) == (agent, documents[0]["accept-language"]), \
                    "the status request of the %s context does not speak as the context: %s" % (tag, headers)

        for tag in CONTEXTS:
            for ours_method, _port, _path, headers in _asked(written[tag], responder):
                assert (ours_method, _as_sent(headers)) == (method, _as_sent(reference)), \
                    "the status request of the %s context is not the one retail writes" % tag
    finally:
        for proxy in proxies:
            proxy.stop()
        for site in sites.values():
            site.close()
        responder.close()

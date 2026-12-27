"""The diary of a tracked session leaves when the session closes, and a server that is slow or off never costs the session.

The server is the one of the tests, on 127.0.0.1 (``_tracking_server``): no test reaches the published one. Each test
writes its laboratory key into a tracking directory of its own. What the diary holds and how it is sent is the contract
of the tracking (the diary, the cleaning of an address, the sending):

- nothing is sent while a page is open, one diary per session after it closes, its header and its chain of hashes in order;
  the header names the key by its hash, the body never holds the key, and the request carries this package's name;
- a key that expired a day ago starts the browser while its server is off;
- an address is cleaned (no query, no fragment) and what was typed is not in it;
- a slow server: the close is within the library's 3 seconds of the close of a session that sends nothing, and the diary
  goes with the next session, the oldest first;
- a server that is off: the diary waits and goes at a later close;
- the diary is a request of the browser: it leaves by the proxy of the launch, never by the proxy of a context;
- a session that is killed: the next one seals its diary with ``clean: false`` and sends it;
- a ``paid`` key records nothing, writes nothing and sends nothing.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

import pytest
from invisible_core import tracking
from invisible_core.testing.tracking import lab_key

from _servers import LocalServer
from _socks_servers import EXIT, coherent
from _tracking_server import ZEROS, TrackingServer, closed_address
from _udp_line import measure_servers

pytestmark = pytest.mark.e2e

ENGINE = "firefox-80"
TYPED = "correct horse battery staple"
SECRET_OF_THE_ADDRESS = "s3cr3t-of-the-address"

#: The whole time the library may spend sending at a close (PROTOCOL.md, "Sending"), in seconds.
SEND_BUDGET_S = 3.0
#: What two closes of the same build on the same machine differ by, in seconds: the margin of the comparison of two closes.
CLOSE_NOISE_S = 2.0
#: How long the slow server waits before it answers: far past the budget, so a close that waited for the answer shows.
SLOW_S = 30.0

#: A tracking server on 127.0.0.1 reached through a proxy, as a server away from this machine is: Firefox never proxies loopback by itself, and a
#: laboratory key sends only to loopback.
LOOPBACK_BY_PROXY = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}

PAGE = b"""<!doctype html><meta charset=utf-8><title>form</title><link rel=icon href="data:,">
<input id=field><button id=go>go</button>"""


class _Form(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    server = LocalServer(("127.0.0.1", 0), _Form)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture
def key_for(tmp_path, monkeypatch):
    """``key_for(server_url, kind="lab", issued=None)``: the tracking directory of this test holds that key, made at
    ``issued`` (now by default), and the launches of the test read it. Written again it keeps what the directory already
    holds, so a diary that waits goes where the new key says."""
    folder = str(tmp_path / "tracking")

    def write(server_url, kind="lab", issued=None):
        tracking.save_key(folder, lab_key(server_url, kind, issued))
        monkeypatch.setenv("INVISIBLE_TRACKING_DIR", folder)
        monkeypatch.delenv("INVISIBLE_KEY", raising=False)
        return folder

    return write


def _session(firefox_binary, **options):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(seed=8001, binary_path=firefox_binary, humanize=False, headless=True, **options)


def _visit(browser, site):
    page = browser.new_page()
    page.goto("%s/form?token=%s#%s" % (site, SECRET_OF_THE_ADDRESS, SECRET_OF_THE_ADDRESS))
    page.fill("#field", TYPED)
    page.press("#field", "Enter")


def _seconds_to_close(firefox_binary, site):
    session = _session(firefox_binary)
    browser = session.__enter__()
    try:
        _visit(browser, site)
    finally:
        started = time.monotonic()
        session.__exit__(None, None, None)
    return time.monotonic() - started


def _addresses(diary):
    """Every address the diary wrote: one is written on the entry that first brought a page to it, command or event."""
    return [entry["u"] for entry in diary.entries if "u" in entry]


def test_a_session_sends_one_diary_after_it_closes(firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    with TrackingServer() as server:
        folder = key_for(server.url)
        with _session(firefox_binary) as browser:
            _visit(browser, site)
            assert server.diaries == [], "a diary left while a page was open"
        assert server.refused == [] and len(server.diaries) == 1, (server.refused, len(server.diaries))
        first = server.diaries[0]
        with _session(firefox_binary) as browser:
            _visit(browser, site)
        assert server.refused == [] and len(server.diaries) == 2, (server.refused, len(server.diaries))
        second = server.diaries[1]
        install = open(os.path.join(folder, "install"), encoding="ascii").read().strip()
        key = tracking.read_key(folder).text

    from invisible_playwright._version import __version__

    client = "invisible-playwright/%s" % __version__
    for diary in (first, second):
        assert diary.header["key_sha256"] == hashlib.sha256(key.encode("ascii")).hexdigest(), diary.header
        assert "tk1." not in diary.text, "the text of a key is in the diary"
        assert diary.headers.get("user-agent") == client, diary.headers

    header = first.header
    assert header["v"] == 1 and header["clean"] is True and header["dropped"] == 0, header
    assert header["lines"] == len(first.entries) > 0, header
    assert header["package"] == client, header
    assert header["os"] in ("windows", "linux") and header["install"] == install, header
    assert first.headers["x-prev-sha256"] == ZEROS, "the first diary of an installation has no previous one"
    assert second.headers["x-prev-sha256"] == first.sha256, "the second diary does not name the first"
    assert second.header["session"] != header["session"] and second.header["install"] == install

    assert site + "/form" in _addresses(first), "the address as the contract cleans it: %r" % _addresses(first)
    assert SECRET_OF_THE_ADDRESS not in first.text, "the query or the fragment of an address is in the diary"
    assert TYPED not in first.text, "what was typed is in the diary"
    assert any(entry.get("x", {}).get("key") == "Enter" for entry in first.entries), "a named key is not in the diary"
    assert any(entry.get("x", {}).get("len") == len(TYPED) for entry in first.entries), "the length of the text typed"


def test_a_slow_server_does_not_hold_the_close_and_the_diary_goes_with_the_next_session(
        firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    with TrackingServer(delay=SLOW_S) as server:
        key_for(server.url, "paid")
        sends_nothing = max(_seconds_to_close(firefox_binary, site) for _ in range(2))
        assert server.diaries == []
        key_for(server.url)
        tracked = _seconds_to_close(firefox_binary, site)
        assert len(server.diaries) == 1, "the diary was never sent, so the close proves nothing"
        first = server.diaries[0].header["session"]
        assert tracked <= sends_nothing + SEND_BUDGET_S + CLOSE_NOISE_S, (
            "the close took %.1f s with a slow tracking server, %.1f s for a session that sends nothing" % (tracked, sends_nothing))

        server.delay = 0.0
        _seconds_to_close(firefox_binary, site)
        sessions = [diary.header["session"] for diary in server.diaries]
    assert len(sessions) == 3 and sessions[1] == first and sessions[2] != first, "the oldest diary goes first: %r" % sessions


def test_a_diary_waits_while_the_server_is_off(firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    key_for(closed_address())
    with _session(firefox_binary) as browser:
        _visit(browser, site)
    with TrackingServer() as server:
        key_for(server.url)
        with _session(firefox_binary) as browser:
            _visit(browser, site)
    assert server.refused == [] and len(server.diaries) == 2, (server.refused, len(server.diaries))
    first, second = server.diaries
    assert first.header["started"] < second.header["started"], "the oldest diary goes first"
    assert first.header["clean"] is True and second.header["clean"] is True
    assert second.headers["x-prev-sha256"] == first.sha256


def test_the_diary_leaves_by_the_proxy_of_the_launch(firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    with TrackingServer() as server, coherent(exit_ip=EXIT) as gateway:
        key_for(server.url)
        with _session(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway),
                      extra_prefs=LOOPBACK_BY_PROXY) as browser:
            _visit(browser, site)
        assert server.refused == [] and len(server.diaries) == 1, (server.refused, len(server.diaries))
        assert ("127.0.0.1", urlsplit(server.url).port) in gateway.connects, (
            "the diary did not go through the proxy of the launch: %r" % gateway.connects)


def test_the_diary_never_leaves_by_the_proxy_of_a_context(firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    with TrackingServer() as server, coherent(exit_ip=EXIT) as gateway:
        key_for(server.url)
        with _session(firefox_binary, udp_stun_servers=measure_servers(gateway), extra_prefs=LOOPBACK_BY_PROXY) as browser:
            # The context stays open while the session closes: its proxy is still there when the diary leaves.
            _visit(browser.new_context(proxy=gateway.proxy), site)
        assert server.refused == [] and len(server.diaries) == 1, (server.refused, len(server.diaries))
        assert ("127.0.0.1", urlsplit(site).port) in gateway.connects, (
            "the control: the context did not use its proxy, so the diary proves nothing: %r" % gateway.connects)
        assert ("127.0.0.1", urlsplit(server.url).port) not in gateway.connects, (
            "the diary went through the proxy of a context: %r" % gateway.connects)


def test_the_diary_of_a_killed_session_goes_with_the_next_one_and_says_so(firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    import psutil
    from invisible_core.process import find_processes

    with TrackingServer() as server:
        key_for(server.url)
        session = _session(firefox_binary)
        browser = session.__enter__()
        try:
            _visit(browser, site)
            processes = find_processes(session._session_token)
            assert processes, "no process of this launch to kill"
            for process in processes:
                try:
                    process.kill()
                except psutil.NoSuchProcess:
                    pass
            _, alive = psutil.wait_procs(processes, timeout=30)
            assert not alive, "still alive after the kill: %r" % alive
        finally:
            session.__exit__(None, None, None)
        assert server.diaries == [], "a killed session sent its diary"
        with _session(firefox_binary) as browser:
            browser.new_page()
    assert server.refused == [] and len(server.diaries) == 2, (server.refused, len(server.diaries))
    killed, after = server.diaries
    assert killed.header["clean"] is False and after.header["clean"] is True, (killed.header, after.header)
    assert site + "/form" in _addresses(killed), "what the session did before it was killed: %r" % killed.entries


def test_a_lab_key_that_expired_a_day_ago_starts_the_browser_while_its_server_is_off(
        firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    folder = key_for(closed_address(), issued=int(time.time()) - 2 * 86400)
    expired = tracking.read_key(folder)
    assert expired.expires < time.time(), "the key of this test has not expired"
    with _session(firefox_binary) as browser:
        page = browser.new_page()
        page.goto(site + "/form")
        assert page.title() == "form"
    assert tracking.read_key(folder).text == expired.text, "a key was renewed while its server was off"


def test_a_paid_key_records_writes_and_sends_nothing(firefox_binary, engine_at_least, site, key_for):
    engine_at_least(ENGINE)
    with TrackingServer() as server:
        folder = key_for(server.url, "paid")
        with _session(firefox_binary) as browser:
            _visit(browser, site)
        assert server.diaries == [] and server.refused == []
    assert set(os.listdir(folder)) <= {"key", "install"}, os.listdir(folder)

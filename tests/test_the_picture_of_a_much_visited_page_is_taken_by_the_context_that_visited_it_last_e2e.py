"""Firefox takes a picture of a much visited page on its own, and it takes it by the road of the context that visited the page last.

Some five minutes after it starts, Firefox asks again for the pages its new tab shows as most visited, to keep a picture of each
(``TopSitesFeed`` and ``BackgroundPageThumbs``): no cookie, ``Pragma: no-cache``. Here two contexts, each with a user agent and a SOCKS5
proxy of its own, visit the same ten sites; the first context is the last visitor of five of them and the second of the other five.
Every one of those requests must come by the proxy of that last visitor, with its user agent and without a cookie. The client hears
nothing of them, and the processes that took the pictures are gone. A context that closes while one of its pictures is being taken
leaves the browser working, and nothing of that context goes out after it.

The page reports what it reads of the window it is in, when visited and when pictured. In a picture its screen, pixel ratio, languages
and time zone are the ones the pages of that context read, so that the second load of a page shows no other machine; and its window is
the one Mozilla sizes for a picture (``BackgroundPageThumbs``: at most 1024 CSS pixels wide, as tall as the screen's shape).
"""
from __future__ import annotations

import itertools
import os
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qsl, urlsplit

import pytest

from _servers import LocalServer
from _socks_servers import EXIT, Gateway
from _waits import spare_processes, watch

pytestmark = pytest.mark.e2e

# The name of a context, the loopback address its proxy leaves from, the user agent it declares.
FIRST = ("first", "127.7.0.2", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfTheContext")
SECOND = ("second", "127.7.0.3", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfAnotherContext")
# One address a site: the new tab keeps one tile for a host.
HOSTS = tuple("127.0.1.%d" % number for number in range(1, 11))
VISITS = 3
PREFS = {
    "network.proxy.allow_hijacking_localhost": True,
    "network.proxy.no_proxies_on": "",
    # The retail's value. A core that writes it true takes no picture at all.
    "browser.pagethumbnails.capturing_disabled": False,
    # Two rows of tiles, so that the ten sites of the test are all shown.
    "browser.newtabpage.activity-stream.topSitesRows": 2,
    "browser.newtabpage.activity-stream.default.sites": "",
}
# What the page reads of the window it is in; what a picture must read as the pages of its context do.
PAGE = """<!doctype html><title>kept</title><p>kept<script>
new Image().src = '/read?' + new URLSearchParams({n: '%TOKEN%', sw: screen.width, sh: screen.height, aw: screen.availWidth,
  ah: screen.availHeight, depth: screen.colorDepth, dpr: devicePixelRatio, lang: navigator.languages.join(),
  zone: Intl.DateTimeFormat().resolvedOptions().timeZone, w: innerWidth, h: innerHeight, ow: outerWidth, oh: outerHeight,
  length: history.length, seen: document.visibilityState});
</script>"""
OF_THE_MACHINE = ("sw", "sh", "aw", "ah", "depth", "dpr", "lang", "zone")


class _Site:
    """One server per address. ``log``: ``(host, pragma, user agents, cookie, source address)`` of every request for the page.
    ``reads``: ``((host, taken for a picture), what the page read, user agents, cookie, source address)`` of every report.
    """

    def __init__(self) -> None:
        self.log = []
        self.reads = []
        self.loads = {}
        self.tokens = itertools.count()
        self.stall = None  # The host whose next request with Pragma: no-cache is answered late.
        self.stalled = threading.Event()
        self.servers = {}
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                host = self.headers.get("Host", "").split(":")[0]
                background = self.headers.get("Pragma") == "no-cache"
                asked = urlsplit(self.path)
                if asked.path == "/read":
                    said = dict(parse_qsl(asked.query))
                    site.reads.append((site.loads[said.pop("n")], said, self.headers.get_all("User-Agent"),
                                       self.headers.get("Cookie"), self.client_address[0]))
                    self.send_response(204)
                    self.end_headers()
                    return
                page = self.path == "/kept"
                if page:
                    site.log.append((host, self.headers.get("Pragma"), self.headers.get_all("User-Agent"),
                                     self.headers.get("Cookie"), self.client_address[0]))
                if page and background and host == site.stall:
                    site.stall = None
                    site.stalled.set()
                    time.sleep(20)
                body = b""
                if page:
                    token = str(next(site.tokens))
                    site.loads[token] = (host, background)
                    body = PAGE.replace("%TOKEN%", token).encode()
                self.send_response(200 if page else 404)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if page:
                    self.send_header("Set-Cookie", "%s=1; Path=/" % ("pictured" if background else "visited"))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass  # The browser let go of a request answered late.

        for host in HOSTS:
            server = LocalServer((host, 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.servers[host] = server

    def url(self, host: str) -> str:
        return "http://%s:%d/kept" % (host, self.servers[host].server_address[1])

    def background(self) -> list:
        return [entry for entry in list(self.log) if entry[1] == "no-cache"]

    def close(self) -> None:
        for server in self.servers.values():
            server.shutdown()
            server.server_close()


def _engine_processes(binary: str) -> int:
    """How many processes of the engine run below this test."""
    import psutil

    folder = os.path.normcase(os.path.dirname(os.path.realpath(binary)))
    count = 0
    for process in psutil.Process(os.getpid()).children(recursive=True):
        try:
            count += os.path.normcase(process.exe()).startswith(folder)
        except (psutil.Error, OSError):
            pass
    return count


def _visit(page, site: _Site, hosts) -> None:
    for host in hosts:
        page.goto(site.url(host))


def _check_what_the_pictures_read(reads: list, expected: dict, hosts) -> None:
    """A picture reads the machine of its context in the window Mozilla sizes for it, and carries no cookie of the visit."""
    ordinary = {}
    for side in (FIRST, SECOND):
        ordinary[side[0]] = {tuple(said[key] for key in OF_THE_MACHINE)
                             for (_, pictured), said, _, _, source in reads if not pictured and source == side[1]}
        print("ordinary", side[0], sorted(ordinary[side[0]]))
        assert len(ordinary[side[0]]) == 1, "the pages of the %s context read more than one machine: %r" % (side[0], ordinary[side[0]])
    pictures = [entry for entry in reads if entry[0][1]]
    for (host, _), said, agents, cookie, source in pictures:
        print("picture", host, expected[host][0], sorted(said.items()), cookie)
    assert {host for (host, _), *_ in pictures} >= set(hosts), "pictures that reported nothing: %r" % pictures
    for (host, _), said, agents, cookie, source in pictures:
        name, road, agent = expected[host]
        assert (source, agents) == (road, [agent]), "a request of the picture of %s: %r %r" % (host, source, agents)
        assert cookie in (None, "pictured=1"), "the picture of %s carries a cookie of the visit: %r" % (host, cookie)
        assert {tuple(said[key] for key in OF_THE_MACHINE)} == ordinary[name], "the picture of %s reads another machine: %r" % (host, said)
        width, screen_width, screen_height = int(said["w"]), int(said["sw"]), int(said["sh"])
        assert width == min(1024, screen_width), "the window of the picture of %s: %r" % (host, said)
        assert abs(int(said["h"]) - width * screen_height / screen_width) <= 1, "the window of the picture of %s: %r" % (host, said)


def _stay_quiet(page, seconds: int) -> None:
    """A window in which nothing more must go out, long enough also for the processes of the pictures to end."""
    page.wait_for_timeout(seconds * 1000)


def test_each_picture_leaves_by_the_context_that_visited_the_page_last(firefox_binary):
    import psutil

    from invisible_playwright import InvisiblePlaywright

    site = _Site()
    of_first, of_second = HOSTS[::2], HOSTS[1::2]  # The hosts whose last visitor is the first context, and the second's.
    expected = {host: FIRST for host in of_first}
    expected.update({host: SECOND for host in of_second})
    try:
        gateways = [Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_host=side[1], tcp_from_exit=True)
                    for side in (FIRST, SECOND)]
        with gateways[0] as first_road, gateways[1] as second_road, InvisiblePlaywright(
                seed=5151, binary_path=firefox_binary, headless=True, humanize=False, timezone="UTC", extra_prefs=PREFS) as browser:
            first = browser.new_context(user_agent=FIRST[2], proxy=first_road.proxy)
            second = browser.new_context(user_agent=SECOND[2], proxy=second_road.proxy)
            first_page, second_page = first.new_page(), second.new_page()
            began = time.monotonic()
            # Every site gets VISITS visits from each context. The one that comes last to a site is the one expected of its picture.
            for _ in range(VISITS):
                _visit(second_page, site, of_first)
                _visit(first_page, site, of_first)
                _visit(first_page, site, of_second)
                _visit(second_page, site, of_second)
            first_page.goto("about:blank")
            second_page.goto("about:blank")
            assert len(site.log) == len(HOSTS) * VISITS * 2 and not site.background(), "the visits: %r" % site.log
            heard = []
            for context in (first, second):
                context.on("page", lambda page: heard.append(("page", page.url)))
                context.on("request", lambda request: heard.append(("request", request.url))
                           if request.url.endswith("/kept") or "/read?" in request.url else None)
            before = _engine_processes(firefox_binary)
            site.stall = of_first[-1]

            # The first pictures are asked for by the tick Firefox gives every five minutes.
            # A tick that finds the machine without input for five minutes waits for the next input, and Firefox tells of
            # an input only after some seconds without one: so the pointer moves every twenty seconds.
            closed_at = None
            pictured = set()
            turn = 0
            while time.monotonic() < began + 600:
                second_page.wait_for_timeout(500)
                turn += 1
                if turn % 40 == 0:
                    second_page.mouse.move(40 + turn % 7, 40)
                if closed_at is None and site.stalled.is_set():
                    first.close()
                    closed_at, read_at = len(site.log), len(site.reads)
                pictured = {entry[0] for entry in site.background()}
                if closed_at is not None and pictured >= set(of_second):
                    break
            assert closed_at is not None, "no picture of %s was asked for: %r" % (of_first[-1], site.background())
            assert pictured >= set(of_second), "pictures of the second context that were not asked for: %r" % sorted(set(of_second) - pictured)
            _stay_quiet(second_page, 30)

            wrong = [entry for entry in site.background()
                     if entry[4] != expected[entry[0]][1] or entry[2] != [expected[entry[0]][2]] or entry[3] is not None]
            assert not wrong, "a picture must leave by the last visitor's proxy, with its user agent and no cookie: %r" % wrong
            after_the_close = [entry for entry in site.log[closed_at:] if entry[4] == FIRST[1]]
            after_the_close += [entry for entry in site.reads[read_at:] if entry[4] == FIRST[1]]
            assert not after_the_close, "the closed context still sent: %r" % after_the_close
            assert not [entry for entry in site.log if entry[4] not in (FIRST[1], SECOND[1])], "a request out of every proxy: %r" % site.log
            assert not heard, "the client must hear nothing of the pictures: %r" % heard
            # A picture of the first context taken before it closed reports too, but only the second's are all sure to be there.
            _check_what_the_pictures_read(site.reads, expected, of_second)
            # One process left by each picture would be five more at the least. Between the two counts Firefox may only have filled its
            # pool of preallocated processes, empty at worst when the first one was made: at most the size of the pool
            # (``dom.ipc.processPrelaunch.fission.number``, ``_waits.spare_processes``) more. The deadline is a guard: a slow
            # machine ends the processes of the pictures later.
            pool = spare_processes(psutil.virtual_memory().total)
            ended = watch(lambda: _engine_processes(firefox_binary), lambda left: left <= before + pool, 120, lambda: second_page.wait_for_timeout(500))
            assert ended.ok, "processes of the pictures are left: %d before, a pool of %d, then %s" % (before, pool, ended.render())
            second_page.goto(site.url(of_second[0]))
    finally:
        site.close()

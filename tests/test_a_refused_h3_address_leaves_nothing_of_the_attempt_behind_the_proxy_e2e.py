"""E2E: behind a SOCKS5 proxy whose exit has no IPv6, a connection to an HTTP/3 site on an IPv6 address that the engine refuses leaves nothing alive: not the connection attempt, not the request, not the channel, not the window that asked for it.

What it proves. The engine refuses the UDP socket of an HTTP/3 connection to an IPv6 address when the exit of the context has no IPv6 (network/ipv6-literal, ``StealthUdpPeerRefused``). With Happy Eyeballs on (behind the SOCKS5 proxy of the
session) a connection attempt whose ``Start()`` returns false keeps its callbacks for ever (Mozilla's ``ConnectionEstablisher``), so the attempt and its establisher stay in memory until the browser ends.
The refusal now reaches the attempt as a failed connection on the next turn of the socket thread. A site cannot read memory; what is at stake is a browser that grows with every page on such a road.

What a page reads, against retail. A ``fetch`` of the same URL, from a page of the lab: retail Firefox 159 on a host with no IPv6 route (the runners have none: the send to the address fails with ``ENETUNREACH``) is the user at home whose road has no IPv6,
and ours must read what it reads. That is measured here, not declared.

Both browsers run with Happy Eyeballs on (the pref of the rollout of a release Firefox): without it there is no connection attempt that can leak.

The road. A name with an AAAA record only (``2001:db8::7``, a documentation address, so no server has to answer and no datagram may leave) and an HTTPS record ``1 . alpn=h3 port=<port>``; the lab SOCKS5 proxy declares an IPv4 exit and no IPv6 one, and its relay
is whole (the STUN server of the lab), so the engine is allowed HTTP/3 behind it. A server on the address would be reached by nothing: the refusal is before the first datagram.

The order of the assertions. First that the refusal happened: an HTTP/3 connection attempt for the name was made (the engine's log) and no datagram of the relay was for the address. Without that the count would pass with nothing refused. Then, after the pages are
closed, ``page.request_gc()`` is asked until the counts are at zero (a bounded number of collections, never a time): every UDP connection establisher and every Happy Eyeballs attempt that the log says were made are destroyed, every channel of the name is destroyed,
and every window of every process that was made for the three pages is destroyed. The counts are read from the engine's own log (``MOZ_LOG``), which is written to the test's own folder and removed at the end.
A window the log does not say was destroyed is held only if its process still runs: a content process that exits writes no line for its windows (measured on the engine of firefox-78: nine of the ten
windows the log showed at 120 s were of processes that had exited, one was the preloaded about:newtab of a privileged content process, the same counts after the context was closed and the proxy stopped; GitHub run 51574167026).

Red on the engine of firefox-77: the attempts and the establishers stay (in these three pages the channels and the windows are destroyed).

The second test reads the failed load itself, with Happy Eyeballs off (the value a release Firefox is born with) and on (the value Mozilla's release rollout gives it, so the product in use): the fetch, an image, their resource timing entries, the order the page learns of them, a name that has
also the loopback of an h2 site, and the page of the error of a navigation. The page is loaded ``LOADS`` times in each browser, always, each load at names of its own. Everything of a load is compared with the same load of retail
but where the resource timing entry of the fetch falls against the image's in the order the page learns of them: the entry is made when the channel of the fetch stops in the content process (``HttpChannelChild::DoPreOnStopRequest``),
the image starts when the promise of the fetch resolves, and nothing orders the two channels, in retail as in ours (retail learnt of it after the image in GitHub run 51907520012). That place is red only when one browser learns of the
entry after the image on every load and the other on none. A difference from retail is corrected in the refusal (``StealthUdpRefusal``), never in the expected value: stock-test: tests/test_a_refused_h3_address_leaves_nothing_of_the_attempt_behind_the_proxy_e2e.py::test_a_page_reads_of_a_refused_ipv6_address_what_retail_reads_on_a_road_with_no_ipv6
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import psutil
import pytest

import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_cells import HTTP3_PREFS, error_code, error_name
from _dualstack_dns import encode_https
from _lab_timeline import timeline
from _proxy_lab import ZONE, Lab, ours_tab, retail_tab
from _waits import wait_until
from _window_origin import DEADLINE_S
from _socks_servers import EXIT, FakeStun
from _stock_twin import BrokenControl

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: An IPv6 address of the documentation range: global scope for the engine (it is not loopback, link-local or a mapped IPv4), and routed nowhere.
ADDRESS = "2001:db8::7"
#: The port of the HTTP/3 service of the HTTPS record.
PORT = 8443
#: The SOCKS5 address type of an IPv6 destination: the relay records the destination of a datagram outside the lab by its type, not by its address.
ATYP_IPV6 = 4
#: Happy Eyeballs, which a release Firefox has off by default and a user of its rollout has on: the connection attempt that leaked exists only with it, so both browsers run with it.
HAPPY_EYEBALLS = {"network.http.happy_eyeballs_enabled": True}
#: The pages that are opened, fetch the site and are closed.
PAGES = 3
#: The collections asked before the counts are read as they are: a number of round trips, not a time.
COLLECTIONS = 40
#: What the engine writes for the objects this test counts, and for the windows of every process.
MOZ_LOG = "sync,nsHttp:5,DOMLeakInner:5"
#: What a page reads of the fetch: the rejection, or that it resolved; the signal ends a request that never answers, so that the reading is one of the page and the test does not hang.
FETCH = "fetch('%s', {mode: 'no-cors', cache: 'no-store', signal: AbortSignal.timeout(20000)}).then(() => 'resolved', e => e.name + ': ' + e.message)"

LINE = re.compile(r"^\[(?P<thread>[^\]]*)\]: [VDIWE]/nsHttp (?P<text>.*)$")
ESTABLISHER = re.compile(r"ConnectionEstablisher (?P<what>ctor|dtor):(?P<at>\w+)")
ATTEMPT = re.compile(r"HappyEyeballsConnectionAttempt (?P<what>ctor|dtor) (?P<at>\w+)")
UDP_START = re.compile(r"UDPConnectionEstablisher::CreateAndConfigureUDPConn \[this=(?P<at>\w+) info=(?P<info>.*)")
CHANNEL_INIT = re.compile(r"HttpBaseChannel::Init \[this=(?P<at>\w+)\]")
CHANNEL_URI = re.compile(r"^uri=(?P<uri>\S+)")
CHANNEL_END = re.compile(r"Destroying nsHttpChannel \[this=(?P<at>\w+),")
#: ``++DOMWINDOW`` is written by debug builds only; these two lines of the module ``DOMLeakInner`` are written by every build, in the process of the window.
WINDOW = re.compile(r"^\[(?P<process>\w+ \d+): [^\]]*\]: D/DOMLeakInner DOMWINDOW (?P<at>\w+) (?P<what>created|destroyed)", re.M)


def _parent_log(folder: Path) -> str:
    """The text of the log of the parent process: the one that holds the lines of the channels (the child processes write their own files, ``.child-``, which are not read)."""
    texts = [path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.glob("*")) if ".child-" not in path.name]
    return "".join(text for text in texts if "nsHttp" in text and "HttpBaseChannel::Init" in text)


def _all_logs(folder: Path) -> str:
    """The text of the logs of every process: the window of a page is made and destroyed in its content process, and the parent says nothing of it."""
    return "".join(path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.glob("*")))


def _alive(text: str, window_text: str, name: str, windows_before: Set[str]) -> Dict[str, Any]:
    """The establishers, attempts, channels of ``name`` (in ``text``, the parent) and windows (in ``window_text``, every process) that the log says were made and not destroyed (the windows: those made after ``windows_before``), the HTTP/3 attempts for the name, and how many of each the log says were made (``made``: a count of 0 alive says something only of what was made)."""
    establishers: Set[str] = set()
    attempts: Set[str] = set()
    channels: Set[str] = set()
    initing: Dict[str, str] = {}
    made: Dict[str, Set[str]] = {"establishers": set(), "attempts": set(), "channels": set(), "windows": set()}
    udp_for_name: List[str] = []
    for line in text.splitlines():
        match = LINE.match(line)
        if not match:
            continue
        thread, message = match.group("thread"), match.group("text")
        for pattern, what, alive in ((ESTABLISHER, "establishers", establishers), (ATTEMPT, "attempts", attempts)):
            found = pattern.search(message)
            if found:
                (alive.add if found.group("what") == "ctor" else alive.discard)(found.group("at"))
                if found.group("what") == "ctor":
                    made[what].add(found.group("at"))
        start = UDP_START.search(message)
        if start and name in start.group("info"):
            udp_for_name.append(start.group("at"))
        if CHANNEL_INIT.search(message):
            initing[thread] = CHANNEL_INIT.search(message).group("at")
        uri = CHANNEL_URI.match(message)
        if uri and thread in initing:
            at = initing.pop(thread)
            if name in uri.group("uri"):
                channels.add(at)
                made["channels"].add(at)
        end = CHANNEL_END.search(message)
        if end:
            channels.discard(end.group("at"))
    alive_windows = _windows(window_text)
    windows = alive_windows[1]
    made["windows"] = alive_windows[0] - windows_before
    return {"establishers": sorted(establishers), "attempts": sorted(attempts), "channels": sorted(channels), "windows": sorted(_held(windows - windows_before, window_text)), "udp_for_name": udp_for_name, "made": {what: len(found) for what, found in made.items()}}


#: The document of the page Firefox loads ahead of time for the next new tab (NewTabPagePreloading), in a content process of its own: a window of Firefox, not of a page of the test.
PRELOADED = re.compile(r"^\[(?P<process>\w+ \d+): [^\]]*\]: D/DOMLeakInner DOMWINDOW (?P<at>\w+) SetNewDocument about:newtab\s*$", re.M)


def _held(windows: Set[str], text: str) -> Set[str]:
    """Of the ``windows`` the log does not say were destroyed, those something still holds. A content process that exits takes its windows with it and writes no line for them, so a window of a process
    that no longer runs holds nothing; and the preloaded new tab is not a window of the pages. A process runs while it is below this one (the browser and its processes are): a number that the system
    has given again to another process is not one of them."""
    preloaded = {"%s/%s" % (line.group("process"), line.group("at")) for line in PRELOADED.finditer(text)}
    running = _running_below_this_process()
    return {window for window in windows if _process_of(window) in running and window.rsplit("/", 1)[0] not in preloaded}


def _process_of(window: str) -> int:
    return int(window.split()[1].split("/")[0])


def _running_below_this_process() -> Set[int]:
    return {process.pid for process in psutil.Process(os.getpid()).children(recursive=True)}


def _windows(text: str) -> Tuple[Set[str], Set[str]]:
    """The windows the log says were made, and those it does not say were destroyed; an address used again in its process is another window."""
    made: Set[str] = set()
    live: Dict[str, str] = {}
    uses: Dict[str, int] = {}
    for line in WINDOW.finditer(text):
        where = "%s/%s" % (line.group("process"), line.group("at"))
        if line.group("what") == "created":
            uses[where] = uses.get(where, 0) + 1
            live[where] = "%s/%d" % (where, uses[where])
            made.add(live[where])
        else:
            live.pop(where, None)
    return made, set(live.values())


def _all_windows(text: str) -> Set[str]:
    return _windows(text)[0]


#: What the log says of one window: the outer window it was made in, and the documents it was given.
SAID_OF_A_WINDOW = re.compile(r"^\[(?P<process>\w+ \d+): [^\]]*\]: D/DOMLeakInner DOMWINDOW (?P<at>\w+) (?P<said>created outer=\w+|SetNewDocument [^\r\n]*)", re.M)


def _named(windows: List[str], text: str) -> str:
    """One line for each of ``windows``: its process, with what the system says of it now (so while the browser still runs), and what ``text`` says of the window."""
    said: Dict[str, List[str]] = {}
    for line in SAID_OF_A_WINDOW.finditer(text):
        where = "%s/%s" % (line.group("process"), line.group("at"))
        if line.group("said").startswith("created"):
            said[where] = []    # an address used again in its process is another window
        said.setdefault(where, []).append(line.group("said"))
    return "".join("\n  window %s (%s): %s" % (window, _state_of(_process_of(window)), "; ".join(said.get(window.rsplit("/", 1)[0], []))) for window in windows)


def _state_of(pid: int) -> str:
    """The status, the name and the last argument of the command line (where Firefox writes the type of a child) of the process ``pid``."""
    said: List[str] = []
    try:
        process = psutil.Process(pid)
        said.append(process.status())
        said.append(process.name())
        said.append((process.cmdline() or ["no command line"])[-1])
    except psutil.Error as error:
        said.append(type(error).__name__)
    return ", ".join(said)


def _in_the_page(evaluate: Any, pause: Any, expression: str) -> Any:
    """The value of the promise ``expression`` as a script of the page's own world resolves it, read the same way of both browsers: Marionette would give the text of the promise object for it, and a call from the sandbox
    would not be a load of the page. The script leaves the value in an attribute of the document, and the wait is for that attribute."""
    source = "(%s).then(value => document.documentElement.setAttribute('data-read', JSON.stringify(value)));" % expression
    evaluate("(function () { document.documentElement.removeAttribute('data-read'); var script = document.createElement('script'); script.textContent = %s; document.documentElement.appendChild(script); return true; })()" % json.dumps(source))
    wait_until(lambda: evaluate("document.documentElement.getAttribute('data-read')") is not None, DEADLINE_S, pause)
    return json.loads(evaluate("document.documentElement.getAttribute('data-read')"))


def _no_ipv6_route_here() -> None:
    probe = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    try:
        probe.connect((ADDRESS, PORT))
    except OSError:
        return
    finally:
        probe.close()
    raise BrokenControl("this machine has an IPv6 route to %s, so retail here is not the user whose road has no IPv6, and this says nothing about ours" % ADDRESS)


def test_a_refused_ipv6_address_of_an_h3_site_leaves_no_attempt_channel_or_window_alive(tmp_path, monkeypatch):
    _no_ipv6_route_here()
    lab = Lab(tmp_path)
    stun = FakeStun(EXIT)
    logs = tmp_path / "moz-log"
    logs.mkdir()
    try:
        name = "v%s.%s" % (secrets.token_hex(6), ZONE)
        url = "https://%s:%d/" % (name, PORT)
        lab.doh.names[name] = ADDRESS
        lab.doh.records[(shared.https_question(PORT, name), QTYPE_HTTPS)] = encode_https("1 . alpn=h3 port=%d" % PORT)
        with retail_tab(lab, dict(shared.RETAIL_USER_PREFS, **HTTP3_PREFS, **HAPPY_EYEBALLS)) as (evaluate, _pause, goto):
            goto(lab.page_url())
            retail = _in_the_page(evaluate, _pause, FETCH % url)
        assert lab.doh.queries_for(name), "retail never asked the FakeDoh for %s" % name
        if not retail.startswith("TypeError: "):
            raise BrokenControl("retail Firefox 159 did not fail the fetch of an address it cannot reach as a network error: %s" % retail)

        # The environment is set after the retail browser ended: only ours writes the log.
        monkeypatch.setenv("MOZ_LOG", MOZ_LOG)
        monkeypatch.setenv("MOZ_LOG_FILE", str(logs / "moz-%PID"))
        opened: List[Any] = []
        ours: List[str] = []
        # No background thumbnails: Firefox makes them in a window of the parent that lives until the browser closes (BackgroundPageThumbs.sys.mjs:225),
        # and the count of windows held would take it for one of the attempt's. Provoked: red 3 of 3; off: green 3 of 3 (runs 51927769150, 51930366633).
        prefs_of_ours = dict(HTTP3_PREFS, **HAPPY_EYEBALLS, **{"browser.pagethumbnails.capturing_disabled": True})
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path, extra_prefs=prefs_of_ours, udp_stun_servers=["%s:%d" % stun.address], pages=opened) as (_evaluate, _pause, goto, _proxy):
            stays = opened[0]
            goto(lab.page_url())
            windows_before = _all_windows(_all_logs(logs))
            assert {_process_of(window) for window in windows_before if window.startswith("Child ")} & _running_below_this_process(), "no content process of a window of the log runs below this one, so a count of 0 windows held would say nothing"
            # The context of the one tab is owned by it and takes no other page: the pages of the test are in a context of their own, on the launch proxy, open until the count is read.
            pages_context = stays.context.browser.new_context(ignore_https_errors=True)
            for _ in range(PAGES):
                page = pages_context.new_page()
                page.goto(lab.page_url(), wait_until="load", timeout=45000)
                ours.append(page.evaluate("() => %s" % (FETCH % url)))
                page.close()

            # The refusal, before any count: an HTTP/3 attempt for the name, and no datagram of the relay for the address.
            read = _alive(_parent_log(logs), _all_logs(logs), name, windows_before)
            assert read["udp_for_name"], "no HTTP/3 connection attempt for %s was made, so nothing was refused (the fetches read %s)" % (name, ours)
            datagrams = [r for r in lab.proxy_log if r.get("command") == "UDP" and r.get("atyp") == ATYP_IPV6]
            assert not datagrams, "the relay saw datagrams for the address the engine refuses: %s" % datagrams[:3]

            for _ in range(COLLECTIONS):
                stays.request_gc()
                read = _alive(_parent_log(logs), _all_logs(logs), name, windows_before)
                if not (read["establishers"] or read["attempts"] or read["channels"] or read["windows"]):
                    break
            # Read while the browser runs: once it is closed no process of a window can be asked about.
            held = _named(read["windows"], _all_logs(logs)) if read["windows"] else ""
        unseen = [what for what, count in read["made"].items() if not count]
        assert not unseen, "the log shows none of these made, so their count of 0 alive would say nothing: %s" % unseen
        left = {what: len(read[what]) for what in ("establishers", "attempts", "channels", "windows")}
        assert left == {"establishers": 0, "attempts": 0, "channels": 0, "windows": 0}, (
            "after %d pages fetched the refused address and were closed, and %d collections, these are still alive: %s; %d HTTP/3 attempts were for the name; the fetches read %s%s\n  %s" % (PAGES, COLLECTIONS, left, len(read["udp_for_name"]), ours, held, timeline(lab.doh, [lab.proxy_log])))
        assert ours == [retail] * PAGES, "a page of ours reads %s of the fetch of the refused address, retail on a road with no IPv6 reads %r" % (ours, retail)
    finally:
        stun.close()
        lab.close()
        shutil.rmtree(logs, ignore_errors=True)


#: What a page reads of the failed load: the fetch, an image, the resource timing entries of both and the order in which the page learns of them. No time is compared, only whether a phase has one; of the order, the place of the
#: fetch's entry against the image's is judged on all the loads together.
READINGS = """async () => {
  const url = '%s';
  const events = [];
  const seen = new PerformanceObserver(list => list.getEntries().forEach(e => { if (e.name.startsWith(url)) events.push('entry ' + e.initiatorType); }));
  seen.observe({type: 'resource'});
  const fetched = await fetch(url + 'f', {mode: 'no-cors', cache: 'no-store', signal: AbortSignal.timeout(20000)}).then(() => 'resolved', e => e.name + ': ' + e.message);
  events.push('fetch ' + fetched);
  const image = await new Promise(done => {
    const img = new Image();
    img.onload = () => done('load');
    img.onerror = e => done(e.type);
    AbortSignal.timeout(20000).addEventListener('abort', () => done('nothing'));
    img.src = url + 'i';
  });
  events.push('img ' + image);
  await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
  const entries = performance.getEntriesByType('resource').filter(e => e.name.startsWith(url)).map(e => [e.name.slice(url.length), e.initiatorType, e.nextHopProtocol, e.transferSize, e.encodedBodySize, e.decodedBodySize,
    e.responseStatus, e.domainLookupStart === 0, e.connectStart === 0, e.secureConnectionStart === 0, e.requestStart === 0, e.responseStart === 0]);
  return {fetch: fetched, img: image, entries: entries, events: events};
}"""
#: The names of the two sites: ``only6`` has the refused address alone; ``both`` has it and the loopback of the h2 site, so a browser that gives the address up goes on over h2.
SITES = ("only6", "both")
#: The loads of the page in each browser: always this many, whatever they read.
LOADS = 3
#: The entries of the fetch and of the image as the observer of ``READINGS`` names them.
FETCH_ENTRY, IMAGE_ENTRY = "entry fetch", "entry img"


def _the_fetch_entry_before_the_image(reading: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """``reading`` with the entry of the fetch put before the image's when the page learnt of it after, and whether it did. An entry that is not there, or is there twice, stays so."""
    events = list(reading["events"])
    if FETCH_ENTRY not in events or IMAGE_ENTRY not in events or events.index(FETCH_ENTRY) < events.index(IMAGE_ENTRY):
        return reading, False
    events.insert(events.index(IMAGE_ENTRY), events.pop(events.index(FETCH_ENTRY)))
    return dict(reading, events=events), True


def _what_differs_over_the_loads(site: str, retail: List[Dict[str, Any]], ours: List[Dict[str, Any]]) -> Tuple[List[str], str]:
    """What ``ours`` reads of ``site`` over the loads that ``retail`` does not, one line each (none when they read the same), and on how many loads each learnt of the entry of the fetch after the image's."""
    problems: List[str] = []
    if not len(retail) == len(ours) == LOADS:
        problems.append("%s: %d loads of retail and %d of ours, where %d are read of each" % (site, len(retail), len(ours), LOADS))
    after_retail = after_ours = 0
    for load, (theirs, mine) in enumerate(zip(retail, ours), 1):
        theirs_read, theirs_after = _the_fetch_entry_before_the_image(theirs)
        mine_read, mine_after = _the_fetch_entry_before_the_image(mine)
        after_retail += theirs_after
        after_ours += mine_after
        if mine_read != theirs_read:
            problems.append("%s, load %d: ours %s, retail %s" % (site, load, mine, theirs))
    counts = "%s: the entry of the fetch came after the image's on %d/%d loads of ours and %d/%d of retail" % (site, after_ours, LOADS, after_retail, LOADS)
    if {after_ours, after_retail} == {0, LOADS}:
        problems.append("one browser learns of the entry of the fetch after the image's on every load and the other on none; " + counts)
    return problems, counts


def _sites_of_a_load(lab: Lab) -> Dict[str, str]:
    """The URL of each site for one load, at a name of its own: what a browser kept of an earlier load (the lookup, the HTTPS record, the connection, a failure of the address) is of another name."""
    urls = {}
    for site in SITES:
        name = "%s%s.%s" % (site, secrets.token_hex(6), ZONE)
        port = PORT if site == "only6" else lab.h2_site.port
        lab.doh.names[name] = ADDRESS if site == "only6" else ("127.0.0.1", ADDRESS)
        lab.doh.records[(shared.https_question(port, name), QTYPE_HTTPS)] = encode_https("1 . alpn=%s port=%d" % ("h3" if site == "only6" else "h3,h2", port))
        if site == "both":
            lab.h2_site.add_name(name)
        urls[site] = "https://%s:%d/" % (name, port)
    return urls


def _failed_navigation(goto: Any, evaluate: Any, pause: Any, url: str) -> List[Any]:
    """The top-level navigation to ``url``: the NS_ERROR name the client is told (None for a client that is told the page of the error only) and the code of the page of the error."""
    problem = None
    try:
        goto(url)
    except Exception as failure:    # the two drivers raise their own types
        problem = str(failure)

    def on_the_page_of_the_error() -> bool:
        try:
            return evaluate("document.documentURI").startswith("about:neterror")
        except Exception:    # the failed load is still replacing the document
            return False

    # The client is told of the failure before the page of the error is the document of the tab: the reading waits for it. A tab that never gets one is read as it is, and the comparison says so.
    wait_until(on_the_page_of_the_error, DEADLINE_S, pause)
    document = evaluate("document.documentURI")
    return [error_name(problem), error_code(document) or error_code(problem)]


@pytest.mark.parametrize("happy_eyeballs", [False, True], ids=["happy-eyeballs-off", "happy-eyeballs-on"])
def test_a_page_reads_of_a_refused_ipv6_address_what_retail_reads_on_a_road_with_no_ipv6(tmp_path, capsys, happy_eyeballs):
    _no_ipv6_route_here()
    lab = Lab(tmp_path)
    stun = FakeStun(EXIT)
    try:
        loads = [_sites_of_a_load(lab) for _ in range(LOADS)]
        prefs = dict(HTTP3_PREFS, **{"network.http.happy_eyeballs_enabled": happy_eyeballs})
        retail: Dict[str, List[Dict[str, Any]]] = {site: [] for site in SITES}
        with retail_tab(lab, dict(shared.RETAIL_USER_PREFS, **prefs)) as (evaluate, _pause, goto):
            for urls in loads:
                goto(lab.page_url())
                for site in SITES:
                    retail[site].append(_in_the_page(evaluate, _pause, "(%s)()" % (READINGS % urls[site])))
            retail_navigation = _failed_navigation(goto, evaluate, _pause, loads[-1]["only6"])
        if not all(reading["fetch"].startswith("TypeError: ") for reading in retail["only6"]):
            raise BrokenControl("retail Firefox 159 did not fail the fetch of an address it cannot reach as a network error: %s" % retail["only6"])
        if not retail_navigation[1]:
            raise BrokenControl("retail Firefox 159 did not end the navigation to the refused address on a page of the error: %s" % retail_navigation)

        ours: Dict[str, List[Dict[str, Any]]] = {site: [] for site in SITES}
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path, extra_prefs=prefs, udp_stun_servers=["%s:%d" % stun.address]) as (evaluate, pause, goto, _proxy):
            for urls in loads:
                goto(lab.page_url())
                for site in SITES:
                    ours[site].append(_in_the_page(evaluate, pause, "(%s)()" % (READINGS % urls[site])))
            ours_navigation = _failed_navigation(goto, evaluate, pause, loads[-1]["only6"])
        # What ours read is of the refused address: it asked for the name of the site, and no datagram for the address reached the relay.
        for url in (url for urls in loads for url in urls.values()):
            name = url.split("//")[1].split(":")[0]
            assert lab.doh.queries_for(name), "%s was never asked of the FakeDoh" % name
        datagrams = [r for r in lab.proxy_log if r.get("command") == "UDP" and r.get("atyp") == ATYP_IPV6]
        assert not datagrams, "the relay saw datagrams for the address the engine refuses: %s" % datagrams[:3]
        problems: List[str] = []
        with capsys.disabled():    # the counts of the loads are in the log of every run, a passed one too
            print()
            for site in SITES:
                differing, counts = _what_differs_over_the_loads(site, retail[site], ours[site])
                problems += differing
                print(counts)
        for site in SITES:
            print("retail", site, retail[site])
            print("ours", site, ours[site])
        print("retail navigation", retail_navigation, "ours navigation", ours_navigation)
        assert not problems, "a page of ours reads something else than retail on a road with no IPv6:\n%s" % "\n".join(problems)
        # Retail is driven by Marionette, which is told the page of the error and no NS_ERROR name; the code of that page is what both can be compared on, the name ours tells its client is in the message.
        assert ours_navigation[1] == retail_navigation[1], "the navigation to the refused address ends on another page of the error: ours %s, retail %s" % (ours_navigation, retail_navigation)
    finally:
        stun.close()
        lab.close()

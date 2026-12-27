"""Profile P2 of ci-release-18: ONE context and ONE page, reused for every address, driven by the stock Playwright client.

The shape of a production client (tf-fetch): a stock Playwright client connected to our served browser, a context route
(plain synchronous function: abort image and media, continue the rest), `goto(wait_until="commit")` and then the client-side
wait for `networkidle`. After every difficult page the `quiet` canary is loaded on the same page: a state that survives a
navigation makes the canary fail. The same driver runs against the stock Firefox, launched by the same client, so the
verdict is "same outcome as stock".
"""
from __future__ import annotations

import asyncio
import collections
import json
import pathlib
import re
import time
from urllib.parse import parse_qsl, urlsplit

import _reference_profile

from fakeweb import sites
from fakeweb.profile_p4 import HANG_GUARD_MS, at_the_site, first_line, timed_out

BLOCKED = ("image", "media")
PAGES = pathlib.Path(__file__).with_name("pages.json")


def declared_may_lose():
    """pages.json `stock_firefox_may_lose`: per pattern, the regex of the one request a load may be left with when stock lost its end (`navigate`, `verdict`)."""
    return json.loads(PAGES.read_text(encoding="utf-8")).get("stock_firefox_may_lose", {})


def install_route(context):
    context.route("**/*", lambda route: route.abort() if route.request.resource_type in BLOCKED else route.continue_())


class Heard:
    """What the client has heard of the requests of one load: `open`, the full URL of each request started and not ended (by request); `ended`, how many ends of each URL; `last`, the
    last request event (kind, method, URL); `listeners`, zero-argument functions called after each of them, once the state above is updated."""

    def __init__(self):
        self.open = {}
        self.ended = collections.Counter()
        self.last = None
        self.listeners = []

    def start(self, request):
        self.open[request] = request.url
        self.last = ("request", request.method, request.url)
        self._notify()

    def end(self, request, kind):
        url = self.open.pop(request, None) or request.url
        self.ended[url] += 1
        self.last = (kind, request.method, url)
        self._notify()

    def _notify(self):
        for listener in list(self.listeners):
            listener()


def _records_so_far(state):
    """How many records the site has now: the records of a load are those after this index."""
    if state is None:
        return 0
    with state.lock:
        return len(state.records)


def _site_url(state, rec):
    return state.origins[rec["site"]] + rec["path"]


def unsettled_now(heard, may_lose_url, state, mark):
    """Whether this load is unsettled by what the client and the site have said so far. Returns `(unsettled, detail)`. `may_lose_url` is the regex of pages.json `stock_firefox_may_lose`
    for the page (None: the page has no entry, and the load can never be unsettled); `mark` is how many records the site had when the load began (`state.records[mark:]` are its own).
    Unsettled is all of:

    (a) the only request the client heard start and has not heard end matches `may_lose_url`;
    (b) the site saw the browser close the connection of that request: every record of the load for that URL is closed (`m_done`) and has `m_peer_closed_seen`, and there is one;
    (c) the client has heard the end of every OTHER request the site closed in the load, URL by URL as a multiset: for each URL, the closed count is at most the ends heard (one more
        for the open request's own URL).

    A URL that ends with `/favicon.ico` is left out of (c): Playwright never counts a favicon request. `detail` is `{"open": URLs the client has open, "unheard": [(URL, closed, ends
    heard)] of the URLs the site closed more often than the client heard end, "seen_closed": the URLs of the open requests whose connection the site saw the browser close}`."""
    open_urls = sorted(heard.open.values())
    if state is None:
        return False, {"open": open_urls, "unheard": [], "seen_closed": []}
    with state.lock:
        records = [r for r in state.records[mark:] if r.get("ev") == "request"]
    closed = collections.Counter(_site_url(state, r) for r in records if r.get("m_done") is not None and not _site_url(state, r).endswith("/favicon.ico"))
    unheard = sorted((url, count, heard.ended[url]) for url, count in closed.items() if count > heard.ended[url])
    seen_closed = sorted({url for url in open_urls
                          if any(_site_url(state, r) == url and r.get("m_peer_closed_seen") is not None for r in records)})
    detail = {"open": open_urls, "unheard": unheard, "seen_closed": seen_closed}
    if len(open_urls) != 1 or not may_lose_url or not re.search(may_lose_url, open_urls[0]):
        return False, detail
    lost = open_urls[0]
    same = [r for r in records if _site_url(state, r) == lost]
    if not same or any(r.get("m_done") is None or r.get("m_peer_closed_seen") is None for r in same):
        return False, detail
    return all(count <= heard.ended[url] + (1 if url == lost else 0) for url, count in closed.items()), detail


async def _race(page_impl, heard, may_lose_url, state, mark, guard_ms):
    """Idle or unsettled, whichever becomes true first: `"idle"` when `networkidle` arrives, `"unsettled"` when `unsettled_now`. `page_impl` is the impl object of the client page
    (`page._impl_obj`, as tests/fakeweb/profile_p4.py reaches it). The unsettled arm is evaluated at the start, after every request event the client hears and after every event of the
    site that a decision reads (`state.listeners`, called from a server thread, so the check is scheduled on this loop); the idle arm is the client's own wait, whose only time is the
    hang guard. An error of the idle wait (the guard included) is raised unless unsettled was first."""
    loop = asyncio.get_running_loop()
    unsettled = loop.create_future()
    order = []

    def check():
        if unsettled.done():
            return
        try:
            yes, _detail = unsettled_now(heard, may_lose_url, state, mark)
        except Exception as exc:
            unsettled.set_exception(exc)
            return
        if yes:
            unsettled.set_result(True)

    def from_the_site():
        try:
            loop.call_soon_threadsafe(check)
        except RuntimeError:        # the loop is closed: the race is over
            pass

    idle = asyncio.ensure_future(page_impl.wait_for_load_state(state="networkidle", timeout=guard_ms))
    idle.add_done_callback(lambda _f: order.append("idle"))
    unsettled.add_done_callback(lambda _f: order.append("unsettled"))
    heard.listeners.append(check)
    if state is not None:
        state.listeners.append(from_the_site)
    try:
        check()
        await asyncio.wait({idle, unsettled}, return_when=asyncio.FIRST_COMPLETED)
        first = order[0] if order else ("unsettled" if unsettled.done() else "idle")
        if first == "unsettled":
            unsettled.result()
            return "unsettled"
        idle.result()
        return "idle"
    finally:
        heard.listeners.remove(check)
        if state is not None and from_the_site in state.listeners:
            state.listeners.remove(from_the_site)
        if not idle.done():
            idle.cancel()
            await asyncio.wait({idle})
        if not idle.cancelled():
            idle.exception()                # read, so that it is never reported as lost
        if unsettled.done() and not unsettled.cancelled():
            unsettled.exception()
        else:
            unsettled.cancel()


def hung_message(url, heard, may_lose_url, state, mark, norm, guard_ms, exc):
    """The report of a hung load. The first line names the page and the guard and nothing that changes between runs; the others say what the client heard and what the site saw."""
    lines = ["neither networkidle nor an unsettled request after %g s (hang guard) on %s" % (guard_ms / 1000, urlsplit(url).path)]
    try:
        _yes, detail = unsettled_now(heard, may_lose_url, state, mark)
    except Exception as problem:
        detail = {"open": ["not readable: %s" % first_line(problem)], "unheard": [], "seen_closed": []}
    last = heard.last
    lines += [
        "the wait that ended it: %s" % first_line(exc),
        "requests open per the client: %s" % ("; ".join(norm(u) for u in detail["open"]) or "none"),
        "pages.json stock_firefox_may_lose for this page: %s" % (may_lose_url or "no entry"),
        "open requests whose connection the site saw the browser close: %s" % ("; ".join(norm(u) for u in detail["seen_closed"]) or "none"),
        "closed by the site in this load, end not heard by the client: %s" % (
            "; ".join("%s (closed %d, ends heard %d)" % (norm(u), c, e) for u, c, e in detail["unheard"]) or "none"),
        "last request event the client heard: %s" % ("none" if last is None else "%s %s %s" % (last[0], last[1], norm(last[2]))),
    ]
    if state is not None:
        with state.lock:
            records = state.records[mark:]
        lines += at_the_site(list(heard.open.values()) + [u for u, _c, _e in detail["unheard"]], records, state.origins, norm)
    return "\n".join(lines)


def hung_facts(heard, may_lose_url, state, mark, committed, last_m, exc):
    """What a hung load saw, as data, for `verdict` (never compared)."""
    try:
        _yes, detail = unsettled_now(heard, may_lose_url, state, mark)
    except Exception as problem:
        detail = {"open": ["not readable: %s" % first_line(problem)], "unheard": []}
    received = None
    if state is not None and len(detail["open"]) == 1:
        with state.lock:
            received = sum(1 for r in state.records[mark:] if r.get("ev") == "request" and _site_url(state, r) == detail["open"][0])
    return {"committed": committed, "timed_out": timed_out(exc), "open": detail["open"], "unheard": [list(u) for u in detail["unheard"]],
            "received": received, "silence_s": None if last_m is None else round(time.perf_counter() - last_m, 3)}


def page_aborted(page, hang_guard_ms=HANG_GUARD_MS):
    """The ids of the fetches the page itself saw end in AbortError (`abortedFetches` of the pattern in sites.py), None when the page cannot be asked (a page that
    answers nothing within the hang guard included)."""
    try:
        return page.wait_for_function("() => window.abortedFetches || []", timeout=hang_guard_ms).json_value()      # an array is truthy: the first answer ends the wait
    except Exception:
        return None


def navigate(page, url, *, hang_guard_ms=HANG_GUARD_MS, may_lose_url=None, state=None, client_log=None, lifecycle_probe=None):
    """Loads `url` and says how the load ended, by what the client hears and the site saw, never by a time: `idle` when the client reports `networkidle`; `unsettled` (idle False, `unsettled`
    True) when `unsettled_now` (only a request pages.json `stock_firefox_may_lose` names is open, the site saw the browser close it, the client heard every other end the site closed);
    otherwise, when the hang guard is reached or a wait fails, `hung` (idle False, `hung` the message of `hung_message`). The hang guard is the only time of the load: the deadline of the
    commit and of the wait for networkidle. `may_lose_url`: the regex of `stock_firefox_may_lose` for the page; `state`: what the fake server saw (`sites.start(...)[2].state`).

    `lifecycle_probe`, a function (default None: nothing), is called the moment the load is decided not idle and its answer is kept in `lifecycle_open`
    of the cell (`lifecycle_open_requests`). `client_log`, a list (default None: nothing kept), gets one entry per event the client heard (wall time `t`, time.time(), and `m`, time.perf_counter()):
    the navigation's start and end, and every request, its response and its end. A test that saves evidence when it fails passes it."""
    rec = {"idle": False, "err": None, "seconds": None, "unsettled": False, "hung": None}
    # The requests the client has heard of and not yet heard the end of: a navigation that does not idle says who is still in flight
    # (type, method, url, frame). The process that hosts a request is not readable by a client.
    open_requests = {}
    heard = Heard()
    norm = (lambda u: u.replace(state.origins[0], "A").replace(state.origins[1], "O")) if state is not None else (lambda u: u)
    mark = _records_so_far(state)
    committed, last_m = False, [None]        # for `hung_facts`: when the client last heard a request start or end

    def note(event, request=None, **more):
        if client_log is None:
            return
        entry = {"ev": event, "t": round(time.time(), 4), "m": round(time.perf_counter(), 6), "url": url}
        if request is not None:
            entry.update(req=id(request), type=request.resource_type, method=request.method, target=request.url[:160])
        entry.update(more)
        client_log.append(entry)

    def started(request):
        last_m[0] = time.perf_counter()
        note("request", request)
        try:
            frame = request.frame.url[:100]
        except Exception:
            frame = None
        open_requests[request] = {"type": request.resource_type, "method": request.method, "url": request.url[:160],
                                      "frame": frame, "t": round(time.monotonic() - t0, 2)}
        heard.start(request)

    def finished(request):
        last_m[0] = time.perf_counter()
        open_requests.pop(request, None)
        note("ended", request)
        heard.end(request, "requestfinished")

    def failed(request):
        last_m[0] = time.perf_counter()
        open_requests.pop(request, None)
        note("ended", request)
        heard.end(request, "requestfailed")

    def answered(response):
        note("response", response.request, status=response.status)

    t0 = time.monotonic()
    handlers = (("request", started), ("response", answered), ("requestfinished", finished), ("requestfailed", failed))
    for event, handler in handlers:
        if event != "response" or client_log is not None:
            page.on(event, handler)
    note("navigation_start")
    outcome, failure = None, None
    try:
        try:
            page.goto(url, wait_until="commit", timeout=hang_guard_ms)
            committed = True
            outcome = page._sync(_race(page._impl_obj, heard, may_lose_url, state, mark, hang_guard_ms))
        except Exception as exc:        # recorded, the run goes on: the verdict compares outcomes
            failure = exc
        if outcome == "idle":
            rec["idle"] = True
        else:
            # First thing once the load is decided not idle, before anything else is read: what the served browser's own lifecycle holds as open is what keeps networkidle away.
            if lifecycle_probe is not None:
                rec["expired_at"] = {"t": round(time.time(), 4), "m": round(time.perf_counter(), 6)}
                try:
                    rec["lifecycle_open"] = lifecycle_probe()
                except Exception as problem:        # the evidence never changes the outcome it is about
                    rec["lifecycle_open"] = [{"error": repr(problem)}]
            # The WHOLE list, not a head of it: what is left open is the question.
            rec["in_flight"] = list(open_requests.values())
            if failure is None:
                rec["unsettled"] = True
                rec["err"] = ("unsettled: the only request open is %s, which the site closed and whose connection the browser closed (pages.json stock_firefox_may_lose)"
                              % (", ".join(norm(u) for u in sorted(heard.open.values())) or "none"))[:200]
            else:
                rec["hung_facts"] = hung_facts(heard, may_lose_url, state, mark, committed, last_m[0], failure)
                if committed and may_lose_url:
                    rec["hung_facts"]["aborted"] = page_aborted(page, hang_guard_ms)
                rec["hung"] = hung_message(url, heard, may_lose_url, state, mark, norm, hang_guard_ms, failure)
                rec["err"] = rec["hung"].splitlines()[0][:200]
    finally:
        for event, handler in handlers:
            try:
                page.remove_listener(event, handler)
            except Exception:
                pass
    rec["seconds"] = round(time.monotonic() - t0, 2)
    note("navigation_end", idle=rec["idle"], err=rec["err"])
    return rec


def lifecycle_open_requests(server):
    """What the in-process server of a served browser (`launch_server()`) holds as OPEN, per page: the lifecycle's own map of the requests it waits the end of
    (`Lifecycle._open`: request id -> (owner frame, navigation)), each with what the lifecycle knows of its owner frame, and the frame tree. A client cannot
    read it: the test reaches the lifecycle through the registry of the server (`RemoteServer._endpoint.server._objects`, whose `Page` objects are the
    `PageDispatcher`s, each with its `lifecycle`). Read-only; the lifecycle's lock is taken for at most two seconds, and the dump says when it was not."""
    pages = []
    for obj in list(server._endpoint.server._objects.values()):
        if getattr(obj, "TYPE", None) != "Page":
            continue
        try:
            lifecycle = obj.lifecycle
        except Exception:
            continue
        locked = lifecycle._cv.acquire(timeout=2)
        try:
            frames = dict(lifecycle.frames)
            held = list(lifecycle._open.items())
            main = lifecycle.main_frame
            tree = lifecycle.frame_tree()
        finally:
            if locked:
                lifecycle._cv.release()
        opened = []
        for rid, (owner, navigation) in held:
            frame = frames.get(owner or main)
            opened.append({"rid": rid, "owner": owner, "navigation": navigation, "owner_is_known": (owner in frames) if owner else None,
                           "owner_url": frame.url if frame else None, "owner_parent": frame.parent if frame else None,
                           "owner_navigation": frame.navigation if frame else None, "owner_states": sorted(frame.states) if frame else None})
        pages.append({"page": obj.guid, "main_frame": main, "lock_taken": locked, "open": opened, "frame_tree": tree})
    return pages


# ---- the history of the requests still open, read from the Juggler wire (tests/_evidence_on_failure.py writes it) -----------------------------------
#: The commands that answer an intercepted request, and the events of a frame that matter around a request of it.
INTERCEPT_COMMANDS = ("Network.resumeInterceptedRequest", "Network.abortInterceptedRequest", "Network.fulfillInterceptedRequest")
FRAME_EVENTS = ("Page.frameAttached", "Page.frameDetached", "Page.navigationStarted", "Page.navigationCommitted", "Page.navigationAborted",
                "Page.sameDocumentNavigation")
#: Seconds of a frame's events kept before a request and after it.
FRAME_WINDOW = (1.0, 20.0)
_FIELDS = ("requestId", "frameId", "url", "navigationId", "errorCode")


def _string_field(text, name):
    found = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % name, text)
    return found.group(1) if found else None


def _wire_events(lines):
    """The records of the wire log (one JSON per line) as events: time, direction and the message; a message the log cut is read from the fields it still shows."""
    events = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        text = record.get("msg") or ""
        try:
            msg = json.loads(text)
        except ValueError:
            msg = None
        if not isinstance(msg, dict):
            number = re.search(r'"id"\s*:\s*(\d+)', text)
            msg = {"method": _string_field(text, "method"), "id": int(number.group(1)) if number else None,
                   "params": {name: _string_field(text, name) for name in _FIELDS}, "_cut": True}
        events.append({"t": record.get("t"), "m": record.get("m"), "dir": record.get("dir") or "", "msg": msg})
    return events


def _brief(msg, *names):
    params = msg.get("params") or {}
    return " ".join("%s=%s" % (n, params.get(n)) for n in names if params.get(n) is not None)


def open_requests_history(wire_lines, cells):
    """The text of `p2-open-requests-history.txt`: for each request id the lifecycle held open when a wait for networkidle expired (the `lifecycle_open` of
    the cells), in time order, what the Juggler wire says of it: `requestWillBeSent` (frame, interception, address, navigation), each command that answered
    the interception and its reply, `responseReceived`, `requestFinished` or `requestFailed` if any, and, around it, the `Page` events of its frame
    (frameAttached/Detached, navigationStarted/Committed/Aborted): the history that says who ended it and who did not."""
    events = _wire_events(wire_lines)
    wanted = {}
    for cell in cells or []:
        for page in cell.get("lifecycle_open") or []:
            for entry in page.get("open") or []:
                wanted.setdefault(entry["rid"], []).append((cell, entry))
    out = ["The requests the served browser's lifecycle held open when the wait for networkidle expired, and what the Juggler wire says of each.",
           "t: wall clock (seconds since the epoch), m: perf_counter of the test process, +s: seconds from the request's requestWillBeSent. Around a request "
           "the events of its frame are kept from %.0f s before to %.0f s after. A message longer than the wire log's limit is read from the fields "
           "still readable (cut)." % FRAME_WINDOW, ""]
    if not wanted:
        out.append("No request was held open at an expiry (no cell was not idle, or the lifecycle could not be read).")
        return "\n".join(out) + "\n"
    by_request, replies = {}, {}
    for ev in events:
        msg = ev["msg"]
        method = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        rid = params.get("requestId")
        if rid is not None and method and method.startswith("Network."):
            by_request.setdefault(rid, []).append(ev)
        elif not method and msg.get("id") is not None and ev["dir"] == "in":
            replies.setdefault(msg["id"], []).append(ev)

    def line(ev, base, text):
        t = ev["t"]
        after = (" (+%.3fs)" % (t - base)) if (t is not None and base is not None) else ""
        return "  t=%s m=%s %s%s  %s" % (t, ev["m"], ev["dir"].ljust(3), after, text)

    def first_expiry(rid):
        return min(((c.get("expired_at") or {}).get("t") or 0) for c, _e in wanted[rid])

    for rid in sorted(wanted, key=first_expiry):
        out.append("== request %s" % rid)
        for cell, entry in wanted[rid]:
            expired = cell.get("expired_at") or {}
            out.append("  open at the expiry of round %s %s%s (t=%s m=%s): owner frame %s (known to the lifecycle: %s, url %s, its navigation %s, states %s), "
                       "the request's navigation %s" % (cell.get("round"), cell.get("pattern"), " (canary)" if cell.get("canary") else "",
                                                         expired.get("t"), expired.get("m"), entry.get("owner"), entry.get("owner_is_known"),
                                                         entry.get("owner_url"), entry.get("owner_navigation"), entry.get("owner_states"),
                                                         entry.get("navigation")))
        mine = by_request.get(rid, [])
        sent = [ev for ev in mine if ev["msg"].get("method") == "Network.requestWillBeSent"]
        base = sent[0]["t"] if sent else None
        frame = None
        if not mine:
            out.append("  not on the wire: its requestWillBeSent came before the wire was logged, or from another connection")
        for ev in mine:
            msg = ev["msg"]
            method = msg["method"]
            if method == "Network.requestWillBeSent":
                frame = frame or (msg.get("params") or {}).get("frameId")
                out.append(line(ev, base, "requestWillBeSent %s%s" % (_brief(msg, "frameId", "isIntercepted", "navigationId", "redirectedFrom", "method", "url"),
                                                                       " (cut)" if msg.get("_cut") else "")))
            elif method in INTERCEPT_COMMANDS:
                out.append(line(ev, base, "%s sent, id=%s %s" % (method.split(".")[1], msg.get("id"), _brief(msg, "requestId"))))
                answers = replies.get(msg.get("id"), [])
                for reply in answers:
                    body = reply["msg"]
                    verdict = ("error " + json.dumps(body.get("error"), default=str)[:300]) if body.get("error") else "ok"
                    out.append(line(reply, base, "  reply to id=%s: %s" % (msg.get("id"), verdict)))
                if not answers:
                    out.append("      no reply to id=%s on the wire" % msg.get("id"))
            else:
                out.append(line(ev, base, "%s %s" % (method.split(".")[1], _brief(msg, "errorCode", "url"))))
        if mine and not [ev for ev in mine if ev["msg"].get("method") in ("Network.requestFinished", "Network.requestFailed")]:
            out.append("      no requestFinished or requestFailed for it on the wire")
        if frame is not None and base is not None:
            out.append("  events of its frame %s, %.0f s before to %.0f s after the request:" % ((frame,) + FRAME_WINDOW))
            shown = 0
            for ev in events:
                msg = ev["msg"]
                params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                if msg.get("method") in FRAME_EVENTS and params.get("frameId") == frame and ev["t"] is not None \
                        and base - FRAME_WINDOW[0] <= ev["t"] <= base + FRAME_WINDOW[1]:
                    shown += 1
                    out.append(line(ev, base, "%s %s" % (msg["method"].split(".")[1], _brief(msg, "navigationId", "url", "parentFrameId", "errorText"))))
            if not shown:
                out.append("      none")
        out.append("")
    return "\n".join(out) + "\n"


def drive(browser, origin, patterns, repetitions, client_log=None, lifecycle_probe=None, may_lose=None, state=None, hang_guard_ms=HANG_GUARD_MS):
    """Every pattern `repetitions` times, each followed by the canary. Returns a list of cells. `may_lose`: pages.json `stock_firefox_may_lose` (pattern -> {"url": regex, ...}, default what
    pages.json says), what makes a load of that pattern `unsettled` (`navigate`); `state`: what the fake server saw (default the one `sites.start` made last). The only time is `hang_guard_ms`."""
    state = state if state is not None else sites.STATE
    may_lose = declared_may_lose() if may_lose is None else may_lose
    cells = []
    context = browser.new_context()
    try:
        install_route(context)
        page = context.new_page()
        for rep in range(1, repetitions + 1):
            for name in patterns:
                for pattern, canary in ((name, False), ("quiet", True)):
                    cell = navigate(page, "%s/p/%s" % (origin, pattern), hang_guard_ms=hang_guard_ms, may_lose_url=((may_lose or {}).get(pattern) or {}).get("url"),
                                    state=state, client_log=client_log, lifecycle_probe=lifecycle_probe)
                    cell.update(round=rep, pattern=pattern, canary=canary, after=name if canary else None)
                    cells.append(cell)
    finally:
        try:
            context.close()
        except Exception:
            pass
    return cells


def run_on_candidate(sync_playwright, binary, origin, patterns, repetitions, lifecycle_dump=False, **kw):
    """Our engine, served over the Playwright WebSocket and driven by the stock client. With `lifecycle_dump`, a cell that does not idle keeps what the
    server's lifecycle held open when its wait expired (`lifecycle_open_requests`)."""
    from invisible_playwright._juggler.remote import launch_server

    server = launch_server(headless=True, binary_path=binary, locale="en-US", timezone="Europe/Rome")
    if lifecycle_dump:
        kw["lifecycle_probe"] = lambda: lifecycle_open_requests(server)
    try:
        with sync_playwright() as p:
            browser = p.firefox.connect(server.ws_endpoint)
            try:
                return drive(browser, origin, patterns, repetitions, **kw)
            finally:
                browser.close()
    finally:
        server.close()


def run_on_stock(sync_playwright, origin, patterns, repetitions, **kw):
    with sync_playwright() as p:
        browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
        try:
            return drive(browser, origin, patterns, repetitions, **kw)
        finally:
            browser.close()


def _unsettled(cell, may_lose):
    """True when a stock cell that did not idle is one pages.json `stock_firefox_may_lose` allows: its pattern has an entry, the cell lists
    requests still in flight, and every one of them is a request that entry names (`url`, a regex searched in the request's url). A cell that hung is never one."""
    if cell.get("hung"):
        return False
    entry = (may_lose or {}).get(cell["pattern"])
    in_flight = cell.get("in_flight")
    if not entry or not in_flight:
        return False
    return all(re.search(entry["url"], str(r.get("url", ""))) for r in in_flight)


def _lost_networkidle(s, stock, declared, quiet_s):
    """The line for a stock cell that hung only because the client lost its `networkidle` event (profile_p4, "The one exception"), else None:
    the page is declared idle, the load committed and waited until the hang guard with nothing open and nothing closed unheard, the client heard
    nothing for `quiet_s` before it, and another stock load of the same page (`pattern`, `canary`) idled."""
    f = s.get("hung_facts")
    if not quiet_s or declared.get(s["pattern"]) != "idle" or not isinstance(f, dict):
        return None
    silence = f.get("silence_s")
    if f.get("committed") is not True or f.get("timed_out") is not True or f.get("open") != [] or f.get("unheard") != [] or silence is None or silence < quiet_s:
        return None
    if not any(o is not s and o["idle"] and (o["pattern"], o["canary"]) == (s["pattern"], s["canary"]) for o in stock):
        return None
    return ("the stock client lost its networkidle event: 0 open requests, %.1f s of silence (the client waits %g s); not a difference of ours"
            % (silence, quiet_s))


def _aborted_never_sent(s, declared, may_lose):
    """The line for a stock cell that hung only on a fetch the page aborted and the site never received, else None. All of: the page is declared idle and has an entry in `may_lose`;
    the load committed and waited until the hang guard; the only request open is one that entry names; the client heard every end of what the site closed; the site has no record of
    that request; and the page recorded the AbortError of that very fetch (`aborted`, its id). No time is part of it. Read for the control only: a candidate cell that hung is
    always a fail."""
    f = s.get("hung_facts")
    entry = may_lose.get(s["pattern"])
    if not entry or declared.get(s["pattern"]) != "idle" or not isinstance(f, dict):
        return None
    if f.get("committed") is not True or f.get("timed_out") is not True or f.get("unheard") != [] or len(f.get("open") or []) != 1 or f.get("received") != 0:
        return None
    lost = f["open"][0]
    fetch_id = dict(parse_qsl(urlsplit(lost).query)).get("id")
    if not re.search(entry["url"], lost) or fetch_id not in (f.get("aborted") or []):
        return None
    return "%s: the page aborted it (AbortError), the site never received it, the client never heard its end (pages.json stock_firefox_may_lose)" % lost


def verdict(candidate, stock, declared, may_lose=None, quiet_s=None):
    """Returns (fails, broken, unsettled).

    fails: the cells where the candidate does not idle and stock does, the cells where stock is unsettled (below) and the candidate does not idle
    on a page that stock_firefox declares idle (it is judged against the declared outcome there), and every cell where the candidate hung.
    broken: the cells where stock is not what pages.json declares (idle) and is not unsettled, and every cell where stock hung.
    unsettled: the stock cells that did not idle only because stock lost the end of a request the page itself aborted (`may_lose`: pattern -> {"url": regex, ...}):
    every request in flight at the expiry is one the entry names; and the stock cells that hung because the client lost its networkidle event
    (`_lost_networkidle`; `quiet_s`, how long the client waits, from `profile_p4.read_stock_idle_quiet_s`, None: off). Not a broken control.
    A cell that hung (`hung`, the message of what the client heard and the site saw) is its own row: a stock cell that hung is a broken control unless it is such a lost
    event or a fetch the page aborted before the site received it (`_aborted_never_sent`); a candidate cell that hung is a fail, whatever stock did."""
    may_lose = may_lose or {}
    key = lambda c: (c["round"], c["pattern"], c["canary"], c["after"])      # noqa: E731
    stock_by = {key(c): c for c in stock}
    fails, broken, unsettled = [], [], []
    unsettled_keys = set()
    for s in stock:
        if s.get("hung"):
            lost = _lost_networkidle(s, stock, declared, quiet_s) or _aborted_never_sent(s, declared, may_lose)
            if lost:
                unsettled.append((key(s), lost))
                unsettled_keys.add(key(s))
            else:
                broken.append((key(s), s["err"]))
        elif declared.get(s["pattern"]) == "idle" and not s["idle"]:
            if _unsettled(s, may_lose):
                unsettled.append((key(s), s["err"]))
                unsettled_keys.add(key(s))
            else:
                broken.append((key(s), s["err"]))
    for c in candidate:
        s = stock_by.get(key(c))
        if c.get("hung"):
            fails.append((key(c), c["err"]))
        elif s is not None and not c["idle"] and (s["idle"] or (key(c) in unsettled_keys and declared.get(c["pattern"]) == "idle")):
            fails.append((key(c), c["err"]))
    return fails, broken, unsettled

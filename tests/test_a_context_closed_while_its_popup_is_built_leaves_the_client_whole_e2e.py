"""A context closed while its popup is being built leaves the client whole: nothing on the wire names an object the client dropped.

A Playwright client throws when a message names a guid it does not hold: a `__create__` under a parent it dropped (the Python client
raises inside `Connection.dispatch`, playwright-go panics), and an initializer or an event that names a channel it dropped. A page the
site opens (`window.open` 100 ms after a click) is built by the server on its own thread, in several steps, while the client may close
the context at any moment. When it does, the engine removes the context and detaches its targets: the opener page gets `close` and
`__dispose__` first, then the context gets `close` and `__dispose__`. A popup built meanwhile must not be announced under the disposed
context, and its Page initializer must not name the disposed opener.

What is measured, in-process (`InvisiblePlaywright`) and served (`launch_server` driven by the stock client), with a real browser:

  * the client's side: for the whole test, `Connection.dispatch` of both clients (ours, in `invisible_playwright._pw`, and the stock one)
    is wrapped at the class. The wrapper feeds each message, in the order the client handles it, to a wire oracle (`_wire_oracle.py`: it
    rebuilds the client's guid registry and records every message naming a guid the client does not hold), calls the original, and
    records any exception the original raises before re-raising it;
  * the server's side is only observed and, in two cases, held: hooks at the classes (nothing is changed in `src`) note when the popup's
    build starts, when the opener and the context are disposed, and hold the popup's build at `PageDispatcher._main_frame_unless_gone`
    (the step before its main Frame and its Page are created) until the opener (`opener-held`) or the context (`context-held`) is gone.

Cases: `race` (no hold, 40 rounds: the natural race of the dispose against the popup's build), `opener-held` and `context-held` (3 rounds
each: the build is parked until the dispose, then goes on). Every wait is bounded and on an event; none is a verdict.

In the held cases the context is closed only AFTER the hook says the popup's adoption thread is parked (`parked`, set in the hook of
`_main_frame_unless_gone` just before it waits for the dispose): the adoption thread and the driver are two threads, and a close that
wins the order makes the product leave in silence before the hold (it is right to: a popup whose context is gone is dropped), which the
check of the holds would then call red. The wait for `parked` is a guard of the test (15 s, and the red says what the hooks saw), not an
outcome; the check that every round was held stays as it was.

Red on the server that builds the popup after the dispose: the held cases send the popup's `__create__` under the disposed context, or a
Page initializer naming the disposed opener, and the oracle records it (the Python client raises on both).
"""
from __future__ import annotations

import importlib
import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest

from _evidence_on_failure import FailureEvidence
from _servers import LocalServer
from _wire_oracle import WireOracle
from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

WAIT_S = 15.0
SETTLE_S = 5.0
HOLD = {"race": None, "opener-held": "opener_gone", "context-held": "context_gone"}
ROUNDS = {"race": 40, "opener-held": 700, "context-held": 3}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/dl500"):
            # A failed download: the browser opens one tab on this URL, with the navigating page as its opener (nothing is downloaded).
            body = b"download failed"
            self.send_response(500)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="x.bin"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/popup"):
            body = b"<!doctype html><html><head><title>popup</title></head><body>popup</body></html>"
        else:
            body = (b"<!doctype html><html><head><title>main</title></head><body>"
                    b"<button id=late onclick=\"setTimeout(()=>window.open('/popup'),100)\">open later</button>"
                    b"</body></html>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site():
    srv = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


class _Seen:
    """What the hooks of the server saw, as the records ``FailureEvidence.note_records`` keeps (``lock``, ``records``): only read, never an input."""

    def __init__(self):
        self.lock = threading.Lock()
        self.records = []

    def add(self, record):
        record = dict(record, t=round(time.time(), 4), m=round(time.perf_counter(), 6), thread=threading.current_thread().name)
        with self.lock:
            self.records.append(record)
        return record


class _Round:
    """What the hooks know about one round: the popup's adoption, and the events the holds wait on."""

    def __init__(self, label):
        self.label = label
        self.opener_guid = None
        self.context_guid = None
        self.target_id = None
        self.building = threading.Event()       # the popup's adoption started its build
        self.parked = threading.Event()         # the popup's adoption thread is inside the hold of its main frame, about to wait (held cases)
        self.opener_gone = threading.Event()    # the opener PageDispatcher was disposed
        self.context_gone = threading.Event()   # the BrowserContextDispatcher was disposed
        self.finished = threading.Event()       # the popup's adoption thread ended


class _Rig:
    """The client-side oracle, the server-side hooks, and what they saw, in rounds."""

    def __init__(self, case):
        self.case = case
        self.lock = threading.Lock()
        self.current = _Round("setup")
        self.rounds = {}                # adoption thread name -> its round
        self.oracles = {}               # connection -> (connection, kind, WireOracle)
        self.lines = []                 # (round label, text): every finding, in the order it was made
        self.held = 0
        self.piped = set()              # the stock client's driver connection, which only carries the pipe
        self.seen = _Seen()             # what the server's hooks read of its own state (a diagnostic: no verdict is made of it)
        self.browsers = []              # the BrowserDispatcher(s) the hooks saw, to read their state when a round says it saw nothing

    def start_round(self, label):
        with self.lock:
            self.current = _Round(label)
            return self.current

    def finding(self, label, text):
        with self.lock:
            self.lines.append((label, text))

    # -- the client's side ---------------------------------------------------------------------------------------
    def wrap_dispatch(self, kind, original):
        rig = self

        def dispatch(conn, msg, *args, **kwargs):
            with rig.lock:
                label = rig.current.label
                entry = rig.oracles.get(conn)
                if entry is None:
                    entry = rig.oracles[conn] = (conn, kind, WireOracle(known=("",)))
                oracle = entry[2]
                before = len(oracle.problems)
                fresh = []
                if str(msg.get("guid") or "").startswith("jsonPipe@") or (msg.get("params") or {}).get("type") == "JsonPipe":
                    # The stock client's own driver connection carries the served browser's messages inside the events of a
                    # JsonPipe; the connection that holds them as objects is the second one, which is judged. Not this one.
                    rig.piped.add(conn)
                if conn not in rig.piped:
                    try:
                        oracle.feed(msg)
                    except Exception as exc:        # the oracle itself failed: it is a finding, never silence
                        oracle.problems.append("the oracle could not read a message: %r" % (exc,))
                    fresh = oracle.problems[before:]
            for text in fresh:
                rig.finding(label, "[%s client, wire] %s" % (kind, text))
            try:
                return original(conn, msg, *args, **kwargs)
            except BaseException as exc:
                rig.finding(label, "[%s client, Connection.dispatch raised] %r on a %r message of guid %r"
                            % (kind, exc, msg.get("method") or "reply", msg.get("guid")))
                raise

        return dispatch

    # -- the server's side ---------------------------------------------------------------------------------------
    def install_server_hooks(self, patch):
        from invisible_playwright._juggler import server as server_mod
        from invisible_playwright._juggler.dispatcher import Dispatcher

        rig = self
        enter_building = server_mod.BrowserDispatcher._enter_building
        adopt_target = server_mod.BrowserDispatcher._adopt_target
        main_frame = server_mod.PageDispatcher._main_frame_unless_gone
        dispose = Dispatcher.dispose
        route_event = server_mod.BrowserDispatcher._route_browser_event

        def thread_name(target_id):
            return "invpw-adopt-%s" % str(target_id)[:8]

        def hooked_route_event(self_browser, method, params, session, *args, **kwargs):
            # Only reads: what the reader thread is told by the engine, and what the server knew of it when it was told and just after.
            record = None
            try:
                if method == "Browser.attachedToTarget":
                    record = rig.read_attached(self_browser, params)
            except Exception as exc:
                rig.seen.add({"kind": "hook error", "round": rig.current.label, "what": "_route_browser_event could not read: %r" % (exc,)})
            try:
                return route_event(self_browser, method, params, session, *args, **kwargs)
            finally:
                if record is not None:
                    try:
                        rig.read_after_attached(self_browser, record)
                    except Exception as exc:
                        record["after_error"] = repr(exc)

        def hooked_enter_building(self_browser, adoption, *args, **kwargs):
            try:
                rig.read_enter_building(self_browser, adoption)
            except Exception as exc:
                rig.seen.add({"kind": "hook error", "round": rig.current.label, "what": "_enter_building could not read: %r" % (exc,)})
            try:
                opener = adoption.opener
                current = rig.current
                if opener is not None and current.opener_guid is not None and opener.guid == current.opener_guid \
                        and not current.building.is_set():
                    current.target_id = adoption.target_id
                    with rig.lock:
                        rig.rounds[thread_name(adoption.target_id)] = current
                    current.building.set()
            except Exception as exc:
                rig.finding(rig.current.label, "[hook] _enter_building could not record: %r" % (exc,))
            return enter_building(self_browser, adoption, *args, **kwargs)

        def hooked_adopt_target(self_browser, *args, **kwargs):
            try:
                rig.seen.add({"kind": "_adopt_target entered", "round": rig.current.label, "targetId": args[0] if args else kwargs.get("target_id"),
                              "opener_guid": getattr(args[3] if len(args) > 3 else kwargs.get("opener"), "guid", None)})
            except Exception as exc:
                rig.seen.add({"kind": "hook error", "round": rig.current.label, "what": "_adopt_target could not read: %r" % (exc,)})
            try:
                return adopt_target(self_browser, *args, **kwargs)
            finally:
                with rig.lock:
                    mine = rig.rounds.get(threading.current_thread().name)
                if mine is not None:
                    mine.finished.set()

        def hooked_main_frame(self_page, *args, **kwargs):
            with rig.lock:
                mine = rig.rounds.get(threading.current_thread().name)
            event_name = HOLD[rig.case]
            if mine is not None and event_name is not None:
                mine.parked.set()
                if not getattr(mine, event_name).wait(WAIT_S):
                    rig.finding(mine.label, "[hook] the popup's build was held for %.0f s and the %s event never came" % (WAIT_S, event_name))
                else:
                    rig.held += 1
            return main_frame(self_page, *args, **kwargs)

        def hooked_dispose(self_dispatcher, *args, **kwargs):
            try:
                return dispose(self_dispatcher, *args, **kwargs)
            finally:
                try:
                    current = rig.current
                    if current.opener_guid is not None and self_dispatcher.guid == current.opener_guid:
                        current.opener_gone.set()
                    if current.context_guid is not None and self_dispatcher.guid == current.context_guid \
                            and isinstance(self_dispatcher, server_mod.BrowserContextDispatcher):
                        current.context_gone.set()
                except Exception as exc:
                    rig.finding(rig.current.label, "[hook] dispose could not record: %r" % (exc,))

        patch.setattr(server_mod.BrowserDispatcher, "_route_browser_event", hooked_route_event)
        patch.setattr(server_mod.BrowserDispatcher, "_enter_building", hooked_enter_building)
        patch.setattr(server_mod.BrowserDispatcher, "_adopt_target", hooked_adopt_target)
        patch.setattr(server_mod.PageDispatcher, "_main_frame_unless_gone", hooked_main_frame)
        patch.setattr(Dispatcher, "dispose", hooked_dispose)

    # -- what the server's hooks read of the server's own state (a diagnostic: it changes nothing and decides nothing) ----------
    def _remember_browser(self, browser):
        with self.lock:
            if not any(known is browser for known in self.browsers):
                self.browsers.append(browser)

    def read_attached(self, browser, params):
        """At a ``Browser.attachedToTarget``, before the server handles it: the target, its opener, and whether the server knows them."""
        self._remember_browser(browser)
        info = params.get("targetInfo") or {}
        target_id, opener_id = info.get("targetId"), info.get("openerId")
        page_targets, adoptions = browser._page_targets, browser._adoptions
        opener_page = page_targets.get(opener_id) if opener_id else None
        return self.seen.add({
            "kind": "Browser.attachedToTarget", "round": self.current.label, "targetId": target_id, "openerId": opener_id,
            "type": info.get("type"), "browserContextId": info.get("browserContextId"),
            "adopt_enabled": browser._adopt_enabled,
            "opener_in__page_targets": (opener_id in page_targets) if opener_id else None,
            "opener_is_the_page_of_the_round": (opener_page.guid == self.current.opener_guid) if opener_page is not None else None,
            "target_in__page_targets": target_id in page_targets, "target_in__adoptions": target_id in adoptions})

    def read_after_attached(self, browser, record):
        """Just after the server handled it: whether it made an adoption record, and with an opener."""
        adoption = browser._adoptions.get(record["targetId"])
        record["after"] = {"adoption_made": adoption is not None or record["targetId"] in browser._page_targets,
                           "adoption_has_an_opener": (adoption.opener is not None) if adoption is not None else None}

    def read_enter_building(self, browser, adoption):
        self._remember_browser(browser)
        self.seen.add({"kind": "_enter_building", "round": self.current.label, "targetId": adoption.target_id,
                       "opener_guid": adoption.opener.guid if adoption.opener is not None else None,
                       "opener_is_the_page_of_the_round": (adoption.opener is not None and adoption.opener.guid == self.current.opener_guid)})

    def what_the_hook_saw(self, this):
        """A round whose popup never reached ``_enter_building``: what the hook of ``_route_browser_event`` saw in it, and the server's state now."""
        with self.seen.lock:
            records = list(self.seen.records)
        attached = [r for r in records if r["kind"] == "Browser.attachedToTarget"]
        mine = [r for r in attached if r["round"] == this.label]

        def one(r):
            after = r.get("after") or {}
            return ("targetId=%s openerId=%s type=%s opener_in__page_targets=%s opener_is_this_round's_page=%s target_known(in _page_targets/_adoptions)=%s/%s "
                    "adopt_enabled=%s adoption_made=%s with_opener=%s" % (
                        r["targetId"], r["openerId"], r["type"], r["opener_in__page_targets"], r["opener_is_the_page_of_the_round"],
                        r["target_in__page_targets"], r["target_in__adoptions"], r["adopt_enabled"], after.get("adoption_made"),
                        after.get("adoption_has_an_opener")))

        parts = ["the hook of _route_browser_event saw %d Browser.attachedToTarget in this round (%d in the whole test)" % (len(mine), len(attached))]
        parts += ["  attached: " + one(r) for r in mine[:6]]
        if not mine:
            parts += ["  last of any round: " + one(r) + " [round %s]" % r["round"] for r in attached[-2:]]
        entered = [r for r in records if r["kind"] in ("_enter_building", "_adopt_target entered") and r["round"] == this.label]
        parts.append("  in this round: %s" % (", ".join("%s(%s, opener=%s)" % (r["kind"], str(r["targetId"])[:8], r.get("opener_guid")) for r in entered) or "no _adopt_target and no _enter_building"))
        parts.append("  the page of the round: guid %s, context %s" % (this.opener_guid, this.context_guid))
        with self.lock:
            browsers = list(self.browsers)
        for browser in browsers:
            try:
                targets = list(browser._page_targets.items())
                adoptions = list(browser._adoptions.items())
                parts.append("  server state: opener's target=%s; _page_targets=%d %s; _adoptions=%s; _dropped=%s; _adopt_errors=%s; _adopt_enabled=%s" % (
                    next((tid for tid, page in targets if page.guid == this.opener_guid), None), len(targets), [tid[:8] for tid, _ in targets][:8],
                    [(tid[:8], a.state, "gone" if a.gone else "live", "opener" if a.opener is not None else "no opener") for tid, a in adoptions],
                    [(tid[:8], trace[:240]) for tid, trace in list(browser._dropped)[-4:]], [tid[:8] for tid in list(browser._adopt_errors)],
                    browser._adopt_enabled))
            except Exception as exc:
                parts.append("  server state could not be read: %r" % (exc,))
        self.seen.add({"kind": "round without adoption", "round": this.label, "text": "\n".join(parts)})
        return "\n" + "\n".join(parts)

    def install_client_hooks(self, patch):
        from invisible_playwright._pw._impl._connection import Connection as OurConnection
        StockConnection = importlib.import_module("playwright._impl._connection").Connection     # the stock client, on purpose (see test_fork)

        patch.setattr(OurConnection, "dispatch", self.wrap_dispatch("our", OurConnection.dispatch))
        patch.setattr(StockConnection, "dispatch", self.wrap_dispatch("stock", StockConnection.dispatch))


def _dump_stacks():
    import sys
    import traceback
    names = {t.ident: t.name for t in threading.enumerate()}
    for ident, frame in sys._current_frames().items():
        print("PROBE thread", names.get(ident, ident), flush=True)
        print("".join(traceback.format_stack(frame)), flush=True)


def _rounds(rig, case, site, new_context):
    """N rounds: a context, a page, the click that makes the site open a popup 100 ms later, the wait for the popup's adoption, the close."""
    for number in range(1, ROUNDS[case] + 1):
        label = "%s round %d" % (case, number)
        this = rig.start_round(label)
        try:
            context = new_context()
            page = context.new_page()
            this.opener_guid = page._impl_obj._guid
            this.context_guid = context._impl_obj._guid
            page.goto(site + "main", wait_until="load")
            page.click("#late")
            if not this.building.wait(WAIT_S):
                rig.finding(label, "the popup's adoption never started" + rig.what_the_hook_saw(this))
            elif HOLD[case] is not None and not this.parked.wait(WAIT_S):
                # The close of a held case waits for the thread to be parked: it is what makes every round held, whatever the order of the threads.
                print("PROBE stacks at", label, flush=True)
                _dump_stacks()
                rig.finding(label, "[hook] the popup's adoption started but its build never reached the hold of its main frame within %.0f s "
                            "(adoption thread ended: %s, opener disposed: %s, context disposed: %s)"
                            % (WAIT_S, this.finished.is_set(), this.opener_gone.is_set(), this.context_gone.is_set()))
            context.close()
        except Exception as exc:
            rig.finding(label, "[driver] the round stopped with %r" % (exc,))
            return
        # Let the popup's adoption thread end before the next round, so what it sends is told in its own round (bounded; no verdict).
        this.finished.wait(SETTLE_S)
        if number % 50 == 0 or any(who == label for who, _ in rig.lines):
            print("PROBE", label, "findings:", len(rig.lines), flush=True)
        if len(rig.lines) >= 3:
            return


def _drive(mode, firefox_binary, rig, case, site, rounds=None):
    rounds = rounds or _rounds
    if mode == "in-process":
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            rounds(rig, case, site, browser.new_context)
        return
    sync_playwright = importlib.import_module("playwright.sync_api").sync_playwright     # the stock client, on purpose (see test_fork)
    from invisible_playwright._juggler.remote import launch_server

    server = launch_server(headless=True, binary_path=firefox_binary, locale="en-US", timezone="Europe/Rome",
                           extra_prefs=GESTURE_NEVER_EXPIRES)
    try:
        with sync_playwright() as p:
            browser = p.firefox.connect(server.ws_endpoint)
            rounds(rig, case, site, browser.new_context)
            browser.close()
    finally:
        server.close()


@pytest.mark.parametrize("mode", ["in-process", "served"])
@pytest.mark.parametrize("case", ["race", "opener-held", "context-held"])
def test_a_context_closed_while_its_popup_is_built_leaves_the_client_whole(firefox_binary, site, monkeypatch, case, mode):
    rig = _Rig(case)
    rig.install_client_hooks(monkeypatch)
    rig.install_server_hooks(monkeypatch)

    # The evidence of a red run (the engine's trace, the Juggler wire, and what the server's hooks read of its own state): armed before the browser is
    # launched, it only listens and saves when the body raises.
    with FailureEvidence("a-context-closed-while-its-popup-is-built-%s-%s" % (case, mode)) as evidence:
        evidence.note_records("server-hooks-seen", rig.seen)
        evidence.arm()
        _drive(mode, firefox_binary, rig, case, site)
        _check_whole(rig, case, mode)


def _check_whole(rig, case, mode):
    if HOLD[case] is not None and rig.held < ROUNDS[case]:
        # A held case that did not hold proves nothing: say it, in the same verdict.
        rig.finding("end", "[hook] the popup's build was held %d time(s) of %d round(s)" % (rig.held, ROUNDS[case]))
    with rig.lock:
        lines = list(rig.lines)
    by_round = {}
    for label, text in lines:
        by_round.setdefault(label, []).append(text)
    shown = ["%s: %s" % (label, text) for label, text in lines[:12]]
    assert not lines, (
        "%s, %s: %d finding(s) in %d of %d round(s) (the popup's build was held %d time(s)); first %d:\n  %s\nrounds with findings: %s"
        % (case, mode, len(lines), len(by_round), ROUNDS[case], rig.held, len(shown), "\n  ".join(shown),
           ", ".join("%s (%d)" % (label, len(texts)) for label, texts in by_round.items())))


# -- a failed download opens a tab, and the client closes the context when the navigation answers ----------------------------------

DL_CASE = "failed-download"
DL_ROUNDS = 60
DL_HITS = 3
TAB_WAIT_S = 30.0       # the extra tab must arrive: a deadline for a loaded runner, not a verdict on the machine


class _DownloadRound(_Round):
    """One round of the failed-download case: the adoption of the extra tab, and whether the opener or the context went while it ran."""

    def __init__(self, label):
        super().__init__(label)
        self.entered = threading.Event()        # `_adopt_target` was entered for a tab whose opener is this round's page
        self.adopting = False                   # between that entry and the return of `_adopt_target`
        self.disposed_during = []               # what was disposed while it ran: "opener" / "context"


class _DownloadRig(_Rig):
    """The same client-side oracle as `_Rig`; the server-side hooks only observe (nothing is held), and count a HIT per round."""

    def __init__(self):
        super().__init__(DL_CASE)
        self.hits = 0
        self.rounds_run = 0
        self.control_error = None

    def start_round(self, label):
        with self.lock:
            self.current = _DownloadRound(label)
            return self.current

    def install_server_hooks(self, patch):
        from invisible_playwright._juggler import server as server_mod
        from invisible_playwright._juggler.dispatcher import Dispatcher

        rig = self
        adopt_target = server_mod.BrowserDispatcher._adopt_target
        dispose = Dispatcher.dispose

        def hooked_adopt_target(self_browser, target_id, session_id, browser_context_id, opener, *args, **kwargs):
            mine = None
            try:
                current = rig.current
                if opener is not None and current.opener_guid is not None and opener.guid == current.opener_guid \
                        and not current.entered.is_set():
                    mine = current
                    mine.adopting = True
                    mine.entered.set()
            except Exception as exc:
                rig.finding(rig.current.label, "[hook] _adopt_target could not record: %r" % (exc,))
            try:
                return adopt_target(self_browser, target_id, session_id, browser_context_id, opener, *args, **kwargs)
            finally:
                if mine is not None:
                    with rig.lock:
                        mine.adopting = False
                        if mine.disposed_during:
                            rig.hits += 1
                    mine.finished.set()

        def hooked_dispose(self_dispatcher, *args, **kwargs):
            try:
                return dispose(self_dispatcher, *args, **kwargs)
            finally:
                try:
                    current = rig.current
                    what = None
                    if current.opener_guid is not None and self_dispatcher.guid == current.opener_guid:
                        what = "opener"
                    elif current.context_guid is not None and self_dispatcher.guid == current.context_guid \
                            and isinstance(self_dispatcher, server_mod.BrowserContextDispatcher):
                        what = "context"
                    if what is not None:
                        with rig.lock:
                            if getattr(current, "adopting", False):
                                current.disposed_during.append(what)
                except Exception as exc:
                    rig.finding(rig.current.label, "[hook] dispose could not record: %r" % (exc,))

        patch.setattr(server_mod.BrowserDispatcher, "_adopt_target", hooked_adopt_target)
        patch.setattr(Dispatcher, "dispose", hooked_dispose)


def _navigate_to_the_failed_download(page, url):
    """Navigate the page to the failed download and return when the navigation answered (a response, or the error that says it did not load)."""
    try:
        page.goto(url, wait_until="commit")
    except Exception as exc:
        if not any(base.__name__ == "Error" for base in type(exc).__mro__):     # the client's own Error (ours or the stock one, or a subclass)
            raise


def _failed_download_rounds(rig, case, site, new_context):
    """The control round (the extra tab does arrive, with the page as its opener), then up to DL_ROUNDS rounds that close the context the moment
    the navigation answers, until DL_HITS of them were hit: the opener or the context disposed while the extra tab's adoption ran."""
    label = "control"
    this = rig.start_round(label)
    try:
        context = new_context()
        page = context.new_page()
        this.opener_guid = page._impl_obj._guid
        this.context_guid = context._impl_obj._guid
        page.goto(site + "main", wait_until="load")
        try:
            with context.expect_page(timeout=TAB_WAIT_S * 1000) as arrived:
                _navigate_to_the_failed_download(page, site + "dl500")
            extra = arrived.value
        except Exception as exc:
            rig.control_error = "the trigger is gone: no extra page arrived within %.0f s of the navigation to a 500 + attachment (%r)" % (TAB_WAIT_S, exc)
            context.close()
            return
        if extra.opener() is not page:
            rig.control_error = "the extra page's opener() is %r, not the page that navigated" % (extra.opener(),)
        context.close()
    except Exception as exc:
        rig.finding(label, "[driver] the control round stopped with %r" % (exc,))
        return
    if this.entered.is_set():
        this.finished.wait(SETTLE_S)
        if number % 50 == 0 or any(who == label for who, _ in rig.lines):
            print("PROBE", label, "findings:", len(rig.lines), flush=True)
        if len(rig.lines) >= 3:
            return

    for number in range(1, DL_ROUNDS + 1):
        if rig.hits >= DL_HITS:
            return
        label = "%s round %d" % (case, number)
        this = rig.start_round(label)
        rig.rounds_run = number
        try:
            context = new_context()
            page = context.new_page()
            this.opener_guid = page._impl_obj._guid
            this.context_guid = context._impl_obj._guid
            page.goto(site + "main", wait_until="load")
            closed = []

            def close_when_it_answers(response, context=context, closed=closed):
                # The close goes out in the client's own turn of the response, before `goto` returns: the extra tab is opened by the
                # browser after that response, and the earlier the close, the closer it is to the tab's build.
                if "/dl500" in response.url and not closed:
                    closed.append(response.status)
                    context.close()

            page.on("response", close_when_it_answers)
            _navigate_to_the_failed_download(page, site + "dl500")
            if not closed:
                context.close()
        except Exception as exc:
            rig.finding(label, "[driver] the round stopped with %r" % (exc,))
            return
        # Let an adoption that started end before the next round, so what it sends is told in its own round (bounded; no verdict).
        if this.entered.is_set():
            this.finished.wait(SETTLE_S)
        if number % 50 == 0 or any(who == label for who, _ in rig.lines):
            print("PROBE", label, "findings:", len(rig.lines), flush=True)
        if len(rig.lines) >= 3:
            return


@pytest.mark.parametrize("mode", ["in-process", "served"])
def test_a_context_closed_as_a_failed_download_opens_its_tab_leaves_the_client_whole(firefox_binary, site, monkeypatch, mode):
    rig = _DownloadRig()
    rig.install_client_hooks(monkeypatch)
    rig.install_server_hooks(monkeypatch)

    _drive(mode, firefox_binary, rig, DL_CASE, site, rounds=_failed_download_rounds)

    print("%s, %s: the race was hit in %d of %d round(s) run" % (DL_CASE, mode, rig.hits, rig.rounds_run))
    assert rig.control_error is None, "%s, %s: %s" % (DL_CASE, mode, rig.control_error)
    with rig.lock:
        lines = list(rig.lines)
    by_round = {}
    for label, text in lines:
        by_round.setdefault(label, []).append(text)
    shown = ["%s: %s" % (label, text) for label, text in lines[:12]]
    assert not lines, (
        "%s, %s: %d finding(s) in %d round(s) (the race was hit in %d round(s)); first %d:\n  %s\nrounds with findings: %s"
        % (DL_CASE, mode, len(lines), len(by_round), rig.hits, len(shown), "\n  ".join(shown),
           ", ".join("%s (%d)" % (label, len(texts)) for label, texts in by_round.items())))
    assert rig.hits >= 1, "%s, %s: the race was not hit in %d rounds: this run proves nothing" % (DL_CASE, mode, DL_ROUNDS)

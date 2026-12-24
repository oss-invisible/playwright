"""The `load` of the about:blank a popup is born with is not told as the load of the page the popup goes to.

NO BROWSER HERE (the passage of `test_a_commit_at_any_point_of_the_hand_over_reaches_the_client_once`, over a scripted Juggler connection).

`window.open()` and then `popup.location = url`: the popup's about:blank says `DOMContentLoaded` and `load`, and the destination commits. When both came
while the page was being handed to its dispatcher, the two states of the about:blank were held, given back as the destination's and said again after the
`page` event: `popup.wait_for_url(url, wait_until="load")` returned before the destination had loaded, and `popup.frames` lacked the address of a frame of
another site inside it (11 popups in 557 on firefox-78, 26 in 714 on the published 77.66.0, Windows, four browsers at once).

The blank page's two states, the destination's commit and its `DOMContentLoaded` are delivered at every placement, in this order, among the four points of the
passage: 20 cases, none sampled. The destination never loads here, so a `load` in what the client was told is the blank page's.

Known-bad input: the code as it was -> the cases with the states of the blank page and the commit both before the hold ends are red.
"""
from __future__ import annotations

import itertools

import pytest

from invisible_playwright._juggler import dispatcher as base
from invisible_playwright._juggler import remote
from invisible_playwright._juggler.server import LocalUtilsDispatcher

from test_a_commit_at_any_point_of_the_hand_over_reaches_the_client_once import DEST, POINTS, STATES, Parking, PopupEngine, _client_view, _install
from test_every_order_of_the_events_of_a_popup_gives_one_page_event import FRAME, TARGET, _thread, _wait

pytestmark = pytest.mark.unit


class LeavingEngine(PopupEngine):
    def blank_loaded(self):
        self.dcl()
        self.load()


def _run(placement):
    """What the client was told, and what the lifecycle holds, with the three events delivered at the points in `placement`."""
    parking, told, announced = Parking(), {}, []
    with pytest.MonkeyPatch.context() as mp:
        _install(mp, parking, told)
        emit = base.Dispatcher.emit

        def page_spy(self, method, params=None):
            if method == "page" and getattr(self, "TYPE", "") == "BrowserContext":
                announced.append(method)
            return emit(self, method, params)
        mp.setattr(base.Dispatcher, "emit", page_spy)
        server = remote._SharedServer()
        browser_type = remote.SharedBrowserType(server)
        LocalUtilsDispatcher(server)
        conn = LeavingEngine()
        browser = remote.SharedBrowserDispatcher(server, browser_type, conn, "firefox/1")
        try:
            context = server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
            server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
            opener_target = next(t for t in conn.sessions if t != TARGET)
            del announced[:]
            conn.attach(opener_target, context.context_id)
            conn.frame()
            conn.commit()          # the initial about:blank
            todo = list(zip(["blank_loaded", "commit_dest", "dcl"], placement))
            for i in range(len(POINTS)):
                assert parking.reached[i].wait(5), "the adoption thread never reached %s" % POINTS[i]
                for event, where in list(todo):
                    if where == i:
                        if event == "commit_dest":
                            conn.start()
                        getattr(conn, event)()
                        todo.remove((event, where))
                parking.release[i].set()
            conn.ready()
            assert _wait(lambda: announced), "the popup was never announced"
            assert _wait(lambda: _thread() is None), "the adoption thread never ended"
            frame = browser._page_targets.get(TARGET).lifecycle.frames[FRAME]
            return _client_view(told), (frame.url, {s for s in frame.states if s in STATES})
        finally:
            parking.open_all()
            try:
                server.shutdown()
            except Exception:
                pass


def test_a_popup_that_left_a_loaded_blank_page_is_not_told_loaded_before_its_own_load():
    wrong, count = [], 0
    for placement in itertools.combinations_with_replacement(range(len(POINTS)), 3):
        count += 1
        (client_url, client_states), (url, states) = _run(placement)
        assert (url, states) == (DEST, {"commit", "domcontentloaded"}), "the engine's own story changed: %r" % ((url, states),)
        if (client_url, {s for s in client_states if s in STATES}) != (url, states):
            wrong.append("blank loaded/commit/DOMContentLoaded at %s: the client has %s at %r" % (
                [POINTS[i] for i in placement], sorted(client_states), client_url))
    assert count == 20
    assert not wrong, "%d of %d orders tell the load of the page the popup left:\n  %s" % (len(wrong), count, "\n  ".join(wrong))

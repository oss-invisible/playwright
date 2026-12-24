"""After our browser has connected two peers over WebRTC, the retail Firefox of the same PC still does (F333).

The mDNS responder of the engine works on the loopback only. When it spoke in the group of every program (224.0.0.251), Windows kept the route of that
group on the loopback interface after our browser had exited, and a Firefox started later sent its own mDNS questions there: the host candidates of the
page, which are ``.local`` names, were never resolved and ICE failed. A page on retail Firefox read it, on a PC where ours had run. Seen on Windows; Linux runs
the same three runs, because the group of our responder is its own on both.

Three runs of one page, two ``RTCPeerConnection`` of the same document joined by a data channel:

1. retail alone, the control: when it does not connect here, or does not offer mDNS candidates, the machine is not one where the question can be asked;
2. ours, which connects and is closed;
3. a retail started afterwards, which must connect like the first.

The outcome is the ``iceconnectionstatechange`` event (``connected`` or ``failed``). Only the kind of each candidate is recorded, never an address.
"""
from __future__ import annotations

import json
from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _window_origin import CASES, launch_case, wait_for

pytestmark = pytest.mark.e2e

CASE = sorted(CASES)[0]

#: Only for a page that never says how ICE ended; an end is an event and comes in seconds.
DEADLINE_S = 90.0

PAGE = """<!doctype html><meta charset=utf-8><title>ice pair</title><script>
(async () => {
  const a = new RTCPeerConnection(), b = new RTCPeerConnection();
  const kinds = [];
  let aHasRemote, bHasRemote;
  const aReady = new Promise(r => aHasRemote = r), bReady = new Promise(r => bHasRemote = r);
  const pass = (ready, to) => e => {
    if (!e.candidate || !e.candidate.candidate) return;
    const parts = e.candidate.candidate.split(" ");
    kinds.push(parts[7] + (parts[4].endsWith(".local") ? "/mdns" : "/address"));
    ready.then(() => to.addIceCandidate(e.candidate));
  };
  a.onicecandidate = pass(bReady, b);
  b.onicecandidate = pass(aReady, a);
  const end = new Promise(r => a.oniceconnectionstatechange = () => {
    if (["connected", "completed", "failed"].includes(a.iceConnectionState)) r(a.iceConnectionState === "failed" ? "failed" : "connected");
  });
  a.createDataChannel("pair");
  await a.setLocalDescription();
  await b.setRemoteDescription(a.localDescription);
  bHasRemote();
  await b.setLocalDescription();
  await a.setRemoteDescription(b.localDescription);
  aHasRemote();
  const state = await end;
  document.documentElement.setAttribute("data-ice", JSON.stringify({state, candidates: [...new Set(kinds)].sort()}));
  a.close();
  b.close();
})();
</script>"""

RESULT_JS = "document.documentElement.getAttribute('data-ice')"
NO_END: Dict[str, Any] = {"state": "no end of ICE before the guard", "candidates": []}


def _retail(executable: str, url: str) -> Dict[str, Any]:
    """One retail Firefox, a fresh profile, closed when the page has said how ICE ended."""
    with RetailSession(executable, CASES[CASE][0], prefs={"remote.prefs.recommended": False}) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        wait_for(driver, lambda: driver.eval(RESULT_JS) is not None, DEADLINE_S)
        said = driver.eval(RESULT_JS)
    return json.loads(said) if said is not None else NO_END


def _ours(firefox_binary: str, url: str) -> Dict[str, Any]:
    with launch_case(firefox_binary, CASE) as browser:
        page = browser.new_page()
        page.goto(url)
        wait_for(page, lambda: page.get_attribute("html", "data-ice") is not None, DEADLINE_S)
        said = page.get_attribute("html", "data-ice")
    return json.loads(said) if said is not None else NO_END


def test_retail_connects_over_ice_after_ours_has_run(firefox_binary):
    executable = retail_executable()
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        url = sites.url("A", "/page")
        before = _retail(executable, url)
        assert before["state"] == "connected" and before["candidates"] == ["host/mdns"], (
            "ENVIRONMENT, no finding about ours: retail Firefox alone, before ours ever ran in this test, does not connect its two peers over mDNS candidates on this machine: %r" % (before,))
        ours = _ours(firefox_binary, url)
        assert ours["state"] == "connected" and ours["candidates"] == ["host/mdns"], (
            "ours does not connect its two peers over mDNS candidates, so this run would not exercise the responder: %r (retail before it: %r)" % (ours, before))
        after = _retail(executable, url)
    print("ICE: retail before %r, ours %r, retail after %r" % (before, ours, after))
    assert after["state"] == "connected", (
        "retail Firefox connected before our browser ran and does not after it: our browser left something on this PC that breaks the WebRTC of another program.\n"
        "  before: %r\n  ours:   %r\n  after:  %r" % (before, ours, after))

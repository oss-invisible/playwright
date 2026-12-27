"""A data channel closes on ours the way it closes on retail Firefox 162: which events each side gets, in which order, with which ``readyState`` and which error (F432).

Mozilla's web test ``webrtc/RTCDataChannel-close.html`` failed on Linux, on retail Firefox and on ours, when a connection with ten channels was closed: one channel of the other
side closed with no ``error``, because Firefox reset its streams one by one and a channel whose opening was still under way was not marked for the reset. Firefox 162 aborts the
whole association instead, and every channel of the other side gets ``error`` and then ``close``. A page reads all of it from the events, so it is compared with the retail
Firefox of the same version, on Linux and on Windows.

One page, two ``RTCPeerConnection`` of the same document, both kinds of channel (announced by ``datachannel``, or ``negotiated`` by both sides):

1. one side closes one channel: the events of the two ends and ``readyState``; then the connection is closed, and a channel that is still open (the canary) tells when that has
   reached the other side, so nothing more can come to the two that were already closed;
2. the connection is closed with ten channels, right after the last one is announced (the moment of the failure above), repeated: each channel of the other side, and the
   channels of the closing side;
3. the same ten channels, announced, with the connection closed only once every one is open on both sides.

What is compared. Which events, in which order, with which ``readyState`` and error: the same set of channel records in every case, and the same count of each wherever the
count is certain (one channel; ten ``negotiated`` or ten announced channels closed once they are all open). Right after the last announcement it is not certain, on retail
Firefox too: whether the answer to a channel's opening has reached the closing side when ``close()`` is called is a race of the two sides, so the number of channels that
still read ``connecting`` changes from run to run. That case is judged by how often each channel record comes, with the rule of the web-platform-tests bank
(``wpt_bank/judge.py``: Fisher's exact test, two-sided, p < ``FREQUENCY_P``). One round (one connection) is one trial: the ten channels of a connection are closed by
one ``close()`` and are not independent of each other, so what is counted for a record is the rounds in which it comes, never the channels. How many channels of one
round still read ``connecting`` is therefore not compared.

Every step waits for an event of the browser. The page keeps what it is doing in an attribute, so a page that never ends says where it stopped.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _window_origin import CASES, launch_case, wait_for

pytestmark = pytest.mark.e2e

# The frequency rule of the bank, loaded by path as its own test loads it.
_SPEC = importlib.util.spec_from_file_location("wpt_bank_judge", Path(__file__).resolve().parents[1] / "wpt_bank" / "judge.py")
judge = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = judge
_SPEC.loader.exec_module(judge)

CASE = sorted(CASES)[0]

#: Only for a page that never ends; every step of the page is an event and the whole page takes seconds.
DEADLINE_S = 90.0

#: Connections closed with ten channels, per case: the failure was a channel out of ten, a few times in a hundred connections. The first case is judged by rounds, and
#: at ten rounds a side the frequency rule could not fail short of "never" against "always"; at fifty, "always" on one side fails 37 rounds or fewer on the other.
ROUNDS = {"datachannel": 50, "datachannelAllOpen": 3, "negotiated": 3}

#: The one case whose count is a race: the connection closes right after the last channel is announced.
RACE = "datachannel"

PAGE = """<!doctype html><meta charset=utf-8><title>channel close</title><script>
const ROUNDS = __ROUNDS__;
const root = document.documentElement;
const doing = what => root.setAttribute("data-step", what);
const once = (target, type) => new Promise(r => target.addEventListener(type, r, {once: true}));
const opened = channel => channel.readyState === "open" ? Promise.resolve() : once(channel, "open");

/* What a channel says: the attribute and the listener, in the order they are called, each with the readyState it reads. */
function watch(channel, log) {
  for (const type of ["closing", "error", "close"]) {
    const note = how => event => {
      let line = how + " " + channel.readyState;
      if (type === "error") {
        const error = event.error;
        line += " " + [event.constructor.name, error && error.constructor.name, error && error.name, error && error.errorDetail,
                       String(error && error.sctpCauseCode)].join("/");
      }
      log.push(line);
    };
    channel["on" + type] = note("on" + type);
    channel.addEventListener(type, note(type));
  }
}

/* The two ends of one channel: announced by the datachannel event, or negotiated by the two sides. */
async function ends(a, b, label, negotiated, id) {
  const options = negotiated ? {negotiated: true, id} : {};
  if (negotiated) return [a.createDataChannel(label, options), b.createDataChannel(label, options)];
  const announced = once(b, "datachannel");
  const mine = a.createDataChannel(label);
  return [mine, (await announced).channel];
}

/* Two peers of this document, connected, with a first channel open on both sides. */
async function connected(negotiated) {
  const a = new RTCPeerConnection(), b = new RTCPeerConnection();
  let aHasRemote, bHasRemote;
  const aReady = new Promise(r => aHasRemote = r), bReady = new Promise(r => bHasRemote = r);
  const pass = (ready, to) => e => { if (e.candidate) ready.then(() => to.addIceCandidate(e.candidate)); };
  a.onicecandidate = pass(bReady, b);
  b.onicecandidate = pass(aReady, a);
  const first = ends(a, b, "first", negotiated, 0);
  await a.setLocalDescription();
  await b.setRemoteDescription(a.localDescription);
  bHasRemote();
  await b.setLocalDescription();
  await a.setRemoteDescription(b.localDescription);
  aHasRemote();
  const [mine, theirs] = await first;
  await Promise.all([opened(mine), opened(theirs)]);
  return {a, b, mine, theirs};
}

async function oneChannel(negotiated) {
  const {a, b, theirs: canary} = await connected(negotiated);
  const [mine, theirs] = await ends(a, b, "one", negotiated, 1);
  await Promise.all([opened(mine), opened(theirs)]);
  const said = {mine: [], theirs: [], canary: []};
  watch(mine, said.mine);
  watch(theirs, said.theirs);
  watch(canary, said.canary);
  const both = Promise.all([once(mine, "close"), once(theirs, "close")]);
  mine.close();
  said.stateOfMineAfterClose = mine.readyState;
  await both;
  const canaryClosed = once(canary, "close");
  a.close();
  await canaryClosed;
  await b.getStats();    /* one more turn through the thread that hands out the events of a connection */
  said.stateAtTheEnd = [mine.readyState, theirs.readyState];
  b.close();
  return said;
}

async function tenChannels(negotiated, allOpen) {
  const {a, b} = await connected(negotiated);
  const channels = [];
  for (let i = 1; i <= 10; i++) {
    const [mine, theirs] = await ends(a, b, "dc" + i, negotiated, i);
    const said = {mine: [], theirs: []};
    watch(mine, said.mine);
    watch(theirs, said.theirs);
    if (negotiated || allOpen) await Promise.all([opened(mine), opened(theirs)]);
    channels.push({mine, theirs, said, closed: once(theirs, "close")});
  }
  a.close();
  for (const channel of channels) channel.said.stateOfMineAfterClose = channel.mine.readyState;
  await Promise.all(channels.map(channel => channel.closed));
  await b.getStats();
  b.close();
  return channels.map(channel => channel.said);
}

(async () => {
  const result = {one: {}, ten: {}};
  for (const kind of ["datachannel", "negotiated"]) {
    doing(kind + ": one channel closed");
    result.one[kind] = await oneChannel(kind === "negotiated");
  }
  for (const kind of Object.keys(ROUNDS)) {
    const negotiated = kind === "negotiated", allOpen = kind === "datachannelAllOpen";
    const seen = {};
    for (let round = 0; round < ROUNDS[kind]; round++) {
      doing(kind + ": connection with ten channels closed, round " + round);
      const here = new Set();
      for (const said of await tenChannels(negotiated, allOpen)) {
        const shape = JSON.stringify(said);
        seen[shape] = seen[shape] || {channels: 0, rounds: 0};
        seen[shape].channels += 1;
        if (!here.has(shape)) seen[shape].rounds += 1;
        here.add(shape);
      }
    }
    result.ten[kind] = Object.keys(seen).sort().map(shape => ({...seen[shape], said: JSON.parse(shape)}));
  }
  root.setAttribute("data-result", JSON.stringify(result));
})().catch(error => root.setAttribute("data-result", JSON.stringify({failed: String(error), step: root.getAttribute("data-step")})));
</script>"""

RESULT_JS = "document.documentElement.getAttribute('data-result')"
STEP_JS = "document.documentElement.getAttribute('data-step')"


def _retail(executable: str, url: str) -> Dict[str, Any]:
    with RetailSession(executable, CASES[CASE][0]) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        wait_for(driver, lambda: driver.eval(RESULT_JS) is not None, DEADLINE_S)
        said, step = driver.eval(RESULT_JS), driver.eval(STEP_JS)
    return json.loads(said) if said is not None else {"failed": "no end before the guard", "step": step}


def _ours(firefox_binary: str, url: str) -> Dict[str, Any]:
    with launch_case(firefox_binary, CASE) as browser:
        page = browser.new_page()
        page.goto(url)
        wait_for(page, lambda: page.get_attribute("html", "data-result") is not None, DEADLINE_S)
        said, step = page.get_attribute("html", "data-result"), page.get_attribute("html", "data-step")
    return json.loads(said) if said is not None else {"failed": "no end before the guard", "step": step}


def _types(lines: list) -> list:
    return [line.split(" ")[0] for line in lines]


def _control(record: Dict[str, Any]) -> None:
    """The retail reference reads the sequence of Mozilla's web test; if not, this run says nothing about ours."""
    assert "failed" not in record, "BROKEN CONTROL, no finding about ours: retail Firefox did not finish the page: %r" % (record,)
    for kind, one in record["one"].items():
        assert _types(one["theirs"]) == ["onclosing", "closing", "onclose", "close"] and "error" not in _types(one["mine"]) and "close" in _types(one["mine"]), (
            "BROKEN CONTROL, no finding about ours: retail Firefox does not close one channel as the web test of Mozilla says (%s): %r" % (kind, one))
    for kind, rounds in ROUNDS.items():
        assert sum(entry["channels"] for entry in record["ten"][kind]) == 10 * rounds and all(
            _types(entry["said"]["theirs"]) == ["onerror", "error", "onclose", "close"] for entry in record["ten"][kind]), (
            "BROKEN CONTROL, no finding about ours: not every channel of the other side gets error and then close on retail Firefox (%s): %r" % (kind, record["ten"][kind]))
    assert "connecting" in _states(record["ten"][RACE]) and _states(record["ten"]["datachannelAllOpen"]) == {"open"}, (
        "BROKEN CONTROL, no finding about ours: on retail Firefox no channel was still opening when the connection closed right after the last announcement, or one "
        "was although all had opened: %r" % (record["ten"],))


def _states(entries: list) -> set:
    """What the channels of the closing side read right after ``close()``."""
    return {entry["said"]["stateOfMineAfterClose"] for entry in entries}


def _rounds(entries: list) -> Dict[str, int]:
    """In how many rounds each channel record comes."""
    return {json.dumps(entry["said"], sort_keys=True): entry["rounds"] for entry in entries}


def _certain(record: Dict[str, Any]) -> Dict[str, Any]:
    """Everything whose count is certain."""
    return {"one": record["one"], "ten": {kind: entries for kind, entries in record["ten"].items() if kind != RACE}}


def _compare(ours: Dict[str, Any], retail: Dict[str, Any]) -> None:
    failed = "a data channel does not close as on retail Firefox.\n  retail: %r\n  ours:   %r" % (retail, ours)
    assert "failed" not in ours, failed
    assert _certain(ours) == _certain(retail), failed
    ours_race, retail_race = _rounds(ours["ten"][RACE]), _rounds(retail["ten"][RACE])
    rounds = ROUNDS[RACE]
    assert set(ours_race) == set(retail_race) and sum(entry["channels"] for entry in ours["ten"][RACE]) == 10 * rounds, failed
    apart = {shape: (ours_race[shape], retail_race[shape]) for shape in ours_race
             if judge.two_sided(ours_race[shape], rounds, retail_race[shape], rounds) < judge.FREQUENCY_P}
    assert not apart, "a channel record comes in (ours, retail) of %d rounds, further apart than the frequency rule of the bank allows: %r\n%s" % (rounds, apart, failed)


def test_a_data_channel_closes_as_on_retail(firefox_binary):
    executable = retail_executable()
    with Sites() as sites:
        sites.route("A", "/page", PAGE.replace("__ROUNDS__", json.dumps(ROUNDS)))
        url = sites.url("A", "/page")
        retail = _retail(executable, url)
        _control(retail)
        ours = _ours(firefox_binary, url)
    print("data channel close, retail: %s" % json.dumps(retail, sort_keys=True))
    print("data channel close, ours:   %s" % json.dumps(ours, sort_keys=True))
    _compare(ours, retail)

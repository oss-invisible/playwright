"""E2E: SpeechRecognition reads as on retail Firefox 162.0.2, and the catalogue of the models is not asked past a context's own road.

From firefox-80 the interface is on, as on retail Firefox 162 (before, `typeof SpeechRecognition` is "undefined", and these tests say so on an older engine). The
page is `tests/data/speech_recognition_page.html`; retail Firefox's reading of it is `tests/data/retail_speech_recognition_162.json`
(`scripts/capture_retail_speech.py`, the same page from the same two servers, `_speech_witness`).

`available()` asks the catalogue of the models with a HEAD (`browser.ml.modelHubRootUrl`, by default `https://model-hub.mozilla.org/`) for the model of a language
it knows. That request is Firefox's own: it goes by the SESSION's road, never by the road of the context that asked. When a context has a road of its own, a proxy
other than the session's, the engine answers "downloadable" without the HEAD, so that nothing of the context's question leaves by another road; with no such
context Mozilla's code runs unchanged and the HEAD goes out as on retail. A download of a model asked from a context with its own road is left waiting, like a
prompt nobody answers. The cases:

* a context with a proxy of its own, the session with a proxy or without, the catalogue reachable or not: every context of the browser, the one on the session's
  road too, reads what retail reads and nothing is asked of the catalogue, neither through a proxy nor direct;
* only the session's proxy: the HEAD goes out through it and the reading is retail's;
* the microphone blocked: start() reads as retail's with the microphone blocked;
* install() with a gesture waits, in a context with a road of its own as on the session's.

The one residue is declared: with a context that has a road of its own in the browser, the contexts on the session's road do not send the HEAD either (the engine's
question carries no context). The first case shows it.
stock-test: tests/test_speech_recognition_as_retail_e2e.py::test_a_context_with_a_road_of_its_own_answers_without_asking_the_catalogue

Hermetic: the pages and the catalogue are on the loopback, the proxies are the lab's (`_doh_servers.DohGateway`), which record every CONNECT.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from _speech_witness import CATALOGUE_PREF, Catalogue, PageServer, catalogue_url, closed_port
from test_doh_through_the_proxy_e2e import PREFS, _hermetic_session, _launch, _page_in  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: The first engine with the interface on.
NEW = "firefox-80"
RETAIL = json.loads((Path(__file__).resolve().parent / "data" / "retail_speech_recognition_162.json").read_text(encoding="utf-8"))["variants"]
BLOCKED = {"permissions.default.microphone": 2}


@pytest.fixture
def site():
    server = PageServer()
    yield server
    server.close()


@pytest.fixture
def catalogue():
    server = Catalogue()
    yield server
    server.close()


def _read(page, url):
    page.goto(url)
    return page.evaluate("() => window.result")


def _install_with_a_gesture(page, url):
    page.goto(url + "?install")
    page.click("#install")
    return page.evaluate("() => window.installAfter()")


def _expected(variant, reaches):
    """What the page reads: retail's from the engine that has the interface, and before it an interface that is not there."""
    if reaches:
        return RETAIL[variant]["page"]
    return {"activation": RETAIL[variant]["page"]["activation"], "surface": {"recognition": "undefined", "webkit": "undefined"}}


def _control_in(context, port, name):
    """A request of ``context`` that the catalogue must see: what proves its record is of this browser."""
    page = context.new_page()
    page.goto(catalogue_url(port) + "control-" + name)
    page.close()


def test_the_retail_reading_is_the_one_the_cases_are_judged_by():
    """The data is retail's: the interface is there, the models in the catalogue are downloadable and the others not, an untouched prompt leaves install() waiting."""
    page = RETAIL["default"]["page"]
    assert page["surface"]["recognition"] == "function"
    assert page["availability"]["en-US"] == page["availability"]["it-IT"] == {"value": "downloadable"}, page["availability"]
    assert page["availability"]["is-IS"] == {"value": "unavailable"}, page["availability"]
    assert RETAIL["default"]["install"]["state"] == "waiting", RETAIL["default"]["install"]
    assert RETAIL["default"]["asked"] and all(method == "HEAD" for method, _ in RETAIL["default"]["asked"]), RETAIL["default"]["asked"]


@pytest.mark.parametrize("session_road,catalogue_state", [("direct", "listening"), ("direct", "closed"), ("proxy", "listening")])
def test_a_context_with_a_road_of_its_own_answers_without_asking_the_catalogue(
        firefox_binary, engine_reaches, gateway, site, catalogue, session_road, catalogue_state):
    reaches = engine_reaches(NEW)
    port = catalogue.port if catalogue_state == "listening" else closed_port()
    session = gateway("session") if session_road == "proxy" else None
    own = gateway("context")
    prefs = dict(PREFS, **{CATALOGUE_PREF: catalogue_url(port)})
    with _launch(firefox_binary, session.proxy if session else None, prefs) as browser:
        own_context, own_page = _page_in(browser, own.proxy)
        session_context, session_page = _page_in(browser)
        readings = {"own road": _read(own_page, site.url), "session road": _read(session_page, site.url)}
        installs = {}
        if reaches:
            installs = {"own road": _install_with_a_gesture(own_page, site.url), "session road": _install_with_a_gesture(session_page, site.url)}
        if catalogue_state == "listening":
            _control_in(own_context, port, "own")
            _control_in(session_context, port, "session")

    expected = _expected("default", reaches)
    assert readings == {"own road": expected, "session road": expected}
    for road, install in installs.items():
        assert install == RETAIL["default"]["install"], (road, install)
    if catalogue_state == "listening":
        paths = [path for _, path in catalogue.requests]
        assert "/control-own" in paths and "/control-session" in paths, ("the catalogue did not see the control requests", catalogue.requests)
        assert catalogue.asked() == [], ("the catalogue was asked past the context's own road", catalogue.asked(),
                                         own.connects, session.connects if session else None)


def test_with_only_the_session_s_road_the_catalogue_is_asked_as_retail_asks_it(firefox_binary, engine_reaches, gateway, site, catalogue):
    reaches = engine_reaches(NEW)
    session = gateway("session")
    prefs = dict(PREFS, **{CATALOGUE_PREF: catalogue.url})
    with _launch(firefox_binary, session.proxy, prefs) as browser:
        context, page = _page_in(browser)
        reading = _read(page, site.url)

    assert reading == _expected("default", reaches)
    assert catalogue.asked() == (RETAIL["default"]["asked"] if reaches else []), (catalogue.asked(), session.connects)
    if reaches:
        assert any(port == catalogue.port for _, port in session.connects), ("the HEAD did not go through the session's proxy", session.connects)


def test_with_the_microphone_blocked_a_start_reads_as_on_retail(firefox_binary, engine_reaches, gateway, site, catalogue):
    reaches = engine_reaches(NEW)
    own = gateway("context")
    prefs = dict(PREFS, **BLOCKED, **{CATALOGUE_PREF: catalogue.url})
    with _launch(firefox_binary, None, prefs) as browser:
        context, page = _page_in(browser, own.proxy)
        reading = _read(page, site.url)

    assert reading == _expected("microphone_blocked", reaches)
    assert catalogue.asked() == [], (catalogue.asked(), own.connects)

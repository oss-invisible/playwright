"""E2E: SpeechRecognition reads as on retail Firefox 162.0.2, and the catalogue of the models is not asked past a context's own road.

From firefox-80 the interface is on, as on retail Firefox 162 (before, `typeof SpeechRecognition` is "undefined", and these tests say so on an older engine). The
page is `tests/data/speech_recognition_page.html`; retail Firefox's reading of it is `tests/data/retail_speech_recognition_162.json`
(`scripts/capture_retail_speech.py`, the same page from the same two servers, `_speech_witness`).

`available()` asks the catalogue of the models with a HEAD (`browser.ml.modelHubRootUrl`, by default `https://model-hub.mozilla.org/`) for the model of a language
it knows. That request is Firefox's own: it goes by the SESSION's road, never by the road of the context that asked. When a context has a road of its own, a proxy
other than the session's, the engine answers "downloadable" without the HEAD, so that nothing of the context's question leaves by another road; with no such
context Mozilla's code runs unchanged and the HEAD goes out as on retail. A download of a model asked from a context with its own road is left waiting, like a
prompt nobody answers, also when the consent is given. The cases:

* a context with a proxy of its own, the session with a proxy or without, the catalogue reachable or not: every context of the browser, the one on the session's
  road too, reads what retail reads and nothing is asked of the catalogue, neither through a proxy nor direct;
* only the session's proxy: the HEAD goes out through it and the reading is retail's;
* the time of available() is a reading too: retail's is that of the HEAD (longer the first time, the connection is new). With a context that has a road of its
  own the engine waits the time it is told (``zoom.stealth.speech.available_first_ms``, then one of ``available_ms``) in place of the HEAD, and over launches taken
  in turn with the session's road it reads, in the median, the time that road takes to the same catalogue: within 5% of it, or within the road's own spread in the
  run if that is larger; told to wait nothing, it does not;
* the microphone blocked: start() reads as retail's with the microphone blocked;
* install() with a gesture waits, in a context with a road of its own as on the session's;
* the consent given (Mozilla's testing switch for its prompt, `ALLOWED`): in a context with a road of its own install() stays pending and nothing is asked of
  the catalogue; with only the session's road Mozilla's code asks the catalogue for the model, through the session's proxy.

The one residue is declared: with a context that has a road of its own in the browser, the contexts on the session's road do not send the HEAD either (the engine's
question carries no context). The first case shows it.
stock-test: tests/test_speech_recognition_as_retail_e2e.py::test_a_context_with_a_road_of_its_own_answers_without_asking_the_catalogue

Hermetic: the pages and the catalogue are on the loopback, the proxies are the lab's (`_doh_servers.DohGateway`), which record every CONNECT.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from statistics import median

import pytest

from _speech_witness import CATALOGUE_PREF, Catalogue, PageServer, catalogue_url, closed_port
from test_doh_through_the_proxy_e2e import PREFS, _hermetic_session, _launch, _page_in  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: The first engine with the interface on.
NEW = "firefox-80"
RETAIL = json.loads((Path(__file__).resolve().parent / "data" / "retail_speech_recognition_162.json").read_text(encoding="utf-8"))["variants"]
BLOCKED = {"permissions.default.microphone": 2}
FIRST_PREF, LATER_PREF = "zoom.stealth.speech.available_first_ms", "zoom.stealth.speech.available_ms"
#: What the lab's catalogue takes to answer a HEAD: the first one of a browser, and each later one.
FIRST_MS, LATER_MS = 1500, 800
#: Two medians of times are the same within this share of the session's road's, or within that road's own spread in the run if it is larger (``_margins``).
MARGIN = 0.05
#: The launches that read each road, in turn: the time of one launch swings by more than the margin, so one says nothing.
LAUNCHES = 8
#: The calls of available() in one launch: the first, which finds the catalogue for the first time, and the later ones.
CALLS = 3
#: The consent of a model download answered "Allow" by Mozilla's own testing switch of its prompt, without a person to click it.
ALLOWED = {"media.webspeech.recognition.model-download.prompt.testing": True, "media.navigator.permission.disabled": True}
#: How long a download allowed by the consent may take to reach the catalogue: the case on the session's road holds it to this, so the case that expects none
#: watches a window in which the other does arrive.
DOWNLOAD_STARTS_S = 15
BLANK = b"<!doctype html><meta charset=utf-8><title>time</title>"
#: The call that only starts what the first question starts (Firefox's utility process), on a language no catalogue has: no HEAD, and no "first".
WARM = 'async () => { await SpeechRecognition.available({langs: ["is-IS"], processLocally: true}); }'
TIMED = """async n => {
  const times = [];
  for (let i = 0; i < n; i++) {
    const start = performance.now();
    const answer = await SpeechRecognition.available({langs: ["en-US"], processLocally: true});
    times.push([performance.now() - start, answer]);
  }
  return times;
}"""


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


def _model_requests(catalogue):
    """What the browser asked of the catalogue for a model, as soon as there is a GET, or all there is after ``DOWNLOAD_STARTS_S``."""
    deadline = time.monotonic() + DOWNLOAD_STARTS_S
    while time.monotonic() < deadline:
        asked = catalogue.asked()
        if any(method == "GET" for method, _ in asked):
            return asked
        time.sleep(0.1)
    return catalogue.asked()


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


def _timed(page, url, calls):
    """(first, later...) times in ms of ``calls`` available() in ``page``, which asks nothing on its own."""
    page.goto(url)
    page.evaluate(WARM)
    answers = page.evaluate(TIMED, calls)
    assert [answer for _, answer in answers] == ["downloadable"] * calls, answers
    return [ms for ms, _ in answers]


def _first_and_later(launches):
    """The median, over ``launches``, of the first call and of the later ones."""
    return median(times[0] for times in launches), median(ms for times in launches for ms in times[1:])


def _margins(session):
    """What two medians may differ by and still be one time, for the first call and for the later ones: MARGIN of the session's road, or that road's own noise in this
    run if it is larger, how far its even launches are from its odd ones."""
    whole, even, odd = _first_and_later(session), _first_and_later(session[0::2]), _first_and_later(session[1::2])
    return tuple(max(MARGIN * w, abs(a - b)) for w, a, b in zip(whole, even, odd))


def _as_the_session(own, session):
    """Whether the first call and the later ones take, in the median, what they take on the session's road."""
    return all(abs(a - b) <= margin for a, b, margin in zip(_first_and_later(own), _first_and_later(session), _margins(session)))


@pytest.mark.wall_clock
def test_the_time_of_an_answer_without_the_catalogue_is_the_time_of_the_session_s_road(firefox_binary, engine_reaches, gateway, catalogue):
    reaches = engine_reaches(NEW)
    blank = PageServer(BLANK)
    own = gateway("context")
    prefs = dict(PREFS, **{CATALOGUE_PREF: catalogue.url})
    try:
        if not reaches:
            with _launch(firefox_binary, None, prefs) as browser:
                context, page = _page_in(browser)
                page.goto(blank.url)
                assert page.evaluate("() => typeof SpeechRecognition") == "undefined"
            return

        def on_the_session_s_road():
            # No context of the browser has a road of its own, so Firefox's own code sends the HEAD.
            catalogue.slow(FIRST_MS, LATER_MS)
            del catalogue.requests[:]
            with _launch(firefox_binary, None, prefs) as browser:
                context, page = _page_in(browser)
                times = _timed(page, blank.url, CALLS)
            assert catalogue.asked(), ("the session's road did not ask the catalogue", catalogue.requests)
            assert times[0] >= FIRST_MS and min(times[1:]) >= LATER_MS, ("the session's road did not wait the catalogue", times)
            return times

        def with_a_road_of_its_own(first, later):
            del catalogue.requests[:]
            with _launch(firefox_binary, None, dict(prefs, **{FIRST_PREF: first, LATER_PREF: later})) as browser:
                context, page = _page_in(browser, own.proxy)
                times = _timed(page, blank.url, CALLS)
            assert catalogue.asked() == [], (catalogue.asked(), own.connects)
            return times

        session, declared = [], []
        for _ in range(LAUNCHES):      # in turn on one machine: what slows the runner for a while slows both roads
            session.append(on_the_session_s_road())
            declared.append(with_a_road_of_its_own(FIRST_MS, ",".join([str(LATER_MS)] * 16)))
        broken = [with_a_road_of_its_own(0, "") for _ in range(2)]
    finally:
        blank.close()

    numbers = "ms of (first call, later calls): session %s, declared %s, margin %s, told to wait nothing %s; launches: session %s, declared %s, told to wait nothing %s" % (
        _first_and_later(session), _first_and_later(declared), _margins(session), _first_and_later(broken), session, declared, broken)
    assert _as_the_session(declared, session), numbers
    assert not _as_the_session(broken, session), "the test is blind: a road told to wait nothing reads as the session's. " + numbers
    assert False, "PROBELINE " + numbers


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


def test_a_context_with_a_road_of_its_own_downloads_nothing_when_the_download_is_allowed(firefox_binary, engine_reaches, gateway, site, catalogue):
    reaches = engine_reaches(NEW)
    own = gateway("context")
    prefs = dict(PREFS, **ALLOWED, **{CATALOGUE_PREF: catalogue.url})
    with _launch(firefox_binary, None, prefs) as browser:
        context, page = _page_in(browser, own.proxy)
        if not reaches:
            page.goto(site.url)
            assert page.evaluate("() => typeof SpeechRecognition") == "undefined"
            return
        install = _install_with_a_gesture(page, site.url)
        asked = _model_requests(catalogue)
        after = page.evaluate("() => window.install")
        _control_in(context, catalogue.port, "own")

    assert asked == [] == catalogue.asked(), ("a model was asked for a context with a road of its own", asked, catalogue.asked(), own.connects)
    assert install == after == {"state": "waiting", "active": True}, (install, after)
    assert "/control-own" in [path for _, path in catalogue.requests], ("the catalogue did not see the control request", catalogue.requests)


def test_with_only_the_session_s_road_an_allowed_download_takes_it(firefox_binary, engine_reaches, gateway, site, catalogue):
    reaches = engine_reaches(NEW)
    session = gateway("session")
    prefs = dict(PREFS, **ALLOWED, **{CATALOGUE_PREF: catalogue.url})
    with _launch(firefox_binary, session.proxy, prefs) as browser:
        context, page = _page_in(browser)
        if not reaches:
            page.goto(site.url)
            assert page.evaluate("() => typeof SpeechRecognition") == "undefined"
            return
        _install_with_a_gesture(page, site.url)
        asked = _model_requests(catalogue)

    assert any(method == "GET" for method, _ in asked), ("the allowed download did not ask the catalogue for the model", asked, session.connects)
    assert any(port == catalogue.port for _, port in session.connects), ("the download did not go through the session's proxy", session.connects)

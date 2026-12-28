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
  own the engine waits the time it is told (``zoom.stealth.speech.available_first_ms``, then one of ``available_ms``) in place of the HEAD, and it reads within
  5% of the time the session's road takes to the same catalogue, or within what the session's road differs from itself when that is more; told to wait nothing,
  it does not. Each road is read on ``LAUNCHES`` browsers, the two roads in turn, and the medians over the browsers are compared: one call on one browser carries
  the jitter of the runner. What is timed starts once the browser's recognition is up: a first whole question (the utility process, the local model store) is
  asked and awaited before, on both roads alike, because that work is Mozilla's, the same on both, and takes a different time at every start. The road is then
  left idle for longer than ``IDLE_S``, so that the call timed first pays it again, as after a connection closed for being idle;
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
#: Two times are the same within this share of the session's road's, or within what the session's road differs from itself when that is more
#: (:func:`_as_the_session`). The share is never raised.
MARGIN = 0.05
#: The browsers each road is read on: a browser gives one first call, so a road's first time is a median over browsers.
LAUNCHES = 8
#: After this long without a question the next one pays the first time again, on the declared road as on the session's: ``network.http.http2.timeout``, in seconds.
IDLE_S = 1
IDLE_PREF = "network.http.http2.timeout"
#: The consent of a model download answered "Allow" by Mozilla's own testing switch of its prompt, without a person to click it.
ALLOWED = {"media.webspeech.recognition.model-download.prompt.testing": True, "media.navigator.permission.disabled": True}
#: How long a download allowed by the consent may take to reach the catalogue: the case on the session's road holds it to this, so the case that expects none
#: watches a window in which the other does arrive.
DOWNLOAD_STARTS_S = 15
BLANK = b"<!doctype html><meta charset=utf-8><title>time</title>"
#: A whole question, awaited before anything is timed: its answer is the event after which the browser's recognition is up.
WARM = 'async () => SpeechRecognition.available({langs: ["en-US"], processLocally: true})'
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


def _timed(page, url, calls, once_up):
    """(first, later...) times in ms of ``calls`` available() in ``page``, which asks nothing on its own. ``once_up`` runs between the question that brings
    recognition up and the idle time that ends before the first call timed."""
    page.goto(url)
    assert page.evaluate(WARM) == "downloadable"
    once_up()
    page.wait_for_timeout(IDLE_S * 1500)
    answers = page.evaluate(TIMED, calls)
    assert [answer for _, answer in answers] == ["downloadable"] * calls, answers
    return [ms for ms, _ in answers]


def _of_a_road(browsers):
    """(first, later) times in ms of a road: the medians, over its browsers, of the first call and of the median of the later ones."""
    return median(times[0] for times in browsers), median(median(times[1:]) for times in browsers)


def _as_the_session(own, session):
    """Whether the first call and the later ones take on a road what they take on the session's: within MARGIN of the session's, or within what the session's road
    differs from itself (its browsers at the even places against those at the odd ones) when that is more. The larger of the two, never their sum."""
    noise = [abs(a - b) for a, b in zip(_of_a_road(session[0::2]), _of_a_road(session[1::2]))]
    return all(abs(a - b) <= max(MARGIN * b, own_noise) for a, b, own_noise in zip(_of_a_road(own), _of_a_road(session), noise))


@pytest.mark.wall_clock
def test_the_time_of_an_answer_without_the_catalogue_is_the_time_of_the_session_s_road(firefox_binary, engine_reaches, gateway, catalogue):
    reaches = engine_reaches(NEW)
    blank = PageServer(BLANK)
    own = gateway("context")
    prefs = dict(PREFS, **{CATALOGUE_PREF: catalogue.url, IDLE_PREF: IDLE_S})
    try:
        if not reaches:
            with _launch(firefox_binary, None, prefs) as browser:
                context, page = _page_in(browser)
                page.goto(blank.url)
                assert page.evaluate("() => typeof SpeechRecognition") == "undefined"
            return

        # The session's road: no context of the browser has a road of its own, so Firefox's own code sends the HEAD.
        def on_the_session_s_road():
            def far():
                # The question that brought recognition up went to the catalogue, answered at once; from here it answers as a far one.
                assert catalogue.asked(), ("the session's road did not ask the catalogue", catalogue.requests)
                catalogue.forget()
                catalogue.slow(FIRST_MS, LATER_MS)

            catalogue.forget()
            catalogue.slow(0, 0)
            with _launch(firefox_binary, None, prefs) as browser:
                context, page = _page_in(browser)
                times = _timed(page, blank.url, 5, far)
            assert catalogue.asked(), ("the session's road did not ask the catalogue", catalogue.requests)
            assert times[0] >= FIRST_MS and min(times[1:]) >= LATER_MS, ("the session's road did not wait the catalogue", times)
            return times

        def with_a_road_of_its_own(first, later):
            catalogue.forget()
            with _launch(firefox_binary, None, dict(prefs, **{FIRST_PREF: first, LATER_PREF: later})) as browser:
                context, page = _page_in(browser, own.proxy)
                times = _timed(page, blank.url, 5, lambda: None)
            assert catalogue.asked() == [], (catalogue.asked(), own.connects)
            return times

        # The two roads in turn, and which goes first changes with each pair: what drifts on the runner falls on both.
        waits = ",".join([str(LATER_MS)] * 16)
        session, declared = [], []
        for pair in range(LAUNCHES):
            if pair % 2:
                declared.append(with_a_road_of_its_own(FIRST_MS, waits))
                session.append(on_the_session_s_road())
            else:
                session.append(on_the_session_s_road())
                declared.append(with_a_road_of_its_own(FIRST_MS, waits))
        broken = [with_a_road_of_its_own(0, "")]
    finally:
        blank.close()

    assert _as_the_session(declared, session), ("declared", declared, "session", session)
    assert not _as_the_session(broken, session), ("told to wait nothing and still as the session", broken, session)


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

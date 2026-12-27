"""The wrapper's side of the persona file (`invisible_core.persona_file`): the launch declares what the file records, the server writes it
into the profile it makes and watches it, and a change of the five values a person may change reaches the browser, the contexts and the
pages' keyboards.

The core holds the file, the rules of a change and the message (`invisible_core/tests/test_persona_file.py`); here, with the engine's
process replaced by a stand-in that records what it is sent, what the wrapper wires is read back. Nothing starts a browser.

Known-bad: `persona.json` absent from the profile of a launch; its key in `user.js`; a change of the file that sends nothing to the engine,
or that reaches a context whose caller wrote its own zone; a keyboard that changes only for the pages made afterwards; a context made after
a change that is given the zone the session had at its launch.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib
import sys
import threading
from unittest import mock

import pytest
from invisible_core import decide_session_locale, generate_profile
from invisible_core.juggler.connection import EventListeners
from invisible_core.juggler.keyboard import Keyboard
from invisible_core._webgl_personas import WEBGL_PERSONA_PREF
from invisible_core.process import SessionToken
from invisible_core.persona_file import (APPLY_PERSONA_LIVE, PERSONA_PREF, SET_GEOLOCATION, LiveState, Location, parse_persona, state_for,
                                         take_persona, values_from_declaration, values_of_launch)

from _browser_census import closes_with_the_test
from _lab_egress import an_exit
from invisible_playwright import _session
from invisible_playwright._juggler import server as module
from invisible_playwright._juggler.server import BrowserTypeDispatcher, JugglerServer, take_session_motion

pytestmark = pytest.mark.unit

SEED = 7
POSITION = {"latitude": 40.7, "longitude": -74.0, "accuracy": 3000.0}


class _Engine(EventListeners):
    def __init__(self):
        EventListeners.__init__(self)
        closes_with_the_test(self)
        self.sent = []
        self._n = 0

    def send(self, method, params=None, session=None, timeout=30.0):
        self.sent.append((method, params))
        if method == "Browser.createBrowserContext":
            self._n += 1
            return {"browserContextId": "ctx-%d" % self._n}
        return {"browserContextId": "ctx-1", "targetId": "t-1"}

    def startup_send(self, method, params=None):
        return self.send(method, params)

    def close(self, timeout=5.0):
        pass


def _held_files(root):
    """The files of the profile the core writes (the session's lock, held open, is not one of them)."""
    return {name: (root / name).read_bytes() for name in ("user.js", "persona.json") if (root / name).is_file()}


class _Launched:
    """A launch through `op_launch`, with the engine's process replaced: the browser dispatcher, the engine, and what the profile held when the
    engine was started."""

    def __init__(self, monkeypatch, *, pin=None, position=POSITION, seed=SEED, hand_written=None):
        monkeypatch.setattr(_session, "resolve_executable", lambda path: pathlib.Path("firefox"))
        from invisible_playwright.launcher import InvisiblePlaywright

        session = InvisiblePlaywright(seed=seed, binary_path="firefox", pin=pin)
        session._timezone, session._locale, session._exit = "America/New_York", decide_session_locale("en-US"), an_exit()
        session._geolocation = dict(position) if position else None
        session._session_token = SessionToken.mint()
        self.session = session
        self.prefs = session._build_prefs()
        self.prefs.update(hand_written or {})                                   # prefs a caller wrote by hand, as `extra_prefs` lands in the composition
        env = session._build_env(self.prefs)
        self.engine = _Engine()
        self.profile_held = {}
        server = self.server = JugglerServer()
        server.attach(type("R", (), {"emit_message": lambda self, m: None})())
        launched = self

        def fake_launch(executable, profile_dir, **kwargs):
            root = pathlib.Path(profile_dir)
            launched.profile = root
            launched.profile_held = _held_files(root)
            return launched.engine

        monkeypatch.setattr(module.juggler, "launch", fake_launch)
        result = BrowserTypeDispatcher(server).op_launch(
            {"executablePath": "x", "firefoxUserPrefs": self.prefs, "env": [{"name": k, "value": v} for k, v in env.items()]})
        self.browser = server.object(result["browser"]["guid"])

    def close(self):
        self.server.shutdown()


@pytest.fixture
def launched(monkeypatch):
    run = _Launched(monkeypatch, pin={"dark_theme": True})
    yield run
    run.close()


def _file(run):
    return json.loads(run.profile_held["persona.json"])


def test_a_launch_writes_the_persona_file_with_what_it_declares_and_its_key_never_reaches_user_js(launched):
    doc = _file(launched)
    assert doc["seed"] == SEED and doc["pin"] == {"dark_theme": True}
    assert doc["timezone"] == "America/New_York" and doc["languages"] == ["en-US", "en"] and doc["location"] == POSITION
    assert doc["keyboard"] == launched.prefs[module.KEYBOARD_LAYOUT_PREF]
    assert PERSONA_PREF not in launched.profile_held["user.js"].decode("utf-8")
    assert "invisible.server" not in launched.profile_held["user.js"].decode("utf-8")
    assert launched.browser._persona_watcher is not None and launched.browser.live is not None


def test_the_launcher_declares_the_seed_the_pin_and_the_position_and_never_takes_a_callers_own(monkeypatch):
    run = _Launched(monkeypatch, pin={"dark_theme": True})
    try:
        declared = json.loads(run.prefs[PERSONA_PREF])
        assert declared == {"seed": SEED, "pin": {"dark_theme": True}, "location": POSITION}
        assert PERSONA_PREF not in take_session_motion(run.prefs)[0]
    finally:
        run.close()
    from invisible_core import generate_profile
    prefs = _session.build_prefs(profile=generate_profile(seed=SEED), locale=decide_session_locale("en-US"), timezone="Europe/Rome",
                                 extra_prefs={PERSONA_PREF: "mine"}, virtual_display=False, cursor_engine="python", humanize=False,
                                 session_seed=None)
    assert PERSONA_PREF not in prefs or prefs[PERSONA_PREF] == "mine"       # no seed: nothing declared by the launcher


def _watch(run):
    run.browser._persona_watcher.stop()          # the test looks by hand: no look of the thread between two lines
    run.engine.sent.clear()


def _edit(run, **changes):
    path = run.profile / "persona.json"
    path.write_bytes((json.dumps(dataclasses.replace(parse_persona(path.read_bytes()), **changes).to_json()) + "\n").encode("utf-8"))
    return run.browser._persona_watcher.poll()


def test_a_change_of_the_file_reaches_the_default_context_and_a_context_with_its_own_zone_keeps_it(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        own = browser.op_new_context({"timezoneId": "Asia/Tokyo"})      # the zone is the one thing this caller wrote: the language and the position are the session's
        default = browser.op_default_context({})                         # a launch with a persona file writes none of the three: the session's are the context's (decision wrapper-18)
        contexts = {c.context_id: c for c in browser.contexts}
        assert contexts[None].follows == {"timezone", "languages", "location"}
        assert [c.follows for c in browser.contexts if c.context_id][0] == {"languages", "location"}
        _watch(run)
        assert _edit(run, timezone="Europe/Rome", languages=("it-IT", "it", "en-US", "en")) is not None
        names = [name for name, _ in run.engine.sent]
        assert names == [APPLY_PERSONA_LIVE]
        applied = run.engine.sent[0][1]
        own_id = [c.context_id for c in browser.contexts if c.context_id][0]
        assert applied["contexts"] == [{"browserContextId": own_id, "locale": "it-IT, it, en-US, en"},
                                       {"timezoneId": "Europe/Rome", "locale": "it-IT, it, en-US, en"}]
        assert applied["prefs"] == {"intl.accept_languages": "it-IT, it, en-US, en", "juggler.locale.override": "it-IT, it, en-US, en",
                                    "juggler.locale.regional": "it-IT",        # a change of language always says the regional format
                                    "juggler.timezone.override": "Europe/Rome"}
        assert default is not None and own is not None
    finally:
        run.close()


@pytest.mark.parametrize("make", ["op_new_context", "op_default_context"])
def test_a_change_that_comes_while_a_context_is_made_waits_for_it_and_then_reaches_it(monkeypatch, make):
    """The fixed interleaving: the change is looked at (its own thread) after the context's options went to the engine and before the context is
    in the list a change is sent to. The change is applied after the context is made and the context has the new zone: with no lock the change
    went over the contexts of the list, the new one was not in it, and it kept the zone of its options for good."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        _watch(run)
        options_sent, threads, over_inside = browser._apply_context_options, [], []
        path = run.profile / "persona.json"

        def options_then_the_change(context_id, params):
            options_sent(context_id, params)
            path.write_bytes((json.dumps(dataclasses.replace(parse_persona(path.read_bytes()), timezone="Europe/Rome").to_json()) + "\n").encode())
            thread = threading.Thread(target=browser._persona_watcher.poll)
            thread.start()
            threads.append(thread)
            thread.join(0.3)                      # long enough for a change that nothing holds back to be over
            over_inside.append(not thread.is_alive())

        monkeypatch.setattr(browser, "_apply_context_options", options_then_the_change)
        reply = getattr(browser, make)({})                                        # the caller writes none of the three: the session's are the context's (decision wrapper-18)
        threads[0].join(10)
        assert not threads[0].is_alive() and over_inside == [False], "the change was applied while the context was being made"
        made = browser.contexts[-1]
        assert reply["context"]["guid"] == made.guid and "timezone" in made.follows
        applied = [params for name, params in run.engine.sent if name == APPLY_PERSONA_LIVE]
        assert len(applied) == 1
        assert [e for e in applied[0]["contexts"] if e.get("browserContextId") == made.context_id and e.get("timezoneId") == "Europe/Rome"]
        assert browser.live.values.timezone == "Europe/Rome"
    finally:
        run.close()


def test_a_context_a_remote_client_makes_after_a_change_is_given_what_the_session_declares_now(monkeypatch):
    """`launch_server` + `connect`: the client process has no `state_for` (the state is in the server's process) and the server fills what a
    standard client leaves out from the defaults it took ONCE at launch (`RemoteEndpoint._prepared`). A context made after a change must have
    the zone, the language and the position of the session now, and follow the session in them, as a context of the in-process client does."""
    from invisible_playwright._juggler.remote import RemoteEndpoint
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        browser.op_default_context({})                                            # the caller writes none of the three: the session's are the context's (decision wrapper-18)
        _watch(run)
        assert _edit(run, timezone="Europe/Rome", languages=("it-IT", "it", "en-US", "en"), location=Location(41.9, 12.5, 4000.0)) is not None
        endpoint = RemoteEndpoint.__new__(RemoteEndpoint)
        endpoint.browser, endpoint.context_options_override = browser, False
        endpoint.context_defaults = {"timezoneId": "America/New_York", "locale": "en-US", "geolocation": POSITION}      # taken once, at the launch
        message = endpoint._prepared({"guid": browser.guid, "method": "newContext", "params": {}})
        run.engine.sent.clear()
        browser.op_new_context(message["params"])
        sent = dict((name, params) for name, params in run.engine.sent if name in ("Browser.setTimezoneOverride", "Browser.setGeolocationOverride"))
        assert sent["Browser.setTimezoneOverride"]["timezoneId"] == "Europe/Rome", "a remote client's context got the zone the session had at its launch"
        assert sent["Browser.setGeolocationOverride"]["geolocation"]["latitude"] == 41.9
        assert browser.contexts[-1].follows == {"timezone", "languages", "location"}
    finally:
        run.close()


def test_a_new_position_goes_to_each_context_that_follows_by_the_command_that_exists(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        run.browser.op_default_context({})                                        # the caller writes none of the three: the session's are the context's (decision wrapper-18)
        _watch(run)
        assert _edit(run, location=Location(35.0, 139.0, 2000.0)) is not None
        assert run.engine.sent == [(SET_GEOLOCATION, {"geolocation": {"latitude": 35.0, "longitude": 139.0, "accuracy": 2000.0}})]
    finally:
        run.close()


def test_a_fixed_value_edited_in_the_file_sends_nothing(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        run.browser.op_default_context({})
        _watch(run)
        assert _edit(run, seed=11) is None
        assert run.engine.sent == []
    finally:
        run.close()


def test_a_new_keyboard_reaches_the_pages_that_exist_and_the_ones_made_later_and_sends_nothing(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        page = type("P", (), {})()
        page.actions = type("A", (), {})()
        page.actions.keyboard = Keyboard(object(), "s", None, acts=None, layout=run.browser.layout)
        context = run.browser.op_default_context({})
        run.browser.contexts[-1].pages.append(page)
        _watch(run)
        assert _edit(run, keyboard="0419:00000419;0409:00000409") is not None
        assert page.actions.keyboard.layouts == ["00000419", "00000409"]
        assert run.browser.layout == "0419:00000419;0409:00000409" and run.engine.sent == []
        seen = {}

        class _Actions:
            def __init__(self, conn, session, lifecycle, injected, **kw):
                seen.update(kw)

        monkeypatch.setattr(module, "Actions", _Actions)
        run.browser.actions_for_page("S", lifecycle=None, injected=None, number=2)
        assert seen["layout"] == "0419:00000419;0409:00000409" and context is not None
    finally:
        run.close()


def test_a_context_made_after_a_change_is_given_what_the_session_declares_now(monkeypatch):
    """The in-process client does not write the zone, the language and the position of a context while the session has a persona file: the server
    gives the session's values at that moment, so a context made after a change has the new ones."""
    run = _Launched(monkeypatch)
    try:
        token = run.browser._persona_token
        state = state_for(token)
        assert state is run.browser.live and not state.changed()
        launcher = _Defaults()
        launcher._session_token = type("T", (), {"value": token})()
        before = {"timezone_id": "America/New_York", "locale": "en-US", "geolocation": POSITION, "viewport": {"width": 1}}
        assert launcher._defaults_this_side_gives(before) == {"viewport": {"width": 1}}       # the persona file decides these three, not the launch's copy
        assert before["timezone_id"] == "America/New_York"
        _watch(run)
        _edit(run, timezone="Europe/Rome", languages=("it-IT", "it"))
        run.engine.sent.clear()
        made = _session.merged_context_kwargs(launcher._defaults_this_side_gives(before), {})
        assert made.pop("viewport") == {"width": 1}                                           # the rest of the defaults goes on as it was
        run.browser.op_new_context(_protocol_options(made))
        sent = _sent_about_a_context(run)
        assert sent["Browser.setTimezoneOverride"]["timezoneId"] == "Europe/Rome"
        assert sent["Browser.setLocaleOverride"]["locale"] == "it-IT, it"
        assert sent["Browser.setGeolocationOverride"]["geolocation"] == POSITION
    finally:
        run.close()
    assert state_for(token) is None                            # the end of the session takes its state out
    assert launcher._defaults_this_side_gives(before) is before    # no state, no persona file: the launch's defaults stay


def _protocol_options(kwargs):
    """The options a client puts in `newContext` for these keywords (the zone is the only one spelled differently)."""
    return {("timezoneId" if key == "timezone_id" else key): value for key, value in kwargs.items()}


def _sent_about_a_context(run):
    return dict((name, params) for name, params in run.engine.sent
                if name in ("Browser.setTimezoneOverride", "Browser.setLocaleOverride", "Browser.setGeolocationOverride"))


def _remote_endpoint(browser, defaults, override=False):
    from invisible_playwright._juggler.remote import RemoteEndpoint
    endpoint = RemoteEndpoint.__new__(RemoteEndpoint)
    endpoint.browser, endpoint.context_options_override, endpoint.context_defaults = browser, override, dict(defaults)
    return endpoint


def test_with_no_change_a_remote_client_and_an_in_process_one_make_the_context_the_launch_declared(monkeypatch):
    """The first context, before any change of the file, is given what the launch declared whoever makes it: the same three commands and the same
    values as a context that carries the launch's defaults itself. The two that leave the three to the session follow it in all three; the one whose caller
    wrote them is the caller's, whatever it wrote (the very values the session has): "a field written is the writer's", the one rule of `follows`."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        declared = {"timezoneId": "America/New_York", "locale": "en-US", "geolocation": POSITION}
        run.engine.sent.clear()
        browser.op_new_context(dict(declared))                                                  # the launch's own copy, written by the caller
        reference = _sent_about_a_context(run)
        assert set(reference) == {"Browser.setTimezoneOverride", "Browser.setLocaleOverride", "Browser.setGeolocationOverride"}
        run.engine.sent.clear()
        message = _remote_endpoint(browser, declared)._prepared({"guid": browser.guid, "method": "newContext", "params": {}})
        assert not set(message["params"]) & {"timezoneId", "locale", "geolocation"}             # this side writes none of them: the server gives them
        browser.op_new_context(message["params"])
        remote = _sent_about_a_context(run)
        run.engine.sent.clear()
        launcher = _Defaults()
        launcher._session_token = type("T", (), {"value": browser._persona_token})()
        in_process = {"timezone_id": "America/New_York", "locale": "en-US", "geolocation": POSITION}
        browser.op_new_context(_protocol_options(_session.merged_context_kwargs(launcher._defaults_this_side_gives(in_process), {})))
        local = _sent_about_a_context(run)
        for sent in (remote, local):
            assert {name: {k: v for k, v in params.items() if k != "browserContextId"} for name, params in sent.items()} == {
                name: {k: v for k, v in params.items() if k != "browserContextId"} for name, params in reference.items()}
        assert [c.follows for c in browser.contexts[-3:]] == [frozenset(), frozenset({"timezone", "languages", "location"}), frozenset({"timezone", "languages", "location"})]
    finally:
        run.close()


def test_a_remote_client_with_the_override_gets_the_session_s_values_over_what_it_wrote(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        endpoint = _remote_endpoint(browser, {"timezoneId": "America/New_York", "locale": "en-US", "geolocation": POSITION}, override=True)
        written = {"timezoneId": "Asia/Tokyo", "locale": "ja-JP", "geolocation": {"latitude": 1.0, "longitude": 2.0, "accuracy": 3.0}, "colorScheme": "dark"}
        params = endpoint._prepared({"guid": browser.guid, "method": "newContext", "params": dict(written)})["params"]
        assert params == {"colorScheme": "dark"}                                                # the three are the session's to give; the rest is the client's
        _watch(run)
        assert _edit(run, timezone="Europe/Rome") is not None
        run.engine.sent.clear()
        browser.op_new_context(params)
        assert _sent_about_a_context(run)["Browser.setTimezoneOverride"]["timezoneId"] == "Europe/Rome"
        assert browser.contexts[-1].follows == {"timezone", "languages", "location"}
    finally:
        run.close()


def test_a_context_with_a_proxy_of_its_own_is_given_no_value_of_the_session_and_follows_nothing(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        seen = []
        monkeypatch.setattr(module, "own_proxy_context", lambda params, *rest, **kw: (seen.append(params) or None, params))     # the exit of that proxy decides them
        declared = {"timezoneId": "America/New_York", "locale": "en-US", "geolocation": POSITION}
        endpoint = _remote_endpoint(browser, declared)
        message = endpoint._prepared({"guid": browser.guid, "method": "newContext", "params": {"proxy": {"server": "http://p:1"}}})
        assert set(message["params"]) == {"proxy"}
        run.engine.sent.clear()
        browser.op_new_context(message["params"])
        assert _sent_about_a_context(run) == {} and browser.contexts[-1].follows == frozenset()
        assert seen == [{"proxy": {"server": "http://p:1"}}]
    finally:
        run.close()


def test_a_context_that_writes_its_own_zone_keeps_it_and_the_session_gives_it_the_rest(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        message = _remote_endpoint(browser, {"timezoneId": "America/New_York", "locale": "en-US", "geolocation": POSITION})._prepared(
            {"guid": browser.guid, "method": "newContext", "params": {"timezoneId": "Asia/Tokyo"}})
        assert message["params"] == {"timezoneId": "Asia/Tokyo"}
        run.engine.sent.clear()
        browser.op_new_context(message["params"])
        sent = _sent_about_a_context(run)
        assert sent["Browser.setTimezoneOverride"]["timezoneId"] == "Asia/Tokyo" and sent["Browser.setLocaleOverride"]["locale"] == "en-US, en"
        assert sent["Browser.setGeolocationOverride"]["geolocation"] == POSITION
        own = browser.contexts[-1]
        assert own.follows == {"languages", "location"}
        _watch(run)
        assert _edit(run, timezone="Europe/Rome") is not None
        applied = run.engine.sent[0][1]
        assert [e for e in applied["contexts"] if e.get("browserContextId") == own.context_id] == []     # its zone is its own: a change does not reach it
    finally:
        run.close()


class _Defaults(_session.CommonLaunch):
    def __init__(self):
        pass


def test_closing_the_browser_ends_the_watcher_and_takes_the_state_out(monkeypatch):
    run = _Launched(monkeypatch)
    thread = run.browser._persona_watcher._thread
    token = run.browser._persona_token
    assert thread.is_alive() and state_for(token) is not None
    run.browser.op_close({})
    assert not thread.is_alive() and state_for(token) is None
    run.close()


def test_a_launch_that_names_no_session_is_given_one_and_its_profile_gets_the_file_of_that_session(monkeypatch):
    """`session_for_launch` composes a session for a launch that names none, so its profile has a machine to describe too."""
    run = _Launched.__new__(_Launched)
    monkeypatch.setattr(module.juggler, "launch", lambda executable, profile_dir, **kw: _held(run, profile_dir))
    run.engine = _Engine()
    server = JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    try:
        BrowserTypeDispatcher(server).op_launch({"executablePath": "x"})
    finally:
        server.shutdown()
    doc = json.loads(run.profile_held["persona.json"])
    assert 0 <= doc["seed"] < 2 ** 31 and doc["pin"] == {} and PERSONA_PREF not in run.profile_held["user.js"].decode("utf-8")


def _held(run, profile_dir):
    run.profile_held = _held_files(pathlib.Path(profile_dir))
    return run.engine


def test_a_machine_value_changed_in_the_file_reaches_the_browser_as_one_typed_pref(monkeypatch):
    run = _Launched(monkeypatch)
    try:
        run.browser.op_default_context({})
        _watch(run)
        from invisible_core import generate_profile
        from invisible_core._invariants import _family_threads
        machine = generate_profile(SEED)
        other = next(n for n in sorted(_family_threads(machine.hardware.cpu_family)) if n != machine.hardware.concurrency)
        assert _edit(run, processors=other) is not None
        assert run.engine.sent == [(APPLY_PERSONA_LIVE, {"contexts": [], "prefs": {"zoom.stealth.hw_concurrency": other}})]
        assert type(run.engine.sent[0][1]["prefs"]["zoom.stealth.hw_concurrency"]) is int
    finally:
        run.close()


def test_the_next_start_of_a_profile_makes_the_machine_its_persona_file_describes(tmp_path, monkeypatch):
    """The constructor reads the profile's file: a person's edit of a value of the machine while the browser was closed is the pin of this start,
    the caller's own pin wins (the two media features of the file are among them)."""
    from invisible_core import generate_profile
    from invisible_core._invariants import _family_threads
    from invisible_core.persona_file import PERSONA_FILE, write_persona
    from invisible_core import translate_profile_to_prefs, SessionLocale
    from invisible_playwright.launcher import InvisiblePlaywright
    machine = generate_profile(SEED)
    prefs = translate_profile_to_prefs(machine, locale=SessionLocale.of("en-US"), timezone="America/New_York")
    write_persona(tmp_path, values_of_launch(prefs, seed=SEED))
    path = tmp_path / PERSONA_FILE
    other = next(n for n in sorted(_family_threads(machine.hardware.cpu_family)) if n != machine.hardware.concurrency)
    path.write_bytes(json.dumps(dict(json.loads(path.read_bytes()), processors=other, storage_quota_mb=5000, reduced_motion=True)).encode())
    session = InvisiblePlaywright(profile_dir=tmp_path, binary_path="firefox")
    assert session.seed == SEED
    assert session._profile.hardware.concurrency == other and session._profile.hardware.storage_quota_mb == 5000
    assert session._profile.hardware.reduced_motion is True and session._profile.hardware.reduced_transparency is False
    assert session._extra_prefs is None                   # nothing is written over the profile's prefs: each pref follows its own field
    session._timezone, session._locale, session._exit = "America/New_York", decide_session_locale("en-US"), an_exit()
    assert session._build_prefs()["ui.prefersReducedMotion"] == 1
    again = InvisiblePlaywright(profile_dir=tmp_path, binary_path="firefox", pin={"hardware.storage_quota_mb": 4000})
    assert again._profile.hardware.storage_quota_mb == 4000 and again._profile.hardware.concurrency == other
    assert InvisiblePlaywright(seed=SEED, binary_path="firefox")._extra_prefs is None      # a session with no profile reads nothing


# ── the exit moves while the session has a persona file: one value per field (persona-live, the union of the wrapper) ────────────────────────────────
#
# The exit of a session behind a proxy changes while the browser runs and the profile has a persona file. The session's zone and position follow the exit, and the
# file, `LiveState` and the browser say the same thing at every instant. The server is the one place that holds the values (`LiveState`): the client's command carries the
# TARGET (the zone and the position of the exit now, as `setSessionGeo` has always carried them) and the server decides what moved, sends the engine the two commands
# the engine already had for this (`Browser.setTimezoneOverride`, `Browser.setGeolocationOverride`, per context: never `applyPersonaLive`, never a locale), takes the
# values in and writes the file back. The source of the rules is decision wrapper-18: one value per field; a field present in the options of a
# context is its caller's, and one absent follows the session; the zone written in the file is the person's until the next start, and `location: null` gives the position
# back to the exit; the language never follows the exit.
TOKYO, BERLIN, ROME = "Asia/Tokyo", "Europe/Berlin", "Europe/Rome"
POINT_TOKYO = {"latitude": 35.7, "longitude": 139.7, "accuracy": 60.0}
POINT_BERLIN = {"latitude": 52.5, "longitude": 13.4, "accuracy": 70.0}
POINT_ROME = {"latitude": 41.9, "longitude": 12.5, "accuracy": 50.0}
ZONE, POSITION_COMMAND = "Browser.setTimezoneOverride", "Browser.setGeolocationOverride"


def _the_exit_moves_to(run, zone, point):
    """The server is told the zone and the position of the exit now: the one command of the client for a change of the exit (the browser's `setSessionGeo`, which is named
    like `setSessionRoad` and carries what the context's own command carries). What the engine was sent before is forgotten."""
    from invisible_playwright._juggler.server import BrowserDispatcher
    assert BrowserDispatcher.METHODS.get("setSessionGeo") == "op_set_session_geo", (
        "the browser's channel has no `setSessionGeo`: with a persona file the client sends the one command of a change of the exit to the server, which holds the values: %r"
        % (sorted(BrowserDispatcher.METHODS),))
    run.engine.sent.clear()
    run.browser.op_set_session_geo({"timezoneId": zone, "geolocation": dict(point)})


def _file_now(run):
    return parse_persona((run.profile / "persona.json").read_bytes())


def _sorted(commands):
    """The commands sent to the engine, in an order that does not depend on the order of the contexts."""
    return sorted(commands, key=repr)


def test_a_change_of_the_exit_with_the_file_is_said_the_same_by_the_file_the_state_and_the_next_look_and_the_engine_is_sent_only_the_two_commands_it_has(monkeypatch):
    """T1. After the exit moved to Tokyo: `persona.json`, `LiveState` and the next look of the watcher say Tokyo, and the engine was sent `Browser.setTimezoneOverride`
    and `Browser.setGeolocationOverride` for the contexts that follow (the default one addressed by absence), nothing else: no `applyPersonaLive`, no locale. The context
    whose caller wrote its own zone keeps it and takes the position.

    Red on `79be4577`: the browser has no `op_set_session_geo` (the design's G1), so the exit moves the contexts and leaves the file and `LiveState` with the zone of the launch,
    and the next look of the watcher reads the file back as the person's edit and puts the zone of the launch back (a page reads two zones one second apart)."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        browser.op_default_context({})
        own = browser.op_new_context({"timezoneId": "Asia/Seoul"})
        own_id = browser.contexts[-1].context_id
        assert own is not None
        _watch(run)
        _the_exit_moves_to(run, TOKYO, POINT_TOKYO)
        assert _sorted(run.engine.sent) == _sorted([
            (ZONE, {"timezoneId": TOKYO}), (POSITION_COMMAND, {"geolocation": POINT_TOKYO}),
            (POSITION_COMMAND, {"browserContextId": own_id, "geolocation": POINT_TOKYO})]), (
            "the engine was sent %r for an exit that moved to Tokyo" % (run.engine.sent,))
        in_file, in_state = _file_now(run), browser.live.values
        assert (in_file.timezone, in_state.timezone) == (TOKYO, TOKYO), "the file says %r and the state %r" % (in_file.timezone, in_state.timezone)
        assert in_file.location is not None and in_file.location.as_override() == POINT_TOKYO
        assert in_state.location is not None and in_state.location.as_override() == POINT_TOKYO
        assert in_file == in_state, "the file and the state differ after the exit moved: %r" % (dataclasses.asdict(in_file),)
        run.engine.sent.clear()
        assert browser._persona_watcher.poll() is None and run.engine.sent == [], (
            "the next look of the watcher read the file the server wrote as an edit of a person and sent %r" % (run.engine.sent,))
    finally:
        run.close()


def test_a_context_made_after_the_exit_moved_takes_the_new_zone_and_position_from_the_server_in_process_and_through_a_remote_client(monkeypatch):
    """T2. The in-process client (`browser.new_context()` of the wrapper) and a remote one (`RemoteEndpoint._prepared`) write none of the three while the session has a
    persona file: the server gives the session's values at that moment, so a context born after the exit moved has the zone and the position of the new exit and follows
    the session in all three, and the language is the one of the session, the table's list.

    Red on `79be4577`: the browser has no `op_set_session_geo`, so nothing moves the session's values with the exit and the context born after it takes the zone of the launch."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        client = _ClientBrowser(browser)
        run.session._patch_new_context_defaults(client)
        browser.op_default_context({})
        _watch(run)
        _the_exit_moves_to(run, TOKYO, POINT_TOKYO)
        for make in (lambda: client.new_context(),
                     lambda: browser.op_new_context(_remote_endpoint(browser, {"timezoneId": "America/New_York", "locale": "en-US", "geolocation": POSITION})._prepared(
                         {"guid": browser.guid, "method": "newContext", "params": {}})["params"])):
            run.engine.sent.clear()
            make()
            sent = _sent_about_a_context(run)
            assert sent[ZONE]["timezoneId"] == TOKYO, "a context made after the exit moved was given %r" % (sent,)
            assert sent[POSITION_COMMAND]["geolocation"] == POINT_TOKYO
            assert sent["Browser.setLocaleOverride"]["locale"] == "en-US, en"             # the language does not follow the exit
            assert browser.contexts[-1].follows == {"timezone", "languages", "location"}
        assert not [key for key in client.written[-1] if key in ("timezone_id", "locale", "geolocation")], (
            "the in-process client wrote %r for a context while the session has a persona file" % (sorted(client.written[-1]),))
    finally:
        run.close()


def test_a_zone_the_person_wrote_in_the_file_stays_when_the_exit_moves_and_the_position_moves(monkeypatch):
    """T3, the zone. A person writes a zone in `persona.json`: it is theirs until the next start (the file has no way to give the zone back to the exit). The exit moves: the
    zone does not move, in the file, in the state or in the engine, and the position does.

    Red on `79be4577`: no `op_set_session_geo`; and on the line the zone follows the exit over what the person wrote."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        browser.op_default_context({})
        _watch(run)
        assert _edit(run, timezone=ROME) is not None
        _the_exit_moves_to(run, TOKYO, POINT_TOKYO)
        assert run.engine.sent == [(POSITION_COMMAND, {"geolocation": POINT_TOKYO})], "the engine was sent %r after the exit moved over a zone the person wrote" % (run.engine.sent,)
        assert browser.live.values.timezone == ROME and _file_now(run).timezone == ROME
        assert _file_now(run).location.as_override() == POINT_TOKYO == browser.live.values.location.as_override()
    finally:
        run.close()


def test_a_position_the_person_wrote_stays_when_the_exit_moves_and_location_null_gives_it_back_to_the_exit(monkeypatch):
    """T3, the position. A person writes a position in the file: it stays while the exit moves (the zone moves). `location: null` in the file gives the position back to
    the exit: the position of the exit NOW goes to the contexts, and the next move of the exit moves it again.

    Red on `79be4577`: no `op_set_session_geo`; and a position written followed the exit over the person's."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        browser.op_default_context({})
        _watch(run)
        _the_exit_moves_to(run, TOKYO, POINT_TOKYO)
        paris = {"latitude": 48.85, "longitude": 2.35, "accuracy": 2000.0}
        assert _edit(run, location=Location(**paris)) is not None
        _the_exit_moves_to(run, BERLIN, POINT_BERLIN)
        assert run.engine.sent == [(ZONE, {"timezoneId": BERLIN})], "the engine was sent %r after the exit moved over a position the person wrote" % (run.engine.sent,)
        assert browser.live.values.location.as_override() == paris and _file_now(run).location.as_override() == paris
        run.engine.sent.clear()
        assert _edit(run, location=None) is not None
        assert run.engine.sent == [(POSITION_COMMAND, {"geolocation": POINT_BERLIN})], (
            "`location: null` did not give the position of the exit now (Berlin) to the context: the engine was sent %r" % (run.engine.sent,))
        _the_exit_moves_to(run, ROME, POINT_ROME)
        assert run.engine.sent == [(ZONE, {"timezoneId": ROME}), (POSITION_COMMAND, {"geolocation": POINT_ROME})], (
            "after `location: null` the position follows the exit again: the engine was sent %r" % (run.engine.sent,))
    finally:
        run.close()


def test_an_exit_that_moved_and_then_a_change_of_the_languages_alone_sends_no_zone(monkeypatch):
    """T4. After the exit moved to Tokyo a person changes only the languages: the message to the engine carries the languages and nothing about the zone (no zone in a
    context's entry, no `juggler.timezone.override`), and no position. The file the server wrote after the move is the base of the person's edit, so the zone of the
    launch does not come back.

    Red on `79be4577`: no `op_set_session_geo`; and with the file left as the launch wrote it, the edit of the languages was read against a state that said Tokyo while the
    file said New York, and the zone of the launch went back to the contexts."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        browser.op_default_context({})
        _watch(run)
        _the_exit_moves_to(run, TOKYO, POINT_TOKYO)
        run.engine.sent.clear()
        assert _edit(run, languages=("it-IT", "it")) is not None
        assert [name for name, _ in run.engine.sent] == [APPLY_PERSONA_LIVE], "the engine was sent %r for a change of the languages alone" % (run.engine.sent,)
        applied = run.engine.sent[0][1]
        assert applied["contexts"] == [{"locale": "it-IT, it"}], "the contexts' entries of a change of the languages alone: %r" % (applied["contexts"],)
        assert "juggler.timezone.override" not in applied["prefs"], "a change of the languages carried the zone: %r" % (applied["prefs"],)
        assert browser.live.values.timezone == TOKYO and browser.live.values.languages == ("it-IT", "it")
    finally:
        run.close()


def test_browser_new_context_in_process_after_a_change_of_the_languages_takes_the_new_languages(monkeypatch):
    """T7. The in-process client's own `browser.new_context()` (the wrapper's patched one, which leaves the three to the server while the session has a persona file): after
    the person changed the languages, a context made with no option is given the new list, and follows the session in the languages."""
    run = _Launched(monkeypatch)
    try:
        client = _ClientBrowser(run.browser)
        run.session._patch_new_context_defaults(client)
        _watch(run)
        assert _edit(run, languages=("it-IT", "it", "en-US", "en")) is not None
        run.engine.sent.clear()
        client.new_context()
        assert _sent_about_a_context(run)["Browser.setLocaleOverride"]["locale"] == "it-IT, it, en-US, en"
        assert "languages" in run.browser.contexts[-1].follows
    finally:
        run.close()


def test_the_birth_of_a_context_with_a_proxy_of_its_own_does_not_hold_the_lock_of_the_values_while_its_exit_is_measured(monkeypatch):
    """T8. A context given a proxy of its own measures that exit at its birth (up to 20 s). While it does, another thread can take `LiveState.exclusive` (the births of the
    others and the watcher of the file are not held back): the measurement of the exit is no work to do under the lock of the values."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        taken = []

        def measuring(params, *rest, **kw):
            def other_thread():
                got = browser.live.exclusive.acquire(timeout=1.0)
                taken.append(got)
                if got:
                    browser.live.exclusive.release()

            thread = threading.Thread(target=other_thread)
            thread.start()
            thread.join(5)
            return None, params

        monkeypatch.setattr(module, "own_proxy_context", measuring)
        browser.op_new_context({"proxy": {"server": "http://p:1"}})
        assert taken == [True], "the lock of the values was held while the exit of the context's own proxy was measured: another thread could not take it (%r)" % (taken,)
    finally:
        run.close()


@pytest.mark.parametrize("override", [False, True], ids=["client-options-kept", "session-wins"])
def test_the_zone_the_owner_of_a_served_browser_wrote_stays_the_owners_with_the_file_and_the_other_two_follow_the_session(monkeypatch, override):
    """T9. `launch_server(timezone_id=...)`: the options the owner wrote (`RemoteEndpoint.owner_options`) are the owner's to every context of the served browser, with a
    persona file too, even over what a client wrote when the server's options win (`context_options_override`). The zone is not the session's (the endpoint gives the context neither the language nor the position, and the owner's zone stays in its params),
    the context does not follow the zone, and a change of the zone in the file does not reach it; the language and the position are the session's."""
    from invisible_playwright._juggler import remote
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        endpoint = _remote_endpoint(browser, {"timezoneId": "Asia/Seoul", "locale": "en-US", "geolocation": POSITION}, override=override)
        endpoint.owner_options = frozenset({"timezoneId"})
        params = {"timezoneId": "Asia/Tokyo"} if override else {}
        message = endpoint._prepared({"guid": browser.guid, "method": "newContext", "params": params})
        assert message["params"]["timezoneId"] == "Asia/Seoul", "the zone the owner wrote was not the context's: %r" % (message["params"],)
        assert "locale" not in message["params"] and "geolocation" not in message["params"]      # the server gives the session's
        run.engine.sent.clear()
        browser.op_new_context(message["params"])
        assert _sent_about_a_context(run)[ZONE]["timezoneId"] == "Asia/Seoul"
        own = browser.contexts[-1]
        assert own.follows == {"languages", "location"}, "the context follows %r" % (sorted(own.follows),)
        _watch(run)
        assert _edit(run, timezone=ROME) is not None
        assert [e for e in run.engine.sent[0][1]["contexts"] if e.get("browserContextId") == own.context_id] == [], "the owner's zone was moved by a change of the file"
    finally:
        remote.TAKEN_FROM_SESSION.set(None)
        run.close()


def test_a_zone_the_caller_wrote_equal_to_the_session_s_is_the_callers_and_a_change_of_the_file_does_not_reach_it(monkeypatch):
    """T10. One rule decides whose a field is: a field present in the options of a context is its caller's, whatever the value, the very zone the session has included. The
    context made with `timezoneId` equal to the session's does not follow the zone, so a change of the zone in the file leaves it where its caller put it (the old rule, `equal to the session's means follows`,
    moved it while a context that wrote another zone stayed).

    Red on `79be4577` and the core before it: the zone equal to the session's was taken for the session's own and followed."""
    run = _Launched(monkeypatch)
    try:
        browser = run.browser
        browser.op_new_context({"timezoneId": "America/New_York", "locale": "en-US"})
        written = browser.contexts[-1]
        assert written.follows == {"location"}, "a zone and a language the caller wrote are the caller's, even equal to the session's: it follows %r" % (sorted(written.follows),)
        _watch(run)
        assert _edit(run, timezone=ROME) is not None
        assert [e for e in run.engine.sent[0][1]["contexts"] if e.get("browserContextId") == written.context_id] == []
    finally:
        run.close()


class _ClientBrowser:
    """The client's `Browser` as far as the wrapper's patched `new_context` goes: what it is called with, as the client writes it, reaches the server's dispatcher as the
    protocol carries it (the zone is the only keyword spelled differently). `written` keeps the keywords of each call."""

    def __init__(self, dispatcher):
        self._dispatcher = dispatcher
        self.written = []

    def new_context(self, **kwargs):
        self.written.append(dict(kwargs))
        # the viewport and the screen are the screen's business (the tests of the viewport), not what this file reads: a stand-in screen would refuse the size
        self._dispatcher.op_new_context({key: value for key, value in _protocol_options(kwargs).items() if key not in ("viewport", "screen")})
        return _ClientContext()

    def new_page(self, **kwargs):
        raise AssertionError("not used")


class _ClientContext:
    def on(self, event, handler):
        pass

    def new_page(self, **kwargs):
        raise AssertionError("not used")


#: Two launches whose persona file is not written: prefs that hold no machine (the GPU pref a caller removed by hand), and a machine the file refuses (a thread count no
#: processor has). The session has no `LiveState`: nothing in it changes, and it follows nothing of a file.
NO_FILE = {"hand-written-prefs-hold-no-machine": {WEBGL_PERSONA_PREF: ""},
           "a-machine-the-file-refuses": {"hardware.concurrency": 3, "zoom.stealth.hw_concurrency": 3}}


@pytest.mark.parametrize("hand_written", list(NO_FILE.values()), ids=list(NO_FILE))
def test_a_persistent_launch_whose_file_is_not_written_gives_the_default_context_the_zone_the_language_and_the_position_the_client_wrote_before(monkeypatch, hand_written):
    """The client of a persistent launch writes none of the three of its own initiative (`_persistent_context_kwargs`: a persona file in the session is the server's to
    say), so a launch whose file the server does not write (no `LiveState`) must still give the default context the three the launch declared. Known-bad: the context
    born with no zone, no language and no position (a page reads the zone of the host's engine floor, and `navigator.language` apart from the launch's)."""
    run = _Launched(monkeypatch, hand_written=hand_written)
    try:
        browser = run.browser
        assert browser.live is None and "persona.json" not in run.profile_held, "the file was written: this is no launch without a file"
        wrote_before = run.session._default_context_kwargs()          # what the client put in the params of the default context before the server decided
        assert wrote_before["timezone_id"] == "America/New_York" and wrote_before["locale"] == "en-US" and wrote_before["geolocation"] == POSITION
        run.engine.sent.clear()
        browser.op_default_context({}, session_context=True)          # what the client sends now: none of the three
        now = list(run.engine.sent)
        run.engine.sent.clear()
        browser.op_default_context({"timezoneId": wrote_before["timezone_id"], "locale": wrote_before["locale"], "geolocation": wrote_before["geolocation"]},
                                   session_context=True)
        before = list(run.engine.sent)
        assert now == before and any(name == "Browser.setTimezoneOverride" for name, _ in now) and any(name == "Browser.setGeolocationOverride" for name, _ in now), now
    finally:
        run.close()


@pytest.mark.parametrize("platform", ["win32", "linux"])
@pytest.mark.parametrize("seed", [3, 42, 777])
def test_the_prefs_the_launcher_composes_are_a_machine_the_persona_file_takes_on_windows_and_on_linux(platform, seed, capsys):
    """A refusal of the declaration is silent (`values_from_declaration` gives None: no file, no error), so a legitimate composition of the launcher that were
    refused would switch the persona file off with no round noticing. The prefs the launcher composes for a real machine, with what it declares for the file, give values."""
    with mock.patch.object(sys, "platform", platform):
        prefs = _session.build_prefs(profile=generate_profile(seed=seed), locale=decide_session_locale("en-US"), timezone="Europe/Rome", extra_prefs=None,
                                     virtual_display=False, cursor_engine="python", humanize=False, session_seed=seed, geolocation=POSITION)
    rest, carried = take_persona(prefs)
    assert values_from_declaration(rest, carried, seed=seed) is not None, (platform, seed)
    assert "no persona file is written" not in capsys.readouterr().err

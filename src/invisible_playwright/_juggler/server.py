"""The Python side of the Playwright protocol, backed by Juggler.

⛔ EVERY SHAPE IN THIS FILE WAS MEASURED, NOT DEDUCED. `scripts/capture_protocol.py`
records a real session against the Node driver, and the initializers, the object
parentage, the event names and the ordering below come from that recording. The
difference matters: reading `_impl` tells you which initializer fields are
CONSUMED today, and the fields a future code path will want are exactly the ones
that reading cannot show you.

**WHAT THE RECORDING SAID, and some of it is not what you would guess:**

- `goto`, `click`, `fill`, `title`, `content` and `querySelector` are sent to
  the **Frame**, not the Page. The Page owns almost nothing.
- `mouseMove` IS sent to the Page. It used to arrive nineteen times for one
  click in a humanised session, because the in-process client's cursor
  travelled; the walk is the server's now (`pointer.py`), so a click arrives
  once, from every client, and the page still sees the walk.
- `BrowserContext` is created with three children already alive - `Debugger`,
  `Tracing`, `APIRequestContext` - and each is announced BEFORE the context that
  names it, then re-parented with `__adopt__`.
- A `Frame` is created before its `Page` and adopted afterwards, so the Page
  initializer can point at a `mainFrame` that already exists.

**THE ORDER IS THE PROTOCOL.** `Connection.dispatch` looks a guid up in a plain
dict and raises `Cannot find object` when it is missing, so a `__create__` that
arrives after the message naming it is not a race that usually works: it is a
hard failure. Everything here creates first and returns the channel second.
"""
from __future__ import annotations

import base64
import bisect
import contextlib
import contextvars
import dataclasses
import functools
import json
import math
import operator
import os
import pathlib
import re
import sys
import tempfile
import secrets
import threading
from urllib.parse import urlsplit
import collections
import time
import warnings
from types import SimpleNamespace
from typing import Tuple, Any, Callable, Dict, List, Optional, Set

from invisible_core.juggler import PageActs, popup_number
from invisible_core.juggler import connection as juggler
from invisible_core.juggler import waiting
from invisible_core.juggler.actions import Actions
from invisible_core.environment import TRACKING_CLIENT as TRACKING_CLIENT_VARIABLE
from invisible_core.environment import TRACKING_DIR as TRACKING_DIR_VARIABLE
from invisible_core.environment import TRACKING_KEY as TRACKING_KEY_VARIABLE
from invisible_core.juggler.deadline import Deadline
from .._version import __version__ as _package_version
from . import _bindings, dialogs, perimeter
from ._reaped import SessionRemoval
from .client_order import SET_CONTENT_MARKER
from .exit_follow import ExitFollow
from ._threads import ThreadStarterLease
from .pointer import Pointer
from .web_sockets import PAGE_EVENTS, PageWebSockets
from .status_texts import status_text
from .dispatcher import (Announcements, AnsweredByTheReader, Dispatcher, ExpectNotMet, ProtocolException,
                         _target_is_gone,
                         Server, current_call, note_written)
from invisible_core.juggler.injected import (CALLER_WORLD, NODE_DETACHED, NODE_UNKNOWN, UTILITY_WORLD,
                                             ContextDestroyed, EvaluationError, FrameDetached, InjectedScript,
                                             init_script_list, js_truthy)
from invisible_core.juggler.keyboard import MODIFIER_MASK
from invisible_core.juggler.keyboard import layouts_for as keyboard_layouts_for
from invisible_core.juggler.keyboard import profiles_pref
from invisible_core.juggler.lifecycle import Lifecycle

# ⛔ RE-EXPORTED ON PURPOSE, not merely imported. These leaf helpers moved out
# of this file so that the classes below read as one story instead of being
# interleaved with functions - but the transport tests import `_serialize`
# from HERE, and a move that breaks its callers to tidy a file is not a
# tidy-up. One definition, two names to reach it. (The profile helpers and the
# `user.js` writer are the core's since 0.30.0, and their tests are there.)
from ._arguments import Argument, refuse_handles, split, _argument_of, _is_plain
from .steps import Blocking, Call, Evaluate, World, run_blocking
from .way_out import ANSWERING, keep_the_place, keeping_the_place, leave_the_place
from ._marshal import (_js_number, _as_script, _button, _caller_timeout,
                       _console_text,
                       _deserialize, _guid_of,
                       _headers_array, _js_string, _location, _page_error,
                       _resource_type, _serialize)
# ⛔ THE PARSER IS THE CORE'S, and briefly it was not: a copy of it lived
# here for the length of one fix. Two readings of what a proxy is would be
# the same duplication that produced the defect, one layer down.
from invisible_core import GeoTimezoneError, SessionLocale, parse_proxy
from invisible_core._exit import Exit
from invisible_core._udp_exit import ExitCache, launch_proxy_command, own_proxy_context, server_text, stun_servers

from invisible_core import windows_version_to_declare, write_user_js
from invisible_core.juggler import (SessionFiles, domain_matches, host_of,
                                    only_set, read_version, remove_profile)












# ── the leaves we do not implement, and say so ──────────────────────────────
class DisposableDispatcher(Dispatcher):
    """The handle `add_init_script` gives back so a caller can remove it.

    ⛔ IT IS PART OF THE CONTRACT, NOT AN EXTRA. `_page.py` and
    `_browser_context.py` both wrap the reply in `from_channel(...)`, so a
    server that answers `None` does not merely lose the handle - it raises
    `AttributeError: 'NoneType' object has no attribute '_object'` inside the
    client, on a call that otherwise worked. The first implementation here
    returned None and that is exactly what happened.
    """

    TYPE = "Disposable"
    IN_ENGINE_ORDER = frozenset({"dispose"})
    METHODS = {"dispose": "op_dispose"}

    def __init__(self, server, parent, undo) -> None:
        self._undo = undo
        super().__init__(server, parent, {})

    def op_dispose(self, params: Dict) -> Any:
        try:
            self._undo()
        except Exception:
            # ⛔ A caller tidying up must not be handed an error because the
            # page it belonged to is already gone.
            pass
        self.dispose()
        return None


class RefusingDispatcher(Dispatcher):
    """An object that exists so the tree is well formed, and refuses the rest.

    ⛔ IT EXISTS BECAUSE THE PROTOCOL REQUIRES IT, NOT BECAUSE WE SUPPORT IT.
    `BrowserContext`'s initializer names a `tracing`, a `debugger` and a
    `requestContext`, and `_browser_context.py` reads all three with
    `from_channel` at construction time. Leaving them out does not disable
    tracing: it raises a KeyError before any page exists.

    So they are created, and every method on them refuses with a reason. That is
    the whole of section 5.4: out of perimeter must FAIL LOUDLY, never no-op and
    never AttributeError.
    """

    REASON = "not implemented"

    def call(self, method: str, params: Dict) -> Any:
        if method in self.METHODS:
            return super().call(method, params)
        raise ProtocolException(
            "%s.%s is outside what invisible_playwright implements: %s. This "
            "is a deliberate refusal, not a gap - see %s"
            % (self.TYPE, method, self.REASON, perimeter.DIFFERENCES_PAGE))


class TracingDispatcher(RefusingDispatcher):
    TYPE = "Tracing"
    REASON = ("tracing is outside the automation core; it records a session "
              "for the trace viewer and drives none of it")
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "tracingStop": "answers an empty artifact: tracing is outside the core",
        "tracingStopChunk": "answers an empty artifact: tracing is outside the core",
    }

    METHODS = {"tracingStop": "stop_noop", "tracingStopChunk": "stop_noop"}

    def stop_noop(self, params: Dict) -> Any:
        # ⛔ These two answer instead of refusing because `close()` calls them
        # on the way out: refusing here would turn every clean shutdown into an
        # error about a feature the caller never asked for.
        return {"artifact": None}


class DebuggerDispatcher(RefusingDispatcher):
    TYPE = "Debugger"
    REASON = "the inspector and its paused state are not part of this fork"


class APIRequestContextDispatcher(RefusingDispatcher):
    TYPE = "APIRequestContext"
    REASON = ("APIRequestContext performs HTTP outside the page, which is not "
              "browser automation and carries none of the browser fingerprint")
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "dispose": "forgets the object: bookkeeping",
    }

    METHODS = {"dispose": "dispose_self"}

    def dispose_self(self, params: Dict) -> Any:
        self.dispose()
        return None


# ── handles ─────────────────────────────────────────────────────────────────
#: What `_retry` prints when an action on a handle times out. The loop takes a
#: selector for its message and never queries it once an element is given, so
#: this is a label rather than a lookup - and `None not actionable in 30s` is
#: what the alternative reads like.
_HANDLE = "<element handle>"

#: ⛔ ABSENT, NOT "FINISHED WITH NO ERROR". `BrowserDispatcher._finished_early` keeps the error of a download the
#: engine finished before it announced it, and a download that SUCCEEDED has `None` for an error: popping with a
#: `None` default and testing `is not None` read a success as "nothing was recorded", so the artifact was never
#: marked finished and `save_as`, `path` and `failure` waited forever on a download that was complete. This
#: marker is what a pop returns when nothing was recorded, so the two are told apart.
_NOT_FINISHED_EARLY = object()
#: Stock Playwright's text for what is over because its browser is (`TargetClosedError`): what a wait on a download ends with.
_TARGET_CLOSED = "Target page, context or browser has been closed"
#: How many finishes of downloads not announced yet a browser keeps (see `BrowserDispatcher._on_download_finished`).
_EARLY_FINISHES_KEPT = 64
#: The name this package gives its launches in the tracking diary (`<package>/<version>`): the client the core writes into
#: the browser's environment. ONE definition: `op_launch` hands it to the engine launch and `_session.build_env` to the
#: composition of the environment.
TRACKING_CLIENT = "invisible-playwright/%s" % _package_version


def _key_delay(params: Dict) -> Optional[float]:
    """The caller's `delay` for a key operation, in milliseconds, or None.

    ⛔ ONE PLACE READS IT, for the same reason `_act_opts` and `_pointer` exist:
    six key operations take it, and the copies that each read it on their own
    were how `page.type(sel, text, delay=100)`, `locator.type`,
    `press_sequentially` and `locator.press(delay=...)` came to accept it and
    drop it, while `keyboard.type` and the element-handle `type` honoured it.

    It means two things and the callers say which: for `type` it is the gap
    between two keys, for `press` the time the key stays down, as Playwright
    documents both. Either way it overrides the session's hand rather than
    replacing a rhythm that is otherwise missing.
    """
    delay = params.get("delay")
    return None if delay is None else float(delay)

#: How the session's SEED reaches this server, which otherwise knows no seed at
#: all. The launcher composes the pref dict in full and `op_launch` already
#: receives it, so this adds no plumbing; `op_launch` takes the key back out
#: before writing `user.js`, so it never reaches a profile.
#:
#: ⛔ THE SEED CROSSES, NOT A PERSONA, and the second consumer is what settled
#: it. This carried a ready-made `TypingPersona` while the keyboard was the
#: only thing that wanted a rhythm. Then the click wanted one too, from a
#: DIFFERENT persona drawn from the same seed, and a transport carrying one
#: built object would have had to grow a second field - then a third. What is
#: actually session-scoped is the seed; a persona is something you build where
#: you use it.
#:
#: ⛔ NOT under `stealthfox.*`. That prefix means "the patched binary reads
#: this", and a reader who found this key there would go looking in C++ for
#: something answered in Python.
SESSION_SEED_PREF = "invisible.server.session_seed"

#: The motion-duration cap `humanize=<seconds>` implies, in MILLISECONDS.
#:
#: ⛔ IT TRAVELS RATHER THAN BEING RE-DERIVED HERE, and in milliseconds because
#: Gecko has no float pref type - `1.0` written as a number arrives with the
#: right value and the wrong type. The cap is decided once, by
#: `_cursor.max_seconds_for`, from the caller's `humanize=`; the server applying
#: a cap of its own would be a second answer to a question the caller answered,
#: and would show up as a drag that ignores a budget every click obeys.
MOTION_BUDGET_PREF = "invisible.server.motion_budget_ms"

#: WHETHER THIS SERVER DRAWS THE POINTER'S WALK (`pointer.py`): true when the
#: launcher chose the Python generator (`_cursor.resolve_cursor_engine`). It
#: travels like the seed, for the same reason: the choice is made once, by the
#: caller's `humanize=` and the environment, and this server answering it by
#: itself would be a second answer. False with a seed present is a session whose
#: pointer is the engine's own (`binary`) or nobody's (`off`): drawing a path
#: here as well would humanise twice.
POINTER_PREF = "invisible.server.pointer"

#: Set by the launcher's `build_prefs` on every pref dict it composes, and taken
#: out here like the three above: the profile a launch writes is a composed
#: session, or the server composes one (`session_for_launch`).
COMPOSED_PREF = "invisible.server.composed"
#: WHERE THE SESSION MEASURES A SOCKS5 PROXY'S UDP EXIT FROM (`udp_stun_servers=` of the launch, "ip:port" or "[ipv6]:port" joined by
#: commas). Like the seed it rides in the prefs the launcher composes, because that dict is the one thing that
#: reaches this server from the session, and it is taken out in `op_launch` before the profile is written: it is
#: a parameter of the Python launch, never a browser declaration. The server keeps it on the browser, so the launch
#: and every later `new_context(proxy=...)` measure with the SAME list. Only this measurement asks these servers: the engine asks none.
UDP_STUN_PREF = "invisible.server.udp_stun_servers"
#: THE EXIT OF THE LAUNCH (`SessionGeo.exit`, the core's `Exit`: the address a site sees, the IPv4 and IPv6 exits, what the UDP relay
#: carried), made by the launcher's geo step and handed to this server the same way as the list above: in the prefs, as the JSON of
#: `Exit.to_wire()`, taken out in `op_launch` before the profile is written. ONE fact, written in `build_prefs` and read in
#: `session_exit`: `launch_proxy_command` tells the engine the road of this exit in the first command of the session (`Exit.to_road`;
#: with no exit it builds the core's exit nobody measured), and the
#: served browser keeps the whole exit as the exit of the launch's proxy (`ExitCache.remember`), so a context given the same proxy
#: shows the same exit without measuring it again.
EXIT_PREF = "invisible.server.exit"
#: THE SEED OF THE SESSION, as the position it declares is drawn from it (`position_to_declare(seed, ...)`): the same seed the launch
#: drew its own position with, so a context with a proxy of its own draws the position of ITS exit from the same hand. It travels
#: whether or not the session humanises. It is NOT `SESSION_SEED_PREF`, which is the same number: `session_seed is None` is how the server
#: reads "the caller turned humanising off" in three places that have no signal of their own (the typing rhythm of `Actions`, built from
#: `self.session_seed` at `BrowserDispatcher` (the `session_seed=self.session_seed` of the page's acts); the reader's pause of a dialog,
#: `dialogs.plan_answer_ms(self.browser.session_seed, ...)`, where None is "no pause"; and the walk of the pointer, which also has `draws`
#: and the budget), and a seed that always travelled would humanise typing and dialogs of a session that asked for a machine
#: (`test_session_transport.py` and `test_cursor_wiring.py` pin that `SESSION_SEED_PREF` is absent with humanising off). Like every key of this
#: block it is taken out in `op_launch` before the profile is written.
GEO_SEED_PREF = "invisible.server.geo_seed"
#: THE SCREEN THE SESSION DECLARES, as the server needs to read it: the JSON of `{"screen": {"width", "height"} (CSS pixels), "device":
#: {"width", "height"} (device pixels), "scale": the display scale, "area": {"width", "height"} (CSS pixels)}` and, when the launch was given
#: a viewport, `"viewport"` (the same shape), where `area` is the usable area of the maximized window (the core's `context_geometry` viewport). ONE fact, written in `build_prefs` from the profile the
#: core drew and read in `session_declared_screen`; `op_launch` takes the key out before the profile is written. The server keeps it on
#: the browser (`BrowserDispatcher.declared_screen`): a viewport that is asked for after the launch and does not fit `area` is refused
#: (`viewport_outside_the_screen`), and the places that need a size before a page can say its own take the viewport the session declares (`declared_viewport`).
DECLARED_SCREEN_PREF = "invisible.server.declared_screen"
#: The Firefox pref the core declares the machine's touch points with (-1, Firefox's own default, declares none).
TOUCH_POINTS_PREF = "dom.maxtouchpoints.testing.value"
#: The two refusals of a touch, the engine's own sentences (juggler's `Helper.requireTouchScreen` and `Page.dispatchTapEvent`): the touch screen is the
#: declared machine's (`TOUCH_POINTS_PREF`), no call turns one on, and a tap a finger on the screen would not make is not made.
NO_TOUCH_SCREEN = ("This browser declares a PC without a touch screen: use click(), or declare a touch screen in the persona "
                   "(hardware.max_touch_points).")
TAP_NOT_IMPLEMENTED = ("tap is not implemented: the browser cannot yet make a touch as a finger on the screen makes it; "
                       "use click().")
#: The persona's keyboards, as Windows writes its input profiles (LANGID:KLID
#: joined by semicolons, the language's first), decided by the core from the
#: session's language AND country (`keyboard.profiles_for`). Server-only, like
#: the seed: taken out of the prefs before the profile is written.
from invisible_core.juggler.keyboard import KEYBOARD_LAYOUT_PREF  # noqa: E402
from invisible_core.persona_file import (  # noqa: E402
    MACHINE_PREF, PERSONA_PREF, LiveContext, LiveState, Location, PersonaWatcher, follows as persona_follows, live_commands, persona_path,
    register_state, take_persona, unregister_state, values_from_declaration, write_persona, take_machine)


def take_session_motion(prefs: Dict) -> tuple:
    """Split the launch prefs into what the BROWSER gets and what the SESSION
    keeps: the seed of its rhythms, and the budget one movement may spend.

    ⛔ A FUNCTION RATHER THAN THREE LINES INSIDE `op_launch`, because the thing
    worth testing is that the keys come OUT: a version that read them and forgot
    to remove them would behave identically in every observable way except for
    writing a session identifier into the profile, which no test that drives a
    browser would notice.

    ⛔ A MALFORMED VALUE RAISES rather than falling back to no rhythm. Emitting
    input at pipe speed is precisely the failure these personae exist to
    remove, and a fallback would make it the quiet default whenever the
    launcher sent something unexpected.
    """
    rest = dict(prefs)
    seed = rest.pop(SESSION_SEED_PREF, None)
    budget_ms = rest.pop(MOTION_BUDGET_PREF, None)
    rest.pop(POINTER_PREF, None)
    rest.pop(COMPOSED_PREF, None)
    rest.pop(UDP_STUN_PREF, None)
    rest.pop(EXIT_PREF, None)
    rest.pop(GEO_SEED_PREF, None)
    rest.pop(PERSONA_PREF, None)
    rest.pop(DECLARED_SCREEN_PREF, None)
    rest.pop(MACHINE_PREF, None)
    return (rest,
            (None if seed is None else int(seed)),
            (None if budget_ms is None else int(budget_ms) / 1000.0))


def session_udp_stun_servers(prefs: Dict) -> Optional[list]:
    """The STUN servers the launcher named (`UDP_STUN_PREF`), validated again, or None for the defaults. Read
    BEFORE `take_session_motion` takes the key out."""
    value = prefs.get(UDP_STUN_PREF)
    if not value:
        return None
    return [server_text(server) for server in stun_servers(str(value).split(","))]


def launch_values_of(prefs: Dict, declared: Optional[Dict]) -> Dict[str, Any]:
    """The zone, the language and the position a launch declares, in the names of a context's options (`EXIT_DEFAULTS`): the zone is the pref the engine reads
    (`juggler.timezone.override`), the language is the first of the list `navigator.language` reports (`intl.accept_languages`, whose first tag is
    `SessionLocale.primary`), and the position is the one the launcher declared for the persona (`PERSONA_PREF`). A value the launch did not declare is not in the result."""
    values: Dict[str, Any] = {}
    zone = prefs.get("juggler.timezone.override")
    if zone:
        values["timezoneId"] = str(zone)
    languages = [tag.strip() for tag in str(prefs.get("intl.accept_languages") or "").split(",") if tag.strip()]
    if languages:
        values["locale"] = languages[0]
    location = (declared or {}).get("location")
    if location:
        values["geolocation"] = dict(location)
    return values


def session_geo_seed(prefs: Dict) -> Optional[int]:
    """The seed of the session the launcher named for the position of a context's exit (`GEO_SEED_PREF`), or None when it named none.
    Read BEFORE `take_session_motion` takes the key out."""
    value = prefs.get(GEO_SEED_PREF)
    return None if value is None else int(value)


def session_declared_screen(prefs: Dict) -> Optional[Dict[str, Any]]:
    """The screen the launcher declared (`DECLARED_SCREEN_PREF`), or None when it named none or a form that is not whole: a session
    that declared no screen has no area to hold a viewport to, and no size to fall back on. Read BEFORE `take_session_motion` takes the
    key out."""
    value = prefs.get(DECLARED_SCREEN_PREF)
    if not isinstance(value, str):
        return None
    try:
        screen = json.loads(value)
        for part in ("screen", "device", "area") + (("viewport",) if "viewport" in screen else ()):
            for side in ("width", "height"):
                if int(screen[part][side]) <= 0:
                    return None
        float(screen["scale"])
    except (ValueError, KeyError, TypeError):
        return None
    return screen


def _refuse_tap(context: Any) -> None:
    """Every tap is refused: of a PC without a touch screen with that sentence, else with the one of a tap not yet made."""
    points = getattr(getattr(context, "browser", None), "touch_points", None)
    raise ProtocolException(NO_TOUCH_SCREEN if points is not None and points <= 0 else TAP_NOT_IMPLEMENTED)


def session_exit(prefs: Dict) -> Optional[Exit]:
    """The exit the launcher measured (`EXIT_PREF`, the JSON of `Exit.to_wire()`), or None when it named none or a form the core does
    not read (`Exit.from_wire` refuses any other): such a proxy is declared `unmeasured`, never `coherent`. Read BEFORE
    `take_session_motion` takes the key out."""
    value = prefs.get(EXIT_PREF)
    if not isinstance(value, str):
        return None
    try:
        return Exit.from_wire(json.loads(value))
    except ValueError:
        return None


def session_for_launch(prefs: Dict, executable: str, proxy: Optional[Dict] = None,
                       tracking_env: Optional[Dict[str, str]] = None) -> tuple:
    """What a launch writes into its profile and adds to its environment: always a
    composed session. Returns (prefs, session_env).

    ⛔ A LAUNCH THAT NAMES NO SESSION IS FIREFOX READING THE HOST. The launcher
    (`InvisiblePlaywright`, `launch_server`) composes the session, marks its prefs
    (COMPOSED_PREF) and sends the environment it composed; a bare
    `BrowserType.launch` from any other client of this server named only the
    prefs it chose, usually none, and `user.js` held nothing of the core's. That
    browser was the engine with Mozilla's defaults: no persona, every value a page
    reads taken from the machine, and on Linux the first-run policy tab of
    TelemetryReportingPolicy (the Terms of Use not accepted), a second tab in the
    first window that `Browser.newPage` refuses with "Unexpected number of tabs in
    the new window: 2". Measured 2026-11-11 on firefox-61 and on the firefox-62
    candidate, 15 of 15 bare launches.

    And the PREFS ARE HALF OF IT. The engine reads its font list at startup from
    the manifest an environment variable names (`build_env`); without it the
    engine lists the fonts of the machine. So an unmarked launch gets the session
    `InvisiblePlaywright()` composes with the server's defaults (a new seed,
    humanize off as in `launch_server`): its prefs, with the caller's on top, and
    the variables of its environment, which `op_launch` adds wherever the caller
    named none of the same name. A marked launch comes with both already.

    `proxy` is the launch's own (`launch(proxy=...)`): the session is composed
    through it as `InvisiblePlaywright(proxy=...)` composes, so the egress it
    measures there (timezone, locale) and the network it declares are the proxy's,
    not this machine's. The engine is told the proxy by `op_launch`, as before.

    `tracking_env` are the variables of the tracking the launch has (`_tracking_variables`): the session is composed with them,
    so a given key goes to the directory the program names and that directory is the one the browser is given.
    """
    if COMPOSED_PREF in prefs:
        return dict(prefs), {}
    # ⛔ ONE MACHINE, THE CALLER'S. Prefs of the core's `get_default_stealth_prefs` name the machine they were made from
    # (`MACHINE_PREF`), and the session is composed from that seed, pin and viewport: its screen, its Windows version and its
    # network are of the machine in the prefs. Drawn from a new seed they were another machine's (the screen a viewport is
    # held to among them). Refused here, before the network and a process: prefs of a seeded machine that do not say which.
    rest, machine = take_machine(prefs)
    from invisible_playwright._session import default_session
    session_prefs, session_env = default_session(executable, proxy, *(machine or ()), tracking_env=tracking_env)
    # The exit is the one `default_session` measured, never one the caller wrote.
    return dict(session_prefs, **{k: v for k, v in rest.items() if k != EXIT_PREF}), dict(session_env)


def session_draws_pointer(prefs: Dict) -> bool:
    """Did the launcher ask this server to draw the pointer's walk? Read from
    the prefs BEFORE `take_session_motion` takes the key out."""
    return bool(prefs.get(POINTER_PREF))


def _launch_environment(named) -> Dict[str, str]:
    """The environment a launched browser gets, from what the caller named.

    `named` is the protocol's `env`: a list of ``{"name", "value"}`` pairs,
    or nothing. Naming nothing (no list, or an empty one) means "inherit this
    process's environment"; naming anything means "this, and only this" - so
    a variable the caller left out is a variable the browser does not get.
    The `None` half of a hidden surface's `launch_env()` depends on the
    second sentence, and the network of a bare launch on the first.
    """
    if not named:
        return dict(os.environ)
    return {e["name"]: e["value"] for e in named}


def _tracking_variables(named) -> Dict[str, str]:
    """The key of the tracking and its directory, as a launch has them: each one as its `env` names it (`named`, see
    `_launch_environment`), else as this process has it.

    ⛔ THEY ARE THE CLIENT'S, NOT THE BROWSER'S. An `env` that says nothing of them is not a launch without a key: composed
    without them, a session took the directory of the person, made it, and that directory replaced the one the program names.
    The names are read without their case, as the core takes them out (`tracking.with_the_tracking`)."""
    has = {name.upper(): value for name, value in os.environ.items()}
    has.update({e["name"].upper(): e["value"] for e in named or []})
    return {name: has[name] for name in (TRACKING_DIR_VARIABLE, TRACKING_KEY_VARIABLE) if name in has}


def _upload_paths(server: "JugglerServer", params: Dict, context: Optional["BrowserContextDispatcher"] = None) -> list:
    """The local paths a `setInputFiles` request stands for.

    ⛔ ONE READER, because there are two senders. The same request arrives at
    the Frame (a selector) and at the ElementHandle (a chooser already holding
    the input), and the wire shape is the same for both. Two dispatchers each
    unpacking that by hand is two places that know one fact, and the second
    one is always the one that falls behind.

    ⛔ THREE SHAPES, AND ONLY ONE WAS READ. The client sends `localPaths` for
    files, `localDirectory` for a folder (`<input webkitdirectory>`), and
    `payloads` - name, MIME type and base64 bytes - when the caller hands
    over content instead of a path. Only `localPaths` was read, so the other
    two became an EMPTY upload: the input was cleared, `change` fired with
    no files, and the call returned as if it had worked. Measured on 0.25.7:
    a payload `note.txt` arrived as `files.length == 0`.

    A payload is written to a file this session owns and goes through the
    same engine command as a path, so the page receives it the way it
    receives a file a user picked - and, as for a user's pick, Firefox derives
    the file's type from its name; the payload's `mimeType` is not carried.
    `streams` are what a client on a REMOTE connection (`connect`) sends for a
    path: it copied each file into a `WritableStream` made by
    `createTempFiles` (`BrowserContextDispatcher.op_create_temp_files`) and
    names those streams here. Each one is a file of this session, already
    closed, and goes through the engine like any other path.

    ⛔ A STREAM IS USABLE ONLY BY THE CONTEXT THAT MADE IT. `context` is the
    one of the frame or the handle doing the `setInputFiles`; a stream that is
    not its child is answered as the stock server answers a guid outside the
    connection (`streams[i]: no object with guid <g>`), whether it belongs to
    another context of the same client or to another client's. Without a
    context no stream is usable.

    ⛔ A FOLDER IS REFUSED, BY NAME. The engine's `Page.setFileInputFiles`
    takes files: handed the folder's path it took the TAB down (the next call
    answered "cannot find session"), measured on firefox-34 and on the engine
    after it. Read as an empty list, as before, the engine answered with an
    exception naming neither the folder nor the reason. Both are worse than
    saying it. A folder over `connect` is `directoryStream` (and
    `createTempFiles` with a `rootDirName`): the same sentence.
    """
    directory = params.get("localDirectory")
    if directory:
        raise _folder_refused(directory)
    if params.get("directoryStream"):
        raise _folder_refused("a folder streamed by the client")
    streams = params.get("streams")
    if streams:
        return [_streamed_file(server, channel, context, "streams[%d]" % n) for n, channel in enumerate(streams)]
    raw = params.get("localPaths") or params.get("files")
    if raw:
        return [entry.get("name") if isinstance(entry, dict) else entry
                for entry in raw]
    return [server.stage_upload(payload)
            for payload in params.get("payloads") or []]


def _folder_refused(what: str) -> ProtocolException:
    """The refusal of an upload of a folder, in the one sentence every door of it says."""
    return ProtocolException(
        "set_input_files with a folder (%s) is not supported: the engine "
        "takes files, so pass the files inside it instead" % what)


def _streamed_file(server: "JugglerServer", channel: Any, context: Any, where: str) -> str:
    """The path of the file a `streams` entry of `setInputFiles` names: a `WritableStream` of `context` that the client closed.

    The sentences are the stock server's (`_tChannelImplFromWire`, playwright 1.61.0 coreBundle.js:18308-18318): `<where>: no object with guid <g>`,
    `<where>: object with guid <g> has type <t>, expected WritableStream`. A stream of another context is "no object": it is not in the scope the
    request came from.
    """
    guid = channel.get("guid") if isinstance(channel, dict) else None
    if not isinstance(guid, str):
        raise ProtocolException("%s: expected guid for WritableStream" % where)
    stream = server._objects.get(guid)
    if stream is None or (isinstance(stream, WritableStreamDispatcher) and (context is None or stream.parent is not context)):
        raise ProtocolException("%s: no object with guid %s" % (where, guid))
    if not isinstance(stream, WritableStreamDispatcher):
        raise ProtocolException("%s: object with guid %s has type %s, expected WritableStream" % (where, guid, stream.TYPE))
    if not stream.closed:
        raise ProtocolException(
            "the stream %s is not closed: the client has not finished copying the file, and the page would read half of it" % guid)
    return stream.path


#: Names a Windows file system opens as a DEVICE, not a file (`CON`, `NUL`, `COM1`...), with or without an extension.
_WINDOWS_DEVICES = frozenset(["CON", "PRN", "AUX", "NUL"] + ["COM%d" % n for n in range(1, 10)] + ["LPT%d" % n for n in range(1, 10)])
_BACKSLASH, _NUL = chr(92), chr(0)


def _upload_file_name(name: Any) -> str:
    """The name a client gave a file it streams, if and only if it is ONE file name.

    ⛔ THE NAME IS WHAT A CLIENT CHOSE, and it is joined to a folder of this machine. `stage_upload` reduces a payload's name to its last component
    and writes it; here the name is REFUSED when it is anything else, because a path that is not a bare name is a client that means something
    other than "a file called this" (a folder, a way out of the call's folder), and writing it somewhere is the wrong answer to that.
    """
    if not isinstance(name, str) or not name:
        raise ProtocolException("a streamed file needs a name: the page reads it as File.name")
    bad = (name in (".", "..") or "/" in name or _BACKSLASH in name or _NUL in name
           or os.path.isabs(name) or os.path.splitdrive(name)[0] != "")
    if os.name == "nt":
        bad = (bad or ":" in name or name[-1] in ". "
               or name.split(".")[0].rstrip(" ").upper() in _WINDOWS_DEVICES)
    if bad:
        raise ProtocolException(
            "the name %r of a streamed file is not a file name: it must be one name, with no folder, no drive and no '..' in it" % name)
    return name


#: The four numbers JSON cannot carry, as the engine names them in a
#: RemoteObject's `unserializableValue` (`juggler/content/Runtime.js`).
_UNSERIALIZABLE = {"NaN": float("nan"), "-0": -0.0,
                   "Infinity": float("inf"), "-Infinity": float("-inf")}


def _remote_value(remote: Dict) -> Any:
    """The value of a RemoteObject that carries no objectId: a primitive."""
    if "unserializableValue" in remote:
        return _UNSERIALIZABLE[remote["unserializableValue"]]
    return remote.get("value")


#: Calls what the caller's script produced with the receivers, then the
#: argument: Playwright's utility script calls `result(...args)` on what
#: `eval` produced.

# The names a page and a caller use for a permission (`grant_permissions(["geolocation"])`, the ones of
# `navigator.permissions`) are not the names the engine keeps them under (`geo`, `desktop-notification`): the
# engine's permission manager knows a grant only by its own name, and a name it does not know is stored as
# nothing, so the page is still asked, or refused, as if nothing had been granted. This is the table of the
# Playwright client for this browser (playwright-core `ffBrowser.js`, `doGrantPermissions`), and a name outside
# it is an error there as it is here: a grant that does nothing, in silence, is worse than a refusal.
_WEB_PERMISSION_TO_ENGINE = {
    "geolocation": "geo",
    "persistent-storage": "persistent-storage",
    "push": "push",
    "notifications": "desktop-notification",
    "screen-wake-lock": "screen-wake-lock",
}


def _engine_permissions(permissions) -> List[str]:
    engine_names = []
    for permission in permissions:
        if permission not in _WEB_PERMISSION_TO_ENGINE:
            raise ProtocolException("Unknown permission: %s" % (permission,))
        engine_names.append(_WEB_PERMISSION_TO_ENGINE[permission])
    return engine_names

_CALL = "(f, ...a) => f(...a)"
#: Reads a caller's object by value, from the reference that holds it.
_READ = "o => o"
#: The receivers of `eval_on_selector_all`: one array, in the caller's world.
_ARRAY = "(...a) => a"
#: Stock's own function of `get_property` (`JSHandle.getProperty`).
_ONE_PROPERTY = "(object, propertyName) => { const result = { __proto__: null }; result[propertyName] = object[propertyName]; return result; }"
#: The queries of a selector with an ELEMENT as root, which the core's `InjectedScript.query_selector` and `query_selector_all` cannot be asked (they pass `document`):
#: the injected script's own `querySelector(parsed, root, strict)` and `querySelectorAll(parsed, root)`, the ones stock runs with `scope || document`
#: (`FrameSelectors.query`, `queryAll`). The list of a `querySelectorAll` is read once (`FrameDispatcher._all`) and released there.
_QUERY_IN = ("(injected, root, selector, strict) => injected.querySelector("
             "injected.parseSelector(selector), root, strict) || null")
_QUERY_ALL_IN = ("(injected, root, selector) => injected.querySelectorAll("
                 "injected.parseSelector(selector), root)")
#: The queries of a DOCUMENT as `InjectedScript.query_selector`, `count` and `query_selector_all` of the core say them, for the chains of the
#: line (`FrameDispatcher._in_utility`). ⛔ Two copies of one declaration: tests/test_evaluate_replies_keep_the_order_of_the_browser.py
#: compares the commands of the two.
_QUERY_DOCUMENT = ("(injected, sel, strict) => {"
                   "  const p = injected.parseSelector(sel);"
                   "  return injected.querySelector(p, document, strict) || null; }")
#: `aria-ref=f1e2`, a ref of a snapshot taken in a child frame: the number says which frame it is looked for in.
_ARIA_FRAME_REF = re.compile(r"\s*aria-ref=f(\d+)e\d+\s*(?:>>|$)")
#: The line of an `iframe` in a tree with refs, under which the tree of its document goes.
_IFRAME_LINE = re.compile(r"(\s*)- iframe (?:\[active\] )?\[ref=([^\]]*)\]")
_ARIA_AI = ("(injected, sel, options) => {"
            "  const el = sel ? injected.querySelector(injected.parseSelector(sel), document, true) : document.body;"
            "  return el ? injected.incrementalAriaSnapshot(el, options) : null; }")
_COUNT_DOCUMENT = "(injected, sel) => injected.querySelectorAll(injected.parseSelector(sel), document).length"
_AT_DOCUMENT = "(injected, sel, i) => injected.querySelectorAll(injected.parseSelector(sel), document)[i]"
#: Playwright's own sentence for a node that is no longer in the document (`throwElementIsNotAttached`).
_NOT_ATTACHED = "Element is not attached to the DOM"
#: The waits between the turns of an action that retries, in seconds (`ElementHandle._retryAction`: 0, 20, 100, 100, then 500 ms for every turn after).
_RETRY_WAITS = (0.0, 0.02, 0.1, 0.1, 0.5)


def _object_lookup(dispatcher):
    """The server's registry as a function of a guid, for the handles an argument names; None where there is no server to ask."""
    return getattr(getattr(dispatcher, "server", None), "object", None)


def _callers_arguments(function: str, receivers, argument: Argument) -> list:
    """`function(...receivers, arg)` as the protocol says it: the argument goes
    as a protocol value (or as the object the decoder made of it, see
    `_arguments`), never into a text."""
    return [{"objectId": function}] + list(receivers) + [argument.call_argument()]


def _call_callers_function(injected: InjectedScript, context: str, function: str,
                           receivers, argument: Argument, *, by_value: bool) -> Dict:
    """`function(...receivers, arg)` in the caller's world. `_CALL` is the same
    text whatever the argument is: it is what the caller's code sees in
    `new Error().stack`."""
    return injected.call_raw(context, _CALL,
                             _callers_arguments(function, receivers, argument),
                             by_value=by_value)


def _caller_world(injected: InjectedScript, frame_id: str):
    """A chain to the id of the caller's world of a frame: with no step when the world is already there, which is the usual call."""
    return (yield World(injected, frame_id, CALLER_WORLD))


class _Predicate:
    """The caller's `wait_for_function` predicate, turn by turn, as
    Playwright's poll runs it ([B340]): the script is evaluated once in a
    world, and when it produced a function, that function is called again on
    every turn after, with the argument (Playwright keeps it as
    `evaledExpression`); a script that is not a function is evaluated again on
    each turn. A world that goes takes the function with it, and the next turn
    evaluates the script in the new one."""

    def __init__(self, injected: InjectedScript, frame_id: str, params: Dict, *,
                 objects=None) -> None:
        self.injected = injected
        self.frame_id = frame_id
        self.params = params
        self.objects = objects
        #: (context, objectId) of the function, in the world that made it.
        self.function: Optional[tuple] = None
        #: The world of the last turn: what it answered lives there.
        self.context: Optional[str] = None
        #: The argument, decoded ONCE for the world the function lives in and
        #: kept across the turns (stock parses its arguments once, too); a new
        #: world has new objects, so a new one.
        self.argument: Optional[Argument] = None

    def turn(self) -> Optional[Dict]:
        """`turn_chain`, waited for on this thread."""
        return run_blocking(self.turn_chain())

    def turn_chain(self):
        """The value as a RemoteObject when JavaScript judges it truthy, None
        when not; a falsy object is released here. `ContextDestroyed` passes
        through, and any other failure releases the function first."""
        injected = self.injected
        context = yield from _caller_world(injected, self.frame_id)
        self.context = context
        try:
            if self.function is None or self.function[0] != context:
                self.function = None
                self._drop_argument()
                remote = yield Evaluate(injected, context, _as_script(self.params["expression"]))
                if remote.get("type") != "function":
                    return self._judged(context, remote)
                self.function = (context, remote["objectId"])
            if self.argument is None:
                def build() -> Argument:
                    argument = Argument(injected, context, self.frame_id, self.params.get("arg"), self.objects)
                    try:
                        argument.call_argument()     # the decoder waits for the page: here, never on the line
                    except BaseException:
                        argument.release()
                        raise
                    return argument

                self.argument = build() if _is_plain(split(self.params.get("arg"))[0]) else (yield Blocking(build))
            return self._judged(context, (yield Call(
                injected, context, _CALL, _callers_arguments(self.function[1], (), self.argument), False)))
        except ContextDestroyed:
            self.function = None
            raise
        except BaseException:
            self.release()
            raise

    def _judged(self, context: str, remote: Dict) -> Optional[Dict]:
        if js_truthy(remote):
            return remote
        if "objectId" in remote:
            self.injected.release(context, remote["objectId"])
        return None

    def _drop_argument(self) -> None:
        argument, self.argument = self.argument, None
        if argument is not None:
            argument.release()

    def release(self) -> None:
        self._drop_argument()
        if self.function is not None:
            context, object_id = self.function
            self.function = None
            self.injected.release(context, object_id)


def _callers_code(injected: InjectedScript, frame_id: str, params: Dict,
                  receivers=(), *, by_value: bool, objects=None, context: Optional[str] = None):
    """THE ONE PLACE the caller's code runs ([B340]), as a chain of commands (`steps`), the way Playwright's
    utility script runs it: the caller's text is evaluated as a script in the
    caller's world (`_as_script`), and when what it produced is a function,
    that function is called with the receivers and the argument. The engine's
    RemoteObject comes back, by value or by reference.

    ⛔ THE PAGE SEES THE CALLER'S TEXT AND NOTHING ELSE. Until [B340] it was
    put inside `(() => { const r = (TEXT); return typeof r === 'function' ?
    r(ARG) : r; })()`, which refused every statement ("missing ) in
    parenthetical" on `setTimeout(...);`, which Playwright runs) and was this
    package's own code around the caller's, in a place a page can look at. The
    call that follows is a protocol call like every other this server makes.

    Sent once ([B285]): a world that goes under it is `ContextDestroyed`. The
    function's reference is released after its call, and an object read by
    value after the read, so a call leaves nothing behind in the page.

    THE ARGUMENT IS READ BEFORE THE CODE RUNS, as Playwright's node side reads
    it (`_arguments.Argument`): a handle that cannot be used is refused with
    Playwright's own text and the caller's code never starts. `objects` is the
    registry the handles are looked up in. `context` is the world of a handle
    that is the receiver: its code runs there or not at all.
    """
    if context is None:
        context = yield from _caller_world(injected, frame_id)

    def build() -> Argument:
        argument = Argument(injected, context, frame_id, params.get("arg"), objects)
        try:
            argument.call_argument()     # the decoder runs before the caller's text, as stock parses its arguments first
        except BaseException:
            argument.release()
            raise
        return argument

    # A plain argument needs no command; anything else is decoded in the page, which waits.
    argument = build() if _is_plain(split(params.get("arg"))[0]) else (yield Blocking(build))
    try:
        remote = yield Evaluate(injected, context, _as_script(params["expression"]))
        if remote.get("type") == "function":
            try:
                return (yield Call(injected, context, _CALL,
                                   _callers_arguments(remote["objectId"], receivers, argument), by_value))
            finally:
                injected.release(context, remote["objectId"])
        if by_value and "objectId" in remote:
            try:
                return (yield Call(injected, context, _READ, [{"objectId": remote["objectId"]}], True))
            finally:
                injected.release(context, remote["objectId"])
        return remote
    finally:
        argument.release()


def _run_callers_code(injected: InjectedScript, frame_id: str, params: Dict,
                      receivers=(), *, by_value: bool, objects=None) -> Dict:
    """`_callers_code`, waited for on this thread."""
    return run_blocking(_callers_code(injected, frame_id, params, receivers, by_value=by_value, objects=objects))


def _well_formed(text: str) -> str:
    """`text` with U+FFFD in the place of every surrogate that has no pair (JavaScript strings can hold one, UTF-8 text cannot)."""
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


#: The flags a pattern of `clear_cookies` arrives with (`escape_regex_flags` of the client), as flags of `re`.
_PATTERN_FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}


def _cookie_filter(text: Optional[str], source: Optional[str], flags: Optional[str]):
    """What one filter of `clear_cookies` asks of its field of a cookie, as Playwright does (server/browserContext.ts, 1.61):
    equal to the string, or found by the pattern. None when the call has no filter on that field."""
    if source is not None:
        # re.ASCII: `\d`, `\w` and `\b` of the JavaScript expression Playwright builds from this source are ASCII ones.
        options = re.ASCII
        for letter in flags or "":
            options |= _PATTERN_FLAGS[letter]
        return re.compile(source, options).search
    return text.__eq__ if text else None


def _refuse_parameter(operation: str, parameter: str, **fields):
    """Refuse one parameter of a served operation with the sentence `perimeter.REFUSED_PARAMETERS` holds for it.

    ⛔ THE ONLY WAY A PARAMETER IS REFUSED, so that the inventory and the code cannot drift: the test of the refusals reads
    every call of this function in the file and holds it to that table, both ways. `fields` are the values of the case a sentence
    names (the viewport asked for and the screen of the seed)."""
    raise ProtocolException(perimeter.parameter_refusal(operation, parameter, **fields))


def _refuse_unserved_screenshot_parameters(params: Dict) -> None:
    """⛔ WHAT STOCK DOES BY MODIFYING THE PAGE IS REFUSED, NOT IGNORED, AND BEFORE THE PAGE IS TOUCHED. `mask`, `style` and
    `animations="disabled"` change the page before the picture in Playwright; this server took them without reading them, and the
    picture came back as if they had not been written. `caret="initial"` asks for the text caret to be drawn, which the engine never
    does. `omitBackground` with png is Firefox's own `Not implemented` (stock reaches it only for png). The sentences are
    `perimeter.REFUSED_PARAMETERS`'.

    ⛔ THE ONE CHECK, CALLED FIRST BY THE PAGE'S SCREENSHOT AND BY THE ELEMENT'S (a locator's is the element's): the element's call
    scrolls the element into view and measures it, and a call that is going to be refused must not have done either. It reads
    `params` and nothing else, so calling it again with the same parameters, as the element's call does through the page's, answers
    the same."""
    if params.get("mask"):
        _refuse_parameter("screenshot", "mask")
    if params.get("style"):
        _refuse_parameter("screenshot", "style")
    if params.get("animations") == "disabled":
        _refuse_parameter("screenshot", "animations")
    if params.get("caret") == "initial":
        _refuse_parameter("screenshot", "caret")
    if params.get("omitBackground") and params.get("type") != "jpeg":
        _refuse_parameter("screenshot", "omitBackground")


def _round_px(value: float) -> int:
    """To the nearest whole pixel, halves up (Python's `round` goes to even: 0.5 -> 0, 1.5 -> 2)."""
    import math
    return int(math.floor(value + 0.5))


#: WHAT A HANDLE SAYS WHEN WHAT IT HOLDS IS GONE, as stock Playwright's server says it (measured): per method, (its document
#: navigated, its node went or anything went under the call, its frame had left the page when the call arrived). A text is the
#: error, a dict the answer. A method with no row (`dispose`, `checkHitTarget`, `tap`) is not touched.
_CONTEXT_WENT = "Execution context was destroyed, most likely because of a navigation"
_FRAME_WENT = "Frame was detached"
_A_READ = (_CONTEXT_WENT, _CONTEXT_WENT)
_AN_ACTION = (_NOT_ATTACHED, _FRAME_WENT)
_A_QUERY = (_CONTEXT_WENT, _FRAME_WENT)
_IF_GONE: Dict[str, tuple] = {
    **dict.fromkeys(("textContent", "innerText", "innerHTML", "inputValue", "getAttribute", "isEnabled", "isDisabled",
                     "isChecked", "isEditable", "evaluateExpression", "evaluateExpressionHandle", "jsonValue", "getProperty",
                     "getPropertyList", "dispatchEvent", "waitForSelector", "ownerFrame"), _A_READ),
    **dict.fromkeys(("click", "dblclick", "hover", "fill", "type", "press", "focus", "check", "uncheck", "selectOption",
                     "selectText", "setInputFiles", "scrollIntoViewIfNeeded", "screenshot", "contentFrame",
                     "waitForElementState"), _AN_ACTION),
    **dict.fromkeys(("querySelector", "querySelectorAll", "evalOnSelector", "evalOnSelectorAll"), _A_QUERY),
    "isVisible": ({"value": False}, _FRAME_WENT),
    "isHidden": ({"value": True}, _FRAME_WENT),
    "boundingBox": ({"value": None}, {"value": None}),
}


def _says_gone(row: tuple, failure: BaseException) -> bool:
    """Whether `failure` says that the node, the document or the frame of a handle is gone. Anything else (the caller's own
    code, a time out, another refusal of the engine, a closed target) is not."""
    if _target_is_gone(failure):
        return False
    if isinstance(failure, (ContextDestroyed, FrameDetached)):
        return True
    if isinstance(failure, juggler.ProtocolError):
        said = str(failure)
        return NODE_UNKNOWN in said or NODE_DETACHED in said
    if row is not _AN_ACTION:
        return False
    return (isinstance(failure, EvaluationError) and "error:notconnected" in str(failure)) or str(failure) == _NOT_ATTACHED


class ElementHandleDispatcher(Dispatcher):
    TYPE = "ElementHandle"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
    }

    IN_ENGINE_ORDER = frozenset({
        "boundingBox", "checkHitTarget", "textContent", "innerText", "innerHTML", "inputValue", "getAttribute",
        "scrollIntoViewIfNeeded", "screenshot", "ownerFrame", "contentFrame", "getProperty", "getPropertyList",
        "jsonValue", "querySelectorAll", "evalOnSelector", "evalOnSelectorAll", "isVisible", "isHidden", "isEnabled",
        "isDisabled", "isChecked", "isEditable", "evaluateExpression", "evaluateExpressionHandle", "querySelector",
        "waitForElementState", "waitForSelector", "focus", "selectText", "dispatchEvent", "selectOption", "fill", "check",
        "uncheck", "setInputFiles", "click", "dblclick", "hover", "press", "type"
    })
    METHODS = {
        "dispose": "op_dispose",
        "boundingBox": "op_bounding_box",
        "checkHitTarget": "op_check_hit_target",
        "evaluateExpression": "op_evaluate",
        "textContent": "op_text_content",
        "innerText": "op_inner_text",
        "innerHTML": "op_inner_html",
        "inputValue": "op_input_value",
        "getAttribute": "op_get_attribute",
        "scrollIntoViewIfNeeded": "op_scroll_into_view",
        "screenshot": "op_screenshot",
        "ownerFrame": "op_owner_frame",
        "contentFrame": "op_content_frame",
        "getProperty": "op_get_property",
        "getPropertyList": "op_get_property_list",
        "jsonValue": "op_json_value",
        # Actions. The wire names are the client's, read from `_element_handle`
        # rather than guessed: `selectOption` is camelCase and the other eight
        # are not, which is exactly the kind of asymmetry a guess gets wrong.
        "click": "op_click",
        "hover": "op_hover",
        "fill": "op_fill",
        "type": "op_type",
        "press": "op_press",
        "focus": "op_focus",
        "check": "op_check",
        "uncheck": "op_uncheck",
        "selectOption": "op_select_option",
        "setInputFiles": "op_set_input_files",
        # What the client sends a handle and this table lacked, each through the
        # path its sibling has: the Frame's queries with this element as root,
        # the injected script's state of THIS node, the actions of THIS node,
        # the caller's code with this element as its receiver.
        "querySelector": "op_query_selector",
        "querySelectorAll": "op_query_selector_all",
        "evalOnSelector": "op_eval_on_selector",
        "evalOnSelectorAll": "op_eval_on_selector_all",
        "evaluateExpressionHandle": "op_evaluate_handle",
        "isVisible": "op_is_visible",
        "isHidden": "op_is_hidden",
        "isEnabled": "op_is_enabled",
        "isDisabled": "op_is_disabled",
        "isChecked": "op_is_checked",
        "isEditable": "op_is_editable",
        "waitForSelector": "op_wait_for_selector",
        "waitForElementState": "op_wait_for_element_state",
        "dblclick": "op_dblclick",
        "tap": "op_tap",
        "selectText": "op_select_text",
        "dispatchEvent": "op_dispatch_event",
    }

    def __init__(self, server, frame: "FrameDispatcher", object_id: str,
                 preview: str = "", *, world: str = "utility",
                 remote: Optional[Dict] = None,
                 context: Optional[str] = None) -> None:
        self.frame = frame
        self.object_id = object_id
        # The caller's world a "caller" handle was born in: a handle of a
        # world that has gone is not the caller's to use any more.
        self.context = context
        # A caller-world PRIMITIVE has no objectId: its value is the engine's
        # RemoteObject, kept here so `json_value` can answer it [B324].
        self.remote = remote or {}
        # ⛔ WHICH WORLD THE objectId BELONGS TO, and every operation below
        # runs there. Almost every handle is born in the utility world, where
        # the rest of this server lives. A value the CALLER'S code produced in
        # its own world is made into a handle by
        # `FrameDispatcher._handle_of`: a node is adopted into
        # utility, anything else stays "caller". An objectId is not portable between
        # worlds, and until 0.36.0 only `json_value` read this field: every
        # other operation on an `evaluate_handle` or `wait_for_function` result
        # asked the utility world about an objectId it had never seen and
        # failed with "Cannot find object" [B324].
        self.world = world
        # ⛔ THE PARENT IS THE FRAME, NOT THE PAGE, and the parent is not
        # bookkeeping: `_element_handle.py` does `self._frame = cast("Frame",
        # parent)` - the client learns which frame a handle belongs to from the
        # guid tree and from nothing else. With the Page as parent, every call
        # that reads a timeout off that frame died with
        # `'Page' object has no attribute '_timeout'`, an error that names
        # neither the handle nor the parentage.
        #
        # ⛔ Measured against the driver on the same session: it creates
        # ElementHandle as a child of Frame, and this server created it as a
        # child of Page. The protocol diff did not catch it because it compared
        # types, initializer fields and events - not PARENTAGE, which is now a
        # fourth dimension it checks.
        super().__init__(server, frame,
                         {"preview": preview or "JSHandle@node"})

    # ⛔ Same reason as `page` just above, one level further: an element handle
    # reaches the injected script through the frame and the page, and thirteen
    # call sites used to spell that path out.
    @property
    def injected(self) -> "InjectedScript":
        return self.page.injected


    @property
    def page(self) -> "PageDispatcher":
        return self.frame.page

    def _held(self) -> Dict:
        """What this handle of the caller's world holds, as an argument of a call there: its object, or the plain value the engine gave."""
        return {"objectId": self.object_id} if self.object_id else _argument_of(self.remote)

    def op_dispose(self, params: Dict) -> Any:
        if self.world == "caller":
            if self.object_id:
                self.injected.release(self.context, self.object_id)
            self.dispose()
            return None
        try:
            self.injected.dispose(self.frame.frame_id, self.object_id)
        except Exception:
            # ⛔ A handle whose context is already gone is not an error worth
            # raising: the caller is tidying up, and the node it pointed at
            # stopped existing on its own.
            pass
        self.dispose()
        return None

    def op_bounding_box(self, params: Dict) -> Any:
        """Whatever the engine refuses there is no box (stock asks with `sendMayFail`); a question that got no answer, or a
        page that is gone, is not a refusal."""
        try:
            box = self.injected.bounding_box(self.frame.frame_id, self.object_id)
        except juggler.ReplyTimeout:
            raise
        except juggler.ProtocolError as refused:
            if _target_is_gone(refused):
                raise
            box = None
        return {"value": box}

    def op_check_hit_target(self, params: Dict) -> Any:
        """Would an event at this MAIN-FRAME point land on this element?

        ⛔ NOT A PLAYWRIGHT METHOD, and the product no longer calls it: the
        server's own pointer (`pointer.py`) asks `Actions.hit_target` directly
        about the off-centre point it is about to aim at. It stays for whoever
        wants to ask the same question of a handle, and for the tests that pin
        the answer. The point is in the space `boundingBox` answers in, and the answer
        is the one the action's own check gives (`Actions.hit_target`): the
        same frame shift, the same shadow-aware test. A second hit test here
        would be a second definition of where a click lands.
        """
        point = params["point"]
        return {"value": self.page.actions.hit_target(
            self.frame.frame_id, self.object_id,
            (float(point["x"]), float(point["y"]))) == "done"}

    def op_evaluate(self, params: Dict) -> Any:
        """`handle.evaluate(fn, arg)` - and the SECOND argument is the point.

        ⛔ IT USED TO CALL `r(el)` AND DROP `arg` ON THE FLOOR, and that was
        not a corner: Playwright's contract is `fn(element, arg)`, so every
        caller passing data got `undefined` where their value should be. The
        expression then threw inside the page, the client turned it into an
        evaluation error, and callers that treat a failed probe as "no" - which
        is the sane way to write a probe - simply took the wrong branch in
        silence.

        ⛔ THE COST, MEASURED. The humanised cursor (then the client's, asking
        through `_hits`; the server's pointer asks the action's own hit test
        now) asked the element whether an off-centre point actually lands on
        it, passing `{x, y}` as exactly this argument. With `arg` dropped the check threw
        every single time, was caught, and answered False - so the landing
        override was never applied and EVERY click fell on the exact geometric
        centre of its element. That is the tell `_landing_override`'s own
        docstring describes: one exact number, identical in every install,
        readable from a single event. The whole landing feature was inert on
        this transport and nothing failed.

        It was found by diffing the protocol against the Node driver: the
        driver's `click` carried a `position` and ours did not.
        """
        return run_blocking(self._evaluate(params))

    def _evaluate(self, params: Dict):
        if self.world == "caller":
            return {"value": _serialize(_remote_value((yield from _callers_code(
                self.injected, self.frame.frame_id, params, [self._held()],
                by_value=True, objects=_object_lookup(self), context=self.context))))}
        return {"value": _serialize((yield from self.frame._on_elements(
            self.frame.frame_id, [self.object_id], params)))}

    def op_evaluate_handle(self, params: Dict) -> Any:
        """`handle.evaluate_handle(fn, arg)`: `fn(element, arg)` in the
        caller's world, as `op_evaluate`, and a HANDLE of what it returned
        (`_handle_of`, as the frame's `evaluate_handle`)."""
        return run_blocking(self._evaluate_handle(params))

    def _evaluate_handle(self, params: Dict):
        context = yield from self._code_world()
        remote = yield from self._returned(params, context)
        return {"handle": (yield from self.frame._handle_of(remote, context)).channel}

    def _code_world(self):
        """The world the caller's code runs in for this handle: the one it was born in, or for a node the frame's of now.
        Asked once, so what the code answers is kept in the world it ran in."""
        if self.world == "caller":
            return self.context
        return (yield from _caller_world(self.injected, self.frame.frame_id))

    def _returned(self, params: Dict, context: str):
        """The RemoteObject of what the caller's function answers of this handle, run in `context` (`_code_world`)."""
        if self.world == "caller":
            return (yield from _callers_code(
                self.injected, self.frame.frame_id, params, [self._held()],
                by_value=False, objects=_object_lookup(self), context=context))
        return (yield from self.frame._on_elements(
            self.frame.frame_id, [self.object_id], params, by_value=False, context=context))

    def of_page(self) -> Any:
        return self.frame.page

    def chain_for(self, method: str, params: Dict) -> Optional[tuple]:
        chain = {"evaluateExpression": self._evaluate, "evaluateExpressionHandle": self._evaluate_handle,
                 "querySelector": functools.partial(self.frame._query_selector_chain, root=self.object_id)}.get(method)
        return None if chain is None else (self.frame, functools.partial(self._or_gone, method, functools.partial(chain, params)))

    # ── a handle whose node, document or frame is gone ──────────────────────
    #
    # ⛔ ONE PLACE, for both ways a call runs (`call` and the chain of `chain_for`).
    def call(self, method: str, params: Dict) -> Any:
        row = self._row(method)
        if row is None:
            return super().call(method, params)
        if self.frame.detached:
            return self._gone(row)
        try:
            return super().call(method, params)
        except Exception as failure:
            if not _says_gone(row, failure):
                raise
            return self._gone(row, failure)

    def _or_gone(self, method: str, chain: Callable[[], Any]):
        row = self._row(method)
        if self.frame.detached:
            return self._gone(row)
        try:
            return (yield from chain())
        except Exception as failure:
            if not _says_gone(row, failure):
                raise
            return self._gone(row, failure)

    def _row(self, method: str) -> Optional[tuple]:
        """The method's row of `_IF_GONE`. None too for what a primitive answers from itself, whatever happened to its page."""
        if method in ("jsonValue", "getPropertyList") and self.world == "caller" and not self.object_id:
            return None
        return _IF_GONE.get(method)

    def _gone(self, row: tuple, failure: Optional[BaseException] = None) -> Any:
        """The answer of `row`: of a removed frame when the frame had already left as the call arrived (no `failure`), else of
        a navigated document. ⛔ A FRAME REMOVED UNDER A CALL IS THE SECOND CASE: stock's document dies before the frame is
        seen as detached (measured)."""
        said = row[1] if failure is None else row[0]
        if isinstance(said, dict):
            return dict(said)
        raise ProtocolException(said) from failure

    # ── the queries and the state of THIS element ───────────────────────────
    #
    # ⛔ THE FRAME'S, WITH THE ELEMENT AS ROOT. A selector asked of a handle is
    # looked for inside it (stock: `selectors.query(selector, options, this)`),
    # which is the Frame's own query with a root: one definition of how a
    # selector is resolved, entering frames included.
    def op_query_selector(self, params: Dict) -> Any:
        return self.frame._query_selector(params, root=self.object_id)

    def op_wait_for_selector(self, params: Dict) -> Any:
        return self.frame.op_wait_for_selector(params, root=self.object_id)

    def op_query_selector_all(self, params: Dict) -> Any:
        return self.frame._query_selector_all(params, root=self.object_id)

    def op_eval_on_selector(self, params: Dict) -> Any:
        return self.frame._eval_on_selector(params, root=self.object_id)

    def op_eval_on_selector_all(self, params: Dict) -> Any:
        return self.frame._eval_on_selector_all(params, root=self.object_id)

    def _state(self, state: str, *, if_detached: Optional[bool] = None) -> bool:
        """The state of THIS node, read once and not waited for (stock's
        `Frame._elementState` with `:scope`). A node that is not in the
        document has none: Playwright's own error, or `if_detached` for the
        state that is only a "no" (`isVisible`)."""
        try:
            return self.injected.element_state(
                self.frame.frame_id, self.object_id, state)
        except EvaluationError as failure:
            if "error:notconnected" not in str(failure):
                raise
            if if_detached is None:
                raise ProtocolException(_NOT_ATTACHED) from failure
            return if_detached

    def op_is_visible(self, params: Dict) -> Any:
        return {"value": self._state("visible", if_detached=False)}

    def op_is_hidden(self, params: Dict) -> Any:
        return {"value": not self._state("visible", if_detached=False)}

    def op_is_enabled(self, params: Dict) -> Any:
        return {"value": self._state("enabled")}

    def op_is_disabled(self, params: Dict) -> Any:
        return {"value": self._state("disabled")}

    def op_is_checked(self, params: Dict) -> Any:
        return {"value": self._state("checked")}

    def op_is_editable(self, params: Dict) -> Any:
        return {"value": self._state("editable")}

    def _until_the_node_is_ready(self, params: Dict, attempt: Callable[[], Optional[str]]) -> None:
        """Ask `attempt` about THIS node until it answers None; what it answers
        otherwise is what the node is missing. Stock's `_retryAction`: again after
        0, 20, 100, 100 and then 500 ms, until the caller's timeout. A node that
        left the document is not waited for: it never will be back, and stock says
        so at once."""
        deadline = Deadline(self.frame._timeout(params))
        turn = 0
        while True:
            missing = attempt()
            if missing is None:
                return
            if missing == "error:notconnected":
                raise ProtocolException(_NOT_ATTACHED)
            if deadline.passed():
                raise TimeoutError(
                    "Timeout %dms exceeded waiting for the element to be %s"
                    % (round(deadline.seconds * 1000), missing))
            waiting.about_to_wait(False)
            time.sleep(deadline.slice(_RETRY_WAITS[min(turn, len(_RETRY_WAITS) - 1)]))
            turn += 1

    def _missing_state(self, state: str) -> Optional[str]:
        """What the injected script's own actionability check says of `state`, in
        the words of `_until_the_node_is_ready`."""
        verdict = self.injected.element_states(self.frame.frame_id, self.object_id, [state])
        if verdict.get("ok"):
            return None
        return "error:notconnected" if verdict.get("missing") == "error:notconnected" else state

    def op_wait_for_element_state(self, params: Dict) -> Any:
        """Wait until THIS node is in `state` (stock's
        `ElementHandle.waitForElementState`)."""
        state = params["state"]
        self._until_the_node_is_ready(params, lambda: self._missing_state(state))
        return None

    def op_text_content(self, params: Dict) -> Any:
        return {"value": self.injected.text_content(
            self.frame.frame_id, self.object_id)}

    def op_inner_text(self, params: Dict) -> Any:
        return {"value": self.injected.inner_text(
            self.frame.frame_id, self.object_id)}

    def op_inner_html(self, params: Dict) -> Any:
        return {"value": self.injected.inner_html(
            self.frame.frame_id, self.object_id)}

    def op_input_value(self, params: Dict) -> Any:
        return {"value": self.injected.input_value(
            self.frame.frame_id, self.object_id)}

    def op_get_attribute(self, params: Dict) -> Any:
        return {"value": self.injected.get_attribute(
            self.frame.frame_id, self.object_id, params["name"])}

    def op_get_property(self, params: Dict) -> Any:
        return run_blocking(self._get_property(params["name"]))

    def _get_property(self, name: str):
        """As stock reads it: the property is put in an object of its own and taken off it by the engine. A promise it holds
        is handed back and not waited for, as it would be if the function returned it."""
        context = yield from self._code_world()
        made = yield from self._returned({"expression": _ONE_PROPERTY, "arg": {"value": {"s": name}, "handles": []}}, context)
        try:
            (found,) = yield Blocking(functools.partial(self.injected.properties, context, made["objectId"]))
            return {"handle": (yield from self.frame._handle_of(found["value"], context)).channel}
        finally:
            self.injected.release(context, made["objectId"])

    def op_get_property_list(self, params: Dict) -> Any:
        return run_blocking(self._get_property_list())

    def _get_property_list(self):
        """The enumerable properties, own and inherited, as the engine lists them (`Runtime.getObjectProperties`, stock's own
        question): one command, and no getter of the page runs. ⛔ ONE HANDLE PER PROPERTY, and each one holds its value alive."""
        if self.world == "caller" and not self.object_id:
            return {"properties": []}
        context = yield from self._code_world()
        if self.world == "caller":
            found = yield Blocking(functools.partial(self.injected.properties, context, self.object_id))
        else:
            copy = yield Blocking(functools.partial(self.injected.node_to_caller, self.frame.frame_id, self.object_id))
            if not copy:
                raise ProtocolException(_NOT_ATTACHED)
            try:
                found = yield Blocking(functools.partial(self.injected.properties, context, copy))
            finally:
                self.injected.release(context, copy)
        out = []
        for one in found:
            out.append({"name": one["name"], "value": (yield from self.frame._handle_of(one["value"], context)).channel})
        return {"properties": out}

    def op_json_value(self, params: Dict) -> Any:
        """The handle's value, read IN THE WORLD THE HANDLE LIVES IN.

        ⛔ Almost every handle here is a utility-world one and takes the first
        branch. The exception is what `waitForFunction` hands back: the
        caller's expression ran in the page's own world, so its result exists
        only there. Reading it through the utility world asks Juggler about an
        objectId that context has never seen, and the answer is not an error a
        caller can act on - it is an evaluation failure on a handle they were
        just given.
        """
        if self.world == "caller":
            if not self.object_id:
                return {"value": _serialize(_remote_value(self.remote))}
            return {"value": _serialize(self.injected.by_value(self.context, self.object_id))}
        return {"value": _serialize(self.injected.call(
            self.frame.frame_id, "(injected, o) => o",
            {"objectId": self.object_id}))}

    def op_scroll_into_view(self, params: Dict) -> Any:
        """Bring the element into view, through the core's
        `InjectedScript.scroll_into_view`, the one the click path uses too.

        Stock's `ElementHandle.scrollIntoViewIfNeeded`: the node is stable, then
        it is scrolled to, and both are asked again while the node moves or has
        no layout, until the caller's timeout.

        The core sends the engine's `Page.scrollIntoViewIfNeeded` (firefox-58):
        the page's own `scrollIntoView` through the Xray, only when the element
        is not in full view, centred. Until firefox-58 that command failed on
        every node [B184] and the core scrolled with a script in the page.
        A `rect` in the call is handed on; the public method sends none.
        """
        def attempt() -> Optional[str]:
            missing = self._missing_state("stable")
            if missing is not None:
                return missing
            try:
                self.injected.scroll_into_view(self.frame.frame_id, self.object_id,
                                               params.get("rect"))
            except juggler.ProtocolError as refused:
                # The page can take the node away between the two questions.
                if NODE_DETACHED in str(refused):
                    return "error:notconnected"
                if "Node does not have a layout object" not in str(refused):
                    raise
                return "visible"
            return None

        self._until_the_node_is_ready(params, attempt)
        return None

    def op_screenshot(self, params: Dict) -> Any:
        """A picture of this element: scroll it into view, take its box, and
        ask the page's own screenshot for exactly that rectangle.

        ⛔ THE BOX IS IN THE MAIN FRAME'S VIEWPORT, AND THE ENGINE'S CLIP IS IN
        DOCUMENT COORDINATES. `Page.getContentQuads` answers in the main frame's
        space whatever frame the element is in (it carries a node up every
        `<iframe>`, across processes), so the same box is right for an element
        of the page, of a frame of another site and of a frame nested in it.
        What is missing to reach the document is the main frame's scroll, read
        after the element has been scrolled in. The screenshot itself is the
        page's (`PageDispatcher.op_screenshot`): a second path would be a second
        place for the type, the quality and the scale to disagree.

        The rectangle is rounded to whole pixels outward-stable, the way
        Playwright's screenshotter does: the left and top edges to the nearest
        pixel, the size from the rounded right and bottom edges.
        """
        # ⛔ THE REFUSAL COMES BEFORE THE SCROLL AND THE MEASURE: a call that is refused must not have moved the page.
        _refuse_unserved_screenshot_parameters(params)
        # An element with no layout object (display: none) cannot be scrolled to: the engine says so with an exception
        # of its own. For the caller that is the same answer as an empty box. Any other refusal is not that.
        try:
            self.injected.scroll_into_view(self.frame.frame_id, self.object_id, None)
            box = self.injected.bounding_box(self.frame.frame_id, self.object_id)
        except juggler.ProtocolError as refused:
            if "Node does not have a layout object" not in str(refused):
                raise
            box = None
        if not box or box["width"] <= 0 or box["height"] <= 0:
            raise ValueError("Element is not visible")
        page = self.page
        scroll = page.injected.evaluate(
            page.frame.frame_id, "({x: window.scrollX, y: window.scrollY})") or {"x": 0, "y": 0}
        left = _round_px(box["x"] + scroll["x"])
        top = _round_px(box["y"] + scroll["y"])
        right = _round_px(box["x"] + scroll["x"] + box["width"])
        bottom = _round_px(box["y"] + scroll["y"] + box["height"])
        clip = {"x": left, "y": top,
                "width": max(right - left, 1), "height": max(bottom - top, 1)}
        return page.op_screenshot(dict(params, clip=clip))

    def op_owner_frame(self, params: Dict) -> Any:
        """The frame of the node's own document, which the engine names: a
        handle made in one frame can point into the document of another
        (`iframe.contentWindow.document.body`). Null when it has none."""
        result = self.page.send("Page.describeNode",
                                {"frameId": self.frame.frame_id,
                                 "objectId": self.object_id}) or {}
        owner_frame_id = result.get("ownerFrameId")
        if not owner_frame_id:
            return {"frame": None}
        return {"frame": self.page.frame_for(owner_frame_id).channel}

    def op_content_frame(self, params: Dict) -> Any:
        """The frame this element CONTAINS, for an iframe.

        ⛔ Answers null rather than raising when the element is not a frame
        owner: that is what the client expects, and raising would turn an
        ordinary "this div is not an iframe" into a failed script.
        """
        result = self.page.send("Page.describeNode",
                                {"frameId": self.frame.frame_id,
                                 "objectId": self.object_id}) or {}
        content_frame_id = result.get("contentFrameId")
        if not content_frame_id:
            return {"frame": None}
        frame = self.page.frame_for(content_frame_id)
        return {"frame": frame.channel}




# ── frame ───────────────────────────────────────────────────────────────────
    # ── acting on THIS element ──────────────────────────────────────────────
    #
    # Nine, and the number is a decision. The client offers fifty-five methods on
    # a handle and this driver served fourteen, all of them reads: every action
    # answered "no method 'click'", which is honest and useless. These are the
    # ones a person migrating from Playwright hits in the first hour -
    # `page.query_selector(...).click()` is ordinary code - and the rest keep
    # reporting themselves as missing rather than being filled in for symmetry.
    #
    # ⛔ THEY GO THROUGH THE SAME `actions` AND THE SAME HAND AS THE SELECTOR
    # VERSIONS, and that is the whole design. The pointer actions (click,
    # dblclick, hover, tap, check, uncheck) are drawn by `FrameDispatcher._by_hand`
    # (`Pointer.act`): a path onto the element, a landing point of the session's
    # own, and then the core's action with the hit-target check and the
    # actionability retry. They used to call `actions` directly, and the core's
    # approach with no client cursor is ONE `mousemove` onto the exact centre of the
    # element's box and a press there: a handle click was a jump to the centre where
    # the selector's was a walk, two click behaviours with two fingerprints, which
    # is the one thing this package exists not to have.
    #
    # What differs from a selector click is exactly what SHOULD differ: the node
    # is not looked up again, because a handle names one node and re-querying
    # would find a different element with the same description (the hand aims at
    # the handle's own object, `element=`); and the node is not disposed
    # afterwards, because the caller still holds it. The keyboard and text
    # actions (fill, type, press, focus, selectText, setInputFiles) have no hand to
    # draw: their rhythm lives in the core's action, which both doors call.
    #
    # The parameter helpers are the frame's. `self.frame._timeout` rather than a
    # copy: the rules for reading a timeout, a position and the pointer flags out
    # of a request are one thing, and two readers of one wire format drift.

    def _act_args(self, params: Dict) -> Dict:
        """⛔ THE PER-ACTION OPTIONS COME THROUGH HERE TOO, and that is why
        every operation on this class uses this helper rather than spelling the
        three arguments out. `strict` is inert on a handle - the node is given,
        not looked up - but `trial` and `force` are not, and an operation that
        built its own argument set would be the one written without them.
        """
        return {"timeout": self.frame._timeout(params),
                "frame_id": self.frame.frame_id,
                "element_id": self.object_id,
                **self.frame._act_opts(params)}

    def _by_hand(self, params: Dict, run: Callable[[Any, Any], Any]) -> Any:
        """A pointer action of THIS node with the session's hand in front of it: the Frame's own (`FrameDispatcher._by_hand`, the one
        walk), aimed at the handle's object and not at a selector. `run(position, timeout)` is the plain action; it takes the position
        and the timeout the hand chose, and everything else from `_act_args`."""
        return self.frame._by_hand(params, self.frame.frame_id, _HANDLE, run, element=self.object_id)

    def op_click(self, params: Dict) -> Any:
        pointer = self.frame._pointer(params)
        self.frame._waiting_after(params, lambda: self._by_hand(
            params, lambda position, timeout, **over: self.frame.actions.click(
                _HANDLE, **{**self._act_args(params), **pointer, "timeout": timeout, **over},
                position=position)))
        return None

    def op_hover(self, params: Dict) -> Any:
        self._by_hand(params, lambda position, timeout, **over: self.frame.actions.hover(
            _HANDLE, **{**self._act_args(params), "modifiers": params.get("modifiers"), "timeout": timeout, **over},
            position=position, walked=self.frame._hand_walked()))
        return None

    def op_dblclick(self, params: Dict) -> Any:
        pointer = self.frame._pointer(params)
        # dblclick sets its own clickCount; the caller's is not a second one.
        pointer.pop("clicks", None)
        self._by_hand(params, lambda position, timeout, **over: self.frame.actions.dblclick(
            _HANDLE, **{**self._act_args(params), **pointer, "timeout": timeout, **over},
            position=position))
        return None

    def op_tap(self, params: Dict) -> Any:
        _refuse_tap(self.frame.page.context)

    def op_select_text(self, params: Dict) -> Any:
        self.frame.actions.select_text(_HANDLE, **self._act_args(params))
        return None

    def op_dispatch_event(self, params: Dict) -> Any:
        self.frame.actions.dispatch_event(
            _HANDLE, params["type"], self.frame._event_init(params),
            **self._act_args(params))
        return None

    def op_check(self, params: Dict) -> Any:
        self._by_hand(params, lambda position, timeout, **over: self.frame.actions.check(
            _HANDLE, **{**self._act_args(params), "timeout": timeout, **over}, position=position))
        return None

    def op_uncheck(self, params: Dict) -> Any:
        self._by_hand(params, lambda position, timeout, **over: self.frame.actions.uncheck(
            _HANDLE, **{**self._act_args(params), "timeout": timeout, **over}, position=position))
        return None

    def op_fill(self, params: Dict) -> Any:
        self.frame.actions.fill(_HANDLE, params["value"], **self._act_args(params))
        return None

    def op_type(self, params: Dict) -> Any:
        """One key per character, and it does NOT clear first.

        The same distinction the selector version carries: `fill` replaces,
        `type` appends. Swapping them is how a field meant to hold `bar` ends up
        holding `foobar`.
        """
        self.frame.actions.type_text(_HANDLE, params["text"],
                                     delay=_key_delay(params) or 0.0,
                                     **self._act_args(params))
        return None

    def op_press(self, params: Dict) -> Any:
        self.frame._waiting_after(params, lambda: self.frame.actions.press(
            _HANDLE, params["key"], dwell_ms=_key_delay(params),
            **self._act_args(params)))
        return None

    def op_focus(self, params: Dict) -> Any:
        self.frame.actions.focus(_HANDLE, **self._act_args(params))
        return None

    def op_select_option(self, params: Dict) -> Any:
        chosen = self.frame.actions.select_option(
            None, params.get("options") or [], elements=self.frame._option_nodes(params), **self._act_args(params))
        return {"values": chosen or []}

    def op_set_input_files(self, params: Dict) -> Any:
        """⛔ THE DOOR `FileChooser.set_files()` COMES THROUGH, and it was shut.

        A chooser already holds the input element, so the client never sends a
        selector: it asks this dispatcher for `setInputFiles`, and until now
        there was no such method here. The refusal was honest - the dispatcher
        said the operation is inside the perimeter and therefore a gap - but a
        gap it was, and the whole listening half of the file-chooser feature
        led to it.

        Same action as the Frame's, same helper reading the request: one
        upload, not two.
        """
        self.frame.actions.set_input_files(
            _HANDLE, _upload_paths(self.server, params, self.frame.page.context),
            **self._act_args(params))
        return None

#: The JavaScript MIME type essences of the MIME Sniffing standard (`nsContentUtils::IsJavascriptMIMEType`)
_JAVASCRIPT_MIME_TYPES = frozenset({
    "application/ecmascript", "application/javascript", "application/x-ecmascript", "application/x-javascript",
    "text/ecmascript", "text/javascript", "text/javascript1.0", "text/javascript1.1", "text/javascript1.2",
    "text/javascript1.3", "text/javascript1.4", "text/javascript1.5", "text/jscript", "text/livescript",
    "text/x-ecmascript", "text/x-javascript",
})


class FrameDispatcher(Dispatcher):
    TYPE = "Frame"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "drop": "refuses at once: no engine command exists for it",
        "registerSelectorEngine": "refuses at once: the engines are baked into the injected script",
        "setTestIdAttributeName": "refuses at once: no client sends it to a Frame",
    }

    IN_ENGINE_ORDER = frozenset({
        "goto", "setContent",
        "title", "content", "isVisible", "isHidden", "readAll", "frameElement", "resolveSelector", "evalOnSelector",
        "evalOnSelectorAll", "evaluateExpression", "evaluateExpressionHandle", "querySelector", "querySelectorAll",
        "queryCount", "waitForFunction", "getAttribute", "innerText", "innerHTML", "textContent", "inputValue",
        "isChecked", "isDisabled", "isEditable", "isEnabled", "expect", "ariaSnapshot", "waitForSelector",
        "waitForElementState", "focus", "blur", "selectText", "dispatchEvent", "selectOption", "fill", "check", "uncheck",
        "setInputFiles", "dragAndDrop", "addScriptTag", "addStyleTag", "click", "dblclick", "hover", "press", "type"
    })
    METHODS = {
        "goto": "op_goto",
        "querySelector": "op_query_selector",
        "click": "op_click",
        "fill": "op_fill",
        "title": "op_title",
        "content": "op_content",
        "textContent": "op_text_content",
        "innerText": "op_inner_text",
        "innerHTML": "op_inner_html",
        "inputValue": "op_input_value",
        "getAttribute": "op_get_attribute",
        "isVisible": "op_is_visible",
        "isHidden": "op_is_hidden",
        "isEnabled": "op_is_enabled",
        "isDisabled": "op_is_disabled",
        "isChecked": "op_is_checked",
        "isEditable": "op_is_editable",
        "hover": "op_hover",
        "dblclick": "op_dblclick",
        "check": "op_check",
        "uncheck": "op_uncheck",
        "focus": "op_focus",
        "blur": "op_blur",
        "selectText": "op_select_text",
        "press": "op_press",
        "type": "op_type",
        "evaluateExpression": "op_evaluate",
        "evaluateExpressionHandle": "op_evaluate_handle",
        "querySelectorAll": "op_query_selector_all",
        "queryCount": "op_query_count",
        "waitForSelector": "op_wait_for_selector",
        "waitForFunction": "op_wait_for_function",
        "waitForTimeout": "op_wait_for_timeout",
        "setContent": "op_set_content",
        "evalOnSelector": "op_eval_on_selector",
        "evalOnSelectorAll": "op_eval_on_selector_all",
        "readAll": "op_read_all",
        "selectOption": "op_select_option",
        "setInputFiles": "op_set_input_files",
        "tap": "op_tap",
        "dispatchEvent": "op_dispatch_event",
        "dragAndDrop": "op_drag_and_drop",
        "frameElement": "op_frame_element",
        "expect": "op_expect",
        "resolveSelector": "op_resolve_selector",
        "ariaSnapshot": "op_aria_snapshot",
        "drop": "op_drop",
        "registerSelectorEngine": "op_register_selector_engine",
        "waitForElementState": "op_wait_for_element_state",
        "setTestIdAttributeName": "op_set_test_id",
        "addScriptTag": "op_add_script_tag",
        "addStyleTag": "op_add_style_tag",
    }

    #: ⛔ A FRAME THAT LEFT THE PAGE STAYS HERE, and answers every call with Playwright's own error. The driver never
    #: disposes a Frame when it detaches (it disposes the Page, the contexts, the handles; the frames go with the page,
    #: or are collected when their bucket is full): a call on a detached frame reaches its dispatcher and is refused
    #: "Frame was detached". Disposing it on detach, as this class did, made the same call a call on a guid that no
    #: longer exists, and the client read it as `Target page, context or browser has been closed`: the page is not
    #: closed, and a script that handles "detached" (an iframe a framework removed) never saw it.
    detached = False

    def emit(self, method: str, params: Optional[Dict] = None) -> None:
        if method in ("navigated", "loadstate") and params:
            page = self.page
            if getattr(page, "_said_after_birth", None) is not None:
                with page._announce_lock:
                    # What a popup's main frame does after the document it was born with waits for `page` (`_leave_birth`).
                    if page._said_after_birth is not None and not page._announced and self is page.frame:
                        page._keep_after_birth(method, params)
                        return
        if method == "loadstate" and params:
            # ⛔ A LOAD STATE IS TOLD ONCE. The hand-over reconciles the frame with the lifecycle and the page's own listener then hears the
            # same `DOMContentLoaded`/`load`: whichever comes second finds the state already told and says nothing (a `page.on("load")`
            # that fired twice). A commit removes the states first, so the next document's are told again.
            state = params.get("add")
            if state in ("domcontentloaded", "load"):
                page = self.page
                with page._announce_lock:
                    if not page._announced:
                        # ⛔ KEPT FOR THE REPLAY EVEN WHEN THE CLIENT KNOWS IT ALREADY (from the snapshot of the initializer, or from
                        # the reconciliation): the replay after the announcement is what makes `page.on("load")` run for a popup that
                        # loaded before the client heard of it, once per frame and state.
                        if not any(f is self and p.get("add") == state for f, p in page._said_before_announcement):
                            page._said_before_announcement.append((self, dict(params)))
                        # ⛔ A POPUP HEARS NOTHING BEFORE THE `page` EVENT: the replay says it. The client runs
                        # `context.on("pageload")` for every `load` it is told, so one said here and again by the replay ran it twice.
                        if page._popup:
                            return
                    # ⛔ ASKED UNDER THE LOCK. The hand-over says a state from the adoption thread while the page's listener says it
                    # from the reader thread: asked outside, both found it untold and the client was told twice.
                    if state not in self.told_states:
                        self._track_states(params)
                        super().emit(method, params)
                return
            if state and not params.get("remove") and state in self.told_states:
                return
            self._track_states(params)
        super().emit(method, params)

    def _track_states(self, params: Dict) -> None:
        if params.get("add"):
            self.told_states.add(params["add"])
        if params.get("remove"):
            self.told_states.discard(params["remove"])

    def detach(self) -> None:
        """The frame left the page: it stays and refuses, and its handles stay too, to answer as their method does
        (`ElementHandleDispatcher.call`). They go when the client releases them, the collector takes them or the page closes."""
        self.detached = True

    def call(self, method: str, params: Dict) -> Any:
        if self.detached:
            if method == "title":
                return {"value": ""}        # stock asks a frame that is gone and answers ""
            raise ProtocolException(_FRAME_WENT)
        return super().call(method, params)

    def gc_bucket(self) -> str:
        """Playwright counts the main frame and the others apart (`frameDispatcher.ts`)."""
        return "MainFrame" if getattr(self, "parent_frame", None) is None else "Frame"

    def of_page(self) -> Any:
        return self.page

    def __init__(self, server, page: "PageDispatcher", frame_id: str,
                 url: str = "about:blank", name: str = "",
                 load_states: Optional[List[str]] = None,
                 parent_frame: Optional["FrameDispatcher"] = None,
                 told_commit: Any = None) -> None:
        self.page = page
        self.frame_id = frame_id
        #: Which commit of the lifecycle the client was last told (its place in the engine's stream): two documents at the same address
        #: and with the same name differ only by this (`PageDispatcher._reconcile_frame`).
        self.told_commit = told_commit
        self.parent_frame = parent_frame
        #: ⛔ Kept here because the INITIALIZER is a snapshot: the client reads
        #: the url from it once, at creation, and afterwards only from
        #: `navigated` events. A frame created before it navigates keeps an
        #: empty url forever unless something updates this.
        self.url = url
        #: The load states the client has been told this frame has (the initializer's, then each `loadstate`): what the hand-over of the
        #: page from its buffer to its dispatcher compares the lifecycle's states with (`PageDispatcher._reconcile_frame`).
        self.told_states = set(load_states or ["commit"])
        #: Same reason, and both navigation events report it: a same-document
        #: navigation carries no name, so it has to repeat the one the frame
        #: already has rather than blank it.
        self.name = name
        super().__init__(server, page if parent_frame else page.context,
                         {"url": url, "name": name,
                          "parentFrame": parent_frame.channel if parent_frame else None,
                          "loadStates": load_states or ["commit"]})

    # ── the engines, which belong to the page ───────────────────────────────
    #
    # ⛔ PROPERTIES, AND THE POINT IS HOW MANY PLACES KNOW. A frame does its
    # work through three engines it does not own - the actionability loop, the
    # injected script and the lifecycle - and each one used to be reached by
    # climbing: `self.page.actions`, thirty-eight times across this class.
    # Thirty-eight places knew that the actions engine lives on the page. Now
    # one does, and thirty-eight read as what they mean.
    @property
    def actions(self) -> "Actions":
        return self.page.actions

    @property
    def injected(self) -> "InjectedScript":
        return self.page.injected

    @property
    def lifecycle(self) -> "Lifecycle":
        return self.page.lifecycle


    # ── navigation ──────────────────────────────────────────────────────────
    def _navigation_url(self, url: str) -> str:
        """The address `goto` navigates to: `url` resolved against the
        context's `baseURL`, as Playwright's server does in `goto`
        (`new URL(given, base).toString()`, and the given text as it is when
        that throws). Until [B342] `baseURL` was read nowhere in this server,
        so `goto("/empty.html")` with a base failed with "Invalid url".

        ⛔ RESOLVED BY THE ENGINE'S OWN URL PARSER, in the utility world, not
        with `urllib.parse.urljoin`: the URL standard and Python's RFC 3986
        join disagree at the edges (dot segments, special schemes,
        percent-encoding, hosts), and the address resolved here is the one the
        engine then navigates to, so one parser does both. It costs one
        evaluation, and only when the context has a base."""
        base = self.page.context.options.get("baseURL")
        if base:
            url = self.injected.call(
                self.frame_id,
                "(injected, given, base) => { try { return new URL(given, base).toString(); }"
                " catch (e) { return given; } }",
                url, base)
        # `helper.completeUserURL`, after the base: these two typed without a scheme are http addresses (the engine would read "localhost" as one).
        if url.startswith(("localhost", "127.0.0.1")):
            url = "http://" + url
        return url

    def op_goto(self, params: Dict) -> Any:
        url = self._navigation_url(params["url"])
        with keeping_the_place() as decided:
            result = self.lifecycle.goto(
                url, frame_id=self.frame_id,
                until=params.get("waitUntil") or "load",
                timeout=self._timeout(params), referer=params.get("referer"), decided=decided)
        # Navigation events come from the engine, not a snapshot taken when
        # goto's lifecycle wait finished: another navigation may follow it.
        # ⛔ `goto` answers with a Response CHANNEL or null, never with a URL.
        # `_frame.py` calls `from_nullable_channel` on it.
        #
        # ⛔ AND IT WAS HARDCODED TO null UNTIL 2026-09-08, WHICH WAS THE WHOLE
        # OF [B200]: the network layer was already right - the events, the
        # statuses and `expect_response` all worked - and only the RETURN VALUE
        # was missing, so nothing in this project saw it for a month because
        # nothing in this project reads what `goto` answers. Crawlee does, and
        # treats a None as a failed load, so every request it made failed.
        return {"response": self.page.navigation_response(
            result["navigationId"])}

    # ── reading ─────────────────────────────────────────────────────────────
    def op_title(self, params: Dict) -> Any:
        return {"value": self.injected.title(self.frame_id)}

    def op_content(self, params: Dict) -> Any:
        return {"value": self.injected.content(self.frame_id)}

    def op_query_selector(self, params: Dict) -> Any:
        return self._query_selector(params)

    def _query_selector(self, params: Dict, root: Optional[str] = None) -> Any:
        """`querySelector`, of the frame (`root` None: the document) or of an
        element handle (`root`: its objectId, so the match is looked for
        inside it, as stock's `FrameSelectors.query` with `scope`)."""
        frame_id, selector = self._enter(params["selector"], root)
        object_id = self._first(frame_id, selector, self._scope(frame_id, root),
                                self._act_opts(params)["strict"])
        if not object_id:
            return {"element": None}
        handle = ElementHandleDispatcher(
            self.server, self.page.frame_for(frame_id), object_id)
        return {"element": handle.channel}

    def _enter(self, selector: str, root: Optional[str]):
        """`enter_frames`, with `root` the element the selector is looked for
        in (None: the document, and the call is the one a frame has always made)."""
        if root is None:
            return self.enter_frames(selector)
        return self.enter_frames(selector, root=root)

    def _scope(self, frame_id: str, root: Optional[str]) -> Optional[str]:
        """The root a selector's last chunk runs in: the element when the
        selector stayed in the element's frame, none once it entered another
        (stock's `resolveFrameForSelector`: `if (frame !== this.frame) scope =
        undefined`)."""
        return root if frame_id == self.frame_id else None

    def _first(self, frame_id: str, selector: str, root: Optional[str] = None,
               strict: bool = False) -> Optional[str]:
        """The objectId of the first match of `selector` in `frame_id`'s world
        (a node the caller must dispose), inside `root` when there is one and
        in the document when there is not. THE ONE PLACE a selector is
        resolved with an element as root."""
        if root is None:
            return self.injected.query_selector(frame_id, selector, strict=strict)
        return self.injected.call(frame_id, _QUERY_IN, {"objectId": root},
                                  selector, strict, by_value=False)

    def _all(self, frame_id: str, selector: str,
             root: Optional[str] = None) -> List[str]:
        """Every match of `selector`, as objectIds the caller must dispose;
        inside `root` when there is one. The list that held them is released
        here."""
        if root is None:
            return self.injected.query_selector_all(frame_id, selector)
        # ⛔ THE WORLD IS READ BEFORE THE QUESTION: the list belongs to it, and one born while the reply was on its way has never
        # seen the list.
        context = self.injected.context_id(frame_id, timeout=None)
        found = self.injected.call(frame_id, _QUERY_ALL_IN, {"objectId": root},
                                   selector, by_value=False)
        try:
            # ⛔ THE ARRAY IS READ ONCE, whatever its length: the core's own
            # `query_selector_all` asks for the length and then for each place
            # (N + 2 commands for N matches), and `properties` is the engine's
            # `Runtime.getObjectProperties`, which lists the places of the array
            # with the object of each node. The places are named "0", "1", ...
            # and are put in numeric order here, so "10" never comes before "2".
            places = self.injected.properties(context, found)
            indexed = sorted((int(place["name"]), place["value"].get("objectId"))
                             for place in places if place["name"].isdigit())
            return [object_id for _, object_id in indexed if object_id]
        finally:
            self.injected.dispose(frame_id, found)

    def _read(self, params: Dict, what: str, *args) -> Any:
        """A read of the element `params["selector"]` names, as Playwright's
        `_callOnElementOnceMatches` makes it: wait, within the caller's
        timeout, for an element to match, and read it.

        ⛔ UNTIL 0.34.1 IT DID NOT WAIT, AND IT READ THROUGH A HANDLE. It
        resolved once and failed with "no element matches" at once, where
        Playwright waits: `inner_text` on an element added 700 ms later failed
        immediately. And it was two commands, find then read, with a
        navigation able to fall between them: right after `goto` on a page
        that replaces itself the read was refused with the engine's raw
        `Failed to find execution context`, 5 times in 5 (2026-10-12,
        invisible_dots and here). `read_match` finds and reads in ONE command
        of values, which the core makes again in the frame's current world if
        the one it was aimed at has gone; this loop only waits for a match.
        """
        frame_id, selector = self.enter_frames(params["selector"])
        strict = self._act_opts(params)["strict"]
        deadline = Deadline(self._timeout(params))

        def expired() -> TimeoutError:
            return TimeoutError(
                "Timeout %dms exceeded waiting for %r to match an element"
                % (round(deadline.seconds * 1000), selector))

        while True:
            try:
                found, value = self.injected.read_match(
                    frame_id, selector, what, *args, strict=strict,
                    timeout=deadline.left())
            except juggler.ReplyTimeout as exc:
                # The probe's bound is what was left of the caller's time, so
                # its running out IS the caller's time running out: this
                # read's timeout, not the probe's. Not asked of the clock
                # again: on Windows a wait can end before it says so. With no
                # limit the probe had no bound, and this is something else.
                if deadline.seconds is not None:
                    raise expired() from exc
                raise
            if found:
                return {"value": value}
            if deadline.passed():
                raise expired()
            waiting.about_to_wait(False)
            time.sleep(deadline.slice(0.05))

    def op_text_content(self, params: Dict) -> Any:
        return self._read(params, "textContent")

    def op_inner_text(self, params: Dict) -> Any:
        return self._read(params, "innerText")

    def op_inner_html(self, params: Dict) -> Any:
        return self._read(params, "innerHTML")

    def op_input_value(self, params: Dict) -> Any:
        return self._read(params, "inputValue")

    def op_get_attribute(self, params: Dict) -> Any:
        return self._read(params, "attribute", params["name"])

    def _visibility(self, params: Dict, state: str) -> Any:
        """`is_visible` / `is_hidden` answer NOW, as in Playwright: they do not
        wait, and an element that is not there is not visible, and is hidden.
        Until 0.34.1 a missing element raised "no element matches"."""
        frame_id, selector = self.enter_frames(params["selector"])
        found, value = self.injected.read_match(
            frame_id, selector, "state", state,
            strict=self._act_opts(params)["strict"])
        return {"value": value if found else state == "hidden"}

    def op_is_visible(self, params: Dict) -> Any:
        return self._visibility(params, "visible")

    def op_is_hidden(self, params: Dict) -> Any:
        return self._visibility(params, "hidden")

    def op_is_enabled(self, params: Dict) -> Any:
        return self._read(params, "state", "enabled")

    def op_is_disabled(self, params: Dict) -> Any:
        return self._read(params, "state", "disabled")

    def op_is_checked(self, params: Dict) -> Any:
        return self._read(params, "state", "checked")

    def op_is_editable(self, params: Dict) -> Any:
        return self._read(params, "state", "editable")

    def op_evaluate(self, params: Dict) -> Any:
        """⛔ THE CALLER'S WORLD, not the utility one, and the distinction is
        the semantics of the API rather than a preference.

        `page.evaluate()` is the user's code, and it must see what the page
        added: its globals, its functions, the expandos a framework puts on
        nodes. The utility world sees the same DOM through a plain Xray, so
        those are exactly what it does NOT see. The caller's world (invisible-
        core's `evaluate_in_caller`, [B322]) sees them, and resolves every
        name the standard defines to the native definition: a site that
        wrapped `querySelector` to count its callers does not see this code's
        calls. Until firefox-49 this ran in the page's own realm, and a
        Cloudflare challenge refused the clearance of a session whose evaluate
        had looked up its token field.

        The first draft ran it in utility and it was caught by the opposite
        assertion to the one you would expect: a test checking that the PAGE
        cannot see a closed shadow root found that it could - because the code
        asking was not running as the page at all.

        Everything else in this file stays in utility on purpose. The
        caller's code leaves it, because the caller asked for the page's
        additions.
        """
        # ⛔ `repeatable` comes only from the fork's `evaluate_read`, a read
        # its caller declares free of effects: made again on the page that
        # replaced the one it went to. Everything else is the caller's code,
        # sent once ([B285]).
        if params.get("repeatable") is True:
            def attempt(deadline=None):
                return _remote_value(_run_callers_code(
                    self.injected, self.frame_id, params, by_value=True,
                    objects=_object_lookup(self)))
            return {"value": _serialize(self.injected.in_current_world(
                attempt, timeout=30.0))}
        return run_blocking(self._evaluate(params))

    def _evaluate(self, params: Dict):
        return {"value": _serialize(_remote_value((yield from _callers_code(
            self.injected, self.frame_id, params, by_value=True,
            objects=_object_lookup(self)))))}

    # ── acting ──────────────────────────────────────────────────────────────
    # ⛔ frame-crossing selectors
    ENTER_FRAME = " >> internal:control=enter-frame >> "

    def enter_frames(self, selector: str, root: Optional[str] = None):
        """`(frame_id, tail)` for a selector that crosses into an iframe.

        The error for an owner that matches nothing carries `owner_missing`:
        `expect` waits for that frame, as stock's `resolveFrameForSelector`
        answers null there.

        `root` is the element an element handle looks inside: the owner of the
        FIRST frame is looked for in it, and nothing after (stock's
        `scope: i === 0 ? scope : undefined`).

        ⛔ THE HOP IS SERVER-SIDE, and that is not an implementation detail:
        the injected script lives in ONE document and cannot reach inside an
        iframe's - that is the same-origin boundary, not a missing feature. So
        `#outer >> internal:control=enter-frame >> #inner` is resolved here by
        finding `#outer`, asking the engine which frame it CONTAINS, and
        starting again in that frame.

        ⛔ AND IT RECURSES, because frames nest. Handling one level looks
        right on every page that has a single iframe and is wrong on the ones
        that matter - the geometry test in this suite uses two.

        The judge found this as three failures out of seven: they were the only
        ones left after child frames started being announced, and they are all
        the same missing hop.
        """
        frame, asked = self, selector
        while True:
            head, _, tail = selector.partition(self.ENTER_FRAME)
            ref = _ARIA_FRAME_REF.match(head)
            if ref:
                # As stock's `_jumpToAriaRefFrameIfNeeded`: a ref of a child frame is looked for there, whoever asks.
                holder = frame.page.frame_with_seq(int(ref.group(1)))
                if holder is None:
                    raise ProtocolException('Invalid frame in aria-ref selector "%s"' % asked)
                if holder != frame.frame_id:
                    frame, root = frame.page.frame_for(holder), None
            if not tail:
                return frame.frame_id, head
            owner = frame._first(frame.frame_id, head, root)
            root = None
            if not owner:
                error = ProtocolException(
                    "the frame owner %r matched nothing, so there is nothing "
                    "to enter" % head)
                error.owner_missing = True
                raise error
            try:
                described = frame.page.send(
                    "Page.describeNode",
                    {"frameId": frame.frame_id, "objectId": owner}) or {}
            finally:
                frame.page.injected.dispose(frame.frame_id, owner)
            inner = described.get("contentFrameId")
            if not inner:
                raise ProtocolException(
                    "%r is not a frame owner: it has no content frame to "
                    "enter" % head)
            frame = frame.page.frame_for(inner)
            selector = tail

    def _timeout(self, params: Dict) -> Optional[float]:
        return _caller_timeout(params)

    @staticmethod
    def _pointer(params: Dict) -> Dict:
        """`button`, `modifiers`, `clickCount`, `delay` and `steps`, read in ONE place.

        ⛔ THEY WERE NEVER READ AT ALL, and the operations looked complete
        because the click happened. `page.click(button="right")` produced a
        LEFT click - no `contextmenu` event, no error - and
        `modifiers=["Shift"]` produced a click whose `event.shiftKey` was
        false. Both are documented options of the API this package promises to
        answer, and both were dropped between the wire and the engine.

        ⛔ AND THE FIELD-COVERAGE GATE COULD NOT SEE IT, which is worth
        writing down rather than hiding: that gate compares what a CAPTURED
        session sent against what the code reads, and the captured session
        clicks once, with the left button and no modifier. A field nobody
        exercised is a field it cannot report. It was the e2e - the slowest and
        least clever instrument here - that caught this.

        `modifiers` are names of keys and go to the core as they are: it presses
        them around the action (`Keyboard.modifiers_held`) and reads the mask of
        the mouse events from the keyboard. Absent stays None, which touches no
        key; an empty list is the caller's word that none is down for the action.
        """
        return {
            "button": _button(params.get("button")),
            "modifiers": params.get("modifiers"),
            "clicks": int(params.get("clickCount") or 1),
            # ⛔ The wait between `mousedown` and `mouseup`, in milliseconds,
            # which is what Playwright documents `delay` to be for a click. It
            # was dropped here with the other three, so a press had no duration
            # at all and the caller had no way to give it one. It reads as an
            # override of the session's hand, not as the only rhythm available.
            "delay_ms": params.get("delay"),
            "steps": params.get("steps"),
        }

    def _act_opts(self, params: Dict) -> Dict:
        """Every per-action option the wire carries, read in ONE place.

        ⛔ ONE PLACE KNOWS THE NAMES OF THESE PARAMETERS, and that is the point
        of a helper this small. `trial` reaches seven operations, and seven
        copies of `params.get("trial")` is how the eighth gets written without
        one - which is exactly how it came to be accepted on 31 public
        signatures and read by nobody, so `click(trial=True)` clicked.

        ⛔ AND THAT SHAPE IS WHY THIS READS THREE OPTIONS RATHER THAN ONE.
        The helper used to answer only `trial`, so `strict` and `force` had to
        be wired option by option, action by action - and they never were: both
        were accepted by the public API and read by nobody. `strict` is the
        expensive one. Every Locator method sends `strict=True` (28 call sites
        in `_locator.py`), so `page.locator("button").click()` on a page with
        two buttons clicked the FIRST one instead of refusing - the automation
        acting on an element nobody chose, with nothing said. Reading them
        together means the ninth action cannot be written with one and without
        the others.

        What they MEAN lives in `Actions._retry`, the only thing that knows
        what actionable is. This just carries them across the wire.
        """
        strict = params.get("strict")
        if strict is None:      # a call that says nothing takes the context's `strict_selectors`, as in Playwright's `FrameSelectors`
            strict = self.page.context.options.get("strictSelectors")
        return {"trial": bool(params.get("trial")),
                "strict": bool(strict),
                "force": bool(params.get("force"))}

    def _position(self, params: Dict):
        """The caller's offset inside the element, or None.

        ⛔ ONE PLACE READS IT. Six pointer operations take it, and six copies
        of `params.get("position")` is exactly the shape that lets the seventh
        be written without it - which is how this option came to be dropped by
        all of them at once.
        """
        position = params.get("position")
        if isinstance(position, dict) and "x" in position and "y" in position:
            return position
        return None

    def _waiting_after(self, params: Dict, act: Callable[[], Any]) -> Any:
        """Run `act`, then wait for the navigations it set off, unless the
        caller passed `noWaitAfter`: Playwright's `waitForSignalsCreatedBy`,
        which its click and press run (dblclick, tap, hover and check do not).
        The page's main frame is the one waited on, as there.

        ⛔ WITHOUT IT A FORM SUBMITTED BY A CLICK WAS NOT THERE WHEN THE CLICK
        RETURNED. From Firefox 157 the submission is a planned navigation that
        starts after the click (the retail's dom.forms.submit_async_navigation):
        `page.click("input[type=submit]")` came back 7 ms before the POST was
        announced, so the requests read right after it were none, where 151 and
        Microsoft's client both had it (Playwright's own suite,
        test_should_parse_the_data_if_content_type_is_form_urlencoded, failed
        3/3). The engine reports the plan as Page.linkClicked, and
        `Lifecycle.wait_for_action_signals` waits it out.
        """
        if params.get("noWaitAfter"):
            return act()
        lifecycle, main = self.page.lifecycle, self.page.main_frame_id
        since = lifecycle.mark(main)
        deadline = Deadline(self._timeout(params))
        result = act()
        lifecycle.wait_for_action_signals(main, since, deadline.left(floor=0.05))
        after = lifecycle.mark(main)
        if (after.navigation, after.same_document) != (since.navigation, since.same_document):
            # ⛔ THE REPLY LEAVES AFTER THE NAVIGATION IT WAITED FOR, as Playwright's does. Its place is taken as the engine answers
            # the last command of the gesture, which can be before the commit, and `navigated` is then held behind it. A wait that
            # sleeps gives the place up; one that found the navigation already read returned without sleeping, the reply left
            # first, and `page.url` right after the click still named the address the page had left (2026-12-27).
            leave_the_place()
        return result

    def _hand_walked(self) -> bool:
        """Whether the hand of the session has moved the pointer in the action it is running; False with no hand."""
        hand = self.page.pointer
        return bool(hand is not None and hand.active and hand.walked)

    def _by_hand(self, params: Dict, frame_id: str, selector: str,
                 run: Callable[[Any, Any], Any], *, element: Optional[str] = None) -> Any:
        """Run a pointer action with the hand of the session in front of it.

        ⛔ THE WALK ONTO THE ELEMENT IS DRAWN HERE, once, for every client: it
        used to be the in-process client's, so a client that was not ours sent
        one `Frame.click` and the page saw one `mousemove` (`pointer.py`).
        `run(position, timeout)` is the plain action; with no hand (humanising
        off, the engine's own expansion) it is all that happens, with the
        caller's own arguments.

        ⛔ ONE WALK FOR EVERY DOOR. An ElementHandle's pointer actions come through
        here too, with `element` the object id of the node they name: the hand then
        aims at THAT node (`selector` is not looked up) and leaves it undisposed.

        ⛔ THE KEYS OF `modifiers=` GO DOWN BEFORE THE WALK: a user holds Control
        and then moves, and the walk of the hand is outside the action of the core.
        So the action's loop is run first as a trial with no key (the element is
        waited for, scrolled to and looked at, as Playwright does before it presses
        them), then the keys are held around the walk and the action.
        """
        hand = self.page.pointer
        if hand is None or not hand.active:
            return run(self._position(params), self._timeout(params))
        if (params.get("steps") or 1) > 1:
            # `steps` is the caller's own path, as for `mouse.move` (`op_mouse_move`): the hand does not walk it.
            return hand.without_walking(self._position(params), self._timeout(params), run,
                                        trial=self._act_opts(params)["trial"])
        trial = self._act_opts(params)["trial"]
        position, timeout = self._position(params), self._timeout(params)
        names = params.get("modifiers")
        if names is None or trial:
            return hand.act(frame_id, selector, position, timeout, run, trial=trial, element=element)
        deadline = Deadline(timeout)
        with hand._by_wheel():
            run(position, timeout, trial=True, modifiers=None)

        def held(position, timeout, **over):
            return run(position, timeout, **over, modifiers=None)

        with self.actions.keyboard.modifiers_held(names):
            return hand.act(frame_id, selector, position, deadline.left(floor=0.05), held, trial=False,
                            element=element)

    def op_click(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self._waiting_after(params, lambda: self._by_hand(
            params, frame_id, selector,
            lambda position, timeout, **over: self.actions.click(
                selector, timeout=timeout, frame_id=frame_id,
                **{**self._act_opts(params), **self._pointer(params), **over}, position=position)))
        return None

    def op_dblclick(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        pointer = self._pointer(params)
        # dblclick sets its own clickCount; the caller's is not a second one.
        pointer.pop("clicks", None)
        self._by_hand(params, frame_id, selector,
                      lambda position, timeout, **over: self.actions.dblclick(
                          selector, timeout=timeout, frame_id=frame_id,
                          **{**self._act_opts(params), **pointer, **over}, position=position))
        return None

    def op_hover(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self._by_hand(params, frame_id, selector,
                      lambda position, timeout, **over: self.actions.hover(
                          selector, timeout=timeout, frame_id=frame_id,
                          **{**self._act_opts(params), "modifiers": params.get("modifiers"), **over},
                          position=position, walked=self._hand_walked()))
        return None

    def op_fill(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.fill(selector, params["value"],
                               timeout=self._timeout(params), frame_id=frame_id,
                               **self._act_opts(params))
        return None

    def op_check(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self._by_hand(params, frame_id, selector,
                      lambda position, timeout, **over: self.actions.check(
                          selector, timeout=timeout, frame_id=frame_id,
                          **{**self._act_opts(params), **over}, position=position))
        return None

    def op_uncheck(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self._by_hand(params, frame_id, selector,
                      lambda position, timeout, **over: self.actions.uncheck(
                          selector, timeout=timeout, frame_id=frame_id,
                          **{**self._act_opts(params), **over}, position=position))
        return None

    def op_focus(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.focus(selector,
                                timeout=self._timeout(params), frame_id=frame_id,
                                **self._act_opts(params))
        return None

    def op_blur(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.blur(selector,
                               timeout=self._timeout(params), frame_id=frame_id,
                               **self._act_opts(params))
        return None

    def op_select_text(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.select_text(selector,
                                      timeout=self._timeout(params), frame_id=frame_id,
                                      **self._act_opts(params))
        return None

    def op_press(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self._waiting_after(params, lambda: self.actions.press(
            selector, params["key"], timeout=self._timeout(params),
            frame_id=frame_id, dwell_ms=_key_delay(params),
            **self._act_opts(params)))
        return None

    def op_type(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.type_text(selector, params["text"],
                                    timeout=self._timeout(params), frame_id=frame_id,
                                    delay=_key_delay(params) or 0.0,
                                    **self._act_opts(params))
        return None

    def op_select_option(self, params: Dict) -> Any:
        # ⛔ A bare string never reaches the option filter: it starts from
        # `matches = true` and narrows only on valueOrLabel / value / label /
        # index, so a plain string matches everything and picks the FIRST
        # option. Measured: ["b"] answered ['a'].
        frame_id, selector = self.enter_frames(params["selector"])
        chosen = self.actions.select_option(
            selector, params.get("options") or [], elements=self._option_nodes(params), frame_id=frame_id,
            timeout=self._timeout(params), **self._act_opts(params))
        return {"values": chosen or []}

    def _option_nodes(self, params: Dict) -> list:
        """The objectIds `select_option(element=)` names: each a handle of this frame, its node in the utility world (`_handle_of`)."""
        nodes = []
        for index, channel in enumerate(params.get("elements") or ()):
            guid = channel.get("guid") if isinstance(channel, dict) else None
            handle = self.server._objects.get(guid)
            if not isinstance(handle, ElementHandleDispatcher):
                raise ProtocolException("elements[%d]: no object with guid %s" % (index, guid))
            if handle.frame is not self:
                # the sentence of the stock server: the node lives in another document
                raise ProtocolException("JSHandles can be evaluated only in the context they were created!")
            nodes.append(handle.object_id)
        return nodes

    def op_set_input_files(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.set_input_files(selector,
                                     _upload_paths(self.server, params, self.page.context),
                                     timeout=self._timeout(params),
                                     frame_id=frame_id,
                                     **self._act_opts(params))
        return None

    def op_tap(self, params: Dict) -> Any:
        # Stock's `Frame.tap` opens with this refusal (the handle's `tap` has none): without touch the page has no `ontouchstart` to hear it, so a tap that went on would answer success and do nothing.
        if not self.page.context.options.get("hasTouch"):
            raise ProtocolException(
                "The page does not support tap. Use hasTouch context option to enable touch support.")
        _refuse_tap(self.page.context)

    def op_dispatch_event(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.dispatch_event(
            selector, params["type"], self._event_init(params),
            timeout=self._timeout(params), frame_id=frame_id,
            **self._act_opts(params))
        return None

    @staticmethod
    def _event_init(params: Dict) -> Dict:
        """The `eventInit` of a `dispatchEvent`, as the plain dictionary the
        core builds the event from. THE ONE PLACE it is read, for a frame's
        selector and for an element handle.

        ⛔ THE ARGUMENT ARRIVES IN PLAYWRIGHT'S SERIALISED ENVELOPE, not as a
        plain value: `{"value": {...}, "handles": []}`. Passing it through is
        rejected by Juggler's closed-world schema with `Found property
        "<root>.args[3].handles" - [] which is not described in this scheme`,
        and the message names a field the caller never wrote. Nothing to do
        with frames: it failed on the main frame too, and only an iframe test
        happened to exercise it.

        ⛔ A HANDLE IN THE INIT IS REFUSED, NOT SENT AS null: the event is built
        in the utility world by the core, where the handle's object does not
        exist (stock takes it to the page's own world)."""
        refuse_handles(params.get("eventInit"), "dispatch_event's eventInit",
                       "the utility world, through the core")
        return _deserialize(params.get("eventInit")) or {}

    def op_drag_and_drop(self, params: Dict) -> Any:
        # ⛔ BOTH ENDS LAND WHERE A HAND WOULD, unless the caller named the point: the exact centre of an element is the
        # same pixel in every install. The walk is the action's own, so only the two points are chosen here, and the core
        # asks for each one once that element is actionable and in view, as the click does (never on a trial).
        opts, hand, ends = self._act_opts(params), self.page.pointer, {}
        for end in ("source", "target"):
            position = self._position({"position": params.get(end + "Position")})
            if position is None and hand is not None and hand.active:
                position = hand.landing_offset
            ends[end + "_position"] = position
        # Until the button goes down it is a click's road: a source out of view is brought in with the wheel.
        with hand._by_wheel() if hand is not None and hand.active else contextlib.nullcontext():
            self.actions.drag_and_drop(params["source"], params["target"],
                                       timeout=self._timeout(params), steps=params.get("steps"),
                                       frame_id=self.frame_id, **ends, **opts)
        return None

    def _policy_limits_scripts_or_styles(self) -> bool:
        """Whether the frame's document has an enforced policy that limits scripts or styles.

        `set_content` writes with the page's own principal, so such a policy would block what was written and the
        promise of `bypass_csp` would be kept by half. The engine answers the policy as `document.cspJSON`, which only
        chrome code can read."""
        answer = self.page.send("Page.getContentSecurityPolicy", {"frameId": self.frame_id}) or {}
        policies = json.loads(answer.get("policy") or "{}").get("csp-policies", [])
        limits = ("default-src", "script-src", "script-src-elem", "script-src-attr",
                  "style-src", "style-src-elem", "style-src-attr")
        return any(not policy.get("report-only") and any(name in policy for name in limits) for policy in policies)

    def op_set_content(self, params: Dict) -> Any:
        """⛔ Goes through `document.open/write/close` in the CALLER'S world.

        The utility world has an EXTENDED principal, and Gecko requires
        `document.open()` to run under a principal EQUAL to the document's, so
        from there it answers `The operation is insecure` every single time -
        the same defect the fork already fixed inside the driver. The caller's
        world has the page's principal.

        ⛔ THE NEW DOCUMENT IS ANNOUNCED BY A MARKER (F229). `document.open()`
        starts it without a navigation and with no event, so the lifecycle
        would keep the states of the OLD document and a wait on them would
        answer before the new one has loaded anything. As Playwright's server
        does, the script logs a marker between `open()` and `write()`: the
        engine sends it before any event of the new document, the page's own
        listener (`_on_juggler_event`) starts the lifecycle of the frame over
        on it, and nobody else hears it.
        """
        state = params.get("waitUntil") or "load"
        deadline = Deadline(self._timeout(params))
        if self.page.context.options.get("bypassCSP") and self._policy_limits_scripts_or_styles():
            _refuse_parameter("set_content", "bypass_csp")
        marker = SET_CONTENT_MARKER + secrets.token_hex(16)
        opened = threading.Event()
        script = ("(() => { document.open(); console.debug(%s); document.write(%s); document.close(); })()"
                  % (_js_string(marker), _js_string(params["html"])))
        self.page._set_content_markers[marker] = (self.frame_id, opened)
        try:
            with keeping_the_place() as decided:
                # The wait is made before the script is written and its command's reply arms it: from there the reader decides it, and a
                # state the frame already had counts only once the marker has started the frame over (`ready`).
                with self.lifecycle.state_wait(self.frame_id, state, timeout=None, deadline=deadline,
                                               decided=decided, ready=opened.is_set) as wait:
                    try:
                        self.injected.evaluate_in_caller(
                            self.frame_id, script, by_value=True, timeout=deadline.left(),
                            on_done=wait.arm if decided is not None else None)
                    except ContextDestroyed:
                        # The written document navigated away, after its marker.
                        if not opened.is_set():
                            raise
                    except juggler.ReplyTimeout:
                        raise _content_not_set(state, deadline.seconds)
                    while not opened.is_set():
                        if deadline.passed():
                            raise _content_not_set(state, deadline.seconds)
                        self.page.wait_while_open(deadline.slice(0.05))
                    wait.look()
                    wait.result()
        finally:
            self.page._set_content_markers.pop(marker, None)
        return None

    def op_wait_for_timeout(self, params: Dict) -> Any:
        # `waitTimeout`, not `timeout`, because that is what the client sends.
        # Playwright's protocol.yml declares this one parameter under its own
        # name precisely BECAUSE `timeout` is reserved on this channel: every
        # other call carries a per-call action timeout under that key, and
        # `_connection.py` rewrites it on the way out.
        #
        # Reading the wrong key made this a no-op that reported success. A
        # request for 2000ms returned in 1ms, in both the sync and the async
        # API, and in every caller of either, for as long as this server has
        # existed. Nothing failed, so nothing showed.
        #
        # ⛔ THE CLIENT IS NOT THE PLACE TO FIX THIS. `_pw/_impl/_frame.py` is
        # vendored upstream Playwright and its line is correct; patching it
        # there would leave this defect in the code this project owns, and the
        # next re-vendor would silently undo the repair.
        self.page.wait_while_open((params.get("waitTimeout") or 0) / 1000.0)
        return None

    def op_wait_for_load_state(self, params: Dict) -> Any:
        self.lifecycle.wait_for_state(
            self.frame_id, params.get("state") or "load",
            timeout=self._timeout(params))
        return None

    def op_wait_for_selector(self, params: Dict, root: Optional[str] = None) -> Any:
        """`waitForSelector` of the frame (`root` None) or of an element handle (`root`: its objectId, so the wait looks inside it)."""
        frame_id, selector = self._enter(params["selector"], root)
        state = params.get("state") or "visible"
        scope = self._scope(frame_id, root)
        object_id = self.actions.wait_for_selector(
            selector, state=state, timeout=self._timeout(params),
            frame_id=frame_id, strict=self._act_opts(params)["strict"],
            **({"root": scope} if scope else {}))
        if object_id is None:
            return {"element": None}
        handle = ElementHandleDispatcher(
            self.server, self.page.frame_for(frame_id), object_id)
        return {"element": handle.channel}

    def _call_on_elements(self, frame_id: str, elements: List[str],
                          params: Dict, *, as_array: bool = False,
                          by_value: bool = True) -> Any:
        """`_on_elements`, waited for on this thread."""
        return run_blocking(self._on_elements(frame_id, elements, params, as_array=as_array, by_value=by_value))

    def _on_elements(self, frame_id: str, elements: List[str],
                     params: Dict, *, as_array: bool = False,
                     by_value: bool = True, context: Optional[str] = None):
        """The caller's code on elements this server holds in the utility
        world, run in the caller's world by `_run_callers_code` with the
        elements as its receivers, or as ONE array of them (`as_array`, for
        `eval_on_selector_all`). THE ONE PLACE element-scoped caller code
        runs [B322].

        `handle.evaluate`, `eval_on_selector` and `eval_on_selector_all` run
        the caller's code as much as `evaluate` does, so they run where it
        runs. Until firefox-49 they ran in the utility world, behind a plain
        Xray, where what the page added to a node (`el.__vue__`, the methods
        of a custom element's class) does not exist, while Playwright runs
        them as the page. The elements cross with `Page.adoptNode` (the same
        node, in the other world) and the copies are released after the call.
        The caller's code is sent once ([B285]); finding the elements is this
        package's read, made before it. The caller's code never sees this
        package's script.

        `by_value=False` answers the engine's RemoteObject of what the code
        returned instead of its value, for `_handle_of`
        (`evaluate_handle` of an element handle), which is told `context`, the
        world the copies are in and the code runs in."""
        if context is None:
            context = yield from _caller_world(self.injected, frame_id)
        adopted: List[str] = []
        array: Optional[str] = None
        try:
            for element in elements:
                copy = yield Blocking(functools.partial(self.injected.node_to_caller, frame_id, element))
                if not copy:
                    raise ProtocolException(_NOT_ATTACHED)
                adopted.append(copy)
            receivers = [{"objectId": copy} for copy in adopted]
            if as_array:
                array = (yield Blocking(functools.partial(
                    self.injected.call_raw, context, _ARRAY, receivers, by_value=False)))["objectId"]
                receivers = [{"objectId": array}]
            remote = yield from _callers_code(
                self.injected, frame_id, params, receivers, by_value=by_value,
                objects=_object_lookup(self), context=context)
            return _remote_value(remote) if by_value else remote
        finally:
            if array:
                self.injected.release(context, array)
            for copy in adopted:
                self.injected.release(context, copy)

    def _handle_of(self, remote: Dict, context: str):
        """A handle for a value the CALLER'S code produced in its world `context`,
        the one the code ran in: the frame may have left it since. THE ONE
        PLACE such a handle is made [B324].

        A node is adopted into the utility world, where every element read and
        action of this server runs - the same node, as `add_script_tag` and
        `fileChooserOpened` hand theirs back - and its caller-world objectId is
        released. Any other object, and a primitive, stays in the caller's
        world, and its handle's operations run there. Until 0.36.0
        `evaluate_handle` made every result a utility handle, and
        `wait_for_function` one of the page's world that only `json_value`
        honoured."""
        object_id = remote.get("objectId")
        if object_id and remote.get("subtype") == "node":
            adopted = yield Blocking(functools.partial(self.injected.adopt, self.frame_id, object_id))
            if not adopted:
                raise ProtocolException(
                    "the node the expression returned could not be handed back")
            self.injected.release(context, object_id)
            return ElementHandleDispatcher(self.server, self, adopted)
        return ElementHandleDispatcher(
            self.server, self, object_id or "", world="caller", remote=remote, context=context)

    def op_wait_for_function(self, params: Dict) -> Any:
        return run_blocking(self._wait_for_function(params))

    def _wait_for_function(self, params: Dict):
        """Poll the CALLER'S expression until it is truthy.

        ⛔ IN THE CALLER'S WORLD, and it used to poll in the utility one.
        `wait_for_function` has exactly the semantics of `evaluate`: it is the
        caller asking to run THEIR code against the page. From behind a plain
        Xray a page global does not exist, so an expression like
        `() => !!window.Fingerprint` is false forever and the call dies on its
        own timeout naming an expression that was true in the page all along.

        ⛔ Measured: five e2e tests - every one that waits for a real detector
        library to finish - failed on this transport and passed on the driver.
        Nothing else in the suite waits on a page global, which is why 181 of
        186 were green and the gap looked like a detector problem.

        ⛔ AND IT LEAVES THE UTILITY WORLD for the same reason as
        `op_evaluate`, into the same caller's world, where the standard APIs
        the predicate calls are the native ones ([B322]). What the predicate
        reads of the page's own additions is still the page's, so the interval
        stays coarse.
        """
        deadline = Deadline(self._timeout(params))
        expression = params["expression"]
        # THE CALLER'S `polling`, in milliseconds (F228): between one evaluation
        # and the next goes that time, never less. Absent is "raf", which this
        # server answers with a 50 ms turn of its own, asking nothing of the
        # page.
        asked = params.get("pollingInterval")
        if asked is not None and not 0 < asked < math.inf:
            # Playwright's own refusal and words, before anything is evaluated. `nan` and
            # `inf` are refused too: neither is a time to wait between two evaluations.
            said = ("NaN" if math.isnan(asked) else
                    ("-Infinity" if asked < 0 else "Infinity") if math.isinf(asked) else
                    int(asked) if asked == int(asked) else asked)
            raise ProtocolException("Cannot poll with non-positive interval: %s" % said)
        pause = 0.05 if asked is None else asked / 1000.0
        predicate = _Predicate(self.injected, self.frame_id, params,
                               objects=_object_lookup(self))
        while True:
            # ⛔ A NAVIGATION DOES NOT END THE POLL. Each turn is one command
            # (the caller's code is never sent twice, [B285]), and a world that
            # went under it means the next turn evaluates the script in the new
            # document, as Playwright's polling survives a navigation.
            # ⛔ TRUTHY AS JAVASCRIPT JUDGES IT, from ONE run by reference
            # (`_Predicate.turn`, [B323]). This used to run the predicate by value
            # and let Python judge the serialized result, so a predicate that
            # returns a node - `() => document.querySelector('#x')`, the most
            # common wait there is - never ended: a node serializes to nothing
            # truthy. A truthy value now IS the handle, and the caller's code
            # no longer runs a second time to get one.
            try:
                remote = yield from predicate.turn_chain()
            except ContextDestroyed:
                remote = None
            if remote is not None:
                predicate.release()
                # ⛔ A HANDLE, NEVER None. `_frame.py` wraps this reply in
                # `from_channel(...)`, so answering None is not "no handle" -
                # it is `AttributeError: 'NoneType' object has no attribute
                # '_object'` raised inside the client on a call that had just
                # succeeded. It stayed hidden while the poll timed out first.
                return {"handle": (yield from self._handle_of(remote, predicate.context)).channel}
            if deadline.passed():
                predicate.release()
                # A TimeoutError, which the client receives as Playwright's,
                # as upstream raises for this wait (until 0.34.0 a plain Error).
                raise TimeoutError(
                    "the expression never became truthy in %.0fs: %s"
                    % (self._timeout(params), expression[:120]))
            # A deadline nearer than the next turn is slept out. Against an
            # interval the caller asked for, nothing is evaluated after it, so
            # that no turn comes sooner than asked; the server's own turn is
            # evaluated once more, as a predicate that became true in those
            # last milliseconds is an answer. A page that closes meanwhile ends
            # the sleep, however long it is.
            left = deadline.left()
            if left is not None and left < pause:
                yield Blocking(functools.partial(self.page.wait_while_open, left))
                if asked is None:
                    continue
                predicate.release()
                raise TimeoutError(
                    "the expression never became truthy in %.0fs: %s"
                    % (self._timeout(params), expression[:120]))
            yield Blocking(functools.partial(self.page.wait_while_open, pause))

    def op_expect(self, params: Dict) -> Any:
        """`expect(...)`: the condition polled until it holds, within the
        caller's timeout, as Playwright's server does.

        ⛔ UNTIL 0.34.1 NO `expect` ON A LOCATOR COULD PASS. This answered ONE
        probe with `{matches, received}`, on the belief that the client
        retries; the client of this fork does not (`_frame.py` `_expect`): it
        sends once, takes a reply as success and an error carrying
        `errorDetails` as failure, and its channel unwraps a one-key result,
        so a two-key answer failed with an empty AssertionError. Every
        `to_be_*` and `to_have_count` failed, whatever the page held
        (2026-10-12). Polling is the server's, and so is the verdict:
        `isNot` inverts it, and a condition that never held is
        `ExpectNotMet` with the last value seen.

        ⛔ AND WHAT IS POLLED IS PLAYWRIGHT'S OWN READING ([B328]). Until 0.38
        this file re-wrote the conditions one by one, in Python, and had
        written two families: `to.have.count` and the `to.be.*` states.
        Everything else - `to_have_text`, `to_have_value`, `to_have_attribute`,
        `to_have_class`, `to_be_in_viewport`, `to_have_title`, `to_have_url`,
        `to_be_focused`, `to_be_empty`, `to_have_js_property`, `to_have_values`
        and the rest - answered "is not implemented yet", and Playwright's own
        suite was red on every one of them. The injected script this package
        already ships carries Playwright's `expect`, every condition of it, so
        the reading is that one function, called the way Playwright's server
        calls it (`_expectInternal` in `frames.ts`), and there is no second
        definition to fall behind. What stays here is what is the server's
        there too: the polling, the strict check, and the verdict.

        A JavaScript error in the reading - a strict-mode violation, a
        `to_have_values` on something that is not a multiple select - ends the
        wait at once and travels as the message, as upstream: it is not a
        condition that a later page could make hold.
        """
        expression = params.get("expression") or ""
        selector = params.get("selector")
        is_not = bool(params.get("isNot"))
        deadline = Deadline(self._timeout(params))
        last: Optional[Dict] = None
        # ⛔ THE CALL LOG, line for line where Playwright writes it ([B341]):
        # the title and the timeout (its dispatcher), what is waited for
        # (`frames.ts` `expect`), and each reading (`_expectInternal`). Until
        # [B341] a failed expect said what was expected and what was seen, and
        # nothing of the wait in between.
        call = current_call()
        call.log("%s%s" % (call.title, " with timeout %sms" % _js_number(params["timeout"])
                           if params.get("timeout") else ""))
        if selector:
            call.log("waiting for " + self.injected.call(
                self.frame_id,
                "(injected, sel) => injected.utils.asLocator(injected._sdkLanguage, sel)",
                selector))
        while True:
            try:
                reading = self._expect_probe(expression, selector, params)
            except ContextDestroyed:
                # A navigation under the reading: the next turn asks the new
                # document, as Playwright's polling survives one.
                reading = None
            except EvaluationError as e:
                message = str(e).split("\n", 1)[0]
                if message.startswith("Error: "):
                    message = message[len("Error: "):]
                raise ExpectNotMet(message, {"customErrorMessage": message},
                                   call.lines)
            if reading is not None:
                for line in (reading.get("log"), reading.get("unexpected")):
                    if line:
                        call.log(line)
                if reading["matches"] != is_not:
                    return None
                last = reading
            if deadline.passed():
                details: Dict[str, Any] = {"timedOut": True}
                if last is not None:
                    received: Dict[str, Any] = {}
                    if "received" in last:
                        received["value"] = _serialize(last["received"])
                    if last.get("ariaSnapshot") is not None:
                        received["ariaSnapshot"] = last["ariaSnapshot"]
                    if received:
                        details["received"] = received
                    if last.get("missingReceived"):
                        details["customErrorMessage"] = "element(s) not found"
                raise ExpectNotMet(
                    "expect(%s%s) did not hold within %dms"
                    % ("not " if is_not else "", expression,
                       round(deadline.seconds * 1000)),
                    details, call.lines)
            waiting.about_to_wait(False)
            time.sleep(deadline.slice(0.1))

    #: What Playwright's server hands the injected `expect` of the caller's
    #: options. `expectedValue` is added parsed, as its dispatcher does.
    _EXPECT_OPTIONS = ("expression", "expressionArg", "expectedText",
                       "expectedNumber", "useInnerText", "isNot", "selector", "pseudo")

    #: One reading, as `_expectInternal` makes it: every element the selector
    #: matches, refused when a single-element condition matches more than one,
    #: and the first match handed to the injected script's `expect`.
    #: ⛔ `to.have.property` reads THE PAGE'S property: upstream sends that one
    #: condition to the main world, where the page's own expandos live. From
    #: this world the same object is `wrappedJSObject`, the page's view of the
    #: node, and every other condition stays on the native one.
    _EXPECT = (
        "async (injected, sel, options) => {"
        "  let elements = [];"
        "  let log = '';"
        "  if (sel !== null) {"
        "    const parsed = injected.parseSelector(sel);"
        "    elements = injected.querySelectorAll(parsed, document);"
        "    const isArray = options.expression === 'to.have.count'"
        "        || options.expression.endsWith('.array');"
        "    if (isArray)"
        "      log = `  locator resolved to ${elements.length} element${elements.length === 1 ? '' : 's'}`;"
        "    else if (elements.length > 1)"
        "      throw injected.strictModeViolationError(parsed, elements);"
        "    else if (elements.length)"
        "      log = `  locator resolved to ${injected.previewNode(elements[0])}`;"
        "  }"
        "  let element = elements[0];"
        "  if (options.expression === 'to.have.property' && element"
        "      && element.wrappedJSObject)"
        "    element = element.wrappedJSObject;"
        "  const r = await injected.expect(element, options, elements);"
        "  const out = { matches: !!r.matches,"
        "                missingReceived: !!r.missingReceived, log };"
        "  const value = r.received ? r.received.value : undefined;"
        "  if (!!r.matches === !!options.isNot && !r.missingReceived"
        "      && !Array.isArray(value))"
        "    out.unexpected = `  unexpected value \"${value}\"`;"
        "  if (r.received) {"
        "    out.received = r.received.value === undefined ? null : r.received.value;"
        "    if (r.received.ariaSnapshot !== undefined)"
        "      out.ariaSnapshot = r.received.ariaSnapshot;"
        "  }"
        "  return out; }")

    @staticmethod
    def _structured(argument: Any) -> bool:
        """Whether Playwright's serialized argument is an object, an array, a
        date, a regular expression, a URL, an error, a typed array or a handle:
        anything that is not a primitive."""
        value = argument.get("value") if isinstance(argument, dict) else None
        return isinstance(value, dict) and any(
            tag in value for tag in ("o", "a", "d", "r", "u", "e", "ta", "h"))

    def _expect_probe(self, expression: str, selector: Optional[str],
                      params: Dict) -> Dict:
        """One reading of an expect condition, on the page as it is NOW:
        `{matches, received?, ariaSnapshot?, missingReceived}`.

        ⛔ `to.match.aria` IS REFUSED BY NAME: its template is YAML that
        Playwright's server parses into a tree before the injected script sees
        it, and this server has no parser for it. Saying so is the honest
        answer; matching an unparsed string would be a verdict on nothing."""
        if expression == "to.match.aria":
            raise ProtocolException(
                "expect('to.match.aria') is not implemented yet: the template is "
                "YAML that Playwright's server parses, and this one has no parser "
                "for it")
        if expression == "to.have.property" and self._structured(params.get("expectedValue")):
            # ⛔ A FALSE "DIFFERENT" IS WORSE THAN A REFUSAL. Upstream compares in
            # the page's own realm; here the page's value is read from the
            # utility world, and Playwright's `deepEquals` refuses two objects
            # whose constructors are not the same one, which across realms they
            # never are. A primitive compares by value and is answered.
            raise ProtocolException(
                "expect('to.have.property') with an object, an array or a date "
                "as the expected value is not implemented yet: the page's value "
                "lives in another realm, and comparing it would always say it "
                "differs. A primitive value is compared.")
        # A frame owner that is not there yet: nothing matches, and the reading
        # is made in this frame with no element, as stock's `_expectInternal`
        # does, so the condition is retried until the expect's own timeout.
        frame_id, sel = self.frame_id, None
        if selector:
            try:
                frame_id, sel = self.enter_frames(selector)
            except ProtocolException as error:
                if not getattr(error, "owner_missing", False):
                    raise
        options = {k: params[k] for k in self._EXPECT_OPTIONS if k in params}
        if params.get("expectedValue") is not None:
            refuse_handles(params["expectedValue"], "expect's expectedValue",
                           "the utility world, through the core")
            options["expectedValue"] = _deserialize(params["expectedValue"])
        return self.injected.call(frame_id, self._EXPECT, sel, options) or {
            "matches": False, "missingReceived": True}

    def op_aria_snapshot(self, params: Dict) -> Any:
        """The accessibility tree, as the injected script builds it.

        ⛔ It runs in the UTILITY world like every other read, which matters
        more here than elsewhere: an aria snapshot walks the WHOLE document and
        reads a role, a name and a description off every node. Done in the
        page's world that is thousands of accessor calls a site could count -
        the most expensive read in the API turned into the loudest one.
        """
        selector = params.get("selector")
        options = {"mode": params.get("mode") or "default"}
        for name in ("depth", "boxes"):
            if params.get(name) is not None:
                options[name] = params[name]
        if options["mode"] == "ai":
            return {"snapshot": "\n".join(self._aria_snapshot_for_ai(selector, options, Deadline(self._timeout(params))))}
        if selector:
            # A locator's snapshot is strict whoever asks, as stock's `Frame.ariaSnapshot`.
            return self._read(dict(params, strict=True), "ariaSnapshot", options)
        return {"snapshot": self.injected.call(
            self.frame_id,
            "(injected, o) => injected.ariaSnapshot(document.documentElement, o)",
            options)}

    def _aria_snapshot_for_ai(self, selector: Optional[str], options: Dict, deadline: Deadline) -> List[str]:
        """`aria_snapshot(mode="ai")`, the lines of stock's `ariaSnapshotForFrame`: this frame's tree (of `selector`'s element when there is one,
        without waiting for it, else of the body, which is waited for), and under each `iframe` line the tree of its document, whose refs carry the
        frame's number. No new engine command: a frame is entered as any selector enters one."""
        if selector:
            try:
                frame_id, tail = self.enter_frames(selector)
            except ProtocolException as error:
                if getattr(error, "owner_missing", False):
                    raise ProtocolException('Selector "%s" did not resolve to any element' % selector)
                raise
        else:
            frame_id, tail = self.frame_id, None
        number = self.page.frame_seq(frame_id)
        asked = dict(options, refPrefix="f%d" % number if number else "")
        while True:
            tree = self.injected.call(frame_id, _ARIA_AI, tail, asked, timeout=deadline.left())
            if tree is not None:
                break
            if tail:
                raise ProtocolException('Selector "%s" does not match any element' % selector)
            if deadline.passed():
                raise TimeoutError("Timeout %dms exceeded waiting for the document's body" % round(deadline.seconds * 1000))
            waiting.about_to_wait(False)
            time.sleep(deadline.slice(0.05))
        children: Dict[str, List[str]] = {}
        depths = tree.get("iframeDepths") or {}
        for ref in tree.get("iframeRefs") or []:
            if ref not in depths:
                continue          # cut off by `depth`: not in the tree, so not entered
            child = dict(options)
            if options.get("depth"):
                child["depth"] = options["depth"] - depths[ref] - 1
            try:
                inside, _ = self.page.frame_for(frame_id).enter_frames("aria-ref=%s%sbody" % (ref, self.ENTER_FRAME))
                children[ref] = self.page.frame_for(inside)._aria_snapshot_for_ai(None, child, deadline)
            except (ProtocolException, RuntimeError):
                if deadline.passed():
                    raise
                children[ref] = []          # a frame that went or cannot be read: its line stands alone, as stock's
        lines: List[str] = []
        for line in tree["full"].split("\n"):
            iframe = _IFRAME_LINE.match(line)
            inner = children.get(iframe.group(2)) if iframe else None
            lines.append(line + ":" if inner else line)
            lines.extend(iframe.group(1) + "  " + below for below in inner or ())
        return lines

    def op_drop(self, params: Dict) -> Any:
        """Refused: the protocol has no command that carries the payload.

        `drop` takes an explicit DataTransfer payload (mime types and their
        values). Juggler builds that object itself: `dispatchDragEvent` is inside
        the content agent and runs only from `Page.dispatchMouseEvent`, out of
        a real pointer drag. An untrusted `drop` dispatched by script instead
        would read `isTrusted: false` on a page that saw trusted events for
        everything else [B175].

        `drag_and_drop()` is that pointer gesture and the drop arrives, as
        `tests/test_a_drag_inside_a_popup_ends_on_the_popup_e2e.py` reads from
        the page: `dragstart`, `drop` and `dragend`.
        """
        raise ProtocolException(
            "drop() with an explicit data payload has no engine command: "
            "Juggler builds the DataTransfer from a real pointer drag, so "
            "there is nothing to inject one into. Use drag_and_drop(), which "
            "is a pointer gesture and works")

    def op_register_selector_engine(self, params: Dict) -> Any:
        raise ProtocolException(perimeter.SELECTOR_ENGINES_REFUSED)

    def op_resolve_selector(self, params: Dict) -> Any:
        """`locator.normalize()`: stock's `Frame.resolveSelector`. The first
        match gets the selector the injected script writes for it, then each
        frame on the way up gets one for its `<iframe>`, joined by the frame
        hop. One attempt: nothing there is an error."""
        selector = params.get("selector") or ""
        missing = ProtocolException("No element matching %s" % selector)
        try:
            frame_id, tail = self.enter_frames(selector)
        except ProtocolException as error:
            if getattr(error, "owner_missing", False):
                raise missing
            raise
        element = self.injected.query_selector(
            frame_id, tail, strict=self._act_opts(params)["strict"])
        if not element:
            raise missing
        frame = self.page.frame_for(frame_id)
        chunks = [self._generated_selector(frame.frame_id, element, selector)]
        while frame.parent_frame is not None:
            parent = frame.parent_frame
            owner = self.injected.adopt(frame.frame_id, into=parent.frame_id)
            if owner:
                chunks.append(self._generated_selector(
                    parent.frame_id, owner, selector))
            frame = parent
        return {"resolvedSelector":
                (" %s " % self.ENTER_FRAME.strip()).join(reversed(chunks))}

    def _generated_selector(self, frame_id: str, element: str,
                            asked: str) -> str:
        """The selector the injected script writes for `element`, which is
        released here."""
        try:
            generated = self.injected.call(
                frame_id,
                "(injected, node) => injected.generateSelectorSimple(node)",
                {"objectId": element})
        finally:
            self.injected.dispose(frame_id, element)
        if not generated:
            raise ProtocolException(
                "Unable to generate locator for %s" % asked)
        return generated

    def op_wait_for_element_state(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        self.actions.wait_for_selector(
            selector, state=params["state"],
            timeout=self._timeout(params), frame_id=frame_id)
        return None

    def op_set_test_id(self, params: Dict) -> Any:
        """A Frame is not sent this: the client sends it to each BrowserContext, without asking for a reply."""
        raise ProtocolException(
            "a Frame has no setTestIdAttributeName: the attribute's name "
            "travels in each get_by_test_id selector")

    # ── tags the page runs ──────────────────────────────────────────────────
    #: Built in the utility world, so the page has no listener and no event more than before. `end(element)` removes
    #: the listener and gives what an enforced policy refused to that element, or null.
    _WATCH_THE_POLICY = """(injected) => {
        const refused = [];
        const note = event => {
            if (event.disposition === 'enforce')
                refused.push({target: event.target, directive: event.effectiveDirective, policy: event.originalPolicy});
        };
        window.addEventListener('securitypolicyviolation', note, true);
        return {end: element => {
            window.removeEventListener('securitypolicyviolation', note, true);
            const found = refused.find(entry => entry.target === element);
            return found ? {directive: found.directive, policy: found.policy} : null;
        }};
    }"""

    def _add_tag(self, params: Dict, tag: str) -> Any:
        """`add_script_tag` / `add_style_tag`.

        ⛔ THE PAGE'S OWN GLOBAL, and that is the whole correctness of this
        method (under `bypass_csp` the element is written from the utility world
        instead, and its code still runs there: `_add_tag_past_policy`). A
        tag appended from the utility world would execute BEHIND THE XRAY: it
        would define nothing the page can see, which is the exact opposite of
        what these two functions promise. The utility world is right for
        everything we read and wrong for the one thing the caller wants the
        page itself to run.

        ⛔ AND A `url` HAS TO BE AWAITED. Appending a `<script src=...>` and
        returning immediately hands back a handle to a tag whose code has not
        run yet, so the very next `evaluate` does not see what it defines. The
        load is awaited here, and a failure to load RAISES rather than
        answering an element that does nothing.

        ⛔ AND `content` THE PAGE'S POLICY REFUSES RAISES TOO, as stock does
        [F448]. An inline tag fires no `error`: what says it was refused is
        `securitypolicyviolation` on the element, which Firefox dispatches from
        a task it queues while the tag is appended (`nsCSPContext::
        AsyncReportViolation`), so it has run by the time the element is
        adopted. The console's sentence is not read: it is in the language of
        this Firefox. The element stays in the page, as with stock.

        Two differences from stock, both measured on Playwright's own Firefox
        (stock-test: tests/test_a_tag_stock_raises_where_ours_answers_e2e.py::test_report_only_and_a_hidden_event_raise_on_stock_only).
        A report-only policy does not raise: the tag ran or applies (stock
        raises the console line of what it would have blocked). A page whose
        own capture listener on `window` stops that event at once, before ours,
        hides the refusal, and the call answers the element.

        ⛔ IT LIVES ON THE FRAME BECAUSE THAT IS WHERE THE CLIENT SENDS IT.
        `page.add_script_tag` is `page.main_frame.add_script_tag`, so the call
        arrives on the Frame channel. Registered on the Page alone, every
        `add_script_tag` and `add_style_tag` - page or child frame - answered
        `Frame has no method 'addScriptTag'`.
        """
        url = params.get("url")
        content = params.get("content")
        path = params.get("path")
        if path:
            content = pathlib.Path(path).read_text(encoding="utf-8")
        if url is None and content is None:
            raise ProtocolException(
                "add_%s_tag needs one of url, path or content" % tag)

        if self.page.context.options.get("bypassCSP"):
            return self._add_tag_past_policy(tag, url, content, params.get("type") or "text/javascript")

        if tag == "script":
            # `type` is the caller's: "module" makes the tag an ES module,
            # which a hardcoded text/javascript would quietly undo.
            build = ("const el = document.createElement('script');"
                     " el.type = %s;"
                     % _js_string(params.get("type") or "text/javascript"))
            attribute = "src"
        else:
            build = ("const el = document.createElement('style');"
                          " el.type = 'text/css';")
            attribute = "href"
            if url is not None:
                build = ("const el = document.createElement('link');"
                              " el.rel = 'stylesheet';")

        if url is not None:
            body = (
                "(async () => { %s"
                "  el.%s = %s;"
                "  const done = new Promise((ok, no) => {"
                "    el.onload = ok;"
                "    el.onerror = () => no(new Error('failed to load ' + %s));"
                "  });"
                "  (document.head || document.documentElement).appendChild(el);"
                "  await done; return el; })()"
                % (build, attribute, _js_string(url), _js_string(url)))
        else:
            body = (
                "(() => { %s el.textContent = %s;"
                "  (document.head || document.documentElement).appendChild(el);"
                "  return el; })()" % (build, _js_string(content)))

        watch = self.injected.call(self.frame_id, self._WATCH_THE_POLICY, by_value=False) if url is None else None
        adopted = refused = None
        try:
            object_id = self.injected.evaluate_in_caller(
                self.frame_id, body, by_value=False)
            # ⛔ THE TAG IS BORN IN THE CALLER'S WORLD AND THE HANDLE LIVES IN
            # UTILITY. Every ElementHandle call goes through the utility world,
            # where a caller-world objectId answers `Cannot find object with id`. Adopted,
            # as `fileChooserOpened` adopts its input, it is the same node.
            adopted = self.injected.adopt(self.frame_id, object_id)
        finally:
            if watch is not None:
                refused = self._end_the_watch(watch, adopted)
        if not adopted:
            raise ProtocolException(
                "add_%s_tag appended the tag but could not hand it back" % tag)
        if refused:
            raise ProtocolException(
                "add_%s_tag: the page's Content-Security-Policy refused the inline %s (directive %s of the policy \"%s\"). "
                "The element is in the page and %s. Pass url= with an address that the policy allows, or create the context with "
                "bypass_csp=True." % (tag, tag, refused["directive"], refused["policy"],
                                      "did not run" if tag == "script" else "does not apply"))
        handle = ElementHandleDispatcher(self.server, self, adopted)
        return {"element": handle.channel}

    def _end_the_watch(self, watch: str, element: Optional[str]) -> Optional[Dict]:
        """Removes the listener and reads the refusal of `element`. The document the tag was in can be gone (its code
        navigated): then no refusal is known, and the call answers what it would have answered without the watch."""
        try:
            return self.injected.call(self.frame_id, "(injected, watch, element) => watch.end(element)",
                                      {"objectId": watch}, {"objectId": element} if element else None)
        except (ContextDestroyed, FrameDetached, EvaluationError):
            return None
        finally:
            self.injected.dispose(self.frame_id, watch)

    def _add_tag_past_policy(self, tag: str, url: Optional[str], content: Optional[str], kind: str) -> Any:
        """The tag of a context with `bypass_csp`: the page's policy stays in force and does not apply to it.

        ⛔ NOTHING IS SWITCHED OFF. A page can tell a browser whose policy was turned off (its own forbidden inline
        script runs, no `securitypolicyviolation`, no report). Firefox lets the utility world through a document's
        policy, as it does a content script: what that world writes on an element (`src`, `href`, `textContent`) is
        loaded with its principal and not the page's. The script still runs in the page's global.

        A script given as `content` has no address of its own, and Firefox has no way for an inline script to pass a
        policy: it goes as a `blob:` of the page's origin, made in the caller's world, so the element carries a `src`
        where a tag without `bypass_csp` carries its text.

        Only a script that RUNS needs that address. Any other `type` is a data block: the policy does not look at it and
        it fires neither `load` nor `error`, so it goes in with its text. Speculation rules are such a block in a release
        Firefox (`dom.speculation_rules.enabled` is Nightly only: StaticPrefList.yaml:5369, ScriptElement.cpp:264-282).
        An import map given as `content` is refused: it can neither pass as a `blob:` nor in line without a violation the
        page reads.
        """
        blob = None
        #: `kind` as Gecko reads the attribute (`ScriptElement::GetScriptType`, `MaybeProcessScript`)
        essence = kind.strip("\t\n\f\r ").lower()
        if tag == "script" and url is None and essence == "importmap":
            raise ProtocolException(
                "bypass_csp: add_script_tag(content=, type=%r) is refused: the page's Content Security Policy applies to "
                "it and it cannot be given an address, so inserting it would be a violation the page sees" % kind)
        if tag == "script" and url is None and (essence == "module" or essence in _JAVASCRIPT_MIME_TYPES):
            blob = self.injected.evaluate_in_caller(
                self.frame_id,
                "URL.createObjectURL(new Blob([%s], {type: 'text/javascript;charset=utf-8'}))" % _js_string(content))
        declaration = (
            "async (injected, tag, address, text, kind, shown) => {"
            "  const el = document.createElement(tag);"
            "  if (tag === 'script') el.type = kind;"
            "  else if (tag === 'style') el.type = 'text/css';"
            "  else el.rel = 'stylesheet';"
            "  let done = null;"
            "  if (address === null) el.textContent = text;"
            "  else {"
            "    done = new Promise((ok, no) => {"
            "      el.addEventListener('load', () => ok());"
            "      el.addEventListener('error', () => no(new Error('failed to load ' + shown)));"
            "    });"
            "    if (tag === 'link') el.href = address; else el.src = address;"
            "  }"
            "  (document.head || document.documentElement).appendChild(el);"
            "  await done;"
            "  return el; }")
        element = "link" if tag == "style" and url is not None else tag
        try:
            object_id = self.injected.call(
                self.frame_id, declaration, element, blob or url, content, kind, url or "the script content",
                by_value=False, repeatable=False)
        finally:
            if blob is not None:
                self.injected.evaluate_in_caller(self.frame_id, "URL.revokeObjectURL(%s)" % _js_string(blob))
        if not object_id:
            raise ProtocolException("add_%s_tag appended the tag but could not hand it back" % tag)
        handle = ElementHandleDispatcher(self.server, self, object_id)
        return {"element": handle.channel}

    def op_add_script_tag(self, params: Dict) -> Any:
        return self._add_tag(params, "script")

    def op_add_style_tag(self, params: Dict) -> Any:
        return self._add_tag(params, "style")

    # ── frames as objects ───────────────────────────────────────────────────
    def op_frame_element(self, params: Dict) -> Any:
        parent = self.parent_frame
        if parent is None:
            raise ProtocolException("Frame has been detached or has no parent")
        object_id = self.injected.adopt(self.frame_id, into=parent.frame_id)
        if not object_id:
            raise ProtocolException("Frame has been detached")
        handle = ElementHandleDispatcher(self.server, parent, object_id)
        return {"element": handle.channel}

    # ── selectors that answer many ──────────────────────────────────────────
    # ── the queries as chains of commands, for the line (`steps`) ────────────
    #
    # The same commands the `op_` methods send, one `yield` each, so their replies leave in the order the browser answered. What has
    # to wait (the utility world's script, entering a frame) is a `Blocking` step.
    def _utility_world(self, frame_id: str):
        """A chain to `(context, InjectedScript objectId)` of the utility world of a frame: with no step when it was asked before and the
        world is still the same one."""
        injected = self.injected
        target = self if frame_id == self.frame_id else self.page.frame_for(frame_id)
        built = getattr(target, "_utility", None)
        if built is None or injected.contexts.get((frame_id, UTILITY_WORLD)) != built[0]:
            def build() -> tuple:
                while True:
                    # The pair is of one world only when the world did not change while the script was asked for.
                    before = injected.contexts.get((frame_id, UTILITY_WORLD))
                    script = injected.handle(frame_id)
                    if before is not None and before == injected.contexts.get((frame_id, UTILITY_WORLD)):
                        return before, script

            built = target._utility = yield Blocking(build)
        return built

    def _in_utility(self, frame_id: str, declaration: str, values: list, by_value: bool):
        """`InjectedScript.call` of the core as a chain: the value, or the objectId."""
        injected = self.injected
        values = [v if isinstance(v, dict) and ("objectId" in v or "value" in v) else {"value": v} for v in values]
        try:
            context, script = yield from self._utility_world(frame_id)
            remote = yield Call(injected, context, declaration, [{"objectId": script}] + values, by_value)
        except ContextDestroyed:
            if any("objectId" in v for v in values):
                raise
            # The world went under a read, or under the script being built: the core makes it again, waiting.
            return (yield Blocking(functools.partial(injected.call, frame_id, declaration, *values, by_value=by_value)))
        return remote.get("value") if by_value else remote.get("objectId")

    def _entered(self, selector: str, root: Optional[str]):
        """`_enter` as a chain: a step only when the selector enters a frame."""
        if self.ENTER_FRAME not in selector:
            return self._enter(selector, root)
        return (yield Blocking(functools.partial(self._enter, selector, root)))

    def _query_selector_chain(self, params: Dict, root: Optional[str] = None):
        frame_id, selector = yield from self._entered(params["selector"], root)
        scope = self._scope(frame_id, root)
        strict = self._act_opts(params)["strict"]
        if scope is None:
            object_id = yield from self._in_utility(frame_id, _QUERY_DOCUMENT, [selector, strict], False)
        else:
            object_id = yield from self._in_utility(frame_id, _QUERY_IN, [{"objectId": scope}, selector, strict], False)
        if not object_id:
            return {"element": None}
        return {"element": ElementHandleDispatcher(self.server, self.page.frame_for(frame_id), object_id).channel}

    def _query_selector_all_chain(self, params: Dict):
        frame_id, selector = yield from self._entered(params["selector"], None)
        target = self.page.frame_for(frame_id)
        ids = []
        for index in range((yield from self._in_utility(frame_id, _COUNT_DOCUMENT, [selector], True))):
            object_id = yield from self._in_utility(frame_id, _AT_DOCUMENT, [selector, index], False)
            if object_id:
                ids.append(object_id)
        return {"elements": [ElementHandleDispatcher(self.server, target, oid).channel for oid in ids]}

    def _query_count_chain(self, params: Dict):
        frame_id, selector = yield from self._entered(params["selector"], None)
        return {"value": (yield from self._in_utility(frame_id, _COUNT_DOCUMENT, [selector], True))}

    def op_query_count(self, params: Dict) -> Any:
        frame_id, selector = self.enter_frames(params["selector"])
        return {"value": self.injected.count(frame_id, selector)}

    def op_query_selector_all(self, params: Dict) -> Any:
        return self._query_selector_all(params)

    def _query_selector_all(self, params: Dict, root: Optional[str] = None) -> Any:
        frame_id, selector = self._enter(params["selector"], root)
        target = self.page.frame_for(frame_id)
        ids = self._all(frame_id, selector, self._scope(frame_id, root))
        handles = [ElementHandleDispatcher(self.server, target, oid)
                   for oid in ids]
        return {"elements": [h.channel for h in handles]}

    def op_eval_on_selector(self, params: Dict) -> Any:
        return self._eval_on_selector(params)

    def _eval_on_selector(self, params: Dict, root: Optional[str] = None) -> Any:
        """`page.eval_on_selector`: ONE attempt, as Playwright's `$eval`. It
        does not wait, and an element that is not there is an error; a frame
        that navigates between the query and the call is `ContextDestroyed`,
        which says so in Playwright's words. With `root` (an element handle's
        `eval_on_selector`) the match is looked for inside that element."""
        frame_id, selector = self._enter(params["selector"], root)
        object_id = self._first(frame_id, selector, self._scope(frame_id, root),
                                self._act_opts(params)["strict"])
        if not object_id:
            raise ProtocolException(
                'Failed to find element matching selector "%s"' % params["selector"])
        try:
            return {"value": _serialize(self._call_on_elements(
                frame_id, [object_id], params))}
        finally:
            self.injected.dispose(frame_id, object_id)

    def op_read_all(self, params: Dict) -> Any:
        """`locator.all_inner_texts()` and `all_text_contents()`: a read of
        every match, in one command of values, made again on the page that
        replaced the one it went to ([B282]). The fork's client asks for them
        here and not through `evalOnSelectorAll`, which carries the caller's
        code and sends it once ([B285]); upstream's client sends a fixed
        function through that door, and nothing on this side can tell it from
        a caller's."""
        what = params.get("what")
        if what not in ("innerText", "textContent"):
            raise ProtocolException(
                "readAll reads innerText or textContent, not %r" % what)
        frame_id, selector = self.enter_frames(params["selector"])
        return {"value": self.injected.read_all(frame_id, selector, what)}

    def op_eval_on_selector_all(self, params: Dict) -> Any:
        return self._eval_on_selector_all(params)

    def _eval_on_selector_all(self, params: Dict, root: Optional[str] = None) -> Any:
        """`page.eval_on_selector_all`: the caller's function, sent ONCE. A
        frame that navigates under it is `ContextDestroyed`, as Playwright
        raises; sending it again ran it twice ([B285]). With `root` the
        matches are looked for inside that element."""
        frame_id, selector = self._enter(params["selector"], root)
        ids = self._all(frame_id, selector, self._scope(frame_id, root))
        try:
            return {"value": _serialize(self._call_on_elements(
                frame_id, ids, params, as_array=True))}
        finally:
            for object_id in ids:
                self.injected.dispose(frame_id, object_id)

    def op_evaluate_handle(self, params: Dict) -> Any:
        return run_blocking(self._evaluate_handle(params))

    def _evaluate_handle(self, params: Dict):
        context = yield from _caller_world(self.injected, self.frame_id)
        remote = yield from _callers_code(self.injected, self.frame_id, params,
                                          by_value=False, objects=_object_lookup(self), context=context)
        return {"handle": (yield from self._handle_of(remote, context)).channel}

    def chain_for(self, method: str, params: Dict) -> Optional[tuple]:
        # A detached frame refuses in `call`, and a `repeatable` read is made again in the next world, waiting: neither is a chain.
        if self.detached or params.get("repeatable") is True:
            return None
        chain = {"evaluateExpression": self._evaluate, "evaluateExpressionHandle": self._evaluate_handle,
                 "querySelector": self._query_selector_chain, "querySelectorAll": self._query_selector_all_chain,
                 "queryCount": self._query_count_chain, "waitForFunction": self._wait_for_function}.get(method)
        return None if chain is None else (self, functools.partial(chain, params))


class DialogDispatcher(Dispatcher):
    """One open dialog, waiting for the caller to answer it.

    ⛔ A DIALOG THAT IS NEVER ANSWERED HANGS THE PAGE, and silently: the content
    process sits inside `window.alert` and the next command times out naming
    something unrelated (measured as `Runtime.callFunction: no response in
    30s`). The client answers on its own when nobody listens (see
    `BrowserContext._on_dialog`), which only works if this object reaches it:
    it is announced with `__create__` and then carried by the `dialog` event
    of the context, in that order, from `PageDispatcher._on_juggler_event`.

    ⛔ THE PAUSE IS HERE, before the command is written: the reader of the seed
    is done at an instant (`PageDispatcher.dialog_pause`), and a thread of the
    pool sleeps what is left of it when it starts (`_sleep_until`), so it holds
    up neither a worker, the loop nor the reader thread.

    ⛔ THE REPLY IS SAID BY THE READER, when it hears the engine answer
    (`AnsweredByTheReader`), so the client is told before anything the engine
    says next: the next dialog of the page, a console line, a later evaluate."""

    TYPE = "Dialog"
    METHODS = {"accept": "op_accept", "dismiss": "op_dismiss"}
    SENT_AT_ONCE = {
        "accept": "Page.handleDialog is written without waiting for its answer, after the pause on a thread of the pool: the reader says the reply "
                  "in the order of the engine",
        "dismiss": "Page.handleDialog is written without waiting for its answer, after the pause on a thread of the pool: the reader says the "
                   "reply in the order of the engine",
    }

    def ending_page(self) -> "PageDispatcher":
        return self.page

    def __init__(self, server, page: "PageDispatcher", dialog_id: str,
                 kind: str, message: str, default_value: str) -> None:
        self.page = page
        self.dialog_id = dialog_id
        #: Set when the answer of the client has been written: what a later close of the page waits for.
        self._answered = threading.Event()
        super().__init__(server, page, {
            "type": kind,
            "message": message,
            "defaultValue": default_value,
            "page": page.channel,
        })

    def op_accept(self, params: Dict) -> Any:
        return self._answer(self._handle_dialog(True, params))

    def op_dismiss(self, params: Dict) -> Any:
        return self._answer(self._handle_dialog(False, params))

    def _handle_dialog(self, accept: bool, params: Dict) -> Dict:
        """The parameters of `Page.handleDialog` for what the client decided."""
        answer = {"dialogId": self.dialog_id, "accept": accept}
        if accept and params.get("promptText") is not None:
            answer["promptText"] = params["promptText"]
        return answer

    def _answer(self, answer: Dict) -> Any:
        """The pause, the command and the wait, on this thread: for a caller that takes the answer itself."""
        self.page.answer_dialog("Page.handleDialog", answer)
        return None

    def send_now(self, method: str, params: Dict) -> Any:
        """The worker's half of an answer: the page remembers it is owed, so a close sent after it waits (`PageDispatcher.send_now`), and
        the end of the pause is decided. The command is written by this worker, or by a thread of the pool once the pause is over."""
        answer = self._handle_dialog(method == "accept", params)
        self.page.owed_answers.add(self._answered)
        deadline = self.page.dialog_pause(self.dialog_id)

        def answered() -> None:        # the engine has answered, or the command could not be written
            self._answered.set()
            self.page.owed_answers.discard(self._answered)

        def write(on_done: Optional[Callable[[Any], None]] = None) -> None:
            def heard(reply: Any) -> None:
                answered()
                if on_done is not None:
                    on_done(reply)

            try:
                self.page.conn.send_async("Page.handleDialog", answer, session=self.page.session, on_done=heard)
            except Exception:
                answered()
                raise

        return AnsweredByTheReader(self.server, self, write, then=_what_the_engine_answered,
                                   before=functools.partial(_sleep_until, deadline) if deadline is not None else None)


def _sleep_until(deadline: float) -> None:
    """Sleeps what is left before `deadline` (`time.monotonic`), asked on the thread that sleeps: nothing once it has passed."""
    left = deadline - time.monotonic()
    if left > 0:
        waiting.about_to_wait(False)
        time.sleep(left)


def _what_the_engine_answered(reply: Any) -> None:
    """The end of a command the client is told about: None, or what `Connection.send` raises for that reply."""
    reply.wait(0)


def _content_not_set(state: str, seconds: float) -> TimeoutError:
    """`set_content` reached its deadline before the document it wrote was at `state`."""
    return TimeoutError(
        "Timeout %dms exceeded: the content set did not reach '%s'. Pass set_content a longer timeout=, or an earlier "
        "wait_until= (commit, domcontentloaded)." % (round(seconds * 1000), state))


def _pack_headers(entries: List[Dict[str, str]]) -> tuple:
    """Headers kept as a tuple of (name, value) pairs, names and short values interned.

    ⛔ A LIST OF DICTS PER MESSAGE WAS 3.6 KB PER REQUEST AND 4.9 KB PER RESPONSE (measured
    on a real browser, ten headers each): a dict costs more than the two strings it holds,
    and every response of a site repeats the same names and most of the same values. The
    registry keeps a request and its response for as long as the context lives, so a
    session of a hundred navigations held them by the thousand. The list of dicts the
    protocol wants is rebuilt when it is asked for (`_unpack_headers`)."""
    out = []
    for entry in entries:
        name, value = entry["name"], entry["value"]
        out.append((sys.intern(name),
                    sys.intern(value) if len(value) <= 256 else value))
    return tuple(out)


def _unpack_headers(pairs: tuple) -> List[Dict[str, str]]:
    return [{"name": name, "value": value} for name, value in pairs]


#: Certificates as the engine reports them, one object per distinct certificate: every
#: response of a host carries the same chain, a few KB, and each kept its own copy.
_DETAILS: Dict[str, Any] = {}


def _shared_details(details: Any) -> Any:
    if not details:
        return None
    try:
        key = json.dumps(details, sort_keys=True)
    except (TypeError, ValueError):
        return details
    shared = _DETAILS.get(key)
    if shared is None:
        if len(_DETAILS) >= 256:
            _DETAILS.pop(next(iter(_DETAILS)))
        shared = _DETAILS[key] = details
    return shared


def _decoded_length(data: Optional[str]) -> int:
    """How many bytes a padded base64 string holds, without decoding it (a
    POST body is up to 10 MB)."""
    return len(data) * 3 // 4 - data[-2:].count("=") if data else 0


#: Guards the end of every request against whoever starts to wait for it.
_REQUEST_END_LOCK = threading.Lock()


class _Decides(threading.Event):
    """An event whose `set` is the engine's word: it decides the reply of the calls that wait for it, and says so to each before any of them
    is woken. `wake` wakes them with nothing decided (the connection ended, or the wait ends on news of the server's own)."""

    def __init__(self) -> None:
        super().__init__()
        self._guard = threading.Lock()
        self._decided: List[Callable[[], None]] = []

    def waits(self, decided: Optional[Callable[[], None]]) -> None:
        """`decided` of a call about to wait for this; None, or once it is set, keeps nothing."""
        with self._guard:
            if decided is not None and not self.is_set():
                self._decided.append(decided)

    def set(self) -> None:
        with self._guard:
            decided, self._decided = self._decided, []
            for call in decided:
                call()
            super().set()

    def wake(self) -> None:
        with self._guard:
            self._decided = []
            super().set()


def _one_per_cookie(headers: List[Dict]) -> List[Dict]:
    """The response's headers with one entry for each ``Set-Cookie`` line.

    Gecko hands all of them over as one value, joined by ``\\n``. Playwright
    documents that ``Set-Cookie`` appears as many times in the array, and as one
    entry ``sizes()`` missed the bytes of the other names. No other header is
    split on ``,`` as Playwright's ``parseMultivalueHeaders`` does: the comma is
    part of the value (``Date``), and splitting counts bytes that were never on
    the wire."""
    out: List[Dict] = []
    for header in headers:
        if header["name"].lower() != "set-cookie":
            out.append(header)
            continue
        out.extend({"name": header["name"], "value": value.strip()}
                   for value in header["value"].split("\n"))
    return out


def _listening(listened: frozenset, params: Dict) -> frozenset:
    """The events the client listens for on a page or a context, after this `updateSubscription`."""
    event = {params.get("event")}
    return listened | event if params.get("enabled") else listened - event


def _keep_engine_error(conn: Any, pending: Any, command: str) -> None:
    """The answer of an engine command the client never hears about (written with `send_async`), waited for on the thread made for it.
    An engine error is kept in `handler_errors`; a target or a connection that is gone is not an error of the command."""
    try:
        pending.wait(None)
    except (juggler.TargetClosedError, juggler.Interrupted):
        return
    except juggler.ProtocolError as refused:
        why = str(refused)         # already begins with the command's name
    except Exception as failure:
        why = "%s: %s: %s" % (command, type(failure).__name__, failure)
    else:
        return
    if len(conn.handler_errors) < 32:
        conn.handler_errors.append(why)


def _said_at(params: Dict) -> float:
    """When the engine's event happened, on this process's clock. One nobody listened for is handed over later (`late`), with its
    `age` in milliseconds."""
    return time.monotonic() - (params.get("age") or 0) / 1000 if params.get("late") else time.monotonic()


#: What `console_message.type` says for each type the engine's `Runtime.console` can carry, as stock Playwright says it: the values of
#: `consoleLevelToProtocolType` (what a script says with `console.*`) and `typeNames` (the lines of Firefox's console service), both of
#: juggler content/Runtime.js. The console service names a warning `warn`, which stock's server turns into `warning` (`_onConsole`,
#: server/firefox/ffPage.ts); it passes every other type on as it is, a type that is not here too.
_CONSOLE_TYPES = {
    "assert": "assert", "clear": "clear", "count": "count", "countReset": "countReset", "debug": "debug", "dir": "dir",
    "dirxml": "dirxml", "endGroup": "endGroup", "error": "error", "info": "info", "log": "log", "profile": "profile",
    "profileEnd": "profileEnd", "startGroup": "startGroup", "startGroupCollapsed": "startGroupCollapsed", "table": "table",
    "timeEnd": "timeEnd", "timeLog": "timeLog", "timeStamp": "timeStamp", "trace": "trace", "warn": "warning",
    "warning": "warning",
}


class _Logged(dict):
    """A console message or a page error in its page's log, with when it was said (`_said_at`): not a field of the event."""
    at = 0.0


def _keep_unsaid(held: list, entry: "_Logged") -> None:
    """Keep one console message or page error said before its page is announced, as Playwright's `Page` does: at most 200 of a kind,
    the oldest twenty dropped when there is one more (`ensureArrayLimit(array, 200)`)."""
    held.append(entry)
    if len(held) > 200:
        del held[:20]


class _OnDemand(Dispatcher):
    """A protocol object the client hears of only when something has to name it. As in Playwright's server, which makes the dispatcher of a
    Request or of a Response when somebody listens for it: a request nobody asks about costs no message.

    `channel` is what names it (an event, a reply, the initializer of another object), and the first time it sends the `__create__`. Until
    then the object is not in the registry: nothing collects it, `released` is not called, and it lives as long as its page keeps it."""

    #: The `__create__` has gone (or can never go: its page is gone).
    named = False

    def __init__(self, server, parent: Dispatcher) -> None:
        self.server = server
        self.parent = parent
        self.initializer: Dict = {}
        self.guid = server.new_guid(self.TYPE)
        self.disposed = False

    @property
    def channel(self) -> Dict[str, str]:
        if not self.named:
            self._name()
        return {"guid": self.guid}

    def _name(self) -> None:
        server = self.server
        with server._tree_lock:
            if self.named:
                return
            try:
                server.announce(self)
            except juggler.TargetClosedError:
                # Its page, context or browser is gone: the client never hears of it, and its guid is a gone one, so an event that
                # names it is dropped and a reply that names it is refused, as for a disposed object.
                self.disposed = True
                server.unregister(self)
                self.named = True
                return
            self.named = True
            self.announced()
        server.collect_stale(self._gc_bucket)


class RequestDispatcher(_OnDemand):
    TYPE = "Request"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "rawRequestHeaders": "reads what the object already holds: bookkeeping",
        "failure": "reads what the object already holds: bookkeeping",
    }

    IN_ENGINE_ORDER = frozenset({"response"})
    METHODS = {
        "response": "op_response",
        "rawRequestHeaders": "op_raw_request_headers",
        "failure": "op_failure",
    }

    #: Finished, failed or disposed: nothing more will be heard of it. On the
    #: class until then, and the event only once somebody waits, so that a
    #: request weighs nothing more for it.
    ended = False
    #: How it ended (`responseEndTiming`, and `failureText` if it failed), for a `__create__` sent after the event that says it.
    outcome: Optional[Dict] = None
    _end_event: Optional[threading.Event] = None
    #: Set when the response arrives or the request ends; made like `_end_event`.
    _answer_event: Optional[threading.Event] = None

    def __init__(self, server, page: "PageDispatcher", params: Dict,
                 redirected_from: Optional["RequestDispatcher"] = None) -> None:
        self.page = page
        self.request_id = params.get("requestId")
        #: The navigation this request BELONGS to, or None when it is not a
        #: document load. ⛔ `NetworkObserver.js` sets it only on the main
        #: document channel, and hands the SAME id to every hop of a redirect
        #: chain, so it identifies a navigation exactly rather than by
        #: heuristic - which is what makes `PageDispatcher.navigation_response`
        #: able to answer `goto` with the response of the document it loaded.
        self.navigation_id = params.get("navigationId")
        #: What went out: the URL, method, headers and body it was made with,
        #: until a route sends it on with others (`overridden`).
        self.url = params.get("url") or ""
        self._headers = _pack_headers(_headers_array(params.get("headers")))
        self.method = params.get("method") or "GET"
        #: For the `__create__`, and dropped with it (`announced`); `sizes()` keeps the length.
        self._post_data = params.get("postData")
        self.post_data_size = _decoded_length(self._post_data)
        self._resource_type = _resource_type(params)
        self.response: Optional["ResponseDispatcher"] = None
        #: Filled by `Network.requestFailed`. ⛔ None until it fails: an
        #: empty string would say "failed for no reason", which is a different
        #: answer from "did not fail".
        self.failure: Optional[str] = None
        #: When it went out (`_said_at`), for the order of `page.requests()`.
        self.started = _said_at(params)
        frame_id = params.get("frameId") or page.frame.frame_id
        self.frame_id = frame_id
        #: Its frame, taken now: `frame_for` never answers with a frame that is gone.
        self._frame = page.frame_for(frame_id)
        self._redirected_from = redirected_from
        super().__init__(server, page)

    def initializer_at_create(self) -> Dict:
        # The hop this one was redirected from is announced first: the client links the two (`redirected_from`, `redirected_to`).
        # Omitted for a hop the registry collected, which the client knows no more.
        before = self._redirected_from
        link = before.channel if before is not None else None
        frame = self._frame.channel
        self.initializer = {
            "url": self.url,
            "method": self.method,
            "headers": _unpack_headers(self._headers),
            # ⛔ OMITTED WHEN ABSENT, never sent as null. The client reads
            # `initializer.get("postData")` and base64-decodes anything that is
            # not None, so a null is harmless today and a raw string would be
            # corruption tomorrow; the driver omits the key entirely and this
            # matches it.
            #
            # ⛔ WHICH ENGINE SENDS IT. A stealth patch dated 2026-08-24
            # stopped reading the body of every POST; through firefox-35 that
            # left `request.post_data` None for every POST, inside a route
            # guard too (oss-invisible/core#90). From firefox-36 to
            # firefox-48 the engine read it only while interception was on, so
            # without a route it was None, like a form sent empty. From
            # firefox-49 it reads every body up to 10 MB, as upstream's does.
            # It is recorded here because this is where somebody will come
            # looking.
            **({"postData": self._post_data}
               if self._post_data is not None else {}),
            "isNavigationRequest": bool(self.navigation_id),
            "resourceType": self._resource_type,
            **({} if self.server._names_a_gone_object(frame) else {"frame": frame}),
            **({"redirectedFrom": link}
               if link is not None and not before.disposed else {}),
            **(self.outcome or {}),
        }
        return self.initializer

    @property
    def raw_headers(self) -> List[Dict[str, str]]:
        return _unpack_headers(self._headers)

    def announced(self) -> None:
        """⛔ THE ANNOUNCEMENT CARRIED THEM AND NOTHING READS THEM AGAIN: the client takes
        a request's headers and POST body (up to 10 MB) from the `__create__`, and the
        server answers `rawRequestHeaders` from `_headers`. A NEW dict, not a pop: the
        message that went up may still be waiting in a queue, and it holds the old one."""
        self.initializer = {k: v for k, v in self.initializer.items()
                            if k not in ("headers", "postData")}
        self._post_data = None
        self._redirected_from = None

    def released(self) -> None:
        self._headers = ()
        self.response = None
        self.end()

    def answered(self, response: "ResponseDispatcher") -> None:
        with _REQUEST_END_LOCK:
            self.response = response
            event = self._answer_event
        if event is not None:
            event.set()

    def end(self) -> None:
        with _REQUEST_END_LOCK:
            self.ended = True
            events = (self._end_event, self._answer_event)
        for event in events:
            if event is not None:
                event.set()

    def ending_page(self) -> "PageDispatcher":
        return self.page

    def wait_end(self, timeout: Optional[float] = None, decided: Optional[Callable[[], None]] = None) -> None:
        """Return once the request has finished or failed, or nothing can say
        so any more (it was disposed, with its page or by the collector, or
        the connection ended), or `timeout` seconds have passed. `decided` is
        said if what ends the wait is the engine's word (`_Decides`)."""
        self._wait_for("_end_event", lambda: self.ended, timeout, decided)

    def wait_response(self, decided: Optional[Callable[[], None]] = None) -> None:
        """Return once the request has its response, or has ended without one
        (`wait_end`)."""
        self._wait_for("_answer_event",
                       lambda: self.ended or self.response is not None, None, decided)

    def _wait_for(self, name: str, already: Callable[[], bool],
                  timeout: Optional[float], decided: Optional[Callable[[], None]] = None) -> None:
        with _REQUEST_END_LOCK:
            if already():
                return
            event = getattr(self, name)
            if event is None:
                event = _Decides()
                setattr(self, name, event)
            event.waits(decided)

        def connection_ended() -> None:      # one per waiter: the listeners are a set
            event.wake()

        conn = self.page.conn
        conn.add_close_listener(connection_ended)
        try:
            waiting.about_to_wait(False)
            event.wait(timeout)
        finally:
            conn.remove_close_listener(connection_ended)

    def overridden(self, params: Dict) -> None:
        """A route sends this request on with the overrides in `params`: from
        here on they are the request's, as in Playwright's server
        (`_applyOverrides`), for `all_headers()` and `sizes()`.

        ⛔ THE ENGINE SAYS NOTHING OF IT: it applies a route's URL as an
        internal redirect, as upstream's does, so this is the one place that
        knows. The response is the new URL's, and a navigation's document
        went there, which is where the lifecycle judges its commit (B326)."""
        if params.get("method"):
            self.method = params["method"]
        if params.get("postData") is not None:
            self.post_data_size = _decoded_length(params["postData"])
        if params.get("headers") is not None:
            headers = _headers_array(params["headers"])
            #: The engine does not take these two off a request whose route
            #: leaves them out (`clearRequestHeaders`): they still go.
            named = {h["name"].lower() for h in headers}
            headers += [h for h in self.raw_headers
                        if h["name"].lower() in ("host", "cookie")
                        and h["name"].lower() not in named]
            self._headers = _pack_headers(headers)
        if params.get("url"):
            self.url = params["url"]
            if self.navigation_id:
                self.page.lifecycle.went_to(self.navigation_id, self.url)

    def op_response(self, params: Dict) -> Any:
        """As Playwright's server (`Request.response`): the answer comes when
        the response arrives, or is null once the request has failed; a page,
        context or browser that goes first is the closed-target error. It
        holds no worker: `response` is not in `AT_ONCE`."""
        with keeping_the_place() as decided:
            self.wait_response(decided)
        response = self.response
        if response is not None:
            return {"response": response.channel}
        # A crash ends the request with the page's disposal, and Playwright's
        # server names the crash (`Page._didCrash`), not the close.
        if self.failure is None and self.page.crashed:
            raise ProtocolException("Page crashed")
        if self.failure is None and (self.disposed or not self.ended):
            raise juggler.TargetClosedError("Target page, context or browser has been closed")
        return {"response": None}

    def op_raw_request_headers(self, params: Dict) -> Any:
        return {"headers": self.raw_headers}

    def op_failure(self, params: Dict) -> Any:
        """⛔ NULL means "it did not fail", and that is a different answer from
        an empty string. `_network.py` reads `errorText` and hands back None
        when there is none, so an empty string here would make every successful
        request look like it failed with a blank reason."""
        return {"error": {"errorText": self.failure} if self.failure else None}


class ResponseDispatcher(_OnDemand):
    TYPE = "Response"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "rawResponseHeaders": "reads what the object already holds: bookkeeping",
        "securityDetails": "reads what the object already holds: bookkeeping",
        "serverAddr": "reads what the object already holds: bookkeeping",
        "httpVersion": "reads what the object already holds: bookkeeping",
    }

    IN_ENGINE_ORDER = frozenset({"body", "sizes"})
    METHODS = {
        "body": "op_body",
        "rawResponseHeaders": "op_raw_response_headers",
        "securityDetails": "op_security_details",
        "serverAddr": "op_server_addr",
        "sizes": "op_sizes",
        "httpVersion": "op_http_version",
    }

    #: The status the engine said; on the class for a response built without one.
    status = 0
    #: Answered with an error status and no body: the engine keeps none for `Network.getResponseBody`.
    empty_body = False

    def ending_page(self) -> "PageDispatcher":
        return self.request.page

    def __init__(self, server, request: RequestDispatcher,
                 params: Dict) -> None:
        self.request = request
        self._headers = _pack_headers(
            _one_per_cookie(_headers_array(params.get("headers"))))
        self.protocol_version = params.get("protocolVersion") or ""
        self.status = params.get("status") or 0
        self.status_text = params.get("statusText") or ""
        #: The body as the engine measured it, from `Network.requestFinished`;
        #: None until then, and for a request that failed.
        self.encoded_body_size: Optional[int] = None
        self._remote = (sys.intern(params.get("remoteIPAddress") or ""),
                        params.get("remotePort") or 0)
        # The certificate the engine read off the channel, or None for a
        # response that did not come over TLS.
        self.security_details = _shared_details(params.get("securityDetails"))
        #: The URL it answered: a route can change the request's afterwards.
        self.url = request.url
        self._from_service_worker = bool(params.get("fromServiceWorker"))
        # ⛔ The parent is the REQUEST, which is where the driver puts it.
        # Unlike the ElementHandle case this one is not load-bearing today -
        # `_network.py` reads its request from the INITIALIZER, not from the
        # tree - but the parentage also decides what a disposal takes with it,
        # and a response outliving its request is not a shape anybody has
        # thought about. Matching the driver costs one word.
        super().__init__(server, request)

    def initializer_at_create(self) -> Dict:
        request = self.request.channel           # announced first: the client reads it out of this initializer
        outcome = self.request.outcome
        self.initializer = {
            "url": self.url,
            "status": self.status,
            "statusText": self.status_text,
            "headers": _unpack_headers(self._headers),
            "request": request,
            "fromServiceWorker": self._from_service_worker,
            # ⛔ EVERY timing field is mandatory and -1 means "did not happen".
            # Leaving one out is a KeyError in `_network.py`; leaving it at 0
            # claims the phase took no time, which is a different lie.
            "timing": {"startTime": 0, "domainLookupStart": -1,
                       "domainLookupEnd": -1, "connectStart": -1,
                       "secureConnectionStart": -1, "connectEnd": -1,
                       "requestStart": -1, "responseStart": -1},
            # The request finished before anybody heard of this response: no event will say it, so `finished()` learns it here.
            **({"finished": True} if outcome is not None and "failureText" not in outcome else {}),
        }
        return self.initializer

    @property
    def raw_headers(self) -> List[Dict[str, str]]:
        return _unpack_headers(self._headers)

    @property
    def remote(self) -> Dict[str, Any]:
        return {"ipAddress": self._remote[0], "port": self._remote[1]}

    def announced(self) -> None:
        """The client took the headers and the timing from the `__create__` (a new dict,
        not a pop: see `RequestDispatcher.announced`)."""
        self.initializer = {k: v for k, v in self.initializer.items()
                            if k not in ("headers", "timing")}

    def released(self) -> None:
        self._headers = ()
        self.security_details = None

    def op_body(self, params: Dict) -> Any:
        """The response body, base64, straight from the engine.

        This raised unconditionally between 2026-08-24 and 2026-08-30, because
        `Network.getResponseBody` had been removed from Juggler while trimming
        it. The command is back, and so is this. Reported from outside by
        someone identifying protection vendors from three signals - URL,
        headers, and the body of the scripts - who was left with two.

        ⛔ ONE KEY, and it has to be one. `_connection.py` asserts
        `len(result) == 1` and returns that value unwrapped, so the engine's
        second field cannot be forwarded even though it is the more
        interesting of the two.
        """
        page = self.request.page

        # A multipart/x-mixed-replace document: the engine keeps no copy of its parts, and its response may never end.
        if self.request.navigation_id and any(
                h["name"].lower() == "content-type"
                and h["value"].split(";")[0].strip().lower() == "multipart/x-mixed-replace"
                for h in self.raw_headers):
            raise ProtocolException(
                "response.body() is not available for a multipart/x-mixed-replace document: the engine does not keep "
                "its parts. When the parts are HTML, the page on show is the last one: read it with page.content(), or "
                "frame.content() in a frame.")

        # ⛔ THE ENGINE ONLY HAS THE BODY ONCE THE REQUEST HAS FINISHED, and
        # `response.body()` upstream does not wait, so calling it from a
        # `page.on("response")` handler is a race that the caller cannot see
        # and cannot fix. It bites the MAIN DOCUMENT almost every time and
        # subresources almost never, because the document is still streaming
        # when its response event fires: measured on a three-request page,
        # the JSON and the script came back and the document answered
        # `Request "17" is not found`.
        #
        # No time limit, as in Playwright: a response that streams for longer than
        # any number of seconds is still read at its end. The wait also ends when
        # the request can no longer end (its page is gone, or the connection).
        self.request.wait_end()
        # The serie's refusal, with its words: a redirect has no body to hand out.
        if 300 <= self.status <= 399:
            raise ProtocolException("Response body is unavailable for redirect responses")
        if self.empty_body:
            return {"binary": ""}
        rid = self.request.request_id

        # ⛔ `page.send`, NOT `page.conn.send`: the command lives on
        # PageHandler, so it is scoped to a SESSION. Sent without one the
        # engine answers `Handler for does not implement method
        # "Network.getResponseBody"` - with a blank where the session should
        # be, which reads like a missing handler and is really a missing
        # address. The route commands next door live on PageHandler too, and
        # `RouteDispatcher._send` uses `page.send` for the same reason.
        answer = page.send(
            "Network.getResponseBody", {"requestId": rid}) or {}
        if answer.get("evicted"):
            # An answer with no body and no Content-Length gave way to the engine's error page, and the engine dropped
            # the body it held with the document.
            if page.lifecycle.answered_empty(rid):
                return {"binary": ""}
            # ⛔ The reason the old refusal existed, kept for the one case
            # where it is still true: this body really is gone. The engine
            # caps storage at 100 MB per tab and a tenth of that per response,
            # and evicts oldest-first past the cap. Handing back an empty
            # string would read as an empty page rather than a dropped body,
            # which is the same lie the removal note warned about.
            raise ProtocolException(
                "response.body() is not available: the engine evicted this "
                "body to stay under its response-storage cap (100 MB per tab, "
                "10 MB per response). Read the body sooner, or fetch the URL "
                "again if it is still there")
        return {"binary": answer.get("base64body") or ""}

    def op_raw_response_headers(self, params: Dict) -> Any:
        return {"headers": self.raw_headers}

    def op_http_version(self, params: Dict) -> Any:
        """⛔ Juggler sends it on `requestFinished`, not on `responseReceived`,
        so a response asked before the request finished does not know yet. It
        answers what it has - the alternative is blocking a property read on a
        network event that may never come."""
        return {"value": self.protocol_version or "unknown"}

    def op_security_details(self, params: Dict) -> Any:
        """⛔ THIS ANSWERED None FOR EVERY RESPONSE, HTTPS INCLUDED, which a
        script reads as "not over TLS": a value, not a refusal. The engine sent
        `securityDetails: null` from 2026-08-24 through firefox-48, and this
        answer was written against that. The engine after firefox-48 reports
        the certificate as upstream does; this hands on whatever the engine
        sent, so an engine that still sends null answers None, as before."""
        return {"value": self.security_details}

    def op_server_addr(self, params: Dict) -> Any:
        return {"value": self.remote if self.remote["ipAddress"] else None}

    def op_sizes(self, params: Dict) -> Any:
        """⛔ THIS ANSWERED FOUR ZEROS, which a caller reading a bandwidth or
        a cost budget cannot tell from an empty exchange (#387).

        As Playwright's server, it answers once the request has finished or
        failed: before that nobody has the size of the body, and
        Content-Length or 0 would be a number made up. The wait holds no
        worker: `sizes` is not in `AT_ONCE`."""
        with keeping_the_place() as decided:
            if not self.request.ended:
                self.request.wait_end(decided=decided)
        return self._sizes()

    def _sizes(self) -> Dict:
        """The four fields of the protocol. Firefox does not count header
        bytes, so they are computed with Playwright's arithmetic
        (`network.ts`): the request line is 4 bytes of separators plus the
        method, the URL pathname and 8 for the HTTP version; every header
        adds `len(name) + len(value) + 4`; the response line adds 8 for the
        version, 3 for the status code, the status text and a closing 2.
        The body is what the engine measured; a request that failed has no
        measure, and its body is Content-Length, or 0."""
        request = self.request
        request_headers_size = (
            4 + len(request.method) + len(urlsplit(request.url).path or "/") + 8
            + sum(len(name) + len(value) + 4 for name, value in request._headers))
        response_headers_size = (
            4 + 8 + 3 + len(self.status_text)
            + sum(len(name) + len(value) + 4 for name, value in self._headers) + 2)
        body_size = self.encoded_body_size
        if body_size is None:
            length = next((value for name, value in self._headers
                           if name.lower() == "content-length"), "")
            body_size = int(length) if length.isascii() and length.isdigit() else 0
        # Looked at after the reading: a page that closed meanwhile has let
        # the headers go, and a connection that ended leaves no end.
        if request.disposed or not request.ended:
            raise juggler.TargetClosedError(
                "Target page, context or browser has been closed")
        return {"sizes": {"requestBodySize": request.post_data_size,
                          "requestHeadersSize": request_headers_size,
                          "responseBodySize": body_size,
                          "responseHeadersSize": response_headers_size}}


#: Where `RouteDispatcher.send_now` collects the answer `_send` makes for its command; None for a call answered where it runs.
_REPLY_LATER: contextvars.ContextVar = contextvars.ContextVar("juggler_reply_later", default=None)


class RouteDispatcher(Dispatcher):
    """One intercepted request, waiting for the caller to decide.

    ⛔ A ROUTE THAT IS NEVER ANSWERED HANGS THE PAGE, and it hangs it silently.
    The request sits held in the network layer; nothing errors, the page simply
    never finishes loading, and the failure surfaces as a timeout on whatever
    the caller does next. Playwright's client answers automatically when no
    handler matches - that safety net only works if this object reaches it,
    which is why the `route` event is emitted the instant the request is
    intercepted and never lazily.
    """

    TYPE = "Route"
    #: Every answer is WRITTEN by the worker that takes it, in the client's order, and its reply is said by the reader when the engine
    #: answers (`Dispatcher.SENT_AT_ONCE`, `AnsweredByTheReader`).
    SENT_AT_ONCE = {
        "abort": "releases the held request: what the waiting navigations wait for, never queued behind them, never overtaken by a close",
        "continue": "releases the held request: what the waiting navigations wait for, never queued behind them, never overtaken by a close",
        "fulfill": "releases the held request: what the waiting navigations wait for, never queued behind them, never overtaken by a close",
        "redirectNavigationRequest": "releases the held request: what the waiting navigations wait for, never queued behind them, never "
                                     "overtaken by a close",
    }

    METHODS = {
        "abort": "op_abort",
        "continue": "op_continue",
        "fulfill": "op_fulfill",
        "redirectNavigationRequest": "op_redirect",
    }

    def __init__(self, server, request: "RequestDispatcher") -> None:
        self.request = request
        self.answered = False
        super().__init__(server, request.page, {"request": request.channel})

    def ending_page(self) -> "PageDispatcher":
        return self.request.page

    def send_now(self, method: str, params: Dict) -> "AnsweredByTheReader":
        """Run by the worker: what `_send` makes of the call is handed back, and it writes the command as it begins, on this worker."""
        rest: List[AnsweredByTheReader] = []
        token = _REPLY_LATER.set(rest)
        try:
            self.call(method, params)
        finally:
            _REPLY_LATER.reset(token)
        return rest[0]

    def _send(self, command: str, params: Dict) -> Any:
        if self.answered:
            raise ProtocolException(
                "this route was already answered: a request can be aborted, "
                "continued or fulfilled exactly once")
        self.answered = True
        params = dict(params)
        params["requestId"] = self.request.request_id
        # ⛔ ON THE PAGE'S SESSION. The three interception commands are
        # `Network.*`, which Juggler serves per page; sent on the browser
        # session they came back "Handler for does not implement method", the
        # held request was never released and the page hung on its first
        # request. Every route that ever reached a handler failed this way.
        # ⛔ THE ANSWER TO A REQUEST THE BROWSER HAS ALREADY CLOSED IS NOT AN ERROR. The page cancels requests while a route is
        # deciding (a fetch aborted, an image replaced, an iframe removed, a beacon with its document): the engine takes
        # the request out of its held set at once, and the late `continue`/`abort`/`fulfill` meets "Cannot find request".
        # Stock Playwright sends these commands as may-fail and tells the client nothing (`sendMayFail`). Ours passed the
        # error up; the client kept it as the error of the whole connection and raised it on the NEXT route command,
        # which was never sent: its request stayed held in the engine, its handler failed too, and so on down the page
        # (measured on a real news page: six held requests in a row, one a beacon, networkidle never).
        # ⛔ EVERY protocol error of the three commands, not one wording of it. The engine says "Cannot find request" when
        # the request left its held set first, and "NS_BINDING_ABORTED [nsIInterceptedChannel.resetInterceptionWithURI]"
        # when the channel was cancelled while the answer was on its way: the same event, two messages. Stock's
        # `sendMayFail` swallows both, and a list of the wordings we have met would fail on the next one.
        rest = _REPLY_LATER.get()
        page = self.request.page
        if rest is not None:
            write = functools.partial(page.conn.send_async, command, params, session=page.session)
            rest.append(AnsweredByTheReader(self.server, self, write))
            return None
        try:
            result = page.send(command, params)
        except juggler.ProtocolError:
            result = None
        except juggler.TargetClosedError:
            result = None            # the page went away: nothing is held any more
        self.dispose()
        return result

    def op_abort(self, params: Dict) -> Any:
        """⛔ The error code travels: `NS_ERROR_ABORT` and `NS_ERROR_FAILURE`
        are not the same thing to a page that inspects the failure, and
        collapsing every reason into one is the sort of flattening a detector
        can read.

        ⛔ AND A `route.abort()` WITH NO CODE IS "failed", as Playwright's own
        server has it (`errorCode || "failed"`), which the engine turns into
        `NS_ERROR_FAILURE`. This defaulted to "aborted", so the navigation
        failed with `NS_ERROR_ABORT` where Playwright's Firefox says
        `NS_ERROR_FAILURE` (B325)."""
        return self._send("Network.abortInterceptedRequest",
                          {"errorCode": params.get("errorCode") or "failed"})

    def op_continue(self, params: Dict) -> Any:
        payload = only_set({
            "url": params.get("url"),
            "method": params.get("method"),
            "headers": _headers_array(params.get("headers"))
                       if params.get("headers") is not None else None,
            "postData": params.get("postData"),
        })
        # ⛔ BEFORE THE COMMAND: a URL of another protocol (`file:` for an `http:` request) takes the engine down with it. Stock's server
        # refuses it with this sentence, and the route stays unanswered, so the handler can still answer it.
        new_url = params.get("url")
        if new_url and urlsplit(new_url).scheme != urlsplit(self.request.url).scheme:
            raise ProtocolException("New URL must have same protocol as overridden URL")
        # Before the command, not after: the document may commit before its
        # reply is read, and the lifecycle judges the commit by this.
        self.request.overridden(params)
        return self._send("Network.resumeInterceptedRequest", payload)

    def op_fulfill(self, params: Dict) -> Any:
        """⛔ THE BODY IS BASE64 ON THE WIRE, always. The client already
        encodes it and names the field `body` with `isBase64` beside it;
        Juggler wants `base64body`. Handing over the raw string produces a page
        whose bytes are the base64 TEXT, which renders as gibberish rather than
        failing."""
        body = params.get("body")
        if body is not None and not params.get("isBase64"):
            import base64 as _b64
            body = _b64.b64encode(str(body).encode("utf-8")).decode("ascii")
        headers = _headers_array(params.get("headers"))
        return self._send("Network.fulfillInterceptedRequest", only_set({
            "status": params.get("status") or 200,
            "statusText": params.get("statusText") or status_text(params.get("status") or 200),
            "headers": headers + self._cors_headers(headers),
            "base64body": body,
        }))

    def _cors_headers(self, headers: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """What Playwright's server adds after the caller's headers to a fulfilled answer (`_maybeAddCorsHeaders`), so that a mock
        is read by a page of another origin: nothing unless the request says an `Origin`, its URL is http(s) of another origin, and
        the caller did not write `access-control-allow-origin` itself."""
        origin = next((h["value"] for h in self.request.raw_headers if h["name"].lower() == "origin"), None)
        if not origin:
            return []
        url = urlsplit(self.request.url)
        if not url.scheme.startswith("http") or url.scheme + "://" + url.netloc.rpartition("@")[2] == origin.strip():
            return []
        if any(h["name"] == "access-control-allow-origin" for h in headers):
            return []
        return [{"name": "access-control-allow-origin", "value": origin},
                {"name": "access-control-allow-credentials", "value": "true"},
                {"name": "vary", "value": "Origin"}]

    def op_redirect(self, params: Dict) -> Any:
        # A redirect may go from `http` to `https` (a recorded one does); to any other protocol it is the command of `op_continue`.
        scheme = urlsplit(params["url"]).scheme
        if scheme not in ("http", "https", urlsplit(self.request.url).scheme):
            raise ProtocolException("New URL must have same protocol as overridden URL")
        return self._send("Network.resumeInterceptedRequest",
                          {"url": params["url"]})




# ── page ────────────────────────────────────────────────────────────────────
class _Adoption:
    """ONE ENGINE TARGET ON ITS WAY TO THE CLIENT: the single record of where it is, and the only thing an event about it may change.

    attached  - the engine said `Browser.attachedToTarget`; nothing is built yet
    building  - the adoption thread is making the `PageDispatcher` (init scripts, replay, the main frame)
    waiting   - the page is built and waits for the engine's `Page.ready` (a popup: for as long as the engine takes)
    announced - the client was told of the page (`page` event); it lives in the registries

    and `gone`, set by the engine's `Browser.detachedFromTarget` AT ANY MOMENT, whatever the state.

    ⛔ THE INVARIANT, which `test_every_order_of_the_events_of_a_popup_gives_one_page_event` proves over EVERY order of attach, frame,
    commit, ready, detach and of the adoption's own steps: a target that was attached and is not a page a caller asked for gives the client
    EXACTLY ONE `page` event, at its ready or at its disappearance (and its close right after, if it disappeared), unless its context began to
    close first. The adoption never decides alone that a target is lost: every wait it makes looks at `gone`, every command it sends that finds
    the session gone ends in the same place as a detach. This replaces four patches of the same race (a detach before the ready, during
    the build, between the build and the wait, and a command answered 'cannot find session').
    """

    __slots__ = ("target_id", "opener", "context_id", "requested", "state", "gone", "gone_before_close", "page", "session", "trace", "t0", "downloads")

    #: What the engine says about a target that the trace keeps (the events of its page's birth and of its disappearance).
    TRACED = ("Page.frameAttached", "Page.navigationStarted", "Page.navigationCommitted", "Page.navigationAborted",
              "Page.ready", "Page.frameDetached", "Browser.detachedFromTarget")

    def __init__(self, target_id: str, opener: Optional["PageDispatcher"], context_id: Optional[str] = None,
                 session: Optional[str] = None) -> None:
        self.target_id = target_id
        self.opener = opener
        self.context_id = context_id
        self.session = session
        #: ⛔ A SHORT TRACE OF THE TARGET, IN MEMORY: what the engine said and what the adoption did, with the milliseconds since the attach.
        #: It costs a list of at most 60 short strings per target in flight and nothing afterwards; it is written in the warning and in the
        #: error when a popup is not announced or is dropped, so that a red run on a machine nobody can look at explains itself (the order
        #: of the events is what decides the outcome of an adoption).
        self.t0 = time.monotonic()
        self.trace: List[str] = ["attached +0ms"]
        #: The `download` events for the opener of a tab not announced yet, in order: said right after the `page` event of the tab, as
        #: Playwright's server says them (the popup is reported, then the download of the opener).
        self.downloads: List = []
        self.requested: Optional[bool] = None
        self.state = "attached"
        self.gone = False
        self.gone_before_close = False
        self.page: Optional["PageDispatcher"] = None

    def note(self, what: str) -> None:
        if len(self.trace) < 60:
            self.trace.append("%s +%dms" % (what, int((time.monotonic() - self.t0) * 1000)))

    def trace_text(self) -> str:
        return "events of the target: " + ", ".join(self.trace)


def _with_trace(failure: BaseException, trace: str) -> BaseException:
    """The same failure, its message followed by the trace of the target (the class is kept when it can be built from a message)."""
    if trace in str(failure) or "events of the target" in str(failure):
        return failure
    try:
        return type(failure)("%s [%s]" % (failure, trace))
    except Exception:
        return RuntimeError("%s [%s]" % (failure, trace))


#: The key of a context's `viewport` that says the size is only the one the core declares for the main window (`context_geometry`), not one
#: the user chose. The session puts it on its default context options (`_default_context_kwargs`); a viewport the user passes has no such
#: key, so it replaces the declared one whole. It travels to the engine as `isDeclaredDefault` of `Browser.setDefaultViewport`, where a popup
#: that names no size is then left to its own window; it never reaches the client (`_viewport_as_told`).
DECLARED_VIEWPORT_KEY = "isDeclaredDefault"


def declared_viewport(viewport: Dict[str, Any]) -> Dict[str, Any]:
    """`viewport` (the core's `{"width", "height"}`) marked as the declared default of the session."""
    return dict(viewport, **{DECLARED_VIEWPORT_KEY: True})


def _viewport_is_declared(viewport: Optional[Dict[str, Any]]) -> bool:
    return bool(viewport and viewport.get(DECLARED_VIEWPORT_KEY))


#: The keys of a context's declared geometry that a context with NO viewport emulation does not get: in Playwright `no_viewport=True` means no pin, so the
#: window keeps its own size (the engine gives the real window the declared frame and maximizes it). The ONE list of the three paths that merge the
#: declared defaults into a context: the in-process launchers (`merged_context_kwargs`), the served browser (`remote.py`) and the engine commands
#: (`_apply_context_options`).
NO_VIEWPORT_DROPS = ("viewport", "screen")


#: The keys of the session's declared defaults that are the LAUNCH'S EXIT's facts, not the machine's: the language, the zone and the position
#: follow the exit the page leaves by. A context with a proxy of its own leaves by another exit, so these are not merged into it: they are
#: the exit of THAT proxy's (`own_proxy_context`), and what the caller wrote for the context is all that is left of them.
EXIT_DEFAULTS = ("locale", "timezoneId", "timezone_id", "geolocation")


def context_defaults_for(defaults: Dict[str, Any], no_viewport: Any, own_proxy: Any = None) -> Dict[str, Any]:
    """The session's declared context defaults for a context that asks for `no_viewport` (Playwright's `noViewport` / `noDefaultViewport`) or not,
    and for a context that has a proxy of its own (`own_proxy`: the `proxy` the caller wrote) or not: the language, the zone and the position of
    the launch's exit are not the defaults of a context behind another exit (`EXIT_DEFAULTS`)."""
    drops = (() if not no_viewport else NO_VIEWPORT_DROPS) + (EXIT_DEFAULTS if own_proxy else ())
    return {key: value for key, value in defaults.items() if key not in drops}


def merged_context_kwargs(defaults: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    """The keywords a `new_context` / `new_page` is made with: the declared defaults (none of the pinned geometry under `no_viewport=True`), then the user's."""
    merged = context_defaults_for(defaults, user.get("no_viewport"), user.get("proxy"))
    merged.update(user)
    return merged


def _context_has_no_viewport(options: Dict[str, Any]) -> bool:
    """Whether the context was made with `no_viewport=True` (the client says it as `noDefaultViewport`): its pages are not pinned."""
    return bool(options.get("noDefaultViewport"))


def _viewport_as_told(viewport: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The size the client is told: the width and the height, never the mark."""
    if not viewport:
        return None
    return {"width": viewport["width"], "height": viewport["height"]}


class BindingCallDispatcher(Dispatcher):
    """One call of an exposed function, waiting for the client's answer.

    The client runs the Python function and sends `resolve` or `reject`; the engine settles the promise the page is holding,
    in the context the call came from (`Runtime.deliverBindingResult`, see `_bindings`)."""

    TYPE = "BindingCall"
    IN_ENGINE_ORDER = frozenset({"resolve", "reject"})
    METHODS = {"resolve": "op_resolve", "reject": "op_reject"}

    def ending_page(self) -> "PageDispatcher":
        return self.page

    def __init__(self, server, page: "PageDispatcher", frame: "FrameDispatcher", context_id: str,
                 name: str, seq: int, args: List[Any]) -> None:
        self.page = page
        self.context_id = context_id
        self.seq = seq
        # The engine says the arguments in the shape the client reads them (`parse_result`): nothing to translate here.
        super().__init__(server, page, {"frame": frame.channel, "name": name, "args": args})

    @staticmethod
    def _deliver(page: "PageDispatcher", context_id: str, seq: int, answer: Dict) -> None:
        """`answer` is `{"result": spec}` or `{"error": {"name", "message"}}`."""
        try:
            page.send("Runtime.deliverBindingResult", dict(answer, executionContextId=context_id, seq=seq), timeout=10.0)
        except Exception:
            pass            # the document left (or is in the back-forward cache): nobody is waiting for the answer

    def op_resolve(self, params: Dict) -> Any:
        """The answer goes to the page as Playwright's goes: a Date is a Date and a NaN is a NaN, made of the page's own objects.

        ⛔ AN ANSWER THIS CANNOT DELIVER REJECTS THE PAGE'S PROMISE WITH THE REASON, and does not leave it waiting for ever: a
        JSHandle (its object lives in the caller's world, the answer is read in the page's own)."""
        try:
            answer = {"result": Argument.answer_spec(params.get("result"))}
        except Exception as failure:
            answer = {"error": {"name": "Error", "message": str(failure) or "binding failed"}}
        self._deliver(self.page, self.context_id, self.seq, answer)
        self.dispose()
        return None

    def op_reject(self, params: Dict) -> Any:
        """The page's promise rejects with an Error of the page carrying the name and the message of the caller's, as
        Playwright's does, and no stack: Playwright gives the page the caller's traceback as its `stack`, with the names of
        the driver's files in it."""
        error = (params.get("error") or {}).get("error") or {}
        self._deliver(self.page, self.context_id, self.seq,
                      {"error": {"name": error.get("name") or "Error", "message": error.get("message") or ""}})
        self.dispose()
        return None


class PageDispatcher(Dispatcher):
    TYPE = "Page"
    #: True for a popup until the engine says its `Page.ready`: its initial about:blank is not told to the client before then
    #: (`say_initial_commit`). A page a caller asked for (`newPage`) never holds it.
    _holds_initial_commit = False
    #: A popup's main frame as it was when the engine said its `Page.ready` (url, name, last commit, load states): the document the
    #: client has at the `page` event. None until then, and for a page a caller asked for.
    _birth_document: Optional[SimpleNamespace] = None
    #: The navigations and load states of that frame since it went on to another document or address, while the client has not the
    #: page: `announce` says them after `page`. None while it has not gone on.
    _said_after_birth: Optional[List] = None
    #: No hand until `_build` gives it one: a page without it acts as the
    #: caller wrote.
    pointer: Optional[Pointer] = None
    #: Its content process crashed (`Page.crashed`).
    crashed = False
    #: When `clear_console_messages()` and `clear_page_errors()` last ran: a `late` entry said before that was cleared with the rest.
    _console_cleared_at = 0.0
    _error_cleared_at = 0.0
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "screencastFrameAck": "answers nothing: bookkeeping",
        "__waitInfo__": "answers nothing: bookkeeping",
        "clearConsoleMessages": "clears a log held here: bookkeeping",
        "clearPageErrors": "clears a log held here: bookkeeping",
        "updateSubscription": "writes what the page listens for and the file chooser interception, and does not wait for the answers",
        "emulateMedia": "one engine command of the parent process",
        "setNetworkInterceptionPatterns": "one engine command of the parent process (the interception switch)",
    }
    SENT_AT_ONCE = {
        "close": "Page.close is written on the worker that takes it, without waiting for a thread of the pool: it leaves at once also "
                 "when no thread of the pool gets the processor",
    }

    IN_ENGINE_ORDER = frozenset({
        "close", "goBack", "goForward", "reload",
        "setViewportSize", "emulateMedia", "screenshot", "screencastStart", "bringToFront", "exposeBinding",
        "requestGC", "webStorageItems", "webStorageGetItem", "webStorageSetItem", "webStorageRemoveItem",
        "webStorageClear", "runBeforeUnload", "addInitScript", "setNetworkInterceptionPatterns", "screencastStop",
        "addScriptTag", "addStyleTag", "mouseMove", "mouseDown", "mouseUp", "mouseClick", "mouseWheel", "keyboardDown",
        "keyboardUp", "keyboardPress", "keyboardType", "keyboardInsertText"
    })
    METHODS = {
        "screencastFrameAck": "op_noop",
        "mouseMove": "op_mouse_move",
        "mouseDown": "op_mouse_down",
        "mouseUp": "op_mouse_up",
        "mouseClick": "op_mouse_click",
        "mouseWheel": "op_mouse_wheel",
        "keyboardDown": "op_key_down",
        "keyboardUp": "op_key_up",
        "keyboardPress": "op_key_press",
        "keyboardType": "op_key_type",
        "keyboardInsertText": "op_key_insert",
        "close": "op_close",
        "goBack": "op_go_back",
        "goForward": "op_go_forward",
        "reload": "op_reload",
        "updateSubscription": "op_update_subscription",
        "setViewportSize": "op_set_viewport_size",
        "emulateMedia": "op_emulate_media",
        "screenshot": "op_screenshot",
        "screencastStart": "op_screencast_start",
        "screencastStop": "op_screencast_stop",
        "bringToFront": "op_bring_to_front",
        "exposeBinding": "op_expose_binding",
        "touchscreenTap": "op_touchscreen_tap",
        "requests": "op_requests",
        "__waitInfo__": "op_noop",
        "requestGC": "op_request_gc",
        "addScriptTag": "op_add_script_tag",
        "addStyleTag": "op_add_style_tag",
        "consoleMessages": "op_console_messages",
        "pageErrors": "op_page_errors",
        "clearConsoleMessages": "op_clear_console_messages",
        "clearPageErrors": "op_clear_page_errors",
        "webStorageItems": "op_storage_items",
        "webStorageGetItem": "op_storage_get",
        "webStorageSetItem": "op_storage_set",
        "webStorageRemoveItem": "op_storage_remove",
        "webStorageClear": "op_storage_clear",
        "runBeforeUnload": "op_run_before_unload",
        "addInitScript": "op_add_init_script",
        "setNetworkInterceptionPatterns": "op_set_interception",
    }

    @property
    def injected(self) -> "InjectedScript":
        """The scripts of this page, naming test ids by the context's `set_test_id_attribute` name. The name is handed over here, on
        use, because the command that changes it is sent with no reply and only stores it."""
        name = getattr(getattr(self, "context", None), "test_id_attribute", None)
        if isinstance(name, str):
            self._injected.set_test_id_attribute(name)
        return self._injected

    @injected.setter
    def injected(self, value: "InjectedScript") -> None:
        self._injected = value

    def __init__(self, server, context: "BrowserContextDispatcher",
                 session: str, target_id: str, number: int,
                 opener: Optional["PageDispatcher"] = None, is_gone=None,
                 hold_initial_commit: bool = False, popup: bool = False) -> None:
        self.context = context
        #: A page the engine opened by itself (`window.open`, `target=_blank`), not one a caller asked for. Its construction has no bound
        #: of its own: every wait of it ends with the engine's answer, the end of the target or a closed pipe, as Playwright's does.
        self._popup = popup
        #: Whether the engine has taken the target away (the adoption's record says so): every wait of the build looks at it.
        self._is_gone = is_gone or (lambda: False)
        self._holds_initial_commit = hold_initial_commit
        #: True while `page.route()` holds this page's requests. The context
        #: keeps its own flag: a request is offered to the page's handlers
        #: first, and the client falls through to the context's.
        self.intercepting = False
        self.session = session
        self.target_id = target_id
        #: ⛔ THIS PAGE'S NUMBER IN THE SESSION, GIVEN, NOT COUNTED: the one
        #: the client reserved at the `new_page()` call, or for a page the
        #: site opened the one `_behaviour.popup_number` derives from its
        #: opener (see `BrowserDispatcher._spawn_adoption`). Every act of the
        #: page draws under it, and it travels to the client in the
        #: initializer so the cursor draws under the same one.
        self.number = number
        #: How many pages the site has opened from this one, which is the
        #: rank of the next one among them. Moved only under the browser's
        #: `_targets_lock`, on the reader thread, in the engine's order.
        self.popups_opened = 0
        # ⛔ The once-guard for `announce_closed` lives under this lock, not
        # in a bare attribute: the close arrives on up to four threads
        # (`op_close`, the reader's detach, an adoption finishing early, a
        # context closing underfoot) and check-then-set without it emits
        # `close` twice when the two interleave between the test and the set.
        # Re-entrant: it is also the gate of this page's events (`_deliver`),
        # and an event whose handling ends the page closes it from inside.
        self._close_lock = threading.RLock()
        self._announced_closed = False
        self._visit = context.visit
        #: Set when this page is over: announced closed (`announce_closed`), or its engine's detach arrived while the target was still
        #: being adopted (`BrowserDispatcher._handle_detach`), or the connection to the engine ended (`op_close`). `op_close` waits on it.
        self._ended = threading.Event()
        # The id Juggler gave the running screencast, or None. One per page,
        # because the engine holds one capture sink per window.
        self._screencast_id: Optional[str] = None
        # ⛔ THE THREE FIELDS BELOW ARE ONE STATE AND MOVE TOGETHER, under
        # `_screencast_lock`: the id, whether a start is still waiting for its
        # reply, and the frame that came in during that wait. The frames
        # arrive on the reader thread and the start/stop on a worker, and the
        # engine lets ONE frame be in flight until it is acknowledged, so a
        # frame the handler cannot acknowledge ends the stream for good (see
        # `_on_screencast_frame`).
        self._screencast_lock = threading.Lock()
        self._screencast_starting = False
        self._screencast_early: Optional[Dict] = None
        # ⛔ A STOP DURING A START (see `op_screencast_start`). `op_screencast_stop`
        # waits on this condition, built on the lock above, until the start has
        # ended; `_stop_screencast` cannot wait (it can run on the reader thread,
        # the one that delivers the start's reply), so it leaves the flag and the
        # start stops the engine's screencast itself.
        self._screencast_stop_pending = False
        self._screencast_changed = threading.Condition(self._screencast_lock)
        conn = context.browser.conn
        # ⛔ THIS PAGE'S OWN EVENTS ARE HELD FROM HERE, not dropped. A page the
        # SITE opened has usually sent its document request, and often had the
        # response, before this object exists: the replay below hands those to
        # the lifecycle and the injected script, which ignore the network, and
        # the ones arriving between the replay and `_install_events` went to
        # nobody. Measured 2026-10-04 on firefox-35: for a `window.open` and a
        # `target=_blank` popup `context.on("request")`/`("response")` saw the
        # stylesheet, the image and the favicon, and never the document itself
        # - the response a PDF opened in a new tab lives in. The subscriber is
        # registered BEFORE the replay, so the buffered events reach it too,
        # and it holds rather than handles until the channel exists. The idea
        # and its de-duplication are richardpowellus's, from #268.
        #
        # ⛔ AFTER THE LIFECYCLE AND THE INJECTED SCRIPT, NOT BEFORE THEM. The
        # connection calls its subscribers in the order they registered, and
        # this page's handler reads what those two already learned from the
        # same event: registered first, a child frame's `frameAttached` reached
        # the page before the lifecycle knew the frame, and the frame came out
        # with no parent (`test_nested_frame_actions`, two failures, measured
        # 2026-10-04). What matters for the hold is only that it precedes the
        # replay.
        self._held: Optional[List] = []
        self._held_lock = threading.Lock()
        self._frames_lock = threading.RLock()
        #: The events that did not fit in the hold (`HELD_CAP`): counted, and said once when the hold ends (`_install_events`).
        self._held_dropped = 0
        #: ⛔ THE `domcontentloaded` AND `load` OF A POPUP THAT ARE SAID BEFORE IT IS ANNOUNCED. The page is built at once and announced when
        #: the engine says Page.ready, which is also when its document commits, so the document may have loaded before the client hears
        #: of the page: a `page.on("load")` registered in the handler of the `page` event would never fire. Playwright's own page is
        #: reported after its ready and the listener hears the load. Those two states are said again right after the announcement, in
        #: their order (the first time they set the state the client reads, so `wait_for_load_state` returns at once).
        self._announce_lock = threading.RLock()
        self._announced = False
        self._said_before_announcement: List = []
        #: The page errors and the console messages said before the page is announced, for `announce` to tell the client after `page`.
        self._unsaid_errors: List = []
        self._unsaid_console: List = []
        # ⛔ SUBSCRIBE AND BE HANDED THE MISSED EVENTS IN ONE STEP, with the events of the sessions held (`events_gate`): an event the
        # engine's reader delivers between the subscription and the replay would reach the lifecycle BEFORE the older ones the replay
        # brings, and the lifecycle would end at the older state (a popup at about:blank after its destination committed). Nothing in the
        # step waits for an event or a reply: the readers are subscribed, the buffer is handed over, the gate opens.
        try:
            with context.browser.events_gate():
                self.lifecycle = Lifecycle(conn, session)
                self.lifecycle.context_listens(context.listened)
                self._injected = InjectedScript(conn, session)
                conn.add_listener(self._route_juggler_event)
                # ⛔ THE EVENTS THIS PAGE ALREADY MISSED, handed over now that the two things that need them exist. `Page.frameAttached` and
                # the `Runtime.executionContextCreated` pair are sent by the browser BEFORE the `Browser.newPage` reply that told us which
                # session to build this object for, so without the replay the lifecycle waits twenty seconds for a main frame that was
                # announced before it was born.
                #
                # ⛔ AND IT DELIBERATELY DOES NOT REACH `_on_juggler_event`, which is not wired yet and cannot be: that handler emits on
                # `self.channel`, and the channel does not exist until `super().__init__` has run, which needs the main frame this replay
                # is what delivers. The events that precede a page describe its birth, and the initializer built below carries that - the
                # main frame is in it by name. (The page's own listener holds them: `_held`.)
                self.replayed_events = context.browser.replay(session, conn.dispatch_event)
        except BaseException:
            conn.remove_listener(self._route_juggler_event)
            for part in ("lifecycle", "injected"):
                try:
                    getattr(self, part).detach()
                except Exception:
                    pass
            raise
        try:
            self._build(server, context, session, conn, opener)
        except BaseException:
            # A popup can be gone before its main frame is announced: the
            # three subscribers registered above must not outlive the attempt.
            conn.remove_listener(self._route_juggler_event)
            self.lifecycle.detach()
            self.injected.detach()
            raise

    def _main_frame_unless_gone(self) -> str:
        """The main frame id, waiting for the engine to announce it - for as long as the target exists. A tab that is closed before the
        engine announced its frame (a download's) never will: the wait ends at once and a frame of our own name keeps the object whole."""
        waited = 0.0
        while True:
            try:
                return self.lifecycle.wait_for_main_frame(timeout=0.1)
            except TimeoutError:
                waited += 0.1
                if self._is_gone():
                    self.gone_while_building = True
                    return "gone-" + str(self.target_id)
                if waited >= 20.0 and not self._popup:
                    raise

    def _build(self, server, context: "BrowserContextDispatcher",
               session: str, conn, opener: Optional["PageDispatcher"]) -> None:
        """The rest of the construction, under `__init__`'s cleanup."""
        # ⛔ NOTHING HERE ASKS THE PAGE FOR AN ANSWER. A popup whose inline script opens a prompt answers no command until
        # the prompt is closed, and only a client that has been told of the page can close it. No world is made here either: the
        # core asks the engine for one at the first command that needs it, after the client has the page.
        self.gone_while_building = False
        self.actions = context.browser.actions_for_page(
            session, self.lifecycle, self.injected, self.number)
        #: The viewport as the client was told it (the initializer's, then
        #: `setViewportSize`): the hand plans inside it, unless the page is not pinned (`planning_viewport`).
        #: ⛔ NEVER A CONSTANT: a context with no viewport of its own (`no_viewport=True`) is planned inside the viewport the session
        #: declares (`BrowserDispatcher.declared_viewport`), the usable area of its screen; None when the browser declared none.
        self.viewport_size = _viewport_as_told(context.options.get("viewport")) or context.browser.declared_viewport()
        #: ⛔ A POPUP THE ENGINE DID NOT PIN has no viewport of its own: its size is its window's, which can still change after its first
        #: script, so the client is told none (`viewport_size` None, Playwright's meaning of a page whose viewport is not emulated) and
        #: the wrapper reads the size when it needs it (`planning_viewport`). True from birth for a popup under the declared default;
        #: `setViewportSize` pins the page and ends it.
        self.viewport_unpinned = self._is_unpinned(context, opener)
        self._last_window_size: Optional[Dict[str, int]] = None
        #: ⛔ THE HAND, built where the page's number and the session's seed
        #: meet: the hand is the session's and the page numbers the streams drawn
        #: from it. See `pointer.py`.
        self.pointer = Pointer(
            self.actions, self.injected, self.number,
            context.browser.session_seed, context.browser.motion_budget_s,
            self.planning_viewport,
            draws=context.browser.pointer_draws,
            declared_viewport=context.browser.declared_viewport())
        self._frames: Dict[str, Any] = {}
        #: The number each child frame's refs carry in `aria_snapshot(mode="ai")` (`f1e2`), given the first time it is read.
        self._frame_seqs: Dict[str, int] = {}
        #: The child frames the client was told of (`frameAttached`), to tell it of the ones born before the hook was in.
        self._told_attached: set = set()
        self._requests: Dict[str, Any] = {}
        self.web_sockets = PageWebSockets(self)
        #: navigationId -> the document RequestDispatcher of that navigation.
        #: ⛔ AN INDEX, NOT A SECOND COPY: the response itself keeps living on
        #: the request, and this only answers "which request loaded navigation
        #: N". It cannot be replaced by a scan of `_request_log`, which is
        #: capped, nor of `_requests`, which a request leaves at its end -
        #: and by the time `goto` stops waiting for `load` the document request
        #: has finished. Capped like the logs, and a REDIRECT overwrites its
        #: own entry hop by hop, so the last writer is the final hop, which is
        #: the response Playwright answers with.
        self._navigation_requests: Dict[str, Any] = {}
        # ⛔ CAPPED, and that is not a detail: a page printing in a loop
        # would exhaust the memory of the process DRIVING it. Playwright keeps
        # the same logs and caps them for the same reason.
        self._console_log: List[Dict] = []
        #: The markers `set_content` waits for: the text its script logs -> (frame, event). See `op_set_content`.
        self._set_content_markers: Dict[str, tuple] = {}
        self._error_log: List[Dict] = []
        #: The last entry of each log when the main frame last committed a new document: what "since-navigation" cuts at.
        self._console_mark: Optional[Dict] = None
        self._error_mark: Optional[Dict] = None
        #: ⛔ Capped like the others: a page that fetches in a loop
        #: must not exhaust the process driving it.
        self._request_log: List[Any] = []
        #: Dialogs still open, by id: when they opened (monotonic seconds),
        #: their rank on this page and their text. `answer_dialog` reads them
        #: to answer after a reader's pause, see `dialogs.plan_answer_ms`.
        self._dialogs_open: Dict[str, Any] = {}
        self._dialogs_seen = 0
        #: The rank of the last dialog of a document the page has left: it closed with its document, and the engine says nothing of it.
        self._dialogs_left_behind = 0
        #: The names `page.expose_binding` exposed.
        self._exposed: Set[str] = set()
        #: Calls of exposed functions the client cannot be told of yet, by execution context, in the order they were made: (frame id if
        #: the context is known, the call). Under the lifecycle's lock (see `_tell_calls`).
        self._calls_waiting: Dict[str, "collections.deque"] = {}
        self.main_frame_id = self._main_frame_unless_gone()
        # ⛔ The Frame is created BEFORE the Page and adopted after: the Page
        # initializer has to name a mainFrame the client can already resolve.
        # ⛔ WITH WHAT THE LIFECYCLE ALREADY KNOWS OF IT, as every other frame is made (`frame_for`): the initializer is a snapshot, and
        # a popup commits and loads on its own time - what it did between its attach and this line was heard by the lifecycle and by
        # nobody that tells the client.
        # ⛔ THE COPY FIRST: `_birth_document` is set before anything the engine sent after the ready is applied, so while it is None the copy
        # holds nothing of what came after.
        known = self._document_of(self.lifecycle.frame(self.main_frame_id))
        if self._birth_document is not None:
            known = self._birth_document
        url = known.url
        if self._holds_initial_commit and self._last_commit(known) is None:
            url = ""
        self.frame = FrameDispatcher(
            server, self, self.main_frame_id,
            url=url,
            name=known.name,
            load_states=sorted(known.states) or None,
            told_commit=self._last_commit(known))
        viewport = self.told_viewport()
        # `pageNumber` is ours, not Playwright's: the number the page's
        # rhythms are drawn under (`pointer.py` and the actions' nonce read it
        # from `self.number`), told to the client so that it can name the page
        # the way the server does.
        initializer = {"mainFrame": self.frame.channel, "isClosed": False,
                       "pageNumber": self.number}
        if viewport is not None:
            initializer["viewportSize"] = viewport
        if opener is not None:
            # ⛔ THE OPENER TRAVELS IN THE INITIALIZER, and nowhere else. The
            # client resolves `page.opener()` from it and emits `popup` on the
            # opener when the context announces the page - so a page built
            # without it is tracked but orphaned: present in `context.pages`
            # while its opener never fires `popup` and `opener()` is None.
            initializer["opener"] = opener.channel
        self._opener = opener
        super().__init__(server, context, initializer)
        self.emit("__adopt__", {"guid": self.frame.guid})
        server.adopt(self.frame, self)
        # ⛔ AFTER the Page exists: an event that fires during construction
        # would name a guid the client has not been told about yet.
        self._install_events()

    @property
    def browser(self) -> "BrowserDispatcher":
        return self.context.browser

    # ⛔ Six call sites used to reach `self.actions.keyboard`. The actions
    # engine owns the keyboard; a page pressing a key does not need to know
    # that, and now does not say it.
    @property
    def keyboard(self):
        return self.actions.keyboard


    # ⛔ THREE LEVELS, WRITTEN OUT EIGHT TIMES: `self.context.browser.conn`.
    # A page talks to the browser connection constantly, and every one of those
    # eight lines also asserted that a context has a browser and a browser has
    # a `conn`. One property, and the shape of the tree stops being everybody's
    # business.
    @property
    def conn(self) -> "juggler.Connection":
        return self.context.browser.conn



    def wait_until_ready(self, timeout: float = 20.0) -> None:
        """Return once the engine has said `Page.ready`; the caller announces the page to the client after it.

        ⛔ ANNOUNCED READY, BUT BUILT AT ONCE. Playwright's own page is reported as new on Page.ready (FFPage), and not before: the engine
        commits the page's initial about:blank after the frame is announced, and a `goto` sent before that commit is 'interrupted by
        another navigation to about:blank'. That is what the wait is for. It is NOT done inside the constructor, because the page has
        to exist while it waits: the first request of a popup opened by a link is held by a route (the context's, the served browser's)
        until the page's own routing answers it, and a popup whose commit waits for that answer never becomes ready if the page that
        would answer it is not built yet. Built, the page also follows the commit and the `load` that come with its own ready; built
        after them, the client would be told a frame of `about:blank` that is loaded already and never hears the `load`.
        """
        self.lifecycle.wait_for_page_ready(timeout=timeout)

    def initializer_at_create(self) -> Dict:
        """The initializer, without an opener that is gone.

        ⛔ THE OPENER IS DECIDED WHEN THE PAGE IS ANNOUNCED, under the tree lock, not when the adoption chose it on the reader thread: a
        context that closes detaches the opener first (its `close` and `__dispose__`), and an initializer naming it made the client
        throw. Playwright's `Page.reportAsNew` sets the opener only when `!openerPageOrError.isClosed()`. The popup numbering
        (`popups_opened`) is not touched."""
        opener = getattr(self, "_opener", None)
        if opener is not None and "opener" in self.initializer and (opener.disposed or opener._announced_closed):
            self.initializer = {k: v for k, v in self.initializer.items() if k != "opener"}
        return self.initializer

    def announce(self, context: "BrowserContextDispatcher", replay: bool) -> None:
        """Tell the client of the page (the context's `page` event), then of the navigations a popup made since it was born
        (`_leave_birth`), of the page errors and the console messages said before the announcement and, for a popup, of the load
        states it reached before, which it has not heard: under one lock, so what is said live in between waits for what came first.

        ⛔ THE ERRORS AND THE MESSAGES COME AFTER `page`, THE ERRORS FIRST, AS IN PLAYWRIGHT: its `Page` keeps what is said before it
        is initialized and `_markInitialized` emits `page`, then every page error, then every console message. Said before `page`,
        a `page.on("console")` added at that event never heard what a popup's document said while it loaded."""
        # ⛔ NOT A PAGE THAT WAS CLOSED BEFORE ITS ANNOUNCEMENT (the context or the browser closed while it was being adopted): the close
        # has sent `close` and `__dispose__` for its guid, and a `page` event that names it makes the client throw. The close's lock first,
        # as in `_deliver`: the close is either over (nothing is announced) or waits for the announcement (and follows it).
        self.say_initial_commit()
        with self._close_lock, self._announce_lock:
            if self._announced_closed:
                self._announced = True
                self._said_before_announcement = []
                self._said_after_birth = None
                self._unsaid_errors, self._unsaid_console = [], []
                return
            context.emit("page", {"page": self.channel})
            moved, self._said_after_birth = self._said_after_birth or [], None
            self._announced = True
            # The states a document reached after birth are said last, so that a caller who waits for `load` has the messages.
            reached = [p for _, p in moved if p.get("add") in ("domcontentloaded", "load", "networkidle")]
            for method, params in moved:
                if params not in reached:
                    self.frame.emit(method, params)
            for failure in self._unsaid_errors:
                context.emit("pageError", failure)
            for entry in self._unsaid_console:
                context.emit("console", entry)
            self._unsaid_errors, self._unsaid_console = [], []
            earlier, self._said_before_announcement = self._said_before_announcement, []
            if replay:
                for frame, params in earlier:
                    if not frame.detached:
                        frame.told_states.discard(params["add"])      # the initializer may carry it: the emit would call it a duplicate
                        frame.emit("loadstate", params)
            for params in reached:
                self.frame.emit("loadstate", params)

    def say_initial_commit(self) -> None:
        """Say the initial about:blank a popup was holding, once the engine has said its `Page.ready`; called before the `page` event.

        ⛔ A TAB THAT NEVER BECOMES READY HAS NO ADDRESS. The tab of a download is closed by the engine before its `Page.ready`, and
        stock Playwright's popup reads `""` for it: its Firefox says no commit for the initial about:blank, ours does."""
        if not self._holds_initial_commit:
            return
        with self.lifecycle._cv:
            if self._announced_closed or not self.lifecycle.ready:
                return
            self._holds_initial_commit = False
            known = self.lifecycle.frame(self.frame.frame_id)
            if known is not None:
                self._reconcile_frame(self.frame, known)

    @staticmethod
    def _document_of(known: Any) -> SimpleNamespace:
        """A copy of what the lifecycle holds for a frame (None: a frame it does not have): its own record moves on."""
        return SimpleNamespace(url=getattr(known, "url", "") or "", name=getattr(known, "name", "") or "",
                               _commits=list(getattr(known, "_commits", None) or [])[-1:],
                               states=set(getattr(known, "states", None) or ()))

    def _leave_birth(self, frame: "FrameDispatcher") -> None:
        """Called before the client is told that a popup's main frame went to another document or address, under the lifecycle's lock.

        ⛔ AT THE `page` EVENT THE CLIENT HAS THE ADDRESS THE POPUP WAS BORN WITH, AS IN PLAYWRIGHT, whose `Page` emits `page` at the
        ready, before it hears the frame's next navigation. Ours is announced a round trip later (`settle_events`), so a navigation
        the opener started at once (`w = window.open(''); w.location = url`) was told first and the client read the destination.
        The birth document is said now, if the client has not it yet, and what comes after waits for `announce`."""
        born = self._birth_document
        if born is None:
            return
        with self._announce_lock:
            if frame is not self.frame or self._announced or self._said_after_birth is not None:
                return
            self._holds_initial_commit = False      # it is ready: its initial about:blank is its address
            self._reconcile_frame(frame, born)
            self._said_after_birth = []

    def _keep_after_birth(self, method: str, params: Dict) -> None:
        """Keep a navigation or a load state for `announce`; under `_announce_lock`."""
        if method == "loadstate" and params.get("remove"):
            # A commit drops the states of the document before it.
            self._said_after_birth = [e for e in self._said_after_birth if e[1] != {"add": params["remove"]}]
        self._said_after_birth.append((method, dict(params)))

    def _is_held_initial_commit(self, frame: "FrameDispatcher", commit: Any) -> bool:
        return self._holds_initial_commit and frame is self.frame and commit is None

    def settle_events(self, timeout: Optional[float] = 5.0) -> None:
        """Return once every event the engine sent before this call has been handled: its reply comes after them, on one stream."""
        try:
            self.conn.send("Browser.getInfo", {}, timeout=timeout)
        except Exception:
            pass

    def _install_events(self) -> None:
        """Turn Juggler events into protocol events.

        ⛔ THE SUBSCRIPTION IS NOT OPTIONAL AND IT IS NOT FREE. Playwright asks
        the server to enable categories with `updateSubscription`, and this
        server ignores that and always sends: the events are cheap here because
        they are already crossing the pipe for the lifecycle, and a category
        that is off is a `page.on("console")` that silently never fires.

        ⛔ AND `console` AND `pageError` GO TO THE CONTEXT, not to the Page.
        `_browser_context.py` listens for them and re-emits on the page it
        finds in `params["page"]`. Emitting them on the Page instead produces
        no error at all: the handler simply never runs, and the user concludes
        their page prints nothing.
        """
        # ⛔ Registered on the connection's list, never chained, and already
        # in `__init__`: what is left here is to stop holding. EVERY event held
        # is delivered, of whatever kind, in the order it arrived: a `console`
        # message, a `pageError`, a `dialog` (an `alert()` blocks the page until
        # the client accepts it, and a client never told of it cannot), a
        # `crash`, a load state, a request. (Until 0.51.1 only the `Network.*`
        # ones were, and the rest were dropped.) The ones this handler does not
        # read - `Page.frameAttached` and the other events the lifecycle owns -
        # reach nothing here, and the lifecycle's own announcements are
        # reconciled below. A live event waits for the held ones and keeps
        # their order: a response handled before its request is dropped as
        # unknown.
        #
        # ⛔ AND EACH EVENT ONCE, AT ITS LAST PLACE. One that arrived after the
        # subscriber was registered but before the replay marked the session
        # live was both buffered by the browser and held here, so the replay
        # hands it over a second time, behind events older than it. It is the
        # same params object both times; keeping its last occurrence restores
        # the order the engine sent them in and announces each request once.
        #
        # ⛔ THE HOLD ENDS WHEN IT IS EMPTY, NOT WHEN IT IS TAKEN. The held events are delivered in rounds, outside the lock, and
        # `_held` is cleared only by a round that finds nothing: while a round is being delivered, a live event from the reader still
        # goes to the hold and waits for its turn. (Clearing it first, a live event went straight to its handler beside the round,
        # and a response could be handled before the request it answers.)
        delivered: Dict[int, Any] = {}      # the params objects already delivered, kept alive so their ids are not reused

        def give_back(held: List) -> None:
            last = {id(params): i for i, (_, params) in enumerate(held)}
            for i, (method, params) in enumerate(held):
                if last[id(params)] == i and id(params) not in delivered:
                    delivered[id(params)] = params
                    # ⛔ NOT A LOAD STATE. `Page.eventFired` names a frame and not a document, and the document that said it may be gone. The
                    # lifecycle heard it in its place, and the states the frame has now are said below (`_reconcile_frame`). Given back here,
                    # the `load` of the about:blank a popup left was told as the destination's and said again after the `page` event:
                    # `wait_for_url(url, wait_until="load")` returned on a page that had not loaded (3.6% of such popups in 77.66.0).
                    if method == "Page.eventFired":
                        continue
                    try:
                        self._deliver(method, params)
                    except Exception:
                        pass

        # A round ends when the reader is quiet. After FOUR rounds the rest is given back with the lock held (the old way): a page
        # that prints in a tight loop while it is born cannot keep the hold open for ever. The handlers do not wait for the reader, so
        # the lock is only a delay for it.
        for _ in range(4):
            with self._held_lock:
                held = self._held
                if not held:
                    self._held = None
                    break
                self._held = []
            give_back(held)
        else:
            with self._held_lock:
                while self._held:
                    held, self._held = self._held, []
                    give_back(held)
                self._held = None
        if self._held_dropped:
            warnings.warn(
                "invisible_playwright: %d event(s) of the page of target %s were lost while it was handed over to its dispatcher: more than "
                "%d were held (the cap that bounds the memory of a page that never finishes building)"
                % (self._held_dropped, self.target_id, self.HELD_CAP), RuntimeWarning, stacklevel=2)
        # ⛔ THE HAND-OVER IS ONE STEP, UNDER THE LIFECYCLE'S LOCK (`_hear_lifecycle`). What the client is told of a frame comes from two
        # places: the initializer, a snapshot of what the lifecycle knew when the frame dispatcher was made, and the lifecycle's own
        # announcements through a hook installed here. An event the lifecycle heard AFTER the snapshot and BEFORE the hook was told to
        # nobody - the commit of a popup's destination left its frame at `about:blank` for good - and the `DOMContentLoaded`/`load` held
        # at the same time were dropped with every held event that is not a `Network.*` one. Now the hook goes in and what the client was
        # not told is said in the same step, with the lock held: an event the lifecycle has heard is compared with what the client was
        # told, and the difference is said; one it has not heard yet waits for the lock and is announced by the hook.
        self._hear_lifecycle()

    def _hear_lifecycle(self) -> None:
        """Take what only the lifecycle can decide and send it up.

        ⛔ networkidle IS NOT AN ENGINE EVENT: it is born in
        `Lifecycle._settle` on a silence deadline, and until 2026-10-04 it went
        no further than the lifecycle's own waits. The client never got
        `loadstate {"add": "networkidle"}`, so `page.wait_for_load_state(
        "networkidle")`, `wait_for_url(..., wait_until="networkidle")` and
        `expect_navigation(wait_until="networkidle")` - which wait for exactly
        that event - timed out on a loaded, silent page. One definition, two
        consumers: `goto`'s wait and this event.

        The hook is installed and the frames are reconciled with what the client was told in the same step, with the lifecycle's lock held
        (not while the held events are delivered: their handlers may ask the engine, and the reader thread that answers needs the lock).
        """
        with self.lifecycle._cv:
            # ⛔ NOT ON A PAGE THAT CLOSED IN THE MEANTIME. The close detaches the lifecycle (no hook) and tells the client the page is gone
            # (`__dispose__`); the flag is set under the close's lock before it waits for this one. A hook put back now, and a frame
            # made under a page the client has dropped, is a `__create__` under a parent that no longer exists.
            if self._announced_closed:
                return
            self.lifecycle.announce = self._on_lifecycle
            self._reconcile_frames()
            self._tell_all_calls()

    @staticmethod
    def _last_commit(known: Any) -> Any:
        """The place in the engine's stream of the last document the lifecycle holds for this frame (None: none with an id)."""
        commits = getattr(known, "_commits", None)
        return commits[-1][0] if commits else None

    CANON_STATES = ("commit", "domcontentloaded", "load", "networkidle")

    def _forget_said_before_announcement(self, frame: "FrameDispatcher") -> None:
        """The load states a frame said before the page was announced belong to the document it had then: a commit drops them."""
        with self._announce_lock:
            if not self._announced:
                self._said_before_announcement = [e for e in self._said_before_announcement if e[0] is not frame]

    def _reconcile_frames(self) -> None:
        """Say to the client what the lifecycle heard between the snapshot of the initializer and the hook: the frames born or gone, the
        document a frame committed, the load states it reached. Under the lifecycle's lock."""
        lifecycle = self.lifecycle
        if self._announced_closed:
            return
        for frame_id in list(self._frames):
            if frame_id not in lifecycle.frames:
                child = self._frames.pop(frame_id, None)
                if frame_id in self._told_attached:
                    self._told_attached.discard(frame_id)
                    self.emit("frameDetached", {"frame": child.channel})
                child.detach()
        for frame_id in sorted(lifecycle.frames, key=lifecycle._depth):
            if frame_id == self.frame.frame_id:
                continue
            child = self.frame_for(frame_id)
            if frame_id not in self._told_attached:
                self._told_attached.add(frame_id)
                self.emit("frameAttached", {"frame": child.channel})
        for frame_id, known in list(lifecycle.frames.items()):
            frame = self.frame if frame_id == self.frame.frame_id else self._frames.get(frame_id)
            if frame is not None:
                self._reconcile_frame(frame, known)

    def _reconcile_frame(self, frame: "FrameDispatcher", known: Any) -> None:
        url, name = known.url or "", known.name or ""
        commit = self._last_commit(known)
        born = self._birth_document
        if born is not None and known is not born and (url, name, commit) != (born.url, born.name, self._last_commit(born)):
            self._leave_birth(frame)
        # A document the client was not told: a different address or name, or the same ones with another commit (a reload, a
        # navigation to the same address, between the snapshot and the hook).
        if url and not self._is_held_initial_commit(frame, commit) and (
                (url, name) != (frame.url, frame.name) or commit != frame.told_commit):     # no address yet: nothing committed
            # what a commit says (`_on_lifecycle`), once
            self._forget_said_before_announcement(frame)
            for state in self.CANON_STATES:
                frame.emit("loadstate", {"remove": state})
            frame.url, frame.name, frame.told_commit = url, name, commit
            navigation = known._commits[-1][1] if known._commits else None
            frame.emit("navigated", {"url": url, "name": name, "newDocument": self.navigation_document(navigation)})
        for state in self.CANON_STATES:
            if state in known.states:
                # One the client knows already (the initializer's snapshot) is not said twice: `emit` only keeps it for the replay after the
                # announcement, which is what a `page.on("load")` of a popup that loaded before it was announced hears.
                frame.emit("loadstate", {"add": state})
            elif state in frame.told_states and state != "commit":
                frame.emit("loadstate", {"remove": state})

    def _on_lifecycle(self, what: str, frame_id: str,
                      url: Optional[str] = None, *, name: str = "",
                      navigation: Optional[str] = None) -> None:
        # ⛔ THE CLIENT'S FRAMES COME FROM HERE ALONE. The lifecycle owns the
        # frame tree: it says a frame is born when its id is new, and gone when
        # it detaches or its parent's new document replaces it. Until 0.34.1
        # this page answered the engine's raw `frameAttached`/`frameDetached`
        # itself, so the main frame re-announced by every cross-process
        # navigation was announced to the client again, and an iframe whose
        # parent moved away was never retired: after six navigations
        # `page.frames` held eight entries for two frames (2026-10-12).
        if what == "frameDetached":
            # A call still waiting for this frame is told while the client has it.
            for context_id, waiting in list(self._calls_waiting.items()):
                if waiting[0][0] == frame_id:
                    self._tell_calls(context_id, gone=True)
            child = self._frames.pop(frame_id, None)
            self._told_attached.discard(frame_id)
            if child is not None:
                self.emit("frameDetached", {"frame": child.channel})
                child.detach()
            return
        if what == "frameAttached":
            # Never the main frame: the lifecycle announces an id it sees for
            # the first time, and this page is built after its main frame was
            # seen (`wait_for_main_frame`); the initializer carries it.
            child = self.frame_for(frame_id)
            self._told_attached.add(frame_id)
            self.emit("frameAttached", {"frame": child.channel})
            return
        child = self.frame_for(frame_id)
        if what == "networkidle":
            child.emit("loadstate", {"add": "networkidle"})
        elif what == "sameDocument":
            # ⛔ THE CLIENT HAS TO HEAR THIS ONE TOO, and until 2026-09-20 it
            # did not. A pushState, a hash change, the route change of every
            # single-page application arrives as `Page.sameDocumentNavigation`
            # and not as a `navigationCommitted`; the lifecycle updated its own
            # record of the frame's URL and nothing went up, so `page.url` kept
            # the URL of the last full load and `wait_for_url` never resolved.
            # Measured against a page that routes in the client: the fetch
            # returned 200, the content changed, `location.href` changed, and
            # `page.url` still named the previous document thirty seconds
            # later - a click that worked, reported as a timeout.
            #
            # ⛔ AND IT IS SENT FROM HERE, NOT FROM `_on_juggler_event`, because
            # of ORDER: the lifecycle calls this under its lock before it wakes
            # a waiter, so a `goto` to a fragment answers after its `navigated`
            # (as upstream does). Sent from the page's own listener it raced
            # the answer, and `page.url` read one step behind (2026-10-04).
            #
            # No `newDocument`: that key is how the client tells a full load
            # from this, and `wait_for_navigation` reads `newDocument.request`
            # to answer with a Response. There is no document here, so there
            # is nothing to announce - the same shape upstream's
            # `_onSameDocumentNavigation` sends.
            self._leave_birth(child)
            child.url = url or ""
            child.emit("navigated", {"url": child.url, "name": child.name})
            self._tell_all_calls()
        elif what == "documentOpened":
            # A `document.open()` of `set_content`: the states of the old document are gone, and the new one says its own.
            if self._announced_closed:
                return
            self._forget_said_before_announcement(child)
            for state in ("domcontentloaded", "load", "networkidle"):
                child.emit("loadstate", {"remove": state})
        elif what == "commit":
            # ⛔ FROM HERE, LIKE `sameDocument`, AND FOR THE SAME REASON. Sent
            # from `_on_juggler_event`, this page's own listener, it ran after
            # the lifecycle had woken the wait the commit ended, and raced its
            # answer: on a 157 engine `page.click("#next")` - which waits for
            # the commit of the navigation it planned - returned with
            # `page.url` still on the page it had left (2026-10-27). Not while
            # the page is closed: `_deliver` would not have delivered it.
            if self._announced_closed or self._is_held_initial_commit(child, navigation):
                return
            self._leave_birth(child)
            self._forget_said_before_announcement(child)
            for state in ("commit", "domcontentloaded", "load", "networkidle"):
                child.emit("loadstate", {"remove": state})
            child.told_commit = self._last_commit(self.lifecycle.frame(frame_id))
            child.url = url or ""
            child.name = name or ""
            child.emit("navigated", {
                "url": child.url,
                "name": child.name,
                "newDocument": self.navigation_document(navigation),
            })
            child.emit("loadstate", {"add": "commit"})
            self._tell_all_calls()

    #: Events held while the page is being built. The birth of a page is a
    #: burst of a few dozen; a page that never finishes building must not
    #: grow this without bound. The ones beyond the cap are lost, and not in
    #: silence: they are counted and said once, with the count, when the
    #: hold ends (`_install_events`).
    HELD_CAP = 512

    def _route_juggler_event(self, method: str, params: Dict,
                             session) -> None:
        if session != self.session:
            return
        if method == "Page.navigationCommitted":
            self._visit(params.get("url"))
        if method == "Page.ready" and self._popup and self._birth_document is None:
            # ⛔ HERE, on the reader's way: the lifecycle has heard the ready and nothing the engine sent after it.
            self._birth_document = self._document_of(self.lifecycle.frame(self.lifecycle.main_frame))
        if self._held is not None:
            with self._held_lock:
                if self._held is not None:
                    if len(self._held) < self.HELD_CAP:
                        self._held.append((method, params))
                    else:
                        self._held_dropped += 1
                    return
        self._deliver(method, params)

    def _deliver(self, method: str, params: Dict) -> None:
        """Hand one event of this page's session to its handler: the ONE way in,
        for the live events and for the ones held at birth.

        ⛔ UNDER THE CLOSE'S OWN LOCK, AND NOTHING ONCE THE PAGE IS CLOSED. The
        close (`announce_closed`) runs on the caller's thread or on the
        engine's detach, the events on the reader thread, and the two were not
        serialized: the reader could be inside this page's handler, or enter
        it, after the client had been sent `close` and `__dispose__`. A
        `Network.responseReceived` then created a Response under a request the
        client had dropped with its page, and the context's `response` event
        named an object the client never built, so the client threw
        `'dict' object has no attribute '_object'` (3 runs out of 4 of 150
        open-and-close cycles, measured 2026-10-15). Taken here, an event being
        handled finishes before the close is announced, and an event after it
        reaches nothing: for the client the page and everything under it are
        gone.
        """
        with self._close_lock:
            if self._announced_closed:
                return
            self._on_juggler_event(method, params)

    def _detach_listeners(self) -> None:
        """Unsubscribe this page and everything it owns.

        ⛔ ALL THREE, AND THIS IS THE HALF OF THE FIX THAT IS EASY TO FORGET.
        A page registers three subscribers - its Lifecycle, its InjectedScript
        and itself - and before the registry none of them was ever removed:
        that is how a browser reached 979 subscribers at page 325 and then
        stopped delivering events altogether. Adding a listener without a
        matching removal is the same defect written in a new shape.
        """
        conn = self.conn
        conn.remove_listener(self._route_juggler_event)
        self.lifecycle.detach(judge=False)
        self.injected.detach()
        self._stop_screencast()

    def _stop_screencast(self) -> None:
        """Stop the screencast of this page, if one runs.

        A screencast owns a capture thread in the browser, reading a window
        that is about to go. The engine stops it when the page is disposed
        too; asking first means a page closed from here never leaves a
        frame in flight with nobody to acknowledge it. `op_close` calls it
        before `Page.close`, and `_detach_listeners` for every other way a
        page ends.
        """
        with self._screencast_lock:
            running = self._screencast_id
            self._screencast_id = None
            self._screencast_early = None
            # ⛔ NO WAIT HERE: this can run on the reader thread, which is the
            # one that delivers the reply of a start in progress. The start
            # sees the flag where it would store the id and stops the engine
            # itself (`op_screencast_start`).
            if self._screencast_starting:
                self._screencast_stop_pending = True
        if running:
            self.conn.post("Page.stopScreencast", {}, session=self.session)

    def _on_screencast_frame(self, params: Dict) -> None:
        """One `Page.screencastFrame`: up to the client, and acknowledged.

        ⛔ ON THE READER THREAD, and both halves have to respect that.
        The frame goes up to the client as the event `Screencast`
        listens for - base64 stays base64, the client decodes - under
        the names the vendored client reads (`viewportWidth`, not the
        engine's `deviceWidth`). The ack goes back with `post`: a `send`
        here would wait for a reply only this thread can deliver.

        ⛔ A FRAME THAT ARRIVES BEFORE `op_screencast_start` KNOWS THE ID IS
        HELD, NOT DROPPED. The engine keeps one frame in flight until it is
        acknowledged (`kMaxFramesInFlight` is 1, and its heartbeat only
        repeats a frame when none is in flight), so a frame this thread drops
        without an ack is the last frame of the stream: no error, no more
        frames, `start()` having returned. And it was not a theory: the reader
        wakes the caller on the start's reply and goes straight on to the next
        message, so a frame behind the reply is handled before the caller has
        stored the id - 84 of 200 start cycles stalled that way in
        `tests/test_screencast_ack_race.py` with the frame right behind the
        reply. The newest such frame is kept (a second cannot exist: the
        first is unacknowledged) and `op_screencast_start` hands it on once
        the id is in.
        """
        with self._screencast_lock:
            screencast_id = self._screencast_id
            if not screencast_id:
                if self._screencast_starting:
                    self._screencast_early = params
                return
        self._hand_up_screencast_frame(screencast_id, params)

    def _hand_up_screencast_frame(self, screencast_id: str, params: Dict) -> None:
        # The id is the one the frame was accepted under, read once: a stop
        # between the check and the ack must not turn the ack into one for
        # "None".
        self.emit("screencastFrame", {
            "data": params.get("data") or "",
            "timestamp": params.get("timestamp") or 0,
            "viewportWidth": params.get("deviceWidth") or 0,
            "viewportHeight": params.get("deviceHeight") or 0,
        })
        self.conn.post("Page.screencastFrameAck",
                       {"screencastId": screencast_id},
                       session=self.session)

    def _on_juggler_event(self, method: str, params: Dict) -> None:
        if method == "Page.screencastFrame":
            self._on_screencast_frame(params)
        elif method == "Runtime.console":
            # ⛔ THE LOG FILLS HERE, not inside `console_messages()`. A log
            # filled on request can only ever hold what arrived AFTER the
            # request, which is nothing: `page.console_messages()` would always
            # answer an empty list and look like a page that prints nothing.
            # ⛔ ONE DICT, TWO CONSUMERS, and it used to be two identical
            # literals. The log and the live listener have to agree by
            # CONSTRUCTION: with two copies, populating `args` for real in one
            # of them - the obvious next change to this line - silently makes
            # `page.console_messages()` disagree with `page.on("console")`,
            # and nothing would fail. Sharing the object is safe because
            # `_remember` only appends and the client-side transform
            # (`_replace_guids_with_channels`) builds a new dict rather than
            # mutating this one.
            text = _console_text(params.get("args") or [])
            marked = self._set_content_markers.pop(text, None)
            if marked:
                # `set_content`'s marker (`op_set_content`), not a message of the page.
                self.lifecycle.document_opened(marked[0])
                marked[1].set()
                return
            said = params.get("type") or "log"
            entry = _Logged({
                "page": self.channel,
                "type": _CONSOLE_TYPES.get(said, said),
                "text": text,
                "args": [],
                "location": _location(params.get("location")),
            })
            entry.at = _said_at(params)
            # A `late` one was said before anybody listened: the log holds it, and no listener is told of what is past.
            if not params.get("late"):
                self._remember(self._console_log, entry)
                # Under `_close_lock` (`_deliver`), as `announce`: the announcement is either over or waits for this one.
                if self._announced:
                    self.context.emit("console", entry)
                else:
                    _keep_unsaid(self._unsaid_console, entry)
            elif entry.at > self._console_cleared_at:
                self._remember(self._console_log, entry)
        elif method == "Page.uncaughtError":
            # Same single-dict rule as the console branch above.
            failure = _Logged({
                "page": self.channel,
                "error": {"error": _page_error(params.get("message") or "", params.get("stack") or "")},
                "location": _location(params.get("location")),
            })
            failure.at = _said_at(params)
            if not params.get("late"):
                self._remember(self._error_log, failure)
                if self._announced:
                    self.context.emit("pageError", failure)
                else:
                    _keep_unsaid(self._unsaid_errors, failure)
            elif failure.at > self._error_cleared_at:
                self._remember(self._error_log, failure)
        elif method == "Page.dialogOpened":
            # Clocked at the event, on the reader thread, so the answer's pause
            # counts from when the dialog opened, not from when a handler
            # got round to it.
            self._dialogs_seen += 1
            self._dialogs_open[params["dialogId"]] = (
                time.monotonic(), self._dialogs_seen,
                params.get("message") or "")
            # ⛔ THE OBJECT IS ANNOUNCED BEFORE THE EVENT THAT CARRIES IT:
            # `__create__` happens in the constructor, `dialog` after it, from
            # this one thread.
            dialog = DialogDispatcher(self.server, self, params["dialogId"],
                                      params.get("type") or "alert",
                                      params.get("message") or "",
                                      params.get("defaultValue") or "")
            self.context.emit("dialog", {"dialog": dialog.channel})
        elif method == "Page.fileChooserOpened":
            # ⛔ OFF THIS THREAD, and it is a deadlock rather than a slowdown.
            # `_on_juggler_event` runs INSIDE the connection's read loop, and
            # everything this event needs - adopting the node into the utility
            # world, then asking the element whether it takes several files -
            # is a command whose answer only that same read loop can deliver.
            # Doing it here would block the reader waiting for a message the
            # reader is the one who has to receive.
            # ⛔ AND NOT STARTED HERE EITHER: `Thread.start` waits for the new thread to run, and this is the reader.
            # The browser's thread starter does it (`ThreadStarter`).
            self.context.browser.thread_starter.start(
                target=self._file_chooser_in_turn, args=(self._announcements.arrived(), params))
        elif method == "Page.bindingCalled":
            self._on_binding_called(params)
        elif method in PAGE_EVENTS:
            self.web_sockets.page_event(method, params)
        elif method == "Page.navigationCommitted":
            if params.get("frameId") == self.main_frame_id:
                self.web_sockets.new_document()
                self._dialogs_left_behind = self._dialogs_seen
                if self._console_log:
                    self._console_mark = self._console_log[-1]
                if self._error_log:
                    self._error_mark = self._error_log[-1]
        # What can end the wait of a call (`_tell_calls`), with the commit the lifecycle announces.
        elif method == "Runtime.executionContextCreated":
            if self._calls_waiting:
                with self.lifecycle._cv:
                    self._tell_calls(params["executionContextId"])
        elif method == "Runtime.executionContextDestroyed":
            if self._calls_waiting:
                with self.lifecycle._cv:
                    self._tell_calls(params["executionContextId"], gone=True)
        elif method == "Runtime.executionContextsCleared":
            if self._calls_waiting:
                with self.lifecycle._cv:
                    # The worlds the client held are over: a call of one of them is waited for by no event.
                    for context_id, waiting in list(self._calls_waiting.items()):
                        if waiting[0][0] is not None:
                            self._tell_calls(context_id, gone=True)
        elif method == "Page.navigationAborted":
            if self._calls_waiting:
                with self.lifecycle._cv:
                    self._tell_all_calls()
        elif method == "Page.crashed":
            # Before the engine detaches the target: whoever its disposal wakes reads it.
            self.crashed = True
            self.emit("crash")
        # ⛔ `Page.frameAttached` / `Page.frameDetached` ARE NOT READ HERE: the
        # client hears a frame from `_on_lifecycle`, which the lifecycle calls
        # when a frame is really born or really gone. A child frame still has
        # to be announced, or `page.frames` holds only the main one and every
        # iframe locator finds nothing (the judge caught that once: seven
        # frame tests passed through the Node driver and failed through us).
        elif method == "Page.eventFired":
            state = {"load": "load",
                     "DOMContentLoaded": "domcontentloaded"}.get(
                         params.get("name") or "")
            if state:
                # ⛔ EVERY frame, not only the main one: a child that never
                # reaches `load` leaves a wait on it hanging forever.
                frame = self.frame_for(params["frameId"])
                frame.emit("loadstate", {"add": state})
                # Firefox's error page for an answer with no body sends no `load`: the lifecycle counts it loaded
                # at its DOMContentLoaded, and the client hears it here, once and in that order.
                held = self.lifecycle.frame(params["frameId"])
                if state == "domcontentloaded" and held is not None and held.error_page:
                    frame.emit("loadstate", {"add": "load"})
        elif (method.startswith("Network.")
              and self.lifecycle.favicons.is_favicon(params.get("requestId"))):
            # The browser's own favicon request, as Playwright treats it
            # (`invisible_core.juggler.favicon`): no event reaches the client
            # and no route handler sees it. Held by a route, it goes on to the
            # network instead of being aborted, as from any Firefox.
            # ⛔ ASKED, NOT KEPT: the lifecycle read this event first and holds
            # the session's one memory of it, so this page and the lifecycle
            # cannot disagree about a request, a redirect or a replay.
            if method == "Network.requestWillBeSent" and params.get("isIntercepted"):
                self._let_through(params.get("requestId"))
        elif method.startswith("Network.") and self.web_sockets.handshake_event(method, params):
            # The handshake of a WebSocket is not a request of the page (`web_sockets.py`).
            pass
        elif (method == "Network.requestWillBeSent" and params.get("method") == "OPTIONS"
              and not params.get("isIntercepted")):
            # ⛔ AS PLAYWRIGHT'S OWN SERVER (ffNetworkManager `_onRequestWillBeSent`: `if (event.method === "OPTIONS" &&
            # !event.isIntercepted) return;`): an OPTIONS request that no route holds is a CORS preflight, which the browser
            # makes for the page and the page cannot see; a client never hears of it. Reported here, a page with a
            # preflighted fetch showed one request more than on stock Firefox (10 per page on cnbc.com, 18 on scmp.com),
            # in `page.on("request")`, in `route`, in a request counter. Its response and its end find no request and are
            # dropped with it.
            pass
        elif method == "Network.requestWillBeSent":
            # The hop redirected here is kept past its `requestFinished`, until now.
            before = self._requests.pop(params.get("redirectedFrom"), None)
            request = RequestDispatcher(self.server, self, params, before)
            if request.navigation_id and params.get("redirectedFrom") is None:
                self._forget_hops(request.frame_id)
            self._requests[params.get("requestId")] = request
            self._log_request(request)
            if request.navigation_id:
                self._remember_navigation(request)
            # As Playwright's server: a request nobody listens for is not told, unless it is a navigation (`goto` and `navigated`
            # name it anyway) or it follows a redirect the client was told of (its `redirected_to`).
            # A `late` event tells what happened while nobody listened (here and in the three events that follow): it is kept, for
            # `page.requests()`, and told to nobody, as the driver never tells a listener what came before it.
            if not params.get("late") and (
                    self._heard("request") or request.navigation_id or (before is not None and before.named)):
                self.context.emit("request", {"request": request.channel,
                                              "page": self.channel})
            if params.get("isIntercepted"):
                self._offer_route(request)
        elif method == "Network.responseReceived":
            request = self._requests.get(params.get("requestId"))
            # A request the registry already collected (`GC_LIMITS`) is not named again.
            if request is not None and not request.disposed:
                response = ResponseDispatcher(self.server, request, params)
                if not params.get("late") and (request.named or self._heard("response")):
                    self.context.emit("response", {"response": response.channel,
                                                   "page": self.channel})
                # After the event, as from the driver: what waits for the response is answered behind it.
                request.answered(response)
        elif method == "Network.requestFinished":
            request = self._requests.get(params.get("requestId"))
            # A redirect stays until the next hop names it, as in Playwright's
            # server (`FFNetworkManager._onRequestFinished`).
            if (request is None or request.disposed or request.response is None
                    or request.response.status not in self.REDIRECTS):
                self._requests.pop(params.get("requestId"), None)
            if request is not None and not request.disposed:
                if request.response is not None:
                    request.response.protocol_version = (
                        params.get("protocolVersion") or "")
                    request.response.encoded_body_size = params.get("encodedBodySize")
                self._request_finished(request, params)
        elif method == "Network.requestFailed":
            request = self._requests.pop(params.get("requestId"), None)
            if (request is not None and not request.disposed and request.response is not None
                    and self.lifecycle.answered_empty(request.request_id)):
                # A 4xx or 5xx with no body: the engine shows its error page and ends the request with a network
                # error. The server answered it, so for the client it finished, with an empty body.
                request.response.empty_body = True
                request.response.encoded_body_size = 0
                self._request_finished(request, params)
            elif request is not None and not request.disposed:
                request.failure = params.get("errorCode") or "failed"
                # ⛔ NOT OPTIONAL. `_browser_context.py` reads it with
                # `params["responseEndTiming"]`, square brackets, so its
                # absence is a `KeyError` INSIDE the client's event
                # handler - and that handler runs on the read loop, so the
                # error surfaces attached to whatever command happened to
                # be in flight. It was measured as
                # `Browser.close: 'responseEndTiming'`, which names a
                # command that has nothing to do with it. The sibling
                # event `requestFinished` already carried it; this one was
                # missed, and only a flow with a FAILING request reaches
                # it, which is why five files of transport judging never
                # did.
                timing = params.get("responseEndTime") or 0
                with self.server._tree_lock:
                    # Named BEFORE the end is written: the client then hears the end from this event (`_request_finished`).
                    told = (request.channel if not params.get("late") and (request.named or self._heard("requestFailed"))
                            else None)
                    request.outcome = {"responseEndTiming": timing, "failureText": request.failure}
                    if told is not None:
                        self.context.emit("requestFailed", {
                            "request": told,
                            "responseEndTiming": timing,
                            "failureText": request.failure,
                            "page": self.channel,
                        })
                request.end()
        # `Page.navigationCommitted` and `Page.sameDocumentNavigation` are not
        # told to the client here: the lifecycle announces them (`_on_lifecycle`),
        # so the `navigated` they cause goes up BEFORE a wait they end answers.

    #: The statuses a next hop can follow. Not all of 3xx: a 304 ends there.
    REDIRECTS = (301, 302, 303, 307, 308)

    def _request_finished(self, request: "RequestDispatcher", params: Dict) -> None:
        timing = params.get("responseEndTime") or 0
        response = request.response
        with self.server._tree_lock:
            # ⛔ NAMED BEFORE THE END IS WRITTEN, in one step of the server: the client hears the end once, from this event if it
            # has the request by now and from the initializer if the request is announced later. A response announced for this event
            # does not also say it finished, which the client would set twice.
            told = None
            if not params.get("late") and (request.named or self._heard("requestFinished")):
                told = {"request": request.channel,
                        "response": response.channel if response else None,
                        "responseEndTiming": timing,
                        "page": self.channel}
            request.outcome = {"responseEndTiming": timing}
            if told is not None:
                self.context.emit("requestFinished", told)
        request.end()

    def _forget_hops(self, frame_id: Optional[str] = None) -> None:
        """Drop the finished redirects whose next hop never came (no `Location`, a navigation
        cancelled): those of the frame that navigates anew, or all for the main frame and for a page
        that is over. In `_requests` only those are ended: every other request leaves at its end."""
        everything = frame_id is None or frame_id == getattr(self, "main_frame_id", None)
        for request_id, request in list(self._requests.items()):
            if request.ended and (everything or request.frame_id == frame_id):
                self._requests.pop(request_id, None)

    #: How many entries are kept. ⛔ A CAP, not a history: a page printing in
    #: a loop would exhaust the memory of the process DRIVING it, and a driver
    #: that dies because the page printed too much is a failure nobody will
    #: look for in the page.
    LOG_LIMIT = 500

    @staticmethod
    def _remember(log: list, entry: "_Logged") -> None:
        """In the order they were said (a `late` one is handed over after younger ones), dropping the oldest at the cap."""
        bisect.insort(log, entry, key=operator.attrgetter("at"))
        if len(log) > PageDispatcher.LOG_LIMIT:
            del log[0]

    def _log_request(self, request: "RequestDispatcher") -> None:
        """`page.requests()` keeps the requests in the order they went out (a `late` one is handed over after younger ones) and drops
        the oldest at the cap."""
        log = self._request_log
        bisect.insort(log, request, key=operator.attrgetter("started"))
        if len(log) > PageDispatcher.LOG_LIMIT:
            del log[0]

    def _remember_navigation(self, request: "RequestDispatcher") -> None:
        """Index a document request by the navigation it belongs to.

        ⛔ THE KEY IS RE-INSERTED, not merely overwritten, so that a redirect
        chain keeps ONE entry and keeps it at the young end of the dict. A
        plain assignment would leave the entry at the position of the first
        hop, and the eviction below - which drops the oldest key - would then
        be able to throw away a navigation that is still in progress.
        """
        index = self._navigation_requests
        index.pop(request.navigation_id, None)
        index[request.navigation_id] = request
        while len(index) > PageDispatcher.LOG_LIMIT:
            del index[next(iter(index))]

    def navigation_document(self, navigation_id: Optional[str]) -> Dict:
        """The request field is optional, not nullable in Playwright's protocol."""
        request = self._navigation_requests.get(navigation_id)
        return {"request": request.channel} if request is not None else {}

    def navigation_response(self, navigation_id: Optional[str]) -> Any:
        """The Response CHANNEL for a finished navigation, or None.

        ⛔ None IS A REAL ANSWER, and Playwright gives it in exactly the cases
        that reach here with nothing to return: a same-document navigation or
        an anchor (no navigationId at all, so `goto` never even started a
        document load), and a navigation whose document request failed or was
        served without a response. Answering with an empty object instead
        would turn "there is no response" into "here is a response with no
        status", which is the shape of lie rule 12 is about.

        The three cases collapse into ONE lookup on purpose: a `None` id, an
        id nothing was indexed under, and an indexed request that has no
        response yet all mean the same thing here. An explicit guard on the
        id was written first and removed - it could not change the answer,
        since `get(None)` misses like any other miss, so it was a second
        place deciding a question this line already decides.
        """
        request = self._navigation_requests.get(navigation_id)
        if request is None or request.response is None:
            return None
        return request.response.channel

    def _file_chooser_in_turn(self, number: int, params: Dict) -> None:
        try:
            self._announce_file_chooser(params)
        finally:
            self._announcements.said(number)

    def _announce_file_chooser(self, params: Dict) -> None:
        """Build the handle the client expects and emit `fileChooser`.

        ⛔ `isMultiple` IS NOT IN THE ENGINE EVENT. Juggler sends the element
        and the context it lives in, nothing else, while the client's
        `FileChooser` is constructed with it - so it has to be ASKED of the
        element. Defaulting it to false would be a value invented here to fill
        a field, which is the shape of thing that is right until the first
        `<input multiple>`.
        """
        def dropped(why: str) -> None:
            # ⛔ A CHOOSER THAT CANNOT BE ANNOUNCED LEAVES A TRACE, whatever the reason. The client waits for an event nobody will send and ends on
            # its own timeout, saying nothing of why; `handler_errors` is where this repository keeps a dropped event (the adoption of a
            # target does the same), and the four exits below were bare `return`s: the only ones of this function that left nothing.
            conn = self.conn
            if len(conn.handler_errors) < 32:
                conn.handler_errors.append("fileChooser: %s" % why)

        try:
            element = params.get("element") or {}
            object_id = element.get("objectId")
            context_id = params.get("executionContextId")
            if not object_id or not context_id:
                dropped("the engine's event names no %s: %r" % (
                    "element" if not object_id else "execution context", params))
                return
            frame_id = self.injected.frame_of_context(context_id)
            if not frame_id:
                # ⛔ Not a guess at the main frame: an element adopted into
                # the wrong frame's world answers about a different document.
                # Saying nothing loses the event; saying the wrong thing loses
                # the trust in every event.
                dropped("execution context %s belongs to no frame this page knows" % context_id)
                return
            adopted = self.injected.adopt(frame_id, object_id)
            if not adopted:
                dropped("the input %s could not be adopted into frame %s" % (object_id, frame_id))
                return
            frame = self.frame_for(frame_id)
            handle = ElementHandleDispatcher(self.server, frame, adopted,
                                             "JSHandle@node")
            multiple = bool(self.injected.call(
                frame_id, "(injected, el) => !!el.multiple",
                {"objectId": adopted}))
            self.emit("fileChooser", {"element": handle.channel,
                                      "isMultiple": multiple})
        except Exception as failure:
            dropped(str(failure))

    def frame_seq(self, frame_id: str) -> int:
        """The frame's number in an `aria-ref`: 0 for the main frame, whose refs carry none, as Playwright's."""
        if frame_id == self.frame.frame_id:
            return 0
        with self._frames_lock:
            return self._frame_seqs.setdefault(frame_id, len(self._frame_seqs) + 1)

    def frame_with_seq(self, number: int) -> Optional[str]:
        with self._frames_lock:
            return next((frame_id for frame_id, given in self._frame_seqs.items() if given == number), None)

    def frame_for(self, frame_id: str) -> "FrameDispatcher":
        """The dispatcher for a frame of this page, made on first sight.

        ⛔ ONE DISPATCHER PER FRAME ID, AND THE REGISTRY IS WHY. Building a
        new one each time would announce a second `__create__` for the same
        frame, and the client would hold two ChannelOwners that disagree about
        the load states - the second one starting empty while the first is the
        one events are delivered to.
        """
        if frame_id == self.frame.frame_id:
            return self.frame
        # ⛔ CHECK AND CREATE IN ONE STEP. The reader thread (a held `eventFired` of a child, a frame the lifecycle announces) and the
        # adoption thread (the reconciliation of the hand-over) both come here for a frame that is new: without the lock each saw
        # no dispatcher and made one, two `__create__` for one frame, and the load states went to one of them. Recursive: the parent
        # is made by the same call.
        with self._frames_lock:
            existing = self._frames.get(frame_id)
            if existing is not None and not existing.disposed:
                return existing
            frame = self.lifecycle.frame(frame_id)
            parent_id = getattr(frame, "parent", None)
            made = FrameDispatcher(
                self.server, self, frame_id,
                url=getattr(frame, "url", "") or "",
                parent_frame=self.frame_for(parent_id) if parent_id else None,
                load_states=sorted(getattr(frame, "states", []) or []) or ["commit"],
                told_commit=self._last_commit(frame))
            self._frames[frame_id] = made
            return made

    def op_set_interception(self, params: Dict) -> Any:
        """`page.route()`: hold this page's requests until a handler answers.

        It was missing, and the dispatcher refused it as a gap. Juggler's
        `Network.setRequestInterception` is per page and, like the context's,
        a boolean: the client filters by url and continues what it does not
        want.
        """
        wanted = bool(params.get("patterns"))
        if wanted:
            self.browser.require_interception("page.route()")
        self.send("Network.setRequestInterception", {"enabled": wanted})
        self.intercepting = wanted
        return None

    def _offer_route(self, request: "RequestDispatcher") -> None:
        """Hand a held request to whoever asked to hold it.

        ⛔ THE PAGE'S CHANNEL WHEN THE PAGE ASKED, the context's otherwise. The
        client's `Page._on_route` runs the page's handlers and then falls
        through to the context's, so a request emitted on the page reaches
        both; one emitted on the context never reaches a `page.route()`.

        ⛔ AND A HELD REQUEST NOBODY CLAIMS IS RELEASED HERE. Interception can
        be switched off while a request is already held; emitting nothing
        would leave it held for ever and hang the page silently.
        """
        if self.intercepting:
            owner = self
        elif self.context.intercepting:
            owner = self.context
        else:
            self._let_through(request.request_id)
            return
        route = RouteDispatcher(self.server, request)
        owner.emit("route", {"route": route.channel, "page": self.channel})

    def _let_through(self, request_id: str) -> None:
        """Release a held request to the network, unchanged.

        Two requests come here: one held while the context's interception was
        switched off (turning the CONTEXT's off releases nothing), and the
        favicon, which no handler may see.

        ⛔ POSTED, NOT SENT. This runs inside the handler of the request's own
        event, on the reader thread, and `send` waits for a reply only that
        thread can read: a deadlock (`Connection.post`). Measured 2026-10-17
        the moment the favicon came here: the page's next `evaluate` waited
        30 s for an answer behind it. The context branch had the same `send`
        from the same thread, unnoticed only because that path is rare. An
        error reply is dropped with the rest, which is what this wants: the
        engine may have released the request already (turning the PAGE's
        interception off resumes every request it holds) and say "Cannot find
        request".
        """
        self.conn.post("Network.resumeInterceptedRequest",
                       {"requestId": request_id}, session=self.session)

    def send(self, command: str, params: Dict,
             timeout: Optional[float] = None) -> Any:
        """A Juggler command on THIS page's session.

        ⛔ The session is not optional and it is not a detail: without it the
        command lands on whichever page the browser feels like, and with two
        pages open the events of one are indistinguishable from the other.

        ⛔ `timeout` IS THE CALLER'S, or none. Until 0.34.0 every command here
        had 30 s of its own, which is shorter than a `screenshot(timeout=)`
        the caller lengthened and is a bound Playwright does not have at all
        on the rest (viewport, media, bring_to_front, screencast, dialogs).
        Without one the reply still ends: the engine answers, or the pipe
        closes and the connection raises TargetClosedError at once.
        """
        return self.conn.send(command, params, session=self.session,
                              timeout=timeout)

    def dialog_pause(self, dialog_id: Optional[str]) -> Optional[float]:
        """The instant (`time.monotonic`) before which the answer to `dialog_id` does not leave, or None when there is nothing to wait;
        asked once, when the client answers. ⛔ AN INSTANT, NOT A DURATION: the thread that sleeps may start later than this one, and a
        duration decided here would be added to what its start took. A page reads how long its `confirm()` stayed open.
        ⛔ THE ANSWER ALWAYS GOES OUT: a dialog left open blocks the page's script for good (every evaluate on it times out), so whatever
        goes wrong in planning the pause is a warning, never a reason not to send. 0.46.0's first CI run found exactly that: the seed was
        read from the transport instead of the browser, the AttributeError swallowed the answer, three e2e tests hung for 30 s."""
        opened = self._dialogs_open.pop(dialog_id, None)
        if opened is None:
            return None
        try:
            opened_at, ordinal, message = opened
            planned = dialogs.plan_answer_ms(self.browser.session_seed, self.number, ordinal, message)
            now = time.monotonic()
            left = dialogs.remaining_ms(planned, opened_at, now)
        except Exception as exc:  # noqa: BLE001 - the answer must go out
            warnings.warn("dialog pause not planned (%s): answering at once" % exc, RuntimeWarning, stacklevel=2)
            return None
        return now + left / 1000.0 if left > 0 else None

    def answer_dialog(self, command: str, params: Dict) -> Any:
        """The pause, then the answer, then the wait for the engine: all on the thread that calls."""
        deadline = self.dialog_pause(params.get("dialogId"))
        if deadline is not None:
            _sleep_until(deadline)
        return self.send(command, params)

    # ── history ─────────────────────────────────────────────────────────────
    def _history(self, command: str, params: Dict) -> Any:
        """⛔ goBack / goForward / reload are sent to the PAGE, not the Frame.

        The first draft put them on the Frame because everything else that
        navigates lives there, and it was wrong: `_page.py` sends them on the
        page channel. Guessing which object owns an operation is exactly what
        the recorded trace exists to stop.
        """
        frame_id = self.frame.frame_id
        # ⛔ THE MARK IS TAKEN FIRST. History gives back no navigationId, so
        # the only thing to anchor the wait on is that the frame has moved -
        # and reading it after the command would sometimes read the new one.
        # The mark holds the same-document count too: going to a hash or
        # `pushState` entry starts no navigation, and until 0.35.2 `go_back`
        # to one waited out its timeout and raised where Playwright answers
        # null at once ([B290]).
        since = self.lifecycle.mark(frame_id)
        args = {"frameId": frame_id} if command != "Page.reload" else {}
        with keeping_the_place() as decided:
            # A reload always loads a document: a `pushState` of the page being left does not answer it, where a history
            # step may stay in the page (Playwright's `requiresNewDocument`).
            with self.lifecycle.new_navigation_wait(frame_id, since, params.get("waitUntil") or "load",
                                                    timeout=_caller_timeout(params), decided=decided,
                                                    new_document=command == "Page.reload") as wait:

                def at_reply(reply) -> None:  # on the reader, at the reply of the command
                    try:
                        moved = command == "Page.reload" or (reply.outcome()[0] or {}).get("success")
                    except Exception:  # noqa: BLE001 - raised to the thread that sent the command
                        return
                    if moved:
                        wait.arm()

                if decided is None:
                    result = self.send(command, args) or {}
                else:
                    result = self.conn.send_placed(command, args, session=self.session, timeout=None,
                                                   on_done=at_reply)[0] or {}
                if command != "Page.reload" and not result.get("success"):
                    # ⛔ NULL, not an error: `go_back` at the start of history is a
                    # normal answer in Playwright, and raising would turn an ordinary
                    # "there is nothing behind" into a failed script.
                    return {"response": None}
                # ⛔ THE ANCHOR IS THE ANSWER. History gives back no navigationId, so
                # the wait is what discovers which navigation this was - and it is the
                # only thing that can, since reading the frame afterwards would race a
                # navigation the page started on its own. Returning it is what lets
                # `reload` answer with a Response like `goto` does: the same [B200],
                # which would otherwise be reopened here in a month.
                navigation = wait.result()
        return {"response": self.navigation_response(navigation)}

    def op_go_back(self, params: Dict) -> Any:
        return self._history("Page.goBack", params)

    def op_go_forward(self, params: Dict) -> Any:
        return self._history("Page.goForward", params)

    def op_reload(self, params: Dict) -> Any:
        return self._history("Page.reload", params)

    # ── pointer and keyboard ──────────────────────────────────────────
    def op_mouse_move(self, params: Dict) -> Any:
        # ⛔ AN EXPLICIT MOVE IS THE CALLER'S: it is walked only when the
        # in-process client says so (`humanise`, see `_cursor._wrap_mouse_move`),
        # which is how it has always moved its own pointer. A client that does
        # not say so - a Go, Node or stock Python Playwright - gets exactly the
        # point it named, and the server adds nothing to it.
        steps = params.get("steps") or 1
        if params.get("humanise") is True and steps <= 1 and self.pointer:
            self.pointer.move(params["x"], params["y"])
        self.actions.move(params["x"], params["y"], steps=steps)
        return None

    def op_mouse_down(self, params: Dict) -> Any:
        self.actions.mouse_down(button=_button(params.get("button")),
                                clicks=params.get("clickCount") or 1)
        return None

    def op_mouse_up(self, params: Dict) -> Any:
        self.actions.mouse_up(button=_button(params.get("button")),
                              clicks=params.get("clickCount") or 1)
        return None

    def op_mouse_click(self, params: Dict) -> Any:
        # The stroke to the point, then the click: the walk is the hand's
        # (`Pointer.click_at`), as `Mouse._click` used to make it on the client.
        pointer = self.frame._pointer(params)

        def click() -> Any:
            return self.actions.click_at(
                params["x"], params["y"], button=pointer["button"],
                clicks=pointer["clicks"], delay_ms=pointer["delay_ms"])

        if self.pointer is None:
            click()
        else:
            self.pointer.click_at(params["x"], params["y"], click)
        return None

    def op_mouse_wheel(self, params: Dict) -> Any:
        if self.pointer is not None and self.pointer.wheel(
                params["deltaX"], params["deltaY"]):
            return None
        self.actions.wheel(params["deltaX"], params["deltaY"])
        return None

    def op_key_down(self, params: Dict) -> Any:
        self.keyboard.down(params["key"])
        return None

    def op_key_up(self, params: Dict) -> Any:
        self.keyboard.up(params["key"])
        return None

    def op_key_press(self, params: Dict) -> Any:
        # ⛔ `delay` IS the dwell here, not a gap: Playwright documents it as
        # the wait between keydown and keyup. It used to be dropped, which is
        # why a press had no duration at all.
        self.keyboard.press(params["key"], dwell_ms=_key_delay(params))
        return None

    def op_key_type(self, params: Dict) -> Any:
        # ⛔ And here it IS a gap, and it was dropped too. Passing it now makes
        # it an override of the session's rhythm rather than the only thing
        # standing between the caller and pipe speed.
        self.keyboard.type(params["text"],
                           delay_ms=_key_delay(params) or 0.0)
        return None

    def op_key_insert(self, params: Dict) -> Any:
        self.keyboard.insert_text(params["text"])
        return None

    # ── viewport, media, capture ────────────────────────────────────────────
    @staticmethod
    def _is_unpinned(context: "BrowserContextDispatcher", opener: Optional["PageDispatcher"]) -> bool:
        """Whether the engine did not pin this page: any page of a context made with `no_viewport=True`, or a popup whose context viewport is only the
        declared default."""
        return _context_has_no_viewport(context.options) or (opener is not None and _viewport_is_declared(context.options.get("viewport")))

    def told_viewport(self) -> Optional[Dict[str, int]]:
        """The viewport the client is told (`page.viewport_size`): none for a popup the engine did not pin."""
        return None if self.viewport_unpinned else self.viewport_size

    def planning_viewport(self) -> Dict[str, int]:
        """The size the hand plans inside and the bounds checks use, at the time of use: the window's own for a popup the engine did not
        pin (the last one read when the window cannot be read now), else the viewport the client was told."""
        if not self.viewport_unpinned:
            return self.viewport_size
        size = self._window_size()
        if size is not None:
            self._last_window_size = size
        return self._last_window_size or self.viewport_size

    def _window_size(self) -> Optional[Dict[str, int]]:
        """The content size of this page's window, as the page reads it (`innerWidth`, `innerHeight`), or None when it cannot be read."""
        try:
            box = self.injected.evaluate(
                self.main_frame_id,
                "({width: window.innerWidth, height: window.innerHeight})")
        except Exception:
            return None
        if (isinstance(box, dict) and isinstance(box.get("width"), (int, float))
                and isinstance(box.get("height"), (int, float))
                and box["width"] > 0 and box["height"] > 0):
            return {"width": int(box["width"]), "height": int(box["height"])}
        return None

    def op_set_viewport_size(self, params: Dict) -> Any:
        # ⛔ HELD TO THE SCREEN OF THE SEED BEFORE THE ENGINE IS ASKED, as the context's is (`viewport_outside_the_screen`).
        outside = self.context.browser.viewport_outside_the_screen(params.get("viewportSize"))
        if outside is not None:
            _refuse_parameter("set_viewport_size", "viewport", **outside)
        self.send("Page.setViewportSize", only_set(
            {"viewportSize": params.get("viewportSize")}))
        if params.get("viewportSize"):
            self.viewport_size = params["viewportSize"]
            self.viewport_unpinned = False          # a size the client set pins the page
        return None

    def op_emulate_media(self, params: Dict) -> Any:
        """⛔ ONLY WHAT WAS ASKED FOR TRAVELS. Our fork turned four hardwired
        values into "no-override" precisely because a BrowsingContext override
        SHORT-CIRCUITS the pref: Gecko reads the override first and only
        consults LookAndFeel when it is None, so an override nobody requested
        turns every declaration invisible_core makes into dead code without
        raising anything.
        """
        out: Dict[str, Any] = {}
        reset = False
        for ours, theirs in (("colorScheme", "colorScheme"),
                             ("reducedMotion", "reducedMotion"),
                             ("forcedColors", "forcedColors"),
                             ("contrast", "contrast"),
                             ("media", "type")):
            value = params.get(ours)
            if value is None:
                continue
            # ⛔ "no-override" IS THE CALLER TAKING A FEATURE BACK, NOT A VALUE.
            # Playwright's `emulateMedia({colorScheme: null})` arrives so, and
            # the engine's enum has no such member: it refuses it by name. What
            # it means is "nothing imposed", which for the engine is the field
            # left out (the call replaces the page's whole emulation) or, for
            # the medium, the empty type. The scheme then goes back to what the
            # persona declared, never to the host.
            if value == NO_OVERRIDE:
                reset = True
                if ours == "media":
                    out[theirs] = ""
                continue
            out[theirs] = value
        if not out and not reset:
            return None
        self.send("Page.setEmulatedMedia", out)
        return None

    def op_screenshot(self, params: Dict) -> Any:
        """⛔ The engine answers base64 and the client wants base64: it does
        NOT want bytes. Decoding here would send a str() of a bytes object."""
        # ⛔ `clip` IS MANDATORY, whatever it looks like. The declaration
        # does not wrap it in `Optional`, so leaving it out is rejected exactly
        # like sending it as null: `Object "<root>.clip" is undefined, but has
        # some scheme`. Reading the type declaration is what settled this -
        # both of the obvious readings of the error are wrong.
        #
        # ⛔ AND THE CLIP IS IN DOCUMENT COORDINATES, WHICH IS WHY THIS USED TO
        # PHOTOGRAPH THE WRONG THING. It was built as
        # `{x: 0, y: 0, width: innerWidth, height: innerHeight}`, which is not
        # the viewport - it is the top-left corner of the DOCUMENT, at viewport
        # size. Two promises broke on that one line, both silently:
        #
        #   * scrolling did nothing. `scrollTo(0, 3000)` then `screenshot()`
        #     returned the top of the page, and the caller has no way to see
        #     that: the image is a valid screenshot of somewhere else. For an
        #     agent that scrolls and looks, every look answered the same thing.
        #   * `full_page=True` was never read here at all, so it returned the
        #     viewport-sized top corner too. Measured on a 4000px document:
        #     800x600 where 800x4000 was asked for.
        #
        # Both are the same defect - the clip was computed from nothing - so
        # both are fixed by computing it from the page: where the viewport
        # actually is, or how big the document actually is.
        #
        # The SIZE of the viewport is the one the client knows, not the height of
        # the moment: see below.
        #
        # A clip the CALLER supplied is passed through untouched. Playwright
        # documents it in page coordinates, which is what the engine wants, so
        # there is nothing to translate.
        # ⛔ THE REFUSALS ARE `_refuse_unserved_screenshot_parameters`, THE FIRST THING HERE AND THE FIRST THING IN THE ELEMENT'S SCREENSHOT.
        # It is idempotent, so the element's call, which hands its rectangle and the caller's parameters to this one, passes it twice
        # and the second pass is the same answer.
        _refuse_unserved_screenshot_parameters(params)
        clip = params.get("clip")
        if not clip:
            box = self.injected.evaluate(
                self.frame.frame_id,
                "({x: window.scrollX, y: window.scrollY,"
                " width: window.innerWidth, height: window.innerHeight,"
                " fullScreen: document.fullscreenElement !== null,"
                " fullWidth: Math.max(document.documentElement.scrollWidth,"
                "                     document.body ? document.body.scrollWidth : 0),"
                " fullHeight: Math.max(document.documentElement.scrollHeight,"
                "                      document.body ? document.body.scrollHeight : 0)})")
            # A page that cannot be measured still gets photographed, at the viewport the session declared for it (`planning_viewport`:
            # the size the client was told, or the one the screen of the seed declares), never at a size of nobody's. Failing here would
            # turn an unusual page into no screenshot at all.
            if not box:
                size = self.planning_viewport()
                if not size:
                    raise ProtocolException(
                        "screenshot: the page could not be measured and this session declared no viewport to take its size from")
                box = {"x": 0, "y": 0, "width": size["width"], "height": size["height"],
                       "fullWidth": size["width"], "fullHeight": size["height"]}
            # Playwright's screenshotter takes the emulated viewport and measures the page only when there is none. A notification
            # bar takes height from the page while it is up and gives it back when it leaves; it takes no width. A page of another
            # width shows something else than that viewport (a popup of its own size, a zoom), and full screen releases it here.
            viewport = self.told_viewport()
            if viewport and not box.get("fullScreen") and abs(box["width"] - viewport["width"]) <= 1:
                box = dict(box, width=viewport["width"], height=viewport["height"])
            if params.get("fullPage"):
                clip = {"x": 0, "y": 0,
                        "width": box["fullWidth"], "height": box["fullHeight"]}
            else:
                clip = {"x": box["x"], "y": box["y"],
                        "width": box["width"], "height": box["height"]}
        result = self.send("Page.screenshot", only_set({
            "mimeType": "image/jpeg" if params.get("type") == "jpeg"
                        else "image/png",
            "clip": clip,
            "quality": params.get("quality"),
            # ⛔ THE SCALE IS THE CALLER'S, and it is the engine that applies it: `"css"` is a picture in CSS pixels
            # (1280x720 for a 1280x720 viewport at any ratio), `"device"` and no `scale` a picture in device pixels
            # (1600x900 at 1.25). Stock Playwright's Firefox sends `omitDeviceScaleFactor: scale === "css"`; this sent
            # False for everything and ignored `scale`, so `scale="css"` gave device pixels at any ratio but 1. The
            # element's screenshot ends here too (`ElementHandleDispatcher.op_screenshot` hands its rectangle to this
            # call with the caller's params), so the page, the full page, a clip and an element all agree.
            "omitDeviceScaleFactor": params.get("scale") == "css",
        }), timeout=self.frame._timeout(params)) or {}
        # ⛔ BASE64 IN, BASE64 OUT. The client decodes it; decoding here and
        # handing back bytes puts a str() of a bytes object in the answer.
        return {"binary": result.get("data")}

    # ── page-level odds and ends ────────────────────────────────────────────
    def op_request_gc(self, params: Dict) -> Any:
        """⛔ `Heap.collectGarbage` really does collect, and it is SLOW - it was
        once used as a "bare command" to measure transport latency and reported
        26,8 ms of browser work as if it were ours. It is the right command
        here, and the wrong one to benchmark with. Sent with this page's session
        (`self.send`): Juggler answers it from its PAGE handler, and the browser-level
        connection (`self.conn`) gets 'Handler for does not implement method'."""
        self.send("Heap.collectGarbage", {}, timeout=None)
        return None

    def op_add_script_tag(self, params: Dict) -> Any:
        return self.frame.op_add_script_tag(params)

    def op_add_style_tag(self, params: Dict) -> Any:
        return self.frame.op_add_style_tag(params)

    @staticmethod
    def _since_navigation(log: List[Dict], mark: Optional[Dict], asked: Optional[str]) -> List[Dict]:
        """`console_messages()` and `page_errors()`: Playwright's default is what came since the main frame's last new document, and "all" is the whole
        log. A mark the log no longer holds (cleared, or pushed out) cuts nothing."""
        entries = list(log)
        if asked != "all":
            for index in range(len(entries) - 1, -1, -1):
                if entries[index] is mark:
                    return entries[index + 1:]
        return entries

    def _take_past_messages(self, params: Dict) -> None:
        """What the page's documents said before the engine listened to them: Firefox keeps it, and the engine hands it over (`late`)
        before it answers, so it is in the logs when its answer is here. ⛔ NOTHING IS ASKED WHILE A DIALOG IS OPEN: what goes to the
        page's process is held until the dialog closes, and the caller of this read may be its `dialog` listener, the one who closes
        it. A process that does not answer within the bound of the command (a script that does not end) leaves the logs as they are."""
        if any(rank > self._dialogs_left_behind for _, rank, _ in list(self._dialogs_open.values())):
            return
        try:
            self.send("Page.takePastMessages", {}, timeout=_caller_timeout(params))
        except (juggler.TargetClosedError, TimeoutError):
            pass    # the page is gone, or its process is busy: the logs hold what was told until now

    def op_console_messages(self, params: Dict) -> Any:
        self._take_past_messages(params)
        return {"messages": self._since_navigation(self._console_log, self._console_mark, params.get("filter"))}

    def op_page_errors(self, params: Dict) -> Any:
        self._take_past_messages(params)
        kept = self._since_navigation(self._error_log, self._error_mark, params.get("filter"))
        # The log holds the live event; the reply holds only its SerializedError.
        return {"errors": [entry["error"] for entry in kept]}

    def op_clear_console_messages(self, params: Dict) -> Any:
        self._console_cleared_at = time.monotonic()
        self._console_log.clear()
        return None

    def op_clear_page_errors(self, params: Dict) -> Any:
        self._error_cleared_at = time.monotonic()
        self._error_log.clear()
        return None

    # ── web storage ───────────────────────────────────────────────
    #: Read in the utility world, through the Xray: nothing of the page's is called.
    _LOCAL_STORAGE_ENTRIES = "Object.keys(localStorage).map(name => ({name, value: localStorage.getItem(name)}))"

    def local_storage_of_the_main_frame(self) -> Optional[List]:
        """The localStorage the main frame sees, or None when it cannot be asked (the page is gone, a dialog holds it, its
        document refuses storage). `storage_state` reads it here because a write of a moment ago is this document's."""
        if self._announced_closed or self._dialogs_open:
            return None
        try:
            return self.injected.evaluate(self.frame.frame_id, self._LOCAL_STORAGE_ENTRIES)
        except Exception:
            return None

    def _storage(self, params: Dict, code: str, *args) -> Any:
        """localStorage or sessionStorage, in the PAGE's own world.

        ⛔ THE CALLER'S WORLD, and this one is not a style choice: web storage
        is keyed by ORIGIN and the utility world sandbox has an ExpandedPrincipal,
        while the caller's world has the page's principal.
        Reading it from there does not raise - it answers a DIFFERENT store,
        empty, and the caller concludes the site saved nothing.

        ⛔ AND THE KIND IS VALIDATED. `kind` arrives as a string from the
        client; interpolating it into the expression would let anything through
        and produce a JavaScript error the caller cannot read.
        """
        kind = params.get("kind")
        if kind not in ("localStorage", "sessionStorage"):
            raise ProtocolException(
                "unknown storage kind %r: the two are localStorage and "
                "sessionStorage" % kind)
        return self.injected.evaluate_in_caller(
            self.frame.frame_id, code % ((kind,) + args))

    def op_storage_items(self, params: Dict) -> Any:
        items = self._storage(params,
                              "(() => { const s = window.%s; const o = [];"
                              " for (let i = 0; i < s.length; i++) {"
                              "   const k = s.key(i);"
                              "   o.push({name: k, value: s.getItem(k)}); }"
                              " return o; })()")
        return {"items": items or []}

    def op_storage_get(self, params: Dict) -> Any:
        value = self._storage(params, "window.%s.getItem(%s)",
                              _js_string(params["name"]))
        return {"value": value}

    def op_storage_set(self, params: Dict) -> Any:
        self._storage(params, "window.%s.setItem(%s, %s)",
                      _js_string(params["name"]), _js_string(params["value"]))
        return None

    def op_storage_remove(self, params: Dict) -> Any:
        self._storage(params, "window.%s.removeItem(%s)",
                      _js_string(params["name"]))
        return None

    def op_storage_clear(self, params: Dict) -> Any:
        self._storage(params, "window.%s.clear()")
        return None

    def op_add_init_script(self, params: Dict) -> Any:
        """A script the caller wants run before anything on every document.

        ⛔ IT WAS MISSING, AND THE REFUSAL LAYER SAID SO CORRECTLY: the name
        is INSIDE the perimeter, so its absence was a gap and not a decision.
        Nothing in the transport judgement reached it - none of those five
        files calls it - and it turned up the first time a REALNESS gate ran on
        this path, which is the argument for running those on both transports
        rather than on the one they were written against.

        The list itself is owned by `InjectedScript`, because the engine's
        command REPLACES the whole set and the utility world lives in it.
        """
        source = params.get("source") or ""
        self.injected.add_init_script(source)
        handle = DisposableDispatcher(
            self.server, self,
            lambda: self.injected.remove_init_script(source))
        return {"disposable": handle.channel}

    #: The events the client listens for on this page (`updateSubscription`); the context's are its own `listened`.
    listened: frozenset = frozenset()

    def _heard(self, event: str) -> bool:
        """Whether the page or its context has a listener for this event: what Playwright's server asks before it tells a request."""
        return event in self.listened or event in self.context.listened

    def op_update_subscription(self, params: Dict) -> Any:
        """Turn a client-side event subscription into an engine-side one.

        Every change goes to the core (`Lifecycle.listen`), which asks the engine for the events somebody listens for: a request
        nobody listens for is not sent here at all. The network events are told only to whoever listens (`_heard`). Console,
        dialogs and the rest are emitted unconditionally. `fileChooser` also arms
        the engine, and it is the case that makes a no-op WRONG rather
        than merely incomplete: Juggler does not report a file picker unless it
        has been told to intercept it, so the subscription is the only thing
        that arms the engine. Without this, `page.expect_file_chooser()` waits
        for an event nobody will ever send and dies on its own timeout, with
        nothing in the log saying why.

        ⛔ APPLIED UP TO THE WRITE, NOT UP TO THE ENGINE'S ANSWER. The client sends this message with no reply, and the click that
        opens the dialog follows at once on the same connection: the transport starts that next message only after this handler
        has returned (`transport.Turns`), so what this handler must have done by then is the command WRITTEN to the engine (the
        engine takes its commands in the order they are written, so the click is read after the interception is armed). It does not
        wait for the answer: that would hold the next message of the connection for as long as the engine takes, for nothing the next
        message needs.

        The answer is waited for on a thread of its own, never by the worker (it would hold a worker of the pool) and never by the
        engine's reader (the answer can only come through it). An engine error is kept in `handler_errors`, where this repository
        keeps what no caller can be told: the client sent this with no reply and nobody is left to receive an error. A page closed
        or a connection ended while waiting (`TargetClosedError`, `Interrupted`) is not an error of the subscription: the page that
        was being armed no longer exists, so nothing is kept. A failure to WRITE is raised here, as it always was.
        """
        self.listened = _listening(self.listened, params)
        self.lifecycle.listen("client", self.listened)
        if params.get("event") == "fileChooser":
            pending = self.conn.send_async(
                "Page.setInterceptFileChooserDialog",
                {"enabled": bool(params.get("enabled"))},
                session=self.session)
            self.context.browser.thread_starter.start(
                target=self._await_file_chooser_subscription, args=(pending,),
                name="invpw-file-chooser-subscription")
        return None

    def _await_file_chooser_subscription(self, pending: Any) -> None:
        """The answer of `Page.setInterceptFileChooserDialog` (see `op_update_subscription`), on the thread made for it."""
        _keep_engine_error(self.conn, pending, "Page.setInterceptFileChooserDialog")

    def op_run_before_unload(self, params: Dict) -> Any:
        """⛔ `close(run_before_unload=True)` means: let the page show its
        `beforeunload` dialog. Answering it is the CALLER's job through the
        dialog event, so this must not close the page itself - doing that
        would dismiss the very dialog the option exists to raise."""
        self.injected.evaluate_in_caller(self.frame.frame_id, "window.close()")
        return None

    def op_touchscreen_tap(self, params: Dict) -> Any:
        _refuse_tap(self.context)

    def op_requests(self, params: Dict) -> Any:
        """`page.requests()`, also with the requests nobody listened for: the engine holds them, and hands them over (`late`) before
        it answers, so they are in the log when its answer is here."""
        try:
            self.conn.send("Page.takePastRequests", {}, session=self.session)
        except juggler.TargetClosedError:
            pass    # the page is gone: the log holds what was told until now
        return {"requests": [r.channel for r in list(self._request_log)]}

    # ── expose_binding / expose_function ────────────────────────────────────
    def op_expose_binding(self, params: Dict) -> Any:
        """`page.expose_binding` / `page.expose_function`: the function `name` on this page, in the page's own world
        (a site can see it, which is what the caller asked for, and nothing else: see `_bindings`). The engine makes it
        in every document of the page, present and future, in every process the frames live in."""
        name = params["name"]
        self.context.require_binding_engine()
        self._exposed.add(name)
        self.send("Page.addBinding", {"name": name})

        def undo() -> None:
            self._exposed.discard(name)
            self.send("Page.removeBinding", {"name": name})
        handle = DisposableDispatcher(self.server, self, undo)
        return {"disposable": handle.channel}

    def _on_binding_called(self, params: Dict) -> None:
        """The page called an exposed function: said to the client in the turn of the message, as Playwright's server does it
        (`PageBinding.dispatch`), and with no question to the engine - a page stopped by the `alert` written after the call could not
        answer one, and the client heard the dialog first."""
        context_id = params.get("executionContextId")
        call = (params["name"], params["seq"], params["args"], params["address"])
        with self.lifecycle._cv:
            waiting = self._calls_waiting.setdefault(context_id, collections.deque())
            waiting.append((self.injected.frame_of_context(context_id), call))
            self._tell_calls(context_id)

    def _tell_all_calls(self) -> None:
        for context_id in list(self._calls_waiting):
            self._tell_calls(context_id)

    def _tell_calls(self, context_id: str, gone: bool = False) -> None:
        """Say the calls of `context_id` that can be said, oldest first. Under the lifecycle's lock. `gone`: the context or its frame is
        over, nothing more will be said of it.

        ⛔ THE CLIENT READS THE ADDRESS OF THE FRAME A CALL NAMES, so a call waits until the frame the client has is on the document that
        called. The engine says a call at once, but holds the commit of an <iframe> of another process that has no name until the embedder
        has said the name (`PageHandler._commitWithTheNameFromTheEmbedder`), with what the frame says after it. So a context the engine
        has not said yet, or a document the frame is not on while one of its navigations is in flight, is waited for: by the event that
        says it, never by time, and the reply of no command waits for it."""
        waiting = self._calls_waiting.get(context_id)
        while waiting and not self._announced_closed:
            frame_id, call = waiting[0]
            frame_id = frame_id or self.injected.frame_of_context(context_id)
            name, seq, args, address = call
            if not gone:
                if frame_id is None:
                    return
                if not self._client_is_on(frame_id, address):
                    waiting[0] = (frame_id, call)
                    return
            waiting.popleft()
            if name not in self._exposed and name not in self.context._exposed:
                continue        # nothing exposed under this name here: the page's promise cannot be answered, and was not offered
            frame = self.frame
            if frame_id is not None and (not gone or frame_id in self._frames):
                frame = self.frame_for(frame_id)
            binding = BindingCallDispatcher(self.server, self, frame, context_id, name, seq, args)
            self.emit("bindingCall", {"binding": binding.channel})
        self._calls_waiting.pop(context_id, None)

    def _client_is_on(self, frame_id: str, address: str) -> bool:
        """False while the frame the client has is not yet on the document at `address` and a navigation of it is in flight.
        `address` is the document's `location.href`, which has no user and password; the engine's addresses keep them."""
        frame = self.frame_for(frame_id)
        if not address or address == _as_the_page_reads_it(frame.url or "about:blank"):
            return True
        known = self.lifecycle.frame(frame_id)
        if known is None:
            return True
        if _as_the_page_reads_it(known.url or "") == address:
            self._reconcile_frames()        # heard by the lifecycle and not yet said: a page being born
            return True
        navigation = known.navigation
        return not (navigation in known._started and navigation not in known.aborted
                    and not any(commit[1] == navigation for commit in known._commits))

    def op_bring_to_front(self, params: Dict) -> Any:
        self.send("Page.bringToFront", {})
        return None

    #: The bound a screencast frame is scaled to fit when the caller gives no
    #: `size`. The frame is the whole WINDOW, chrome included, so this is not
    #: a viewport size; it is a ceiling that keeps a JPEG of a 1920x1080 window
    #: around 100 KB. Frames are never scaled up.
    SCREENCAST_DEFAULT_SIZE = {"width": 1280, "height": 800}
    SCREENCAST_DEFAULT_QUALITY = 80

    #: Frames per second when the caller does not ask for a rate.
    #:
    #: ⛔ TEN AND NOT TWENTY-FIVE, and the caller can ask for either. Measured
    #: 2026-09-08 on the same page, interleaved arms: asking for 10 delivers
    #: 9.6-9.8 fps and 257 KB/s, asking for 25 delivers 23.8-24.0 and 629 KB/s.
    #: Raising the constant would impose two and a half times the bandwidth on
    #: every consumer to serve the one that is watching, and a batch job that
    #: never looks at a frame would pay it too. So the default stays where it
    #: is and somebody watching a window says so.
    #:
    #: The engine's own default is 25 (`fps || 25` in TargetRegistry.js); this
    #: number is the wrapper's opinion, not the engine's.
    SCREENCAST_FPS = 10

    def op_screencast_start(self, params: Dict) -> Any:
        """`page.screencast.start(on_frame=...)`: live JPEG frames of the
        browser WINDOW.

        ⛔ THE WINDOW, NOT THE PAGE, AND THAT IS THE POINT. `page.screenshot()`
        already gives the content viewport. What it can never give is the
        pointer, which is drawn in the chrome document precisely so that no
        page can see it - and a person watching an agent work wants the
        pointer, the tab strip and the address bar. So every screencast this
        server starts asks the engine for `fullWindow`, our own flag on
        `Page.startScreencast`, and the `viewportWidth`/`viewportHeight` the
        client reads on each frame are the captured window's size in device
        pixels.

        Nothing is injected into the page and no script runs in it: the engine
        captures the window through the operating system, in the parent
        process, and the content process is never told.

        ⛔ `record` (a video file) is REFUSED, not ignored. The engine has no
        encoder - the VP8/WebM half of Playwright's screencast was never
        rebuilt - and the refusal at context creation for `record_video_dir`
        is the same decision one level up.
        """
        with self._screencast_lock:
            if self._screencast_id or self._screencast_starting:
                raise ProtocolException(
                    "a screencast is already running on this page; stop it first")
        if params.get("record"):
            raise ProtocolException(
                "screencast to a video FILE is not available: the engine "
                "streams JPEG frames and has no video encoder. Pass "
                "on_frame= to receive the frames instead of path=")
        if not params.get("sendFrames"):
            raise ProtocolException(
                "screencast.start() was called with neither on_frame= nor "
                "path=, so there is nobody to deliver frames to")
        size = params.get("size") or self.SCREENCAST_DEFAULT_SIZE
        quality = params.get("quality")
        if quality is None:
            quality = self.SCREENCAST_DEFAULT_QUALITY
        # ⛔ THE CALLER'S RATE, WHERE THIS IGNORED IT. The engine takes an `fps`
        # and this passed the constant unconditionally, so `screencast.start()`
        # had no way to ask for more - a live view got ten frames a second
        # whatever it wanted, which is what made the pane feel slow after the
        # client's own pause was fixed. Same shape as `quality` and `size`
        # above: the caller decides, the constant is what happens when nobody
        # does.
        fps = params.get("fps")
        if fps is None:
            fps = self.SCREENCAST_FPS
        # ⛔ FROM HERE UNTIL THE ID IS STORED A FRAME CAN ARRIVE, and the
        # handler needs to know it is a start in progress and not a stopped
        # screencast (`_on_screencast_frame`). Claimed under the lock, so two
        # starts cannot both pass the check above either.
        with self._screencast_lock:
            if self._screencast_id or self._screencast_starting:
                raise ProtocolException(
                    "a screencast is already running on this page; stop it first")
            self._screencast_starting = True
            self._screencast_early = None
        try:
            result = self.send("Page.startScreencast", {
                "width": int(size["width"]),
                "height": int(size["height"]),
                "quality": int(quality),
                "fullWindow": True,
                "fps": int(fps),
            })
            screencast_id = result["screencastId"]
        except BaseException:
            # ⛔ EVERY WAY THE START ENDS WITHOUT AN ID COMES HERE, and a stop
            # waiting for it is woken from here: an error reply, a closed
            # pipe (the reader answers each pending command with a "closed"
            # mark, `Connection._read_loop`, and `send` raises
            # `TargetClosedError`), a detach that interrupts the session's
            # waits (`Interrupted`). Nothing is running in the engine, so
            # there is nothing to stop.
            with self._screencast_lock:
                self._screencast_starting = False
                self._screencast_early = None
                self._screencast_stop_pending = False
                self._screencast_changed.notify_all()
            raise
        # ⛔ THE FRAME HELD DURING THE START IS HANDED UP UNDER THE LOCK, in the
        # block that stores the id. Handed up after the lock was let go, a stop
        # on another worker (the client's operations run on four) could clear
        # the id between the two and return, and the frame would reach the
        # client and its ack be posted after the stop was over. Under the lock
        # a stop either comes first (and drops the held frame itself) or waits
        # until frame and ack are out. The reader's frames do not take this
        # path: they hand up outside the lock, in wire order before the reply
        # to the stop.
        #
        # ⛔ A STOP THAT CAME DURING THE START IS DONE HERE. The engine had not
        # answered yet, so `_stop_screencast` (close, detach) found no id and
        # returned, and the engine kept capturing a screencast nobody owned,
        # frames handed up and acknowledged, the next `start()` told "already
        # running". It left `_screencast_stop_pending`: the id is not stored,
        # the held frame is dropped (no hand-up) and the engine is stopped
        # from here, with `post` like `_stop_screencast` (the page may be
        # closing, and a failed stop is not this start's to report). The post
        # goes out under the lock, before `_screencast_starting` is cleared,
        # so a new start cannot send its command ahead of it. A stop from
        # `op_screencast_stop` waits instead: `notify_all` wakes it once the
        # id is in (it then stops that id) or the flag was handled.
        with self._screencast_lock:
            try:
                self._screencast_starting = False
                early, self._screencast_early = self._screencast_early, None
                if self._screencast_stop_pending:
                    self._screencast_stop_pending = False
                    self.conn.post("Page.stopScreencast", {}, session=self.session)
                else:
                    self._screencast_id = screencast_id
                    if early is not None:
                        self._hand_up_screencast_frame(screencast_id, early)
            finally:
                # Also when the hand-up raises: a stop must never be left waiting.
                self._screencast_changed.notify_all()
        # The client's `start()` reads an optional `artifact` from the reply
        # for the video-file case, which does not exist here.
        return {}

    def op_screencast_stop(self, params: Dict) -> Any:
        sleeping = waiting.Sleeps(self._screencast_changed)
        with self._screencast_changed:
            # ⛔ A START IN PROGRESS IS WAITED FOR, on its end and nothing else:
            # until it stores the id this stop would find none, return, and
            # leave the engine's screencast running. The start always ends
            # (its reply, an error reply, or the connection closing wakes the
            # pending command) and notifies from both of its exits.
            while self._screencast_starting:
                sleeping.sleep(None)
            running = self._screencast_id
            self._screencast_id = None
            self._screencast_early = None
        if not running:
            return None
        self.send("Page.stopScreencast", {})
        return None

    def op_noop(self, params: Dict) -> Any:
        return None

    def op_close(self, params: Dict) -> Any:
        """Close THIS page, and only this page.

        ⛔ `Page.close`, NOT `Browser.removeBrowserContext`. Removing the
        context is right for a page created by `browser.new_page()`, where the
        client made an implicit context that exists only for it - and wrong for
        every other page: a caller who opens three pages in one context and
        closes one would lose all three, plus its cookies and its storage. The
        earlier version did the second thing always, and it looked correct
        because the tests open one page per context.
        """
        return self.send_now("close", params)()

    def of_page(self) -> "PageDispatcher":
        return self

    @property
    def unwritten(self) -> set:
        """The calls of this page (its frames', its elements') taken and not ended, each a `CallLog` that says whether it has written."""
        return self.__dict__.setdefault("_unwritten", set())

    def may_send_now(self, method: str) -> bool:
        """⛔ A close is written by its worker only when no call of the page taken before it still has its first command to write: written
        ahead of a `goto` not awaited, the navigation the client asked for would never leave. Otherwise it goes to the pool, with no wait
        for the others: a call that writes nothing (`waitForTimeout`) does not hold it."""
        return method != "close" or all(call.written for call in tuple(self.unwritten))

    @property
    def owed_answers(self) -> set:
        """The dialog answers the client has sent and that are not written yet, one event each."""
        return self.__dict__.setdefault("_owed_answers", set())

    def send_now(self, method: str, params: Dict) -> Callable[[], Any]:
        # Kept before anything is closed, so every call this close ends says it (`why_closed`); the first reason given stays.
        self.close_reason = self.close_reason or params.get("reason")
        owed = list(self.owed_answers)
        if owed:
            return functools.partial(self._close_after, owed)
        return self._send_close()

    @property
    def closes_waiting(self) -> List[Callable[[], None]]:
        """The `decided` of each `close` of this page that is waiting for its end."""
        return self.__dict__.setdefault("_closes_waiting", [])

    def _close_after(self, owed: List[threading.Event]) -> None:
        """A close the client sent after its answer to a dialog: written once that answer is."""
        for answered in owed:
            waiting.about_to_wait(False)
            answered.wait()
        return self._send_close()()

    def _send_close(self) -> Callable[[], Any]:
        """Write `Page.close` and return what waits for the close to end. Run by the worker that took the client's `close`
        (`SENT_AT_ONCE`): nothing here waits."""
        self._stop_screencast()
        # The reply is decided by the end of the page, not by the engine's answer: `announce_closed` says it, after `close` and `__dispose__`.
        decided = keep_the_place()
        if decided is not None:
            self.closes_waiting.append(decided)
        try:
            written = self.conn.send_async(
                "Page.close", {"runBeforeUnload": False},
                session=self.session)
        except Exception:
            # The target or the connection is already gone: nothing is left to wait for.
            return functools.partial(self._close_ended, None)
        return functools.partial(self._close_ended, written)

    def _close_ended(self, written: Any) -> None:
        """Wait for the engine's answer to `Page.close` and for the page to be over; `written` is None when it could not be sent."""
        if written is None:
            self.announce_closed()
            return None
        try:
            written.wait(None)
        except Exception:
            # The target or the connection is already gone: nothing is left to wait for.
            self.announce_closed()
            return None
        # ⛔ THE CLOSE ENDS WHEN THE ENGINE DETACHES THE TARGET, not when it answers. The engine answers `Page.close` first and closes
        # the tab in a later task: the requests a route still holds fail (`Network.requestFailed`) and the target detaches
        # (`Browser.detachedFromTarget`) after the reply. The page is announced closed by that detach, on the reader thread in wire
        # order (`BrowserDispatcher._handle_detach`), so what the engine sent before it reaches the page's handlers and `close` and
        # `__dispose__` go to the client before the reply to the client's `close`, as the driver's `close()` does (it awaits the page's
        # `closedPromise`, resolved by the detach).
        #
        # ⛔ NO LOCK IS HELD HERE and no time is waited: the detach is handled on the reader thread, which takes the page's `_close_lock`
        # and the browser's lock, and this thread is never the reader (a command is served by a worker). Three things end the wait: the
        # page announced closed (the detach, its context closing, a failed adoption), the detach of its target while the target's adoption
        # record still exists, and the end of the connection (a browser that dies sends no detach): `add_close_listener` calls the
        # function at once when the connection has already ended.
        ended = self._ended.set
        self.conn.add_close_listener(ended)
        try:
            waiting.about_to_wait(False)
            self._ended.wait()
        finally:
            self.conn.remove_close_listener(ended)
        # ⛔ The session, the context's list and the browser's target map are
        # all left inside `announce_closed` (`BrowserDispatcher._page_over`),
        # not here: the engine's detach for this same target ends the page
        # too, and two places doing the bookkeeping is how one of them forgets.
        # It has run already on the normal path; here it only makes sure (a
        # connection that ended, a detach seen by the adoption's record), and
        # when the announcing thread is still inside it this call waits for
        # its lock, so `close` and `__dispose__` are sent before this returns.
        self.announce_closed()
        return None

    @property
    def _over(self) -> threading.Event:
        """Set when the page is over, whichever way (closed, detached by the engine, its context closed, disposed): what a wait that has
        nothing to wait for on a closed page wakes on (`wait_while_open`). Made on first use, so every way a page is made has one."""
        return self.__dict__.setdefault("_over_event", threading.Event())

    def released(self) -> None:
        """The page left the registry (its own `dispose`, or an ancestor's): whoever waits on it wakes (`wait_while_open`)."""
        self._over.set()
        if "_requests" in self.__dict__:
            self._forget_hops()

    @property
    def _announcements(self) -> Announcements:
        """Made by the first event that needs it, on the engine's reader: a page with no file chooser has none."""
        made = self.__dict__.get("_owed_events")
        if made is None:
            made = self.__dict__.setdefault("_owed_events", Announcements())
        return made

    def events_owed(self) -> Optional[Callable[[], None]]:
        owed = self.__dict__.get("_owed_events")
        last = owed.owed() if owed is not None else None
        if last is None:
            return None

        def over() -> bool:        # a closed page, or an engine that is gone, says nothing more
            return self._over.is_set() or bool(getattr(self.conn, "_closed", False))

        return lambda: owed.wait_for(last, over)

    def wait_while_open(self, seconds: float) -> None:
        """Wait `seconds`, unless the page is over or the connection ends first (a browser that dies, or a `stop` without closing it,
        announces nothing): then raise what any command on a closed page raises, at once. A wait that slept through either would hold its
        thread, and the client's own close, for the rest of the time."""
        over = self._over

        def connection_ended() -> None:      # one per waiter: the listeners are a set
            over.set()

        conn = self.conn
        conn.add_close_listener(connection_ended)
        try:
            waiting.about_to_wait(False)
            if over.wait(seconds):
                raise juggler.TargetClosedError("Target page, context or browser has been closed")
        finally:
            conn.remove_close_listener(connection_ended)

    def announce_closed(self) -> None:
        """Tell the client this page is closed, ONCE.

        ⛔ Once, because there are four ways in: the caller closes the page,
        the caller closes the CONTEXT, which tells its pages, the engine
        detaches the target (the site called `window.close()`), and a detach
        that arrived while the page was still being adopted. They can overlap
        - `page.close()` is followed by the engine's detach for the same
        target, and by `context.close()` - and they run on different threads,
        hence the lock rather than a bare flag. A second `close`
        is not obviously harmful on today's client, which resolves a future
        that is already resolved; it is a protocol event that never happens
        against the driver, and the whole point of this exercise is that the
        two answer the same.
        """
        with self._close_lock:
            if self._announced_closed:
                return
            self._announced_closed = True
            # `op_close` waits on this; it announces nothing before taking this lock again, so it returns after `close` and `__dispose__`.
            self._ended.set()
            # Whoever waits on the page wakes (`wait_while_open`).
            self._over.set()
            # ⛔ THE UNSUBSCRIBE AND THE REGISTRIES HANG OFF THE SAME ONCE-GUARD
            # AS THE EVENT, on purpose. Every way a page can end funnels
            # through here, so this is the one place that knows a page is over;
            # putting the removal anywhere else would mean two places deciding
            # it, and the one that got missed would leak a subscriber, a target
            # entry or a buffered session per page exactly as before.
            try:
                self.browser._page_over(self)
            except Exception:
                pass
            self._detach_listeners()
            self.emit("close")
            # ⛔ `dispose` (the `__dispose__` message) rides the SAME lock as
            # the guard above, so two threads ending the page together cannot
            # both pass `dispose`'s own check and send `__dispose__` twice.
            self.dispose()
            # Who waits on the page hears of its end after `close` and `__dispose__`, as from the driver: the waits the reader answers
            # (left by `detach(judge=False)`) and the replies of the page's `close`. Nothing is decided by a closed connection.
            self.lifecycle.judge()
            if not getattr(self.conn, "_closed", False):
                for decided in list(self.closes_waiting):
                    decided()
        # ⛔ `close` FIRST, THEN `__dispose__`, which is the order the driver
        # uses and not a preference: the client resolves the close on the
        # event, and an object disposed before it is announced is one the
        # client has already dropped from its registry when the event arrives.
        #
        # ⛔ AND IT IS A REAL MESSAGE, NOT BOOKKEEPING. Without it the server's
        # guid registry grew by one object per page for the life of the browser
        # - measured 9 at page 0 and 508 at page 499 - and the client's did
        # too, because `_connection.py` only drops an object when it is told
        # to. The driver disposes Page, BrowserContext, Browser, ElementHandle
        # and APIRequestContext; the only one we were missing was Page, which
        # is why the protocol comparison that used to exist needed a fifth
        # dimension to see it: the other four compared `__create__`, initializers,
        # events and parentage, and the event comparison skips every method
        # starting with `__`.




# ── context, browser, browser type ──────────────────────────────────────────
def _as_the_page_reads_it(url: str) -> str:
    """`url` without the user and password of its authority, as `location.href` of its document says it; every other byte stays."""
    scheme, separator, rest = url.partition("://")
    if not separator:
        return url
    end = min((found for found in map(rest.find, "/?#") if found >= 0), default=len(rest))
    return scheme + separator + rest[:end].rpartition("@")[2] + rest[end:]


def _address(context_id: Optional[str], params: Dict) -> Dict:
    """The context a `Browser.*` command is about, in the form Juggler reads.

    ⛔ `None` IS THE DEFAULT CONTEXT, AND IT IS ADDRESSED BY ABSENCE. Juggler
    keeps every context in a Map keyed by its id and registers the default one
    under `undefined`, so an omitted field resolves to it and a `null` does not:
    `Map.get(null)` finds nothing, and the command fails naming no cause. Every
    command that names a context goes through here, so the rule lives once.
    """
    out = dict(params)
    if context_id is None:
        out.pop("browserContextId", None)
    else:
        out["browserContextId"] = context_id
    return out


class StreamDispatcher(Dispatcher):
    """A file handed to the client in chunks: what `Download.save_as` reads.

    The client asks `read` until it gets an empty answer; each chunk is base64.
    """

    TYPE = "Stream"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "read": "reads a chunk of a file of the session from disk",
        "close": "closes a file of the session",
    }

    METHODS = {"read": "op_read", "close": "op_close"}

    def __init__(self, server, parent, path: str) -> None:
        self._file = open(path, "rb")
        super().__init__(server, parent, {})

    def op_read(self, params: Dict) -> Any:
        size = int(params.get("size") or 1024 * 1024)
        return {"binary": base64.b64encode(self._file.read(size)).decode("ascii")}

    def op_close(self, params: Dict) -> Any:
        self._file.close()
        return None

    def released(self) -> None:
        """⛔ ALSO WHEN A PARENT'S DISPOSE FORGETS IT (`Dispatcher.dispose`
        does not call `dispose` on a descendant): the file stayed open."""
        try:
            self._file.close()
        except Exception:
            pass


class WritableStreamDispatcher(Dispatcher):
    """One file a remote client copies INTO this machine: what `set_input_files` with a path does over `connect`.

    A stock client on a remote connection cannot hand the server a path (it is a path of ITS disk): `createTempFiles` made one of these per
    file, the client sends the bytes in `write` chunks (base64) and ends with `close`, and the upload then names the stream
    (`_upload_paths`, `streams`). The file is in the call's folder (`BrowserContextDispatcher.op_create_temp_files`), under the name
    the client gave, and `close` sets its mtime to the client's `lastModifiedMs`, which is what the page reads as `File.lastModified`.

    ⛔ CLOSED IS FINAL. A `write` after `close`, or a second `close`, is refused by name: the file is what the page may already be reading, and
    an `open(..., "wb")` again would empty it. The folder is NOT this object's to remove (a stream that the registry lets go of, by its
    bucket's limit, must not take the file from an input that holds it): it closes the handle, and the context removes the folder.
    """

    TYPE = "WritableStream"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "write": "writes a chunk of a file of the session to disk",
        "close": "closes a file of the session",
    }

    METHODS = {"write": "op_write", "close": "op_close"}

    def __init__(self, server, parent, path: str, last_modified_ms: Any) -> None:
        self.path = path
        self._last_modified_ms = last_modified_ms
        self._io = threading.Lock()
        self._state = "open"
        self._file = open(path, "wb")
        super().__init__(server, parent, {})

    @property
    def closed(self) -> bool:
        return self._state == "closed"

    def op_write(self, params: Dict) -> Any:
        try:
            chunk = base64.b64decode(params.get("binary") or "", validate=True)
        except (ValueError, TypeError) as bad:
            raise ProtocolException("a chunk of a streamed file is base64, and this one is not: %s" % bad)
        with self._io:
            if self._state != "open":
                raise ProtocolException("the stream of %r is closed: a file is written once" % os.path.basename(self.path))
            self._file.write(chunk)
        return None

    def op_close(self, params: Dict) -> Any:
        with self._io:
            if self._state != "open":
                raise ProtocolException("the stream of %r is closed already" % os.path.basename(self.path))
            self._file.close()
            self._state = "closed"
        if self._last_modified_ms is not None:
            stamp = int(self._last_modified_ms) * 1_000_000
            os.utime(self.path, ns=(stamp, stamp))
        return None

    def release_file(self) -> None:
        """Let go of the open handle, and of nothing else: a Windows folder cannot be removed while a file of it is open."""
        with self._io:
            if self._state == "open":
                self._state = "abandoned"
                try:
                    self._file.close()
                except Exception:
                    pass

    def released(self) -> None:
        """⛔ ALSO WHEN A PARENT'S DISPOSE FORGETS IT (a client that drops in the middle of the copy: its context closes and the stream goes with it)."""
        self.release_file()


class ArtifactDispatcher(Dispatcher):
    """One download, as Playwright's server has it (`server/artifact.ts`).

    ⛔ CREATED WHEN THE ENGINE SAYS `Browser.downloadCreated`, finished when it
    says `Browser.downloadFinished`. Both arrive on the reader thread; the
    methods below run on a caller's thread and wait for the finish on the one
    condition of the server's artifacts (`Server.artifacts_changed`), so a
    `save_as` asked mid-transfer returns the complete file.
    """

    TYPE = "Artifact"
    IN_ENGINE_ORDER = frozenset({"cancel", "delete", "failure", "pathAfterFinished", "saveAsStream", "stream"})
    METHODS = {
        "pathAfterFinished": "op_path_after_finished",
        "saveAs": "op_save_as",
        "saveAsStream": "op_save_as_stream",
        "failure": "op_failure",
        "stream": "op_stream",
        "cancel": "op_cancel",
        "delete": "op_delete",
    }

    def __init__(self, server, parent: "BrowserContextDispatcher", uuid: str,
                 path: str) -> None:
        self.uuid = uuid
        self.path = path
        #: Read and written under `server.artifacts_changed`, as `error` and `_decided` are.
        self.finished = False
        #: `decided` of each call waiting for the end (`way_out.keeping_the_place`): called as the engine says it, before any waiter is woken.
        self._decided: List[Callable[[], None]] = []
        self.error: Optional[str] = None
        #: How many `save_as` or streams are reading the file: the end of the context waits for none before it removes it.
        self._readers = 0
        super().__init__(server, parent, {"absolutePath": path})

    def report_finished(self, error: Optional[str]) -> None:
        """The first end of a download is its end, as in stock (`Artifact.reportFinished`): a finish that arrives after the browser
        has gone changes nothing."""
        with self.server.artifacts_changed:
            if not self._ends_with(error):
                return
            for decided in self._decided:
                decided()
            self.wake()

    def _ends_with(self, error: Optional[str]) -> bool:
        """Note how the download ends; False when it had ended already. Who waits is woken by the caller."""
        with self.server.artifacts_changed:
            if self.finished or self.error is not None:
                return False
            self.error = error
            return True

    def wake(self) -> None:
        """Wake who waits, with nothing decided for a call still on the list: the end of the browser, once its contexts are gone."""
        with self.server.artifacts_changed:
            self._decided = []
            self.finished = True
            self.server.artifacts_changed.notify_all()

    def _told_when_finished(self, decided: Optional[Callable[[], None]]) -> None:
        """`decided` of a call about to wait for the end; None, or once it has ended, keeps nothing."""
        with self.server.artifacts_changed:
            if decided is not None and not self.finished:
                self._decided.append(decided)

    def released(self) -> None:
        """⛔ THE BROWSER'S INDEX BY UUID LET GO TOO: it kept every download of
        every context for the life of the browser, the path and the Event
        with it."""
        self.parent.browser._artifacts.pop(self.uuid, None)

    def wait_for_readers(self) -> None:
        """Return once no `save_as` is copying the file and no stream of it is being opened. Called with the artifact already disposed, so a
        reader that comes later is refused."""
        sleeps = waiting.Sleeps(self.server.artifacts_changed)
        with self.server.artifacts_changed:
            while self._readers:
                sleeps.sleep(None)

    @contextlib.contextmanager
    def _reading_the_file(self):
        """The file is being copied or opened: `wait_for_readers` waits for the end of it. Refused once the target is gone."""
        with self.server.artifacts_changed:
            self._refuse_if_gone()
            self._readers += 1
        try:
            yield
        finally:
            with self.server.artifacts_changed:
                self._readers -= 1
                self.server.artifacts_changed.notify_all()

    def _refuse_if_gone(self) -> None:
        if self.disposed:
            raise ProtocolException("Target page, context or browser has been closed")

    def _until_finished(self) -> None:
        """Wait for the download to end, or for the target to go: a page, a context or a browser that closes ends the wait. A download
        failed by the end of the browser is woken once its contexts are gone, so the error follows `close` and `__dispose__`."""
        with keeping_the_place() as decided:
            self._told_when_finished(decided)
            waiting.about_to_wait(False)
            with self.server.artifacts_changed:
                while not self.server.artifacts_changed.wait_for(lambda: self.finished, 0.2):
                    if self.disposed and self.error is None:
                        raise ProtocolException("Target page, context or browser has been closed")

    def _wait(self) -> None:
        self._until_finished()
        if self.error:
            raise ProtocolException(self.error)

    def op_path_after_finished(self, params: Dict) -> Any:
        self._wait()
        return {"value": self.path}

    def op_save_as(self, params: Dict) -> Any:
        self._wait()
        import shutil
        target = params["path"]
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
        with self._reading_the_file():
            shutil.copyfile(self.path, target)
        return None

    def op_save_as_stream(self, params: Dict) -> Any:
        self._wait()
        with self._reading_the_file():
            return {"stream": StreamDispatcher(self.server, self, self.path).channel}

    def op_stream(self, params: Dict) -> Any:
        return self.op_save_as_stream(params)

    def op_failure(self, params: Dict) -> Any:
        self._until_finished()
        return {"value": self.error}

    def op_cancel(self, params: Dict) -> Any:
        if not self.finished:
            self.parent.browser.conn.send("Browser.cancelDownload",
                                          {"uuid": self.uuid}, timeout=None)
        return None

    def op_delete(self, params: Dict) -> Any:
        self.op_cancel(params)
        with keeping_the_place() as decided:
            self._told_when_finished(decided)
            waiting.about_to_wait(False)
            with self.server.artifacts_changed:
                self.server.artifacts_changed.wait_for(lambda: self.finished, 10)
        try:
            os.remove(self.path)
        except OSError:
            pass
        return None


class BrowserContextDispatcher(Dispatcher):
    TYPE = "BrowserContext"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "updateSubscription": "writes what the context listens for and does not wait for the answer, or does nothing",
        "setTestIdAttributeName": "stores a name: bookkeeping",
        "addCookies": "one engine command of the parent process",
        "cookies": "one engine command of the parent process",
        "clearCookies": "one engine command of the parent process",
        "clearPermissions": "one engine command of the parent process",
        "setOffline": "one engine command of the parent process",
        "setExtraHTTPHeaders": "refuses at once: not wired",
        "setNetworkInterceptionPatterns": "two engine commands of the parent process (the interception switch)",
        "setWebSocketInterceptionPatterns": "refuses at once: not implemented",
        "createTempFiles": "makes a folder and the streams that fill it: disk and bookkeeping",
    }

    IN_ENGINE_ORDER = frozenset({
        "addInitScript", "exposeBinding", "addCookies", "cookies", "clearCookies", "grantPermissions",
        "clearPermissions", "setGeolocation", "setSessionGeo", "setSessionRoad", "setOffline", "storageState",
        "setStorageState", "setNetworkInterceptionPatterns", "close", "newPage"
    })
    METHODS = {
        "newPage": "op_new_page",
        "close": "op_close",
        "updateSubscription": "op_update_subscription",
        "addInitScript": "op_context_init_script",
        "exposeBinding": "op_expose_binding",
        "addCookies": "op_add_cookies",
        "cookies": "op_cookies",
        "clearCookies": "op_clear_cookies",
        "grantPermissions": "op_grant_permissions",
        "clearPermissions": "op_clear_permissions",
        "setGeolocation": "op_set_geolocation",
        "setSessionGeo": "op_set_session_geo",
        "setSessionRoad": "op_set_session_road",
        "setOffline": "op_set_offline",
        "setTestIdAttributeName": "op_set_test_id_attribute",
        "pause": "op_pause",
        "setExtraHTTPHeaders": "op_set_extra_headers",
        "storageState": "op_storage_state",
        "setStorageState": "op_set_storage_state",
        "setNetworkInterceptionPatterns": "op_set_interception",
        "setWebSocketInterceptionPatterns": "op_set_ws_interception",
        "registerSelectorEngine": "op_register_selector_engine",
        "createTempFiles": "op_create_temp_files",
    }

    #: The events the client listens for on this context (`updateSubscription`): every page of it, popups included, tells them.
    listened: frozenset = frozenset()

    def op_update_subscription(self, params: Dict) -> Any:
        """The events of the context: every page of it tells them, popups included. The engine sends the requests of those pages only
        for the events somebody listens for, so it is told (written, not waited for: the client sends this with no reply, and what
        follows it on the connection is read after the write), and so is the core of each page, which counts for `networkidle`."""
        with self._listened_lock:
            # A client that stops listening takes away what it declared, never what every page of this server observes.
            listened = _listening(self.listened, params) | self.server.pages_always_hear
            if listened == self.listened:
                return None
            self.listened = listened
            self._tell_engine_listened()
            for page in list(self.pages):
                page.lifecycle.context_listens(listened)
        return None

    def _tell_engine_listened(self) -> None:
        params: Dict[str, Any] = {"events": sorted(self.listened)}
        if self.context_id is not None:
            params["browserContextId"] = self.context_id
        try:
            pending = self.conn.send_async("Browser.setListenedEvents", params)
        except juggler.TargetClosedError:
            return
        self.browser.thread_starter.start(
            target=_keep_engine_error, args=(self.conn, pending, "Browser.setListenedEvents"),
            name="invpw-listened-events")

    def tell_listened(self, page: "PageDispatcher") -> None:
        """A page that joined the context is told what the context listens for, also a change made while the page was being built."""
        with self._listened_lock:
            page.lifecycle.context_listens(self.listened)

    def __init__(self, server, browser: "BrowserDispatcher", options: Dict,
                 context_id: Optional[str]) -> None:
        self.browser = browser
        #: The folders of this context's `createTempFiles` calls, removed when it ends (`released`).
        self._upload_folders: List[str] = []
        self._upload_folders_lock = threading.Lock()
        self.options = options
        #: `selectors.set_test_id_attribute`, for the scripts of this context's pages: the client passes it with a new context and
        #: sends it again to each context it changes afterwards. None is the script's own default.
        self.test_id_attribute: Optional[str] = options.get("testIdAttributeName")
        #: `None` is the DEFAULT context - userContextId 0, the one whose
        #: cookies and storage are the profile's. It is what a persistent
        #: launch hands back; every other context is a Juggler container.
        self.context_id = context_id
        #: ⛔ Set by `begin_closing`, the FIRST step of `op_close`, and never cleared: `disposed` comes at the END of the close, and in between the
        #: engine takes the targets away, so whoever asked `disposed` read a tab of a closing context as a tab that went away by itself.
        self.closing = False
        #: `announce_closed` once: a close and the end of the engine can both reach it, from two threads.
        self._announce_lock = threading.RLock()
        self._announced_closed = False
        # ⛔ THE THREE CHILDREN COME FIRST. `_browser_context.py` resolves all
        # of them with `from_channel` inside its constructor, so a context whose
        # initializer names one that does not exist yet raises before any page.
        debugger = DebuggerDispatcher(server, browser)
        debugger.emit("pausedStateChanged", {})
        tracing = TracingDispatcher(server, browser)
        request_context = APIRequestContextDispatcher(
            server, browser, {"tracing": tracing.channel})
        request_context.emit("__adopt__", {"guid": tracing.guid})
        super().__init__(server, browser, {
            "debugger": debugger.channel,
            "requestContext": request_context.channel,
            "tracing": tracing.channel,
            "options": options,
            # ⛔ `isChromium` was here and is gone: the vendored client never
            # reads it, and the Node driver does not send it either. An
            # initializer field nobody consumes is not free - it is a claim
            # about the protocol that the next reader has to check before
            # touching, and the protocol diff reports it forever.
        })
        for child in (debugger, request_context, tracing):
            self.emit("__adopt__", {"guid": child.guid})
            # ⛔ ADOPTED ON THE WIRE, AND ADOPTED HERE TOO. They were announced
            # under the browser (the client needs a parent it already knows) and
            # adopted by the context, and `dispose` forgets what lies under the
            # object that goes: left at the browser, the three outlived every context
            # that made them, three registry entries per context for the life of
            # the browser (measured at 500 contexts: 1,500). The page does the
            # same with its main frame. The wire does not change.
            server.adopt(child, self)
        self.pages: List[PageDispatcher] = []
        #: `listened`, the engine's copy of it and what the pages were told change together, one change at a time.
        self._listened_lock = threading.Lock()
        #: The origins a frame of this context has committed a document of, in the order first seen, also those no page shows now:
        #: what `storage_state` reads (Playwright's `_origins`). Filled by the pages from `Page.navigationCommitted`.
        self.visited_origins: Dict[str, None] = {}
        #: The values of the session this context follows (`persona_file.follows`): those its caller did not write for it. Set by the browser
        #: when it makes the context; a change of the persona file reaches only the values it follows.
        self.follows: frozenset = frozenset()
        self.intercepting = False
        #: The caller's context-level init scripts, in order. The engine's
        #: command replaces the list, so the accumulation lives here.
        self._init_scripts: List[str] = []
        #: The names `context.expose_binding` exposed.
        self._exposed: Set[str] = set()
        # What the server makes every page observe (`pages_always_hear`) is listened to by the context from its birth: the engine was told
        # for the context with its other options (`_apply_context_options`), so nothing goes to the session of a page being built.
        self.listened = getattr(server, "pages_always_hear", frozenset())

    @property
    def conn(self) -> "juggler.Connection":
        return self.browser.conn

    def require_binding_engine(self) -> None:
        """Exposed functions need the engine that makes the function itself. With an engine that does not, they REFUSE: the
        way around it is JavaScript of the driver in the page's world, which the page can read."""
        if not _bindings.engine_supports(self.browser.engine_dir):
            raise ProtocolException(
                "expose_function() and expose_binding() need a newer engine than this one (the one with "
                "Runtime.deliverBindingResult): this engine would have to run JavaScript of the driver in the page to "
                "make the function, and a page can read it")

    def op_expose_binding(self, params: Dict) -> Any:
        """`context.expose_binding` / `context.expose_function`: the function `name` on every page of the context,
        present and future. The engine makes it in every document of every page, in every process (see `_bindings`);
        one registration, no init script, nothing run by this server in the documents."""
        name = params["name"]
        self.require_binding_engine()
        self._exposed.add(name)
        self._browser_send("Browser.addBinding", {"name": name})

        def undo() -> None:
            self._exposed.discard(name)
            self._browser_send("Browser.removeBinding", {"name": name})
        handle = DisposableDispatcher(self.server, self, undo)
        return {"disposable": handle.channel}

    @property
    def closing_or_closed(self) -> bool:
        """Playwright's `isClosingOrClosed()`: a target lost from this point on is lost with its context."""
        return self.closing or self.disposed

    def released(self) -> None:
        """⛔ THE BROWSER'S LIST LET GO TOO. Every way a context ends passes
        here, and `browser.contexts` kept each one - with its options, its
        owner (the connection that made it, and through it the socket) and
        its init scripts - for the life of the browser."""
        # The id is remembered BEFORE the context leaves the list: a reader that checks the list and then the memory finds it in one
        # of the two.
        closed_ids = getattr(self.browser, "_closed_context_ids", None)
        if closed_ids is not None:
            closed_ids[self.context_id] = None
            limit = self.browser.CLOSED_CONTEXT_MEMORY
            while len(closed_ids) > limit:
                closed_ids.popitem(last=False)
        try:
            self.browser.contexts.remove(self)
        except ValueError:
            pass
        follow = getattr(self.browser, "exit_follow", None)
        if follow is not None:
            follow.forget(self.context_id)
        forget = getattr(self.browser, "_forget_downloads_of", None)
        if forget is not None:
            forget(self.context_id)
        self._remove_upload_folders()
        # The default context is closed by closing the browser, which is still running here: `op_close` removes its downloads afterwards.
        if self.context_id is not None:
            self._remove_downloads(self.server.descendants_of(self))

    def _remove_downloads(self, below: list) -> None:
        """The files this context downloaded go with it, as with Playwright, once nobody is reading them: a `save_as` in course ends first,
        and an open stream of one is closed (a Windows folder with an open file in it does not go).
        `below` is what the context holds, its artifacts and their streams among them."""
        remove = getattr(self.browser, "_remove_downloads_of", None)
        if remove is None:
            return
        for artifact in below:
            if isinstance(artifact, ArtifactDispatcher):
                artifact.wait_for_readers()
        for stream in below:
            if isinstance(stream, StreamDispatcher):
                stream.released()
        remove(self.context_id)

    def op_create_temp_files(self, params: Dict) -> Any:
        """The streams a client on a remote connection copies its files into (`set_input_files` with a path, over `connect`).

        The answer is the stock server's (`BrowserContext.createTempFiles`, playwright 1.61.0): `writableStreams`, one per item and in the item's order,
        and `rootDir` only when the client named a folder - which is refused here, as `set_input_files` refuses a folder everywhere.

        ⛔ ONE NEW FOLDER PER CALL, in the session's upload area (the one `stage_upload` uses), and one file per item in it, under the name the client
        gave (the page reads it as `File.name`; a second call with the same name must not overwrite the first, which an input may still hold).
        EVERY NAME IS CHECKED BEFORE ANYTHING IS MADE: a refused call leaves no folder.

        ⛔ THE FOLDER LIVES AS LONG AS THIS CONTEXT, not as long as the call: a page reads an uploaded file when it submits it, which can be minutes
        after `set_input_files` returned. It goes in `released`, which every end of a context passes - its own `close`, and the close that
        `RemoteEndpoint._client_gone` does for a client that dropped in the middle of a copy.
        """
        if params.get("rootDirName"):
            raise _folder_refused(params["rootDirName"])
        items = params.get("items") or []
        names = [_upload_file_name(item.get("name")) for item in items]
        for n, name in enumerate(names):
            if name in names[:n]:
                raise ProtocolException(
                    "two files of one upload have the same name (%r): the page would read one of them twice" % name)
        folder = tempfile.mkdtemp(dir=self.server.upload_root())
        with self._upload_folders_lock:
            self._upload_folders.append(folder)
        streams: List[WritableStreamDispatcher] = []
        try:
            for name, item in zip(names, items):
                streams.append(WritableStreamDispatcher(self.server, self, os.path.join(folder, name), item.get("lastModifiedMs")))
        except Exception:
            for stream in streams:
                stream.release_file()
            self._remove_upload_folders(folders=[folder])
            raise
        return {"writableStreams": [stream.channel for stream in streams]}

    def _remove_upload_folders(self, folders: Optional[List[str]] = None) -> None:
        """Remove the folders of `createTempFiles` calls - all of them, or the ones named - after closing the files still open in them.

        ⛔ THE HANDLES FIRST: this runs before the registry lets go of the streams (`Dispatcher.dispose` calls the parent's `released` first), and a
        Windows folder with an open file in it does not go. Closing all the context's streams is for the end of the context; a call that failed
        half way closes its own (`op_create_temp_files`).
        """
        with self._upload_folders_lock:
            ending = folders is None
            folders = list(self._upload_folders) if ending else folders
            self._upload_folders = [f for f in self._upload_folders if f not in folders]
        if ending:
            for stream in self.server.descendants_of(self):
                if isinstance(stream, WritableStreamDispatcher):
                    stream.release_file()
        for folder in folders:
            remove_profile(folder)

    def op_context_init_script(self, params: Dict) -> Any:
        """The same, for every page of this context - present and future.

        ⛔ IT WAS `op_noop`, which is the worst of the three possible
        answers. Refusing would have told the caller; doing it would have been
        right; accepting and discarding meant `context.add_init_script(...)`
        returned successfully and the page never saw the script - and a caller
        who adds a stub and then tests for it concludes the SITE removed it.

        The list of the context has one place, the engine, which gives it to every
        page of the context, the pages already open included: the server sends it
        once, with `Browser.setInitScripts`.
        """
        source = params.get("source") or ""
        self._init_scripts.append(source)
        self._browser_send("Browser.setInitScripts",
                           {"scripts": init_script_list(self._init_scripts)})
        handle = DisposableDispatcher(self.server, self,
                                      lambda: self._remove_init_script(source))
        return {"disposable": handle.channel}

    def _remove_init_script(self, source: str) -> None:
        """Undo one context-level init script: the engine gets the list without it."""
        if source in self._init_scripts:
            self._init_scripts.remove(source)
        self._browser_send("Browser.setInitScripts",
                           {"scripts": init_script_list(self._init_scripts)})

    def op_set_storage_state(self, params: Dict) -> Any:
        self.restore_storage_state(params.get("storageState") or {}, initial=False)
        return None

    def restore_storage_state(self, state: Dict, initial: bool) -> None:
        """`BrowserContext.setStorageState` of Playwright (server/browserContext.ts:667-704, 1.61), what it clears and in its order. A context
        that has just been made (`initial`) is only written. An existing one first loses its cache and all its cookies; then the
        cookies of the state are added; then every origin the context has visited or the state names is restored by the engine
        (`Browser.setLocalStorage`: service workers, IndexedDB, localStorage), and the visited ones are those of the state."""
        if not initial:
            self.conn.send("Browser.clearCache", {}, timeout=None)
            self._browser_send("Browser.clearCookies", {})
        if state.get("cookies"):
            self._set_cookies(state["cookies"])
        new = {o["origin"].rstrip("/"): o.get("localStorage") or [] for o in state.get("origins") or []}
        every = dict.fromkeys([*self.visited_origins, *new])
        if every:
            self._browser_send("Browser.setLocalStorage",
                               {"origins": [{"origin": o, "localStorage": new.get(o, [])} for o in every]})
        self.visited_origins = dict.fromkeys(new)

    def op_set_interception(self, params: Dict) -> Any:
        """Turn request interception on or off for this context.

        ⛔ THE PATTERNS ARE NOT SENT, and that is a real narrowing that has to
        be said out loud rather than discovered. Juggler's
        `Browser.setRequestInterception` is a BOOLEAN: it intercepts
        everything or nothing. Playwright's client filters by url on its side
        and calls `continue` on what it does not want, so behaviour is correct
        - but every request now makes a round trip through this process, which
        a narrow pattern would have avoided. It is a cost, not a defect, and it
        is the reason `route()` on a busy page is slower here than upstream.
        """
        wanted = bool(params.get("patterns"))
        if wanted:
            self.browser.require_interception("context.route()")
        self._browser_send("Browser.setRequestInterception",
                           {"enabled": wanted})
        # ⛔ THE CACHE STAYS ON UNDER A ROUTE. Upstream sends
        # `Browser.setCacheDisabled` with the same flag (`ffBrowser.ts`
        # `doUpdateRequestInterception`); this server does not, and that is
        # deliberate. With the cache off the engine loads every request of the
        # context's pages with LOAD_BYPASS_CACHE, and a server reads it:
        # `Pragma: no-cache` and `Cache-Control: no-cache` on the document and
        # on each of its resources, at every load. A Firefox sends those only
        # for a forced reload. A routed page asks the network what an
        # unrouted one asks, and keeps what it would keep.
        self.intercepting = wanted
        return None

    def op_set_test_id_attribute(self, params: Dict) -> Any:
        """The attribute the injected script names test ids by, in the selectors it prints (a strict mode violation lists them):
        `get_by_test_id` itself needs nothing, the client writes the name into the selector. Nothing reaches the engine or the page."""
        self.test_id_attribute = params["testIdAttributeName"]
        return None

    def op_pause(self, params: Dict) -> Any:
        """`page.pause()`. Stock Playwright does nothing with a headless browser and stops the script in its Inspector with a headed one;
        the Inspector is not part of this package, so a window a person sees is answered with the sentence that says so, never with
        silence."""
        if self.browser.shows_window:
            raise ProtocolException(perimeter.PAUSE_REFUSED)
        return None

    def op_set_ws_interception(self, params: Dict) -> Any:
        raise ProtocolException(
            "WebSocket routing is not implemented: Juggler reports websocket "
            "frames but has no command to hold or rewrite one, so a route that "
            "appeared to work would silently pass everything through. Remove the "
            "route_web_socket() call: page.on(\"websocket\") still gives each socket "
            "and its frames.")

    def op_noop(self, params: Dict) -> Any:
        return None

    def op_new_page(self, params: Dict) -> Any:
        """Ask the engine for a page, then wait for its adoption.

        ⛔ THIS DOES NOT BUILD THE PAGE ITSELF, and that is the whole fix for
        popups. The engine emits `Browser.attachedToTarget` for EVERY page
        target - requested or spontaneous - and a single adoption path builds
        the `PageDispatcher` for all of them, so a target can never be built
        twice (once by this call, once by the event) and a `window.open`
        target is a page like any other, with its opener recorded.

        ⛔ AND IT DOES NOT NUMBER THE PAGE EITHER: the number arrives with the
        request (`pageNumber`, reserved by the client at the call) and is
        handed to the adoption through `BrowserDispatcher._asking`. Required,
        not defaulted: a server-side default is the second counter [B237]
        removed.
        """
        number = params.get("pageNumber")
        if type(number) is not int or number < 0:
            raise ProtocolException(
                "newPage needs the page's number in the session "
                "(pageNumber), reserved by the client at the call; got %r"
                % (number,))
        browser = self.browser
        follow = getattr(browser, "exit_follow", None)
        if follow is not None:
            follow.check_context(self.context_id)       # the exit of this context's proxy, measured again when due, BEFORE the page is asked for
        # ⛔ NO BOUND OF ITS OWN on the engine's reply (issue #321). Playwright's
        # newPage carries no timeout, so the only bound that means anything is
        # the caller's: a navigation that opens the page, an MCP tool call. A
        # constant here was shorter than those, and on a loaded host, the
        # first page after a slow launch failed at 31 s while the navigation
        # that asked for it still had time (5 such failures in 773 page calls
        # of a real audit, each one loading normally when repeated). The
        # reply still ends in one of two ways: the engine answers, or the pipe
        # closes and the connection raises TargetClosedError at once.
        with keeping_the_place() as decided:
            answer = ANSWERING.get()
            if answer is not None:
                # The reply is about the page it names, and about its context also when the call was asked of the browser.
                answer.speaks_of(functools.partial(self.server.lanes_of, self))
            with browser._asking(self.context_id) as answered:
                result = self.conn.send("Browser.newPage",
                                        _address(self.context_id, {}), timeout=None)
                # The reply is not the engine's answer: a place held from it would keep the `page` of the reply behind the reply.
                leave_the_place()
                if decided is not None:
                    browser._deciding_pages[result["targetId"]] = decided
                answered(result["targetId"], number)
            try:
                page = browser._wait_for_page(result["targetId"], timeout=60.0)
            finally:
                browser._deciding_pages.pop(result["targetId"], None)
        return {"page": page.channel}

    # ── cookies, permissions, geolocation ───────────────────────────────────
    def _browser_send(self, command: str, params: Dict) -> Any:
        """A `Browser.*` command about this context, for calls Playwright
        gives no timeout (cookies, permissions, geolocation, init scripts,
        routes): without a bound of its own, as `op_new_context` says."""
        return self.conn.send(command, _address(self.context_id, params),
                              timeout=None)

    #: The fields of a cookie Playwright gives its client (server/firefox/ffBrowser.ts, doGetCookies). Juggler adds `size` and `session`,
    #: which its own `Browser.setCookies` refuses, so a cookie handed back could not be added again.
    _COOKIE_FIELDS = ("name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite")

    def _context_cookies(self) -> List[Dict]:
        """The cookies of this context as the client gets them: every reply that carries cookies takes them from here."""
        result = self._browser_send("Browser.getCookies", {}) or {}
        return [{field: cookie[field] for field in self._COOKIE_FIELDS if field in cookie}
                for cookie in result.get("cookies") or []]

    def _set_cookies(self, cookies: List[Dict]) -> None:
        """The one way a client's cookies reach the engine.

        ``cookies()`` gives a cookie with no SameSite attribute as "None", Playwright's word for it, and Firefox refuses SameSite=None without
        Secure, so no such cookie exists: "None" without Secure is sent as no attribute. Secure is read as the engine reads it: the field, or
        the scheme of ``url`` when there is no field."""
        sent = []
        for cookie in cookies:
            secure = cookie.get("secure")
            if secure is None:
                secure = str(cookie.get("url") or "").lower().startswith("https:")
            if cookie.get("sameSite") == "None" and not secure:
                cookie = {field: value for field, value in cookie.items() if field != "sameSite"}
            sent.append(cookie)
        self._browser_send("Browser.setCookies", {"cookies": sent})

    def op_add_cookies(self, params: Dict) -> Any:
        """⛔ `expires` IS SECONDS AND -1 MEANS SESSION, not zero and not
        milliseconds. Playwright's client already speaks that convention, so
        ``expires`` passes through unchanged - a translation of it added here
        "helpfully" would silently expire every session cookie in 1970."""
        self._set_cookies(params.get("cookies") or [])
        return None

    def op_cookies(self, params: Dict) -> Any:
        cookies = self._context_cookies()
        urls = params.get("urls") or []
        if urls:
            wanted = [host_of(u) for u in urls]
            cookies = [c for c in cookies
                       if any(domain_matches(c.get("domain") or "", h)
                              for h in wanted)]
        return {"cookies": cookies}

    def op_clear_cookies(self, params: Dict) -> Any:
        """⛔ JUGGLER CLEARS THE WHOLE CONTEXT OR NOTHING: its command takes no filter. With a filter, what Playwright does
        (server/browserContext.ts, 1.61): the chosen cookies are added again already expired, which takes each of them out and
        touches no other. Never clear all and put the rest back: a page would see its cookies go and come back."""
        filters = {
            "name": _cookie_filter(params.get("name"), params.get("nameRegexSource"), params.get("nameRegexFlags")),
            "domain": _cookie_filter(params.get("domain"), params.get("domainRegexSource"), params.get("domainRegexFlags")),
            "path": _cookie_filter(params.get("path"), params.get("pathRegexSource"), params.get("pathRegexFlags")),
        }
        if not any(filters.values()):
            self._browser_send("Browser.clearCookies", {})
            return None
        chosen = [cookie for cookie in self._context_cookies()
                  if all(test is None or test(cookie[field]) for field, test in filters.items())]
        if chosen:
            self._set_cookies([dict(cookie, expires=0) for cookie in chosen])
            # `Browser.getCookies` does not say the partition of a partitioned cookie, so it cannot be expired: one that
            # is still there is said, not left in silence.
            left = sum(cookie in chosen for cookie in self._context_cookies())
            if left:
                _refuse_parameter("clear_cookies", "filter", left=left)
        return None

    def op_grant_permissions(self, params: Dict) -> Any:
        self._browser_send("Browser.grantPermissions",
                           {"origin": params.get("origin") or "*",
                            "permissions": _engine_permissions(params.get("permissions") or [])})
        return None

    def op_clear_permissions(self, params: Dict) -> Any:
        self._browser_send("Browser.resetPermissions", {})
        return None

    def op_set_geolocation(self, params: Dict) -> Any:
        """⛔ NULL clears the override, and that is not the same as sending
        zeroes: latitude 0 longitude 0 is a real place in the Atlantic, and a
        page that reads it gets a fix instead of a refusal."""
        self._browser_send("Browser.setGeolocationOverride",
                           {"geolocation": params.get("geolocation")})
        return None

    def op_set_session_geo(self, params: Dict) -> Any:
        """The zone and the position of the SESSION moved (its exit changed, `_session.follow_exit`): `{"timezoneId"?, "geolocation"?}`, only the
        fields that moved, for a context that took them from the session. A name of this package alone (no Playwright client has it), sent by the
        client the way it sends `mouseMove` with `humanise`. It is the very command `_apply_context_options` sends when the context is born, sent again:
        `Browser.setTimezoneOverride` and `Browser.setGeolocationOverride` on this context (the default one is addressed by absence).

        ⛔ A POSITION OF NONE IS NOT SENT: the client does not send a field it has no value for, and a null here would clear the override
        (`op_set_geolocation`), which is not what "the new exit has no point" means: the position stays what it was."""
        if params.get("timezoneId"):
            self._browser_send("Browser.setTimezoneOverride", {"timezoneId": params["timezoneId"]})
        if params.get("geolocation"):
            self._browser_send("Browser.setGeolocationOverride", {"geolocation": params["geolocation"]})
        return None

    def op_set_session_road(self, params: Dict) -> Any:
        """The road of the SESSION moved (its exit changed with the same families, `_session.road_to_follow`): the browser's own command, reached through this
        context. A launch with a profile of its own (`launch_persistent_context`) has no browser object on the client, only this context, and its channel is
        the one that reaches the server; there is one browser behind it, so the command is the browser's (`BrowserDispatcher.op_set_session_road`)."""
        return self.browser.op_set_session_road(params)

    def op_set_offline(self, params: Dict) -> Any:
        """Juggler's `Browser.setOnlineOverride`, the command
        `new_context(offline=True)` already sends; None clears it.

        ⛔ IT WAS REFUSED until the engine honoured it. The engine's HTTP
        channel answered a stub instead of the browsing context's ForceOffline
        (fixed in firefox_antidetect_patch 3087f02c56), so an offline context
        told the page `navigator.onLine === false` and still loaded every
        request. With the engine fixed, refusing it only breaks callers."""
        self._browser_send("Browser.setOnlineOverride",
                           {"override": "offline" if params.get("offline") else None})
        return None

    def op_register_selector_engine(self, params: Dict) -> Any:
        raise ProtocolException(perimeter.SELECTOR_ENGINES_REFUSED)

    def op_set_extra_headers(self, params: Dict) -> Any:
        raise ProtocolException(
            "set_extra_http_headers() is not wired yet: it needs request "
            "interception, which is the network group")

    def visit(self, url: str) -> None:
        parts = urlsplit(url or "")
        if parts.scheme in ("http", "https"):
            self.visited_origins[parts.scheme + "://" + parts.netloc.rpartition("@")[2]] = None

    def op_storage_state(self, params: Dict) -> Any:
        """The cookies, and the localStorage of every origin the context has visited: the rules and the order of Playwright's
        `BrowserContext.storageState`. First the origins the main frames of the open pages show, read in those frames; then the
        others, which the engine reads in its own process (`Browser.getLocalStorage`): no page is made, nothing is navigated and
        no `storage` event reaches a site. Only the origins that hold something are listed."""
        if params.get("indexedDB"):
            raise ProtocolException(
                "storage_state(indexed_db=True) is not implemented: the state returned would have no IndexedDB "
                "and look complete. Leave indexed_db out to get the cookies and the localStorage")
        cookies = self._context_cookies()
        origins: List[Dict] = []
        left = dict(self.visited_origins)
        for page in list(self.pages):
            url = urlsplit(page.frame.url or "")
            origin = url.scheme + "://" + url.netloc.rpartition("@")[2]
            if origin not in left:
                continue
            entries = page.local_storage_of_the_main_frame()
            if entries is None:
                continue        # not readable there: the engine reads it with the closed ones
            del left[origin]
            if entries:
                origins.append({"origin": origin, "localStorage": entries})
        if left:
            reply = self._browser_send("Browser.getLocalStorage", {"origins": list(left)}) or {}
            origins.extend(reply.get("origins") or [])
        # The storage state of Playwright is well formed text: a surrogate alone in a name or a value reads U+FFFD there, as the stock one
        # answers. Only here: what a page or `evaluate` reads is not touched.
        return {"cookies": cookies, "origins": [
            {**origin, "localStorage": [{"name": _well_formed(entry["name"]), "value": _well_formed(entry["value"])}
                                        for entry in origin["localStorage"]]} for origin in origins]}

    def op_close(self, params: Dict) -> Any:
        self.close_reason = self.close_reason or params.get("reason")
        # ⛔ BEFORE ANYTHING TELLS THE ENGINE: the targets it takes away are seen by the adoption threads while the command is still unanswered.
        self.browser.begin_closing(self)
        if self.context_id is None:
            # ⛔ THE DEFAULT CONTEXT IS NEVER REMOVED, and closing it closes
            # the browser: that is what upstream does for a persistent context,
            # whose only context it is. `Browser.removeBrowserContext` on it
            # would make Juggler's `destroy()` unregister the default from its
            # maps and leave a browser that no command can address.
            below = self.server.descendants_of(self)    # read before the dispose forgets them
            self.announce_closed()
            self.browser.op_close({})
            self._remove_downloads(below)
            return None
        try:
            self.conn.send("Browser.removeBrowserContext",
                                   {"browserContextId": self.context_id},
                                   timeout=None)
        except Exception:
            pass
        self.announce_closed()
        return None

    def announce_closed(self) -> None:
        """Tell the client that this context and every page of it closed, whether it was closed itself or with the browser."""
        # ⛔ THE PAGES ARE TOLD FIRST, and this was missing entirely.
        # Measured against the Node driver on the same session: the driver
        # emits `close` on the page, the context AND the browser; this server
        # emitted the last two. The consequence is not cosmetic - the client
        # sets `is_closed()` and fires `page.on("close")` from that event, so
        # a page belonging to a closed context stayed "open" forever, and any
        # code waiting for it to close waited for good.
        with self._announce_lock:
            if self._announced_closed:
                return
            self._announced_closed = True
            self.browser.end_waits_of(self)
            for page in list(self.pages):
                try:
                    page.announce_closed()
                except Exception:
                    pass
            self.emit("close")
            self.dispose()


# The value Playwright's client sends for "this option is not overridden".
NO_OVERRIDE = "no-override"
# The context options whose enum the engine does not extend with it.
NO_OVERRIDE_OPTIONS = ("colorScheme", "reducedMotion", "forcedColors", "contrast")


def _told_to_the_answer(write: Callable) -> Callable:
    """`send_async` that tells the answer of the running call (`way_out.Answer`) of the command written, and, on the reader, of its
    reply, before whoever asked to hear it. With no answer running it is `send_async` as it was handed in."""
    def told(answer: Any, method: str, params: Optional[Dict] = None, session: Optional[str] = None,
             on_done: Optional[Callable] = None, timeout: Optional[float] = None) -> Any:
        command = answer.writing()

        def heard(reply: Any) -> None:
            # A closed pipe is no answer of the engine, and whoever waits for this reply goes on to wait for the browser's last lines
            # (`PendingReply.closed`): no place is taken for it, so none is held over that wait.
            if not reply.closed():
                answer.answered(command)
            if on_done is not None:
                on_done(reply)

        # A bound belongs to a command somebody hears: without one of theirs, none is set for ours.
        bound = {} if on_done is None or timeout is None else {"timeout": timeout}
        return write(method, params, session, on_done=heard, **bound)

    def send(*args: Any, **kwargs: Any) -> Any:
        answer = ANSWERING.get()
        return write(*args, **kwargs) if answer is None else told(answer, *args, **kwargs)

    return send


def _note_the_writes_of(conn: Any) -> None:
    """Every command to the engine leaves through `send_async` (`send` is it and a wait) or `post`: the call writing one is marked
    (`note_written`), whichever thread it runs on, its log travelling in the context, and the answer of the call hears of the commands
    that have a reply."""
    if getattr(conn, "_writes_are_noted", False):
        return
    for name in ("send_async", "post"):
        write = getattr(conn, name, None)
        if write is None:
            continue

        if name == "send_async":
            write = _told_to_the_answer(write)

        def noted(*args: Any, _write: Callable = write, **kwargs: Any) -> Any:
            written = _write(*args, **kwargs)
            note_written(args[0] if args else kwargs.get("method", ""), args[1] if len(args) > 1 else kwargs.get("params"))
            return written

        setattr(conn, name, noted)
    conn._writes_are_noted = True


class BrowserDispatcher(Dispatcher):
    TYPE = "Browser"
    IN_ENGINE_ORDER = frozenset({"setSessionRoad", "setSessionGeo", "newContext", "newPage"})
    METHODS = {"newContext": "op_new_context", "close": "op_close",
               "newPage": "op_new_page", "setSessionRoad": "op_set_session_road", "setSessionGeo": "op_set_session_geo"}

    #: The proxy the session was LAUNCHED with, as the launch was given it (`BrowserTypeDispatcher.op_launch` sets it): the road of the session follows its exit
    #: with this proxy (`op_set_session_road`), and the client never sends a proxy, credentials included, for it. None for a launch with no proxy.
    launch_proxy: Optional[Dict] = None
    #: The `slow_mo` of the launch, in milliseconds (`Server._slow_mo`).
    slow_mo_ms = 0.0

    #: The zone, the language and the position the LAUNCH declared (`launch_values_of`, set by `BrowserTypeDispatcher.op_launch`), in the names of a context's options. A session
    #: with a persona file has them in `LiveState` and they change with the file; a session whose file was not written (prefs a caller wrote by hand, a machine the file refuses)
    #: has no `LiveState`, and the default context of a persistent launch is given THESE, as the client gave them before the server decided (`_given_the_session_s_values`).
    launch_values: Dict[str, Any] = {}

    def op_set_session_road(self, params: Dict) -> Any:
        """The road of the SESSION moved (its exit changed with the same families, `_session.road_to_follow`): `{"exit": <the JSON string of `Exit.to_wire()`>}` (a string: the channel takes the `None`s out of a dict, `_pw/_impl/_connection.py:_filter_none`, and the exit would arrive other than it was). A name of this
        package alone (no Playwright client has it), sent by the client the way it sends `setSessionGeo`. It is the very first command of the session
        (`launch_proxy_command` of the core: `Browser.setBrowserProxy` with the proxy of the launch and the road of the exit) sent again with the new exit, which is
        what `Browser.setBrowserProxy` repeated means to the engine. The road of a context given a proxy of its own is another command (`Browser.setContextProxy`, `exit_follow.py`).

        The exit is the client's measurement, whole, and nothing is measured here. A command the engine refuses raises to the client, which keeps the road it had."""
        try:
            command, body = launch_proxy_command(self.launch_proxy, exit=Exit.from_wire(json.loads(params["exit"])))
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolException("setSessionRoad cannot be applied: %s" % exc)
        self.conn.send(command, body)
        return None

    def op_set_session_geo(self, params: Dict) -> Any:
        """The exit of the SESSION moved, for a session with a persona file: ``{"timezoneId"?, "geolocation"?}``, the TARGET (the zone and the position of the exit
        now, as the client decided them: `_session.exit_target`), not what moved. The browser channel's own `setSessionGeo`, as `setSessionRoad` is; a session with no persona
        file never sends it (its client follows the contexts one by one, `BrowserContextDispatcher.op_set_session_geo`).

        The server is the one place that holds the values (`LiveState`), so what moved is decided here, from them, and everything happens in ONE section under their lock
        (`_values_held`): the file the person may have saved in the meantime is looked at first (`PersonaWatcher.poll`: a change in waiting is applied, and a zone or a
        position the person wrote is theirs from then on, `_exit_follows`); only the fields the session still follows are kept; each context that follows a field is sent the two
        commands a context is born with (`Browser.setTimezoneOverride`, `Browser.setGeolocationOverride`: never `applyPersonaLive`, never a language); the values are taken in
        (`accept`) and only then the file is written with them, with its digest (`PersonaWatcher.rewrite`), so the next look does not read what was written as the edit of a person.
        A context that closes under the command skips itself; the first other failure is raised after the rest, with the values as they were, and the next check carries the
        same target again. A move of the exit is never refused.

        ⛔ THE POSITION OF THE EXIT IS KEPT EVEN WHEN NO CONTEXT FOLLOWS IT (`default_location`): `location: null` in the file gives the position back to the exit, and it is the
        position of the exit now."""
        live = self.live
        if live is None:
            return None
        zone, point = params.get("timezoneId"), params.get("geolocation")
        with self._values_held():
            watcher = self._persona_watcher
            if watcher is not None:
                watcher.poll()
            values = live.values
            if point:
                live.default_location = Location(point["latitude"], point["longitude"], point["accuracy"])
            moved: Dict[str, Any] = {}
            if zone and "timezone" in self._exit_follows and zone != values.timezone:
                moved["timezone"] = zone
            if point and "location" in self._exit_follows and (values.location is None or values.location.as_override() != dict(point)):
                moved["location"] = live.default_location
            if not moved:
                return None
            failure: Optional[BaseException] = None
            for context in list(self.contexts):
                try:
                    if "timezone" in moved and "timezone" in context.follows:
                        self._context_send("Browser.setTimezoneOverride", {"browserContextId": context.context_id, "timezoneId": moved["timezone"]})
                    if "location" in moved and "location" in context.follows:
                        self._context_send("Browser.setGeolocationOverride", {"browserContextId": context.context_id, "geolocation": moved["location"].as_override()})
                except Exception as error:     # noqa: BLE001 - a context that is gone skips itself; every other still gets its turn
                    if not _target_is_gone(error):
                        failure = failure or error
            if failure is not None:
                raise failure
            accepted = dataclasses.replace(values, **moved)
            live.accept(accepted)
            if watcher is not None:
                try:
                    watcher.rewrite(accepted)
                except OSError as error:       # noqa: BLE001 - the values are the session's whatever the disk says; the file is written again at the next move
                    print("invisible_playwright: persona file not written after the exit moved: %s" % error, file=sys.stderr)
        return None

    #: The clock of the exit check (`exit_follow.py`): seconds, monotonic. A name of the browser so that a test moves it.
    exit_clock = staticmethod(time.monotonic)

    #: How long the engine's reader waits for the gate of the events before it delivers the event anyway (see `events_gate`).
    GATE_WAIT_S = 5.0
    #: How long a page that is being built waits for the gate before it is built without it.
    PAGE_GATE_WAIT_S = 30.0
    #: How many ids of closed contexts the browser remembers (`_closed_context_ids`).
    CLOSED_CONTEXT_MEMORY = 1024

    def __init__(self, server, browser_type: "BrowserTypeDispatcher",
                 conn: Any, version: str, session_seed: Any = None,
                 motion_budget_s: Any = None,
                 service_workers_enabled: bool = True,
                 layout: str = "us", pointer_draws: bool = False,
                 udp_stun_servers: Optional[list] = None,
                 geo_seed: Optional[int] = None,
                 declared_screen: Optional[Dict[str, Any]] = None,
                 touch_points: Optional[int] = None) -> None:
        self.conn = conn
        _note_the_writes_of(conn)
        # ⛔ THE EVENTS OF A SESSION GO THROUGH A GATE. A new page is handed the events it missed (`replay`) by the thread that builds it,
        # while the engine's reader goes on delivering the live ones to the same subscribers: a popup's destination committed (live) in the
        # middle of the replay of its first events, and the replay then went on with older ones (the initial about:blank, the
        # `navigationStarted` of the same navigation) - the lifecycle ended at about:blank, or with the navigation pending again. The
        # reader takes the gate for each event of a session; the page takes it for the whole of "subscribe, then replay" (`events_gate`).
        # The gate belongs to the CONNECTION (one wrapper, one gate, whoever builds a dispatcher over it).
        gate = getattr(conn, "_events_gate", None)
        if gate is None:
            gate = threading.RLock()
            try:
                conn._events_gate = gate
            except Exception:
                pass
        self._events_gate = gate
        self._gate_timeouts = 0
        if not getattr(conn, "_events_gate_installed", False):
            #: The delivery the reader would have made: an override on the instance if there is one, else the class's method looked up
            #: at each event (a patch of the class made after this dispatcher was built still applies).
            own = conn.__dict__.get("dispatch_event")
            stuck = {"until": 0.0}
            owner = self

            def raw_dispatch(method, params, session):
                if own is not None:
                    return own(method, params, session)
                return type(conn).dispatch_event(conn, method, params, session)

            def gated_dispatch(method, params, session):
                if not session:
                    return raw_dispatch(method, params, session)
                may_wait = time.monotonic() >= stuck["until"]
                got = gate.acquire(timeout=owner.GATE_WAIT_S) if may_wait else gate.acquire(blocking=False)
                if got:
                    try:
                        return raw_dispatch(method, params, session)
                    finally:
                        gate.release()
                # ⛔ WHOEVER HOLDS THE GATE DOES NOT LET GO: the event is delivered all the same (the old, unordered way), and the reader does
                # not wait again for a while (the bound is on the hold, not on each event). Said once per hold, where the connection records
                # what its handlers failed at.
                if may_wait:
                    stuck["until"] = time.monotonic() + 30.0
                    owner._gate_timeouts += 1
                    errors = getattr(conn, "handler_errors", None)
                    if isinstance(errors, list) and len(errors) < 32:
                        errors.append("events gate: held more than %.1fs, events delivered ungated for 30s" % owner.GATE_WAIT_S)
                return raw_dispatch(method, params, session)
            conn.dispatch_event = gated_dispatch
            try:
                conn._events_gate_installed = True
            except Exception:
                pass
        #: Where this session measures a proxy's UDP exit from (the launch's `udp_stun_servers`, "ip:port" or "[ipv6]:port"
        #: strings; None = the defaults of the core, DEFAULT_STUN_SERVERS): the launch and every context proxy use the same list.
        self.udp_stun_servers = udp_stun_servers
        #: The seed of the session as the position of a context's exit is drawn from it (`GEO_SEED_PREF`); apart from `session_seed`,
        #: which is None when the session does not humanise.
        self.geo_seed = geo_seed
        #: The screen the session declares (`DECLARED_SCREEN_PREF`, see `session_declared_screen`); None for a browser built without
        #: a declaration, which holds no viewport to an area and has no size of its own to give (`declared_viewport`).
        self.declared_screen = declared_screen
        #: The touch points the session declares (`TOUCH_POINTS_PREF`); None for a browser built without a declaration.
        self.touch_points = touch_points
        #: Whether the browser's window is on a screen a person sees; `op_launch` says it.
        self.shows_window = False
        #: The exits this served browser has measured, per proxy endpoint of any kind (the core's `ExitCache`, kept the way the
        #: core's own `Browser` keeps one): the first context given an endpoint waits for its measurement, the later ones reuse
        #: it, and every fact the context shows a page (IPv6, zone, language, position, UDP road) comes from that one exit.
        #: ONE per browser, never shared with another one, and it dies with it.
        self.exit_cache = ExitCache()
        #: The exits the contexts given a proxy of their own are behind, followed while the session is open (`exit_follow.py`); dies with the browser.
        self.exit_follow = ExitFollow(self)
        #: The directory of the engine (set by `launch`), which says whether it has what exposed functions need.
        self.engine_dir = ""
        #: Whether this browser's pages walk the pointer onto their targets
        #: (`pointer.py`): the launcher chose the Python generator. Off for a
        #: browser built without saying so, which acts as the caller wrote.
        self.pointer_draws = pointer_draws
        #: The keyboards the persona types on, from the session's language
        #: (`keyboard.profiles_for`, LANGID:KLID joined by semicolons): one set per
        #: session, whatever a context later says its language is.
        self.layout = layout
        #: The values the session declares now (`persona_file.LiveState`) and the watcher of its persona file; None until `watch_persona`.
        self.live: Optional[LiveState] = None
        #: The fields of the session that still follow its exit (`op_set_session_geo`): the zone and the position, until a person writes them in the persona
        #: file (`apply_persona_change`). The zone a person wrote stays theirs until the next start; `location: null` gives the position back to the exit.
        self._exit_follows = {"timezone", "location"}
        self._persona_watcher: Optional[PersonaWatcher] = None
        self._persona_token = ""
        #: ⛔ WHETHER `route()` CAN WORK AT ALL. Firefox asks a channel's
        #: intercept controller - the hook Juggler holds requests through -
        #: only while `dom.serviceWorkers.enabled` is true; with it false the
        #: engine accepts `setRequestInterception`, holds nothing, and every
        #: request goes out. Measured 2026-10-02: a context route set as a
        #: guard saw zero requests while two POSTs and a beacon reached the
        #: server. See `require_interception`.
        self.service_workers_enabled = service_workers_enabled
        self.browser_type = browser_type
        #: ⛔ THE SESSION'S SEED, and the reason it lives on the BROWSER rather
        #: than on this module: a process can hold two sessions with two seeds,
        #: and a module-level value would give the second one the first's hand.
        #: That is the shape of defect the personae exist to remove, so it must
        #: not be reintroduced by where it is stored.
        #:
        #: `None` means the caller turned humanising off, and every rhythm
        #: downstream reads that as "no rhythm" rather than as a default one.
        self.session_seed = session_seed
        self.motion_budget_s = motion_budget_s
        self._sessions: Dict[str, str] = {}
        self._sessions_ready = threading.Condition()
        # ⛔ THE EVENTS OF A SESSION START BEFORE ANYBODY IS LISTENING, and
        # that is not a corner case: measured on 2026-08-28 at the raw
        # protocol level, `Page.frameAttached` and the two
        # `Runtime.executionContextCreated` arrive at 0.65 s while the
        # `Browser.newPage` REPLY comes at 0.70 s. The reply is what tells this
        # server which session to build a `PageDispatcher` for, so every
        # consumer that dispatcher wires - the lifecycle, which learns the main
        # frame only from `frameAttached`, and the injected script, which
        # learns the worlds only from `executionContextCreated` - is registered
        # after its own events have already gone past.
        #
        # ⛔ IT USUALLY WORKED, WHICH IS WHY IT SHIPPED. On a quiet machine
        # the reply and the events interleave the other way often enough that
        # nothing is lost, and `wait_for_main_frame`'s own docstring predicted
        # the failure exactly: "it fails under load, on somebody else's
        # machine, once in twenty runs". What made it deterministic was an
        # unrelated command - `Browser.setTimezoneOverride` on the context -
        # which shifts the timing just enough to lose the race EVERY time. The
        # engine was innocent: the same sequence by hand answers in 0.7 s with
        # the frame announced.
        #
        # So the fix is not to stop sending that command. It is to stop
        # dropping events that arrived before their reader existed.
        self._buffered: Dict[str, List] = {}
        self._buffer_lock = threading.Lock()
        #: Sessions that already have a reader. Buffering one of these would be
        #: a leak with no purpose, and replaying into it would deliver every
        #: event twice.
        self._live: set = set()
        #: A page that never gets a `PageDispatcher` would otherwise buffer for
        #: the life of the browser. Enough to hold the burst that precedes a
        #: `newPage` reply, far too little to be a leak.
        self.BUFFER_CAP = 256
        # ⛔ EVERY PAGE TARGET, REQUESTED OR NOT, AND THESE COME FIRST -
        # before the listener below and before `Browser.enable`. The reader
        # thread can deliver `attachedToTarget` while `Browser.enable` is
        # still blocking, so anything this listener touches must exist before
        # it is installed: with the map created after, the very first event
        # died in `AttributeError` inside the listener. Measured 2026-10-03:
        # this engine reports no pre-existing tab at enable, so the window
        # never fired here - but a target arriving between `enable` and the
        # end of this constructor is a target that PREDATES every context, and
        # adopting it would mint a phantom page (in a persistent launch the
        # default context would catch it). Those are recorded for their
        # session and never adopted: `_adopt_enabled` flips only once this
        # constructor has fully run.
        self._targets_lock = threading.Lock()
        self._page_targets: Dict[str, PageDispatcher] = {}
        #: Every target between its attach and its announcement, by id, ONE record each (`_Adoption`): where it is (attached, building,
        #: waiting for its ready, announced), whether the engine took it away, its page, its opener. `op_new_page` waits on these
        #: instead of building a second dispatcher; a download of a tab not announced yet is attributed through it.
        self._adoptions: Dict[str, _Adoption] = {}
        #: The last 16 targets that were NOT announced (dropped with their context, or failed), with their trace: for whoever looks.
        self._dropped: "collections.deque" = collections.deque(maxlen=16)
        #: The opener of the targets whose adoption ended WITHOUT announcing them while the engine still had the target (at most the last
        #: 16): a download that comes after the record is gone is still said on the opener (it is never lost, whichever step of the
        #: adoption it falls between). The entry lives until the engine detaches the target (`_handle_detach`), and none is made for a
        #: target already detached: no download can come from it any more.
        self._gone_openers: "collections.OrderedDict" = collections.OrderedDict()
        #: Adoption failures, by target. The `newPage` waiter re-raises (and
        #: pops) them; capped because a spontaneous popup nobody waits for
        #: must not grow this for the life of the browser.
        self._adopt_errors: Dict[str, Exception] = {}
        #: ⛔ THE IDS OF THE CONTEXTS THAT CLOSED, newest last (`BrowserContextDispatcher.released`), REMEMBERED BECAUSE FORGETTING THEM
        #: LOSES THE DIFFERENCE between a target of a context that closed (a closed target, silent) and one of a context never created
        #: here (a defect, loud): the same reason as `Server._disposed`. Bounded by `CLOSED_CONTEXT_MEMORY`, the oldest dropped first.
        self._closed_context_ids: "collections.OrderedDict" = collections.OrderedDict()
        #: Ending the page - registries, session, listeners - is `announce_closed`'s job alone: see `_page_over`.
        #: ⛔ HOW A NEW TARGET LEARNS ITS PAGE NUMBER (see `_spawn_adoption`).
        #: `Browser.newPage` requests sent and not yet answered, by context;
        #: and the number each answered request named for its target, until
        #: that target's adoption takes it. Juggler emits `attachedToTarget`
        #: BEFORE it answers `newPage` (`TargetRegistry.newPage` waits for the
        #: target to exist), so an adoption cannot know its number at attach
        #: and waits for the answer - but only while an answer is pending.
        self._unanswered: Dict[Optional[str], int] = {}
        self._answered_numbers: Dict[str, int] = {}
        #: By target, the `decided` of the `newPage` that waits for its page: said as the page is announced.
        self._deciding_pages: Dict[str, Callable[[], None]] = {}
        #: Pages the site opened whose opener is not a page we know (a
        #: `noopener` window has no opener in the engine either): the rank of
        #: the last one, in a space of their own (`_behaviour.popup_number`).
        self._strays = 0
        self._pages_ready = threading.Condition(self._targets_lock)
        self._adopt_enabled = False
        # ⛔ THIS ONE RUNS FIRST NOW, WHERE THE CHAIN RAN IT LAST, and the
        # change is deliberate rather than incidental. A chain calls the most
        # recently installed link first, so the browser's recorder - installed
        # before any page existed - was the last thing every event reached; a
        # list registered in order calls it first. Nothing depends on a page's
        # subscriber seeing an event before this one records the session, and
        # recording earlier can only shorten the window in which `session_for`
        # is waiting for something that has already arrived.
        # ⛔ NOT A STARTER OF ITS OWN: the connection's server owns the one (`Server.thread_starter`), and this is the browser's lease on
        # it, ended by the browser's connection.
        self._starter = ThreadStarterLease(lambda: server.thread_starter)
        conn.add_close_listener(self._starter.stop)
        conn.add_listener(self._route_browser_event)
        # The last step of starting the browser, under what is left of the
        # caller's `launch(timeout=)` (`Connection.startup_send`), not a
        # bound of its own: until 0.34.0 it had 30 s whatever the caller said.
        conn.startup_send("Browser.enable", {"attachToDefaultContext": True})
        super().__init__(server, browser_type,
                         {"version": version, "name": "firefox",
                          "browserName": "firefox"})
        self.contexts: List[BrowserContextDispatcher] = []
        self._artifacts: Dict[str, "ArtifactDispatcher"] = {}
        self._finished_early: Dict[str, Optional[str]] = {}
        # ⛔ EVERY DOWNLOAD THE ENGINE ANNOUNCED, WITH ITS CONTEXT, UNTIL IT FINISHES OR ITS CONTEXT ENDS. A finish whose
        # artifact is gone (its context was already closed when it was announced, or the client released the artifact)
        # is told apart from a finish that came before its announcement by this, and writes nothing: the early entry is
        # only for a download not announced yet. Emptied by the finish and by the end of the context, so it holds at
        # most the downloads in flight.
        self._download_contexts: Dict[str, Optional[str]] = {}
        self._downloads_root: Optional[str] = None
        # The folder the launch named for the downloads (`downloads_path`, else `artifacts_dir`, as stock), with the files written in it by
        # each context: the folder is the caller's and stays, the files go with their context.
        self._downloads_path: Optional[str] = None
        self._download_files: Dict[Optional[str], List[str]] = {}
        # What of a closed context did not go at its close: tried again at the next one (`_remove_downloads_of`).
        self._downloads_left: List[str] = []
        #: Who announces the end of the browser: the one that takes it first, `op_close` or the end of the engine's connection.
        self._end_lock = threading.Lock()
        self._end_claimed = False
        # ⛔ Adoptions start HERE, not at `add_listener` above. Anything the
        # engine attached in between predates every context (see the note on
        # the target map): recorded for its session, never built into a page.
        self._adopt_enabled = True
        # ⛔ AN ENGINE THAT DIES SAYS NOTHING: no detach, no reply. Without this the client never heard `disconnected` and a wait on a
        # download never ended. Registered last: it runs at once on a connection already gone, and needs everything above.
        conn.add_close_listener(self._engine_ended)

    def _claim_the_end(self) -> bool:
        """Whether the caller is the one that announces the end of the browser: true once."""
        with self._end_lock:
            if self._end_claimed:
                return False
            self._end_claimed = True
            return True

    def _close_what_it_holds(self) -> None:
        """The end of everything in the browser, in stock's order (`FFBrowser._onDisconnect`, then `Browser.didClose`): pages and contexts
        close; the downloads still under way fail. A download is failed before the dispose of its context, so a wait on it finds
        the error and not only that its object is gone, and woken after it, so the error follows `close` and `__dispose__`."""
        ended = [artifact for artifact in list(self._artifacts.values()) if artifact._ends_with(_TARGET_CLOSED)]
        try:
            for context in list(self.contexts):
                if not context.disposed:
                    self.begin_closing(context)
                    context.announce_closed()
        finally:
            for artifact in ended:
                artifact.wake()

    def _engine_ended(self) -> None:
        """The engine's connection has ended without anybody closing the browser: the client is told what `op_close` tells it."""
        if not self._claim_the_end():
            return
        self.stop_persona_watch()
        self._close_what_it_holds()
        self.emit("close")
        self.dispose()

    @property
    def thread_starter(self) -> "ThreadStarterLease":
        """What starts threads on behalf of the engine's reader: the connection's one starter (`Server.thread_starter`), while this browser lives."""
        return self._starter

    def require_interception(self, what: str) -> None:
        """Refuse a route this browser cannot honour, instead of ignoring it.

        ⛔ FAIL CLOSED. A route is often a guard - "abort every POST" - and a
        guard that is accepted and never runs is worse than none: the caller
        believes it is protected. The check is Firefox's own:
        `HttpBaseChannel::ShouldIntercept` returns false before asking any
        intercept controller while the pref is off.
        """
        if not self.service_workers_enabled:
            raise ProtocolException(
                "%s cannot intercept anything in this browser: it was launched "
                "with dom.serviceWorkers.enabled=false, and Firefox only offers "
                "a request to the interception hook while that pref is true, "
                "so every request would go out unseen. Drop the pref: routes "
                "work with service workers enabled" % what)

    def actions_for_page(self, session: str, lifecycle, injected,
                         number: int) -> Actions:
        """The hands of a new page: the session's seed and motion budget, and
        the page's number in the session, which goes into the nonce of every
        act it performs. The number is the page's own (`PageDispatcher.
        number`); nothing here counts pages."""
        return Actions(self.conn, session, lifecycle, injected,
                       acts=PageActs(number),
                       session_seed=self.session_seed,
                       motion_budget_s=self.motion_budget_s,
                       layout=self.layout)

    @contextlib.contextmanager
    def _asking(self, context_id: Optional[str]):
        """One `Browser.newPage` request in flight for `context_id`, for the
        span of the block. The block calls the yielded function with the
        target the engine answered and the number the client gave; leaving
        the block without it (the request failed) still ends the request, so
        an adoption waiting on it learns it was not this one."""
        with self._targets_lock:
            self._unanswered[context_id] = self._unanswered.get(context_id, 0) + 1
        answer: List = []
        try:
            yield lambda target_id, number: answer.append((target_id, number))
        finally:
            with self._targets_lock:
                left = self._unanswered.get(context_id, 1) - 1
                if left:
                    self._unanswered[context_id] = left
                else:
                    self._unanswered.pop(context_id, None)
                for target_id, number in answer:
                    self._answered_numbers[target_id] = number
                self._pages_ready.notify_all()

    def _number_of_requested(self, target_id: str,
                             browser_context_id: Optional[str],
                             timeout: float) -> int:
        """The number of a target that attached while a `newPage` of its
        context was unanswered: the number that request named for it, or -
        once every request of the context is answered and none named it - a
        page the site opened, numbered as a stray."""
        deadline = time.monotonic() + timeout
        sleeping = waiting.Sleeps(self._pages_ready)
        with self._pages_ready:
            while True:
                number = self._answered_numbers.pop(target_id, None)
                if number is not None:
                    return number
                if not self._unanswered.get(browser_context_id):
                    self._strays += 1
                    return popup_number(None, self._strays)
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ProtocolException(
                        "target %s attached while a newPage was in flight, "
                        "and no answer named it in %.0fs" % (target_id, timeout))
                sleeping.sleep(left)

    def _route_browser_event(self, method: str, params: Dict, session) -> None:
        if session and method in _Adoption.TRACED:
            with self._targets_lock:
                for adoption in self._adoptions.values():
                    if adoption.session == session:
                        adoption.note(method.split(".", 1)[1])
                        break
        if method == "Browser.attachedToTarget":
            info = params.get("targetInfo") or {}
            with self._sessions_ready:
                self._sessions[info.get("targetId")] = params.get("sessionId")
                self._sessions_ready.notify_all()
            # ⛔ EVERY page target is adopted, not just requested ones. This
            # listener runs on the connection's reader thread, so it only
            # CLAIMS the target here; the building happens on a daemon thread
            # (`PageDispatcher` blocks waiting for its main frame, and the
            # reader must never block).
            # `type` is required by the protocol (`Protocol.js`: an enum of one,
            # "page"); a targetInfo without it is not a page to adopt.
            if info.get("type") == "page" and info.get("targetId"):
                self._spawn_adoption(info.get("targetId"),
                                     params.get("sessionId"),
                                     info.get("browserContextId"),
                                     info.get("openerId"))
        elif method == "Browser.downloadCreated":
            self._on_download_created(params)
        elif method == "Browser.downloadFinished":
            self._on_download_finished(params)
        elif method == "Browser.detachedFromTarget":
            self._handle_detach(params.get("targetId"),
                                params.get("sessionId"))
        if session:
            with self._buffer_lock:
                if session not in self._live:
                    held = self._buffered.setdefault(session, [])
                    if len(held) < self.BUFFER_CAP:
                        held.append((method, params))

    @contextlib.contextmanager
    def events_gate(self):
        """Hold the delivery of the events of every session: the engine's reader waits (at most `GATE_WAIT_S`) at its next event of a
        session. For a short step that waits for no event and no reply: a page subscribes its readers and is handed the events it missed."""
        got = self._events_gate.acquire(blocking=False)
        if not got:
            waiting.about_to_wait(False)
            got = self._events_gate.acquire(timeout=self.PAGE_GATE_WAIT_S)
        if not got:
            # the reader is stuck inside a handler: the page is built all the same (the old, unordered way), and it is said
            warnings.warn("invisible_playwright: the engine's events were held for more than %.0f s by a handler; a page is built without "
                          "the gate of the events (its replay may be overtaken by a live event)" % self.PAGE_GATE_WAIT_S,
                          RuntimeWarning, stacklevel=3)
        try:
            yield
        finally:
            if got:
                self._events_gate.release()

    def replay(self, session: str, deliver) -> int:
        """Hand a new consumer the events of its session that it missed.

        ⛔ DELIVERED IN ORDER AND EXACTLY ONCE. The buffer is dropped as it is
        replayed, under the same lock that fills it, so an event arriving
        during the replay is either in the list or goes to the live path -
        never both, which would announce a frame twice, and never neither,
        which is the bug this exists for.
        """
        with self._buffer_lock:
            self._live.add(session)
            held = self._buffered.pop(session, None) or []
        for method, params in held:
            deliver(method, params, session)
        return len(held)

    def forget(self, session: str) -> None:
        """Stop holding events for a session nobody is going to read."""
        with self._buffer_lock:
            self._buffered.pop(session, None)
            self._live.discard(session)

    def session_for(self, target_id: str, timeout: float) -> str:
        """⛔ The session arrives as an EVENT, not in the reply to `newPage`.
        Polling the dict without waiting on the condition is a race that passes
        on a fast machine and fails on a loaded one."""
        import time
        deadline = time.monotonic() + timeout
        sleeping = waiting.Sleeps(self._sessions_ready)
        with self._sessions_ready:
            while target_id not in self._sessions:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ProtocolException(
                        "no session was attached for target %s in %.0fs"
                        % (target_id, timeout))
                sleeping.sleep(left)
            return self._sessions[target_id]

    # ── popup adoption: window.open / target=_blank become real Pages ─────────
    def _spawn_adoption(self, target_id: str, session_id: Optional[str],
                        browser_context_id: Optional[str],
                        opener_id: Optional[str]) -> None:
        """Claim a fresh engine target and build its page off the reader thread.

        ⛔ AND DECIDE HOW IT IS NUMBERED HERE, ON THE READER THREAD, because
        this is the only place that sees the targets in the engine's order;
        each adoption then builds on a thread of its own, in no order at all.
        A target with a known opener is that opener's next popup; one that
        some `newPage` answer named, or may still name, takes the number that
        request carried (`_number_of_requested`); anything else is a page the
        site opened with no opener we know, the session's next stray. The
        popups' numbers live in a space of their own (`_behaviour.
        popup_number`), so a popup landing between two `new_page()` calls
        does not shift the second one's number.
        """
        with self._targets_lock:
            if not self._adopt_enabled:
                return
            if target_id in self._page_targets or target_id in self._adoptions:
                return
            opener = self._page_targets.get(opener_id) if opener_id else None
            self._adoptions[target_id] = _Adoption(target_id, opener, browser_context_id, session_id)
            if opener is not None:
                opener.popups_opened += 1
                number: Optional[int] = popup_number(opener.number,
                                                     opener.popups_opened)
            elif (target_id in self._answered_numbers
                  or self._unanswered.get(browser_context_id)):
                number = None
            else:
                self._strays += 1
                number = popup_number(None, self._strays)
        self._starter.start(
            target=self._adopt_target,
            args=(target_id, session_id, browser_context_id, opener, number),
            name="invpw-adopt-%s" % target_id[:8])

    # ── the states of an adoption: the ONLY places a record changes state. Each is one method so that a test can stop the adoption thread
    #    between any two of them and deliver an event of the engine there.
    def _enter_building(self, adoption: "_Adoption", requested: bool) -> None:
        with self._targets_lock:
            adoption.requested = requested
            adoption.state = "building"
            adoption.note("building")

    def _enter_waiting(self, adoption: "_Adoption", page: "PageDispatcher") -> bool:
        """The page is built and is registered as waiting for its ready. Returns whether the engine took the target away meanwhile - the
        detach that came before this line found no page to tell, and a wait now would be for ever."""
        with self._targets_lock:
            adoption.page = page
            adoption.state = "waiting"
            adoption.note("waiting" + (" (gone while building)" if page.gone_while_building else ""))
            return adoption.gone or page.gone_while_building

    def _enter_announced(self, adoption: "_Adoption", page: "PageDispatcher", context: "BrowserContextDispatcher") -> Tuple[bool, List]:
        """The client is told of the page, and the page is registered. Returns whether the engine took the target away before this
        point (the close is announced right after the page, so the client always sees the page before its close) and the downloads that
        waited for the page to be announced."""
        page.announce(context, replay=not adoption.requested)
        with self._targets_lock:
            adoption.state = "announced"
            adoption.note("announced" + (" (gone)" if adoption.gone else ""))
            gone = adoption.gone
            self._adoptions.pop(adoption.target_id, None)
            pending = self._take_downloads(adoption)
            self._page_targets[adoption.target_id] = page
            context.pages.append(page)
            decided = self._deciding_pages.pop(adoption.target_id, None)
            if decided is not None:
                decided()
            self._pages_ready.notify_all()
        context.tell_listened(page)
        return gone, pending

    def _remember_opener(self, adoption: Optional["_Adoption"]) -> None:
        """Under `_targets_lock`, in the step that removes the record of a target that is NOT announced."""
        if adoption is not None and adoption.opener is not None and not adoption.gone:
            self._gone_openers[adoption.target_id] = adoption.opener
            while len(self._gone_openers) > 16:
                self._gone_openers.popitem(last=False)

    def _dropped_with_its_context(self, adoption, target_id, failure=None) -> None:
        """One place for an adoption that ends because its context closed. `failure` is handed to the `newPage` that waits for the
        target (`_wait_for_page` raises it); None for a popup."""
        with self._targets_lock:
            adoption.note("dropped: its context closed")
            self._dropped.append((target_id, adoption.trace_text()))
            self._adoptions.pop(target_id, None)
            self._remember_opener(adoption)
            pending = self._take_downloads(adoption)
            if failure is not None:
                self._adopt_errors[target_id] = failure
                while len(self._adopt_errors) > 64:
                    self._adopt_errors.pop(next(iter(self._adopt_errors)))
            self._pages_ready.notify_all()
        self._say_downloads(pending)

    @staticmethod
    def _take_downloads(adoption: Optional["_Adoption"]) -> List:
        """The downloads that waited for the tab to be announced, taken IN THE SAME STEP (under `_targets_lock`) as the removal of the record: a
        download that arrives after that step finds no record and is said at once, one that arrived before is in this list - none can fall
        between the two and be queued for nobody."""
        if adoption is None:
            return []
        pending, adoption.downloads = adoption.downloads, []
        return pending

    @staticmethod
    def _say_downloads(pending: List) -> None:
        """Say them on the opener, in order (never lost: also when the tab is dropped or its adoption fails)."""
        for origin, payload in pending:
            try:
                origin.emit("download", payload)
            except Exception:
                pass

    def _adopt_target(self, target_id: str, session_id: Optional[str],
                      browser_context_id: Optional[str],
                      opener: Optional[PageDispatcher],
                      number: Optional[int]) -> None:
        """Build the `PageDispatcher` for one engine target, then announce it, along the states of its `_Adoption`.

        A popup goes through EXACTLY the same construction as a `newPage`
        page - lifecycle, injected script, buffered-event replay, cursor acts -
        so it behaves like any other page and carries no observable marker of
        how it was opened. Stealth is preserved by doing nothing special.

        ⛔ A PAGE A CALLER ASKED FOR (`Browser.newPage`) WAITS AT MOST 20 s FOR ITS Page.ready, AND FAILS LOUDLY; A POPUP WAITS AS LONG AS
        THE ENGINE TAKES, AND SAYS NOTHING. That is Playwright's own: its popup is reported on Page.ready and not before, with no limit - a
        destination that answers 204 or never answers gives no `page` event at all (measured, stock Playwright 1.62 and its Firefox: none in
        30 s), one that answers after 25 s gives it at 25 s. The wait ends when the target goes away or its context closes. The same holds
        for every wait of a popup's construction (the utility world, the main frame, the round trip after the ready): no bound of its own.
        """
        with self._targets_lock:
            adoption = self._adoptions.get(target_id)
        page = None
        requested = number is None
        try:
            self._enter_building(adoption, requested)
            if number is None:
                number = self._number_of_requested(
                    target_id, browser_context_id, timeout=60.0)
            session = session_id or self.session_for(target_id, timeout=20.0)
            context = None
            try:
                context = self._context_for_popup(browser_context_id)
                page = PageDispatcher(self.server, context, session, target_id,
                                      number, opener=opener, is_gone=lambda: adoption.gone,
                                      hold_initial_commit=not requested, popup=not requested)
            except juggler.TargetClosedError as closed:
                # ⛔ ITS CONTEXT CLOSED BEFORE THE TARGET ATTACHED (`_context_for_popup`) OR WHILE THE PAGE WAS BEING BUILT
                # (`Server.announce` refused to name it under the disposed context): nothing of it reached the client. Playwright
                # reports no such page either (`_markInitialized`: an error with the context closing is not reported): a popup is
                # dropped in silence, a page a caller asked for (`newPage`) fails that call with the same error. No warning, no
                # `handler_errors`.
                if context is not None and not context.closing_or_closed:
                    raise
                self._dropped_with_its_context(adoption, target_id, closed if requested else None)
                try:
                    if session_id:
                        self.forget(session_id)
                except Exception:
                    pass
                return
            gone = self._enter_waiting(adoption, page)
            try:
                if not gone:
                    page.wait_until_ready(timeout=20.0 if requested else None)
            except TimeoutError as late:
                raise TimeoutError("%s [%s]" % (late, adoption.trace_text())) from None
            except juggler.TargetClosedError:
                # Gone before it was ready (a download's empty tab, a popup the site closed at once): announced and closed right
                # after, as Playwright's is.
                gone = True
            if gone and not requested and (context.disposed or (context.closing and not adoption.gone_before_close)):
                # Its context began to close while it waited for a ready that never came: it was never announced and is not now.
                page.announce_closed()
                self._dropped_with_its_context(adoption, target_id)
                return
            # ⛔ THE EVENTS THAT COME WITH THE READY ARE APPLIED FIRST. The engine says Page.ready and, in the same turn, the commit of
            # the document that made the page ready: announced between the two, the page tells its client `about:blank` (3 of 4 popups
            # to a slow destination, measured) where Playwright's says the destination. A round trip to the engine comes back after
            # everything it sent before it.
            page.settle_events(timeout=5.0 if requested else None)
            # ⛔ `page` BEFORE the registration, on purpose: the client always sees the page before its close, never a close for a page it
            # has not met.
            gone_at_announce, pending = self._enter_announced(adoption, page, context)
            self._say_downloads(pending)
            if gone_at_announce:
                page.announce_closed()
        except Exception as failure:
            if page is not None:
                # Built and never announced (not ready in time): its listeners and its object on the client go.
                try:
                    page.announce_closed()
                except Exception:
                    pass
            with self._targets_lock:
                trace = adoption.trace_text() if adoption is not None else "no record of the target"
                self._dropped.append((target_id, trace))
                self._adoptions.pop(target_id, None)
                self._remember_opener(adoption)
                pending = self._take_downloads(adoption)
                failure = _with_trace(failure, trace)
                self._adopt_errors[target_id] = failure
                while len(self._adopt_errors) > 64:
                    self._adopt_errors.pop(next(iter(self._adopt_errors)))
                # ⛔ LOUD, before the waiter is woken: a failed adoption that
                # only lives in `handler_errors` is found by nobody. The warn
                # precedes the notify so that whoever the waiter wakes (it
                # re-raises this failure) has necessarily already been told.
                try:
                    warnings.warn(
                        "invisible_playwright: adoption of target %s failed: %s"
                        % (target_id, failure), RuntimeWarning, stacklevel=2)
                except Exception:
                    pass
                self._pages_ready.notify_all()
            self._say_downloads(pending)
            try:
                if session_id:
                    self.forget(session_id)
            except Exception:
                pass
            try:
                if len(self.conn.handler_errors) < 32:
                    self.conn.handler_errors.append(
                        "Browser.attachedToTarget: adoption of target %s "
                        "failed: %s" % (target_id, failure))
            except Exception:
                pass

    def _context_for_popup(self, browser_context_id: Optional[str]
                           ) -> "BrowserContextDispatcher":
        """The context an engine target belongs to. The DEFAULT context (a
        persistent launch) is addressed by ABSENCE - `context_id None` - which
        is also what the event omits, so the two Nones meet here.

        A context closed before its target attached is a closed target (the adoption drops a popup in silence and fails a newPage as
        a closed target, as for a context that closes while the page is built), and an id never seen here is a defect of this
        server and stays loud."""
        closed = False
        for context in list(self.contexts):
            if context.context_id == browser_context_id:
                # A closing context is disposed first and leaves the list in `released()`; a target that attaches to it late must
                # not become a page of an object already disposed. Its id stays in `_closed_context_ids`.
                if not context.disposed:
                    return context
                closed = True
        if not closed:
            closed = browser_context_id in self._closed_context_ids
        if closed:
            raise juggler.TargetClosedError("Target page, context or browser has been closed")
        raise ProtocolException(
            "popup arrived for unknown browserContextId %r: no context with that id "
            "was created here" % (browser_context_id,))

    def _wait_for_page(self, target_id: str, timeout: float) -> PageDispatcher:
        """The `newPage` half of the single creation path: the adoption thread
        owns the build, this only waits for it (or re-raises its failure)."""
        deadline = time.monotonic() + timeout
        sleeping = waiting.Sleeps(self._pages_ready)
        with self._pages_ready:
            while True:
                page = self._page_targets.get(target_id)
                if page is not None:
                    return page
                failure = self._adopt_errors.pop(target_id, None)
                if failure is not None:
                    raise failure
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ProtocolException(
                        "no page was attached for target %s in %.0fs: the "
                        "engine answered Browser.newPage but never emitted "
                        "Browser.attachedToTarget for it" % (target_id, timeout))
                sleeping.sleep(left)

    def begin_closing(self, context: "BrowserContextDispatcher") -> None:
        """A context starts to close. Under `_targets_lock`, as `gone` is set: every `gone` that comes from the close is read after this.
        A target the engine had ALREADY taken away went by itself and is still announced (`_Adoption.gone_before_close`). Only the first
        call looks: a second close that comes while the first waits for the engine would mark as gone by themselves the targets of the first."""
        with self._targets_lock:
            if context.closing:
                return
            context.closing = True
            for a in self._adoptions.values():
                if a.context_id == context.context_id and a.gone:
                    a.gone_before_close = True

    def end_waits_of(self, context: "BrowserContextDispatcher") -> None:
        """A context is closing: every target of it still on its way to the client is taken away (`gone`, in whichever state it is) and
        the pages that already wait for a Page.ready that never came stop waiting."""
        with self._targets_lock:
            waiting = []
            for a in self._adoptions.values():
                if a.context_id == context.context_id:
                    a.gone = True
                    if a.state == "waiting" and a.page is not None:
                        waiting.append(a.page)
        for page in waiting:
            try:
                page.lifecycle.detach()
            except Exception:
                pass

    def _handle_detach(self, target_id: Optional[str],
                       session_id: Optional[str]) -> None:
        """The engine reports a target gone: an engine-side close (or a popup that died before it finished attaching). Never blocks the
        reader.

        A target still on its way to the client (attached, building or waiting for its ready) only gets `gone` set on its record, and a
        page that is already waiting is told: its wait ends. The adoption thread does the rest, in whichever state it is - there is no
        state in which this event is lost."""
        if not target_id:
            return
        waiting = None
        with self._targets_lock:
            # The target is gone: nothing comes from it any more, so the opener kept for its downloads goes too.
            self._gone_openers.pop(target_id, None)
            adoption = self._adoptions.get(target_id)
            if adoption is not None:
                adoption.gone = True
                adoption.note("detach seen in state " + adoption.state)
                if adoption.state == "waiting":
                    waiting = adoption.page
            page = self._page_targets.get(target_id)
        if adoption is not None:
            if adoption.page is not None:
                # A page the client may already hold (announced, its record not removed yet): a `close()` waiting for this detach is woken.
                adoption.page._ended.set()
            if waiting is not None:
                # Built and waiting for its Page.ready: the wait ends now (TargetClosedError) and the adoption announces the page closed.
                waiting.lifecycle.detach()
            return
        if page is None:
            # A target that never became a page: only its buffered events
            # and its session entry are left to drop.
            with self._sessions_ready:
                self._sessions.pop(target_id, None)
            if session_id:
                self.forget(session_id)
            return
        try:
            page.announce_closed()
        except Exception:
            pass

    def _page_over(self, page: PageDispatcher) -> None:
        """Forget a page everywhere this browser keeps it.

        ⛔ CALLED FROM ONE PLACE, `PageDispatcher.announce_closed`, and that
        is the point. A page ends four ways - `page.close()`, `context.close()`,
        the engine's detach, and a detach that beat its own adoption - and each
        of them used to repeat this bookkeeping next to its call to
        `announce_closed`, so a fifth way would have had to remember both. The
        once-guard there already knows when a page is over; the registries
        hang off it like the listeners do.
        """
        with self._targets_lock:
            if self._page_targets.get(page.target_id) is page:
                del self._page_targets[page.target_id]
            try:
                page.context.pages.remove(page)
            except ValueError:
                pass
        with self._sessions_ready:
            if self._sessions.get(page.target_id) == page.session:
                del self._sessions[page.target_id]
        self.forget(page.session)

    #: Context options that are ENGINE state, with the Juggler command and the
    #: field name each one travels in.
    #:
    #: ⛔ RECEIVING AN OPTION IS NOT APPLYING IT. These arrived in `params`,
    #: were stored on the dispatcher, and were handed back to the client in the
    #: initializer - so everything looked wired, and the client believed the
    #: context had them. Nothing ever reached the browser. The measurable
    #: consequence is a session that declares `timezone_id="America/New_York"`
    #: and whose pages report the host's zone, which is the
    #: `timezone_mismatch` signal this project exists to avoid, produced by the
    #: automation rather than by the proxy.
    #:
    #: ⛔ AND THE TIMEZONE IS NOT A DUPLICATE OF THE PREF. It looks like one -
    #: the profile already carries a zone - and the wrapper's own comment says
    #: why it is not: `juggler.timezone.override` goes through
    #: `JS::SetTimeZoneOverride`, which on Windows ICU silently falls back to
    #: the host zone for no-DST IANA names (America/Phoenix, Pacific/Honolulu).
    #: The per-realm path here works for every zone, which is why the wrapper
    #: passes it, and why dropping it would be a silent regression on exactly
    #: the zones nobody tests.
    ENGINE_OPTIONS = (
        ("locale", "Browser.setLocaleOverride", "locale"),
        # ⛔ KEPT, after being measured twice and nearly dropped once. Sending
        # it made every page creation time out, and the first reading was that
        # the command was the problem: the profile already carries the zone -
        # `build_launch_plan` writes `juggler.timezone.override` and calls it
        # the sole source - and a page with NO override reported
        # America/Phoenix and Pacific/Honolulu correctly, the two no-DST zones
        # whose breakage is the recorded reason the wrapper passes this option
        # at all. So the case for deleting it looked complete.
        #
        # ⛔ IT WAS THE WRONG CULPRIT. Driven by hand at the protocol level the
        # same command answers and the page announces its frame in 0.7 s. What
        # it actually did was shift the timing enough to lose a race this
        # server already had - see the event buffer in `BrowserDispatcher`.
        # Deleting it would have "fixed" the symptom, left the race for the
        # next unlucky machine, and quietly dropped a documented Playwright
        # option: a caller asking ONE context for a different zone would have
        # been ignored. That is not a smaller promise than the engine's, it is
        # a broken one.
        ("timezoneId", "Browser.setTimezoneOverride", "timezoneId"),
        ("colorScheme", "Browser.setColorScheme", "colorScheme"),
        ("reducedMotion", "Browser.setReducedMotion", "reducedMotion"),
        ("forcedColors", "Browser.setForcedColors", "forcedColors"),
        ("contrast", "Browser.setContrast", "contrast"),       # only the neutral value: the engine refuses the others
        ("userAgent", "Browser.setUserAgentOverride", "userAgent"),
    )

    def usable_area(self) -> Optional[Dict[str, int]]:
        """The usable area of the screen this session declares, in CSS pixels: the content size of its maximized window
        (`context_geometry`). None for a browser built without a declaration."""
        if self.declared_screen is None:
            return None
        area = self.declared_screen["area"]
        return {"width": int(area["width"]), "height": int(area["height"])}

    def declared_viewport(self) -> Optional[Dict[str, int]]:
        """The viewport this session declares for its pages: the one its launch was given, else the usable area of its screen. None for a
        browser built without a declaration.

        ⛔ THE ONE SIZE THAT STANDS WHERE A CONSTANT USED TO. The places that need a viewport before a page can say its own (the
        hand's bounds, a picture of a page that cannot be measured, a context that has no viewport of its own) take this one: never a
        nominal 1280x720, which no seed's screen is bound to hold."""
        if self.declared_screen is None:
            return None
        size = self.declared_screen.get("viewport") or self.declared_screen["area"]
        return {"width": int(size["width"]), "height": int(size["height"])}

    def viewport_outside_the_screen(self, viewport: Optional[Dict[str, Any]]) -> Optional[Dict[str, int]]:
        """⛔ THE FIELDS OF THE REFUSAL OF A VIEWPORT THAT DOES NOT FIT THE USABLE AREA OF THE DECLARED SCREEN, or None when it fits.

        The size of a window is the screen's work area at most, and a page in a window larger than it would read an `innerHeight`
        beside an `outerHeight` that no retail gives (1280x720 on a 1366x768 screen, whose area is 1366x635). The viewport that is
        declared by the core (`declared_viewport` of the session) fits by construction and is not asked; one the caller wrote is held
        to the area, in both sides. A browser built without a declaration holds nothing. The caller refuses with them
        (`_refuse_parameter("new_context", "viewport", **fields)` and the page's `set_viewport_size`: the two sentences of
        `perimeter.REFUSED_PARAMETERS`, each raised where the test of the refusals reads it)."""
        area = self.usable_area()
        if area is None or not viewport or _viewport_is_declared(viewport):
            return None
        width, height = int(viewport["width"]), int(viewport["height"])
        if width <= area["width"] and height <= area["height"]:
            return None
        screen = self.declared_screen
        return dict(
            viewport_width=width, viewport_height=height,
            area_width=area["width"], area_height=area["height"],
            device_width=int(screen["device"]["width"]), device_height=int(screen["device"]["height"]),
            scale_percent=int(round(float(screen["scale"]) * 100)),
            screen_width=int(screen["screen"]["width"]), screen_height=int(screen["screen"]["height"]))

    def screen_other_than_declared(self, screen: Optional[Dict[str, Any]]) -> Optional[Dict[str, int]]:
        """The fields of the refusal of a `screen` that is not the one the session declares, or None when it is (or none was asked, or
        none declared). The engine takes `screenSize` and ignores it (juggler's `Protocol.js`): a page reads the screen of the seed whatever is
        asked, so a different one is refused and never dropped in silence."""
        if self.declared_screen is None or not screen:
            return None
        declared = self.declared_screen["screen"]
        width, height = int(screen["width"]), int(screen["height"])
        if width == int(declared["width"]) and height == int(declared["height"]):
            return None
        return dict(screen_width=width, screen_height=height,
                    declared_width=int(declared["width"]), declared_height=int(declared["height"]))

    def scale_other_than_declared(self, scale: Any) -> Optional[Dict[str, str]]:
        """The fields of the refusal of a `deviceScaleFactor` that is not the display scale the session declares, or None when it is (or none was asked, or none
        declared). The engine takes it and overrides the DPPX of the context's pages (juggler's `TargetRegistry.js`) while the widget stays at the declared scale:
        two answers to one question, which no Windows PC gives. The declared one is served by not asking the engine for anything."""
        if self.declared_screen is None or scale is None:
            return None
        declared = float(self.declared_screen["scale"])
        if abs(float(scale) - declared) < 1e-9:
            return None
        return dict(asked="%g" % float(scale), declared="%g" % declared)

    def op_new_context(self, params: Dict) -> Any:
        # ⛔ NO BOUND OF ITS OWN, on this or on any option below, for the
        # reason `op_new_page` gives (#321): Playwright's newContext carries no
        # timeout, and the first context of a session is created in the same
        # seconds after the launch when a loaded host answers slowest. Every
        # reply still ends: the engine answers, or the pipe closes and the
        # connection raises TargetClosedError at once.
        result = self.conn.send("Browser.createBrowserContext",
                                {"removeOnDetach": True}, timeout=None)
        context_id = result["browserContextId"]
        # A context with a proxy of its own measures that exit at its birth (up to 20 s): it takes no lock, so it does not stop the births of the
        # others nor the guard of the persona file. It follows nothing of the session (`_given_the_session_s_values`), so it has no values to hold.
        with (contextlib.nullcontext() if params.get("proxy") else self._values_held()):
            # Whose a field is is decided on the options AS THE CALLER WROTE THEM (`persona_file.follows`), before the session's values are put into what it left out.
            follow = self._follows(params)
            params = self._given_the_session_s_values(params)
            try:
                self._apply_context_options(context_id, params)
            except BaseException:
                # A context whose birth failed is not followed (`exit_follow.py`): it would stay "in birth" for the life of the browser.
                self.exit_follow.forget(context_id)
                self.conn.send("Browser.removeBrowserContext",
                               {"browserContextId": context_id}, timeout=None)
                raise
            context = BrowserContextDispatcher(self.server, self, params,
                                               context_id)
            context.follows = follow
            if params.get("storageState"):
                try:
                    context.restore_storage_state(params["storageState"], initial=True)
                except BaseException:
                    context.dispose()
                    self.exit_follow.forget(context_id)
                    self.conn.send("Browser.removeBrowserContext",
                                   {"browserContextId": context_id}, timeout=None)
                    raise
            self.contexts.append(context)
        self.emit("context", {"context": context.channel})
        return {"context": context.channel}

    def _apply_context_options(self, context_id: Optional[str], params: Dict) -> None:
        """Push the options the caller asked for into the engine.

        ⛔ BEFORE THE FIRST PAGE EXISTS, and that ordering is the whole point:
        these are defaults a new page INHERITS, so applying them after
        `newPage` would leave the first page - the only one most sessions ever
        open - without them.

        ⛔ AND `no-preference` IS SENT, NOT SKIPPED. It looks like an "unset"
        value and it is not: the client omits the field entirely when the
        caller said nothing, so the string only ever arrives because somebody
        asked for it by name. Treating it as absent would mean a context that
        explicitly asks to express no preference silently keeps whatever the
        profile declared - the one case where the caller was most explicit.
        """
        # ⛔ A CONTEXT WITH A PROXY OF ITS OWN IS A PAGE BEHIND ANOTHER EXIT, and its road (families and UDP), zone, language and position are that
        # exit's: the core decides them ONCE, here, before the first command about the context and so before its first page
        # (`own_proxy_context`: the exit of THAT proxy is measured once per endpoint in this browser, `Browser.setContextProxy` is
        # declared with it, and the zone, the language and the position the caller did not write are the exit's, decided by the
        # function the launch decides them with). What the caller wrote for the context wins; nothing is decided here a second time. The DEFAULT
        # context (`context_id is None`) is the launch's own, in the same instant behind the same proxy: it has the exit the launch measured,
        # even one that saw no address, and does not measure it again; a context created later reuses that exit only when it saw an address,
        # and one given another proxy has the exit of that proxy. The options below are the ones it hands back (a copy).
        if params.get("selectorEngines"):
            _refuse_parameter("new_context", "selectorEngines")
        if params.get("recordVideo") or params.get("recordVideoSize"):
            _refuse_parameter("new_context", "recordVideo")
        own_proxy = None
        options = params
        # ⛔ THE VIEWPORT IS HELD TO THE SCREEN BEFORE ANY COMMAND ABOUT THE CONTEXT, and before its exit is measured: a context that is
        # refused leaves nothing of itself in the engine (`op_new_context` removes the context that was created for it), and a caller
        # who asked for a size no screen of this seed can show is not made to wait for a measurement first.
        if not _context_has_no_viewport(params):
            outside = self.viewport_outside_the_screen(params.get("viewport"))
            if outside is not None:
                _refuse_parameter("new_context", "viewport", **outside)
        if params.get("hasTouch") and self.touch_points is not None and self.touch_points <= 0:
            raise ProtocolException(NO_TOUCH_SCREEN)
        other_screen = self.screen_other_than_declared(params.get("screen"))
        if other_screen is not None:
            _refuse_parameter("new_context", "screen", **other_screen)
        other_scale = self.scale_other_than_declared(params.get("deviceScaleFactor"))
        if other_scale is not None:
            _refuse_parameter("new_context", "deviceScaleFactor", **other_scale)
        if params.get("proxy"):
            try:
                own_proxy, options = own_proxy_context(params, self.udp_stun_servers, self.exit_cache, self.geo_seed,
                                                       launch_context=context_id is None)
            except (ValueError, GeoTimezoneError) as exc:
                raise ProtocolException(
                    "new_context(proxy=...) cannot be applied: %s" % exc)
            # the exit of that proxy is followed from now on (exit_follow.py): its zone, language and position, and its ROAD, which for a context born after the exit
            # changed is the road of the exit the endpoint is at now, not the one the cache kept; the command stays the last about the context.
            options, own_proxy = self.exit_follow.born(context_id, params, options, own_proxy)
        # `service_workers="block"` is the ENGINE's switch for this context
        # (`Browser.setServiceWorkersBlocked`, firefox-37). Playwright's own
        # server honours it with an init script that replaces
        # `navigator.serviceWorker.register` by a page function whose source
        # reads "blocked by Playwright", which any page can read back; the
        # engine-wide `dom.serviceWorkers.enabled=false` switches off request
        # interception with it. The engine blocks the worker's script load,
        # removes the context's saved registrations before replying, and keeps
        # every page request in front of `route()`.
        #
        # ⛔ NO PROBE OF THE ENGINE. The package pins one engine through the
        # core's seal, and that engine has the command; a build without it is
        # an engine mismatch, refused at launch, not a case to detect here by
        # reading the text of an error.
        if params.get("serviceWorkers") == "block":
            self._context_send("Browser.setServiceWorkersBlocked", {
                "browserContextId": context_id, "blocked": True})
        for name, command, field in self.ENGINE_OPTIONS:
            value = options.get(name)
            if value in (None, ""):
                continue
            # ⛔ "no-override" IS NOT A SCHEME, A MOTION OR A COLOUR MODE. The Go
            # client (and `new_context(color_scheme=None)` in the Python one)
            # sends it for a context that asks for nothing, and Playwright's own
            # server reads it as "no override". Passing it on made the engine
            # refuse the whole context (`Expected <root>.colorScheme to be one
            # of [dark, light, no-preference]`). Nothing is sent: the context
            # keeps the persona's declaration (`ui.systemUsesDarkTheme`), which
            # is what a context with no override is for. An explicit "dark",
            # "light" or "no-preference" still goes out, as before.
            if name in NO_OVERRIDE_OPTIONS and value == NO_OVERRIDE:
                continue
            if name == "locale":
                # ⛔ THE ENGINE TAKES A LANGUAGE LIST, NOT A TAG. The context's
                # locale becomes the BrowsingContext's LanguageOverride, which
                # is what navigator.languages is split from and what the
                # Accept-Language header is prepared from - the same field the
                # launch locale seeds with `juggler.locale.override`, the full
                # list invisible_core writes to `intl.accept_languages`. Sent
                # as the bare tag, a context asking for "de-DE" would report
                # navigator.languages == ["de-DE"], where a German Firefox
                # reports de-DE, de, en-US, en; and the default context, which
                # gets the launch locale through these same defaults, would
                # drop from the four-entry list the profile declared to one.
                # The list is the core's decision for that tag, and nothing
                # here derives it: `SessionLocale.of` applies the same table the
                # launch decision did, so the default context, which carries
                # that decision's primary, gets back the list the profile
                # declared. It refuses "auto": that is decided once, at launch,
                # from the egress, and this side does not know the proxy.
                # After a change of the persona file the session's list is the file's, which need not be the one the table gives for its first
                # tag: a context that follows the session is given the session's list.
                kept = self.live.locale_list(options) if self.live is not None and self._languages_moved() else None
                value = kept or SessionLocale.of(value).accept_languages
            self._context_send(command,
                           {"browserContextId": context_id, field: value})
        # ⛔ The rest of the option set, each one a lever that was arriving
        # and going nowhere. They are grouped here rather than spread through
        # the dispatcher because they share one property: the client sends them
        # ONCE, as context options, and never again - so a place that forgets
        # one is a feature that silently does not exist rather than one that
        # fails.
        headers = params.get("extraHTTPHeaders")
        if headers:
            self._context_send("Browser.setExtraHTTPHeaders",
                           {"browserContextId": context_id,
                            "headers": headers})
        if params.get("offline"):
            self._context_send("Browser.setOnlineOverride",
                           {"browserContextId": context_id,
                            "override": "offline"})
        geolocation = options.get("geolocation")
        if geolocation:
            self._context_send("Browser.setGeolocationOverride",
                           {"browserContextId": context_id,
                            "geolocation": geolocation})
        credentials = params.get("httpCredentials")
        if credentials:
            # `send` is Playwright's word for its request client, which this server
            # does not have, and the engine refuses a property it does not know.
            self._context_send("Browser.setHTTPCredentials",
                           {"browserContextId": context_id,
                            "credentials": {key: credentials[key] for key in ("username", "password", "origin")
                                            if key in credentials}})
        if params.get("ignoreHTTPSErrors"):
            self._context_send("Browser.setIgnoreHTTPSErrors",
                           {"browserContextId": context_id,
                            "ignoreHTTPSErrors": True})
        # ⛔ Inverted on purpose: Playwright says `javaScriptEnabled=False`,
        # Juggler says `javaScriptDisabled=True`. Passing one straight into the
        # other would turn scripting OFF for every default context, which is
        # the kind of inversion that looks like the site being broken.
        if params.get("javaScriptEnabled") is False:
            self._context_send("Browser.setJavaScriptDisabled",
                           {"browserContextId": context_id,
                            "javaScriptDisabled": True})
        if params.get("hasTouch"):
            self._context_send("Browser.setTouchOverride",
                           {"browserContextId": context_id,
                            "hasTouch": True})
        permissions = params.get("permissions")
        if permissions:
            # ⛔ `"*"` is the wildcard Juggler tests for by name
            # (`origin === '*' || page._url.startsWith(origin)` in
            # `TargetRegistry.js`). An empty string would ALSO match every url
            # through the `startsWith` half, which is exactly the kind of
            # accident that works until somebody tightens that condition.
            self._context_send("Browser.grantPermissions",
                           {"browserContextId": context_id, "origin": "*",
                            "permissions": _engine_permissions(permissions)})
        viewport = None if _context_has_no_viewport(params) else params.get("viewport")
        if viewport:
            # `screen` is a SEPARATE option from `viewport` and rides in the
            # same command. The engine takes it and does nothing with it: the
            # screen a page reads is the one the prefs of the seed declare, and
            # one that differs from it was refused above.
            wanted: Dict[str, Any] = {"viewportSize": {
                "width": viewport["width"], "height": viewport["height"]}}
            # ⛔ ONE BIT: the size is the core's declaration for the main window, not the user's. The engine pins a tab to it either way;
            # a popup that names no size is pinned only to a size the user chose, as upstream does.
            if _viewport_is_declared(viewport):
                wanted["isDeclaredDefault"] = True
            screen = params.get("screen")
            if screen:
                wanted["screenSize"] = {"width": screen["width"],
                                        "height": screen["height"]}
            # the declared scale is the widget's own and is not asked for; a session that declared none has nothing to compare with
            if params.get("deviceScaleFactor") and self.declared_screen is None:
                wanted["deviceScaleFactor"] = params["deviceScaleFactor"]
            if params.get("isMobile"):
                wanted["isMobile"] = True
            self._context_send("Browser.setDefaultViewport",
                           {"browserContextId": context_id,
                            "viewport": wanted})

        # ⛔ DOWNLOADS ARE OPT-IN IN THE ENGINE: Juggler intercepts one only
        # when the context has download options, so without this command a
        # click on a download link saved nothing, raised no `download` event
        # and left a `goto` to a file waiting for a navigation that never ends.
        # Upstream sets them at context creation (ffBrowser.ts): `accept` (the
        # default) saves to the browser's directory, `deny` cancels.
        self._context_send("Browser.setDownloadOptions", {
            "browserContextId": context_id,
            "downloadOptions": {
                "behavior": ("cancel" if params.get("acceptDownloads") == "deny"
                             else "saveToDisk"),
                "downloadsDir": self._downloads_dir(context_id)}})
        # What the server makes every page observe is told to the engine for the whole context, before its first page: nothing goes to the
        # session of a page, which may be unable to answer while it is being built.
        always = getattr(self.server, "pages_always_hear", None)
        if always:
            self._context_send("Browser.setListenedEvents", {"browserContextId": context_id, "events": sorted(always)})
        # A context may carry its OWN proxy, and Playwright documents it as
        # overriding the browser-level one. Same refusal as the launch path:
        # a context whose proxy cannot be expressed must not come back usable.
        #
        # ⛔ LAST, AFTER EVERY OTHER COMMAND ABOUT THE CONTEXT, as Playwright's own FFBrowserContext.initialize sends it. The engine opens
        # the context's DoH connection (the warm one) when it receives `Browser.setContextProxy`, so the context must already be complete
        # by then: the certificate errors, offline, the credentials, the zone and the rest are in place before it opens, and not after.
        # Only the MEASUREMENT of the exit stays first (above): it decides the zone, the language and the position that are sent before.
        if own_proxy is not None:
            # ⛔ MEASURED BEFORE IT IS SENT (above, by the core). The exit of the proxy travels in this very command, as its `road`
            # (`Exit.to_road`: the forms the proxy accepts, the families of the exit and where the UDP goes, `whole` or `none`), without
            # which the engine refuses the command. The STUN servers are the SESSION's, the launch's own list. This is the ONE place a
            # context's proxy is applied, for the sync and async clients and for a remote one alike. A `udp`, `v6`, `v4` or `road` key in
            # what the caller wrote is not read.
            self._context_send("Browser.setContextProxy",
                           dict(own_proxy, browserContextId=context_id))
        if params.get("proxy"):
            # The birth is over: the exit that moved while it went on is sent now (`exit_follow.py`), after the last command of the birth.
            self.exit_follow.birth_done(context_id)

    def _downloads_dir(self, context_id: Optional[str]) -> str:
        """The directory this context's downloads land in: the launch's folder when it named one, else under one root that
        is the session's own and goes with it (as the profile's temp does)."""
        if self._downloads_path is not None:
            os.makedirs(self._downloads_path, exist_ok=True)
            return self._downloads_path
        root = self._downloads_root
        if root is None:
            import shutil
            root = self._downloads_root = tempfile.mkdtemp(prefix="invpw-downloads-")
            self.server.after_reapers(
                lambda: shutil.rmtree(root, ignore_errors=True))
        path = os.path.join(root, context_id or "default")
        os.makedirs(path, exist_ok=True)
        return path

    def _on_download_created(self, params: Dict) -> None:
        context = next((c for c in self.contexts
                        if c.context_id == params.get("browserContextId")), None)
        target = params.get("pageTargetId")
        with self._targets_lock:
            announced = self._page_targets.get(target)
            adoption = self._adoptions.get(target)
            # The page whose frame the download came from: announced, or built and waiting for its Page.ready.
            page = announced or (adoption.page if adoption is not None else None)
            # ⛔ THE PAGE THE DOWNLOAD IS REPORTED ON. A download that starts in a new tab (a `target=_blank` link or a `window.open` to a
            # `Content-Disposition: attachment`) comes from a tab the client has not been told of: the tab waits for a Page.ready that never
            # comes and is closed by the engine at once. Playwright reports it on the OPENER in that case (ffBrowser._onDownloadCreated:
            # "if it's a new window download, report it on the pop-up's opener"); looking only among the announced pages, as this did,
            # lost the download altogether.
            origin = announced or (adoption.opener if adoption is not None else self._gone_openers.get(target))
        # Popped BEFORE the context check: a download of a context that is gone leaves no artifact to finish, and its
        # early entry would stay in the dict for the life of the browser.
        early = self._finished_early.pop(params["uuid"], _NOT_FINISHED_EARLY)
        if early is _NOT_FINISHED_EARLY:
            self._download_contexts[params["uuid"]] = params.get("browserContextId")
        if context is None:
            return
        directory = self._downloads_dir(params.get("browserContextId"))
        path = os.path.join(directory, params["uuid"])
        if self._downloads_path is not None:
            self._download_files.setdefault(context.context_id, []).append(path)
        artifact = ArtifactDispatcher(self.server, context, params["uuid"], path)
        self._artifacts[params["uuid"]] = artifact
        if page is not None or origin is not None:
            # ⛔ THE ENGINE ENDS A NAVIGATION THAT BECAME A DOWNLOAD WITH NO
            # EVENT AT ALL (no navigationCommitted, no navigationAborted), so
            # a `goto` or a click waiting on it waited out its timeout.
            # Upstream's server ends it here, on the download announcement
            # (ffBrowser.ts: frameAbortedNavigation(frameId, 'Download is
            # starting')); the lifecycle is fed the same abort. A frame whose
            # current navigation already committed is left alone: the
            # download came from a click or a script, not from a load.
            frame = page.lifecycle.frame(params.get("frameId")) if page is not None else None
            if (frame is not None and frame.navigation
                    and frame.navigation not in frame.aborted
                    and not any(c[1] == frame.navigation
                                for c in frame._commits)):
                page.lifecycle._on_event("Page.navigationAborted", {
                    "frameId": frame.id, "navigationId": frame.navigation,
                    "errorText": "Download is starting"})
            if origin is not None:
                payload = {"url": params.get("url") or "",
                           "suggestedFilename": params.get("suggestedFileName") or "",
                           "artifact": artifact.channel}
                deferred = False
                with self._targets_lock:
                    # ⛔ AFTER THE `page` EVENT OF THE TAB, NOT BEFORE IT. The download of a tab that is not announced yet is said on its
                    # opener, and the tab is announced a few milliseconds after the engine says the download (the adoption thread announces
                    # it when the tab goes away): said at once, the client got the download first and the popup after, the order the
                    # other way round from Playwright's, and a client that reads the popup the moment the download arrives found none
                    # on a loaded machine.
                    if announced is None and adoption is not None and self._adoptions.get(target) is adoption:
                        adoption.downloads.append((origin, payload))
                        deferred = True
                if not deferred:
                    origin.emit("download", payload)
        if early is not _NOT_FINISHED_EARLY:
            artifact.report_finished(early)

    def _on_download_finished(self, params: Dict) -> None:
        uuid = params.get("uuid")
        error = params.get("error") or ("canceled" if params.get("canceled") else None)
        announced = uuid in self._download_contexts
        self._download_contexts.pop(uuid, None)
        artifact = self._artifacts.get(uuid)
        if artifact is not None:
            artifact.report_finished(error)
        elif not announced:
            # Not announced yet: kept for its announcement. ⛔ BOUNDED: the engine says a download's creation before its
            # end on one connection, so an entry can only wait for the handling of the event before it; one whose
            # announcement never comes (a uuid the engine never announced) is dropped once newer ones push it out,
            # instead of staying for the life of the browser.
            self._finished_early[uuid] = error
            while len(self._finished_early) > _EARLY_FINISHES_KEPT:
                self._finished_early.pop(next(iter(self._finished_early)))
        # else: announced, and its artifact is gone (its context was already closed, or the client released it):
        # nobody can read this finish, so nothing is kept.

    def use_downloads_folder(self, folder: str) -> None:
        """Playwright's `downloads_path`: every context of this browser saves there, under the download's own id."""
        self._downloads_path = os.path.abspath(folder)
        os.makedirs(self._downloads_path, exist_ok=True)
        # A session that ends without a close still takes away what it wrote, and nothing else.
        self.server.after_reapers(
            lambda: [_remove_path(path) for files in list(self._download_files.values()) for path in files])

    def _remove_downloads_of(self, context_id: Optional[str]) -> None:
        """Remove the downloads of one context: its own folder, never the root (it goes with the session); in a folder the launch named,
        its files, never the folder or what else is in it. What does not go (on Windows, a file the browser has not yet let go of) is tried
        again when the next context closes, and said only if it is still there then: a warning at every close of a download in course
        would be noise. A `close()` does not fail for it."""
        if self._downloads_path is not None:
            mine = self._download_files.pop(context_id, [])
        elif self._downloads_root is not None:
            mine = [os.path.join(self._downloads_root, context_id or "default")]
        else:
            return
        left, self._downloads_left = self._downloads_left, []
        for path in left:
            _remove_path(path)
            if os.path.exists(path):
                warnings.warn("invisible_playwright: the downloads of a closed context were not all removed, they go at the end of the "
                              "session: %s" % path, RuntimeWarning, stacklevel=2)
        for path in mine:
            _remove_path(path)
            if os.path.exists(path):
                self._downloads_left.append(path)

    def _forget_downloads_of(self, context_id: Optional[str]) -> None:
        """The end of a context: the downloads it announced and that never finished are forgotten with it."""
        # The reader thread writes this map at every `downloadCreated`: walk a copy.
        for uuid in [u for u, c in list(self._download_contexts.items()) if c == context_id]:
            self._download_contexts.pop(uuid, None)

    # ── the persona file ────────────────────────────────────────────────────
    def _values_held(self):
        """The session's values stay as they are while a context is made, from the values it follows to its place in `contexts`: a change of the
        persona file is applied before the context or after it, never between (`LiveState.exclusive`, the one lock of both). No lock without a
        persona file."""
        return contextlib.nullcontext() if self.live is None else waiting.held(self.live.exclusive)

    def _given_the_session_s_values(self, params: Dict, session: bool = False) -> Dict:
        """`params` with the zone, the language and the position of the session as it is NOW in each of the three the caller did not write
        (`EXIT_DEFAULTS`): the one place that decides them for a context, whoever makes it (the in-process client, a client of a served browser,
        the launch). A context with a proxy of its own is left as it is: the exit of that proxy decides them (`own_proxy_context`). The default context of a persistent
        launch (`session`) has the proxy of the launch, which is the session's own: it is given them whatever its params say about a proxy. Without a persona file
        the session has no values that change: the default context of a persistent launch is given the ones of the launch (`launch_values`), the others none."""
        if self.live is None:
            # No persona file: no values that change. The default context of a persistent launch (`session`) is given the ones the launch declared, the same the client wrote into
            # its params before the server decided them; every other context is as its caller made it.
            if not session:
                return params
            now = self.launch_values
        elif params.get("proxy") and not session:
            return params
        else:
            now = self.live.defaults()
        given = dict(params)
        if now.get("timezoneId") and not (params.get("timezoneId") or params.get("timezone_id")):
            given["timezoneId"] = now["timezoneId"]
        for key in ("locale", "geolocation"):
            if now.get(key) and not params.get(key):
                given[key] = now[key]
        return given

    def _follows(self, options: Dict) -> frozenset:
        """Which of the session's values a context made with `options` follows: those its caller did not write for it (a field present in the options is the
        caller's, whatever its value), decided once, when the context is made, from the options as the caller wrote them."""
        return frozenset() if self.live is None else persona_follows(options)

    def watch_persona(self, profile_dir: Any, values: Any, token: str = "", default_location: Any = None,
                      interval: float = 1.0) -> None:
        """Look at the persona file of `profile_dir` from now on (`invisible_core.persona_file`): a valid change of the changeable values reaches
        the browser at once. The thread is this process's own and ends with the browser. The state is published under the session's
        token, so the launcher that made the session gives the contexts it makes later the values the session declares now."""
        self.live = LiveState(values, default_location)
        self._persona_token = token
        register_state(token, self.live)
        self._persona_watcher = PersonaWatcher(
            persona_path(profile_dir), self.live, self.apply_persona_change,
            log=lambda message: print("invisible_playwright: " + message, file=sys.stderr), interval=interval).start()

    def stop_persona_watch(self) -> None:
        watcher, self._persona_watcher = self._persona_watcher, None
        if watcher is not None:
            watcher.stop()
        unregister_state(self._persona_token)

    def _languages_moved(self) -> bool:
        """Whether the languages of the session differ from the launch's: the only change that gives a context a list other than the table's
        (`LiveState.locale_list`, which reads `changed()` of ALL the values: a zone that followed the exit would make a context made later take the file's list)."""
        return self.live is not None and self.live.values.languages != self.live.birth.languages

    def apply_persona_change(self, change: Any) -> None:
        """Carry a change to the engine, and the keyboard to the pages: one message for the contexts' zone and languages and the prefs, the
        existing position command for the position, and for the keyboard the layout this server types on (no pref)."""
        contexts = [LiveContext(c.context_id, c.follows) for c in list(self.contexts)]
        for command, params in live_commands(change, contexts):
            self.conn.send(command, params, timeout=None)
        if "keyboard" in change.fields:
            self.set_layout(change.values.keyboard)
        # What the person wrote is theirs: a zone in the file stays until the next start (the file has no way to give it back to the exit), a position in the
        # file stays until `location: null`, which gives it back to the exit. The look that brought the change holds the values (`PersonaWatcher.poll`).
        if "timezone" in change.fields:
            self._exit_follows.discard("timezone")
        if "location" in change.fields:
            if change.values.location is None:
                self._exit_follows.add("location")
            else:
                self._exit_follows.discard("location")

    def set_layout(self, layout: str) -> None:
        """The keyboard every page types on, now: the pages that exist and the ones made later."""
        self.layout = layout
        for context in list(self.contexts):
            for page in list(context.pages):
                page.actions.keyboard.set_layout(layout)

    def _context_send(self, command: str, params: Dict) -> Any:
        """A `Browser.*` command about one context. The literal dicts above
        carry `browserContextId` with the id, or with None for the default
        context; `_address` turns None into the absence Juggler reads.

        Without a bound of its own, as `op_new_context` says: until 0.34.0 each
        option had 10 s, shorter than anything the caller of newContext
        waits."""
        return self.conn.send(command,
                              _address(params.get("browserContextId"), params),
                              timeout=None)

    def op_default_context(self, params: Dict, session_context: bool = False) -> Any:
        """The context whose state IS the profile's: userContextId 0, the one
        `launchPersistentContext` promises.

        ⛔ UNTIL 0.12.0 THE PERSISTENT PATH HANDED BACK `op_new_context`, AND A
        `profile_dir=` KEPT NOTHING. `Browser.createBrowserContext` makes a
        container, a fresh userContextId, and Juggler's `destroy()` calls
        `ContextualIdentityService.remove` on it, which deletes the container's
        cookies and storage together with the identity. Every cookie and every
        localStorage entry a session wrote lived in a container that died with
        the session: `cookies.sqlite` in the profile stayed at zero rows, and
        the second session of the same profile started logged out. Measured
        2026-09-05 against the published 0.12.0, cookies and localStorage both,
        while the docs promised "logging in once instead of every run".

        Upstream's persistent context is the DEFAULT one, addressed by omitting
        `browserContextId`. That is what this returns, with the same options
        applied the same way.

        ``session_context`` is True for the one call of a persistent launch (`op_launch_persistent`): the default context of the launch is a context of the
        SESSION, even behind the proxy of the launch. A zone, a language or a position in its params is one the user of the launch wrote (`timezone=`, `locale=`: with a persona
        file the client writes none of its own, `_session.CommonLaunch._persistent_context_kwargs`) and is the user's; each one that is absent follows the session (the exit,
        `op_set_session_geo`, and the file, `apply_persona_change`) and is given here, as the session declares it now. The proxy in its params is the launch's, not a proxy of
        its own: it must not take the context out of what the session follows (`persona_file.follows` reads a proxy as "this context has the exit of ANOTHER proxy").
        A session with no persona file (prefs a caller wrote by hand, a machine the file refuses) has no `LiveState` and follows nothing: the three that are absent are given the
        values of the launch (`launch_values`), as the client wrote them before the server decided.
        """
        with self._values_held():
            session = session_context and self.live is not None
            # docs/decisions/wrapper-18: a field present in the params was written by the user of the launch (`timezone=`, `locale=`: the client writes none of the three of its own initiative
            # with a persona file, `_session.CommonLaunch._persistent_context_kwargs`); one that is absent follows the session. Only the proxy of the launch is not the caller's.
            follow = self._follows({key: value for key, value in params.items() if key != "proxy"} if session else params)
            written = params
            params = self._given_the_session_s_values(params, session=session_context)
            self.exit_follow.default_written = written if session else None
            self._apply_context_options(None, params)
            context = BrowserContextDispatcher(self.server, self, params, None)
            context.follows = follow
            self.contexts.append(context)
        self.emit("context", {"context": context.channel})
        return {"context": context.channel}

    def op_new_page(self, params: Dict) -> Any:
        params = dict(params)
        number = params.pop("pageNumber", None)
        context = self.op_new_context(params)
        guid = context["context"]["guid"]
        return self.server.object(guid).op_new_page({"pageNumber": number})

    def op_close(self, params: Dict) -> Any:
        self.close_reason = self.close_reason or params.get("reason")
        self.stop_persona_watch()
        # Every context closes with its browser, and the client is told about each page and context before the browser itself.
        first = self._claim_the_end()
        if first:
            self._close_what_it_holds()
        try:
            self.conn.close()
        except Exception:
            pass
        if first:
            self.emit("close")
            self.dispose()
        return None


def _remove_path(path: str) -> None:
    """A file or a folder of downloads, gone if it can go."""
    import shutil
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    else:
        with contextlib.suppress(OSError):
            os.remove(path)


class BrowserTypeDispatcher(Dispatcher):
    TYPE = "BrowserType"
    #: The class `launch` builds; None means `BrowserDispatcher`. A subclass
    #: names its own: `remote.py` serves ONE browser to many clients, and its
    #: `close` must not end the browser.
    browser_class: Any = None
    METHODS = {"launch": "op_launch",
        "launchPersistentContext": "op_launch_persistent",
               }

    def __init__(self, server, executable_path: str = "") -> None:
        super().__init__(server, None,
                         {"executablePath": executable_path,
                          "name": "firefox"})

    def op_launch_persistent(self, params: Dict) -> Any:
        """A browser whose profile SURVIVES the session, plus its context.

        ⛔ THE PROFILE IS THE CALLER'S AND IS NOT WIPED. `launch()` makes a
        throwaway directory; here the caller names one they intend to reuse, so
        writing `user.js` into it on every launch is correct - the prefs must be
        re-applied - but deleting anything in it is not.

        ⛔ BOTH COME BACK, AND THE LINE THAT USED TO BE HERE SAID OTHERWISE.
        It read "the CONTEXT comes back, NOT the browser ... `_browser_type.py`
        reads `context` from the answer". The client reads BOTH: `result
        ["browser"]` first, to attach it to the browser type, and then
        `result["context"]`. Returning only the context raised `KeyError:
        'browser'` on every `profile_dir=` session - measured 2026-08-30
        against the published 0.8.0, so it shipped.

        It is this project's most repeated defect, in its purest form: the
        assertion was written against the COMMENT rather than against the code
        it describes, and no test opened a persistent context to find out.
        """
        directory = params.get("userDataDir")
        if not directory:
            raise ProtocolException(
                "launch_persistent_context() needs a userDataDir: without one "
                "it is just launch(), and the profile it is supposed to keep "
                "would be a temporary directory")
        if params.get("selectorEngines"):
            _refuse_parameter("new_context", "selectorEngines")
        if params.get("recordVideo") or params.get("recordVideoSize"):
            _refuse_parameter("new_context", "recordVideo")
        browser_channel = self.op_launch(dict(params, userDataDir=directory))
        browser = self.server.object(browser_channel["browser"]["guid"])
        try:
            context = browser.op_default_context(params, session_context=True)["context"]
        except BaseException:
            browser.op_close({})
            raise
        return {"browser": browser_channel["browser"],
                "context": context}

    def op_launch(self, params: Dict) -> Any:
        executable = params.get("executablePath")
        if not executable:
            raise ProtocolException(
                "launch needs an executablePath: invisible_playwright pins its "
                "own engine and never downloads one at launch time")
        # ⛔ A NAMED ENVIRONMENT IS THE WHOLE ENVIRONMENT; NAMING NOTHING MEANS
        # INHERIT. Two facts, one per half, and each was learned the hard way.
        #
        # Naming nothing: a bare `pw.firefox.launch()` names no variables (the
        # client sends no `env`, or an empty list). Taking that literally once
        # meant launching Firefox with an environment of exactly nothing: no
        # `SYSTEMROOT`, no `PATH`, no `TEMP`. The browser starts, the protocol
        # works, `about:blank` and `data:` URLs load - and every HTTP
        # navigation comes back `Page.navigationAborted` with
        # `NS_ERROR_OUT_OF_MEMORY`, an error that names neither the cause nor
        # the environment. Invisible to everything on the product path, which
        # always names a full environment; it surfaced the first time a gate
        # ran on this transport with a bare launch.
        #
        # Naming something: until 0.25.1 the named variables were ADDED onto
        # this process's environment, so a variable the caller had REMOVED
        # came back from `os.environ`. `_session.build_env` composes the full
        # environment and drops what the session's hidden surface names with
        # `None` (the Wayland variables an Xvfb session must not carry); with
        # the merge, the hidden Firefox was born with `WAYLAND_DISPLAY` anyway
        # (measured 2026-09-21, 0.25.0 from the index, `/proc/<pid>/environ`).
        # Only `GDK_BACKEND=x11` kept it off the real desktop. The driver's
        # semantics are the same as this: a given `env` is the environment the
        # browser gets, not a patch on top of the driver's own.
        # ⛔ WHO MAKES THE PROFILE TAKES IT AWAY - AND ONLY THAT ONE. The
        # caller's `userDataDir` is theirs and survives the session by
        # definition; a directory we invented is ours and must not. The
        # browser's temporary directory is always ours. Both are
        # `SessionFiles`, the core's one account of a session's directories,
        # whose `remove()` ends the browser's children first (B223, B267).
        #
        # ⛔ REGISTERED THE MOMENT THEY EXIST, and after the hooks, not as one:
        # a launch that fails, or a proxy the engine refuses, returns through a
        # raise, and until B223 the removal was registered only after both, so
        # those sessions kept their profile. `after_shutdown` runs once
        # `conn.close` has waited for the browser to exit.
        launch_prefs, session_env = session_for_launch(
            params.get("firefoxUserPrefs") or {}, executable, params.get("proxy"), _tracking_variables(params.get("env")))
        # Read BEFORE `take_session_motion` takes it out: it never reaches the profile.
        udp_stun_servers = session_udp_stun_servers(launch_prefs)
        launch_exit = session_exit(launch_prefs)
        geo_seed = session_geo_seed(launch_prefs)
        # What the launcher declared for the persona file (the seed, the pin, the position): read BEFORE `take_session_motion` takes the key out.
        persona_declared = take_persona(launch_prefs)[1]
        declared_screen = session_declared_screen(launch_prefs)
        environment = _launch_environment(params.get("env"))
        # Whether a person sees the window (`page.pause()` answers by it): none with `headless`, and none on the hidden display the
        # wrapper made, which it says in the environment with a word the browser does not get.
        headless = bool(params.get("headless", True))
        hidden_window = environment.pop(perimeter.HIDDEN_WINDOW_ENV, None) is not None
        named = {e["name"] for e in params.get("env") or []}
        environment.update({k: v for k, v in session_env.items() if k not in named})
        files = SessionFiles(params.get("userDataDir"), environment)
        # ⛔ WITH A CORE THAT GIVES THE LAUNCH A REAPER the removal is handed to it once `conn.close` has returned (see
        # `_reaped`); without one it runs here, after the hooks, as before.
        session_token = getattr(getattr(files, "token", None), "value", "")
        removal = SessionRemoval(files.remove, session_token)
        self.server.note_session_token(session_token)
        self.server.after_shutdown(removal.after_shutdown)
        if self.server.ending:
            # The caller has gone: the step above has run already (it removed what `SessionFiles` made), and nothing is started.
            raise juggler.TargetClosedError("Target page, context or browser has been closed")
        env, profile = files.env, files.profile
        # ⛔ THE TYPING SEED TRAVELS IN THE PREFS AND IS TAKEN OUT AGAIN HERE,
        # before a single byte reaches the profile.
        #
        # It rides here because the launcher already composes this dict in full
        # and this method already receives it, so nothing new has to be
        # plumbed. It comes back OUT because it is not a browser preference:
        # the engine never reads it, and leaving it in `user.js` would write a
        # session identifier onto disk for no reader at all.
        #
        # ⛔ And the namespace is deliberately NOT `stealthfox.*`. That prefix
        # means "the patched binary reads this", and a reader who found a
        # typing key under it would go looking in C++ for something that is
        # answered in Python.
        pointer_draws = session_draws_pointer(launch_prefs)
        prefs, session_seed, motion_budget_s = take_session_motion(launch_prefs)
        # The keyboard the session decided, out of the prefs before the
        # profile sees them; without it, the language alone decides.
        keyboard_layout = prefs.pop(KEYBOARD_LAYOUT_PREF, None) or profiles_pref(
            prefs.get("intl.accept_languages") or "")
        # ⛔ PARSED BEFORE THE BROWSER STARTS, so a proxy we cannot express
        # refuses the launch instead of leaving a process running without one.
        # The first command of the session is built ALWAYS, with a proxy or without one: `Browser.setBrowserProxy` or the explicit
        # `Browser.setNoBrowserProxy`, both carrying the road of the exit the launch's geo step measured (handed here in the prefs:
        # nothing is asked of the network here, and nothing is remembered). With no exit handed, the core builds the road of its
        # exit nobody measured (`Exit.unmeasured`), never a claimed measurement.
        try:
            proxy_command = launch_proxy_command(params.get("proxy"), exit=launch_exit)
        except ValueError as exc:
            raise ProtocolException("launch(proxy=...) cannot be applied: "
                                    "%s" % exc)
        # The security state is placed in the profile by this one call, FOR THE ENGINE THIS LAUNCH RUNS: a generation is tied to its
        # build id, so the core is told which binary it is (`engine=`). `engine_argv` is NOT passed: the line this launch runs is
        # headed or headless, with `-juggler-pipe` and the caller's `args`, none of which a generation may use (it is its own
        # headless run on a work profile); the core's default line for the engine is the right one.
        # Behind a proxy the security lists are not fetched by the browser (32 MB of the user's proxy at every start): `proxied` tells the core so,
        # and the core keeps their sync. `parse_proxy` cannot raise here: `launch_proxy_command` above already refused an unreadable proxy.
        write_user_js(profile, prefs, engine=executable, proxied=parse_proxy(params.get("proxy")) is not None)
        # ⛔ THE PERSONA FILE of this profile (`invisible_core.persona_file`), written with the values this launch declares, read from the prefs the
        # browser really starts with. A launch that declared no seed (a bare `launch()` with no composed session) has no machine to describe.
        persona = values_from_declaration(prefs, persona_declared, seed=geo_seed, keyboard=keyboard_layout)
        if persona is not None:
            write_persona(profile, persona)
        # ⛔ THE CALLER'S TIMEOUT, not ours. `launch(timeout=)` is a
        # documented option and this server ignored it, so a caller who
        # shortened it waited the full built-in 60 s anyway - and one who
        # LENGTHENED it, on a slow machine or a cold disk, was cut off at 60
        # regardless. Milliseconds on the wire, seconds here; `0` means "no
        # limit" in Playwright, which is the one value that must not become a
        # zero-second deadline: it is no deadline (until 0.34.0 it became the
        # built-in 60 s).
        #
        # ⛔ AND IT BOUNDS THE WHOLE STARTUP, readiness, proxy and
        # `Browser.enable` alike: the core's `launch` keeps the deadline and
        # `Connection.startup_send` spends what is left of it. Until 0.34.0
        # only the readiness wait had it, and the two commands after it had
        # 10 s and 30 s of their own: on the firefox-41 gate, Linux under
        # load, the proxy command went unanswered for 10 s and the launch
        # failed with "the engine refused the proxy" while the caller's 60 s
        # still had time. A startup past the deadline is a `ReplyTimeout`,
        # which is a TimeoutError and reaches the client as Playwright's.
        ready = _caller_timeout(params, default_ms=60000)
        # ⛔ THE PROXY IS SET BY THE CORE'S `launch`, before any page exists,
        # and a proxy the engine refuses closes the browser there: the driver
        # once accepted `proxy=` and dropped it, and a page went out on the
        # host address while the session's timezone and locale
        # had been resolved THROUGH the proxy (2026-08-30). Until
        # 0.34.0 this method sent the command itself, as Selenium's and
        # Puppeteer's launch did, each with the same fixed 10 s.
        # ⛔ THE WINDOWS VERSION THE SESSION DECLARES is the core's to write into the engine's environment, from the session's seed
        # (`GEO_SEED_PREF`, which every composed session names): `launch` writes `STEALTHFOX_WINDOWS_VERSION` and
        # `MOZ_GFX_SPOOF_WINDOWS_VERSION` over whatever `env` carries and, given None, TAKES BOTH OUT. A launch without the seed
        # declares nothing, and the engine that reads the declaration refuses to start without it (on Windows); it never takes the
        # host's. The client composed the same value into `env` (`_session.build_env`); a variable it carries never wins.
        # ⛔ THE LANGUAGES THE SESSION DECLARES GO THE SAME WAY: `launch` writes `LANG`, `LC_ALL` and `LANGUAGE` from the first entry
        # of `intl.accept_languages` and takes the host's out. Without them the engine's process has no language at all, while the
        # same seed started by the core's own `instance.launch` has the declared one.
        windows_version = None if geo_seed is None else windows_version_to_declare(geo_seed)
        conn = juggler.launch(executable, profile,
                              headless=headless,
                              env=env, argv_extra=params.get("args") or [],
                              ready_timeout=ready, proxy_command=proxy_command,
                              windows_version=windows_version,
                              languages=prefs.get("intl.accept_languages"),
                              client=env.get(TRACKING_CLIENT_VARIABLE) or TRACKING_CLIENT)
        self.server.on_shutdown(lambda: removal.close(conn))
        # ⛔ A LAUNCH THAT FAILS FROM HERE ON CLOSES THE BROWSER IT STARTED.
        # A browser that is running and was never handed to the caller is one
        # nobody will close before the server shuts down.
        try:
            version = read_version(executable)
            browser = (self.browser_class or BrowserDispatcher)(
                self.server, self, conn, version, session_seed=session_seed,
                motion_budget_s=motion_budget_s,
                service_workers_enabled=prefs.get(
                    "dom.serviceWorkers.enabled") is not False,
                # The persona's keyboard: the one a Windows install gives the
                # session's language in its country (German in Switzerland
                # types on the Swiss keyboard).
                layout=keyboard_layout, pointer_draws=pointer_draws,
                udp_stun_servers=udp_stun_servers, geo_seed=geo_seed,
                declared_screen=declared_screen,
                touch_points=int(prefs.get(TOUCH_POINTS_PREF) or 0))
        except BaseException:
            conn.close()
            raise
        # The proxy of the launch stays with the browser: the road of the session follows its exit with it (`BrowserDispatcher.op_set_session_road`).
        browser.launch_proxy = params.get("proxy")
        browser.slow_mo_ms = float(params.get("slowMo") or 0)
        downloads = params.get("downloadsPath") or params.get("artifactsDir")          # stock's order (`browserType.ts`)
        if downloads:
            browser.use_downloads_folder(downloads)
        browser.shows_window = not headless and not hidden_window
        browser.launch_values = launch_values_of(prefs, persona_declared)
        # The exit the launch's geo step measured for the session's proxy is the browser's first one, as the core's `launch` keeps it
        # (`launch(exit=)`): a context given the same endpoint does not measure it again and shows the same exit.
        if params.get("proxy") and launch_exit is not None:
            browser.exit_cache.remember(params["proxy"], launch_exit)
        browser.engine_dir = os.path.dirname(str(executable))
        if persona is not None:
            declared_location = (persona_declared or {}).get("location")
            browser.watch_persona(profile, persona, session_token,
                                  default_location=Location(**declared_location) if declared_location else None)
            self.server.on_shutdown(browser.stop_persona_watch)
        return {"browser": browser.channel}








# ── the root ────────────────────────────────────────────────────────────────
class PlaywrightDispatcher(Dispatcher):
    TYPE = "Playwright"
    METHODS = {}


class LocalUtilsDispatcher(Dispatcher):
    TYPE = "LocalUtils"
    #: The methods answered on the worker that takes them, each with why (`Dispatcher.AT_ONCE`); every other one of METHODS answers later.
    AT_ONCE = {
        "addStackToTracingNoReply": "answers nothing: bookkeeping",
        "traceDiscarded": "answers nothing: bookkeeping",
    }

    METHODS = {"addStackToTracingNoReply": "op_noop",
               "traceDiscarded": "op_noop"}

    def __init__(self, server) -> None:
        super().__init__(server, None, {"deviceDescriptors": []},
                         guid="localUtils")

    def op_noop(self, params: Dict) -> Any:
        return None


class JugglerServer(Server):
    """The whole Playwright protocol, answered in this process."""

    #: What every page observes whether the client asks or not (`BrowserDispatcher._apply_context_options`). A client in this process says what it listens
    #: for; a remote one does not (`remote._SharedServer`).
    pages_always_hear: frozenset = frozenset()

    def object(self, guid: str) -> Dispatcher:
        obj = self._objects.get(guid)
        if obj is None:
            raise ProtocolException("no object %r" % guid)
        return obj

    #: ⛔ DECLARED like every other table, so the inventory that reads this
    #: file can SEE it. `initialize` is the only method the root answers and it
    #: was implemented from the first day, but it lived in an `if` inside
    #: `handle_root` - so the tool that derives coverage from the METHODS
    #: tables reported it as missing, and the count was wrong by one in the
    #: direction that makes you write code twice.
    METHODS = {"initialize": "op_initialize"}

    def stage_upload(self, payload: Dict) -> str:
        """A `setInputFiles` payload written to a file, and that file's path.

        Each payload gets a folder of its own, so the file keeps exactly the
        name the caller gave it - that is the `File.name` the page reads -
        and two payloads with the same name do not overwrite each other. The
        name is reduced to its last component: a payload is content, and its
        name must not choose where on this machine the content is written.

        ⛔ THE FILES LIVE AS LONG AS THE SESSION, not as long as the call. A
        page reads an uploaded file when it SUBMITS it, which can be minutes
        after `set_input_files` returned; removing it at the end of the call
        would leave the input holding a file that no longer exists.
        """
        name = os.path.basename((payload.get("name") or "").replace("\\", "/"))
        if not name:
            raise ProtocolException(
                "a file payload needs a name: the page reads it as File.name")
        path = os.path.join(tempfile.mkdtemp(dir=self.upload_root()), name)
        with open(path, "wb") as out:
            out.write(base64.b64decode(payload.get("buffer") or ""))
        return path

    #: Guards the making of the upload area: two uploads that arrive together on a new session must find ONE folder.
    _upload_lock = threading.Lock()

    def upload_root(self) -> str:
        """The folder this session stages every uploaded file in (a payload, a stream of `createTempFiles`), made on first use and removed with the session.

        ONE AREA, ONE OWNER OF ITS END: `after_reapers` removes it when the session ends. What a context made inside it (the folder of a
        `createTempFiles` call) it removes itself, when it closes (`BrowserContextDispatcher.released`).
        """
        with self._upload_lock:
            root = getattr(self, "_upload_root", None)
            if root is None:
                root = tempfile.mkdtemp(prefix="invisible_upload_")
                self._upload_root = root
                self.after_reapers(lambda: self._remove_upload_root(root))
            return root

    def _remove_upload_root(self, root: str) -> None:
        """The end of the session: the files a client was still copying are closed first (a Windows folder with an open file in it does not go)."""
        with self._lock:
            streams = [o for o in self._objects.values() if isinstance(o, WritableStreamDispatcher)]
        for stream in streams:
            stream.release_file()
        remove_profile(root)

    def handle_root(self, method: str, params: Dict) -> Any:
        name = self.METHODS.get(method)
        if name is None:
            raise ProtocolException(
                "the root only answers %s, not %r"
                % (", ".join(sorted(self.METHODS)), method))
        return getattr(self, name)(params)

    def op_initialize(self, params: Dict) -> Any:
        # ⛔ The order below is the recorded one: BrowserType, then LocalUtils,
        # then Playwright naming both. Announcing Playwright first would name
        # two guids the client has never seen.
        browser_type = BrowserTypeDispatcher(self)
        utils = LocalUtilsDispatcher(self)
        playwright = PlaywrightDispatcher(
            self, None, {"firefox": browser_type.channel,
                         "utils": utils.channel},
            guid="Playwright")
        return {"playwright": playwright.channel}









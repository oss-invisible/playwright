"""Session logic shared by the sync and async entry points.

WHY THIS FILE EXISTS. There are two `InvisiblePlaywright` classes, and the only
thing keeping them equal was somebody remembering. Measured 2026-07-27: 203 of
252 normalised lines of `async_api.py` also appear in `launcher.py` - 80.6% -
and `__init__`, `_teardown`, `_build_env` and `_default_context_kwargs` are 100%
identical once the word `await` is deleted. So the duplication is not the price
of async; async was the excuse for it.

That is a defect GENERATOR, and it has already produced three:

  * the 0.4.0 process-leak fix reached the sync class only, and shipped to the
    other half of the users under a release note saying it was fixed;
  * `INVPW_TRUE_HEADLESS`, a documented env var, worked on the async API alone (it is retired now: see below);
  * `_build_prefs` was a method on one side and twenty inline lines on the other.

Anything here must stay free of Playwright imports: it is the part that has
nothing to do with which API a caller picked. What legitimately differs between
the two classes is `await`, and nothing else belongs in this file.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import time
from ._cursor import (ENGINE_PYTHON,
                      enable_for as _enable_cursor_engine,
                      max_seconds_for as _cursor_max_seconds)
from ._engine import resolve_executable
from ._juggler.perimeter import HIDDEN_WINDOW_ENV
from ._juggler.server import (COMPOSED_PREF, DECLARED_SCREEN_PREF, GEO_SEED_PREF, MOTION_BUDGET_PREF, POINTER_PREF, SESSION_SEED_PREF, EXIT_PREF,
                              UDP_STUN_PREF, TRACKING_CLIENT, declared_viewport, merged_context_kwargs, EXIT_DEFAULTS)
from typing import Any, Dict, Optional

from invisible_core import Exit, compose_session_prefs, context_geometry, make_virtual_display, windows_version_to_declare
from invisible_core._fpforge import generate_profile
from invisible_core._udp_exit import _written as _user_wrote
from invisible_core.persona_file import PERSONA_PREF, persona_pref, state_for
from invisible_core.launch import (FontManifestMismatch,
                                   build_launch_env,
                                   cached_font_manifest_path,
                                   verify_font_manifest)

__all__ = ["build_prefs", "refuse_retired_true_headless", "TRUE_HEADLESS_ENV",
           "egress_ancora_valido", "apply_session_geo", "geo_of_exit", "follow_exit", "exit_changes", "exit_gaps", "exit_with_udp", "road_to_follow"]

#: The name of a retired variable. This product runs ONE path, the tested one: a real browser window on a hidden display. The
#: variable used to opt into a different rendering path (Firefox `-headless`, no window at all); that path is gone, and a variable
#: that is set and no longer does anything is a setting that does nothing while the caller believes it does something, so it is
#: refused at launch (`refuse_retired_true_headless`), never ignored. Read HERE rather than in one of the two classes: reading it
#: in one of them is exactly how it once came to work on the async API only.
TRUE_HEADLESS_ENV = "INVPW_TRUE_HEADLESS"


def udp_stun_list(servers: Optional[Any]) -> Optional[list]:
    """The `udp_stun_servers=` of a launch, validated by the core ("ip:port" for an IPv4 literal, "[ipv6]:port" for an IPv6 one; a name or a bad port
    raises ValueError naming the parameter) and normalised to "ip:port" or "[ipv6]:port" strings; None for the defaults of the core (DEFAULT_STUN_SERVERS)."""
    if servers is None:
        return None
    from invisible_core._udp_exit import server_text, stun_servers
    return [server_text(server) for server in stun_servers(servers)]


def session_geo(timezone: str, proxy: Optional[Dict[str, str]], locale: Any,
                seed: Optional[int] = None):
    """`invisible_core.prepare_session_geo`, the one network step of composing a
    session (the egress IP). One name, so a hermetic test replaces it alone.
    The seed places the session on the map (the declared position)."""
    from invisible_core import prepare_session_geo
    return prepare_session_geo(timezone, proxy, locale, seed=seed)


def apply_session_geo(session: Any, geo: Any) -> None:
    """Apply a `SessionGeo` (the core's decision on ONE measured exit) to a session: the zone, the language, the exit and the
    position it declares. The one place that copies the fields, for the sync launcher, the async launcher, the served browser
    and `default_session`: four copies of five assignments is how a field gets added to three of them.

    The exit travels as the core's `Exit`, whole (`session._exit`), never as the pieces of it: the declared network
    (`declared_network`), the road the first command tells the engine (`Exit.to_road`, read by the server from `SessionGeo.exit`) and the check of the exit
    during the session (`egress_ancora_valido`) all read it from there. The zone and the position of the launch are kept too (`_launch_timezone`,
    `_launch_geolocation`): `_timezone` and `_geolocation` are what the session declares NOW, and they follow the exit (`follow_exit`).

    The interval between two checks of the exit starts here (`_ultimo_controllo_uscita`): the exit was measured a moment ago, by the call that gave `geo`,
    so the first check of the session is due one `_INTERVALLO_CONTROLLO_USCITA_S` after it (`CommonLaunch._exit_check_is_due`), as the server does for
    a context with a proxy of its own (`ExitFollow` is born checked), and not at the first context or page."""
    session._timezone = geo.timezone
    session._locale = geo.locale
    session._exit = geo.exit
    session._geolocation = geo.geolocation_override()
    # What the launch decided stays beside what the session declares now: the session follows its exit (`follow_exit`), and an exit that
    # is again the exit of the launch gives back the zone and the position of the launch.
    session._launch_timezone = geo.timezone
    session._launch_geolocation = session._geolocation
    # The road the engine has is the launch's (`_road_exit` None): it changes when the exit changes with the same families (`road_to_follow`).
    session._road_exit = None
    session._ultimo_controllo_uscita = time.monotonic()


def default_session(executable: Optional[str] = None,
                    proxy: Optional[Dict[str, str]] = None,
                    seed: Optional[int] = None, pin: Optional[Dict[str, Any]] = None,
                    viewport: Optional[Dict[str, int]] = None, *,
                    tracking_env: Optional[Dict[str, str]] = None) -> "tuple[Dict[str, Any], Dict[str, str]]":
    """The session `InvisiblePlaywright()` composes with the server's defaults (the
    machine `seed`, `pin` and `viewport` name, or a new seed, the launch's proxy, locale "auto", humanize off: the default of `launch_server`, the
    other entry that is a server), as (prefs, the variables of its environment).

    The variables are what `build_env` adds to an environment, composed onto one
    that holds only `tracking_env` (the key of the tracking and its directory, as
    the launch has them; none: the directory of the person): the font manifest, the
    WebRTC declaration, the display backend, the tracking directory and client.
    What `server.session_for_launch` gives a launch that names no session."""
    from .launcher import InvisiblePlaywright
    session = InvisiblePlaywright(seed, pin=pin, viewport=viewport, binary_path=executable, humanize=False, proxy=proxy or None)
    geo = session_geo(session._timezone, session._proxy, session._locale_requested,
                      seed=session.seed)
    apply_session_geo(session, geo)
    prefs = session._build_prefs()
    env = build_env(network_declared=declared_network(session), exit_has_no_ipv4=session._exit.has_no_ipv4,
                    windows_version_declared=windows_version_to_declare(session.seed),
                    profile=session._profile, executable=executable, base_env=dict(tracking_env or {}))
    return prefs, env


def declared_network(session: Any) -> str:
    """The host network this session declares to the engine (the value of
    STEALTHFOX_WEBRTC_NETWORK): drawn from its seed, and following the exit the session measured
    (`session._exit`: IPv6 is declared when the exit has it, with the /64 of the address a site sees) and the road it launches by
    (`session._proxy`, the proxy the launch is made through, None for a direct launch): the core declares no IPv4 only when the exit has
    none AND the UDP of WebRTC leaves from that exit.

    It is composed AFTER the geo step, never before it, and a session with no measured exit has no declaration to make: it
    raises, instead of declaring a Firefox with no IPv6 in silence."""
    from invisible_core import network_to_declare
    if session._exit is None:
        raise RuntimeError(
            "invisible_playwright: the network this session declares follows the exit it leaves from, and the exit has not been "
            "measured yet (the geo step, `apply_session_geo`, comes first)")
    return network_to_declare(session.seed, session._exit, proxy=session._proxy)


def refuse_retired_true_headless(env: Optional[Dict[str, str]] = None) -> None:
    """Raise ValueError when the retired `INVPW_TRUE_HEADLESS` is set to anything but empty.

    Called first by every entry point (sync, async, the server's launch), before the network, a display or a process is
    started, so the refusal costs nothing and leaves nothing behind."""
    if (env if env is not None else os.environ).get(TRUE_HEADLESS_ENV):
        raise ValueError(
            "invisible_playwright: %s is set, but it was retired in this version. This product always runs a real "
            "browser window on a hidden display; there is no other mode to choose. Unset %s."
            % (TRUE_HEADLESS_ENV, TRUE_HEADLESS_ENV))


#: The IANA -> POSIX conversion comes from the core, which is where the table
#: lives. It was duplicated here byte-for-byte - ten entries, including the
def build_env(
    *,
    #: The host network the engine reads (STEALTHFOX_WEBRTC_NETWORK), drawn from
    #: the session seed (`declared_network`); None declares nothing.
    network_declared: Optional[str],
    #: Whether the exit of the session has no IPv4 (`Exit.has_no_ipv4` of `session._exit`, the same exit `network_declared` was drawn
    #: from): the core writes it as STEALTHFOX_EXIT_HAS_NO_IPV4 and removes the variable otherwise. REQUIRED, by name, with no default.
    exit_has_no_ipv4: bool,
    #: The Windows version the session declares to the engine (`windows_version_to_declare(seed)`, ``10.0.<build>.<ubr>``), which
    #: the core writes into the two variables the engine reads it from. REQUIRED, with no default: a road that composes an
    #: environment without it would start an engine that takes the version of the host (the old one) or refuses to start (the new
    #: one on Windows). None declares nothing and takes both variables out; `server.op_launch` hands the core the same value again.
    windows_version_declared: Optional[str],
    profile: Any = None,
    executable: Optional[str] = None,
    base_env: Optional[Dict[str, str]] = None,
    #: What the session's hidden surface wants in the browser's environment
    #: (`make_virtual_display().launch_env()`), or nothing. A value of `None`
    #: names a variable the browser must NOT carry (the Wayland ones an Xvfb
    #: session drops). ⛔ Applied LAST and over a cleared slot: the surface is
    #: a fact of THIS session, and a headed session opened while a hidden one
    #: is still alive in the same process must not inherit the hidden one's
    #: desktop or display through `os.environ`. `INVPW_DESKTOP` is removed
    #: unconditionally first for the same reason.
    display_env: Optional[Dict[str, Optional[str]]] = None,
    #: The name the session gives the tracking, `<package>/<version>`, for a package built on this one (its own `key` command is
    #: then the one the messages name). None is this package.
    tracking_client: Optional[str] = None,
) -> Dict[str, str]:
    """The environment the Firefox subprocess is launched with, minus the token.

    The session token is stamped by the caller, because it is the one part that
    is genuinely per-session; everything here was written twice, identically,
    in `launcher._build_env` and `async_api._build_env`.

    Fonts DO need an env, and only an env will do. The engine builds its font
    list during app startup, inside InitSharedFontListForPlatform, and on this
    path the prefs never reach the profile at all - Playwright sends them over
    the wire and JS applies them once the browser is already running. Measured
    2026-08-08: the pref of the same name always read empty there, so the
    engine's packaged copy won and the manifest this package declares was
    inert. An environment variable is set at process creation and inherited by
    every content process.

    `profile=None` sets nothing, which leaves the engine on its own copy - the
    floor that keeps a browser launched without this package rendering.

    What is composed here is only what needs the EXECUTABLE: the manifest is
    verified against the engine's own fonts before its path is handed over.
    The environment itself is composed by the core's `build_launch_env`, the
    one place that knows the WebRTC declaration, the manifest variable and
    the hidden surface's `launch_env()`; until 0.25.2 this function was a twin
    of that body, and the hidden-surface half of the contract lived only here.
    """
    manifest_path = None
    manifest = getattr(getattr(profile, "font", None), "manifest", "")
    if manifest:
        # Refuse rather than hand the engine metrics for faces it does not
        # carry. That failure is not an error at runtime - it is a page laid
        # out a few pixels wrong, which nothing observes. A browser that will
        # not start is at least loud, and the engine still has its own copy to
        # fall back to if this variable is simply absent.
        if executable:
            missing = verify_font_manifest(manifest, executable)
            # `None` means the engine has no fonts/ beside it, so there was
            # nothing to check against - not that the check passed. Proceeding
            # is right anyway: an engine with no bundled fonts cannot be made
            # worse by a manifest naming files it does not have either way, and
            # refusing would reject every layout that is not ours.
            if missing:
                raise FontManifestMismatch(
                    f"the font manifest this package declares names "
                    f"{len(missing)} face file(s) the engine does not carry "
                    f"(e.g. {missing[:3]}). Engine: {executable}. The metrics "
                    f"would describe fonts that are not there.")
        manifest_path = cached_font_manifest_path(manifest)
    environment = build_launch_env({}, network_declared=network_declared,
                                   windows_version_declared=windows_version_declared,
                                   exit_has_no_ipv4=exit_has_no_ipv4, tracking_client=tracking_client or TRACKING_CLIENT,
                                   manifest_path=manifest_path, base_env=base_env,
                                   display_env=display_env)
    # For the server, which takes it out again: the window of this session is on a display nobody sees (`perimeter.HIDDEN_WINDOW_ENV`).
    environment.pop(HIDDEN_WINDOW_ENV, None)
    if display_env is not None:
        environment[HIDDEN_WINDOW_ENV] = "1"
    return environment


def profile_for_launch(seed: int, pin: Optional[Dict[str, Any]], viewport: Optional[Dict[str, Any]]) -> Any:
    """⛔ THE ONE PLACE A LAUNCH'S VIEWPORT REACHES THE CORE: the profile of the session, drawn for the viewport the caller gave at launch.

    The viewport chooses the screen: the core draws the screen of the seed among the ones that hold it (and refuses a pin of the screen that
    cannot), so a session launched with `viewport=` has a screen whose usable area holds it, and the contexts that ask for the same size
    are never refused (`BrowserDispatcher.viewport_outside_the_screen`). With no viewport it is the draw of the seed, as before.

    ⛔ WHAT IT CALLS: the core's `generate_profile(seed, pin=None, viewport=None)`, where `viewport` is `{"width": int, "height": int}` in CSS
    pixels, the size the page will read as `innerWidth` and `innerHeight`. The core raises `ValueError` for a viewport no screen of Windows
    can hold, or one the pin of the screen cannot hold, and the launch passes that on. This function is the only caller, so the day the core
    names it another way it changes here and nowhere else."""
    if viewport is None:
        return generate_profile(seed, pin=pin)
    return generate_profile(seed, pin=pin, viewport={"width": int(viewport["width"]), "height": int(viewport["height"])})


def launch_viewport(viewport: Optional[Dict[str, Any]]) -> Optional[Dict[str, int]]:
    """The `viewport=` of a launch, validated: None, or `{"width", "height"}` of positive integers (CSS pixels). Anything else is a
    `ValueError` at construction, never a session drawn for a size nobody meant."""
    if viewport is None:
        return None
    try:
        width, height = viewport["width"], viewport["height"]
    except (TypeError, KeyError):
        raise ValueError("viewport must be a dict with 'width' and 'height' (CSS pixels), got %r" % (viewport,)) from None
    if (isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int)
            or width <= 0 or height <= 0):
        raise ValueError("viewport width and height must be positive integers (CSS pixels), got %r" % (viewport,))
    return {"width": width, "height": height}


def declared_screen_wire(profile: Any, viewport: Optional[Dict[str, int]] = None) -> str:
    """The screen the session declares, as the JSON the server reads (`DECLARED_SCREEN_PREF`): the screen in CSS pixels and in device
    pixels, its scale, and the usable area of the maximized window, all from the core's one derivation (`context_geometry` and the
    profile's screen), none computed here. `viewport` is the size the launch was given (`launch_viewport`), when it was given one: it
    is the viewport of the session's pages, and the size the server falls back on (`BrowserDispatcher.declared_viewport`)."""
    geometry = context_geometry(profile)
    wire = {
        "screen": geometry["screen"],
        "device": {"width": profile.screen.device_width, "height": profile.screen.device_height},
        "scale": profile.screen.dpr,
        "area": geometry["viewport"],
    }
    if viewport is not None:
        wire["viewport"] = dict(viewport)
    return json.dumps(wire)


def build_prefs(
    *,
    profile: Any,
    locale: Any,
    timezone: Optional[str],
    extra_prefs: Optional[Dict[str, Any]],
    virtual_display: bool,
    cursor_engine: str,
    humanize: Any,
    show_cursor: Optional[bool] = None,
    session_seed: Optional[int] = None,
    udp_stun_servers: Optional[Any] = None,
    exit: Optional[Exit] = None,
    preload_newtab: Optional[bool] = None,
    pin: Optional[Dict[str, Any]] = None,
    geolocation: Optional[Dict[str, float]] = None,
    viewport: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Fingerprint prefs plus the humanize toggle, which is always set explicitly.

    Takes values rather than a session object so it stays callable from a test
    without constructing either class - and so that adding a field to one class
    cannot silently change what the other one builds.
    """
    # The core composes it. This was the third of
    # three places that stacked layers on top of translate_profile_to_prefs in
    # its own order, and nothing compared the results: the one in
    # get_default_stealth_prefs never called configure_proxy at all, so a caller
    # driving Playwright themselves with a SOCKS endpoint got no network.proxy.*
    # pref and went out on the host's own address.
    #
    # What stays here is this path's DELIVERY and its two decisions:
    #
    #   humanize   Always false: the wrapper draws the path, and a true value
    #              would make the browser expand every waypoint we send into a
    #              path of its own.
    #   show_cursor  Passed through UNTRANSLATED, and that is the difference
    #              from the line above: `humanize` needs a decision here
    #              because two engines compete for it, while the visible dot
    #              has exactly one meaning and the core owns it. Anything this
    #              function computed about it would be a second place that
    #              knows, which is the defect the paragraph above is about.
    #
    # The namespace MUST be stealthfox.* - that is what the binary's Juggler
    # reads. An earlier `invisible_playwright.*` spelling was a dead no-op, so
    # humanize never fired and every click teleported the cursor.
    prefs = compose_session_prefs(
        profile,
        locale=locale,
        timezone=timezone,
        extra_prefs=extra_prefs,
        # The REAL value, not a guess: B172, 2026-08-24. The caller passes
        # whether `make_virtual_display()` actually created something - an
        # Xvfb on Linux, a Win32 desktop on Windows - and the sandbox
        # workarounds meant for that desktop apply only then. Nothing here
        # reads the platform: the fact travels, not a prediction of it.
        virtual_display=virtual_display,
        humanize=False,
        show_cursor=show_cursor,
        # None (the caller did not say) writes nothing in the core; False / True are declarations.
        preload_newtab=preload_newtab,
    ).prefs
    # ⛔ THE TYPING SEED RIDES IN THE PREFS AND NEVER REACHES THE PROFILE.
    #
    # The engine client has no seed of its own - it is constructed by a
    # transport that knows nothing about a session - and this dict is the one
    # thing the launcher composes in full that already arrives there. The
    # server pops the key in `op_launch` before writing `user.js`, so no
    # session identifier is written to disk; the alternatives were a module
    # global (wrong the moment a process holds two sessions) and a walk through
    # four private attributes of the vendored client.
    #
    # It follows `humanize`, like the cursor: a caller who turned human motion
    # off asked for a machine, and giving them a hand on the keyboard anyway
    # would be a second answer to a question they already answered.
    # ⛔ AND THE MOTION BUDGET RIDES WITH IT, under exactly the same condition:
    # it caps the walk the server draws before every pointer action
    # (`_juggler/pointer.py`) and the travel of a drag, which happens with the
    # button already down and whose far end is only resolved after the press.
    # Both are generated inside the server, so the caller's `humanize=<n>` caps
    # every click and every drag, whichever client sent them.
    #
    # The condition is shared and not merely similar: the server draws a path
    # only when it has the seed, so a budget without one would cap a movement
    # nobody is making.
    #
    # ⛔ AND WHO DRAWS THE WALK TRAVELS TOO (`POINTER_PREF`): with the seed
    # alone the server could not tell the Python generator from
    # `INVPW_CURSOR_ENGINE=off`, and would draw a walk nobody asked for.
    #
    # Milliseconds, and an int: Gecko has no float pref type, and `1.0` written
    # as a number arrives with the right value and the wrong type - the defect
    # `ui.textScaleFactor` had.
    # The persona's keyboards are in the prefs already: the core declares them
    # with the language and country (invisible_core.prefs._apply_locale).
    prefs[COMPOSED_PREF] = True
    # ⛔ THE STUN SERVERS OF THE UDP-EXIT MEASUREMENT ride here for the server only (`UDP_STUN_PREF`): `op_launch`
    # takes the key out before the profile is written, as it does the seed. Not written when the launch named none.
    if udp_stun_servers:
        prefs[UDP_STUN_PREF] = ",".join(udp_stun_servers)
    # ⛔ AND THE EXIT OF THE LAUNCH (`SessionGeo.exit`) rides with it, whole, as the JSON of `Exit.to_wire()` (`EXIT_PREF`): the ONE place
    # that writes it (the server reads it in `session_exit`, and derives from it the verdict of the proxy of the launch and what its
    # browser keeps for a context given the same proxy). `op_launch` takes the key out as it does the list. Not written when nothing
    # was measured.
    prefs.pop(EXIT_PREF, None)            # never what a caller wrote among its own prefs: only the measurement
    if exit is not None:
        prefs[EXIT_PREF] = json.dumps(exit.to_wire())
    # ⛔ AND THE SEED THE POSITION IS DRAWN FROM (`GEO_SEED_PREF`), humanising or not: the position of a context behind a proxy of its own
    # is drawn from the exit of that proxy by this same seed, as the launch drew its own.
    prefs.pop(GEO_SEED_PREF, None)
    if session_seed is not None:
        prefs[GEO_SEED_PREF] = int(session_seed)
    # ⛔ AND WHAT THE PERSONA FILE CANNOT READ FROM THE PREFS (`PERSONA_PREF`): the seed, the pin and the position the session declares. The server
    # writes `persona.json` into the profile it makes, from these and from the prefs, and takes the key out before `user.js`. Never what a
    # caller wrote among its own prefs.
    prefs.pop(PERSONA_PREF, None)
    if session_seed is not None:
        prefs[PERSONA_PREF] = persona_pref(session_seed, pin, geolocation, viewport)
    # ⛔ AND THE SCREEN THE SESSION DECLARES (`DECLARED_SCREEN_PREF`), always: the server holds a viewport asked for after the launch to the
    # usable area of this screen, and takes the area as the size of a page that has none of its own. Taken out in `op_launch`, as the keys above.
    prefs.pop(DECLARED_SCREEN_PREF, None)
    prefs[DECLARED_SCREEN_PREF] = declared_screen_wire(profile, viewport)
    if session_seed is not None and humanize:
        prefs[SESSION_SEED_PREF] = int(session_seed)
        prefs[POINTER_PREF] = cursor_engine == ENGINE_PYTHON
        prefs[MOTION_BUDGET_PREF] = int(round(
            _cursor_max_seconds(humanize) * 1000.0))
    return prefs


#: The three outcomes of the check. There are THREE and not two on purpose:
#: see why in the docstring of `egress_ancora_valido`.
USCITA_REGGE = "regge"
USCITA_DERIVATA = "derivata"
USCITA_NON_MISURABILE = "non_misurabile"


def exit_changes(atteso: Exit, attuale: Exit) -> "list[str]":
    """What was MEASURED different between the exit of the launch and the exit measured now, one line per field that changed (empty
    when nothing measured differs): the IPv4 exit, the /64 of the IPv6 exit, the identity of the address a site sees
    (`Exit.seen_identity`, the rule of the core). A difference is two values that are both there and are not the same, or a family
    that the exit did not have at launch and has now. A family that the launch measured and this measurement did not see is not a
    difference: it is a gap (`exit_gaps`)."""
    changes = []
    if attuale.v4 is not None and attuale.v4 != atteso.v4:
        changes.append("the IPv4 exit was %s at launch and is now %s" % (atteso.v4 or "absent", attuale.v4))
    if attuale.prefix6 and attuale.prefix6 != atteso.prefix6:
        changes.append("the IPv6 prefix of the exit was %s at launch and is now %s" % (atteso.prefix6 or "absent", attuale.prefix6))
    if attuale.seen_identity is not None and attuale.seen_identity != atteso.seen_identity:
        changes.append("the address a site sees was %s at launch and is now %s" % (atteso.seen, attuale.seen))
    return changes


def exit_gaps(atteso: Exit, attuale: Exit) -> "list[str]":
    """The families the exit of the launch had and this measurement did not see (empty when it saw all of them): the IPv4 exit and
    the IPv6 prefix. An echo that stays silent once is the network, not a different exit, so a gap is not a drift
    (`egress_ancora_valido` makes it `USCITA_NON_MISURABILE`)."""
    gaps = []
    if atteso.v4 is not None and attuale.v4 is None:
        gaps.append("the IPv4 exit was %s at launch and was not measured now" % atteso.v4)
    if atteso.prefix6 and not attuale.prefix6:
        gaps.append("the IPv6 prefix of the exit was %s at launch and was not measured now" % atteso.prefix6)
    return gaps


def egress_ancora_valido(proxy: Optional[Dict[str, str]],
                         atteso: Optional[Exit],
                         *, timeout: float = 20) -> "tuple[str, Optional[Exit]]":
    """(outcome, the exit measured now), with outcome among the three `USCITA_*`.

    ⛔ THERE ARE THREE OUTCOMES BECAUSE TWO LIE. Until 2026-08-25 this function
    returned `(True, None)` when the probe FAILED, with a comment that argued
    the right half of the thing well - "a failed discovery is not a drift",
    and that is true, a network problem is not turned into an accusation
    against the proxy. But the returned value said `regge` (holds), i.e. it
    **asserted parity on the basis of a measurement that had not taken
    place**.

    It is the same class of defect this project has already paid for twice
    and fixed twice:

    - `fppro_consistency.py` printed CONSISTENCY PASS when `visitor_id` was
      mute in BOTH runs, because two `None`s come out identical. It has had a
      third outcome since 2026-08-15, exit code 2 = NOT INTERPRETABLE.
    - `repair_core` set `verdict = None` under a handler that said "a broken
      probe is not a licence", above a test `verdict is not None` that then
      let the reinstall proceed.

    The caller now distinguishes, and none of the three ends the session (`geo_of_exit`, `follow_exit`): on `USCITA_REGGE` the zone and the
    position are those of the launch; on `USCITA_DERIVATA` they are what the core decides for the exit now, with the function that decided
    the launch's; on `USCITA_NON_MISURABILE` they stay what they were, however many checks in a row, because a probe that fails is the
    network or the proxy and says nothing about where the page leaves from.

    The case with no proxy or no expected value stays `USCITA_REGGE`, and it
    is different from the other two: there is nothing to follow there, no
    measurement was missed.

    WHAT IS COMPARED is the exit as the core measures it (`invisible_core.measure_exit`, the same function as the launch, on the
    same road), field by field against the `Exit` of the launch (`exit_changes`): the IPv4 exit, the /64 of the IPv6 exit
    and the stable identity of the address a site sees. A difference that was measured (`exit_changes`: two values that are there and
    are not the same, or a family the exit gained) is `USCITA_DERIVATA`, and it wins over a family that is missing. A family the
    launch had and this measurement did not see (`exit_gaps`), and a measurement with no `seen`, are `USCITA_NON_MISURABILE`
    whatever the other fields say: an echo that stayed silent is not a different exit.

    AN EXIT THE LAUNCH MEASURED AS ROTATING IS NEVER A DRIFT: when `Exit.stable` of the launch is False (the proxy gave another exit to each
    connection), a different exit now is not `USCITA_DERIVATA`, because that exit was never one exit; the gaps and the missing `seen` still
    make `USCITA_NON_MISURABILE`. With `stable` True or None the comparison is the one above."""

    if not proxy or atteso is None or not atteso.seen:
        return USCITA_REGGE, None
    from invisible_core import measure_exit
    try:
        # NO STUN SERVER, NO UDP EXCHANGE: the check compares addresses (`v4`, `prefix6`, `seen`) and nothing about the relay, which is measured
        # once, at launch. Asking again would open an ASSOCIATE of its own at the proxy of the user every 120 s, and wait up to the end of the schedule.
        # AND ONLY THE PROBES OF THE FORM THE ROAD OF THE LAUNCH USES (`known_forms`): the check never repeats the whole measurement of a birth.
        attuale = measure_exit(proxy, (), timeout=timeout, known_forms=atteso.forms)
    except Exception:
        return USCITA_NON_MISURABILE, None
    if attuale.seen is None:
        return USCITA_NON_MISURABILE, attuale
    if atteso.stable is not False and exit_changes(atteso, attuale):
        return USCITA_DERIVATA, attuale
    return (USCITA_NON_MISURABILE if exit_gaps(atteso, attuale) else USCITA_REGGE), attuale


def decided_geo_of(exit: Exit, zone_request: str, proxy: Any, language: Optional[str], seed: Any
                   ) -> "Optional[tuple[Optional[str], Optional[Dict[str, float]]]]":
    """What the core decides for an exit: its zone and its position (the ``geolocation`` object of a context, None when the exit has no point), or
    None when the core cannot decide the zone (`GeoTimezoneError`, for instance a database that cannot be had), so the caller keeps what it declares now.

    The ONE function that asks `invisible_core._geo.session_geo_of` about an exit that changed and reads the fields of the geo it gives (`timezone`,
    `geolocation_override()`): the session after a check (`geo_of_exit`) and the contexts that follow an exit (`_juggler.exit_follow`) both take the zone
    and the position from here, so no second place copies a field of a geo by hand and the two cannot decide differently for the same exit."""
    from invisible_core import GeoTimezoneError, _geo
    try:
        geo = _geo.session_geo_of(exit, zone_request, proxy, language, seed=seed)
    except GeoTimezoneError:
        return None
    return geo.timezone, geo.geolocation_override()


def geo_of_exit(session: Any, outcome: str, current: Optional[Exit]) -> "tuple[Optional[str], Optional[Dict[str, float]]]":
    """The zone and the position (the ``geolocation`` object of a context, None when the exit has no point) the session declares for the exit it
    is at, given the outcome of the check (`egress_ancora_valido`) and the exit measured now (`current`).

    * `USCITA_REGGE`: the exit is the one of the launch, so the zone and the position of the launch (`_launch_timezone`, `_launch_geolocation`).
    * `USCITA_DERIVATA`: what the core decides for the exit now. It is the SAME function that decided the launch's (`invisible_core._geo.session_geo_of`),
      given what the caller asked for at launch (`_timezone_requested`: a zone written at launch comes back unchanged, "auto" is decided again), the proxy, the
      primary tag of the language the session decided and the seed: no second formula here. When the core cannot decide the zone (`GeoTimezoneError`,
      for instance a database that cannot be had) nothing is known about the new place, so the target is what the session declares now.
    * `USCITA_NON_MISURABILE`: nothing was measured, so what the session declares now.

    The language is not here on purpose: it is decided once, at launch, and a page that sees a user change language in the middle of a visit sees
    what no user does."""
    if outcome == USCITA_REGGE:
        return session._launch_timezone, session._launch_geolocation
    if outcome == USCITA_DERIVATA and current is not None:
        decided = decided_geo_of(current, session._timezone_requested or "auto", session._proxy, session._locale.primary, session.seed)
        if decided is None:
            return session._timezone, session._geolocation
        return decided
    return session._timezone, session._geolocation


def follow_exit(session: Any, outcome: str, current: Optional[Exit]) -> Dict[str, Any]:
    """Make the session declare what `geo_of_exit` gives for the exit it is at, and return what changed, as the fields of the command the contexts
    are told with: ``timezoneId`` when the zone changed, ``geolocation`` when the position changed (empty when nothing did).

    A new position that is None (the exit has no point) leaves the current one and changes nothing: no command. The declared network (`declared_network`,
    `_exit`) is not touched: the families of the launch stay the engine's. The ROAD (the /64 that WebRTC declares and the UDP of the exit) follows too,
    but it is not a field of a context: `road_to_follow` says when it moves and `CommonLaunch._road_to_follow` carries it."""
    timezone, geolocation = geo_of_exit(session, outcome, current)
    changes: Dict[str, Any] = {}
    if timezone and timezone != session._timezone:
        session._timezone = timezone
        changes["timezoneId"] = timezone
    if geolocation is not None and geolocation != session._geolocation:
        session._geolocation = dict(geolocation)
        changes["geolocation"] = dict(geolocation)
    return changes


def exit_target(session: Any, outcome: str, current: Optional[Exit]) -> Dict[str, Any]:
    """The TARGET a session with a persona file tells the server after a check of the exit: the zone and the position the session declares for the exit it
    is at (`geo_of_exit`), whole, as the fields of ``setSessionGeo`` (``timezoneId``, ``geolocation``; a field the core cannot decide is not in it).

    The server holds the values (`LiveState`) and computes what moved from them (`BrowserDispatcher.op_set_session_geo`), so a command that failed is repeated by the next
    check with the same target. The copy of the session (`_timezone`, `_geolocation`) is only the entry of the next measurement (`geo_of_exit` reads it when the
    exit cannot be measured): it is taken to the target here, as `follow_exit` does."""
    timezone, geolocation = geo_of_exit(session, outcome, current)
    target: Dict[str, Any] = {}
    if timezone:
        session._timezone = timezone
        target["timezoneId"] = timezone
    if geolocation is not None:
        session._geolocation = dict(geolocation)
        target["geolocation"] = dict(geolocation)
    return target


def exit_with_udp(proxy: Dict[str, Any], current: Exit, udp_stun_servers: Optional[Any]) -> Exit:
    """`current` (the exit the check measured, with no UDP exchange asked: `measure_exit(proxy, ())`) with the UDP of THAT exit measured now, by the core.

    The exchange is the core's own (`invisible_core._udp_exit.start_measurement`, then `exit_is` with the addresses of `current`, then `probe`), through
    `proxy`, from `udp_stun_servers` (the session's list, None for the core's defaults). It ends by itself, at the end of nICEr's schedule: no deadline of
    ours. A proxy with no relay (HTTP, HTTPS, SOCKS4: `start_measurement` gives None) is asked nothing: `current` with `udp=None`, with no network at all.
    Raises whatever the exchange raises: the caller (`road_to_follow`) leaves the road as it was."""
    from invisible_core import _udp_exit
    pending = _udp_exit.start_measurement(proxy, udp_stun_servers)
    if pending is None:
        return dataclasses.replace(current, udp=None)
    pending.exit_is(current.v4, current.v6)
    return dataclasses.replace(current, udp=pending.probe())


def _road_of(proxy: Dict[str, Any], exit: Exit) -> Dict[str, Any]:
    """The `road` the proxy commands carry for `exit` behind `proxy`: the core's, the one `launch_proxy_command` and `context_proxy_command` put in the command."""
    from invisible_core._udp_exit import launch_proxy_command
    return launch_proxy_command(proxy, exit=exit)[1]["road"]


def road_to_follow(proxy: Optional[Dict[str, Any]], birth: Optional[Exit], declared: Optional[Exit], outcome: str, current: Optional[Exit],
                   udp_stun_servers: Optional[Any]) -> Optional[Exit]:
    """The exit whose road the engine is to be told after a check, or None when there is nothing to send. The ONE rule of the three roads (the session
    of the launch, the served browser, the contexts given a proxy of their own), so they cannot drift (decision wrapper-08, 19/12).

    `birth` is the exit the road was born with (the launch's, or the endpoint's of a context with a proxy of its own); `declared` is the exit whose road the engine
    has NOW (`birth` until a road was sent); `outcome` and `current` are what `egress_ancora_valido` gave.

    * `USCITA_REGGE`: the road of `birth`, when the engine has another. No measurement: its UDP was measured when it was born.
    * `USCITA_DERIVATA` with the families of `birth`: the road of `current` with ITS UDP measured now (`exit_with_udp`), unless `current` has the addresses
      (`v4`, `v6`, `seen`) of the exit the road already declares: that one is measured. One UDP ASSOCIATE more at the proxy per change of exit, accepted.
    * `USCITA_DERIVATA` with other families: None. The engine reads the families of the launch once, from its environment, and the declared network is
      drawn from them: a known limit of this version (a changed family set keeps the road and the network of the launch; the zone and the position follow).
    * `USCITA_NON_MISURABILE`: None.

    It is sent only when the road changes: `to_road` of the new exit is not the one the engine has. A measurement that fails (any exception: it is the
    network or the proxy, which say nothing of where the page leaves from) gives None, as `egress_ancora_valido` gives `USCITA_NON_MISURABILE` for one: the
    road stays as it was, and nothing is refused."""
    if not proxy or birth is None:
        return None
    declared = birth if declared is None else declared
    if outcome == USCITA_REGGE:
        target = birth
    elif outcome == USCITA_DERIVATA and current is not None:
        if current.families != birth.families:
            return None
        if (current.v4, current.v6, current.seen) == (declared.v4, declared.v6, declared.seen):
            return None
        try:
            target = exit_with_udp(proxy, current, udp_stun_servers)
        except Exception:                               # noqa: BLE001 - the same schema as `egress_ancora_valido`: a failed probe leaves what the session declares
            return None
    else:
        return None
    try:
        return None if _road_of(proxy, target) == _road_of(proxy, declared) else target
    except ValueError:                                  # a proxy the core cannot read has no road to send (the launch refused it already)
        return None


class CommonLaunch:
    """The six methods both entry points had, written once.

    ⛔ THE DUPLICATION THIS CLOSES IS THE ONE THIS FILE WAS CREATED FOR, and it
    survived the file's own creation. `_session` was written on 2026-07-27 to
    hold what the sync and async classes share, and it did extract the
    functions - `build_env`, `build_prefs`. What it
    left behind were the METHODS that call them: six of them, in both classes,
    with bodies that are identical byte for byte once the docstrings are
    removed. 222 lines saying the same thing twice.

    The measurement that says it is the same thing: the two classes use the
    SAME FOURTEEN attributes of `self` across those six methods, and the ASTs
    of the bodies compare equal. What made them look different - similarity
    ratios between 32% and 69% - was entirely comments worded differently.

    ⛔ AND THE COST OF THE SPLIT IS NOT HYPOTHETICAL. The three defects listed
    at the top of this file all have the same shape: a documented knob that
    worked or not depending on which entry point the caller had picked.

    ⛔ WHAT THIS CLASS EXPECTS, said out loud because a mixin's contract is
    otherwise invisible: both subclasses set `seed`, `_binary_path`,
    `_cursor_engine`, `_extra_prefs`, `_headless`, `_humanize`,
    `_locale` (the core's SessionLocale, None until
    `__enter__` decides it), `_profile`, `_session_token`, `_show_cursor`,
    `_timezone`, `_timezone_requested` (the ``timezone=`` of the caller), `_session_geo_contexts` (the live contexts that took the zone or the position of the session, `_take_session_geo`) and `_virtual_display` in their own
    `__init__`; `_exit` (the core's `Exit`, None until `__enter__` measures it) and `_geolocation` (the position the session declares, the
    ``geolocation`` object of a context, None until `__enter__` decides it
    and when the exit has no point) is the class default below. They already did, identically, which is why this works at all.
    """

    #: The position this session declares to the engine
    #: (``SessionGeo.geolocation_override()``: latitude, longitude, accuracy),
    #: or None. Set by `__enter__` from the egress, like `_timezone`.
    _geolocation: Optional[Dict[str, float]] = None

    #: The ``pin=`` of the launch (the persona file records it); both subclasses set it in `__init__`.
    _pin: Optional[Dict[str, Any]] = None

    #: Where this session measures a SOCKS5 proxy's UDP exit from: the ``udp_stun_servers=`` of the launch, as
    #: "ip:port" or "[ipv6]:port" strings (validated by the core), or None for the defaults of the core (DEFAULT_STUN_SERVERS). Kept on the session so the
    #: launch geo step and the browser's later context proxies use the same list.
    _udp_stun_servers: Optional[list] = None

    #: The exit of the session as the core measured it ONCE at launch (`SessionGeo.exit`, an `invisible_core.Exit`: the address a
    #: site sees, the IPv4 and IPv6 exits, what the UDP relay of a SOCKS5 proxy carried), or None before the geo step. Set by
    #: `apply_session_geo`, and every fact the session derives from the exit reads it here: the declared network
    #: (`declared_network`, which has no answer without it), the exit that travels to the server in the prefs
    #: (`EXIT_PREF`, the whole `_exit`), from which the server builds the road of the first command and the check that the exit holds (`egress_ancora_valido`).
    _exit: Optional[Exit] = None

    #: The zone and the position the launch decided (`apply_session_geo`), which `_timezone` and `_geolocation` follow away from and back to
    #: when the exit changes and comes back (`geo_of_exit`); and the ``timezone=`` the caller wrote at launch ("" or "auto" when it asked for the zone
    #: of the exit), which the core is given again to decide the zone of the exit now. Set by `__init__` (`_timezone_requested`) and by `apply_session_geo`.
    _launch_timezone: Optional[str] = None
    _launch_geolocation: Optional[Dict[str, float]] = None
    _timezone_requested: str = ""

    #: The exit whose road the engine has now (`road_to_follow` sends one when the exit changes with the same families, and the launch's when it comes back): None means
    #: the launch's, which is where `apply_session_geo` leaves it. Set only once the command went. `_exit` itself never changes: `egress_ancora_valido` compares with it.
    _road_exit: Optional[Exit] = None
    #: Who the road is sent through: the browser of the launch, or the persistent context when the launch has no browser object (`_patch_new_context_defaults`,
    #: `_follow_exit_in_persistent_context`). None before either was made: nothing is sent, and nothing is measured for it.
    _road_owner: Any = None

    def _take_session_geo(self, context: Any, merged: Dict[str, Any], written: Dict[str, Any]) -> None:
        """Keep `context` in the list of the contexts that took the zone or the position of the session, and which of the two, until it closes.

        `merged` are the options the context was made with, `written` the ones the caller wrote: it took the zone when it has a ``timezone_id`` the caller
        did not write, and the position when it has a ``geolocation`` the caller did not write. A context with a proxy of its own has neither (the
        session does not merge them into it, `context_defaults_for`), and a context with both written is not kept: nothing of the session follows into it."""
        took = frozenset(field for field, option in (("timezoneId", "timezone_id"), ("geolocation", "geolocation"))
                         if merged.get(option) is not None and option not in written)
        if not took:
            return
        entry = (context, took)
        self._session_geo_contexts.append(entry)

        def forget(*_: Any) -> None:
            if entry in self._session_geo_contexts:
                self._session_geo_contexts.remove(entry)

        context.on("close", forget)

    def _exit_check_is_due(self) -> bool:
        """Whether the exit of the session is to be measured again now, and if so the interval starts: there is a proxy and an exit seen at launch, and
        `_INTERVALLO_CONTROLLO_USCITA_S` has gone by since the last check (the first one is due that long after the measure of the launch, `apply_session_geo`). The ONE rule of the sync launcher, the async
        one and the served browser (`RemoteEndpoint._follow_exit`), so the three ask the proxy no more often than each other."""
        if not self._proxy or self._exit is None or not self._exit.seen:
            return False
        now = time.monotonic()
        if now - self._ultimo_controllo_uscita < self._INTERVALLO_CONTROLLO_USCITA_S:
            return False
        self._ultimo_controllo_uscita = now
        return True

    def _road_to_follow(self, outcome: str, current: Optional[Exit]) -> Optional[Exit]:
        """The exit whose road the engine is to be told after this check (`road_to_follow`, given the road it has now: `_road_exit`, else the launch's), or None.
        Measures the UDP of a new exit, on the network: the async class runs it off the loop. None too when there is nobody to send it through."""
        if self._road_owner is None:
            return None
        return road_to_follow(self._proxy, self._exit, self._road_exit, outcome, current, self._udp_stun_servers)

    @staticmethod
    def _road_params(road: Exit) -> Dict[str, Any]:
        """The params of ``setSessionRoad``: ``{"exit": <the JSON string of Exit.to_wire()>}``, the exit whose road the server tells the engine, whole. It carries no proxy: the
        server holds the launch's.

        A STRING, not the dict: the channel takes every ``None`` out of the params, nested dicts included (`_pw/_impl/_connection.py:_filter_none`), and a wire form with a
        field left out is not the exit (`Exit.from_wire` refuses ``udp`` with no ``v4``/``v6``): a string cannot be filtered. The same form `EXIT_PREF` has."""
        return {"exit": json.dumps(road.to_wire())}

    def _session_geo_commands(self, changes: Dict[str, Any]) -> "list[tuple[Any, Dict[str, Any]]]":
        """(context, the fields of ``setSessionGeo``) for every live context that took what `changes` says moved; a context that took neither field moved is left out."""
        commands = []
        for context, took in list(self._session_geo_contexts):
            fields = {field: value for field, value in changes.items() if field in took}
            if fields:
                commands.append((context, fields))
        return commands

    def _resolve_headless(self) -> bool:
        """Translate the user's ``headless`` flag.

        When ``True``, Firefox stays in headed mode (real rendering pipeline →
        coherent fingerprint) and the window is hidden by drawing on a screen
        nobody looks at: on Linux a fresh Xvfb spawned here; on Windows a
        fresh Win32 desktop the spawner creates the browser on
        (``STARTUPINFO.lpDesktop``, read from ``INVPW_DESKTOP``). The engine
        is stock on this surface: no pref hides anything.

        ``self._virtual_display`` is the fact ``_build_prefs`` reads to decide
        whether the desktop workarounds apply (B172).
        """
        pw_headless, vd = self._plan_headless()
        if vd is not None:
            vd.start()
            self._virtual_display = vd
        return pw_headless

    def _plan_headless(self) -> "tuple[bool, Any]":
        """THE decision, made once for both APIs: ``(pw_headless, display)``.

        ``pw_headless`` is what Playwright is told; ``display`` is the hidden
        surface the caller must START (and then record in
        ``self._virtual_display``, which `_build_prefs` reads), or None when
        none is wanted: headless off, or a platform
        with no display to make. The two callers only decide WHERE the start
        runs - inline in the sync client, in a worker in the async one - so
        the decision cannot drift between them (B172 was one such drift).
        """
        if not self._headless:
            return False, None
        return False, make_virtual_display()

    async def _resolve_headless_async(self) -> bool:
        """`_resolve_headless` for the async API: the display starts in a worker.

        Starting the surface is a blocking call - on Linux it spawns an Xvfb
        and waits for it to report ready (~75 ms measured, seconds on a loaded
        host) - and `__aenter__` made it on the user's loop, so every other
        browser of the process stood still for that long, `headless=True`
        or not. The surface is the same and is still created before the prefs
        are composed; only the thread changes. The sync API keeps the direct
        call: nothing else runs on its thread.
        """
        pw_headless, vd = self._plan_headless()
        if vd is None:
            return pw_headless
        started = asyncio.ensure_future(asyncio.to_thread(vd.start))
        try:
            await asyncio.shield(started)
        except asyncio.CancelledError:
            # The worker cannot be interrupted and may yet create the surface
            # for a launch nobody is waiting for: release it when it ends.
            loop = asyncio.get_running_loop()

            def release(done: "asyncio.Future") -> None:
                if not done.cancelled() and done.exception() is None:
                    loop.run_in_executor(None, vd.stop)

            started.add_done_callback(release)
            raise
        self._virtual_display = vd
        return pw_headless

    def _take_display(self) -> Any:
        """THE release, made once for both APIs: the hidden surface this session started, taken out of it (None when there is none).

        The counterpart of `_plan_headless`: the two teardowns only decide WHERE the stop runs - inline in the sync client, off the
        loop in the async one. Stopping waits for the Xvfb to exit (`Popen.wait`, a loop of sleeps on POSIX), and on the user's loop
        that wait held every other browser of the process (e2e Linux, run 43701692047)."""
        display, self._virtual_display = self._virtual_display, None
        return display

    def _default_context_kwargs(self) -> Dict[str, Any]:
        # The screen and viewport in CSS pixels, derived once in the core:
        # the profile's screen is the PANEL, and until wrapper 0.28.0 the
        # panel's device pixels went out here as CSS (screen.width 1920 at
        # DPR 1.25).
        geometry = context_geometry(self._profile)
        kwargs: Dict[str, Any] = {
            **geometry,
            # ⛔ THE VIEWPORT IS MARKED AS THE CORE'S, not the user's: a viewport the user passes to `new_context` / `new_page` replaces
            # this one whole, mark included, so what reaches the server without the mark is a choice. A popup that names no size is
            # pinned to a chosen viewport as in Playwright and left to its own window under this one (`declared_viewport`).
            "viewport": (dict(self._viewport) if self._viewport is not None
                         # ⛔ THE VIEWPORT THE LAUNCH WAS GIVEN IS THE USER'S CHOICE, so it carries no mark: the pages of the session are pinned to
                         # it as in Playwright, and the screen of the seed was drawn to hold it (`profile_for_launch`).
                         else declared_viewport(geometry["viewport"])),
            # ⛔ device_scale_factor and color_scheme are NO LONGER passed.
            # They were a second source for two facts invisible_core already
            # declares (layout.css.devPixelsPerPx and, since 2026-08-24,
            # layout.css.prefers-color-scheme.content-override), and this one
            # won: measured, setting the pref to a different value the
            # browser did not move. Now there is only one path.
        }
        # Pass timezone via Playwright's per-realm override (docShell.overrideTimezone
        # → JS::SetRealmTimezoneOverride). The juggler.timezone.override pref path
        # uses JS::SetTimeZoneOverride globally, which is broken on Windows ICU for
        # no-DST IANA names (America/Phoenix, Pacific/Honolulu, ...) - those silently
        # fall back to the host system TZ. The per-realm path works for every zone.
        if self._timezone:
            kwargs["timezone_id"] = self._timezone
        # Playwright's option is ONE tag, so the context gets the decision's
        # primary: what navigator.language reports for the launch prefs. The
        # server turns it back into the same list (SessionLocale.of), so
        # the default context declares exactly what the profile declared.
        # None before __enter__ has decided.
        if self._locale is not None:
            kwargs["locale"] = self._locale.primary
        # The position the core declares for this machine. It travels as the
        # standard `geolocation` context option, so the engine gets
        # `Browser.setGeolocationOverride` for EVERY context (the default one
        # and each `new_context`/`new_page`), a caller's own `geolocation=`
        # wins like any other default, and the PERMISSION is not granted here:
        # the page's grant (the caller's `grant_permissions`) is what makes the
        # engine answer. The override belongs to each context (Juggler keys it
        # by `browserContextId`), so a context that closes takes its own with it.
        if self._geolocation is not None:
            kwargs["geolocation"] = dict(self._geolocation)
        return kwargs

    def _persistent_context_kwargs(self) -> Dict[str, Any]:
        """Context-level kwargs of `launch_persistent_context`: the defaults of every other context (`_default_context_kwargs`: viewport, screen and the rest), but the zone,
        the language and the position only when the USER of the launch wrote them (`timezone=`, `locale=`; the launch has no option for a position).

        The client knows at the launch that the session has a persona file: the composition of the prefs always carries `PERSONA_PREF` (`build_prefs`, `session_seed=self.seed`).
        With it the server is the one place that holds the zone, the language and the position of the session, and it gives them to the default context
        (`BrowserDispatcher.op_default_context(session_context=True)`), which follows the exit and the file for each of the three the launch did not write
        (`docs/decisions/wrapper-18`: a field present in the params of a context is its caller's, whatever its value, so the client never writes one of its own initiative). The zone and the
        language the user wrote stay in the params, and the exit does not move them."""
        kwargs = self._default_context_kwargs()
        if not _user_wrote(self._timezone_requested):
            kwargs.pop("timezone_id", None)
        if not _user_wrote(self._locale_requested):
            kwargs.pop("locale", None)
        kwargs.pop("geolocation", None)
        return kwargs

    def _defaults_this_side_gives(self, defaults: Dict[str, Any]) -> Dict[str, Any]:
        """`defaults` (the declared context defaults, taken once) for a context made now. With a persona file the browser's server decides the
        zone, the language and the position of a context (`BrowserDispatcher._given_the_session_s_values`: the ones the session declares at that
        moment, a change of the file included), so they are not given here and a context the caller wrote none for is left to it. Without one
        (no session state) the defaults of the launch stay."""
        if self._live_state() is None:
            return defaults
        return {key: value for key, value in defaults.items() if key not in EXIT_DEFAULTS}

    def _live_state(self) -> Any:
        """The `LiveState` of this session (the values the server declares now, published by the server that watches the persona file under this
        session's token), or None: a session with no persona file, or whose server has not started."""
        return state_for(self._session_token.value)

    def _build_env(self, prefs: Dict[str, Any]) -> Dict[str, str]:
        """Env for the Firefox subprocess, then stamped with this session's token.

        The body is `build_env`, shared with the async class - it was
        written twice, identically, and the WebRTC declaration is a contract with the
        binary, so two landing sites meant two chances to miss a change.

        The token stamp stays here because it is the only genuinely per-session
        part: children inherit the environment, so every process in the tree
        carries it and teardown can find its own tree and only its own.
        """
        vd = self._virtual_display
        return self._session_token.stamp(
            build_env(network_declared=declared_network(self),
                      exit_has_no_ipv4=self._exit.has_no_ipv4,
                      windows_version_declared=windows_version_to_declare(self.seed),
                      profile=self._profile,
                      executable=resolve_executable(self._binary_path),
                      display_env=vd.launch_env() if vd is not None else None,
                      tracking_client=self._tracking_client))

    def _build_prefs(self) -> Dict[str, Any]:
        """Fingerprint prefs plus humanize toggle (always set explicitly).

        The body lives in `build_prefs`, which the async class calls
        too. It used to be twenty lines here and the SAME twenty inlined into
        `async_api.__aenter__` - identical calls in identical order, differing
        only in their comments, which is how the two entry points drift.
        """
        return build_prefs(
            profile=self._profile,
            locale=self._locale,
            timezone=self._timezone,
            extra_prefs=self._extra_prefs,
            virtual_display=self._virtual_display is not None,
            cursor_engine=self._cursor_engine,
            humanize=self._humanize,
            show_cursor=self._show_cursor,
            session_seed=self.seed,
            udp_stun_servers=self._udp_stun_servers,
            exit=self._exit,
            preload_newtab=self._preload_newtab,
            pin=self._pin,
            geolocation=self._geolocation,
            viewport=self._viewport,
        )

    def _arm_cursor_engine(self, owner: Any) -> None:
        """Register this session so its pages move through the Python generator.

        Registered on the browser (or on the persistent context, which is all
        there is in that mode) rather than on each page: pages appear by
        several routes we do not control - ``browser.new_page()`` builds its
        context inside the driver, and a site can open a popup on its own - and
        every one of them can find its way back to this owner. The seed is the
        session seed, so a replayed seed replays the cursor exactly as it
        replays the fingerprint.
        """
        if self._cursor_engine != ENGINE_PYTHON:
            return
        _enable_cursor_engine(
            owner, seed=self.seed, max_seconds=_cursor_max_seconds(self._humanize)
        )

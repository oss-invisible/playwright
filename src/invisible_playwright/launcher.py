"""Sync Playwright launcher for invisible_playwright."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Union

from invisible_playwright._pw._impl._errors import Error, TargetClosedError
from invisible_playwright._pw.sync_api import Browser, BrowserContext, Playwright, sync_playwright

from . import _session
from ._cursor import resolve_cursor_engine
from invisible_core._fpforge import Profile
from invisible_core import SessionLocale, persona_cookies, prepare_session_geo, record_session_seed, resolve_session_seed
from ._engine import assert_wire_version, resolve_executable
from invisible_core import configure_proxy as _configure_proxy_shared
from invisible_core.persona_file import pin_of_profile
from invisible_core.process import SessionToken
from ._juggler._reaped import final_reap


# ⛔ `_NEWTAB_SETTLE = 0.4` AND ITS WRAPPER AROUND `ctx.new_page` USED TO BE
# HERE, REMOVED 2026-08-23 BECAUSE THE CAUSE WAS CLOSED IN THE ENGINE.
#
# They waited 0.4s after every new tab so the first `goto()` would not get
# hijacked by an internal navigation to `about:newtab`. That navigation was
# not the browser's: it was the PREALLOCATED browser of the new tab grabbing
# the page's channel, because `JugglerFrameParent` identified the target by
# comparing `browserId` against a BrowsingContext's `id` - two different
# counters, which collided. The fix lives there (`juggler/
# JugglerFrameParent.sys.mjs`, the rebuttal with the `<browser>` element), and
# `70-known-bugs.md` [B166] carries the numbers.
#
# Keeping the wait here too would have been a second truth about the same
# fact: the delay had nothing to do with the cause and did not cover it -
# measured the same day, with the wait and without the fix `goto` still died
# anyway, 0 times out of 9 successful. With the fix and no wait at all: 10 out
# of 10.


# The window chrome is NOT a wrapper constant either, for the same reason the
# taskbar below stopped being one, and for one more: the 14 was WRONG. Measured
# against stock Firefox 151 on 2026-08-09, a real browser answers
# outerWidth - innerWidth = 0 and outerHeight - innerHeight = 85; we answered 14
# and 91, identically on both platforms, because a value invented once agrees
# with itself forever and no cross-check can see it. The window lives in the
# core: since core 38 as a frame per display scale in device pixels
# (WINDOW_FRAME_BY_DPR), measured on retail Firefox 151 on Windows 11, from
# which the core derives the viewport this package hands to every context.

# The taskbar is NOT a wrapper constant. It was one, at 40, while the core
# declared 48 and the engine's compiled floor was 48 - so the viewport was
# derived from one number and screen.availHeight from another, which is a
# disagreement a page can read off two properties of the same window. It is a
# field of the profile now (ScreenProfile.taskbar_px), pinnable like any other,
# and the use sites below read it from there. This name survives only because
# async_api imports it, and it resolves to the same declaration.

class InvisiblePlaywright(_session.CommonLaunch):
    """Context manager launching a patched Firefox with a deterministic profile.

    Usage:

        from invisible_playwright import InvisiblePlaywright

        # random seed (different fingerprint each call)
        with InvisiblePlaywright() as browser:
            page = browser.new_page()
            page.goto("https://example.com")

        # explicit seed → same profile every time
        with InvisiblePlaywright(seed=42) as browser:
            ...

        # human-like cursor motion, on by default: the ordinary Playwright
        # pointer calls move the cursor along a path drawn from `seed`
        with InvisiblePlaywright(humanize=True) as browser:
            page = browser.new_page()
            page.click("#submit")   # the pointer travels there, it does not jump

    Optional ``pin`` forces specific fingerprint fields while the rest still
    varies with ``seed``::

        with InvisiblePlaywright(seed=42, pin={"screen.width": 2560}) as browser:
            ...

    After construction, the chosen seed is available as ``self.seed`` - useful
    to reproduce a random run later.
    """

    def __init__(
        self,
        seed: Optional[int] = None,
        *,
        pin: Optional[Dict[str, Any]] = None,
        headless: bool = False,
        proxy: Optional[Dict[str, str]] = None,
        extra_args: Optional[list[str]] = None,
        humanize: Union[bool, float] = True,
        locale: str = "auto",
        timezone: str = "",
        extra_prefs: Optional[Dict[str, Any]] = None,
        binary_path: Optional[str] = None,
        profile_dir: Optional[Union[str, Path]] = None,
        prep_recaptcha: bool = False,
        show_cursor: Optional[bool] = None,
        udp_stun_servers: Optional[Sequence[str]] = None,
        preload_newtab: Optional[bool] = None,
        viewport: Optional[Dict[str, int]] = None,
        tracking_client: Optional[str] = None,
    ) -> None:
        """
        Args:
            seed: Integer seed driving the Bayesian fingerprint sampler.
                Same seed → same fingerprint. ``None`` = fresh random.
            pin: Force specific fingerprint fields (see docs/pinning.md).
            headless: When ``True``, browser renders on a hidden virtual
                display (Xvfb on Linux, ``CreateDesktop`` on Windows) so
                Firefox stays in *headed* mode (real rendering pipeline,
                coherent fingerprint) without showing windows.
            proxy: ``{"server": "...", "username": "...", "password": "..."}``.
                ``socks5://`` / ``socks4://`` go through the patched
                ``nsProtocolProxyService``; ``http(s)://`` go through
                Playwright's own ``proxy=`` kwarg.
            extra_args: Extra command-line args forwarded to Firefox.
            humanize: Move the pointer along a curved, paced path instead of
                teleporting it. Applies to ``page.click`` / ``page.hover`` /
                ``locator.click`` / ``page.mouse.move`` and the rest of the
                ordinary Playwright pointer API - there is nothing new to
                call. Default ``True`` (~1.5 s cap per movement); ``False``
                disables; a float caps a movement in seconds. The path is
                drawn from ``seed``, so the same seed replays the same motion.
                Set ``INVPW_CURSOR_ENGINE=off`` to disable motion process-wide.
            locale: BCP-47 tag (e.g. ``"en-US"``) or ``"auto"`` (default).
                ``"auto"`` derives the locale from the egress country - the proxy
                egress IP, or the host's public IP without a proxy - exactly like
                ``timezone="auto"``, keeping the browser language consistent with the
                exit country (a French proxy → ``fr``). invisible_core makes the
                decision (``prepare_session_geo``) and turns the tag into the
                language list Firefox's own table gives it; every value reads
                that list: ``navigator.language``/``languages``, the locale
                prefs, the default context's locale and the q-valued
                ``Accept-Language`` header. A region with no Firefox build of
                its own reports the list's first entry everywhere (an
                Australian egress gives ``en-US, en``, so ``en-US``). When the
                exit has no country (its address was not seen, or the database
                has none for it), the language is that of the declared
                timezone's country, and ``en-US`` only for a zone that is in no
                country, like UTC. A context created with a ``locale`` of its
                own changes the language its pages read; the words Firefox
                writes into a page stay in the session's language.
            timezone: IANA zone (e.g. ``"America/New_York"``) - used as-is
                when set, the only way to force a specific zone. ``""``
                (default) or ``"auto"`` ALWAYS resolves from the egress IP:
                through the proxy when one is set, otherwise from the host's
                own public IP (one lookup + an offline mmdb). On failure: with
                a proxy it raises (a foreign proxy on the host TZ is the
                ``timezone_mismatch`` signal); without a proxy it falls back to
                the host TZ so a transient lookup failure can't break launch.
                With a proxy, when its exit changes while the session is open the session
                goes on and, for ``""`` or ``"auto"``, the zone follows the new exit (and
                the position with it); a zone written here stays. The language does not
                change.
            extra_prefs: Optional dict of Firefox prefs overlayed on top
                of the generated profile - useful for niche tweaks
                without monkey-patching the package.
            profile_dir: Path to a persistent Firefox profile directory.
                When set, the session uses ``launch_persistent_context()``
                so cookies, localStorage, sessionStorage, extensions, cache
                and prefs are kept on disk between runs. ``__enter__``
                returns a ``BrowserContext`` (not a ``Browser``) - use it
                directly: ``with InvisiblePlaywright(profile_dir=p) as ctx:
                page = ctx.new_page()``. First run creates the dir;
                subsequent runs reuse it. Pair with a stable ``seed=`` to
                also pin the fingerprint identity across runs.
            preload_newtab: The New Tab page a retail Firefox keeps preloaded in a
                process of its own (about 200 MB, and a Mozilla site's process
                beside it). Default ``None``: the core writes nothing and the
                retail's behaviour stays. ``False`` is a declaration of yours:
                the core writes ``browser.newtab.preload`` false and neither
                process is born. ``True`` says the retail's value aloud. A
                ``browser.newtab.preload`` in ``extra_prefs`` wins over it.
            viewport: The size of the pages you will open, ``{"width": 1280, "height": 720}`` (CSS pixels): it
                chooses the screen. The screen of the seed is drawn among the Windows screens whose usable
                area holds it, so a ``new_context(viewport=...)`` or ``page.set_viewport_size(...)`` of the
                same size is never refused. Without it the screen is the seed's draw, and a viewport
                asked for after the launch that does not fit that screen's usable area is refused
                (see docs/screen-size-headless-tells.md).
            tracking_client: For a package built on this one, its name as ``<package>/<version>``: the tracking files the
                session under it, and the message of a launch without a key names that package's own ``key`` command.
                Default ``None``: this package.
            show_cursor: Draw the pointer where the automation is, so a
                person watching the screen can follow the session - the
                Windows arrow, with the package logo's green halo around it.
                Default ``None``, meaning "not specified": the value is
                decided once, by ``invisible_core.prefs.DEFAULT_SHOW_CURSOR``,
                and today that is on. Pass ``False`` to draw nothing. What
                makes it safe either way is that it is drawn in the BROWSER'S
                OWN chrome window, which the page
                cannot reach - it is absent from ``page.screenshot()``,
                invisible to ``document.elementFromPoint``, and not a DOM
                node any site can enumerate. So it changes nothing a
                detector sees, and everything a PERSON sees: a dot gliding
                across a window with nobody touching the mouse reads as
                "this is a bot" to anyone glancing at the monitor. It is a
                demo and debugging switch, not a stealth one.
        """
        # Constrain to int31 - Firefox's `zoom.stealth.fpp.hw_seed` and
        # related stealth prefs are declared as ``int32_t`` in
        # ``StaticPrefList.yaml``. A 32-bit seed risks the high bit being
        # interpreted as negative on the C++ side, where the noise hooks
        # bail out on ``seed <= 0`` - which produces bit-identical audio
        # / canvas fingerprints across half the sessions.
        # One place decides the seed, and a profile directory remembers it
        # (invisible_core.resolve_session_seed, B314).
        self.seed: int = resolve_session_seed(seed, profile_dir)
        # ⛔ THE PROFILE'S PERSONA FILE IS READ HERE, before the machine is made: the machine's values it holds (and a person's edit of them while the
        # browser was closed) are the pin of this start, under the caller's own (`invisible_core.persona_file.pin_of_profile`).
        self._pin = pin_of_profile(profile_dir, pin, seed=self.seed)
        self._headless = headless
        self._proxy = proxy
        # Where a SOCKS5 proxy's UDP exit is measured from ("ip:port" for IPv4, "[ipv6]:port" for IPv6; None = the defaults of the
        # core, DEFAULT_STUN_SERVERS). Validated now, kept on the session for the launch AND for every context proxy; a parameter of
        # this Python launch only: nothing of it is put in the browser's environment, argv, prefs or pipe.
        self._udp_stun_servers = _session.udp_stun_list(udp_stun_servers)
        self._extra_args = list(extra_args or [])
        self._humanize = humanize
        # Who draws the cursor path: this package (default), or nobody
        # (``humanize=False`` or ``INVPW_CURSOR_ENGINE=off``). Resolved once,
        # here, because the prefs handed to the browser depend on the answer.
        self._cursor_engine = resolve_cursor_engine(humanize)
        # ⛔ Stored raw and NOT folded into `_cursor_engine`. The two are
        # unrelated: `humanize` decides WHO draws the path, `show_cursor`
        # decides whether the chrome window draws a dot on top of it. A session
        # with humanize off and the dot on is a legitimate combination - it is
        # how you watch a teleporting cursor - and any code that derived one
        # from the other would forbid it.
        # ⛔ NOT `bool(...)`: that would collapse None - "the caller did not
        # say" - into False and pin the switch off, silently undoing the one
        # place that decides the default. None is carried all the way to
        # `invisible_core.prefs`, which is the only thing allowed to resolve
        # it.
        self._show_cursor = (None if show_cursor is None
                             else bool(show_cursor))
        self._preload_newtab = (None if preload_newtab is None
                                else bool(preload_newtab))
        #: `<package>/<version>` of the package built on this one that launches; None is this package (`_session.build_env`).
        self._tracking_client = tracking_client
        # What the caller ASKED for: "auto" or a tag. The decision is the
        # core's, made in __enter__ from the egress (prepare_session_geo),
        # and there is none before it.
        self._locale_requested = locale
        self._locale: Optional[SessionLocale] = None
        self._timezone = timezone
        #: What the caller wrote for the zone ("" or "auto": the zone of the exit); the core is given it again to decide the zone of the exit when it changes.
        self._timezone_requested = timezone
        #: The live contexts that took the zone or the position of the session, with which of the two (`_session.CommonLaunch._take_session_geo`).
        self._session_geo_contexts: list = []
        self._extra_prefs = extra_prefs
        self._binary_path = binary_path
        self._profile_dir: Optional[Path] = Path(profile_dir) if profile_dir else None
        # reCAPTCHA cookie pre-seed - opt-in. Gated server-side: if a
        # persistent profile_dir is in use, respect its existing cookies
        # and DON'T enable pre-seed (the profile owns its own state).
        self._prep_recaptcha = bool(prep_recaptcha) and self._profile_dir is None
        # No GPU class is passed here: `generate_profile` derives it from the
        # persona it draws, so which GPU a session presents is decided in
        # `invisible_core`, once, and a `pin` reaches it there.
        #: What the caller gave for the size of its pages: it chooses the screen (`_session.profile_for_launch`).
        self._viewport = _session.launch_viewport(viewport)
        self._profile: Profile = _session.profile_for_launch(self.seed, self._pin, self._viewport)
        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._persistent_context: Optional[BrowserContext] = None
        self._virtual_display: Any = None
        # Identity for this session's browser tree, and the guard that ties
        # that tree to this process's lifetime. Declared here rather than in
        # __enter__ so that _teardown - which runs on the failure path too,
        # before __enter__ has got anywhere - always finds them.
        self._session_token = SessionToken()
        # The exit (`self._exit`, the core's `Exit`) is measured at launch (see
        # __enter__) and the guard against drift compares it with the exit now.
        # The host network the engine reads is declared from it when the
        # environment is composed (`_session.declared_network`), after the geo step.
        #: When the egress was last measured or rechecked: `apply_session_geo` sets it
        #: to the instant the launch's measure ends, so the first check is due one
        #: `_INTERVALLO_CONTROLLO_USCITA_S` after it. Until then there is no exit and nothing to check.
        self._ultimo_controllo_uscita: float = 0.0

    def __enter__(self) -> Union[Browser, BrowserContext]:
        # A retired variable is refused before anything starts (the network, a display, a process).
        _session.refuse_retired_true_headless()
        # Resolve timezone="auto" (and the proxy-set-but-unset default) to a
        # concrete IANA zone AND discover the proxy egress IP - one round-trip,
        # before anything reads self._timezone or builds prefs/env. Fail-early
        # if a proxy is set but the egress can't be resolved.
        # The language is decided in the same call, from the same egress: the
        # core resolves "auto" and applies Firefox's language table, and this
        # session keeps the DECISION (a SessionLocale), never a tag of its own.
        _geo = prepare_session_geo(self._timezone, self._proxy, self._locale_requested,
                                   seed=self.seed, udp_stun_servers=self._udp_stun_servers)
        _session.apply_session_geo(self, _geo)
        # binary_path= never reaches ensure_binary(), so the engine check lives
        # on the resolved executable rather than inside the fetcher.
        executable = resolve_executable(self._binary_path)
        try:
            # the REAL result of _resolve_headless (did it create an alternate
            # desktop or not?) must be known BEFORE composing the prefs, not
            # after: B172, 2026-08-24.
            pw_headless = self._resolve_headless()
            prefs = self._build_prefs()
            playwright_proxy = _configure_proxy_shared(self._proxy, prefs)
            self._session_token = SessionToken.mint()
            env = self._build_env(prefs)
            self._pw = sync_playwright().start()
            if self._profile_dir is not None:
                # Persistent context - cookies / localStorage / extensions /
                # prefs all live on disk between runs.
                #
                # ⛔ The line that used to be here said the stealth prefs are
                # "re-injected via firefox_user_prefs on every launch (Playwright
                # writes them to user.js, which overrides anything in prefs.js)".
                # That is FALSE on the Juggler path, and the false belief is what
                # made the first-launch/second-launch asymmetry look impossible.
                # Verified 2026-08-14 in the bundled driver: writePreferences(),
                # the function that creates user.js, lived in
                # server/bidi/third_party/firefoxPrefs.ts and was called only by
                # BidiFirefox.prepareUserDataDir; the BASE prepareUserDataDir was
                # empty and the Juggler Firefox type did not override it. The
                # prefs travelled over the protocol instead: Browser.enable applied
                # them with Services.prefs.setBoolPref / setStringPref /
                # setIntPref - USER-branch setters - after
                # `await this._startCompletePromise`, so Firefox persisted them
                # into prefs.js. Measured: 39 zoom.stealth prefs in prefs.js after
                # the first launch, and no user.js on disk at all.
                #
                # Consequence: launch 1 initialised gfx/fonts with the
                # DEFAULTS, launch 2+ with the stealth prefs already active. Two
                # different code paths, and every gate in this project starts from
                # a fresh profile - which is how the relaunch hang lived unseen.
                #
                # ⛔ THE WHOLE PARAGRAPH ABOVE IS PAST TENSE AS OF firefox-21,
                # and should be read as history. The driver's fork now WRITES
                # the prefs into `user.js` inside the profile and passes
                # `-profile`, and sends `Browser.enable` WITHOUT the userPrefs
                # field; the engine, for its part, REFUSES that field instead
                # of applying it late:
                #
                #     Browser.enable no longer applies preferences. They are
                #     written into the profile before startup.
                #
                # So the first-launch/second-launch asymmetry no longer
                # exists: the prefs are already there when gfx and the fonts
                # initialise, a single path. `firefox_user_prefs=` below
                # remains the way to deliver them - only who writes them, and
                # where, has changed.
                #
                # And the consequence for WHOEVER does not use this fork: a
                # script that launches the binary with UPSTREAM Playwright and
                # passes `firefox_user_prefs` now gets that refusal. It
                # happened to `scripts/ci_font_gate.py` on the first
                # firefox-21, and there the fix is to write a `user.js` into
                # the profile and use a persistent context - not to put the
                # field back in the request.
                # Cause and fix: `70-known-bugs.md` [B150]. The fix is a pref
                # applied by invisible_core to every session, not code here: a
                # geometry-scrubbing remedy lived in this file for a few hours and
                # was REMOVED once the origin was found, so that only one place
                # knows the fact.
                self._profile_dir.mkdir(parents=True, exist_ok=True)
                # The profile is this machine from now on (B314).
                record_session_seed(self._profile_dir, self.seed)
                self._persistent_context = self._pw.firefox.launch_persistent_context(
                    user_data_dir=str(self._profile_dir),
                    executable_path=str(executable),
                    headless=pw_headless,
                    firefox_user_prefs=prefs,
                    proxy=playwright_proxy,
                    args=self._extra_args,
                    env=env,
                    **self._persistent_context_kwargs(),
                )
                self._arm_cursor_engine(self._persistent_context)
                self._follow_exit_in_persistent_context(self._persistent_context)
                return self._persistent_context
            self._browser = self._pw.firefox.launch(
                executable_path=str(executable),
                headless=pw_headless,
                firefox_user_prefs=prefs,
                proxy=playwright_proxy,
                args=self._extra_args,
                env=env,
            )
            # Free post-launch wire check: browser.version is a cached property
            # from the connection initializer, so it costs no round trip and no
            # pref can spoof it. Inside the try so a refusal tears the browser
            # down instead of leaking the process we just refused.
            assert_wire_version(self._browser)
        except BaseException:
            # Python doesn't call __exit__ when __enter__ raises - clean up
            # the virtual display + Playwright manually so we don't leak Xvfb
            # / desktop handles into the user's process.
            self._teardown()
            raise
        self._patch_new_context_defaults(self._browser)
        self._arm_cursor_engine(self._browser)
        return self._browser



    #: At most how often the egress is rechecked. The check costs one
    #: request THROUGH the proxy, i.e. the user's bandwidth: doing it on
    #: every page of a scraper would be noisier than the problem it guards.
    _INTERVALLO_CONTROLLO_USCITA_S = 120.0

    def _follow_exit_in_persistent_context(self, context: BrowserContext) -> None:
        """The persistent context follows the exit like the others (wrapper-08): it was made with the zone and the position of the session, so it
        is kept with the contexts that took them (`_take_session_geo`), and the call that opens a page in it makes the check (`_segui_uscita`),
        as `context.new_page` of a context of `_patch_new_context_defaults` does. It has no `browser.new_context`, so without this it would never be asked. Without a proxy the session has no exit to measure (`_exit_check_is_due`),
        so the registration stays without effect, as it was before a launch with a proxy was left to the server.

        A launch with a proxy does none of this: the server is the only owner of the exit of that context. The default context is born with the proxy
        of the launch (`op_launch_persistent` hands the same params to `op_default_context`, which makes it `own_proxy_context` and registers it with
        `ExitFollow`), `ExitFollow.check_context` measures the exit on every page it opens and sends the zone and the position. A second follower here measured
        the same exit twice per change and sent the context the same zone and position twice."""
        if self._proxy:
            return
        self._take_session_geo(context, self._persistent_context_kwargs(), {})
        # The road goes through THIS context: a persistent launch has no browser object on the client (`self._browser` is None), and the context's own
        # channel is the one that reaches the server (which hands the command to its browser: there is one browser behind a persistent context).
        self._road_owner = context
        original = context.new_page

        def new_page_guarded(**kw: Any) -> Any:
            self._segui_uscita()
            return original(**kw)

        context.new_page = new_page_guarded  # type: ignore[assignment]

    def _segui_uscita(self) -> None:
        """Make the zone, the position and the road of the session follow its exit, whatever the exit does; never refuses.

        At most every `_INTERVALLO_CONTROLLO_USCITA_S` seconds the exit is measured again (`_session.egress_ancora_valido`) and the session declares
        what `_session.follow_exit` gives for the outcome: the zone and the position of the launch when the exit holds, what the core decides for
        the exit now when it changed, what they were when it could not be measured. What moved reaches the session (the contexts made from now
        on take it from the defaults) and every live context that took the zone or the position of the session (`setSessionGeo`). The language
        does not change.

        THE ROAD FOLLOWS TOO (`_session.road_to_follow`): when the exit changed and has the families of the launch, the road of the new exit (the /64 WebRTC
        declares, the UDP of that exit, measured again: one UDP ASSOCIATE more at the proxy) is sent ONCE to the browser (`setSessionRoad`, which the server
        turns into the `Browser.setBrowserProxy` of the launch), and when the exit comes back the road of the launch is. A changed family set keeps the road
        and the declared network of the launch: the engine reads those families once (known limit). A measurement or a command that fails because the channel is gone leaves the road as it
        was and the page opens; a command the server or the engine refuses (a Playwright `Error`) reaches the caller, after the rest, with the road as it was; the road is kept as sent only once the command went.

        A proxy whose sticky session expires gives another exit in the middle of a visit; a user at home whose line changes address changes place
        the same way, and the browser goes on.
        """
        if not self._exit_check_is_due():
            return
        outcome, current = _session.egress_ancora_valido(self._proxy, self._exit)
        failure = None
        if self._live_state() is not None:
            # A session with a persona file: the server holds the values and the contexts that follow them, so ONE command carries the TARGET (the zone and the
            # position of the exit now) to the browser, and the server decides what moved (`BrowserDispatcher.op_set_session_geo`).
            owner = self._road_owner
            try:
                owner._sync(owner._impl_obj._channel.send("setSessionGeo", None, _session.exit_target(self, outcome, current)))
            except Exception as error:       # noqa: BLE001 - the road still goes, then the failure is raised; the next check carries the same target again
                failure = error
        else:
            for context, fields in self._session_geo_commands(_session.follow_exit(self, outcome, current)):
                try:
                    context._sync(context._impl_obj._channel.send("setSessionGeo", None, fields))
                except TargetClosedError:
                    pass                         # the context closed under us: it has nothing to follow
                except Exception as error:       # noqa: BLE001 - every other context still gets its turn, then the first failure is raised
                    failure = failure or error
        road = self._road_to_follow(outcome, current)
        if road is not None:
            owner = self._road_owner
            try:
                owner._sync(owner._impl_obj._channel.send("setSessionRoad", None, self._road_params(road)))
                self._road_exit = road
            except TargetClosedError:
                pass                         # the channel is gone: the road stays as it was, the page opens and the next check sends it again
            except Error as error:
                failure = failure or error   # a refusal (the server or the engine said no) is ours and repeating it changes nothing: it reaches the caller, the road stays as it was
            except Exception:                # noqa: BLE001 - a fault that is not a refusal (the pipe, a timeout of the loop): the road stays as it was, the page opens and the next check sends it again
                pass
        if failure is not None:
            raise failure

    def _patch_new_context_defaults(self, browser: Browser) -> None:
        """Wrap ``browser.new_context`` AND ``browser.new_page`` so their
        defaults derive from the profile (viewport, screen, DPR, color-scheme,
        locale, timezone). Users get a coherent context for free; explicit
        kwargs still override.

        BOTH, because ``new_page`` does not go through the patched
        ``new_context``. Playwright's sync ``Browser.new_page`` forwards to the
        IMPLEMENTATION object, whose own ``new_page`` calls ``self.new_context``
        - itself, the impl - so a wrapper installed on the sync-api object is
        never consulted. Read on the installed Playwright, and it is the call in
        this package's own README and docstring: ``browser.new_page()`` was
        opening a page with Playwright's stock 1280x720 viewport, the host's
        colour scheme and no locale or timezone override, against a fingerprint
        claiming the profile's screen. A viewport that contradicts
        ``screen.width`` is not a missing feature, it is an inconsistency, which
        is the one thing this package exists to avoid.

        Written through the public ``new_page`` rather than by reaching into the
        impl: that keeps Playwright's own ownership wiring (closing the page
        closes the context it owns) instead of reimplementing it against private
        attributes.

        The defaults are read at every call (`_default_context_kwargs`), and the contexts that took the zone or the position of the session are
        kept until they close (`_take_session_geo`): when the exit changes (`_segui_uscita`) they are told the new ones, and the browser the new road.
        """
        # The road goes through the browser: it exists before the first context does, and a check can run before any context is made.
        self._road_owner = browser
        original = browser.new_context
        prep = self._prep_recaptcha
        profile = self._profile  # pass the whole Profile (seed + browsing_history)
        loc = self._locale  # the session's decision: the CONSENT cookie reads it

        def seed_cookies(ctx):
            # The cookie list is the core's (persona_cookies, pure data);
            # handing it to this driver is the only part kept here. A
            # failure to seed never fails the context, as before.
            try:
                ctx.add_cookies(persona_cookies(profile, loc))
            except Exception:
                pass

        def patched(**kw):
            self._segui_uscita()
            # The defaults are read at every call, not once: the zone and the position of the session follow its exit (`_segui_uscita`).
            merged = _session.merged_context_kwargs(self._defaults_this_side_gives(self._default_context_kwargs()), kw)
            ctx = original(**merged)
            self._take_session_geo(ctx, merged, kw)
            if prep:
                seed_cookies(ctx)
            # ⛔ ALSO `context.new_page`, which is the NORMAL way to open a
            # tab and was the only one left unguarded. The guard sat on
            # `browser.new_context` and `browser.new_page`, so a session
            # that opens a context and then N pages from there did ONE
            # check only, at the first instant, and stopped watching from
            # then on.
            #
            # Measured 2026-08-25 in a manual session: at launch the egress
            # was `203.0.113.10`, which the timezone was decided from; nine
            # tabs later the page was exiting from `203.0.113.20`. The guard
            # existed, it was correct, and it was never asked.
            #
            # The cost stays the same as before: `_segui_uscita`
            # limits itself to one check every `_INTERVALLO_CONTROLLO_USCITA_S`,
            # so opening ten tabs in a row does not make ten requests.
            _new_page_ctx = ctx.new_page

            def _new_page_guarded(**kw2):
                self._segui_uscita()
                return _new_page_ctx(**kw2)

            ctx.new_page = _new_page_guarded  # type: ignore[assignment]
            return ctx

        browser.new_context = patched  # type: ignore[assignment]

        original_page = browser.new_page

        def patched_page(**kw):
            self._segui_uscita()
            merged = _session.merged_context_kwargs(self._defaults_this_side_gives(self._default_context_kwargs()), kw)
            page = original_page(**merged)
            ctx = page.context
            self._take_session_geo(ctx, merged, kw)
            if prep:
                seed_cookies(ctx)
            return page

        browser.new_page = patched_page  # type: ignore[assignment]


    def __exit__(self, *exc: Any) -> None:
        self._teardown()

    def _teardown(self) -> None:
        if self._persistent_context is not None:
            try:
                self._persistent_context.close()
            except Exception:
                pass
            self._persistent_context = None
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None
        display = self._take_display()
        if display is not None:
            try:
                display.stop()
            except Exception:
                pass
        # Last, and unconditionally: whatever Playwright's close() did or did
        # not manage, nothing carrying this session's token may outlive it. Each
        # step above is individually wrapped in `except: pass`, so before this
        # existed a browser that refused to close was swallowed and leaked in
        # silence. Only processes positively identified as ours are touched.
        if self._session_token:
            try:
                final_reap(self._session_token)
            except Exception:
                pass
            self._session_token = SessionToken()

    # ── helpers ─────────────────────────────────────────────────────────





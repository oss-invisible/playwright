"""Async Playwright façade - mirrors sync_api but with async/await."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Union

from invisible_playwright._pw.async_api import Browser, BrowserContext, Playwright, async_playwright, expect
from invisible_playwright._pw._impl._browser_context import page_number_reserved

from . import _session
from ._cursor import resolve_cursor_engine
from invisible_core._fpforge import Profile
from invisible_core import SessionLocale, persona_cookies, prepare_session_geo, record_session_seed, resolve_session_seed
from ._engine import assert_wire_version, resolve_executable
from invisible_core import configure_proxy as _configure_proxy_shared
from invisible_core.persona_file import pin_of_profile
from invisible_core._offloop import off_the_loop
from invisible_core.process import SessionToken
from ._juggler._reaped import final_reap


class InvisiblePlaywright(_session.CommonLaunch):
    """Async context manager - see invisible_playwright.InvisiblePlaywright for the sync variant."""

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
    ) -> None:
        # See sync launcher: `zoom.stealth.fpp.hw_seed` is int32_t - clamp.
        # One place decides the seed, and a profile directory remembers it
        # (invisible_core.resolve_session_seed, B314).
        self.seed: int = resolve_session_seed(seed, profile_dir)
        # ⛔ THE PROFILE'S PERSONA FILE IS READ HERE, before the machine is made: the machine's values it holds (and a person's edit of them while the
        # browser was closed) are the pin of this start, under the caller's own (`invisible_core.persona_file.pin_of_profile`).
        self._pin = pin_of_profile(profile_dir, pin, seed=self.seed)
        self._headless = headless
        self._proxy = proxy
        # See the sync launcher: validated now, kept for the launch and for every context proxy.
        self._udp_stun_servers = _session.udp_stun_list(udp_stun_servers)
        self._extra_args = list(extra_args or [])
        self._humanize = humanize
        # See the sync launcher: who draws the cursor path (this package by
        # default, nobody when humanize is falsy or INVPW_CURSOR_ENGINE=off).
        # Decided here because the prefs depend on it.
        self._cursor_engine = resolve_cursor_engine(humanize)
        # See the sync launcher: independent of `humanize`, deliberately.
        # ⛔ NOT `bool(...)`: that would collapse None - "the caller did not
        # say" - into False and pin the switch off, silently undoing the one
        # place that decides the default. None is carried all the way to
        # `invisible_core.prefs`, which is the only thing allowed to resolve
        # it.
        self._show_cursor = (None if show_cursor is None
                             else bool(show_cursor))
        self._preload_newtab = (None if preload_newtab is None
                                else bool(preload_newtab))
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
        # reCAPTCHA pre-seed gated server-side; respect persistent profile.
        self._prep_recaptcha = bool(prep_recaptcha) and self._profile_dir is None
        # No `fixed_gpu_class=` - see the note on the same call in `launcher.py`.
        # The GPU class is derived from the persona `invisible_core` chooses.
        #: What the caller gave for the size of its pages: it chooses the screen (`_session.profile_for_launch`).
        self._viewport = _session.launch_viewport(viewport)
        self._profile: Profile = _session.profile_for_launch(self.seed, self._pin, self._viewport)
        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._persistent_context: Optional[BrowserContext] = None
        self._virtual_display: Any = None
        # Identity for this session's browser tree, and the guard that ties it
        # to this process's lifetime. Declared here rather than in __aenter__ so
        # _teardown - which runs on the failure path too - always finds them.
        #
        # THIS WAS MISSING ENTIRELY until 2026-07-26. The Windows process-leak
        # fix shipped in 0.4.0 and was described as fixed; it went to the sync
        # launcher only. Every async user kept the whole leak - a killed runner
        # left eight to twelve browsers behind - while the release notes said
        # otherwise. Nothing was red because no test enters this context manager.
        self._session_token = SessionToken()
        # The exit (`self._exit`, the core's `Exit`) is measured in __aenter__
        # and the guard against drift compares it with the exit now. The host
        # network the engine reads is declared from it when the environment is
        # composed (`_session.declared_network`), after the geo step.
        #: See the twin in `launcher.py`: `apply_session_geo` sets it to the instant the launch's measure ends.
        self._ultimo_controllo_uscita: float = 0.0

    async def __aenter__(self) -> Union[Browser, BrowserContext]:
        # A retired variable is refused before anything starts (the network, a display, a process).
        _session.refuse_retired_true_headless()
        # Resolve timezone="auto" AND discover the proxy egress IP in one
        # round-trip, off the event loop, before anything reads self._timezone
        # or builds prefs/env. Fail-early if a proxy is set but the egress
        # can't be resolved.
        # The language is decided in the same call, from the same egress; the
        # session keeps the core's DECISION (a SessionLocale). See the sync
        # launcher.
        _geo = await asyncio.to_thread(
            prepare_session_geo, self._timezone, self._proxy, self._locale_requested,
            seed=self.seed, udp_stun_servers=self._udp_stun_servers,
        )
        _session.apply_session_geo(self, _geo)
        # binary_path= never reaches ensure_binary(), so the engine check lives
        # on the resolved executable rather than inside the fetcher.
        executable = resolve_executable(self._binary_path)
        try:
            # the REAL result of _resolve_headless (did it create an
            # alternate desktop or not?) must be known BEFORE composing the
            # prefs, not after: B172, 2026-08-24.
            pw_headless = await self._resolve_headless_async()
            prefs = self._build_prefs()
            playwright_proxy = _configure_proxy_shared(self._proxy, prefs)
            self._session_token = SessionToken.mint()
            env = self._build_env(prefs)
            self._pw = await async_playwright().start()
            if self._profile_dir is not None:
                # See sync launcher for the persistent-context rationale.
                self._profile_dir.mkdir(parents=True, exist_ok=True)
                # The profile is this machine from now on (B314).
                record_session_seed(self._profile_dir, self.seed)
                # firefox-5 ships the C++ overrideTimezone IDL method (C7
                # closure), so locale + timezone_id now propagate cleanly
                # to the persistent context without hanging the launch.
                self._persistent_context = await self._pw.firefox.launch_persistent_context(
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
            self._browser = await self._pw.firefox.launch(
                executable_path=str(executable),
                headless=pw_headless,
                firefox_user_prefs=prefs,
                proxy=playwright_proxy,
                args=self._extra_args,
                env=env,
            )
            # See the sync launcher: browser.version comes from the connection
            # initializer, costs no round trip, and cannot be spoofed by a pref.
            assert_wire_version(self._browser)
        except BaseException:
            await self._teardown()
            raise
        self._patch_new_context_defaults(self._browser)
        self._arm_cursor_engine(self._browser)
        return self._browser



    #: Twin of `launcher._INTERVALLO_CONTROLLO_USCITA_S`. The two classes
    #: must stay equal: that is the defect `_session.py` exists to stop
    #: repeating, and it has already produced three bugs.
    _INTERVALLO_CONTROLLO_USCITA_S = 120.0

    def _follow_exit_in_persistent_context(self, context: BrowserContext) -> None:
        """See the sync twin in `launcher.py`: the persistent context is kept with the contexts that took the zone and the position of the session,
        and the call that opens a page in it makes the check, with the page's number reserved before it as `_new_page_guarded` does.

        A launch with a proxy does none of this, as in the sync twin: the server is the only owner of the exit of that context (the default context is
        born with the proxy of the launch in `op_default_context`, as `own_proxy_context`, and `ExitFollow` measures the exit on every page it opens
        and sends the zone and the position); a second follower here would measure the same exit twice per change."""
        if self._proxy:
            return
        self._take_session_geo(context, self._persistent_context_kwargs(), {})
        self._road_owner = context              # see the sync twin: the persistent launch has no browser object, the road goes through its context
        original = context.new_page

        async def new_page_guarded(**kw: Any) -> Any:
            with page_number_reserved(context._impl_obj._browser):
                await self._segui_uscita()
                return await original(**kw)

        context.new_page = new_page_guarded  # type: ignore[assignment]

    async def _segui_uscita(self) -> None:
        """Make the zone, the position and the road of the session follow its exit, whatever the exit does; never refuses. See the sync twin in `launcher.py`
        for what it measures, what moves and what does not (the language and the families of the launch stay those of the launch)."""
        if not self._exit_check_is_due():
            return
        loop = asyncio.get_running_loop()
        # Discovery is synchronous and hits the network: must not block the loop.
        outcome, current = await loop.run_in_executor(
            None, _session.egress_ancora_valido, self._proxy, self._exit)
        failure = None
        if self._live_state() is not None:
            # A session with a persona file: ONE command carries the TARGET to the browser, which holds the values and decides what moved (see the sync twin).
            owner = self._road_owner
            try:
                await owner._impl_obj._channel.send("setSessionGeo", None, _session.exit_target(self, outcome, current))
            except Exception as error:       # noqa: BLE001 - the road still goes, then the failure is raised; the next check carries the same target again
                failure = error
        else:
            for context, fields in self._session_geo_commands(_session.follow_exit(self, outcome, current)):
                try:
                    await context._impl_obj._channel.send("setSessionGeo", None, fields)
                except TargetClosedError:
                    pass                         # the context closed under us: it has nothing to follow
                except Exception as error:       # noqa: BLE001 - every other context still gets its turn, then the first failure is raised
                    failure = failure or error
        # The UDP of a new exit is measured on the network too (up to the end of nICEr's schedule): off the loop, like the discovery.
        road = await loop.run_in_executor(None, self._road_to_follow, outcome, current)
        if road is not None:
            owner = self._road_owner
            try:
                await owner._impl_obj._channel.send("setSessionRoad", None, self._road_params(road))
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
        """Both entry points, for the reason spelled out in the sync launcher:
        Playwright's `Browser.new_page` forwards to the IMPLEMENTATION object,
        whose own `new_page` calls `self.new_context` - itself - so a wrapper
        installed on the api object is never consulted, and
        `await browser.new_page()` opened a page with the stock viewport and
        colour scheme against a fingerprint claiming the profile's screen.

        The defaults are read at every call (`_default_context_kwargs`), and the contexts that took the zone or the position of the session are
        kept until they close (`_take_session_geo`): when the exit changes (`_segui_uscita`) they are told the new ones, and the browser the new road."""
        self._road_owner = browser
        original = browser.new_context
        prep = self._prep_recaptcha
        profile = self._profile  # pass the whole Profile (seed + browsing_history)
        loc = self._locale  # the session's decision: the CONSENT cookie reads it

        async def seed_cookies(ctx):
            # The cookie list is the core's (persona_cookies, pure data);
            # handing it to this driver is the only part kept here. A
            # failure to seed never fails the context, as before.
            try:
                await ctx.add_cookies(persona_cookies(profile, loc))
            except Exception:
                pass

        async def patched(**kw):
            await self._segui_uscita()
            # The defaults are read at every call, not once: the zone and the position of the session follow its exit (`_segui_uscita`).
            merged = _session.merged_context_kwargs(self._defaults_this_side_gives(self._default_context_kwargs()), kw)
            ctx = await original(**merged)
            self._take_session_geo(ctx, merged, kw)
            if prep:
                await seed_cookies(ctx)
            # ⛔ `context.new_page` TOO: the same gap as the sync path, the
            # same fix. The guard sat on `browser.new_context` and
            # `browser.new_page`, and not on the NORMAL way of opening a
            # tab, so a session that opened a context and then N pages did
            # only one check. Measured: at launch the egress was one, nine
            # tabs later it was another, and both showed up together on the
            # same page.
            #
            # Fixing it on only one path would have left the two APIs
            # giving different guarantees about the same thing.
            _new_page_ctx = ctx.new_page

            async def _new_page_guarded(**kw2):
                # ⛔ THE PAGE'S NUMBER IS RESERVED BEFORE THE CHECK, because
                # the check is the one await in front of the page: only the
                # first call of a burst waits for it, so in a gather the
                # second call would reach the client first and take the
                # first call's number ([B237]).
                with page_number_reserved(ctx._impl_obj._browser):
                    await self._segui_uscita()
                    return await _new_page_ctx(**kw2)

            ctx.new_page = _new_page_guarded  # type: ignore[assignment]
            return ctx

        browser.new_context = patched  # type: ignore[assignment]

        original_page = browser.new_page

        async def patched_page(**kw):
            # Reserved before the check, for `_new_page_guarded`'s reason.
            with page_number_reserved(browser._impl_obj):
                await self._segui_uscita()
                merged = _session.merged_context_kwargs(self._defaults_this_side_gives(self._default_context_kwargs()), kw)
                page = await original_page(**merged)
            ctx = page.context
            self._take_session_geo(ctx, merged, kw)
            if prep:
                await seed_cookies(ctx)
            return page

        browser.new_page = patched_page  # type: ignore[assignment]


    async def __aexit__(self, *exc: Any) -> None:
        await self._teardown()

    async def _teardown(self) -> None:
        """Shut everything down, and finish doing it even while being cancelled.

        ⛔ `except Exception` DOES NOT CATCH A CANCELLATION, and that is the
        whole reason this is not four plain try/excepts any more. When the
        task running this is cancelled, the `await` below raises
        `asyncio.CancelledError`, which inherits from `BaseException` and not
        from `Exception` - so it escapes, teardown stops at whichever step it
        had reached, and everything after it is skipped. What survives is a
        browser nobody closes: the exact orphan this project has already
        measured twice, once as 88 stray firefox processes and once as 7,308
        leftover profile directories.

        So a cancellation is CAUGHT, kept, and re-raised at the end - the
        cancellation still propagates, as asyncio requires, but only after
        every step has had its turn. Reported by DatGuy1 as #104 against the
        published `main` and fixed here in the same shape.

        ⛔ AND THE REAPING IS IN A `finally`, not last in the body: it is the
        one step that must run even if the loop above dies in a way this does
        not model. Nothing carrying this session's token may outlive it.
        """
        cancelled: Optional[BaseException] = None

        async def close(step: Any) -> None:
            nonlocal cancelled
            try:
                await step
            except asyncio.CancelledError as stop:
                cancelled = stop
            except Exception:
                pass

        try:
            if self._persistent_context is not None:
                await close(self._persistent_context.close())
                self._persistent_context = None
            if self._browser is not None:
                await close(self._browser.close())
                self._browser = None
            if self._pw is not None:
                await close(self._pw.stop())
                self._pw = None
            display = self._take_display()
            if display is not None:
                # Off the loop like its start (`_resolve_headless_async`): a cancellation stops the waiting, not the stop.
                await close(off_the_loop(display.stop))
        finally:
            if self._session_token:
                # ⛔ NOT ON THE LOOP: `reap` waits for the tree of the session to be gone. It runs in a thread of its own
                # (`off_the_loop`); a cancellation of this task stops the waiting and not the reaping, which runs to its end.
                try:
                    await off_the_loop(final_reap, self._session_token)
                except asyncio.CancelledError as stop:
                    cancelled = stop
                except Exception:
                    pass
                self._session_token = SessionToken()

        if cancelled is not None:
            raise cancelled





# The three classes a caller can catch, exported the way Playwright's own
# `async_api` exports its errors. `TargetClosedError` is the one that matters
# here: it is what every call on a page, context or browser that is GONE
# raises - a disposed object or a closed pipe alike, since 0.15.0 - so a
# caller that has to tell "the page refused" from "the browser died" catches
# the type instead of matching sentences.
from invisible_playwright._pw._impl._errors import (  # noqa: E402
    Error, TargetClosedError, TimeoutError)
from . import _webauthn  # noqa: E402


async def webauthn_request_pending(page) -> bool:
    """Whether a page of ``page``'s tab waits on a WebAuthn request (a passkey or security-key prompt no tool can reach).

    The engine is asked from a thread of its own, so the loop goes on serving the other pages while it answers.
    Raises ``NotImplementedError`` on an engine without the command. See ``_webauthn``."""
    return await off_the_loop(_webauthn.request_pending, page)


async def cancel_webauthn_request(page) -> bool:
    """Cancel the WebAuthn request ``page``'s tab waits on, as the prompt's Cancel button does: the page reads the
    rejection a person's Cancel gives. False, and nothing done, when none waits. See ``_webauthn``."""
    return await off_the_loop(_webauthn.cancel_request, page)


__all__ = ["InvisiblePlaywright", "Error", "TargetClosedError", "TimeoutError", "expect",
           "webauthn_request_pending", "cancel_webauthn_request"]

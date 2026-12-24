"""Makes `playwright` mean the wrapper's own client, and a launch mean the wrapper's own launch.

`install()` is called by the pytest plugin and by the shim package that the subprocesses of the suite import. The upstream suite is not
edited: everything it imports comes from `invisible_playwright._pw`, one module tree, so the error classes are the same objects.
"""
from __future__ import annotations

import importlib
import importlib.metadata
import inspect
import os
import pkgutil
import sys
import types

PREFIX = "invisible_playwright._pw"
SEED = int(os.environ.get("OFFICIAL_SEED", "4242"))
TIMEZONE = "UTC"
LOCALE = "en-US"


class NotOurs(RuntimeError):
    pass


def _guard() -> None:
    """The stock `playwright` must not be importable next to ours."""
    try:
        version = importlib.metadata.version("playwright")
    except importlib.metadata.PackageNotFoundError:
        return
    raise NotOurs(f"the stock playwright {version} is installed: the `ours` side would not know which client it ran")


def _alias() -> None:
    root = importlib.import_module(PREFIX)
    sys.modules["playwright"] = root
    for module in pkgutil.walk_packages(root.__path__, PREFIX + "."):
        if "__main__" in module.name or "__pyinstaller" in module.name:
            continue
        loaded = importlib.import_module(module.name)
        sys.modules["playwright" + module.name[len(PREFIX):]] = loaded
    # The async and sync suites import the Node driver only to run the trace viewer, which our client does not have.
    driver = types.ModuleType("playwright._impl._driver")

    def no_driver(*_args, **_kwargs):
        raise NotOurs("the invisible_playwright client has no Node driver")

    driver.compute_driver_executable = no_driver
    driver.get_driver_env = no_driver
    sys.modules["playwright._impl._driver"] = driver
    setattr(sys.modules["playwright._impl"], "_driver", driver)


def engine() -> dict:
    """The browser a launch of this side starts: the one the job names in INVPW_BINARY_PATH (a round of a line with a new engine,
    set by the engine action), else the one of the seal. The library does not read the variable."""
    path = os.environ.get("INVPW_BINARY_PATH")
    return {"binary_path": path} if path else {}


def _session(headless: bool, args, prefs):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(SEED, headless=headless, timezone=TIMEZONE, locale=LOCALE,
                               extra_args=list(args) if args else None, extra_prefs=dict(prefs) if prefs else None, humanize=False,
                               **engine())


def _compose(given: dict):
    """The arguments of a launch as `InvisiblePlaywright` makes them, with what the test wrote on top."""
    from invisible_playwright._juggler.remote import _launch_params

    headless = given.get("headless")
    session = _session(True if headless is None else bool(headless), given.get("args"), given.get("firefoxUserPrefs"))
    params = _launch_params(session, virtual_display=False, headless=True if headless is None else bool(headless),
                            timeout_ms=None, notes=[])
    import engine_proof

    engine_proof.record(params["executablePath"])
    env = {pair["name"]: pair["value"] for pair in params["env"]}
    env.update(given.get("env") or {})
    given.update(executablePath=params["executablePath"], headless=params["headless"],
                 firefoxUserPrefs=params["firefoxUserPrefs"], args=params["args"], env=env)
    return session


def _context_defaults(session, given: dict, persistent: bool) -> None:
    """The wrapper's defaults of a context, in the client's spelling, where the test wrote none."""
    from invisible_playwright._juggler.server import context_defaults_for

    if persistent:
        defaults = session._persistent_context_kwargs()
    else:
        defaults = session._defaults_this_side_gives(session._default_context_kwargs())
    defaults = context_defaults_for(defaults, given.get("noViewport"), given.get("proxy"))
    for key, value in defaults.items():
        name = "timezoneId" if key == "timezone_id" else key
        if given.get(name) is None:
            given[name] = value


def _patch_launches() -> None:
    from invisible_playwright._pw._impl._browser import Browser
    from invisible_playwright._pw._impl._browser_type import BrowserType

    launch = BrowserType.launch
    persistent = BrowserType.launch_persistent_context
    new_context = Browser.new_context
    launch_signature = inspect.signature(launch)
    persistent_signature = inspect.signature(persistent)
    context_signature = inspect.signature(new_context)

    def arguments(signature, args, kwargs):
        given = dict(signature.bind(*args, **kwargs).arguments)
        return given.pop("self"), {key: value for key, value in given.items() if value is not None}

    async def patched_launch(*args, **kwargs):
        this, given = arguments(launch_signature, args, kwargs)
        # A test that names its own executable is testing that path, not the product's launch.
        if this.name != "firefox" or "executablePath" in given:
            return await launch(this, **given)
        session = _compose(given)
        try:
            browser = await launch(this, **given)
        except BaseException:
            session._teardown()
            raise
        browser._official_session = session
        browser.on("disconnected", lambda *_: session._teardown())
        return browser

    async def patched_persistent(*args, **kwargs):
        this, given = arguments(persistent_signature, args, kwargs)
        if this.name != "firefox" or "executablePath" in given:
            return await persistent(this, **given)
        session = _compose(given)
        _context_defaults(session, given, persistent=True)
        try:
            context = await persistent(this, **given)
        except BaseException:
            session._teardown()
            raise
        context.on("close", lambda *_: session._teardown())
        return context

    async def patched_new_context(*args, **kwargs):
        this, given = arguments(context_signature, args, kwargs)
        session = getattr(this, "_official_session", None)
        if session is not None:
            _context_defaults(session, given, persistent=False)
        return await new_context(this, **given)

    BrowserType.launch = patched_launch
    BrowserType.launch_persistent_context = patched_persistent
    Browser.new_context = patched_new_context


_installed = False


def install() -> None:
    global _installed
    if _installed:
        return
    _installed = True
    _guard()
    _alias()
    _patch_launches()

"""The browsers that test 3 of tests/test_software_compositing_is_declared_e2e.py launches on Windows to read the host keys of the probe
(tests/_page_bytes.py, HOST_KEYS): stock Firefox 162.0.2 and our engine, in the same job, on the same local page, one browser at a time.

* `stock_launch`: stock Firefox 162.0.2 driven by Marionette alone (tests/_retail_reference.py), headed, with the pref `webgl.force-enabled` true in its profile: on
  the virtual machine of a runner stock blocklists WebGL and, without the pref, gives no WebGL byte at all; and with `gfx.font_rendering.fallback.async` false, so
  that the text it draws is the settled state of the fallback of the fonts (see RETAIL_PREFS). It evaluates tests/page_bytes_probe.js on the page.
* `stock_launches`: one launch whose result is thrown away (the first browser of a runner draws text with a cold cache of the system fonts), then the launches
  that count.
* `ours_launch`: our engine with the persona of the e2e (LAUNCH), the same probe, and `extra_prefs` when the arm needs them: the noise of the engine
  declared off (`OURS_RAW_PREFS`) is the arm that reads what the engine draws without it.
"""
from __future__ import annotations

import contextlib
import json
from typing import Any, Dict, List, Optional

import _page_bytes as pb
import _retail_reference as rr

#: Added to the profile of every launch of stock Firefox of this test (no other profile of stock has them).
#: `gfx.font_rendering.fallback.async` false: stock 159 has it true (modules/libpref/init/StaticPrefList.yaml). In a content process a fallback search over a family whose cmap is not
#: loaded yet skips it and starts the loading of the cmaps (gfx/thebes/gfxTextRun.cpp:3115-3118, gfx/thebes/gfxPlatformFontList.cpp:1487-1490); the parent loads one family per idle
#: slice (LoadCmapsRunnable, gfxPlatformFontList.cpp:1580-1650) and at the end NotifyUpdatedFonts (dom/ipc/ContentParent.cpp:5261) rebuilds the list and the text reflows: a read just
#: after the load can fall before that end, and two launches of stock then give other bytes. Our engine under bundle-only never defers (MayDeferCmapLoading is false:
#: StealthMayDeferCmapLoadingCore = pref && !bundleOnly, fingerprint/fonts/font-list of the series), so its reads are the search without the deferral. With the pref false stock does the
#: same search without the deferral (the same SearchAllFontsForChar, over a family that is initialized): the state the deferring branch reaches after the update.
RETAIL_PREFS = {"webgl.force-enabled": True, "gfx.font_rendering.fallback.async": False}
#: Our engine with the noise declared off: its WebGL bytes are what it draws without it.
OURS_RAW_PREFS = {"zoom.stealth.webgl.interpolator_noise": False}

@contextlib.contextmanager
def _profile_prefs(extra: Dict[str, Any]):
    """The prefs of the profile of stock Firefox with `extra` added, for the time the session writes its user.js (RetailSession.__enter__ reads the dict of the module)."""
    original = rr.PROFILE_PREFS
    rr.PROFILE_PREFS = dict(original, **extra)
    try:
        yield
    finally:
        rr.PROFILE_PREFS = original


def stock_launch(retail: str, probe: str, url: str) -> Dict[str, Any]:
    """The values of the probe (tests/page_bytes_probe.js) read by one launch of stock Firefox 162.0.2 on `url`."""
    session = rr.RetailSession(retail, 1.0)
    with _profile_prefs(RETAIL_PREFS):
        session.__enter__()
    try:
        session._marionette.sock.settimeout(900)       # the probe is one script that ends when its promise does
        rr.RetailDriver(session).goto(url)
        session.call("content", "WebDriver:SetTimeouts", {"script": 300000})
        value = session.call("content", "WebDriver:ExecuteScript",
                             {"script": "return (\n" + probe + "\n).then(v => JSON.stringify(v));", "args": []})["value"]
        return json.loads(value)
    finally:
        session.__exit__(None, None, None)


def stock_launches(retail: str, probe: str, url: str, count: int = pb.STOCK_LAUNCHES) -> List[Dict[str, Any]]:
    """The launches of stock Firefox that count (`count` of them), after one whose result is thrown away: the first browser of a runner draws text with a cold
    cache of the system fonts, and a launch that is read after it is at a warm cache."""
    stock_launch(retail, probe, url)
    return [stock_launch(retail, probe, url) for _ in range(count)]


def ours_launch(binary: str, probe: str, url: str, launch: Dict[str, Any], extra_prefs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The values of the probe read by one launch of our engine (`launch` is what the e2e gives InvisiblePlaywright), with `extra_prefs` when the arm has them."""
    from invisible_playwright import InvisiblePlaywright

    kwargs = dict(launch)
    if extra_prefs:
        kwargs["extra_prefs"] = extra_prefs
    with InvisiblePlaywright(binary_path=binary, **kwargs) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=60000)
        return page.evaluate(probe)

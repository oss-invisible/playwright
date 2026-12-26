"""The size and pointer media queries answer the declaration, not the host.

What it fixes, from the page's side (`matchMedia`):

  * `(device-width: Wpx)` / `(device-height: Hpx)` are the declared screen (`zoom.stealth.screen.width/height`), not the
    host's monitor.
  * `(pointer: ...)` / `(any-pointer: ...)` / `(hover: ...)` are the declared pointer capabilities
    (`ui.primaryPointerCapabilities` / `ui.allPointerCapabilities`, the prefs Firefox reads before it asks the machine;
    the bitmask is Coarse 1, Fine 2, Hover 4), not the host's (a Windows machine with a digitizer adds Coarse by itself).
    Before firefox-78 the engine read them from `zoom.stealth.pointer.primary` / `.all`.
  * `has_touch=True` on a PC that declares a touch screen: up to firefox-77 Juggler's touch override decides before the
    declaration and the context reads a COARSE pointer; from firefox-78 no call turns the touch on, the context reads
    what every other one reads. A retail Firefox on a PC with a mouse and a touch screen says `(pointer: fine)` and
    `(any-pointer: coarse)`, and the core declares exactly that for a PC with touch points.

From firefox-78 the engine has no hook in the media features: the size queries read the declared Screen objects and the
pointer queries read Mozilla's own `ui.*` prefs.

Negative controls, in the same test: the device size is read on a launch declared with ANOTHER screen (2623x1411): the
wrapper hands the declared screen to the browser by two roads (the screen prefs and the screen of the context, which Juggler
emulates), so a launch with the prefs at 0 still reads the pinned screen; the queries must follow each declaration. The
pointer is read on a launch that does not ask for the coarse one (the engine off: `hw_seed` 0): it must read a pointer that
is not the coarse one; and has_touch is read in a context without it, on the same launch.

Linux and Windows run the same assertions: the declared values are the ones no runner has (a 2731x1537 screen; a coarse
primary pointer on a machine with a mouse).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

#: A screen no runner has.
SCREEN = {"screen.width": 2731, "screen.height": 1537, "screen.dpr": 1.0}

#: Another screen no runner has: the control of the device size is a launch declared with this one.
OTHER_SCREEN = {"screen.width": 2623, "screen.height": 1411, "screen.dpr": 1.0}

#: The engine off (stock Firefox): the control of the pointer. The engine refuses an active launch with a declaration cleared.
ENGINE_OFF = {"zoom.stealth.fpp.hw_seed": 0}

COARSE, FINE, HOVER = 1, 2, 4

QUERIES = {name: "matchMedia('%s').matches" % query for name, query in {
    "pointer_coarse": "(pointer: coarse)", "pointer_fine": "(pointer: fine)",
    "any_coarse": "(any-pointer: coarse)", "any_fine": "(any-pointer: fine)",
    "hover_none": "(hover: none)", "any_hover_none": "(any-hover: none)"}.items()}

READ_POINTER = "() => ({%s})" % ", ".join("%s: %s" % (k, v) for k, v in QUERIES.items())


#: A PC with a touch screen: `has_touch=True` is refused of one without.
TOUCH_PC = {"hardware.max_touch_points": 5}


def _launch(binary, pin=None, extra_prefs=None):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False,
                               extra_prefs=extra_prefs)


def _pointer_prefs(declared_by_the_machine, primary, every):
    """The two prefs of the pointer declaration, by the names the engine under test reads."""
    names = (("ui.primaryPointerCapabilities", "ui.allPointerCapabilities") if declared_by_the_machine
             else ("zoom.stealth.pointer.primary", "zoom.stealth.pointer.all"))
    return dict(zip(names, (primary, every)))


def _read_pointer(binary, declared_by_the_machine, primary=None, every=None):
    """Declared pointer prefs, or (both None) the engine off."""
    prefs = ENGINE_OFF if primary is None else _pointer_prefs(declared_by_the_machine, primary, every)
    with _launch(binary, extra_prefs=prefs) as browser:
        page = browser.new_page()
        page.goto("about:blank", timeout=30000)
        return page.evaluate(READ_POINTER)


def test_a_declared_pointer_is_what_the_media_queries_read(firefox_binary, engine_reaches):
    new = engine_reaches("firefox-78")
    declared = _read_pointer(firefox_binary, new, COARSE, COARSE)
    assert declared == {"pointer_coarse": True, "pointer_fine": False, "any_coarse": True, "any_fine": False,
                        "hover_none": True, "any_hover_none": True}, (
        "a coarse pointer without hover is declared and the page reads %r" % declared)

    # The control: a launch that does not ask for the coarse pointer is not that machine. A fine pointer with hover is the
    # declaration of a desktop; it and a host with no declaration answer a pointer that is not coarse.
    undeclared = _read_pointer(firefox_binary, new)
    assert undeclared != declared, "with no pointer declared the page reads the same as with a coarse one: %r" % undeclared
    assert undeclared["pointer_coarse"] is False and undeclared["any_coarse"] is False, (
        "with no pointer declared the page reads %r" % undeclared)

    fine = _read_pointer(firefox_binary, new, FINE | HOVER, FINE | HOVER)
    assert fine == {"pointer_coarse": False, "pointer_fine": True, "any_coarse": False, "any_fine": True,
                    "hover_none": False, "any_hover_none": False}, (
        "a fine pointer with hover is declared and the page reads %r" % fine)


def test_has_touch_reads_a_coarse_pointer_even_when_a_fine_one_is_declared(firefox_binary, engine_reaches):
    """Up to firefox-77 the context's override wins over a declared fine pointer. From firefox-78 the pointer of a PC with a
    touch screen is its declaration in every context: fine as the primary one, a coarse one among the others."""
    declared_by_the_machine = engine_reaches("firefox-78")
    # firefox-78: the core's own declaration for a PC with a touch screen. Before it: a fine pointer alone, to be overridden.
    prefs = None if declared_by_the_machine else _pointer_prefs(False, FINE | HOVER, FINE | HOVER)
    with _launch(firefox_binary, pin=TOUCH_PC, extra_prefs=prefs) as browser:
        plain = browser.new_context().new_page()
        plain.goto("about:blank", timeout=30000)
        touch = browser.new_context(has_touch=True).new_page()
        touch.goto("about:blank", timeout=30000)
        without = plain.evaluate(READ_POINTER)
        with_touch = touch.evaluate(READ_POINTER)
    if declared_by_the_machine:
        assert without == {"pointer_coarse": False, "pointer_fine": True, "any_coarse": True, "any_fine": True,
                           "hover_none": False, "any_hover_none": False}, (
            "a PC with a mouse and a touch screen reads %r" % without)
        assert with_touch == without, (
            "a context with has_touch reads %r, the others %r: no call changes the declared pointer" % (with_touch, without))
        return
    # the control: the same launch, a context without the override, reads the declared fine pointer
    assert without["pointer_fine"] is True and without["pointer_coarse"] is False, (
        "a context without has_touch reads %r under a declared fine pointer" % without)
    assert with_touch["pointer_coarse"] is True and with_touch["pointer_fine"] is False, (
        "a context with has_touch reads %r under a declared fine pointer: the touch override must win" % with_touch)
    assert with_touch["any_coarse"] is True, "any-pointer in a has_touch context reads %r" % with_touch


def _read_device_size(binary, pin, ask):
    """The page of a launch pinned to ``pin``, asked for the device size ``ask`` (width, height) and for its own."""
    with _launch(binary, pin=pin) as browser:
        page = browser.new_page()
        page.goto("about:blank", timeout=30000)
        return page.evaluate("""([w, h]) => ({
            screen_w: screen.width, screen_h: screen.height,
            device_width: matchMedia('(device-width: ' + w + 'px)').matches,
            device_height: matchMedia('(device-height: ' + h + 'px)').matches,
            own_width: matchMedia('(device-width: ' + screen.width + 'px)').matches,
            own_height: matchMedia('(device-height: ' + screen.height + 'px)').matches})""", list(ask))


def test_the_device_size_media_queries_read_the_declared_screen(firefox_binary):
    first = (SCREEN["screen.width"], SCREEN["screen.height"])
    second = (OTHER_SCREEN["screen.width"], OTHER_SCREEN["screen.height"])

    declared = _read_device_size(firefox_binary, SCREEN, first)
    assert declared["device_width"] is True and declared["device_height"] is True, (
        "(device-width: 2731px) and (device-height: 1537px) do not match under a declared 2731x1537 screen: %r" % declared)
    assert (declared["screen_w"], declared["screen_h"]) == first
    assert declared["own_width"] is True and declared["own_height"] is True, (
        "the device size the media queries read is not the screen the page reads: %r" % declared)

    # The control: the wrapper hands the declared screen to the browser by two roads (the prefs, and the screen of the context
    # that Juggler emulates), so the absent declaration is not a control. A launch with ANOTHER declared screen is: the same
    # query for the first size does not match there, and the queries follow that declaration.
    other = _read_device_size(firefox_binary, OTHER_SCREEN, first)
    assert (other["screen_w"], other["screen_h"]) == second, other
    assert other["device_width"] is False and other["device_height"] is False, (
        "(device-width: 2731px) matches under a declared %dx%d screen: the media queries do not follow the declaration, %r"
        % (second + (other,)))
    assert other["own_width"] is True and other["own_height"] is True, (
        "the device size the media queries read is not the screen the page reads: %r" % other)
    assert second != first and other != declared


def test_has_touch_and_tap_are_refused_with_the_reason(firefox_binary):
    """A PC without a touch screen (every persona) refuses `has_touch=True`; a tap, which no finger on the screen makes yet, is refused of a PC with one."""
    from invisible_playwright.sync_api import Error

    with _launch(firefox_binary) as browser:
        with pytest.raises(Error, match="declares a PC without a touch screen"):
            browser.new_context(has_touch=True)
        page = browser.new_page()
        page.goto("about:blank", timeout=30000)
        assert page.evaluate("() => navigator.maxTouchPoints") == 0
        with pytest.raises(Error, match="declares a PC without a touch screen"):
            page.touchscreen.tap(1, 1)
    with _launch(firefox_binary, pin=TOUCH_PC) as browser:
        page = browser.new_context(has_touch=True).new_page()
        page.set_content("<button id=b onclick='window.taps = (window.taps || 0) + 1' ontouchstart='window.touched = true'>go</button>")
        for tap in (lambda: page.tap("#b"), lambda: page.query_selector("#b").tap(), lambda: page.touchscreen.tap(20, 20)):
            with pytest.raises(Error, match="tap is not implemented"):
                tap()
        assert page.evaluate("() => [window.taps || 0, window.touched === true]") == [0, False]

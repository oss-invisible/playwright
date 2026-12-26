"""The declared PC has no motion sensor: a page that listens gets no `devicemotion` or `deviceorientation`, and the surface stays.

Firefox registers the host's sensors when a page listens (dom/system/nsDeviceSensors.cpp, AddWindowListener), so a host with an
accelerometer spoke to the page. The core turns on Firefox's own gate (the DeviceSensors target of the baseline protection) instead
of the device.sensors.* prefs, which would remove the interfaces a retail Firefox has. The hosts of the runs have no sensor, so
Firefox's test event (device.sensors.test.events) stands for one; the control launches without the target and must receive it.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

URL = "https://sensors.test/"
TEST_EVENTS = {"device.sensors.test.events": True}
WITHOUT_THE_TARGET = "-ScreenAvailToResolution,-MaxTouchPointsCollapse"

SURFACE = """() => [typeof DeviceMotionEvent, typeof DeviceOrientationEvent, 'ondevicemotion' in window,
                  'ondeviceorientation' in window, 'ondeviceorientationabsolute' in window]"""
#: Resolves after ``ms``; with ``until``, as soon as both events have arrived (``ms`` is then only the deadline of the wait). ``took`` is the time it listened.
LISTEN = """([ms, until]) => new Promise(done => {
    const seen = {devicemotion: 0, deviceorientation: 0}, start = performance.now();
    const end = () => done({...seen, took: performance.now() - start});
    for (const type in seen) addEventListener(type, () => {
        seen[type]++;
        if (until && seen.devicemotion && seen.deviceorientation) end();
    });
    setTimeout(end, ms);
})"""
#: The quiet arm listens at least this long, and several times as long as the control took to see both events.
QUIET_MS = 1000
QUIET_TIMES = 3
ARRIVES = [30000, True]


def _read(binary, extra, listen):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, humanize=False,
                             extra_prefs={**TEST_EVENTS, **extra}) as browser:
        page = browser.new_page()
        page.route(URL, lambda route: route.fulfill(content_type="text/html", body="<!doctype html>"))
        page.goto(URL, timeout=30000)
        return page.evaluate(SURFACE), page.evaluate(LISTEN, listen)


def test_a_listening_page_gets_no_motion_event_and_keeps_the_interfaces(firefox_binary):
    control_surface, control = _read(
        firefox_binary, {"privacy.baselineFingerprintingProtection.overrides": WITHOUT_THE_TARGET}, ARRIVES)
    assert control["devicemotion"] > 0 and control["deviceorientation"] > 0, control
    surface, seen = _read(firefox_binary, {}, [max(QUIET_MS, QUIET_TIMES * control["took"]), False])
    assert surface == ["function", "function", True, True, True]
    assert control_surface == surface
    del seen["took"]
    assert seen == {"devicemotion": 0, "deviceorientation": 0}

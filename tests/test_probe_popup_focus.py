"""Probe only: a popup opened by a click, its focus and enumerateDevices. Prints, asserts nothing."""
from __future__ import annotations

import json
import os

import pytest
from _fission_frames import Sites
from _retail_reference import PlaywrightDriver, run_retail_twin
from _window_origin import wait_for

pytestmark = pytest.mark.e2e

OPENER = """<!doctype html><button style="position:absolute;left:0;top:0;width:220px;height:68px;margin:0"
onclick="window.__t=Date.now(); window.__before=document.hasFocus(); window.__w=window.open('/popup','p','width=420,height=320')">open</button>"""
POPUP = """<!doctype html><body>popup<script>
const r = {log: []}, at = () => Date.now() - (opener ? opener.__t : 0);
const note = (what, extra) => r.log.push([at(), what, document.hasFocus(), extra === undefined ? null : extra]);
addEventListener('focus', () => note('focus'));
addEventListener('blur', () => note('blur'));
note('script', document.visibilityState);
addEventListener('load', () => {
  note('load');
  const md = navigator.mediaDevices;
  if (!md) note('devices', 'no mediaDevices');
  else md.enumerateDevices().then(l => note('devices', l.length), e => note('devices', String(e.name)));
});
for (const ms of [200, 1000, 3000, 8000]) setTimeout(() => note('t' + ms), ms);
setTimeout(() => { r.opener = [opener.__before, opener.document.hasFocus()]; r.done = true; opener.__r = r; }, 8500);
</script>"""


def _measure(url):
    def measure(driver):
        driver.goto(url)
        scales = driver.scales()
        driver.click(110, 34)
        wait_for(driver, lambda: driver.eval("!!(window.__r && window.__r.done)"), 30)
        return {"r": driver.eval("JSON.stringify(window.__r || null)"), "scales": scales}
    return measure


def test_probe_popup_focus(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    mode = os.environ["PROBE_MODE"]
    label = "%s %s" % (os.environ["PROBE_LABEL"], mode)
    with Sites() as sites:
        sites.route("A", "/opener", OPENER)
        sites.route("A", "/popup", POPUP)
        measure = _measure(sites.url("A", "/opener"))
        if mode == "headless":
            retail, ours = run_retail_twin("1920x1080-dpr1.0", firefox_binary, measure)
            print("PROBE", label, "retail", retail["r"])
        else:
            from invisible_playwright import InvisiblePlaywright
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=(mode == "nowm"), humanize=False) as browser:
                page = browser.new_page()
                driver = PlaywrightDriver(page, None)
                driver.scales = lambda: None
                ours = measure(driver)
        print("PROBE", label, "ours", ours["r"])

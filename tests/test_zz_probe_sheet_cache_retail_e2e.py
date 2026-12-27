"""Probe, never merged: the sheet of a second document when the update of the Mozilla list lands between the two documents,
on retail Firefox 162.0.2 and on ours, with the same timing. Each case fails with the record, so the record is the result."""
from __future__ import annotations

import json
import time

import _marionette
import pytest
import test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e as case
from _retail_reference import RetailSession, retail_executable
from _stock_twin import Chrome

pytestmark = pytest.mark.e2e

WATCH_JS = """
const log = globalThis.invpwLog = [];
const born = Services.startup.getStartupInfo().process.getTime();
const at = () => Date.now() - born;
const watcher = { observe(subject, topic, data) {
  if (topic.startsWith("safebrowsing") || topic === "memory-pressure") { log.push([at(), topic, data]); return; }
  let spec;
  try { spec = subject.QueryInterface(Ci.nsIChannel).URI.spec; } catch (e) { log.push([at(), topic, "?" + e.name]); return; }
  if (spec.startsWith("http://127.0.0.1")) log.push([at(), topic, spec.slice(spec.indexOf("/", 7))]);
} };
for (const topic of ["http-on-modify-request", "http-on-resource-cache-response", "safebrowsing-update-begin", "safebrowsing-update-finished", "memory-pressure"])
  Services.obs.addObserver(watcher, topic);
return JSON.stringify({watching_from_ms: at(),
  last_update_before: Services.prefs.getCharPref("browser.safebrowsing.provider.mozilla.lastupdatetime", ""),
  update_url: Services.prefs.getCharPref("browser.safebrowsing.provider.mozilla.updateURL", "").slice(0, 48)});
"""
LOG_JS = "return JSON.stringify(globalThis.invpwLog);"
UPDATED_JS = 'return Services.prefs.getCharPref("browser.safebrowsing.provider.mozilla.lastupdatetime", "");'
COLOUR_JS = "return getComputedStyle(document.getElementById('t')).color;"


def _measure(chrome, goto, colour, sleep, server, wait):
    """The two documents of the memory-cache case. ``chrome(script)`` runs a script in the parent process of the browser."""
    origin = "http://127.0.0.1:%d" % server.server_port
    record = {"start": json.loads(chrome(WATCH_JS))}
    if wait.startswith("settled"):      # the first update of the list is already behind when the first document loads
        since = time.monotonic()
        while time.monotonic() - since < 60 and not chrome(UPDATED_JS):
            sleep(1.0)
        record["settled_after_s"] = round(time.monotonic() - since, 1)
        record["last_update"] = chrome(UPDATED_JS)
        sleep(5.0)
    goto(origin + "/one")
    record["colour_one"] = colour()
    if wait.startswith("settled-"):
        sleep(float(wait.split("-")[1].rstrip("s")))
    elif wait == "8s":
        sleep(8.0)
    elif wait == "after-update":
        since = time.monotonic()
        while time.monotonic() - since < 40:
            if any(e[1] == "safebrowsing-update-finished" and "mozilla" in (e[2] or "") for e in json.loads(chrome(LOG_JS))):
                break
            sleep(0.25)
        record["waited_s"] = round(time.monotonic() - since, 1)
        sleep(1.0)
    before = len(json.loads(chrome(LOG_JS)))
    goto(origin + "/two")
    record["colour_two"] = colour()
    sleep(1.0)
    log = json.loads(chrome(LOG_JS))
    record["one"] = [e for e in log[:before] if not e[1].startswith("safebrowsing")]
    record["two"] = [e for e in log[before:] if not e[1].startswith("safebrowsing")]
    record["safebrowsing"] = [e for e in log if e[1].startswith("safebrowsing")]
    record["sheet_arrivals"] = server.arrived["/sheet.css"]
    return record


def _retail(wait):
    with case._server() as server, RetailSession(retail_executable(), 1.0) as session:
        def script(context, source):
            params = {"script": source, "args": [], "newSandbox": False, "sandbox": "invpwprobe"}
            return session.call(context, "WebDriver:ExecuteScript", params)["value"]

        return _measure(lambda source: script("chrome", source),
                        lambda url: session.call("content", "WebDriver:Navigate", {"url": url}),
                        lambda: script("content", COLOUR_JS), time.sleep, server, wait)


def _ours(firefox_binary, wait):
    from invisible_playwright import InvisiblePlaywright

    with case._server() as server, InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True,
                                                       **_marionette.launch({})) as browser:
        page = browser.new_page()
        marionette = Chrome(page)
        try:
            def chrome(source):
                params = {"script": source, "args": [], "newSandbox": False, "sandbox": "invpwprobe"}
                return marionette._m.call("WebDriver:ExecuteScript", params)["value"]

            return _measure(chrome, lambda url: page.goto(url, wait_until="networkidle"),
                            lambda: page.evaluate("getComputedStyle(document.getElementById('t')).color"),
                            lambda seconds: page.wait_for_timeout(seconds * 1000), server, wait)
        finally:
            marionette.close()


@pytest.mark.parametrize("wait", ["settled-3s", "settled-40s"])
@pytest.mark.parametrize("who", ["retail", "ours"])
def test_probe_sheet_cache(monkeypatch, firefox_binary, who, wait):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads of ours
    record = _retail(wait) if who == "retail" else _ours(firefox_binary, wait)
    assert False, "PROBELINE " + json.dumps({"who": who, "wait": wait, **record})

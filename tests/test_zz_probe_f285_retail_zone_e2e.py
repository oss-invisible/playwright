"""Probe, never merged: what retail Firefox 159 on Windows reads from the realm of a removed frame and of a closed popup after the system's zone changes (tzutil). The readings are printed in the message of the red."""
from __future__ import annotations

import json
import subprocess

import pytest

from _persona_live import DEADLINE_S, serving
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _waits import wait_until

pytestmark = pytest.mark.e2e

PAGE = b"""<!doctype html><title>probe</title>
<style>body{margin:0}button{display:block;width:300px;height:80px}</style>
<button id="popup">popup</button>
<script>
const keep = w => ({Date: w.Date, Intl: w.Intl, document: w.document});
const kept = {};
const read = (D, I, d) => ({
  offset: new D(0).getTimezoneOffset(),
  zone: new I.DateTimeFormat().resolvedOptions().timeZone,
  locale: new I.DateTimeFormat().resolvedOptions().locale,
  now: String(new D()),
  lastModified: d.lastModified,
});
const publish = () => {
  const out = {own: read(Date, Intl, document), language: navigator.language};
  for (const [name, k] of Object.entries(kept)) out[name] = read(k.Date, k.Intl, k.document);
  document.body.dataset.r = JSON.stringify(out);
};
const frame = document.createElement('iframe');
frame.src = '/child';
frame.onload = () => { kept.removed_frame = keep(frame.contentWindow); frame.remove(); publish(); };
document.body.appendChild(frame);
let popup;
document.getElementById('popup').onclick = () => {
  popup = window.open('/child');
  popup.addEventListener('load', () => { kept.closed_popup = keep(popup); popup.close(); publish(); });
};
setInterval(publish, 100);
</script>"""

CHILD = b"<!doctype html><title>child</title><p>child</p>"


def _zone(name=None):
    if name is None:
        return subprocess.run(["tzutil", "/g"], check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["tzutil", "/s", name], check=True)


def test_probe_retail_realms_after_a_change_of_the_system_zone():
    routes = {"/": ("text/html", PAGE), "/child": ("text/html", CHILD)}
    found = _zone()
    seen = {}
    try:
        _zone("Eastern Standard Time")
        with serving(routes) as base, RetailSession(retail_executable(), 1.0) as session:
            driver = RetailDriver(session)
            driver.goto(base + "/")
            driver.click(150, 40)

            def values():
                return json.loads(driver.eval("document.body.dataset.r") or "{}")

            def both_kept():
                seen.update(before=values())
                return "removed_frame" in seen["before"] and "closed_popup" in seen["before"]

            assert wait_until(both_kept, DEADLINE_S, lambda: driver.wait_for_timeout(100)), "MEASURE not set up: %r" % (seen,)
            _zone("India Standard Time")

            def moved():
                seen.update(after=values())
                return seen["after"]["own"]["offset"] == -330

            changed = wait_until(moved, DEADLINE_S, lambda: driver.wait_for_timeout(100))
            driver.wait_for_timeout(2000)
            seen["later"] = values()
    finally:
        _zone(found)
    raise AssertionError("MEASURE own_followed=%s %s" % (changed, json.dumps(seen)))

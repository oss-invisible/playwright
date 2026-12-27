"""Retail answers some names in two states: before and after its font loader ran. Ours answers as after it, so a test that compares the two starts it first.

A name that is a family plus a space and more starts the loader. What shows that it ran is the answers of local(): retail changes them, ours never does, so only
retail is waited for. The page of the test holds ``LOCAL_JS`` in its script.
"""
from __future__ import annotations

import json
from typing import Any

from _retail_reference import Driver
from _stock_twin import BrokenControl
from _waits import wait_until

#: The names asked by local() in both states.
LOCAL_NAMES = ["Segoe UI Variable", "SegoeUIVariable", "Segoe UI Variable Text", "Segoe UI Variable Small", "SitkaText", "Sitka Text", "SitkaTextItalic", "Sitka Small",
               "Sans Serif Collection", "Arial"]
#: A name that is a family plus a space and more: asking for it starts retail's font loader.
TRIGGER = "Arial Nome"

LOCAL_JS = """let id = 0;
async function local(name) {
  const face = new FontFace("f" + (id++), 'local("' + name + '")');
  return face.load().then(() => true, () => false);
}
window.readLocal = async names => {
  window.result = null;
  const out = {};
  for (const n of names) out[n] = await local(n);
  window.result = out;
};
"""


def read(driver: Driver, function: str, *args: Any) -> Any:
    """Call ``window.<function>(*args)`` of the page and return what it leaves in ``window.result``."""
    driver.eval("(window.result = null, window.%s(%s), 1)" % (function, ", ".join(json.dumps(a) for a in args)))
    if not wait_until(lambda: driver.eval("window.result !== null"), 120, lambda: driver.wait_for_timeout(100)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: %s did not end on %s" % (function, driver.kind))
    return driver.eval("window.result")


def trigger(driver: Driver) -> None:
    driver.eval("(document.body.style.fontFamily = %s, document.body.offsetWidth, 1)" % json.dumps('"%s",monospace' % TRIGGER))


def load_fonts(driver: Driver) -> None:
    """Start the font loader and, on retail, require to see it start: once in each launch of the browser. A loader that ran stays run for that process, so a later call of the
    same launch (the next reading of a first launch) has no answer left to change; a new launch runs it again and is asked to show it again."""
    before = read(driver, "readLocal", LOCAL_NAMES)
    trigger(driver)
    if driver.kind != "retail" or driver.session.font_loader_ran:
        return
    if not wait_until(lambda: read(driver, "readLocal", LOCAL_NAMES) != before, 30, lambda: driver.wait_for_timeout(500)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail's answers did not change after %r" % TRIGGER)
    driver.session.font_loader_ran = True

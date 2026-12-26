"""How long after a document begins the retail Firefox of the run takes no input of the user: a preference, read from its chrome scope.

Retail is launched with Marionette's recommended prefs off: among them are the two that turn the rule off (``remote/shared/RecommendedPreferences.sys.mjs``:
``dom.input_events.security.minNumTicks`` and ``dom.input_events.security.minTimeElapsedInMS``, both 0).
"""
from __future__ import annotations

from _retail_reference import RetailDriver, RetailSession, retail_executable
from _stock_twin import RETAIL_FOCUS_PREFS

PREF = "dom.input_events.security.minTimeElapsedInMS"


def read_floor_ms(driver) -> int:
    """The value of ``PREF`` in a running retail; 0 would be a reference with the rule turned off, no control."""
    floor = driver.chrome.script("return JSON.stringify({ms: Services.prefs.getIntPref('%s')});" % PREF)["ms"]
    assert floor > 0, "BROKEN CONTROL (retail): %s is %r, the rule is off in this reference" % (PREF, floor)
    return floor


def retail_floor_ms() -> int:
    with RetailSession(retail_executable(), 1.0, prefs=RETAIL_FOCUS_PREFS) as session:
        return read_floor_ms(RetailDriver(session))

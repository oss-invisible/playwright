"""Probe only: the sizes of the windows the two looks read the long page in, retail and ours, as the test of the times opens them. Judges nothing."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

import pytest
import _lab_egress
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _stock_twin import RETAIL_FOCUS_PREFS
from _window_origin import CASES, launch_case
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _new_window

SIZES = "[innerWidth, innerHeight, outerWidth, outerHeight, screen.width, screen.height, screen.availWidth, screen.availHeight, devicePixelRatio]"
out = {}
session = RetailSession(retail_executable(), CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
with session:
    retail = RetailDriver(session)
    with _new_window(retail) as page:
        page.goto("about:blank")
        out["retail new window"] = page.eval(SIZES)
patch = pytest.MonkeyPatch()
_lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))
try:
    with launch_case(os.environ["FF"], CASE) as browser:
        page = browser.new_context().new_page()
        out["ours new_context().new_page()"] = page.evaluate(SIZES)
        page.close()
        page = browser.new_page()
        out["ours new_page()"] = page.evaluate(SIZES)
finally:
    patch.undo()
print("inner w, inner h, outer w, outer h, screen w, screen h, avail w, avail h, dpr", flush=True)
for name, sizes in out.items():
    print("SIZES %s: %s" % (name, json.dumps(sizes)), flush=True)

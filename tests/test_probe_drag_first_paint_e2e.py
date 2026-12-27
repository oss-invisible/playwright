"""Probe: does a drag right after a load lose its drag events to the input delay of a new document? Always fails, with the record in the message."""
import json

import pytest

from _drag_record import read_events
from _fission_frames import Sites, wait_frame
from _window_origin import DEADLINE_S, launch_case, wait_for
from test_a_drag_from_the_top_into_a_frame_of_another_site_e2e import FRAME, SOURCE, STEPS, TOP, TOP_DROP

pytestmark = pytest.mark.e2e

VARIANTS = (
    ("default", {}, 30),
    ("delay5000", {"dom.input_events.security.minTimeElapsedInMS": 5000}, 4),
    ("nodelay", {"dom.input_events.security.minTimeElapsedInMS": 0, "dom.input_events.security.minNumTicks": 0}, 30),
)


def one(page, sites):
    page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
    frame = wait_frame(page, sites.origin["B"], "/drop", seconds=DEADLINE_S)
    wait_for(page, lambda: frame.evaluate("() => document.readyState") == "complete")
    before = page.evaluate("() => performance.now()")
    page.mouse.move(*SOURCE)
    page.mouse.down()
    page.mouse.move(TOP_DROP[0], TOP_DROP[1], steps=STEPS)
    after = page.evaluate("() => performance.now()")
    page.mouse.up()
    wait_for(page, lambda: any(e["type"] == "dragend" for e in read_events(page)) or not any(e["type"] == "dragstart" for e in read_events(page)), 10)
    events = read_events(page)
    step = lambda e: round((e["cy"] - SOURCE[1]) / (TOP_DROP[1] - SOURCE[1]) * STEPS, 1)
    enters = [step(e) for e in events if e["type"] == "dragenter"]
    return {"before_ms": round(before), "after_ms": round(after), "start": any(e["type"] == "dragstart" for e in events),
            "enter": enters[0] if enters else None, "over": sum(e["type"] == "dragover" for e in events),
            "drop": any(e["type"] == "drop" for e in events)}


@pytest.mark.timeout(600)
def test_what_a_drag_right_after_a_load_hears(firefox_binary):
    record = {}
    with Sites() as sites:
        sites.route("A", "/page", lambda handler: TOP % sites.url("B", "/drop"))
        sites.route("B", "/drop", FRAME)
        for name, prefs, loads in VARIANTS:
            try:
                with launch_case(firefox_binary, "1920x1080-dpr1.25", extra_prefs=prefs) as browser:
                    page = browser.new_page()
                    record[name] = [one(page, sites) for _ in range(loads)]
            except Exception as e:
                record[name] = "error: %s" % str(e)[:300]
    raise AssertionError("PROBE RECORD " + json.dumps(record, separators=(",", ":")))

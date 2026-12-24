"""Diagnostic only (never merged): the case of the goto after a replace, 40 times, the events of the page in between
told by the two ways at once, localStorage and sendBeacon."""
import json, os, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))

import test_a_goto_during_a_change_of_process_is_not_aborted_e2e as case  # noqa: E402
from invisible_playwright import InvisiblePlaywright  # noqa: E402

OLD = b"const seen = name => navigator.sendBeacon("
NEW = (b"const store = name => { const key = 'seen' + location.search;"
       b" localStorage.setItem(key, (localStorage.getItem(key) || '') + name + ' '); };\n"
       b"const beacon = name => navigator.sendBeacon(")
assert case.MOVED_PAGE.count(OLD) == 1
page_source = case.MOVED_PAGE.replace(OLD, NEW).replace(b"+ name);\n", b"+ name);\nconst seen = name => { store(name); beacon(name); };\n", 1)
assert b"store(name); beacon(name)" in page_source
case.MOVED_PAGE = page_source
print(page_source.decode())

FULL = case.EVENTS_OF_A_REPLACED_PAGE
total = {"pages": 0, "ran": 0, "beacon_short": [], "storage_short": [], "failures": []}
sites = case.Sites()
try:
    for run in range(40):
        with InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], humanize=False, headless=True) as browser:
            context = browser.new_context()
            failures, seen, _, _, _ = case.rounds(context, sites)
            page = context.new_page()
            page.goto(sites.at("localhost", "/read"))
            stored = page.evaluate("() => Object.assign({}, localStorage)")
        short_b, short_s = [], []
        for (round_, delay), events in seen.items():
            kept = stored.get("seen?n=%d-%s" % (round_, delay), "").split()
            total["pages"] += 1
            total["ran"] += bool(events or kept)
            if (events or kept or delay is case.SETTLED) and len(events) != FULL:
                short_b.append([run, round_, delay, events, kept])
            if (events or kept or delay is case.SETTLED) and len(kept) != FULL:
                short_s.append([run, round_, delay, events, kept])
        total["beacon_short"] += short_b
        total["storage_short"] += short_s
        total["failures"] += failures
        print("RUN", run, "beacon short", short_b, "storage short", short_s, "failures", failures, flush=True)
finally:
    sites.close()
print("RESULT pages", total["pages"], "that ran", total["ran"])
print("RESULT beacon short", len(total["beacon_short"]), json.dumps(total["beacon_short"][:20]))
print("RESULT storage short", len(total["storage_short"]), json.dumps(total["storage_short"][:20]))
print("RESULT goto failures", len(total["failures"]), json.dumps(total["failures"][:10]))

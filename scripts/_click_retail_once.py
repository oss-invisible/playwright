"""One-off measure (hunt branch only): retail Firefox under SendInput, the retail half of test_a_mouse_has_no_pressure_as_a_real_mouse_e2e.py."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))

from _fission_frames import Sites
import test_a_mouse_has_no_pressure_as_a_real_mouse_e2e as t

os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
with Sites() as sites:
    sites.route("B", "/frame", t.FRAME)
    sites.route("A", "/page", t.PAGE.replace("@FRAME@", sites.url("B", "/frame")))
    records = t._retail(sites.url("A", "/page"))
for name, rows in records.items():
    print("GESTURE", name, len(rows))
for key, value in sorted(t._values(records).items()):
    print("VALUE", key, value)
print("WRONG", json.dumps(t._wrong(records)))
with open("click-retail.json", "w", encoding="utf-8") as out:
    json.dump(records, out)

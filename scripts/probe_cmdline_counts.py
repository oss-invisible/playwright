"""Probe, never merged: the processes of the browser without a command line in each run of the matrix, before and after the records of their births. Prints numbers only."""
import json
import pathlib
import sys

runs = before_total = after_total = failures = 0
for path in sorted(pathlib.Path(sys.argv[1]).rglob("*.json")):
    if not path.parent.name.endswith(".records"):
        continue
    record = json.loads(path.read_text(encoding="utf-8")).get("machine_resolver")
    if not record or record.get("processes") is None:
        continue
    runs += 1
    after = int(record["processes"].get("unread", 0))
    before = after + int(record.get("filled_from_births", 0))
    before_total += before
    after_total += after
    if "births_failure" in record:
        failures += 1
    if before or "births_failure" in record:
        print("%s: without a command line before %d, after %d%s" % (path.stem, before, after, ", the records could not be read" if "births_failure" in record else ""))
print("runs read: %d; processes without a command line before: %d, after: %d; runs whose records could not be read: %d" % (runs, before_total, after_total, failures))
sys.exit(0 if runs else 1)

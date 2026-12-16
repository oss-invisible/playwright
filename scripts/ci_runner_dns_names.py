"""The names a Windows runner resolves during a job, and the process that asked for each.

A diagnostic of the dual-stack lab (the input ``runner_names_diagnostic`` of .github/workflows/e2e.yml). The closed lab will send every DNS question of the machine to
its own server, with the exceptions of the names the runner itself needs (the actions, the package index, the artifact store); this tool lists those names: every name
resolved during the job that did not come from a browser (``firefox.exe``).

The trace is started by a step of the workflow (``logman``, an event tracing session of two providers into an .etl file):
  Microsoft-Windows-DNS-Client, every event (3006 is "a query was made": the name and, in the header of the event, the process id of the asker);
  Microsoft-Windows-Kernel-Process, keyword 0x10 (process start: the image name of each process created while the trace runs, so a process that has already
  exited when the trace stops still has its name).

  stop    stops the session, reads the .etl (``wevtutil qe <file> /lf:true /f:xml``), writes the json, deletes the session and the .etl.
  parse   the second half of ``stop`` on an XML file of events (``wevtutil ... /f:xml`` output); for a check without a session.

The json: ``runner`` (the names whose process is not firefox.exe; this is the list that counts), ``browser`` (those whose process is firefox.exe), and ``runner_names``,
the sorted names of the first list. Each entry: name, process (the image name; ``unknown`` when the process was already gone and was never seen starting), pids, count.
"""
from __future__ import annotations

import argparse
import collections
import json
import ntpath
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

EVENT_DNS_QUERY = 3006
EVENT_PROCESS_START = 1
BROWSER_IMAGE = "firefox.exe"
UNKNOWN = "unknown"
NS = {"e": "http://schemas.microsoft.com/win/2004/08/events/event"}


def _run(argv, check=True):
    done = subprocess.run(argv, capture_output=True, text=True, errors="replace")
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    if check and done.returncode != 0:
        raise SystemExit("%s failed with exit code %d" % (argv[0], done.returncode))
    return done


def _event_fields(event):
    system = event.find("e:System", NS)
    event_id = int(system.find("e:EventID", NS).text)
    execution = system.find("e:Execution", NS)
    header_pid = int(execution.get("ProcessID", "0")) if execution is not None else 0
    created = system.find("e:TimeCreated", NS).get("SystemTime", "")
    data = {}
    block = event.find("e:EventData", NS)
    if block is not None:
        for item in block.findall("e:Data", NS):
            data[item.get("Name", "")] = item.text or ""
    return event_id, header_pid, created, data


def _events(xml_text):
    """The events of ``wevtutil qe ... /f:xml``: a sequence of <Event> elements with no root."""
    body = re.sub(r"<\?xml[^>]*\?>", "", xml_text)
    root = ET.fromstring("<Events xmlns:x='urn:x'>%s</Events>" % body)
    return list(root)


def _live_images():
    """pid -> image name of the processes that exist now (the ones started before the trace and still running)."""
    done = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace")
    images = {}
    for line in done.stdout.splitlines():
        cells = [cell.strip('"') for cell in line.split('","')]
        if len(cells) >= 2 and cells[1].isdigit():
            images[int(cells[1])] = cells[0]
    return images


def build_report(xml_text, live_images):
    """The report of a trace. A pid is resolved to the image of the last start of that pid at or before the query (a pid is reused), else the live process of that pid, else unknown."""
    queries = []
    starts = collections.defaultdict(list)  # pid -> [(time, image)]
    for event in _events(xml_text):
        event_id, header_pid, created, data = _event_fields(event)
        if event_id == EVENT_DNS_QUERY and data.get("QueryName"):
            queries.append((created, header_pid, data["QueryName"].rstrip(".").lower()))
        elif event_id == EVENT_PROCESS_START and data.get("ImageName"):
            pid = int(data.get("ProcessID", "0"), 0)
            starts[pid].append((created, ntpath.basename(data["ImageName"]).lower()))
    for pid in starts:
        starts[pid].sort()
    count = collections.Counter()
    pids = collections.defaultdict(set)
    for created, pid, name in queries:
        image = None
        for time, started in starts.get(pid, []):
            if time <= created:
                image = started
        if image is None and pid in live_images:
            image = live_images[pid].lower()
        image = image or UNKNOWN
        count[(name, image)] += 1
        pids[(name, image)].add(pid)
    entries = [{"name": name, "process": image, "pids": sorted(pids[(name, image)]), "count": n} for (name, image), n in sorted(count.items())]
    runner = [entry for entry in entries if entry["process"] != BROWSER_IMAGE]
    browser = [entry for entry in entries if entry["process"] == BROWSER_IMAGE]
    return {"runner_names": sorted({entry["name"] for entry in runner}), "runner": runner, "browser": browser, "queries": len(queries)}


def _write(report, out):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("%d queries, %d runner names, %d browser entries -> %s" % (report["queries"], len(report["runner_names"]), len(report["browser"]), out))
    for name in report["runner_names"]:
        print("  runner: " + name)


def stop(session, etl, out):
    _run(["logman", "stop", session, "-ets"], check=False)
    _run(["logman", "delete", session, "-ets"], check=False)
    if not os.path.exists(etl):
        raise SystemExit("no trace file at %s" % etl)
    events = subprocess.run(["wevtutil", "qe", etl, "/lf:true", "/f:xml"], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    _write(build_report(events.stdout, _live_images()), out)
    os.remove(etl)  # kept when the read fails, so the trace can still be read after the job


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    two = sub.add_parser("stop")
    two.add_argument("--session", required=True)
    two.add_argument("--etl", required=True)
    two.add_argument("--out", required=True)
    three = sub.add_parser("parse")
    three.add_argument("--xml", required=True)
    three.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "stop":
        stop(args.session, args.etl, args.out)
    else:
        with open(args.xml, encoding="utf-8") as handle:
            _write(build_report(handle.read(), _live_images()), args.out)


if __name__ == "__main__":
    main()

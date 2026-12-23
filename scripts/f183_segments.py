"""F183: which stretch is longer in our engine, between the worker's post and the page's read of the placeholder.

The F125 page with performance marks, retail Firefox and our engine on the same bare profile, both under Gecko's own profiler (as f183_profile).
The implicit commit of the canvas is a runnable queued by the first draw of the worker's task, so a message the worker posts to itself from
the same task arrives right after it: its mark ("w-committed") is the first moment the worker can be seen past the commit.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import f183_no_automation as base  # noqa: E402
import f183_profile as prof  # noqa: E402

LAUNCHES = base.LAUNCHES
WORKER_MARK = '  performance.mark("w-posted");\n  postMessage("drawn");'
prof.MARK_EDITS = prof.MARK_EDITS + (
    (WORKER_MARK, WORKER_MARK + '\n  const self_ = new MessageChannel();\n  self_.port1.onmessage = () => performance.mark("w-committed");\n  self_.port2.postMessage(0);'),
)
# name of the stretch: (from mark, to mark)
STRETCHES = {
    "post to worker past its commit": ("w-posted", "w-committed"),
    "post to message in the page": ("w-posted", "p-got"),
    "worker past its commit to message in the page": ("w-committed", "p-got"),
    "message to read done": ("p-got", "p-read"),
}


def marks_per_draw(path):
    """For each w-got, in order: the first time of every mark that follows it, in ms from that w-got."""
    profile = json.loads(Path(path).read_text(encoding="utf-8"))
    seen = []

    def walk(process):
        start = process["meta"]["startTime"]
        for thread in process.get("threads", []):
            markers = thread.get("markers") or {}
            schema = markers.get("schema") or {}
            strings = thread.get("stringTable") or []
            for row in markers.get("data", []):
                data = row[schema["data"]] if len(row) > schema["data"] else None
                if strings[row[schema["name"]]] != "UserTiming" or not isinstance(data, dict):
                    continue
                name = data.get("name")
                if isinstance(name, int):
                    name = strings[name]
                at = row[schema["startTime"]]
                if at is None:
                    at = row[schema["endTime"]]
                seen.append((start + at, name))
        for child in process.get("processes", []):
            walk(child)

    walk(profile)
    seen.sort()
    draws = [at for at, name in seen if name == "w-got"]
    out = []
    for index, draw in enumerate(draws):
        end = draws[index + 1] if index + 1 < len(draws) else float("inf")
        first = {}
        for at, name in seen:
            if draw <= at < end:
                first.setdefault(name, at - draw)
        out.append(first)
    return out


def quartiles(values):
    if len(values) < 2:
        return [round(v, 3) for v in values]
    return [round(v, 3) for v in statistics.quantiles(values, n=4, method="inclusive")]


def one_launch(binary, url):
    kept = []
    prof.table = lambda path, results: kept.extend(marks_per_draw(path)) or {}
    launch = prof.one_launch(binary, url)
    return launch["results"], kept, launch["quit"]


def main() -> int:
    base.PAGE = prof.marked_page()
    server = ThreadingHTTPServer(("127.0.0.1", 0), base.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    arms = {"retail": base._retail_reference.retail_executable(), "ours-bare": os.environ["INVPW_BINARY_PATH"]}
    out, failed = {}, []
    for name, binary in arms.items():
        readings = []
        try:
            for number in range(LAUNCHES):
                results, draws, how = one_launch(binary, url)
                assert len(draws) == len(results), "%d draws in the profile, %d readings posted" % (len(draws), len(results))
                readings += [dict(marks, verdict=verdict, launch=number) for marks, verdict in zip(draws, results)]
                print("== %s launch %d: %d flipped of %d, %s quit" % (name, number, results.count("flipped"), len(results), how), flush=True)
        except Exception as error:  # the other arm is still measured; the job ends red
            failed.append(name)
            print("%s: FAILED %r" % (name, error), flush=True)
        summary = {"readings": len(readings), "flipped": sum(r["verdict"] == "flipped" for r in readings)}
        for stretch, (a, b) in STRETCHES.items():
            values = [r[b] - r[a] for r in readings if a in r and b in r]
            summary[stretch] = {"n": len(values), "quartiles_ms": quartiles(values)}
            print("%s | %s | n=%d | q1 median q3 = %s" % (name, stretch, len(values), quartiles(values)), flush=True)
        print("%s | flipped %d of %d" % (name, summary["flipped"], summary["readings"]), flush=True)
        out[name] = {"summary": summary, "readings": readings}
    server.shutdown()
    Path(os.environ.get("F125_EVIDENCE", "f183-segments.json")).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

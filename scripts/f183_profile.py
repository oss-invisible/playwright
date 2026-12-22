"""F183: what runs between the worker's drawing and the page's read, from Gecko's own profiler.

Retail Firefox and our engine on the same bare profile, the F125 page with performance marks, started with MOZ_PROFILER_STARTUP and closed cleanly so the profile is written.
Only a table is kept (thread, marker name, offsets from the draw): a profile holds paths and environment variables and is never uploaded.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import f183_no_automation as base  # noqa: E402

LAUNCHES = 3
WINDOW_MS = 40.0
MARKS = ("p-ask", "w-got", "w-posted", "p-got", "p-read")


# The page of the e2e with a performance mark at each step; the profiler records them as UserTiming markers.
MARK_EDITS = (
    ('onmessage = (ev) => {\n', 'onmessage = (ev) => {\n  performance.mark("w-got");\n'),
    ('  postMessage("drawn");', '  performance.mark("w-posted");\n  postMessage("drawn");'),
    ('  w.postMessage(off, [off]);', '  performance.mark("p-ask");\n  w.postMessage(off, [off]);'),
    ('  const message = await said;', '  const message = await said;\n  performance.mark("p-got");'),
    ('      result = classify(placeholder);\n      if (result', '      result = classify(placeholder);\n      performance.mark("p-read");\n      if (result'),
)


def marked_page():
    page = base.PAGE
    for old, new in MARK_EDITS:
        assert page.count(old) >= 1, "page changed: %r" % old
        page = page.replace(old, new)
    # the window closes a second after the server has the result, so the last markers are in the profile
    close_after = 'body: JSON.stringify({results, waits})}).then(() => setTimeout(() => window.close(), 1000));'
    assert page.count('body: JSON.stringify({results, waits})});') == 1, "page changed: the post of the result"
    return page.replace('body: JSON.stringify({results, waits})});', close_after)


def table(path, results):
    """Offsets in ms, from each w-got, of every marker of the worker and content main threads up to the read that followed."""
    profile = json.loads(Path(path).read_text(encoding="utf-8"))
    events = []

    def walk(process):
        start = process["meta"]["startTime"]
        for thread in process.get("threads", []):
            markers = thread.get("markers") or {}
            schema = markers.get("schema") or {}
            strings = thread.get("stringTable") or []
            for row in markers.get("data", []):
                name = strings[row[schema["name"]]]
                data = row[schema["data"]] if len(row) > schema["data"] else None
                label = name
                if isinstance(data, dict):
                    detail = data.get("name")
                    if isinstance(detail, int) and detail < len(strings):
                        detail = strings[detail]
                    if isinstance(detail, str):
                        label = "%s %s" % (name, detail)
                begin = row[schema["startTime"]]
                end = row[schema["endTime"]]
                at = begin if begin is not None else end
                if at is None:
                    continue
                duration = end - begin if begin and end and end > begin else 0.0
                events.append((start + at, duration, thread.get("name", "?"), label))
        for child in process.get("processes", []):
            walk(child)

    walk(profile)
    events.sort()
    draws = [e[0] for e in events if e[3].endswith(" w-got")]
    rows = {}
    reads = []
    for index, draw in enumerate(draws):
        read = next((e[0] for e in events if e[0] >= draw and e[3].endswith(" p-read")), draw + WINDOW_MS)
        verdict = results[index] if index < len(results) else "?"
        one = {"verdict": verdict, "read_ms": round(read - draw, 3), "events": []}
        for at, duration, thread, label in events:
            if not draw - 0.5 <= at <= min(read + 5.0, draw + WINDOW_MS):
                continue
            if not (thread.startswith("DOM Worker") or thread == "GeckoMain" or thread.startswith("Compositor")):
                continue
            one["events"].append([round(at - draw, 3), round(duration, 3), thread, label[:120]])
            rows.setdefault((verdict, thread, label[:120]), []).append((at - draw, duration))
        reads.append(one)
    summary = [[verdict, thread, label, len(seen), round(statistics.median(s[0] for s in seen), 3), round(statistics.median(s[1] for s in seen), 3)]
               for (verdict, thread, label), seen in rows.items()]
    summary.sort(key=lambda row: (row[0], row[4]))
    return {"draws": len(draws), "summary": summary, "reads": reads[:6]}


def close(process):
    """The page closes its window after its result, and the browser quits by itself: a clean quit writes the shutdown profile (a signal or a taskkill does not)."""
    try:
        process.wait(timeout=90)
        return "clean"
    except subprocess.TimeoutExpired:
        base.kill_tree(process)
        return "forced"


def one_launch(binary, url):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as out:
        env = base.bare_profile(profile)
        with open(Path(profile, "user.js"), "a", encoding="utf-8") as prefs:
            prefs.write('user_pref("dom.allow_scripts_to_close_windows", true);\n')
        dump = str(Path(out, "profile.json"))
        env.update(MOZ_PROFILER_STARTUP="1", MOZ_PROFILER_STARTUP_INTERVAL="1", MOZ_PROFILER_STARTUP_ENTRIES="8388608",
                   MOZ_PROFILER_STARTUP_FEATURES="js", MOZ_PROFILER_STARTUP_FILTERS="GeckoMain,DOM Worker,Compositor",
                   MOZ_PROFILER_SHUTDOWN=dump)
        base.posted.clear()
        base.arrived.clear()
        extra = ["-wait-for-browser"] if os.name == "nt" else []
        process = subprocess.Popen([binary, "-no-remote", *extra, "-profile", profile, url], env=env, start_new_session=os.name != "nt")
        try:
            assert base.arrived.wait(200), "no result posted in 200 s (exit code %s)" % process.poll()
            result = base.posted[0]
            how = close(process)
        finally:
            if process.poll() is None:
                base.kill_tree(process)
        assert Path(dump).exists(), "no profile written (%s quit)" % how
        return dict(table(dump, result["results"]), results=result["results"], quit=how)


def main() -> int:
    base.PAGE = marked_page()
    server = ThreadingHTTPServer(("127.0.0.1", 0), base.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    arms = {"retail": base._retail_reference.retail_executable(), "ours-bare": os.environ["INVPW_BINARY_PATH"]}
    out, failed = {}, []
    for name, binary in arms.items():
        try:
            launches = [one_launch(binary, url) for _ in range(LAUNCHES)]
        except Exception as error:  # the other arm is still measured; the job ends red
            failed.append(name)
            print("%s: FAILED %r" % (name, error), flush=True)
            continue
        out[name] = launches
        for number, launch in enumerate(launches):
            print("== %s launch %d: %d draws, %d flipped of %d, %s quit" % (
                name, number, launch["draws"], launch["results"].count("flipped"), len(launch["results"]), launch["quit"]), flush=True)
        for row in launches[-1]["summary"]:
            print("%s | %s | %s | %s | n=%d at=%.3f dur=%.3f" % (name, *row[:3], *row[3:]), flush=True)
    server.shutdown()
    Path(os.environ.get("F125_EVIDENCE", "f183-profile.json")).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

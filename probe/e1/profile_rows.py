"""Rows from the profile a browser writes of itself when the turns are over: the time spent with a script of the
driver (``://juggler/`` or ``://gre/modules/juggler/``) on the stack, per document, in the parent process and in the content processes.

Only numbers and ``<hash of the script's path>:<line>`` leave: never a name of a function or of a file, never a source
line. The profile stays on the machine.
"""
from __future__ import annotations

import collections
import hashlib
import json
import re

#: ``name (url:line:column)``, the location of a script frame
SCRIPT = re.compile(r"://(?:gre/modules/)?juggler/(?P<path>[^\s:()]+):(?P<line>\d+)(?::\d+)?\)?$")
#: ms before the navigation start of a document that still count for it (two clocks are compared)
MARGIN = 5.0


def key_of(path, line):
    return "%s:%s" % (hashlib.sha1(path.encode("utf-8")).hexdigest()[:8], line)


def processes(profile):
    """``profile`` and every process profile nested in it, with "is it the parent"."""
    yield profile, True
    todo = list(profile.get("processes", ()))
    while todo:
        one = todo.pop()
        yield one, False
        todo.extend(one.get("processes", ()))


def column(table, name):
    return table["schema"][name]


def juggler_of_stacks(thread):
    """For every stack of a thread: (outermost, innermost) script of the driver on it, or None."""
    strings = thread["stringTable"]
    frames = thread["frameTable"]
    at = column(frames, "location")
    of_frame = []
    for frame in frames["data"]:
        found = SCRIPT.search(strings[frame[at]])
        of_frame.append(key_of(found["path"], found["line"]) if found else None)
    stacks = thread["stackTable"]
    prefix_at, frame_at = column(stacks, "prefix"), column(stacks, "frame")
    result = []
    for stack in stacks["data"]:  # a prefix is always written before the stacks that extend it
        prefix, own = stack[prefix_at], of_frame[stack[frame_at]]
        below = None if prefix is None else result[prefix]
        if own is None:
            result.append(below)
        else:
            result.append((below[0] if below else own, own))
    return result


def seen(profile, windows):
    """One row per process of the profile: what it recorded and when, in ms from the first goto. Numbers only."""
    zero = min((w[2] for w in windows), default=0)

    def since(value, start):
        return None if value is None else round(start + value - zero, 1)

    yield {"kind": "windows", "ms": [[round(value - zero, 1) for value in w[:4]] for w in windows]}
    for one, is_parent in processes(profile):
        meta = one["meta"]
        start = meta["startTime"]
        times, frames = [], 0
        for thread in one.get("threads", ()):
            samples = thread["samples"]
            at = column(samples, "time")
            times.extend(sample[at] for sample in samples["data"])
            frames += sum(1 for text in thread["stringTable"] if SCRIPT.search(text))
        configuration = meta.get("configuration") or {}
        yield {"kind": "seen", "proc": "parent" if is_parent else "child", "threads": len(one.get("threads", ())),
               "samples": len(times), "first": since(min(times, default=None), start),
               "last": since(max(times, default=None), start), "start": since(0, start),
               "profiling_start": since(meta.get("profilingStartTime"), start),
               "shutdown": since(meta.get("shutdownTime"), start), "interval": meta.get("interval"),
               "capacity": configuration.get("capacity"), "paused": len(one.get("pausedRanges", ())),
               "driver_frames": frames}


def rows(profile, windows):
    """``windows``: one (navigation start, load, start of the goto, end of the readings, pid of the document) per
    measured document, in ms of the clock of the system."""
    documents = max(1, len(windows))
    total = collections.Counter()  # (process, "before"|"whole") -> ms
    outer = collections.Counter()  # (process, key, span) -> ms
    inner = collections.Counter()
    deltas, first_sample = [], {}
    pids = {str(w[4]) for w in windows}
    for one, is_parent in processes(profile):
        start, interval = one["meta"]["startTime"], one["meta"]["interval"]
        for thread in one.get("threads", ()):
            samples = thread["samples"]
            if not samples["data"]:
                continue
            stack_at, time_at = column(samples, "stack"), column(samples, "time")
            scripts = juggler_of_stacks(thread)
            process = "parent" if is_parent else "page" if str(thread.get("pid")) in pids else "other"
            previous = None
            for sample in samples["data"]:
                time = sample[time_at]
                delta = interval if previous is None else time - previous
                previous = time
                moment = start + time
                first_sample[process] = min(first_sample.get(process, moment), moment)
                spans = []
                for began, loaded, asked, read, _ in windows:
                    if asked <= moment <= read:
                        spans.append("whole")
                        if began - MARGIN <= moment <= loaded:
                            spans.append("before")
                        break
                if not spans:
                    continue
                deltas.append(delta)
                stack = sample[stack_at]
                if stack is None or scripts[stack] is None:
                    continue
                weight = min(delta, 4 * interval)
                for span in spans:
                    total[process, span] += weight
                    outer[process, scripts[stack][0], span] += weight
                    inner[process, scripts[stack][1], span] += weight
    deltas.sort()
    asked = min((w[2] for w in windows), default=0)
    yield {"kind": "coverage", "documents": len(windows), "samples_in_windows": len(deltas),
           "median_delta": round(deltas[len(deltas) // 2], 3) if deltas else None,
           "buffer_reaches_back": {name: moment <= asked for name, moment in sorted(first_sample.items())}}
    for process in ("parent", "page", "other"):
        yield {"kind": "profile", "proc": process, "before": round(total[process, "before"] / documents, 3),
               "whole": round(total[process, "whole"] / documents, 3)}
    for kind, counted in (("handler", outer), ("self", inner)):
        for process in ("parent", "page", "other"):
            keys = sorted((k for p, k, span in counted if p == process and span == "whole"),
                          key=lambda k: (-counted[process, k, "before"], -counted[process, k, "whole"], k))
            for key in keys[:12]:
                yield {"kind": kind, "proc": process, "key": key,
                       "before": round(counted[process, key, "before"] / documents, 3),
                       "whole": round(counted[process, key, "whole"] / documents, 3)}


def loads(text):
    """``(profile, rows)``. A text that is not one JSON value is told in numbers only (where the reading stopped and the
    codes of the characters there), then read as far as it goes."""
    try:
        return json.loads(text), []
    except json.JSONDecodeError as error:
        broken = {"kind": "broken", "msg": error.msg, "at": error.pos, "of": len(text),
                  "chars": [ord(c) for c in text[max(error.pos - 1, 0):error.pos + 2]],
                  "last": [ord(c) for c in text.rstrip()[-2:]]}
    try:  # a control character inside a string
        return json.loads(text, strict=False), [dict(broken, read="lenient")]
    except json.JSONDecodeError:
        pass
    # the parent writes itself first and then, one after the other, the processes that had left
    nested = re.search(r'"processes"\s*:\s*\[', text)
    try:
        profile = json.loads(text[:nested.end()] + "]}", strict=False) if nested else None
    except json.JSONDecodeError:
        profile = None
    if profile is None:
        return {"meta": {"startTime": 0, "interval": 1}, "threads": [], "processes": []}, [dict(broken, read="none")]
    decoder, at, separator = json.JSONDecoder(strict=False), nested.end(), re.compile(r"[\s,]*")
    while True:
        at = separator.match(text, at).end()
        try:
            one, at = decoder.raw_decode(text, at)
        except json.JSONDecodeError:
            break
        profile["processes"].append(one)
    return profile, [dict(broken, read="parts", processes=len(profile["processes"]), up_to=at)]


def read(path, windows):
    with open(path, encoding="utf-8", errors="replace") as handle:
        profile, told = loads(handle.read())
    return told + list(seen(profile, windows)) + list(rows(profile, windows))

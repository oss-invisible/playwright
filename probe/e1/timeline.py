"""The time between the end of the answer and DOMContentLoaded of one document, in order, on the main thread of its
process and of the parent: the markers of the profiler and what each sample had on the stack, arm by arm.

Only numbers, public names of Gecko and ``<hash of a script's path>:<line>`` leave. A name is told only if the profile
of Mozilla's release has it too; any other name leaves as ``x-<hash>``. The profile stays on the machine.
"""
from __future__ import annotations

import collections
import hashlib
import json
import re

#: a frame of a script: ``name (url:line:column)``, or ``url:line:column``
SCRIPT = re.compile(r"(?P<url>(?:https?|chrome|resource|moz-src|moz-extension|file|data|blob|about):[^\s()]*?)"
                    r":(?P<line>\d+)(?::\d+)?\)?$")
ADDRESS = re.compile(r"\b[a-z][a-z+.-]*://\S+|\b(?:about|data|blob):\S+|0x[0-9a-fA-F]+")
#: the fields of a marker that are told
FIELDS = ("messageType", "eventType", "actor", "name", "direction", "phase", "side", "sync")
ARMS_WITH_PUBLIC_NAMES = ("retail",)
FASTEST = 3
CHUNK = 25
#: the reasons of a garbage collection are names of an enumeration of Firefox
REASON = re.compile(r"^[A-Z0-9_]+$")
#: the feature jsallocations records one object allocated in a hundred
SAMPLED = 100
#: whose code asked for an allocation, the first that has a frame on its stack
ORIGINS = ("driver", "marionette", "page", "chrome", "native")
ALLOCATION = "JS allocation"


def short(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def clean(text):
    return ADDRESS.sub("<a>", str(text))


def processes(profile):
    todo = [profile]
    while todo:
        one = todo.pop()
        yield one
        todo.extend(one.get("processes", ()))


def column(table, name):
    return table["schema"].get(name)


class Names:
    """The names a public Firefox has: everything else is told as a hash."""

    def __init__(self):
        self.known = set()

    def learn(self, profile):
        for one in processes(profile):
            for thread in one.get("threads", ()):
                for text in thread["stringTable"]:
                    if not SCRIPT.search(text):
                        self.known.add(clean(text))
                for _, _, _, data in markers(one, thread):
                    self.known.update(clean(data[key]) for key in FIELDS if isinstance(data.get(key), str))

    def tell(self, text):
        text = clean(text)
        return text[:80] if text in self.known else "x-" + short(text)


def markers(process, thread):
    """``(start, end, name, data)`` of every marker of a thread, in ms of the clock of the system. An instant has no end."""
    table = thread["markers"]
    base = process["meta"]["startTime"]
    strings = thread["stringTable"]
    name_at, start_at, end_at, phase_at, data_at = (column(table, n) for n in ("name", "startTime", "endTime", "phase", "data"))
    for item in table["data"]:
        phase = item[phase_at]
        start, end = item[start_at], item[end_at]
        if phase == 3:
            start, end = end, None
        elif phase != 1:
            end = None
        data = item[data_at] if data_at is not None and len(item) > data_at else None
        yield (base + start, None if end is None else base + end, strings[item[name_at]],
               data if isinstance(data, dict) else {})


def script(url, line):
    """What a frame of a script is told as."""
    if url.startswith(("http://", "https://")):
        return "page:%s" % line
    if "://juggler/" in url or "://gre/modules/juggler/" in url:
        return "driver:%s:%s" % (short(url.split("juggler/", 1)[1]), line)
    if url.startswith("chrome://remote/"):
        return "marionette"
    return "chrome:%s:%s" % (short(url), line)


def stacks_of(process, thread, names):
    """For every stack of a thread: (category, innermost label, innermost script)."""
    strings = thread["stringTable"]
    frames = thread["frameTable"]
    at, category_at = column(frames, "location"), column(frames, "category")
    categories = [c["name"] for c in process["meta"]["categories"]]
    of_frame = []
    for frame in frames["data"]:
        text = strings[frame[at]]
        found = SCRIPT.search(text)
        number = frame[category_at] if category_at is not None and len(frame) > category_at else None
        of_frame.append((None if number is None else categories[number],
                         None if found else names.tell(text),
                         script(found["url"], found["line"]) if found else None))
    stacks = thread["stackTable"]
    prefix_at, frame_at = column(stacks, "prefix"), column(stacks, "frame")
    result = []
    for stack in stacks["data"]:  # a prefix is always written before the stacks that extend it
        prefix, own = stack[prefix_at], of_frame[stack[frame_at]]
        below = (None, None, None) if prefix is None else result[prefix]
        result.append(tuple(mine if mine is not None else under for mine, under in zip(own, below)))
    return result


def samples(process, thread, names, begin, end):
    """``(time, ms it stands for, (category, label, script))`` of the samples between ``begin`` and ``end``."""
    table = thread["samples"]
    stack_at, time_at = column(table, "stack"), column(table, "time")
    stacks = stacks_of(process, thread, names)
    base, interval = process["meta"]["startTime"], process["meta"]["interval"]
    previous = None
    for sample in table["data"]:
        time = base + sample[time_at]
        delta = interval if previous is None else time - previous
        previous = time
        if begin <= time <= end:
            stack = sample[stack_at]
            yield time, min(delta, 4 * interval), (None, None, None) if stack is None else stacks[stack]


def segments(taken, zero):
    """Equal samples in a row: ``[ms from zero, ms, category, label, script]``."""
    rows = []
    for time, delta, what in taken:
        if rows and tuple(rows[-1][2:]) == what:
            rows[-1][1] += delta
        else:
            rows.append([time - zero - delta, delta, *what])
    return [[round(row[0], 2), round(row[1], 2), *row[2:]] for row in rows]


def marker_rows(process, thread, names, begin, end, zero):
    rows = []
    for start, stop, name, data in markers(process, thread):
        if name == ALLOCATION or start > end or (stop if stop is not None else start) < begin:
            continue
        told = names.tell(name)
        extra = {}
        if data.get("type") == "Network":
            told = "Network"
            extra = {"status": str(data.get("status", "")),
                     "doc": str(data.get("URI", "")).split("?")[0].endswith("/page")}
        else:
            for key in FIELDS:
                value = data.get(key)
                if isinstance(value, bool):
                    extra[key] = value
                elif isinstance(value, str):
                    extra[key] = names.tell(value)
        nursery = data.get("nursery")
        if isinstance(nursery, dict):       # why a minor collection ran, and how much it found
            reason = str(nursery.get("reason", ""))
            if reason:
                extra["reason"] = reason if REASON.match(reason) else names.tell(reason)
            for key in ("bytes_used", "bytes_tenured", "cells_tenured"):
                if str(nursery.get(key, "")).isdigit():
                    extra[key] = int(nursery[key])
        rows.append([round(start - zero, 3), None if stop is None else round(stop - start, 3), told, extra])
    return sorted(rows, key=lambda row: row[0])


def threads_of(profile, pid):
    """``(process, thread)`` of the main thread of the process ``pid``, or of the parent when ``pid`` is None."""
    if pid is None:
        return next(((profile, thread) for thread in profile["threads"] if thread.get("name") == "GeckoMain"), None)
    for one in processes(profile):
        for thread in one.get("threads", ()):
            if str(thread.get("pid")) == str(pid) and thread.get("name") == "GeckoMain":
                return one, thread
    return None


def moments(process, thread, asked, read):
    """(start of the navigation, start of DOMContentLoaded) of the document asked for between ``asked`` and ``read``."""
    found = sorted((start, name) for start, _, name, _ in markers(process, thread) if asked - 5 <= start <= read + 5)
    began = next((time for time, name in found if name == "Navigation::Start"), None)
    if began is None:
        return None, None
    return began, next((time for time, name in found if name == "DOMContentLoaded" and time >= began), None)


def origins(thread):
    """For every stack of a thread: (place in ORIGINS, the innermost script of that origin)."""
    strings = thread["stringTable"]
    frames = thread["frameTable"]
    at = column(frames, "location")
    of_frame = []
    for frame in frames["data"]:
        found = SCRIPT.search(strings[frame[at]])
        told = script(found["url"], found["line"]) if found else None
        of_frame.append((len(ORIGINS) - 1 if told is None else ORIGINS.index(told.split(":")[0]), told))
    stacks = thread["stackTable"]
    prefix_at, frame_at = column(stacks, "prefix"), column(stacks, "frame")
    result = []
    for stack in stacks["data"]:
        prefix, own = stack[prefix_at], of_frame[stack[frame_at]]
        below = None if prefix is None else result[prefix]
        result.append(own if below is None or own[0] <= below[0] else below)
    return result


def allocations(loads):
    """What was allocated on the page's main thread, per load: from the end of the answer to DOMContentLoaded, and the
    whole cycle from the DOMContentLoaded before. Bytes are estimated from the sample: objects only, not strings."""
    totals = {window: [collections.Counter(), collections.Counter(), collections.Counter(), 0, 0] for window in ("answer", "cycle")}
    of_thread = {}
    for load in loads:
        process, thread = load["found"]
        if id(thread) not in of_thread:
            recorded = list(markers(process, thread))
            of_thread[id(thread)] = (origins(thread), recorded)
        origin_of, recorded = of_thread[id(thread)]
        before = max((start for start, _, name, _ in recorded if name == "DOMContentLoaded" and start < load["began"]),
                     default=None)
        for window, begin in (("answer", load["zero"]), ("cycle", before)):
            if begin is None:
                continue
            bytes_of, samples_of, leaves, _, _ = totals[window]
            totals[window][3] += 1
            for start, _, name, data in recorded:
                if not begin < start <= load["loaded"]:
                    continue
                if name == "GCMinor":
                    totals[window][4] += 1
                if name != ALLOCATION or not str(data.get("size", "")).isdigit():
                    continue
                try:
                    stack = data["stack"]["samples"]
                    index = stack["data"][0][stack["schema"]["stack"]]
                    who, leaf = origin_of[index]
                except (KeyError, IndexError, TypeError):
                    who, leaf = len(ORIGINS) - 1, None
                size = int(data["size"]) * SAMPLED
                bytes_of[who, bool(data.get("inNursery"))] += size
                samples_of[who] += 1
                leaves[leaf or ORIGINS[who]] += size
    for window, (bytes_of, samples_of, leaves, count, minor) in totals.items():
        if not count:
            continue
        yield {"kind": "alloc", "window": window, "of": count, "minor": round(minor / count, 2),
               "rows": [[origin, round(bytes_of[who, True] / count / 1024, 1), round(bytes_of[who, False] / count / 1024, 1),
                         samples_of[who]] for who, origin in enumerate(ORIGINS)]}
        yield {"kind": "alloc_top", "window": window,
               "rows": [[leaf, round(size / count / 1024, 1)] for leaf, size in leaves.most_common(20)]}


def rows(profile, windows, names):
    """``windows``: one (start of the goto, end of the readings, pid of the document, navigation timing) per measured
    document."""
    loads, missed = [], 0
    for number, (asked, read, pid, timing) in enumerate(windows):
        found = threads_of(profile, pid)
        began, loaded = moments(*found, asked, read) if found else (None, None)
        if loaded is None:
            missed += 1
            continue
        zero = began + timing["responseEnd"]
        loads.append({"number": number, "found": found, "began": began, "loaded": loaded, "zero": zero,
                      "dcl": loaded - zero, "timing": timing})
    yield {"kind": "coverage", "documents": len(windows), "found": len(loads), "missed": missed}
    if not loads:
        return
    # every load of the arm, from the end of the answer to DOMContentLoaded
    by_marker, by_stack = collections.defaultdict(lambda: [0, 0.0]), collections.Counter()
    for load in loads:
        for _, duration, name, extra in marker_rows(*load["found"], names, load["zero"], load["loaded"], load["zero"]):
            key = " ".join([name] + [str(extra[k]) for k in ("messageType", "eventType", "actor", "name", "direction", "reason")
                                     if k in extra])
            by_marker[key][0] += 1
            by_marker[key][1] += duration or 0.0
        for _, delta, what in samples(*load["found"], names, load["zero"], load["loaded"]):
            by_stack[what] += delta
    count = len(loads)
    yield {"kind": "mean", "of": count, "dcl": round(sum(l["dcl"] for l in loads) / count, 3)}
    table = sorted(([name, round(n / count, 2), round(ms / count, 3)] for name, (n, ms) in by_marker.items()),
                   key=lambda row: (-row[2], -row[1], row[0]))
    for at in range(0, min(len(table), 100), CHUNK):
        yield {"kind": "mean_markers", "rows": table[at:at + CHUNK]}
    table = sorted(([*what, round(ms / count, 3)] for what, ms in by_stack.items()), key=lambda row: -row[3])
    for at in range(0, min(len(table), 100), CHUNK):
        yield {"kind": "mean_stacks", "rows": table[at:at + CHUNK]}
    yield from allocations(loads)
    for rank, load in enumerate(sorted(loads, key=lambda l: l["dcl"])[:FASTEST]):
        head = {"rank": rank, "load": load["number"]}
        yield dict(head, kind="load", dcl=round(load["dcl"], 3),
                   navigation_to_dcl=round(load["loaded"] - load["began"], 3), timing=load["timing"])
        parent = threads_of(profile, None)
        for where, found in (("page", load["found"]), ("parent", parent)):
            if found is None:
                continue
            begin, end = load["began"] - 0.5, load["loaded"] + 0.3
            lines = marker_rows(*found, names, begin, end, load["zero"])[:600]
            for at in range(0, len(lines), CHUNK):
                yield dict(head, kind="markers", where=where, rows=lines[at:at + CHUNK])
            lines = segments(samples(*found, names, begin, end), load["zero"])[:600]
            for at in range(0, len(lines), CHUNK):
                yield dict(head, kind="segments", where=where, rows=lines[at:at + CHUNK])


def loads(text):
    """``(profile, rows)``. A text that is not one JSON value is told in numbers only."""
    try:
        return json.loads(text, strict=False), []
    except json.JSONDecodeError as error:
        return None, [{"kind": "broken", "at": error.pos, "of": len(text)}]


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return loads(handle.read())

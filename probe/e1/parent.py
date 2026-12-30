"""Who spends the main thread of the parent, and of the page's process, from the start of a navigation to the end of its
``load``: per function of a script and per label of Gecko, the mean of every load of an arm.

Only numbers, names a Firefox from Mozilla has in its profile too, and ``<hash of a script's path>:<line>`` leave
(``timeline.Names``, ``timeline.script``). The profile stays on the machine.

Every busy sample is in one bucket and in one only, so the buckets add up to the thread's busy time: the innermost
function of the driver on its stack (with all it calls), or, with none, the innermost frame.
"""
from __future__ import annotations

import collections

import timeline

CHUNK = 20
TOP = 120
UNDER = 30


def stacks_of(process, thread, names):
    """For every stack of a thread, root first: the tuple of its frames, and its category."""
    strings = thread["stringTable"]
    frames = thread["frameTable"]
    at, category_at = timeline.column(frames, "location"), timeline.column(frames, "category")
    categories = [c["name"] for c in process["meta"]["categories"]]
    of_frame = []
    for frame in frames["data"]:
        text = strings[frame[at]]
        found = timeline.SCRIPT.search(text)
        number = frame[category_at] if category_at is not None and len(frame) > category_at else None
        of_frame.append((timeline.script(found["url"], found["line"]) if found else names.tell(text),
                         None if number is None else categories[number]))
    stacks = thread["stackTable"]
    prefix_at, frame_at = timeline.column(stacks, "prefix"), timeline.column(stacks, "frame")
    result = []
    for stack in stacks["data"]:            # a prefix is always written before the stacks that extend it
        prefix, (name, category) = stack[prefix_at], of_frame[stack[frame_at]]
        below, under = ((), None) if prefix is None else result[prefix]
        result.append((below + (name,), category if category is not None else under))
    return result


class Sum:
    """What the windows of one arm and one kind of load spent on one thread."""

    def __init__(self):
        self.busy = 0.0
        self.category, self.bucket = collections.Counter(), collections.Counter()
        self.own, self.total, self.entry = collections.Counter(), collections.Counter(), collections.Counter()
        self.under = collections.Counter()
        self.label_self, self.label_total = collections.Counter(), collections.Counter()

    def add(self, frames, category, delta):
        if category == "Idle" or not frames:
            return
        self.busy += delta
        self.category[category or "?"] += delta
        ours = [i for i, name in enumerate(frames) if name.startswith("driver:")]
        if ours:
            first, last = ours[0], ours[-1]
            self.bucket[frames[last]] += delta
            self.own[frames[last]] += delta
            for name in {frames[i] for i in ours}:
                self.total[name] += delta
            self.entry[frames[first], frames[first - 1] if first else "(root)"] += delta
            below = [name for name in frames[last + 1:]]
            self.under[frames[last], below[-1] if below else "(own code)"] += delta
        else:
            self.bucket[frames[-1]] += delta
        labels = [name for name in frames if not name.startswith(("driver:", "chrome:", "page:"))]
        if labels:
            self.label_self[labels[-1]] += delta
        for name in set(labels):
            self.label_total[name] += delta


def take(into, process, thread, names, stacks, begin, end):
    table = thread["samples"]
    stack_at, time_at = timeline.column(table, "stack"), timeline.column(table, "time")
    base, interval = process["meta"]["startTime"], process["meta"]["interval"]
    previous = None
    for sample in table["data"]:
        time = base + sample[time_at]
        delta = interval if previous is None else time - previous
        previous = time
        if begin <= time <= end and sample[stack_at] is not None:
            into.add(*stacks[sample[stack_at]], min(delta, 4 * interval))


def chunks(kind, head, rows):
    for at in range(0, len(rows), CHUNK):
        yield dict(head, kind=kind, rows=rows[at:at + CHUNK])


def tables(head, sum_, count):
    def mean(value):
        return round(value / count, 3)

    yield from chunks("pbucket", head, [[name, mean(ms)] for name, ms in sum_.bucket.most_common(TOP)])
    yield from chunks("pfunc", head, [[name, mean(sum_.own[name]), mean(ms)] for name, ms in sum_.total.most_common(TOP)])
    yield from chunks("pentry", head, [[entry, caller, mean(ms)] for (entry, caller), ms in sum_.entry.most_common(60)])
    first = {name for name, _ in sum_.own.most_common(UNDER)}
    yield from chunks("punder", head, [[name, label, mean(ms)] for (name, label), ms in sum_.under.most_common()
                                       if name in first][:TOP])
    yield from chunks("plabel", head, [[name, mean(sum_.label_self[name]), mean(ms)]
                                       for name, ms in sum_.label_total.most_common(TOP)])


def rows(profile, windows, names):
    """``windows``: one (start of the goto, end of the readings, pid of the document, navigation timing, which load) per
    measured load."""
    of_thread, sums = {}, {}
    loads = collections.defaultdict(list)
    seen, missed = set(), 0
    parent = timeline.threads_of(profile, None)
    for asked, read, pid, timing, which in windows:
        found = timeline.threads_of(profile, pid)
        began = timeline.moments(*found, asked, read)[0] if found else None
        if began is None or parent is None:
            missed += 1
            continue
        end = began + timing["loadEventEnd"]
        loads[which].append({"load": timing["loadEventEnd"], "dcl": timing["domContentLoadedEventStart"],
                             "new": pid not in seen})
        seen.add(pid)
        for where, (process, thread) in (("parent", parent), ("page", found)):
            if id(thread) not in of_thread:
                of_thread[id(thread)] = stacks_of(process, thread, names)
            take(sums.setdefault((which, where), Sum()), process, thread, names, of_thread[id(thread)], began, end)
    contents = sum(1 for one in timeline.processes(profile) for thread in one.get("threads", ())
                   if thread.get("name") == "GeckoMain") - 1
    yield {"kind": "pcover", "documents": len(windows), "missed": missed, "content_processes": contents,
           "pids_of_the_documents": len(seen)}
    for which, taken in loads.items():
        count = len(taken)
        for where in ("parent", "page"):
            sum_ = sums[which, where]
            head = {"which": which, "where": where}
            yield dict(head, kind="pmean", of=count, load=round(sum(l["load"] for l in taken) / count, 3),
                       dcl=round(sum(l["dcl"] for l in taken) / count, 3), new_process=sum(l["new"] for l in taken),
                       busy=round(sum_.busy / count, 3),
                       categories={name: round(ms / count, 3) for name, ms in sum_.category.most_common(14)})
            yield from tables(head, sum_, count)

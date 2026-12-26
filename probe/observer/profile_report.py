"""Probe (branch only): the milliseconds of Juggler's JavaScript on the main thread of the parent process, by function, from a Gecko profile.

    python probe/observer/profile_report.py <profile json>

A sample counts as ``interval`` ms. ``self`` goes to the deepest Juggler frame of the stack (native and Gecko frames below it count there); ``total`` to every Juggler function on the stack.
"""
import json
import sys
from collections import Counter


def rows(table):
    return table["schema"], table["data"]


def main(path):
    profile = json.load(open(path, encoding="utf-8", errors="replace"))
    interval = profile["meta"]["interval"]
    threads = [t for t in profile["threads"] if t.get("name") == "GeckoMain"]
    own, total, any_juggler, running, samples = Counter(), Counter(), 0, 0, 0
    for thread in threads:
        strings = thread.get("stringTable") or profile.get("shared", {}).get("stringArray")
        sample_schema, sample_data = rows(thread["samples"])
        stack_schema, stacks = rows(thread["stackTable"])
        frame_schema, frames = rows(thread["frameTable"])
        cache = {}

        def chain(stack):
            """The Juggler locations of a stack, deepest first."""
            if stack is None:
                return ()
            if stack not in cache:
                row = stacks[stack]
                name = strings[frames[row[stack_schema["frame"]]][frame_schema["location"]]]
                above = chain(row[stack_schema["prefix"]])
                cache[stack] = ((name,) + above) if "juggler" in name else above
            return cache[stack]

        sys.setrecursionlimit(20000)
        for sample in sample_data:
            samples += 1
            cpu_at = sample_schema.get("threadCPUDelta")
            cpu = sample[cpu_at] if cpu_at is not None and cpu_at < len(sample) else None
            if cpu is None or cpu > 0:
                running += 1
            found = chain(sample[sample_schema["stack"]])
            if found:
                any_juggler += 1
                own[found[0]] += 1
                for name in set(found):
                    total[name] += 1
    print("interval %s ms, %d samples, thread on a CPU in %.0f ms, with a Juggler frame %.0f ms" % (interval, samples, running * interval, any_juggler * interval))
    print("| self ms | total ms | function |")
    for name, count in own.most_common(30):
        print("| %.1f | %.1f | %s |" % (count * interval, total[name] * interval, name))


if __name__ == "__main__":
    main(sys.argv[1])

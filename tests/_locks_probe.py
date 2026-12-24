"""Probe (not a test): who still holds Python locks (a Semaphore handle each on Windows) after launches, pages and contexts."""
import collections
import gc
import os
import threading

import psutil
from invisible_core import process as core_process

import _load

LOCKS = {type(threading.Lock()), type(threading.RLock())}


def named(o):
    t = type(o)
    return "%s.%s" % (t.__dict__.get("__module__", "?"), t.__name__)


def owners():
    """Every live lock, named by the nearest instance (type.attribute path) that reaches it; and the instances by type."""
    gc.collect()
    roots = gc.get_objects()
    seen = {id(roots), id(LOCKS)}
    locks = collections.Counter()
    types = collections.Counter(named(o) for o in roots)
    found = set()
    for root in roots:
        if isinstance(root, (dict, list, tuple, set)) or type(root).__name__ in ("frame", "function", "cell", "module", "type"):
            continue
        stack = [(root, named(root), 0)]
        local = {id(root)}
        while stack:
            obj, path, depth = stack.pop()
            if isinstance(obj, dict):
                items = [(k if isinstance(k, str) else "?", v) for k, v in list(obj.items())]
            else:
                items = [("", r) for r in gc.get_referents(obj)]
            for name, value in items:
                if type(value) in LOCKS:
                    if id(value) not in found:
                        found.add(id(value))
                        locks[path + ("[%s]" % name if name else "")] += 1
                elif depth < 4 and id(value) not in local and isinstance(value, (dict, list, tuple, set, collections.deque)):
                    local.add(id(value))
                    stack.append((value, path + ("[%s]" % name if name else ""), depth + 1))
    for o in roots:
        if isinstance(o, (dict, list)):
            for v in (list(o.values()) if isinstance(o, dict) else o):
                if type(v) in LOCKS and id(v) not in found:
                    found.add(id(v))
                    keys = sorted(str(k) for k in o)[:6] if isinstance(o, dict) else []
                    locks["loose " + type(o).__name__ + " " + ",".join(keys)] += 1
    return locks, types


def report(label, n, before, after, handles):
    print("== %s: %d actions, process handles %+d, python locks found %+d" % (label, n, handles, sum(after[0].values()) - sum(before[0].values())), flush=True)
    for name, count in (after[0] - before[0]).most_common(30):
        print("   lock %+d %s" % (count, name))
    for name, count in (after[1] - before[1]).most_common(30):
        print("   type %+d %s" % (count, name))
    print("   registry %d %s" % (len(core_process._registry), [[t.closed for t in v] for v in core_process._registry.values()]), flush=True)


def measured(label, n, one):
    for _ in range(3):
        one()
    me = psutil.Process()
    before, h0 = owners(), me.num_handles()
    for _ in range(n):
        one()
    _load._wait_for_the_reapers()
    after, h1 = owners(), me.num_handles()
    report(label, n, before, after, h1 - h0)


def use(launch):
    def one_launch():
        with launch() as browser:
            _load.context_cycle(browser, base)

    measured("launches", 8, one_launch)
    measured("launches again", 8, one_launch)
    with launch() as browser:
        measured("contexts", 16, lambda: _load.context_cycle(browser, base))
        context = browser.new_context()

        def one_page():
            page = context.new_page()
            _load.visit(page, base)
            page.close()

        measured("pages", 16, one_page)
    return None


if __name__ == "__main__":
    core_process.CLOSED_KEPT = 2
    with _load.Site() as base:
        for side in ("ours", "stock"):
            print("######## " + side, flush=True)
            _load.on_side(side, os.environ["INVPW_BINARY_PATH"], use)

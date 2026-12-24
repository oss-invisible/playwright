"""Probe (not for merge): which Python locks stay alive after N launches, who created them and who holds them."""
import _thread
import gc
import os
import sys
import threading
import traceback
import weakref
from collections import Counter

made = []


def _traced(original):
    def make(*args, **kwargs):
        lock = original(*args, **kwargs)
        made.append((weakref.ref(lock), "".join(traceback.format_stack(limit=9)[:-1])))
        return lock

    return make


_alloc = _traced(_thread.allocate_lock)
_thread.allocate_lock = _alloc
threading.Lock = _alloc
threading._allocate_lock = _alloc
threading._CRLock = _traced(threading._CRLock)

import _load  # noqa: E402

N = 8


def _short(stack):
    lines = [line.strip().split("\n")[0] for line in stack.split("\n  File ") if line.strip()]
    return " < ".join(line.replace('File ', '').split("site-packages")[-1][-70:] for line in reversed(lines[-6:]))


def _name(obj):
    if isinstance(obj, dict):
        for module in list(sys.modules.values()):
            if getattr(module, "__dict__", None) is obj:
                return "module " + module.__name__
        return "dict"
    return "%s.%s" % (type(obj).__module__, type(obj).__qualname__)


def _chain(obj, skip, depth=8):
    out, seen = [], set(skip) | {id(obj), id(sys._getframe())}
    for _ in range(depth):
        found = None
        for ref in gc.get_referrers(obj):
            if id(ref) in seen or type(ref).__name__ in ("frame", "list_iterator") or ref is made or ref is globals():
                continue
            found = ref
            break
        if found is None:
            break
        seen.add(id(found))
        label = _name(found)
        if isinstance(found, dict):
            label += "[%s]" % ",".join(str(k) for k, v in list(found.items()) if v is obj)[:60]
        out.append(label)
        if label.startswith("module "):
            break
        obj = found
    return " <- ".join(out) or "nothing gc-tracked"


def _semaphores():
    if os.name != "nt":
        return 0
    import _handles_nt

    return sum(1 for handle in _handles_nt.handles() if "Semaphore" in handle)


def _collect():
    _load._wait_for_the_reapers()
    for _ in range(3):
        gc.collect()


def main():
    binary = os.environ["INVPW_BINARY_PATH"]
    with _load.Site() as base:

        def session(launch):
            def one():
                with launch() as browser:
                    _load.context_cycle(browser, base)

            one()
            one()
            _collect()
            start, before = len(made), _semaphores()
            for _ in range(N):
                one()
            _collect()
            return start, before, _semaphores()

        for side in ("ours", "stock"):
            start, before, after = _load.on_side(side, binary, session)
            _collect()
            alive = [(ref, stack) for ref, stack in made[start:] if ref() is not None]
            print("=== %s: %d launches, semaphore handles %d -> %d, python locks made %d, still alive %d" % (
                side, N, before, after, len(made) - start, len(alive)), flush=True)
            groups = Counter(_short(stack) for _lock, stack in alive)
            for where, count in groups.most_common(20):
                weak = None
                for ref, stack in alive:
                    if _short(stack) == where:
                        weak = ref
                        break
                print("  %3d  made at %s" % (count, where))
                print("       held by %s" % _chain(weak(), {id(alive)}))
            from invisible_core import process

            print("    registry: %d tokens" % len(process._registry), flush=True)
            process._registry.clear()
            _collect()
            print("=== %s: after clearing process._registry: semaphore handles %d, still alive %d" % (
                side, _semaphores(), sum(1 for ref, _stack in alive if ref() is not None)), flush=True)
            del alive


if __name__ == "__main__":
    main()

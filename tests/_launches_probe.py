"""Probe (not for merge): the launches case of the long-session test itself, with who made the locks still held, before and after
the core's registry of closed launches is emptied."""
import os
from collections import Counter

import _lock_probe as probe
import _load
import test_length_of_a_session_e2e as case


def main():
    binary = os.environ["INVPW_BINARY_PATH"]
    with _load.Site() as base:

        def session(launch):
            def one():
                with launch() as browser:
                    _load.context_cycle(browser, base)

            one()
            start, before = len(probe.made), _load.sample()
            for _ in range(case.LAUNCHES):
                one()
            after = _load.sample()
            alive = [(ref, stack) for ref, stack in probe.made[start:] if ref() is not None]
            grown = _load.growth(before, after, 1)
            print("held after %d launches, new names: %s; python locks still alive %d" % (case.LAUNCHES, grown["new"], len(alive)))
            for where, count in Counter(probe._short(stack) for _ref, stack in alive).most_common(20):
                print("  %3d  made at %s" % (count, where))
            from invisible_core import process

            process._registry.clear()
            print("after clearing process._registry, new names: %s; python locks still alive %d" % (
                _load.growth(before, _load.sample(), 1)["new"], sum(1 for ref, _stack in alive if ref() is not None)), flush=True)
            return None

        for side in ("ours", "ours"):
            _load.on_side(side, binary, session)


if __name__ == "__main__":
    main()

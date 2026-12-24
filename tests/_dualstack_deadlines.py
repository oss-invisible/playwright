"""The verification of the deadline of the launch and of the opening of a context: how long ours took to launch and to give a context its own road, against the deadline the core declares for the measurement of the exit,
with retail behind the same double, in the same job, as the meter of the load of the machine. The row ``("_dualstack_deadlines", "verify_launch_deadline")`` of ``_dualstack_matrix.OUTCOME_VERIFICATIONS``.

WHAT IT PROVES. Two cases of the field, each a defect of the core of b2d31a1 that no outcome showed, because the page loaded in the end. Both are read on the launch:

* the case of 62 seconds (cell ``gateway-several-addresses``): the gateway's name had several addresses and b2d31a1 sent the same held CONNECT again to each of them. The value expected on b2d31a1 comes from that retry on each of the
  ten addresses of the double (``_proxy_class_several_addresses.ADDRESSES``), not from a measured number; as an example of the calculation, ``L`` 34, ``R`` 3, ``T`` 15 is red (``L - R`` = 31 s, over ``T``);
* the case 525 (cell ``http-525-late``): the gateway answers 525 after about ten seconds, and b2d31a1 read the reply at five seconds.
The third case of the field, the 62 seconds PER CONTEXT, is read on the opening of a context (``context.deadline.<name>``): the cell ``gateway-several-addresses-context`` launches the browser through a road that answers at once and opens its second context through the gateway
of ``several_addresses`` (ten addresses, it holds the CONNECT towards the family the exit lacks). On the field, with the core of b2d31a1, the opening of a context behind such a gateway took about 62 s (the same held CONNECT sent again at each of the ten addresses).
The cell has no red on that old core: b2d31a1 runs only on engine 76, where the second context of the cells given by name is a lab error of the base (the page of the context does not go through its proxy); the cell reads the opening against ``T`` on the engine where the context is measured.
The context is read on ``by-name-socks5-context``: its second context (``SECOND_CONTEXT``, in ``cell.contexts``) goes through ANOTHER proxy, given by name, so the core measures the exit of that proxy for real (``_proxy_class_proxy_by_name``,
its docstring on that cell). The cells say how long the launch of ours took (``record["launch"]["returned_seconds"]``, ``run_side``) and how long the page of each context with a road of its own took to open (``record["contexts_opened"]``,
``measure_tabs``); this module judges them. The cells only register.

THE DEADLINE ``T`` is the default of the parameter ``budget`` of ``invisible_core._geo.measure_exit``, read with ``inspect.signature`` from the core that is installed: the time the core declares it may take to measure the exit through
the proxy. No number of seconds is written here. A core that has no such parameter is a problem of the reference (``CellResult.reference_problems``, text that says so), never a green.

THE METER ``R`` is the same reading of the retail run through the same double, in the same job (``outcome_run``), and only of a retail that launched (a retail that failed is no meter: no comparison and no ``blocked`` here, the row of the outcome says the failure): a launch that takes long on a machine that is loaded takes long for retail too, so ours is compared with it and not with a
number alone. ``L`` is the launch of ours, ``C`` each opening of a context of ours. ``L`` and ``R`` start with the browser of the run (``_dualstack_cells.launch_starts``): the profile that the lab prepares first, on Windows with a retail browser of its
own that it closes, is the lab's work and is in neither. The outcomes, in this order:

* the launch of ours failed: nothing here (the row of the outcome says it already);
* ``L`` missing from the record of ours (launch ok): ``launch.deadline ours=unmeasured`` (red); ``R`` missing from the record of retail (launch ok): a problem of the reference (the meter is broken);
* ``L - R >= T``: a difference in the column ``launch.deadline``; each ``C >= T``: a difference in the column ``context.deadline.<name>``; a context of the cell with no ``C`` in the record: unmeasured, in that column;
* ``R >= T/2`` and ``L >= T`` with no difference above (``L - R`` and every ``C`` below ``T``): ``blocked: ...`` (``cells.BLOCKED``, unmeasured, red and never green): the launch of retail took half of the deadline or more, so the machine is not shown to be unloaded and a launch of ours that reached ``T`` proves nothing. A launch
  of ours below ``T`` cannot have waited the deadline, so it is green whatever retail took (run 50877991670: ``L`` 11.1, ``R`` 9.1). A retail started with ``-first-startup`` holds its first window for the first Nimbus update, up to ``first-startup.timeout``:
  when the browser itself says the wait ended (``FirstStartup.state`` TIMED_OUT or SUCCESS, its ``elapsed``, ``record["first_startup"]``, ``first_startup_wait``) that wait is the update of Nimbus (``FirstStartup.sys.mjs``) and not the load of the machine, whichever way it ended, so ``R`` is read beyond the
  ``elapsed`` the browser measured (``R - elapsed >= T/2``); a first-startup run that did not read the event is a problem of the reference;
* otherwise nothing.
The columns ``launch.deadline`` and ``context.deadline.*`` can never be entered in tests/gates/dualstack_known_differences.json (``_dualstack_matrix.is_deadline_column``, read by ``is_time_column``): a deadline missed is a defect to correct.

WHAT IT DOES NOT PROVE. A context behind a 525 gateway (the case of the 525 for a context): no cell has one. The opening of a context is read against a proxy that answers (``by-name-socks5-context``) and against the gateway with ten addresses that holds (``gateway-several-addresses-context``).
THE CLOCK. The comparisons with ``T`` here read two numbers the cells wrote, never the clock, and ``T`` is the deadline the core declares for the measurement of the exit (decision P6: the deadline of the core, deterministic behind a double that holds, read from the installed core and never written here, never ``T`` times a number of addresses); the guard of the clocks of the e2e tests (``_e2e_clocks``) does not read these comparisons (they are not an ``assert``, not a ``sleep``, no ``timeout=``), so no exception is listed for them.
A context on the road of the launch would prove nothing: the core measures the exit of a context only when the endpoint of its proxy is not already in the cache of the browser. It reads the time between two readings of the wall clock made
by the cell, with the resolution of those readings; it does not say where the time was spent. The module reads no clock, waits for nothing and imports no network.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402
import _dualstack_matrix as m  # noqa: E402
import _proxy_class_http525 as http525  # noqa: E402
import _proxy_class_proxy_by_name as proxy_by_name  # noqa: E402
import _proxy_class_several_addresses as several_addresses  # noqa: E402

#: The cells this verification acts on: the ids are those of the modules of the classes, never written again here.
DEADLINE_CELLS: Tuple[str, ...] = (http525.CELL_ID, several_addresses.CELL_ID, proxy_by_name.CELL_CONTEXT, proxy_by_name.CELL_GATEWAY_CONTEXT)

#: What the record of a run holds that this module reads: ``record["launch"]["returned_seconds"]`` and ``record["contexts_opened"]`` (``_dualstack_cells.run_side``, ``measure_tabs``).
RETURNED_KEY, OPENED_KEY = "returned_seconds", "contexts_opened"

#: The function and the parameter of the core that declare the deadline.
CORE_FUNCTION, CORE_PARAMETER = "measure_exit", "budget"


def declared_deadline() -> float:
    """``T``: the default of the parameter ``budget`` of ``invisible_core._geo.measure_exit`` of the installed core. ``LookupError`` with the text of what is missing when the core does not have it (the module, the function, the
    parameter, or a default that is not a number of seconds)."""
    try:
        from invisible_core import _geo
        parameter = inspect.signature(getattr(_geo, CORE_FUNCTION)).parameters[CORE_PARAMETER]
    except (ImportError, AttributeError, KeyError, TypeError, ValueError) as failure:
        raise LookupError("the installed core has no parameter %s on invisible_core._geo.%s (%s: %s): the deadline of the measurement of the exit is not declared there" % (CORE_PARAMETER, CORE_FUNCTION, type(failure).__name__, failure))
    default = parameter.default
    if isinstance(default, bool) or not isinstance(default, (int, float)) or default <= 0:
        raise LookupError("the parameter %s of invisible_core._geo.%s has the default %r, which is not a number of seconds: the deadline of the measurement of the exit is not declared" % (CORE_PARAMETER, CORE_FUNCTION, default))
    return float(default)


def _seconds(value: Any) -> Optional[float]:
    """The reading as a number of seconds, or None when it is absent or not a number (``bool`` is not one)."""
    return None if isinstance(value, bool) or not isinstance(value, (int, float)) else float(value)


def launch_seconds(record: Dict[str, Any]) -> Optional[float]:
    """``record["launch"]["returned_seconds"]``, or None when the record does not have it."""
    launch = record.get("launch")
    return _seconds(launch.get(RETURNED_KEY)) if isinstance(launch, dict) else None


def launched(record: Dict[str, Any]) -> bool:
    launch = record.get("launch")
    return isinstance(launch, dict) and launch.get("ok") is True


def first_startup_wait(record: Dict[str, Any]) -> Optional[float]:
    """The seconds of the launch of the run of ``record`` that were the wait of ``-first-startup``: 0 for a run that was not started with ``-first-startup`` (it has no ``timeline``, ``_dualstack_cells.first_startup_timeline``) and for one whose state is neither the ``TIMED_OUT``
    nor the ``SUCCESS`` of the same build (no wait ended: ``FirstStartup.elapsed`` is set only by the loop that ends in one of the two, ``FirstStartup.sys.mjs``); the ``elapsed_ms`` the browser itself reported (``record["first_startup"]``, ``FirstStartup.elapsed``) when it is one of the two:
    the wait is the first update of Nimbus, an event of the launch and not the load of the machine, whether the timeout ended it (the proxy of the lab does not carry the update; the browser measures it, 0.6 to 0.9 s on the runs of 50780337162 and never 30 s: the 30 s that Linux runs on a new profile showed were the close by ``kill`` of the browser of ``prepare_trust_model``, ended now by ``quit``) or the update did (Windows: about 4 s). None when such a run
    did not read the event (the reading is ``unmeasured`` or has no elapsed): the meter cannot tell the wait from the load. The seconds are the ones the browser measured, never the pref and never a fixed number."""
    if not isinstance(record.get("timeline"), dict):
        return 0.0
    event = record.get("first_startup")
    numbers = [event.get(key) if isinstance(event, dict) else None for key in ("state", "timed_out_state", "success_state", "elapsed_ms")]
    if any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in numbers):
        return None
    state, timed_out, succeeded, elapsed = numbers
    if state not in (timed_out, succeeded):
        return 0.0
    return None if elapsed <= 0 else float(elapsed) / 1000.0


def verify_launch_deadline(cell: Any, ours: Any, outcome_run: Any, ports: Any, result: Any) -> None:
    """The row of ``OUTCOME_VERIFICATIONS``: see the module. ``ours`` and ``outcome_run`` are the ``RunData`` of ours and of retail through the same double; the differences and the problems are appended to ``result``."""
    if cell.id not in DEADLINE_CELLS or not launched(ours.record):
        return
    try:
        deadline = declared_deadline()
    except LookupError as problem:
        result.reference_problems.append(str(problem))
        return
    column = m.LAUNCH_DEADLINE_COLUMN
    mine, meter = launch_seconds(ours.record), launch_seconds(outcome_run.record) if launched(outcome_run.record) else None      # the meter is read only from a retail that started: a run that failed quickly carries seconds too, and they would inflate L - R
    opened = ours.record.get(OPENED_KEY) or {}
    contexts: Dict[str, Optional[float]] = {context.name: _seconds(opened.get(context.name)) for context in getattr(cell, "contexts", ())}
    contexts.update({str(name): _seconds(value) for name, value in opened.items() if str(name) not in contexts})
    if mine is None:
        result.differences.append(m._unmeasured(column, "the seconds the launch of ours took (record launch.%s)" % RETURNED_KEY))
    for name, seconds in sorted(contexts.items()):
        if seconds is None:
            result.differences.append(m._unmeasured(m.CONTEXT_DEADLINE_PREFIX + name, "the seconds the opening of the context %s took (record %s)" % (name, OPENED_KEY)))
    if launched(outcome_run.record) and meter is None:
        result.reference_problems.append("the retail run through the same double did not measure how long its launch took (record launch.%s is missing): the meter of the load of the machine is broken, so the cell proves nothing of the deadline"
                                         % RETURNED_KEY)
    late = False
    if mine is not None and meter is not None and mine - meter >= deadline:
        late = True
        result.differences.append(m.Difference(column, "%s ours=%g s retail=%g s: ours took %g s more than retail through the same double; the declared deadline of the measurement of the exit is %g s (budget of invisible_core._geo.measure_exit)"
                                               % (column, mine, meter, mine - meter, deadline)))
    for name, seconds in sorted(contexts.items()):
        if seconds is not None and seconds >= deadline:
            late = True
            where = m.CONTEXT_DEADLINE_PREFIX + name
            result.differences.append(m.Difference(where, "%s ours=%g s: the opening of the context took %g s, the declared deadline of the measurement of the exit is %g s (budget of invisible_core._geo.measure_exit)"
                                                   % (where, seconds, seconds, deadline)))
    waited = first_startup_wait(outcome_run.record) if meter is not None else 0.0
    if waited is None:
        result.reference_problems.append("the retail run through the same double started with -first-startup and its record does not say how the wait of the first startup ended (record first_startup: state, timed_out_state, elapsed_ms of FirstStartup, read at the first window): "
                                         "its launch may hold that wait, so the meter cannot tell it from the load of the machine")
    elif meter is not None and meter - waited >= deadline / 2 and mine is not None and mine >= deadline and not late:
        event = outcome_run.record.get("first_startup") or {}
        ended = event.get("state") == event.get("timed_out_state")
        beyond = "" if not waited else ", beyond the %g s the first startup waited until %s" % (waited, "its timeout (FirstStartup.state TIMED_OUT, elapsed of the browser)" if ended else "the update ended it (FirstStartup.state SUCCESS, elapsed of the browser)")
        result.differences.append(m.Difference(column, "%s ours=%s expected=below %g s (half of the declared deadline of the measurement of the exit, budget of invisible_core._geo.measure_exit%s)"
                                               % (column, "%s the launch of retail through the same double took %g s, which is half of the deadline (%g s) or more%s: the machine is not shown to be unloaded, so the readings of ours prove nothing"
                                                  % (cells.BLOCKED, meter, deadline, beyond), deadline / 2 + waited, beyond), unmeasured=True))

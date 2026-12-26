"""What a site reads of the lookup of its own name behind a proxy, ours against retail through the same double, in the same job: who asked for the name, and the phase of the lookup the page reads. No clock and no threshold: only forms and outcomes.
The rows ``("_dualstack_page_lookup", "verify_resolvers")`` and ``("_dualstack_page_lookup", "verify_dns_phase")`` of ``_dualstack_matrix.OUTCOME_VERIFICATIONS``.

WHAT A SITE READS.

* The DNS server of the site sees the lookups of its name, and from which resolver. A browser behind a proxy that takes names sends the NAME to the proxy, and the proxy resolves it to connect (the double does: ``_dualstack_proxies.Proxy._candidates``
  calls ``_resolve_name``, ``_dualstack_proxies.py:1161-1165`` and ``:1179``, with the lab's DNS and never the system's). If the browser ALSO asks its own resolver (the DoH of the core), the server of the site sees two lookups from two resolvers
  where retail, through the same double, makes one.
* The page reads the phase of the DNS of its document in Navigation Timing (``fetchStart`` f, ``domainLookupStart`` ds, ``domainLookupEnd`` de): the form of it (``_dualstack_lookup_timing.lookup_shape``), never the numbers.

THE REFERENCE of both readings is retail through THE SAME double, in the same job (``outcome_run``): the user at home does not go through a proxy, so it is not the meter of a road behind one.

``verify_resolvers`` (cells ``NAMES_ONLY_CELLS``). For each destination of the workload that has a name of the page (a literal has none), the column ``resolvers.<dest>`` is the ordered set of who asked for that name during the run, in each leg:

* ``browser-doh``: the DoH of the lab (``RunData.doh_log``) has a question for the name;
* ``proxy``: the proxy log (``RunData.proxy_log``, the records of the roads of the cell) has a CONNECT served (outcome ok) to the NAME, which the double resolved to connect.

Written ``browser-doh+proxy``, ``proxy`` or ``none``. Ours against retail: when they differ, the difference ``resolvers.<dest> ours=<reading> retail=<reading>``. A log the run did not read (``RunData.unread`` names ``doh`` or ``proxy``) makes the
leg unmeasured: for ours a red that cannot be declared (``unmeasured``), for retail a problem of the reference. Nothing is read when the launch of either leg failed (the outcome says it already). A retail that did not load the page is no reference and is left to the row of the loads; one that loaded it MUST read a value that
contains ``proxy`` (the double served its CONNECT by the name): one that does not is a problem of the reference with the text that says so, and ours is not compared with it, so ``none`` against ``none`` is never a quiet green.

``verify_dns_phase`` (cells ``DNS_CELLS``: ``NAMES_ONLY_CELLS`` and the cell with more contexts of ``_proxy_class_connect_5s``). For each page of ours that loaded at its first visit (``n`` 1) in the default context and in each context of the cell,
the column ``dns.<dest>`` (``dns.ctx:<name>/<dest>`` in another context, as ``_dualstack_matrix.connect_start_column`` names it) reads whether the page read a lookup phase that the page of retail, with NO DURATION, does not read: ``a-lookup`` when the form of the entry ``navigation`` of that visit
(``_dualstack_lookup_timing.lookup_shape``) is anything but ``ds=f,de=f``, ``no-lookup`` for the reference. The REFERENCE is "no duration" (``de`` equal to ``ds``), which is two forms, ``ds=f,de=f`` and ``ds>f``: behind SOCKS5 retail reads ds=de=f (the lookup
start is null and reads as ``fetchStart``, ``PerformanceTiming.cpp:636`` and ``:657-658``), behind an HTTP proxy it reads ds=de=cs later than ``fetchStart`` (measured in run 50587268610: 1/60/60/60 ms on Linux and 0/3/3/3 ms on Windows for f/ds/de/cs on ``http-names-only``). The FORM (``ds>f``, ``de>ds``, both) is not in the signature, but for the one pair below (ours ``ds=f,de=f`` against retail ``ds>f``): it depends on the time against the tick of the clamp
(``_dualstack_lookup_timing.py``, the paragraph on what the reading proves), so a declaration that named it would miss the runs that read the other form. The forms stay in the readings of the result. The reference is the first visit of retail in
ITS default context, the same for every context of ours. In this order:

* the form of a reading is a lab error (an order that cannot happen) on either side: a problem of the reference that says so, judged no further;
* ours not measured: a difference ``dns.<...> ours=unmeasured`` (red, cannot be declared); retail not measured: a problem of the reference;
* retail has a duration (``de>ds``, the form ``de>ds`` or ``ds>f,de>ds``): a problem of the reference. Retail behind a proxy that is sent the name makes no lookup of its own, so it reads no duration (``PerformanceTiming.h:95-96``, the lines
  ``_dualstack_lookup_timing`` cites); a retail run that reads one has made a lookup, is not the road the cell stands for, and the cell proves nothing of this phase. Retail ``ds>f`` (``de`` equal to ``ds``) is a valid reference;
* the form of ours is not the form of retail and ours is not ``ds=f,de=f``: a difference ``dns.<...> ours=a-lookup retail=no-lookup``, which says that the page of ours reads a phase of lookup that the page of retail, with no duration, does not read (so ours ``ds>f,de>ds``
  against retail ``ds>f`` is one, and so is ours ``ds>f`` against retail ``ds=f,de=f``);
* ours ``ds=f,de=f`` against retail ``ds>f``: a difference ``dns.<...> ours=ds=f,de=f retail=ds>f``, with the forms in the signature. The two readings are born in different places of Firefox 159.0, so they are not the same reading and the time against the tick of the clamp does not decide it:
  the ``ds>f`` of retail behind an HTTP proxy is born in ``RESOLVING_HOST`` (the literal of the proxy resolved by ``nsSocketTransport2.cpp``, then ``nsHttpTransaction::OnTransportStatus``); a ``ds=f,de=f`` of ours is a null (``PerformanceTiming.h:95-96``):
  a connection that was already open (``HandOffConnectPhase`` and an empty ``TimingStruct`` in ``HttpConnectionBase.cpp``) or a time from before the opening (``PerformanceTiming.cpp:205-223``). The gap of retail on Linux is 59 ms, not a tick;
* the forms are equal, and what the page did is decided by the EVENT, the CONNECT of the page on the road of the context (the road of the cell for the default context, the road of the context for the others) in the proxy log of ours, read by
  ``_dualstack_matrix.connect_form_reading`` (the reader of the column ``connect.form``), never by the questions the DoH answered in the whole run (on the cells that take names only ours asks the DoH for the name on purpose): the CONNECT
  was served by the NAME of the page: the channel did not resolve it, and equal forms are green; the CONNECT was to an address ON A ROAD THAT TAKES NAMES ONLY (``Road.names_only``): the browser resolved the name, and its lookup may have taken less than the tick of the clamp that reduces the timestamps
  (``PerformanceTiming.cpp:205-223``), so the page read no time for it, which is not the same as no lookup: ``blocked`` (``cells.BLOCKED``, ``unmeasured``, red and never green, the text names no form) IN THE DEFAULT CONTEXT; no CONNECT of the page on that road: not
  measured, red. THE FORM A CONNECT MUST HAVE IS READ FROM THE ROAD of the context: the name where the road takes names only, the address on a plain road (the page goes by address there by the choice of the road of 18/12, ``StealthConnectTarget.h:29-37``),
  so on a plain road (the cell ``connect-5s-contexts``) equal forms with a CONNECT to an address are green, a CONNECT by name is green too (the browser did not resolve it), and no CONNECT is not measured, red.
THE CONTEXTS AFTER THE FIRST (the decision of the project: no reading without a verdict). With equal forms, in a context other than the default one the result is green even when the CONNECT was to an address, with no ``blocked``: the lookup of a context
after the first may find the answer ready or may not, and the page of such a context reads either. Measured: on Linux the second context read 0/24/24/24 ms (f/ds/de/cs) and the third context 20 ms, on Windows the second context 20 ms and the third 22 ms. The cause for which a context after the first reads no phase at times is not proved: only the measure stands, and this module does not claim which of the two a given run took.
A difference of ours that has a duration in such a context is still a difference, and its declaration is not ``may_be_absent``. One reading of a cell can miss it (the third context of ``connect-5s-contexts``: 1 of 114 readings of the cell
had no phase of lookup, run 51953217757), so a cell whose reading does not have a declared difference is read ``_dualstack_matrix.MORE_LOOKS`` more times, and the difference is "no longer seen" only when none of the readings has it.
The records of the proxy do not say which context made a connection, so the contexts that share a road (``connect-5s-contexts``: all three) share one reading of the CONNECT of the page; ``connect_form_reading`` reads ``name`` as soon as one CONNECT by the
name was served, so a context that resolved while another did not is not told apart: a limit of the reading, and a green here says the page read no lookup and that a CONNECT by name was seen on its road, not that every context made one.
The milliseconds are never in the signature: they stay in the record.

WHAT THIS DOES NOT PROVE. The time of the connection: the CONNECT by name carries the lookup of the proxy in ours as in retail through the same double, by construction of the double (``_dualstack_proxies.py:1179``), so a lookup that takes
long in the proxy is the same in both legs and is not read here. A green is the form the page read once, not the absence of a lookup. The module is pure: no network, no clock, nothing imported but the readers of a record.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402
import _dualstack_deadlines as deadlines  # noqa: E402
import _dualstack_lookup_timing as lookup  # noqa: E402
import _dualstack_matrix as m  # noqa: E402
import _dualstack_proxies as proxies  # noqa: E402
import _proxy_class_connect_5s as connect_5s  # noqa: E402

#: The cells of the proxy that takes names only, read from the matrix (``_names_only_cells``) and never written again here.
NAMES_ONLY_CELLS: Tuple[str, ...] = tuple(cell.id for cell in m._names_only_cells())
#: The cells whose phase of the lookup is read: those and the cell of the plain road with more contexts.
DNS_CELLS: Tuple[str, ...] = NAMES_ONLY_CELLS + (connect_5s.CELL_CONTEXTS,)

RESOLVERS_PREFIX, DNS_PREFIX = "resolvers.", "dns."
BROWSER_DOH, PROXY, NO_ONE = "browser-doh", "proxy", "none"
#: The name in ``RunData.unread`` of the log each resolver is read from.
LOG_OF = {BROWSER_DOH: "doh", PROXY: "proxy"}


def name_of(dest: str) -> Optional[str]:
    """The name of the page a destination is loaded from, lower case and with no final dot; None for a literal (an address has no name to look up)."""
    host = m.destination_host(dest)
    return host.lower().rstrip(".") if host in m.PAGE_NAMES else None


def _same_name(value: Any) -> str:
    return str(value or "").lower().rstrip(".")


def resolvers_of(run: Any, roads: Set[str], name: str) -> str:
    """Who asked for ``name`` in the run: ``browser-doh+proxy``, ``browser-doh``, ``proxy`` or ``none``; ``unmeasured`` when a log of the two was not read (``RunData.unread``)."""
    if any(log in run.unread for log in LOG_OF.values()):
        return cells.UNMEASURED
    who: List[str] = []
    if any(_same_name(r.get("name")) == name for r in run.doh_log):
        who.append(BROWSER_DOH)
    if any(r.get("proxy") in roads and r.get("command") == "CONNECT" and r.get("target_kind") == proxies.KIND_NAME and r.get("outcome") == proxies.OK and _same_name(r.get("target")) == name for r in run.proxy_log):
        who.append(PROXY)
    return "+".join(who) or NO_ONE


def verify_resolvers(cell: Any, ours: Any, outcome_run: Any, ports: Any, result: Any) -> None:
    """The row of ``OUTCOME_VERIFICATIONS``: see the module. ``ours`` and ``outcome_run`` are the ``RunData`` of ours and of retail through the same double; the differences and the problems are appended to ``result``."""
    if cell.id not in NAMES_ONLY_CELLS or not deadlines.launched(ours.record) or not deadlines.launched(outcome_run.record):
        return
    roads = {cell.road.name} | {context.road.name for context in cell.contexts}
    for dest in sorted(m.reads_of(cell.workload)):
        name = name_of(dest)
        if name is None or dest in cell.unreachable:
            continue
        column = RESOLVERS_PREFIX + dest
        mine, theirs = resolvers_of(ours, roads, name), resolvers_of(outcome_run, roads, name)
        result.readings_ours[column], result.readings_retail[column] = mine, theirs
        if not _first_navigation(outcome_run.record, cells.DEFAULT_CONTEXT, dest)[0]:      # a retail that did not load the page is no reference: the row of the loads says so (a problem of the reference)
            continue
        if theirs != cells.UNMEASURED and PROXY not in theirs.split("+"):
            result.reference_problems.append("the retail run through the same double loaded %s and the double has no CONNECT served by the name %s in its log (the resolvers read are %s): retail is sent the name, so the proxy resolves it, and a reference that does not "
                                             "read the proxy among them is not the road the cell stands for, so the cell proves nothing of the resolvers" % (dest, name, theirs))
            if mine == cells.UNMEASURED:
                result.differences.append(m._unmeasured(column, "who asked for the name %s (a log of %s was not read in the run of ours)" % (name, "+".join(sorted(LOG_OF.values())))))
            continue
        if mine == cells.UNMEASURED:
            result.differences.append(m._unmeasured(column, "who asked for the name %s (a log of %s was not read in the run of ours)" % (name, "+".join(sorted(LOG_OF.values())))))
        if theirs == cells.UNMEASURED:
            result.reference_problems.append("the retail run through the same double did not read who asked for the name %s (a log of %s was not read): the cell proves nothing of the resolvers" % (name, "+".join(sorted(LOG_OF.values()))))
        if cells.UNMEASURED not in (mine, theirs) and mine != theirs:
            result.differences.append(m.Difference(column, "%s ours=%s retail=%s" % (column, mine, theirs)))


def _first_navigation(record: Dict[str, Any], context: str, dest: str) -> Tuple[bool, Any]:
    """``(loaded, the entry navigation)`` of the FIRST visit (``n`` 1) of ``dest`` in ``context``: ``loaded`` is whether that visit loaded, the entry is None where the visit has no timing."""
    rows = [r for r in record.get("visits") or [] if r.get("context") == context and r.get("dest") == dest and r.get("n") == 1 and r.get("outcome") == cells.OUTCOME_OK]
    if not rows:
        return False, None
    timing = rows[0].get("timing")
    return True, timing.get("navigation") if isinstance(timing, dict) else None


A_LOOKUP, NO_LOOKUP = "a-lookup", "no-lookup"


#: The forms of a reading with no duration (``de`` equal to ``ds``): the reference of the phase of the lookup, behind SOCKS5 the first and behind an HTTP proxy the second.
NO_DURATION = (lookup.SAME, lookup.LATE_START)


def _road_in(cell: Any, context: str) -> Any:
    """The road a page of ``context`` goes through: the road of the cell for the default context, the road of the context for another."""
    return next((c.road for c in cell.contexts if c.name == context), cell.road)


def _road_of(cell: Any, context: str) -> str:
    """The name of the road a page of ``context`` goes through (``_road_in``)."""
    return _road_in(cell, context).name


def _retail_was_sent_the_name(cell: Any, outcome_run: Any, ports: Any, dest: str) -> bool:
    """The EVENT that says retail made no lookup of the name: the double of the road of the cell received a CONNECT of retail by the NAME of the page (``connect_form_reading``). The duration that retail reads between ``domainLookupStart`` and ``domainLookupEnd`` is then
    not the lookup of the name (nobody asked for it) but the resolving phase of the literal of the proxy (``nsSocketTransport2.cpp``, ``RESOLVING_HOST`` and ``RESOLVED_HOST``), which takes a few milliseconds when the machine is loaded and which the clamp reduces to a tick: whether
    two timestamps of it are equal or a tick apart is the time against the tick, not a fact about the road (run 50782753379, cell ``http-names-only``, linux: retail f/ds/de/cs 0/8/11/11 ms, the lab saw the name only in the CONNECT, resolvers ``proxy``, and no question for it
    to the resolver of the machine of retail)."""
    return m.connect_form_reading([r for r in outcome_run.proxy_log if r.get("proxy") == cell.road.name], ports.site, [dest])[dest] == m.NAME_FORM


def _without_the_duration_of_the_proxy(shape: str) -> str:
    """The form of a reading of retail with the duration of the resolving phase of the proxy left out (``_retail_was_sent_the_name``): ``ds>f,de>ds`` reads ``ds>f`` and ``de>ds`` reads ``ds=f,de=f``; any other form is itself."""
    return {lookup.BOTH: lookup.LATE_START, lookup.LOOKUP_TIME: lookup.SAME}.get(shape, shape)


def verify_dns_phase(cell: Any, ours: Any, outcome_run: Any, ports: Any, result: Any) -> None:
    """The row of ``OUTCOME_VERIFICATIONS``: see the module."""
    if cell.id not in DNS_CELLS or not deadlines.launched(ours.record):
        return
    for context, prefix, dest in m.connect_start_pages(cell, m.reads_of(cell.workload)):
        loaded, entry = _first_navigation(ours.record, context, dest)
        loaded_retail, entry_retail = _first_navigation(outcome_run.record, cells.DEFAULT_CONTEXT, dest)
        if not loaded or not loaded_retail:      # a page that did not load has no phase of the lookup; its own column (``load.<dest>``) says so
            continue
        column = DNS_PREFIX + prefix + dest
        mine, read_by_retail = lookup.lookup_shape(entry), lookup.lookup_shape(entry_retail)
        result.readings_ours[column], result.readings_retail[column] = mine, read_by_retail
        theirs = _without_the_duration_of_the_proxy(read_by_retail) if _retail_was_sent_the_name(cell, outcome_run, ports, dest) else read_by_retail
        errors = [(side, shape) for side, shape in (("ours", mine), ("retail", theirs)) if lookup.is_lab_error(shape)]
        if errors:
            result.reference_problems += ["lab error: %s: the reading of the phase of the lookup of %s (%s) of %s is %s" % (column, dest, context, side, shape) for side, shape in errors]
        elif mine == cells.UNMEASURED:
            result.differences.append(m._unmeasured(column, "the fetchStart, domainLookupStart and domainLookupEnd of the navigation of the page"))
        elif theirs == cells.UNMEASURED:
            result.reference_problems.append("the retail run through the same double did not read the phase of the lookup of %s (%s is %s): the cell proves nothing of it" % (dest, column, cells.UNMEASURED))
        elif theirs not in NO_DURATION:
            result.reference_problems.append("the retail run through the same double read the phase of the lookup of %s as %s (%s), a lookup that takes time, and the double did not receive the name of the page in a CONNECT of retail (a browser that is sent the name makes no lookup of its own, "
                                             "de equal to ds, PerformanceTiming.h:95-96): the road of the double is not the one the cell stands for, so the cell proves nothing of this phase" % (dest, read_by_retail, column))
        elif (mine, theirs) == (lookup.SAME, lookup.LATE_START):      # no phase at all against a phase that starts after the fetch: two points of the code, so a difference with the forms in it
            result.differences.append(m.Difference(column, "%s ours=%s retail=%s" % (column, lookup.SAME, lookup.LATE_START)))
        elif mine != theirs:
            result.differences.append(m.Difference(column, "%s ours=%s retail=%s" % (column, A_LOOKUP, NO_LOOKUP)))
        else:
            road = _road_in(cell, context)
            how = m.connect_form_reading([r for r in ours.proxy_log if r.get("proxy") == road.name], ports.site, [dest])[dest]
            if how == m.NO_CONNECT:
                result.differences.append(m._unmeasured(column, "a CONNECT of the page %s on the road of the context %s (%s) in the proxy log of ours: nothing says whether the browser resolved it" % (dest, context, road.name)))
            elif how == m.ADDRESS_FORM and road.names_only and context == cells.DEFAULT_CONTEXT:      # the form a CONNECT must have is the one of the road (StealthConnectTarget.h:29-37): a road that takes names only is sent the name, so an address there means the browser resolved it; on a plain road the page goes by address by the choice of the road of 18/12, and equal forms stand
                result.differences.append(m.Difference(column, "%s ours=%s expected=%s" % (column, "%s the CONNECT of the page %s on the road of the context %s was to an address, so the browser resolved the name itself, and a lookup that took less than the tick of the clamp reads as no time"
                                                                                                % (cells.BLOCKED, dest, context), "a CONNECT by the name of the page"), unmeasured=True))

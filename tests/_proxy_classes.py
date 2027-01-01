"""The classes of real proxies, each with its double in the dual-stack lab: the registry, and the contract for the module of a class.

A CLASS is a way a real proxy answers that the catalogue of proxy classes holds as a file ``classes/<id>.json`` (the id is the name of the file). The registry ``CLASSES`` below has every id of the catalogue, and for each
exactly one of four things (``ClassEntry``; ``pending`` is the state of a class whose double is not written yet):

* ``module``: the class has a double, in the module ``tests/<module>.py`` (the modules ``_proxy_class_<slug>``); a module serves one id or several.
* ``reason``: the class has no double, and the text says why (a class the lab cannot reproduce, or one whose measure is not complete).
* ``covered_by``: a cell of the matrix already measures the class, with the double the lab already has (the ids of the cells, which must exist).
* ``pending``: no double yet (``module`` names the module still to be written, or ``note`` says why no cell judges the class against retail through the same double). It is not a class less: the cells of a pending class
  are not in the matrix, and a pending class is allowed only with its reason written in ``note`` (``tests/test_proxy_classes.py``): the pending classes are the list of what is not measured, which blocks the publication from the sheet of the release, not the verdict of a round. A registered module that is NOT pending and is missing is an error everywhere.

THE PATH. Every entry says whether the class is ON THE PATH of the release (``ClassEntry.path``: empty is out; filled is the reason it is on, with where the catalogue says it was seen: ``seen[].provider`` and ``seen[].ingress`` of
the entry of the class). A class on the path is never pending and never has a ``reason``: it has a ``module`` or ``covered_by``, because the release does not go out with a class that it needs and the lab does not measure. A pending class is out of the
path, has a ``due`` (the day the double is due, ``test_proxy_classes``) and says in ``note`` why it is out: on which providers and ingresses it was seen, and why none of them is on the path. The path is the classes seen on P2 or on P5 over SOCKS5, the
defects that the release corrects, and the class (or, for a cell of names only, the combination) that is a prediction from the public documentation of a provider, never seen on a real proxy, not a measurement (``_predicted``) (``test_proxy_classes.PATH_IDS``, the list that the test
compares with the registry).

``covered_by`` names only cells that exist in the catalogue of cells and that have a ``ref_outcome`` through their own road: retail through the same double as the cell, the rule of the matrix (``check_covered_by``).

A road of the matrix that has a class (``Road.klass`` of ``_dualstack_matrix``, ``road(..., klass=<id>)``) becomes ``klass`` of the proxy's configuration (``ProxyConfig.klass``), and the process of the doubles builds the
proxy from the class of the module (``proxy_class``, through ``_dualstack_proxies.proxy_type``). The cells of a module are in the matrix (``_dualstack_matrix.CELL_MODULES`` names the module, ``cells_catalogue`` takes its ``cells()`` and ``check_cells`` checks them). A module that is registered and is
missing is an error in both, never a class or a cell less.

THE CONTRACT OF A MODULE ``tests/_proxy_class_<slug>.py``

A module is written by whoever writes the class, and touches no file of the infrastructure (this one, ``_dualstack_proxies``, ``_dualstack_matrix``) but the one line that names it in ``_dualstack_matrix.CELL_MODULES``, and the
class's own entry here (with its ``sometimes``, the one place that text lives: the module does not repeat it). It has three names at the top level (the third is optional):

* ``PROXY``: a subclass of ``_dualstack_proxies.Proxy``. It overrides the points below and nothing else: every other point does what the proxy does without a class. A module of several ids has ONE ``PROXY``, which
  reads ``self.config.klass`` to know which class of the module it is.
* ``cells()``: the list of ``Cell`` of the class, at least one for each id of the module (see THE CELLS).
* ``rule_fired(cell, leg, records) -> Optional[str]``: whether the rule of the class fired in a run. ``leg`` is ``"ours"`` or ``"retail"``; ``records`` are the records of the log of the double of that leg, on the road of the cell. It returns None when the
  rule of the class fired (the double did what the class does: it held, refused or delayed the request it is made for), and otherwise a text that says what was missing. The verification of the matrix that calls it
  (``_dualstack_matrix.verify_class_rule_fired``, the third row of ``OUTCOME_VERIFICATIONS``) makes a rule that did not fire where it is due, or that fired where it is declared absent, an error of the lab (``reference_problems``), never a difference of the product.
* ``readings(cell, leg, records) -> Dict[str, str]`` (optional): columns that the module adds to the readings of a leg, from the records of its double (``leg`` ``"ours"`` or ``"retail"``, the records of the road of the cell). The matrix calls it
  (``_dualstack_matrix.verify_class_rule_fired``) on each leg beside ``rule_fired`` and puts the columns in ``readings_ours`` and ``readings_retail``. They are shown, never compared, and a column that is to be shown also when the outcome is
  green starts with ``_dualstack_matrix.CLASS_READINGS_COLUMN`` (``judge_cell`` keeps those; the time of the page has its own prefix, ``connect.``, and is judged). An event of the log, never a time.
* ``context_rule_fired(cell, leg, records) -> Optional[str]`` (optional; required, in practice, by a module that has a cell whose second context is on ANOTHER road than the cell's, ``Cell.ref_context_outcome``): the rule of ``rule_fired`` for the road of that
  context, with the records of that road only. The matrix calls it (``_dualstack_matrix.verify_context_rule_fired``) on the retail run through the road of the context, with ``leg`` ``"retail"``; a module that has such a cell and no ``context_rule_fired`` is an error of the lab
  (``reference_problems``): nothing proves that the double of the road of the context received the page. The leg of ours is read by columns of the cell, as a difference of the product.
* ``LEGS_WITHOUT_THE_REQUEST: Dict[str, Dict[str, str]]`` (optional, empty by default): ``{cell_id: {leg: reason}}`` for a leg that, by construction, does not send the request the rule fires on (a browser that asks by name does not send the
  CONNECT to an address that a class refuses). In that leg the rule must NOT have fired, and ``rule_fired`` says the truth of the records there too: it is called on every leg, declared or not, and returns None only if the rule did fire in those records (a declared leg that gets None is a false declaration). Every key is a cell of the module, every leg is ``"ours"`` or ``"retail"``, and every class of the module has at least one cell in which the leg ``"ours"`` is not
  declared without the request: the class is proven where the product sends the request (``check_rule_contract``, ``test_proxy_classes``).
* ``LEGS_NOT_OWED: Dict[str, Dict[str, str]]`` (optional, empty by default): the same form, for a leg that may send that request or not, for a reason the road does not fix (a browser that sends the address, and the name only when its
  lookup has no answer). The matrix asks nothing of the rule in that leg and holds it to nothing, and such a leg does not count as the one that proves the class.

* ``retail_waits_for() -> Dict[str, str]`` (optional): the fields a record of the double must have for the retail run of a cell of the class to close its browser, for a class whose rule acts on a request that the browser asks in its own background (not the page), after the page was
  read (the CONNECT of ``_proxy_class_522_late``). The matrix adds the name of the road (``_dualstack_matrix.retail_waits_for``), puts it in the case of the retail run, and of ours where its leg is owed (``wait_for_record``) and the executor keeps the browser open until a record of the logs of the doubles has those fields,
  whatever its outcome: an event of the log, never a time; the guard is the one the lab already has for an event it waits for in a record (``_dualstack_cells.SETTLE_DEADLINE_S``), and a record that did not come is a rule that did not fire (``rule_fired``), a lab error. A module without it waits for
  nothing: the run of its retail closes when its page was read, as before. ``check_rule_contract`` checks that it takes nothing and answers a non-empty object of texts.
* ``PROBED_CELLS: Tuple[str, ...]``, ``probe_argv(proxy_host, proxy_port, stun_host, guard_s) -> list of str`` and ``probe_problems(probe) -> list of str`` (optional, all three together): the ids of the cells of the module whose double the laboratory probes BEFORE the leg of ours, for a rule the run itself does not
  prove (a relay that carries one port: neither leg sends the datagram that shows it). ``probe_argv`` is the command of the client of the probe, run in the namespace of the home of the cell (it prints one line of JSON), and ``probe_problems`` says, from ``{"client": that line, "records": the records the double
  wrote for the probe}`` (None for a probe that was not made), what is wrong with the double: a text each, and each is a lab error (``_dualstack_matrix.verify_class_rule_fired``), never a finding about ours. ``test_dualstack_matrix_e2e.execute`` makes the probe before the marks of the logs of the run are taken, so
  its records are in no slice of the run and not in ``rule_fired`` (``check_rule_contract`` checks the three names).

The process of the doubles imports the module to get ``PROXY``, and that process loads the lab's modules as little as it can: the module imports ``_dualstack_proxies`` at the top and ``_dualstack_matrix`` (and
``_proxy_classes.class_cell``) INSIDE ``cells()`` only.

The points of ``Proxy`` that a class overrides (all in ``tests/_dualstack_proxies.py``; the docstring of each says what it does by default):

* ``socks5_negotiate(self, conn) -> bool``: the SOCKS5 greeting and the authentication, before the request. True: the request follows. Call ``super().socks5_negotiate(conn)`` for what is not the class's.
* ``decide_connect(self, host, port, family, order) -> ConnectDecision``: what to do with a CONNECT (SOCKS5 and HTTP/1.1) before answering. ``host``: the name or the address written by the client; ``family``: 4 or 6
  for an address, None for a name; ``order``: 1, 2, 3... for the CONNECTs that reach this point on this proxy. Return ``serve_after(ms)`` (the default is ``SERVE_NOW``: serve at once), ``reply_after(code, ms)``
  (a SOCKS5 REP or an HTTP status, nothing is tunnelled) or ``hold_until_closed()`` (no answer at all). The wait runs in the thread of the connection and ends when the proxy closes.
* ``open_upstream(self, family, address, port) -> socket`` and ``exit_source(self, family, address, port) -> Optional[str]``: the socket towards the site, and the local address it leaves from (None: the system
  chooses). ``exit_source`` is the usual point; ``open_upstream`` is for a class that has to change the socket itself. An ``OSError`` is a failed try.
* ``decide_associate(self) -> Optional[int]``: what to do with a SOCKS5 UDP ASSOCIATE before the ``udp`` mode of the road acts on it. None (the default) is what the mode does; an int from 1 to 8 is the REP of a refusal the class makes whatever
  the mode is (the record is ``udp_refused`` with ``code``). A class that accepts the association and relays nothing does not use it: it leaves the mode ``both`` and drops every datagram in ``udp_forwards``.
* ``udp_forwards(self, host, port, family) -> bool``: whether the UDP relay forwards the datagram addressed to ``host``:``port``. False drops it (the record says ``dropped_class``).
* ``request_headers(self, method, target, headers) -> list of (name, value)``: the header lines the proxy writes to the site for a request of the absolute form, in the order it writes them.
* ``relay_response(self, conn, upstream) -> None``: carries the site's answer to the client for a request of the absolute form: the head, its order and its lines, the form of the body (chunked or with
  ``Content-Length``).
* ``reset_state(self) -> None``: a class that keeps a state between the connections it serves (a count, a set of destinations already seen) puts it back to what a new instance has; the lab calls it at the birth of
  every browser run, so each run meets the class as the first one does (the same rule, the same order). Take the lock the module already uses for that state. A class without a state does not override it.

SOCKS4 and the HTTP/2 CONNECT have no point of decision: a class that needs one adds it to ``Proxy`` first, with a default that does what the proxy did, and a test of that default.

THE ROAD. A class has a road: ``road(kind, policy, udp, names_only=..., by_name=..., klass=<id>)`` of ``_dualstack_matrix`` with the kind and the options the real proxies of the class have (the catalogue says the ingress, ``seen[].ingress``).
``by_name`` gives the proxy to the browser, ours and retail, by the name of a gateway that has several addresses (``_dualstack_services.GATEWAY_HOST``) and not by an address.
The class is part of the name of the road, so the double is a proxy of its own.

THE CELLS. A cell of a class is made as the cells of the proxy that takes names only (``_names_only_cells``): ours loads the workload through the road; retail loads it through THE SAME road, that is, through the same
double (``Cell.ref_outcome = Reference("clipx", workload, road=road)``); the cell is judged on the outcome first (``judge_outcome``): ours must load what retail loads through the double and fail where retail fails; when
that is green the readings are compared with the home line of the road (``ref_family``, ``ref_udp``). ``class_cell(cell_id, road, workload, ...)`` below makes the cell with that schema; a module may build the
``Cell`` itself with the same fields. Every cell of a module has ``road.klass`` equal to one of the ids of the module, and a ``ref_outcome`` through the same road: ``check_cells`` refuses the module that has not.

THE WAITS. An answer that comes after a time is a DATUM OF THE CLASS, written in the module as a constant next to the point that uses it, with the field of the entry of the catalogue it comes from in the comment:
``REPLY_AFTER_MS = 3050      # classes/<id>.json, response.refuses.after_ms.median`` (the value is the MEDIAN of the field of the entry, the same rule in every module; or ``response.slow_accept_ms`` for a CONNECT accepted late, ``response.holds`` for one that is never answered). A wait is never a
wait of the test: a test or a cell never sleeps to give the double time, and never reads a clock. And no assertion is about seconds: the verdict of a cell is what retail does through the same double (the outcome
of ours against the outcome of retail), and a test of a double asserts what it answered (the code, the order, the record), never how long it took.
"""
from __future__ import annotations

import dataclasses
import importlib
import inspect
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_proxies as proxies  # noqa: E402

if TYPE_CHECKING:      # the matrix imports this module inside its functions, and this one imports the matrix inside its own: no cycle at the top
    from _dualstack_matrix import Cell, Context, Road


#: The ``group`` of the cells of the classes.
GROUP = "proxy-class"


class MissingClassModule(ImportError):
    """A class of the registry has a module that does not exist: the class is not a class less, it is an error."""


@dataclass(frozen=True)
class ClassEntry:
    """What the lab does with one class of the catalogue: exactly one of ``module``, ``reason`` or ``covered_by``, or ``pending`` (no double yet: ``module`` may name the one to be written, ``note`` says what is missing)."""
    id: str
    module: Optional[str] = None
    reason: Optional[str] = None
    covered_by: Tuple[str, ...] = ()
    pending: bool = False
    #: For ``covered_by`` and ``pending``: where the correspondence was read, or what is missing.
    note: str = ""
    #: How a fixed rule of the double (by name or by order number, never random) stands for the "sometimes" seen on the real proxy of the class. Required for the classes that were seen to answer differently from one
    #: time to the next (``test_proxy_classes``).
    sometimes: str = ""
    #: Empty: the class is not on the path of the release. Filled: why it is on it, with where the catalogue says it was seen (``seen[].provider``, ``seen[].ingress``). A class on the path is never pending and has no ``reason``.
    path: str = ""
    #: For a class with a ``module``: why the matrix has NO cell of it although its double is written (the cell was taken out; the double and its unit tests stay). Empty: the class has a cell, as ``check_cells`` requires.
    cellless: str = ""
    #: For a class of a closed set that is not a class seen on a real proxy (``CLASSES_OF_THE_DECLARED_LIST``): the id of the entry of the list of the requests beyond retail (``tests/gates/proxy_requests_beyond_stock.json``) whose request its proxy refuses. The rule it stands for
    #: is the one of ``CLASSES_OF_THE_DECLARED_LIST``.
    declared_list: str = ""
    #: For a pending class: the day its double is due (``YYYY-MM-DD``; ``test_proxy_classes`` holds the date). Only a pending class has one.
    due: str = ""

    def __post_init__(self) -> None:
        if self.path and (self.pending or self.reason):
            raise ValueError("the class %s is on the path of the release: it is never pending and has no reason, it has a module or covered_by" % self.id)
        if self.due and not self.pending:
            raise ValueError("the class %s has a due date and is not pending: only a pending class has one" % self.id)
        if self.pending:
            if self.reason or self.covered_by:
                raise ValueError("the class %s is pending: it has no reason and no covered_by, only a module still to be written or a note" % self.id)
            if not self.note:
                raise ValueError("the class %s is pending with no note: a pending class is allowed only with its reason written (it is in the list of what is not measured, which blocks the publication from the sheet of the release)" % self.id)
        else:
            given = [name for name, value in (("module", self.module), ("reason", self.reason), ("covered_by", self.covered_by)) if value]
            if len(given) != 1:
                raise ValueError("the class %s must have exactly one of module, reason and covered_by (or be pending), it has %s" % (self.id, ", ".join(given) or "none"))
        if self.declared_list and (self.module is None or self.pending or self.path or self.cellless):
            raise ValueError("the class %s stands for an entry of the declared list: it has a written module, a cell and no path (it is not a class seen on a real proxy)" % self.id)
        if self.cellless and (self.module is None or self.pending):
            raise ValueError("the class %s says why it has no cell and has no written module: only a class with a double can be without a cell" % self.id)
        if self.module is not None and not self.module.startswith("_proxy_class_"):
            raise ValueError("the module of the class %s is named _proxy_class_<slug>, got %r" % (self.id, self.module))


def _plain_cells(policy: str) -> Tuple[str, ...]:
    """The cells ``proxy-<kind>-<policy>`` of the plain proxies (``_dualstack_matrix._proxy_cells``): the ones that tunnel to a name and to an address with an exit that has both families."""
    return tuple("proxy-%s-%s" % (kind, policy) for kind in ("http", "https", "socks5-both", "socks5-v4", "socks5-none", "socks4"))


NAMES_ONLY_CELLS = ("socks5-names-only", "http-names-only", "names-only-literal")

_NOT_COMPLETE = "to be remeasured: the bytes of the unexpected datagram were not stored"
_NOT_LOCAL = "not reproducible in the lab: the lab has one local resolver, not a resolver in another country than the exit"

_WHERE_IT_WAS_SEEN = "(the catalogue entry of the class, seen[].provider and seen[].ingress)"
_DUE = "2026-12-23"


def _seen(*where: str) -> str:
    """The ``path`` of a class that is on the path of the release because the catalogue has it seen on P2 or on P5 over SOCKS5."""
    return "seen on %s %s" % (" and ".join(where), _WHERE_IT_WAS_SEEN)


def _defect(where: str) -> str:
    """The ``path`` of a class that is on the path of the release because it is a defect that the release corrects."""
    return "a defect the release corrects, seen on %s %s" % (where, _WHERE_IT_WAS_SEEN)


def _predicted(where: str) -> str:
    """The ``path`` of a class that is MEASURED (the catalogue has it seen on ``where``) and is on the path of the release for another reason, a prediction from the public documentation of a provider,
    never seen on a real proxy, not a measurement."""
    return ("measured: the class was seen on %s %s; on the path as a prediction from the public documentation of a provider, "
            "never seen on a real proxy, not a measurement" % (where, _WHERE_IT_WAS_SEEN))


def _not_on_the_path(seen: str, why: str) -> str:
    """The ``note`` of a pending class: where the catalogue has it seen, and why that is not the path of the release (P2 or P5 over SOCKS5, and the defects it corrects)."""
    return "not on the path of the release: seen only on %s %s; %s; its double is due on %s" % (seen, _WHERE_IT_WAS_SEEN, why, _DUE)


#: Every class of the catalogue (``classes/*.json`` on main of the catalogue of the classes: 30 files; ``proxy-given-by-name`` is the road variant of the cells that give the proxy by name and ``socks5-takes-addresses`` the one of the cell of the proxy that takes addresses, with no file of their own), in the order of the catalogue, and the class of the lab that has no file of the catalogue yet: ``socks-reply-4-after-three-seconds-to-a-service-of-mozilla`` (measured on retail 159.0.1); ``socks-reply-4-to-connect-by-name-and-by-address`` (the run of tf-crawl through the proxy ISP-A of 20/12: 0x04 to the CONNECT by name and by address, the address its name resolves to, at 443 -> 0x04) is in the catalogue since 20/12 (``classes/socks-reply-4-to-connect-by-name-and-by-address.json``). ``tests/test_proxy_classes.py`` holds the list of the ids and refuses an id that is not in it or one that is missing. ``sometimes`` (the one place that says
#: how a fixed rule of the double stands for the "sometimes" of the real proxy) is filled for the classes whose double is written; the pending ones of ``test_proxy_classes.SOMETIMES_IDS`` have none yet, and are red
#: for being pending.
CLASSES: Dict[str, ClassEntry] = {entry.id: entry for entry in (
    ClassEntry("accepts-connect-after-about-five-seconds", path=_defect("P4 over HTTP"), module="_proxy_class_connect_5s",
               sometimes="The real proxy accepted late 66 of 345 CONNECTs (5 of 12 probes of the census, 2 of 13 CONNECTs of one page load), with no pattern worked out; the double delays the FIRST CONNECT to each of a fixed set of forms "
                         "(the DoH by name and by address, the name of the page, and the first other name) and serves every other CONNECT at once, so the same CONNECTs wait in every run and the late ones are never drawn at random. "
                         "What the cell judges is what the product does when some of its questions through the proxy come after the core's timeout and the others do not, against retail through the same double."),
    ClassEntry("accepts-connect-by-address-and-name", path=_seen("P2 over SOCKS5"), covered_by=_plain_cells("v4first") + _plain_cells("v6first"),
               note="the plain proxy tunnels to an IPv4 address and to a name (tests/_dualstack_proxies.py, Proxy._dial); the cells are those of the roads that have both families, on 443, each judged on the outcome against retail run through the same plain proxy "
                    "(Cell.ref_outcome, _dualstack_matrix.judged_on_the_outcome) and read against the home line of its road; the port 80 of the class is accepts-connect-to-port-80"),
    ClassEntry("accepts-connect-to-port-80", path=_seen("P2 over SOCKS5"), module="_proxy_class_port_80"),
    ClassEntry("accepts-udp-associate-returns-no-datagram", path=_seen("P5 over SOCKS5"), module="_proxy_class_udp_associate"),
    ClassEntry("dual-stack-name-family-varies", module="_proxy_class_family_varies", pending=True, due=_DUE,
               note=_not_on_the_path("P3 over HTTP", "the double is written with a fixed rule (the family of the name is decided by its name and by order, never drawn), which stands for the family that changes from one round to the next")),
    ClassEntry("dual-stack-name-resolves-to-ipv4", path=_seen("P2 over SOCKS5", "P5 over SOCKS5"), covered_by=_plain_cells("v4first"), note="the policy v4first of the plain proxy: a name with A and AAAA arrives in IPv4 (tests/_dualstack_proxies.py, order)"),
    ClassEntry("dual-stack-name-resolves-to-ipv6", covered_by=_plain_cells("v6first"), note="the policy v6first of the plain proxy: a name with A and AAAA arrives in IPv6 (tests/_dualstack_proxies.py, order)"),
    ClassEntry("exit-changes-every-connection-without-session", path=_seen("P5 over SOCKS5"), module="_proxy_class_exit_rotates"),
    ClassEntry("exit-changes-inside-session", module="_proxy_class_exit_rotates",
               sometimes="On the real session the exit measured twice in one run differed in 4 of 8 runs (3 to 5 of 8 on the entries and cores seen) and was the same in the others; the double changes the exit after the first connection to each destination, "
                         "and the core's probes of its launch (three IPv4 probes by name, and the lab zone maps all echo names to one address) and its check of the exit at the first page both connect to the same destinations, so EVERY run "
                         "meets a changed exit, and the runs that keep their exit are the plain proxy's fixed exit, which this class does not do. Nothing is random."),
    ClassEntry("exit-without-ipv6-family", path=_seen("P2 over SOCKS5", "P5 over SOCKS5"), module="_proxy_class_no_v6_exit"),
    ClassEntry("fails-sometimes-inside-session", path=_seen("P5 over SOCKS5"), module="_proxy_class_fails_sometimes",
               sometimes="The real entries (P5, SOCKS5) failed one request of six inside a sticky session, with REP=4 host unreachable, at the fifth position on one entry and at the sixth on the other (3 of 12 entries in the census, one failure per run of six, no rate: too few runs). The double fixes it by order instead of drawing it: of the CONNECTs by name to the echo hosts the core asks to measure the exit (at 443 and their twins at 80; the page and the browser's own services are never counted), the 5th of each run and every 6th after it (the 11th, the 17th) is answered with reply 4 at once and not dialled, and every other one is served; the count is put back by reset_state, so every run meets the same rule. The core's measurement at launch sends 10 such CONNECTs side by side, so which echo is the 5th is not fixed, and the exit the core declares is the same whichever it is; retail never asks an echo, so the rule fires on the leg of ours only. What the cell judges is what the product does when one of its questions about the exit fails, against retail through the same double. Nothing is random."),
    ClassEntry("fixed-exit-without-session-parameter", path=_seen("P2 over SOCKS5"), covered_by=("proxy-socks5-both-v4", "proxy-socks5-v4-v4", "proxy-socks5-none-v4"), note="the plain proxy has one exit and no session parameter (tests/_dualstack_proxies.py, Proxy.exit_source returns None): the double of the class is the plain SOCKS5 proxy with the exit v4 (classes/fixed-exit-without-session-parameter.json, double.today.reproduces, missing null); "
                    "each cell is judged on the outcome against retail run through the same proxy (Cell.ref_outcome, _dualstack_matrix.judged_on_the_outcome) and read against the home line of its road"),
    ClassEntry("gateway-name-has-several-addresses", path=_seen("P5 over SOCKS5"), module="_proxy_class_several_addresses"),
    ClassEntry("http-407-connection-close-without-credentials", module="_proxy_class_http407", pending=True, due=_DUE,
               note="not on the path of the release: seen behind P3 (catalogue f293b9f), no cell yet, due " + _DUE),
    ClassEntry("http-454-to-ipv6-literal", path=_defect("P3 over HTTP and HTTPS"), module="_proxy_class_http454",
               sometimes="The real gateway answered 454 to 5 of 5 CONNECTs to an IPv6 literal of the transparent run of the product (the 21 CONNECTs to an IPv4 literal or by name were tunnelled), to 1 of 14 of an earlier run and to 1 of 2 "
                         "probes of the census, with no pattern worked out; the double fixes the session where all are refused: EVERY CONNECT to an IPv6 literal at port 80 or 443 (and to the lab's address of the page, whose port stands for the "
                         "443 of the page) gets 454 after the wait, and a name, an IPv4 literal and any other port are tunnelled at once, so retail, which asks for names, loads through the double and the CONNECTs that fail are the ones the "
                         "product sends by address. What the cell judges is what the product does when every CONNECT it sends to an IPv6 address is refused with 454 on a gateway whose exit has both families, against retail through the same "
                         "double. Nothing is random and the double keeps no state."),
    ClassEntry("http-522-after-three-seconds-to-connect-by-name", module="_proxy_class_522_late",
               sometimes="The real proxy answered 522 for 11 of the 13 names the browser asked and tunnelled the other two; the double answers 522 for exactly one name, the host of the chain that signs the Remote Settings collections, on "
                         "every CONNECT to it, and tunnels every other name, so the same name fails in every run and the failing set is never drawn at random. What the cell judges is that the page the proxy does tunnel loads "
                         "as it does for retail when a name the browser asks in the background is answered late with 522."),
    ClassEntry("http-525-after-about-ten-seconds", path=_defect("P4 over HTTP"), module="_proxy_class_http525",
               sometimes="The real gateway answered 525 after about ten seconds to 10 of the 12 CONNECTs of the IPv4 family (addresses and IPv4-only names, ports 80 and 443) in 1 of 3 sessions, served the other two with 200 (after 2181 ms "
                         "and after 8223 ms, both by an IPv4 literal at port 443) and answered all of them with 200 in the other two sessions. The double fixes it by the kind of destination and by order instead of drawing it: every CONNECT to an "
                         "IPv4-only name and every IPv4 literal at port 80 gets 525 after the wait; the first two IPv4 literals at port 443 of each run (the order is counted by the proxy and put back by reset_state) are served after the "
                         "two waits of the entry; every later one gets 525; every IPv6 destination gets 400 after about three seconds, as in every session of the entry; a name with both families (the page, the hosts of the browser's own "
                         "services, which retail asks and the entry served with 200) and any other port are served at once, so retail loads through the double and the CONNECTs that wait are the ones the product's measurement of its exit sends. "
                         "The sessions in which the entry served everything with 200 are the plain proxy's, which this class does not do. Nothing is random."),
    ClassEntry("ipv6-literal-fails-name-works", module="_proxy_class_v6_literal", pending=True, due=_DUE,
               note=_not_on_the_path("P1 and P3 over HTTP, HTTPS and SOCKS5", "none of them is P2 or P5 over SOCKS5 and the release corrects no defect of this class")),
    ClassEntry("proxy-given-by-name", module="_proxy_class_proxy_by_name"),
    ClassEntry("socks5-takes-addresses", module="_proxy_class_takes_addresses"),
    ClassEntry("socks-reply-4-to-connect-by-name-and-by-address", module="_proxy_class_socks5_unreachable"),
    ClassEntry("refuses-connect-to-address-accepts-name", path=_seen("P5 over SOCKS5"), covered_by=NAMES_ONLY_CELLS, note="the proxy that takes names only: reply 2 or 403 for an address, a tunnel for a name (tests/_dualstack_matrix.py, _names_only_cells)"),
    ClassEntry("refuses-udp-associate", path=_seen("P5 over SOCKS5"), module="_proxy_class_udp_associate"),
    ClassEntry("resolves-names-at-resolver-in-another-country", reason=_NOT_LOCAL),
    ClassEntry("response-chunked-to-content-length", module="_proxy_class_headers", pending=True, due=_DUE,
               note=_not_on_the_path("P1 and P5 over HTTP and HTTPS", "the class is about the answer of a proxy to a request of the absolute form, which only an HTTP proxy carries; no SOCKS5 ingress has it")),
    ClassEntry("response-headers-reordered", module="_proxy_class_headers", pending=True, due=_DUE,
               note=_not_on_the_path("P4 over HTTP", "the class is about the answer of a proxy to a request of the absolute form, which only an HTTP proxy carries")),
    ClassEntry("rewrites-request-headers-absolute-form", module="_proxy_class_rewrites_headers",
               sometimes="Every probe of the census (14 of 14) saw the request in the form of the origin, with the headers in another order and no Proxy-Authorization; what else an entry did (Connection changed or removed, Via added, a header of a provider-specific name added, Accept-Encoding removed) "
                         "was done by some entries in 2 of 2 probes and by others in none, and Via, the added header and the removal of Accept-Encoding were each seen in one probe of an entry whose other probe did not do it. The double does what every probe saw, the same to every request: the lines in order of their name, "
                         "no Proxy-Authorization, and the Connection of the proxy (which is the plain proxy's own, close) in place of the browser's. It does not add Via or the header of the provider and does not remove Accept-Encoding. Nothing is random."),
    ClassEntry("socks-reply-4-after-three-seconds-to-connect-by-name", path=_seen("P5 over SOCKS5"), module="_proxy_class_reply4_late",
               sometimes="The real entries answered 4 for only some of their CONNECTs by name (14 of 24 in one measure, 1 of 26 in the other) and tunnelled the rest, the page included; which names failed was not the same on the two entries. "
                         "The double fixes the choice by name instead of drawing it: always the same names get reply 4 after the wait (Firefox's own hosts of the lab and the first name the core asks at its start), and every other name, "
                         "the page's included, is tunnelled at once."),
    ClassEntry("socks-reply-4-to-every-name-but-the-document", module="_proxy_class_reply4_late", declared_list="engine-doh-tunnel"),
    ClassEntry("socks-reply-unanswered-within-three-seconds", path=_seen("P5 over SOCKS5"), module="_proxy_class_unanswered",
               sometimes="On the real entries a share of the attempts got no answer, in every form and with no run in which every attempt was lost (143 of 634 attempts on one entry), so the same destination was answered on another attempt. "
                         "The double holds the first CONNECT to each port of the session, in whatever form (name, IPv4 literal, IPv6 literal), and the greeting of the second connection, and serves every other attempt: no attempt is unanswered twice, and nothing is random. "
                         "The port as the memory of the double, and the port of the page as the one where a held CONNECT proves the rule fired, are choices of the lab beyond the words of the catalogue, which names the ports 443 and 80 only."),
    ClassEntry("socks-reply-4-after-three-seconds-to-a-service-of-mozilla", module="_proxy_class_refuses_service",
               sometimes="Measured on retail 159.0.1: a SOCKS5 proxy that answers reply 4 after 3.0 s to the CONNECT to content-signature-2.cdn.mozilla.net is followed by the browser resolving the name itself and "
                         "connecting direct (netwerk/protocol/http/nsHttpChannel.cpp:9777-9788 and 4047-4081, network.proxy.failover_direct true, for the channels that are be-conservative). That measure is one refusal of one name; the double refuses by name and by port instead of drawing: "
                         "EVERY CONNECT by name to the two hosts of Mozilla that the lab answers (the server of Remote Settings and the host of the chain that signs its collections) at port 443 gets reply 4 after the wait, and every other name, port and literal is served, so the page loads as for retail and "
                         "the CONNECTs that fail are the ones the browser sends in its own background. What the cell reads is whether the browser then asks the resolver of its own machine for the names the double refused (``direct.after_refusal``), as retail does. Nothing is random. The class is on no "
                         "file of the catalogue of the proxies yet: its measure is the run of retail 159.0.1 described above.",
               cellless="The cell of this class left the matrix: the browser of ours never puts to the proxy the names of the services of Mozilla that the double refuses, so the cell read ours against a refusal it never met and proved nothing about the product. The double stays, with its option and the unit tests of the check; the cell is to come back after the 77, when a run can show that ours puts those names to the proxy."),
    ClassEntry("udp-carries-every-port", path=_seen("P2 over SOCKS5"), module="_proxy_class_udp_every_port"),
    ClassEntry("udp-only-to-port-443", path=_predicted("P1 and P3 over SOCKS5"), module="_proxy_class_udp_443"),
    ClassEntry("udp-returns-unexpected-datagram", reason=_NOT_COMPLETE),
)}


def entry_of(klass: str) -> ClassEntry:
    """The entry of the class ``klass``; an id that is not in the catalogue is an error that names it."""
    try:
        return CLASSES[klass]
    except KeyError:
        raise KeyError("no class %r in the registry of the classes of proxies (tests/_proxy_classes.py)" % klass) from None


#: The classes that have a double and NO cell in the matrix, a declared debt and a closed set (``ClassEntry.cellless`` says why for each): a class that is not here has a cell, and a class that is here has none. ``cellless_problems`` holds the two to it.
CLASSES_WITHOUT_A_CELL = frozenset({"socks-reply-4-after-three-seconds-to-a-service-of-mozilla"})


def cellless_problems(classes: Optional[Dict[str, ClassEntry]] = None, cells: Optional[Iterable["Cell"]] = None, declared: Iterable[str] = CLASSES_WITHOUT_A_CELL) -> List[str]:
    """The reasons why the classes with no cell are not exactly ``declared``, in both directions: a class that says it has no cell (``ClassEntry.cellless``) and is not declared; a declared class that has no ``cellless`` or that has a cell in ``cells`` (the catalogue of cells of the matrix) again."""
    import _dualstack_matrix as m
    entries = CLASSES if classes is None else classes
    found = list(m.cells_catalogue() if cells is None else cells)
    declared = set(declared)
    problems = ["the class %s says it has no cell (cellless) and is not one of the classes declared without a cell: it is a new debt, which is declared in CLASSES_WITHOUT_A_CELL or has its cell" % entry.id
                for entry in entries.values() if entry.cellless and entry.id not in declared]
    for klass in sorted(declared):
        if klass not in entries or not entries[klass].cellless:
            problems.append("the class %s is declared without a cell and its entry has no cellless: the reason is to be written, or the class is no longer declared" % klass)
        elif any(cell.road is not None and cell.road.klass == klass for cell in found):
            problems.append("the class %s is declared without a cell and has one again in the matrix: it is taken out of CLASSES_WITHOUT_A_CELL and loses its cellless" % klass)
    return problems


#: The classes of the lab that are NOT classes seen on a real proxy: each is the variant, by a rule of the lab, of a class that was seen (its double is the one of that class), and it exists because of this rule of the list of the requests beyond retail
#: (``tests/gates/proxy_requests_beyond_stock.json``): for every entry of the list, the DoH tunnel included, there is a cell in which the proxy refuses the request; where retail loads the page, ours loads it, and the DoH through the proxy does not decide whether the
#: page loads. They are a closed set: the ids of the catalogue of the classes seen (``tests/test_proxy_classes.py``) do not include them. ``ClassEntry.declared_list`` names the entry of the list of each, and ``declared_list_problems`` holds the two to it.
CLASSES_OF_THE_DECLARED_LIST = frozenset({"socks-reply-4-to-every-name-but-the-document"})


def declared_list_problems(classes: Optional[Dict[str, ClassEntry]] = None, cells: Optional[Iterable["Cell"]] = None, declared: Iterable[str] = CLASSES_OF_THE_DECLARED_LIST,
                           entries: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    """The reasons why the classes of the declared list are not exactly ``declared``, in both directions: a class that names an entry of the list (``ClassEntry.declared_list``) and is not declared; a declared class that names none, or an entry that the list does not have, or whose
    entry does not name every cell of the class in the matrix (``entries``: the list of the file, the default is the file; ``cells``: the catalogue of cells of the matrix)."""
    import _dualstack_matrix as m
    import _proxy_requests_beyond_stock as listed
    known = CLASSES if classes is None else classes
    found = list(m.cells_catalogue() if cells is None else cells)
    by_id = {entry["id"]: entry for entry in (listed.load_declared() if entries is None else entries)}
    declared = set(declared)
    problems = ["the class %s names an entry of the declared list (declared_list) and is not one of the classes declared for it: it is declared in CLASSES_OF_THE_DECLARED_LIST, or it is a class of the catalogue" % entry.id
                for entry in known.values() if entry.declared_list and entry.id not in declared]
    for klass in sorted(declared):
        entry = known.get(klass)
        if entry is None or not entry.declared_list:
            problems.append("the class %s is declared for the declared list and its entry names no entry of it (declared_list): the entry is to be written, or the class is no longer declared" % klass)
            continue
        listed_entry = by_id.get(entry.declared_list)
        mine = sorted(cell.id for cell in found if cell.road is not None and cell.road.klass == klass)
        if listed_entry is None:
            problems.append("the class %s names the entry %s, which the declared list does not have" % (klass, entry.declared_list))
        elif not mine:
            problems.append("the class %s is declared for the entry %s and has no cell in the matrix: the cell that proves the entry is the reason of the class" % (klass, entry.declared_list))
        else:
            missing = [cell_id for cell_id in mine if cell_id not in listed_entry.get("cells", [])]
            if missing:
                problems.append("the entry %s of the declared list does not name the cells %s of the class %s: the entry names the cells that prove it" % (entry.declared_list, missing, klass))
    return problems


def modules() -> Dict[str, Tuple[str, ...]]:
    """The module of each double that is written and the ids it serves, in the order of the registry. A pending class is left out: its module is still to be written (``pending_ids``)."""
    found: Dict[str, List[str]] = {}
    for entry in CLASSES.values():
        if entry.module is not None and not entry.pending:
            found.setdefault(entry.module, []).append(entry.id)
    return {name: tuple(ids) for name, ids in found.items()}


def load_module(name: str):
    """Import the module of a class. A module that does not exist is a ``MissingClassModule`` that names it; an error inside the module (a missing import of its own) is its own error, never taken for a missing module."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as failure:
        if failure.name == name:
            raise MissingClassModule("the module tests/%s.py does not exist, and tests/_proxy_classes.py (CLASSES) or tests/_dualstack_matrix.py (CELL_MODULES) names it: write it, or take it out of the list that names it" % name) from None
        raise


def proxy_class(klass: str) -> type:
    """The subclass of ``Proxy`` that is the double of the class ``klass``: the ``PROXY`` of its module. A class with no module (a reason, cells that already exist, or nothing yet) has no double: an error."""
    entry = entry_of(klass)
    if entry.module is None or entry.pending:
        why = "no double yet: " + (entry.note or entry.module) if entry.pending else entry.reason if entry.reason else "covered by the cells " + ", ".join(entry.covered_by)
        raise ValueError("the class %s has no double of its own (%s)" % (klass, why))
    module = load_module(entry.module)
    proxy = getattr(module, "PROXY", None)
    if not (isinstance(proxy, type) and issubclass(proxy, proxies.Proxy) and proxy is not proxies.Proxy):
        raise TypeError("PROXY of %s must be a subclass of _dualstack_proxies.Proxy, got %r" % (entry.module, proxy))
    return proxy


def check_cells(name: str, found: List["Cell"]) -> List["Cell"]:
    """The cells ``found`` that the module ``name`` (an entry of ``_dualstack_matrix.CELL_MODULES``) brought. EVERY module of ``CELL_MODULES`` is checked, the registry's or another coordinator's: each cell has a road and a ``ref_outcome``
    through that road (retail through the same double, the rule of the matrix); a cell that has not is an error that names it. For a module the registry holds there are also the checks of the class: each cell has a road of one of the
    module's classes, and every class of the module has a cell (but a class that says why it has none, ``ClassEntry.cellless``)."""
    import _dualstack_matrix as m
    ids = modules().get(name)
    for cell in found:
        if ids is not None and (cell.road is None or cell.road.klass not in ids):
            raise ValueError("the cell %s of %s has the road %s, whose class is not one of %s" % (cell.id, name, cell.road.name if cell.road is not None else None, ", ".join(ids)))
        if cell.road is None:
            raise ValueError("the cell %s of %s has no road: it must have one, and a ref_outcome through it" % (cell.id, name))
        if cell.ref_outcome is None or cell.ref_outcome.road != m.retail_through(cell.ref_outcome.workload, cell.road).road:
            raise ValueError("the cell %s of %s has no ref_outcome through its own road: retail must pass through the same double" % (cell.id, name))
    if ids is None:
        return found
    missing = [klass for klass in ids if not CLASSES[klass].cellless and not any(cell.road.klass == klass for cell in found)]
    if missing:
        raise ValueError("%s has no cell for the class %s" % (name, ", ".join(missing)))
    return found


def check_covered_by(cells: Iterable["Cell"]) -> None:
    """The rule of ``covered_by``: every cell it names exists in ``cells`` (the catalogue of cells) and has a ``ref_outcome`` through the road of the cell, that is, stock behind the same double (rule C4). An error names the class and the cell."""
    import _dualstack_matrix as m
    by_id = {cell.id: cell for cell in cells}
    for entry in CLASSES.values():
        for cell_id in entry.covered_by:
            cell = by_id.get(cell_id)
            if cell is None:
                raise ValueError("the class %s is covered by the cell %s, which is not in the catalogue of cells" % (entry.id, cell_id))
            if cell.road is None or cell.ref_outcome is None or cell.ref_outcome.road != m.retail_through(cell.ref_outcome.workload, cell.road).road:
                raise ValueError("the class %s is covered by the cell %s, which has no ref_outcome through its own road: stock must run behind the same double" % (entry.id, cell_id))


#: The two legs of a cell: ours and retail.
LEGS = ("ours", "retail")


def check_rule_contract(name: str, module: Any, found: List["Cell"], ids: Tuple[str, ...]) -> None:
    """The contract of a module about ``rule_fired`` (see THE CONTRACT above), checked on ``module`` (the module ``name``), its cells ``found`` and the ids of its classes ``ids``: ``rule_fired(cell, leg, records)`` is callable;
    ``LEGS_WITHOUT_THE_REQUEST`` and ``LEGS_NOT_OWED`` (empty if absent) map a cell of the module to legs that are ``"ours"`` or ``"retail"``, each with a reason, and never the same leg of a cell in both; and every class of the module has a cell
    in which the leg ``"ours"`` is in neither."""
    rule = getattr(module, "rule_fired", None)
    if not callable(rule):
        raise ValueError("%s has no callable rule_fired(cell, leg, records): the module says when the rule of its class fired" % name)
    if list(inspect.signature(rule).parameters) != ["cell", "leg", "records"]:
        raise ValueError("rule_fired of %s takes (cell, leg, records), it takes %s" % (name, list(inspect.signature(rule).parameters)))
    if hasattr(module, "readings") and (not callable(module.readings) or list(inspect.signature(module.readings).parameters) != ["cell", "leg", "records"]):
        raise ValueError("readings of %s takes (cell, leg, records): the columns the module adds to the readings of a leg" % name)
    if hasattr(module, "context_rule_fired") and (not callable(module.context_rule_fired) or list(inspect.signature(module.context_rule_fired).parameters) != ["cell", "leg", "records"]):
        raise ValueError("context_rule_fired of %s takes (cell, leg, records): the rule of the road of the second context of a cell" % name)
    cell_ids = {cell.id for cell in found}
    not_held: Dict[str, Set[str]] = {}
    for table in ("LEGS_WITHOUT_THE_REQUEST", "LEGS_NOT_OWED"):
        for cell_id, legs in getattr(module, table, {}).items():
            if cell_id not in cell_ids:
                raise ValueError("%s of %s names the cell %s, which is not a cell of the module" % (table, name, cell_id))
            for leg, why in legs.items():
                if leg not in LEGS:
                    raise ValueError("%s of %s names the leg %r of the cell %s: a leg is one of %s" % (table, name, leg, cell_id, ", ".join(LEGS)))
                if not (isinstance(why, str) and why.strip()):
                    raise ValueError("%s of %s has no reason for the leg %s of the cell %s" % (table, name, leg, cell_id))
                if leg in not_held.setdefault(cell_id, set()):
                    raise ValueError("%s has the leg %s of the cell %s both without the request and not owing it: one of the two is true" % (name, leg, cell_id))
                not_held[cell_id].add(leg)
    if hasattr(module, "retail_waits_for"):
        waits = module.retail_waits_for
        if not callable(waits) or list(inspect.signature(waits).parameters):
            raise ValueError("retail_waits_for of %s takes nothing: the fields of the record the retail run waits for" % name)
        fields = waits()
        if not (isinstance(fields, dict) and fields and all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in fields.items())):
            raise ValueError("retail_waits_for of %s answers %r: it must be a non-empty object of field names and texts" % (name, fields))
    probed = getattr(module, "PROBED_CELLS", None)
    if probed is not None or hasattr(module, "probe_argv") or hasattr(module, "probe_problems"):
        if not (isinstance(probed, tuple) and probed and all(cell_id in cell_ids for cell_id in probed) and callable(getattr(module, "probe_argv", None)) and callable(getattr(module, "probe_problems", None))):
            raise ValueError("%s has PROBED_CELLS, probe_argv and probe_problems together, or none of them: PROBED_CELLS is a non-empty tuple of cells of the module and the two others are callable (%r)" % (name, probed))
    for klass in ids:
        if not CLASSES[klass].cellless and not any(cell.road is not None and cell.road.klass == klass and "ours" not in not_held.get(cell.id, ()) for cell in found):
            raise ValueError("every cell of the class %s of %s declares ours without the request: the class is proven nowhere the product sends the request" % (klass, name))


def class_cell(cell_id: str, r: "Road", workload: str = "dual-only", checks: Tuple[str, ...] = ("exit-asked",), unreachable: Tuple[str, ...] = (), executor: Optional[str] = None,
               contexts: Tuple["Context", ...] = (), ref_reads: Tuple[str, ...] = ()) -> "Cell":
    """The cell of a class, with the schema of ``_names_only_cells``: ours through the road ``r``, the outcome judged against retail through THE SAME road (``ref_outcome``), the readings against the home line of the road
    (``ref_family``, ``ref_udp``, ``road_expects_v6``). ``r.klass`` must be set. ``checks`` and ``unreachable`` are those of ``Cell`` (``exit-asked`` reads the exit measured through the proxy). ``executor`` is the one of the cell
    (``EXECUTOR_PLAIN``: the visit of the plain page, which the home line and retail through the road make too, and which has no reference of the UDP); None is the executor of the cells of the matrix. ``contexts`` are the contexts of the cell that are on its own road (``Cell.contexts``;
    one on another road has its own ``ref_context_outcome``, set by the module with ``dataclasses.replace``), and ``ref_reads`` the prefs retail through the road reads from its own browser (``Reference.reads``). Call it inside ``cells()``."""
    import _dualstack_matrix as m
    if not r.klass:
        raise ValueError("the road of the cell %s has no class: road(..., klass=<id>)" % cell_id)
    kind = executor or m.EXECUTOR_CELLS
    family, udp = m.road_references(r)
    return m.Cell(cell_id, GROUP, "clipx", road=r, workload=workload, prefs=m._ours_proxy_prefs(), ref_family=m.Reference(family.net, workload, executor=kind),
                  ref_udp=m.Reference(udp.net, workload) if udp is not None and kind == m.EXECUTOR_CELLS else None, expect_v6=m.road_expects_v6(r, family), ref_outcome=dataclasses.replace(m.retail_through(workload, r, kind), reads=tuple(ref_reads)),
                  checks=checks, unreachable=unreachable, executor=kind, windows_home=family.net if family.net == m.WINDOWS_IPV4_ONLY_HOME else None, contexts=contexts)


def pending_ids() -> List[str]:
    """The ids of the classes that have no double yet, in the order of the registry: each has its reason written, none has a cell in the matrix, and together they are the list of what is not measured."""
    return [entry.id for entry in CLASSES.values() if entry.pending]

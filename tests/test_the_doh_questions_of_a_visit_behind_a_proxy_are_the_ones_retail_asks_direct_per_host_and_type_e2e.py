"""E2E: the DoH questions of a visit behind a proxy are, for each host and each type, no more than the ones retail Firefox 162 asks connected directly.

WHAT READS IT. No page reads these questions. The server that answers them reads them: the DoH provider of a user (the FakeDoh of the lab here). A browser that asks it for the A record of a name twice, where retail asks once, sends the
user's environment more requests than retail does (a provider that counts or limits the requests of a client sees a client that retail is not). It is a request to the environment of the user, not a reading of a site, and this test is its measure.
It proves what the FakeDoh counted, host by host and type by type, in a visit of new names. It does not prove what a page sees (it sees none of it), nor the questions of the names a browser asks for itself (the connectivity check, the
background services, the host of the provider): those are printed in the message and never judged.

THE VISIT. ``SEGMENTS`` parts, the same names for every arm of one shape and never resolved before: the page of a new top-level site (``Lab.new_top_level_url``) and from it one fetch of a new third-party name of the h2 site (``Lab.new_url``). Every host
of the visit is judged (the four of the pages and the four of the third parties), each with its role. The test waits for the end of every fetch (an event, with a deadline that only ends a blocked run); it counts nothing on a clock.
TWO SHAPES OF NAMES, each with a reference of its own: ``a-only`` (the names have an A record, as the lab has always made them) and ``dual-stack`` (the names have an A and an AAAA record, as the sites of the world do: ``FakeDoh.names`` maps the name to
``("127.0.0.1", "::1")``). The page loads in every arm of the dual-stack shape and no time decides it: nothing listens on ``::1`` at the port of the site, so retail connected directly is refused at once (or has no IPv6 loopback and fails at once) and goes
on to the IPv4 address, and behind a proxy no browser connects to a site at all, the proxy resolves the name itself (``Lab.resolve``, IPv4) and the browser asks the DoH for it and nothing else.

THE REFERENCE. Retail Firefox 162 connected DIRECTLY (``_retail_driver``), TRR mode 3 to the FakeDoh (``Lab.provider_prefs``), the prefs of a retail user that the lab turns off for retail and that decide whether a channel asks the HTTPS record of its origin
(``_trr_columns.RETAIL_USER_PREFS``: without the connectivity service the channel does not ask it), and Happy Eyeballs on from the start: ``network.http.happy_eyeballs_enabled`` true as a pref of the user in the profile. In the release Happy Eyeballs
is turned on by the rollout ``happy-eyeballs-release-rollout`` (bucket 10000 of 10000), which writes the default branch of that pref (toolkit/components/nimbus/FeatureManifest.yaml:3445-3450; the default of the pref is ``@IS_NIGHTLY_BUILD@``,
modules/libpref/init/StaticPrefList.yaml:17339-17342). The lab has no Nimbus server, so the state after the rollout is given as a pref, to both arms, and never by waiting for a rollout. Before the visit retail reads its prefs back with a chrome script
(``READ_JS``): Happy Eyeballs true on the user branch and the mode and the URI of the TRR the ones it was given, or the control is broken (``BrokenControl``) and says no finding about ours. The reference is one run for each shape of names, made when the module first needs it: both kinds of proxy are
compared with the run of their shape. THE EXPECTED NUMBER IS THE ONE OF THAT RUN, host by host and type by type, never a number written in the test. With Happy Eyeballs on from the start retail asks, for every host of names that have only an A record, the HTTPS
record once (``_<port>._https.<host>``), the A record twice and the AAAA record once (the measure of run 50545071210, jobs 155961678165 on Linux and 155961583645 on Windows); the one-of-each of the catalogue that this cell replaces was the state with Happy Eyeballs off, because
in the measure of the catalogue the questions of the page came before the rollout turned Happy Eyeballs on. The reference is a broken control (``BrokenControl``, printing its table) only when the visit lacks a role or when a type that the lab has the record of was
never asked: A always, AAAA for the dual-stack names, and HTTPS only for a name for which the lab serves an HTTPS record (the FakeDoh of this cell serves none, so retail is not held to one) (``_doh_questions_per_host.control_problems``).

WHY THE REFERENCE IS RETAIL CONNECTED DIRECTLY WITH TRR ON. The reference of these questions is the user at home: retail Firefox with its DoH provider on, on its own line. Behind a proxy the product must stay the normal user with the line he has
at home, so what it asks the DoH of that user is what the same user asks it at home, for each host and each type, and no more (the DoH provider is part of the environment of the user, and a client that asks it more than the user's Firefox does
is a client that the provider sees and retail is not). Retail Firefox behind a proxy is not a reference for these questions: behind an HTTP proxy it does not ask the DoH for the names of the sites, because the proxy resolves them, so there
is nothing to compare with. Retail behind the same double (the third arm, below) serves for the outcome only: that ours loads the pages and ends the fetches where retail does.

OURS. Launched as the product launches it behind the HTTP and the SOCKS5 proxy of the lab (``_start_proxy``), with ``extra_prefs`` the same pref of Happy Eyeballs (the real product receives it from the same rollout as retail) and the DoH provider of
the test (``_doh_servers.DOH_PROVIDER_PREFS``) reached THROUGH the proxy, as the cell of the fake web reaches it: the proxy ends the CONNECTs to port 443 of the DoH host and of its bootstrap at the FakeDoh (``LabProxy.serve_hosts``, given to ``ours_tab``
as ``routes``). The exit of ours is DISCOVERED through the proxy, never declared (the rule of the cells behind a proxy): the echoes of the lab answer the question the core asks while it launches (``_echoes``, ``_dualstack_matrix.check_exit_asked``).
LIMIT: the pref of Happy Eyeballs reaches ours as a pref (the lab has no rollout), and the read-back from the running browser is made for retail only: for ours what is read is the ``user.js`` the core wrote in its profile, which must hold the pref true
(a profile that does not is a broken control, not a finding), so the cell does not prove that the running browser of ours holds it.

WHAT IS COUNTED, AND WHEN. The questions of an arm are the ones the FakeDoh recorded from the index read before the browser started, and they are read after the browser ended and the FakeDoh has no connection in service (``FakeDoh.wait_closed``, an event with a
deadline): a deadline that passes is a red that says ``BLOCKED`` and reads no count. For every host and every type the count of ours must be at most the count of the reference, and a type or a name that retail does not ask and ours does is red. The test is written to be red on an engine whose browser
asks one AAAA question more than retail for every host (ours 1, 2, 2 against retail 1, 2, 1): ``test_the_doh_questions_of_a_visit_are_judged_per_host_and_type.py`` holds that case on records.

THE OUTCOME AGAINST STOCK. The rule of the cells behind a proxy: a third arm, retail Firefox 162 with its default prefs behind a NEW instance of the same proxy double (``_dualstack_cells.retail_road_prefs``, no DoH: the proxy resolves the names), is the control of
the outcome: it must load EVERY part of the visit (the page loaded and the fetch ended with no error, ``_doh_questions_per_host.stock_problems``), and a stock that did not is a broken control (``BrokenControl``, no finding about ours, with the part and the
reason), never a part that ours is excused from. Then ours loads every part too (``_doh_questions_per_host.against_stock``). It says nothing of the questions: stock has no DoH there.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail) and part 2 of the jobs ``e2e-network-cells`` and ``e2e-network-cells-windows`` of .github/workflows/e2e.yml (part 1 is the CONNECTs to a proxy that asks for credentials), with the retail build they fetch. The step has 3 minutes: its duration was 51 seconds on Linux and 64 seconds on Windows in run 50549935938, and 3 minutes is the double of the longest rounded up to a whole minute.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import pytest

import _doh_questions_per_host as judge
import _dualstack_cells as cells
import _dualstack_matrix as matrix
import _dualstack_nimbus as nimbus
import _dualstack_services as services
import _doh_servers
import _trr_columns
from _lab_echoes import _echoes
from _proxy_lab import FETCH_DEADLINE_S, Lab, LabProxy, _retail_driver, _start_proxy, host_of, ours_profile, ours_tab
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The pages of the visit, each with one fetch of a third-party name.
SEGMENTS = 4
#: The deadline for the FakeDoh to end the service of its last connection after a browser ended: the guard of a blocked run, never a measure (a healthy wait ends at the event).
CLOSE_GUARD_S = 60
HAPPY_EYEBALLS = "network.http.happy_eyeballs_enabled"
#: The state of Happy Eyeballs after the rollout of the release, given to both arms (see the docstring of the module).
HAPPY_EYEBALLS_PREFS = {HAPPY_EYEBALLS: True}
#: The prefs of ours: the DoH provider of the test, which the proxy ends at the FakeDoh, and Happy Eyeballs.
OURS_PREFS = dict(_doh_servers.DOH_PROVIDER_PREFS, **HAPPY_EYEBALLS_PREFS)
ECHO_PORT = services.HTTPS_PORT
#: The shapes of the names of a visit: only an A record, and an A and an AAAA record (the two stacks of the sites of the world).
A_ONLY, DUAL_STACK = "a-only", "dual-stack"
SHAPES = (A_ONLY, DUAL_STACK)
#: The addresses of a dual-stack name: IPv4 and IPv6 loopback.
DUAL_ADDRESSES = ("127.0.0.1", "::1")
CONNECT = "CONNECT"

#: What the retail browser holds before the visit: the pref of Happy Eyeballs, whether it is on the user branch, and the mode and the URI of the TRR.
READ_JS = """
return JSON.stringify({
  happyEyeballs: Services.prefs.getBoolPref("network.http.happy_eyeballs_enabled"),
  onUserBranch: Services.prefs.prefHasUserValue("network.http.happy_eyeballs_enabled"),
  mode: Services.prefs.getIntPref("network.trr.mode"),
  uri: Services.prefs.getStringPref("network.trr.uri"),
});
"""
WHERE = "tests/_doh_questions_per_host.py judges, tests/_proxy_lab.py starts the lab and the proxy, tests/_doh_servers.py FakeDoh records the questions"
RULE = ("rule: behind a proxy the browser does not ask the DoH provider of the user more than retail Firefox asks it connected directly, for each host and each type "
        "(do not ask the environment of the user, its proxy, its network, its DoH provider, for more than retail asks)")


# ------------------------------------------------------------------------------------------------------- the names and the questions
def hosts_of(tops: Sequence[str], thirds: Sequence[str]) -> Dict[str, str]:
    """``{host: role}`` of every host of the visit, the pages first."""
    found = {host_of(url): judge.TOP for url in tops}
    found.update({host_of(url): judge.THIRD for url in thirds})
    return found


def make_dual_stack(lab: Lab, urls: Sequence[str]) -> None:
    """Gives the names of ``urls`` an AAAA record next to their A record (``FakeDoh.names``: the name maps to both addresses). Nothing else of the lab changes: the sites listen on IPv4 only, as they always did."""
    for url in urls:
        lab.doh.names[host_of(url)] = DUAL_ADDRESSES


def https_served_hosts(lab: Lab, hosts: Mapping[str, str]) -> List[str]:
    """The hosts for which the FakeDoh of the lab serves an HTTPS record (the name ``_<port>._https.<host>`` is in its ``https_records`` or ``records``): a reference is held to an HTTPS question for those only. None in this cell."""
    port = lab.h2_site.port
    return [host for host in hosts if "_%d._https.%s" % (port, host) in lab.doh.https_records or ("_%d._https.%s" % (port, host), judge.QTYPE_HTTPS) in lab.doh.records]


def _route_doh(lab: Lab, proxy: LabProxy) -> None:
    """The proxy ends a CONNECT to port 443 of the DoH host and of its bootstrap at the FakeDoh of the lab (``LabProxy.serve_hosts``), before the browser starts."""
    proxy.serve_hosts([_doh_servers.DOH_HOST, _doh_servers.DOH_BOOTSTRAP], ("127.0.0.1", lab.doh.port), _doh_servers.DOH_PORT)


def _questions_after(lab: Lab, start: int, who: str) -> List[judge.Question]:
    """The questions the FakeDoh recorded from ``start`` on, read when the FakeDoh has no connection in service; a run that is still served at the guard is ``BLOCKED`` and gives no count."""
    if not lab.doh.wait_closed(CLOSE_GUARD_S):
        pytest.fail("BLOCKED, no count read: the FakeDoh of the lab still serves a connection %s s after %s ended. Where: the connections of the FakeDoh (tests/_doh_servers.py FakeDoh.wait_closed). What: a "
                    "connection that nobody closes holds questions that are not all recorded yet. How to fix: find the process that still holds a connection to the DoH of the lab and end it; no count is read from a run that did not end. %s"
                    % (CLOSE_GUARD_S, who, RULE), pytrace=False)
    return [(q.name, q.qtype) for q in lab.doh.queries_after(start)]


# ------------------------------------------------------------------------------------------------------- the visit
def _visit(evaluate: Any, pause: Any, goto: Any, tops: Sequence[str], thirds: Sequence[str]) -> List[Dict[str, Any]]:
    """The parts of the visit in one browser: what each did (``loaded``, ``error`` of the fetch, ``why`` the page did not load). A page that did not load is a part with ``loaded`` false; a fetch that does not end within the deadline fails the test."""
    parts: List[Dict[str, Any]] = []
    for number, (top, third) in enumerate(zip(tops, thirds), 1):
        part: Dict[str, Any] = {"loaded": False, "error": None}
        parts.append(part)
        try:
            goto(top)
        except Exception as failure:       # a page that does not load is a finding about that browser, said with its reason
            part["why"] = "%s: %s" % (type(failure).__name__, str(failure)[:300])
            continue
        if evaluate("typeof window.__visit") != "function":
            part["why"] = "the page %s has no script of the lab" % top
            continue
        part["loaded"] = True
        evaluate("window.__visit(%s)" % json.dumps(third))
        seen: List[Any] = []

        def done(third: str = third, seen: List[Any] = seen) -> bool:
            seen[:] = [evaluate("window.__read(%s)" % json.dumps(third))]
            return seen[0] is not None

        if not wait_until(done, FETCH_DEADLINE_S, pause):
            pytest.fail("the fetch of %s from the page %s (part %d) did not end within %s s" % (third, top, number, FETCH_DEADLINE_S), pytrace=False)
        if "error" in seen[0]:
            part["error"] = str(seen[0]["error"])
    return parts


# ------------------------------------------------------------------------------------------------------- the arms
def _arm(lab: Lab, start: int, who: str, parts: List[Dict[str, Any]], hosts: Mapping[str, str]) -> Dict[str, Any]:
    counted = judge.count(_questions_after(lab, start, who), hosts, lab.h2_site.port)
    return dict(counted, parts=parts)


def _retail_reference(lab: Lab, tops: Sequence[str], thirds: Sequence[str]) -> Dict[str, Any]:
    """Retail Firefox 162 connected directly, TRR mode 3 to the FakeDoh, with the prefs of a retail user and Happy Eyeballs on: the questions it asked for the hosts of the visit."""
    hosts = hosts_of(tops, thirds)
    given = lab.provider_prefs()
    start = len(lab.doh.queries)
    with _retail_driver(lab, prefs=dict(_trr_columns.RETAIL_USER_PREFS, **HAPPY_EYEBALLS_PREFS)) as (driver, pause):
        read = driver.chrome.script(READ_JS, ())
        if read["happyEyeballs"] is not True or read["onUserBranch"] is not True:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 was given %s true as a pref of the user and reads %r" % (HAPPY_EYEBALLS, read))
        if read["mode"] != 3 or read["uri"] != given["network.trr.uri"]:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 was given TRR mode 3 and the URI %s and reads %r" % (given["network.trr.uri"], read))
        parts = _visit(driver.eval, pause, driver.goto, tops, thirds)
    return _arm(lab, start, "retail", parts, hosts)


def exit_problem(proxy_records: Sequence[Mapping[str, Any]], echo_records: Sequence[Mapping[str, Any]], echo_failures: Sequence[str]) -> Optional[str]:
    """Why the question of the exit of ours did not go through the proxy and was not answered by an echo (None: it did). Where, what, how to correct."""
    unasked = matrix.check_exit_asked(list(proxy_records), list(echo_records))
    if unasked is None:
        return None
    return ("ours did not discover its exit through the proxy. Where: the records of the proxy of the leg of ours (the CONNECTs to port 443) and the records of the echoes of the lab "
            "(tests/_dualstack_matrix.py check_exit_asked; the echoes could not serve: %s). What: %s (the proxy recorded %d CONNECT(s) to port 443 and the echoes %d question(s)). How to fix: read what the proxy did with the CONNECTs "
            "to port 443 of the echo names and literals and correct the part of ours that asks; the question of the exit is never declared in this cell"
            % (list(echo_failures) or "none", unasked.signature, sum(1 for r in proxy_records if r.get("command") == CONNECT and r.get("port") == ECHO_PORT), len(echo_records)))


def _ours_arm(lab: Lab, kind: str, trust_model: Any, directory: Any, tops: Sequence[str], thirds: Sequence[str]) -> Dict[str, Any]:
    hosts = hosts_of(tops, thirds)
    start = len(lab.doh.queries)
    with _echoes(lab) as echoes:
        with ours_tab(lab, kind, trust_model, directory, extra_prefs=OURS_PREFS, echoes=echoes, routes=lambda proxy: _route_doh(lab, proxy)) as (evaluate, pause, goto, proxy):
            written = nimbus.pref_value_in_prefs_js(ours_profile(directory, kind) / "user.js", HAPPY_EYEBALLS)
            if written is not True:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: the user.js the core wrote in the profile of ours holds %s as %r, and the control gives it true" % (HAPPY_EYEBALLS, written))
            parts = _visit(evaluate, pause, goto, tops, thirds)
            exit_text = exit_problem(list(proxy.records), list(echoes.records), list(echoes.failures))
    return dict(_arm(lab, start, "ours (behind the %s proxy)" % kind, parts, hosts), exit=exit_text)


def _stock_arm(lab: Lab, kind: str, tops: Sequence[str], thirds: Sequence[str]) -> List[Dict[str, Any]]:
    """Retail Firefox 162 with its default prefs behind a NEW instance of the proxy of ``kind`` (the same configuration), and the road of a user's proxy settings; no DoH: the proxy resolves the names."""
    proxy = _start_proxy(lab, kind, "stock-" + kind)
    try:
        prefs = cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": proxy.port})
        with _retail_driver(lab, native=True, prefs=prefs) as (driver, pause):
            return _visit(driver.eval, pause, driver.goto, tops, thirds)
    finally:
        proxy.stop()


# ------------------------------------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("doh-questions-per-host"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    """The files of a profile that trusts the CA of the lab (``Lab.trust_model``) and copied into the profile of every launch of ours."""
    return lab.trust_model()


@pytest.fixture(scope="module")
def visits(lab) -> Dict[str, Tuple[List[str], List[str]]]:
    """The pages and the third-party names of the visit of each shape, made once: every arm of a shape visits the same ones. The names of the two shapes are different names, so the questions of one never are the questions of the other."""
    made: Dict[str, Tuple[List[str], List[str]]] = {}
    for shape in SHAPES:
        tops, thirds = [lab.new_top_level_url() for _ in range(SEGMENTS)], [lab.new_url(lab.h2_site.port) for _ in range(SEGMENTS)]
        if shape == DUAL_STACK:
            make_dual_stack(lab, tops + thirds)
        made[shape] = (tops, thirds)
    return made


class References:
    """The reference run of each shape of names (retail connected directly), made the first time a shape is asked for and kept: both kinds of proxy are compared with the run of their shape. A run whose control broke is ``{"broken": text}`` (the test raises it, so that
    it is a red of the control and not an error of the setup)."""

    def __init__(self, lab: Lab, visits: Mapping[str, Tuple[List[str], List[str]]]) -> None:
        self._lab, self._visits = lab, visits
        self._runs: Dict[str, Dict[str, Any]] = {}

    def of(self, shape: str) -> Dict[str, Any]:
        if shape not in self._runs:
            tops, thirds = self._visits[shape]
            try:
                self._runs[shape] = dict(_retail_reference(self._lab, tops, thirds), broken=None)
            except BrokenControl as broken:
                self._runs[shape] = {"broken": str(broken)}
        return self._runs[shape]


@pytest.fixture(scope="module")
def references(lab, trust_model, visits) -> References:
    return References(lab, visits)


# ============================================================================================================ tests
@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("kind", ("http", "socks5"))
def test_the_doh_questions_of_a_visit_behind_a_proxy_are_the_ones_retail_asks_direct_per_host_and_type(kind, shape, lab, trust_model, visits, references, tmp_path):
    """Behind the ``kind`` proxy of the lab, for each host of a visit of four new sites whose names have the records of ``shape`` and each type (HTTPS, A, AAAA), ours asks the DoH of the lab no more questions than retail Firefox 162 connected directly
    asks for the same shape of names (and none that retail does not ask), and where retail loads behind the same proxy with its default prefs, ours loads and ends its fetches (the question of its exit went through the proxy and an echo answered it).

    The control first (``BrokenControl`` otherwise): retail read its prefs back as given, loaded every page, ended every fetch without error, asked at least one A question for every host (and one AAAA question for the dual-stack names, and one HTTPS question
    for a name the lab serves an HTTPS record of), and stock behind the same proxy loaded every page and ended every fetch."""
    tops, thirds = visits[shape]
    hosts = hosts_of(tops, thirds)
    reference = references.of(shape)
    if reference["broken"]:
        raise BrokenControl(reference["broken"])
    broken = judge.control_problems(reference, hosts, shape == DUAL_STACK, https_served_hosts(lab, hosts)) + judge.outcome_problems(reference["parts"])
    if broken:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 connected directly, names of shape %s: %s\n%s" % (shape, "; ".join(broken), judge.table(reference, hosts)))
    ours = _ours_arm(lab, kind, trust_model, tmp_path, tops, thirds)
    stock = _stock_arm(lab, kind, tops, thirds)
    broken_stock = judge.stock_problems(stock, SEGMENTS)
    if broken_stock:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 with its default prefs behind the %s proxy did not load every part of the visit: %s" % (kind, "; ".join(broken_stock)))
    red = judge.ours_problems(ours, reference, hosts)
    red += ["%s (against retail with its default prefs behind the same proxy)" % line for line in judge.against_stock(ours["parts"], stock)]
    if ours["exit"]:
        red.append(ours["exit"])
    print("DoH questions of the visit (names of shape %s), by host and type (%d host(s)):\n  retail, connected directly:\n%s\n  ours, behind the %s proxy:\n%s\n  by role, retail %s, ours %s"
          % (shape, len(hosts), judge.table(reference, hosts), kind, judge.table(ours, hosts), judge.by_role(reference, hosts), judge.by_role(ours, hosts)))
    assert not red, ("behind the %s proxy, with names of shape %s, ours asks the DoH of the lab more than retail (%d problem(s)). Where: %s. What: %s. How to fix: read the questions of each host above (the reference is retail connected directly, host by host and type by type) "
                     "and correct the part of ours that asks the same name twice more than retail or asks what retail does not; never the control. %s\n  retail, connected directly:\n%s\n  ours:\n%s"
                     % (kind, shape, len(red), WHERE, "; ".join(red[:12]), RULE, judge.table(reference, hosts), judge.table(ours, hosts)))

"""E2E: behind a proxy that asks for credentials, the browser sends the proxy ONE request without them, and none for the first page.

What a proxy sees. A proxy that asks for credentials (HTTP Basic, ``407``) answers a request that has no ``Proxy-Authorization`` with the demand, and the lab proxy writes that answer as a record with the outcome
``auth_failed``, the ``target`` (the host) and the ``form`` (``absolute`` for a ``GET http://host/...``, ``connect`` for a CONNECT). Firefox checks for a captive portal when it starts (``CaptivePortalService::Start``,
netwerk/base/CaptivePortalService.cpp:174-206, a check at once), with a request that has no page (``CaptiveDetect.sys.mjs`` ``URLFetcher``: an ``XMLHttpRequest`` of the main process to ``captivedetect.canonicalURL``). Behind an
HTTP proxy the request goes to the proxy in the absolute form. The first one has no credentials, the proxy answers ``407``, and a Firefox that takes that demand like any other sends the same request again WITH them.
A browser whose driver answers "cancelled" to the ``407`` of a request that has no page leaves the detector with a failed request, and the detector asks again until ``captivedetect.maxRetryCount`` (5, modules/libpref/init/all.js:3291)
is spent (``CaptiveDetect.sys.mjs`` ``_mayRetry``, :445-457): from 4 to 6 requests without credentials to the proxy for one check, which a provider that counts the refused requests sees. Retail sends one for a channel.

The model. A retail Firefox 159 behind the same proxy, with the check ON, sends the portal host ONE request without credentials (the one that learns the demand) and then the credentials, and sends the first page of a site NONE
without them (the credentials the portal exchange taught are the ones the next request carries). The numbers asked of ours are the ones of the model (one request for a channel), never the ones the code gives today.

The destinations. The portal is a name of the lab's zone served over plain HTTP by the plain page of the lab (``Lab.page_port``, ``Lab.new_url`` for the name), set as ``captivedetect.canonicalURL``; the first page is another name of
the zone on the TLS site of the lab (``Lab.new_url``). The records are counted PER DESTINATION (the ``target`` and the port of the record): the portal, then the site. Behind an HTTP or HTTPS proxy ours sends the CONNECT for the site to the address
the name resolves to (the road "address", netwerk/base/StealthRoute.cpp:308-310), and the lab proxy writes that address as the ``target``: for ours the destination of the site is the name OR the addresses ``Lab.resolve`` gives it (``literals_of``),
for retail the name; the port of the tunnel of the DoH is another one and is never the site.

The cases, each for an HTTP and an HTTPS proxy of the lab (a SOCKS5 proxy takes its credentials in the handshake, so it has no ``407``):

* ``test_ours_sends_the_portal_one_request_without_credentials_and_the_first_page_none``: ours launched behind a proxy that asks for the login (the launch proxy, with the login given at the launch), the captive portal check ON.
  The proxy of the lab has recorded a request for the portal before anything navigates (a guard on that event); then the state of the captive portal service of the browser is NOT_CAPTIVE (an event, read from chrome scope); then the first page loads
  (``load``). Over ALL the records of the proxy: exactly one answered ``auth_failed``, and it is the first record; every request for the portal that carried the credentials served (``ok``), at least one; the first page served and none of it
  answered ``auth_failed``. Which request of ours learns the demand is not asked: with a DoH (``network.trr.mode`` 3 on the road) its CONNECT leaves first and takes the only ``407``, and the portal and the page then carry the credentials.
* ``test_retail_sends_the_portal_one_request_without_credentials_and_the_first_page_none``: the reference. Retail Firefox 159 behind the same kind of proxy, the same prefs, the check ON, the login saved as a user who comes back has it
  (the two launches of ``test_connects_to_a_proxy_that_asks_for_credentials_are_as_retail_sends_them_e2e.py``, imported, not copied: the first saves the login with the road pointing at a closed port, the second visits). At the portal: at most one
  request answered ``auth_failed`` (the model), and the same at the site as for ours. A retail that does not hold the model is red as itself: the model is wrong, not ours.

The two prefs the check needs and how they reach each browser. ``network.captive-portal-service.enabled`` true and ``network.connectivity-service.enabled`` true (what a user's Firefox has: ``HOME_START_PREFS`` of
``test_a_new_context_behind_a_proxy_finds_its_doh_connection_open_e2e.py``, ``_dualstack_cells.RETAIL_RESTORED_PREFS``), ``captivedetect.canonicalURL`` the portal of the lab and ``captivedetect.canonicalContent`` what the plain page of the lab serves for it.
For ours they are ``extra_prefs`` of the launch (``invisible_core.prefs._apply_caller_overlay``: the caller's prefs are applied LAST, any of them, to the ``user.js`` of the profile), for retail they are the prefs of the road of the second launch. Both browsers
read them back from chrome scope before the portal is waited for (``STATE_JS``): a pref that did not arrive is a failure of the lab, never a finding. The content is not what decides behind a proxy (``CaptiveDetect.sys.mjs`` ``onsuccess``: a channel that used a proxy
is taken as no portal whatever the content) and is given for the sake of the model.

The events. (1) The proxy has recorded a request for the portal (a deadline, ``GUARD_S``, on an event: when it passes, the cell fails as a LAB FAILURE with its name, never as a pass, and never navigates). (2) The captive portal service
says NOT_CAPTIVE (``nsICaptivePortalService.state``, chrome scope through Marionette, the route of the other chrome reads; it changes on the first check that ends well). When this deadline passes the cell goes on and the red is named
PORTAL CHECK NOT COMPLETED WITHIN THE GUARD, with the state and with the counts: a browser that was refused until the retries ran out never reaches NOT_CAPTIVE, and that is a finding. (3) ``load`` of the page of the site. The connectivity service
(``nsINetworkConnectivityService``) is read and printed, not waited for: its checks ask the names of Mozilla, which the lab does not answer, so its states are no event of this cell. The only waits are the guards of the events; no
duration is asserted and nothing sleeps for a time.

Ours is launched with Marionette (``-marionette -remote-allow-system-access``, ``marionette.port`` 0, ``MOZ_REMOTE_ALLOW_SYSTEM_ACCESS``), as the other cells that read chrome scope launch it; retail is launched with Marionette as every retail of the lab is.
The exit of ours is DISCOVERED through the proxy, never declared (the echoes of the lab: ``_lab_echoes``), and that is asked as in ``test_connects_to_a_proxy_that_asks_for_credentials_are_as_retail_sends_them_e2e.py``.
"""
from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Tuple
from unittest import mock

import pytest

import _dualstack_cells as cells
import test_connects_to_a_proxy_that_asks_for_credentials_are_as_retail_sends_them_e2e as credentials
from _dualstack_proxies import address_of
from _lab_echoes import _echoes
from _proxy_lab import FETCH_DEADLINE_S, Lab, _retail_driver, _start_proxy, _trust_of, host_of, ours_profile
from _session_end import EndingPlaywright
from _stock_twin import MARIONETTE_ARGS, BrokenControl, Chrome
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The kinds of proxy that have a ``407``: SOCKS5 takes its credentials in the handshake.
KINDS = ("http", "https")
#: The deadline, in seconds, of each event the cell waits for: a guard on an event, never a pause. The name of the one that passes is in the message.
GUARD_S = FETCH_DEADLINE_S
AUTH_FAILED = credentials.AUTH_FAILED
SERVED = credentials.SERVED
#: The path of the portal on the plain page of the lab (the lab serves a body ``x`` for every path but ``/``) and that body.
PORTAL_PATH = "/portal"
PORTAL_CONTENT = "x"
#: The method of the request of the portal in the absolute form.
PORTAL_COMMAND = "GET"

def portal_prefs(url: str) -> Dict[str, Any]:
    """The prefs of the check of the captive portal: both services ON (``_dualstack_cells.RETAIL_RESTORED_PREFS``), the URL of the portal and the content the lab serves for it."""
    return dict(cells.RETAIL_RESTORED_PREFS, **{"captivedetect.canonicalURL": url, "captivedetect.canonicalContent": PORTAL_CONTENT})


#: What a browser says of the check, read from chrome scope: the state of the captive portal service, the prefs the cell gave it (read back), and the states of the connectivity service (printed, not waited for).
STATE_JS = """
const cps = Cc["@mozilla.org/network/captive-portal-service;1"].getService(Ci.nsICaptivePortalService);
const net = Cc["@mozilla.org/network/network-connectivity-service;1"].getService(Ci.nsINetworkConnectivityService);
const prefs = Services.prefs;
return JSON.stringify({
  state: cps.state,
  notCaptive: cps.state === Ci.nsICaptivePortalService.NOT_CAPTIVE,
  portalEnabled: prefs.getBoolPref("network.captive-portal-service.enabled", null),
  connectivityEnabled: prefs.getBoolPref("network.connectivity-service.enabled", null),
  url: prefs.getStringPref("captivedetect.canonicalURL", null),
  content: prefs.getStringPref("captivedetect.canonicalContent", null),
  maxRetryCount: prefs.getIntPref("captivedetect.maxRetryCount", -1),
  dnsv4: net.DNSv4,
  ipv4: net.IPv4,
  connectivityOk: Ci.nsINetworkConnectivityService.OK,
});
"""


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("captive-portal-407"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    """The files of a profile that trusts the CA of the lab (``Lab.trust_model``), copied into the profile of every launch of ours."""
    return lab.trust_model()


# ------------------------------------------------------------------------------------------------------- the destinations
def new_portal_url(lab: Lab) -> str:
    """The URL of the portal: a new name of the zone, which the lab proxy resolves and the FakeDoh answers (``Lab.new_url``), asked over plain HTTP at the plain page of the lab, which serves ``x`` for it."""
    name = host_of(lab.new_url())
    return "http://%s:%d%s" % (name, lab.page_port, PORTAL_PATH)


def _canonical(target: str) -> str:
    """How a target is compared: an address literal by its canonical text (brackets allowed), a name by its lower-case form."""
    literal = address_of(target)
    return literal[1] if literal else target.lower()


def literals_of(lab: Lab, host: str) -> List[str]:
    """The address literals the lab proxy resolves ``host`` to (``Lab.resolve``, the function the lab proxies take their names from): what an HTTP or HTTPS proxy is sent as the target of a CONNECT when the road of the
    browser is the address road (netwerk/base/StealthRoute.cpp:308-310, StealthConnectTarget.cpp:1053-1066) and the lab proxy writes as the ``target`` of the record (``_dualstack_proxies.py`` ``_record``, ``_record_dial``).

    Limit: ``Lab.resolve`` (``_proxy_lab.py``) answers 127.0.0.1 for EVERY name of the zone of the lab, so for ours the filter of the cell tells the CONNECT of the page from another one by the port and the command, not by the name. The cases
    of "another name" of ``test_the_captive_portal_cell_reads_the_connect_for_the_page_at_the_address_of_its_name.py`` use 192.0.2.77, an address the lab never produces (a probe of a resolve), not the address of another name of the lab."""
    return [text for _family, text in lab.resolve(host)]


def _destination(proxy: Any, host: str, port: int, command: Optional[str] = None, literals: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """The records of ``proxy`` for ``host`` and ``port`` (and ``command`` when it is given), in the order they were written. A record whose target is one of ``literals`` (the addresses of the name) is the destination too:
    ``literals`` is empty for a browser that sends the name."""
    targets = {_canonical(host)} | {_canonical(text) for text in literals}
    return [r for r in list(proxy.records) if isinstance(r.get("target"), str) and _canonical(r["target"]) in targets and r.get("port") == port and (command is None or r.get("command") == command)]


def records_text(proxy: Any) -> str:
    """Every record of ``proxy`` for a message of the lab: ``command``, ``target``, the kind of the target (``name``, ``lit4``, ``lit6``), ``port``, ``form`` and ``outcome``, in the order they were written (the first 60)."""
    return _all_text(list(proxy.records))


def _all_text(records: List[Dict[str, Any]]) -> str:
    shown = ["#%s %s target=%r (%s) port=%s form=%s outcome=%s" % (r.get("seq"), r.get("command"), r.get("target"), r.get("target_kind"), r.get("port"), r.get("form"), r.get("outcome")) for r in records[:60]]
    return "%d record(s) of the proxy: [%s]%s" % (len(records), "; ".join(shown), "" if len(records) <= 60 else " ... and %d more" % (len(records) - 60))


def _text(records: List[Dict[str, Any]], navigation: Optional[int]) -> str:
    """The records of a destination for a message: ``seq``, form and outcome of each, in order, and whether it was written before the first navigation began (``navigation``: the index of the first record that came after)."""
    if not records:
        return "no record"
    return "[%s]" % "; ".join("#%s %s %s%s" % (r.get("seq"), r.get("form"), r.get("outcome"), "" if navigation is None else (" (before the navigation)" if i < navigation else " (after it began)")) for i, r in enumerate(records))


# ------------------------------------------------------------------------------------------------------- the phases of a cell
def _phases(lab: Lab, proxy: Any, portal_url: str, site_url: str, pump: Callable[[], Any], read_state: Callable[[], Mapping[str, Any]], goto: Callable[[str], Any], who: str, address_road: bool = False) -> Dict[str, Any]:
    """The cell of one browser: the prefs read back, the wait for the request of the portal, the wait for NOT_CAPTIVE, the first page. Returns what was seen; fails the test only as a failure of the lab (a pref that did not arrive, a portal that
    was never asked within the guard, a first page that never asked the proxy). ``address_road`` is for ours behind an HTTP or HTTPS proxy: the CONNECT for the first page names the address the name resolves to in the lab, not the name."""
    portal_host, site_host = host_of(portal_url), host_of(site_url)
    given = portal_prefs(portal_url)
    premise = read_state()
    mismatch = {name: (premise.get(key), given[name]) for name, key in (("network.captive-portal-service.enabled", "portalEnabled"), ("network.connectivity-service.enabled", "connectivityEnabled"),
                                                                   ("captivedetect.canonicalURL", "url"), ("captivedetect.canonicalContent", "content")) if premise.get(key) != given[name]}
    if mismatch:
        pytest.fail("LAB FAILURE, no finding about %s: a pref of the captive portal check did not arrive in the browser (name: read, given) %s; %s" % (who, mismatch, records_text(proxy)), pytrace=False)

    def portal() -> List[Dict[str, Any]]:
        return _destination(proxy, portal_host, lab.page_port, PORTAL_COMMAND)

    if not wait_until(lambda: bool(portal()), GUARD_S, pump):
        pytest.fail("LAB FAILURE, no finding about %s: the proxy recorded no request for the portal %s within %d s of the launch (the check of the captive portal never reached the proxy), so the cell did not navigate; state of the service %s, "
                    "%s" % (who, portal_host, GUARD_S, premise["state"], records_text(proxy)), pytrace=False)
    settled = wait_until(lambda: bool(read_state()["notCaptive"]), GUARD_S, pump)
    state = read_state()
    before_navigation = len(portal())
    error: Optional[str] = None
    try:
        goto(site_url)
    except Exception as failure:      # the words of a browser that could not load the page are part of what the cell reads
        text = str(failure).strip()
        error = "%s: %s" % (type(failure).__name__, text.splitlines()[0] if text else "")
    literals = literals_of(lab, site_host) if address_road else []
    site = _destination(proxy, site_host, lab.site_port, "CONNECT", literals)
    if not site:
        pytest.fail("LAB FAILURE, no finding about %s: the proxy recorded no CONNECT for the page %s (by its name%s) on port %d, so the navigation did not run the path the cell is about (the navigation said %s); %s"
                    % (who, site_host, " or by its addresses %s" % literals if address_road else "", lab.site_port, error or "nothing wrong", records_text(proxy)), pytrace=False)
    if who == "retail":
        for r in list(proxy.records):
            print("PROBE retail", r.get("seq"), r.get("command"), r.get("target"), r.get("port"), r.get("outcome"))
    return {"portal": portal(), "portal_before": before_navigation, "site": site, "records": list(proxy.records), "settled": settled, "state": state, "error": error}


def _facts(arm: Mapping[str, Any]) -> Dict[str, Any]:
    portal, site = arm["portal"], arm["site"]
    return {"portal_unsigned": [r for r in portal if r.get("outcome") == AUTH_FAILED], "portal_served": [r for r in portal if r.get("outcome") == SERVED],
            "portal_other": [r for r in portal if r.get("outcome") not in (AUTH_FAILED, SERVED)], "site_unsigned": [r for r in site if r.get("outcome") == AUTH_FAILED],
            "site_served": [r for r in site if r.get("outcome") == SERVED]}


def _detail(arm: Mapping[str, Any]) -> str:
    facts, state = _facts(arm), arm["state"]
    return ("at the portal: %d request(s) answered auth_failed, %d served, %d other; records %s. At the site: %d answered auth_failed, %d served; records %s. State of the captive portal service %s (NOT_CAPTIVE is 1, settled=%s); "
            "connectivity service DNSv4 %s, IPv4 %s (OK is %s, printed only); the navigation said %s"
            % (len(facts["portal_unsigned"]), len(facts["portal_served"]), len(facts["portal_other"]), _text(arm["portal"], arm["portal_before"]), len(facts["site_unsigned"]), len(facts["site_served"]), _text(arm["site"], None),
               state["state"], arm["settled"], state["dnsv4"], state["ipv4"], state["connectivityOk"], arm["error"] or "nothing wrong")
            + "; in all, %s" % _all_text(arm["records"]))


def judge(arm: Mapping[str, Any], exactly_one: bool) -> List[str]:
    """What is wrong in one arm, against the model (one request without credentials, none for the site): the empty list is a pass. Every arm has at most one for the portal and none for the site; ``exactly_one`` is for ours, which also has
    exactly one in ALL the records of the proxy, the first one (whatever it was for: the CONNECT of the DoH, or the request of the portal)."""
    facts = _facts(arm)
    problems: List[str] = []
    unsigned = len(facts["portal_unsigned"])
    if unsigned > 1:
        problems.append("%d request(s) without credentials for the portal (the model: at most 1)" % unsigned)
    if exactly_one:
        refused = [i for i, r in enumerate(arm["records"]) if r.get("outcome") == AUTH_FAILED]
        if refused != [0]:
            problems.append("requests without credentials in all the records of the proxy at %s of %d (the model: exactly 1, the first record)" % (refused, len(arm["records"])))
    if facts["portal_other"]:
        problems.append("%d request(s) for the portal ended neither answered with a demand nor served" % len(facts["portal_other"]))
    if not facts["portal_served"]:
        problems.append("no request for the portal carried the credentials (none was served)")
    if facts["site_unsigned"]:
        problems.append("%d request(s) without credentials for the first page (the model: none)" % len(facts["site_unsigned"]))
    if not arm["settled"]:
        problems.append("PORTAL CHECK NOT COMPLETED WITHIN THE GUARD: the captive portal service never said NOT_CAPTIVE within %d s of the first request for the portal (state %s)" % (GUARD_S, arm["state"]["state"]))
    return problems


# ------------------------------------------------------------------------------------------------------- ours
@contextlib.contextmanager
def _ours_browser(lab: Lab, kind: str, model: Path, directory: Path, portal_url: str, monkeypatch) -> Iterator[Tuple[Any, Chrome, Any, Any]]:
    """Ours launched as the product launches it behind the lab proxy of ``kind`` that asks the login (given at the launch), with the checks of the captive portal ON and the portal of the lab, and Marionette for the chrome reads:
    ``(page, chrome, proxy, echoes)``. The question of the exit goes through the proxy to the echoes of the lab (``echoes.served_by``), never declared. The page is made first (the window Marionette's session waits for) and loads nothing."""
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,nsHostResolver:4,nsSocketTransport:5")
    monkeypatch.setenv("MOZ_LOG_FILE", str(directory / "mozl-%PID"))
    with _echoes(lab) as echoes:
        proxy = _start_proxy(lab, kind, kind, credentials=(credentials.USER, credentials.PASSWORD), exit_ip=None)
        try:
            echoes.served_by(proxy)
            bundle = _trust_of(directory, echoes, lab)
            profile = cells.copy_trust_model(model, ours_profile(directory, kind))
            session = EndingPlaywright(42, headless=True, proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port), "username": credentials.USER, "password": credentials.PASSWORD}, humanize=False, show_cursor=False,
                                       extra_args=MARIONETTE_ARGS, extra_prefs=lab.provider_prefs(dict(portal_prefs(portal_url), **{"marionette.port": 0})),
                                       binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile)
            with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(bundle)}), session as launched:
                root = launched.browser
                session._patch_new_context_defaults(root)
                page = root.new_page(ignore_https_errors=True)
                chrome = Chrome(page)
                try:
                    yield page, chrome, proxy, echoes
                finally:
                    chrome.close()
        finally:
            proxy.stop()
            _probe_dump(proxy, directory)


def _probe_dump(proxy, directory):
    import re
    for r in list(proxy.records):
        if r.get("outcome") != "ok":
            print("PROBE ours", r.get("seq"), r.get("command"), r.get("target"), r.get("port"), r.get("outcome"), r.get("t"))
    for f in sorted(directory.glob("mozl-*")):
        text = f.read_text(encoding="utf-8", errors="replace").splitlines()
        hits = [l for l in text if re.search(r"github\.com|firefox\.settings|portal-detection", l)]
        print("PROBE log", f.name, len(text), "lines", len(hits), "hits")
        for l in [x for x in text if re.search(r"(SocketTransport::Init|SocketTransport::InitiateSocket|host=)", x) and re.search(r"github|firefox\.settings", x)][:30] + [x for x in hits if "Resolve" in x][:6]:
            print("PROBE |", l[:260])


# ------------------------------------------------------------------------------------------------------- retail
def _retail_arm(lab: Lab, kind: str, portal_url: str, site_url: str) -> Dict[str, Any]:
    """Retail Firefox 159 behind a proxy of ``kind`` that asks the login, the check of the captive portal ON, the login saved by a first launch as a user who comes back has it (``credentials._save_the_login``): the cell of the second launch.
    Whatever goes wrong in either launch is a ``BrokenControl`` (it says nothing about ours)."""
    proxy = _start_proxy(lab, kind, "retail-" + kind, credentials=(credentials.USER, credentials.PASSWORD))
    try:
        with tempfile.TemporaryDirectory(prefix="invpw-retail-portal-", ignore_cleanup_errors=True) as directory:
            model = Path(directory) / "profile"
            with credentials._as_broken_control(kind, credentials.FIRST_LAUNCH):
                credentials._save_the_login(lab, kind, proxy, model)
            with credentials._as_broken_control(kind, credentials.SECOND_LAUNCH):
                prefs = dict(credentials._road_prefs(kind, proxy.port), **portal_prefs(portal_url))
                origin = "moz-proxy://127.0.0.1:%d" % proxy.port
                with _retail_driver(lab, native=True, prefs=prefs, profile_model=model) as (driver, pause):
                    try:
                        credentials._check_premise(driver.chrome.script(credentials.CHECK_JS, (origin, credentials.REALM)), second=True)
                        return _phases(lab, proxy, portal_url, site_url, pause, lambda: driver.chrome.script(STATE_JS, ()), driver.goto, "retail")
                    except BrokenControl:
                        raise
                    except (Exception, pytest.fail.Exception) as failure:
                        raise credentials.retail_failure(kind, failure, credentials.SECOND_LAUNCH, credentials._open_dialog(driver.session)) from failure
    finally:
        proxy.stop()


# ============================================================================================================ tests
@pytest.mark.parametrize("kind", KINDS)
def test_ours_sends_the_portal_one_request_without_credentials_and_the_first_page_none(kind, lab, trust_model, tmp_path, monkeypatch):
    """Ours behind a ``kind`` proxy that asks the login: before anything navigates the proxy has a request for the portal; the captive portal service then says NOT_CAPTIVE; the first page loads. Exactly one request without credentials
    in all, the first record, every other request for the portal served, none without credentials for the first page. The question of the exit of ours went through the proxy and an echo answered it."""
    portal_url, site_url = new_portal_url(lab), lab.new_url()
    with _ours_browser(lab, kind, trust_model, tmp_path, portal_url, monkeypatch) as (page, chrome, proxy, echoes):
        arm = _phases(lab, proxy, portal_url, site_url, pump=lambda: page.wait_for_timeout(50), read_state=lambda: chrome.script(STATE_JS, ()),
                      goto=lambda url: page.goto(url, wait_until="load", timeout=45000), who="ours", address_road=True)
        exit_text = credentials.exit_problem(list(proxy.records), list(echoes.records), list(echoes.failures))
    if exit_text:
        pytest.fail("LAB FAILURE, no finding about the portal: %s; %s" % (exit_text, records_text(proxy)), pytrace=False)
    red = judge(arm, exactly_one=True)
    assert not red, "ours behind the %s proxy that asks for credentials is not as retail for the captive portal: %s. %s" % (kind, "; ".join(red), _detail(arm))


@pytest.mark.parametrize("kind", KINDS)
def test_retail_sends_the_portal_one_request_without_credentials_and_the_first_page_none(kind, lab):
    """Retail Firefox 159 behind a ``kind`` proxy that asks the login (saved as a user who comes back has it), the check of the captive portal ON, the same events: at most one request without credentials for the portal, every other one
    served, none without credentials for the first page. This is the model ours is judged against; a retail that does not hold it is red here and says the model is wrong."""
    portal_url, site_url = new_portal_url(lab), lab.new_url()
    arm = _retail_arm(lab, kind, portal_url, site_url)
    if not arm["settled"]:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 behind the %s proxy that asks for credentials never reached NOT_CAPTIVE within %d s of its first request for the portal; %s" % (kind, GUARD_S, _detail(arm)))
    pytest.fail("PROBE retail records: " + " ; ".join("%s %s %s %s %s" % (r.get("seq"), r.get("command"), r.get("target"), r.get("port"), r.get("outcome")) for r in arm["records"]))
    red = judge(arm, exactly_one=False)
    assert not red, "THE MODEL DOES NOT HOLD ON RETAIL behind the %s proxy that asks for credentials, the finding is about the model and not about ours: %s. %s" % (kind, "; ".join(red), _detail(arm))

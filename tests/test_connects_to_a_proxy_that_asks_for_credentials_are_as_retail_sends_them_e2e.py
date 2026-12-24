"""E2E: behind a proxy that asks for credentials, our browser sends the proxy no CONNECT without them where retail Firefox 159, behind the same double, sends none.

What a proxy sees. A proxy that asks for credentials (HTTP Basic, ``407``) answers a CONNECT that has no ``Proxy-Authorization`` with the demand, and the lab proxy writes that answer as a record with the outcome ``auth_failed``.
Retail Firefox sends a few such CONNECTs at the start of a session, before the first answer has taught it the credentials, and none after that (a study of the lab measured 3 for a session, all at the start). A client whose driver of
tunnels to the sites sends its CONNECTs with no ``Proxy-Authorization`` gets a ``407`` for every tunnel it drives, in every part of the visit, and not only at the start: a provider that counts the refused requests, or that
throttles a client that sends many, sees a client that retail is not. A client that sends such a CONNECT to a destination that is not a site (the DoH of the user, the question of the exit, a port 80, a service of the background, the
counter) is seen the same way. This test reads it from the proxy's side, and only from there: the page reads nothing of it.

The double. The lab proxy of ``_proxy_lab`` with credentials (``ProxyConfig.user`` and ``password`` of ``_dualstack_proxies``), HTTP and HTTPS (HTTP/1.1 CONNECT inside TLS). Each browser has an instance of its own, with the same
configuration. Every record of it carries ``seq``, from the first one: ``LabProxy.number_records`` is called BEFORE the browser starts (retail: before the launch of the driver; ours: through the ``routes`` of ``ours_tab``, which the
launch calls with the launch proxy before the browser exists), so the records of the birth are numbered too. The visit writes a ``MARK`` before each of its parts (``LabProxy.mark``). A record with no ``seq`` is a red of the lab
(``lab_problem``), never a record that is left out.

The visit. ``SEGMENTS`` parts, the same in both browsers: a ``MARK``, the page of a new top-level site (``Lab.new_top_level_url``, named once for both browsers), then, once the page has loaded and BEFORE the fetch, the page inserts a
``<link rel="preconnect">`` to a third name of the h2 site that it never asks for again (``PRECONNECT_JS``; the names come from ``visit_names``, once for both browsers), then a fetch of a new third-party name of the h2 site (``Lab.new_url``), so
that every part opens at least one tunnel to a name the browser has not seen. The test waits for the end of the fetch (an event, with a deadline that only ends a blocked run).
Why the preconnect, and why no request to its name. A client whose driver of tunnels sends a CONNECT with no ``Proxy-Authorization`` gets the ``407`` only when something makes it open a tunnel before the transaction that carries the credentials:
the speculative connection of the channel of the fetch runs beside that transaction, so by itself the case depends on which of the two wins. A preconnect is the speculative connection a page asks for with an action of its own, and
retail Firefox sends nothing for it behind a proxy: ``netwerk/base/nsIOService.cpp:2202-2207`` (``proxies dont do speculative connect``) drops it, so the proxy of the retail run sees no CONNECT for the name, and that absence comes from the code, not from a
time. A client whose driver of tunnels lets the preconnect through the proxy and sends its CONNECT with no ``Proxy-Authorization`` gets ``auth_failed`` in every part, whatever the timing. A client that sends the CONNECT of the preconnect with the credentials has it served: a request retail does not send, which this cell does not judge (it counts the requests without credentials); what ours sends to a proxy beyond retail is judged against ``tests/gates/proxy_requests_beyond_stock.json``. The name of the preconnect is new in every part and no request goes to it
(a request would put the race between the speculative connection and the transaction back). The event of the part stays the end of the fetch to the third name, which starts after the preconnect (a call of its own, before ``window.__visit``) and so fences it, as
the fence of the preconnect cell does (``tests/_dualstack_matrix.py``, ``FENCE_VISIT``); the test does not wait for a record of the proxy for the preconnect: for a client that sends no CONNECT for it (retail, or an engine whose speculative connection behind an HTTP proxy opens only the TCP connection to the proxy) that record does not exist.

What is counted, in two places, and no CONNECT without credentials of ours escapes both.
  * At EVERY destination: the records the proxy answered ``auth_failed`` of any port, any host and any command (the site, the DoH of the user, the echoes of the question of the exit, port 80, the counter, a service of the
    background), for the birth and each part of the visit. The birth is part 0: the records before the first ``MARK`` (the launch, and everything the browser sends before the visit). ``o`` is ours, ``r`` is retail.
  * At the port of the h2 site, part by part, birth included: the CONNECTs answered ``auth_failed`` and the ones served (``outcome`` ``ok``: the proxy serves only a CONNECT that has the credentials, so a served one is the proof that they
    arrived). It is the detail of the message and the proof that a tunnel was opened in every part.

The verdict. The control first (``BrokenControl`` otherwise, no finding about ours): every record of retail has a ``seq``, every page of retail loaded and every fetch ended, the proxy asked retail for the credentials in the start (the birth and part 1 together, at any destination: retail with the login saved meets the first demand at the birth, on the calls of the background such as the remote
settings, and then sends the credentials from the first request), and retail had a CONNECT served in every part. The expected numbers are the ones of the retail run of the same test, never what the code of ours gives today. Then ours, at every destination:
  1. THE START, the birth (the records before the first ``MARK``): no count is compared. It is not comparable between the two, because the control of retail has services of the background off that ours, a user's browser, has on
     (``browser.region.network.url``, OCSP, safebrowsing, update: the list below), and how many leave before the first answer is timing: run 51578608725 had retail itself send a request without credentials on a connection opened after
     the first ``407``. What is judged, over the whole run and on both, is that no destination asked again after a request without credentials is left with no request that carries them (one asked once and given up is not judged; ``demands_never_answered`` of ``_dualstack_proxies``), except, for ours, the
     declared counter of launches (``COUNTER_DESTINATION``);
  2. EVERY PART OF THE VISIT (1..``SEGMENTS``): ``o[k] <= r[k]`` at every destination. Retail has none after the first answer taught it the credentials, so ours has none: a CONNECT without credentials to a new tunnel is red whatever its port;
  3. a CONNECT served at the port of the site in every part 1..``SEGMENTS`` (a client that sends no CONNECT at all would also have no ``auth_failed``).
The message prints both vectors at the port of the site, both vectors at every destination, and the destinations (``host:port``) of the requests without credentials.

Both browsers come back on a profile that has already run behind a proxy (retail: the second launch below; ours: a first launch behind a proxy of its own, not judged, then the judged one on the same directory).

How retail is given the credentials: TWO launches of one profile, as a user who saved the login and comes back. A retail user types the credentials in the dialog the proxy's ``407`` opens and lets Firefox save them; the login
manager then has them. A control that saved the login in the launch that also visits the lab failed before any of ours ran (run 50549935938, Firefox 159: a navigation that never ended on Linux, an unexpected alert on Windows): the browser's own
traffic at the start reaches the proxy before the login exists, the ``407`` opens the authentication dialog of the proxy, and every request after it waits behind that dialog. So:
  1. FIRST LAUNCH (``_save_the_login``): the prefs of the road point at a closed local port (``_closed_port``: a TCP socket bound and not listening, held for the whole launch), so every connection is refused, nothing reaches the proxy of the
     lab and no dialog opens. The login of the proxy (origin ``moz-proxy://127.0.0.1:<port of the proxy of the lab>``, the realm the proxy names) is saved in the profile through chrome scope (``LOGIN_JS``), and the browser is left as a
     user leaves it (``RetailSession.quit``: ``Marionette:Quit``, the profile is written). A profile whose ``logins.json`` does not name the origin, or a lab proxy that saw a request from this launch, is a broken control.
  2. SECOND LAUNCH (``_visit_with_the_login_saved``): the same profile (copied into the new one: ``profile_model`` of ``_proxy_lab._retail_driver``), the prefs of the road to the proxy of the lab, ``signon.autologin.proxy`` true and
     ``signon.rememberSignons`` true. The traffic of its start counts in the start of the verdict (the birth and part 1), as for a user who comes back with the login saved; then the visit.
Not done: changing the proxy of a browser that is already open (the traffic of its start would be missing from the start of retail).
Every failure of the retail arm is a ``BrokenControl`` that names its type and message (``retail_failure``), never a bare ``RuntimeError`` or ``TimeoutError``. A second launch that opens the authentication dialog of the proxy anyway
(Marionette's ``unexpected alert open: Unexpected promptUserAndPass dialog detected``, ``remote/marionette/driver.sys.mjs:4594`` with ``promptType: "promptUserAndPass"`` at ``toolkit/components/prompts/src/Prompter.sys.mjs:1534``; or, at a
timeout, ``WebDriver:GetAlertText`` answering the text of an open dialog that says the proxy is requesting a username and password, ``EnterLoginForProxy3`` of ``commonDialogs.properties``) is a ``BrokenControl`` that says so.
CONDITION OF THE REFERENCE, not a behaviour of a user at home, who does not have this pref: ``signon.autologin.proxy`` is false by default (``modules/libpref/init/all.js:2974``, read from the browser at the run and asserted,
``LOGIN_JS``), and with it false Firefox 159 shows the authentication dialog of the proxy even when a login is saved for it, filled in. In ``promptAuthInternal`` (``toolkit/components/passwordmgr/LoginManagerAuthPrompter.sys.mjs``)
``canAutologin`` starts false (line 641) and is set true only at 683-692: inside the branch that found a saved login, for a proxy demand (``AUTH_PROXY``) that is not a retry (``PREVIOUS_FAILED``), with ``signon.autologin.proxy`` true and
no permanent private browsing; ``ok`` starts as ``canAutologin`` (705) and the dialog is opened (``asyncPromptAuth``, 738) only when ``!ok`` (718). So it is this pref true that makes the control send the saved login at the first ``407`` with no
dialog and no wait for a user, as a click on the OK button does; the network is the same, a ``407`` and then the request with the header. The login is looked up by the origin and the realm of ``PromptUtils.getAuthTarget``
(``toolkit/components/prompts/src/PromptUtils.sys.mjs:52-76``): ``moz-proxy://<host>:<port>`` and the realm of the proxy's ``Proxy-Authenticate``. ``signon.rememberSignons`` is true, which is the default of retail (``all.js:2970``), and the
recommended prefs of Marionette turn it off (``remote/shared/RecommendedPreferences.sys.mjs:429``). The road of retail is the one a user's proxy settings write: ``network.proxy.*`` for the HTTP proxy, a PAC that names ``HTTPS host:port`` for
the HTTPS one (``_dualstack_cells.retail_road_prefs``), no DoH (the proxy resolves the names).
stock-test: tests/test_connects_to_a_proxy_that_asks_for_credentials_are_as_retail_sends_them_e2e.py::test_connects_to_a_proxy_that_asks_for_credentials_carry_them_as_retail_sends_them
(the test that measures it: it reads the default of the pref from retail, ``LOGIN_JS``, and runs retail with the pref).

Every pref retail carries in this control, and which way each one moves the count of CONNECTs without credentials of retail. The profile of retail is ``_proxy_lab._retail_driver`` with ``native`` true and ``marionette_recommended`` true
(``_dualstack_cells.CellRetailSession``): ``_retail_reference.PROFILE_PREFS``, ``_proxy_lab.RETAIL_PREFS`` with the connectivity and captive portal checks put back on, the prefs of the road and of the login (this module), and the prefs that Marionette applies on the default branch at the start
(``remote.prefs.recommended`` is true by default, ``all.js:3927``; ``RecommendedPreferences.sys.mjs``). Defaults are read in the source of Firefox 159 (``modules/libpref/init/all.js``, ``StaticPrefList.yaml``, ``browser/app/profile/firefox.js``).
  * The login, saved by the first launch: ``signon.autologin.proxy`` true (default false): the 407 is answered from the saved login with no dialog and no wait for a user, so retail learns the credentials at once and sends FEWER CONNECTs
    without them than a user who types them. ``signon.rememberSignons`` true (default true, ``all.js:2970``; Marionette would set false): no move. ``signon.autofillForms`` is false by Marionette (default true, ``all.js:2971``): it fills forms of pages and is
    not read by a proxy demand: no move.
  * The connectivity check and the captive portal check are ON, as in a retail user's Firefox: ``network.captive-portal-service.enabled`` true (``firefox.js:1492``) and ``network.connectivity-service.enabled`` true (``all.js:3261``),
    given on the user branch by ``_road_prefs`` from ``_dualstack_cells.RETAIL_RESTORED_PREFS``, because ``_proxy_lab.RETAIL_PREFS`` turns both off and Marionette's recommended prefs do too (``RecommendedPreferences.sys.mjs:372,375``,
    on the default branch, which a pref of the user branch shadows). Their requests (the captive portal page, the connectivity check) go through the proxy of the lab as in a user's Firefox, so retail's count has them and the limit for
    ours is retail's with them.
  * The other services of the background, off here and on in a retail user's Firefox: ``security.OCSP.enabled`` 0 (``StaticPrefList.yaml:19089`` 1 on the desktop), ``browser.safebrowsing.downloads.remote.enabled`` false (``all.js:3383`` true), ``browser.region.network.url`` empty (``all.js:3092`` an address of
    Mozilla), ``browser.search.update`` false (``all.js:3459`` true), ``datareporting.policy.dataSubmissionEnabled`` false (``all.js:3741`` true), ``app.normandy.enabled`` false (``firefox.js:3093`` true),
    ``extensions.update.enabled`` false (``firefox.js:233`` true), ``app.update.auto`` false (``firefox.js:153`` true), and ``services.settings.server``, ``toolkit.telemetry.enabled`` and ``app.update.enabled`` off: each is a
    request of the browser to a server of Mozilla or of a certificate authority that goes through the proxy in a retail user's Firefox and is not sent here, so retail sends FEWER requests without credentials than a retail user.
    ``dom.security.https_first`` false (``StaticPrefList.yaml:5148`` true): no attempt of an https upgrade of a page of the lab, FEWER.
  * The first run: the start page and the pages of the first run and of an upgrade are off (``PROFILE_PREFS``: ``browser.startup.homepage`` about:blank, ``startup.homepage_welcome_url`` empty, ``browser.aboutwelcome.enabled``
    false, ``browser.startup.homepage_override.mstone`` ignore, ``toolkit.telemetry.reportingpolicy.firstRun`` false, ``datareporting.policy.dataSubmissionPolicyBypassNotification`` true, ``app.update.checkInstallTime`` false):
    FEWER.
  * What Marionette turns off on the default branch: ``app.normandy.api_url``, the lists of safe browsing, ``geo.provider.network.url``, ``dom.push.connection.enabled``, ``security.remote_settings.intermediates.enabled``,
    ``security.certerrors.mitm.priming.enabled``, ``browser.topsites.contile.enabled``, ``browser.urlbar.merino.*``, ``identity.fxaccounts.auth.uri``, ``toolkit.telemetry.server``, ``general.useragent.updates.enabled``,
    ``browser.discovery.enabled``, the URLs of the extensions: FEWER. The rest of its list (scrolling, timeouts, dialogs, the permission of the tests) does not reach the proxy.
  * No move: ``network.proxy.*`` and the PAC (the road a user's settings write), ``network.lna.enabled`` false (``StaticPrefList.yaml:15918`` true: it asks the page for a permission to reach a local network, no request to the
    proxy), ``layout.css.devPixelsPerPx``, ``marionette.port``, ``browser.shell.checkDefaultBrowser``, ``browser.tabs.warnOnClose``, ``browser.startup.windowsLaunchOnLogin.*``.
The connectivity and captive portal checks are those of a user's Firefox, and every other pref that moves the count moves it down: retail of this control sends no more CONNECTs without credentials than the retail of a user. The limit for
ours is the count of retail measured in the same job, with the services on as a user has them.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail) and part 1 of the jobs ``e2e-network-cells`` and ``e2e-network-cells-windows`` of .github/workflows/e2e.yml (part 2 is the DoH questions
of a visit), with the retail build they fetch. The step has 15 minutes, an estimate to be set with the first measure.

Ours is launched as the product launches it, with ``proxy={"server", "username", "password"}`` and the DoH provider of the lab.

The exit of ours is DISCOVERED through the double, never declared (the rule of the cells behind a proxy; the cell of the fake web does the same): the core asks where it leaves from, through the proxy, with the credentials it was given, and
the echoes of the lab answer (``_lab_echoes``: ``Echoes.served_by`` ends the CONNECTs to port 443 of every echo name and literal at the echoes, ``REQUESTS_CA_BUNDLE`` gives the core the authority of the echoes for the length of the session, both
done by ``ours_tab(echoes=...)`` before the launch). Nothing of the launch is replaced. The verdict of ours has one more part: the question of the exit went through the double and an echo answered it (``_dualstack_matrix.check_exit_asked``: a CONNECT to
port 443 served and a record of the echoes). Retail asks no such question and the control is not given the echoes.

What the questions of the exit do to the count. The core asks them while it launches: the probes are CONNECTs to port 443 (the echoes) and to port 80 (their twin), never to the port of the h2 site, which is chosen by the system at the start of the lab
and is none of those, so the vectors of the site port do not see them. They are in the birth: ``ours_tab`` is called here with ``start`` false (``_ours`` in ``tests/_proxy_lab.py`` takes the browser to the page of the lab only when ``start`` is true), so it returns after
the launch and before any page, and ``_visit`` writes its first ``MARK`` after that. They are numbered (``routes``), and a probe the proxy answered ``auth_failed`` is a request without credentials at a destination: in the start it is counted with the rest, in a later part it is red. The check of the drift of the exit (``_assert_uscita_invariata``) runs when a context or a page is made, and the visit makes none.
"""
from __future__ import annotations

import bisect
import contextlib
import json
import socket
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit

import pytest

import _dualstack_cells as cells
import _dualstack_matrix as matrix
import _dualstack_nimbus as nimbus
import _dualstack_services as services
from _dualstack_proxies import demands_never_answered
from _lab_echoes import _echoes
from _lab_timeline import timeline
from _proxy_lab import FETCH_DEADLINE_S, Lab, _retail_driver, _start_proxy, ours_tab
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The parts of the visit, each between two ``MARK`` records of the proxy. The birth (the records before the first ``MARK``) is part 0 of every vector, so a vector has ``SEGMENTS + 1`` numbers.
SEGMENTS = 4
BIRTH = 0
#: The credentials of the double, made up for the lab and the same in every run.
USER = "lab_proxy_user"
PASSWORD = "lab_proxy_pw_42"
#: The realm the lab proxy names in its demand (``_dualstack_proxies``, the ``Proxy-Authenticate`` header of the 407).
REALM = "lab"
CONNECT = "CONNECT"
#: The port the lab answers the echoes of the core on (``_dualstack_services.HTTPS_PORT``): the question of the exit is a CONNECT to it.
ECHO_PORT = services.HTTPS_PORT
AUTH_FAILED = "auth_failed"
SERVED = "ok"
MARK = "MARK"

#: Saves the login of the proxy in the profile, as a user who let Firefox remember it, and reads the default of the pref that skips the dialog.
LOGIN_JS = """
const [origin, realm, user, password] = arguments;
const info = Cc["@mozilla.org/login-manager/loginInfo;1"].createInstance(Ci.nsILoginInfo);
info.init(origin, null, realm, user, password, "", "");
// Firefox 159 has no addLogin on nsILoginManager: it is addLoginAsync (nsILoginManager.idl:45), which returns a Promise, and Marionette's ExecuteScript waits for a Promise a script returns (evaluate.sys.mjs: the result of
// the script is raced with the timeout, and the command is answered when it settles).
return Services.logins.addLoginAsync(info).then(() => JSON.stringify({
  autologinDefault: Services.prefs.getDefaultBranch("").getBoolPref("signon.autologin.proxy"),
  autologin: Services.prefs.getBoolPref("signon.autologin.proxy"),
  remember: Services.prefs.getBoolPref("signon.rememberSignons"),
}));
"""

#: What the second launch reads before the visit: the same prefs, and how many logins the login manager finds for the origin and the realm the proxy demand names (the lookup ``promptAuthInternal`` makes).
CHECK_JS = """
const [origin, realm] = arguments;
return Services.logins.searchLoginsAsync({origin, httpRealm: realm}).then(found => JSON.stringify({
  autologinDefault: Services.prefs.getDefaultBranch("").getBoolPref("signon.autologin.proxy"),
  autologin: Services.prefs.getBoolPref("signon.autologin.proxy"),
  remember: Services.prefs.getBoolPref("signon.rememberSignons"),
  saved: found.length,
}));
"""

#: What the page runs to insert the preconnect of a part (``%s`` is the origin as a JSON string): a ``link`` with ``rel`` ``preconnect`` and no ``crossorigin``, appended to the head; true when it is in the document.
PRECONNECT_JS = (
    "(function () { const link = document.createElement('link'); link.rel = 'preconnect'; link.href = %s; "
    "(document.head || document.documentElement).appendChild(link); return link.isConnected; })()"
)

#: Where a failure of the retail arm happened, in the message of the broken control.
FIRST_LAUNCH = "first launch (the proxy of the road is a closed port, the login is saved there)"
SECOND_LAUNCH = "second launch (the profile has the login saved, the road goes to the proxy of the lab)"
#: The type Marionette names for the authentication dialog of a proxy (``Prompter.sys.mjs:1534``), and the sentence its text holds (``EnterLoginForProxy3``).
PROXY_DIALOG_TYPE = "promptUserAndPass"
PROXY_DIALOG_TEXT = "is requesting a username and password"
DIALOG_OPENED = "the authentication dialog of the proxy opened though the login is saved and signon.autologin.proxy is true"


# ------------------------------------------------------------------------------------------------------- what the proxy recorded
def mark_name(part: int) -> str:
    return "visit-%d" % part


def _port_of(record: Mapping[str, Any]) -> Optional[int]:
    """The port a record names: its ``port``, or the one of its ``authority`` (the HTTP/2 refusal of the lab proxy has only that)."""
    port = record.get("port")
    if isinstance(port, int) and not isinstance(port, bool):
        return port
    authority = record.get("authority")
    if isinstance(authority, str) and ":" in authority:
        text = authority.rsplit(":", 1)[1]
        return int(text) if text.isdigit() else None
    return None


def is_site_connect(record: Mapping[str, Any], port: int) -> bool:
    """A CONNECT to ``port``, the port of the h2 site: the records the vectors of the parts count."""
    return record.get("command") == CONNECT and _port_of(record) == port


def count_with_birth(records: Sequence[Mapping[str, Any]], port: int, outcome: str) -> List[int]:
    """For the birth and each part of the visit (between the ``MARK`` records of the proxy, by ``seq``), how many CONNECTs to ``port`` the proxy answered with ``outcome``: index 0 is the birth (the records before the first
    ``MARK``), index ``k`` the part ``k``, and a record after the last ``MARK`` is in the last part. The list has one number for the birth and one for each ``MARK``. A record with no ``seq`` is counted in the birth here and is a
    red of the lab in the verdict (``lab_problem``): it is never left out."""
    marks = sorted(r["seq"] for r in records if r.get("command") == MARK and isinstance(r.get("seq"), int))
    counts = [0] * (len(marks) + 1)
    for record in records:
        if not is_site_connect(record, port) or record.get("outcome") != outcome:
            continue
        seq = record.get("seq")
        counts[bisect.bisect_left(marks, seq) if isinstance(seq, int) else 0] += 1
    return counts


def count_by_part(records: Sequence[Mapping[str, Any]], port: int, outcome: str) -> List[int]:
    """The parts of the visit alone, with no birth (``count_with_birth`` from index 1): what the verdict counted before the birth was judged."""
    return count_with_birth(records, port, outcome)[1:]


def destination(record: Mapping[str, Any]) -> str:
    """Where a record of the proxy was going: the ``authority`` of an HTTP/2 refusal, else ``host:port`` (``?`` for a host the proxy does not write), else the command (an ``AUTH`` of SOCKS5 has no destination)."""
    authority = record.get("authority")
    if isinstance(authority, str) and authority:
        return authority.lower()
    port = _port_of(record)
    if port is None:
        return str(record.get("command"))
    target = record.get("target")
    return "%s:%d" % (target.lower() if isinstance(target, str) and target else "?", port)


def everywhere_by_part(records: Sequence[Mapping[str, Any]], outcome: str) -> Tuple[List[int], List[Dict[str, int]]]:
    """For the birth and each part (as ``count_with_birth``), how many records of ANY port, host and command the proxy answered with ``outcome``, and the destinations that make each number (``{destination: n}`` by part)."""
    marks = sorted(r["seq"] for r in records if r.get("command") == MARK and isinstance(r.get("seq"), int))
    counts = [0] * (len(marks) + 1)
    where: List[Dict[str, int]] = [{} for _ in counts]
    for record in records:
        if record.get("outcome") != outcome:
            continue
        seq = record.get("seq")
        part = bisect.bisect_left(marks, seq) if isinstance(seq, int) else 0
        counts[part] += 1
        key = destination(record)
        where[part][key] = where[part].get(key, 0) + 1
    return counts, where


def read_arm(records: Sequence[Mapping[str, Any]], port: int, problems: List[str]) -> Dict[str, Any]:
    """What a proxy recorded for one browser: the vectors at the port of the site (birth first), the requests without credentials at every destination by part (``all``) and where they went (``where``), the destinations asked without them and never after with them (``never``), and the records that have no ``seq``."""
    unanswered = set(demands_never_answered(records))
    everywhere, where = everywhere_by_part(records, AUTH_FAILED)
    return {"unsigned": count_with_birth(records, port, AUTH_FAILED), "served": count_with_birth(records, port, SERVED), "all": everywhere, "where": where,
            "never": sorted({destination(r) for r in records if r.get("seq") in unanswered}),
            "unnumbered": sum(1 for r in records if not isinstance(r.get("seq"), int)), "problems": problems}


def lab_problem(arm: Mapping[str, Any]) -> Optional[str]:
    """A red of the lab, with no finding about ours: records of the proxy with no ``seq`` (None: every record is numbered). Without it a record cannot be put in the birth or in a part, and none is left out of the count."""
    unnumbered = arm.get("unnumbered", 0)
    if not unnumbered:
        return None
    return ("LAB RED, no finding about ours: the proxy wrote %d record(s) with no seq, so they belong to no part. Where: tests/_proxy_lab.py LabProxy.number_records, which must be called on the proxy before the browser starts "
            "(ours: the routes of ours_tab; retail: before the launch of the driver). How to fix: number the records before the first one is written" % unnumbered)


def _destinations(where: Mapping[str, int]) -> str:
    return ", ".join("%s x%d" % (key, where[key]) for key in sorted(where)) or "none"


def _where(arm: Mapping[str, Any], parts: Sequence[int]) -> str:
    """The destinations of the requests without credentials of ``parts`` of an arm, merged."""
    merged: Dict[str, int] = {}
    for part in parts:
        if part < len(arm.get("where", ())):
            for key, n in arm["where"][part].items():
                merged[key] = merged.get(key, 0) + n
    return _destinations(merged)


def exit_problem(proxy_records: Sequence[Mapping[str, Any]], echo_records: Sequence[Mapping[str, Any]], echo_failures: Sequence[str]) -> Optional[str]:
    """Why the question of the exit of ours did not go through the double and was not answered by an echo (None: it did). Where, what, how to correct."""
    unasked = matrix.check_exit_asked(list(proxy_records), list(echo_records))
    if unasked is None:
        return None
    return ("ours did not discover its exit through the proxy that asks for credentials. Where: the records of the proxy of the leg of ours (the CONNECTs to port 443) and the records of the echoes of the lab "
            "(tests/_dualstack_matrix.py check_exit_asked; the echoes could not serve: %s). What: %s (the proxy recorded %d CONNECT(s) to port 443 and the echoes %d question(s)). How to fix: read what the proxy did with the CONNECTs "
            "to port 443 of the echo names and literals (it serves one that carries the credentials) and correct the part of ours that asks; the question of the exit is never declared in this cell"
            % (list(echo_failures) or "none", unasked.signature, sum(1 for r in proxy_records if r.get("command") == CONNECT and r.get("port") == ECHO_PORT), len(echo_records)))


def _vectors(arm: Mapping[str, Any]) -> str:
    seen = [(part, _destinations(arm["where"][part])) for part in range(len(arm.get("where", ()))) if arm["where"][part]]
    return ("at the port of the site, without credentials: birth %s, parts %s; served: birth %s, parts %s; at every destination, without credentials: birth %s, parts %s; destinations: %s"
            % (arm["unsigned"][:1], arm["unsigned"][1:], arm["served"][:1], arm["served"][1:], arm["all"][:1], arm["all"][1:], "; ".join("%s: %s" % ("birth" if part == BIRTH else "part %d" % part, text) for part, text in seen) or "none"))


def control_problems(retail: Mapping[str, Any]) -> List[str]:
    """Why the retail run says nothing about ours (empty: it can be trusted)."""
    problems = list(retail["problems"])
    lab = lab_problem(retail)
    if lab:
        problems.append(lab)
    for name in ("unsigned", "served", "all"):
        if len(retail[name]) != SEGMENTS + 1:
            problems.append("the proxy of retail recorded %d MARK records, %d are needed" % (len(retail[name]) - 1, SEGMENTS))
            return problems
    if retail.get("never"):
        problems.append("retail asked without credentials and never after with them (%s): the rule this verdict judges the start by does not hold for retail" % ", ".join(retail["never"]))
    if retail["all"][BIRTH] + retail["all"][1] < 1:
        problems.append("the proxy never asked retail for the credentials in the start (the birth and part 1, at any destination: no request answered auth_failed): the double is not asking")
    for part, served in enumerate(retail["served"][1:], 1):
        if served < 1:
            problems.append("retail had no CONNECT served in part %d: its credentials did not arrive or its tunnel did not open" % part)
    return problems


#: The declared exception: the counter of launches (series, platform/launch-counter), one request per process that retail does not send (tests/gates/proxy_requests_beyond_stock.json).
COUNTER_DESTINATION = "github.com:443"


def ours_problems(ours: Mapping[str, Any], retail: Mapping[str, Any]) -> List[str]:
    """Why ours is red against a retail run that can be trusted (empty: it is not): a destination asked without credentials and never after with them (the whole run), more requests without them than retail in a part of the visit, at every destination, and a part with no CONNECT served."""
    problems = list(ours["problems"])
    if ours.get("exit"):
        problems.append(ours["exit"])
    lab = lab_problem(ours)
    if lab:
        return problems + [lab]
    if any(len(ours[name]) != SEGMENTS + 1 for name in ("unsigned", "served", "all")):
        return problems + ["the proxy of ours recorded %d MARK records, %d are needed" % (len(ours["unsigned"]) - 1, SEGMENTS)]
    never = [d for d in ours.get("never", ()) if d != COUNTER_DESTINATION]
    if never:
        problems.append("asked without credentials and never after with them: %s" % ", ".join(never))
    for part in range(1, SEGMENTS + 1):
        if ours["all"][part] > retail["all"][part]:
            problems.append("part %d: %d request(s) without credentials sent to the proxy, at any destination (%s); retail sent %d" % (part, ours["all"][part], _where(ours, (part,)), retail["all"][part]))
        if ours["served"][part] < 1:
            problems.append("part %d: no CONNECT served to the site (the proxy serves only a CONNECT that has the credentials)" % part)
    return problems


# ------------------------------------------------------------------------------------------------------- the visit
def origin_of(url: str) -> str:
    """The origin of ``url`` as a ``preconnect`` names it: ``https://host:port/``."""
    parts = urlsplit(url)
    return "%s://%s:%d/" % (parts.scheme, parts.hostname, parts.port)


def visit_names(lab: Lab) -> Tuple[List[str], List[str], List[str]]:
    """The pages, the third-party names and the names of the preconnects of the visit, ``SEGMENTS`` of each, made once: both browsers visit the same ones. The preconnect names are new names of the h2 site (registered in the DoH
    of the lab and given a certificate, so a CONNECT the proxy serves for one opens a real tunnel), different from every third-party name: no request is ever made to them."""
    tops = [lab.new_top_level_url() for _ in range(SEGMENTS)]
    thirds = [lab.new_url(lab.h2_site.port) for _ in range(SEGMENTS)]
    preconnects = [lab.new_url(lab.h2_site.port) for _ in range(SEGMENTS)]
    return tops, thirds, preconnects


def _visit(evaluate: Any, pause: Any, goto: Any, proxy: Any, tops: Sequence[str], thirds: Sequence[str], preconnects: Sequence[str]) -> List[str]:
    """The parts of the visit in one browser; returns what went wrong (a page that did not load, a preconnect the page did not insert, a fetch that failed). Fails the test when a fetch does not end within the deadline.

    In every part, after the page has loaded and BEFORE the fetch, the page inserts a ``<link rel="preconnect">`` to a name it never asks for (``PRECONNECT_JS``). Retail drops a preconnect behind a proxy (``netwerk/base/nsIOService.cpp:2202-2207``,
    ``proxies dont do speculative connect``) and sends the proxy nothing for it; a client whose driver of tunnels lets it through the proxy and sends its CONNECT with no ``Proxy-Authorization`` gets ``auth_failed`` in every part, because the action of
    the page makes it and no timing does. No request goes to that name: one would put back the race between the speculative connection of the channel of the fetch and the transaction that carries the credentials. The event of the part is the
    end of the fetch to the third name, which starts after the preconnect, as a call of its own."""
    problems: List[str] = []
    for part, (top, third, preconnect) in enumerate(zip(tops, thirds, preconnects), 1):
        proxy.mark(mark_name(part))
        goto(top)
        if evaluate("typeof window.__visit") != "function":
            problems.append("part %d: the page %s did not load" % (part, top))
            continue
        if evaluate(PRECONNECT_JS % json.dumps(origin_of(preconnect))) is not True:
            problems.append("part %d: the page did not insert the preconnect to %s" % (part, origin_of(preconnect)))
        evaluate("window.__visit(%s)" % json.dumps(third))
        seen: List[Any] = []

        def done(third: str = third, seen: List[Any] = seen) -> bool:
            seen[:] = [evaluate("window.__read(%s)" % json.dumps(third))]
            return seen[0] is not None

        if not wait_until(done, FETCH_DEADLINE_S, pause):
            pytest.fail("the fetch of %s from the page %s did not end within %s s" % (third, top, FETCH_DEADLINE_S), pytrace=False)
        if "error" in seen[0]:
            problems.append("part %d: the fetch of %s failed: %s" % (part, third, seen[0]["error"]))
    return problems


def _read(proxy: Any, lab: Lab, problems: List[str]) -> Dict[str, Any]:
    return read_arm(proxy.records, lab.h2_site.port, problems)


def number_the_birth(proxy: Any) -> None:
    """Numbers the records of the launch proxy of ours from the first one: ``ours_tab`` calls it (``routes``) before the browser exists."""
    proxy.number_records()


@contextlib.contextmanager
def _closed_port() -> Iterator[int]:
    """A local TCP port that refuses every connection: a socket bound to it and not listening, held until the block ends so that no other process takes the port meanwhile."""
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        holder.bind(("127.0.0.1", 0))
        yield holder.getsockname()[1]
    finally:
        holder.close()


def _road_prefs(kind: str, port: int) -> Dict[str, Any]:
    """The prefs of the retail road to a proxy of ``kind`` at ``port``, the two prefs of the login (the condition of the reference) and the connectivity and captive portal checks on, as in a user's Firefox (``RETAIL_PREFS``
    of the lab and Marionette's recommended prefs turn them off)."""
    return dict(cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": port}), **{"signon.autologin.proxy": True, "signon.rememberSignons": True}, **cells.RETAIL_RESTORED_PREFS)


def _open_dialog(session: Any) -> Optional[str]:
    """The text of the dialog that is open in retail, from Marionette (``WebDriver:GetAlertText``, which does not wait on a prompt); None when none is open or the browser cannot say."""
    try:
        answer = session.call("content", "WebDriver:GetAlertText", {})
    except Exception:       # noqa: BLE001  nothing open, or the browser is gone: the failure that came first is the one to report
        return None
    text = answer.get("value") if isinstance(answer, dict) else answer
    return text if isinstance(text, str) else None


def proxy_dialog_opened(failure: BaseException, dialog: Optional[str]) -> bool:
    """Whether ``failure`` (or the dialog still open when it was seen) says that the authentication dialog of the proxy opened: Marionette's ``unexpected alert open`` for a ``promptUserAndPass`` dialog, or the text of an open dialog
    that says the proxy is requesting a username and password."""
    return ("Unexpected %s dialog" % PROXY_DIALOG_TYPE) in str(failure) or (dialog is not None and PROXY_DIALOG_TEXT in dialog)


def retail_failure(kind: str, failure: BaseException, stage: str, dialog: Optional[str] = None) -> BrokenControl:
    """The broken control a failure of the retail arm is: its type and message, never a bare ``RuntimeError`` or ``TimeoutError`` (a navigation that timed out, an alert Marionette did not expect, a socket of Marionette that timed
    out, a browser that did not start). In the second launch an authentication dialog of the proxy that opened though the login is saved says that."""
    head = "BROKEN CONTROL, no finding about ours: retail Firefox 159 behind the %s proxy that asks for credentials, %s: " % (kind, stage)
    detail = "%s: %s" % (type(failure).__name__, str(failure)[:500])
    if stage == SECOND_LAUNCH and proxy_dialog_opened(failure, dialog):
        return BrokenControl(head + DIALOG_OPENED + " (%s%s)" % (detail, "; text of the dialog: %s" % dialog if dialog else ""))
    return BrokenControl(head + detail)


@contextlib.contextmanager
def _as_broken_control(kind: str, stage: str) -> Iterator[None]:
    """Whatever the retail browser does wrong in ``stage`` is a ``BrokenControl`` (one that is already is left as it is)."""
    try:
        yield
    except BrokenControl:
        raise
    except (Exception, pytest.fail.Exception) as failure:
        raise retail_failure(kind, failure, stage) from failure


def _check_premise(premise: Mapping[str, Any], second: bool) -> None:
    if premise["autologinDefault"] is not False:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the default of signon.autologin.proxy of retail Firefox 159 is %r, the control declares it false" % (premise["autologinDefault"],))
    if premise["autologin"] is not True or premise["remember"] is not True:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the profile of retail was not given the login prefs of the control (read %r)" % (premise,))
    if second and premise.get("saved") != 1:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the login manager of the second launch of retail found %r login(s) for the proxy, the first launch saved one" % (premise.get("saved"),))


def _save_the_login(lab: Lab, kind: str, proxy: Any, model: Path) -> None:
    """The first launch: retail on a road to a closed port, the login of the proxy saved, the browser left by a clean quit, and its profile copied into ``model``."""
    origin = "moz-proxy://127.0.0.1:%d" % proxy.port
    with _closed_port() as closed:
        with _retail_driver(lab, native=True, prefs=_road_prefs(kind, closed)) as (driver, pause):
            session = driver.session
            _check_premise(driver.chrome.script(LOGIN_JS, (origin, REALM, USER, PASSWORD)), second=False)
            code = session.quit()
            if code != 0:
                raise RuntimeError("the retail browser that saved the login ended with code %s" % code)
            saved = session.profile_directory / "logins.json"
            if not saved.is_file() or origin not in saved.read_text(encoding="utf-8", errors="replace"):
                raise BrokenControl("BROKEN CONTROL, no finding about ours: the profile of the first launch of retail has no logins.json that names %s after the clean quit" % origin)
            nimbus.copy_profile_model(session.profile_directory, model)
            nimbus.strip_prefs(model / "prefs.js", session.profile_prefs())
    if proxy.records:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the proxy of the lab recorded %d request(s) from the first launch of retail, whose road was a closed port" % len(proxy.records))


def _visit_with_the_login_saved(lab: Lab, kind: str, proxy: Any, model: Path, tops: Sequence[str], thirds: Sequence[str], preconnects: Sequence[str]) -> Dict[str, Any]:
    """The second launch: retail on a copy of the profile with the login saved, the road to the proxy of the lab, the visit."""
    origin = "moz-proxy://127.0.0.1:%d" % proxy.port
    with _retail_driver(lab, native=True, prefs=_road_prefs(kind, proxy.port), profile_model=model) as (driver, pause):
        try:
            _check_premise(driver.chrome.script(CHECK_JS, (origin, REALM)), second=True)
            problems = _visit(driver.eval, pause, driver.goto, proxy, tops, thirds, preconnects)
            return _read(proxy, lab, problems)
        except BrokenControl:
            raise
        except (Exception, pytest.fail.Exception) as failure:
            raise retail_failure(kind, failure, SECOND_LAUNCH, _open_dialog(driver.session)) from failure


def _stage(what: str) -> None:
    """A line of the log at the end of a stage (the step runs pytest with ``-s``, so the runner stamps its time): the step that was once three times its duration says where the time went."""
    print("\nstage: %s" % what, flush=True)


def _retail_arm(lab: Lab, kind: str, tops: Sequence[str], thirds: Sequence[str], preconnects: Sequence[str]) -> Dict[str, Any]:
    since = time.perf_counter()
    proxy = _start_proxy(lab, kind, "retail-" + kind, credentials=(USER, PASSWORD))
    try:
        proxy.number_records()
        with tempfile.TemporaryDirectory(prefix="invpw-retail-login-", ignore_cleanup_errors=True) as directory:
            model = Path(directory) / "profile"
            with _as_broken_control(kind, FIRST_LAUNCH):
                _save_the_login(lab, kind, proxy, model)
            _stage("%s: retail saved the login (first launch ended)" % kind)
            with _as_broken_control(kind, SECOND_LAUNCH):
                arm = _visit_with_the_login_saved(lab, kind, proxy, model, tops, thirds, preconnects)
            _stage("%s: retail visited (second launch ended)" % kind)
            arm["timeline"] = timeline(lab.doh, [proxy], since)
            return arm
    finally:
        proxy.stop()


def _ours_arm(lab: Lab, kind: str, trust_model: Any, directory: Any, tops: Sequence[str], thirds: Sequence[str], preconnects: Sequence[str]) -> Dict[str, Any]:
    with _echoes(lab) as echoes:      # the first launch of the profile, as retail's: its proxy and its echoes are its own and nothing of it is judged
        with ours_tab(lab, kind, trust_model, directory, credentials=(USER, PASSWORD), echoes=echoes) as (_evaluate, _pause, goto, _proxy):
            goto(lab.page_url())
    _stage("%s: ours first launch ended" % kind)
    since = time.perf_counter()
    with _echoes(lab) as echoes:
        with ours_tab(lab, kind, trust_model, directory, credentials=(USER, PASSWORD), echoes=echoes, routes=number_the_birth) as (evaluate, pause, goto, proxy):
            _stage("%s: ours launched" % kind)
            problems = _visit(evaluate, pause, goto, proxy, tops, thirds, preconnects)
            _stage("%s: ours visited" % kind)
            arm = _read(proxy, lab, problems)
            arm["exit"] = exit_problem(list(proxy.records), list(echoes.records), list(echoes.failures))
            arm["timeline"] = timeline(lab.doh, [proxy], since)
            return arm


# ------------------------------------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("proxy-credentials"))
    _stage("the lab is up")
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    """The files of a profile that trusts the CA of the lab (``Lab.trust_model``) and copied into the profile of every launch of ours."""
    model = lab.trust_model()
    _stage("the trust model is made")
    return model


@pytest.fixture(scope="module")
def names(lab) -> Tuple[List[str], List[str], List[str]]:
    """The pages, the third-party names and the names of the preconnects of the visit (``visit_names``), made once: both browsers visit the same ones."""
    return visit_names(lab)


# ============================================================================================================ tests
@pytest.mark.parametrize("kind", ("http", "https"))
def test_connects_to_a_proxy_that_asks_for_credentials_carry_them_as_retail_sends_them(kind, lab, trust_model, names, tmp_path):
    """Behind a ``kind`` proxy that asks for credentials, ours leaves no destination asked again without them and never with them (the declared counter apart), sends no more requests without credentials than retail does in any part of the visit, at every
    destination, and it has a tunnel served in every part; and the question of its exit went through the proxy and an echo answered it (``exit_problem``).

    In every part the page inserts, after it has loaded and before the fetch, a ``<link rel="preconnect">`` to a name that is new in that part and that no request goes to: retail sends the proxy nothing for it (``netwerk/base/nsIOService.cpp:2202-2207``,
    a preconnect behind a proxy is dropped), and a client whose driver of tunnels lets it through the proxy and sends its CONNECT with no ``Proxy-Authorization`` gets ``auth_failed`` in every part, so it is red in every part by the action of the page, not by a timing. The event of
    the part is the end of the fetch to the third name, which starts after the preconnect (``PRECONNECT_JS`` is a call of its own).

    The control first (``BrokenControl`` otherwise): retail loads every page, every record of the proxy has a ``seq``, the proxy asked retail for the credentials in the start (the birth and part 1, at any destination: retail with the login saved meets the first demand at the birth, on the calls of the background, and then sends the credentials from the first request), and retail had a tunnel served in every part. On an engine whose
    driver of tunnels sends its CONNECTs with no ``Proxy-Authorization``, ``o[k]`` is above ``r[k] = 0`` in a part after the first; on one that sends the DoH or the question of the exit without them in a later part, the same."""
    tops, thirds, preconnects = names
    retail = _retail_arm(lab, kind, tops, thirds, preconnects)
    broken = control_problems(retail)
    if broken:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 behind the %s proxy that asks for credentials: %s (%s)" % (kind, "; ".join(broken), _vectors(retail)))
    ours = _ours_arm(lab, kind, trust_model, tmp_path, tops, thirds, preconnects)
    red = ours_problems(ours, retail)
    print("CONNECTs to the sites behind the %s proxy that asks for credentials, by part of the visit:\n  retail: %s\n  ours:   %s" % (kind, _vectors(retail), _vectors(ours)))
    assert not red, "behind the %s proxy that asks for credentials ours is not as retail: %s.\n  retail: %s\n  ours:   %s\n  ours, %s\n  retail, %s" % (kind, "; ".join(red), _vectors(retail), _vectors(ours), ours["timeline"], retail["timeline"])

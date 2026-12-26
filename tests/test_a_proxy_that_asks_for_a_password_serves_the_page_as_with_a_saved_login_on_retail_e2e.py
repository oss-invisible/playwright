"""An HTTP proxy that asks for a user and a password: a headed browser with a profile loads the page, with the same exchange at the proxy as retail Firefox with the password saved.

A user of retail Firefox saves the password of the proxy, and with ``signon.autologin.proxy`` no dialog is asked (toolkit/components/passwordmgr/LoginManagerAuthPrompter.sys.mjs: the saved login of
``moz-proxy://host:port`` and the realm answers the 407). Retail Firefox 159 is run that way first, in the same test, and then ours with the credentials of the launch. Both are judged on the outcome of the
navigation and on what the proxy saw: every demand of credentials answered, at most ONE request without them for the port of the page, then the CONNECT that opens its tunnel. No count over all the records: a channel gets
the credentials when it is born, so at the first start the destinations a browser opens in parallel leave without them (retail Firefox 159: three, run 51567212330 of e2e-cells; ours, whose CONNECT waits for the DoH, more).

Retail is a control of the test when the page loaded through a tunnel of the proxy, nothing is wrong in the records and the proxy had asked someone for the credentials before that tunnel. The demand may
be of any destination: a request of the background can take the first one (content-signature-2.cdn.mozilla.net, run 51876814581), and the CONNECT of the page then leaves with the credentials.
"""
from __future__ import annotations

import json
import os
from unittest import mock

import pytest

import _dualstack_cells as cells
import _dualstack_proxies as dsp
from _proxy_lab import Lab, LabProxy, _retail_driver, _start_proxy, host_of
from _session_end import EndingPlaywright
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

GOTO_TIMEOUT_MS = 45000
LOADED, FAILED = "loaded", "error"
CREDENTIALS = ("lab-user", "lab-password")
#: The realm of the 407 of the lab proxy.
REALM = "lab"
#: Chrome script (``WebDriver:ExecuteAsyncScript``): saves the login a user saved for the proxy, then writes the proxy settings of the user. The login is written first, so no request reaches the proxy before it exists.
SAVE_LOGIN_AND_SET_PROXY_JS = """
const [origin, realm, user, password, prefs, done] = arguments;
(async () => {
  const login = Cc["@mozilla.org/login-manager/loginInfo;1"].createInstance(Ci.nsILoginInfo);
  login.init(origin, null, realm, user, password, "", "");
  await Services.logins.addLoginAsync(login);
  for (const [name, value] of Object.entries(prefs)) {
    if (typeof value === "boolean") { Services.prefs.setBoolPref(name, value); }
    else if (typeof value === "number") { Services.prefs.setIntPref(name, value); }
    else { Services.prefs.setStringPref(name, value); }
  }
  done(JSON.stringify({ saved: (await Services.logins.searchLoginsAsync({ origin, httpRealm: realm })).length }));
})().catch(error => done(JSON.stringify({ error: String(error) })));
"""


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("proxy-password"))
    yield made
    made.close()


def _exchange(proxy: LabProxy, port: int) -> list:
    """What the proxy answered to the CONNECTs of the port of the page, in order, repeats of one answer counted once: ``407`` (refused for its credentials) or ``tunnel``."""
    answers: list = []
    for record in list(proxy.records):
        if record.get("command") == "CONNECT" and record.get("port") == port:
            answer = "407" if record.get("outcome") == dsp.AUTH_FAILED else "tunnel"
            if answers[-1:] != [answer]:
                answers.append(answer)
    return answers


def _wrong(records: list, port: int) -> list:
    """What is wrong in the records of the proxy, the same for retail and for ours: a demand of credentials left unanswered, or more than one request without them for the port of the page."""
    problems = []
    never = dsp.demands_never_answered(records)
    if never:
        problems.append("the demand of the credentials is left unanswered at seq %s" % never)
    unsigned = dsp.second_requests_without_credentials([r for r in records if r.get("port") == port])
    if unsigned:
        problems.append("requests without credentials for the port of the page at seq %s (the model: at most 1)" % unsigned)
    return problems


def _text(records: list) -> str:
    return "[%s]" % "; ".join("#%s %s %r:%s %s" % (r.get("seq"), r.get("command"), r.get("target"), r.get("port"), r.get("outcome")) for r in records[:60])


def _control_holds(outcome: str, answers: list, records: list, port: int) -> bool:
    """Whether what retail did is the control of ours: the page loaded, its port ends in a tunnel, nothing is wrong, and before that tunnel the proxy asked a request for the credentials."""
    if outcome != LOADED or answers[-1:] != ["tunnel"] or _wrong(records, port):
        return False
    tunnel = max(r["seq"] for r in records if r.get("command") == "CONNECT" and r.get("port") == port and r.get("outcome") != dsp.AUTH_FAILED)
    return any(r.get("outcome") == dsp.AUTH_FAILED and r["seq"] < tunnel for r in records)


def _retail(lab: Lab, url: str, port: int) -> tuple:
    proxy = _start_proxy(lab, "http", "stock-http-password", credentials=CREDENTIALS)
    try:
        road = cells.retail_road_prefs({"kind": "http", "host": "127.0.0.1", "port": proxy.port})
        with _retail_driver(lab, native=True, prefs={"signon.autologin.proxy": True}) as (driver, _pause):
            saved = json.loads(driver.session.call("chrome", "WebDriver:ExecuteAsyncScript", {
                "script": SAVE_LOGIN_AND_SET_PROXY_JS, "args": ["moz-proxy://127.0.0.1:%d" % proxy.port, REALM, *CREDENTIALS, road]})["value"])
            if saved != {"saved": 1}:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: the login of the proxy was not saved in retail: %r" % (saved,))
            try:
                driver.goto(url)
                outcome = LOADED
            except Exception:  # noqa: BLE001 - the error of the navigation is the outcome
                outcome = FAILED
        return outcome, _exchange(proxy, port), list(proxy.records)
    finally:
        proxy.stop()


def _ours(lab: Lab, url: str, port: int, profile) -> tuple:
    proxy = _start_proxy(lab, "http", "ours-http-password", credentials=CREDENTIALS)
    try:
        options = dict(proxy={"server": "http://127.0.0.1:%d" % proxy.port, "username": CREDENTIALS[0], "password": CREDENTIALS[1]}, headless=False, timezone="America/New_York", locale="en-US",
                       extra_prefs=lab.provider_prefs(), binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=cells.copy_trust_model(lab.trust_model(), profile))
        with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(lab.echo_trust())}):
            try:
                with EndingPlaywright(42, **options) as launched:
                    page = launched.browser.new_page(ignore_https_errors=True)
                    page.goto(url, wait_until="load", timeout=GOTO_TIMEOUT_MS)
                    outcome = LOADED
            except Exception:  # noqa: BLE001 - the error of the launch or of the navigation is the outcome
                outcome = FAILED
        return outcome, _exchange(proxy, port), list(proxy.records)
    finally:
        proxy.stop()


def test_a_proxy_that_asks_for_a_password_serves_the_page_as_on_retail_with_a_saved_login(lab, tmp_path):
    port = lab.h2_site.port
    url = lab.new_url(port)
    outcome, answers, records = _retail(lab, url, port)
    if not _control_holds(outcome, answers, records, port):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 with the password of the proxy saved ended %r for %s; records of the proxy %s" % ((outcome, answers), host_of(url), _text(records)))
    outcome, answers, records = _ours(lab, url, port, tmp_path / "profile")
    assert outcome == LOADED and answers[-1:] == ["tunnel"] and not _wrong(records, port), (
        "behind the HTTP proxy that asks for a password, ours ended %r: answers of the proxy to the port of the page %r, wrong in the records: %r (the model: %r, a tunnel last, nothing wrong). "
        "Records of the proxy %s. How to fix: the credentials of the launch answer the first 407 of the proxy and every later request carries them, as with the saved login of a user." % (outcome, answers, _wrong(records, port), LOADED, _text(records)))

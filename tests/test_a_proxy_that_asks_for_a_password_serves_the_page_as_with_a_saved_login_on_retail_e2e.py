"""An HTTP proxy that asks for a user and a password: a headed browser with a profile loads the page, with the same exchange at the proxy as retail Firefox with the password saved.

A user of retail Firefox saves the password of the proxy, and with ``signon.autologin.proxy`` no dialog is asked (toolkit/components/passwordmgr/LoginManagerAuthPrompter.sys.mjs: the saved login of
``moz-proxy://host:port`` and the realm answers the 407). Retail Firefox 159 is run that way first, in the same test, and then ours with the credentials of the launch. Both are judged on the outcome of the
navigation and on what the proxy saw for the port of the page: the CONNECT without credentials, its 407, the CONNECT that opens the tunnel.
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
        return outcome, _exchange(proxy, port)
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
        return outcome, _exchange(proxy, port)
    finally:
        proxy.stop()


def test_a_proxy_that_asks_for_a_password_serves_the_page_as_on_retail_with_a_saved_login(lab, tmp_path):
    port = lab.h2_site.port
    url = lab.new_url(port)
    stock = _retail(lab, url, port)
    if stock != (LOADED, ["407", "tunnel"]):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 with the password of the proxy saved ended %r for %s" % (stock, host_of(url)))
    ours = _ours(lab, url, port, tmp_path / "profile")
    assert ours == stock, ("behind the HTTP proxy that asks for a password, (outcome, answers of the proxy to the port of the page) of ours %r, of retail %r. How to fix: the credentials of the launch answer the 407 of the proxy, "
                           "as the saved login of a user does." % (ours, stock))


#: The host of the pings of Firefox (toolkit.telemetry.server): the pings of the close of ours leave by the proxy of the session, from a process of their own.
PING_HOST = "incoming.telemetry.mozilla.org"


def test_the_ping_of_the_close_sends_the_proxy_no_connect_without_the_credentials(lab):
    """Retail Firefox sends its pings by ``pingsender``, which does not read the proxy of the profile, so a proxy that asks for a password sees from retail no CONNECT without credentials for the pings; ours sends them by the proxy, from a
    process with an empty memory of credentials, and must send none without them either."""
    proxy = _start_proxy(lab, "http", "ours-http-password-ping", credentials=CREDENTIALS)
    try:
        options = dict(proxy={"server": "http://127.0.0.1:%d" % proxy.port, "username": CREDENTIALS[0], "password": CREDENTIALS[1]}, headless=True, timezone="America/New_York", locale="en-US",
                       extra_prefs=lab.provider_prefs(), binary_path=os.environ.get("INVPW_BINARY_PATH") or None)
        with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(lab.echo_trust())}):
            # the exit of this block is the end of the session, the processes of the pings included (``_session_end``)
            with EndingPlaywright(42, **options) as launched:
                page = launched.new_page(ignore_https_errors=True)
                page.goto(lab.new_url(lab.h2_site.port), wait_until="load", timeout=GOTO_TIMEOUT_MS)
        asked = [record.get("outcome") for record in list(proxy.records) if record.get("command") == "CONNECT" and record.get("target") == PING_HOST]
    finally:
        proxy.stop()
    if not asked:
        raise BrokenControl("BROKEN CONTROL, no finding about the credentials: no ping of the close reached the proxy")
    assert dsp.AUTH_FAILED not in asked, ("the proxy that asks for a password saw CONNECTs without the credentials for the pings of the close: %r. How to fix: the process of the pings answers the proxy in advance, as the session does." % (asked,))

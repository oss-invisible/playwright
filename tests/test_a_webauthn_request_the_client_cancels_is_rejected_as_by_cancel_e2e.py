"""A WebAuthn request the client cancels (`cancel_webauthn_request`, the engine's `Page.cancelWebAuthnRequest`) is rejected in the page
exactly as when a person presses Cancel.

WHAT A PAGE CAN READ. A page that calls `navigator.credentials.create()` or `get()` with no security key at hand waits: the promise settles
when a key answers, when the request times out (minutes) or when the person presses Cancel on the security-key prompt. That button calls
`nsIWebAuthnService.cancel(tid)` (`toolkit/modules/WebAuthnPromptHelper.sys.mjs`, `buildCancelAction`), and the page reads a rejection: a
`DOMException` with a name and a message. The engine's command makes the same call with the same tid, read from the WebAuthn service and its
actors (folder `automation/webauthn-cancel` of the engine series), so the page must read the same name and the same message, and nothing in
the page tells the two apart.

HOW IT IS READ. A page on `http://localhost` (a secure context and a valid RP ID; an IP address is not one) starts the request from a real
click. `webauthn_request_pending` is asked until it says the request waits (the engine's own answer, not a duration). Then, on one fresh
load of the page each:
  * the REFERENCE: the request is cancelled as a person's Cancel cancels it. Where Firefox shows its own prompt (Linux, which gives the
    "presence" prompt at the start of every request) the test runs the callback of that prompt's Cancel button, read in chrome scope through
    Marionette (`PopupNotifications.getNotification("webauthn-prompt-presence", ...)`): the button's own code. Where the system shows a dialog
    of its own instead (Windows: no `webauthn-prompt` at all), there is no Firefox button to press, and the reference is
    `nsIWebAuthnService.cancel(tid)` with the tid `nsIJugglerWebAuthnPending` gives, the call that button makes. On Linux the prompt is
    required: a reference that silently fell back would compare the command with itself;
  * the COMMAND: `cancel_webauthn_request` answers True.
The page records the outcome of its promise: `{name, message, isDOMException}` for a rejection, `{resolved: true}` otherwise. The two
outcomes must be equal, both rejections, for `create()` and for `get()`. Where Firefox showed its prompt, the command must also have taken
it away, as the Cancel button does: a prompt left on screen after the page was answered is something a person would see.

THE NEGATIVE CONTROL. With no request pending `webauthn_request_pending` says False and `cancel_webauthn_request` answers False; a request
started afterwards is not pre-empted (it waits). And a cancel sent to ANOTHER page, which has no request, answers False and leaves this
page's request waiting: the command reaches only the tab it is sent to.

THE ENGINE. The commands exist from the engine that carries `automation/webauthn-cancel`, and until one is released this file is an
exclusion of `test_the_e2e_suite_is_accounted_for.py` (a skip is red in the verdict). On an engine without them the functions raise
`NotImplementedError`, and the test is skipped while the core's protocol mirror (regenerated from the engine the core is sealed to) does not
declare them either: that engine is older than the feature. Once the mirror declares them the same refusal fails the test, and a candidate
binary given in `INVPW_BINARY_PATH` that has them is tested whatever the mirror says.

FOCUS. The browser is headed and runs with the product's focus mode (`PRODUCT_FOCUS_PREFS`, as every launch of ours that starts Marionette
and clicks: `test_our_browser_reads_focus_without_marionettes_test_mode.py`). WebAuthn refuses a request from a document without focus before
it reaches the service, so every request is first required to WAIT (the engine says so, and the page has not settled): a page refused for
focus is red there, with its outcome in the message, and never compared.

Red on an engine without the folder once the mirror declares it (the engine refuses the commands). Red on a cancel that rejected the page
itself with an error of its own (a name or a message the prompt's Cancel does not give), and on one that cancelled another page's request.
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
from typing import Any

import pytest

from _servers import LocalServer
from _stock_twin import MARIONETTE_ARGS, PRODUCT_FOCUS_PREFS, Chrome
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The limit of each wait on the engine's answer; every wait ends on its condition first.
DEADLINE_S = 30

#: The page: two buttons that start a request a person could start, and the outcome of its promise.
PAGE = b"""<!doctype html><meta charset=utf-8><title>webauthn</title>
<button id=create>create</button> <button id=get>get</button>
<script>
window.__outcome = null;
const random = n => crypto.getRandomValues(new Uint8Array(n));
function start(promise) {
  window.__outcome = 'waiting';
  promise.then(() => { window.__outcome = {resolved: true}; },
               e => { window.__outcome = {name: e.name, message: e.message, isDOMException: e instanceof DOMException}; });
}
document.getElementById('create').addEventListener('click', () => start(navigator.credentials.create({publicKey: {
  rp: {name: 'localhost'}, user: {id: random(16), name: 'someone', displayName: 'Someone'}, challenge: random(32),
  pubKeyCredParams: [{type: 'public-key', alg: -7}]}})));
document.getElementById('get').addEventListener('click', () => start(navigator.credentials.get({publicKey: {
  challenge: random(32), allowCredentials: [{type: 'public-key', id: random(32)}]}})));
</script>"""

#: The state the test needs from chrome scope: the WebAuthn prefs that decide whether a request waits for a key, and how many tabs of any
#: window show Firefox's own prompt.
STATE_JS = """
let prompts = 0;
for (const win of Services.wm.getEnumerator("navigator:browser")) {
  for (const browser of win.gBrowser.browsers) {
    if (win.PopupNotifications.getNotification("webauthn-prompt-presence", browser)) prompts++;
  }
}
return JSON.stringify({softtoken: Services.prefs.getBoolPref("security.webauth.webauthn_enable_softtoken", false),
                       usbtoken: Services.prefs.getBoolPref("security.webauth.webauthn_enable_usbtoken", false), prompts});
"""
#: The reference cancel, for the one tab with a request. With Firefox's prompt shown: the callback of its Cancel button. Without it (a
#: system dialog): the call that button makes, with the tid of that tab's modal request.
REFERENCE_CANCEL_JS = """
const pending = Cc["@mozilla.org/juggler/webauthn-pending;1"].getService(Ci.nsIJugglerWebAuthnPending);
const found = [];
for (const win of Services.wm.getEnumerator("navigator:browser")) {
  for (const browser of win.gBrowser.browsers) {
    const notification = win.PopupNotifications.getNotification("webauthn-prompt-presence", browser);
    const tid = pending.pendingTransactionId(browser.browsingContext.id);
    if (notification || tid) found.push({notification, tid});
  }
}
if (found.length != 1) return JSON.stringify({by: null, tabs: found.length});
const {notification, tid} = found[0];
if (notification) {
  notification.mainAction.callback();
  return JSON.stringify({by: "the Cancel button of Firefox's prompt"});
}
Cc["@mozilla.org/webauthn/service;1"].getService(Ci.nsIWebAuthnService).cancel(tid);
return JSON.stringify({by: "nsIWebAuthnService.cancel, the call of the Cancel button"});
"""


class _Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("content-type", "text/html")
        self.send_header("content-length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


@pytest.fixture
def site():
    srv = LocalServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        # localhost and not 127.0.0.1: an address is not a valid relying party.
        yield "http://localhost:%d/" % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture
def browser(firefox_binary, monkeypatch):
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads of the reference
    with InvisiblePlaywright(seed=4242, binary_path=firefox_binary, extra_args=MARIONETTE_ARGS,
                             extra_prefs={**PRODUCT_FOCUS_PREFS, "marionette.port": 0}) as launched:
        yield launched


def _require_the_commands(page) -> None:
    """Skip on an engine older than the feature (see THE ENGINE in the docstring); fail on one the mirror says has it."""
    from invisible_core.juggler.protocol import COMMANDS
    from invisible_playwright.sync_api import webauthn_request_pending

    try:
        webauthn_request_pending(page)
    except NotImplementedError as refusal:
        if "Page.webAuthnRequestPending" in COMMANDS:
            raise
        pytest.skip("the engine has no Page.webAuthnRequestPending yet (%s), nor does the core's mirror" % refusal)


def _pending(page) -> bool:
    from invisible_playwright.sync_api import webauthn_request_pending
    return webauthn_request_pending(page)


def _cancel(page) -> bool:
    from invisible_playwright.sync_api import cancel_webauthn_request
    return cancel_webauthn_request(page)


def _start_and_wait(page, url: str, kind: str) -> None:
    """A fresh load, the request started by a click, and the engine's word that it waits for a key."""
    page.goto(url)
    assert page.evaluate("window.__outcome") is None
    page.click("#" + kind)
    assert wait_until(lambda: _pending(page), DEADLINE_S, lambda: page.wait_for_timeout(100)), \
        "the engine never said the %s() request waits (page outcome: %r)" % (kind, page.evaluate("window.__outcome"))
    assert page.evaluate("window.__outcome") == "waiting", "the request settled before it was cancelled: no key may answer here"


def _outcome(page) -> Any:
    assert wait_until(lambda: page.evaluate("window.__outcome") != "waiting", DEADLINE_S, lambda: page.wait_for_timeout(100)), \
        "the page's promise did not settle after the cancel"
    return page.evaluate("window.__outcome")


@pytest.mark.parametrize("kind", ["create", "get"])
def test_a_request_the_client_cancels_is_rejected_as_by_the_prompts_cancel(browser, site, kind):
    page = browser.new_page()       # first: the window Marionette's session waits for
    chrome = Chrome(page)
    try:
        _require_the_commands(page)
        state = chrome.script(STATE_JS)
        assert state["softtoken"] is False and state["usbtoken"] is True, \
            "a request here must wait for a USB key, which no runner has: %r" % state

        # the reference: cancelled as a person's Cancel cancels it
        _start_and_wait(page, site, kind)
        prompted = chrome.script(STATE_JS)["prompts"] == 1
        if sys.platform.startswith("linux"):
            assert prompted, "Firefox's own prompt is not shown on Linux: the reference would not be the Cancel button"
        reference_by = chrome.script(REFERENCE_CANCEL_JS)
        assert reference_by["by"], "the reference did not find exactly one tab with a request: %r" % reference_by
        reference = _outcome(page)

        # the command
        _start_and_wait(page, site, kind)
        assert _cancel(page) is True
        commanded = _outcome(page)

        assert reference.get("resolved") is not True and reference.get("isDOMException") is True, (reference_by, reference)
        assert commanded == reference, "the page reads %r after cancel_webauthn_request and %r after %s" % (
            commanded, reference, reference_by["by"])
        assert _pending(page) is False, "the engine still says a request waits after the page was answered"
        if prompted:
            assert chrome.script(STATE_JS)["prompts"] == 0, "Firefox's prompt is still shown after the command answered the page"
    finally:
        chrome.close()


def test_with_no_request_the_cancel_does_nothing_and_reaches_only_its_tab(browser, site):
    page = browser.new_page()
    page.goto(site)
    _require_the_commands(page)
    assert _pending(page) is False
    assert _cancel(page) is False
    assert page.evaluate("window.__outcome") is None, "a cancel with nothing pending changed the page"

    # a request started after it is not pre-empted
    page.click("#get")
    assert wait_until(lambda: _pending(page), DEADLINE_S, lambda: page.wait_for_timeout(100)), page.evaluate("window.__outcome")

    # another page, with no request of its own: its cancel answers False and this page's request still waits
    other = browser.new_page()
    other.goto(site)
    assert _pending(other) is False
    assert _cancel(other) is False
    assert _pending(page) is True, "a cancel sent to another page ended this page's request"
    assert page.evaluate("window.__outcome") == "waiting", json.dumps(page.evaluate("window.__outcome"))

    # and the command, sent to this page, ends it (so the test leaves nothing waiting)
    assert _cancel(page) is True
    assert _outcome(page).get("isDOMException") is True

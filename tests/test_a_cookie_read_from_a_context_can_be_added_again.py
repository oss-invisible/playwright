"""A cookie the client is handed has the eight fields Playwright's Firefox gives (ffBrowser.ts, doGetCookies), so it can be added again (F178n).

Juggler adds `size` and `session`, and its own `Browser.setCookies` refuses both: `context.add_cookies(context.cookies())` failed."""
from __future__ import annotations

from invisible_core.juggler.protocol import COMMANDS

from invisible_playwright._juggler.server import BrowserContextDispatcher

PLAYWRIGHT_FIELDS = {"name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite"}
FROM_JUGGLER = {"name": "token", "value": "1", "domain": "example.com", "path": "/", "expires": -1, "size": 6,
                "httpOnly": False, "secure": False, "session": True, "sameSite": "None"}


def _context(sent):
    context = object.__new__(BrowserContextDispatcher)

    def send(command, params):
        sent.append((command, params))
        return {"cookies": [dict(FROM_JUGGLER)]} if command == "Browser.getCookies" else {}

    context._browser_send = send
    context.pages = []
    context.visited_origins = {}
    return context


def test_the_cookies_and_the_storage_state_carry_playwrights_fields_only():
    context = _context([])
    for reply in (context.op_cookies({}), context.op_storage_state({})):
        assert [set(cookie) for cookie in reply["cookies"]] == [PLAYWRIGHT_FIELDS]


def test_a_cookie_read_can_be_added_again():
    sent = []
    context = _context(sent)
    context.op_add_cookies({"cookies": context.op_cookies({})["cookies"]})
    command, params = sent[-1]
    accepted = COMMANDS["Browser.setCookies"]["params"]["fields"]["cookies"]["of"]["fields"]
    assert command == "Browser.setCookies"
    assert set(params["cookies"][0]) <= set(accepted)


def test_samesite_none_without_secure_is_sent_as_no_attribute():
    """Four cookies: no attribute, Lax, None with Secure, None without Secure. Only the last loses ``sameSite``."""
    base = {"value": "1", "domain": "example.com", "path": "/"}
    given = [dict(base, name="absent"), dict(base, name="lax", sameSite="Lax"),
             dict(base, name="none_secure", sameSite="None", secure=True), dict(base, name="none_plain", sameSite="None", secure=False),
             {"name": "by_url", "value": "1", "url": "https://example.com/", "sameSite": "None"},
             {"name": "by_plain_url", "value": "1", "url": "http://example.com/", "sameSite": "None"}]
    wanted = {"absent": None, "lax": "Lax", "none_secure": "None", "none_plain": None, "by_url": "None", "by_plain_url": None}
    add = _context(added := [])
    add.op_add_cookies({"cookies": [dict(cookie) for cookie in given]})
    restore = _context(restored := [])
    restore.restore_storage_state({"cookies": [dict(cookie) for cookie in given]}, initial=True)
    for sent in (added, restored):
        command, params = next(item for item in sent if item[0] == "Browser.setCookies")
        assert {cookie["name"]: cookie.get("sameSite") for cookie in params["cookies"]} == wanted

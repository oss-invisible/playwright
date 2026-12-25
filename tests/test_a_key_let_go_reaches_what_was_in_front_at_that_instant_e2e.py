"""A key held on a button that opens a popup is let go to what is in front at the instant of the release, as on retail Firefox.

Retail Firefox 159 on Windows, Enter pressed and let go with SendInput on a button whose keydown calls ``window.open`` (30 rounds
each): the page reads a keyup-keydown equal to the hold asked; the keyup goes to the page that opened the popup when the key is let
go before the popup has the front (a popup window: held 0, 30 and 100 ms; a tab: held 0 ms), and to the popup when let go after it
(a window: 400 ms; a tab: 30, 100 and 400 ms). Measures: repository oss-invisible/TextInput, note ``notes/popup-keyup.md``.

``keyboard.press(delay=)`` sends the press and the release as one stroke, each with its instant. How soon the popup has the front
depends on the machine, so the side of a held key is not written here. With its popup open the opener hears no focus again: nothing in
the walk brings it to the front. A key held 0 ms goes to the opener on every machine (the
popup is opened by the handler of that keydown), the opener receives no release born after its blur, and a key let go after the
popup has said it has the focus goes to the popup. A popup whose button is held 400 ms says it has the focus.

The popup may receive the keyup before it has said it has the focus, and retail does: with the machine loaded (two busy processes
per CPU, 60 rounds a case, run 51578689240 of oss-invisible/playwright) a tab with a key held 20 ms gave the popup the keyup before
its focus and before the opener's blur in 12 rounds of 120; a window with 100 to 300 ms gave it after both in all 191 rounds in
which only the keyup reached the popup (2 more, where it also got the keydown, are not counted). The key message is sent at input priority (``dom/ipc/PBrowser.ipdl:782-784``) and the activation that brings the
focus at normal priority (``PBrowser.ipdl:666-668``), so in the content process the key can overtake it.

The listeners of the popup are attached when ``window.open`` has returned, and the popup may have been given the focus before
that. A window that has the focus when its listeners are attached (``document.hasFocus()``) is heard as ``had focus``, and counts
as a window that said it has the focus.

The walk runs on a desktop of its own (``headless=True``): retail's measures are of a Firefox with nothing else at work on the
desktop. With another program's window in front when a popup window opens, gone 100 to 300 ms later, retail Firefox too gives the
front back to the page that opened it, and the popup never says it has the focus (99 rounds of 126, run 51782015014 of
oss-invisible/playwright). On a desktop of its own, 1,040 walks under the load of the gate saw the front go back to the opener 0
times (run 51783493218), against 4 in 1,080 on the desktop the runner shares with the other tests (run 51778304000). The two
stacks read there with breakpoints on the calls of user32 that move the front showed none made by the browser between the popup
taking the front and the opener getting it back (run 51786404072).

Red on the engine that chooses who receives a release when the command's turn comes: that turn is after the keydown's handler, so the
popup is already in front and receives the keyup of a press of 0 ms.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _focus_evidence import focus_evidence
from _servers import LocalServer
from _waits import wait_until

pytestmark = pytest.mark.e2e

ROUNDS = 3
WAIT_S = 15.0
#: (popup, hold in ms)
CASES = [(popup, hold) for popup in ("window", "tab") for hold in (0, 30, 100, 400)]
FEATURES = {"window": "width=300,height=200", "tab": ""}
#: How much shorter than the hold asked the page may read keyup-keydown.
SLACK_MS = 20
NOW = "performance.timeOrigin + performance.now()"

PAGE = b"""<!doctype html><meta charset=utf-8><title>opener</title><button id=b>open</button>
<script>
window.__features = '';
window.__keys = [];
function listen(w, name) {
  const note = e => window.__keys.push([name, e.type, e.timeStamp + w.performance.timeOrigin]);
  for (const type of ['keydown', 'keyup'])
    w.addEventListener(type, note, true);
  // The focus and blur of the window itself, not of an element in it.
  for (const type of ['focus', 'blur'])
    w.addEventListener(type, e => { if (e.target === w) note(e); }, true);
  // A window that already has the focus gave its focus event before these listeners, or gives none.
  if (w.document.hasFocus()) window.__keys.push([name, 'had focus', w.performance.timeOrigin + w.performance.now()]);
}
listen(window, 'opener');
document.getElementById('b').addEventListener('keydown', e => {
  if (e.key !== 'Enter' || e.repeat) return;
  e.preventDefault();
  listen(window.open('', '_blank', window.__features), 'popup');
});
</script>
"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


@pytest.fixture
def site():
    srv = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


def _took_the_front_back(keys):
    """Said when the opener hears focus after its blur, with its popup still open."""
    lost = next((n for n, k in enumerate(keys) if k[:2] == ["opener", "blur"]), None)
    if lost is not None and ["opener", "focus"] in [k[:2] for k in keys[lost:]]:
        return "the opener took the front back with its popup open: %r" % keys
    return None


def _front_at_release(keys, hold):
    """What is wrong with where the keyup went and with the front, read from what the two pages heard, in the order they heard it.

    Who had the front at the instant of the release is the opener's last focus or blur before the keyup: a keyup of the opener born
    after its blur went to a page that was not in front. A key held 0 ms is let go before there is a popup in front. No order is
    asked between the popup's keyup and its focus: retail has both. An opener that took the front back is red by that name.
    """
    up = next(k for k in keys if k[1] == "keyup")
    if up[0] == "popup":
        if hold == 0:
            return "the keyup of a key held 0 ms reached the popup, retail gives it to the opener"
    else:
        front = [k[1] for k in keys if k[0] == "opener" and k[1] in ("focus", "blur") and k[2] < up[2]]
        if front and front[-1] == "blur":
            return "the opener received a keyup born after it had lost the front: %r" % keys
    return _took_the_front_back(keys)


def _heard_in(keys, who, type_):
    """Whether ``who`` said ``type_``. A window that had the focus when its listeners were attached said ``focus`` there."""
    said = (type_, "had focus") if type_ == "focus" else (type_,)
    return any(k[0] == who and k[1] in said for k in keys)


def _heard(page, who, type_):
    return _heard_in(page.evaluate("window.__keys"), who, type_)


def test_a_key_let_go_reaches_what_was_in_front_at_that_instant(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    wrong = []
    with focus_evidence("let_go") as focus, InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False,
                                                                headless=True) as browser:
        context = browser.new_context()
        page = context.new_page()
        page.goto(site)

        def ready(popup):
            page.bring_to_front()
            page.evaluate("f => { window.__features = f; document.getElementById('b').focus(); window.__keys = []; }",
                          FEATURES[popup])

        def read(who, type_, case):
            if wait_until(lambda: _heard(page, who, type_), WAIT_S, lambda: page.wait_for_timeout(50)):
                return True
            wrong.append("%s: the %s heard no %s: %r" % (case, who, type_, page.evaluate("window.__keys")))
            focus.write()
            return False

        def close_popup(case):
            if not wait_until(lambda: len(context.pages) == 2, WAIT_S, lambda: page.wait_for_timeout(50)):
                wrong.append("%s: %d pages, not the page and its popup" % (case, len(context.pages)))
            for other in context.pages:
                if other != page:
                    other.close()

        for popup, hold in CASES:
            for round_ in range(ROUNDS):
                case = "%s held %d ms, round %d" % (popup, hold, round_)
                ready(popup)
                before = page.evaluate(NOW)
                page.keyboard.press("Enter", delay=hold)
                returned = page.evaluate(NOW)
                wait_until(lambda: any(k[1] == "keyup" for k in page.evaluate("window.__keys")), WAIT_S,
                           lambda: page.wait_for_timeout(50))
                # Held this long, the popup has the front, before the release or after it.
                if hold == 400:
                    read("popup", "focus", case)
                keys = page.evaluate("window.__keys")
                down = [k for k in keys if k[1] == "keydown"]
                up = [k for k in keys if k[1] == "keyup"]
                if len(down) != 1 or len(up) != 1:
                    wrong.append("%s: %r" % (case, keys))
                else:
                    problem = _front_at_release(keys, hold)
                    if problem:
                        wrong.append("%s: %s" % (case, problem))
                    # Never shorter than asked, and the release is born within the command that made it.
                    read_hold = up[0][2] - down[0][2]
                    if read_hold < hold - SLACK_MS or read_hold > returned - before:
                        wrong.append("%s: keyup-keydown %.1f ms, the command took %.1f ms" % (case, read_hold, returned - before))
                if wrong:
                    focus.write()
                close_popup(case)

        # The other side, on every machine: the release is sent once the popup has said it has the focus.
        for popup in FEATURES:
            case = "%s, let go after its focus" % popup
            ready(popup)
            page.keyboard.down("Enter")
            read("popup", "focus", case)
            # Without the opener's blur the rounds above would not tell a late keyup from a right one.
            read("opener", "blur", case)
            page.keyboard.up("Enter")
            if read("popup", "keyup", case):
                ups = [k[0] for k in page.evaluate("window.__keys") if k[1] == "keyup"]
                if ups != ["popup"]:
                    wrong.append("%s: the keyup reached %r" % (case, ups))
                taken = _took_the_front_back(page.evaluate("window.__keys"))
                if taken:
                    wrong.append("%s: %s" % (case, taken))
            if wrong:
                focus.write()
            close_popup(case)
    assert not wrong, "\n".join(wrong)

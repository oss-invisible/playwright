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
as a window that said it has the focus. A popup with a served page attaches the same listeners when its page runs.

A popup window on ``about:blank`` may never be focused, and that is Firefox's own (bug 2110359; run 51898156983 of
oss-invisible/playwright): ``browser/base/content/browser-init.js`` (``_setupFirstContentWindowPaintPromise``) waits, after the
``MozLayerTreeReady`` of a new window, for a ``MozAfterPaint`` that a window with nothing else to repaint does not give, so
``_setInitialFocus`` never focuses its browser. The popup hears no focus, and a key let go then may reach nobody. Those two symptoms,
and no other, are not red when the popup's own window shows that signature in the chrome (read through Marionette) and matches the
row D83 of ``ci/mozilla-defects.json``; the walk then says ``MATCHED D83``. A popup with a served page paints, so the walk on a
served popup excuses nothing. The held keys are walked on the empty popup: a release that falls while a served popup changes
document reaches nobody, in Mozilla's Firefox too (run 51904814164 of oss-invisible/playwright).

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

import json
import sys
import threading
import warnings
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from _focus_evidence import focus_evidence
from _input_clock import interval_read
from _servers import LocalServer
from _waits import wait_until

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ci_crash_evidence as crash  # noqa: E402

pytestmark = pytest.mark.e2e

ROUNDS = 3
WAIT_S = 15.0
#: (popup, hold in ms)
CASES = [(popup, hold) for popup in ("window", "tab") for hold in (0, 30, 100, 400)]
FEATURES = {"window": "width=300,height=200", "tab": ""}
#: How much shorter than the hold asked the page may read keyup-keydown, beside the step of the clock of their stamps (``_input_clock``).
SLACK_MS = 20
NOW = "performance.timeOrigin + performance.now()"

#: The paints of every browser window opened from now on, as its chrome sees them.
WATCH_WINDOWS = """
if (!globalThis.invpwWindows) {
  globalThis.invpwWindows = [];
  globalThis.invpwObserver = { observe(win) {
    let href = "";
    try { href = String(win.location.href); } catch (e) { return; }
    if (href !== "chrome://browser/content/browser.xhtml") return;
    const seen = { win, events: [] };
    globalThis.invpwWindows.push(seen);
    for (const type of ["MozLayerTreeReady", "MozAfterPaint"])
      win.windowRoot.addEventListener(type, () => seen.events.push(type), true);
  } };
  Services.obs.addObserver(globalThis.invpwObserver, "chrome-document-global-created");
}
return "watching";
"""
FORGET_WINDOWS = "globalThis.invpwWindows.length = 0; return 'forgotten';"
READ_WINDOWS = "return JSON.stringify(globalThis.invpwWindows.map(w => ({ events: w.events, active: Services.focus.activeWindow === w.win })));"

PAGE = b"""<!doctype html><meta charset=utf-8><title>opener</title><button id=b>open</button>
<script>
window.__features = '';
window.__url = '';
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
  const popup = window.open(window.__url, '_blank', window.__features);
  // A served popup attaches its listeners itself, when its page runs.
  if (!window.__url) listen(popup, 'popup');
});
</script>
"""

#: A popup with content: its page attaches the listeners and says when it has loaded.
POPUP_PAGE = b"""<!doctype html><meta charset=utf-8><title>popup</title><p>popup
<script>
opener.listen(window, 'popup');
addEventListener('load', () => opener.__keys.push(['popup', 'load', performance.timeOrigin + performance.now()]));
</script>
"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = POPUP_PAGE if self.path == "/popup" else PAGE
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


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


def _popup_window_reading(had_focus, windows):
    """What the walk read of a popup and of its window, as the record the list of known Mozilla defects matches: whether the popup said it
    has the focus, and the paints of its window from the first ``MozLayerTreeReady`` on, then whether that window is the active one. With
    no popup window (a tab) or several there are no lines, and no row matches."""
    lines = []
    if len(windows) == 1:
        events = windows[0]["events"]
        if "MozLayerTreeReady" in events:
            after = events[events.index("MozLayerTreeReady") + 1:]
            lines = ["MozLayerTreeReady"] + [event for event in after if event != "MozLayerTreeReady"]
        lines.append("window active" if windows[0]["active"] else "window not active")
    return {"leaf": "popup.had_focus", "read": had_focus, "other": True, "threads": {"popup window": lines}}


def _judge(held, binary):
    """``(red, said)`` of the symptoms D83 may leave: ``held`` is a list of ``(line, had_focus, windows)``. A line stays red unless the
    popup and its window carry the whole signature of a row of ci/mozilla-defects.json; a matcher, a list or an engine version that
    cannot be read takes out nothing."""
    try:
        matcher = crash.load_matcher(crash.matcher_path())
        rows, version = matcher.load(crash.DEFECTS_LIST), crash.engine_version(binary)
        red, matched = [], []
        for line, had_focus, windows in held:
            reading = _popup_window_reading(had_focus, windows)
            if matcher.match_reading(rows, version, reading) is None:
                red.append("%s; no known Mozilla defect: the popup window read %r" % (line, reading["threads"]["popup window"]))
            else:
                matched.append(reading)
        if not matched:
            return red, []
        ruled_red, said = matcher.verdict_readings(rows, version, matched)
    except Exception as exc:  # noqa: BLE001 - whatever cannot be read, nothing is excused
        return ["%s; the list of known Mozilla defects could not judge it (%s: %s)" % (line, type(exc).__name__, exc) for line, _, _ in held], []
    if ruled_red:
        return [line for line, _, _ in held] + list(said), []
    return red, list(said)


def _chrome(chrome, script):
    """Run ``script`` in one sandbox of the chrome that lives across calls, so what the observer has noted is there."""
    return chrome._m.call("WebDriver:ExecuteScript", {"script": script, "args": [], "sandbox": "d83", "newSandbox": False})["value"]


class _Walk:
    """The page of a walk in one browser: the steps the walks share, and what they found wrong."""

    def __init__(self, context, page, focus):
        self.context, self.page, self.focus, self.wrong = context, page, focus, []

    def ready(self, popup, url=""):
        """The page in front with its button focused and nothing heard, about to open a ``popup`` on ``url`` (empty: about:blank)."""
        self.page.bring_to_front()
        self.page.evaluate("([f, u]) => { window.__features = f; window.__url = u; document.getElementById('b').focus(); window.__keys = []; }",
                           [FEATURES[popup], url])

    def keys(self):
        return self.page.evaluate("window.__keys")

    def wait(self, condition):
        return wait_until(condition, WAIT_S, lambda: self.page.wait_for_timeout(50))

    def said(self, who, type_):
        return self.wait(lambda: _heard(self.page, who, type_))

    def read(self, who, type_, case):
        if self.said(who, type_):
            return True
        self.wrong.append("%s: the %s heard no %s: %r" % (case, who, type_, self.keys()))
        self.focus.write()
        return False

    def let_go_after_focus(self, case):
        """What is wrong with a release sent once the popup had said it has the focus."""
        if not self.read("popup", "keyup", case):
            return
        keys = self.keys()
        ups = [k[0] for k in keys if k[1] == "keyup"]
        if ups != ["popup"]:
            self.wrong.append("%s: the keyup reached %r" % (case, ups))
        taken = _took_the_front_back(keys)
        if taken:
            self.wrong.append("%s: %s" % (case, taken))

    def close_popup(self, case):
        if self.wrong:
            self.focus.write()
        if not self.wait(lambda: len(self.context.pages) == 2):
            self.wrong.append("%s: %d pages, not the page and its popup" % (case, len(self.context.pages)))
        for other in self.context.pages:
            if other != self.page:
                other.close()


def test_a_key_let_go_reaches_what_was_in_front_at_that_instant(firefox_binary, site, monkeypatch, record_property):
    from invisible_playwright import InvisiblePlaywright
    import _marionette
    from _stock_twin import PRODUCT_FOCUS_PREFS, Chrome

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    held = []  # the symptoms D83 may leave, each with the popup's own window: judged once the walk is over
    with focus_evidence("let_go") as focus, InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True,
                                                                **_marionette.launch(PRODUCT_FOCUS_PREFS)) as browser:
        context = browser.new_context()
        page = context.new_page()
        chrome = Chrome(page)
        try:
            _chrome(chrome, WATCH_WINDOWS)
            page.goto(site)
            walk = _Walk(context, page, focus)

            def popup_windows():
                return json.loads(_chrome(chrome, READ_WINDOWS))

            for popup, hold in CASES:
                for round_ in range(ROUNDS):
                    case = "%s held %d ms, round %d" % (popup, hold, round_)
                    _chrome(chrome, FORGET_WINDOWS)
                    walk.ready(popup)
                    before = page.evaluate(NOW)
                    page.keyboard.press("Enter", delay=hold)
                    returned = page.evaluate(NOW)
                    heard = walk.wait(lambda: any(k[1] == "keyup" for k in walk.keys()))
                    # Held this long, the popup has the front, before the release or after it. A release nobody heard asks the same of it.
                    focused = walk.said("popup", "focus") if hold == 400 or not heard else True
                    keys = walk.keys()
                    down = [k for k in keys if k[1] == "keydown"]
                    up = [k for k in keys if k[1] == "keyup"]
                    symptoms = ([] if focused else ["the popup never said it has the focus"]) + ([] if up else ["nobody heard the release"])
                    if len(down) != 1 or len(up) > 1:
                        walk.wrong.append("%s: %r" % (case, keys))
                    elif up:
                        problem = _front_at_release(keys, hold)
                        if problem:
                            walk.wrong.append("%s: %s" % (case, problem))
                        # Never shorter than asked, and the release is born within the command that made it.
                        read_hold = up[0][2] - down[0][2]
                        if read_hold < interval_read(hold - SLACK_MS)[0] or read_hold > interval_read(returned - before)[1]:
                            walk.wrong.append("%s: keyup-keydown %.1f ms, the command took %.1f ms" % (case, read_hold, returned - before))
                    if symptoms:
                        held.append(("%s: %s: %r" % (case, " and ".join(symptoms), keys), focused, popup_windows()))
                        focus.write()
                    walk.close_popup(case)

            # The other side, on every machine: the release is sent once the popup has said it has the focus.
            for popup in FEATURES:
                case = "%s, let go after its focus" % popup
                _chrome(chrome, FORGET_WINDOWS)
                walk.ready(popup)
                page.keyboard.down("Enter")
                focused = walk.said("popup", "focus")
                # Without the opener's blur the rounds above would not tell a late keyup from a right one.
                walk.read("opener", "blur", case)
                page.keyboard.up("Enter")
                if focused:
                    walk.let_go_after_focus(case)
                else:
                    walk.wait(lambda: any(k[1] == "keyup" for k in walk.keys()))
                    keys = walk.keys()
                    if any(k[:2] == ["opener", "keyup"] for k in keys) or _took_the_front_back(keys):
                        walk.wrong.append("%s: the release reached the opener, or the opener took the front back: %r" % (case, keys))
                    held.append(("%s: the popup never said it has the focus: %r" % (case, keys), False, popup_windows()))
                    focus.write()
                walk.close_popup(case)
        finally:
            chrome.close()
    red, said = _judge(held, firefox_binary) if held else ([], [])
    if said:
        record_property("known_mozilla_defects", "\n".join(said))
        warnings.warn("\n".join(said))
    walk.wrong.extend(red)
    assert not walk.wrong, "\n".join(walk.wrong)


def test_a_key_let_go_after_a_served_popup_has_loaded_and_has_the_focus_reaches_it(firefox_binary, site):
    """The release of a popup with content, sent once the popup's own page has said it has loaded and has the focus. Its window paints,
    so Firefox focuses it: nothing is excused here."""
    from invisible_playwright import InvisiblePlaywright

    with focus_evidence("let_go_served") as focus, InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False,
                                                                       headless=True) as browser:
        context = browser.new_context()
        page = context.new_page()
        page.goto(site)
        walk = _Walk(context, page, focus)
        for popup in FEATURES:
            for round_ in range(ROUNDS):
                case = "%s served, let go after its load and its focus, round %d" % (popup, round_)
                walk.ready(popup, "/popup")
                page.keyboard.down("Enter")
                walk.read("popup", "load", case)
                walk.read("popup", "focus", case)
                walk.read("opener", "blur", case)
                page.keyboard.up("Enter")
                walk.let_go_after_focus(case)
                downs = [k[0] for k in walk.keys() if k[1] == "keydown"]
                if downs != ["opener"]:
                    walk.wrong.append("%s: the keydown reached %r" % (case, downs))
                walk.close_popup(case)
    assert not walk.wrong, "\n".join(walk.wrong)
